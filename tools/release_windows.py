"""Build Eclipse's Windows installer: Eclipse with its own Python and Qt, installed for everyone on the PC.

Run it on Windows (GitHub's Windows machine does, after every push: .github/workflows/windows.yml), from the
virtualenv with requirements.txt installed, with Visual Studio's C compiler (cl, rc) and Inno Setup 6 (iscc):

    python tools/release_windows.py                  dist/windows/Eclipse/ (the app) and dist/Eclipse-Setup.exe
    python tools/release_windows.py --check-installed "C:\\Program Files\\Eclipse"
                                                     (an installed copy: imports, opens its window, loads a page,
                                                     and stays open)

Like the Mac release (tools/release.py) it carries everything it runs on, so it doesn't change when a checkout
does, and needs no Python installed. Unlike it, it isn't signed yet: Windows' SmartScreen warns before the first run
("More info" → "Run anyway"), and it doesn't update itself (a newer installer goes over it, keeping your data).

Inside {app} (Program Files\\Eclipse):
    Eclipse.exe                 the launcher: Python, run on app\\main.py, from wherever it's installed
    python3xx.dll, vcruntime…   Python itself (and python.exe, for the build's own checks)
    Lib\\, DLLs\\                 the standard library, compiled ahead
    packages\\                   PyQt6 (with Qt and Qt WebEngine), qtawesome, cryptography… (requirements.txt's)
    app\\                        main.py and browser\\, and BUILD (which build this is, for Settings)
"""

import argparse
import compileall
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from importlib import metadata
from pathlib import Path, PureWindowsPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release  # noqa: E402
from build_app import NAME, ROOT  # noqa: E402

DIST = ROOT / "dist"
OUT = DIST / "windows"
APP_ID = "{6F1C7E4A-3B2D-4C8E-9A51-E0C1B5D7A942}"  # (Windows knows Eclipse by this: never change it)
PUBLISHER = "Mason Kimball"
URL = "https://github.com/MasonKimball05/Eclipse"
# Python's own parts a browser never uses (the Mac release leaves out the same)
LEAVE_OUT_STDLIB = release.LEAVE_OUT_STDLIB | {"venv"}
LEAVE_OUT_DLLS = ("_tkinter", "tcl", "tk", "_test", "xxlimited", "_ctypes_test")
# Qt's libraries for what Eclipse never loads (its Python modules for them are left out: release.QT_MODULES).
# Only big, separate parts: the build's own check opens the window and loads a page, so one left out that's
# needed fails the build, not your copy. (Qt6Multimedia stays: Qt6TextToSpeech, Listen's voices, loads it. FFmpeg's
# av… are only for playing media with it.)
LEAVE_OUT_QT = ("Qt6Quick3D", "Qt63D", "Qt6MultimediaQuick", "Qt6MultimediaWidgets", "Qt6SpatialAudio", "Qt6Designer", "Qt6Help", "Qt6UiTools",
                "Qt6Bluetooth", "Qt6Nfc", "Qt6Sensors", "Qt6SerialPort", "Qt6SerialBus", "Qt6Test", "Qt6Charts",
                "Qt6DataVisualization", "Qt6Graphs", "Qt6RemoteObjects", "Qt6Scxml", "Qt6StateMachine",
                "Qt6VirtualKeyboard", "Qt6Lottie", "Qt6QuickTest", "Qt6Location",
                "avcodec", "avformat", "avutil", "swresample", "swscale")

LAUNCHER = r"""
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <Python.h>
#include <stdlib.h>
#include <wchar.h>

// Everything is beside it: Python, the packages, Eclipse. Found from where this program is, wherever it's installed
int wmain(int argc, wchar_t *argv[]) {
    static wchar_t dir[32768], path[65536], main_py[32768];
    DWORD n = GetModuleFileNameW(NULL, dir, 32768);
    if (n == 0 || n >= 32768) {
        return 1;
    }
    wchar_t *slash = wcsrchr(dir, L'\\');
    if (slash == NULL) {
        return 1;
    }
    *slash = 0;
    _snwprintf_s(path, 65536, _TRUNCATE, L"%s\\packages;%s\\app", dir, dir);
    _snwprintf_s(main_py, 32768, _TRUNCATE, L"%s\\app\\main.py", dir);
    _wputenv_s(L"PYTHONHOME", dir);
    _wputenv_s(L"PYTHONPATH", path);
    _wputenv_s(L"PYTHONNOUSERSITE", L"1");
    _wputenv_s(L"PYTHONUTF8", L"1");  // (text in UTF-8, as on a Mac: main.py would otherwise start itself again)
    _wputenv_s(L"PYTHONDONTWRITEBYTECODE", L"1");  // (compiled ahead; Program Files can't be written to anyway)
    wchar_t **args = malloc(sizeof(wchar_t *) * (argc + 2));
    if (args == NULL) {
        return 1;
    }
    args[0] = argv[0];
    args[1] = main_py;
    for (int i = 1; i < argc; i++) {
        args[i + 1] = argv[i];
    }
    args[argc + 1] = NULL;
    return Py_Main(argc + 1, args);
}
"""


def run(*args, **kwargs):
    return release.run(*args, **kwargs)


# --- Putting it together --------------------------------------------------------------------------------------

def copy_python(app: Path):
    base = Path(sys.base_prefix)
    for found in base.glob("*.dll"):  # (python3xx.dll, python3.dll, vcruntime140…)
        shutil.copy2(found, app / found.name)
    shutil.copy2(base / "python.exe", app / "python.exe")
    shutil.copytree(base / "Lib", app / "Lib", ignore=release._ignore(LEAVE_OUT_STDLIB))
    (app / "DLLs").mkdir()
    for found in (base / "DLLs").iterdir():
        if found.is_file() and not found.name.lower().startswith(LEAVE_OUT_DLLS):
            shutil.copy2(found, app / "DLLs" / found.name)


def required(requirements: Path = ROOT / "requirements.txt", platform="win32") -> list[str]:
    """The distributions requirements.txt names for this platform, and (over and over) what they need, by name."""
    from packaging.markers import Marker
    from packaging.requirements import Requirement
    environment = {"sys_platform": platform, "extra": ""}
    wanted = []
    for line in requirements.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            wanted.append(Requirement(line))
    found, pending = [], [r for r in wanted if r.marker is None or r.marker.evaluate(environment)]
    while pending:
        requirement = pending.pop(0)
        name = re.sub(r"[-_.]+", "-", requirement.name).lower()
        if name in found:
            continue
        found.append(name)
        for text in metadata.requires(name) or []:
            needed = Requirement(text)
            if needed.marker is None or Marker(str(needed.marker)).evaluate(environment):
                pending.append(needed)
    return found


def copy_packages(app: Path, names: list[str] | None = None):
    """Each distribution's own files (from its RECORD), so nothing that's only in the build's virtualenv comes."""
    dest = app / "packages"
    dest.mkdir()
    for name in names or required():
        for file in metadata.distribution(name).files or []:
            source = Path(file.locate())
            if (".." in file.parts or file.suffix in (".pyc", ".pyi") or "__pycache__" in file.parts
                    or not source.is_file()):
                continue  # (scripts for the command line live outside: ../../Scripts)
            target = dest / file
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    if (dest / "PyQt6").exists():
        trim_qt(dest / "PyQt6")


def trim_qt(pyqt: Path):
    for path in pyqt.iterdir():
        module = path.name.split(".")[0]
        if path.suffix == ".pyd" and module.startswith("Qt") and module not in release.QT_MODULES:
            path.unlink()
        elif path.name in release.LEAVE_OUT_PYQT:
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    qt = pyqt / "Qt6"
    shutil.rmtree(qt / "qml", ignore_errors=True)
    for plugins in (qt / "plugins").iterdir():
        if plugins.name not in release.QT_PLUGINS:
            shutil.rmtree(plugins)
    for library in (qt / "bin").glob("*.dll"):
        if library.name.startswith(LEAVE_OUT_QT):
            library.unlink()


RUNTIME = ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "concrt140.dll", "vcruntime140.dll",
           "vcruntime140_1.dll")  # (Microsoft's C++ runtime, which Qt is built with)


def bring_runtime(app: Path):
    """Microsoft's C++ runtime beside Qt, from this PC's if its wheel didn't bring it: GitHub's Windows machine has it
    installed, so the build's own checks would pass without it on a PC that hasn't."""
    qt_bin = app / "packages" / "PyQt6" / "Qt6" / "bin"
    system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    for name in RUNTIME:
        if not (qt_bin / name).exists() and not (app / name).exists() and (system / name).exists():
            shutil.copy2(system / name, qt_bin / name)
    missing = [n for n in ("msvcp140.dll", "vcruntime140.dll") if not (qt_bin / n).exists() and not (app / n).exists()]
    if missing:
        raise SystemExit(f"Microsoft's C++ runtime isn't in the build: {', '.join(missing)}")


def copy_app(app: Path, build: str):
    dest = app / "app"
    dest.mkdir()
    shutil.copy2(ROOT / "main.py", dest / "main.py")
    shutil.copytree(ROOT / "browser", dest / "browser", ignore=release._ignore(set()))
    (dest / "BUILD").write_text(build + "\n", encoding="utf-8")  # (self_update.this_version: Settings shows it)


def precompile(app: Path):
    for folder in ("Lib", "packages", "app"):
        compileall.compile_dir(str(app / folder), quiet=2, invalidation_mode=release.py_compile_mode())


def make_icon(dest: Path):
    """Eclipse's icon (the look picked in Settings), drawn at each size Windows asks for, in one .ico."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtGui import QGuiApplication
    from browser.brand import icon_image, saved_look
    QGuiApplication.instance() or QGuiApplication([])
    look = saved_look()
    sizes = (16, 24, 32, 48, 64, 128, 256)
    pictures = []
    for px in sizes:
        from PyQt6.QtCore import QBuffer, QIODevice
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        icon_image(px, look).save(buffer, "PNG")
        pictures.append(bytes(buffer.data()))
    dest.write_bytes(ico(list(zip(sizes, pictures))))


def ico(pictures: list[tuple[int, bytes]]) -> bytes:
    """An .ico of PNG pictures (Windows Vista on reads them; Qt's own writer needs a plugin the wheel may lack)."""
    header = (0).to_bytes(2, "little") + (1).to_bytes(2, "little") + len(pictures).to_bytes(2, "little")
    entries, data, offset = b"", b"", 6 + 16 * len(pictures)
    for size, png in pictures:
        side = 0 if size >= 256 else size  # (0 means 256)
        entries += (bytes([side, side, 0, 0]) + (1).to_bytes(2, "little") + (32).to_bytes(2, "little")
                    + len(png).to_bytes(4, "little") + offset.to_bytes(4, "little"))
        data += png
        offset += len(png)
    return header + entries + data


def compile_launcher(app: Path, icon: Path):
    """Eclipse.exe, with no console window, and Eclipse's icon (Explorer, the taskbar, Start)."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "launcher.c").write_text(LAUNCHER)
        (tmp / "launcher.rc").write_text('1 ICON "' + str(icon).replace("\\", "\\\\") + '"\n')
        run("rc", "/nologo", "/fo", tmp / "launcher.res", tmp / "launcher.rc")
        run("cl", "/nologo", "/O2", "/MD", f"/I{sysconfig.get_paths()['include']}", tmp / "launcher.c",
            tmp / "launcher.res", f"/Fo{tmp}\\", f"/Fe{app / (NAME + '.exe')}",
            "/link", f"/LIBPATH:{Path(sys.base_prefix) / 'libs'}", "/SUBSYSTEM:WINDOWS", "/ENTRY:wmainCRTStartup")


def assemble(build: str) -> Path:
    if sys.platform != "win32":
        raise SystemExit("The Windows installer is built on Windows (GitHub's, after every push)")
    app = OUT / NAME
    shutil.rmtree(OUT, ignore_errors=True)
    app.mkdir(parents=True)
    print("Copying Python…")
    copy_python(app)
    print("Copying Qt and the other packages…")
    copy_packages(app)
    bring_runtime(app)
    copy_app(app, build)
    print("Compiling…")
    precompile(app)
    icon = app / f"{NAME}.ico"
    make_icon(icon)
    compile_launcher(app, icon)
    return app


# --- The installer ----------------------------------------------------------------------------------------------

def inno_script(app: Path, version: str, numeric: str, output: Path) -> str:
    """Inno Setup's script: Program Files for everyone, a Start menu entry (a desktop one if you'd like), Eclipse in
    Windows' list of browsers for web links (Settings → Default apps; not for .html files: a file's path on the
    command line isn't opened yet, app._links), and an uninstaller that leaves your data alone."""
    output = PureWindowsPath(output)  # (written anywhere, read by Inno on Windows)
    exe = rf"{{app}}\{NAME}.exe"
    browser_key = rf"Software\Clients\StartMenuInternet\{NAME}"
    prog_id = f"{NAME}HTML"
    lines = [
        "[Setup]",
        f"AppId={{{APP_ID}",
        f"AppName={NAME}",
        f"AppVersion={version}",
        f"VersionInfoVersion={numeric}",
        f"AppPublisher={PUBLISHER}",
        f"AppPublisherURL={URL}",
        f"AppSupportURL={URL}/issues",
        rf"DefaultDirName={{autopf}}\{NAME}",
        f"DefaultGroupName={NAME}",
        "DisableProgramGroupPage=yes",
        "PrivilegesRequired=admin",
        "ArchitecturesAllowed=x64compatible",
        "ArchitecturesInstallIn64BitMode=x64compatible",
        "MinVersion=10.0",
        f"OutputDir={output.parent}",
        f"OutputBaseFilename={output.stem}",
        rf"SetupIconFile={app}\{NAME}.ico",
        f"UninstallDisplayIcon={exe}",
        f"UninstallDisplayName={NAME}",
        "Compression=lzma2/max",
        "SolidCompression=yes",
        "WizardStyle=modern",
        "CloseApplications=yes",  # (an update: Eclipse open is closed first, its files are in use)
        "ChangesAssociations=yes",
        "",
        "[Tasks]",
        'Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; '
        "Flags: unchecked",
        "",
        "[InstallDelete]",
        # (an update: what the last version had and this one hasn't goes, a module moved or removed included)
        r'Type: filesandordirs; Name: "{app}\app"',
        r'Type: filesandordirs; Name: "{app}\packages"',
        r'Type: filesandordirs; Name: "{app}\Lib"',
        r'Type: filesandordirs; Name: "{app}\DLLs"',
        "",
        "[Files]",
        rf'Source: "{app}\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs',
        "",
        "[Icons]",
        rf'Name: "{{autoprograms}}\{NAME}"; Filename: "{exe}"',
        rf'Name: "{{autodesktop}}\{NAME}"; Filename: "{exe}"; Tasks: desktopicon',
        "",
        "[Registry]",
        # Among Windows' browsers, for http, https and web pages (you pick it in Settings → Default apps)
        rf'Root: HKLM; Subkey: "{browser_key}"; ValueType: string; ValueName: ""; ValueData: "{NAME}"; '
        "Flags: uninsdeletekey",
        rf'Root: HKLM; Subkey: "{browser_key}\DefaultIcon"; ValueType: string; ValueName: ""; '
        rf'ValueData: "{exe},0"',
        rf'Root: HKLM; Subkey: "{browser_key}\shell\open\command"; ValueType: string; ValueName: ""; '
        rf'ValueData: """{exe}"""',
        rf'Root: HKLM; Subkey: "{browser_key}\Capabilities"; ValueType: string; ValueName: "ApplicationName"; '
        f'ValueData: "{NAME}"',
        rf'Root: HKLM; Subkey: "{browser_key}\Capabilities"; ValueType: string; '
        f'ValueName: "ApplicationDescription"; ValueData: "A browser with a sidebar, Spaces and a command bar"',
        *[rf'Root: HKLM; Subkey: "{browser_key}\Capabilities\URLAssociations"; ValueType: string; '
          f'ValueName: "{scheme}"; ValueData: "{prog_id}"' for scheme in ("http", "https")],
        rf'Root: HKLM; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "{NAME}"; '
        rf'ValueData: "{browser_key}\Capabilities"; Flags: uninsdeletevalue',
        rf'Root: HKLM; Subkey: "Software\Classes\{prog_id}"; ValueType: string; ValueName: ""; '
        f'ValueData: "{NAME} web page"; Flags: uninsdeletekey',
        rf'Root: HKLM; Subkey: "Software\Classes\{prog_id}\DefaultIcon"; ValueType: string; ValueName: ""; '
        rf'ValueData: "{exe},0"',
        rf'Root: HKLM; Subkey: "Software\Classes\{prog_id}\shell\open\command"; ValueType: string; '
        rf'ValueName: ""; ValueData: """{exe}"" ""%1"""',
        "",
        "[Run]",
        rf'Filename: "{exe}"; Description: "{{cm:LaunchProgram,{NAME}}}"; Flags: nowait postinstall skipifsilent',
        "",
    ]
    return "\n".join(lines)


def find_iscc() -> str:
    found = shutil.which("iscc")
    if found:
        return found
    for folder in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if folder and (Path(folder) / "Inno Setup 6" / "ISCC.exe").exists():
            return str(Path(folder) / "Inno Setup 6" / "ISCC.exe")
    raise SystemExit("Inno Setup 6 isn't installed (https://jrsoftware.org/isdl.php, or: choco install innosetup)")


def make_installer(app: Path, version: str, numeric: str) -> Path:
    output = DIST / f"{NAME}-Setup.exe"
    script = OUT / f"{NAME}.iss"
    script.write_text(inno_script(app, version, numeric, output), encoding="utf-8-sig")  # (Inno: a BOM, for UTF-8)
    print("Making the installer…")
    run(find_iscc(), "/Q", script)
    return output


def versions(build: str, commit: str) -> tuple[str, str, str]:
    """What it says it is: (shown version, Windows' four numbers, the BUILD line Settings shows)."""
    number = int(build) if build.isdigit() else 0
    shown = f"build {number} ({commit[:7]})" if commit else f"build {number}"
    return shown, f"0.0.{number // 65536}.{number % 65536}", f"{NAME} for Windows, {shown}"


# --- Checks -----------------------------------------------------------------------------------------------------

def check(app: Path):
    """The copy at `app` (as built, or installed): its own Python imports every module of Eclipse, opens the
    window and loads a page; then Eclipse.exe itself opens and stays open."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as data:
        # (-X utf8: as Eclipse.exe runs it; -I alone would ignore PYTHONUTF8)
        done = subprocess.run([app / "python.exe", "-I", "-X", "utf8", "-S", "-B", "-c", release.CHECK,
                               app / "packages", app / "app", ",".join(sorted(release.qt_modules_used()))],
                              capture_output=True, text=True, timeout=300,
                              env={**_base_env(), "ECLIPSE_DATA_DIR": data})
    said = done.stdout.strip().splitlines()
    if done.returncode != 0 or not said or said[-1] != "loaded":
        raise SystemExit(f"Eclipse doesn't run as built (exit {done.returncode}):\n{done.stdout[-1500:]}\n"
                         f"{done.stderr[-1500:]}")
    print("✓ imports, opens its window and loads a page")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as data:
        release.check_opens([app / f"{NAME}.exe"], {**_base_env(), "ECLIPSE_DATA_DIR": data}, data)
    print(f"✓ {NAME}.exe opens and stays open")


def _base_env() -> dict:
    keep = ("SystemRoot", "SystemDrive", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
            "PROGRAMDATA", "HOMEDRIVE", "HOMEPATH", "USERNAME", "COMPUTERNAME", "NUMBER_OF_PROCESSORS",
            "PROCESSOR_ARCHITECTURE")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env["PATH"] = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    env["QT_QPA_PLATFORM"] = "offscreen"
    return env


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--build", default=os.environ.get("GITHUB_RUN_NUMBER", "0"))
    parser.add_argument("--commit", default=os.environ.get("GITHUB_SHA", ""))
    parser.add_argument("--check-installed", type=Path, metavar="FOLDER")
    args = parser.parse_args()
    if args.check_installed:
        check(args.check_installed)
        return
    shown, numeric, build_line = versions(args.build, args.commit)
    app = assemble(build_line)
    check(app)
    installer = make_installer(app, shown, numeric)
    print(f"Made {installer} ({installer.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()

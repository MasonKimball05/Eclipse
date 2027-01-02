"""Build the release Eclipse.app: everything inside it, signed with the Developer ID, ready to notarize.

Run it with:   ./run.sh --release                     (dist/Eclipse.app and dist/Eclipse.zip)
               ./run.sh --release --notarize PROFILE  (…sent to Apple, and the ticket stapled)
               ./run.sh --release --install           (…and put in /Applications, in place of the dev app)
               ./run.sh --release --notarize PROFILE --publish
                                                      (…and put on GitHub as a release, which every
                                                      release copy offers to update to: release_update.py)
               (each makes dist/Eclipse.dmg too: the drag-to-Applications window people download)
               ./run.sh --release --publish-built     (put the release already in dist/ on GitHub, without
                                                      building or notarizing again, once its code is committed
                                                      and pushed exactly as it was built)

Unlike ./run.sh --build-app (a launcher that runs this checkout), the release carries its own Python, Qt
and Eclipse, so it runs on any Mac and doesn't change when the checkout does. That's what lets macOS check
it: every file is sealed by the signature, so a copy that's been changed isn't Eclipse's any more, and
Settings → General can say "Verified" (browser/verified.py).

Inside it:
    Contents/MacOS/Eclipse                  the launcher: finds the rest relative to itself
    Contents/Frameworks/                    libpython (and, built with Homebrew's Python, its OpenSSL…),
                                            their paths rewritten to point here
    Contents/Resources/python/lib/python3.x the standard library (compiled ahead: nothing's ever written here)
    Contents/Resources/lib/python           PyQt6 (with Qt and Qt WebEngine), qtawesome, cryptography…
    Contents/Resources/app                  main.py and browser/

Every piece of code is signed from the inside out (Qt WebEngine's helper app, the Qt frameworks, each
library), then the app, all with the hardened runtime and a secure timestamp, as notarization requires.
"""

import argparse
import compileall
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_app  # noqa: E402
import build_native  # noqa: E402
from build_app import NAME, ROOT  # noqa: E402

APP = Path("/Applications") / f"{NAME}.app"  # (--install: the signed Eclipse; Eclipse Dev, build_app.APP, stays)

DIST = ROOT / "dist"
PY = f"python{sys.version_info.major}.{sys.version_info.minor}"
LIBPYTHON = f"lib{PY}.dylib"
# What Eclipse imports (requirements.txt and what those need), from the virtualenv
PACKAGES = ["PyQt6", "qtawesome", "qtpy", "cryptography", "cffi", "pycparser", "packaging"]
PACKAGE_FILES = ["_cffi_backend.*.so"]
# The parts of Qt Eclipse uses: the Python modules it (and qtawesome) imports, and the plugins they load. Of
# Qt's own libraries, only the ones these link to are kept (worked out from the links themselves, so a new
# need is picked up). The rest (Qt Quick 3D, Designer, multimedia and its FFmpeg, QML…) is about a third of
# Qt, and never loaded by a browser built on widgets.
QT_MODULES = ["QtCore", "QtGui", "QtWidgets", "QtNetwork", "QtPdf", "QtPrintSupport", "QtSvg", "QtTextToSpeech",
              "QtWebChannel",
              "QtWebEngineCore", "QtWebEngineWidgets",
              "QtQuickWidgets", "QtQuick", "QtQml"]  # (the window's GPU surface, made before it's shown: window.py;
                                                      # its binding imports the other two)
# (every PyQt6 module Eclipse imports must be here: tests/test_release_tool.py checks, and the build's own check
# imports each one and opens a window, since some are only imported when a window's made)
QT_PLUGINS = ["platforms", "imageformats", "iconengines", "styles", "tls", "networkinformation", "permissions",
              "position", "texttospeech"]  # (permissions: camera and microphone; position: a site's location;
                                             # texttospeech: Listen to This Page's voices)
LEAVE_OUT_PYQT = ["bindings", "uic", "lupdate", "qsci"]  # (for building with PyQt, not running it)
LEAVE_OUT_STDLIB = {"test", "idlelib", "tkinter", "turtledemo", "ensurepip", "site-packages", "__pycache__",
                    "lib2to3", "pydoc_data", f"config-{sys.version_info.major}.{sys.version_info.minor}-darwin"}
                    # (that last: for building C extensions, never used by a running app)
SYSTEM = ("/usr/lib/", "/System/")

LAUNCHER = r"""
#include <Python.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>

// Everything is inside the app: found relative to this program, wherever the app is
int main(int argc, char *argv[]) {
    char exe[PATH_MAX], real[PATH_MAX], contents[PATH_MAX], home[PATH_MAX], path[PATH_MAX * 2], main_py[PATH_MAX];
    uint32_t size = sizeof exe;
    if (_NSGetExecutablePath(exe, &size) != 0 || realpath(exe, real) == NULL) {
        return 1;
    }
    char *slash = strrchr(real, '/');  // .../Contents/MacOS/Eclipse → .../Contents
    *slash = 0;
    slash = strrchr(real, '/');
    *slash = 0;
    snprintf(contents, sizeof contents, "%s", real);
    snprintf(home, sizeof home, "%s/Resources/python", contents);
    snprintf(path, sizeof path, "%s/Resources/lib/python:%s/Resources/app", contents, contents);
    snprintf(main_py, sizeof main_py, "%s/Resources/app/main.py", contents);
    setenv("PYTHONHOME", home, 1);
    setenv("PYTHONPATH", path, 1);
    setenv("PYTHONNOUSERSITE", "1", 1);
    setenv("PYTHONDONTWRITEBYTECODE", "1", 1);  // (the app is sealed: compiled ahead, never written to)
    char **args = malloc(sizeof(char *) * (argc + 2));
    args[0] = argv[0];
    args[1] = main_py;
    for (int i = 1; i < argc; i++) {
        args[i + 1] = argv[i];
    }
    args[argc + 1] = NULL;
    return Py_BytesMain(argc + 1, args);
}
"""

# The app: everything it loads is signed by the team now, so library validation stays on
ENTITLEMENTS = {k: v for k, v in build_app.ENTITLEMENTS.items()
                if k != "com.apple.security.cs.disable-library-validation"}
# Qt WebEngine's helper (Chromium's renderer): its JavaScript engine compiles code as it runs
HELPER_ENTITLEMENTS = {"com.apple.security.cs.allow-jit": True,
                       "com.apple.security.cs.allow-unsigned-executable-memory": True}


def run(*args, **kwargs):
    """A command's output; if it fails, stop with what it said (gh's reason, codesign's complaint), not just its
    exit status."""
    try:
        return subprocess.run([str(a) for a in args], check=True, capture_output=True, text=True, **kwargs).stdout
    except subprocess.CalledProcessError as error:
        said = (error.stderr or error.stdout or "").strip()
        raise SystemExit(f"{Path(str(args[0])).name} {' '.join(str(a) for a in args[1:3])} failed"
                         + (f":\n{said[-3000:]}" if said else f" (exit status {error.returncode})")) from error


# --- Copying it in ----------------------------------------------------------------------------------------

def _ignore(names_to_skip):
    def ignore(folder, names):
        return {n for n in names if n in names_to_skip or n.endswith((".pyc", ".a")) or n == "__pycache__"}
    return ignore


def copy_python(contents: Path):
    base = Path(sys.base_prefix)
    shutil.copy2(base / "Python", contents / "Frameworks" / LIBPYTHON)
    lib = contents / "Resources" / "python" / "lib"
    lib.mkdir(parents=True)
    shutil.copytree(base / "lib" / PY, lib / PY, ignore=_ignore(LEAVE_OUT_STDLIB), symlinks=True)
    # python.org's Python brings its own OpenSSL (and zstd…) beside the standard library, where its modules look
    # for them (tools/release_python.py points them there); Homebrew's has none here
    for library in (base / "lib").glob("*.dylib"):
        if not library.is_symlink() and library.name != LIBPYTHON and not library.name.startswith(
                ("libncurses", "libform", "libmenu", "libpanel")):  # (curses: never used by a browser)
            shutil.copy2(library, lib / library.name)


def thin(contents: Path):
    """Apple-silicon code only: python.org's Python is built for Intel Macs too, which Qt here isn't."""
    for path in [p for p in contents.rglob("*") if is_macho(p)]:
        archs = run("lipo", "-archs", path).split()
        if len(archs) > 1 and "arm64" in archs:
            run("lipo", path, "-thin", "arm64", "-output", path)
        elif archs and "arm64" not in archs:
            raise SystemExit(f"{path.name} has no Apple-silicon code ({', '.join(archs)})")


def copy_packages(contents: Path):
    source = Path(sysconfig.get_paths()["purelib"])
    dest = contents / "Resources" / "lib" / "python"
    dest.mkdir(parents=True)
    for name in PACKAGES:
        shutil.copytree(source / name, dest / name, ignore=_ignore(set()), symlinks=True)
    for pattern in PACKAGE_FILES:
        for found in source.glob(pattern):
            shutil.copy2(found, dest / found.name)
    trim_qt(dest / "PyQt6")


def trim_qt(pyqt: Path):
    qt = pyqt / "Qt6"
    for path in pyqt.iterdir():
        module = path.name.split(".")[0]
        if path.suffix == ".so" and module.startswith("Qt") and module not in QT_MODULES:
            path.unlink()
        elif path.suffix == ".pyi" or path.name in LEAVE_OUT_PYQT:
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    shutil.rmtree(qt / "qml", ignore_errors=True)
    shutil.rmtree(qt / "qsci", ignore_errors=True)
    for plugins in (qt / "plugins").iterdir():
        if plugins.name not in QT_PLUGINS:
            shutil.rmtree(plugins)
    # What's loaded: the modules and plugins kept, and (over and over) whatever they link to in Qt6/lib
    # (a framework counts with everything in it, Qt WebEngine's helper app included)
    needed, pending = set(), [p for p in [*pyqt.glob("*.so"), *(qt / "plugins").rglob("*")] if is_macho(p)]
    while pending:
        for dep in linked(pending.pop()):
            name = dep.removeprefix("@rpath/").split("/")[0]
            if dep.startswith("@rpath/") and name not in needed and (qt / "lib" / name).exists():
                needed.add(name)
                library = qt / "lib" / name
                pending += [library] if library.is_file() else [f for f in library.rglob("*") if is_macho(f)]
    for library in (qt / "lib").iterdir():
        if library.name not in needed:
            shutil.rmtree(library) if library.is_dir() and not library.is_symlink() else library.unlink()


def copy_app(contents: Path):
    dest = contents / "Resources" / "app"
    dest.mkdir(parents=True)
    shutil.copy2(ROOT / "main.py", dest / "main.py")
    shutil.copytree(ROOT / "browser", dest / "browser", ignore=_ignore(set()))
    # The native pages, built fresh from this commit's sources (browser/native.py finds them in Frameworks)
    with tempfile.TemporaryDirectory() as tmp:
        built = build_native.build(Path(tmp) / build_native.LIBRARY.name, force=True)
        if built is None:
            raise SystemExit("The native pages didn't build (python tools/build_native.py says why)")
        shutil.copy2(built, contents / "Frameworks" / built.name)


# --- Libraries: copied in, and pointed at -------------------------------------------------------------------

def is_macho(path: Path) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    with open(path, "rb") as f:
        return f.read(4) in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xce\xfa\xed\xfe", b"\xbe\xba\xfe\xca")


def linked(path: Path) -> list[str]:
    """The libraries a Mach-O file loads (every architecture's, once each), its own name left out."""
    found = []
    for line in run("otool", "-L", path).splitlines():
        if line.startswith("\t"):
            name = line.strip().split(" (compatibility")[0]
            if name not in found:
                found.append(name)
    own = run("otool", "-D", path).splitlines()[1:]
    return [n for n in found if n not in [o.strip() for o in own]]


def bring_in_libraries(contents: Path):
    """Every library from outside the system that anything here loads (Homebrew's OpenSSL, SQLite…), copied
    into Frameworks, and every reference to it, or to the Homebrew Python, pointed at the copy."""
    frameworks = contents / "Frameworks"
    python_framework = str(Path(sys.base_prefix).resolve() / "Python")
    renamed = {}  # original path → name in Frameworks
    pending = [p for p in contents.rglob("*") if is_macho(p)]
    while pending:
        path = pending.pop()
        changes = []
        for dep in linked(path):
            real = str(Path(dep).resolve()) if dep.startswith("/") else dep
            if dep.startswith("@") or dep.startswith(SYSTEM):
                continue
            if real == python_framework or dep == python_framework or "Python.framework" in dep:
                changes.append((dep, f"@rpath/{LIBPYTHON}"))
                continue
            name = Path(real).name
            if real not in renamed:
                if not Path(real).exists():
                    raise SystemExit(f"{path.name} needs {dep}, which isn't on this Mac")
                renamed[real] = name
                copy = frameworks / name
                shutil.copy2(real, copy)
                os.chmod(copy, 0o755)
                run("install_name_tool", "-id", f"@rpath/{name}", copy)
                pending.append(copy)
            changes.append((dep, f"@rpath/{renamed[real]}"))
        if changes:
            args = []
            for old, new in changes:
                args += ["-change", old, new]
            run("install_name_tool", *args, path)
            _add_rpath(path)
    run("install_name_tool", "-id", f"@rpath/{LIBPYTHON}", frameworks / LIBPYTHON)


def _add_rpath(path: Path):
    if "@executable_path/../Frameworks" not in run("otool", "-l", path):
        run("install_name_tool", "-add_rpath", "@executable_path/../Frameworks", path)


def compile_launcher(contents: Path):
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "launcher.c"
        source.write_text(LAUNCHER)
        # (for the oldest macOS Qt runs on: clang would otherwise build it for this Mac's)
        run("clang", "-O2", "-arch", "arm64", f"-mmacosx-version-min={build_native.MINIMUM_MACOS}", "-o", contents / "MacOS" / NAME, source, f"-I{sysconfig.get_paths()['include']}",
            f"-L{contents / 'Frameworks'}", f"-l{PY}", "-Wl,-rpath,@executable_path/../Frameworks")


# Run against the finished app's own Qt and Eclipse (by this Python: the same version as the app's), offscreen:
# every module of Eclipse imports, and Qt WebEngine loads a page. So trimming Qt too far fails the build.
CHECK = r"""
import importlib, pkgutil, sys
sys.path[:0] = sys.argv[1:3]
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication
from PyQt6.QtWebEngineWidgets import QWebEngineView
from browser import features
features.before_app()  # (as the app does: pbext://, for extension files, known before the app exists)
app = QApplication(["eclipse-check"])
import browser, qtawesome
for found in pkgutil.walk_packages(browser.__path__, "browser."):
    importlib.import_module(found.name)
for name in sys.argv[3].split(","):  # (each PyQt6 module Eclipse names, wherever it imports it: in a function too)
    importlib.import_module("PyQt6." + name)
qtawesome.icon("ph.key")
assert sys.modules["PyQt6.QtCore"].__file__.startswith(sys.argv[1]), "not the app's own Qt"
from browser import net  # (its Python trusts no certificate on its own: updates would fail to connect)
# (Windows keeps a short list and fetches the rest as sites need them: GitHub's Windows servers start with a few dozen)
fewest = 10 if sys.platform == "win32" else 50
assert net.context().cert_store_stats()["x509_ca"] > fewest, "no trusted certificates for HTTPS"
from browser import storage  # (and the window itself opens: 26.1.3.0 imported a module it left out only then)
from browser.models import Store
from browser.webview import build_profile
from browser.window import MainWindow
store = Store(storage.session_path())
store.is_new = False
window = MainWindow(store, build_profile(app))
window.show()
app.processEvents()
view = QWebEngineView()
view.loadFinished.connect(lambda ok: (print("loaded" if ok else "failed"), app.quit()))
view.setHtml("<p>Eclipse</p>")
QTimer.singleShot(60_000, app.quit)
app.exec()
# Gone at once, with nothing taken down: the window's still open here, and Python taking it and the web engine apart in
# any order crashed now and then, which stopped 27.1.0.0's release twice. (The app closes its window first: app.run)
import os
sys.stdout.flush()
os._exit(0)
"""


LINUX_ONLY = {"linux_bus.py", "linux_system.py"}  # (never run in this app, so what it imports isn't carried in it)


def qt_modules_used(source: Path = ROOT / "browser") -> set[str]:
    """Every PyQt6 module Eclipse's code imports, anywhere in it (inside a function too)."""
    import re
    pattern = re.compile(r"^\s*(?:from|import)\s+PyQt6\.(Qt\w+)", re.M)
    return {name for path in source.rglob("*.py") if path.name not in LINUX_ONLY
            for name in pattern.findall(path.read_text())}


def check_runs(contents: Path):
    with tempfile.TemporaryDirectory() as data:
        done = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", CHECK, contents / "Resources" / "lib" / "python",
                               contents / "Resources" / "app", ",".join(sorted(qt_modules_used()))],
                              capture_output=True, text=True, timeout=300,
                              env={"HOME": str(Path.home()), "PATH": "/usr/bin:/bin", "QT_QPA_PLATFORM": "offscreen",
                                   "ECLIPSE_DATA_DIR": data})
    said = done.stdout.strip().splitlines()
    if done.returncode != 0 or not said or said[-1] != "loaded":  # (the window may say things first)
        raise SystemExit(f"The app doesn't run as built (exit {done.returncode}):\n{done.stdout[-1500:]}\n"
                         f"{done.stderr[-1500:]}")


LAUNCH_SECONDS = 20


def check_launches(app: Path, seconds: int = LAUNCH_SECONDS):
    """The finished app opened with its own launcher, as people open it (offscreen, a throwaway profile): still
    running after `seconds`, with nothing in its error log. The import check runs Eclipse's Python by itself; this is
    the whole app, from main.py on."""
    with tempfile.TemporaryDirectory() as data:
        env = {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin", "QT_QPA_PLATFORM": "offscreen",
               "ECLIPSE_DATA_DIR": data, "PYTHONDONTWRITEBYTECODE": "1"}  # (nothing new in the bundle to sign)
        check_opens([app / "Contents" / "MacOS" / NAME], env, data, seconds)


def check_opens(command: list, env: dict, data: str, seconds: int = LAUNCH_SECONDS):
    """`command` (with `env`, its data folder `data`) still running after `seconds`, with nothing in its error log.
    (The Windows installer's check uses it too: tools/release_windows.py)"""
    # (what it says goes to a file: into a pipe nothing reads, a chatty app stopped once the pipe was full, and
    # a stopped app looks like one still open at the end)
    said_file = Path(data) / "said.txt"
    with said_file.open("w") as said_to:
        opened = subprocess.Popen([str(part) for part in command], env=env, stdout=said_to,
                                  stderr=subprocess.STDOUT, text=True)
    try:
        opened.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        opened.terminate()
        try:
            opened.wait(timeout=15)
        except subprocess.TimeoutExpired:
            opened.kill()
        quit_by_itself = False
    else:
        quit_by_itself = True
    errors = Path(data) / "logs" / "errors.log"
    logged = errors.read_text().strip() if errors.exists() else ""
    if quit_by_itself or logged:
        said = said_file.read_text(errors="replace")[-1500:]
        why = f"it quit by itself (exit {opened.returncode})" if quit_by_itself else "it logged errors"
        raise SystemExit(f"The app doesn't open as built: {why}\n{logged[-2500:] or said}")


def minimum_macos(contents: Path) -> str:
    """The newest macOS any of its code was built for: the oldest it can run on. Built with python.org's Python
    (tools/release_python.py) that's Qt's own (build_native.MINIMUM_MACOS); with Homebrew's, the macOS of the Mac it was built on."""
    newest = tuple(map(int, build_native.MINIMUM_MACOS.split(".")))
    for path in contents.rglob("*"):
        if is_macho(path):
            loads = run("otool", "-l", path).splitlines()
            for i, line in enumerate(loads):
                # (minos in newer libraries; older ones say "version" under LC_VERSION_MIN_MACOSX)
                old_style = line.strip() == "cmd LC_VERSION_MIN_MACOSX"
                for candidate in (loads[i + 2:i + 3] if old_style else [line]):
                    words = candidate.split()
                    if words and words[0] in ("minos", "version") and (old_style or words[0] == "minos"):
                        newest = max(newest, tuple(int(n) for n in words[1].split(".")[:2]))
    return ".".join(map(str, newest))


def precompile(contents: Path):
    """Every .py compiled now, checked by hash rather than time: nothing's ever written inside the app."""
    for folder in ("Resources/python", "Resources/lib", "Resources/app"):
        compileall.compile_dir(str(contents / folder), quiet=2, invalidation_mode=py_compile_mode())


def py_compile_mode():
    import py_compile
    return py_compile.PycInvalidationMode.UNCHECKED_HASH


# --- Signing -----------------------------------------------------------------------------------------------

def _sign(path: Path, identity: str, entitlements: dict | None = None):
    # ("-": signed for this Mac only, with no timestamp from Apple: a build that's only opened here to check it)
    args = ["codesign", "--force", "--sign", "-"] if identity == "-" else \
        ["codesign", "--force", "--options", "runtime", "--timestamp", "--sign", identity]
    with tempfile.NamedTemporaryFile(suffix=".plist") as plist:
        if entitlements:
            plist.write(plistlib.dumps(entitlements))
            plist.flush()
            args += ["--entitlements", plist.name]
        done = subprocess.run(args + [str(path)], capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"Couldn't sign {path}:\n{done.stderr.strip()}")


def sign_all(app: Path, identity: str):
    """From the inside out: helper apps (Qt WebEngine's), then every other piece of code, each on its own, then
    the app. Qt's frameworks come from a Python wheel, which can't hold the links a framework's layout needs
    (no Versions/Current, no top-level binary), so signing one as a bundle seals its resources and never its
    binary: each binary is signed by itself instead, and the app's own seal covers the rest."""
    contents = app / "Contents"
    helpers = sorted((p for p in contents.rglob("*.app") if p != app), key=lambda p: -len(p.parts))
    for helper in helpers:
        for code in helper.rglob("*"):
            if is_macho(code) and code != helper / "Contents" / "MacOS" / helper.stem:
                _sign(code, identity)
        _sign(helper, identity, HELPER_ENTITLEMENTS)
    for path in contents.rglob("*"):
        if is_macho(path) and not any(h in path.parents for h in helpers) and path != contents / "MacOS" / NAME:
            _sign(path, identity)
    _sign(app, identity, ENTITLEMENTS)
    if identity == "-":
        return
    run("codesign", "--verify", "--deep", "--strict", app)
    unsigned = [p for p in contents.rglob("*") if is_macho(p) and f"TeamIdentifier={_team(identity)}"
                not in subprocess.run(["codesign", "-dv", str(p)], capture_output=True, text=True).stderr]
    if unsigned:
        raise SystemExit("Not signed by the team: " + ", ".join(str(p.relative_to(app)) for p in unsigned[:5]))


def _team(identity: str) -> str:
    """The team a signing identity (its SHA-1 or its name) belongs to."""
    listed = subprocess.run(["security", "find-identity", "-v", "-p", "codesigning"], capture_output=True,
                            text=True).stdout
    line = next((l for l in listed.splitlines() if identity in l), "")
    return line.rsplit("(", 1)[-1].rstrip(')"') if "(" in line else identity


# --- Putting it together ------------------------------------------------------------------------------------

# --- The DMG: the window people download, Eclipse beside an Applications folder to drag it to ------------------

DMG_SIZE = (660, 420)  # (the window, in points)
DMG_ICONS = {"app": (180, 200), "Applications": (480, 200)}
# Finder writes the names under the icons in black over a picture, in dark mode too, and a DMG can't choose
# otherwise: so the picture has a pale label where each name goes (its middle this far below the icon's).
DMG_LABEL = (112, 24)
DMG_LABEL_DOWN = 84
DMG_LABEL_COLOR = "#f3e3bf"


def dmg_background(folder: Path) -> Path:
    """The DMG window's picture, at 1x and 2x (one TIFF, so Retina screens get the sharp one): the night sky of
    Eclipse's icon, an arrow from where Eclipse sits to the Applications folder, and what to do."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtCore import QPointF, QRectF, Qt
    from PyQt6.QtGui import QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen
    app = QGuiApplication.instance() or QGuiApplication(["eclipse-dmg"])  # noqa: F841 (fonts need one)
    paths = []
    for scale in (1, 2):
        w, h = DMG_SIZE
        image = QImage(w * scale, h * scale, QImage.Format.Format_ARGB32)
        image.setDevicePixelRatio(scale)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        sky = QLinearGradient(0, 0, w, h)
        sky.setColorAt(0, QColor("#1e1b4b"))
        sky.setColorAt(1, QColor("#020617"))
        p.fillRect(QRectF(0, 0, w, h), sky)
        (ax, ay), (bx, by) = DMG_ICONS["app"], DMG_ICONS["Applications"]
        start, end = QPointF(ax + 84, ay), QPointF(bx - 84, by)
        pen = QPen(QColor(255, 210, 122, 200), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        arc = QPainterPath(start)
        arc.quadTo(QPointF((start.x() + end.x()) / 2, ay - 34), end)
        p.drawPath(arc)
        head = QPainterPath(end)  # (the arrow's head, along the curve's last direction)
        head.lineTo(end + QPointF(-14, -10))
        head.moveTo(end)
        head.lineTo(end + QPointF(-14, 9))
        p.drawPath(head)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(DMG_LABEL_COLOR))
        label_w, label_h = DMG_LABEL
        for x, y in DMG_ICONS.values():
            label = QRectF(x - label_w / 2, y + DMG_LABEL_DOWN - label_h / 2, label_w, label_h)
            p.drawRoundedRect(label, label_h / 2, label_h / 2)
        p.setPen(QColor(242, 242, 244, 210))
        font = QFont("Helvetica Neue", 15)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.drawText(QRectF(0, h - 96, w, 28), Qt.AlignmentFlag.AlignCenter, f"Drag {NAME} into Applications")
        p.end()
        path = folder / ("background.png" if scale == 1 else "background@2x.png")
        image.save(str(path))
        paths.append(path)
    tiff = folder / "background.tiff"
    run("tiffutil", "-cathidpicheck", *paths, "-out", tiff)
    return tiff


def make_dmg(app: Path, identity: str) -> Path:
    """dist/Eclipse.dmg: Eclipse and an Applications shortcut, laid out over the background (dmgbuild writes the
    window's layout itself: nothing on your screen moves while it builds), then signed."""
    import dmgbuild  # (in the release venv: tools/release_python.py)
    dmg = DIST / f"{NAME}.dmg"
    dmg.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as scratch:
        settings = {
            "files": [str(app)], "symlinks": {"Applications": "/Applications"},
            "icon_locations": {app.name: DMG_ICONS["app"], "Applications": DMG_ICONS["Applications"]},
            "background": str(dmg_background(Path(scratch))), "window_rect": ((200, 160), DMG_SIZE),
            "icon_size": 128, "text_size": 13, "show_status_bar": False, "show_toolbar": False,
            "show_sidebar": False, "format": "ULFO", "filesystem": "APFS",
            "badge_icon": None, "default_view": "icon-view", "show_icon_preview": False,
        }
        dmgbuild.build_dmg(str(dmg), NAME, settings=settings)
    run("codesign", "--force", "--timestamp", "--sign", identity, dmg)
    return dmg


def notarize(path: Path, profile: str):
    print(f"Sending {path.name} to Apple for notarization (usually a few minutes)…")
    done = subprocess.run(["xcrun", "notarytool", "submit", str(path), "--keychain-profile", profile, "--wait"],
                          text=True)
    if done.returncode:
        raise SystemExit(f"Notarization failed: `xcrun notarytool log <id> --keychain-profile {profile}` says why")


def git(*args) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True,
                          env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"}).stdout.strip()


def publishable() -> str | None:
    """Why this checkout can't be published as a release, or None. A release is built from a commit that's on
    GitHub, so anyone can see exactly what code is in it."""
    if git("status", "--porcelain", "--untracked-files=no"):
        return "the checkout has changes that aren't committed"
    if loose := git("ls-files", "--others", "--exclude-standard", "--", "browser", "main.py"):
        return "these files aren't committed (git add them first): " + ", ".join(loose.split()[:5])
    head = git("rev-parse", "HEAD")
    git("fetch", "--quiet", "origin", "main")  # (what's on GitHub now, not what was last fetched)
    if not head or subprocess.run(["git", "merge-base", "--is-ancestor", head, "origin/main"], cwd=ROOT,
                                  capture_output=True).returncode != 0:
        # (on main, not just pushed: a feature branch published became every copy's update)
        return "the commit isn't on main on GitHub (merged and pushed)"
    return None


# CI: a release is only published once GitHub's checks on its commit have passed, on every system they run on (the
# Windows ones were red for a week, and 26.1.5.0 went out with them so). Still running, it waits for them.
WORKFLOWS = ROOT / ".github" / "workflows"
CI_WAIT_S = 45 * 60  # (the window tests take about 15 minutes; a queue on GitHub's side, or a part that's slow, can add more)
CI_POLL_S = 30


def ci_workflows() -> list[str]:
    """The names of the checks that run on every push (each workflow file's `name:`), but one marked
    "# release-check: no" (the Windows installer, until it's been tried)."""
    names = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        text = path.read_text()
        found = re.search(r"^name:\s*(.+?)\s*$", text, re.M)
        if found and not re.search(r"^#\s*release-check:\s*no\b", text, re.M):  # (one still being tried out)
            names.append(found.group(1).strip("\"'"))
    return names


def ci_runs(commit: str) -> list[dict] | None:
    """GitHub's runs of the checks on `commit`, newest first; None if they can't be read."""
    found = subprocess.run(["gh", "run", "list", "--commit", commit, "--limit", "50",
                            "--json", "workflowName,status,conclusion,url"], capture_output=True, text=True)
    if found.returncode != 0:
        return None
    try:
        return json.loads(found.stdout or "[]")
    except ValueError:
        return None


def ci_state(runs: list[dict] | None, expected: list[str]) -> tuple[str, str]:
    """("passed" | "running" | "failed", what to say) for a commit's checks: each workflow judged by its newest run
    (a re-run that passed counts)."""
    if runs is None:
        return "failed", "couldn't read the checks on GitHub (`gh run list`)"
    waiting, failed = [], []
    for name in expected:
        newest = next((r for r in runs if r.get("workflowName") == name), None)
        if newest is None or newest.get("status") != "completed":
            waiting.append(name)
        elif newest.get("conclusion") != "success":
            failed.append(f"{name} ({newest.get('conclusion')}: {newest.get('url')})")
    if failed:
        return "failed", "the checks failed on this commit: " + ", ".join(failed)
    if waiting:
        return "running", "waiting for the checks on this commit: " + ", ".join(waiting)
    return "passed", "the checks passed: " + ", ".join(expected)


def ci_problem(commit: str, wait: bool, sleep=time.sleep, clock=time.monotonic) -> str | None:
    """Why `commit` can't be published for its checks, or None once they've all passed. `wait`: while they're still
    running, wait for them (up to CI_WAIT_S); otherwise still running is fine for now (looked at again later)."""
    expected = ci_workflows()
    if not expected:
        return None
    started = clock()
    said = ""
    while True:
        state, why = ci_state(ci_runs(commit), expected)
        if state == "passed":
            print(why)
            return None
        if state == "failed" or not wait:
            return why if state == "failed" else None
        if clock() - started >= CI_WAIT_S:
            return why + f" (still not done after {CI_WAIT_S // 60} minutes)"
        if why != said:
            print(why + "…")
            said = why
        sleep(CI_POLL_S)


# The version people see: year . major release . week's release . release within the week (26.1.3.0, 26.1.3.1…).
# The latest is the newest release on GitHub named like that, so nothing needs editing before a release. (Updates
# don't go by it: they compare build numbers, the minute a release was built, in its tag release-<build>.)
VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)\.(\d+)$")
FIRST_MAJOR = 1  # (each year starts at YY.1.0.0)


def published_versions() -> list[tuple[int, int, int, int]]:
    """The versions of the releases on GitHub (their titles: "Eclipse 26.1.3.0"); [] if none are numbered yet."""
    found = subprocess.run(["gh", "release", "list", "--limit", "200", "--json", "name", "--jq", ".[].name"],
                           capture_output=True, text=True)
    if found.returncode != 0:  # (offline, or gh not signed in: guessing would number it as the year's first)
        raise SystemExit(f"Couldn't read the releases on GitHub to number this one: {found.stderr.strip()}")
    versions = []
    for title in found.stdout.splitlines():
        match = VERSION.match(title.removeprefix(NAME).strip())
        if match:
            versions.append(tuple(int(n) for n in match.groups()))
    return versions


def latest_tag_warning() -> str:
    """A warning when the latest release on GitHub isn't tagged release-<build>: copies already out there read their
    update's build number from that tag (release_update.py), so one renamed by hand offers nobody the update."""
    found = subprocess.run(["gh", "release", "view", "--json", "tagName", "--jq", ".tagName"],
                           capture_output=True, text=True)
    tag = found.stdout.strip()
    if found.returncode != 0 or not tag or tag.startswith("release-"):
        return ""
    return (f"Note: the latest release on GitHub is tagged \"{tag}\". Updates only find releases tagged "
            f"release-<build>: rename its title, but keep its tag (this release, tagged as it should be, puts it right).")


def next_version(kind: str, published: list, year: int | None = None) -> str:
    """The version for the next release: kind is "week" (the week's release: 26.1.3.0 → 26.1.4.0), "minor" (another
    in the same week: 26.1.3.0 → 26.1.3.1) or "major" (26.1.3.0 → 26.2.0.0). A new year starts again at YY.1.0.0, and
    so does the very first numbered release."""
    yy = (year or time.localtime().tm_year) % 100
    latest = max((v for v in published if v[0] == yy), default=None)
    if latest is None:
        return f"{yy}.{FIRST_MAJOR}.0.0"
    _, major, week, minor = latest
    if kind == "major":
        return f"{yy}.{major + 1}.0.0"
    if kind == "minor":
        return f"{yy}.{major}.{week}.{minor + 1}"
    return f"{yy}.{major}.{week + 1}.0"


WHATS_NEW = ROOT / "browser" / "whats_new.py"


def this_week(source: str) -> tuple[int, list[str]]:
    """(What's New's EDITION, the lines under its "## This week", each on one line and the maker's own left out)."""
    edition = re.search(r"^EDITION = (\d+)", source, re.M)
    notes = re.search(r'^NOTES = """(.*?)"""', source, re.M | re.S)
    lines = []
    if notes:
        section = re.search(r"^## This week\n(.*?)(?=^## |\Z)", notes.group(1), re.M | re.S)
        for line in (section.group(1) if section else "").splitlines():
            if line.startswith("- "):
                lines.append(line)
            elif line.startswith("  ") and lines:
                lines[-1] += " " + line.strip()  # (a wrapped line, back on the one it belongs to)
    return int(edition.group(1)) if edition else 0, [line for line in lines if not line.startswith("- [mine]")]


# Commits about the maker's own pieces (integrations only they use) stay out of the public notes
PRIVATE = re.compile(r"\b(hop|homebase)\b", re.IGNORECASE)


def release_notes() -> str:
    """What's changed since the last release: What's New's "This week" (once its edition has gone up since the last
    release, so last week's are never offered again), then the commit subjects. The update window shows the first
    few lines, so What's New's come first."""
    git("fetch", "--quiet", "--tags")  # (releases are tagged on GitHub: the latest isn't here otherwise)
    last = git("describe", "--tags", "--abbrev=0", "--match", "release-*")
    log = git("log", "--format=- %s", "-n", "30", f"{last}..HEAD" if last else "HEAD")
    log = "\n".join(line for line in log.splitlines() if not PRIVATE.search(line))
    edition, week = this_week(WHATS_NEW.read_text())
    before, _ = this_week(git("show", f"{last}:browser/whats_new.py") or "") if last else (0, [])
    if week and edition > before:
        return "\n".join(week) + ("\n\n### Changes\n" + log if log else "")
    return log or "- Small fixes"


def draft_of(tag: str) -> bool:
    """Whether GitHub has an unpublished draft of this release (gh makes one first, then uploads into it)."""
    found = subprocess.run(["gh", "release", "view", tag, "--json", "isDraft", "--jq", ".isDraft"],
                           capture_output=True, text=True)
    return found.returncode == 0 and found.stdout.strip() == "true"


def publish(archive: Path, build: str, version: str, dmg: Path | None = None, commit: str | None = None,
            minimum: str = ""):
    """The release on GitHub: the zip (what updates download) and the DMG (what people download)."""
    tag = f"release-{build}"
    commit = commit or git("rev-parse", "HEAD")  # (tagged at the commit it was built from)
    # (unseen on the page: an Eclipse on an older Mac is told, rather than offered one it can't open: release_update.py)
    told = release_notes() + (f"\n\n<!-- needs macOS {minimum} -->" if minimum else "")
    from sign_linux import pack
    files = [archive, *([dmg] if dmg and dmg.exists() else []), *pack(commit, build, version, DIST)]
    print(f"Publishing {tag} on GitHub…")
    if draft_of(tag):  # (an earlier try stopped partway, its upload cut off: that draft's finished, not doubled)
        print("Finishing the draft an earlier try left (uploading again)…")
        run("gh", "release", "upload", tag, *files, "--clobber")
        run("gh", "release", "edit", tag, "--draft=false", "--latest", "--tag", tag,
            "--target", commit, "--title", f"{NAME} {version}", "--notes", told)
    else:
        run("gh", "release", "create", tag, *files,
            "--target", commit, "--title", f"{NAME} {version}", "--notes", told)
    print(f"Published: every release copy of {NAME} will offer it within a day")


def differences(built: Path, source: Path) -> list[str]:
    """Eclipse's files (code and what it loads: scripts, styles…) that differ between an app's copy and a checkout,
    or are only in one. (Compiled .pyc files left out: the app has its own.)"""
    def code(root):
        files = [root / "main.py", *(p for p in (root / "browser").rglob("*") if p.is_file())]
        return {p.relative_to(root).as_posix(): p for p in files
                if p.exists() and p.suffix != ".pyc" and "__pycache__" not in p.parts and p.name != ".DS_Store"}
    ours, theirs = code(built), code(source)
    return sorted(name for name in ours.keys() | theirs.keys()
                  if name not in ours or name not in theirs or ours[name].read_bytes() != theirs[name].read_bytes())


def publish_built(ignore_ci=False):
    """The notarized release in dist/, published as it is: only when the commit has exactly its code."""
    app, archive = DIST / f"{NAME}.app", DIST / f"{NAME}.zip"
    if not app.exists() or not archive.exists():
        raise SystemExit("There's no release in dist/ yet: ./run.sh --release --notarize PROFILE")
    if subprocess.run(["xcrun", "stapler", "validate", str(app)], capture_output=True).returncode != 0:
        raise SystemExit("The release in dist/ isn't notarized: build it with --notarize PROFILE")
    if why := publishable():
        raise SystemExit(f"Can't publish: {why}")
    recorded = app / "Contents" / "Resources" / "app" / BUILT_FROM
    if not recorded.exists() or recorded.read_text() != git("rev-parse", "HEAD"):
        # (the Swift pages, the packages and the app's own setup too, which comparing the code below can't see)
        raise SystemExit("The release in dist/ wasn't built from this commit, all of it: "
                         "build it again with --notarize PROFILE --publish")
    if different := differences(app / "Contents" / "Resources" / "app", ROOT):
        raise SystemExit("The release in dist/ was built from different code than this commit (" +
                         ", ".join(different[:5]) + "): build it again with --notarize PROFILE --publish")
    if not ignore_ci and (why := ci_problem(git("rev-parse", "HEAD"), wait=True)):
        raise SystemExit(f"Can't publish: {why} (--ignore-ci publishes anyway)")
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    dmg = DIST / f"{NAME}.dmg"
    if dmg.exists() and subprocess.run(["xcrun", "stapler", "validate", str(dmg)], capture_output=True).returncode:
        raise SystemExit("The DMG in dist/ isn't notarized: build it again with --notarize PROFILE")
    publish(archive, info["CFBundleVersion"], info["CFBundleShortVersionString"], dmg,
            minimum=info.get("LSMinimumSystemVersion", ""))


BUILT_FROM = "built-from.txt"  # (in the app's code folder: the commit it was built from, and whether that was all)


def built_from_here() -> str:
    """The commit checked out, and "+changes" if the checkout has anything not in it (what a build copies in is
    the files as they are, not the commit)."""
    changed = git("status", "--porcelain", "--untracked-files=no") or \
        git("ls-files", "--others", "--exclude-standard", "--", "browser", "main.py", "native", "tools")
    return git("rev-parse", "HEAD") + ("+changes" if changed else "")


def assemble(app: Path, version: str, build: str) -> str:
    """The app put together at `app`, unsigned, and checked: every module imports and a window opens on its own
    Python and Qt, and it opens with its own launcher and stays open. Returns the oldest macOS it runs on."""
    shutil.rmtree(app, ignore_errors=True)
    contents = app / "Contents"
    for folder in ("MacOS", "Frameworks", "Resources"):
        (contents / folder).mkdir(parents=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps({**build_app.info_plist(),
                                                          "CFBundleShortVersionString": version,
                                                          "CFBundleVersion": build}))
    print("Copying Python, Qt and Eclipse in…")
    copy_python(contents)
    copy_packages(contents)
    built_from = built_from_here()
    copy_app(contents)
    if built_from_here() != built_from:
        raise SystemExit("The checkout changed while Eclipse was being copied in: build it again")
    (contents / "Resources" / "app" / BUILT_FROM).write_text(built_from)
    for link in [p for p in app.rglob("*") if p.is_symlink() and not p.exists()]:
        link.unlink()  # (a link to something left out: the signature can't seal what isn't there)
    print("Bringing in the libraries they need…")
    thin(contents)
    bring_in_libraries(contents)
    compile_launcher(contents)
    build_app.make_icon(contents / "Resources" / "AppIcon.icns")
    build_app.write_scripting(contents / "Resources")
    print("Checking it runs (offscreen: no windows)…")
    check_runs(contents)
    print("Compiling the Python ahead of time…")
    precompile(contents)
    minimum = minimum_macos(contents)
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    (contents / "Info.plist").write_bytes(plistlib.dumps({**info, "LSMinimumSystemVersion": minimum}))
    print(f"Opening it as people do (offscreen, a throwaway profile, {LAUNCH_SECONDS} seconds)…")
    sign_all(app, "-")  # (Apple silicon runs nothing unsigned: signed for this Mac, until it's really signed)
    check_launches(app)
    return minimum


def rehearse(kind="week") -> Path:
    """A release put together and checked as a real one is, in dist/rehearsal, but not signed, notarized or put on
    GitHub: run before releasing, it finds what would stop the app opening on other Macs (26.1.3.0 left out a part of
    Qt the window needed, and quit as soon as it was opened) on this one instead."""
    try:
        version = next_version(kind, published_versions())
    except Exception:  # (offline: the version's only for show here)
        version = "rehearsal"
    app = DIST / "rehearsal" / f"{NAME}.app"
    print(f"Rehearsing {NAME} {version}: nothing's signed or published")
    minimum = assemble(app, version, time.strftime("%Y%m%d%H%M"))
    size = sum(f.stat().st_size for f in app.rglob("*") if f.is_file() and not f.is_symlink()) // 1_000_000
    print(f"\nThe release would open: {app} ({size} MB, macOS {minimum} or later). Release with:\n"
          f"  ./run.sh --release --notarize eclipse-notary --publish")
    return app


def release(identity: str, notary_profile: str | None, install: bool, publishing=False, kind="week",
            ignore_ci=False) -> Path:
    if identity.startswith(("-", "Apple Development")) or not identity:
        raise SystemExit("A release needs the Developer ID Application certificate (none of the team's is here)")
    if publishing and (why := publishable()):
        raise SystemExit(f"Can't publish: {why}")
    head = git("rev-parse", "HEAD")
    # (a check that's failed already: said now, not after ten minutes of signing and notarizing; one still running
    # is waited for before publishing, below)
    if publishing and not ignore_ci and (why := ci_problem(head, wait=False)):
        raise SystemExit(f"Can't publish: {why} (--ignore-ci publishes anyway)")
    # The version people see (26.1.3.0), and the build number updates compare (the minute it was built)
    version, build = next_version(kind, published_versions()), time.strftime("%Y%m%d%H%M")
    print(f"{NAME} {version} (build {build})")
    if warning := latest_tag_warning():
        print(warning)
    app = DIST / f"{NAME}.app"
    minimum = assemble(app, version, build)
    print("Signing every piece (a few minutes: each one gets Apple's timestamp)…")
    sign_all(app, identity)
    size = sum(f.stat().st_size for f in app.rglob("*") if f.is_file() and not f.is_symlink()) // 1_000_000
    print(f"Signed: {app} ({size} MB)")
    # Opened again, as signed: the check before was on this Mac's own signature, which macOS's stricter rules for a
    # real one (the hardened runtime: which libraries may load, what the app may do) don't apply to
    print("Opening it again, signed as it ships…")
    check_launches(app)
    print("Making the DMG…")
    dmg = make_dmg(app, identity)
    if notary_profile:
        # One round with Apple: the DMG, whose ticket covers the app inside it too
        notarize(dmg, notary_profile)
        run("xcrun", "stapler", "staple", dmg)
        run("xcrun", "stapler", "staple", app)
        print("Notarized and stapled")
    archive = DIST / f"{NAME}.zip"  # (what updates download: the stapled app)
    archive.unlink(missing_ok=True)
    run("ditto", "-c", "-k", "--keepParent", app, archive)
    if install:
        if APP.exists():
            existing = plistlib.loads((APP / "Contents" / "Info.plist").read_bytes()).get("CFBundleIdentifier")
            if existing not in build_app.OURS:
                raise SystemExit(f"{APP} isn't {NAME}; not touching it")
            shutil.rmtree(APP)
        run("ditto", app, APP)
        subprocess.run([build_app.LSREGISTER, "-f", str(APP)], check=False)
        print(f"Installed {APP}")
    if publishing:
        # (still what it was built from: a commit or an edit since, while it was signed and notarized, and the
        # release would be tagged at code it doesn't have)
        if (why := publishable()) or git("rev-parse", "HEAD") != head or \
                (app / "Contents" / "Resources" / "app" / BUILT_FROM).read_text() != head:
            raise SystemExit(f"Can't publish: {why or 'the checkout changed while it was being built'} "
                             "(the release in dist/ is kept: build it again)")
        if not ignore_ci and (why := ci_problem(head, wait=True)):
            raise SystemExit(f"Can't publish: {why} (the release in dist/ is kept: once they pass, "
                             "./run.sh --release --publish-built, or --ignore-ci to publish anyway)")
        publish(archive, build, version, dmg, head, minimum)
    print(f"\nShare {dmg}: it opens on Macs with Apple silicon and macOS {minimum} or later.")
    return app


def main():
    parser = argparse.ArgumentParser(description=f"Build the release {NAME}.app")
    parser.add_argument("--sign", metavar="IDENTITY",
                        help="default: the team's Developer ID Application certificate")
    parser.add_argument("--notarize", metavar="PROFILE", help="notarytool keychain profile")
    parser.add_argument("--install", action="store_true", help="put it in /Applications too")
    parser.add_argument("--publish", action="store_true", help="put it on GitHub as a release (needs --notarize)")
    parser.add_argument("--publish-built", action="store_true",
                        help="put the notarized release already in dist/ on GitHub, without building it again")
    bump = parser.add_mutually_exclusive_group()
    bump.add_argument("--minor", dest="kind", action="store_const", const="minor",
                      help="another release in the same week (26.1.3.0 → 26.1.3.1)")
    bump.add_argument("--major", dest="kind", action="store_const", const="major",
                      help="a major release (26.1.3.0 → 26.2.0.0); the default is the week's (26.1.3.0 → 26.1.4.0)")
    parser.add_argument("--next-version", action="store_true", help="just say what the next version would be")
    parser.add_argument("--rehearse", action="store_true",
                        help="put the release together and check it opens, without signing or publishing it")
    parser.add_argument("--notes", action="store_true", help="just show the next release's notes")
    parser.add_argument("--ignore-ci", action="store_true",
                        help="publish even if GitHub's checks on the commit failed or haven't finished")
    parser.set_defaults(kind="week")
    args = parser.parse_args()
    if args.notes:
        print(release_notes())
        return
    if args.next_version:
        published = published_versions()
        latest = ".".join(map(str, max(published))) if published else "none yet"
        print(f"Latest: {latest}. Next: {next_version(args.kind, published)} ({args.kind})")
        if warning := latest_tag_warning():
            print(warning)
        return
    if args.publish_built:
        publish_built(args.ignore_ci)
        return
    if args.rehearse:
        rehearse(args.kind)
        return
    if args.publish and not args.notarize:
        parser.error("--publish needs --notarize: a release has to open on other Macs")
    identity = args.sign
    if identity is None:
        best = build_app.team_identity()
        identity = best[0] if best and best[1].startswith("Developer ID Application") else ""
        if best:
            print(f"Signing with {best[1]}")
    release(identity, args.notarize, args.install, args.publish, args.kind, args.ignore_ci)


if __name__ == "__main__":
    main()

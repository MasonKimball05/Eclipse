# The Windows installer (tools/release_windows.py): built and tried on GitHub's Windows machine after every push.
# These are the parts that can be checked anywhere: what goes in, the installer's script, the icon, and an
# installed copy knowing it's one.

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import release_windows  # noqa: E402

from browser import self_update, windows_system  # noqa: E402


def test_it_carries_what_requirements_txt_needs_and_nothing_only_for_testing():
    names = release_windows.required(platform="darwin")  # (tzdata, Windows' only, may not be here)
    for name in ("pyqt6", "pyqt6-qt6", "pyqt6-webengine", "pyqt6-webengine-qt6", "pyqt6-sip", "qtawesome", "qtpy",
                 "cryptography", "cffi", "pycparser"):
        assert name in names, name
    assert "pytest" not in names
    assert set(release_windows.release.QT_MODULES) >= {"QtWebEngineWidgets", "QtQuickWidgets"}


def test_each_package_is_copied_from_its_own_list_of_files(tmp_path):
    release_windows.copy_packages(tmp_path, ["qtawesome"])
    copied = tmp_path / "packages" / "qtawesome"
    assert (copied / "__init__.py").exists() and (copied / "fonts").is_dir()
    assert not list(tmp_path.rglob("*.pyc")) and not list(tmp_path.rglob("__pycache__"))


def test_the_icon_holds_each_size_windows_asks_for():
    pictures = [(16, b"\x89PNG16"), (256, b"\x89PNG256")]
    made = release_windows.ico(pictures)
    assert made[:6] == b"\0\0\1\0\2\0"  # (an icon, of two pictures)
    first, second = made[6:22], made[22:38]
    assert first[0] == 16 and second[0] == 0  # (0: 256)
    offset = int.from_bytes(second[12:16], "little")
    assert made[offset:offset + 7] == b"\x89PNG256" and int.from_bytes(second[8:12], "little") == 7


def test_the_installer_is_for_everyone_lists_eclipse_as_a_browser_and_is_always_the_same_app():
    script = release_windows.inno_script(Path(r"C:\build\Eclipse"), "build 12 (abc1234)", "0.0.0.12",
                                         Path(r"C:\build\Eclipse-Setup.exe"))
    assert "AppId={{6F1C7E4A-3B2D-4C8E-9A51-E0C1B5D7A942}" in script  # (Inno's {{: one brace, escaped)
    assert "PrivilegesRequired=admin" in script and r"DefaultDirName={autopf}\Eclipse" in script
    assert r'Source: "C:\build\Eclipse\*"; DestDir: "{app}"' in script
    assert r'ValueData: """{app}\Eclipse.exe"" ""%1"""' in script  # (a link opened: "…\Eclipse.exe" "%1")
    assert 'ValueName: "https"; ValueData: "EclipseHTML"' in script and "FileAssociations" not in script
    assert r'Name: "{autoprograms}\Eclipse"; Filename: "{app}\Eclipse.exe"' in script
    assert "OutputBaseFilename=Eclipse-Setup" in script
    assert r'Type: filesandordirs; Name: "{app}\app"' in script  # (an update: no module left from before)


def test_a_build_says_which_it_is():
    shown, numeric, line = release_windows.versions("70000", "1a2b3c4d5e")
    assert shown == "build 70000 (1a2b3c4)" and numeric == "0.0.1.4464"
    assert line == "Eclipse for Windows, build 70000 (1a2b3c4)"


def test_an_installed_copy_starts_itself_and_links_with_eclipse_exe(monkeypatch, tmp_path):
    exe = tmp_path / "Eclipse.exe"
    monkeypatch.setattr(sys, "executable", str(exe))
    assert windows_system.installed_exe() == exe
    assert windows_system.launch_command() == f'"{exe}" "%1"'  # (not main.py again: it runs that itself)
    assert self_update.relaunch_command() == [str(exe)]
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))
    assert windows_system.installed_exe() is None


def test_an_installed_copy_shows_its_build(monkeypatch, tmp_path):
    from browser import feedback
    monkeypatch.setattr(self_update, "REPO", tmp_path)
    assert self_update.installed_build() is None
    (tmp_path / "BUILD").write_text("Eclipse for Windows, build 12 (abc1234)\n", encoding="utf-8")
    assert self_update.this_version() == "Eclipse for Windows, build 12 (abc1234)"
    monkeypatch.setattr(feedback.verified, "app_bundle", lambda *a: None)
    assert feedback.version() == "Eclipse for Windows, build 12 (abc1234)"


def test_releases_dont_wait_for_the_installer_while_its_being_tried():
    from release import ci_workflows
    assert "Windows installer" not in ci_workflows() and {"macOS", "Windows"} <= set(ci_workflows())

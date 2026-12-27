"""Eclipse on Linux: it opens only where web pages can be kept in Chromium's sandbox."""

import subprocess
import sys
from pathlib import Path, PurePosixPath

import pytest

from browser import linux_system

ROOT = Path(__file__).resolve().parents[1]


def test_other_systems_are_never_asked(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("asked"))
    assert linux_system.sandbox_works() and linux_system.may_open()


@pytest.mark.parametrize("code, works", [(0, True), (1, False)])
def test_it_opens_only_with_the_sandbox(monkeypatch, code, works):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv(linux_system.TESTING, raising=False)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, code))
    assert linux_system.may_open() is works


def test_not_knowing_counts_as_no(monkeypatch):
    def broken(*a, **k):
        raise OSError
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv(linux_system.TESTING, raising=False)
    monkeypatch.setattr(subprocess, "run", broken)
    assert not linux_system.may_open()


def test_only_a_throwaway_profile_can_do_without(monkeypatch, tmp_path):
    monkeypatch.setattr(linux_system, "sandbox_works", lambda: False)
    monkeypatch.setenv(linux_system.TESTING, "1")
    monkeypatch.setenv("ECLIPSE_DATA_DIR", str(tmp_path))
    assert linux_system.may_open()
    monkeypatch.delenv("ECLIPSE_DATA_DIR")
    assert not linux_system.may_open()


@pytest.mark.skipif(sys.platform == "win32", reason="a shell script")
def test_the_rule_names_eclipses_own_python_and_nothing_wider():
    said = subprocess.run(["bash", str(ROOT / "run-linux.sh"), "--rule"], capture_output=True, text=True)
    if said.returncode:
        pytest.skip(said.stderr)  # (a Mac's readlink before macOS 12.3 has no -f)
    attached = next(line for line in said.stdout.splitlines() if line.startswith("profile "))
    assert f'"{ROOT}/.venv/' in attached and "/usr/bin" not in said.stdout and "  userns," in said.stdout


def test_x11_where_its_there(monkeypatch):
    """Wayland doesn't let a window be put somewhere, or kept on top: Moons need both."""
    monkeypatch.setattr(linux_system.sys, "platform", "linux")
    monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    monkeypatch.setenv("DISPLAY", ":0")
    here = []
    monkeypatch.setattr(linux_system.ctypes, "CDLL", lambda name: here.append(name))
    linux_system.choose_display()
    assert linux_system.os.environ.pop("QT_QPA_PLATFORM") == "xcb" and len(here) == 4

    def missing(name):
        raise OSError(name)
    monkeypatch.setattr(linux_system.ctypes, "CDLL", missing)
    linux_system.choose_display()
    assert "QT_QPA_PLATFORM" not in linux_system.os.environ
    monkeypatch.setattr(linux_system.ctypes, "CDLL", lambda name: None)
    monkeypatch.delenv("DISPLAY")
    linux_system.choose_display()
    assert "QT_QPA_PLATFORM" not in linux_system.os.environ
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setenv("QT_QPA_PLATFORM", "wayland")  # (you said which)
    linux_system.choose_display()
    assert linux_system.os.environ["QT_QPA_PLATFORM"] == "wayland"


# --- One of the desktop's apps ---

def test_its_entry_says_how_to_start_it():
    entry = linux_system.desktop_entry(PurePosixPath("/home/me/My $Apps/100%/run-linux.sh"))
    lines = dict(line.split("=", 1) for line in entry.splitlines()[1:])
    assert lines["Exec"] == '"/home/me/My \\\\$Apps/100%%/run-linux.sh" %U'
    assert lines["Icon"] == linux_system.APP_ID and lines["StartupWMClass"] == "Eclipse"
    assert "x-scheme-handler/https;" in lines["MimeType"]


def test_added_and_taken_out_again(qapp, monkeypatch, tmp_path):
    ran = []
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(subprocess, "run", lambda words, **k: ran.append(words[0]) or subprocess.CompletedProcess(words, 0))
    entry = linux_system.add_to_apps()
    assert entry.read_text().startswith("[Desktop Entry]") and len(list(tmp_path.rglob("*.png"))) == 1
    assert ran == ["update-desktop-database"]  # (what opens your links is left alone)
    linux_system.remove_from_apps()
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_the_default_browser_only_when_asked(qapp, monkeypatch, tmp_path):
    ran = []
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(subprocess, "run", lambda words, **k: ran.append(words) or subprocess.CompletedProcess(words, 0))
    assert linux_system.set_default_browser()
    assert ran[-1] == ["xdg-settings", "set", "default-web-browser", f"{linux_system.APP_ID}.desktop"]

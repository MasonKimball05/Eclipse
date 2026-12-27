"""Increase Contrast (macOS), Windows' contrast themes, GNOME's High Contrast: followed, and at once."""
import os
import sys

import pytest
from PyQt6.QtGui import QColor, QGuiApplication

from live_helpers import open_page, pause, wait_until

SHOTS = os.environ.get("OUT")


@pytest.fixture
def asked(window, monkeypatch):
    """Turns it on or off, as the computer's own setting would."""
    from browser import theme

    def ask(on):
        monkeypatch.setattr(theme, "_contrast", on)
        hints = QGuiApplication.styleHints().accessibility()
        hints.contrastPreferenceChanged.emit(hints.contrastPreference())
    ask(False)
    yield ask
    ask(False)


def _shot(window, name):
    if not SHOTS:
        return
    pause(0.6)
    if sys.platform != "darwin":
        window.grab().save(f"{SHOTS}/{name}.png")
        return
    import ctypes
    import subprocess
    from browser import macos
    there = macos._send(ctypes.c_void_p(int(window.winId())), "window")
    number = macos._send(ctypes.c_void_p(there), "windowNumber", restype=ctypes.c_long)
    subprocess.run(["screencapture", "-x", "-o", "-l", str(number), f"{SHOTS}/{name}.png"], check=False)


def test_the_window_follows_it_without_a_restart(window, site, asked):
    from browser.theme import contrast
    open_page(window, f"{site}/article.html")
    before = window.styleSheet()
    _shot(window, "before")
    asked(True)
    assert window.styleSheet() != before
    theme = window.theme
    assert theme.text in (QColor("#ffffff"), QColor("#000000"))
    assert min(contrast(theme.text, stop) for stop in theme.stops) >= 7
    _shot(window, "after")
    asked(False)
    assert window.styleSheet() == before


@pytest.mark.skipif(sys.platform != "darwin", reason="the native sidebar is the Mac's")
def test_the_native_sidebar_follows_it(window, site, asked, monkeypatch):
    from browser import native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("needs the native pages built")
    window.sidebar.use_native(True)
    assert wait_until(lambda: window.sidebar.native is not None, 3)
    try:
        open_page(window, f"{site}/article.html")
        looks = lambda: [space["colors"]["contrast"] for space in window.sidebar.native.page.state()["spaces"]]  # noqa: E731
        assert not any(looks())
        _shot(window, "native_before")
        asked(True)
        assert wait_until(lambda: all(looks()), 2)
        _shot(window, "native_after")
    finally:
        window.sidebar.use_native(False)


def test_less_motion_is_heard_of_at_once(window, monkeypatch):
    from browser import motion
    monkeypatch.setattr(motion, "_reduce_motion", lambda: True)
    monkeypatch.setattr(motion, "_reduced", False)
    monkeypatch.setattr(motion, "saving", False)
    assert not motion.reduced()
    hints = QGuiApplication.styleHints().accessibility()
    hints.motionPreferenceChanged.emit(hints.motionPreference())
    assert motion.reduced()

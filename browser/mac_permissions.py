# What macOS asks you before Eclipse can use it: the camera, the microphone, your location, recording the screen. Each
# is macOS's own question, asked once; after that it's only changed in System Settings. With it allowed, websites
# still each have to ask you (permissions.py): this only lets Eclipse pass them what you say yes to.
#
# Nothing here asks by itself: ask() is for a button you've clicked (the welcome's).

import ctypes
import ctypes.util
import sys

from PyQt6.QtCore import QCoreApplication, Qt, QUrl
from PyQt6.QtGui import QDesktopServices

from . import macos

ALLOWED, DENIED, NOT_ASKED = "allowed", "denied", "not asked"

# kind: (icon, name, what it's for, System Settings' pane)
KINDS = {
    "camera": ("ph.video-camera", "Camera", "Video calls", "Privacy_Camera"),
    "microphone": ("ph.microphone", "Microphone", "Calls and voice recording", "Privacy_Microphone"),
    "location": ("ph.map-pin", "Location", "Maps, weather and stores near you", "Privacy_LocationServices"),
    "screen": ("ph.monitor-play", "Screen Recording", "Sharing your screen in a call", "Privacy_ScreenCapture"),
}


def _qt(kind):
    from PyQt6 import QtCore  # (here: off a Mac this module's loaded too, and none of it used)
    return getattr(QtCore, {"camera": "QCameraPermission", "microphone": "QMicrophonePermission",
                            "location": "QLocationPermission"}[kind])()


def available() -> bool:
    return sys.platform == "darwin"


def can_ask() -> bool:
    """Only the built app: run from a terminal, macOS would ask about the terminal instead."""
    return available() and macos.is_built_app()


def _screen(function: str) -> bool:
    try:
        ask = getattr(ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreGraphics")), function)
    except (OSError, AttributeError, TypeError):
        return False
    ask.restype, ask.argtypes = ctypes.c_bool, ()
    return bool(ask())


def status(kind: str) -> str:
    """ALLOWED, DENIED or NOT_ASKED, asking nothing. (For the screen macOS only says whether it's allowed.)"""
    if kind == "screen":
        return ALLOWED if _screen("CGPreflightScreenCaptureAccess") else NOT_ASKED
    now = QCoreApplication.instance().checkPermission(_qt(kind))
    return {Qt.PermissionStatus.Granted: ALLOWED, Qt.PermissionStatus.Denied: DENIED}.get(now, NOT_ASKED)


def ask(kind: str, done):
    """macOS's question; done() once it's answered (for the screen, as soon as it's up: the answer's given in
    System Settings)."""
    if kind == "screen":
        _screen("CGRequestScreenCaptureAccess")
        done()
        return
    QCoreApplication.instance().requestPermission(_qt(kind), lambda _answer: done())


def open_settings(kind: str):
    QDesktopServices.openUrl(QUrl("x-apple.systempreferences:com.apple.preference.security?" + KINDS[kind][3]))

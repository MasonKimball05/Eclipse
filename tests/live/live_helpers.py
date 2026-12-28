# Helpers for the live tests: waiting on Qt without blocking it.

import ctypes
import os
import sys
import time

from PyQt6 import sip
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtWidgets import QApplication


def _rest(seconds):
    """A moment's wait with the Mac's own run loop going, as it always is in the app. What's left for the main queue (a
    native sheet closing, SwiftUI drawing again) waits for that: on macOS 26, going round Qt's events alone let some of
    it wait for seconds, or till a loop ran."""
    if sys.platform != "darwin":
        time.sleep(seconds)
        return
    end = time.monotonic() + seconds
    _core.CFRunLoopRunInMode(_default_mode, seconds, False)
    if (left := end - time.monotonic()) > 0:  # (nothing to wait on: it comes straight back)
        time.sleep(left)


if sys.platform == "darwin":
    _core = ctypes.PyDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")  # (Python's lock kept, as Qt's callbacks take it)
    _core.CFRunLoopRunInMode.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_bool]
    _core.CFRunLoopRunInMode.restype = ctypes.c_int32
    _default_mode = ctypes.c_void_p.in_dll(_core, "kCFRunLoopDefaultMode")


def at_most(took, limit):
    """Whether something was as quick as it has to be: said on a Mac you're at. GitHub's are virtual, shared and several
    times slower from one minute to the next: what's done is tested there, how fast it goes isn't."""
    return took < limit or os.environ.get("GITHUB_ACTIONS") == "true"


def wait_until(condition, timeout=10.0, step=0.02):
    """Let Qt run until condition() is true; returns its last value (falsy on timeout)."""
    end = time.monotonic() + timeout
    while True:
        QApplication.processEvents()
        value = condition()
        if value or time.monotonic() > end:
            return value
        _rest(step)


def out_of_sight(widget):
    """Not showing, or deleted already: what's done with goes for good as soon as the loop runs, as in the app."""
    return sip.isdeleted(widget) or not widget.isVisible()


def pause(seconds):
    wait_until(lambda: False, seconds)


def steady(read, timeout=3.0, settle=0.15):
    """Let Qt run until read() stops changing (animations done), and return it."""
    last, since = read(), time.monotonic()
    end = since + timeout
    while time.monotonic() < end:
        QApplication.processEvents()
        _rest(0.02)
        now = read()
        if now != last:
            last, since = now, time.monotonic()
        elif time.monotonic() - since >= settle:
            break
    return last


def run_js(view, source, world=1, timeout=10.0):
    """The result of `source` in the page (in the isolated world by default)."""
    box = {}
    view.page().runJavaScript(source, world, lambda result: box.setdefault("result", result))
    wait_until(lambda: "result" in box, timeout)
    return box.get("result")


def needs_a_camera(view):
    """Skips the test on a computer with no camera (GitHub's): a page there is told so, and nobody's asked."""
    import pytest
    run_js(view, "navigator.mediaDevices.enumerateDevices().then(all => { window.cameras = all.filter(d => d.kind === 'videoinput').length; }); 1")
    if wait_until(lambda: run_js(view, "window.cameras") is not None, 5) and run_js(view, "window.cameras") == 0:
        pytest.skip("no camera to ask for")


def loaded(view, timeout=15.0):
    """Wait for the page in `view` to finish loading."""
    state = {"done": False}
    view.loadFinished.connect(lambda _ok: state.update(done=True))
    return wait_until(lambda: state["done"] or (not view.page().isLoading() and view.url().isValid()
                                                 and run_js(view, "document.readyState", 1, 2) == "complete"),
                      timeout)


def open_page(window, url, timeout=15.0, wait=True):
    tab = window.open_url(url)
    assert not wait or loaded(tab.view, timeout), f"{url} didn't load"
    return tab


# A trackpad swipe sideways over a page: scroll phases, as macOS sends them (end=False: fingers still down)
def swipe(view, dx, at=QPoint(600, 450), end=True, during=None):
    target = view.focusProxy()
    phases = [(0, Qt.ScrollPhase.ScrollBegin)] + [(dx / 12, Qt.ScrollPhase.ScrollUpdate)] * 12
    for i, (step, phase) in enumerate(phases):
        QApplication.sendEvent(target, QWheelEvent(QPointF(at), QPointF(target.mapToGlobal(at)), QPoint(int(step), 0),
                                                   QPoint(int(step) * 4, 0), Qt.MouseButton.NoButton,
                                                   Qt.KeyboardModifier.NoModifier, phase, False))
        pause(0.016)
        if during and i == 8:
            during()
    pause(0.3)
    if not end:
        return
    lift(view, at)


def lift(view, at=QPoint(600, 450)):
    target = view.focusProxy()
    QApplication.sendEvent(target, QWheelEvent(QPointF(at), QPointF(target.mapToGlobal(at)), QPoint(0, 0),
                                               QPoint(0, 0), Qt.MouseButton.NoButton,
                                               Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollEnd, False))

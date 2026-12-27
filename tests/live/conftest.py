# Live tests drive the real browser window (it shows while they run) against pages served from
# tests/live/site.
# Run them with:  ./run.sh --live-tests   (or: python -m pytest tests/live --live)

import functools
import http.server
import math
import os
import ssl
import subprocess
import struct
import sys
import threading
import wave
from pathlib import Path

import pytest

from footprint import footprint_gb
from live_helpers import pause, wait_until  # noqa: F401

TONE_LEVEL = 20  # (of 32,767: the test tone's loudness, see site())
MEMORY_CAP_GB = float(os.environ.get("ECLIPSE_TEST_MEMORY_GB", 4))  # the run stops if the tests use more than this

# The Qt pages, unless a test asks for the native ones (monkeypatch.setenv("ECLIPSE_NATIVE", "1")): most tests read
# a window's Qt widgets
os.environ.setdefault("ECLIPSE_NATIVE", "0")

# (with no camera there, Chromium turns a page away before Eclipse hears of it, so nothing about being asked could be
# tested: a pretend one. The question is still asked, and still refused unless a test allows it)
if sys.platform == "linux" and not list(Path("/dev").glob("video*")):
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = \
        f'{os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")} --use-fake-device-for-media-stream'.strip()

SITE = Path(__file__).parent / "site"
_site_root = [""]  # where `site` copied the pages


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def _keep_out_of_the_way(widget=None):
    """The live tests mustn't take over the screen while you work: the test app can't become the
    active app (no Dock icon, no focus taken), and its windows go behind everything else."""
    import ctypes
    from browser import macos
    if not macos._cocoa():
        return
    app = macos._send(macos._objc.objc_getClass(b"NSApplication"), "sharedApplication")
    macos._send(app, "setActivationPolicy:", 2, restype=ctypes.c_bool, argtypes=(ctypes.c_long,))  # prohibited
    if widget is not None:
        try:
            if not widget.isWindow() or widget.windowHandle() is None:
                return
        except RuntimeError:
            return  # (closed again already)
        window = macos._send(ctypes.c_void_p(int(widget.winId())), "window")
        if window:
            macos._send(window, "orderBack:", None, restype=None, argtypes=(ctypes.c_void_p,))


_never_in_front = []  # (what stands in for AppKit's methods: kept, as Objective-C doesn't)


def _never_come_forward():
    """No window of the test app goes in front of another app's, whatever asks: a Moon or a pinned window rising above
    every app, one that's raised or made active later on. AppKit's own ways to bring one forward put it at the back
    instead, and a floating level is only remembered (for macos.window_level)."""
    import ctypes
    from browser import macos
    if not macos._cocoa() or _never_in_front:
        return
    objc, send, pointer, whole = macos._objc, macos._send, ctypes.c_void_p, ctypes.c_long
    kind = objc.objc_getClass(b"NSWindow")
    objc.class_getInstanceMethod.restype = objc.method_setImplementation.restype = pointer
    objc.class_getInstanceMethod.argtypes = [pointer, pointer]
    objc.method_setImplementation.argtypes = [pointer, pointer]
    levels = {}  # {window: the level it asked for}

    def instead(name, result, arguments, does):
        """`does` in place of NSWindow's `name`; the original is returned."""
        shape = ctypes.CFUNCTYPE(result, pointer, pointer, *arguments)
        method = objc.class_getInstanceMethod(kind, objc.sel_registerName(name))
        held = shape(does)
        _never_in_front.append(held)
        return shape(objc.method_setImplementation(method, ctypes.cast(held, pointer)))

    def to_the_back(window):
        order(window, objc.sel_registerName(b"orderWindow:relativeTo:"), -1, 0)

    def ordered(window, _name, place, other):
        order(window, _name, place if place == 0 else -1, 0)  # (0: taken off the screen)

    def leveled(window, _name, level):
        levels[window] = level
        set_level(window, _name, 0)
    order = instead(b"orderWindow:relativeTo:", None, (whole, whole), ordered)
    set_level = instead(b"setLevel:", None, (whole,), leveled)
    # (told only to the tests: AppKit asks a window its own level as it's ordered, and would put it back up there)
    macos.window_level = lambda widget: levels.get(send(pointer(int(widget.window().winId())), "window"), 0)
    instead(b"orderFront:", None, (pointer,), lambda window, _name, _sender: to_the_back(window))
    instead(b"orderFrontRegardless", None, (), lambda window, _name: to_the_back(window))

    def key_and_front(window, _name, _sender):
        send(window, "makeKeyWindow", restype=None)
        to_the_back(window)
    instead(b"makeKeyAndOrderFront:", None, (pointer,), key_and_front)


def pytest_runtest_logfinish(nodeid, location):
    # A cap, so a run can never take the whole Mac with it (14 GB once, with other apps open): over it, the run
    # stops, saying which test it got to. ECLIPSE_TEST_MEMORY_GB=8 (say) raises it
    used = footprint_gb(os.getpid())
    if used > MEMORY_CAP_GB:
        pytest.exit(f"The live tests stopped: they were using {used:.1f} GB, over the {MEMORY_CAP_GB:g} GB cap, "
                    f"after {nodeid}", returncode=3)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """A test failed with native pages open: whether they'd have gone given longer, or only in a running event loop (the
    app has one; the tests go round theirs by hand). Only said, for a Mac you're not at: it still failed."""
    report = (yield).get_result()
    if call.when != "call" or not report.failed:
        return
    from PyQt6.QtCore import QEventLoop, QTimer
    from browser import native
    opened = sorted(native._pages)
    if not opened:
        return
    pause(3)
    later, loop = sorted(native._pages), QEventLoop()
    QTimer.singleShot(1000, loop.quit)
    loop.exec()
    report.sections.append(("Native pages", f"open as it failed: {opened}; 3 s later: {later}; after a running loop: {sorted(native._pages)}"))


_slot_errors = []  # errors raised in Qt's callbacks (timers, signals) during the test running now


def _slot_error(kind, value, trace):
    """sys.excepthook for errors in Qt's callbacks. Without one, PyQt aborts the whole run on the first."""
    if kind is RuntimeError and "has been deleted" in str(value):
        return  # (a timer of a window a finished test closed, firing late: that window's gone, as it should be)
    import traceback
    traceback.print_exception(kind, value, trace)
    _slot_errors.append(f"{kind.__name__}: {value}")


@pytest.fixture(scope="session", autouse=True)
def slot_errors_fail_their_test():
    sys.excepthook = _slot_error
    yield
    sys.excepthook = sys.__excepthook__


@pytest.fixture(autouse=True)
def macos_lets_go():
    """What macOS keeps until it's told a stretch of work is over (its autorelease pool): the app's event loop says so
    all the time, the tests never did, and each test's closed windows stayed in memory (45 MB a test)."""
    if sys.platform != "darwin":
        yield
        return
    import ctypes
    objc = ctypes.CDLL("/usr/lib/libobjc.dylib")
    objc.objc_autoreleasePoolPush.restype = ctypes.c_void_p
    objc.objc_autoreleasePoolPop.argtypes = [ctypes.c_void_p]
    pool = objc.objc_autoreleasePoolPush()
    yield
    objc.objc_autoreleasePoolPop(pool)


@pytest.fixture(autouse=True)
def no_slot_errors():
    _slot_errors.clear()
    yield
    if _slot_errors:
        pytest.fail("An error in a Qt callback during this test: " + "; ".join(_slot_errors))


@pytest.fixture(autouse=True)
def no_button_left_down(qapp):
    """QTest's double-click can leave Qt believing the mouse button's still held, for every test after it (what waits
    for a quiet window then waits for good): let go of."""
    yield
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QWidget
    if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
        spare = QWidget()
        QTest.mouseRelease(spare, Qt.MouseButton.LeftButton)
        spare.deleteLater()


@pytest.fixture(autouse=True)
def your_pointer_isnt_the_tests(monkeypatch):
    """A tab's card asks where the pointer's heading: yours, while you work, isn't it."""
    from PyQt6.QtCore import QPoint
    from browser.tab_preview import TabPreview
    monkeypatch.setattr(TabPreview, "_pointer", staticmethod(lambda: QPoint(100, 100)))


@pytest.fixture(scope="session", autouse=True)
def in_the_background(qapp):
    from PyQt6.QtCore import QEvent, QObject, QTimer

    from PyQt6.QtWidgets import QMenu

    class Behind(QObject):  # every window the tests open (private windows, Settings…) goes to the back too
        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.Show and isinstance(obj, QMenu):
                obj.setWindowOpacity(0.0)  # (a menu sits above every window, behind or not: open, but unseen)
            elif event.type() == QEvent.Type.Show and getattr(obj, "isWindow", lambda: False)() and obj.isWindow():
                _keep_out_of_the_way(obj)  # (straight away, and again once it's on screen: no flash in front)
                QTimer.singleShot(0, lambda w=obj: _keep_out_of_the_way(w))
            return False
    _never_come_forward()
    _keep_out_of_the_way()
    from browser import native
    from browser import listen
    listen.ENGINE = "mock"  # (nothing's ever read out loud: Qt's silent engine)
    native.KEEP_BEHIND = True  # (native pages open behind everything too)
    # No test starts a real drag, whatever you're doing with your mouse: it would be on your pointer, and wait for you
    from browser import macos
    macos.button_held = lambda: False
    behind = Behind()
    qapp.installEventFilter(behind)
    yield
    qapp.removeEventFilter(behind)


@pytest.fixture(autouse=True, scope="session")
def things_move():
    """The tests watch things move, whatever this Mac's Reduce Motion says: GitHub's have it on, where a fade is over
    before it's looked at. (A test of Reduce Motion turns it on itself.)"""
    from browser import motion
    motion._reduce_motion, motion._reduced = lambda: False, None


@pytest.fixture(scope="session")
def site(tmp_path_factory):
    """http://127.0.0.1:<port>/ serving tests/live/site (plus a generated sound for Now Playing)."""
    root = tmp_path_factory.mktemp("site")
    for path in SITE.iterdir():
        (root / path.name).write_bytes(path.read_bytes())
    # Three seconds of 440 Hz, looped by the page, so quiet you can't hear it (about -64 dB) but loud enough that
    # Chromium counts the tab as playing sound (it calls anything above about -72 dB audible)
    with wave.open(str(root / "tone.wav"), "wb") as tone:
        tone.setnchannels(1)
        tone.setsampwidth(2)
        tone.setframerate(8000)
        tone.writeframes(b"".join(struct.pack("<h", int(TONE_LEVEL * math.sin(i * 2 * math.pi * 440 / 8000)))
                                  for i in range(8000 * 3)))
    _site_root[:] = [str(root)]
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="session")
def site_root(site):
    """The folder `site` serves, for a test that adds a file to it."""
    return _site_root[0]


@pytest.fixture(scope="session")
def bad_https(site, tmp_path_factory):
    """https://127.0.0.1:<port>/ with a self-signed certificate: the same pages, an untrusted connection."""
    folder = tmp_path_factory.mktemp("cert")
    key, cert = folder / "key.pem", folder / "cert.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj",
                    "/CN=eclipse-test", "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=_site_root[0]))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(cert), str(key))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"https://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture
def window(macos_lets_go, data_dir, qapp, request):
    """A real MainWindow on a throwaway profile, closed again after the test. (@pytest.mark.start_with({…}): opened with
    those settings already on.)"""
    from browser import storage
    from browser.models import Store
    from browser.webview import build_profile
    from browser.window import MainWindow
    store = Store(storage.session_path())
    store.is_new = False  # no first-launch Arc import offer
    store.settings["handoff"] = False  # nor test pages offered to your iPhone (Handoff)
    store.settings["power_saver"] = False  # nor your Mac's Low Power Mode changing how the tests run
    store.settings["memory_saver"] = False  # nor its memory running short (tabs would sleep mid-test)
    store.settings["up_next"] = False  # nor your calendar (a meeting coming up would show its card mid-test)
    store.settings["prepare_spaces"] = False  # nor pictures of the next Spaces made while idle (they switch Spaces, unseen)
    store.settings["sidebar_spread"] = False  # nor your real pointer resting on a collapsed sidebar (it would spread)
    if (marker := request.node.get_closest_marker("start_with")) is not None:
        store.settings.update(marker.args[0])
    w = MainWindow(store, build_profile(qapp))
    if w.feature("github") is not None:
        w.feature("github").repos.fetched = float("inf")  # never ask GitHub (gh) for your repos from a test
    w.favicons.want = lambda urls: None  # nor fetch site icons from the internet
    w.resize(1100, 760)
    w.show()
    _keep_out_of_the_way(w)
    w.toasts = []
    w.real_toast = w.toast
    w.toast = lambda text, action=None, label="Undo": (w.toasts.append(text), setattr(w, "toast_action", action))
    wait_until(lambda: False, 0.3)
    yield w
    # (tests/conftest.py has a temporary folder stand in for it)
    real = Path.home() / "Downloads"
    left = [i.path for i in (w._downloads.items if w._downloads else ()) if i.path and real in Path(i.path).parents]
    w.shutdown()
    w.close()
    w.deleteLater()
    pause(0.2)
    # Gone now, with its pages and pictures: a deleteLater only happens inside a running event loop, which the
    # tests never start, so every test's window was kept until the end of the run
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    import gc
    gc.collect()
    assert not left, f"downloaded into your own Downloads folder: {left}"


def _mouse_moved(widget, *args, pos=None, delay=-1):
    """QTest.mouseMove(widget, pos), without moving the pointer you're using: only the widget hears of it, dragging."""
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QApplication
    at = QPointF(args[0] if args else pos if pos is not None else widget.rect().center())
    QApplication.sendEvent(widget, QMouseEvent(QEvent.Type.MouseMove, at, QPointF(widget.mapToGlobal(at)),
                                               Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
                                               Qt.KeyboardModifier.NoModifier))
    QApplication.processEvents()


@pytest.fixture(autouse=True, scope="session")
def your_pointer_stays_where_it_is():
    from PyQt6.QtTest import QTest
    QTest.mouseMove = staticmethod(_mouse_moved)

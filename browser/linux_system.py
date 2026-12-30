# What Eclipse needs from Linux that macOS and Windows give every app: Chromium's sandbox.
#
# The sandbox keeps a bad web page inside its own process. On Linux its first layer is a "user namespace", which Ubuntu
# (since 23.10) lets an app make only if an AppArmor rule names it. Without the rule Qt doesn't stop, or say so: it
# goes on with the second layer alone (chrome://sandbox: "You are NOT adequately sandboxed"). So Eclipse asks before
# anything's loaded, and doesn't open until it's there. run-linux.sh --sandbox adds the rule.

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

from . import brand

ADD_RULE = "run-linux.sh"  # (beside main.py)
APP_ID = "io.github.masonkimball05.Eclipse"  # (its .desktop file, its icon there and its name to other apps: linux_bus.py)
TESTING = "ECLIPSE_TEST_WITHOUT_SANDBOX"  # (the tests, on a machine without the rule; only with a throwaway profile)
# Made the way Chromium makes it: a namespace of its own, then something only its owner may do inside (Ubuntu lets the
# first through and refuses the second). In a process of its own, as it can't be undone, with this same Python: the
# rule goes by the program's path.
_TRY = ("import ctypes, sys; unshare = ctypes.CDLL(None, use_errno=True).unshare; "
        "sys.exit(0 if unshare(0x10000000) == 0 and unshare(0x40000000) == 0 else 1)")  # (CLONE_NEWUSER, CLONE_NEWNET)


def sandbox_works() -> bool:
    if sys.platform != "linux":
        return True
    try:
        return subprocess.run([sys.executable, "-I", "-c", _TRY], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


X11_NEEDS = ("libxcb-cursor.so.0", "libxkbcommon-x11.so.0", "libxcb-icccm.so.4", "libxcb-keysyms.so.1")


def choose_display():
    """Before the app's made: X11 (through XWayland on a Wayland desktop), where it's there and Qt can use it. Wayland
    doesn't let an app say where its windows go, or keep one over the others: Moons and the mini player couldn't be
    moved, jumped about as they were resized, and went behind everything. QT_QPA_PLATFORM still has the last word."""
    if sys.platform != "linux" or os.environ.get("QT_QPA_PLATFORM") or not os.environ.get("DISPLAY"):
        return
    try:
        for name in X11_NEEDS:
            ctypes.CDLL(name)
    except OSError:
        return  # (Wayland, then: everything but those works)
    os.environ["QT_QPA_PLATFORM"] = "xcb"


def slim_scroll_bars():
    """Before Chromium starts: pages' scroll bars slim, over the page, and gone when you're not scrolling, as everywhere
    else in Eclipse. Its own on Linux are wide, with arrows, and white beside a dark page."""
    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    if sys.platform == "linux" and "--enable-features" not in flags:  # (one there already is somebody's choice)
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{flags} --enable-features=FluentOverlayScrollbar".strip()


def put_over(window):
    """In the middle of the browser window you're in, the first time it opens. Left to it, GNOME put one it found no
    free room for (the Library) in the screen's corner. After that, wherever you've moved it to."""
    from PyQt6.QtCore import QRect, Qt
    from PyQt6.QtWidgets import QApplication
    if window.testAttribute(Qt.WidgetAttribute.WA_Moved):
        return
    under = QApplication.activeWindow() or next((w for w in QApplication.topLevelWidgets() if w.isVisible() and
                                                 type(w).__name__ == "MainWindow"), None)
    if under is None or under is window:
        return
    window.ensurePolished()
    size = window.size() if window.testAttribute(Qt.WidgetAttribute.WA_Resized) else window.sizeHint()
    size = size.expandedTo(window.minimumSize()).boundedTo(window.maximumSize())
    room = under.screen().availableGeometry()
    at = QRect(under.geometry().center(), size)
    at.moveCenter(under.geometry().center())
    window.move(max(room.left(), min(at.left(), room.right() - at.width())),
                max(room.top(), min(at.top(), room.bottom() - at.height())))


def come_with(window):
    """In front, if Eclipse is: a window it opens by itself (the welcome tour) went behind the one that's there, with
    "Welcome to Eclipse is ready" from the desktop. Never over another app you're in."""
    from PyQt6.QtWidgets import QApplication
    if QApplication.activeWindow() is not None:
        come_forward(window)


def keep_font(app):
    """The desktop's font, as it is now, for good. Left to Qt, everything turned to a typewriter font when the desktop
    went from dark to light with Eclipse open: Qt looks its fonts up again then, and finds the one for code."""
    from PyQt6.QtGui import QFont, QFontInfo
    now = app.font()
    family = "sans-serif" if QFontInfo(now).fixedPitch() else now.family()
    font = QFont(family)
    if now.pointSizeF() > 0:
        font.setPointSizeF(now.pointSizeF())
    app.setFont(font)


def show_file(path, otherwise):
    """The file, picked out in its folder, in whichever files app this desktop has; otherwise() if none answers. Not
    waited for: a files app that isn't open yet takes a moment."""
    from PyQt6.QtCore import QMetaType, QUrl
    from PyQt6.QtDBus import QDBusArgument, QDBusConnection, QDBusMessage, QDBusPendingCallWatcher, QDBusPendingReply
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected() or not os.path.exists(path):
        otherwise()
        return
    files = QDBusArgument()  # (said to be a list of text: a Python list goes as a list of anything, and is refused)
    files.add([QUrl.fromLocalFile(str(path)).toString(QUrl.ComponentFormattingOption.FullyEncoded)],
              QMetaType.Type.QStringList.value)
    call = QDBusMessage.createMethodCall("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                                         "org.freedesktop.FileManager1", "ShowItems")
    call.setArguments([files, ""])
    waiting = QDBusPendingCallWatcher(bus.asyncCall(call))
    _waiting.add(waiting)

    def answered(done):
        _waiting.discard(waiting)
        if QDBusPendingReply(done).isError():
            otherwise()
    waiting.finished.connect(answered)


_waiting = set()  # (calls not answered yet: kept, or the answer would have nowhere to go)
POWER = (("org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles"),
         ("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles"))  # (its name now, and before 2023)


def power_mode() -> str | None:
    """The power mode picked in the system's menu ("power-saver", "balanced", "performance"); None where there's none."""
    from PyQt6.QtDBus import QDBusConnection, QDBusMessage
    bus = QDBusConnection.systemBus()
    if not bus.isConnected():
        return None
    for name, path in POWER:
        call = QDBusMessage.createMethodCall(name, path, "org.freedesktop.DBus.Properties", "Get")
        call.setArguments([name, "ActiveProfile"])
        said = bus.call(call, timeout=1000)
        if said.type() == QDBusMessage.MessageType.ReplyMessage and said.arguments():
            return str(said.arguments()[0])
    return None


def _screen_saver(method, *values) -> list | None:
    from PyQt6.QtDBus import QDBusConnection, QDBusMessage
    call = QDBusMessage.createMethodCall("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver", "org.freedesktop.ScreenSaver", method)
    call.setArguments(list(values))
    said = QDBusConnection.sessionBus().call(call, timeout=500)
    return said.arguments() if said.type() == QDBusMessage.MessageType.ReplyMessage else None


def keep_screen_on(why: str) -> int | None:
    """The screen neither dims nor locks till let_screen_sleep() is given what this gives (None: this desktop hasn't got that)."""
    said = _screen_saver("Inhibit", "Eclipse", why)
    return said[0] if said else None


def let_screen_sleep(held: int):
    from PyQt6.QtCore import QMetaType
    from PyQt6.QtDBus import QDBusArgument
    number = QDBusArgument()  # (said to be unsigned: a Python number goes as one with a sign, and is refused)
    number.add(held, QMetaType.Type.UInt.value)
    _screen_saver("UnInhibit", number)


class _Event(ctypes.Structure):  # (XClientMessageEvent, in as much room as any X event takes)
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int), ("display", ctypes.c_void_p),
                ("window", ctypes.c_ulong), ("message_type", ctypes.c_ulong), ("format", ctypes.c_int),
                ("data", ctypes.c_long * 5), ("room", ctypes.c_long * 24)]


class _Property(ctypes.Structure):  # (XPropertyEvent)
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int), ("display", ctypes.c_void_p),
                ("window", ctypes.c_ulong), ("atom", ctypes.c_ulong), ("time", ctypes.c_ulong), ("state", ctypes.c_int)]


def come_forward(window):
    """`window` over other apps', with the keyboard, because you asked for it from one of them (Hop, a link there). Qt
    asks the desktop too, but with the time of your last click in Eclipse: older than the one in the other app, so the
    desktop only said Eclipse wants attention. Asked again here with the time it is now, got the way X11 has it
    (ICCCM 2.1: change a property of your own, and see when the server says it changed)."""
    from PyQt6.QtGui import QGuiApplication
    if sys.platform != "linux" or QGuiApplication.platformName() != "xcb":
        return
    try:
        x = ctypes.CDLL("libX11.so.6")
    except OSError:
        return
    pointer, number, whole = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int
    x.XOpenDisplay.restype, x.XOpenDisplay.argtypes = pointer, (ctypes.c_char_p,)
    x.XDefaultRootWindow.restype, x.XDefaultRootWindow.argtypes = number, (pointer,)
    x.XCreateSimpleWindow.restype = number
    x.XCreateSimpleWindow.argtypes = (pointer, number, whole, whole, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, number, number)
    x.XInternAtom.restype, x.XInternAtom.argtypes = number, (pointer, ctypes.c_char_p, whole)
    x.XSelectInput.argtypes = (pointer, number, ctypes.c_long)
    x.XChangeProperty.argtypes = (pointer, number, number, number, whole, whole, pointer, whole)
    x.XWindowEvent.argtypes = (pointer, number, ctypes.c_long, pointer)
    x.XSendEvent.argtypes = (pointer, number, whole, ctypes.c_long, pointer)
    x.XSync.argtypes, x.XCloseDisplay.argtypes = (pointer, whole), (pointer,)
    display = x.XOpenDisplay(None)
    if not display:
        return
    try:
        root = x.XDefaultRootWindow(display)
        ours, changed = x.XCreateSimpleWindow(display, root, -1, -1, 1, 1, 0, 0, 0), 1 << 22  # (PropertyChangeMask)
        x.XSelectInput(display, ours, changed)
        x.XChangeProperty(display, ours, 39, 31, 8, 0, None, 0)  # (its name, a STRING, set to nothing)
        event = _Event()
        x.XWindowEvent(display, ours, changed, ctypes.byref(event))
        now = ctypes.cast(ctypes.byref(event), ctypes.POINTER(_Property)).contents.time
        ask = _Event(type=33, window=int(window.winId()), format=32,  # (ClientMessage: _NET_ACTIVE_WINDOW, from an app)
                     message_type=x.XInternAtom(display, b"_NET_ACTIVE_WINDOW", 0))
        ask.data[0], ask.data[1] = 1, now
        x.XSendEvent(display, root, 0, (1 << 20) | (1 << 19), ctypes.byref(ask))  # (to the window manager)
        x.XSync(display, 0)
    finally:
        x.XCloseDisplay(display)


def may_open() -> bool:
    """Pages can be kept in the sandbox here (or this is a test that says it does without, on a throwaway profile)."""
    from . import storage
    return bool(os.environ.get(TESTING) and storage.throwaway()) or sandbox_works()


def command() -> str:
    return f'"{Path(__file__).resolve().parents[1] / ADD_RULE}" --sandbox'


def explain():
    """Why it isn't opening, and what to do: in a window, and in the terminal it was started from."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QMessageBox
    print(f"{brand.NAME} can't keep web pages in their sandbox yet, so it hasn't opened. Run this once:\n  {command()}",
          file=sys.stderr)
    box = QMessageBox()  # (its title after: it's given its top at that (linux_panel.py), and as it's made there's only a stand-in to give it to)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle(brand.NAME)
    box.setText(f"{brand.NAME} needs one thing from Linux first")
    box.setInformativeText("Web pages are kept in a sandbox, away from the rest of your computer. This system only "
                           f"allows that for apps it has a rule for, and {brand.NAME} doesn't have one yet.\n\n"
                           f"Run this once in a terminal, then open {brand.NAME} again:\n\n{command()}")
    box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    box.setStandardButtons(QMessageBox.StandardButton.Close)
    box.exec()


# --- One of the desktop's apps ---------------------------------------------------------------------------------

OPENS = ("x-scheme-handler/http", "x-scheme-handler/https", "text/html", "application/xhtml+xml")


def _data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")


def desktop_entry(runs: Path) -> str:
    """What tells the desktop (and Hop) about Eclipse. `runs`: what starts it."""
    path = str(runs)
    for special in '\\"`$':  # (inside the quotes, as the Desktop Entry rules have it; then its own escaping)
        path = path.replace(special, "\\" + special)
    path = path.replace("\\", "\\\\").replace("%", "%%")
    return ("[Desktop Entry]\nType=Application\nVersion=1.5\n"
            f"Name={brand.NAME}\nGenericName=Web Browser\nComment=Browse the web, with your tabs in Spaces\n"
            f'Exec="{path}" %U\nIcon={APP_ID}\nStartupWMClass={brand.NAME}\nStartupNotify=true\nTerminal=false\n'
            "Categories=Network;WebBrowser;\nKeywords=web;browser;internet;tabs;\n"
            f"MimeType={';'.join(OPENS)};\n")


def _known_again():
    """The desktop keeps a list of what opens what: made anew."""
    try:
        subprocess.run(["update-desktop-database", str(_data_home() / "applications")], capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        pass  # (it still shows; it's offered for links once the desktop next makes the list)


def add_to_apps() -> Path:
    """Among the desktop's apps, for you alone. What opens your links stays as it is."""
    icon = _data_home() / "icons/hicolor/512x512/apps" / f"{APP_ID}.png"
    icon.parent.mkdir(parents=True, exist_ok=True)
    brand.icon_image(512).save(str(icon))
    entry = _data_home() / "applications" / f"{APP_ID}.desktop"
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(desktop_entry(Path(__file__).resolve().parents[1] / ADD_RULE))
    _known_again()
    return entry


def remove_from_apps():
    for path in (_data_home() / "applications" / f"{APP_ID}.desktop",
                 _data_home() / "icons/hicolor/512x512/apps" / f"{APP_ID}.png"):
        path.unlink(missing_ok=True)
    _known_again()


_default = (0.0, None)  # (when it was asked, and the answer)


def default_browser() -> str | None:
    """What opens your links now: the name of its .desktop file. (A tenth of a second to ask, and Settings asks for each
    page you go to: the answer's good for a few seconds.)"""
    global _default
    if _default[0] and time.monotonic() - _default[0] < 5:
        return _default[1]
    try:
        name = subprocess.run(["xdg-settings", "get", "default-web-browser"], capture_output=True, text=True,
                              timeout=5).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None
    _default = (time.monotonic(), name)
    return name


def set_default_browser() -> bool:
    """Links from other apps open in Eclipse. (You asked: it's one of the desktop's apps from then on, too.)"""
    global _default
    _default = (0.0, None)
    try:
        name = add_to_apps().name
        return subprocess.run(["xdg-settings", "set", "default-web-browser", name], capture_output=True,
                              timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False

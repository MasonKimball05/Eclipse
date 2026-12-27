import ctypes
import hashlib
import logging
import os
import sys
import threading
from pathlib import Path

# QtWebEngine must be imported before the QApplication is created
from PyQt6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
from PyQt6.QtCore import QEvent, QObject, QTimer, QUrl, pyqtSlot
from PyQt6.QtGui import QDesktopServices
from PyQt6 import QtNetwork
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication

from . import (backup, brand, crash, features, macos, saved_data, shortcuts, space_share, spelling, storage, whats_new,
               linux_system, windows_system)
from .external_links import OWN_SCHEME
from .models import Store
from .theme import DropdownLists
from .webview import build_profile
from .window import MainWindow

LINK_SCHEMES = ("http://", "https://", "file://", OWN_SCHEME + "://")  # (eclipse-browser: from Windows, say)
# Local files worth opening as a page (Finder's "Open With"); anything else is ignored, since
# macOS also turns plain command-line arguments (like a folder path) into "open" events
OPENABLE_FILES = {".html", ".htm", ".xhtml", ".pdf", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".txt"}
OWN_FILES = (space_share.SUFFIX, ".eclipse-constellation")  # (what people share: space_share.py, constellation_share.py)


def _server_name() -> str:
    # One running browser per data folder (a throwaway --fresh profile gets its own)
    return "eclipse-" + hashlib.sha1(str(storage.data_dir()).encode()).hexdigest()[:12]


def _links(args) -> list[str]:
    """What was handed over: links (HTTPS://… too, as open_link takes it), and files people share, opened in Windows' Explorer."""
    out = []
    for given in args:
        if given.lower().startswith(LINK_SCHEMES):
            out.append(given)
        elif given.lower().endswith(OWN_FILES) and os.path.isfile(given):
            out.append(QUrl.fromLocalFile(os.path.abspath(given)).toString())
    return out


def _hand_off(links) -> bool:
    """If a browser is already running, give it our links (or just wake it) and step aside."""
    socket = QLocalSocket()
    socket.connectToServer(_server_name())
    if not socket.waitForConnected(300):
        return False
    socket.write(("\n".join(links) + "\n").encode())
    socket.waitForBytesWritten(1000)
    if socket.bytesToWrite():
        return False  # (not taken: the one running is quitting, say; this launch opens them itself)
    socket.disconnectFromServer()
    return True


class LinkReceiver(QObject):
    """Links arriving from outside: other apps via macOS (once this is the default browser),
    Finder's "Open With", and second launches handing over their links."""

    def __init__(self, window, server):
        super().__init__(window)
        self.window = window
        self.server = server
        server.newConnection.connect(self._accept)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.FileOpen:
            url = event.url()
            if url.isEmpty() and event.file():
                url = QUrl.fromLocalFile(event.file())
            if url.scheme().lower() == OWN_SCHEME:  # (Shortcuts and other apps: scripting.py)
                self.app_link(url)
                return True
            if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() == space_share.SUFFIX:
                self.window.import_space_file(url.toLocalFile())  # (a Space someone shared)
                return True
            if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() not in {*OPENABLE_FILES, *OWN_FILES}:
                return True
            self.window.open_external(url.toString())
            return True
        return False

    def app_link(self, url):
        """A link to Eclipse itself, for whichever feature knows it (scripting.py, recipes.py)."""
        if not any(f.app_link(url) for f in list(self.window.features.values())):
            self.window.bring_to_front()
            self.window.toast(f"{brand.NAME} doesn't know the link {url.toString()[:80]}")

    def open_link(self, link: str):
        """A link handed over on the command line or by a second launch: Eclipse's own, or a page."""
        if link.lower().startswith(OWN_SCHEME + "://"):
            self.app_link(QUrl(link))
        elif link.lower().endswith(space_share.SUFFIX) and QUrl(link).isLocalFile():
            self.window.import_space_file(QUrl(link).toLocalFile())
        else:
            self.window.open_external(link)

    @pyqtSlot(QUrl)
    def continue_page(self, url):
        """A web link from outside: one clicked in another app (with Eclipse as the default browser), or a page
        handed over from your iPhone or iPad (Handoff). macOS gives both to the app, and Qt to whoever handles web
        links in it: here, not as a file-open event, so it goes where a link from another app goes (a Little window,
        a new tab, or the Space an Air Traffic rule names). Opened as a plain tab, those settings never applied."""
        if url.scheme() in ("http", "https"):
            self.window.open_external(url.toString())

    def listen_for_handoff(self):
        for scheme in ("https", "http"):  # (also what Qt would open in "the browser" from inside Eclipse: here)
            QDesktopServices.setUrlHandler(scheme, self, "continue_page")

    def stop(self):
        for scheme in ("https", "http"):
            QDesktopServices.unsetUrlHandler(scheme)
        # No more hand-overs: quitting, nothing would read them, and a second launch handing its link over would
        # step aside, the link never opened. Closed, it opens them itself
        if self.server is not None:
            self.server.close()

    def _accept(self):
        socket = self.server.nextPendingConnection()
        buffer = bytearray()
        socket.readyRead.connect(lambda: buffer.extend(bytes(socket.readAll())))

        def done():
            buffer.extend(bytes(socket.readAll()))
            links = _links(buffer.decode(errors="replace").splitlines())
            for link in links:
                self.open_link(link)
            if not links:
                self.window.bring_to_front()
            socket.deleteLater()
        socket.disconnected.connect(done)


class _Room(ctypes.Structure):  # (more than it needs: what's returned is written where the caller says, as C++ has it)
    _fields_ = [("words", ctypes.c_void_p * 3)]


def _ready_network():
    """Qt reads the system's certificates at the first secure request, about 100 ms: on a thread of its own as the app
    starts, not on the main one when the first site's icon is fetched. Asked of Qt directly: through PyQt, every other
    thread's Python waits meanwhile (QSslConfiguration::defaultConfiguration)."""
    try:
        ready = ctypes.CDLL(QtNetwork.__file__)["_ZN17QSslConfiguration20defaultConfigurationEv"]
    except (OSError, AttributeError):
        return  # (read at the first request, as before)
    ready.restype, ready.argtypes = _Room, ()
    ready()


def run() -> int:
    # PyQt aborts the whole app when an exception escapes a Qt callback and no hook is set; one
    # bad callback (a closed popup, an odd web page) shouldn't take every tab down with it
    sys.excepthook = crash.log_exception
    QApplication.setApplicationName(brand.INTERNAL_NAME)  # (where your data lives)
    QApplication.setApplicationDisplayName(brand.NAME)
    QApplication.setOrganizationName(brand.ORGANIZATION)
    features.before_app()  # (pbext://, for extension files, has to be known before the app starts)
    features.before_pages()  # (a VPN extension that was on: its protection starts with Chromium, or not at all)
    spelling.prepare()  # where spell-check dictionaries live, also before the app starts
    macos.name_in_menu_bar(brand.NAME)
    linux_system.choose_display()
    linux_system.slim_scroll_bars()
    QApplication.setDesktopFileName(linux_system.APP_ID)  # (Linux: whose windows these are, to its dock)
    app = QApplication(sys.argv)
    if sys.platform == "linux":
        from .linux_box import Dressed
        linux_system.keep_font(app)
        app.installEventFilter(dressed := Dressed(app))  # noqa: F841
    app.installEventFilter(dropdowns := DropdownLists(app))  # (every dropdown's list, styled like the menus)
    if sys.platform != "darwin":
        app.installEventFilter(tooltips := shortcuts.NativeTooltips(app))  # (tooltips with Windows' keys)

    links = _links(sys.argv[1:])
    if _hand_off(links):
        return 0
    if not linux_system.may_open():  # (Linux: web pages can't be kept in their sandbox yet)
        linux_system.explain()
        return 1
    if sys.platform == "darwin":
        threading.Thread(target=_ready_network, name="network", daemon=True).start()
    if sys.platform == "win32":  # (Windows opens eclipse-browser:// links with this copy: windows_system.py)
        windows_system.register_url_scheme(OWN_SCHEME, brand.NAME)
        for suffix, called in zip(OWN_FILES, ("Space", "Constellation")):
            windows_system.register_file_type(suffix, f"{brand.NAME} {called}")
    QLocalServer.removeServer(_server_name())  # left behind if the last run crashed
    server = QLocalServer(app)
    server.listen(_server_name())

    try:
        restored = backup.apply_pending()  # a backup chosen last time, swapped in before anything loads
    except Exception:  # (never stops Eclipse opening: what's swapped in stays, the rest next time)
        logging.getLogger(__name__).exception("Couldn't finish restoring the backup")
        restored = None
    saved_data.put_by_or_carry_on()  # (before a new version first touches what's saved)
    crashed = crash.start()  # did the last run quit properly? (and catch hard crashes from here on)
    profile = build_profile(app)
    store = Store(storage.session_path())
    if not macos.is_built_app() or brand.chosen_look(store.settings) != brand.LOOK:
        brand.apply_icon(app, store.settings)  # (the built app has the default in its bundle already)
    window = MainWindow(store, profile)
    receiver = LinkReceiver(window, server)
    app.installEventFilter(receiver)
    receiver.listen_for_handoff()
    window.show()
    QTimer.singleShot(0, lambda: (macos.activate_app(), window.raise_(), window.activateWindow(),  # (see activate_app)
                                  # (the links after: opened before, their Little windows were put behind it)
                                  [receiver.open_link(link) for link in links]))
    QTimer.singleShot(6000, lambda: brand.keep_icon(store.settings))  # (once everything's settled: seldom needed)
    if restored is not None:
        window.toast(f"Restored your backup · what you had before is in {restored.name}")
    elif crashed:
        window.toast(f"{brand.NAME} didn't quit properly last time. Your tabs are back.",
                     lambda: window.send_feedback(crashed=True), "Report It")
    QTimer.singleShot(2500, macos.warm_up_voices)
    # After an update with something new, a short tour of it (once)
    QTimer.singleShot(1500, lambda: setattr(window, "_whats_new", whats_new.show_if_new(window)))

    code = app.exec()
    # Said to have quit cleanly last of all, and whatever happens: before the features' last step, a crash in it
    # was never reported; after an error in shutting down, the next launch said Eclipse had crashed when it hadn't
    try:
        receiver.stop()
        window.store.flush()  # (what changed in the last half second: quit with the window put away, it was lost)
        window.shutdown()
        features.after_app()
    finally:
        crash.clean_exit()
    return code

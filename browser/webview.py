import re
import traceback

from PyQt6.QtCore import QEvent, QObject, QStandardPaths, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QContextMenuEvent, QMouseEvent
from PyQt6.QtNetwork import QNetworkCookie
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication

from . import last_picture, storage, webengine
from .external_links import OWN_SCHEME, is_external
from .theme import held_open




DEFAULT_PROFILE = "default"


def build_profile(parent, name=DEFAULT_PROFILE) -> QWebEngineProfile:
    # A named profile keeps cookies, logins and cache on disk between launches.
    # Spaces can each use their own profile, so they're signed in to different accounts.
    folder = storage.profile_dir(name)
    storage.clear_unopened_site_data()
    storage.clear_site_data_if_asked(folder)  # (Clear Cookies & Site Data: what Chromium had open last time)
    profile = QWebEngineProfile(name, parent)
    profile.setPersistentStoragePath(str(folder))
    profile.setCachePath(str(folder / "cache"))
    profile.setDownloadPath(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation))
    look_like_chrome(profile)

    settings = profile.settings()
    settings.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
    settings.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)
    harden(profile)
    return profile


def look_like_chrome(profile):
    """The User-Agent without "QtWebEngine" (some sites serve a degraded page when they see it); the engine's
    own, untouched, is kept for Google's sign-in (site_quirks.py)."""
    from . import site_quirks
    site_quirks.remember_engine_agent(profile.httpUserAgent())
    profile.setHttpUserAgent(re.sub(r"QtWebEngine/\S+\s*", "", profile.httpUserAgent()))


class CookieLedger(QObject):
    """A profile's cookies as they're set and removed, so one site's can be cleared (Site Settings): Qt's cookie
    store can't list them, and asked to load them all again it says nothing of the ones it already has."""

    def __init__(self, profile):
        super().__init__(profile)
        self.cookies = {}
        store = profile.cookieStore()
        store.cookieAdded.connect(self._added)
        store.cookieRemoved.connect(self._removed)
        store.loadAllCookies()  # (the ones kept from before: told as added)

    @staticmethod
    def _key(cookie):
        return bytes(cookie.name()), cookie.domain(), cookie.path()

    def _added(self, cookie):
        self.cookies[self._key(cookie)] = QNetworkCookie(cookie)  # (a copy: the one signalled is only lent)

    def _removed(self, cookie):
        self.cookies.pop(self._key(cookie), None)


def cookie_ledger(profile) -> CookieLedger:
    ledger = profile.findChild(CookieLedger)
    return ledger if ledger is not None else CookieLedger(profile)


def harden(profile):
    """What a page may never do, in every profile (private ones too). A local .html file (a download,
    say) can't read other files on the Mac: Qt lets it fetch any file:// address by default, and send
    what it reads anywhere."""
    cookie_ledger(profile)  # (and its cookies kept track of from the start)
    profile.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
    # Nor open a pop-up window by itself (Qt allows it by default): window.open() still works after a click,
    # for sign-in pop-ups, but a page can't bury you in windows from a timer
    profile.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
    # Nor open another app (zoommtg:, vscode:…) by itself: the browser's visible pages ask first (WebPage)
    profile.settings().setUnknownUrlSchemePolicy(QWebEngineSettings.UnknownUrlSchemePolicy.DisallowUnknownUrlSchemes)
    if not profile.scripts().find("eclipse-quirks"):
        from . import site_quirks
        # (Google's sign-in sees the engine as it is: site_quirks.py)
        quirks = webengine.script("eclipse-quirks", site_quirks.script_source(), world=webengine.THEIRS, frames=True)
        profile.scripts().insert(quirks)
    if not profile.scripts().find("eclipse-painted"):
        # (each page says when it's about to draw its first frame)
        painted = webengine.script("eclipse-painted", f"requestAnimationFrame(() => console.debug({PAINTED_CALL!r}));")
        profile.scripts().insert(painted)
    if not profile.scripts().find("eclipse-link-menu"):
        # (a right-clicked link isn't selected: LINK_MENU_SCRIPT)
        link_menu = webengine.script("eclipse-link-menu", LINK_MENU_SCRIPT, frames=True)
        profile.scripts().insert(link_menu)


# A Mac's editing ways select what's right-clicked, before the menu: on a link (a search result, say) that's all its
# text, left highlighted. On a link, the selection goes back to what it was before the click (none, mostly), and the
# menu offers the link's own things; on plain text the word's still picked, as everywhere on a Mac
LINK_MENU_SCRIPT = """
(() => {
  let before = [];
  addEventListener("mousedown", e => {
    if (e.button !== 2 && !(e.button === 0 && e.ctrlKey)) return;
    const s = getSelection();
    before = Array.from({length: s.rangeCount}, (_, i) => s.getRangeAt(i).cloneRange());
  }, true);
  addEventListener("contextmenu", e => {
    const link = e.target instanceof Element ? e.target.closest("a[href]") : null;
    if (!link) return;
    const kept = before;
    setTimeout(() => {  // (the click selects as the event's done)
      const s = getSelection();
      if (s.isCollapsed || !link.contains(s.anchorNode)) return;  // (nothing selected there by the click)
      s.removeAllRanges();
      kept.forEach(r => s.addRange(r));
    });
  }, true);
})();
"""


# Content scripts and userscripts call the extension runtime with console messages starting with
# this (see ext/host.py); an invisible character, so it can't collide with a site's own logging
EXTENSION_CALL = "\u2063pbx:"
PASSWORD_CALL = "\u2063pbp:"
DRAG_CALL = "\u2063pb-drag:"  # (whether a press at the top of the page could move the window: page_drag.py)
PAINTED_CALL = "\u2063pb-painted"  # (a page's about to draw its first frame: see MainWindow._dark_until_painted)  # (the password script's messages: they can hold a password, so never logged)
BANNER_CALL = "\u2063pb-banner"  # (a cookie banner was answered: cookies.py)
AWAKE_CALL = "\u2063pb-awake:"  # (a page would have the screen stay on, or no more: stay_awake.py)
ADDRESS_CALL = "\u2063pba:"  # (the address script's: never logged either, they're about you)
CARD_CALL = "\u2063pbc:"  # (the payment card script's: can hold a card number, so never logged)


def open_in(request, page):
    """A page's new window (or pop-up), opened in `page`: marked as opened by a page, so what it does isn't taken as
    the site's own (it can be steered by the page that opened it: window.open, then a new address)."""
    page.opened_by_a_page = True
    request.openIn(page)


class WebPage(QWebEnginePage):
    # Pages report back to the browser through console messages (used by Boosts' Zap tool)
    console_message = pyqtSignal(str)
    # Every console message, for Developer Mode: (level, message, line, source)
    console_entry = pyqtSignal(int, str, int, str)
    # Set by the extension runtime: (url, is_main_frame) -> allow? (catches .user.js installs)
    navigation_filter = None
    # Features' say over where any page goes, as it goes (Space rules' blocked sites): (page, url) -> allow?
    blockers = []
    # Set by the extension runtime: receives EXTENSION_CALL messages
    extension_messages = None
    # Set by passwords.py: receives PASSWORD_CALL messages (never shown in the console)
    password_messages = None
    # Set by addresses.py: receives ADDRESS_CALL messages (never shown in the console)
    address_messages = None
    # Set by cards.py: receives CARD_CALL messages (never shown in the console)
    card_messages = None
    # Set by the window: called when the page is about to draw its first frame (PAINTED_CALL)
    first_paint = None
    # Set by page_drag.py: called with "free" or "taken" as the mouse goes down at the top of the page (DRAG_CALL)
    drag_answer = None
    # Set by the window: url -> darken this page? (dark_pages.py), decided as each page starts loading
    dark_rule = None
    # Set by the window, for every page: (page, url, main_frame, redirect) when a page tries to open
    # another app's link
    external_link = None
    banner_answered = None  # (page): its cookie banner was turned down for you (cookies.py)
    awake = None  # (page, on): it asked for the screen to stay on (stay_awake.py)
    # Closed, and only here till its pictures are gone (letting_go.py): it goes nowhere else, and says nothing more
    leaving = False
    quiet = False  # its alert() and the like aren't shown

    def __init__(self, profile, parent=None):
        super().__init__(profile, parent)
        # (dark pages are set as a page starts loading, for where it's going: one that never got there, a download, an
        # empty answer, one stopped, left the page you're on in the other one's: set again for where it is)
        self.loadFinished.connect(self._dark_again)
        # The profile refuses other apps' links outright; this page lets them through to
        # acceptNavigationRequest, which refuses them too, and asks you (only pages you see do this)
        self.settings().setUnknownUrlSchemePolicy(QWebEngineSettings.UnknownUrlSchemePolicy.AllowAllUnknownUrlSchemes)

    def javaScriptAlert(self, origin, message):
        if not (self.leaving or self.quiet):
            super().javaScriptAlert(origin, message)

    def javaScriptConfirm(self, origin, message):
        return False if self.leaving or self.quiet else super().javaScriptConfirm(origin, message)

    def javaScriptPrompt(self, origin, message, default):
        return (False, "") if self.leaving or self.quiet else super().javaScriptPrompt(origin, message, default)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if self.leaving:
            return False
        if url.scheme().lower() == OWN_SCHEME:
            return False  # (Eclipse's own links are for other apps, never a page: external_links.py)
        if is_external(url):
            # Another app's link: never opened from here; the window asks you (external_links.py)
            if WebPage.external_link is not None:
                WebPage.external_link(self, url, is_main_frame,
                                      nav_type == QWebEnginePage.NavigationType.NavigationTypeRedirect)
            return False
        if self.navigation_filter is not None and not self.navigation_filter(url, is_main_frame, nav_type):
            return False
        if is_main_frame and not self._blockers_allow(url):
            return False
        if is_main_frame and self.dark_rule is not None:
            self.settings().setAttribute(QWebEngineSettings.WebAttribute.ForceDarkMode, self.dark_rule(url))
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def _dark_again(self, _ok=True):
        if self.dark_rule is not None and self.url().scheme() in ("http", "https"):
            want = self.dark_rule(self.url())
            if self.settings().testAttribute(QWebEngineSettings.WebAttribute.ForceDarkMode) != want:
                self.settings().setAttribute(QWebEngineSettings.WebAttribute.ForceDarkMode, want)

    def _blockers_allow(self, url) -> bool:
        """Every feature's say over where a page goes, each asked on its own: one that fails (a window's that's gone,
        say) lets it through, and the rest are still asked. Asked together, the first to fail let every page go
        anywhere, past Space Rules and focus sessions alike."""
        for allow in list(WebPage.blockers):
            try:
                if not allow(self, url):
                    return False
            except Exception:
                traceback.print_exc()
        return True

    def javaScriptConsoleMessage(self, level, message, line, source):
        if self.leaving:
            return
        if message == PAINTED_CALL:
            if self.first_paint is not None:
                self.first_paint()
            return
        if message.startswith(DRAG_CALL):
            if self.drag_answer is not None:
                self.drag_answer(message[len(DRAG_CALL):])
            return
        if message.startswith(AWAKE_CALL):
            if WebPage.awake is not None:
                WebPage.awake(self, message == AWAKE_CALL + "on")
            return
        if message == BANNER_CALL:
            if WebPage.banner_answered is not None:
                WebPage.banner_answered(self)
            return
        if message.startswith(PASSWORD_CALL):
            if self.password_messages is not None:
                try:
                    self.password_messages(message)
                except Exception:  # a page's message must never take the browser down
                    traceback.print_exc()
            return
        if message.startswith(CARD_CALL):
            if self.card_messages is not None:
                try:
                    self.card_messages(message)
                except Exception:  # a page's message must never take the browser down
                    traceback.print_exc()
            return
        if message.startswith(ADDRESS_CALL):
            if self.address_messages is not None:
                try:
                    self.address_messages(message)
                except Exception:  # a page's message must never take the browser down
                    traceback.print_exc()
            return
        if message.startswith(EXTENSION_CALL):
            if self.extension_messages is not None:
                try:
                    self.extension_messages(message)
                except Exception:  # a page's message must never take the browser down
                    traceback.print_exc()
            return
        self.console_message.emit(message)
        self.console_entry.emit(level.value, message, line, source)


class WebView(QWebEngineView):
    def __init__(self, profile, parent=None):
        super().__init__(parent)
        last_picture.watch(self)
        self.setPage(WebPage(profile, self))
        # Set by the window: (view, menu, request) adds extensions' items to the right-click menu
        self.context_menu_hook = None
        self.drawn = False  # (shown since it was made, or last woke: letting_go.py)

    def showEvent(self, event):
        self.drawn = True
        super().showEvent(event)

    def contextMenuEvent(self, event):
        # (kept: it's Python's, which let it go as this returned. With the button up already, from a quick tap on a link,
        # nothing else had hold of it, and the menu was gone as it opened)
        menu = self._menu = self.createStandardContextMenu()
        if self.context_menu_hook is not None:
            self.context_menu_hook(self, menu, self.lastContextMenuRequest())
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        at = event.globalPos()
        if event.reason() == QContextMenuEvent.Reason.Mouse and QApplication.mouseButtons() & Qt.MouseButton.RightButton:
            # A Mac asks for the menu as the button goes down. Shown then, the menu takes the mouse and the page never
            # sees the button come up: its drawing (Qt Quick) took the press as held and closed the menu at its
            # press-and-hold time (800 ms). Telling the page the button came up closed it straight away. So it opens
            # as the button comes up, the page having seen it
            self._menu_on_release = _OnRelease(menu, at)  # (kept: Python would let it go, and its watch with it)
        else:
            menu.popup(at)


class _OnRelease(QObject):
    """Shows `menu` at `at` once the right button comes up (or after WAIT_S, if that's missed)."""

    WAIT_S = 2.0

    def __init__(self, menu, at):
        super().__init__(menu)
        self.menu, self.at, self.done, self.released = menu, at, False, False
        QApplication.instance().installEventFilter(self)
        self.timer = QTimer(self, singleShot=True, interval=int(self.WAIT_S * 1000))
        self.timer.timeout.connect(lambda: self.show(late=not self.released))
        self.timer.start()

    def eventFilter(self, obj, event):
        if (event.type() == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent)
                and event.button() == Qt.MouseButton.RightButton):
            self.released = True
            self.timer.start(0)  # (once the page has had the release too)
        return False

    def show(self, late=False):
        if self.done:
            return
        self.done = True
        self.timer.stop()
        QApplication.instance().removeEventFilter(self)
        if late:
            held_open(self.menu)  # (the button may still be down: letting it go picks nothing)
        self.menu.popup(self.at)

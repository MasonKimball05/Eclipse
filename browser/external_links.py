# Links that open another app (zoommtg:, vscode:, mailto:, tel:…): a page doesn't get to launch apps
# on your Mac by itself. Like Chrome's "Open zoom.us?", a card at the top of the page asks first, and
# "Always allow" remembers it for that site and that kind of link.
#
# Every profile refuses these links outright (see webview.harden), so pages nobody's looking at (an
# extension's background, Browse for Me's readers) can't open anything. The browser's own visible pages
# let them through to their navigation check (webview.WebPage), which hands them here and refuses them;
# only your click on Open opens the link, with macOS. A page in the background can't ask at all, and a
# new question on the card (even the same card asking about another link) waits a moment before Open can
# be clicked, so it can't be slipped under a click. The card shows the link itself, too.
#
# Only the page itself speaks for its site: a frame inside it (an ad, an embed) or a page it's
# redirecting through is asked about as such, and never gets the site's "Always allow".

import time

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QPoint, Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout

import qtawesome as qta

from . import email_links, macos, motion, password_store, prompt_fit, prompt_keys, webengine
from .permissions import origin_key

SETTING = "external_apps"  # {origin: [schemes it may open without asking]}
ARM_MS = 600
# Links that are commands, with values a page chooses (hop://deadlines?…), not just "open this app": asked about each
# time, never "Always allow", so a site you allowed once can't go on sending them unseen (umbra: opens terminals)
ASK_EVERY_TIME = {"hop", "umbra"}
QUIET_AFTER_CANCEL = 3.0   # seconds a page can't ask again about a kind of link you just turned down
ALLOWED_GAP = 2.0          # seconds between links an allowed site opens by itself (no relaunch loops)
# Eclipse's own links, for Shortcuts and other apps (scripting.py): never followed from a page, which mustn't
# drive the browser it's in
OWN_SCHEME = "eclipse-browser"
# What the browser itself shows: anything else is another app's
WEB_SCHEMES = {"http", "https", "file", "data", "about", "blob", "javascript", "filesystem", "pbext", "qrc",
               "chrome", "chrome-error", "devtools", "view-source", "ws", "wss"}


def is_external(url: QUrl) -> bool:
    scheme = url.scheme().lower()
    return bool(scheme) and scheme not in WEB_SCHEMES


def allowed(settings: dict, origin: str, scheme: str) -> bool:
    return bool(origin) and scheme not in ASK_EVERY_TIME and scheme in settings.get(SETTING, {}).get(origin, [])


def set_allowed(settings: dict, origin: str, scheme: str, allow: bool):
    rules = settings.setdefault(SETTING, {})
    schemes = [s for s in rules.get(origin, []) if s != scheme] + ([scheme] if allow else [])
    if schemes:
        rules[origin] = schemes
    else:
        rules.pop(origin, None)


def all_rules(settings: dict) -> list[tuple[str, str]]:
    """(origin, scheme) for every site allowed to open a kind of link without asking."""
    return [(origin, scheme) for origin, schemes in sorted(settings.get(SETTING, {}).items()) for scheme in schemes]


def short_link(url: QUrl, limit=64) -> str:
    text = url.toString()
    return text if len(text) <= limit else text[:limit - 1] + "…"


class ExternalPrompt(QFrame):
    """The card: "zoom.us wants to open zoom.us" and the link, with Cancel, Always Allow and Open."""

    def __init__(self, manager, view, host):
        super().__init__(host)
        self.manager, self.view, self.host_widget = manager, view, host
        self.url = QUrl()
        self.origin = ""
        self.closed = False
        self._asked = None  # (the question on the card: asked again, it doesn't start the wait over)
        self.setObjectName("PermissionPrompt")  # (the permission card's look)
        self.icon = QLabel()
        self.icon.setPixmap(qta.icon("ph.arrow-square-out", color=manager.browser.theme.accent_text).pixmap(20, 20))
        words = QVBoxLayout()
        words.setSpacing(1)
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.text.setWordWrap(True)
        self.link = QLabel()  # (which link: a page asking twice can't swap it unseen)
        self.link.setObjectName("PromptDetail")
        self.link.setTextFormat(Qt.TextFormat.PlainText)
        self.link.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)  # (cut to what there's room for)
        words.addWidget(self.text)
        words.addWidget(self.link)
        self.cancel_button = QPushButton("Cancel")
        self.always_button = QPushButton("Always Allow")
        self.open_button = QPushButton("Open")
        self.open_button.setObjectName("PermissionAllow")
        self.open_button.setDefault(True)
        self.cancel_button.clicked.connect(lambda: manager.answer(self, False))
        self.always_button.clicked.connect(lambda: manager.answer(self, True, always=True))
        self.open_button.clicked.connect(lambda: manager.answer(self, True))
        self.words, self.buttons = QHBoxLayout(), QHBoxLayout()
        self.words.setSpacing(10)
        self.words.addWidget(self.icon)
        self.words.addLayout(words, 1)
        self.buttons.setSpacing(10)
        for button in (self.cancel_button, self.always_button, self.open_button):
            self.buttons.addWidget(button)
        prompt_fit.rows(self, self.words, self.buttons)
        # One timer, started again by every new question, so an earlier one can't arm a later one
        self._arm = QTimer(self, singleShot=True, interval=ARM_MS, timeout=self._armed)
        host.installEventFilter(self)
        prompt_fit.make_way(self, host)
        view.installEventFilter(self)  # (it shows, hides and moves with its own page)

    def ask(self, url: QUrl, origin: str, app: str, private: bool, own=True, redirect=False):
        """`own`: the page itself asked; otherwise a frame in it did, or (`redirect`) a link from it is
        being sent on to the app by another site."""
        self.url, self.origin = url, origin if own else ""
        self.asked_on = self.view.url().host()  # (the page's site, whoever in it asked)
        site = QUrl(origin).host().removeprefix("www.") or "This page"
        said = prompt_fit.breakable(site)
        self.text.setText(f"{said} wants to open {app}" if own else
                          f"A link from {said} wants to open {app}" if redirect else
                          f"A frame on {said} wants to open {app}")
        self.setToolTip(url.toString()[:300])
        self.always_button.setToolTip(f"Open it, and let {site} open {url.scheme()}: links from now on without asking")
        self.always_button.setVisible(own and bool(origin) and not private  # (a private window remembers nothing)
                                      and url.scheme().lower() not in ASK_EVERY_TIME)
        # A new question: a moment before it can be answered yes (the same one asked again, by a page that
        # keeps trying, leaves the wait alone, or the card could never be answered)
        question = (url.toString(), self.origin, own, private)
        if question != self._asked:
            self._asked = question
            for button in (self.open_button, self.always_button):
                button.setEnabled(False)
            self._arm.start()
        self.place()

    def _armed(self):
        for button in (self.open_button, self.always_button):
            button.setEnabled(True)

    def place(self):
        """Over the top of its own page (in Split View, its own pane)."""
        if self.closed or sip.isdeleted(self.view) or sip.isdeleted(self.host_widget):
            return  # (answered: a layout change queued for its page doesn't bring it back)
        corner = self.view.mapTo(self.host_widget, QPoint(0, 0)) if self.host_widget.isAncestorOf(self.view) else QPoint()
        room = self.view.width() if self.host_widget.isAncestorOf(self.view) else self.host_widget.width()
        start, room = prompt_fit.clear(self.host_widget, corner.x(), room)
        prompt_fit.fit(self, self.words, self.buttons, self.icon, max(min(560, room - 24), 280))
        self.layout().activate()
        self.link.setText(self.link.fontMetrics().elidedText(short_link(self.url), Qt.TextElideMode.ElideRight,
                                                             max(self.link.width(), 60)))
        left = start + (room - self.width()) // 2
        prompt_fit.put(self, QPoint(left, prompt_fit.below_find(self.host_widget, left, self.width(),
                                                                corner.y() + prompt_fit.TOP)))
        if webengine.in_sight(self.view) and not self.isVisible() and not getattr(self, "_shown_once", False):
            self._shown_once = True
            motion.fade(self, True, motion.NORMAL)
            prompt_keys.shown(self)  # (VoiceOver says it; ⌥⇧⌘A reaches it)
        else:
            self.setVisible(webengine.in_sight(self.view))
        self.raise_()

    def eventFilter(self, obj, event):
        t = event.type()
        if obj is self.host_widget and t == QEvent.Type.Resize:
            self.place()
        elif obj is self.view and t in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.Resize, QEvent.Type.Move):
            QTimer.singleShot(0, lambda: not sip.isdeleted(self) and self.place())  # (once the layout has settled)
        return False


class ExternalLinks(QObject):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self._prompts: dict[int, ExternalPrompt] = {}
        self._declined: dict[tuple[int, str], float] = {}  # (view, scheme): when you said Cancel
        self._watched: set[int] = set()
        self._opened: dict[int, float] = {}                # view: when an allowed link last opened by itself

    def requested(self, page, url: QUrl, main_frame=True, redirect=False):
        """A page tried to open another app's link (it's been refused): ask, or open it if allowed."""
        view = webengine.view_of(page)
        if view is None or sip.isdeleted(view) or not webengine.in_sight(view):
            return  # (a page in the background doesn't get to ask)
        owner = view.window()
        if owner is not self.browser and isinstance(getattr(owner, "external_links", None), ExternalLinks):
            return owner.external_links.requested(page, url, main_frame, redirect)  # (another window's page)
        scheme = url.scheme().lower()
        now = time.monotonic()
        if now - self._declined.get((id(view), scheme), -1e9) < QUIET_AFTER_CANCEL:
            return  # (you just said no: a page asking again and again doesn't bring the card back)
        origin = origin_key(page.url())
        private = page.profile().isOffTheRecord()
        # (a window a page opened isn't the site's own: the page that opened it can send it anywhere, an app's link
        # included, and with the site's Always Allow that opened the app with no card: zoom.us opened, then its link)
        own = main_frame and not redirect and not getattr(page, "opened_by_a_page", False)
        # An email link, with Gmail chosen: a tab, no app, so nothing to ask. (A private window's isn't for a tab beside)
        if own and not private and email_links.where(self.browser.store.settings) == "gmail" and (compose := email_links.gmail(url)):
            if now - self._opened.get(id(view), -1e9) >= ALLOWED_GAP:
                self._opened[id(view)] = now
                self.browser.open_url(compose)
            return
        app = macos.app_for_url(url.toString())
        if app is None:
            getattr(owner, "toast", self.browser.toast)(f"No app on this Mac opens “{url.scheme()}:” links")
            return
        if own and not private and allowed(self.browser.store.settings, origin, scheme):
            if now - self._opened.get(id(view), -1e9) >= ALLOWED_GAP:
                self._opened[id(view)] = now
                self.browser.site_asked(page, f"app:{scheme}", "given")
                QDesktopServices.openUrl(url)
            return
        prompt = self._prompts.get(id(view))
        if prompt is None or sip.isdeleted(prompt):
            prompt = self._prompts[id(view)] = ExternalPrompt(self, view, self._host_for(view))
            view.destroyed.connect(lambda _=None, key=id(view): self._forget(key))
            if hasattr(view, "urlChanged") and id(view) not in self._watched:
                self._watched.add(id(view))
                view.urlChanged.connect(lambda url, v=view: self._moved(v, url))
        prompt.ask(url, origin, app, private, own=own, redirect=main_frame and redirect)

    def _moved(self, view, url):
        """Another site's page now: the last one's question goes with it. (Its own next page, or another part of the same
        site, as a meeting's link goes through, is still asking.)"""
        prompt = self._prompts.get(id(view))
        if prompt is None or sip.isdeleted(prompt):
            return
        asked = prompt.asked_on
        if asked and url.host() and url.host() != asked and not password_store.same_site(url.host(), asked):
            self._close(id(view))

    def _host_for(self, view):
        widget = view
        while widget is not None:
            if widget is self.browser.content:
                return widget
            widget = widget.parentWidget()
        return view.parentWidget() or view

    def answer(self, prompt, open_it, always=False):
        if open_it and not prompt.open_button.isEnabled():
            return  # (not yet: the question has only just changed)
        if open_it:
            if always and prompt.always_button.isVisible() and prompt.origin:
                set_allowed(self.browser.store.settings, prompt.origin, prompt.url.scheme().lower(), True)
                self.browser.store.schedule_save()
            QDesktopServices.openUrl(prompt.url)
            self.browser.site_asked(prompt.view.page(), f"app:{prompt.url.scheme().lower()}", "given")
        else:
            self.browser.site_asked(prompt.view.page(), f"app:{prompt.url.scheme().lower()}", "refused")
            self._declined[(id(prompt.view), prompt.url.scheme().lower())] = time.monotonic()
        self._close(id(prompt.view))

    def view_shown(self):
        """A tab came on screen (or went): each card shows only over its own page."""
        for prompt in list(self._prompts.values()):
            if not sip.isdeleted(prompt) and not sip.isdeleted(prompt.view) and not prompt.closed:
                prompt.setVisible(webengine.in_sight(prompt.view))

    def _forget(self, key):
        self._close(key)
        self._opened.pop(key, None)
        self._watched.discard(key)
        for declined in [k for k in self._declined if k[0] == key]:
            del self._declined[declined]

    def _close(self, key):
        prompt = self._prompts.pop(key, None)
        if prompt is not None and not sip.isdeleted(prompt):
            prompt.closed = True
            if not sip.isdeleted(prompt.host_widget):  # (closing the window: it can go first)
                prompt.host_widget.removeEventFilter(prompt)
            if not sip.isdeleted(prompt.view):
                prompt.view.removeEventFilter(prompt)
            motion.leave(prompt)  # (gone now, not whenever it's deleted)
            prompt.deleteLater()

# A page that couldn't be loaded: what went wrong in plain words, in your Space's colors, with a button to try again,
# in place of Chromium's own (dark or light by the system's setting, and nothing on it to press). Offline, the pages on
# screen load by themselves once you're back, where the system says when that is.
# Certificate warnings have a card of their own (cert_errors.py), and so have pages that crash (crash.py).

import qtawesome as qta
from PyQt6 import sip
from PyQt6.QtCore import QObject, Qt, QTimer, QUrl
from PyQt6.QtGui import QPainter
from PyQt6.QtWebEngineCore import QWebEngineLoadingInfo
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import webengine
from .devmode import is_dev_url
from .prompt_fit import breakable

STATUS = QWebEngineLoadingInfo.LoadStatus
OFFLINE, NO_NAME, REFUSED, NO_FILE, BLOCKED, ABORTED = -106, -105, -102, -6, -20, -3
TOO_SLOW = (-7, -118)
DROPPED = (-100, -101, -324)       # (closed, reset, or nothing sent back)
VPN = (-111, -130)                # (a tunnel or proxy that won't carry it)
CERTIFICATES = range(-299, -199)

GOING_MS = 120  # how long a card waits once something's coming in: UnreachablePages._coming

def words_for(code: int, url: str, waiting=False) -> tuple[str, str, str]:
    """(icon, title, what to do about it) for Chromium's `code`, loading `url`. `waiting`: whether it'll load by itself
    once you're back online."""
    q = QUrl(url)
    host = q.host().removeprefix("www.") or "this page"
    if code == OFFLINE:
        return "ph.wifi-slash", "You're offline", ("This page will load by itself when you're back online." if waiting
                                                   else "Check your connection, then try again.")
    if code == NO_FILE:
        return "ph.file-x", "That file isn't there", "It may have been moved, renamed or deleted."
    if code == BLOCKED:
        return "ph.prohibit", "This page was blocked", "An ad blocker or an extension stopped it from loading."
    # (above 0: the site's own answer, sent with no page to say so)
    if code in (401, 407):
        return "ph.lock-key", f"{host} needs a name and password", "Try again to sign in."
    if code == 403:
        return "ph.prohibit", f"{host} won't show this page", "You may need to sign in to the site first, or it isn't for you to see."
    if code in (404, 410):
        return "ph.file-x", "That page isn't there", f"{host} has nothing at this address. It may have been moved or deleted."
    if code == 429:
        return "ph.hourglass", f"{host} wants you to slow down", "It's had too many requests. Wait a few minutes, then try again."
    if code >= 500:
        return "ph.cloud-slash", f"{host} is having trouble", "Something went wrong on the site's side. Try again in a moment."
    if code == NO_NAME:
        return "ph.magnifying-glass", f"Can't find {host}", "Check the address for a typo. If it's right, the site may be down."
    if code == REFUSED and is_dev_url(url):
        at = host + (f":{q.port()}" if q.port() > 0 else "")
        return "ph.terminal-window", f"Nothing's running at {at}", "Start your server, then try again."
    if code in VPN:
        return "ph.shield-warning", "Your VPN or proxy isn't answering", "Connect it again, or turn it off, then try again."
    if code in TOO_SLOW:
        return "ph.hourglass", f"{host} took too long to answer", "It may be busy or down. Try again in a moment."
    if code in DROPPED or code == REFUSED:
        return "ph.cloud-slash", f"{host} didn't answer", "It may be down for now. Try again in a moment."
    return "ph.cloud-slash", f"Can't open {host}", "The site may be down, or its address may have changed."


class Unreachable(QWidget):
    """Covers Chromium's error page."""

    def __init__(self, view, manager):
        super().__init__(view)
        self.manager, self.view_ = manager, view
        self.code, self.url = 0, ""
        self.card = card = QFrame(self)
        card.setObjectName("CrashedCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(28, 24, 28, 22)
        layout.setSpacing(8)
        self.icon, self.title, self.detail, self.small = QLabel(), QLabel(), QLabel(), QLabel()
        for label, name in ((self.icon, ""), (self.title, "CrashedTitle"), (self.detail, "CrashedDetail"),
                            (self.small, "CrashedCode")):
            label.setObjectName(name)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(label is not self.icon)
        self.going = QTimer(self, singleShot=True, interval=GOING_MS, timeout=lambda: manager.gone(view))
        self.again = QPushButton("Try Again")
        self.again.setObjectName("CrashReload")
        self.again.clicked.connect(self.try_again)
        self.search = QPushButton("Search the Web")
        self.search.setObjectName("CardChoice")
        self.search.clicked.connect(lambda: manager.search_for(self))
        self.start = QPushButton()  # (a server of yours that isn't running: a terminal where it runs from)
        self.start.setObjectName("CardChoice")
        self.start.clicked.connect(lambda: self.starting())
        self.starting = lambda: None
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        for button in (self.search, self.start, self.again):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            buttons.addWidget(button)
        buttons.addStretch(1)
        for label in (self.icon, self.title, self.detail):
            layout.addWidget(label)
        layout.addSpacing(4)
        layout.addLayout(buttons)
        layout.addWidget(self.small)
        view.installEventFilter(self)

    def say(self, code, url, name):
        self.code, self.url = code, url
        icon, title, detail = words_for(code, url, self.manager.watching)
        self.icon.setPixmap(qta.icon(icon, color=self.manager.browser.theme.accent_text).pixmap(40, 40))
        self.title.setText(breakable(title) if " " not in title else " ".join(map(breakable, title.split(" "))))
        starts = self.manager.browser.gather("server_down", url) if code == REFUSED and is_dev_url(url) else []
        self.start.setVisible(bool(starts))
        if starts:
            text, where, self.starting = starts[0]
            self.start.setText(text)
            detail += f"\nIt last ran from {breakable(where)}"
        self.detail.setText(detail)
        self.small.setText(f"HTTP {code}" if code > 0 else name.removeprefix("net::"))
        self.search.setVisible(code == NO_NAME)
        self.going.stop()
        self.again.setText("Try Again")
        self.again.setEnabled(True)
        focused = QApplication.focusWidget()
        view = self.view_
        had = view.isVisible() and (focused is None or focused is view or view.isAncestorOf(focused))
        self._place()
        self.show()
        self.raise_()
        if had:  # (nothing on the page to type into: Return tries again. Not while you're typing elsewhere)
            self.again.setFocus(Qt.FocusReason.OtherFocusReason)

    def try_again(self):
        self.again.setText("Trying…")
        self.again.setEnabled(False)
        self.view_.reload()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.again.isEnabled():
            focused = self.focusWidget()
            (focused if isinstance(focused, QPushButton) else self.again).click()
            return
        super().keyPressEvent(event)

    def _place(self):
        host = self.parentWidget()
        self.setGeometry(0, 0, host.width(), host.height())
        self.card.setFixedWidth(max(min(420, self.width() - 24), 200))
        self.card.layout().invalidate()
        self.card.setFixedHeight(self.card.layout().totalHeightForWidth(self.card.width()))
        self.card.move((self.width() - self.card.width()) // 2, max((self.height() - self.card.height()) // 3, 20))

    def paintEvent(self, event):
        QPainter(self).fillRect(self.rect(), self.manager.browser.theme.top)

    def eventFilter(self, obj, event):
        if obj is self.parentWidget() and event.type() == event.Type.Resize:
            self._place()
        return False


class UnreachablePages(QObject):
    """Gives every page that can't be loaded its card."""

    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.cards = {}  # id(view) → Unreachable
        self.watching = False  # (told when you're back online)

    def attach(self, view):
        page = view.page()
        page.loadingChanged.connect(lambda info, v=view: self._loading(v, info))
        # (the card stays while it's tried again, or Chromium's page flashed up each time: gone once the new page's coming)
        page.loadProgress.connect(lambda n, v=view: 0 < n < 100 and self._coming(v))
        view.destroyed.connect(lambda _=None, key=id(view): self.cards.pop(key, None))

    def card(self, view) -> Unreachable | None:
        card = self.cards.get(id(view))
        return card if card is not None and not sip.isdeleted(card) else None

    def _coming(self, view):
        """Something's coming in: a page, or Chromium's own for its having failed again, which says so an instant later
        (the card then stays: it went and came back each time)."""
        card = self.card(view)
        if card is not None and not card.going.isActive():
            card.going.start()

    def gone(self, view):
        """Something's been coming for a moment: the card goes if it's a page. If it's Chromium's own for its having
        failed again, it stays, however late that's said. (On a busy computer it went, that page flashed up, and a new
        card came over it.)"""
        def there(kind):
            if kind != "chrome-error:" and not sip.isdeleted(self) and not sip.isdeleted(view):
                self.clear(view)
        view.page().runJavaScript("location.protocol", webengine.OURS, there)

    def _loading(self, view, info):
        if info.status() == STATUS.LoadStartedStatus:
            return
        code = info.errorCode()
        if info.status() != STATUS.LoadFailedStatus or not info.isErrorPage() or code == ABORTED or code in CERTIFICATES:
            self.clear(view)
            return
        if code == OFFLINE:
            self._watch()
        card = self.card(view)
        if card is None:
            card = self.cards[id(view)] = Unreachable(view, self)
        card.say(code, info.url().toString(), info.errorString())

    def clear(self, view):
        card = self.cards.pop(id(view), None)
        if card is not None and not sip.isdeleted(card):
            card.hide()
            card.deleteLater()

    def search_for(self, card):
        from .command_bar import search_url
        engine = self.browser.store.settings.get("search_engine", "google")
        card.view_.load(QUrl(search_url(QUrl(card.url).host().removeprefix("www."), engine)))

    # --- Back online -------------------------------------------------------------------------------------------

    def _watch(self):
        if self.watching:
            return
        try:
            from PyQt6.QtNetwork import QNetworkInformation
            if QNetworkInformation.loadDefaultBackend():
                QNetworkInformation.instance().reachabilityChanged.connect(self._reachability)
                self.watching = True
        except ImportError:
            pass

    def _reachability(self, now):
        from PyQt6.QtNetwork import QNetworkInformation
        if now == QNetworkInformation.Reachability.Online:
            self.online()

    def online(self):
        """Every page that failed for want of a connection is tried again."""
        for card in list(self.cards.values()):
            if not sip.isdeleted(card) and card.code == OFFLINE and card.again.isEnabled():
                card.try_again()

    def theme_changed(self):
        for card in list(self.cards.values()):
            if not sip.isdeleted(card):
                icon = words_for(card.code, card.url)[0]
                card.icon.setPixmap(qta.icon(icon, color=self.browser.theme.accent_text).pixmap(40, 40))
                card.update()

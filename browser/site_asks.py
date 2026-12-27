# Two things a website asks of the browser itself, each a card over its own page (passkeys.py's PageCard):
#
#   - A name and password, for a site the browser signs in to rather than a form in its page (HTTP authentication: a
#     router, a home server, a site still being tested), or a proxy. Qt wants the answer before its signal returns.
#     Waiting there for you to type would hold everything up, so it's turned down, the card comes, and the page is loaded
#     again with what you typed. Chromium then remembers it till Eclipse quits, as Chrome does.
#   - To save to a file or folder you opened with it (the File System Access API: Photopea, VS Code for the Web…).
#
# Nobody listening, Qt answers the first with an empty name, again and again (31 times, then "can't be reached": enough
# for a server to lock the account), and the second with a no.

from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, Qt, QTimer, QUrl
from PyQt6.QtNetwork import QAuthenticator
from PyQt6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton

from . import password_store, webengine
from .passkeys import PageCard, _escape, _gone
from .permissions import origin_key

HERE_ONLY = ("localhost", "127.0.0.1", "::1")


def turn_down(authenticator):
    """No name and password: the page is what the site shows without them. (Left alone, it's an empty name.)"""
    sip.assign(authenticator, QAuthenticator())


def refuse(page):
    """A page nobody's looking at (Page Watch, Read Later, a Moon): there's nobody to ask."""
    page.authenticationRequired.connect(lambda _url, authenticator: turn_down(authenticator))
    page.proxyAuthenticationRequired.connect(lambda _url, authenticator, _proxy: turn_down(authenticator))


class _Card(PageCard):
    """Shown while its page is."""

    def __init__(self, manager, view, host):
        super().__init__(manager, view, host)
        view.installEventFilter(self)

    def eventFilter(self, obj, event):
        if obj is getattr(self, "view", None) and event.type() in (QEvent.Type.Show, QEvent.Type.Hide):
            shown = event.type() == QEvent.Type.Show
            QTimer.singleShot(0, lambda: None if _gone(self) else self.place() if shown else self.hide())
        return super().eventFilter(obj, event)


class SignInCard(_Card):
    def __init__(self, manager, view, host, url, realm, proxy, wrong):
        super().__init__(manager, view, host)
        self.url, self.realm, self.proxy = url, realm, proxy
        self._set_icon("ph.lock-key")
        where = proxy or url.host() + (f":{url.port()}" if url.port() > 0 else "")
        self._text(f"{'The proxy ' if proxy else ''}<b>{_escape(where)}</b> wants you to sign in")
        if wrong:
            self._text("That name or password wasn't right. Try again.", detail=True)
        elif not proxy and url.scheme() == "http" and url.host() not in HERE_ONLY:
            self._text("This site isn't encrypted: others on the network could read what you type here.", detail=True)
        self.name, self.password = QLineEdit(), QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        for field, says in ((self.name, "Name"), (self.password, "Password")):
            field.setPlaceholderText(says)
            field.setAccessibleName(says)
            self.body.addWidget(field)
        self.name.returnPressed.connect(self.password.setFocus)
        self.password.returnPressed.connect(self._go)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.saved = [] if proxy else password_store.for_page(url.toString())
        if self.saved:
            use = QPushButton("Use Saved Password")
            use.clicked.connect(lambda: manager.use_saved(self))
            row.addWidget(use)
        row.addStretch(1)
        cancel, go = QPushButton("Cancel"), QPushButton("Sign In")
        cancel.clicked.connect(lambda: manager.cancel(self))
        go.setObjectName("PermissionAllow")
        go.setDefault(True)
        go.clicked.connect(self._go)
        row.addWidget(cancel)
        row.addWidget(go)
        self.body.addLayout(row)
        self.place()
        if webengine.in_sight(view) and view.window().isActiveWindow():
            self.name.setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.manager.cancel(self)
            return
        super().keyPressEvent(event)

    def _go(self):
        if self.name.text() or self.password.text():
            self.manager.sign_in(self, self.name.text(), self.password.text())


class SaveToCard(_Card):
    def __init__(self, manager, view, host, request):
        super().__init__(manager, view, host)
        self.request = request
        _kept, folder, writes = webengine.file_asked(request)
        path = Path(request.filePath().toLocalFile() or request.filePath().toString())
        site = QUrl(request.origin()).host() or "This page"
        self._set_icon("ph.folder-open" if folder else "ph.file-text")
        does = "change the files in" if folder and writes else "see the files in" if folder else \
            "save changes to" if writes else "open"
        self._text(f"<b>{_escape(site)}</b> wants to {does} <b>{_escape(path.name or str(path))}</b>")
        self._text(_escape(f"In {self._short(path.parent)}. Until you close the page."), detail=True)
        self._buttons(("Don't Allow", lambda: manager.answer(self, False), False),
                      ("Allow", lambda: manager.answer(self, True), True))
        self.arm()
        self.place()

    @staticmethod
    def _short(folder: Path) -> str:
        try:
            said = f"~/{folder.relative_to(Path.home())}".rstrip("/.") or "~"
        except ValueError:
            said = str(folder)
        return said if len(said) <= 48 else f"…/{folder.name}"


class SiteAsks(QObject):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self._cards = {}  # id(view) → its card
        self._given = {}  # id(view) → (place, name, password): typed, for the next time it asks
        self._trying = {}  # id(view) → the same, once the site's been given it
        self._declined = set()  # (id(view), place): Cancel there: not asked again till the page is loaded again
        self._bound = {}  # id(view) → where it's going, or last went
        self._files = {}  # id(view) → requests waiting behind the one asked about

    def attach(self, view):
        page = view.page()
        page.authenticationRequired.connect(lambda url, it, v=view: self._sign_in_asked(v, url, it))
        page.proxyAuthenticationRequired.connect(lambda url, it, proxy, v=view: self._sign_in_asked(v, url, it, proxy))
        page.fileSystemAccessRequested.connect(lambda request, v=view: self._file_asked(v, request))
        # (one load right after another isn't always said to have started, or not before it's asked for a password)
        page.navigationRequested.connect(lambda request, v=view: self._going(v, QUrl(request.url())) if request.isMainFrame() else None)
        page.loadStarted.connect(lambda v=view: self._left(v))
        view.loadFinished.connect(lambda ok, v=view: self._loaded(v, ok))
        view.destroyed.connect(lambda _=None, key=id(view): self._forget(key))

    def card_for(self, view):
        card = self._cards.get(id(view))
        return card if card is not None and not _gone(card) else None

    def _forget(self, key):
        for kept in (self._cards, self._given, self._trying, self._files, self._bound):
            kept.pop(key, None)
        self._declined = {(k, place) for k, place in self._declined if k != key}

    def _going(self, view, to):
        """On its way somewhere, or loading again; or sent on from there to somewhere else."""
        self._bound[id(view)] = to
        self._declined = {(k, place) for k, place in self._declined if k != id(view)}
        if isinstance(card := self.card_for(view), SignInCard):
            self._close(card)
            self._next_file(view)

    def _left(self, view):
        self._files.pop(id(view), None)  # (gone unanswered: a no)
        if isinstance(card := self.card_for(view), SaveToCard):
            self._close(card)

    def _close(self, card):
        if card is None:
            return
        if self._cards.get(id(card.view)) is card:
            del self._cards[id(card.view)]
        if card.isAncestorOf(card.window().focusWidget() or self.browser) and not _gone(card.view):
            card.view.setFocus()
        card.hide()
        card.deleteLater()

    def _put(self, view, make):
        self._close(self.card_for(view))
        self._cards[id(view)] = make(self.browser.permissions._host_for(view))

    # --- A name and password ---------------------------------------------------------------------------------------

    def _sign_in_asked(self, view, url, authenticator, proxy=""):
        key, url = id(view), QUrl(url)
        realm = authenticator.realm()
        place = (proxy, "") if proxy else (origin_key(url), realm)
        given = self._given.pop(key, None)
        if given is not None and given[0] == place:
            authenticator.setUser(given[1])
            authenticator.setPassword(given[2])
            self._trying[key] = given
            return
        tried = self._trying.pop(key, None)
        turn_down(authenticator)
        # (only the site the page is: a picture or an ad from somewhere else, asking for a password over this one's
        # page, is after this one's. Chrome's rule too)
        # (requestedUrl is where it set out for: http://router, when it's https://router that asks)
        pages = view.page().requestedUrl(), self._bound.get(key, QUrl()), view.url()
        if not proxy and origin_key(url) not in map(origin_key, pages):
            return
        if (key, place) in self._declined:
            return
        wrong = tried is not None and tried[0] == place

        def ask():
            if _gone(view) or isinstance(self.card_for(view), SignInCard):
                return
            self._put(view, lambda host: SignInCard(self, view, host, url, realm, proxy, wrong))
            if wrong:
                self.card_for(view).name.setText(tried[1])
        QTimer.singleShot(0, ask)

    def sign_in(self, card, name, password):
        view = card.view
        self._given[id(view)] = ((card.proxy, "") if card.proxy else (origin_key(card.url), card.realm), name, password)
        self._close(card)
        view.load(view.page().requestedUrl())

    def use_saved(self, card):
        login = card.saved[0]

        def fill():
            if not _gone(card):
                self.sign_in(card, login["username"], login["password"])
        self.browser.passwords._unlock(f"sign in to {password_store.site_of(card.url.toString())}", fill, card.view)

    def cancel(self, card):
        self._declined.add((id(card.view), (card.proxy, "") if card.proxy else (origin_key(card.url), card.realm)))
        view = card.view
        self._close(card)
        self._next_file(view)

    def _loaded(self, view, ok):
        tried = self._trying.pop(id(view), None)
        if ok and tried is not None and tried[0][0].startswith("http"):  # (it let you in: offered to be kept, as a form's)
            self.browser.passwords._sent(view, view.url().toString(), tried[1], tried[2])

    # --- A file or a folder ----------------------------------------------------------------------------------------

    def _file_asked(self, view, request):
        request = webengine.file_asked(request)[0]  # (Qt's own is gone once this returns)
        waiting = self._files.setdefault(id(view), [])
        waiting.append(request)
        if len(waiting) == 1:
            self._next_file(view)

    def _next_file(self, view):
        if (waiting := self._files.get(id(view))) and not isinstance(self.card_for(view), SignInCard):  # (that one first)
            self._put(view, lambda host: SaveToCard(self, view, host, waiting[0]))

    def answer(self, card, allow):
        view, waiting = card.view, self._files.get(id(card.view), [])
        if card.request in waiting:
            waiting.remove(card.request)
        card.request.accept() if allow else card.request.reject()
        self._close(card)
        self._next_file(view)

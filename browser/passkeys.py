# Passkeys and security keys (WebAuthn): signing in to a site with a key instead of a password.
#
# Two kinds:
#   - Passkeys Eclipse keeps itself (passkey_store.py), like Chrome's in Google Password Manager: made and used
#     here, checked with Touch ID or your Mac's password, kept in the Keychain, and backed up with a recovery
#     PIN. When a site asks, a card offers to save one, or to sign in with one, or to use a security key.
#   - Security keys (YubiKey and the like, over USB). Chromium talks to the key; Qt hands each step of that
#     conversation to the browser as a request that moves through states, and each is a card: which account,
#     the key's PIN (or a new one), "touch your security key", what went wrong with Try Again.
#
# A small script in each page (in the page's own world, wrapping navigator.credentials) hands every passkey
# request to another in a world of its own, which the site can't reach: that one says where the frame is, whether it may
# ask, and tells the browser, which answers it: with one of Eclipse's passkeys, by passing it on to Chromium
# for a security key, or with an error. What a site gets is made here, for the address Qt says the page is at;
# the page script only describes the request. Qt only hands over a security key's steps once one is plugged
# in, so until then the card says to plug one in, with Cancel.
#
# A sign-in form in an embedded frame can ask too, if the page around it lets it (allow="publickey-credentials-get"):
# the card says which page it's in, what's signed says so to the site, and only frames at that address are answered.
# A site may also use the passkeys of another of its company's domains, once that domain's own list says so
# (passkey_store.related).
#
# Passkeys kept in iCloud Keychain or on a phone can't be used yet: macOS lets a browser reach those only with
# an entitlement Apple grants browser makers (with a Developer ID), and Qt WebEngine doesn't connect to them.

import hmac
import json
import secrets
import sys
import weakref
from typing import NamedTuple

from PyQt6.QtCore import QEvent, QObject, QPoint, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWebEngineCore import QWebEngineScript, QWebEngineWebAuthUxRequest
from PyQt6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QStyle,
                             QStyleOptionButton, QStylePainter, QVBoxLayout, QWidget)

import qtawesome as qta

from . import brand, motion, owner, passkey_store, prompt_fit, prompt_keys, recovery, webengine, windows_hello
from .permissions import ARM_MS

WINDOWS = sys.platform == "win32"
LINUX = sys.platform == "linux"
HERE = "this PC" if WINDOWS else "this computer" if LINUX else "this Mac"


def check_name() -> str:
    """How it's checked that it's you ("": it isn't, on Linux with no recovery PIN)."""
    return ("Windows Hello" if WINDOWS else "Touch ID or your Mac's password" if not LINUX else
            "your recovery PIN" if owner.can() else "")


def can_check_owner() -> bool:
    return owner.can() or windows_hello.available()


def check_owner(view, reason: str, done) -> bool:
    """Touch ID or the Mac's password, the recovery PIN (owner.py), or Windows Hello: done(bool), later. False if it couldn't be asked."""
    if owner.can():
        return owner.ask(view, reason, done)
    return windows_hello.verify(int(view.window().winId()), f"Eclipse wants to {reason}", done)


R = QWebEngineWebAuthUxRequest
State, Failure = R.WebAuthUxState, R.RequestFailureReason
Pin, PinError = R.PinEntryReason, R.PinEntryError

FAILURES = {
    Failure.Timeout: "The security key didn't answer in time.",
    Failure.KeyNotRegistered: "This security key isn't registered with this site. Try another one.",
    Failure.KeyAlreadyRegistered: "This security key is already registered with this site. Try another one.",
    Failure.SoftPinBlock: "The security key is locked after too many wrong PINs. Unplug it and plug it back in to "
                          "try again.",
    Failure.HardPinBlock: "The security key is locked after too many wrong PINs. It needs to be reset.",
    Failure.AuthenticatorRemovedDuringPinEntry: "The security key was removed. Plug it back in and try again.",
    Failure.AuthenticatorMissingResidentKeys: "This security key can't keep a passkey for this site.",
    Failure.AuthenticatorMissingUserVerification: "This security key can't check it's you (it has no PIN or "
                                                  "fingerprint).",
    Failure.AuthenticatorMissingLargeBlob: "This security key can't keep what this site needs to store on it.",
    Failure.NoCommonAlgorithms: "This security key doesn't support what this site asks for.",
    Failure.StorageFull: "This security key is full. Remove a passkey from it to make room.",
    Failure.UserConsentDenied: "The security key said no.",
    Failure.WinUserCancelled: "Canceled.",
}
PIN_ERRORS = {
    PinError.WrongPin: "That PIN isn't right.",
    PinError.TooShort: "That PIN is too short.",
    PinError.InvalidCharacters: "That PIN has characters a key can't use.",
    PinError.SameAsCurrentPin: "The new PIN has to be different from the current one.",
    PinError.InternalUvLocked: "Too many tries with the fingerprint: use the PIN instead.",
}


MARK = "__eclipse_passkey__:"  # (how the page script's messages start)
SCRIPT_NAME = "eclipse-passkeys"
TOKEN = secrets.token_hex(16)  # (this launch's: see GUARD)
WORLD = webengine.OURS
# The browser's own half, in a world of its own: the page shares its document but none of its objects or functions, so
# nothing a site does to its own (it can get at a frame's before any script in it runs) reaches the token here, or
# changes what's said about who's asking. It takes the wrapper's requests (SOURCE), which are only what the site could
# say itself, adds where they're from, refuses what this frame isn't let ask, and passes the answers back.
# The two talk through an element that's in no page (each world has its own object for the same one), handed over as the
# page starts: an event on the document would stop working in a page that writes itself again (document.open).
GUARD = r"""
(() => {
  if (globalThis.__eclipsePasskeysIn === document) return;
  globalThis.__eclipsePasskeysIn = document;
  globalThis.__eclipsePasskeys = () => {};
  const ORIGIN = self.origin;  // ("null" when sandboxed, whatever its address says)
  if (ORIGIN === 'null' || !/^https?:$/.test(location.protocol)) return;
  const above = Array.from(location.ancestorOrigins || []);  // the page itself, a frame with only its own site around
  const PLACE = window === window.top ? 'page' : above.length && above.every(o => o === ORIGIN) ? 'same' : 'cross';
  const policy = document.featurePolicy, may = {};
  for (const kind of ['create', 'get'])
    may[kind] = policy ? policy.allowsFeature('publickey-credentials-' + kind) : PLACE !== 'cross';
  const say = said => console.debug(%(mark)s + %(token)s + ' ' + PLACE + ' ' + ORIGIN + ' ' + JSON.stringify(said));
  const NAME = Array.from(crypto.getRandomValues(new Uint8Array(12)), b => b.toString(16)).join('');
  const pending = new Map();  // the browser's name for a request → the wrapper's
  let line = null, next = 0;
  const reply = (id, answer) => line.dispatchEvent(
    new CustomEvent('answer', {detail: JSON.stringify({id, answer})}));
  const asked = event => {
    let said;
    try { said = JSON.parse(event.detail); } catch (error) { return; }
    if (!said || typeof said.id !== 'string') return;
    if (said.done) {
      for (const [name, id] of pending) if (id === said.id) { pending.delete(name); say({id: name, done: true}); }
      return;
    }
    if (said.kind !== 'create' && said.kind !== 'get') return;
    const conditional = said.conditional === true;
    if (!may[said.kind] || (said.kind === 'create' && PLACE === 'cross' && !navigator.userActivation.isActive)) {
      reply(said.id, {error: 'NotAllowedError', message: 'An embedded frame needs a click first'});
      return;
    }
    const name = NAME + '-' + ++next;
    pending.set(name, said.id);
    say({id: name, kind: said.kind, conditional, options: said.options});
  };
  document.addEventListener('eclipse-passkeys', event => {
    if (line || !event.relatedTarget) return;
    line = event.relatedTarget;
    line.addEventListener('ask', asked);
  });
  document.dispatchEvent(new Event('eclipse-passkeys-ready'));
  globalThis.__eclipsePasskeys = (name, answer) => {
    const id = pending.get(name);
    if (id === undefined) return;
    if (answer.use !== 'key') pending.delete(name);
    reply(id, answer);
  };
  // (a frame taken away takes its requests with it: the page's own go when it does, _left)
  if (PLACE !== 'page') window.addEventListener('pagehide', () => {
    for (const name of pending.keys()) say({id: name, done: true});
    pending.clear();
  });
})();
""" % {"mark": json.dumps(MARK), "token": json.dumps(TOKEN)}
# In the page's own world, before the site's scripts: every passkey request goes to the browser first (described:
# challenge, site, account, which passkeys the site will take), through GUARD, and waits for its answer: {credential} (one of Eclipse's: built into the objects a site expects),
# {use: "key"} (on to Chromium, for a security key; Cancel then aborts it), or {error, message}. Passkey
# autofill (mediation: "conditional": a sign-in page waiting in the background for you to pick a passkey)
# goes to the browser too, which only says anything if it has a passkey for the site. Sites ask whether this
# browser has passkeys of its own, and autofill, before offering them: it has both.
SOURCE = r"""
(() => {
  const credentials = navigator.credentials, PKC = window.PublicKeyCredential;
  if (!credentials || !PKC || self.origin === 'null' || !/^https?:$/.test(location.protocol)) return;
  // (what isn't let ask goes on to Chromium, which refuses it in its own words: GUARD is what holds)
  const policy = document.featurePolicy, may = {};
  for (const kind of ['create', 'get']) may[kind] = !policy || policy.allowsFeature('publickey-credentials-' + kind);
  const pending = new Map(), originals = {}, line = document.createElement('i');
  const meet = () => document.dispatchEvent(new FocusEvent('eclipse-passkeys', {relatedTarget: line}));
  document.addEventListener('eclipse-passkeys-ready', meet, {once: true});  // (whichever of the two runs first)
  meet();
  const say = said => line.dispatchEvent(new CustomEvent('ask', {detail: JSON.stringify(said)}));
  let next = 0;
  const b64 = value => {
    if (value == null) return null;
    const bytes = value instanceof ArrayBuffer ? new Uint8Array(value)
      : new Uint8Array(value.buffer, value.byteOffset, value.byteLength);
    let text = '';
    for (const byte of bytes) text += String.fromCharCode(byte);
    return btoa(text).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  };
  const unb64 = text => {
    const raw = atob(text.replace(/-/g, '+').replace(/_/g, '/'));
    const bytes = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
    return bytes.buffer;
  };
  const inputs = values => values ? {first: b64(values.first), second: b64(values.second)} : null;
  const prfOf = prf => prf ? {eval: inputs(prf.eval), by: Object.fromEntries(
    Object.entries(prf.evalByCredential || {}).map(([id, values]) => [id, inputs(values)]))} : null;
  // What the PRF extension refuses outright (WebAuthn 3, 10.1.4)
  const refused = (kind, key) => {
    const prf = key.extensions && key.extensions.prf;
    if (!prf) return null;
    const by = Object.keys(prf.evalByCredential || {}), allow = (key.allowCredentials || []).map(c => b64(c.id));
    if (kind === 'create' ? prf.evalByCredential : by.length && !allow.length)
      return new DOMException('evalByCredential needs allowCredentials', 'NotSupportedError');
    if (by.some(id => !allow.includes(id.replace(/=+$/, ''))))
      return new DOMException('evalByCredential names a passkey not in allowCredentials', 'SyntaxError');
    if ([prf.eval, ...Object.values(prf.evalByCredential || {})].some(v => v && v.first == null))
      return new TypeError('A PRF input needs a first value');
    return null;
  };
  const describe = (kind, key) => {
    const chosen = key.authenticatorSelection || {}, prf = prfOf(key.extensions && key.extensions.prf);
    return kind === 'create' ? {
      challenge: b64(key.challenge), rp: {id: key.rp && key.rp.id, name: key.rp && key.rp.name},
      user: {id: b64(key.user.id), name: key.user.name, displayName: key.user.displayName},
      algs: (key.pubKeyCredParams || []).map(p => p.alg), exclude: (key.excludeCredentials || []).map(c => b64(c.id)),
      attachment: chosen.authenticatorAttachment || null, userVerification: chosen.userVerification || 'preferred',
      credProps: !!(key.extensions && key.extensions.credProps), prf
    } : {
      challenge: b64(key.challenge), rpId: key.rpId || null, allow: (key.allowCredentials || []).map(c => b64(c.id)),
      userVerification: key.userVerification || 'preferred', prf
    };
  };
  const own = (object, values) => {
    for (const [name, value] of Object.entries(values)) Object.defineProperty(object, name, {value, enumerable: true});
    return object;
  };
  const build = (kind, made) => {
    const data = unb64(made.clientDataJSON);
    let response, json;
    if (kind === 'create') {
      const auth = unb64(made.authenticatorData), spki = unb64(made.publicKey);
      response = own(Object.create(AuthenticatorAttestationResponse.prototype), {
        clientDataJSON: data, attestationObject: unb64(made.attestationObject), getTransports: () => ['internal'],
        getAuthenticatorData: () => auth.slice(0), getPublicKey: () => spki.slice(0), getPublicKeyAlgorithm: () => -7});
      json = {clientDataJSON: made.clientDataJSON, attestationObject: made.attestationObject,
              authenticatorData: made.authenticatorData, transports: ['internal'], publicKey: made.publicKey,
              publicKeyAlgorithm: -7};
    } else {
      response = own(Object.create(AuthenticatorAssertionResponse.prototype), {
        clientDataJSON: data, authenticatorData: unb64(made.authenticatorData), signature: unb64(made.signature),
        userHandle: made.userHandle ? unb64(made.userHandle) : null});
      json = {clientDataJSON: made.clientDataJSON, authenticatorData: made.authenticatorData,
              signature: made.signature, userHandle: made.userHandle || null};
    }
    const extensions = made.credProps ? {credProps: {rk: true}} : {}, written = {...extensions};
    if (made.prf) {
      extensions.prf = {...made.prf};
      written.prf = made.prf;
      if (made.prf.results) extensions.prf.results = Object.fromEntries(
        Object.entries(made.prf.results).map(([name, value]) => [name, unb64(value)]));
    }
    return own(Object.create(PKC.prototype), {
      id: made.id, rawId: unb64(made.id), type: 'public-key', authenticatorAttachment: 'platform', response,
      getClientExtensionResults: () => extensions,
      toJSON: () => ({id: made.id, rawId: made.id, type: 'public-key', authenticatorAttachment: 'platform',
                      clientExtensionResults: written, response: json})});
  };
  for (const kind of ['create', 'get']) {
    const original = originals[kind] = credentials[kind].bind(credentials);
    credentials[kind] = function (options) {
      if (!options || !options.publicKey || !may[kind]) return original(options);  // (not let: Chromium refuses it)
      const conditional = options.mediation === 'conditional';
      if (conditional && kind !== 'get') return original(options);
      const theirs = options.signal;
      if (theirs && theirs.aborted) return Promise.reject(theirs.reason);
      let described, wrong;
      try {
        wrong = refused(kind, options.publicKey);
        described = describe(kind, options.publicKey);
      } catch (error) { return original(options); }
      if (wrong) return Promise.reject(wrong);
      const id = String(++next);
      return new Promise((resolve, reject) => {
        const request = {kind, options, resolve, reject, controller: null};
        pending.set(id, request);
        if (theirs) theirs.addEventListener('abort', () => {
          if (request.controller) return;  // (with a key: Chromium hears it through our signal)
          pending.delete(id);
          say({id, done: true});
          reject(theirs.reason);
        });
        say({id, kind, conditional, options: described});
      });
    };
  }
  line.addEventListener('answer', event => {
    const {id, answer} = JSON.parse(event.detail);
    const request = pending.get(id);
    if (!request) return;
    if (answer.use === 'key' && !request.controller) {
      const controller = request.controller = new AbortController(), theirs = request.options.signal;
      if (theirs) theirs.addEventListener('abort', () => controller.abort(theirs.reason));
      originals[request.kind]({...request.options, signal: controller.signal})
        .then(request.resolve, request.reject)
        .finally(() => { pending.delete(id); say({id, done: true}); });
      return;
    }
    if (answer.credential) {
      pending.delete(id);
      request.resolve(build(request.kind, answer.credential));
      return;
    }
    const error = new DOMException(answer.message || 'Cancelled', answer.error || 'NotAllowedError');
    if (request.controller) { request.controller.abort(error); return; }
    pending.delete(id);
    request.reject(error);
  });
  const yes = () => Promise.resolve(true), checks = __CHECKS__;
  Object.defineProperty(PKC, 'isUserVerifyingPlatformAuthenticatorAvailable', {value: () => Promise.resolve(checks)});
  Object.defineProperty(PKC, 'isConditionalMediationAvailable', {value: yes});
  Object.defineProperty(PKC, 'getClientCapabilities', {value: () => Promise.resolve({
    passkeyPlatformAuthenticator: true, userVerifyingPlatformAuthenticator: checks, conditionalCreate: false,
    conditionalGet: true, hybridTransport: false, relatedOrigins: true, 'extension:credProps': true,
    'extension:prf': true})});
})();
"""


def scripts() -> list[QWebEngineScript]:
    made = []
    for source, world in ((GUARD, WORLD), (SOURCE, webengine.THEIRS)):
        # (before the site's own scripts)
        # (a sign-in form in a frame: only where the page around it lets it ask)
        # (a site's told whether Eclipse can check it's you: said yes where it can't, it asked for a check, and got stuck)
        source = source.replace("__CHECKS__", "false" if LINUX and not owner.can() else "true")
        s = webengine.script(SCRIPT_NAME, source, world=world, frames=True)
        made.append(s)
    return made


def site_of(request) -> str:
    return (request.relyingPartyId() or "").removeprefix("www.") or "This site"


def pin_problem(pin: str, confirm: str | None, minimum: int) -> str:
    """What's wrong with a PIN before it's sent, or "" (confirm: the second copy, when setting a new one)."""
    if len(pin) < max(minimum, 1):
        return f"The PIN needs at least {max(minimum, 4)} characters."
    if confirm is not None and pin != confirm:
        return "The two PINs don't match."
    return ""


class PageCard(QFrame):
    """A card at the top of a page, like a permission's: an icon, what it says, and buttons."""
    WIDTH = 460

    def __init__(self, manager, view, host):
        super().__init__(host)
        self.manager, self.view, self.host_widget = manager, view, host
        self.setObjectName("PermissionPrompt")  # (looks like a permission's card)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 10, 8, 10)
        outer.setSpacing(10)
        self.icon = QLabel()
        outer.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        outer.addLayout(self.body, 1)
        host.installEventFilter(self)
        prompt_fit.make_way(self, host)

    def _clear(self):
        while self.body.count():
            item = self.body.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()  # (gone now, not when Qt next gets round to deleting it)
                item.widget().deleteLater()
            elif item.layout() is not None:
                QWidget().setLayout(item.layout())  # (takes the layout's widgets with it)

    def _text(self, html, detail=False):
        label = QLabel(html)
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)  # (a press on it drags the card)
        label.setWordWrap(True)
        if detail:
            label.setObjectName("PromptDetail")
        self.body.addWidget(label)
        return label

    def _buttons(self, *buttons):
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        for text, action, main in buttons:
            button = QPushButton(text)
            if main:
                button.setObjectName("PermissionAllow")
                button.setDefault(True)
            button.clicked.connect(action)
            row.addWidget(button)
        self.body.addLayout(row)

    def _set_icon(self, name):
        self.icon.setPixmap(qta.icon(name, color=self.manager.browser.theme.accent_text).pixmap(20, 20))

    def place(self):
        width = min(self.WIDTH, prompt_fit.clear(self.host_widget)[1] - 40)
        self.setFixedWidth(max(width, min(self.WIDTH, 280)))
        height = self.layout().heightForWidth(self.width())
        if height > 0:
            self.setFixedHeight(height)
        else:
            self.adjustSize()
        prompt_fit.put(self, self._spot(), self.moved_to is None)
        if webengine.in_sight(self.view) and not self.isVisible() and not getattr(self, "_shown_once", False):
            self._shown_once = True
            motion.fade(self, True, motion.NORMAL)
            prompt_keys.shown(self)  # (VoiceOver says it; ⌥⇧⌘A reaches it)
        else:
            self.setVisible(webengine.in_sight(self.view))
        self.raise_()

    def _left(self) -> int:
        start, room = prompt_fit.clear(self.host_widget)
        return start + (room - self.width()) // 2

    # Dragged by anything on it that isn't a button; a double-click puts it back. Where it's dragged to is kept as how
    # far across and down the room it has, so it's still in the page when the window's another size
    moved_to = None
    _grabbed = None

    def _room(self) -> tuple[int, int]:
        return max(self.host_widget.width() - self.width(), 0), max(self.host_widget.height() - self.height(), 0)

    def _spot(self) -> QPoint:
        across, down = self._room()
        if self.moved_to is None:
            return QPoint(self._left(), prompt_fit.below_find(self.host_widget, self._left(), self.width()))
        return QPoint(round(across * self.moved_to[0]), round(down * self.moved_to[1]))

    def _moved(self, to):
        """Dragged somewhere (None: put back)."""
        self.moved_to = to

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._grabbed = (event.globalPosition().toPoint(), self.pos(), False)
        event.accept()  # (never the page's, under it)

    def mouseMoveEvent(self, event):
        if self._grabbed is None:
            return
        start, was, going = self._grabbed
        by = event.globalPosition().toPoint() - start
        if not going and by.manhattanLength() < QApplication.startDragDistance():
            return
        if not going:
            self._grabbed = (start, was, True)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        across, down = self._room()
        self.move(min(max(was.x() + by.x(), 0), across), min(max(was.y() + by.y(), 0), down))

    def mouseReleaseEvent(self, event):
        grabbed, self._grabbed = self._grabbed, None
        if grabbed is not None and grabbed[2]:
            self.unsetCursor()
            across, down = self._room()
            self._moved((self.x() / across if across else 0.0, self.y() / down if down else 0.0))
        event.accept()

    def mouseDoubleClickEvent(self, event):
        self._moved(None)
        self.move(self._spot())
        event.accept()

    def eventFilter(self, obj, event):
        # (getattr: the page area can still be resizing while this card is being taken down)
        if obj is getattr(self, "host_widget", None) and event.type() == QEvent.Type.Resize:
            self.place()
        return False

    def arm(self):
        """A moment before its main buttons can be clicked, so a page can't put it up under a click meant for
        the page."""
        buttons = [b for b in self.findChildren(QPushButton) if b.objectName() in ("PermissionAllow", "PermissionPick")]
        for button in buttons:
            button.setEnabled(False)
        QTimer.singleShot(ARM_MS, lambda: [b.setEnabled(True) for b in buttons if not _gone(b)])


class _Pick(QPushButton):
    """One of a PickCard's choices: a quiet row, its text cut short with "…" where it doesn't fit."""

    def __init__(self, text):
        super().__init__(text)
        self.setObjectName("PermissionPick")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(text)

    def minimumSizeHint(self):
        return QSize(40, super().minimumSizeHint().height())  # (never as wide as its text: the card's width holds)

    def paintEvent(self, event):
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = self.fontMetrics().elidedText(option.text, Qt.TextElideMode.ElideRight, self.width() - 20)
        QStylePainter(self).drawControl(QStyle.ControlElement.CE_PushButton, option)


class PickCard(PageCard):
    """Something of yours a page could be filled in with (an account, a card, an address). It's an offer, not a
    question that needs an answer: small, in the page's top corner, the likeliest one there and the rest a click away."""
    WIDTH = 290
    SHOWN = 2  # (more than this: the first alone, then "3 more")
    PLACE_SETTING = "offer_card_place"  # (where you dragged one to: the next comes up there)

    def __init__(self, manager, view, host, icon, says, picks, frame=None, detail=""):
        """picks: (what it says, what to do) for each, the likeliest first."""
        super().__init__(manager, view, host)
        self.frame = frame
        self.icon.hide()  # (in a row with what it says instead: the choices go the card's whole width)
        self.layout().setContentsMargins(10, 8, 10, 10)
        self.layout().setSpacing(0)
        self.body.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(7)
        mark = QLabel()
        mark.setPixmap(qta.icon(icon, color=manager.browser.theme.accent_text).pixmap(15, 15))
        label = QLabel(says)
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)  # (a press on it drags the card)
        label.setWordWrap(True)
        away = QPushButton()
        away.setObjectName("PermissionClose")
        away.setIcon(qta.icon("ph.x", color=manager.browser.theme.panel_text))
        away.setIconSize(QSize(11, 11))
        away.setFixedSize(20, 20)
        away.setToolTip("Not now")
        away.setAccessibleName("Not now")
        away.clicked.connect(lambda: getattr(manager, "put_away", manager.close)(self))
        head.addWidget(mark)
        head.addWidget(label, 1)
        head.addWidget(away)
        self.body.addLayout(head)
        if detail:
            self._text(detail, detail=True)
        rows = []
        for text, action in picks:
            button = _Pick(text)
            button.clicked.connect(lambda _=False, do=action: do())
            self.body.addWidget(button)
            rows.append(button)
        for grip in (mark, label):
            grip.setCursor(Qt.CursorShape.OpenHandCursor)
        away.setCursor(Qt.CursorShape.PointingHandCursor)
        kept = manager.browser.store.settings.get(self.PLACE_SETTING)
        if isinstance(kept, list) and len(kept) == 2 and all(isinstance(n, (int, float)) and 0 <= n <= 1 for n in kept):
            self.moved_to = tuple(kept)
        self.rest = rows[1:] if len(rows) > self.SHOWN else []
        for button in self.rest:
            button.hide()
        self.more = None
        if self.rest:
            self.more = QPushButton(f"{len(self.rest)} more")
            self.more.setObjectName("PermissionMore")
            self.more.setCursor(Qt.CursorShape.PointingHandCursor)
            self.more.clicked.connect(self.show_rest)
            self.body.addWidget(self.more)
        self.arm()
        self.place()

    def show_rest(self):
        top = self.y()
        self.more.hide()
        for button in self.rest:
            button.show()
        self.layout().invalidate()
        self.place()
        self.move(self.x(), min(top, self._room()[1]))  # (it grows downward, where it is, while there's room)

    def _moved(self, to):
        super()._moved(to)
        store = self.manager.browser.store
        if to is None:
            store.settings.pop(self.PLACE_SETTING, None)
        else:
            store.settings[self.PLACE_SETTING] = [round(n, 4) for n in to]
        store.schedule_save()

    def _left(self) -> int:
        start, room = prompt_fit.clear(self.host_widget)
        return max(start + room - self.width() - 12, 0)


class PasskeyCard(PageCard):
    """The card for one request, at the top of its page."""

    def __init__(self, manager, view, host, request, waiting=None, offer=None):
        super().__init__(manager, view, host)
        self.request = request
        self.asker = waiting if waiting is not None else (offer or {}).get("asker")
        self.waiting = waiting  # (no request from Qt yet: who's asking, an Asker)
        self.offer = offer  # (one of Eclipse's own passkeys can answer it: what the site asked)
        if offer is not None:
            self.show_offer()
            return
        if request is None:
            self._waiting_for_a_key()
            return
        request.stateChanged.connect(self.show_state)
        self.show_state()

    def show_offer(self, checking=False):
        """One of Eclipse's passkeys can answer: save one, or sign in with one (or use a security key)."""
        self._clear()
        offer = self.offer
        site = _escape(offer["rp_id"].removeprefix("www."))
        key = ("Use a Security Key", lambda: self.manager.use_key(self), False)
        cancel = ("Cancel", lambda: self.manager.refuse(self, "NotAllowedError"), False)
        if checking:
            self._set_icon("ph.fingerprint")
            self._text(f"<b>{site}</b>")
            self._text(f"Checking it's you: use {check_name()}.", detail=True)
        elif offer.get("already"):
            self._set_icon("ph.key")
            self._text(f"You already have a passkey for <b>{site}</b> in Eclipse")
            self._buttons(("OK", lambda: self.manager.refuse(self, "InvalidStateError",
                                                               "A passkey for this account is already saved"), True))
        elif offer["kind"] == "create":
            user = offer["options"].get("user") or {}
            self._set_icon("ph.key")
            self._text(f"Save a passkey for <b>{site}</b>?")
            where = f"on {HERE}, with your recovery PIN" if recovery.is_set() else f"on {HERE}"
            self._text(f"For {_escape(user.get('name') or user.get('displayName') or 'your account')}. Eclipse keeps "
                       f"it {where}{f', and you sign in with {check_name()}' if check_name() else ''}.", detail=True)
            self._asked_from()
            self._buttons(key, cancel, ("Save Passkey", lambda: self.manager.use_eclipse(self), True))
        elif not offer["passkeys"]:
            self._set_icon("ph.key")
            self._text(f"<b>{site}</b> wants to sign you in with a passkey")
            self._text(f"You don't have a passkey for {site} in Eclipse yet. Sign in another way, then add a passkey "
                       f"in the site's settings and Eclipse will offer to save it. Or use a security key.", detail=True)
            self._asked_from()
            self._buttons(key, cancel)
        else:
            self._set_icon("ph.key")
            self._text(f"Sign in to <b>{site}</b> with your passkey?" if offer.get("conditional")
                       else f"Sign in to <b>{site}</b> with a passkey")
            self._asked_from()
            for passkey in offer["passkeys"]:
                button = QPushButton(passkey.get("user_name") or passkey.get("display_name") or "Your account")
                button.setObjectName("PermissionAllow")
                button.clicked.connect(lambda _=False, i=passkey["id"]: self.manager.use_eclipse(self, i))
                self.body.addWidget(button)
            if offer.get("conditional"):  # (the page keeps waiting: Not Now just puts the card away)
                self._buttons(("Not Now", lambda: self.manager.close(self), False))
            else:
                self._buttons(key, cancel)
        self.arm()
        self.place()

    def _asked_from(self):
        """Who's really asking, when it isn't simply the page you're on for its own site."""
        asker, rp_id = self.offer["asker"], self.offer["rp_id"]
        host = passkey_store.host_of(QUrl(asker.origin)).removeprefix("www.")
        said = []
        if self.offer.get("related"):
            said.append(f"Asked by {_escape(host)}, which {_escape(rp_id)} lists as one of its own sites.")
        if asker.top is not None:
            page = passkey_store.host_of(QUrl(asker.top)).removeprefix("www.")
            said.append(f"Asked by a part of this page that's from {_escape(host)}, not {_escape(page)}.")
        if said:
            self._text(" ".join(said), detail=True)

    def _waiting_for_a_key(self):
        site = _escape(passkey_store.host_of(QUrl(self.waiting.origin)).removeprefix("www.")) or "This site"
        self._set_icon("ph.key")
        self._text(f"<b>{site}</b> wants to use a passkey or security key")
        self._text(f"{brand.NAME} has no passkey of its own for this. If yours is on a security key, plug it in and "
                   "touch it. If it's in iCloud Keychain or on your phone, sign in another way: those can't be used "
                   "here yet.", detail=True)
        self._buttons(("Cancel", lambda: self.manager.cancel_waiting(self), False))
        self.place()

    def show_state(self, *_):
        request = self.request
        state = request.state()
        if state in (State.Completed, State.Cancelled):
            self.manager.close(self)
            return
        self._clear()
        site = site_of(request)
        cancel = ("Cancel", request.cancel, False)
        if state == State.SelectAccount:
            self._set_icon("ph.user-circle")
            self._text(f"Sign in to <b>{site}</b> as:")
            for name in request.userNames():
                button = QPushButton(name)
                button.clicked.connect(lambda _=False, n=name: request.setSelectedAccount(n))
                self.body.addWidget(button)
            self._buttons(cancel)
        elif state == State.CollectPin:
            self._pin_form(site)
        elif state == State.FinishTokenCollection:
            self._set_icon("ph.fingerprint")
            self._text(f"<b>{site}</b> wants to use your security key")
            self._text("Touch your security key to continue.", detail=True)
            self._buttons(cancel)
        elif state == State.RequestFailed:
            self._set_icon("ph.warning-circle")
            self._text(f"Couldn't use your security key with <b>{site}</b>")
            self._text(FAILURES.get(request.requestFailureReason(), "Something went wrong."), detail=True)
            self._buttons(("Close", request.cancel, False), ("Try Again", request.retry, True))
        else:  # (NotStarted: nothing to ask yet)
            self.hide()
            return
        self.place()

    def _pin_form(self, site):
        pin = self.request.pinRequest()
        new = pin.reason in (Pin.Set, Pin.Change)
        self._set_icon("ph.key")
        self._text({Pin.Set: f"<b>{site}</b> needs your security key to have a PIN. Choose one:",
                    Pin.Change: f"<b>{site}</b> needs a new PIN for your security key:"}.get(
                        pin.reason, f"Enter your security key's PIN for <b>{site}</b>"))
        first = QLineEdit()
        first.setEchoMode(QLineEdit.EchoMode.Password)
        first.setPlaceholderText("New PIN" if new else "PIN")
        self.body.addWidget(first)
        second = None
        if new:
            second = QLineEdit()
            second.setEchoMode(QLineEdit.EchoMode.Password)
            second.setPlaceholderText("New PIN again")
            self.body.addWidget(second)
        problem = PIN_ERRORS.get(pin.error, "")
        if pin.error == PinError.WrongPin and pin.remainingAttempts > 0:
            problem += f" {pin.remainingAttempts} tr{'y' if pin.remainingAttempts == 1 else 'ies'} left."
        note = self._text(problem, detail=True)
        note.setVisible(bool(problem))

        def send():
            wrong = pin_problem(first.text(), second.text() if second is not None else None, pin.minPinLength)
            if wrong:
                note.setText(wrong)
                note.show()
                self.place()
                return
            self.request.setPin(first.text())
        first.returnPressed.connect(send)
        if second is not None:
            second.returnPressed.connect(send)
        self._buttons(("Cancel", self.request.cancel, False), ("Continue", send, True))
        first.setFocus()




class Asker(NamedTuple):
    """Who a request is from: the page itself, or a frame in it."""
    id: str
    origin: str               # its address, as the script found it before the site's own scripts ran
    framed: bool = False
    top: str | None = None    # the page's address, for a frame inside another site's page


def _frames(frame):
    yield frame
    for child in frame.children():
        yield from _frames(child)


def _frames_of(view, asker) -> list:
    """The frames an answer to `asker` may go to, as Qt has them now: the page itself while it's still at that address,
    or the frames in it that are. (Which of those asked, the request's id says: only it has it.)"""
    main = view.page().mainFrame()
    if not asker.framed:
        return [main] if passkey_store.origin_of(view.url()) == asker.origin else []
    if asker.top is not None and passkey_store.origin_of(view.url()) != asker.top:
        return []
    return [f for f in _frames(main) if not f.isMainFrame() and passkey_store.origin_of(f.url()) == asker.origin]


def prf_asked(options, passkey_id=None) -> dict | None:
    """The PRF inputs meant for this passkey ({"first", "second"?}, base64url), or None: its own, or everyone's."""
    asked = options.get("prf")
    if not isinstance(asked, dict):
        return None
    by = asked.get("by") if isinstance(asked.get("by"), dict) else {}
    own = next((v for k, v in by.items() if passkey_id is not None and k.rstrip("=") == passkey_id), None)
    values = own if own is not None else asked.get("eval")
    if not isinstance(values, dict) or not isinstance(values.get("first"), str):
        return None
    found = {k: values[k] for k in ("first", "second") if isinstance(values.get(k), str)}
    try:
        for value in found.values():
            passkey_store.unb64url(value)
    except ValueError:
        return None
    return found


RELATED_MS, RELATED_BYTES = 10_000, 256 * 1024


class _Answer(QObject):
    """macOS's answer (Touch ID or the password), which comes on a thread of its own, brought back to Qt's."""
    answered = pyqtSignal(bool)


def _gone(widget) -> bool:
    from PyQt6 import sip
    return sip.isdeleted(widget)


def _escape(text) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Passkeys(QObject):
    """Every page's passkey and security key requests, each as a card over its page."""

    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self._cards: dict[int, PasskeyCard] = {}  # id(view) → its card
        self._waiting: dict[int, set[str]] = {}  # id(view) → the requests asked and not over
        self._profiles = []  # (weakly: a private window's goes with it)
        self._network = None  # (made the first time a site asks for another domain's passkey)

    def checks_changed(self):
        """A recovery PIN set: pages opened from now on hear that it can be checked that it's you."""
        from PyQt6 import sip
        for profile in [known() for known in self._profiles]:
            if profile is not None and not sip.isdeleted(profile):
                self.attach_profile(profile)

    def attach_profile(self, profile):
        self._profiles = [known for known in self._profiles if known() not in (None, profile)] + [weakref.ref(profile)]
        kept = profile.scripts()
        for old in kept.find(SCRIPT_NAME):
            kept.remove(old)
        for made in scripts():
            kept.insert(made)

    def attach(self, view):
        view.page().webAuthUxRequested.connect(lambda request, v=view: self._requested(v, request))
        view.page().console_message.connect(lambda message, v=view: self._said(v, message))
        view.page().loadStarted.connect(lambda v=view: self._left(v))
        view.destroyed.connect(lambda _=None, key=id(view): (self._cards.pop(key, None),
                                                             self._waiting.pop(key, None)))

    def _said(self, view, message, tries=0):
        """The script in a page (or a frame of it): a site asked for a passkey ({id, kind, options}), or one that went
        to a security key is over ({id, done})."""
        if not message.startswith(MARK):
            return
        try:
            token, place, origin, text = message[len(MARK):].split(" ", 3)
            if not hmac.compare_digest(token.encode(), TOKEN.encode()):
                return  # (not the browser's own script: something else in the page)
            said = json.loads(text)
            request_id = said["id"]
        except (ValueError, KeyError, TypeError, RecursionError):
            return
        if not isinstance(request_id, str) or place not in ("page", "same", "cross"):
            return
        card = self._cards.get(id(view))
        waiting = self._waiting.setdefault(id(view), set())
        if said.get("done"):
            waiting.discard(request_id)
            if card is not None and card.request is None and card.asker is not None and card.asker.id == request_id:
                self.close(card)
            return
        if said.get("kind") not in ("create", "get") or not isinstance(said.get("options"), dict):
            return
        if tries == 0:
            waiting.add(request_id)
        elif request_id not in waiting:
            return  # (given up while it waited to be heard)
        page = passkey_store.origin_of(view.url())
        asker = Asker(request_id, origin, place != "page", page if place == "cross" else None)
        if view.url().isEmpty() or not _frames_of(view, asker):
            # (a sign-in page asking as it arrives can speak before Qt's told the view its address: then which
            # site it is isn't known yet, so it's heard again in a moment)
            if tries < 20:
                QTimer.singleShot(50, lambda: not _gone(view) and self._said(view, message, tries + 1))
            return
        conditional = bool(said.get("conditional"))
        if card is not None:
            if card.request is not None or conditional:
                return  # (Qt's already asking about a security key, or the site asked outright: that card stays)
            if asker.framed and not (card.offer or {}).get("conditional") and \
                    not (card.asker is not None and card.asker.framed):
                self._answer(view, asker, {"error": "NotAllowedError", "message": "The page is asking already"})
                return  # (a frame doesn't take away what the page itself asked you)
            if card.asker is not None and not (card.offer or {}).get("conditional"):  # (autofill just goes on waiting)
                self._answer(view, card.asker, {"error": "NotAllowedError", "message": "Something else asked since"})
            self.close(card)
        self._asked(view, asker, said["kind"], said["options"], conditional)

    def _asked(self, view, asker, kind, options, conditional=False):
        """A site asked: offer one of Eclipse's passkeys if one can answer, or else a security key. Autofill
        (conditional) only ever offers Eclipse's, and says nothing when there are none, as a sign-in page that
        waits in the background for a passkey should be left alone."""
        url, profile = QUrl(asker.origin), view.page().profile()
        # (nor a page whose certificate you trusted anyway, or a frame in one: it may not be that site at all, and a
        # passkey's answer, signed for the real site, could be passed on to it)
        secure = all(passkey_store.secure(u) and not self.browser.certificates.overridden(u, profile)
                     for u in (url, view.url()))
        if not secure:
            if not conditional:
                self._answer(view, asker, {"use": "key"})  # (Chromium refuses it, as it should)
            return
        host = passkey_store.host_of(url)
        asked_for = (options.get("rp") or {}).get("id") if kind == "create" else options.get("rpId")
        rp_id = str(asked_for or host).lower()
        if passkey_store.rp_id_allowed(rp_id, host):
            self._offer(view, asker, kind, options, conditional, rp_id)
            return
        if conditional and not passkey_store.for_site(rp_id):
            return
        # Another domain's: only if that domain says this one's its own too
        self._ask_if_related(rp_id, asker.origin, lambda yes: self._related(view, asker, kind, options, conditional,
                                                                            rp_id, yes))

    def _related(self, view, asker, kind, options, conditional, rp_id, yes):
        if _gone(view) or asker.id not in self._waiting.get(id(view), ()) or not _frames_of(view, asker):
            return  # (left, or given up, while its list was fetched)
        if not yes:
            if not conditional:
                self._answer(view, asker, {"error": "SecurityError", "message": "That site isn't this page's"})
            return
        if self._cards.get(id(view)) is not None:  # (something else asked meanwhile)
            if not conditional:
                self._answer(view, asker, {"error": "NotAllowedError", "message": "Another request is waiting"})
            return
        self._offer(view, asker, kind, options, conditional, rp_id, related=True)

    def _ask_if_related(self, rp_id, origin, done):
        """Whether rp_id's own list (https://rp_id/.well-known/webauthn) names `origin`: done(bool). Asked without
        cookies or a word of which page it's for; anything but a proper answer is a no."""
        address = passkey_store.related_address(rp_id)
        if address is None:
            done(False)
            return
        if self._network is None:
            self._network = QNetworkAccessManager(self)
        request = QNetworkRequest(QUrl(address))
        A, manual = QNetworkRequest.Attribute, QNetworkRequest.LoadControl.Manual
        for attribute in (A.CookieLoadControlAttribute, A.CookieSaveControlAttribute, A.AuthenticationReuseAttribute):
            request.setAttribute(attribute, manual)
        request.setAttribute(A.RedirectPolicyAttribute, QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        request.setMaximumRedirectsAllowed(5)
        request.setTransferTimeout(RELATED_MS)
        reply = self._network.get(request)
        reply.downloadProgress.connect(lambda got, _all: reply.abort() if got > RELATED_BYTES else None)

        def finished():
            reply.deleteLater()
            kind = str(reply.header(QNetworkRequest.KnownHeaders.ContentTypeHeader) or "").split(";")[0].strip().lower()
            good = (reply.error() == QNetworkReply.NetworkError.NoError and reply.url().scheme() == "https"
                    and reply.attribute(A.HttpStatusCodeAttribute) == 200 and kind == "application/json")
            body = bytes(reply.readAll()) if good else b""
            done(good and len(body) <= RELATED_BYTES and passkey_store.related(body, origin))
        reply.finished.connect(finished)

    def _offer(self, view, asker, kind, options, conditional, rp_id, related=False):
        offer = {"asker": asker, "kind": kind, "rp_id": rp_id, "options": options, "conditional": conditional,
                 "related": related}
        if kind == "create":
            algs = [a for a in options.get("algs") or [] if isinstance(a, int)]
            if (algs and passkey_store.ES256 not in algs) or options.get("attachment") == "cross-platform":
                self._to_key(view, asker)  # (the site wants a security key, or what Eclipse can't make)
                return
            excluded = set(options.get("exclude") or [])
            offer["already"] = any(p["id"] in excluded for p in passkey_store.for_site(rp_id))
        else:
            allowed = [str(i) for i in options.get("allow") or []]
            offer["passkeys"] = [p for p in passkey_store.for_site(rp_id, allowed or None) if passkey_store.has_key(p)]
            if not offer["passkeys"] and conditional:
                return  # (nothing to offer: the page carries on as it is)
        if LINUX and options.get("userVerification") == "required" and not can_check_owner():
            if not conditional:  # (it takes only a passkey that checks it's you: a security key can, Eclipse can't here)
                self._to_key(view, asker)
            return
        if WINDOWS:
            windows_hello.look()  # (set up since Eclipse opened, maybe: known by the time a button's clicked)
        self._cards[id(view)] = PasskeyCard(self, view, self.browser.permissions._host_for(view), None, offer=offer)
        self._mention_if_hidden(view, "wants to use a passkey")

    def _answer(self, view, asker, answer):
        """Tell whoever asked, and nobody else: only frames still at its address hear it, and of those only the one
        with that request does anything with it."""
        if answer.get("use") != "key":
            self._waiting.get(id(view), set()).discard(asker.id)
            self.browser.site_asked(view.page(), "passkey", "refused" if "error" in answer else "given", QUrl(asker.origin))
        call = (f"location.origin === {json.dumps(asker.origin)} && window.__eclipsePasskeys && "
                f"window.__eclipsePasskeys({json.dumps(asker.id)}, {json.dumps(answer)})")
        for frame in _frames_of(view, asker):
            frame.runJavaScript(call, WORLD.value)  # (GUARD's world: it passes it on)

    def _to_key(self, view, asker):
        """On to Chromium, for a security key: the card says to plug one in."""
        self._answer(view, asker, {"use": "key"})
        self._cards[id(view)] = PasskeyCard(self, view, self.browser.permissions._host_for(view), None, asker)
        self._mention_if_hidden(view, "wants to use your security key")

    def use_key(self, card):
        self.close(card)
        self._to_key(card.view, card.asker)

    def refuse(self, card, error, message="Cancelled"):
        self._answer(card.view, card.asker, {"error": error, "message": message})
        self.close(card)

    def cancel_waiting(self, card):
        self._answer(card.view, card.asker, {"error": "NotAllowedError", "message": "Cancelled"})
        self.close(card)

    def use_eclipse(self, card, passkey_id=None):
        """Save a passkey, or sign in with one, once macOS has checked it's you (unless the site said not to)."""
        offer = card.offer
        site = offer["rp_id"].removeprefix("www.")
        wanted = offer["options"].get("userVerification", "preferred")
        # (the PRF extension's secrets are only ever given to someone checked, whatever the site said)
        if (wanted == "discouraged" and prf_asked(offer["options"], passkey_id) is None) or not can_check_owner():
            if wanted == "required":
                self.refuse(card, "NotAllowedError", f"T{HERE[1:]} can't check it's you")
                self.browser.toast("Set up Windows Hello in Windows' settings to use passkeys here" if WINDOWS else
                                   "Set a recovery PIN in Settings → Passwords to use passkeys here" if LINUX else
                                   "This Mac can't check it's you (Touch ID or its password), so the passkey "
                                   "can't be used")
                return
            self._finish(card, passkey_id, verified=False)
            return
        answer = self._checking = _Answer(self)  # (kept: macOS answers later)
        answer.answered.connect(lambda ok: self._checked(card, passkey_id, ok))
        card.show_offer(checking=True)
        reason = f"save a passkey for {site}" if offer["kind"] == "create" else f"use your passkey for {site}"
        if not check_owner(card.view, reason, answer.answered.emit):
            self._checked(card, passkey_id, False)

    def _checked(self, card, passkey_id, ok):
        if _gone(card) or self._cards.get(id(card.view)) is not card:
            return  # (the card went meanwhile: the page left, say)
        if ok:
            self._finish(card, passkey_id, verified=True)
        else:
            card.show_offer()  # (back to the question: try again, or something else)

    def _finish(self, card, passkey_id, verified):
        offer, view = card.offer, card.view
        options, asker = offer["options"], card.asker
        if not _frames_of(view, asker):  # (gone while it was checked it's you: nothing's made for nobody)
            self.close(card)
            return
        inputs = prf_asked(options, passkey_id)
        first = not passkey_store.all_passkeys()
        try:
            if offer["kind"] == "create":
                user, rp = options.get("user") or {}, options.get("rp") or {}
                made = passkey_store.create(offer["rp_id"], str(rp.get("name") or offer["rp_id"]),
                                            str(user.get("id") or ""), str(user.get("name") or ""),
                                            str(user.get("displayName") or ""), str(options.get("challenge") or ""),
                                            asker.origin, verified, asker.top, inputs)
                made["credProps"] = bool(options.get("credProps"))
            else:
                made = passkey_store.sign_in(passkey_id, str(options.get("challenge") or ""), asker.origin,
                                             verified, [str(i) for i in options.get("allow") or []], asker.top, inputs)
        except (OSError, StopIteration, ValueError) as error:
            self._answer(view, card.asker, {"error": "NotAllowedError", "message": "The passkey couldn't be used"})
            self.close(card)
            self.browser.toast(str(error) if isinstance(error, OSError) else "The passkey couldn't be used")
            return
        results = made.pop("prf", None)
        if isinstance(options.get("prf"), dict):
            made["prf"] = {**({"enabled": verified or can_check_owner()} if offer["kind"] == "create" else {}),
                           **({"results": results} if results else {})}
        self._answer(view, card.asker, {"credential": made})
        self.close(card)
        if offer["kind"] == "create":
            site = offer["rp_id"].removeprefix("www.")
            if first and not recovery.is_set():
                self.browser.toast(f"Passkey saved for {site}. Set a recovery PIN to get it back on another Mac",
                                   lambda: self.browser.open_settings("passwords"), "Set PIN")
            else:
                self.browser.toast(f"Passkey saved for {site}")

    def _mention_if_hidden(self, view, what):
        if not webengine.in_sight(view):
            tab = next((t for t in self.browser.store.all_tabs() if t.view is view), None)
            if tab is not None:
                self.browser.toast(f"{tab.label} {what} — switch to it to continue")

    def _requested(self, view, request):
        old = self._cards.pop(id(view), None)
        if old is not None:
            old.deleteLater()
        self._cards[id(view)] = PasskeyCard(self, view, self.browser.permissions._host_for(view), request)
        self._mention_if_hidden(view, "wants to use your security key")

    def _left(self, view):
        """The page is going: its requests went with it (Qt's own security key request ends itself)."""
        self._waiting.pop(id(view), None)
        card = self._cards.get(id(view))
        if card is not None and card.request is None:
            self.close(card)

    def view_shown(self):
        """A tab came on screen: show its card, if it has one, and hide the others'."""
        # (one gone with what it was on, a Little window moved into the main one, is let go: kept, every tab switch
        # after raised on it, and what came after in the switch was skipped)
        for key, card in list(self._cards.items()):
            if _gone(card) or _gone(card.view):
                del self._cards[key]
            else:
                card.setVisible(webengine.in_sight(card.view))

    def close(self, card):
        if _gone(card):
            self._cards = {k: c for k, c in self._cards.items() if c is not card}
            return
        if self._cards.get(id(card.view)) is card:
            del self._cards[id(card.view)]
        if not _gone(card.host_widget):
            card.host_widget.removeEventFilter(card)
        motion.fade(card, False, motion.FAST, done=card.deleteLater) if card.isVisible() else card.deleteLater()

    def card_for(self, view) -> PasskeyCard | None:
        return self._cards.get(id(view))

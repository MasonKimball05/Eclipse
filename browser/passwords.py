# Passwords on pages: filling them in, offering to save them, and Settings → Passwords & Passkeys.
#
# A small script in each page, in a world of its own the page can't see into, notices sign-in forms (a
# password field) and what's typed into them when they're sent, and fills them when asked. Its messages go
# straight to the browser, never to the console (webview.PASSWORD_CALL), and carry a token made fresh each
# launch, so a page can't pass itself off as the script.
#
# Nothing is filled by itself: a card offers your accounts for the site, and filling asks for Touch ID or
# the Mac's password (once each time Eclipse opens, or every time, as you choose). Only the page's own site,
# or its own subdomains, ever get a password, and never a page sent in the clear (http, other than this Mac's
# own). Saving: once a form is sent, a card offers to save (or update) what was typed, with Never for This Site.
#
# Sign-in forms in an embedded frame work too, but only a frame of the same site as the page around it (a
# sign-in frame from accounts.example.com on example.com): a frame from anywhere else, like an ad, is never
# offered a password, whatever the page. The frame's address comes from the script, which the page can't touch,
# and filling runs in that frame alone.

import json
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from PyQt6.QtCore import QObject, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtWebEngineCore import QWebEngineScript
from PyQt6.QtWidgets import QPushButton

from . import macos, net, password_store, passkey_store, prompts, recovery
from .page_menu import rounded
from .passkeys import PageCard, PickCard, _Answer, _escape, _gone
from .theme import MONO_CSS
from .webview import PASSWORD_CALL
from .timefmt import portable

SCRIPT_NAME = "eclipse-passwords"
FILL_SETTING, SAVE_SETTING, NEVER_SETTING, UNLOCK_SETTING = ("fill_passwords", "save_passwords",
                                                             "never_save_passwords", "password_unlock")
WORLD = 1  # (QWebEngineScript.ScriptWorldId.ApplicationWorld: the script's own, which the page can't see)

SOURCE = r"""
(() => {
  if (window.__eclipsePasswords) return;
  const TOKEN = %(token)s, MARK = %(mark)s, say = console.debug.bind(console);
  const framed = window !== window.top;
  const tell = data => say(MARK + JSON.stringify({token: TOKEN, ...data, ...(framed ? {frame: location.href} : {})}));
  const shown = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const passwords = () => [...document.querySelectorAll('input[type=password]')].filter(shown);
  // A form making a new password: marked so, or asking for it twice (password and confirm)
  const newPasswords = () => {
    const fields = passwords();
    const marked = fields.filter(f => /new-password/.test(f.getAttribute('autocomplete') || ''));
    if (marked.length) return marked;
    const together = fields.filter(f => f.form && fields.filter(o => o.form === f.form).length === 2);
    return together;
  };
  const userFor = pass => {
    const scope = pass.form || document;
    let found = null;
    for (const input of scope.querySelectorAll('input')) {
      const type = (input.getAttribute('type') || 'text').toLowerCase();
      if (!['text', 'email', 'tel'].includes(type) || !shown(input)) continue;
      if (input.compareDocumentPosition(pass) & Node.DOCUMENT_POSITION_FOLLOWING) found = input;
    }
    return found || document.querySelector('input[autocomplete~=username]');
  };
  // A sign-in that asks for the username first, on a page of its own (Google's, Microsoft's)
  const isUser = input => /(^|\s)username(\s|$)/.test(input.getAttribute('autocomplete') || '');
  const users = () => [...document.querySelectorAll('input')].filter(input => shown(input) && (isUser(input) ||
    (input.getAttribute('type') || '').toLowerCase() === 'email' ||
    /(user|email|login|identifier)/i.test((input.name || '') + ' ' + (input.id || ''))));
  // Whether a field like that is for signing in: 'yes', 'no' (signing up, a newsletter), or 'maybe' (offered only
  // once it's clicked). Any email box used to do, and a front page's "Enter your email" got a card by itself
  const NOT_IN = /sign[-_ ]?up|regist|\bjoin|subscri|newsletter|creat\w*[-_ ]+(\w+[-_ ]+)?account|get started|wait[-_ ]?list|contact|search|invite/i;
  const IN = /log[-_ ]?[io]n|sign[-_ ]?in|\bauth(n|z|enticat\w*|oriz\w*)?\b|\bsso\b|identif|\bsession|passw/i;
  const signsIn = input => {
    if (isUser(input)) return 'yes';
    const form = input.form;
    const said = [input.name, input.id, input.placeholder, input.getAttribute('aria-label')];
    if (form) {
      said.push(form.getAttribute('action'), form.getAttribute('id'), form.getAttribute('name'), form.className);
      for (const button of form.querySelectorAll('button, input[type=submit]'))
        if ((button.type || 'submit') === 'submit') said.push(button.textContent || button.value);
    }
    const about = said.filter(Boolean).join(' ');
    if (NOT_IN.test(about)) return 'no';
    return IN.test(about) || IN.test(location.hostname + location.pathname) ? 'yes' : 'maybe';
  };
  const loneUser = () => {
    const found = users();
    return found.find(u => signsIn(u) === 'yes') || found.find(u => signsIn(u) === 'maybe') || found[0];
  };
  // Clicked while it's empty: your accounts, even after Not Now. Typed in: you're doing it yourself
  const onUse = (field, step) => {
    if (!field || field.__eclipseUsed) return;
    field.__eclipseUsed = true;
    field.addEventListener('pointerdown', () => {
      if (!field.value) tell({kind: 'form', asked: true, ...(step && !passwords().length ? {step} : {})});
    }, true);
    field.addEventListener('input', event => { if (event.isTrusted) tell({kind: 'typing'}); }, true);
  };
  // A two-factor code's field: marked so, or named like one; or a row of one-character boxes, one per digit
  const CODE = /(one.?time|otp|totp|2fa|mfa|verification|auth.?code|security.?code|^code$|passcode)/i;
  const named = input => [input.name, input.id, input.getAttribute('aria-label'), input.placeholder]
    .some(text => text && CODE.test(text));
  const codeFields = () => {
    const inputs = [...document.querySelectorAll('input')].filter(input => shown(input) &&
      ['text', 'tel', 'number', ''].includes((input.getAttribute('type') || '').toLowerCase()));
    const marked = inputs.filter(i => /one-time-code/.test(i.getAttribute('autocomplete') || '') || named(i));
    const boxes = inputs.filter(i => i.maxLength === 1);
    if (boxes.length >= 4 && boxes.length <= 8 && (marked.length === 0 || marked.every(m => boxes.includes(m))))
      return boxes;
    return marked.slice(0, 1);
  };
  let announced = false;
  const look = () => {
    const fields = passwords();
    const fresh = newPasswords(), known = fields.filter(f => !fresh.includes(f));
    // (only new passwords: signing up, with no account to offer)
    if (known.length && announced !== 'password') { announced = 'password'; tell({kind: 'form'}); }
    for (const field of known) { onUse(field); onUse(userFor(field), 'username'); }
    if (!fields.length && announced !== 'code' && codeFields().length) {
      announced = 'code';
      tell({kind: 'form', step: 'code'});
      return;
    }
    if (!fields.length && !announced) {
      const user = loneUser();
      if (user) {
        const sure = signsIn(user);
        if (sure === 'yes') { announced = 'username'; tell({kind: 'form', step: 'username'}); }
        if (sure !== 'no') onUse(user, 'username');
        if (!user.__eclipseWatched) {
          user.__eclipseWatched = true;
          const sent = () => { if (user.value) tell({kind: 'username', username: user.value}); };
          user.addEventListener('keydown', event => { if (event.key === 'Enter') sent(); }, true);
          if (user.form) user.form.addEventListener('submit', sent, true);
          (user.form || document).addEventListener('click', event => {
            const button = event.target.closest && event.target.closest('button, input[type=submit]');
            if (button) sent();
          }, true);
        }
      }
    }
    for (const field of newPasswords()) {
      if (field.__eclipseOffered) continue;
      field.__eclipseOffered = true;
      const offer = () => tell({kind: 'new-password'});
      field.addEventListener('focus', offer, true);
      field.addEventListener('pointerdown', offer, true);  // (focus doesn't come while the window's in the back)
    }
    for (const field of fields) {
      if (field.__eclipseWatched) continue;
      field.__eclipseWatched = true;
      const sent = () => {
        if (!field.value) return;
        const user = userFor(field);
        tell({kind: 'sent', username: user ? user.value : '', password: field.value,
              created: (field.getAttribute('autocomplete') || '').includes('new-password')});
      };
      if (field.form) field.form.addEventListener('submit', sent, true);
      field.addEventListener('keydown', event => { if (event.key === 'Enter') sent(); }, true);
      (field.form || document).addEventListener('click', event => {
        const button = event.target.closest && event.target.closest('button, input[type=submit]');
        if (button && (button.type || 'submit').toLowerCase() === 'submit') sent();
      }, true);
    }
  };
  const set = (input, value) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value);
    input.dispatchEvent(new Event('input', {bubbles: true}));
    input.dispatchEvent(new Event('change', {bubbles: true}));
  };
  Object.defineProperty(window, '__eclipsePasswords', {value: (token, username, password) => {
    if (token !== TOKEN) return false;
    const pass = passwords()[0];
    if (!pass) {  // (the username's own page)
      const user = loneUser();
      if (user && username) set(user, username);
      return !!user;
    }
    const user = userFor(pass);
    if (user && username) set(user, username);
    set(pass, password);
    return true;
  }});
  Object.defineProperty(window, '__eclipseCode', {value: (token, code) => {
    if (token !== TOKEN) return false;
    const fields = codeFields();
    if (fields.length > 1) fields.forEach((field, i) => set(field, code[i] || ''));
    else if (fields.length) set(fields[0], code);
    return fields.length > 0;
  }});
  Object.defineProperty(window, '__eclipseNewPassword', {value: (token, password) => {
    if (token !== TOKEN) return false;
    const fields = newPasswords();
    for (const field of fields) set(field, password);
    return fields.length > 0;
  }});
  look();
  let later = null;
  new MutationObserver(() => { clearTimeout(later); later = setTimeout(look, 300); })
    .observe(document.documentElement, {childList: true, subtree: true});
})();
"""


def script(token: str) -> QWebEngineScript:
    s = QWebEngineScript()
    s.setName(SCRIPT_NAME)
    s.setSourceCode(SOURCE % {"token": json.dumps(token), "mark": json.dumps(PASSWORD_CALL)})
    s.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    s.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
    s.setRunsOnSubFrames(True)
    return s


class FillCard(PickCard):
    """Your accounts for the site: pick one to fill it in (on a username's own page, just the username)."""

    def __init__(self, manager, view, host, logins, username_only=False, frame=None):
        self.username_only = username_only
        site = password_store.site_of(frame or view.url().toString())
        picks = []
        for login in logins[:8]:
            other = password_store.site_of(login["origin"])
            label = (login["username"] or "No username") + (f"  ·  {other}" if other != site else "")
            picks.append((label, lambda entry=login: manager.fill(self, entry)))
        super().__init__(manager, view, host, "ph.key", f"Sign in to <b>{_escape(site)}</b>", picks, frame)


class CodeCard(PickCard):
    """A two-factor code's page: the code for one of your accounts there, filled in."""

    def __init__(self, manager, view, host, logins, frame=None):
        site = password_store.site_of(frame or view.url().toString())
        super().__init__(manager, view, host, "ph.shield-check", f"Verification code for <b>{_escape(site)}</b>",
                         [(login["username"] or "Your account", lambda entry=login: manager.fill_code(self, entry))
                          for login in logins[:8]], frame)


def strong_password() -> str:
    """A strong password, in the style Apple's Passwords makes: three groups of six letters and digits, at least
    one capital and one digit (about 71 bits, and easy to read out if it ever has to be)."""
    alphabet = "abcdefghijkmnopqrstuvwxyz23456789"  # (no l, 0 or 1: nothing to mistake for another)
    while True:
        chars = [secrets.choice(alphabet) for _ in range(18)]
        chars[secrets.randbelow(18)] = secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ")
        text = "".join(chars)
        if any(c.isdigit() for c in text) and any(c.isupper() for c in text):
            return "-".join(text[i:i + 6] for i in (0, 6, 12))


class StrongCard(PageCard):
    """Making an account: a strong password, filled in for you, and saved when the form's sent."""

    def __init__(self, manager, view, host, password, frame=None):
        super().__init__(manager, view, host)
        self.password, self.frame = password, frame
        site = password_store.site_of(frame or view.url().toString())
        self._set_icon("ph.lock-key")
        self._text(f"Use a strong password for <b>{_escape(site)}</b>?")
        self._text(f"<span style='font-family: {MONO_CSS}; font-size: 13px'>{_escape(password)}</span><br>"
                   f"Eclipse saves it when you sign up.", detail=True)
        self._buttons(("Not Now", lambda: manager.close(self), False),
                      ("Use Strong Password", lambda: manager.use_strong(self), True))
        self.arm()
        self.place()


class SaveCard(PageCard):
    """Save (or update) what was just typed into the site."""

    def __init__(self, manager, view, host, url, username, password, existing):
        super().__init__(manager, view, host)
        self.url, self.username, self.password, self.existing = url, username, password, existing
        self.carries_over = True  # (the form usually sends you to a new page: the card stays for that)
        site = password_store.site_of(url)
        self._set_icon("ph.key")
        who = _escape(username) if username else "this site"
        if existing is not None:
            self._text(f"Update your saved password for <b>{who}</b> on <b>{_escape(site)}</b>?")
            self._buttons(("Not Now", lambda: manager.close(self), False),
                          ("Update", lambda: manager.save(self), True))
        else:
            self._text(f"Save your password for <b>{_escape(site)}</b>?")
            self._text(f"For {who}. Eclipse keeps it encrypted on this Mac, and fills it in after Touch ID or "
                       f"your Mac's password.", detail=True)
            self._buttons(("Never for This Site", lambda: manager.never(self), False),
                          ("Not Now", lambda: manager.close(self), False), ("Save", lambda: manager.save(self), True))
        self.arm()
        self.place()


class Passwords(QObject):
    """Every page's sign-in forms: filling, and offering to save."""

    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.token = secrets.token_hex(16)  # (new each launch: a page can't know it)
        self._cards = {}  # id(view) → its card
        self._unlocked = False  # (Touch ID passed since Eclipse opened)
        self._usernames = {}  # site → (username, when): typed on a sign-in's first page, for the password's
        self._made = {}  # site → a strong password Eclipse filled in: saved, without asking, once it's sent
        self._held = {}  # id(view) → a sign-in step the page announced while another card was asking you something
        self._put_away = set()  # (id(view), site): Not Now there: not offered again in that tab, till you ask
        self._never_private = set()  # sites you said never to save for, in a private window (this session only)

    @property
    def settings(self):
        return self.browser.store.settings

    def attach_profile(self, profile):
        scripts = profile.scripts()
        for old in scripts.find(SCRIPT_NAME):
            scripts.remove(old)
        scripts.insert(script(self.token))

    def attach(self, view):
        view.page().password_messages = lambda message, v=view: self._said(v, message)
        view.page().loadStarted.connect(lambda v=view: self._left(v))
        view.destroyed.connect(lambda _=None, key=id(view): self._forget(key))

    def _forget(self, key):
        self._cards.pop(key, None)
        self._put_away = {away for away in self._put_away if away[0] != key}

    def put_away(self, card):
        """Its ×: nothing's offered by itself on this site in this tab any more. Clicking the field still asks."""
        self._put_away.add((id(card.view), password_store.site_of(card.frame or card.view.url().toString())))
        self.close(card)

    def _said(self, view, message, tries=0):
        try:
            said = json.loads(message[len(PASSWORD_CALL):])
        except ValueError:
            return
        if not isinstance(said, dict) or not secrets.compare_digest(str(said.get("token", "")), self.token):
            return  # (not our script: a page making it up)
        if view.url().isEmpty() and tries < 20:
            # A page that's only just arrived can speak before Qt has told the view its address: with none, no
            # login would match, and the script says each thing once, so it's heard again once the address is in
            QTimer.singleShot(50, lambda: not _gone(view) and self._said(view, message, tries + 1))
            return
        profile = view.page().profile()
        frame_url = str(said.get("frame") or "") if isinstance(said, dict) else ""
        if any(self.browser.certificates.overridden(u, profile) for u in (view.url(), frame_url) if u):
            # A page whose certificate you chose to trust anyway (Visit Anyway): it may not be the site at all, so
            # nothing of yours is offered there, filled or saved, as in Chrome
            return
        private = _private(view)  # (filling works there; nothing of it is written down)
        url, frame = view.url().toString(), None
        if "frame" in said:  # (a form in an embedded frame: its own address, and only the page's own site's)
            frame = str(said["frame"])
            if not password_store.same_site(QUrl(frame).host(), QUrl(url).host()):
                return
            url = frame
        if said.get("kind") == "typing":
            if isinstance(self._cards.get(id(view)), FillCard):
                self.close(self._cards[id(view)])  # (typing it yourself: out of the way)
            return
        if said.get("kind") == "form" and said.get("step") != "code":
            away = (id(view), password_store.site_of(url))
            if said.get("asked"):
                self._put_away.discard(away)
                if isinstance(self._cards.get(id(view)), FillCard):
                    return  # (there already)
            elif away in self._put_away:
                return
        if said.get("kind") == "form" and not self._room_for(view, message):
            return  # (another card's asking you something: this step's heard once it's answered)
        if said.get("kind") == "form" and said.get("step") == "code":
            if self.settings.get(FILL_SETTING, True):
                found = password_store.codes_for_page(url)
                if found:
                    self._show(view, CodeCard(self, view, self._host(view), found, frame))
        elif said.get("kind") == "form":
            if self.settings.get(FILL_SETTING, True):
                found = password_store.for_page(url)
                if found:
                    self._show(view, FillCard(self, view, self._host(view), found,
                                              username_only=said.get("step") == "username", frame=frame))
        elif said.get("kind") == "new-password":
            card = self._cards.get(id(view))
            site = password_store.site_of(url)
            if (_fillable(url) and self.settings.get(SAVE_SETTING, True) and not isinstance(card, StrongCard)
                    and not private and site not in self.settings.get(NEVER_SETTING, [])):
                # (not in a private window, where nothing's written down, nor a site you said never to save for)
                self._show(view, StrongCard(self, view, self._host(view), strong_password(), frame))
        elif said.get("kind") == "username":
            if _fillable(url) and said.get("username") and not private:
                self._usernames[password_store.site_of(url)] = (str(said["username"])[:200], time.time())
        elif said.get("kind") == "sent":
            username = str(said.get("username") or "")[:200] or self._remembered(url)
            self._sent(view, url, username, str(said.get("password") or "")[:500])

    def _remembered(self, url) -> str:
        """The username typed on this site's sign-in first page, in the last quarter of an hour."""
        site = password_store.site_of(url)
        for other, (username, when) in list(self._usernames.items()):
            if time.time() - when > 15 * 60:
                del self._usernames[other]
            elif password_store.related(other, site):
                return username
        return ""

    def _sent(self, view, url, username, password):
        site = password_store.site_of(url)
        if self._made.get(site) == password and not _private(view):  # (the strong one Eclipse made: saved, as
            # Apple's and Chrome's do; a private window's never is)
            del self._made[site]
            try:
                password_store.add(url, username, password, source="Eclipse")
                self.browser.toast(f"Strong password saved for {site}")
            except (password_store.Locked, OSError):
                self.browser.toast("Your saved passwords need your recovery PIN first: Settings → Passwords")
            return
        if (not password or not _fillable(url) or not self.settings.get(SAVE_SETTING, True)
                or site in self.settings.get(NEVER_SETTING, []) or site in self._never_private):
            return  # (nothing typed, a page sent in the clear, or you said not to)
        page = QUrl(url)
        try:
            saved = [e for e in password_store.logins() if password_store.related(QUrl(e["origin"]).host(), page.host())
                     and password_store.same_port(e["origin"], page)]
        except password_store.Locked:
            return
        if any(e["username"] == username and e["password"] == password for e in saved):
            return  # (nothing new: saved already, here or elsewhere on the site)
        # Updated only if it's this very page's login (its origin): one of another part of the site (shop. for
        # example.com, or "http://") is a separate account, perhaps, and a new one is saved beside it instead
        origin = password_store._origin(url)
        existing = next((e for e in saved if e["username"] == username and e["origin"] == origin), None)
        self._show(view, SaveCard(self, view, self._host(view), url, username, password, existing))

    # --- Doing it --------------------------------------------------------------------------------------------

    def fill(self, card, login):
        site = password_store.site_of(card.frame or card.view.url().toString())
        if card.username_only:
            self._fill(card, login, with_password=False)  # (no password goes in: nothing to unlock)
            return
        self._unlock(f"fill your password for {site}", lambda: self._fill(card, login))

    def _still_for(self, card, login) -> bool:
        """After Touch ID: the card is still this page's, and the page (or frame) is still the login's site. The
        page may have gone somewhere else while you were touching the sensor; then nothing's filled."""
        if _gone(card) or self._cards.get(id(card.view)) is not card:
            return False
        here = QUrl(card.frame or card.view.url().toString())
        return (_fillable(here.toString()) and password_store.related(QUrl(login["origin"]).host(), here.host())
                and password_store.same_port(login["origin"], here))

    def _fill(self, card, login, with_password=True):
        if not self._still_for(card, login):
            return
        view = card.view
        if not with_password and not _private(view):
            self._usernames[password_store.site_of(card.frame or view.url().toString())] = (login["username"],
                                                                                            time.time())
        password = login["password"] if with_password else ""
        call = (f"window.__eclipsePasswords && window.__eclipsePasswords({json.dumps(self.token)}, "
                f"{json.dumps(login['username'])}, {json.dumps(password)})")
        if not _run_in(view, card.frame, call):
            self.browser.toast("That sign-in form isn't on the page any more")
            self.close(card)
            return
        if not _private(view):
            password_store.update(login["id"], last_used=time.time())
        self.close(card)

    def fill_code(self, card, login):
        site = password_store.site_of(card.frame or card.view.url().toString())
        self._unlock(f"fill your verification code for {site}", lambda: self._fill_code(card, login))

    def _fill_code(self, card, login):
        if not self._still_for(card, login):
            return
        code, _left = password_store.otp_code(login["otp"])  # (made now: after Touch ID, not when the card came)
        call = (f"window.__eclipseCode && window.__eclipseCode({json.dumps(self.token)}, {json.dumps(code)})")
        if not _run_in(card.view, card.frame, call):
            self.browser.toast("That form isn't on the page any more")
        self.close(card)

    def _unlock(self, reason, then):
        """Touch ID (or the Mac's password) first: once each time Eclipse opens, or every time."""
        every = self.settings.get(UNLOCK_SETTING, "launch") == "every"
        if (self._unlocked and not every) or not macos.can_verify_owner():
            then()
            return
        answer = self._checking = _Answer(self)

        def answered(ok):
            if ok:
                self._unlocked = True
                then()
        answer.answered.connect(answered)
        if not macos.verify_owner(reason, answer.answered.emit):
            self.browser.toast("This Mac couldn't check it's you")

    def use_strong(self, card):
        view = card.view
        call = (f"window.__eclipseNewPassword && window.__eclipseNewPassword({json.dumps(self.token)}, "
                f"{json.dumps(card.password)})")
        _run_in(view, card.frame, call)
        self._made[password_store.site_of(card.frame or view.url().toString())] = card.password
        self.close(card)

    def save(self, card):
        try:
            if getattr(card, "existing", None) is not None:
                # (this page's own login: its password changed. Another part of the site's was never "existing":
                # a new one's saved beside it, and both are offered)
                password_store.update(card.existing["id"], password=card.password)
            else:
                password_store.add(card.url, card.username, card.password, source="Eclipse")
        except (password_store.Locked, OSError) as error:
            self.browser.toast("Your saved passwords need your recovery PIN first: Settings → Passwords"
                               if isinstance(error, password_store.Locked) else str(error))
            self.close(card)
            return
        self.close(card)
        self.browser.toast(f"Password saved for {password_store.site_of(card.url)}")

    def never(self, card):
        site = password_store.site_of(card.url)
        if _private(card.view):
            self._never_private.add(site)  # (for this private session: in Settings for good, it kept where you'd been)
            self.close(card)
            return
        never = self.settings.setdefault(NEVER_SETTING, [])
        if site not in never:
            never.append(site)
            self.browser.store.schedule_save()
        self.close(card)

    # --- The cards -------------------------------------------------------------------------------------------

    def _host(self, view):
        return self.browser.permissions._host_for(view)

    def _room_for(self, view, message) -> bool:
        """Whether a sign-in's next step may have its card: one offering the last step (the username, a code) gives
        way to it; one asking you something (save this password?) is answered first, and the step's heard then.
        The page says each step once: dropped, a sign-in's password card or its code card never came."""
        card = self._cards.get(id(view))
        if card is None or _gone(card) or isinstance(card, (FillCard, CodeCard)):
            return True
        self._held[id(view)] = (view, message)
        return False

    def _show(self, view, card):
        old = self._cards.pop(id(view), None)
        if old is not None and not _gone(old):
            old.deleteLater()
        self._cards[id(view)] = card

    def _left(self, view):
        card = self._cards.get(id(view))
        if card is None:
            return
        if getattr(card, "carries_over", False):
            card.carries_over = False  # (once: the page the form sent you to)
            return
        self.close(card)

    def view_shown(self):
        for card in self._cards.values():
            if not _gone(card):
                card.setVisible(card.view.isVisible())

    def close(self, card):
        if self._cards.get(id(card.view)) is card:
            del self._cards[id(card.view)]
        if not _gone(card):
            card.host_widget.removeEventFilter(card)
            card.deleteLater()
        held = self._held.pop(id(card.view), None)  # (a step that came while it asked: heard now)
        if held is not None and not _gone(held[0]):
            QTimer.singleShot(0, lambda v=held[0], m=held[1]: not _gone(v) and self._said(v, m))

    def card_for(self, view):
        return self._cards.get(id(view))


def _frames(frame):
    yield frame
    for child in frame.children():
        yield from _frames(child)


def _run_in(view, frame_url, call) -> bool:
    """Run the script's call in the page, or in the frame at frame_url (False when that frame's gone). The frame
    is looked up again now: it may have moved on since the card appeared, and then it isn't the one asked about."""
    page = view.page()
    if frame_url is None:
        page.runJavaScript(call, WORLD)
        return True
    wanted = QUrl(frame_url).adjusted(QUrl.UrlFormattingOption.RemoveFragment)
    frame = next((f for f in _frames(page.mainFrame())
                  if not f.isMainFrame() and f.url().adjusted(QUrl.UrlFormattingOption.RemoveFragment) == wanted), None)
    if frame is None:
        return False
    frame.runJavaScript(call, WORLD)
    return True


CONCEALED = "org.nspasteboard.ConcealedType"  # (the mark clipboard history apps honor: nspasteboard.org)


def copy_secret(text: str):
    """Copy a password or code marked as one: plain, clipboard history apps (Maccy, Raycast, Alfred…) kept it for
    good, long after the minute it's left on the clipboard."""
    from PyQt6.QtCore import QMimeData
    from PyQt6.QtWidgets import QApplication
    data = QMimeData()
    data.setText(text)
    data.setData(CONCEALED, b"")
    QApplication.clipboard().setMimeData(data)


def _private(view) -> bool:
    try:
        return view.page().profile().isOffTheRecord()
    except (AttributeError, RuntimeError):
        return False


def _fillable(url: str) -> bool:
    q = QUrl(url)
    host = q.host().lower()
    return q.scheme() == "https" or (q.scheme() == "http" and (host == "localhost" or host.endswith(".localhost")))


# --- Settings → Passwords & Passkeys -------------------------------------------------------------------

class _Done(QObject):
    """Work done on another thread (asking macOS for Arc's key, which waits for you), brought back to Qt's."""
    done = pyqtSignal(object)


PIN_WIDTH = 400  # (the dialog's text, wrapped to this)


def _wrapped(text, hint=False):
    """A label that wraps at a set width (left to itself in a dialog, a wrapped label gets too little height and
    its last lines are cut off: at a set width, the dialog's layout knows how tall it is)."""
    from PyQt6.QtWidgets import QLabel
    label = QLabel(text)
    label.setWordWrap(True)
    if hint:
        label.setObjectName("Hint")
    label.setFixedWidth(PIN_WIDTH)
    return label


def _make_pin_dialog(parent, title, text, note, twice):
    """The recovery PIN dialog, and how to read it: (dialog, the first field)."""
    from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLayout, QLineEdit, QVBoxLayout
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    v = QVBoxLayout(dialog)
    v.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)  # (always just big enough for what it says)
    v.setContentsMargins(20, 18, 20, 16)
    v.setSpacing(10)
    v.addWidget(_wrapped(text))
    if note:
        v.addWidget(_wrapped(note, hint=True))
    fields = []
    for placeholder in (["Recovery PIN", "The same PIN again"] if twice else ["Recovery PIN"]):
        field = QLineEdit()
        field.setEchoMode(QLineEdit.EchoMode.Password)
        field.setPlaceholderText(placeholder)
        v.addWidget(field)
        fields.append(field)
    problem = _wrapped("", hint=True)
    problem.hide()
    v.addWidget(problem)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    v.addWidget(buttons)

    def accept():
        pin = fields[0].text()
        wrong = recovery.pin_problem(pin) if twice else ("" if pin else "Enter your recovery PIN.")
        if not wrong and twice and fields[1].text() != pin:
            wrong = "The two PINs don't match."
        if wrong:
            problem.setText(wrong)
            problem.show()
            return
        dialog.accept()
    buttons.accepted.connect(accept)
    buttons.rejected.connect(dialog.reject)
    return dialog, fields[0]


def _pin_dialog(parent, browser, title, text, twice, on_pin, note=""):
    """Asks for the recovery PIN (twice, for a new one): on_pin(pin) once it's given (not if cancelled). A native
    sheet where it can be (forms.py), else Qt's dialog."""
    from . import forms

    def given(_, values):
        pin = values.get("pin", "")
        wrong = recovery.pin_problem(pin) if twice else ("" if pin else "Enter your recovery PIN.")
        if not wrong and twice and values.get("again", "") != pin:
            wrong = "The two PINs don't match."
        if wrong:
            return wrong
        on_pin(pin)
        return None
    sections = [forms.section({"kind": "hint", "text": text},
                              {"id": "pin", "kind": "secret", "label": "Recovery PIN"},
                              {"id": "again", "kind": "secret", "label": "The same PIN again"} if twice else None,
                              footer=note)]
    form = forms.open_form(browser, title, sections, [{"id": "cancel", "label": "Cancel", "role": "cancel"},
                                                      {"id": "ok", "label": "OK", "role": "default"}],
                           given, width=460, height=320 if twice else 260, on_page=forms.native_page_of(parent))
    if form is not None:
        return form
    dialog, field = _make_pin_dialog(parent, title, text, note, twice)
    if dialog.exec():
        on_pin(field.text())
    return None


def login_from(values: dict) -> tuple[dict | None, str]:
    """A login from the native form's values: ({url, username, password, otp}, "") or (None, what's wrong)."""
    address = str(values.get("url", "")).strip()
    if address and "://" not in address:
        address = "https://" + address
    password, code = str(values.get("password", "")), str(values.get("otp", "")).strip()
    wrong = ("Enter the website's address." if not QUrl(address).host() else
             "Enter the password." if not password else
             "That isn't a setup key (it's letters A–Z and digits 2–7, or an otpauth:// link)."
             if code and not password_store.otp_link(code) else "")
    if wrong:
        return None, wrong
    return {"url": address, "username": str(values.get("username", "")).strip(), "password": password,
            "otp": password_store.otp_link(code) or ""}, ""


def _login_dialog(parent, browser, on_done, login=None):
    """Add a login by hand, or change one: on_done({url, username, password, otp}) once it's saved. A native sheet
    where it can be (forms.py), else Qt's dialog."""
    from . import forms

    def saved(_, values):
        made, wrong = login_from(values)
        if made is None:
            return wrong
        on_done(made)
        return None
    sections = [forms.section(
        {"id": "url", "kind": "text", "label": "Website", "value": login["origin"] if login else "",
         "placeholder": "https://example.com"},
        {"id": "username", "kind": "text", "label": "Username", "value": login["username"] if login else ""},
        {"id": "password", "kind": "secret", "label": "Password", "value": login["password"] if login else "",
         "shown_by": "show"},
        {"id": "show", "kind": "toggle", "label": "Show password", "value": False},
        {"id": "suggest", "kind": "action", "label": "", "title": "Suggest a Strong One"}),
        forms.section({"id": "otp", "kind": "text", "label": "Verification codes",
                       "value": login.get("otp", "") if login else "",
                       "placeholder": "Optional: the setup key under the site's QR code"})]
    form = forms.open_form(browser, "Edit Password" if login else "Add Password", sections, forms.save_buttons(), saved,
                           width=500, height=420, on_page=forms.native_page_of(parent),
                           on_field=lambda f, _id, _v: f.set({"password": strong_password(), "show": True}))
    if form is not None:
        return form
    made = _qt_login_dialog(parent, login)
    if made is not None:
        on_done(made)
    return None


def _qt_login_dialog(parent, login=None):
    """Add a login by hand, or change one (Qt's dialog): {url, username, password}, or None if cancelled."""
    from PyQt6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLayout, QLineEdit, QVBoxLayout
    dialog = QDialog(parent)
    dialog.setWindowTitle("Edit Password" if login else "Add Password")
    v = QVBoxLayout(dialog)
    v.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
    v.setContentsMargins(20, 18, 20, 16)
    form = QFormLayout()
    url = QLineEdit(login["origin"] if login else "")
    url.setPlaceholderText("https://example.com")
    username = QLineEdit(login["username"] if login else "")
    password = QLineEdit(login["password"] if login else "")
    password.setEchoMode(QLineEdit.EchoMode.Password)
    code = QLineEdit(login.get("otp", "") if login else "")
    code.setPlaceholderText("Optional: the setup key under the site's QR code")
    for field in (url, username, password, code):
        field.setMinimumWidth(320)
    show = QCheckBox("Show password")
    show.toggled.connect(lambda on: password.setEchoMode(QLineEdit.EchoMode.Normal if on
                                                         else QLineEdit.EchoMode.Password))
    suggest = QPushButton("Suggest a Strong One")
    suggest.clicked.connect(lambda: (password.setText(strong_password()), show.setChecked(True)))
    form.addRow("Website", url)
    form.addRow("Username", username)
    form.addRow("Password", password)
    form.addRow("", show)
    form.addRow("", suggest)
    form.addRow("Verification codes", code)
    v.addLayout(form)
    problem = _wrapped("", hint=True)
    problem.hide()
    v.addWidget(problem)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    v.addWidget(buttons)

    def accept():
        address = url.text().strip()
        if address and "://" not in address:
            address = "https://" + address
        wrong = ("Enter the website's address." if not QUrl(address).host() else
                 "Enter the password." if not password.text() else
                 "That isn't a setup key (it's letters A–Z and digits 2–7, or an otpauth:// link)."
                 if code.text().strip() and not password_store.otp_link(code.text()) else "")
        if wrong:
            problem.setText(wrong)
            problem.show()
            return
        url.setText(address)
        dialog.accept()
    buttons.accepted.connect(accept)
    buttons.rejected.connect(dialog.reject)
    if not dialog.exec():
        return None
    return {"url": url.text(), "username": username.text().strip(), "password": password.text(),
            "otp": password_store.otp_link(code.text()) or ""}


def settings_page(settings):
    """Passwords & Passkeys: the recovery PIN, importing, your passwords (after Touch ID), and your passkeys."""
    from PyQt6.QtCore import QFile
    from PyQt6.QtWidgets import (QApplication, QCheckBox, QFileDialog, QHBoxLayout, QLineEdit, QMenu,
                                 QVBoxLayout, QWidget)
    from .settings import _combo
    browser = settings.browser
    page = QWidget()
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)
    state = {"shown": False, "search": "", "breaches": None}  # (breaches: login id → times seen, once checked)

    def busy(work):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            return work()
        finally:
            QApplication.restoreOverrideCursor()

    def set_pin():
        def chosen(pin):
            browser.toast("Recovery PIN set" if busy(lambda: recovery.set_pin(pin))
                          else "Enter your current PIN with Recover… first" if recovery.needs_entering()
                          else "Couldn't keep the recovery PIN in the Keychain")
            fill()
        _pin_dialog(settings, browser, "Change Recovery PIN" if recovery.is_set() else "Set a Recovery PIN",
                    "With a recovery PIN, a locked copy of your passwords and passkeys goes into your backups, "
                    "so you can get them back on another Mac or after reinstalling.", True, chosen,
                    note=f"At least {recovery.MIN_PIN} characters. Keep it somewhere safe: nobody, not even "
                         f"Eclipse's maker, can open that copy without it.")

    def recover():
        def given(pin):
            brought = busy(lambda: recovery.unlock(pin))
            if brought is None:
                prompts.tell(settings, "Recover", "That isn't the recovery PIN these were saved with.", warning=True)
            else:
                browser.toast(f"Brought back {brought} password{'' if brought == 1 else 's'} and passkey"
                              f"{'' if brought == 1 else 's'}" if brought else "Everything's already here")
            fill()
        _pin_dialog(settings, browser, "Recover Passwords and Passkeys",
                    "Enter the recovery PIN you set on your other Mac.", False, given)

    def imported(rows, source):
        try:
            added, changed, same = password_store.import_rows(rows, source)
        except password_store.Locked:
            prompts.tell(settings, "Import", "Your saved passwords need your recovery PIN first.", warning=True)
            return False
        prompts.tell(settings, "Import", f"From {source}: {added} new, {changed} updated"
                                         f"{f', {same} you had already' if same else ''}.")
        fill()
        return True

    def from_browser(name):
        title = f"Import from {name}"

        def go():
            finished = _Done(page)

            def got(secret):
                if secret is None:
                    prompts.tell(settings, title, f"{name}'s passwords couldn't be opened (macOS wasn't allowed "
                                                  f"to share {name}'s key).", warning=True)
                    return
                try:
                    rows = busy(lambda: password_store.read_browser(name, secret))
                except (OSError, sqlite3.Error) as error:
                    prompts.tell(settings, title, f"Couldn't read {name}'s passwords: {error}", warning=True)
                    return
                imported(rows, name)
            finished.done.connect(got)
            threading.Thread(target=lambda: finished.done.emit(password_store.browser_secret(name)),
                             daemon=True).start()
        prompts.confirm(settings, title, f"macOS will ask whether Eclipse may use {name}'s key for its saved "
                        f"passwords. Click Allow (not Always Allow) to bring them over.", go, action="Continue")

    def from_file():
        path, _ = QFileDialog.getOpenFileName(settings, "Import Passwords", "", "Passwords export (*.csv)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8-sig") as f:
                rows = password_store.parse_csv(f.read())
        except (OSError, ValueError, UnicodeDecodeError) as error:
            prompts.tell(settings, "Import Passwords", str(error), warning=True)
            return
        if imported(rows, "a file"):
            prompts.confirm(settings, "Import Passwords", "That file holds every password in it as plain text. Move "
                            "it to the Trash?", lambda: QFile.moveToTrash(path), action="Move to Trash")

    def export():
        def chosen():
            prompts.confirm(settings, "Export Passwords", "The file will hold every saved password as plain text: "
                            "anyone who gets it can read them. Delete it once you've imported it where you're taking "
                            "them.", save, action="Export…")

        def save():
            path, _ = QFileDialog.getSaveFileName(settings, "Export Passwords",
                                                  # (not Documents: often synced to iCloud, in plain text)
                                                  str(Path.home() / "Downloads" / "Eclipse Passwords.csv"),
                                                  "Passwords export (*.csv)")
            if not path:
                return
            try:
                entries = password_store.logins()
                password_store.write_export(path, entries)
            except (password_store.Locked, OSError) as error:
                prompts.tell(settings, "Export Passwords", str(error) or "Your saved passwords are locked.",
                             warning=True)
                return
            browser.toast(f"Exported {len(entries)} password{'' if len(entries) == 1 else 's'}")
        answer = page._checking = _Answer(page)
        answer.answered.connect(lambda ok: ok and chosen())
        if not macos.can_verify_owner():
            chosen()
        elif not macos.verify_owner("export your saved passwords", answer.answered.emit):
            browser.toast("This Mac couldn't check it's you")

    def check_breaches():
        def checked(found):
            if isinstance(found, Exception):
                prompts.tell(settings, "Breached Passwords", f"Couldn't reach Have I Been Pwned: "
                             f"{net.describe(found)}.", warning=True)
                return
            entries = password_store.logins()
            state["breaches"] = {password_store.breach_key(p): n for p, n in found.items()}
            count = sum(1 for e in entries if e["password"] in found)
            browser.toast(f"{count} of your passwords {'has' if count == 1 else 'have'} turned up in data breaches: "
                          "worth changing" if count else "None of your passwords have turned up in a known breach")
            state["shown"] = True
            fill()

        def check():
            passwords = [e["password"] for e in password_store.logins()]
            finished = _Done(page)
            finished.done.connect(checked)

            def work():
                try:
                    finished.done.emit(password_store.breached(passwords))
                except Exception as error:  # (offline, the service down: say so)
                    finished.done.emit(error)
            threading.Thread(target=work, daemon=True).start()
            browser.toast("Checking your passwords against known breaches…")
        answer = page._checking = _Answer(page)
        answer.answered.connect(lambda ok: ok and check())
        if not macos.can_verify_owner():
            check()
        elif not macos.verify_owner("check your passwords against known breaches", answer.answered.emit):
            browser.toast("This Mac couldn't check it's you")

    def show_passwords():
        if state["shown"]:
            state["shown"] = False
            fill()
            return
        answer = page._checking = _Answer(page)

        def answered(ok):
            if ok:
                state["shown"] = True
                fill()
        answer.answered.connect(answered)
        if not macos.can_verify_owner():
            answered(True)
        elif not macos.verify_owner("show your saved passwords", answer.answered.emit):
            browser.toast("This Mac couldn't check it's you")

    def copy(login):
        clipboard = QApplication.clipboard()
        copy_secret(login["password"])
        browser.toast(f"Copied the password for {password_store.site_of(login['origin'])}: it's cleared in a minute")
        QTimer.singleShot(60_000, lambda: clipboard.text() == login["password"] and clipboard.clear())

    def copy_code(login):
        code, left = password_store.otp_code(login["otp"])
        clipboard = QApplication.clipboard()
        copy_secret(code)
        browser.toast(f"Copied the code for {password_store.site_of(login['origin'])}: good for {left} more seconds")
        QTimer.singleShot(60_000, lambda: clipboard.text() == code and clipboard.clear())

    def add_login():
        def made(login):
            try:
                saved = password_store.add(login["url"], login["username"], login["password"], source="Eclipse")
                if login["otp"]:
                    password_store.update(saved["id"], otp=login["otp"])
            except (password_store.Locked, OSError) as error:
                prompts.tell(settings, "Add Password", "Your saved passwords need your recovery PIN first."
                             if isinstance(error, password_store.Locked) else str(error), warning=True)
            fill()
        _login_dialog(settings, browser, made)

    def edit_login(login):
        def changed(new):
            password_store.update(login["id"], **new)
            fill()
        _login_dialog(settings, browser, changed, login)

    def remove_login(login):
        def gone():
            password_store.delete(login["id"])
            fill()
        prompts.confirm(settings, "Remove Password", f"Remove your saved password for "
                        f"{password_store.site_of(login['origin'])} ({login['username'] or 'no username'})?", gone,
                        action="Remove", destructive=True)

    def remove_passkey(passkey):
        site = passkey["rp_id"]

        def gone():
            passkey_store.delete(passkey["id"])
            fill()
        syncing = browser.feature("passkey_sync")
        elsewhere = " It goes from your other computers too." if syncing is not None and syncing.on() else ""
        prompts.confirm(settings, "Remove Passkey", f"Remove your passkey for {site} "
                        f"({passkey.get('user_name') or 'your account'})? You'll need another way to sign in to "
                        f"{site}.{elsewhere}", gone, action="Remove", destructive=True)

    def setting(key, value):
        browser.store.settings[key] = value
        browser.store.schedule_save()

    def sync_passkeys(on):
        feature = browser.feature("passkey_sync")
        setting(feature.setting, on)
        feature.setting_changed()
        refill_later.start()  # (not in the middle of the switch's own click)

    def unlock_theirs():
        def given(pin):
            came = busy(lambda: browser.feature("passkey_sync").unlock(pin))
            if came is None:
                prompts.tell(settings, "Sync Passkeys", "That isn't that computer's recovery PIN.", warning=True)
            else:
                browser.toast(f"{came} passkey{'' if came == 1 else 's'} came from your other computers" if came
                              else "Everything's already here")
            fill()
        _pin_dialog(settings, browser, "Passkeys from Your Other Computer",
                    "Enter the recovery PIN you set there. It's needed once, till it's changed.", False, given)

    def sync_rows():
        """Passkeys on your other computers: the switch, and any whose PIN hasn't been entered here."""
        feature = browser.feature("passkey_sync")
        if feature is None:
            return []
        box = QCheckBox()
        box.setChecked(bool(browser.store.settings.get(feature.setting)) and feature.possible())
        box.setEnabled(feature.possible())
        box.toggled.connect(sync_passkeys)
        engine = feature._engine()
        needs = ("Turn on Sync in General first." if engine is None or not engine.on() else
                 "Set a recovery PIN first: they're locked with it." if not recovery.is_set() else
                 "Enter your recovery PIN with Recover… first." if recovery.needs_entering() else
                 "Turn it on on each one. A copy locked with your recovery PIN goes in your iCloud Drive: anyone who got "
                 "hold of it could keep guessing at the PIN, so use a long one.")
        rows = [settings._row("Sync passkeys with your other computers", needs, box)]
        if feature.on() and feature.locked:
            names = ", ".join(sorted({f["name"] for f in feature.locked}))
            button = QPushButton("Unlock…")
            button.clicked.connect(unlock_theirs)
            rows.append(settings._row(f"Passkeys from {names}", "Locked with the recovery PIN you set there.", button))
        return rows

    def fill():
        while outer.count():
            item = outer.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        store_settings = browser.store.settings
        # The recovery PIN
        pin_button = QPushButton("Change PIN…" if recovery.is_set() else "Set PIN…")
        pin_button.clicked.connect(set_pin)
        if recovery.needs_entering():  # (Recover… with the PIN first: changing it now would lose what's waiting)
            pin_button.setEnabled(False)
            pin_button.setToolTip("Bring your passwords and passkeys back with your current PIN first")
        rows = [settings._row("Recovery PIN", "Set: your passwords and passkeys are in your backups, locked with it."
                              if recovery.is_set() else "Not set: your passwords and passkeys are only on this Mac.",
                              pin_button)]
        waiting = len(passkey_store.missing()) + (1 if password_store.needs_recovery() else 0)
        if waiting and recovery.is_set():
            back = QPushButton("Recover…")
            back.clicked.connect(recover)
            rows.append(settings._row("Bring back your passwords and passkeys",
                                      "They came from a backup or another Mac: your recovery PIN brings them back.",
                                      back))
        cards = [settings._card(rows)]
        # Passwords
        locked = password_store.needs_recovery()
        try:
            logins = [] if locked else password_store.logins()
        except password_store.Locked:
            logins, locked = [], True
        import_button = QPushButton("Import ▾")
        menu = QMenu(import_button)
        rounded(menu)
        for name in password_store.browsers_installed():
            menu.addAction(f"From {name}…", lambda _=False, n=name: from_browser(n))
        menu.addAction("From a File (Passwords, Chrome, Firefox…)…", from_file)
        import_button.setMenu(menu)
        export_button = QPushButton("Export…")
        export_button.clicked.connect(export)
        export_button.setEnabled(bool(logins))
        show_button = QPushButton("Hide" if state["shown"] else "Show…")
        show_button.clicked.connect(show_passwords)
        show_button.setEnabled(bool(logins))
        buttons = QWidget()
        h = QHBoxLayout(buttons)
        h.setContentsMargins(0, 0, 0, 0)
        add_button = QPushButton("Add…")
        add_button.clicked.connect(add_login)
        add_button.setEnabled(not locked)
        h.addWidget(import_button)
        h.addWidget(export_button)
        h.addWidget(add_button)
        h.addWidget(show_button)
        count = len(logins)
        about = ("Locked: they came from a backup and need your recovery PIN." if locked else
                 f"{count} saved, encrypted on this Mac. Showing them asks for Touch ID or your Mac's password."
                 if count else "None yet. Import them from Arc, or from a file exported by Passwords (File → Export "
                               "All Passwords), Chrome or Firefox.")
        fill_box, save_box = QCheckBox(), QCheckBox()
        fill_box.setChecked(store_settings.get(FILL_SETTING, True))
        fill_box.toggled.connect(lambda on: setting(FILL_SETTING, on))
        save_box.setChecked(store_settings.get(SAVE_SETTING, True))
        save_box.toggled.connect(lambda on: setting(SAVE_SETTING, on))
        ask = _combo([("launch", "Once each time Eclipse opens"), ("every", "Every time")],
                     store_settings.get(UNLOCK_SETTING, "launch"))
        ask.currentIndexChanged.connect(lambda: setting(UNLOCK_SETTING, ask.currentData()))
        saved_row = settings._row("Saved passwords", about, None)
        h.addStretch(1)
        saved_row.layout().itemAt(0).layout().addSpacing(6)
        saved_row.layout().itemAt(0).layout().addWidget(buttons)  # (under the words: four buttons beside them crushed them)
        rows = [saved_row,
                settings._row("Offer to fill passwords", "A card on a sign-in page offers your accounts for the site.",
                              fill_box),
                settings._row("Offer to save passwords", "After you sign in somewhere new.", save_box),
                settings._row("Ask for Touch ID before filling", None, ask)]
        breach_button = QPushButton("Check")
        breach_button.clicked.connect(check_breaches)
        breach_button.setEnabled(bool(logins))
        found = state["breaches"]
        rows.append(settings._row(
            "Breached passwords",
            ("Checked: " + (f"{sum(1 for e in logins if password_store.breach_key(e['password']) in found)} turned "
                            f"up in known data breaches (flagged below)." if found else
                            "none turned up in a known breach.") + " " if found is not None else "") +
            "Asks Have I Been Pwned, sending only the first 5 characters of each password's SHA-1 hash, never the "
            "password: the match is found on this Mac.", breach_button))
        never = store_settings.get(NEVER_SETTING, [])
        if never:
            clear = QPushButton("Clear")
            clear.clicked.connect(lambda: (setting(NEVER_SETTING, []), fill()))
            rows.append(settings._row("Never saved for", ", ".join(sorted(never)[:6]) + ("…" if len(never) > 6 else ""),
                                      clear))
        cards.append(settings._card(rows))
        if state["shown"] and logins:
            search = QLineEdit(state["search"])
            search.setPlaceholderText("Search")
            search.textChanged.connect(lambda text: (state.__setitem__("search", text), refill_later.start()))
            wanted = state["search"].lower()
            issues = password_store.health(logins, state["breaches"])
            reused = sum("reused" in found for found in issues.values())
            weak = sum("weak" in found for found in issues.values())
            leaked = sum("breached" in found for found in issues.values())
            summary = ((f"{leaked} in data breaches, " if leaked else "") +
                       f"{reused} reused on more than one site, {weak} easy to guess. Worth changing on those sites "
                       f"(Edit, then Suggest a Strong One)." if issues else "None reused, none easy to guess.")
            listed = [settings._row("", summary, search)]
            for login in sorted(logins, key=lambda e: (password_store.site_of(e["origin"]), e["username"])):
                site = password_store.site_of(login["origin"])
                if wanted and wanted not in site and wanted not in login["username"].lower():
                    continue
                actions = QWidget()
                a = QHBoxLayout(actions)
                a.setContentsMargins(0, 0, 0, 0)
                for label, act in (("Copy", lambda _=False, e=login: copy(e)),
                                   *([("Code", lambda _=False, e=login: copy_code(e))] if login.get("otp") else []),
                                   ("Edit", lambda _=False, e=login: edit_login(e)),
                                   ("Remove", lambda _=False, e=login: remove_login(e))):
                    button = QPushButton(label)
                    button.clicked.connect(act)
                    a.addWidget(button)
                flags = {"breached": "⚠︎ in a data breach", "reused": "⚠︎ reused", "weak": "⚠︎ easy to guess"}
                note = "".join(f" · {flags[i]}" for i in issues.get(login["id"], []))
                note += " · verification codes" if login.get("otp") else ""
                listed.append(settings._row(site, (login["username"] or "No username") + note, actions))
            cards.append(settings._card(listed))
        # iCloud Keychain
        icloud = QCheckBox()
        icloud.setEnabled(False)
        icloud.setToolTip("Waiting for Apple's approval")
        cards.append(settings._card([settings._row(
            "Use iCloud Keychain", "Coming once Apple approves Eclipse as a browser for it (macOS lets only approved "
                                   "browsers use iCloud Keychain). Passwords and passkeys saved here can then move "
                                   "over with macOS's import.", icloud)]))
        # Passkeys
        passkeys = sorted(passkey_store.all_passkeys(), key=lambda p: (p["rp_id"], p.get("user_name", "")))
        listed = []
        for passkey in passkeys:
            remove_button = QPushButton("Remove")
            remove_button.clicked.connect(lambda _=False, p=passkey: remove_passkey(p))
            when = time.strftime(portable("%b %-d, %Y"), time.localtime(passkey.get("created") or 0))
            note = ("" if passkey_store.has_key(passkey) else " · needs your recovery PIN" if recovery.is_set()
                    else " · not on this Mac (no recovery PIN was set)")
            listed.append(settings._row(f"Passkey · {passkey['rp_id']}",
                                        f"{passkey.get('user_name') or 'Your account'} · saved {when}{note}",
                                        remove_button))
        if not listed:
            listed = [settings._row("No passkeys yet", "When a site offers to make a passkey, Eclipse can save it: "
                                                       "you then sign in with Touch ID, no password to type.", None)]
        cards.append(settings._card([*sync_rows(), *listed]))
        outer.addWidget(settings._stack(*cards))

    refill_later = QTimer(page, singleShot=True, interval=250, timeout=fill)
    fill()
    return page

# What can be in a Moon (moons.py). A Kind makes a widget, says how big what's in it is, and says when that changes; the
# window round it does the rest. To add one: subclass Kind, and put it in KINDS under the name its records keep.
# (moon_native.py has the ones with no page in them, which are lighter still.)
#
# PagePiece, a piece of a live web page: the whole page is loaded in a view of its own, in the profile it was picked in
# (so signed in), laid out as wide as it was then, and everything but the piece made invisible. The view is moved about
# behind the Moon's window until the piece fills it, zoomed to its width. So the page's own layout and scripts go on as
# they would in a tab, and the piece is as live as it is there. Pages that don't update by themselves are loaded again
# every few minutes, a picture of the piece staying up meanwhile.
#
# A Moon should cost little to keep, and what a page weighs is mostly not the piece. Two things help (measured on real
# pages; taking things out once they'd loaded didn't, as the engine kept the memory):
#   - what's in frames (adverts, players, widgets) and video outside the piece is never loaded: _Lighter. A page that
#     turns out to need its frames, to sign you in say, is loaded with them after all, and remembered (`frames`)
#   - a piece that isn't changing by itself rests: its page is let go, its picture stays up, and the page is loaded
#     again when it's due. One seen to move (a clock, a live score, a video) is never rested, nor one you click in
#
# The piece is found again by what it was: its label if it has one, its path in the page, its classes, then its first
# words.

import json
import math
import secrets
import time

from PyQt6 import sip
from PyQt6.QtCore import QObject, QRect, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtQuickWidgets import QQuickWidget
from PyQt6.QtWebEngineCore import (QWebEnginePage, QWebEngineScript, QWebEngineUrlRequestInfo,
                                   QWebEngineUrlRequestInterceptor)
from PyQt6.QtWidgets import QLabel, QWidget

from . import dark_pages
from .moon_words import differs
from .models import TODAY, Tab
from .webview import DEFAULT_PROFILE, WebView

PLACED = "ECLIPSE_MOON_AT:"
RELOADS = [0, 1, 5, 15, 60]  # minutes
RELOAD_NAMES = {0: "Never", 1: "Every Minute", 5: "Every 5 Minutes", 15: "Every 15 Minutes", 60: "Every Hour"}
RELOAD = 5
REST_SETTING = "moon_rest"  # (on, unless you turned it off in Settings)
SAVING = 4  # (times as long between them, while saving energy)
GIVE_UP_MS = 20_000  # (loaded, and the piece still isn't there: said so)
PICTURE_MS = 1500
DRAWN_MS = 250
STEADY_MS = 1200
SAID_MS = 2500  # (its words the same this long: that's what it says now, and not halfway to it)
SAID_ANYWAY = 20  # seconds (one that never holds still, a price say: told as it is then)
SETTLED_MS = 6000  # (a page puts itself together at first: changing after that is changing)
WIDER, MOST_WIDENED = 0.03, 3  # another width, if it's this much off; and how often its zoom follows, each load
MOST_SIDE = 4000
REST_AFTER_MS = 45_000  # (in its place this long without changing)


class Kind(QObject):
    """What's in a Moon."""

    changed = pyqtSignal()   # what's in it is another size
    noted = pyqtSignal(str)  # something to say in its place ("" when there isn't any more)
    kept = pyqtSignal()      # `what` changed: it's to be saved

    # What it says now, for Alerts (moon_alerts.py): the words to compare with the last, and how to put it to you ("" for
    # what's different in them, None if it isn't news)
    says = pyqtSignal(str, object)
    pictured = pyqtSignal(object)  # (how it looks, now that it's all there: moon_looks.py)
    starts_over = pyqtSignal()  # (you set it to something else: what it says next is no change)

    TELLS = False  # it can say when it changes
    TELL = ("Tell Me When It Changes", "it changes")  # (in the menu; and after "You'll be told when")
    EVERY_TIME = False  # (each has a banner, seen the last or not: they're few, and each is said once)
    RULES = False  # …and you can say what counts (moon_rules.py)
    PAGE = True  # it has a page in it (and so takes a tab's memory)
    SCALES = (0.25, 5.0)  # how far from its full size it can be drawn

    def __init__(self, browser, what, parent):
        super().__init__(parent)
        self.browser, self.what = browser, what
        self.widget = QWidget()
        self.name = ""  # (yours for it, if you gave it one: set_name)
        self.words = ""  # (what it says, as last read; for RULES)

    @staticmethod
    def clean(what) -> dict | None:
        """Its part of the record, put right, or None if it can't be."""
        return what if isinstance(what, dict) else None

    def size(self) -> QSize:
        """How big it would be at full size."""
        return QSize(200, 100)

    def set_name(self, name):
        """You named it (or, "", took the name away)."""
        self.name = name

    @classmethod
    def can_tell(cls, what) -> bool:
        return cls.TELLS

    def tell(self, on):
        """You want to know when it changes (or don't)."""

    def how_often(self) -> str:
        """(After "You'll be told when it changes".)"""
        return ""

    def lay_out(self, size):
        """Its place is `size` now: fill it."""
        self.widget.setGeometry(0, 0, size.width(), size.height())

    def settled(self):
        """It's been moved, or made another size."""

    def start(self):
        """It's on the screen."""

    def stop(self):
        """It's going: let go of everything."""

    def open(self):
        """Double-clicked: where it's from."""

    def lets_clicks_in(self) -> bool:
        return False

    def fill_menu(self, menu, act):
        """Its own items, for the Moon's menu: act(menu, icon, text, slot)."""


# --- Only the piece, and where it is ---------------------------------------------------------------------------------

ISOLATE = r"""
(() => {
  window.__eclipseMoonStop?.();
  const WHAT = __WHAT__, SAY = '__SAY__', SETTLED = __SETTLED__, MOST = 2000;
  const style = document.createElement('style');
  // (invisible, not gone: the page is laid out as ever, and what's fixed over the piece, a header say, is out of the way)
  style.textContent = `
    html[data-eclipse-moon] { overflow: hidden !important; scroll-behavior: auto !important; }
    html[data-eclipse-moon]::-webkit-scrollbar { display: none !important; }
    html[data-eclipse-moon] body, html[data-eclipse-moon] body
      *:not([data-eclipse-piece]):not([data-eclipse-piece] *) { visibility: hidden !important; }
    html[data-eclipse-moon] body [data-eclipse-piece] { visibility: visible !important; opacity: 1 !important; }`;
  let piece = null, said = '';
  const shown = (el) => { const r = el.getBoundingClientRect(); return r.width >= 4 && r.height >= 4; };
  const bare = (text) => (text || '').replace(/\s+/g, '');
  const good = (el) => el && el.tagName === WHAT.tag && shown(el);
  const find = () => {
    const at = [WHAT.selector, WHAT.classes].map((s) => {
      try { return s ? document.querySelector(s) : null; } catch (e) { return null; } }).filter(good);
    const like = [...document.getElementsByTagName(WHAT.tag)];
    if (WHAT.label) {  // (its own label says more than where it is: another piece can be there now)
      const named = (e) => e.getAttribute(WHAT.label[0]) === WHAT.label[1];
      const el = at.find(named) || like.find((e) => named(e) && shown(e));
      if (el) return el;
    }
    if (at.length) return at[0];
    const start = bare(WHAT.text);
    // (textContent: what's invisible has no innerText)
    return (start.length >= 4 && like.find((e) => bare(e.textContent).startsWith(start) && shown(e))) || null;
  };
  const ground = (el) => {
    for (let node = el; node; node = node.parentElement) {
      const color = getComputedStyle(node).backgroundColor;
      const alpha = /^rgba\(.*,\s*([\d.]+)\)$/.exec(color);
      if (color !== 'transparent' && !(alpha && parseFloat(alpha[1]) < 0.5)) return color;
    }
    return '';
  };
  const say = (what) => { const text = JSON.stringify(what); if (text !== said) { said = text; console.log(SAY + text); } };
  // What it says, if you want to know when that changes. (Not part of what's said of its place: that lays it out again)
  let words = null;
  const tell = () => {
    const now = (piece.innerText || '').slice(0, MOST);
    if (now !== words) { words = now; console.log(SAY + JSON.stringify({words})); }
  };
  window.__eclipseMoonTells = __TELLS__;
  let told = false, looks = 0;  // (not to be told of, it's still read now and then: a rule for it needs its numbers)
  const look = () => {
    if (!document.body) return;
    if (!piece || !piece.isConnected || !shown(piece)) {
      piece?.removeAttribute?.('data-eclipse-piece');
      piece = find();
      if (!piece) return say({gone: true});  // (the rest stays invisible)
      piece.setAttribute('data-eclipse-piece', '');
      const color = ground(piece);
      if (color) document.documentElement.style.setProperty('background', color, 'important');
      watch.disconnect(); watch.observe(piece);
      changes.disconnect(); changes.observe(piece, {childList: true, characterData: true, subtree: true});
    }
    if (moves()) alive();
    for (const [need, what] of [['frames', 'iframe'], ['media', 'video, audio']])  // (it can come by one later)
      if (!needs[need] && (piece.matches(what) || piece.querySelector(what))) {
        needs[need] = true;
        console.log(SAY + JSON.stringify({needs: need}));
      }
    let r = piece.getBoundingClientRect();
    if (r.top < 0 || r.left < 0 || r.bottom > innerHeight || r.right > innerWidth) {
      piece.scrollIntoView({block: 'start', inline: 'nearest', behavior: 'instant'});
      r = piece.getBoundingClientRect();
    }
    const tells = window.__eclipseMoonTells;
    if (tells && !told) words = null;  // (said again, the same or not)
    told = tells;
    if (tells || looks++ % 10 === 0) tell();
    say({rect: [r.left, r.top, r.width, r.height].map((n) => Math.round(n * 2) / 2)});
  };
  document.documentElement.append(style);
  document.documentElement.setAttribute('data-eclipse-moon', '');
  const watch = new ResizeObserver(look);
  // Whether it changes by itself: said once (and which way: `frames`, it has some in it)
  const began = Date.now();
  let lively = false;
  const needs = {};
  const alive = () => { if (!lively && Date.now() - began > SETTLED) { lively = true; console.log(SAY + '{"lively": true}'); } };
  const changes = new MutationObserver(alive);
  const moves = () => piece.matches('canvas, video, iframe') || piece.querySelector('canvas, video, iframe') ||
    piece.getAnimations({subtree: true}).some((a) => a.playState === 'running');
  addEventListener('resize', look);
  const timer = setInterval(look, 700);
  window.__eclipseMoonStop = () => { clearInterval(timer); watch.disconnect(); changes.disconnect(); removeEventListener('resize', look); style.remove(); };
  look();
})();
"""


def every(minutes) -> str:
    return RELOAD_NAMES[minutes].lower()


def _number(value, low, high, default):
    fine = isinstance(value, (int, float)) and not isinstance(value, bool) and value == value
    return min(max(float(value), low), high) if fine else default


class _Lighter(QWebEngineUrlRequestInterceptor):
    """Keeps out what a Moon's page doesn't need for the piece: frames, and video and sound."""

    def __init__(self, parent, media):
        super().__init__(parent)
        kinds = QWebEngineUrlRequestInfo.ResourceType
        self.heavy = (kinds.ResourceTypeSubFrame,) if media else (kinds.ResourceTypeSubFrame, kinds.ResourceTypeMedia)

    def interceptRequest(self, info):
        if info.resourceType() in self.heavy:
            info.block(True)


class PagePiece(Kind):
    """A piece of a live page."""

    TELLS = RULES = True
    QUIET = False  # (never a sound, whatever its record says)
    WORLD = QWebEngineScript.ScriptWorldId.ApplicationWorld

    @staticmethod
    def clean(what):
        if not isinstance(what, dict) or not isinstance(what.get("url"), str) or \
                QUrl(what["url"]).scheme() not in ("http", "https") or not QUrl(what["url"]).host():
            return None
        text = lambda key, most: what[key][:most] if isinstance(what.get(key), str) else ""
        pair = lambda key: what[key] if isinstance(what.get(key), list) and len(what[key]) == 2 else (None, None)
        if not text("selector", 1000) or not text("tag", 80):
            return None
        label, size, view = pair("label"), pair("size"), pair("view")
        reload = what.get("reload")
        return {
            "url": what["url"][:4096], "profile": text("profile", 80) or DEFAULT_PROFILE,
            "selector": text("selector", 1000), "classes": text("classes", 1000), "tag": text("tag", 80),
            "label": [label[0][:40], label[1][:200]] if all(isinstance(part, str) for part in label) else None,
            "text": text("text", 40),
            "size": [round(_number(size[0], 4, MOST_SIDE, 200)), round(_number(size[1], 4, MOST_SIDE, 100))],
            "view": [round(_number(view[0], 200, MOST_SIDE, 1200)), round(_number(view[1], 200, MOST_SIDE, 800))],
            "reload": reload if reload in RELOADS and not isinstance(reload, bool) else RELOAD,
            "frames": what.get("frames") is True, "media": what.get("media") is True,
            "moves": what.get("moves") is True,  # (seen changing by itself, some time)
            "live": what.get("live") is True,
            "clicks": what.get("clicks") is True, "sound": what.get("sound") is True,
        }

    def __init__(self, browser, what, parent):
        super().__init__(browser, what, parent)
        self.rect = None  # (where the piece is on its page, once it's been found: [x, y, width, height])
        self.view = None
        self.cover = QLabel(self.widget)  # (how it last looked, while its page loads again)
        self.cover.setScaledContents(True)
        self.cover.hide()
        self._word = ""
        self._loaded = 0.0
        # How wide the piece is taken to be, which the page's zoom goes by. Not simply as it's measured: zooming lays the
        # page out again, which can change the piece's width by a hair, and that the zoom, and so on. (GitHub's went
        # round 168 times as it loaded, and came to 1.8 GB)
        self.wide, self._tall, self._widened = what["size"][0], 0, 0
        self._steady = QTimer(self, singleShot=True, interval=STEADY_MS, timeout=self._settle_width)
        self._timer = QTimer(self, interval=20_000, timeout=self._maybe_reload)
        self._lighter = None
        self.resting = False  # (its page let go, its picture up)
        self._place = None
        self.waiting = False  # (…and it's never been loaded: its turn is to come, moons.py)
        self._pictured = False
        self.lively = False   # (it changes by itself)
        self._rest = QTimer(self, singleShot=True, interval=REST_AFTER_MS, timeout=self.rest)
        self._lost = QTimer(self, singleShot=True, interval=GIVE_UP_MS, timeout=self._not_there)
        self.telling = False
        self._moving = 0.0  # (since when what it says has been changing)
        self._failed = False
        self._said = QTimer(self, singleShot=True, timeout=self._say_words)

    def size(self):
        return QSize(self.wide, max(round(self.rect[3] if self.rect else self.what["size"][1]), 1))

    def lay_out(self, size):
        super().lay_out(size)
        self.cover.setGeometry(0, 0, size.width(), size.height())
        if self.view is None:
            return
        left, top, width, height = self.rect or [0, 0, *self.what["size"]]
        scale = min(max(size.width() / self.wide, self.SCALES[0]), self.SCALES[1])  # (as far as a page zooms)
        across, down = self.what["view"]
        # (all of a tall one laid out; and only ever taller, in steps, as its height too can go by the window's)
        self._tall = min(max(down, self._tall, math.ceil(height / 200) * 200 if height > down else 0), MOST_SIDE)
        down = self._tall
        if abs(self.view.zoomFactor() - scale) > 0.001:
            self.view.setZoomFactor(scale)
        self.view.setGeometry(round(-left * scale), round(-top * scale), round(across * scale), round(down * scale))
        self.cover.raise_()

    # --- What it says ----------------------------------------------------------------------------------------------

    @classmethod
    def can_tell(cls, what):
        return bool(what["text"])  # (a picture, or a frame, has nothing to read)

    def tell(self, on):
        if on == self.telling:
            return
        self.telling = on
        if self.view is not None:
            self.view.page().runJavaScript(f"window.__eclipseMoonTells = {json.dumps(on)}", self.WORLD)
        elif on:
            self.wake()  # (to know what it says to begin with)

    def how_often(self):
        minutes = self.what["reload"]
        return "" if self.what["moves"] or self.what["live"] or not minutes else f" · it looks {every(minutes)}"

    def _hear_words(self, words):
        """They're what it says once they've stayed that way, and the page has had time to put itself together: loaded
        again, many are blank or half there at first."""
        if not self.telling:
            self.words = words
            return
        now = time.monotonic()
        if not self._said.isActive():
            self._moving = now
        if not self._said.isActive() or differs(self.words, words) and now - self._moving < SAID_ANYWAY:
            settling = round((self._loaded - now) * 1000 + SETTLED_MS)
            self._said.start(max(SAID_MS, settling))
        self.words = words

    def _say_words(self):
        if self.telling and self.view is not None and self.words.strip() and not self._lost.isActive():
            self.says.emit(self.words, "")

    # --- Its page ------------------------------------------------------------------------------------------------

    def start(self):
        self.noted.emit("Loading…")
        self._open_page()
        self._timer.start()

    def wait(self, picture):
        """As start(), but its page isn't loaded till wake(); `picture`, if there is one, till then."""
        self.resting = self.waiting = True
        # (what a page is drawn in, empty, from before its window's up: put in one that's up without, Qt makes the
        # window again, and it blinks)
        self._place = QQuickWidget(self.widget)
        self._place.setGeometry(0, 0, 1, 1)
        self._place.lower()
        self._loaded = time.monotonic()
        self._timer.start()
        if picture is None:
            self.noted.emit("Loading…")
            return
        self.cover.setPixmap(picture)
        self.cover.show()
        self.cover.raise_()

    def _open_page(self):
        browser, what = self.browser, self.what
        self.resting = self.waiting = self._pictured = False
        profile = browser.profile_named(what["profile"])
        # (a plain view: no sign-in cards or permission questions in something this small. What a page asks for is
        # refused)
        view = self.view = WebView(profile, self.widget)
        view.context_menu_hook = None
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        page = view.page()
        page.dark_rule = lambda url: dark_pages.wanted(browser.store.settings, url)
        page.setAudioMuted(self.QUIET or not what["sound"])
        page.navigation_filter = self._may_go
        page.console_message.connect(self._heard)
        page.newWindowRequested.connect(lambda request: browser.open_url(request.requestedUrl().toString())
                                        if request.requestedUrl().scheme() in ("http", "https") else None)
        page.permissionRequested.connect(lambda permission: permission.deny())
        page.renderProcessTerminated.connect(lambda *_: QTimer.singleShot(3000, self.reload))
        view.loadFinished.connect(self._on_loaded)
        self._lighten()
        view.show()
        if self._place is not None:
            self._place.deleteLater()
            self._place = None
        self.changed.emit()
        self._loaded = time.monotonic()
        self._lost.start()
        view.load(QUrl(what["url"]))

    def _lighten(self):
        self._lighter = None if self.what["frames"] or self.what["clicks"] else \
            _Lighter(self.view, self.what["media"] or self.what["sound"])
        self.view.page().setUrlRequestInterceptor(self._lighter)

    # --- Resting -------------------------------------------------------------------------------------------------

    def rest(self):
        """Nothing's changing: keep its picture, and let its page go until it's due again."""
        what = self.what
        if self._said.isActive():  # (not till it's known what it says)
            self._rest.start()
            return
        if (self.view is None or self.rect is None or self.lively or what["moves"] or self._lost.isActive() or not what["reload"]
                or what["live"] or what["clicks"] or what["sound"] or not self.widget.isVisible()
                or not self.browser.store.settings.get(REST_SETTING, True)):
            return
        self._cover_up()
        self.pictured.emit(self.cover.pixmap())
        self.resting = True
        view, self.view = self.view, None
        self._word = ""
        view.hide()
        view.deleteLater()

    def rest_changed(self, on):
        """Whether Moons rest was changed, in Settings."""
        if on:
            self._rest.start()
        elif not self.waiting:
            self.wake()

    def wake(self):
        if self.resting:
            self._loaded = time.monotonic()
            self._widened = 0
            self._open_page()
            self.cover.raise_()

    def settled(self):
        shown = self.cover.pixmap()  # (its picture, stretched, is a blur: drawn again at the new size)
        if self.resting and abs(shown.width() / shown.devicePixelRatio() - self.widget.width()) > 1:
            self.wake()

    def _cover_up(self):
        self.cover.hide()
        self.cover.setPixmap(self.widget.grab())
        self.cover.show()
        self.cover.raise_()

    def stop(self):
        self._rest.stop()
        self._said.stop()
        self.resting = False
        self._timer.stop()
        self._steady.stop()
        self._lost.stop()
        if self.view is not None:
            self.view = None  # (it goes with the widget it's in)
            self.kept.emit()

    def _may_go(self, url, main_frame, nav_type):
        """A link clicked in it opens in the browser: it's a piece of the page it was picked on."""
        if main_frame and nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            here, there = QUrl(self.view.url()), QUrl(url)
            for address in (here, there):
                address.setFragment(None)
            if here != there:
                if url.scheme() in ("http", "https"):
                    self.browser.open_url(url.toString())
                    self.browser.bring_to_front()
                return False
        return True

    def _on_loaded(self, ok):
        if self.view is None:
            return
        self._failed = not ok
        self._word = PLACED + secrets.token_hex(8)
        what = {key: self.what[key] for key in ("selector", "classes", "tag", "label", "text")}
        self.view.page().runJavaScript(ISOLATE.replace("__SAY__", self._word).replace(
            "__SETTLED__", str(SETTLED_MS)).replace("__TELLS__", json.dumps(self.telling)).replace("__WHAT__", json.dumps(what).replace("<", "\\u003c")), self.WORLD)

    def _heard(self, message):
        if not self._word or not message.startswith(self._word) or self.view is None:
            return
        try:
            said = json.loads(message[len(self._word):])
        except ValueError:
            return
        if said.get("lively"):
            self.lively = True
            if not self.what["moves"]:
                self.what["moves"] = True  # (from now on it's kept live: between two scores, a game stands still)
                self.kept.emit()
            return
        if isinstance(said.get("words"), str):
            self._hear_words(said["words"])
            return
        if said.get("needs") in ("frames", "media"):
            self._with(said["needs"])
            return
        if said.get("gone"):
            if not self._lost.isActive():
                self._lost.start()
            return
        rect = [_number(n, -MOST_SIDE, MOST_SIDE * 10, 0) for n in (said.get("rect") or [])]
        if len(rect) != 4 or rect[2] < 4 or rect[3] < 4:
            return
        if self._lost.isActive():
            self._lost.stop()
            self._rest.start()
        self.rect = rect
        if abs(rect[2] - self.wide) > WIDER * self.wide:
            self._steady.start()  # (once it's stayed that way)
        else:
            self._steady.stop()
        # (how big it'll be as it loads next time. Saved with the next thing that is, or as it goes: a clock's changes
        # every second)
        self.what["size"] = [self.wide, min(round(rect[3]), MOST_SIDE)]
        self.changed.emit()
        QTimer.singleShot(DRAWN_MS, self._uncover)  # (once it's drawn in its place: before, it's the whole page)

    def _settle_width(self):
        """The piece has been another width for a while: zoomed to that. (Only so many times: one that never settles is
        left as it is.)"""
        if self.view is None or self.rect is None or self._widened >= MOST_WIDENED:
            return
        self._widened += 1
        self.wide = self.what["size"][0] = min(max(round(self.rect[2]), 4), MOST_SIDE)
        self.changed.emit()

    def _uncover(self):
        if not sip.isdeleted(self.cover) and self.rect is not None and not self._lost.isActive():
            self.noted.emit("")
            self.cover.hide()
            self.cover.clear()
            if not self._pictured:
                self._pictured = True
                QTimer.singleShot(PICTURE_MS, self._take_picture)  # (its pictures and fonts can come after it)

    def _take_picture(self):
        if self.there() and self.widget.isVisible():
            self.pictured.emit(self.widget.grab())

    def there(self) -> bool:
        """Its piece is up, live."""
        return self.view is not None and self.rect is not None and not self._lost.isActive() and self.cover.isHidden()

    def _with(self, need) -> bool:
        """It needs the page's frames, or its video, after all: loaded again with them, from now on. Says whether it
        is."""
        if self.what[need] or self._lighter is None:
            return False
        self.what[need] = True
        self.kept.emit()
        self._lighten()
        self.reload()
        return True

    def _not_there(self):
        if not self._failed and self._with("frames"):  # (not for being offline: it'd be heavier from then on)
            return
        self.cover.hide()
        self.noted.emit("This piece isn't on the page now.\nDouble-click to open the page.")

    # --- Kept up to date -------------------------------------------------------------------------------------------

    def _maybe_reload(self):
        minutes = self.what["reload"]
        if not minutes or self.view is None and not self.resting:
            return
        saver = self.browser.feature("power_saver")
        wait = minutes * 60 * (SAVING if saver is not None and saver.saving else 1)
        if time.monotonic() - self._loaded >= wait - 5 and (self.resting or not self.view.page().recentlyAudible()):
            self.reload()

    def reload(self):
        if self.resting:
            self.wake()
            return
        if self.view is None or sip.isdeleted(self.view):
            return
        if self.rect is not None and self.widget.isVisible():
            self._cover_up()
        self._rest.stop()
        self._said.stop()
        self._pictured = False
        self._loaded = time.monotonic()
        self._widened = 0
        self._lost.start()
        self.view.load(QUrl(self.what["url"]))  # (not wherever the page went since)

    # --- What you can do with it -------------------------------------------------------------------------------------

    def open(self):
        self.open_page(self.browser, self.what)

    @staticmethod
    def open_page(browser, what):
        """Its page, whole: the tab that's on it, or a new one, where its sign-ins are."""
        store, url = browser.store, what["url"]
        tab = next((t for t in store.all_tabs() if t.url == url
                    and browser.profile_for_tab(t) is browser.profile_named(what["profile"])), None)
        if tab is None:
            spaces = [store.active_space, *store.spaces]
            space = next((s for s in spaces if (s.profile or DEFAULT_PROFILE) == what["profile"]), store.active_space)
            tab = Tab(url)
            store.add_tab(tab, TODAY, space, 0)
        browser.activate_tab(tab)
        browser.bring_to_front()

    def lets_clicks_in(self):
        return self.what["clicks"]

    def _set(self, key, value):
        self.what[key] = value
        if value and key in ("clicks", "live", "sound"):
            self.wake()
        if key in ("clicks", "sound") and self.view is not None:
            self._lighten()  # (the next time it loads)
        if key == "clicks":
            if value:
                self.what["reload"] = 0  # (one you use, a timer say, isn't started over; unless you say so again)
            self.changed.emit()
        self.kept.emit()
        if key == "sound" and self.view is not None:
            self.view.page().setAudioMuted(not value)

    def fill_menu(self, menu, act):
        act(menu, "ph.arrow-square-out", "Open Page", self.open)
        act(menu, "ph.arrow-clockwise", "Reload", self.reload)
        often = self.browser._submenu(menu, "ph.timer", "Reload by Itself")
        for minutes in RELOADS:
            choice = often.addAction(RELOAD_NAMES[minutes], lambda m=minutes: self._set("reload", m))
            choice.setCheckable(True)
            choice.setChecked(minutes == self.what["reload"])
        for key, name in (("live", "Always Keep It Live"), ("clicks", "Let Me Click in It"), ("sound", "Play Its Sound")):
            choice = menu.addAction(name)
            choice.setCheckable(True)
            choice.setChecked(self.what[key])
            choice.triggered.connect(lambda on, k=key: self._set(k, on))


KINDS = {"page": PagePiece}  # (the name each keeps in its records: never changed)

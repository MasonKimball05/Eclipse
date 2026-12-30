# New since you were here: go back to a long thread, a document or a changelog, and what was added since your last
# visit is tinted, with a chip by the address ("3 new") that goes through it.
#
# While you're on a page, a mark for each of its paragraphs is kept (four bytes made from its words: the words
# themselves aren't), in the same file as the pages you've read (page_index.py), so forgetting a page, clearing
# history and Excluded Sites all go for these too. Half an hour or more after you were last on it is another visit:
# the paragraphs whose marks weren't there the last time are the new ones.
#
# It says nothing when it can't tell: the first time on a page, a page that's mostly another one now (a news site's
# front page), what a page adds as you scroll or while you're there, and what else there is to read or watch beside it
# (related and recommended lists: others every time). The tint is drawn with the browser's own
# highlighting (CSS.highlights), so nothing in the page itself is touched.

import json
import re
import time
import zlib
from array import array

from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtWidgets import QApplication

from . import webengine
from .features import Feature
from .highlights import page_key
from .models import display_host
from .page_index import indexable, skipped_sites
from .page_watch import NOISE
from .timefmt import portable

SETTING, OFF_SETTING = "new_since", "new_since_off"  # (on or not; the sites it's off for)
ANOTHER_VISIT = 30 * 60  # seconds away
FIRST_LOOK_MS, EVERY_MS = 2500, 10_000
ARRIVING = 9.0  # seconds: what's there by then was there when you came (later, it's you scrolling, or it's live)
STILL_THERE_EVERY = 120  # seconds: how often "still on it" is written down
# (page_watch.NOISE; short times: "3h", "2 d ago", "5m"; and any other number: one that's only counted on isn't new)
CHANGING = [*NOISE, re.compile(r"\b\d+\s?(?:s|m|h|d|w|y|mo|min|hr)s?\b(?: ago\b)?", re.IGNORECASE), re.compile(r"\d[\d.,:]*")]
LEAST = 12  # letters a paragraph has to have
STILL_THERE = 0.6  # how much of what you saw last time has to be there yet
MOST_NEW = 0.7  # of the page
WORLD = webengine.OURS
# Mostly suggestions, others on every visit: a video's page is the same but for the list beside it, whose titles were all "new"
SUGGESTS = ("youtube.com",)  # (and what's under them: m., music.)

# The page's paragraphs, in order: {texts: [text, …], hidden: [the numbers of those not shown], cut: whether it's so
# long that its end was left off, or nearly}, or null if nothing's changed since the last look. Kept (__eclipseSince) as
# ranges, to be tinted. What a site puts over its pages (dialogs, cookie and fundraising banners, adverts) isn't the
# page: Wikipedia's banner, there on one visit and not the next, was 75 new paragraphs
READ = r"""
(() => {
  const KEY = '__eclipseSince', MOST = 3000, MOST_TEXT = 150000;
  if (!document.body || document.querySelector('input[type=password]')) return null;
  let kept = window[KEY];
  if (!kept) {
    kept = window[KEY] = {dirty: true, ranges: []};
    new MutationObserver(() => { kept.dirty = true; })
      .observe(document.documentElement, {childList: true, subtree: true, characterData: true});
  }
  if (!kept.dirty && !AGAIN) return null;
  kept.dirty = false;
  const main = document.querySelector('main, article, [role=main]');
  const root = main && main.textContent.length > 500 ? main : document.body;
  const SKIP = 'script,style,noscript,template,textarea,select,button,nav,footer,aside,iframe,svg,[aria-hidden=true],' +
               '[role=navigation],[contenteditable=true],[contenteditable=""],dialog,[role=dialog],[role=alertdialog],[role=alert]';
  const NOTICE = /banner|cookie|consent|fundrais|advert|sponsor|promo|newsletter|(central|site)-?notice/i;
  const OTHERS = /(^|[\s_-])(related|recommend|suggested|up-?next)/i;  // (lists of other pages)
  const words = (el) => [...el.querySelectorAll('style, script')].reduce((n, s) => n - s.textContent.length, el.textContent.length);
  const whole = words(root);
  const named = (el, what) => what.test(el.id) || what.test(el.getAttribute('class') || '');
  const notice = (el) => (named(el, NOTICE) || named(el, OTHERS)) &&
    words(el) < whole / 4;  // (not one that's round the page itself)
  const blocks = new Map(), of = new Map(), skipped = new Map();
  const block = (el) => {
    if (of.has(el)) return of.get(el);
    const own = el === root || !getComputedStyle(el).display.startsWith('inline') ? el : block(el.parentElement);
    of.set(el, own);
    return own;
  };
  const skip = (el) => {
    if (!el || el === root) return false;
    if (!skipped.has(el)) skipped.set(el, el.matches(SKIP) || notice(el) || skip(el.parentElement));
    return skipped.get(el);
  };
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let size = 0;
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (!node.data.trim() || skip(node.parentElement)) continue;
    const el = block(node.parentElement);
    if (!blocks.has(el)) { if (blocks.size >= MOST || size > MOST_TEXT) break; blocks.set(el, []); }
    blocks.get(el).push(node);
    size += node.data.length;
  }
  kept.ranges = [...blocks.values()].map((nodes) => nodes.map((node) => {
    const range = new StaticRange({startContainer: node, startOffset: 0, endContainer: node, endOffset: node.length});
    return range;
  }));
  const hidden = [];
  let n = 0;
  for (const el of blocks.keys()) { if (!el.checkVisibility()) hidden.push(n); n++; }
  return {texts: [...blocks.values()].map((nodes) => nodes.map((n) => n.data).join('').slice(0, 2000)), hidden,
          cut: blocks.size > MOST * .85 || size > MOST_TEXT * .85};
})()
"""

# Tint the paragraphs numbered NEW (none: take it off)
TINT = r"""
(() => {
  const kept = window.__eclipseSince, NEW = %s;
  if (!kept || !window.Highlight || !CSS.highlights) return 0;
  if (!kept.sheet) {
    kept.sheet = new CSSStyleSheet();
    kept.sheet.replaceSync('::highlight(eclipse-new) { background-color: rgba(139, 124, 246, .26); }');
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, kept.sheet];
  }
  kept.fresh = NEW.map((n) => kept.ranges[n]).filter(Boolean);
  if (kept.fresh.length) CSS.highlights.set('eclipse-new', new Highlight(...kept.fresh.flat()));
  else CSS.highlights.delete('eclipse-new');
  return kept.fresh.length;
})()
"""

# To the next of them (after the one gone to last, round to the first again)
NEXT = r"""
(() => {
  const kept = window.__eclipseSince;
  if (!kept || !kept.fresh || !kept.fresh.length) return -1;
  kept.at = ((kept.at ?? -1) + 1) % kept.fresh.length;
  const node = kept.fresh[kept.at][0].startContainer;
  let el = node.parentElement;
  if (!el || !el.isConnected) return -1;
  // To what cuts it short, if something does (a title kept to three lines): that would be scrolled too, for good
  for (let up = el; up && up !== document.body; up = up.parentElement) {
    const how = getComputedStyle(up).overflowY;
    if (how === 'auto' || how === 'scroll') break;  // (one you can scroll back)
    if (how === 'hidden' && up.scrollHeight > up.clientHeight && up.clientHeight < innerHeight) el = up;
  }
  el.scrollIntoView({block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'});
  return kept.at;
})()
"""


def marks(texts: list[str]) -> list[int]:
    """A mark for each paragraph (0: too short to say anything), with what changes by itself taken out first (dates,
    "3 minutes ago", counts)."""
    whole = "\x00".join(t.replace("\x00", " ") for t in texts)  # (all at once: one paragraph at a time was far slower)
    for pattern in CHANGING:
        whole = pattern.sub("#", whole)
    found = []
    for text in whole.split("\x00"):
        text = " ".join(text.split())
        letters = sum(c.isalnum() for c in text[:200])
        found.append((zlib.crc32(text.encode()) or 1) if letters >= LEAST else 0)
    return found


def pack(found) -> bytes:
    return array("I", sorted(set(found) - {0})).tobytes()


def unpack(blob) -> set[int]:
    found = array("I")
    if isinstance(blob, bytes) and len(blob) % found.itemsize == 0:
        found.frombytes(blob)
    return set(found)


def fresh(now: list[int], before: set[int], cut=False) -> set[int]:
    """The marks on the page that weren't there before; none if it can't be said to be the same page with more on it.
    `cut`: its end may be left off, sooner or later than the last time, so what's only at the end isn't said to be new."""
    if cut:
        known = [n for n, mark in enumerate(now) if mark in before]
        now = now[:known[-1] + 1] if known else []
    here = set(now) - {0}
    if len(before) < 3 or len(here & before) < STILL_THERE * len(before):
        return set()
    new = here - before
    return new if len(new) <= MOST_NEW * len(here) else set()


def since_when(at: float, now: float | None = None) -> str:
    """"earlier today", "yesterday", "Monday", "December 3"."""
    now = time.time() if now is None else now
    day, today = time.localtime(at), time.localtime(now)
    if day[:3] == today[:3]:
        return "earlier today"
    if day[:3] == time.localtime(now - 86_400)[:3]:
        return "yesterday"
    if now - at < 6 * 86_400:
        return time.strftime("%A", day)
    return time.strftime(portable("%B %-d" if day.tm_year == today.tm_year else "%B %-d, %Y"), day)


def suggests(url: str) -> bool:
    host = f".{display_host(url)}"
    return any(host.endswith(f".{site}") for site in SUGGESTS)


class Visit:
    """A tab, on a page: what was there before, and what's new."""

    def __init__(self, url, before, at):
        self.url, self.before, self.at = url, before, at  # (before: the last visit's marks, and when that was)
        self.came = time.monotonic()
        self.seen: set[int] = set()
        self.new: set[int] = set()
        self.count = 0
        self.hidden = False
        self.looked = False
        self.last = self.kept = 0.0  # (looked at; written down)


class SinceFeature(Feature):
    name = "since"

    def __init__(self, window):
        super().__init__(window)
        self.visits: dict = {}  # tab id → Visit
        self.chip = None
        self._soon = QTimer(window, singleShot=True, interval=FIRST_LOOK_MS, timeout=self.look)
        self._timer = QTimer(window, interval=EVERY_MS, timeout=self._again)

    def ready(self):
        self._timer.start()

    @property
    def settings(self):
        return self.window.store.settings

    def on(self) -> bool:
        return self.settings.get(SETTING, True) is not False

    def _wanted(self, tab) -> bool:
        view = getattr(tab, "view", None)
        return (self.on() and self.window.page_index.enabled and view is not None and hasattr(view, "page") and view.url().toString() == tab.url
                and display_host(tab.url) not in self._off() and not suggests(tab.url) and not view.page().profile().isOffTheRecord()
                and indexable(tab.url, skipped_sites(self.settings)))

    def _off(self) -> list:
        kept = self.settings.get(OFF_SETTING)
        return kept if isinstance(kept, list) else []

    # --- When to look ------------------------------------------------------------------------------------------

    def load_finished(self, tab, ok):
        if ok:
            self.visits.pop(tab.id, None)  # (loaded again: its paragraphs are other ones)
            if tab is self.window.current_tab:
                self._soon.start()
                self._show_chip(tab)

    def url_changed(self, tab, url):
        visit = self.visits.get(tab.id)
        if visit is not None and visit.url != page_key(url):
            self.visits.pop(tab.id)
            if tab is self.window.current_tab:
                self._soon.start()

    def tab_shown(self, tab):
        if tab is not None:
            self._soon.start()

    def tab_left(self, tab):
        self.look(tab)

    def view_destroyed(self, tab):
        self.visits.pop(tab.id, None)

    def history_cleared(self):
        for visit in self.visits.values():
            visit.before, visit.new, visit.seen = set(), set(), set()

    def _again(self):
        if self._here():
            self.look()

    @staticmethod
    def _here() -> bool:
        """Eclipse is in front. (Left open on a page overnight, you weren't on it.)"""
        return QApplication.applicationState() == Qt.ApplicationState.ApplicationActive

    # --- Looking -------------------------------------------------------------------------------------------------

    def look(self, tab=None):
        """Read the paragraphs of the page you're on (or leaving)."""
        tab = tab or self.window.current_tab
        if tab is None or tab.loading or not self._wanted(tab):
            return
        index, key, now = self.window.page_index, page_key(tab.url), time.time()
        visit = self.visits.get(tab.id)
        if visit is None or visit.url != key or now - visit.last > ANOTHER_VISIT:
            before, at, seen, last = index.seen(key)
            if last and now - last > ANOTHER_VISIT:
                before, at = seen, last
            again = Visit(key, unpack(before), at)
            if not (last and now - last > ANOTHER_VISIT):
                again.seen = unpack(seen)  # (the same visit still: loaded again, say)
            visit = self.visits[tab.id] = again
        visit.last = now
        view = tab.view
        view.page().runJavaScript(READ.replace("AGAIN", "false" if visit.looked else "true"), WORLD,
                                  lambda page, v=visit: self._read(tab, view, v, page))

    def _read(self, tab, view, visit, page):
        if self.visits.get(tab.id) is not visit:
            return
        if not isinstance(page, dict):  # (as it was)
            if visit.looked and visit.seen and time.time() - visit.kept > STILL_THERE_EVERY:
                visit.kept = time.time()
                self.window.page_index.still_seen(visit.url)
            return
        found = marks([str(t) for t in page["texts"]])
        hidden = {found[int(n)] for n in page["hidden"]}
        arriving = not visit.looked or time.monotonic() - visit.came < ARRIVING
        visit.looked = True
        if arriving:
            visit.new = fresh(found, visit.before, page["cut"]) - hidden
        visit.seen |= set(found) - {0}
        if visit.seen:
            visit.kept = time.time()
            self.window.page_index.keep_seen(visit.url, pack(visit.before), visit.at, pack(visit.seen))
        numbers = [] if visit.hidden else [n for n, mark in enumerate(found) if mark in visit.new]
        if numbers or visit.count:
            view.page().runJavaScript(TINT % json.dumps(numbers), WORLD)
        visit.count = len(numbers)
        self._show_chip(self.window.current_tab)

    # --- The chip by the address -----------------------------------------------------------------------------------

    def pill_buttons(self):
        from PyQt6.QtWidgets import QToolButton
        self.chip = QToolButton()
        self.chip.setObjectName("PrChip")
        self.chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chip.clicked.connect(self.next)
        self.chip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.chip.customContextMenuRequested.connect(self._menu)
        self.chip.hide()
        return [self.chip]

    def update_pill(self, tab):
        if self.chip is None:
            return
        visit = self.visits.get(tab.id) if tab is not None else None
        count = visit.count if visit is not None and visit.url == page_key(tab.url) else 0
        self.chip.setVisible(count > 0)
        if count:
            self.chip.setText(f"{count} new")
            self.chip.setToolTip(f"Added since you were here {since_when(visit.at)}. Click to go through it, "
                                 "right-click to hide it")
            self.chip.setAccessibleName(f"{count} new since you were here {since_when(visit.at)}: go to the next")

    def _show_chip(self, tab):
        self.update_pill(tab)
        fit = getattr(self.window.sidebar, "_fit_pill_text", None)
        if fit is not None:
            fit()

    def next(self):
        tab = self.window.current_tab
        if tab is not None and self.visits.get(tab.id) is not None and self.visits[tab.id].count:
            tab.view.page().runJavaScript(NEXT, WORLD)

    def hide(self):
        """Not on this page, this time."""
        tab = self.window.current_tab
        visit = self.visits.get(tab.id) if tab is not None else None
        if visit is not None:
            visit.hidden, visit.count = True, 0
            tab.view.page().runJavaScript(TINT % "[]", WORLD)
            self._show_chip(tab)

    def off_here(self):
        tab = self.window.current_tab
        host = display_host(tab.url) if tab is not None else ""
        if not host:
            return
        self.hide()
        self.settings[OFF_SETTING] = [*self._off(), host]
        self.window.store.schedule_save()

        def undo():
            self.settings[OFF_SETTING] = [h for h in self._off() if h != host]
            self.window.store.schedule_save()
        self.window.toast(f"What's new won't be shown on {host}", undo)

    def fill_menu(self, menu):
        menu.addAction("Next New Part", self.next)
        menu.addAction("Hide on This Page", self.hide)
        menu.addAction(f"Never on {display_host(self.window.current_tab.url)}", self.off_here)
        return menu

    def _menu(self, at: QPoint):
        self.fill_menu(self.window._menu(self.chip)).popup(self.chip.mapToGlobal(at))

    def commands(self):
        tab = self.window.current_tab
        visit = self.visits.get(tab.id) if tab is not None else None
        if visit is None or not visit.count:
            return []
        return [("Go to What's New Since You Were Here", "ph.sparkle", self.next),
                ("Hide What's New on This Page", "ph.eye-slash", self.hide)]


FEATURE = SinceFeature

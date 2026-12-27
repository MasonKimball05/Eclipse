# Watch This Page: tell me when this page (or this part of it) changes. A price, a "sold out", a list of
# openings, a changelog.
#
# A tab's menu has "Watch for Changes…" (the page's main text), and selecting text on a page and right-clicking
# has "Watch This" (just that part: kept as a CSS selector for its element and the text it had, so it's found
# again if the page moves things about). Every half hour by default (a quarter of an hour to a day, per watch),
# each watched page is loaded in a hidden page with your usual logins, one at a time, and read in a world of its
# own. Errors back off: twice as long after each, up to a day, until one works.
#
# What counts as a change is the text with the noise taken out (whitespace, dates and times, "3 minutes ago",
# counters like "1,204 views"), so a page that only says it's later doesn't fire. A real change keeps the before
# and after, and you're told the way a site's notification tells you (notify.py: a banner, the Dock bouncing,
# and a dot on the site's tab in the sidebar until you look): in one line from Claude if it's here ("Price
# dropped to $249"), or else a plain summary of what changed.
#
# Watches are kept in the settings ("page_watches"); Settings → Watched Pages pauses them, changes how often,
# shows the last change, or removes them.
#
# A watch can also carry a question (Dia's scheduled asks: the ⚡ menu in Ask About This Page → "Ask … Every…"):
# then each look asks Claude it about the page as it is, and you're told the answer every time, whether the page
# changed or not. Clicking the notice opens the page with the answer in its conversation.

import difflib
import json
import re
import secrets
import time

from PyQt6.QtCore import QObject, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QImage

from . import prompts, webengine
from .features import Feature
from .models import display_host
from .page_menu import menu_item
from .timefmt import portable

SETTING = "page_watches"
INTERVALS = [15, 30, 60, 180, 360, 720, 1440]  # minutes: what Settings and the menu offer
INTERVAL_NAMES = {15: "15 minutes", 30: "30 minutes", 60: "hour", 180: "3 hours", 360: "6 hours", 720: "12 hours",
                  1440: "day"}
DEFAULT_INTERVAL = 30
MAX_DELAY = 24 * 3600
MAX_TEXT = 50_000
MAX_QUESTION = 4000  # (as long as a saved prompt)
RETRY_SECONDS, RETRIES = 600, 4  # (a scheduled question that couldn't be asked: tried again soon, not tomorrow)
TICK_MS = 60_000           # how often it looks for a watch that's due
LOAD_TIMEOUT_MS = 45_000
ABANDONED_MS = 4000  # (a load that failed: how long another may start before it counts)
SETTLE_MS = 3_000          # after loading, for apps that draw their page with scripts
WORLD = webengine.OURS

# --- What counts as a change ----------------------------------------------------------------------------------

_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|"
          r"nov(?:ember)?|dec(?:ember)?)\b\.?")  # (whole: "3 marked down" isn't a date in March)
_CLOCK_TIME = r"\b\d{1,2}:\d{2}(?::\d{2})?\s*(?:[ap]\.?m\.?)?"
NOISE = [re.compile(p, re.IGNORECASE) for p in (
    r"\b(?:\d+|an?|one|a few)\s+(?:second|sec|minute|min|hour|hr|day|week|month|year)s?\s+ago\b",
    r"\b(?:just now|moments? ago|yesterday|today)\b",
    r"\b\d{4}-\d{2}-\d{2}(?:[t ][\d:.]+(?:z|[+-]\d{2}:?\d{2})?)?\b",
    r"(?<![\d/])\d{1,2}/\d{1,2}/(?:\d{4}|\d{2})(?![\d/])",
    r"(?<![\d.])(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|[12]\d|3[01])\.(?:19|20)\d{2}(?![\d.]*\d)",  # (3.12.11 is a version)
    rf"\b{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?\b",
    rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}(?:,?\s+\d{{4}})?\b",
    _CLOCK_TIME,
    r"\b\d[\d,.]*\s*[km]?\s+(?:views?|likes?|comments?|replies|reply|shares?|followers?|watching|online|visitors?|"
    r"reactions?|retweets?|reposts?|upvotes?|points?|stars?|downloads?|plays?|listens?)\b",
)]


CLOCK = next(p for p in NOISE if p.pattern == _CLOCK_TIME)  # (moon_words.py's: a score isn't one)


def normalize(text: str) -> str:
    """The text with what changes by itself taken out: dates, times, "3 minutes ago", view counts, whitespace."""
    text = text or ""
    for pattern in NOISE:
        text = pattern.sub("#", text)
    return " ".join(text.split())


def changed(before: str, after: str) -> bool:
    return normalize(before) != normalize(after)


def _quote(text: str, limit=60) -> str:
    text = " ".join(text.split())
    return "“" + (text if len(text) <= limit else text[:limit - 1].rstrip() + "…") + "”"


def diff_summary(before: str, after: str) -> str:
    """What changed, in a line: "“$299” → “$249”", "Added: “…”", or how many lines came and went."""
    old = [line for line in (before or "").splitlines() if line.strip()]
    new = [line for line in (after or "").splitlines() if line.strip()]
    matcher = difflib.SequenceMatcher(None, [normalize(x) for x in old], [normalize(x) for x in new], autojunk=False)
    removed, added = [], []
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op != "equal":
            removed += old[i1:i2]
            added += new[j1:j2]
    if len(removed) == 1 and len(added) == 1:  # one line changed: just the words that did
        a, b = removed[0].split(), added[0].split()
        ops = [o for o in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if o[0] != "equal"]
        if ops:
            was, now = " ".join(a[ops[0][1]:ops[-1][2]]), " ".join(b[ops[0][3]:ops[-1][4]])
            if was and now:
                return f"{_quote(was)} → {_quote(now)}"
            return f"Added: {_quote(now)}" if now else f"Removed: {_quote(was)}"
    if added and not removed:
        return f"Added: {_quote(added[0])}" + (f" and {len(added) - 1} more" if len(added) > 1 else "")
    if removed and not added:
        return f"Removed: {_quote(removed[0])}" + (f" and {len(removed) - 1} more" if len(removed) > 1 else "")
    lines = lambda n: f"{n} line{'s' if n != 1 else ''}"
    return f"{lines(len(added))} added, {len(removed)} removed: {_quote(added[0]) if added else ''}".rstrip(": ")


def next_delay(interval: int, failures: int) -> int:
    """Seconds until the next look: the watch's interval, doubled after each error in a row, a day at most."""
    return min(interval * 60 * 2 ** min(failures, 10), max(MAX_DELAY, interval * 60))


# --- What's kept ----------------------------------------------------------------------------------------------

def _text(value, limit):
    return value[:limit] if isinstance(value, str) else None


def _number(value, default):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else default


def clean_watch(data) -> dict | None:
    """A watch as kept (from the settings, which a backup or an older version could have written oddly), or None if it
    isn't one: only web pages are ever watched."""
    if not isinstance(data, dict) or not isinstance(data.get("url"), str):
        return None
    if QUrl(data["url"]).scheme() not in ("http", "https"):
        return None
    interval = int(_number(data.get("interval"), DEFAULT_INTERVAL))
    return {
        "id": _text(data.get("id"), 40) or secrets.token_hex(6),
        "url": data["url"][:4096],
        "title": _text(data.get("title"), 200) or display_host(data["url"]),
        "selector": _text(data.get("selector"), 1000),
        # (a question's page is never compared with, so it isn't kept: it can be your mail, or your bank's)
        "text": _text(data.get("text"), MAX_TEXT) if not data.get("question") else None,
        # (the site it came out on, past any redirect: a sign-in page somewhere else isn't the page changing)
        "landed": _text(data.get("landed"), 260) or None,
        "interval": min(max(interval, INTERVALS[0]), INTERVALS[-1]),
        "paused": data.get("paused") is True,
        "failures": max(int(_number(data.get("failures"), 0)), 0),
        "error": _text(data.get("error"), 300) or "",
        "due": _number(data.get("due"), 0.0),
        "checked": _number(data.get("checked"), 0.0),
        "changed": _number(data.get("changed"), None),
        "before": _text(data.get("before"), MAX_TEXT) or "",
        "after": _text(data.get("after"), MAX_TEXT) or "",
        "summary": _text(data.get("summary"), 200) or "",
        # (the profile of the Space it was watched from: its sign-ins. None for the default one)
        "profile": _text(data.get("profile"), 80) or None,
        # (a scheduled question, its last answer and when)
        "question": _text(data.get("question"), MAX_QUESTION) or None,
        "answer": _text(data.get("answer"), 8000) or "",
        "answered": _number(data.get("answered"), None),
    }


# --- Reading a page ---------------------------------------------------------------------------------------------

READ = r"""
(() => {
  const SELECTOR = %(selector)s, WAS = %(was)s, MAX = %(max)d;
  const read = (el) => (el.innerText || el.textContent || '').slice(0, MAX);
  if (!document.body) return {error: "The page didn't load"};
  if (SELECTOR) {
    let el = null;
    try { el = document.querySelector(SELECTOR); } catch (e) {}
    if (!el && WAS) {  // moved about: the deepest element that still starts the way it did
      const start = WAS.trim().slice(0, 40);
      // (not a script's or style's text: a page's data, as JSON in a script after its content, would match)
      const skip = new Set(['SCRIPT', 'STYLE', 'TEMPLATE', 'NOSCRIPT']);
      const all = [...document.body.querySelectorAll('*')].filter((e) => !skip.has(e.tagName) &&
                                                                    (e.textContent || '').includes(start));
      // the deepest: one with no match inside it (of those, the first)
      el = all.find((e) => !all.some((o) => o !== e && e.contains(o))) || null;
      el = el && (el.innerText || '').includes(start) ? el : null;
    }
    return el ? {text: read(el)} : {error: "The part of the page you're watching isn't there any more"};
  }
  const main = document.querySelector('main, article, [role=main]');
  return {text: read(main && (main.innerText || '').length > 500 ? main : document.body)};
})()
"""

# The element around what you selected, and a selector that finds it again: its own id if it has a unique one,
# or else the path down from the nearest ancestor that does (or the page), by tag and position
SELECTION = r"""
(() => {
  const selection = getSelection();
  if (!selection.rangeCount) return null;
  let el = selection.getRangeAt(0).commonAncestorContainer;
  if (el.nodeType !== 1) el = el.parentElement;
  if (!el || el === document.body || el === document.documentElement) return null;
  const unique = (id) => { try { return document.querySelectorAll('#' + CSS.escape(id)).length === 1; } catch (e) { return false; } };
  const parts = [];
  for (let node = el; node && node !== document.body && node.parentElement; node = node.parentElement) {
    if (node.id && unique(node.id)) { parts.unshift('#' + CSS.escape(node.id)); break; }
    const same = [...node.parentElement.children].filter((c) => c.tagName === node.tagName);
    const tag = node.tagName.toLowerCase();
    parts.unshift(same.length > 1 ? `${tag}:nth-of-type(${same.indexOf(node) + 1})` : tag);
  }
  return {selector: parts.join(' > '), text: (el.innerText || '').slice(0, %(max)d)};
})()
"""


def _site(page) -> str:
    return page.url().host().lower().removeprefix("www.")


def read_script(selector, was) -> str:
    return READ % {"selector": json.dumps(selector), "was": json.dumps((was or "")[:200] or None), "max": MAX_TEXT}


class _Notice(QObject):
    """A change, told the way a site's notification is (notify.NotificationCenter shows these)."""
    closed = pyqtSignal()

    def __init__(self, window, watch):
        super().__init__(window if isinstance(window, QObject) else None)
        self.window, self.watch = window, dict(watch)

    def title(self):
        if self.watch.get("question"):
            return f"{self.watch['title']}: {_short(self.watch['question'], 60)}"
        return f"“{self.watch['title']}” changed"

    def message(self):
        if self.watch.get("question"):
            return _short(" ".join(self.watch["answer"].replace("*", "").split()), 220)
        return self.watch["summary"]

    def origin(self):
        return QUrl(self.watch["url"])

    def exact_url(self):
        """The page itself, not any tab on its site (notify._tab_for): the banner's tab and click() agree on it."""
        return self.watch["url"]

    def icon(self):
        return QImage()

    def show(self):
        pass

    def close(self):
        self.closed.emit()

    def click(self):
        """Back to the page: its tab if one's open on it, or a new one."""
        window = self.window
        tab = next((t for t in window.store.all_tabs() if t.url == self.watch["url"]), None)
        window.activate_tab(tab) if tab is not None else window.open_url(self.watch["url"])
        chat = window.feature("page_chat")
        if self.watch.get("question") and self.watch.get("answer") and chat is not None and window.current_tab:
            chat.chat.show_answer(window.current_tab, self.watch["question"], self.watch["answer"])


def _short(text, limit):
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _loading(page) -> bool:
    try:
        return bool(page.isLoading())
    except (AttributeError, RuntimeError):
        return False


class Watcher(QObject):
    """The watches, and looking at them when they're due: one page at a time, in the background."""

    def __init__(self, window, start=True):
        super().__init__(window if isinstance(window, QObject) else None)
        self.window = window
        self.busy = None   # the watch being looked at
        self.page = None
        self._timeout = None
        settings = window.store.settings
        kept = settings.get(SETTING)
        settings[SETTING] = [w for w in map(clean_watch, kept if isinstance(kept, list) else []) if w]
        if start:
            self._timer = QTimer(self, interval=TICK_MS, timeout=self.tick)
            self._timer.start()
            QTimer.singleShot(20_000, self.tick)  # (soon after opening: what came due while it was closed)

    @property
    def watches(self) -> list[dict]:
        return self.window.store.settings.setdefault(SETTING, [])

    def get(self, watch_id) -> dict | None:
        return next((w for w in self.watches if w["id"] == watch_id), None)

    def find(self, url, selector=None, question=None) -> dict | None:
        return next((w for w in self.watches if w["url"] == url and w["selector"] == selector
                     and w.get("question") == question), None)

    def _save(self):
        self.window.store.schedule_save()

    # --- Changing them ------------------------------------------------------------------------------------

    def add(self, url, title, selector=None, text=None, interval=DEFAULT_INTERVAL, profile=None,
            question=None) -> dict | None:
        """Start watching (None if it's watched already, or isn't a web page). With `text` (a selection's), that's
        the baseline; otherwise the first look is. With `question`, each look asks it (the first, soon)."""
        question = question[:MAX_QUESTION] if question else None
        if self.find(url, selector, question) is not None:
            return None
        watch = clean_watch({"url": url, "title": title, "selector": selector, "text": text, "interval": interval,
                             "due": time.time(), "profile": profile, "question": question})
        if watch is not None:
            self.watches.append(watch)
            self._save()
        return watch

    def remove(self, watch_id):
        self.watches[:] = [w for w in self.watches if w["id"] != watch_id]
        self._save()

    def set_paused(self, watch_id, paused):
        watch = self.get(watch_id)
        if watch is not None:
            watch["paused"] = paused
            watch["due"] = time.time() if not paused else watch["due"]  # (back on: a look soon)
            self._save()

    def set_interval(self, watch_id, minutes):
        watch = self.get(watch_id)
        if watch is not None:
            watch["interval"] = min(max(int(minutes), INTERVALS[0]), INTERVALS[-1])
            watch["due"] = (watch["checked"] or time.time()) + next_delay(watch["interval"], watch["failures"])
            self._save()

    # --- Looking -------------------------------------------------------------------------------------------

    def tick(self):
        if self.busy is not None:
            return
        now = time.time()
        due = sorted((w for w in self.watches if not w["paused"] and w["due"] <= now), key=lambda w: w["due"])
        if due:
            self.check(due[0])

    def check(self, watch):
        """Load the page out of sight (your default profile: its logins), let it settle, and read it."""
        self.busy = watch_id = watch["id"]
        # (the profile of the Space it was watched from: loaded signed out, a page you're only signed in to there
        # "changed", or lost the part you watched)
        profile = self.window.profile_named(watch["profile"]) if watch.get("profile") else self.window.profile
        page = self.page = webengine.new_page(profile, self)
        page.setAudioMuted(True)
        self._timeout = QTimer(self, singleShot=True, interval=LOAD_TIMEOUT_MS,
                               timeout=lambda: self._result(watch_id, {"error": "It took too long to load"}))
        self._timeout.start()

        succeeded = [False]

        def loaded(ok):
            if self.page is not page:
                return
            if not ok:
                # (a first load given up for another, a sign-in's redirect or an app's router: not a failure unless
                # nothing more comes. Counted one, each look backed off further, toward a day.) Given up only if no
                # load has finished well since and none is still going (one may start before the first says so)
                QTimer.singleShot(ABANDONED_MS, lambda: self.page is page and not succeeded[0] and
                                  not _loading(page) and self._result(watch_id, {"error": "Couldn't load it"}))
                return
            succeeded[0] = True
            page.loadFinished.disconnect(loaded)
            QTimer.singleShot(SETTLE_MS, lambda: self.page is page and page.runJavaScript(
                read_script(watch["selector"], watch["text"]), WORLD, lambda data: self._result(
                    watch_id, {**data, "landed": _site(page)} if isinstance(data, dict) else data)))
        page.loadFinished.connect(loaded)
        page.load(QUrl(watch["url"]))

    def _done_with_page(self):
        if self._timeout is not None:
            self._timeout.stop()
            self._timeout.deleteLater()  # (one a look, kept all session)
            self._timeout = None
        if self.page is not None:
            self.page.deleteLater()
            self.page = None
        self.busy = None

    def _result(self, watch_id, data):
        if self.busy != watch_id:
            return  # (an answer from a look that's already over: timed out, say, with the page still answering)
        self._done_with_page()
        watch = self.get(watch_id)
        if watch is None:
            return  # (removed while it was being looked at)
        now = time.time()
        text = data.get("text") if isinstance(data, dict) else None
        landed = data.get("landed") if isinstance(data, dict) else None
        if isinstance(text, str):
            # Not the page: its site's sign-in (yours ran out), or an app that hadn't drawn itself yet. Taken for it, you
            # were told it was all gone, then that it was all back, and never what really changed between
            if landed and watch.get("landed") and landed != watch["landed"]:
                data, text = {"error": f"It opened {landed} instead (are you signed in?)"}, None
            elif not text.strip() and (watch["text"] or "").strip():
                data, text = {"error": "It came up empty"}, None
        if not isinstance(text, str):
            watch["failures"] += 1
            error = data.get("error") if isinstance(data, dict) else None
            watch["error"] = str(error or "Couldn't read it")[:300]
            watch["due"] = now + self._wait(watch)
            self._save()
            return
        text = text[:MAX_TEXT]
        old = watch["text"]
        if landed:
            watch["landed"] = landed
        watch.update(error="", checked=now, due=now + next_delay(watch["interval"], 0))
        if watch.get("question"):
            self._ask(watch, text)  # (asked every time: the answer's what you wanted, changed or not)
            self._save()
            return
        watch.update(failures=0, text=text)
        if old is not None and changed(old, text):
            watch.update(before=old, after=text, changed=now, summary=diff_summary(old, text))
            self._tell(watch)
        self._save()

    @staticmethod
    def _wait(watch) -> int:
        """Seconds to the next look after one that failed: a question's is soon, the first few times."""
        usual = next_delay(watch["interval"], watch["failures"])
        return min(RETRY_SECONDS, usual) if watch.get("question") and watch["failures"] <= RETRIES else usual

    def _tell(self, watch):
        """Claude's line for it if Claude's here (the plain summary meanwhile, and if it can't), then the notice.
        (Whichever assistant you chose, here and for questions: a page you're signed in to went to Claude from
        someone who'd picked the model on their own computer.)"""
        ai = self.window.assistant()
        if ai is None:
            self._notify(watch)
            return
        from .ai import page_block
        request = ai.ask(
            page_block(watch["title"], watch["url"], "BEFORE:\n" + watch["before"][:20_000] + "\n\nAFTER:\n"
                       + watch["after"][:20_000]) +
            "\n\nThat's part of a web page before and after it changed. Say what changed in one short line, under 12 "
            "words, the way a person would tell a friend (for example: Price dropped to $249). Only the line.")
        watch_id = watch["id"]

        def said(line):
            kept = self.get(watch_id)
            lines = line.strip().splitlines()
            line = lines[0].strip(" \"'“”`*") if lines else ""
            if kept is not None and line:
                kept["summary"] = line[:200]
                self._save()
            self._notify(kept or watch)
        request.finished.connect(said)
        request.failed.connect(lambda _message: self._notify(self.get(watch_id) or watch))

    def _ask(self, watch, text):
        """A scheduled question: asked about the page as it is now, and the answer told."""
        ai = self.window.assistant()
        watch_id = watch["id"]
        if ai is None:
            watch["error"] = "There's no assistant on to ask (View → Claude Features)"
            self._save()
            return
        from .ai import page_block
        request = ai.ask(
            page_block(watch["title"], watch["url"], text) +
            "\n\nUsing the page above as it is right now, answer the question below in at most 150 words, using "
            "Markdown where it helps. If the page doesn't cover it, say so briefly.\n\nQuestion: " + watch["question"])

        def answered(answer):
            kept = self.get(watch_id)
            if kept is None:
                return
            if not answer.strip():
                failed("the answer came back empty")
                return
            kept.update(answer=answer.strip()[:8000], answered=time.time(), failures=0, error="")
            self._save()
            self._notify(kept)

        def failed(message):
            kept = self.get(watch_id)
            if kept is not None:
                kept["failures"] += 1
                kept["error"] = f"Couldn't ask: {message}"[:300]
                kept["due"] = time.time() + self._wait(kept)
                self._save()
        request.finished.connect(answered)
        request.failed.connect(failed)

    def _notify(self, watch):
        self.window.notifications.present(self.window.profile, _Notice(self.window, watch))

    def stop(self):
        self._done_with_page()


# --- The feature: its menus and Settings page ---------------------------------------------------------------------

def every(minutes) -> str:
    return f"Every {INTERVAL_NAMES.get(minutes, f'{minutes} minutes')}"


class PageWatchFeature(Feature):
    name = "page_watch"

    def __init__(self, window):
        super().__init__(window)
        self.watcher = Watcher(window)
        self._settings_page_fill = None

    def shutdown(self):
        self.watcher.stop()

    def _watchable(self, url) -> bool:
        return QUrl(url or "").scheme() in ("http", "https")

    def watch_tab(self, tab):
        """"Watch for Changes…": the page's main text, as often as you choose."""
        from PyQt6.QtWidgets import QInputDialog
        window = self.window
        if tab is None or not self._watchable(tab.url):
            window.toast("Only web pages can be watched")
            return
        names = [every(m) for m in INTERVALS]

        def chosen(minutes):
            watch = self.watcher.add(tab.url, tab.label, interval=minutes, profile=self._profile_of(tab))
            window.toast(f"Watching {display_host(tab.url)} · you'll hear when it changes" if watch is not None
                         else "You're already watching this page")
            self._refresh_settings()
        from . import forms
        form = forms.open_form(
            window, "Watch for Changes",
            [forms.section({"id": "every", "kind": "menu", "label": "Check", "value": str(DEFAULT_INTERVAL),
                            "options": [{"value": str(m), "label": n} for m, n in zip(INTERVALS, names)]},
                           footer=f"You'll hear when {display_host(tab.url)} changes.")],
            [{"id": "cancel", "label": "Cancel", "role": "cancel"}, {"id": "watch", "label": "Watch", "role": "default"}],
            lambda _, values: chosen(next((m for m in INTERVALS if str(m) == values.get("every")), DEFAULT_INTERVAL)),
            width=420, height=220)
        if form is not None:
            return form
        picked, ok = QInputDialog.getItem(window, "Watch for Changes", f"Check {display_host(tab.url)} for changes:",
                                          names, INTERVALS.index(DEFAULT_INTERVAL), False)
        if ok:
            chosen(INTERVALS[names.index(picked)])
        return None

    def schedule_question(self, tab, question=""):
        """Ask a question about this page every so often (Dia's scheduled asks), and be told each answer."""
        from PyQt6.QtWidgets import QInputDialog
        window = self.window
        if tab is None or not self._watchable(tab.url):
            window.toast("Only web pages can have a question scheduled")
            return None
        if window.assistant() is None:
            window.toast("Turn on Claude features (View → Claude Features) to schedule a question")
            return None
        names = [every(m) for m in INTERVALS]

        def chosen(text, minutes):
            text = (text or "").strip()
            if not text:
                return "Type the question to ask"
            watch = self.watcher.add(tab.url, tab.label, interval=minutes, profile=self._profile_of(tab), question=text)
            window.toast(f"You'll be told the answer {every(minutes).lower()} · Settings → Watched Pages"
                         if watch is not None else "That question's already scheduled for this page")
            self._refresh_settings()
            return None
        from . import forms
        form = forms.open_form(
            window, "Schedule a Question",
            [forms.section({"id": "question", "kind": "text", "label": "Question", "value": question,
                            "placeholder": "What's new here since yesterday?"},
                           {"id": "every", "kind": "menu", "label": "Ask", "value": "1440",
                            "options": [{"value": str(m), "label": n} for m, n in zip(INTERVALS, names)]},
                           footer=f"Asked about {display_host(tab.url)} as it is then, with your logins; you'll be "
                                  "told each answer.")],
            [{"id": "cancel", "label": "Cancel", "role": "cancel"}, {"id": "ask", "label": "Schedule", "role": "default"}],
            lambda _, values: chosen(values.get("question"),
                                     next((m for m in INTERVALS if str(m) == values.get("every")), 1440)),
            width=460, height=280)
        if form is not None:
            return form
        text, ok = QInputDialog.getText(window, "Schedule a Question", f"Ask about {display_host(tab.url)}:",
                                        text=question)
        if not ok or not text.strip():
            return None
        picked, ok = QInputDialog.getItem(window, "Schedule a Question", "How often:", names, len(INTERVALS) - 1, False)
        if ok:
            chosen(text, INTERVALS[names.index(picked)])
        return None

    def _profile_of(self, tab):
        """The profile of the Space `tab` is in (its sign-ins), or None for the default one."""
        from .webview import DEFAULT_PROFILE
        loc = self.window.store.locate(tab) if tab is not None else None
        name = getattr(loc[1], "profile", None) if loc else None
        return name if name and name != DEFAULT_PROFILE else None

    def watch_selection(self, view, tab):
        """"Watch This": the element around the selection, found again by its selector (or the text it had)."""
        window = self.window
        url = view.url().toString()

        def got(found):
            if not isinstance(found, dict) or not found.get("selector"):
                window.toast("Couldn't tell which part of the page that is: try Watch for Changes on the tab")
                return
            watch = self.watcher.add(url, (tab.label if tab is not None else view.title()) or display_host(url),
                                     found["selector"], found.get("text") or None,  # (nothing yet: not "")
                                     profile=self._profile_of(tab))
            window.toast(f"Watching that part of {display_host(url)} · you'll hear when it changes"
                         if watch is not None else "You're already watching that")
            self._refresh_settings()
        view.page().runJavaScript(SELECTION % {"max": MAX_TEXT}, WORLD, got)

    def stop_watching(self, watch_id):
        """From a tab's menu: said, and with an Undo (what it's found so far goes with it)."""
        watch = self.watcher.get(watch_id)
        if watch is None:
            return
        self.watcher.remove(watch_id)
        self._refresh_settings()

        def undo():
            if self.watcher.find(watch["url"], watch["selector"], watch.get("question")) is None:
                self.watcher.watches.append(watch)
                self.watcher._save()
                self._refresh_settings()
        self.window.toast(f"Stopped watching {display_host(watch['url'])}", undo)

    def tab_menu(self, menu, tab, kind):
        if not self._watchable(tab.url):
            return
        watched = self.watcher.find(tab.url)
        if watched is not None:
            self.window._act(menu, "ph.bell-ringing", "Stop Watching for Changes",
                             lambda: self.stop_watching(watched["id"]))
        else:
            self.window._act(menu, "ph.bell-ringing", "Watch for Changes…", lambda: self.watch_tab(tab))

    def selection_menu(self, menu, view, text):
        from PyQt6.QtGui import QAction
        if not self._watchable(view.url().toString()) or view.page().profile().isOffTheRecord():
            return []  # (nor a private window's page: watched, it was kept for good, and looked at with your logins)
        tab = next((t for t in self.window.store.all_tabs() if t.view is view), None)
        action = menu_item(QAction("Watch This", menu), "selection", "ph.bell-ringing")
        action.triggered.connect(lambda: self.watch_selection(view, tab))
        return [action]

    def commands(self):
        return [("Watch This Page for Changes", "ph.bell-ringing", lambda: self.watch_tab(self.window.current_tab)),
                ("Schedule a Question About This Page", "ph.clock-clockwise",
                 lambda: self.schedule_question(self.window.current_tab))]

    # --- Settings → Watched Pages ---------------------------------------------------------------------------

    def settings_pages(self):
        return [("watched", "ph.bell-ringing", "Watched Pages", self._settings_page, None)]

    def settings_shown(self, settings):
        self._refresh_settings()

    def _refresh_settings(self):
        if self._settings_page_fill is not None:
            try:
                self._settings_page_fill()
            except RuntimeError:  # (Settings was closed: its widgets are gone)
                self._settings_page_fill = None

    def _settings_page(self, settings):
        from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
        from .settings import _combo
        watcher = self.watcher
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)

        def detail(w):
            parts = [display_host(w["url"]), "Paused" if w["paused"] else every(w["interval"])]
            if w["error"]:
                parts.append(f"Last look: {w['error']}")
            if w.get("question"):
                parts.insert(0, f"Asks “{_short(w['question'], 80)}”")
                if w.get("answered"):
                    when = time.strftime(portable("%b %-d"), time.localtime(w["answered"]))
                    parts.append(f"Answered {when}")
            elif w["summary"]:
                when = time.strftime(portable("%b %-d"), time.localtime(w["changed"])) if w["changed"] else ""
                parts.append(f"Changed{' ' + when if when else ''}: {w['summary']}")
            return " · ".join(parts)

        def fill():
            while outer.count():
                item = outer.takeAt(0)
                if item.widget() is not None:
                    item.widget().hide()
                    item.widget().deleteLater()
            rows = []
            for w in list(watcher.watches):
                actions = QWidget()
                a = QHBoxLayout(actions)
                a.setContentsMargins(0, 0, 0, 0)
                often = _combo([(m, every(m)) for m in INTERVALS], w["interval"])
                often.currentIndexChanged.connect(lambda _=0, c=often, i=w["id"]: watcher.set_interval(i, c.currentData()))
                pause = QPushButton("Resume" if w["paused"] else "Pause")
                pause.clicked.connect(lambda _=False, x=w: (watcher.set_paused(x["id"], not x["paused"]), fill()))
                remove = QPushButton("Remove")
                remove.clicked.connect(lambda _=False, x=w: prompts.confirm(
                    settings, "Stop Watching", f"Stop watching “{x['title']}”? What it's found so far goes too.",
                    lambda: (watcher.remove(x["id"]), fill()), action="Stop Watching", destructive=True))
                for widget in (often, pause):
                    a.addWidget(widget)
                if w.get("question") and w.get("answer"):
                    answer = QPushButton("Answer…")
                    answer.clicked.connect(lambda _=False, x=w: show_answer(settings, x, settings.browser))
                    a.addWidget(answer)
                elif w["before"] or w["after"]:
                    changes = QPushButton("Changes…")
                    changes.clicked.connect(lambda _=False, x=w: show_changes(settings, x, settings.browser))
                    a.addWidget(changes)
                a.addWidget(remove)
                title = w["title"] + (" (a part of it)" if w["selector"] else "") + (" · a question" if w.get("question") else "")
                rows.append(settings._row(title, detail(w), actions, plain=True))  # (the page's own words)
            if not rows:
                empty = QLabel("Nothing watched yet. Right-click a tab and choose Watch for Changes…, or select part "
                               "of a page, right-click it and choose Watch This. Or schedule a question from the ⚡ "
                               "menu in Ask About This Page.")
                empty.setObjectName("Hint")
                empty.setWordWrap(True)
                empty.setContentsMargins(0, 8, 0, 8)
                rows.append(empty)
            about = QLabel("Each page is checked in the background with your logins, one at a time. Dates, times, "
                           "\"3 minutes ago\" and view counts don't count as changes.")
            about.setObjectName("Hint")
            about.setWordWrap(True)
            outer.addWidget(settings._card(rows))
            outer.addWidget(about)
            outer.addStretch(1)
        self._settings_page_fill = fill
        fill()
        return page


def show_answer(parent, watch, browser=None):
    """A scheduled question's last answer."""
    from . import forms, prompts
    when = time.strftime(portable("%b %-d, %-I:%M %p"), time.localtime(watch["answered"])) if watch.get("answered") else ""
    if browser is not None and forms.open_form(
            browser, f"Answer · {watch['title']}",
            [forms.section({"kind": "hint", "text": watch["question"] + (f" ({when})" if when else "")},
                           {"kind": "block", "text": watch["answer"], "height": 300})],
            [{"id": "done", "label": "Done", "role": "default"}], lambda *_: None, width=560, height=460,
            on_page=forms.native_page_of(parent)) is not None:
        return
    prompts.tell(parent, f"Answer · {watch['title']}", watch["question"] + "\n\n" + watch["answer"])


def show_changes(parent, watch, browser=None):
    """The last change: what was there and what is now, line by line (- before, + after). A native sheet where it can
    be (forms.py), else Qt's dialog."""
    from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QVBoxLayout
    from . import forms
    lines = difflib.unified_diff((watch["before"] or "").splitlines(), (watch["after"] or "").splitlines(),
                                 "Before", "After", lineterm="", n=2)
    diff = "\n".join(list(lines)[2:][:2000]) or "(Only spacing changed.)"
    if browser is not None and forms.open_form(
            browser, f"Changes · {watch['title']}",
            [forms.section({"kind": "hint", "text": watch["summary"] or "What changed"},
                           {"kind": "block", "text": diff, "height": 340})],
            [{"id": "done", "label": "Done", "role": "default"}], lambda *_: None, width=620, height=520,
            on_page=forms.native_page_of(parent)) is not None:
        return
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"Changes · {watch['title']}")
    v = QVBoxLayout(dialog)
    heading = QLabel(watch["summary"] or "What changed")
    heading.setTextFormat(Qt.TextFormat.PlainText)  # (the page's own words)
    heading.setWordWrap(True)
    v.addWidget(heading)
    text = QPlainTextEdit(diff)
    text.setReadOnly(True)
    text.setMinimumSize(560, 360)
    v.addWidget(text)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    v.addWidget(buttons)
    dialog.exec()


FEATURE = PageWatchFeature

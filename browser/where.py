# Where was I?: come back to a Space after a day or more, and its start page has the pages you were in the middle of
# there, with Sum It Up for a couple of lines about them. With a tab already open, a message offers it.
# ⌘T → Where Was I? has them any time.
#
# A page counts once you've been on it for a while (LONG_ENOUGH_MS). Each Space's last few are kept in a file of their
# own on this Mac (where.json). Only what's still in your history is ever shown, so anything taken out of that is out of
# here too. What the pages say is sent to the assistant only when you click Sum It Up, and never an Excluded Site's.

import time

from PyQt6 import sip
from PyQt6.QtCore import QSize, Qt, QTimer
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget

from . import storage
from .ai import untrusted
from .features import Feature
from .models import display_host
from .page_index import indexable, skipped_sites
from .since import since_when
from .start_view import ElidedButton, hidden_parts
from .theme import letter_icon

FILE = "where.json"
PART = "where"  # (its name among the start page's parts: start_view.PARTS)
AWAY = 20 * 3600  # seconds: this long away from a Space, and it's coming back to it
SHOWN_FOR = 8 * 3600  # (back this long: what you're doing now is what you're in the middle of)
LONG_ENOUGH_MS = 10_000
KEPT, SHOWN = 12, 5
PAGE_TEXT = 3000  # characters of each, for the summary


def clean(data) -> dict:
    """The file, put right: {space id: {"pages": […], "before": […], "back": when}}, pages newest first."""
    def pages(value):
        return [{"url": p["url"], "title": str(p.get("title") or "")[:300], "ts": float(p["ts"])}
                for p in (value if isinstance(value, list) else [])
                if isinstance(p, dict) and isinstance(p.get("url"), str) and isinstance(p.get("ts"), (int, float))][:KEPT]
    spaces = data.get("spaces") if isinstance(data, dict) else None
    return {key: {"pages": pages(s.get("pages")), "before": pages(s.get("before")),
                  "back": s["back"] if isinstance(s.get("back"), (int, float)) else 0}
            for key, s in (spaces.items() if isinstance(spaces, dict) else ()) if isinstance(s, dict)}


def summary_prompt(name, pages) -> str:
    """pages: [(title, url, when, text)]"""
    blocks = [f"<page>\nTitle: {untrusted(title)}\nURL: {untrusted(url)}\nLast on it: {when}\n\n{untrusted(text)}\n</page>"
              for title, url, when, text in pages]
    return ("\n\n".join(blocks) + f"\n\nThose are the pages I was on last, newest first, in the part of my browser I call "
            f"“{untrusted(name)}”. I'm coming back to it now. In two or three plain sentences, under 60 words, remind me "
            "what I seem to have been in the middle of, and which page to pick up from. Speak to me as “you”. Say only "
            "what the pages show; don't guess at reasons. No Markdown, no links.")


class WhereFeature(Feature):
    name = "where"

    def __init__(self, window):
        super().__init__(window)
        self.path = storage.data_dir() / FILE
        self.spaces = clean(storage.read_json(self.path))
        self.asked = None      # the Space it was asked for in, however short a time it's been
        self.summaries = {}    # {space id: what the assistant said}
        self.request = None
        self.said = None       # (the label it's written in)
        self.button = None
        self._on = QTimer(window, singleShot=True, interval=LONG_ENOUGH_MS, timeout=self.note)
        self._save = QTimer(window, singleShot=True, interval=3000, timeout=self.save)

    def save(self):
        self._save.stop()
        ids = {s.id for s in self.window.store.everywhere}
        self.spaces = {key: s for key, s in self.spaces.items() if key in ids}  # (a deleted Space's go)
        storage.write_json(self.path, {"version": 1, "spaces": self.spaces}, private=True)

    def shutdown(self):
        if self.request is not None:
            self.request.cancel()
        self.save()

    def history_cleared(self):
        self.spaces, self.summaries, self.asked = {}, {}, None
        self.save()

    # --- Keeping the trail ------------------------------------------------------------------------------------------

    def _of(self, space) -> dict:
        """A Space's trail; if you've been away from it long enough, what you were doing then is set aside first."""
        kept = self.spaces.setdefault(space.id, {"pages": [], "before": [], "back": 0})
        if kept["pages"] and time.time() - kept["pages"][0]["ts"] > AWAY:
            kept["before"], kept["pages"], kept["back"] = kept["pages"], [], time.time()
            self.summaries.pop(space.id, None)
            self._save.start()
        return kept

    def tab_shown(self, tab):
        if tab is None:
            self._on.stop()
            return
        space = self.window.store.active_space
        if space is not self.window.store.outer_space:  # (inside a Constellation there's no start page to show it on)
            self._on.stop()
            return
        self._on.start()
        kept = self.spaces.get(space.id)
        if kept and kept["pages"] and time.time() - kept["pages"][0]["ts"] > AWAY:
            self._of(space)
            if self._pages(space) and PART not in hidden_parts(self.window.store):  # (turned off: not offered either)
                self.window.toast(f"Back in {space.name}", self.show, "Where Was I?")

    def url_changed(self, tab, url):
        if tab is self.window.current_tab and self.window.store.active_space is self.window.store.outer_space:
            self._on.start()

    def note(self):
        """Still on the same page: it's one you're in the middle of."""
        tab = self.window.current_tab
        if tab is None or not tab.url.startswith(("http://", "https://")):
            return
        kept = self._of(self.window.store.active_space)
        kept["pages"] = [{"url": tab.url, "title": tab.label, "ts": time.time()},
                         *(p for p in kept["pages"] if p["url"] != tab.url)][:KEPT]
        self._save.start()

    def _pages(self, space) -> list[dict]:
        """What to show there: what you were doing before you went away, or if you asked, whatever's last."""
        kept = self._of(space)
        pages = kept["before"] if time.time() - kept["back"] < SHOWN_FOR else []
        if not pages and self.asked == space.id:
            pages = kept["pages"] or kept["before"]
        known = {h["url"] for h in self.window.store.history}
        return [p for p in pages if p["url"] in known][:SHOWN]

    # --- On the start page -------------------------------------------------------------------------------------------

    def start_page_parts(self, space) -> list:
        if space is None:
            return []
        pages = self._pages(space)
        return [(PART, self._part(space, pages))] if pages else []

    def _part(self, space, pages) -> QWidget:
        part = QWidget()
        column = QVBoxLayout(part)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        head = QHBoxLayout()
        title = QLabel(f"WHERE YOU WERE · {since_when(pages[0]['ts']).upper()}")
        title.setObjectName("StartHeading")
        head.addWidget(title, 1)
        self.said = said = QLabel(self.summaries.get(space.id, ""))
        ai = self._assistant()
        if ai is not None and self._readable(pages):
            sum_up = QPushButton("Sum It Up")
            sum_up.setObjectName("StartLink")
            sum_up.setToolTip(f"Sends what these pages say to {self.window.feature('claude').assistant_name(ai)}")
            sum_up.setCursor(Qt.CursorShape.PointingHandCursor)
            sum_up.clicked.connect(lambda: self.sum_up(space, pages))
            sum_up.setVisible(not said.text())
            self.button = sum_up
            head.addWidget(sum_up)
        close = QToolButton()
        close.setObjectName("StartBannerClose")
        close.setText("✕")
        close.setToolTip("Done with these")
        close.setAccessibleName("Done with these")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(lambda: self.done(space))
        head.addWidget(close)
        column.addLayout(head)
        said.setObjectName("StartSaid")
        said.setWordWrap(True)
        said.setTextFormat(Qt.TextFormat.PlainText)
        said.setVisible(bool(said.text()))
        column.addWidget(said)
        for page in pages:
            host = display_host(page["url"])
            row = ElidedButton(page["title"] if page["title"].strip() else host, "  ")
            row.setObjectName("StartClosed")
            row.setIcon(storage.favicon(page["url"]) or letter_icon(host or "?", self.window.theme.accent, 32))
            row.setIconSize(QSize(16, 16))
            row.setToolTip(page["url"])
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            row.clicked.connect(lambda _=False, url=page["url"]: self.open(url))
            column.addWidget(row)
        return part

    def open(self, url):
        """Its tab, if it's still open in this Space, or a new one."""
        window = self.window
        tab = next((t for t in window.store.visible_tabs() if t.url == url), None)
        window.activate_tab(tab) if tab is not None else window.open_url(url)

    def done(self, space):
        kept = self._of(space)
        kept["before"] = []
        if self.asked == space.id:
            self.asked = None
        self._save.start()
        self.window.content.empty.refresh()

    def show(self):
        """The start page, with where you were on it."""
        window = self.window
        if window.store.active_space is not window.store.outer_space:
            window.switch_space(window.store.outer_space)
        space = window.store.active_space
        self.asked = space.id
        if not self._pages(space):
            self.asked = None
            window.toast(f"Nothing yet: pages you spend time on in {space.name} will be here")
            return
        window.content.empty.bring_back(PART)
        if window.current_tab is not None:
            window.show_start_page()
        window.content.empty.refresh()

    def commands(self):
        return [("Where Was I?", "ph.compass", self.show)]

    # --- Sum It Up ---------------------------------------------------------------------------------------------------

    def _assistant(self):
        claude = self.window.feature("claude")
        return claude.assistant() if claude is not None else None

    def _readable(self, pages) -> list[dict]:
        skip = skipped_sites(self.window.store.settings)
        return [p for p in pages if indexable(p["url"], skip)]

    def sum_up(self, space, pages):
        ai, pages = self._assistant(), self._readable(pages)
        if ai is None or not pages:
            return
        texts = self.window.page_index.texts([p["url"] for p in pages])
        if self.request is not None:
            self.request.cancel()
        request = self.request = ai.ask(summary_prompt(space.name, [
            (p["title"], p["url"], since_when(p["ts"]), texts.get(p["url"], "")[:PAGE_TEXT]) for p in pages]))
        self._say("Reading…")

        def answered(text):
            if self.request is request:
                self.summaries[space.id] = " ".join(text.split())
                if self.window.store.active_space is space:
                    self._say(self.summaries[space.id])
        request.partial.connect(answered)
        request.finished.connect(answered)
        request.failed.connect(lambda why: self.request is request and self._say(f"Couldn't sum it up: {why}", True))

    def _say(self, text, again=False):
        if self.said is not None and not sip.isdeleted(self.said):
            self.said.setText(text)
            self.said.show()
            if self.button is not None and not sip.isdeleted(self.button):
                self.button.setVisible(again)


FEATURE = WhereFeature

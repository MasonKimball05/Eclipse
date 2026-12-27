# The Library (⌘Y), drawn by SwiftUI (native/Sources/Library.swift) on a Mac where the native pages are built.
# LibraryWindow (library.py) is still made, never shown: it reads the entries and does what's asked (open, remove,
# clear); this sends the section's entries over and passes on what's done in the native window.

import json

from PyQt6 import sip
from PyQt6.QtCore import QObject, Qt, QTimer

from . import native
from .library import SHOW_AT_MOST, LibraryWindow, about, day_label, when

POLL_MS = 2000  # (while it's open: a page you visit meanwhile shows up)
SYMBOLS = {"history": "clock.arrow.circlepath", "archive": "archivebox", "notes": "note.text", "answers": "safari"}


class NativeLibrary(QObject):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.qt = LibraryWindow(browser)  # (never shown: the entries, and what's done to them)
        self.page = None
        self.query = ""
        self._entries: list[dict] = []
        self._icons: dict[str, str] = {}  # (each site's icon as a picture, made once)
        self._sent = ""
        self._poll = QTimer(self, interval=POLL_MS, timeout=self._tick)

    def open(self, section="history"):
        self.qt.section = section
        if self.page is not None and self.page.is_open():
            self.page.update({"section": section, **self.describe()})
            self.page.front()
            return
        state = self.describe()
        self._sent = json.dumps(state)
        self.page = native.NativePage({
            "page": "library", "title": "Library", "section": section, "show_title": True, "width": 940, "height": 680,
            "min_width": 640, "min_height": 400, "sections": [{"key": k, "title": t, "symbol": self._symbol(k)}
                                                              for k, _, t in self.qt.sections],
            **state, **native.theme_state(self.browser.theme)}, self)
        self.qt.native_page = self.page  # (its questions: sheets on the native window, prompts.py)
        self.page.action.connect(self._act)
        self.page.closed.connect(self._closed)
        self._poll.start()

    def _symbol(self, key) -> str:
        return self.qt.added[key].symbol if key in self.qt.added else SYMBOLS[key]

    def _closed(self):
        self._poll.stop()
        self.page = None

    def isVisible(self) -> bool:
        return self.page is not None and self.page.is_open()

    def close(self):
        if self.page is not None:
            self.page.close()

    def apply_theme(self):
        self.qt.apply_theme()
        if self.page is not None:
            self.page.update(native.theme_state(self.browser.theme))

    def describe(self) -> dict:
        qt = self.qt
        found = qt.matching(self.query)
        self._entries = found[:SHOW_AT_MOST]
        entries, icons = [], {}
        # Each entry keeps its number while it's listed: numbered by where it was, a page loading while a row's
        # menu was open (a new entry at the top) had Remove take a different page out of your history
        # (only those still listed are remembered, each search's and refresh's: numbered on, never reused)
        ids, kept = self.__dict__.get("_ids", {}), {}
        self._by_id = {}
        for entry in self._entries:
            key = (qt.section, entry["url"], entry.get("ts"), entry.get("path"))
            if key not in ids:
                self._next_id = getattr(self, "_next_id", 0) + 1
                ids[key] = self._next_id
            i = kept[key] = ids[key]
            self._by_id[i] = entry
            key = self._icon_key(entry["url"])
            if len(self._icons) > 600:
                self._icons.clear()  # (one per site and color ever listed, for the whole session: kept to some)
            if key not in self._icons:
                self._icons[key] = native.png(qt._icon(entry["url"]).pixmap(32, 32))
            icons[key] = self._icons[key]
            entries.append({"id": i, "title": entry["title"], "subtitle": entry.get("subtitle", ""),
                            "url": entry["url"], "tip": about(entry), "icon": key, "when": when(entry["ts"]) if entry["ts"] else "",
                            "day": entry.get("group") or (day_label(entry["ts"]) if entry["ts"] else "Earlier"),
                            "web": entry["url"].startswith("http"), "note": entry["url"].startswith("note:"),
                            "file": "path" in entry, "fixed": not qt.removable()})
        self._ids = kept
        total = len(found) if not self.query else len(qt.matching(""))  # (not read twice when there's no search)
        return {"entries": entries, "icons": icons, "empty": qt.empty_text(self.query), "query": self.query,
                "clear": {"history": "Clear History…", "archive": "Empty Archive…"}.get(qt.section, ""),
                "can_clear": total > 0, "count": total, "grouped": qt.grouped()}

    def _icon_key(self, url: str) -> str:
        """What a row's picture is: a site's own section's icon where it has one (google.com/maps, a subreddit), and
        whether it's the real icon or a letter, in this theme's color. By host alone, one row's picture went for
        every page of its site, a letter drawn before the icon came stayed all session, and a note's kept the color
        of the Space it was drawn in."""
        from . import storage
        from .models import display_host
        theme = self.browser.theme
        if url.startswith("note:"):
            return f"note:{theme.accent_text.name()}"
        if url.startswith("constellation:"):
            return f"constellation:{theme.accent_text.name()}"
        if url.startswith("file:"):
            return f"answer:{theme.accent_text.name()}"
        section = storage._section_key(url)
        site = section if section and storage._cached(section) is not None else display_host(url) or url[:40]
        return f"{site}:icon" if storage.favicon(url) is not None else f"{site}:{theme.accent.name()}"

    def _tick(self):
        # (only while Eclipse is the app you're using: every page read again each tick, all day, in the background;
        # coming back to the window reads them again anyway, its "focus")
        from PyQt6.QtWidgets import QApplication
        if QApplication.applicationState() == Qt.ApplicationState.ApplicationActive:
            self.refresh()

    def refresh(self):
        if self.page is None or sip.isdeleted(self.qt):
            return
        state = self.describe()
        text = json.dumps(state)
        if text != self._sent:
            self._sent = text
            self.page.update(state)

    def _act(self, name, event):
        if name == "section" and event.get("key") in [k for k, _, _ in self.qt.sections]:
            self.qt.section = event["key"]
            self.query = ""
        elif name == "search":
            self.query = str(event.get("value", ""))
        elif name == "clear":
            self._place_dialogs()
            self.qt._clear_all()
        elif name in ("open", "little", "copy", "remove") and event.get("id") in getattr(self, "_by_id", {}):
            entry = self._by_id[event["id"]]
            if name == "copy":
                self.qt.copy_link(entry)
                return
            if name == "remove":
                self._place_dialogs()
                self.qt._remove(entry)
            else:
                self.qt.open_entry(entry, little=name == "little")
        elif name != "focus":
            return
        self.refresh()

    def _place_dialogs(self):
        if (frame := self.page.frame()) is not None:
            self.qt.setGeometry(frame)  # (its question opens over the native window)


def window_for(browser):
    """The Library, natively where that's built, else Qt's window."""
    return NativeLibrary(browser) if native.available() else LibraryWindow(browser)

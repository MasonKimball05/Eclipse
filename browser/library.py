# The Library (⌘Y): everything you've been to or saved, searchable in one window:
# history, archived tabs, notes and Browse for Me answers, and any sections the features add (Read Later).

import html
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import qtawesome as qta
from PyQt6.QtCore import QRectF, QSize, Qt, QUrl
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QPainter
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                             QPushButton, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

from . import clean_links, prompts, storage
from .motion import FadesIn
from .models import display_host
from .shortcuts import for_here
from .sidebar_common import allow
from .theme import letter_icon, plain_tip, quiet_scrollbars, stylesheet
from .theme import ink as as_ink
from .timefmt import exactly, portable

SECTIONS = [
    ("history", "ph.clock-counter-clockwise", "History"),
    ("archive", "ph.archive", "Archived Tabs"),
    ("notes", "ph.note-pencil", "Notes"),
    ("answers", "ph.compass", "Browse for Me"),
]
SHOW_AT_MOST = 600
TAGS = re.compile(r"<(style|script)\b.*?</\1>|<[^>]+>", re.S)  # (an answer's a page of its own)
ENTRY, HEADER = Qt.ItemDataRole.UserRole, Qt.ItemDataRole.UserRole + 1


def when(ts: float) -> str:
    moment = datetime.fromtimestamp(ts)
    clock = moment.strftime(portable("%-I:%M %p"))
    today = datetime.now().date()
    if moment.date() == today:
        return clock
    if moment.date() == today - timedelta(days=1):
        return "Yesterday " + clock
    return moment.strftime(portable("%b %-d, %Y" if moment.year != today.year else "%b %-d"))


def _around(line: str, word: str, before=24) -> str:
    """A line from a little before the word (a row has room for only some of it)."""
    at = line.lower().find(word)
    return line.strip("#*- ") if at <= before else "…" + line[line.find(" ", at - before) + 1:]


def about(entry) -> str:
    """A row's tooltip: all of its title (rows cut long ones short), its address, and when."""
    url = entry["url"] if entry["url"].startswith(("http://", "https://")) else ""
    return "\n".join(x for x in (entry["title"], url if url != entry["title"] else "", exactly(entry.get("ts") or 0)) if x)


def day_label(ts: float) -> str:
    day = datetime.fromtimestamp(ts).date()
    today = datetime.now().date()
    if day == today:
        return "Today"
    if day == today - timedelta(days=1):
        return "Yesterday"
    if (today - day).days < 7:
        return day.strftime("%A")
    return day.strftime(portable("%A, %B %-d" + (", %Y" if day.year != today.year else "")))


class EntryDelegate(QStyledItemDelegate):
    """Rows: favicon · title · site … time. Day headers are small caps."""

    def __init__(self, library):
        super().__init__(library)
        self.library = library

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), 30 if index.data(HEADER) else 40)

    def paint(self, painter: QPainter, option, index):
        theme = self.library.browser.theme
        ink = QColor(theme.panel_text)
        rect = QRectF(option.rect)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        header = index.data(HEADER)
        font = QFont(painter.font())
        if header:
            font.setPixelSize(11)
            font.setBold(True)
            painter.setFont(font)
            dim = QColor(ink)
            dim.setAlphaF(as_ink(dim, 0.5))
            painter.setPen(dim)
            painter.drawText(rect.adjusted(10, 8, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                             header.upper())
            painter.restore()
            return

        entry = index.data(ENTRY)
        if option.state & QStyle.StateFlag.State_Selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.accent)
            painter.drawRoundedRect(rect.adjusted(2, 1, -2, -1), 8, 8)
            ink = QColor(theme.on_accent)  # (dark on a pale Space color)
        elif option.state & QStyle.StateFlag.State_MouseOver:
            hover = QColor(ink)
            hover.setAlphaF(0.06)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(hover)
            painter.drawRoundedRect(rect.adjusted(2, 1, -2, -1), 8, 8)

        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        icon = qta.icon(entry["glyph"], color=ink) if chosen and entry.get("glyph") else entry["icon"]
        icon.paint(painter, QRectF(rect.left() + 12, rect.center().y() - 8, 16, 16).toRect())
        left, right = rect.left() + 40, rect.right() - 12
        font.setPixelSize(12)
        painter.setFont(font)
        time_w = painter.fontMetrics().horizontalAdvance(entry["when"])
        dim = QColor(ink)
        dim.setAlphaF(0.85 if chosen else 0.55)  # (on the Space's color, any fainter can't be read)
        painter.setPen(dim)
        painter.drawText(QRectF(right - time_w, rect.top(), time_w, rect.height()),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, entry["when"])
        right -= time_w + 16

        font.setPixelSize(13)
        painter.setFont(font)
        fm = painter.fontMetrics()
        title = fm.elidedText(entry["title"], Qt.TextElideMode.ElideRight, int((right - left) * 0.68))
        painter.setPen(ink)
        painter.drawText(QRectF(left, rect.top(), right - left, rect.height()),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, title)
        sub_left = left + fm.horizontalAdvance(title) + 12
        font.setPixelSize(12)
        painter.setFont(font)
        painter.setPen(dim)
        sub = painter.fontMetrics().elidedText(entry["subtitle"], Qt.TextElideMode.ElideRight, int(max(right - sub_left, 0)))
        painter.drawText(QRectF(sub_left, rect.top(), right - sub_left, rect.height()),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, sub)
        painter.restore()


class LibraryWindow(FadesIn, QWidget):
    def __init__(self, browser):
        super().__init__(None, Qt.WindowType.Window)
        self.browser = browser
        self.store = browser.store
        self.section = "history"
        self.added = {s.key: s for s in browser.gather("library_sections")}  # (the features': Read Later)
        self.sections = [SECTIONS[0], *((s.key, s.icon, s.title) for s in self.added.values()), *SECTIONS[1:]]
        self.setObjectName("LibraryWindow")
        self.setProperty("panel", True)
        self.setWindowTitle("Library")
        self.resize(940, 680)
        self.setMinimumSize(640, 400)  # (its sections, and room beside them)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        # The sections, in the same side panel as Settings (clear of the traffic lights)
        side = QFrame()
        side.setObjectName("SettingsSide")
        side.setFixedWidth(220)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(10, 40 if sys.platform == "darwin" else 16, 0, 0)
        self.nav = QListWidget()
        self.nav.setObjectName("SettingsNav")
        self.nav.setIconSize(QSize(16, 16))
        for _, _, title in self.sections:
            self.nav.addItem(title)
        self.nav.currentRowChanged.connect(lambda row: self.show_section(self.sections[row][0]))
        quiet_scrollbars(self.nav)
        sv.addWidget(self.nav, 1)
        layout.addWidget(side)

        right = QWidget()
        right.setObjectName("SettingsBody")
        v = QVBoxLayout(right)
        v.setContentsMargins(24, 22, 24, 18)
        v.setSpacing(12)
        top = QHBoxLayout()
        self.title = QLabel()
        self.title.setObjectName("PanelTitle")
        self.count = QLabel()
        self.count.setObjectName("Hint")
        self.clear_btn = QPushButton()
        self.clear_btn.clicked.connect(self._clear_all)
        top.addWidget(self.title)
        top.addSpacing(8)
        top.addWidget(self.count)
        top.addStretch(1)  # (not the count's: it's hidden when there's nothing)
        top.addWidget(self.clear_btn)
        top.addStrut(self.clear_btn.sizeHint().height())  # (as tall with no button: the search box moved up and down)
        v.addLayout(top)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search…")
        self.search.textChanged.connect(self.refresh)
        self.search.returnPressed.connect(self._open_current)
        v.addWidget(self.search)
        self.list = QListWidget()
        self.list.setObjectName("LibraryList")
        quiet_scrollbars(self.list)
        self.list.setItemDelegate(EntryDelegate(self))
        self.list.setMouseTracking(True)
        self.list.setUniformItemSizes(False)
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)  # (narrower, a row's time was left past the edge)
        self.list.itemActivated.connect(self._open_item)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        v.addWidget(self.list, 1)
        self.empty = QLabel()
        self.empty.setObjectName("Hint")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        v.addWidget(self.empty, 1)  # (in the list's place, so the title and search box stay at the top)
        layout.addWidget(right, 1)
        self.apply_theme()

    def apply_theme(self):
        theme = self.browser.theme
        self.setStyleSheet(stylesheet(theme))
        for i, (_, icon, _) in enumerate(self.sections):
            self.nav.item(i).setIcon(qta.icon(icon, color=theme.panel_text, color_active=theme.on_accent))
        self.list.viewport().update()

    def open(self, section="history"):
        self.show_section(section)
        self.show()
        self.raise_()
        self.activateWindow()
        self.search.setFocus()
        self.search.selectAll()

    def show_section(self, section):
        self.section = section
        row = [s for s, _, _ in self.sections].index(section)
        if self.nav.currentRow() != row:
            self.nav.setCurrentRow(row)
        self.title.setText(self.sections[row][2])
        self.clear_btn.setText({"history": "Clear History…", "archive": "Empty Archive…"}.get(section, ""))
        self.clear_btn.setVisible(section in ("history", "archive"))
        self.refresh()

    # --- Entries ---------------------------------------------------------------------------

    @staticmethod
    def _glyph(url) -> str:
        """The icon of what isn't a site."""
        return "ph.note-pencil" if url.startswith("note:") else "ph.star-four" if url.startswith("constellation:") else \
            "ph.compass" if "/browse/" in url and url.startswith("file:") else ""

    def _icon(self, url):
        if glyph := self._glyph(url):
            return qta.icon(glyph, color=self.browser.theme.accent_text)
        return storage.favicon(url) or letter_icon(display_host(url) or "?", self.browser.theme.accent)

    def _entries(self) -> list[dict]:
        store = self.store
        if self.section in self.added:
            return self.added[self.section].entries()
        if self.section == "history":
            return [{"url": h["url"], "title": h.get("title") or h["url"], "ts": h["ts"],
                     "subtitle": display_host(h["url"]), "source": h} for h in store.history]
        if self.section == "archive":
            names = {s.id: s.name for s in store.everywhere}
            return [{"url": a["url"], "title": a.get("title") or a["url"], "ts": a.get("archived_at", 0),
                     "subtitle": " · ".join(filter(None, [display_host(a["url"]), names.get(a.get("space_id"))])),
                     "source": a} for a in store.archive]
        folder = storage.data_dir() / ("notes" if self.section == "notes" else "browse")
        entries = []
        def modified(path):
            try:
                return path.stat().st_mtime
            except OSError:
                return 0.0  # (gone since the folder was listed: skipped below)
        for path in sorted(folder.glob("*.md" if self.section == "notes" else "*.html"),
                           key=modified, reverse=True) if folder.exists() else []:
            try:
                text = path.read_text(errors="replace")
            except OSError:
                continue  # (deleted or renamed as the list was made: sync, or an editor saving)
            if self.section == "notes":
                first = next((l.strip().lstrip("#*-• ").strip() for l in text.splitlines() if l.strip()), "")
                title, url, sub = first or "Untitled Note", "note:" + path.stem, f"{len(text.split())} words"
            else:
                match = re.search(r"<title>(.*?)</title>", text, re.S)
                title = (html.unescape(match.group(1)) if match else path.stem).replace("✦", "").strip()
                url, sub = QUrl.fromLocalFile(str(path)).toString(), f"{text.count('class=\"source\"')} sources"
            entries.append({"url": url, "title": title, "ts": modified(path), "subtitle": sub, "path": path, "text": text})
        return entries

    def grouped(self) -> bool:
        """Whether the section's entries are under headers: the days, or a feature's own."""
        return self.added[self.section].grouped if self.section in self.added else self.section in ("history", "archive")

    def removable(self) -> bool:
        return self.section not in self.added or self.added[self.section].removable

    def matching(self, query: str) -> list[dict]:
        """The section's entries with every word of `query` in their title or address, or in what a note or an answer
        says (all of them for none)."""
        words, found = query.lower().split(), []
        for entry in self._entries():
            told = f"{entry['title']} {entry['url']}".lower()
            missing = [w for w in words if w not in told]
            if missing and entry.get("text"):
                lines = TAGS.sub("\n", entry["text"]).splitlines() if self.section == "answers" else entry["text"].splitlines()
                said = [" ".join(html.unescape(line).split() if self.section == "answers" else line.split()) for line in lines]
                within = "\n".join(said).lower()
                missing = [w for w in missing if w not in within]
                if not missing:  # (its row says where)
                    line = next((s for s in said if any(w in s.lower() for w in words if w not in told)), "")
                    entry["subtitle"] = _around(line, next((w for w in words if w in line.lower()), "")) or entry["subtitle"]
            if not missing:
                found.append(entry)
        return found

    def empty_text(self, query: str) -> str:
        if self.section in self.added:
            return "Nothing matches." if query.strip() else for_here(self.added[self.section].empty())
        empty = {"history": "No history yet.", "archive": "Nothing archived yet. Today tabs you stop using end up here.",
                 "notes": "No notes yet. ⇧⌘N starts one.", "answers": "No Browse for Me answers yet. Ask a question "
                                                                    "in ⌘T and press ⌘↩."}[self.section]
        return "Nothing matches." if query.strip() else for_here(empty)

    def refresh(self, *_):
        query = self.search.text().strip().lower()
        entries = self.matching(query)
        self.count.setText(f"{len(entries):,}" + (" matching" if query else ""))
        self.list.clear()
        last_day = None
        for entry in entries[:SHOW_AT_MOST]:
            day = entry.get("group") or (day_label(entry["ts"]) if entry["ts"] else "Earlier")
            if self.grouped() and day != last_day:
                header = QListWidgetItem()
                header.setData(HEADER, day)
                header.setFlags(Qt.ItemFlag.NoItemFlags)
                self.list.addItem(header)
                last_day = day
            entry["icon"], entry["glyph"] = self._icon(entry["url"]), self._glyph(entry["url"])
            entry["when"] = when(entry["ts"]) if entry["ts"] else ""
            item = QListWidgetItem()
            item.setData(ENTRY, entry)
            item.setToolTip(plain_tip(about(entry)))
            self.list.addItem(item)
        self.empty.setText(self.empty_text(query))
        self.empty.setVisible(not entries)
        self.list.setVisible(bool(entries))
        self.count.setVisible(bool(entries) or bool(query))  # (no "0" beside the title of an empty list)
        allow(self.clear_btn, entries or query, "Nothing here to clear")  # (nothing to clear)
        first = next((i for i in range(self.list.count()) if self.list.item(i).data(ENTRY)), None)
        if first is not None:
            self.list.setCurrentRow(first)

    # --- Actions ---------------------------------------------------------------------------

    def _open_current(self):
        item = self.list.currentItem()
        if item is not None and item.data(ENTRY):
            self._open_item(item)

    def _open_item(self, item, little=False):
        if item.data(ENTRY):
            self.open_entry(item.data(ENTRY), little)

    def open_entry(self, entry, little=False):
        url = entry["url"]
        if little and not url.startswith("note:"):
            self.browser.new_little_window(url)
            return
        if self.section in self.added:
            self.added[self.section].open(entry)
            self.refresh()
            self.browser.bring_to_front()
            return
        existing = next((t for t in self.store.all_tabs() if t.url == url), None)
        if existing is not None and (url.startswith("note:") or url.startswith("file:")):
            self.browser.activate_tab(existing)  # notes and answers already open: just go there
        elif self.section == "archive":
            if entry["source"] not in self.store.archive:
                self.refresh()  # (brought back already, from the sidebar: not a second tab of it)
                return
            self.browser.restore_archived(entry["source"])  # (into its own Space, and out of the archive)
            self.refresh()
            self.browser.bring_to_front()
            return
        else:
            self.browser.open_url(url)
        self.browser.bring_to_front()

    def _menu(self, pos):
        item = self.list.itemAt(pos)
        entry = item.data(ENTRY) if item else None
        if not entry:
            return
        b = self.browser
        menu = b._menu(self)
        b._act(menu, "ph.arrow-square-out", "Open", lambda: self._open_item(item))
        if not entry["url"].startswith("note:"):
            b._act(menu, "ph.app-window", "Open in Little Window", lambda: self._open_item(item, little=True))
        if entry["url"].startswith("http"):
            b._act(menu, "ph.link", "Copy Link", lambda: self.copy_link(entry))
        if self.removable():
            menu.addSeparator()
            b._act(menu, "ph.trash", "Delete" if "path" in entry else "Remove", lambda: self._remove(entry))
        menu.exec(self.list.viewport().mapToGlobal(pos))

    def copy_link(self, entry):
        QGuiApplication.clipboard().setText(clean_links.for_copy(entry["url"], self.browser.store.settings))

    def _remove(self, entry):
        if self.section in self.added:
            self.added[self.section].remove(entry)
            self.refresh()
            return
        if self.section == "history":
            # By URL: the entry may have been replaced since this list was drawn (you revisited it)
            self.store.history = [h for h in self.store.history if h["url"] != entry["url"]]
            self.browser.page_index.forget_url(entry["url"])  # and what that page said
        elif self.section == "archive":
            self.store.archive = [a for a in self.store.archive if a != entry["source"]]
        else:
            kind = "note" if self.section == "notes" else "answer"

            def delete():
                for tab in [t for t in self.store.all_tabs() if t.url == entry["url"]]:
                    self.browser.delete_tab(tab)  # close it first, so an open note doesn't save itself back
                entry["path"].unlink(missing_ok=True)
                self.store.schedule_save()
                self.refresh()
            prompts.confirm(self, f"Delete {kind.capitalize()}", f"Delete “{entry['title']}”? This can't be undone.",
                            delete, action="Delete", destructive=True)
            return
        self.store.schedule_save()
        self.refresh()

    def _clear_all(self):
        def done():
            self.store.schedule_save()
            self.refresh()

        def clear_history():
            self.store.history = []
            self.browser.page_index.clear()  # what you read goes with where you went
            self.browser.download_history.clear()  # (and what you downloaded: the files stay)
            self.browser.emit("history_cleared")
            done()

        def empty_archive():
            self.store.archive = []
            done()
        if self.section == "history":
            prompts.confirm(self, "Clear History", f"Delete all {len(self.store.history):,} history entries, and "
                            "the list of what you've downloaded? The files themselves are kept.",
                            clear_history, action="Clear History", destructive=True)
        elif self.section == "archive":
            prompts.confirm(self, "Empty Archive", f"Delete all {len(self.store.archive):,} archived tabs?",
                            empty_archive, action="Empty Archive", destructive=True)

# Search, from the bottom of the sidebar (as Dia has it): the tabs you used last and closed last, and what you type
# looked for in every Space's tabs, the closed ones and your history. For what you've had open; ⌘T is for going
# somewhere new. Its rows at the end lead to the rest: the chat, the Library, the start page.

from PyQt6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen
from PyQt6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QLineEdit, QListWidget, QListWidgetItem, QStyle,
                             QStyledItemDelegate, QVBoxLayout, QWidget)

from . import motion, screens, storage
from .command_bar import haystack, matches_query
from .features import Feature
from .icons import symbol
from .models import display_host, walk_tabs
from .shortcuts import for_here
from .sidebar_common import IconButton, tab_icon
from .theme import letter_icon, quiet_scrollbars, stylesheet
from .theme import ink as as_ink

FEW, MANY = 5, 50     # (tabs, closed ones and pages of history: before Show All, and after)
WIDTH, EDGE = 340, 18  # (the panel's; and the room around it for its shadow)
ROW, HEADING, LINE = 34, 26, 11
TALLEST = 680  # (its list: all it opens with, without scrolling, where the screen has the room)
KIND, RUN, NOTE = (Qt.ItemDataRole.UserRole + i for i in range(3))


class _Rows(QStyledItemDelegate):
    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel

    def sizeHint(self, option, index):
        return QSize(0, {"heading": HEADING, "line": LINE}.get(index.data(KIND), ROW))

    def paint(self, painter, option, index):
        text, kind = QColor(self.panel.browser.theme.panel_text), index.data(KIND)
        faint = QColor(text)
        faint.setAlphaF(as_ink(faint, 0.55))
        rect = option.rect
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = painter.font()
        if kind == "line":
            faint.setAlphaF(0.12)
            painter.setPen(QPen(faint, 1))
            painter.drawLine(rect.left() + 8, rect.center().y(), rect.right() - 8, rect.center().y())
        elif kind == "heading":
            font.setPixelSize(11)
            font.setWeight(font.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(faint)
            painter.drawText(rect.adjusted(10, 4, -10, 0), Qt.AlignmentFlag.AlignVCenter, index.data())
        else:
            if option.state & QStyle.StateFlag.State_Selected:
                lit = QColor(text)
                lit.setAlphaF(0.10)
                painter.setBrush(lit)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 9, 9)
            icon = index.data(Qt.ItemDataRole.DecorationRole)
            if icon is not None:
                icon.paint(painter, QRect(rect.left() + 10, rect.center().y() - 7, 16, 16))
            font.setPixelSize(13)
            painter.setFont(font)
            right, note = rect.right() - 10, index.data(NOTE) or ""
            if note:
                painter.setPen(faint)
                note = painter.fontMetrics().elidedText(note, Qt.TextElideMode.ElideRight, 110)
                wide = painter.fontMetrics().horizontalAdvance(note)
                painter.drawText(QRect(right - wide, rect.top(), wide + 1, rect.height()),
                                 Qt.AlignmentFlag.AlignVCenter, note)
                right -= wide + 10
            room = QRect(rect.left() + 36, rect.top(), right - rect.left() - 36, rect.height())
            painter.setPen(faint if kind == "more" else text)
            painter.drawText(room, Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(
                index.data(), Qt.TextElideMode.ElideRight, room.width()))
        painter.restore()


class SearchPanel(motion.FadesIn, QWidget):
    def __init__(self, browser):
        super().__init__(browser, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.browser = browser
        self.setStyleSheet(stylesheet(browser.theme))
        self._pages = None  # (history, newest first, and each page's words: _history)
        self.all = set()  # (the sections showing all they have)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(EDGE, EDGE, EDGE, EDGE)
        card = QFrame()
        card.setObjectName("SearchPanel")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(30)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 90))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.input = QLineEdit()
        self.input.setObjectName("SearchPanelInput")
        self.input.setPlaceholderText("Search tabs and history")
        self.input.addAction(symbol("ph.magnifying-glass", browser.theme.panel_text),
                             QLineEdit.ActionPosition.LeadingPosition)
        self.input.textChanged.connect(self._typed)
        self.input.installEventFilter(self)
        self.list = QListWidget()
        self.list.setObjectName("SearchPanelList")
        self.list.setItemDelegate(_Rows(self))
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        quiet_scrollbars(self.list)
        self.list.itemEntered.connect(lambda item: item.data(RUN) and self.list.setCurrentItem(item))
        self.list.itemClicked.connect(self._run)
        layout.addWidget(self.input)
        layout.addWidget(self.list)
        self.setFixedWidth(WIDTH + 2 * EDGE)

    # --- What's in it ------------------------------------------------------------------------

    def _tabs(self, words):
        """[(title, icon, note, what it does)], last used first; not the one you're on, till you type."""
        browser, store = self.browser, self.browser.store
        spaces = {id(t): s for s in store.everywhere for t in walk_tabs(s.pinned + s.today)}
        found = []
        for tab in sorted(store.all_tabs(), key=lambda t: t.last_active, reverse=True):
            if (tab is browser.current_tab and not words) or not matches_query(words, haystack(tab.label, tab.url)):
                continue
            space = spaces.get(id(tab))
            note = space.name if space is not None and space is not store.active_space else ""
            found.append((tab.label, tab_icon(tab, browser.theme), note, lambda t=tab: browser.activate_tab(t)))
        return found

    def _closed(self, words):
        browser, found = self.browser, []
        for entry in reversed(browser._closed):
            url = entry[0].get("url", "")
            title = entry[0].get("title") or display_host(url) or "Untitled"
            if matches_query(words, haystack(title, url)):
                # (by which one it is, not where: the list may change before it's picked)
                found.append((title, self._icon(url), "", lambda e=entry: e in browser._closed and
                              browser.reopen_closed_tab(browser._closed.index(e))))
        return found

    def _history(self, words):
        """Pages you've been to with every word typed, not those a row above has."""
        if not words:
            return []
        if self._pages is None:  # (thousands of them, maybe: put in order once, not at every letter)
            self._pages = [(e.get("url", ""), e.get("title") or e.get("url", ""),
                            haystack(e.get("title") or "", e.get("url", "")))
                           for e in sorted(self.browser.store.history, key=lambda e: e.get("ts", 0), reverse=True)]
        have, found = {t.url for t in self.browser.store.all_tabs()}, []
        for url, title, within in self._pages:
            if not matches_query(words, within) or url in have:
                continue
            have.add(url)
            found.append((title, self._icon(url), display_host(url), lambda u=url: self.browser.open_url(u)))
            if len(found) > MANY:
                break
        return found

    def _icon(self, url):
        return storage.favicon(url) or QIcon(letter_icon(display_host(url) or "?", self.browser.theme.accent, 32))

    def _ways(self):
        browser = self.browser
        chat = browser.feature("page_chat")
        ways = [("Ask About This Page", "ph.chats-circle", "⇧⌘A", chat.toggle)] \
            if chat is not None and browser.current_tab is not None else []
        ways += [("History", "ph.clock-counter-clockwise", "⌘Y", lambda: browser.open_library("history")),
                 ("Archived Tabs", "ph.archive", "", lambda: browser.open_library("archive")),
                 ("Downloads", "ph.download-simple", "⌥⌘L", browser.show_downloads)]
        if browser.current_tab is not None:
            ways.append(("Start Page", "ph.house", "⇧⌘H", browser.show_start_page))
        return ways

    def fill(self):
        words = self.input.text().lower().split()
        self.list.clear()
        for name, rows in (("Open Tabs", self._tabs(words)), ("Recently Closed", self._closed(words)),
                           ("History", self._history(words))):
            if not rows:
                continue
            rows.sort(key=lambda row: not matches_query(words, row[0].lower()))  # (its title says it, then its address)
            self._add(name, "heading")
            some = rows[:MANY if name in self.all else FEW]
            for title, icon, note, run in some:
                self._add(title, "row", icon, note, run)
            if len(rows) > len(some) and name not in self.all:
                self._add("Show All", "more", symbol("ph.dots-three", self.browser.theme.panel_text), "",
                          lambda n=name: self._show_all(n))
        if words and not self.list.count():
            self._add("Nothing you've had open matches", "heading")
        if words:
            self._add(f"Search the web for “{self.input.text().strip()}”", "row",
                      symbol("ph.globe-simple", self.browser.theme.panel_text), "⌘T", self._search_web)
        else:
            if self.list.count():
                self._add("", "line")
            for title, icon, keys, run in self._ways():
                self._add(title, "row", symbol(icon, self.browser.theme.panel_text), for_here(keys), run)
        self._step(1, start=-1)
        height = sum(self.list.sizeHintForRow(i) for i in range(self.list.count()))
        self.list.setFixedHeight(min(height, self.most) + 2)
        self._place()

    most = TALLEST  # (as tall as its list gets, on this screen: open_at)

    def _add(self, title, kind, icon=None, note="", run=None):
        item = QListWidgetItem(title)
        item.setData(KIND, kind)
        item.setData(RUN, run)
        item.setData(NOTE, note)
        if icon is not None:
            item.setData(Qt.ItemDataRole.DecorationRole, icon)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable if run else Qt.ItemFlag.NoItemFlags)
        self.list.addItem(item)

    def _typed(self):
        self.all.clear()
        self.fill()

    def _show_all(self, name):
        self.all.add(name)
        self.fill()

    def _search_web(self):
        typed = self.input.text().strip()
        self.browser.open_command_bar("new")
        self.browser.command_bar.input.setText(typed)

    # --- Picking one -------------------------------------------------------------------------

    def _step(self, by, start=None):
        """The next row down (or up) that does something."""
        at = self.list.currentRow() if start is None else start
        for _ in range(self.list.count()):
            at = (at + by) % self.list.count()
            if self.list.item(at).data(RUN):
                self.list.setCurrentRow(at)
                return

    def _run(self, item):
        run = item.data(RUN) if item is not None else None
        if run is None:
            return
        if item.data(KIND) != "more":
            self.close()
        run()

    def eventFilter(self, obj, event):
        if obj is self.input and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                self._step(1 if key == Qt.Key.Key_Down else -1)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._run(self.list.currentItem())
                return True
        return super().eventFilter(obj, event)

    # --- Where it goes -----------------------------------------------------------------------

    def open_at(self, anchor: QRect):
        """Above `anchor` (its button, on the screen), its near edge lined up with it."""
        self.anchor = anchor
        self.area = screens.area_at(anchor.center(), self.browser)
        self.most = max(160, min(TALLEST, anchor.top() - self.area.top() - 90))
        self.fill()
        self.show()
        self.input.setFocus()

    def _place(self):
        # (its layouts first: adjustSize() went by the list as tall as it was before, so with less in it the panel
        # stayed tall, and the box you're typing in moved to its middle)
        self.input.parentWidget().layout().activate()
        self.layout().activate()
        self.adjustSize()
        x = self.anchor.left() - EDGE
        if self.browser.sidebar_on_right:
            x = self.anchor.right() - self.width() + EDGE
        self.move(screens.fit(QRect(QPoint(x, self.anchor.top() - self.height() + EDGE - 6), self.size()),
                              self.area).topLeft())


class SearchPanelFeature(Feature):
    """The magnifying glass at the bottom of the sidebar, and what it opens (⇧⌘F)."""
    name = "search_panel"

    def __init__(self, window):
        super().__init__(window)
        self.button = self.panel = None

    def sidebar_buttons(self):
        self.button = IconButton("ph.magnifying-glass", "Search, Archive & Downloads (⇧⌘F)")
        self.button.setProperty("row_end", True)  # (at the far end, by the Spaces, as Dia's is)
        self.button.clicked.connect(self.open)
        self.button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)  # (the archive's quick menu)
        self.button.customContextMenuRequested.connect(
            lambda _pos: self.window.show_archive_menu(self.button.mapToGlobal(QPoint(0, 0))))
        return [self.button]

    def theme_changed(self):
        if self.button is not None:
            self.button.set_color(self.window.theme.text)

    ready = theme_changed

    def open(self):
        sidebar, button = self.window.sidebar, self.button
        if button is not None and button.isVisible():
            anchor = QRect(button.mapToGlobal(QPoint(0, 0)), button.size())
        elif sidebar.isVisible():  # (collapsed to icons: from its foot)
            anchor = QRect(sidebar.mapToGlobal(QPoint(8, sidebar.height() - 12)), QSize(sidebar.width() - 16, 1))
        else:  # (hidden: the window's own corner)
            x = self.window.width() - 40 if self.window.sidebar_on_right else 12
            anchor = QRect(self.window.mapToGlobal(QPoint(x, self.window.height() - 12)), QSize(28, 1))
        panel = self.panel = SearchPanel(self.window)
        panel.destroyed.connect(lambda _=None: self.panel is panel and setattr(self, "panel", None))
        panel.open_at(anchor)

    def commands(self):
        return [("Search Tabs & History", "ph.magnifying-glass", self.open)]

    def menus(self, add, menus, bar):
        add(menus["History"], "Search Tabs & History", "Ctrl+Shift+F", self.open)


FEATURE = SearchPanelFeature

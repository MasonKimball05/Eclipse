# Ask About This Page (⇧⌘A): a panel beside the page for a conversation about it, the follow-up questions
# Ask on Page (⌘F) can't take. Each tab has its own conversation; every question reads the page again, so
# answers follow what's on it now. Asked like every other Claude feature (ai.py): the page is untrusted
# text, and the CLI that answers has no tools, so the worst a page can do is make an answer wrong.
#
# Beside the page, drag its inner edge to make it wider or narrower. Or pop it out (the ⧉ button) into a
# small window of its own, which stays on top of other windows while its pin is in (click the pin to let
# it go behind them), and still follows the tab you're on. The ⧉ in it puts it back beside the page.
#
# As Dia's chat: "+ Add tabs or files" asks about other tabs and files along with the page (each tab read again with
# every question, each file read as it's added); the microphone asks out loud (macOS's own Dictation, into the
# box); the ⚡ menu keeps questions you ask often as saved prompts (also typed as /name), and can schedule one, to
# be asked about the page every so often (page_watch.py looks, and tells you the answer).

import time

from PyQt6 import sip
from PyQt6.QtCore import QByteArray, Qt, QTimer
from PyQt6.QtGui import QKeySequence, QPainter, QShortcut
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QTextBrowser, QVBoxLayout, QWidget

import qtawesome as qta

from . import motion, webengine
from .ai import as_words, page_block, untrusted
from .content import draw_answer
from .features import Feature
from .models import display_host
from .sidebar_common import ElidedLabel, TipButton
from .theme import set_plain_tip

WIDTH = 320               # beside the page, until you drag its edge
MIN_WIDTH, MAX_WIDTH = 260, 600
EDGE = 7                  # points of its inner edge that take hold to resize it
WIDTH_SETTING = "page_chat_width"
POPPED_SETTING = "page_chat_popped"
ON_TOP_SETTING = "page_chat_on_top"
GEOMETRY_SETTING = "page_chat_window"
STARTERS = [("Summarize", "Summarize this page in a few bullet points."),
            ("Key points", "What are the most important points or facts on this page?"),
            ("Explain simply", "Explain what this page is about in plain language, as if I'm new to the topic.")]
FAILED = "**Couldn't ask:**"  # (how an answer that never came begins)
HISTORY_TURNS = 6  # earlier questions and answers sent along with a new one (older ones drop off)
PROMPTS_SETTING = "saved_prompts"  # [{"name", "text"}]: questions kept to ask again (the ⚡ menu, or /name)
MAX_ADDED = 8  # tabs and files added to one conversation
MAX_QUEUED = 5  # questions waiting for the answers before them
READ_MS, READ_TRIES = 12_000, 5  # (an added tab: how long its page has to come, and how many looks find it empty)
FILE_TEXT_LIMIT = 40_000  # of each file's text (the page's own limit is ai.PAGE_TEXT_LIMIT)
FILE_BYTES_LIMIT = 5_000_000  # (bigger than that isn't read at all)
TEXT_FILES = "Text and documents (*.txt *.md *.markdown *.csv *.tsv *.json *.yaml *.yml *.xml *.html *.htm *.log " \
             "*.py *.js *.ts *.swift *.java *.c *.cpp *.h *.rs *.go *.rb *.sh *.sql *.css *.pdf " \
             "*.docx *.docm *.xlsx *.xlsm *.pptx *.pptm);;All files (*)"


def file_block(name, text) -> str:
    """A file added to the conversation, marked as what it is: its words are data, as a page's are."""
    return f"<file>\nName: {untrusted(name)}\n\n{untrusted(text[:FILE_TEXT_LIMIT])}\n</file>" + (
        "\n(That file goes on: this is only the start of it.)" if len(text) >= FILE_TEXT_LIMIT else "")


def prompt_for(title, url, text, turns, question, added=()) -> str:
    """What Claude is asked: the page, any other tabs and files added (("tab", title, url, text) or
    ("file", name, text)), the conversation so far, and the new question."""
    earlier = "".join(f"\nQuestion: {q}\nAnswer: {a}\n" for q, a, *_ in turns[-HISTORY_TURNS:]
                      if a and not a.startswith(FAILED))
    blocks = [page_block(title, url, text)]
    for item in added:
        blocks.append(page_block(*item[1:]) if item[0] == "tab" else file_block(*item[1:]))
    sources = ("the page above" if len(blocks) == 1 else
               "the page, the other tabs and the files above (the first page is the one open now)")
    return ("\n\n".join(blocks) +
            ("\n\nThe conversation about this page so far:\n" + earlier if earlier else "") +
            f"\n\nUsing {sources}, answer the question below in at most {180 if len(blocks) == 1 else 260} words, "
            "using Markdown where it helps. If they don't cover it, say so briefly, then answer from general "
            "knowledge if you can.\n\nQuestion: " + question)


def read_file(path) -> str:
    """A file's text, for the conversation: a PDF's words (where Qt can read PDFs), a Word, Excel or PowerPoint file's,
    or the file as text. Raises OSError or ValueError, with what's wrong, if it can't be read."""
    from pathlib import Path
    from . import office_text
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in office_text.SUFFIXES:
        return office_text.read(path, FILE_TEXT_LIMIT)
    if suffix in office_text.OLDER:
        raise ValueError(f"it's in Office's older format: save it as {office_text.OLDER[suffix]} first")
    if path.stat().st_size > FILE_BYTES_LIMIT:
        raise ValueError("it's too big (5 MB at most)")
    if path.suffix.lower() == ".pdf":
        try:
            from PyQt6.QtPdf import QPdfDocument
        except ImportError:
            raise ValueError("PDFs can't be read here") from None
        document = QPdfDocument(None)
        document.load(str(path))
        if document.pageCount() <= 0:
            raise ValueError("it isn't a PDF that can be read")
        words = []
        for page in range(document.pageCount()):
            words.append(document.getAllText(page).text())
            if sum(map(len, words)) > FILE_TEXT_LIMIT:
                break
        document.close()
        return "\n\n".join(words)
    data = path.read_bytes()
    if b"\0" in data[:4096]:
        raise ValueError("it isn't a text file")
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n")  # (Windows's line ends)


def saved_prompts(store) -> list[dict]:
    kept = store.settings.get(PROMPTS_SETTING)
    return [p for p in kept if isinstance(p, dict) and isinstance(p.get("name"), str)
            and isinstance(p.get("text"), str) and p["text"].strip()] if isinstance(kept, list) else []


def expand_prompt(store, typed: str) -> str:
    """"/name" (and anything after it) as the saved prompt it names, with the rest added; anything else as typed."""
    if not typed.startswith("/"):
        return typed
    word, _, rest = typed[1:].partition(" ")
    found = next((p for p in saved_prompts(store) if p["name"].lower().replace(" ", "") == word.lower()), None)
    return found["text"] + (("\n\n" + rest.strip()) if rest.strip() else "") if found else typed


def transcript(turns) -> str:
    """The conversation as Markdown: each question in bold, then its answer."""
    parts = []
    for question, answer, *_ in turns:
        parts.append(f"**{as_words(question)}**\n\n{answer or '*Reading the page…*'}")
    return "\n\n\u00a0\n\n".join(parts)  # (a little space between them: a rule drew a hard line across)


class Chip(QPushButton):
    """Something added to the question, or one waiting its turn: its name shortened to the room there is, so its ✕
    always shows."""

    def __init__(self, before, name):
        super().__init__()
        self._before, self._name = before, " ".join(name.split())
        self.setObjectName("PageChatChip")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)  # (as wide as the panel, whatever's in it)
        self.setAccessibleName(self._name)
        self._shorten()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._shorten()

    def _shorten(self):
        metrics = self.fontMetrics()
        room = self.width() - metrics.horizontalAdvance(f"{self._before}   ✕") - 24  # (its padding)
        # (& in a button's text underlines the letter after it: a file's "R&D.pdf" lost its &)
        self.setText(self._before + metrics.elidedText(self._name, Qt.TextElideMode.ElideMiddle, max(room, 40))
                     .replace("&", "&&") + "   ✕")


class ChatEdge(QWidget):
    """The panel's edge on the page's side: drag to resize it, double-click for its usual width."""

    def __init__(self, chat):
        super().__init__(chat)
        self.chat = chat
        self.setCursor(Qt.CursorShape.SplitHCursor)
        self.setToolTip("Drag to resize · double-click to reset")
        self._drag = None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = (event.globalPosition().x(), self.chat.width())

    def mouseMoveEvent(self, event):
        if self._drag is not None:
            start, width = self._drag
            moved = event.globalPosition().x() - start
            # (beside a page on its left, it grows leftwards; with the sidebar on the right it's the other way)
            self.chat.set_width(width + moved if self.chat.page_on_right() else width - moved, save=False)

    def mouseReleaseEvent(self, event):
        if self._drag is not None:
            self._drag = None
            self.chat.set_width(self.chat.width())

    def mouseDoubleClickEvent(self, event):
        self.chat.set_width(WIDTH)


class ChatWindow(QWidget):
    """The panel popped out: a small window of its own, on the Space's colors."""

    def __init__(self, chat):
        super().__init__(chat.browser, Qt.WindowType.Window)  # (it closes with its browser window)
        self.chat = chat
        self.setWindowTitle("Ask About This Page")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 14)
        settings = chat.browser.store.settings
        if not self.restoreGeometry(QByteArray.fromBase64(settings.get(GEOMETRY_SETTING, "").encode())):
            self.resize(380, 560)
        self.setMinimumSize(280, 320)
        shortcut = QShortcut(QKeySequence("Ctrl+Shift+A"), self)  # (⇧⌘A works from here too)
        shortcut.activated.connect(chat.toggle)

    def paintEvent(self, event):
        p = QPainter(self)
        self.chat.browser.theme.paint(p, self.rect(), self.width(), self.height())
        p.end()

    def remember(self):
        self.chat.browser.store.settings[GEOMETRY_SETTING] = bytes(self.saveGeometry().toBase64()).decode()
        self.chat.browser.store.schedule_save()

    def moveEvent(self, event):
        super().moveEvent(event)
        if self.isVisible():
            self.remember()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.isVisible():
            self.remember()

    def closeEvent(self, event):
        """Its red button: the panel's put away (popped out it stays, for next time)."""
        self.chat.stop_all()
        event.accept()


class PageChat(QFrame):
    def __init__(self, browser, parent):
        super().__init__(parent)
        self.browser = browser
        self.setObjectName("PageChat")
        self.setFixedWidth(self._saved_width())
        self.window_ = None  # (its own window, once it's been popped out)
        self.tab = None
        self.chats: dict[str, list[list[str]]] = {}  # tab id → [[question, answer], …]
        self.request = None
        self._asking_tab = self._asking_row = None
        self.queue: list[dict] = []  # [{"tab", "question", "shown"}]: asked meanwhile, each sent as its turn comes

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 4, 2, 0)  # (it's on the window's colors: the gap round the page is its margin)
        layout.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(4)
        self.title = QLabel("Ask About This Page")
        self.title.setObjectName("PageChatTitle")
        self.site = ElidedLabel(mode=Qt.TextElideMode.ElideLeft)
        self.site.setObjectName("PageChatSite")
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(self.title)
        words.addWidget(self.site)
        top.addLayout(words, 1)
        self.new_btn = self._icon_button("ph.arrow-counter-clockwise", "New conversation", self.clear)
        self.pin_btn = self._icon_button("ph.push-pin-fill", "", self.toggle_on_top)
        self.pop_btn = self._icon_button("ph.arrow-square-out", "Pop out into a window of its own", self.toggle_popped)
        self.close_btn = self._icon_button("ph.x", "Close (⇧⌘A)", self.toggle)
        for button in (self.new_btn, self.pin_btn, self.pop_btn, self.close_btn):
            top.addWidget(button)
        layout.addLayout(top)

        self.view = QTextBrowser()
        self.view.setObjectName("Answer")
        self.view.setOpenLinks(False)
        self.view.setFrameShape(QFrame.Shape.NoFrame)
        self.view.document().setDocumentMargin(2)
        self.view.document().setIndentWidth(16)  # (lists sit in close: it's a narrow column)
        # Only web links open: an answer is the model's words, which a page can steer, so a data:, file: or app
        # link in one goes nowhere
        self.view.anchorClicked.connect(lambda url: url.scheme() in ("http", "https") and browser.open_url(url.toString()))
        layout.addWidget(self.view, 1)

        self.starters = QVBoxLayout()
        self.starters.setSpacing(6)
        self.starter_buttons = []
        for label, question in STARTERS:
            button = QPushButton(label)
            button.setObjectName("PageChatStarter")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, q=question, l=label: self.ask(q, shown=l))
            self.starters.addWidget(button)
            self.starter_buttons.append(button)
        layout.addLayout(self.starters)

        self.added: dict[str, list[dict]] = {}  # tab id → [{"kind": "tab", "tab"} or {"kind": "file", "name", "text"}]
        self.added_row = QVBoxLayout()  # (what's been added: a chip each, ✕ to take it out)
        self.added_row.setSpacing(4)
        layout.addLayout(self.added_row)
        self.queue_row = QVBoxLayout()  # (the questions waiting: ✕ takes one back)
        self.queue_row.setSpacing(4)
        layout.addLayout(self.queue_row)

        self.input = QLineEdit()
        self.input.setObjectName("PageChatInput")
        self.input.returnPressed.connect(lambda: self.ask(self.input.text()))
        layout.addWidget(self.input)

        tools = QHBoxLayout()
        tools.setSpacing(4)
        self.add_btn = QPushButton("+  Add tabs or files")
        self.add_btn.setObjectName("PageChatAdd")
        self.add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_btn.clicked.connect(self.show_add_menu)
        self.prompts_btn = self._icon_button("ph.lightning", "Saved prompts, and scheduling a question",
                                             self.show_prompts_menu)
        self.mic_btn = self._icon_button("ph.microphone", "Ask out loud (macOS Dictation)", self.dictate)
        self.stop_btn = self._icon_button("ph.stop-fill", "Stop this answer (the next question waiting is asked)",
                                          self.stop)
        self.stop_btn.hide()
        from . import macos
        self.mic_btn.setVisible(macos._cocoa())  # (macOS's own Dictation: on a Mac)
        tools.addWidget(self.add_btn)
        tools.addStretch(1)
        tools.addWidget(self.stop_btn)
        tools.addWidget(self.prompts_btn)
        tools.addWidget(self.mic_btn)
        layout.addLayout(tools)
        self.edge = ChatEdge(self)
        self.hide()
        self.restyle()

    def restyle(self):
        """The Space's colors changed (or it moved): the buttons' icons and its edge follow."""
        on_top = self.browser.store.settings.get(ON_TOP_SETTING, True)
        icons = ((self.new_btn, "ph.arrow-counter-clockwise"), (self.close_btn, "ph.x"),
                 (self.prompts_btn, "ph.lightning"), (self.stop_btn, "ph.stop-fill"), (self.mic_btn, "ph.microphone"),
                 (self.pop_btn, "ph.arrow-square-in" if self.popped else "ph.arrow-square-out"),
                 (self.pin_btn, "ph.push-pin-fill" if on_top else "ph.push-pin"))
        for button, icon in icons:
            button.setIcon(qta.icon(icon, color=self.browser.theme.text))
        self.pop_btn.setToolTip("Put back beside the page" if self.popped else "Pop out into a window of its own")
        self.pin_btn.setToolTip("Kept on top of other windows: click to let it go behind them" if on_top else
                                "Keep on top of other windows")
        self.pin_btn.setVisible(self.popped)
        self.edge.setVisible(not self.popped)
        # (beside the page, room on its page side for the edge you drag; in its window, the window's margins)
        side = 0 if self.popped else EDGE + 1
        left, right = (2, side) if self.page_on_right() else (side, 2)
        self.layout().setContentsMargins(0 if self.popped else left, 4, 0 if self.popped else right, 0)
        if self.window_ is not None:
            self.window_.update()

    # --- Where it is: beside the page (resizable), or in a window of its own --------------------------------

    @property
    def popped(self) -> bool:
        return self.window_ is not None and self.parentWidget() is self.window_

    def page_on_right(self) -> bool:
        """Beside the page, which side of it the page is on (the panel's on the far side from the sidebar)."""
        return self.browser.sidebar_on_right

    def _saved_width(self) -> int:
        return min(max(int(self.browser.store.settings.get(WIDTH_SETTING, WIDTH)), MIN_WIDTH), MAX_WIDTH)

    def set_width(self, width, save=True):
        width = round(min(max(width, MIN_WIDTH), MAX_WIDTH))
        if not self.popped:
            self.setFixedWidth(width)
        if save:
            self.browser.store.settings[WIDTH_SETTING] = width
            self.browser.store.schedule_save()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        x = self.width() - EDGE if self.page_on_right() else 0
        self.edge.setGeometry(x, 0, EDGE, self.height())
        self.edge.raise_()

    def is_open(self) -> bool:
        return self.window_.isVisible() if self.popped else self.isVisible()

    def toggle(self):
        """⇧⌘A: open it where it was last (beside the page or in its window), or put it away."""
        if self.is_open():
            self.stop_all()
            if self.popped:
                self.window_.hide()
            else:  # (the page area crossfading as it takes the room back, as for the web panel and Split View)
                motion.crossfade(self.browser.centralWidget(), self.browser.content_wrap, self.hide)
            view = self.browser._current_view()
            if view is not None:
                self.browser.activateWindow()
                view.setFocus()
            return
        self.follow(self.browser.current_tab)
        if self.browser.store.settings.get(POPPED_SETTING, False):
            self.pop_out()
        else:
            self.dock()
        self.input.setFocus()

    def toggle_popped(self):
        if self.popped:
            self.window_.hide()
            self.dock()
        else:
            self.hide()
            self.pop_out()
        self.input.setFocus()

    def dock(self):
        """Beside the page, on the far side from the sidebar."""
        layout = self.browser.content_layout

        def change():  # (the page area crossfading as it makes room, as for the web panel and Split View)
            if self.popped:
                self.window_.layout().removeWidget(self)
            layout.removeWidget(self)
            self.setParent(layout.parentWidget())
            layout.insertWidget(0 if self.browser.sidebar_on_right else 1, self)
            self.setMinimumWidth(0)
            self.setMaximumWidth(16777215)
            self.setFixedWidth(self._saved_width())
            self.browser.store.settings[POPPED_SETTING] = False
            self.restyle()
            self.show()
        if self.isVisible() and not self.popped:
            change()  # (already beside the page)
        else:
            motion.crossfade(self.browser.centralWidget(), self.browser.content_wrap, change)

    def pop_out(self):
        if self.window_ is None:
            self.window_ = ChatWindow(self)
        self.browser.content_layout.removeWidget(self)
        self.window_.layout().addWidget(self)
        self.setMinimumWidth(0)
        self.setMaximumWidth(16777215)
        self.browser.store.settings[POPPED_SETTING] = True
        self._apply_on_top()
        self.restyle()
        self.show()
        self.window_.show()
        self.window_.raise_()
        self.window_.activateWindow()

    def toggle_on_top(self):
        settings = self.browser.store.settings
        settings[ON_TOP_SETTING] = not settings.get(ON_TOP_SETTING, True)
        self.browser.store.schedule_save()
        self._apply_on_top()
        self.restyle()

    def _apply_on_top(self):
        if self.window_ is None:
            return
        on_top = self.browser.store.settings.get(ON_TOP_SETTING, True)
        if bool(self.window_.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) != on_top:
            shown = self.window_.isVisible()
            self.window_.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on_top)
            if shown:
                self.window_.show()  # (a window shows again after its flags change)

    def _icon_button(self, icon, tip, slot):
        button = TipButton()
        button.setObjectName("PageChatButton")
        button.setIcon(qta.icon(icon, color=self.browser.theme.text))
        button.setToolTip(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(slot)
        return button

    # --- Following the tab you're on ---------------------------------------------------------------------

    def follow(self, tab):
        """The tab on screen changed: show its conversation (or say there's nothing to ask about)."""
        if self.tab is not None and not sip.isdeleted(self.tab):
            try:
                self.tab.changed.disconnect(self._tab_changed)
            except TypeError:
                pass
        self.tab = tab
        if tab is not None:
            tab.changed.connect(self._tab_changed)  # (its page moves on: the site's name follows)
        self.refresh()

    def _tab_changed(self):
        if self.isVisible():
            self.refresh()

    def _askable(self, tab=None) -> bool:
        tab = tab or self.tab
        return (tab is not None and tab.view is not None and hasattr(tab.view, "page")
                and tab.url.startswith(("http://", "https://", "file:")))

    def refresh(self):
        tab = self.tab
        turns = self.chats.get(tab.id, []) if tab is not None else []
        askable = self._askable()
        ai = self.browser.assistant()
        self.site.set_full_text(display_host(tab.url) if askable else "")
        if not askable or ai is None:
            self._showing = None
        if not askable:
            self.view.setMarkdown("*Open a web page to ask about it.*")
        elif ai is None:
            self.view.setMarkdown("*Turn on Claude features (View → Claude Features) to ask about pages.*")
        else:
            self._show_turns(tab, turns, f"*Ask {self.browser.assistant_name(ai)} anything about this page, then "
                                         "follow up.*")
        self._fill_saved_starters()
        for button in self.starter_buttons + self.saved_starters:
            button.setVisible(askable and ai is not None and not turns)
        ready = askable and ai is not None
        self.input.setEnabled(ready)
        for button in (self.add_btn, self.prompts_btn, self.mic_btn):
            button.setEnabled(ready)
        self.new_btn.setVisible(bool(turns) or bool(self._added()))
        self.stop_btn.setVisible(tab is not None and self._asking_tab is tab)
        self.input.setPlaceholderText("Ask a follow-up: it's next" if self._asking_tab is not None else
                                      "Ask about this page… (/ for a saved prompt)")
        self._fill_added()
        self._fill_queue()

    def _show_turns(self, tab, turns, nothing_yet):
        """The conversation, at its newest: unless you've scrolled up in it, which an answer still coming (or the
        page's title changing) leaves alone."""
        text, bar = transcript(turns), self.view.verticalScrollBar()
        showing, before = (tab.id, len(turns), text), getattr(self, "_showing", None)
        if text and showing == before:
            return
        reading = before is not None and before[:2] == showing[:2] and bar.value() < bar.maximum() - 24
        at = bar.value()
        draw_answer(self.view, text or nothing_yet)
        bar.setValue(min(at, bar.maximum()) if reading else bar.maximum())
        self._showing = showing

    # --- Other tabs and files, asked about along with the page ---------------------------------------------

    def _added(self, tab=None) -> list[dict]:
        tab = tab or self.tab
        if tab is None:
            return []
        items = self.added.get(tab.id, [])
        # (a tab added that's since closed: gone from it)
        items[:] = [i for i in items if i["kind"] == "file" or self.browser.store.locate(i["tab"]) is not None]
        return items

    def _fill_added(self):
        # (only when they've changed: made again with each piece of an answer, a ✕ was gone before it was let go of)
        shown = [(id(e["tab"]), e["tab"].label) if e["kind"] == "tab" else (id(e), e["name"]) for e in self._added()]
        if shown == getattr(self, "_added_shown", []):
            return
        self._added_shown = shown
        while self.added_row.count():
            item = self.added_row.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        for entry in self._added():
            name = entry["tab"].label if entry["kind"] == "tab" else entry["name"]
            chip = Chip("▭  " if entry["kind"] == "tab" else "📄  ", name)
            cut = "\nIt's long: only the start of it is read" if len(entry.get("text", "")) >= FILE_TEXT_LIMIT else ""
            set_plain_tip(chip, f"{name}{cut}\nAsked about along with the page · click to take it out")
            chip.clicked.connect(lambda _=False, e=entry: self.remove_added(e))
            self.added_row.addWidget(chip)

    def _fill_queue(self):
        waiting = [q for q in self.queue if q["tab"] is self.tab]
        shown = [id(q) for q in waiting]
        if shown == getattr(self, "_queue_shown", []):
            return
        self._queue_shown = shown
        while self.queue_row.count():
            widget = self.queue_row.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        for entry in waiting:
            chip = Chip("Next:  ", entry["shown"])
            set_plain_tip(chip, f"{entry['shown']}\nWaiting for the answer before it · click to take it back")
            chip.clicked.connect(lambda _=False, e=entry: self.unqueue(e))
            self.queue_row.addWidget(chip)

    def unqueue(self, entry):
        self.queue = [q for q in self.queue if q is not entry]
        self.refresh()

    def remove_added(self, entry):
        items = self._added()
        if entry in items:
            items.remove(entry)
        self.refresh()

    def addable_tabs(self) -> list:
        """Tabs that can be added: this Space's and your Favorites, open on a web page, not the one you're on."""
        store = self.browser.store
        from .models import walk_tabs
        space = store.active_space
        tabs = [*store.favorites, *walk_tabs(space.pinned), *space.today] if space is not None else []
        have = {id(i["tab"]) for i in self._added() if i["kind"] == "tab"}
        return [t for t in tabs if t is not self.tab and id(t) not in have
                and t.url.startswith(("http://", "https://", "file:"))]

    def add_tab(self, tab):
        items = self.added.setdefault(self.tab.id, [])
        if len(items) >= MAX_ADDED:
            self.browser.toast(f"{MAX_ADDED} tabs and files at most")
            return
        items.append({"kind": "tab", "tab": tab})
        self._keep_awake(tab)
        self.refresh()

    def _keep_awake(self, tab):
        """An added tab's page is there to be read: woken if it's asleep, and counted as used, so it isn't put straight
        back (a page asleep never answers)."""
        tab.last_active = time.time()
        self.browser._ensure_view(tab)
        self.browser.letting_go.back(tab.view)
        if hasattr(tab.view, "page") and \
                not webengine.is_awake(tab.view.page()):
            webengine.wake(tab.view.page())
        tab.changed.emit()

    def _read_tab(self, tab, wanted, done):
        """An added tab's text, once its page is there: done(text), or done("") if it can't be read in time.
        `wanted`: whether it's still being waited for."""
        over = []

        def finish(text):
            if not over:
                over.append(1)
                done(text)

        def look(empty=0):
            if over or not wanted():
                return
            view = tab.view
            if view is None or sip.isdeleted(view) or not hasattr(view, "page"):
                finish("")
            elif view.page().isLoading():
                QTimer.singleShot(200, lambda: look(empty))
            else:
                # (nothing yet: it's only just started, or it draws itself with scripts)
                self.browser.pdf_tabs.words(view, lambda text: finish(text) if text.strip() or empty >= READ_TRIES else
                                        QTimer.singleShot(400, lambda: look(empty + 1)))
        self._keep_awake(tab)
        QTimer.singleShot(READ_MS, lambda: finish(""))
        look()

    def add_files(self, paths):
        items = self.added.setdefault(self.tab.id, [])
        from pathlib import Path
        for path in paths:
            if len(items) >= MAX_ADDED:
                self.browser.toast(f"{MAX_ADDED} tabs and files at most")
                break
            try:
                text = read_file(path)
            except (OSError, ValueError) as error:
                self.browser.toast(f"Couldn't add {Path(path).name}: {error}")
                continue
            items.append({"kind": "file", "name": Path(path).name, "text": text})
        self.refresh()

    def show_add_menu(self):
        from PyQt6.QtCore import QPoint
        menu = self.browser._menu(self)
        tabs = self.addable_tabs()
        if tabs:
            menu.addSection("Tabs")
        for tab in tabs[:30]:
            action = menu.addAction(tab.label)
            action.triggered.connect(lambda _=False, t=tab: self.add_tab(t))
        if not tabs:
            empty = menu.addAction("No other tabs open in this Space")
            empty.setEnabled(False)
        menu.addSeparator()
        menu.addAction("Files…").triggered.connect(self.choose_files)
        menu.exec(self.add_btn.mapToGlobal(QPoint(0, self.add_btn.height())))

    def choose_files(self):
        from PyQt6.QtWidgets import QFileDialog
        paths, _ = QFileDialog.getOpenFileNames(self.window_ if self.popped else self.browser,
                                                "Add Files to the Conversation", "", TEXT_FILES)
        if paths:
            self.add_files(paths)

    # --- Asking out loud ----------------------------------------------------------------------------------

    def dictate(self):
        """macOS's Dictation, into the box: say your question, then press Return (or the 🎤 again to stop)."""
        from . import macos
        self.input.setFocus()
        if not macos.start_dictation():
            self.browser.toast("Turn on Dictation in System Settings → Keyboard to ask out loud")

    # --- Saved prompts ------------------------------------------------------------------------------------

    def _fill_saved_starters(self):
        saved = saved_prompts(self.browser.store)
        names = [(p["name"], p["text"]) for p in saved]
        if names == getattr(self, "_saved_names", None):
            return
        self._saved_names = names
        for button in getattr(self, "saved_starters", []):
            self.starters.removeWidget(button)
            button.deleteLater()
        self.saved_starters = []
        for prompt in saved[:4]:
            button = QPushButton("⚡ " + prompt["name"])
            button.setObjectName("PageChatStarter")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, p=prompt: self.ask(p["text"], shown=p["name"]))
            self.starters.insertWidget(len(self.saved_starters), button)  # (yours first)
            self.saved_starters.append(button)

    def _question_to_keep(self) -> str:
        """What "Save as a prompt" and "Schedule" keep: what's typed, or else the last question asked."""
        typed = self.input.text().strip()
        if typed:
            return expand_prompt(self.browser.store, typed)
        turns = self.chats.get(self.tab.id, []) if self.tab is not None else []
        return turns[-1][2] if turns and len(turns[-1]) > 2 else (turns[-1][0] if turns else "")

    def show_prompts_menu(self):
        from PyQt6.QtCore import QPoint
        store = self.browser.store
        menu = self.browser._menu(self)
        saved = saved_prompts(store)
        for prompt in saved:
            action = menu.addAction(f"{prompt['name']}   /{prompt['name'].lower().replace(' ', '')}")
            action.setToolTip(prompt["text"])
            action.triggered.connect(lambda _=False, p=prompt: self.ask(p["text"], shown=p["name"]))
        if not saved:
            hint = menu.addAction("No saved prompts yet: type a question, then save it here")
            hint.setEnabled(False)
        menu.addSeparator()
        question = self._question_to_keep()
        short = (question[:40] + "…") if len(question) > 40 else question
        save = menu.addAction(f"Save “{short}” as a Prompt…" if question else "Save as a Prompt…")
        save.setEnabled(bool(question))
        save.triggered.connect(lambda: self.save_prompt(question))
        if saved:
            remove = menu.addMenu("Remove a Prompt")
            for prompt in saved:
                remove.addAction(prompt["name"]).triggered.connect(lambda _=False, p=prompt: self.remove_prompt(p))
        watch = self.browser.feature("page_watch")
        if watch is not None:
            menu.addSeparator()
            schedule = menu.addAction(f"Ask “{short}” Every…" if question else "Schedule a Question…")
            schedule.setEnabled(self._askable() and self.tab.url.startswith(("http://", "https://")))
            schedule.triggered.connect(lambda: watch.schedule_question(self.tab, question))
        menu.exec(self.prompts_btn.mapToGlobal(QPoint(0, self.prompts_btn.height())))

    def save_prompt(self, text):
        from . import prompts
        words = text.split()
        suggested = " ".join(words[:3]).strip(" ?.,!:;").title() if words else ""

        def named(name):
            name = name.strip()
            if not name:
                return
            store = self.browser.store
            kept = [p for p in saved_prompts(store) if p["name"].lower() != name.lower()]
            kept.append({"name": name[:40], "text": text[:4000]})
            store.settings[PROMPTS_SETTING] = kept
            store.schedule_save()
            self.browser.toast(f"Saved “{name[:40]}” · ⚡ or /{name[:40].lower().replace(' ', '')} asks it")
            self.refresh()
        prompts.ask_text(self.window_ if self.popped else self.browser, "Save as a Prompt",
                         "A short name for it (type / and the name to ask it):", named, text=suggested,
                         placeholder="Summarize", action="Save")

    def remove_prompt(self, prompt):
        store = self.browser.store
        before = saved_prompts(store)
        store.settings[PROMPTS_SETTING] = [p for p in before if p["name"] != prompt["name"]]
        store.schedule_save()
        self.refresh()

        def undo():
            now = saved_prompts(store)
            if all(p["name"].lower() != prompt["name"].lower() for p in now):
                now.insert(min(before.index(prompt), len(now)), prompt)
                store.settings[PROMPTS_SETTING] = now
                store.schedule_save()
                if not sip.isdeleted(self):
                    self.refresh()
        self.browser.toast(f"“{prompt['name']}” removed", undo)

    def show_answer(self, tab, question, answer):
        """A scheduled question's answer (page_watch.py): in the tab's conversation, as if asked just now."""
        turns = self.chats.setdefault(tab.id, [])
        if [question, answer] not in turns:  # (its notice clicked twice)
            turns.append([question, answer])
        if not self.is_open():
            self.toggle()
        self.follow(tab)

    # --- Asking --------------------------------------------------------------------------------------------

    def ask(self, question, shown=None):
        typed = question.strip()
        question = expand_prompt(self.browser.store, typed)
        if question != typed and shown is None:
            shown = typed  # (the /name you typed, in the conversation; the prompt's words, to Claude)
        question = question.strip()
        if not question or not self._askable() or self.browser.assistant() is None:
            return
        if self._asking_tab is not None and len(self.queue) >= MAX_QUEUED:
            self.browser.toast(f"{MAX_QUEUED} questions can wait at once")  # (what you typed stays in the box)
            return
        self.queue.append({"tab": self.tab, "question": question, "shown": shown or question})
        self.input.clear()
        self._ask_next()

    def _ask_next(self):
        """The first question waiting, unless one's being answered: one at a time, so a follow-up knows the answer
        before it."""
        while self.queue and self._asking_tab is None:
            entry = self.queue.pop(0)
            ai = self.browser.assistant()
            if ai is not None and self._askable(entry["tab"]):
                self._send(ai, **entry)
            else:  # (its tab went on to something that isn't a page, or Claude's been turned off, while it waited)
                self.browser.toast(f"“{entry['shown'][:40]}” couldn't be asked")
        self.refresh()

    def _send(self, ai, tab, question, shown):
        turns = self.chats.setdefault(tab.id, [])
        earlier = [list(t) for t in turns]
        # (shown, answer, and what was asked. Kept hold of: a scheduled answer can be added under it meanwhile)
        row = self._asking_row = [shown, "", question]
        turns.append(row)
        self._asking_tab = tab
        # (each question its own: by tab alone, a second asked while the first's page text was on its way let both
        # through, answering into the same row, the one left running out of Cancel's reach)
        asked = self._asked = getattr(self, "_asked", 0) + 1

        added = [dict(i) for i in self._added(tab)]
        asking = lambda: not sip.isdeleted(self) and self._asked == asked
        read = []  # (each added tab's text, as it comes, then the files'; then asked)
        page_text = []

        def next_added():
            if not asking():
                return
            while len(read) < len(added):
                item = added[len(read)]
                if item["kind"] == "file":
                    read.append(("file", item["name"], item["text"]))
                    continue
                other = item["tab"]
                self._read_tab(other, asking, lambda text, t=other: (
                    read.append(("tab", t.label, t.url, text or "(This tab's page couldn't be read.)")), next_added()))
                return
            send()

        def got_text(text):
            if page_text or not asking():
                return  # (stopped, or its tab closed, meanwhile)
            page_text.append(text)
            next_added()

        def send():
            request = ai.ask(prompt_for(tab.label, tab.url, page_text[0], earlier, question, read))
            self.request = request
            request.partial.connect(lambda answer: self._answer(tab, row, answer, asked))
            request.finished.connect(lambda answer: self._answer(tab, row, answer, asked, done=True))
            request.failed.connect(lambda message: self._answer(tab, row, f"{FAILED} {message}", asked,
                                                                done=True))
        if tab is self.browser.current_tab:
            self.browser.pdf_tabs.words(tab.view, got_text)
            # (a page that never answers mustn't keep the ones waiting behind it)
            QTimer.singleShot(READ_MS, lambda: got_text("(This page couldn't be read.)"))
        else:  # (its turn came with another tab in front: it may have gone to sleep)
            self._read_tab(tab, asking, lambda text: got_text(text or "(This page couldn't be read.)"))

    def _answer(self, tab, row, answer, asked, done=False):
        if sip.isdeleted(self) or asked != self._asked:
            return  # (an earlier question's)
        row[1] = answer
        if done:
            self.browser.emit("answered")
            self.request = None
            self._asking_tab = self._asking_row = None
            QTimer.singleShot(0, lambda: None if sip.isdeleted(self) else self._ask_next())  # (once this one's over)
        if tab is self.tab:
            self.refresh()

    def stop(self):
        """This answer, no further; then what's waiting."""
        self.cancel()
        self._ask_next()

    def stop_all(self):
        """Put away: nothing's asked once you can't see it."""
        self.queue.clear()
        self.cancel()

    def cancel(self):
        self._asked = getattr(self, "_asked", 0) + 1  # (whatever's on its way for the question before: let go)
        if self.request is not None:
            self.request.cancel()
            self.request = None
        if self._asking_tab is not None:
            turns, row = self.chats.get(self._asking_tab.id, []), self._asking_row
            if not row[1]:
                turns[:] = [t for t in turns if t is not row]  # (asked and never answered: it goes)
            else:
                # (cut off part way: said so, not left as if that were all of it, and sent as such with the next
                # question)
                row[1] += "\n\n*(Stopped)*"
            self._asking_tab = self._asking_row = None

    def clear(self):
        """A new conversation about this tab."""
        self.queue = [q for q in self.queue if q["tab"] is not self.tab]
        if self._asking_tab is None or self._asking_tab is self.tab:
            self.cancel()  # (only this tab's question: another's, asked before you switched, went on answering)
        tab = self.tab
        if tab is not None:
            turns = self.chats.pop(tab.id, None)
            added = self.added.pop(tab.id, None)  # (and what was added to it)

            def undo():
                if sip.isdeleted(self) or self.browser.store.locate(tab) is None:
                    return  # (its tab's closed)
                self.chats[tab.id] = (turns or []) + self.chats.get(tab.id, [])  # (before anything asked since)
                now = self.added.get(tab.id, [])
                self.added[tab.id] = ([i for i in added or [] if i not in now] + now)[:MAX_ADDED]
                self.refresh()
            if turns:
                self.browser.toast("Started a new conversation", undo)
        self._ask_next()
        self.input.setFocus()

    def forget(self, tab):
        """A tab closed: its conversation goes with it (and its question, if one's being answered)."""
        self.queue = [q for q in self.queue if q["tab"] is not tab]
        if self._asking_tab is tab:
            self.cancel()
        self.chats.pop(tab.id, None)
        self.added.pop(tab.id, None)
        if self.queue:
            self._ask_next()


class PageChatFeature(Feature):
    """Ask About This Page (⇧⌘A): beside the page on the window's own colors, like a second sidebar (on the
    far side from the first), or popped out into a window of its own."""
    name = "page_chat"
    chat = None

    def ready(self):
        self.chat = PageChat(self.window, self.window.content_wrap)

    def toggle(self):
        self.chat.toggle()

    def open(self):
        if not self.chat.is_open():
            self.chat.toggle()

    def tab_shown(self, tab):
        if self.chat is not None:
            self.chat.follow(tab)

    def tab_closed(self, tab):
        if self.chat is not None:
            self.chat.forget(tab)

    def theme_changed(self):
        if self.chat is not None:
            self.chat.restyle()

    def commands(self):
        return [("Ask About This Page", "ph.chats-circle", self.toggle)]

    def menus(self, add, menus, bar):
        add(menus["View"], "Ask About This Page", "Ctrl+Shift+A", self.toggle)


FEATURE = PageChatFeature

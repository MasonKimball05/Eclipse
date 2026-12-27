# Arc's Notes: a page you write in, living in the sidebar like any other tab.
#
# A note is a Tab whose URL is "note:<id>"; instead of a web page it gets a rich-text
# editor. The text is saved as Markdown in the data folder (notes/<id>.md) as you type.
#
# Typed shorthand, as in Arc and Apple Notes: "* " or "- " starts a list, "[] " a checklist (click a box,
# or ⇧⌘L, to tick it), and "# ", "## " or "### " a heading. Return on an empty list item ends the list.

import os
import re

from PyQt6.QtCore import QEvent, QMimeData, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QAction, QColor, QFont, QFontInfo, QKeySequence, QPainter, QPalette, QShortcut, QTextBlockFormat, QTextCharFormat, QTextCursor,
                         QTextDocument, QTextDocumentFragment, QTextFormat, QTextListFormat)
from PyQt6.QtWidgets import QTextEdit, QToolTip

from . import storage
from .features import Feature
from .models import new_id
from .shortcuts import for_here
from .theme import plain_tip

NOTE_SCHEME = "note:"
CHECKLIST = ("[]", "[ ]", "-[]", "- [ ]")  # typed at the start of a line, then a space
Marker = QTextBlockFormat.MarkerType


_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")  # (what new_id() makes: never a path, so "note:../x" isn't a note)


def is_note(url: str) -> bool:
    return url.startswith(NOTE_SCHEME) and bool(_ID.fullmatch(url[len(NOTE_SCHEME):]))


def new_note_url() -> str:
    return NOTE_SCHEME + new_id()


def _path(url):
    if not is_note(url):  # (a page can make a tab of any address: only real note ids name a file)
        raise ValueError(f"not a note: {url[:80]}")
    folder = storage.data_dir() / "notes"
    folder.mkdir(exist_ok=True)
    return folder / (url[len(NOTE_SCHEME):] + ".md")


HINT = ("Start writing…\n\n⌘B bold  ·  ⌘I italic  ·  ⌘U underline\n"
        "Start a line with # and a space for a heading, * for a list, [] for a checklist")


# What Markdown has no way to say, or takes for something else, as a note's file has it: Qt's writer leaves these out
# (an empty line, spaces at the start of one, a ⇧Return) or as they are (a typed "~~x~~" or "_x_", which came back struck
# out and underlined, without their marks).
_BLANK = "\u00a0"  # (a space Markdown keeps: a line of only one is an empty line)
_LINE = "\u2028"  # (⇧Return)
_KEPT = {"~": "\ue0f0", "_": "\ue0f1", _LINE: "\ue0f2"}  # (stand-ins, while Qt writes the rest)
_NOT_ONE = "\ue0f3"  # (before a typed ">", "+" or "1)" that starts a line: no quotation, nor a list)
_STARTS_ONE = re.compile(r">|\+(?=\s)|\d+(?=\)\s)")
_READ = QTextDocument.MarkdownFeature.MarkdownDialectGitHub | QTextDocument.MarkdownFeature.MarkdownNoHTML


def _is_code(block, fmt=None) -> bool:
    kept = block.blockFormat()
    return (kept.hasProperty(QTextFormat.Property.BlockCodeFence) or kept.hasProperty(QTextFormat.Property.BlockCodeLanguage)
            or fmt is not None and fmt.fontFixedPitch())


def to_markdown(document) -> str:
    """A note's text as its file has it: load() gives back the same lines."""
    document = document.clone()
    edits = []
    block, last = document.firstBlock(), document.lastBlock()
    while last.isValid() and not last.text().strip():  # (empty lines after the last words aren't kept)
        last = last.previous()
    while block.isValid():
        text = block.text()
        if not _is_code(block) and last.isValid() and block.blockNumber() <= last.blockNumber():
            if block.textList() is None and not block.blockFormat().headingLevel():
                if not text.strip():
                    edits.append((block.position(), len(text), _BLANK))
                    text = ""
                elif lead := len(text) - len(text.lstrip(" \t")):
                    edits.append((block.position(), lead, text[:lead].replace("\t", "    ").replace(" ", _BLANK)))
                if (start := _STARTS_ONE.match(text)) and not block.blockFormat().hasProperty(QTextFormat.Property.BlockQuoteLevel):
                    at = block.position() + (start.end() if start.group().isdigit() else 0)
                    edits.append((at, 0, _NOT_ONE))
            pieces = block.begin()
            while text and not pieces.atEnd():
                piece = pieces.fragment()
                if not _is_code(block, piece.charFormat()):
                    edits += [(piece.position() + i, 1, _KEPT[ch]) for i, ch in enumerate(piece.text()) if ch in _KEPT]
                pieces += 1
        block = block.next()
    cursor = QTextCursor(document)
    for at, count, instead in sorted(edits, reverse=True):
        cursor.setPosition(at)
        if count:
            cursor.movePosition(QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor, count)
        cursor.insertText(instead, cursor.charFormat())
    text = document.toMarkdown()
    text = re.sub(rf"(?<=\w){_KEPT['_']}(?=\w)", "_", text)  # (inside a word it's only itself: snake_case)
    text = re.sub(rf"{_NOT_ONE}\\?", r"\\", text)  # (once, where Qt had put one there too)
    return (text.replace(_KEPT["~"], "\\~").replace(_KEPT["_"], "\\_").replace(_KEPT[_LINE], "\\\n"))


def load(document, text: str):
    """A note's file into `document`. Never as HTML: a typed "<b>" took everything after it along."""
    document.setMarkdown(text, _READ)
    cursor = QTextCursor(document)
    block = document.firstBlock()
    while block.isValid():
        said = block.text()
        lead = len(said) - len(said.lstrip(_BLANK))
        if lead and not _is_code(block):
            cursor.setPosition(block.position())
            cursor.movePosition(QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor, lead)
            cursor.insertText("" if lead == len(said) else " " * lead, cursor.charFormat())
        links, pieces = [], block.begin()
        while not pieces.atEnd():
            piece = pieces.fragment()
            if piece.charFormat().isAnchor():
                links.append((piece.position(), piece.length()))
            pieces += 1
        for at, count in links:  # (Qt's were #0000ff: hardly there on a dark note)
            cursor.setPosition(at)
            cursor.setPosition(at + count, QTextCursor.MoveMode.KeepAnchor)
            blue = QTextCharFormat()
            blue.setForeground(LINK_COLOR)
            cursor.mergeCharFormat(blue)
        block = block.next()
    document.clearUndoRedoStacks()  # (⌘Z right after opening one isn't for undoing this)


_AFTER = ".,;:!?)]}'’"  # (after an address that's written out, these are the sentence's)
LINK_COLOR = QColor("#3b82f6")  # (reads on a light note and a dark one)
_LINK = re.compile(r"(?:https?://|www\.)[^\s<>\"“”]+", re.IGNORECASE)


def pasted(html: str) -> QTextDocument:
    """What was copied off a page, as a note has it: its words, headings, lists, bold and links. Not its colors, fonts and
    sizes (black on white in a dark note), which the note's file couldn't keep anyway; nor its pictures."""
    copied, document = QTextDocument(), QTextDocument()
    copied.setHtml(re.sub(r"<img\b[^>]*>", "", html, flags=re.IGNORECASE))
    # (Markdown's bold is what the font can draw, not what the words say: in a page's font with no bold of its own, it
    # was lost. A fixed-width one stays: that's how code is known)
    plain, block = [], copied.firstBlock()
    while block.isValid():
        pieces = block.begin()
        while not pieces.atEnd():
            piece = pieces.fragment()
            if not QFontInfo(piece.charFormat().font()).fixedPitch():
                plain.append((piece.position(), piece.length(), piece.charFormat()))
            pieces += 1
        block = block.next()
    cursor = QTextCursor(copied)
    for at, length, look in plain:
        look.clearProperty(QTextFormat.Property.FontFamilies)
        cursor.setPosition(at)
        cursor.setPosition(at + length, QTextCursor.MoveMode.KeepAnchor)
        cursor.setCharFormat(look)
    load(document, to_markdown(copied))
    return document


class NoteEditor(QTextEdit):
    title_changed = pyqtSignal(str)
    save_failed = pyqtSignal(str)
    link_opened = pyqtSignal(str)

    def __init__(self, url):
        super().__init__()
        self.path = _path(url)
        self.setObjectName("NoteEditor")
        self.setFrameShape(QTextEdit.Shape.NoFrame)
        self.document().setDocumentMargin(48)
        self.viewport().setMouseTracking(True)  # (a hand over a checklist's boxes)
        self.setPlaceholderText("Untitled Note")
        self.setAccessibleDescription(for_here(HINT))
        if self.path.exists():
            self.load(self.path.read_text(encoding="utf-8", errors="replace"))
        self.document().setModified(False)  # setup (margins, loading the file) isn't an edit
        self._save_timer = QTimer(self, singleShot=True, interval=600, timeout=self.save)
        self.textChanged.connect(self._edited)

        for keys, toggle in (("Ctrl+B", self._bold), ("Ctrl+I", self._italic), ("Ctrl+U", self._underline),
                             ("Ctrl+Shift+L", self.toggle_checklist)):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(toggle)

    def load(self, text):
        load(self.document(), text)
        self.document().setDocumentMargin(48)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.document().isEmpty():
            return
        # How to write in one, under its placeholder: Qt draws only a placeholder's first line, so this never showed
        margin = round(self.document().documentMargin())
        painter = QPainter(self.viewport())
        painter.setPen(self.palette().color(QPalette.ColorRole.PlaceholderText))
        painter.setFont(self.font())
        top = margin + round(self.fontMetrics().height() * 2)
        painter.drawText(self.viewport().rect().adjusted(margin, top, -margin, 0),
                         Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, for_here(HINT))
        painter.end()

    @property
    def title(self) -> str:
        for line in self.toPlainText().splitlines():
            if line.strip():
                return line.strip().lstrip("#•*- ").strip()[:80]
        return "Untitled Note"

    def _edited(self):
        self._save_timer.start()
        self.title_changed.emit(self.title)

    def save(self):
        # Only an edited editor writes, so a second, stale editor on the same note can't
        # overwrite newer text when it closes
        self._save_timer.stop()
        if self.document().isModified():
            try:
                storage.write_text(self.path, to_markdown(self.document()))
            except OSError as error:  # (a full disk: kept as edited, to try again, and you're told)
                self.save_failed.emit(str(error))
                return
            self.document().setModified(False)

    def _merge(self, fmt):
        cursor = self.textCursor()
        cursor.mergeCharFormat(fmt)
        self.mergeCurrentCharFormat(fmt)

    def _bold(self):
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Weight.Normal if self.fontWeight() > QFont.Weight.Normal.value else QFont.Weight.Bold)
        self._merge(fmt)

    def _italic(self):
        fmt = QTextCharFormat()
        fmt.setFontItalic(not self.fontItalic())
        self._merge(fmt)

    def _underline(self):
        fmt = QTextCharFormat()
        fmt.setFontUnderline(not self.fontUnderline())
        self._merge(fmt)

    # --- Pasting, and links ----------------------------------------------------------------------------

    def insertFromMimeData(self, source: QMimeData):
        if source.hasHtml():
            document = pasted(source.html())
            if not document.isEmpty():
                self.textCursor().insertFragment(QTextDocumentFragment(document))
                self.ensureCursorVisible()
                return
        super().insertFromMimeData(source)

    def link_at(self, pos) -> str:
        """The address at `pos` (in the viewport): a link's, or one written out."""
        url, cursor = self.anchorAt(pos), self.cursorForPosition(pos)
        if not url or url.rstrip(_AFTER) != url and url.split("://")[-1] in cursor.block().text():
            # (Markdown makes a link of an address that's only written out, with the full stop after it)
            where = self.cursorRect(cursor)
            if not (where.top() <= pos.y() <= where.bottom() and abs(where.center().x() - pos.x()) <= where.height()):
                return ""  # (past the end of the line, or under it)
            at = cursor.positionInBlock()
            url = next((m.group().rstrip(_AFTER) for m in _LINK.finditer(cursor.block().text())
                        if m.start() <= at <= m.end()), "")
        url = "https://" + url if url[:4].lower() == "www." else url  # (Markdown makes a link of a written one, too)
        return url if url.lower().startswith(("http://", "https://")) else ""

    def viewportEvent(self, event):
        if event.type() == QEvent.Type.ToolTip:
            url = self.link_at(event.pos())
            if url:
                QToolTip.showText(event.globalPos(), plain_tip(for_here(f"{url[:200]}\n⌘-click to open")), self.viewport())
            else:
                QToolTip.hideText()
            return True
        return super().viewportEvent(event)

    def contextMenuEvent(self, event):
        menu = self.createStandardContextMenu(event.pos())
        url = self.link_at(event.pos())
        if url:
            first = menu.actions()[0] if menu.actions() else None
            opens = QAction("Open Link", menu)
            opens.triggered.connect(lambda: self.link_opened.emit(url))
            menu.insertAction(first, opens)
            menu.insertSeparator(first)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(event.globalPos())

    # --- Checklists and headings -----------------------------------------------------------------------

    def keyPressEvent(self, event):
        cursor = self.textCursor()
        block = cursor.block()
        if event.key() == Qt.Key.Key_Space and not cursor.hasSelection():
            typed = block.text()[:cursor.positionInBlock()]
            if typed in CHECKLIST:
                self._take(cursor, len(typed))
                self.make_checklist(cursor)
                return
            if typed in ("*", "-") and block.textList() is None:  # (Qt's own auto-bullet left a stray space)
                self._take(cursor, len(typed))
                cursor.createList(QTextListFormat.Style.ListDisc)
                return
            if typed in ("#", "##", "###") and block.textList() is None:
                self._take(cursor, len(typed))
                self.set_heading(cursor, len(typed))
                return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            heading = block.blockFormat().headingLevel()
            ticked = block.textList() is not None and block.blockFormat().marker() != Marker.NoMarker
            if ticked and not block.text().strip():  # an empty item: the checklist ends here
                block.textList().remove(block)
                fmt = cursor.blockFormat()  # (fresh: the old one still names the list)
                fmt.setMarker(Marker.NoMarker)
                fmt.setIndent(0)
                cursor.setBlockFormat(fmt)
                return
            super().keyPressEvent(event)
            if heading:  # the line after a heading is ordinary text again
                self.set_heading(self.textCursor(), 0)
            elif ticked:  # a new item starts unticked, whatever the last one was
                fmt = self.textCursor().blockFormat()
                fmt.setMarker(Marker.Unchecked)
                self.textCursor().setBlockFormat(fmt)
            return
        super().keyPressEvent(event)

    def _take(self, cursor, count):
        cursor.movePosition(QTextCursor.MoveOperation.PreviousCharacter, QTextCursor.MoveMode.KeepAnchor, count)
        cursor.removeSelectedText()

    def make_checklist(self, cursor=None):
        cursor = cursor or self.textCursor()
        if cursor.block().textList() is None:
            cursor.createList(QTextListFormat.Style.ListDisc)
        fmt = cursor.blockFormat()
        fmt.setMarker(Marker.Unchecked)
        cursor.setBlockFormat(fmt)

    def toggle_checklist(self):
        """⇧⌘L: the line becomes a checklist item; on one already, its box is ticked or unticked."""
        cursor = self.textCursor()
        # (a line Backspace took out of its list keeps its box's mark, unseen: ticked and unticked, nothing showed)
        if cursor.block().blockFormat().marker() == Marker.NoMarker or cursor.block().textList() is None:
            self.make_checklist(cursor)
        else:
            self.toggle_box(cursor.block())

    def toggle_box(self, block):
        fmt = block.blockFormat()
        fmt.setMarker(Marker.Unchecked if fmt.marker() == Marker.Checked else Marker.Checked)
        QTextCursor(block).setBlockFormat(fmt)

    def set_heading(self, cursor, level):
        """`level` 1–3 for a heading (as Markdown's # to ###), 0 for ordinary text."""
        fmt = cursor.blockFormat()
        fmt.setHeadingLevel(level)
        cursor.setBlockFormat(fmt)
        char = QTextCharFormat()
        char.setProperty(QTextFormat.Property.FontSizeAdjustment, 4 - level if level else 0)  # (as Qt's Markdown does)
        char.setFontWeight(QFont.Weight.Bold if level else QFont.Weight.Normal)
        line = QTextCursor(cursor.block())
        line.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        line.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        line.mergeCharFormat(char)
        self.mergeCurrentCharFormat(char)  # (what's typed next)

    def box_at(self, pos):
        """The checklist item whose box is at `pos` (in the viewport), if any."""
        cursor = self.cursorForPosition(pos)
        block = cursor.block()
        if block.textList() is None or block.blockFormat().marker() == Marker.NoMarker:
            return None
        start = self.cursorRect(QTextCursor(block))  # where its text starts: the box is just before
        if start.left() - 26 <= pos.x() < start.left() and start.top() - 2 <= pos.y() <= start.bottom() + 2:
            return block
        return None

    def mousePressEvent(self, event):
        block = self.box_at(event.position().toPoint()) if event.button() == Qt.MouseButton.LeftButton else None
        if block is not None:
            self.toggle_box(block)
            return
        if event.button() == Qt.MouseButton.LeftButton and event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            url = self.link_at(event.position().toPoint())
            if url:
                self.link_opened.emit(url)
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        if not event.buttons():  # (a hand over a box: it can be clicked)
            at = event.position().toPoint()
            over = self.box_at(at) is not None or \
                event.modifiers() == Qt.KeyboardModifier.ControlModifier and bool(self.link_at(at))
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.IBeamCursor)


class NotesFeature(Feature):
    """Notes: tabs you write in (note:<id>), made with ⇧⌘N or ⌘T."""
    name = "notes"

    def view_for(self, tab):
        if not is_note(tab.url):
            return None
        editor = NoteEditor(tab.url)
        editor.save_failed.connect(lambda error: self.window.toast(f"Couldn't save “{editor.title}”: {error}"))
        editor.link_opened.connect(lambda url: self.window.open_url(url))
        return editor

    def new_note(self, text=""):
        """`text`: what's in it to start with."""
        from .models import TODAY, Tab
        window = self.window
        tab = Tab(new_note_url(), "Untitled Note")
        if text:
            document = QTextDocument(text)  # (as it was typed: its own "#" and "*" aren't Markdown's)
            storage.write_text(_path(tab.url), to_markdown(document))
            tab.title = text.strip().split("\n")[0][:80]
        window.store.add_tab(tab, TODAY, window.store.active_space, 0)
        window.activate_tab(tab)

    def commands(self):
        return [("New Note", "ph.note-pencil", lambda: self.new_note())]

    def menus(self, add, menus, bar):
        add(menus["File"], "New Note", "Ctrl+Shift+N", lambda: self.new_note())


FEATURE = NotesFeature

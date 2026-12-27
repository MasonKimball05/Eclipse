# Writing the paper inside its Constellation: a page to write on, your sources and quotations beside it, and a list of what's
# cited that keeps itself.
#
# A citation in the text is one object, not letters: which source, and where in it. What it says is drawn from citations.py each
# time (draft_text.py), so a new style changes them all. The document is the feature's (`Draft`), not the page's, which is made
# again whenever the Constellation changes: your place in it, and Undo, stay.

import json
import re

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QMimeData, QObject, QPoint, QSizeF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QFont, QFontMetricsF, QKeySequence, QShortcut, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat,
                         QTextObjectInterface)
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QTextEdit, QToolTip, QVBoxLayout, QWidget

from . import citation_check, citations, draft_text, pdf_source, prompt_fit
from .source_details import line
from .theme import plain_tip

CITE = QTextFormat.ObjectTypes.UserObject.value + 7
SOURCE, WHERE, KIND = (QTextFormat.Property.UserProperty.value + n for n in (71, 72, 73))
OWN = "application/x-eclipse-draft"
MARK = "\ufffc"
BESIDE = 860  # (px: narrower than this, the sources are a menu rather than beside it)
KINDS = {"": "Text", "h1": "Title", "h2": "Heading", "quote": "Block Quotation"}
FONT = 16


class _Cite(QObject, QTextObjectInterface):
    """Draws a citation where it is in the line."""

    def __init__(self, draft):
        super().__init__(draft)
        self.draft = draft

    def _parts(self, fmt, at):
        out = []
        for text, how in self.draft.says_at(fmt.property(SOURCE), fmt.property(WHERE) or "", at):
            font = QFont(self.draft.doc.defaultFont())
            font.setItalic(how == "i")
            if how == "sup":
                font.setPixelSize(round(FONT * 0.7))
            out.append((text, font, FONT * 0.35 if how == "sup" else 0))
        return out

    def intrinsicSize(self, _doc, at, fmt):
        return QSizeF(max(2.0, sum(QFontMetricsF(font).horizontalAdvance(text) for text, font, _up in self._parts(fmt.toCharFormat(), at))),
                      QFontMetricsF(self.draft.doc.defaultFont()).ascent())

    def drawObject(self, painter, rect, _doc, at, fmt):
        x = rect.left()
        painter.setPen(self.draft.color)
        for text, font, up in self._parts(fmt.toCharFormat(), at):
            painter.setFont(font)
            painter.drawText(QPoint(round(x), round(rect.bottom() - up)), text)
            x += QFontMetricsF(font).horizontalAdvance(text)


class Draft(QObject):
    """One Constellation's, as it's written: kept as you type."""
    moved = pyqtSignal()  # (what's cited changed, or how much there is)

    def __init__(self, feature, its_id):
        super().__init__(feature.window)
        self.feature, self.store, self.id = feature, feature.store, its_id
        self.color = feature.window.theme.accent_text
        self.at, self.focused = 0, False  # (where you're writing)
        self.doc = QTextDocument(self)
        font = QFont("Times New Roman")
        font.setPixelSize(FONT)
        self.doc.setDefaultFont(font)
        self.doc.setDocumentMargin(28)
        self.object = _Cite(self)
        self.doc.documentLayout().registerHandler(CITE, self.object)
        self._order, self._cited, self._basis, self._busy = None, [], "", False
        kept = self.store.draft(self.one)
        self.raised = kept["raised"] if kept["paragraphs"] else self.one["style"] in citations.NUMBERED  # (how its citations are set in it)
        self.put(QTextCursor(self.doc), kept["paragraphs"], whole=True)
        self.doc.clearUndoRedoStacks()
        self.doc.setModified(False)
        self._later = QTimer(self, singleShot=True, interval=700, timeout=self.save)
        self.doc.contentsChanged.connect(self._edited)
        self.look()

    @property
    def one(self):
        return self.store.get(self.id)

    # --- What it says ------------------------------------------------------------------------------------------

    def says(self, source, where) -> list:
        one = self.one
        return draft_text.runs_of({"cite": source, "where": where}, self._cited, one["style"]) if one is not None else [(draft_text.GONE, "")]

    def says_at(self, source, where, at) -> list:
        """The same, beside whatever's next to it there."""
        def beside(way):
            letter = self.doc.characterAt(at + way) if at + way >= 0 else ""
            return letter == MARK or letter == " " and at + 2 * way >= 0 and self.doc.characterAt(at + 2 * way) == MARK
        one = self.one
        return draft_text.joined(self.says(source, where), beside(-1), beside(1), one["style"] if one else "mla")

    def arrange(self, raised):
        """Going from brackets to raised numbers, or back: a number's after the full stop and against the words, a bracket before it."""
        self._busy, self.raised = True, raised
        cursor = QTextCursor(self.doc)
        cursor.beginEditBlock()
        for at in range(self.doc.characterCount() - 1, -1, -1):
            if self.doc.characterAt(at) != MARK or self.doc.characterAt(at + 1) == MARK:
                continue
            first = at
            while first and (self.doc.characterAt(first - 1) == MARK or self.doc.characterAt(first - 1) == " " and first > 1 and self.doc.characterAt(first - 2) == MARK):
                first -= 1
            formats = []
            for i in range(first, at + 1):  # (one, or a few together)
                cursor.setPosition(i)
                cursor.setPosition(i + 1, QTextCursor.MoveMode.KeepAnchor)
                if cursor.charFormat().objectType() == CITE:
                    formats.append(cursor.charFormat())
            if not raised and first > 1 and self.doc.characterAt(first - 1) == "”" and self.doc.characterAt(first - 2) == ".":
                cursor.setPosition(first - 2)  # (“so it is.”¹ is “so it is” (Burke 3).)
                cursor.deleteChar()
                cursor.setPosition(first - 1)
                cursor.insertText(".", self.char_format())
            stop = self.doc.characterAt(at + 1) == "." if raised else first > 0 and self.doc.characterAt(first - 1) == "."
            start = first - (1 if (raised and first and self.doc.characterAt(first - 1) == " " or not raised and stop) else 0)
            cursor.setPosition(start)
            cursor.setPosition(at + 1 + (1 if raised and stop else 0), QTextCursor.MoveMode.KeepAnchor)
            cursor.removeSelectedText()
            if raised and stop:
                within = cursor.position() > 0 and self.doc.characterAt(cursor.position() - 1) == "”"
                cursor.setPosition(cursor.position() - (1 if within else 0))
                cursor.insertText(".", self.char_format())
                cursor.setPosition(cursor.position() + (1 if within else 0))
            for n, fmt in enumerate(formats):
                if not raised and (n or cursor.positionInBlock() and self.doc.characterAt(cursor.position() - 1).strip()):
                    cursor.insertText(" ", self.char_format())
                cursor.insertText(MARK, fmt)
            if not raised and stop:
                cursor.insertText(".", self.char_format())
        cursor.endEditBlock()
        self._busy = False
        self._later.start()

    def about(self, at) -> str:
        """The citation at `at`, as its entry in the list has it: what a number, or a name and a page, stand for."""
        cursor = QTextCursor(self.doc)
        cursor.setPosition(at + 1)
        source = self.store.source(self.one, cursor.charFormat().property(SOURCE)) if self.one is not None else None
        if source is None:
            return "Its source isn't in here any more"
        entry = citations.entry(source, self.one["style"], self._cited, self.one["assignment"]["access"])
        return citations.as_text(entry) + "\nClick to change its page number"

    def look(self):
        """Its citations as they should be now: the style, a source's details, or what's cited may have changed."""
        one = self.one
        if one is None or self._busy:
            return
        if self.raised != (raised := one["style"] in citations.NUMBERED):
            self.arrange(raised)
            self.doc.clearUndoRedoStacks()  # (undone, the full stops would be where the other style wants them)
        order = draft_text.cited(self.data())
        cited = draft_text.cited_sources(one["sources"], order, one["style"])
        basis = json.dumps([one["style"], cited], sort_keys=True, default=str)
        if basis != self._basis:
            self._basis, self._cited = basis, cited
            self._busy = True
            self.doc.markContentsDirty(0, self.doc.characterCount())
            self._busy = False
        self.moved.emit()

    def _edited(self):
        if self._busy:
            return
        self._later.start()
        self.look()

    def data(self, start=0, end=None) -> dict:
        """As draft_text has it: all of it, or from one place to another."""
        out, block = [], self.doc.findBlock(start)
        while block.isValid() and (end is None or block.position() < end or not out):
            runs, some = [], block.begin()
            while not some.atEnd():
                piece = some.fragment()
                some += 1
                fmt, text, at = piece.charFormat(), piece.text(), piece.position()
                text = text[max(0, start - at):] if end is None else text[max(0, start - at):max(0, end - at)]
                if fmt.objectType() == CITE:
                    runs += [{"cite": fmt.property(SOURCE), "where": fmt.property(WHERE) or ""} for _ in text]  # (two alike, side by side, are one piece)
                elif text := text.replace(MARK, "").replace("\u2028", " "):
                    runs.append({"text": text, **({"b": True} if fmt.property(KIND + 1) else {}), **({"i": True} if fmt.fontItalic() else {}),
                                 **({"u": True} if fmt.fontUnderline() else {})})
            out.append({"kind": block.blockFormat().property(KIND) or "", "runs": runs})
            block = block.next()
        return draft_text.clean({"paragraphs": out})

    def save(self):
        self._later.stop()
        if self.doc.isModified() and self.one is not None:
            try:
                self.store.write_draft(self.one, {**self.data(), "raised": self.raised})
            except OSError:
                self.feature.window.toast("Your draft couldn't be saved. Is the disk full?")
                self._later.start(10_000)
                return
            self.doc.setModified(False)

    # --- Writing in it -----------------------------------------------------------------------------------------

    @staticmethod
    def block_format(kind) -> QTextBlockFormat:
        fmt = QTextBlockFormat()
        fmt.setProperty(KIND, kind)
        fmt.setLineHeight(165, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        if kind == "h1":
            fmt.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        elif kind == "quote":
            fmt.setLeftMargin(36)
        elif kind == "":
            fmt.setTextIndent(36)
        if kind in ("h1", "h2"):
            fmt.setHeadingLevel(int(kind[1]))
        return fmt

    @staticmethod
    def char_format(run=None, kind="") -> QTextCharFormat:
        fmt, run = QTextCharFormat(), run or {}
        if run.get("b"):
            fmt.setProperty(KIND + 1, True)
        if run.get("b") or kind in ("h1", "h2"):
            fmt.setFontWeight(QFont.Weight.Bold)
        fmt.setFontItalic(run.get("i") is True)
        fmt.setFontUnderline(run.get("u") is True)
        return fmt

    def cite_format(self, source, where="") -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setObjectType(CITE)
        fmt.setProperty(SOURCE, source)
        fmt.setProperty(WHERE, where)
        return fmt

    def put(self, cursor, paragraphs, whole=False):
        """These, where the cursor is. The first goes on with the line it's in, unless that's empty."""
        for n, p in enumerate(paragraphs):
            fresh = n > 0 or cursor.block().length() <= 1
            if n:
                cursor.insertBlock()
            if fresh:
                cursor.setBlockFormat(self.block_format(p["kind"]))
            kind = cursor.block().blockFormat().property(KIND) or ""
            cursor.setBlockCharFormat(self.char_format(kind=kind))
            for run in p["runs"]:
                if "cite" in run:
                    cursor.insertText(MARK, self.cite_format(run["cite"], run["where"]))
                else:
                    cursor.insertText(run["text"], self.char_format(run, kind))
        if whole and not paragraphs:
            cursor.setBlockFormat(self.block_format(""))

    def cursor(self) -> QTextCursor:
        cursor = QTextCursor(self.doc)
        cursor.setPosition(min(self.at, self.doc.characterCount() - 1))
        return cursor

    def cite(self, source, where=""):
        """Cited where you're writing. Just after a full stop, it goes before it (as MLA, APA and CSE have it), or straight after, for a number."""
        one, cursor = self.one, self.cursor()
        raised = one["style"] in citations.NUMBERED
        before = lambda n=1: self.doc.characterAt(cursor.position() - n) if cursor.positionInBlock() >= n else ""  # noqa: E731
        cursor.beginEditBlock()
        back = 1 if before() == " " and before(2) in ".?!" and before(2) else 0
        if raised:
            if back:
                cursor.setPosition(cursor.position() - 1)
        else:
            if (stop := before(1 + back)) == "." and before(2 + back).strip() and before(2 + back) != ".":
                cursor.setPosition(cursor.position() - 1 - back)
                back += len(stop)
            else:
                back = 0
            if before().strip():
                cursor.insertText(" ", self.char_format())
        cursor.insertText(MARK, self.cite_format(source["id"], where))
        cursor.setPosition(cursor.position() + back)
        cursor.endEditBlock()
        self.at, self.focused = cursor.position(), True

    def quote(self, source, quote):
        """A quotation of yours, with its citation, as the style writes it."""
        one, cursor = self.one, self.cursor()
        where = quote["where"] or pdf_source.printed(source, quote["leaf"])
        paragraphs, block = citations.quotation(source, {**quote, "where": where}, one["style"], one["sources"], cited=[(MARK, "cite")])
        run = lambda text, how: {"cite": source["id"], "where": where} if how == "cite" else {"text": text}  # noqa: E731
        some = [{"kind": "quote" if block else "", "runs": [run(*r) for r in runs if r[0]]} for runs in paragraphs]
        cursor.beginEditBlock()
        if block and cursor.block().length() > 1:
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            cursor.insertBlock(self.block_format("quote"))
        elif not block and cursor.positionInBlock() and self.doc.characterAt(cursor.position() - 1).strip():
            cursor.insertText(" ", self.char_format())
        self.put(cursor, some)
        if block:
            cursor.insertBlock(self.block_format(""), self.char_format())
        cursor.endEditBlock()
        self.at, self.focused = cursor.position(), True


class Editor(QTextEdit):
    """The page you write on. As tall as what's in it: the page it's on scrolls."""

    def __init__(self, view, draft):
        super().__init__()
        self.view, self.draft = view, draft
        self.setObjectName("DraftEditor")
        self.setAccessibleName("Your draft")
        self.setPlaceholderText("Write here. Click a source to cite it, or a quotation to put it in." if view.one["sources"] else
                                "Write here. Once you've added a source, a click puts its citation in.")
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTabChangesFocus(True)
        self.setDocument(draft.doc)
        self.setTextCursor(draft.cursor())
        self.cursorPositionChanged.connect(self._moved)
        draft.doc.documentLayout().documentSizeChanged.connect(self._fit)
        for keys, how in (("Ctrl+B", "b"), ("Ctrl+I", "i"), ("Ctrl+U", "u")):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(lambda h=how: self.mark(h))
        self._fit()

    def _fit(self, *_size):
        if not sip.isdeleted(self):
            self.setFixedHeight(max(380, round(self.document().size().height()) + 8))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _moved(self):
        self.draft.at = self.textCursor().position()
        if self.hasFocus():
            at = self.cursorRect()
            scroll = self.view.page.scroll
            spot = self.viewport().mapTo(scroll.widget(), at.center()) if scroll.widget() is not None and scroll.widget().isAncestorOf(self) else None
            if spot is not None:
                scroll.ensureVisible(spot.x(), spot.y(), 0, 60)
        self.view.kind_changed()

    def wheelEvent(self, event):
        event.ignore()  # (the page's to scroll)

    def mark(self, how):
        cursor, fmt = self.textCursor(), QTextCharFormat()
        now = cursor.charFormat()
        if how == "b":
            on = not now.property(KIND + 1)
            fmt.setProperty(KIND + 1, on)
            fmt.setFontWeight(QFont.Weight.Bold if on or self.kind() in ("h1", "h2") else QFont.Weight.Normal)
        elif how == "i":
            fmt.setFontItalic(not now.fontItalic())
        else:
            fmt.setFontUnderline(not now.fontUnderline())
        cursor.mergeCharFormat(fmt)
        self.mergeCurrentCharFormat(fmt)

    def kind(self) -> str:
        return self.textCursor().blockFormat().property(KIND) or ""

    def set_kind(self, kind):
        cursor = self.textCursor()
        cursor.beginEditBlock()
        first, last = (self.document().findBlock(p) for p in (cursor.selectionStart(), cursor.selectionEnd()))
        while first.isValid() and first.blockNumber() <= last.blockNumber():
            line_ = QTextCursor(first)
            line_.setBlockFormat(self.draft.block_format(kind))
            line_.setBlockCharFormat(self.draft.char_format(kind=kind))
            some, spans = first.begin(), []
            while not some.atEnd():
                piece = some.fragment()
                some += 1
                spans.append((piece.position(), piece.length(), piece.charFormat()))
            for at, length, was in spans:
                if was.objectType() != CITE:
                    line_.setPosition(at)
                    line_.setPosition(at + length, QTextCursor.MoveMode.KeepAnchor)
                    weight = QTextCharFormat()
                    weight.setFontWeight(QFont.Weight.Bold if kind in ("h1", "h2") or was.property(KIND + 1) else QFont.Weight.Normal)
                    line_.mergeCharFormat(weight)
            first = first.next()
        cursor.endEditBlock()
        self.setCurrentCharFormat(self.draft.char_format(kind=kind))
        self.view.kind_changed()
        self.setFocus()

    def keyPressEvent(self, event):
        # (what's typed right after a citation isn't another citation)
        if self.textCursor().charFormat().objectType() == CITE:
            self.setCurrentCharFormat(self.draft.char_format(kind=self.kind()))
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            kind, ends = self.kind(), self.textCursor().atBlockEnd()
            cursor = self.textCursor()
            if kind == "quote" and not cursor.block().text():
                self.set_kind("")  # (an empty line ends it)
                return
            cursor.insertBlock()
            self.setTextCursor(cursor)
            if kind in ("h1", "h2") and ends:
                self.set_kind("")
            return
        super().keyPressEvent(event)

    # --- Citations, clicked ------------------------------------------------------------------------------------

    def cite_at(self, pos) -> int:
        """Where in the document the citation under `pos` is, or -1."""
        near = self.cursorForPosition(pos).position()
        for at in (near, near - 1):
            if at >= 0 and self.document().characterAt(at) == MARK:
                cursor = QTextCursor(self.document())
                cursor.setPosition(at)
                left = self.cursorRect(cursor)
                cursor.setPosition(at + 1)
                right = self.cursorRect(cursor)
                if left.top() - 4 <= pos.y() <= left.bottom() + 4 and pos.x() >= left.left() and (right.top() > left.top() + 4 or pos.x() <= right.left()):
                    return at
        return -1

    def viewportEvent(self, event):
        if event.type() == QEvent.Type.ToolTip:
            at = self.cite_at(event.pos())
            QToolTip.showText(event.globalPos(), plain_tip(said) if at >= 0 and (said := self.draft.about(at)) else "", self)
            return True
        return super().viewportEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton and not self.textCursor().hasSelection() and (at := self.cite_at(pos)) >= 0:
            self.view.cite_menu(at, self.viewport().mapToGlobal(QPoint(pos.x(), pos.y() + 14)))

    # --- Copied and pasted -------------------------------------------------------------------------------------

    def createMimeDataFromSelection(self):
        cursor, one, data = self.textCursor(), self.draft.one, QMimeData()
        some = self.draft.data(cursor.selectionStart(), cursor.selectionEnd())
        plain, markup = draft_text.page(some, self.draft._cited, one["style"], listed=False)
        data.setText(plain)
        data.setHtml(markup)
        data.setData(OWN, json.dumps({"of": one["id"], **some}).encode())
        return data

    def canInsertFromMimeData(self, source):
        return source.hasText() or source.hasHtml()

    def insertFromMimeData(self, source):
        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.removeSelectedText()
        self.draft.put(cursor, pasted(source, self.draft.one))
        cursor.endEditBlock()
        self.setTextCursor(cursor)


def pasted(source, one) -> list:
    """What's on the clipboard, as paragraphs: the letters, and bold, italics and underlining. No fonts, colors or pictures."""
    if source.hasFormat(OWN):
        try:
            given = json.loads(bytes(source.data(OWN)))
        except (ValueError, RecursionError):
            given = {}
        if isinstance(given, dict) and given.get("of") == one["id"]:
            return draft_text.clean(given)["paragraphs"]
    if not source.hasHtml():
        return [{"kind": "", "runs": [{"text": t}] if t else []} for t in source.text().replace("\r\n", "\n").split("\n")][:draft_text.MOST]
    doc = QTextDocument()
    doc.setHtml(source.html())
    out, block = [], doc.begin()
    while block.isValid():
        runs, some = [], block.begin()
        level = block.blockFormat().headingLevel()
        while not some.atEnd():
            piece = some.fragment()
            some += 1
            fmt, text = piece.charFormat(), " ".join(piece.text().replace(MARK, "").split("\u2028"))
            if text:
                runs.append({"text": text, "b": fmt.fontWeight() >= QFont.Weight.Bold.value and not level, "i": fmt.fontItalic(), "u": fmt.fontUnderline() and not fmt.isAnchor()})
        if block.textList() is not None and runs:
            runs.insert(0, {"text": f"{block.textList().itemText(block)} "})
        if runs:
            out.append({"kind": "h1" if level == 1 else "h2" if level else "", "runs": runs})
        block = block.next()
    return draft_text.clean({"paragraphs": out})["paragraphs"]


class DraftView(QWidget):
    """The draft, with what to put in it beside it."""

    def __init__(self, page, one, draft):
        super().__init__()
        from .constellation_page import _button, _label, _row
        self.page, self.one, self.draft = page, one, draft
        self._button, self._label, self._row = _button, _label, _row
        draft.color = page.browser.theme.accent_text
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        self.copy_all = _button("Copy Paper", self.copy, "Primary", "Copy the paper and its list")
        self.copy_all.setToolTip(f"All of it with its {citations.LIST_NAME[one['style']]}, to paste in Word or Google Docs")
        self.cite = _button(f"{citations.STYLES[one['style']]} ▾", lambda: page.pop(self.cite, page.fill_styles), says="Choose the citation style")
        self.what = _button("Text ▾", lambda: page.pop(self.what, self.fill_kinds), says="What this line is: text, a title or a heading")
        self.menu = _button("Cite ▾", lambda: page.pop(self.menu, self.fill_sources), says="Cite a source here")
        self.count = _label("", "Hint", wrap=False)
        for button in (self.copy_all, self.cite, self.what, self.menu):
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # (clicked, you're still writing where you were)
        self.bar = _row(self.copy_all, self.cite, self.what, self.menu, self.count)  # (the page puts it, in line with its own buttons)
        across = QHBoxLayout()
        across.setSpacing(16)
        self.editor = Editor(self, draft)
        across.addWidget(self.editor, 1)
        self.beside = QWidget()
        self.beside.setFixedWidth(270)
        self.beside.hide()  # (till there's known to be room: it made a narrow page slide sideways)
        self._fill_beside(QVBoxLayout(self.beside))
        across.addWidget(self.beside, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(across)
        self.listed = QFrame()
        self.listed.setObjectName("OptionsCard")
        down = QVBoxLayout(self.listed)
        down.setContentsMargins(18, 14, 18, 14)
        down.addWidget(_label(citations.LIST_NAME[one["style"]], "InfoTitle"))
        self.entries = QLabel()
        self.entries.setTextFormat(Qt.TextFormat.RichText)
        self.entries.setWordWrap(True)
        prompt_fit.selectable(self.entries)
        down.addWidget(self.entries)
        down.addWidget(_label("Only what your paper cites, kept up as you write. Copy Paper puts it at the end.", "Hint"))
        v.addWidget(self.listed)
        self.spare = _label("", "Hint")
        v.addWidget(self.spare)
        check = _button("Check a Paper You Wrote Somewhere Else…", self.check, "Link", "Check a paper's citations against your sources")
        check.setStyleSheet(f"color: {page.browser.theme.accent_text.name()};")
        v.addLayout(_row(check))
        self._shown = None
        self._soon = QTimer(self, singleShot=True, interval=120, timeout=self._moved)
        draft.moved.connect(self._soon.start)
        draft.look()
        self._moved()
        self.kind_changed()
        if draft.focused:
            draft.focused = False
            QTimer.singleShot(0, lambda: sip.isdeleted(self) or self.editor.setFocus())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wide = self.width() >= BESIDE
        self.beside.setVisible(wide)
        self.menu.setVisible(not wide and bool(self.one["sources"]))

    def _fill_beside(self, v):
        one, button, label = self.one, self._button, self._label
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        v.addWidget(label("Your sources", "InfoTitle"))
        if not one["sources"]:
            v.addWidget(label("None yet. What you add under Sources shows here, to cite with a click.", "Hint"))
        else:
            v.addWidget(label("Click one to cite it where you're writing.", "Hint"))
        self.chips = []
        for source in citations.in_order(one["sources"], one["style"]):
            named = line(citations.as_text(citations.named(source, one["style"], one["sources"])) or source["title"] or source["url"], 60)
            chip = button(line(named, 34), lambda s=source: self.put(s), "DraftSource", f"Cite {named}")
            chip.setToolTip(line(source["title"], 200))
            v.addWidget(chip)
            self.chips.append(chip)
            for quote in self.page.store.quotes(one, source):
                chip = button(f"“{line(quote['text'], 34)}”", lambda s=source, q=quote: self.put(s, q), "DraftQuote", f"Put in the quotation “{line(quote['text'], 80)}”")
                chip.setToolTip(line(quote["text"], 400))
                v.addWidget(chip)
                self.chips.append(chip)
        for chip in self.chips:
            chip.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        v.addStretch(1)

    def fill_sources(self, menu):
        for source in citations.in_order(self.one["sources"], self.one["style"]):
            called = line(source["title"] or source["url"], 50).replace("&", "&&")
            quotes = self.page.store.quotes(self.one, source)
            if not quotes:
                menu.addAction(called, lambda s=source: self.put(s))
                continue
            under = self.page.browser._submenu(menu, "ph.quotes", called)
            under.addAction("Cite It", lambda s=source: self.put(s))
            for quote in quotes:
                under.addAction(f"“{line(quote['text'], 50)}”".replace("&", "&&"), lambda s=source, q=quote: self.put(s, q))

    def put(self, source, quote=None):
        self.draft.at = self.editor.textCursor().position()
        self.draft.quote(source, quote) if quote else self.draft.cite(source)
        self.editor.setTextCursor(self.draft.cursor())
        self.draft.focused = False
        self.editor.setFocus()

    # --- What this line is -------------------------------------------------------------------------------------

    def kind_changed(self):
        self.what.setText(f"{KINDS[self.editor.kind()]} ▾")

    def fill_kinds(self, menu):
        for kind, called in KINDS.items():
            one = menu.addAction(called, lambda k=kind: self.editor.set_kind(k))
            one.setCheckable(True)
            one.setChecked(kind == self.editor.kind())
        menu.addSeparator()
        for called, how in (("Bold", "b"), ("Italic", "i"), ("Underline", "u")):
            menu.addAction(called, lambda h=how: (self.editor.mark(h), self.editor.setFocus()))

    # --- Its list, and how far along it is -----------------------------------------------------------------------

    def _moved(self):
        from .constellation_page import shown
        one, draft = self.one, self.draft
        if sip.isdeleted(self) or draft.one is not one:
            return
        data = draft.data()
        words, cited = draft_text.words(data), draft._cited
        self.count.setText(f"{words:,} word{'' if words == 1 else 's'}" if words else "")
        self.copy_all.setEnabled(bool(words or cited))
        said = "".join(shown(e) for e in citations.entries(cited, one["style"], one["assignment"]["access"]))
        if said != self._shown:
            self._shown = said
            self.entries.setText(said)
            self.listed.setVisible(bool(cited))
        left = [s for s in one["sources"] if not any(c["id"] == s["id"] for c in cited)]
        names = [line(s["title"] or s["url"], 50) for s in left[:3]]
        self.spare.setText(f"Not cited yet: {', '.join(f'“{n}”' for n in names)}{f' and {len(left) - 3} more' if len(left) > 3 else ''}")
        self.spare.setVisible(bool(left and cited))

    def cite_menu(self, at, pos):
        self.fill_cite_menu(menu := self.page.browser._menu(), at)
        menu.exec(pos)

    def fill_cite_menu(self, menu, at):
        cursor = QTextCursor(self.draft.doc)
        cursor.setPosition(at)
        cursor.setPosition(at + 1, QTextCursor.MoveMode.KeepAnchor)
        fmt, act = cursor.charFormat(), self.page.browser._act
        source, where = self.page.store.source(self.one, fmt.property(SOURCE)), fmt.property(WHERE) or ""

        def change(text):
            if self.draft.doc.characterAt(at) == MARK:
                cursor.insertText(MARK, self.draft.cite_format(fmt.property(SOURCE), " ".join(text.split())[:40]))
        if source is not None:
            from .prompts import ask_text
            act(menu, "ph.hash", "Change Its Page Number…" if where else "Add a Page Number…", lambda: ask_text(
                self.page.browser, "Page Number", "Where it is in the source: 12, 12-13, or “para. 4” where there are no pages.", change, text=where, action="Save"))
            act(menu, "ph.article", "Show Its Source", lambda: self.page.show_source(source["id"]))
            menu.addSeparator()
        act(menu, "ph.trash", "Remove Citation", cursor.removeSelectedText)

    def copy(self):
        from . import constellations
        one = self.one
        constellations.put_on_clipboard(*draft_text.page(self.draft.data(), one["sources"], one["style"], one["assignment"]["access"]))
        gone = sum(i not in {s["id"] for s in one["sources"]} for i in draft_text.cited(self.draft.data()))
        self.page.browser.toast("Paper copied" + (f" · {gone} citation{'' if gone == 1 else 's'} to a source you've removed" if gone else ""))

    def check(self):
        self.page.feature._show(CheckForm(self.page.feature, self.one))


# --- Going over a paper written somewhere else --------------------------------------------------------------------

def marked(doc) -> str:
    """A pasted paper's words, with its raised numbers told apart (citation_check.RAISED)."""
    out, block, up = [], doc.begin(), QTextCharFormat.VerticalAlignment.AlignSuperScript
    while block.isValid():
        some, said = block.begin(), ""
        while not some.atEnd():
            piece = some.fragment()
            some += 1
            raised = piece.charFormat().verticalAlignment() == up
            said += f"{citation_check.RAISED[0]}{piece.text()}{citation_check.RAISED[1]}" if raised else piece.text()
        out.append(said.replace("".join(reversed(citation_check.RAISED)), ""))
        block = block.next()
    small = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
    return re.sub("[⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda m: f"{citation_check.RAISED[0]}{m[0].translate(small)}{citation_check.RAISED[1]}", "\n".join(out))


def report(said, style) -> list[tuple[str, list[str]]]:
    """[(what to look at, which)] of what citation_check found."""
    if not said["count"]:
        return [("No raised numbers found. Copy the paper itself from Word or Google Docs, so they come with it raised." if style in citations.NUMBERED else
                 f"No {citations.STYLES[style]} citations found in it. Is that the style it's in?", [])]
    some = [("Couldn't find where these sources are cited:", [line(s["title"] or s["url"], 90) for s in said["uncited"]]),
            ("These numbers go past the end of your list:" if style in citations.NUMBERED else "These citations go with none of your sources:", said["unknown"]),
            ("These could be more than one of your sources:", said["unclear"])]
    some = [part for part in some if part[1]]
    count = f"{said['count']} citation{'' if said['count'] == 1 else 's'}"
    return some or [(f"Every source is cited, and all {count} go with one of them." if said["count"] > 1 else "Every source is cited.", [])]


def CheckForm(feature, one):
    from .constellation_page import _button, _Form, _label

    class Check(_Form):
        def __init__(self):
            super().__init__(feature, "Check a Paper")
            self.v.insertWidget(0, _label("Paste your paper, and Eclipse looks for sources you never cited, and citations with no source. It's done on this computer, and nothing's kept.", "Hint"))
            self.paper = QTextEdit()
            self.paper.setObjectName("DraftEditor")
            self.paper.setAccessibleName("Your paper")
            self.paper.setPlaceholderText("Paste it here")
            self.paper.setMinimumHeight(220)
            self.v.addWidget(self.paper)
            self.says = QVBoxLayout()
            self.v.addLayout(self.says)
            self.finish("Check")
            self.resize(560, 0)
            self.paper.setFocus()

        def save(self):
            while (item := self.says.takeAt(0)) is not None:
                item.widget().hide()
                item.widget().deleteLater()
            text = marked(self.paper.document())
            if not text.strip():
                self.say("Paste your paper first")
                return
            self.say("")
            found = citation_check.check(text, one["sources"], one["style"])
            self.found = report(found, one["style"]) if one["sources"] else [("There are no sources in here yet to check it against.", [])]
            for title, some in self.found:
                self.says.addWidget(_label(title, "InfoTitle"))
                if some:
                    self.says.addWidget(_label("\n".join(f"•  {s}" for s in some[:12]) + (f"\n•  and {len(some) - 12} more" if len(some) > 12 else "")))
            if any(some for _t, some in self.found):
                self.says.addWidget(_label("Worth a look, not always wrong: there are ways of citing Eclipse doesn't know.", "Hint"))
            self.fit()
    return Check()

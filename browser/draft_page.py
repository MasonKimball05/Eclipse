# Writing the paper inside its Constellation: a page to write on, your sources and quotations beside it, and a list of what's
# cited that keeps itself.
#
# A citation in the text is one object, not letters: which source, and where in it. What it says is drawn from citations.py each
# time (draft_text.py), so a new style changes them all. The document is the feature's (`Draft`), not the page's, which is made
# again whenever the Constellation changes: your place in it, and Undo, stay.

import datetime
import json
import re

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QMimeData, QObject, QPoint, QSizeF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QFont, QFontDatabase, QFontMetricsF, QKeySequence, QShortcut, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat,
                         QTextListFormat, QTextObjectInterface)
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QTextEdit, QToolTip, QVBoxLayout, QWidget

from . import citation_check, citations, days, draft_text, pdf_source, prompt_fit
from .shortcuts import for_here
from .source_details import line
from .theme import plain_tip

CITE = QTextFormat.ObjectTypes.UserObject.value + 7
SOURCE, WHERE, KIND, BOLD, OWN_LOOK, OWN_FONT, OWN_SIZE, PAPER = (QTextFormat.Property.UserProperty.value + n for n in (71, 72, 73, 74, 75, 76, 77, 78))
# (what's yours is in these, and the formats Qt draws by are worked out from them: so a new style or font for the paper leaves yours)
OWN = "application/x-eclipse-draft"
MARK = "\ufffc"
BESIDE = 700  # (px: narrower than this, the sources are a menu rather than beside it)
KINDS = {"": "Text", "h1": "Title", "h2": "Heading", "quote": "Block Quotation"}
FONT = 16
PX, INCH = 4 / 3, 96  # (a point, and an inch, on the page)
_SHAPES = {"number": (QTextListFormat.Style.ListDecimal, QTextListFormat.Style.ListLowerAlpha, QTextListFormat.Style.ListLowerRoman),
           "bullet": (QTextListFormat.Style.ListDisc, QTextListFormat.Style.ListCircle, QTextListFormat.Style.ListSquare)}
_UP = {"sup": QTextCharFormat.VerticalAlignment.AlignSuperScript, "sub": QTextCharFormat.VerticalAlignment.AlignSubScript}


def fragments(block) -> list[tuple[int, int, QTextCharFormat]]:
    out, some = [], block.begin()
    while not some.atEnd():
        piece = some.fragment()
        some += 1
        out.append((piece.position(), piece.length(), piece.charFormat()))
    return out


def list_of(block) -> dict:
    """{"list", "level"} of a line that's in one."""
    if (its := block.textList()) is None:
        return {}
    shape = its.format()
    return {"list": "number" if shape.style() in _SHAPES["number"] else "bullet", "level": max(0, shape.indent() - 1)}


def run_of(fmt) -> dict:
    """What's yours in how some words look, as a draft's runs have it."""
    out = {}
    if (bold := fmt.property(BOLD)) is not None:
        out["b"] = bool(bold)
    for key, on in (("i", fmt.fontItalic()), ("u", fmt.fontUnderline()), ("s", fmt.fontStrikeOut())):
        if on:
            out[key] = True
    if up := next((key for key, how in _UP.items() if fmt.verticalAlignment() == how), ""):
        out["raise"] = up
    for key, prop in (("font", OWN_FONT), ("size", OWN_SIZE)):
        if (value := fmt.property(prop)) is not None:
            out[key] = value
    return out


class _Cite(QObject, QTextObjectInterface):
    """Draws a citation where it is in the line."""

    def __init__(self, draft):
        super().__init__(draft)
        self.draft = draft

    def _parts(self, fmt, at):
        out = []
        for text, how in self.draft.says_at(fmt.property(SOURCE), fmt.property(WHERE) or "", at):
            font = QFont(fmt.font())
            size = font.pixelSize() if font.pixelSize() > 0 else FONT
            font.setItalic(how == "i")
            if how == "sup":
                font.setPixelSize(max(1, round(size * 0.7)))
            out.append((text, font, size * 0.35 if how == "sup" else 0))
        return out

    def intrinsicSize(self, _doc, at, fmt):
        return QSizeF(max(2.0, sum(QFontMetricsF(font).horizontalAdvance(text) for text, font, _up in self._parts(fmt.toCharFormat(), at))),
                      QFontMetricsF(fmt.toCharFormat().font()).ascent())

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
        self.doc.setIndentWidth(draft_text.STEP * INCH)
        self.doc.setDocumentMargin(28)
        self.object = _Cite(self)
        self.doc.documentLayout().registerHandler(CITE, self.object)
        self._order, self._cited, self._basis, self._busy = None, [], "", False
        kept = self.store.draft(self.one)
        self.head = kept.get("head", {})
        self._set_paper(kept.get("look", {}))
        self._styled = self.one["style"]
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

    # --- How it looks ------------------------------------------------------------------------------------------

    def paper(self) -> dict:
        """The whole paper's own, where it isn't as it comes. (In the document itself, so Undo takes it back too.)"""
        try:
            return json.loads(self.doc.rootFrame().frameFormat().property(PAPER) or "{}")
        except ValueError:
            return {}

    def _set_paper(self, look):
        frame = self.doc.rootFrame().frameFormat()
        frame.setProperty(PAPER, json.dumps({k: v for k, v in look.items() if v != draft_text.LOOK[k]}, sort_keys=True))
        self.doc.rootFrame().setFrameFormat(frame)

    def about_line(self, block) -> dict:
        """A line as draft_text has it, but for its words."""
        fmt = block.blockFormat()
        own = json.loads(fmt.property(OWN_LOOK) or "{}")
        return {"kind": fmt.property(KIND) or "", **list_of(block), **({"as": own} if own else {})}

    def lines(self, start=0, end=None):
        block, last = self.doc.findBlock(start), self.doc.lastBlock() if end is None else self.doc.findBlock(end)
        while block.isValid() and block.blockNumber() <= last.blockNumber():
            yield block
            block = block.next()

    def set_line(self, block, p):
        """One line laid out as `p` says, and its words as they come in one like that, with what's yours."""
        cursor = QTextCursor(block)
        cursor.setBlockFormat(self.block_format(p))
        if p.get("list"):
            self._join_list(block, p)
        elif block.textList() is not None:
            block.textList().remove(block)
            cursor.setBlockFormat(self.block_format(p))
        cursor.setBlockCharFormat(self.char_format({}, p["kind"]))
        for at, length, was in fragments(block):
            self._dress(cursor, at, length, was, p["kind"])

    def _dress(self, cursor, at, length, was, kind, **values):
        """Those letters as they should be, with some of what's yours changed (None: no longer yours)."""
        run = {k: v for k, v in {**run_of(was), **values}.items() if v is not None}
        cursor.setPosition(at)
        cursor.setPosition(at + length, QTextCursor.MoveMode.KeepAnchor)
        cursor.setCharFormat(self.cite_format(was.property(SOURCE), was.property(WHERE) or "", run) if was.objectType() == CITE else self.char_format(run, kind))

    def _join_list(self, block, p):
        """In the list just above it, or a new one."""
        if block.textList() is not None:
            block.textList().remove(block)
            QTextCursor(block).setBlockFormat(self.block_format(p))
        before = block.previous()
        while before.isValid() and (there := list_of(before)):
            if there["level"] == p["level"]:
                if there["list"] == p["list"]:
                    before.textList().add(block)
                    return
                break
            if there["level"] < p["level"]:
                break
            before = before.previous()
        shape = QTextListFormat()
        shape.setStyle(_SHAPES[p["list"]][p["level"] % 3])
        shape.setIndent(p["level"] + 1)
        QTextCursor(block).createList(shape)

    def set_paper(self, **values):
        """For all of it: whatever was different somewhere goes along."""
        cursor = QTextCursor(self.doc)
        cursor.beginEditBlock()
        self._set_paper({**self.paper(), **values})
        for block in list(self.lines()):
            p = self.about_line(block)
            own = {k: v for k, v in p.get("as", {}).items() if k not in values}
            for at, length, was in fragments(block):
                if any(run_of(was).get(k) is not None for k in values):
                    self._dress(cursor, at, length, was, p["kind"], **{k: None for k in values if k in ("font", "size")})
            self.set_line(block, {**p, "as": own})
        cursor.endEditBlock()

    def as_it_was(self, start, end):
        """Nothing of its own left there: every line and letter as it comes. (Bold and italics are what's said, and stay.)"""
        cursor = QTextCursor(self.doc)
        cursor.beginEditBlock()
        for block in list(self.lines(start, end)):
            p = self.about_line(block)
            for at, length, was in fragments(block):
                first, last = max(at, start), min(at + length, end)
                if first < last or start == end:
                    self._dress(cursor, first if start != end else at, last - first if start != end else length, was, p["kind"], font=None, size=None)
            self.set_line(block, {**p, "as": {}})
        cursor.endEditBlock()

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
        if self._styled != one["style"]:
            self._styled = one["style"]
            if titles := [b for b in self.lines() if b.blockFormat().property(KIND) in ("h1", "h2")]:
                self._busy = True  # (where a title goes is the style's too)
                for block in titles:
                    self.set_line(block, self.about_line(block))
                self._busy = False
                self.doc.clearUndoRedoStacks()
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
            runs = []
            for at, length, fmt in fragments(block):
                text = block.text()[at - block.position():at - block.position() + length]
                text = text[max(0, start - at):] if end is None else text[max(0, start - at):max(0, end - at)]
                if fmt.objectType() == CITE:
                    runs += [{**run_of(fmt), "cite": fmt.property(SOURCE), "where": fmt.property(WHERE) or ""} for _ in text]  # (two alike, side by side, are one piece)
                elif text := text.replace(MARK, "").replace("\u2028", " "):
                    runs.append({**run_of(fmt), "text": text})
            out.append({**self.about_line(block), "runs": runs})
            block = block.next()
        return draft_text.clean({"paragraphs": out, "look": self.paper(), "head": self.head if not start and end is None else {}})

    def set_head(self, head):
        """Who wrote it, for whom and when ({}: nothing at its top)."""
        self.head = draft_text.head_of(head)
        self.doc.setModified(True)
        self.save()
        self.moved.emit()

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

    def block_format(self, p) -> QTextBlockFormat:
        """`p`: a kind, or a line as draft_text has it."""
        p = {"kind": p} if isinstance(p, str) else p
        how = draft_text.set_as(p, {**draft_text.LOOK, **self.paper()}, self.one["style"] if self.one else "mla")
        fmt = QTextBlockFormat()
        fmt.setProperty(KIND, p["kind"])
        if p.get("as"):
            fmt.setProperty(OWN_LOOK, json.dumps(p["as"], sort_keys=True))
        fmt.setLineHeight(how["spacing"] * 100, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        fmt.setBottomMargin(how["after"] * PX)
        fmt.setAlignment({"left": Qt.AlignmentFlag.AlignLeft, "center": Qt.AlignmentFlag.AlignHCenter, "right": Qt.AlignmentFlag.AlignRight,
                          "justify": Qt.AlignmentFlag.AlignJustify}[how["align"]])
        if not p.get("list"):  # (a list's own shape says how far in)
            fmt.setLeftMargin(how["left"] * INCH)
            fmt.setTextIndent(how["first"] * INCH)
        if p["kind"] in ("h1", "h2"):
            fmt.setHeadingLevel(int(p["kind"][1]))
        return fmt

    def char_format(self, run=None, kind="") -> QTextCharFormat:
        fmt, run, paper = QTextCharFormat(), run or {}, {**draft_text.LOOK, **self.paper()}
        fmt.setFontFamilies([run.get("font", paper["font"])])
        fmt.setProperty(QTextFormat.Property.FontPixelSize, round(run.get("size", paper["size"]) * PX))
        bold = run.get("b")
        if bold is not None:
            fmt.setProperty(BOLD, bold)
        fmt.setFontWeight(QFont.Weight.Bold if (draft_text.bold(kind, self.one["style"] if self.one else "mla") if bold is None else bold) else QFont.Weight.Normal)
        fmt.setFontItalic(run.get("i") is True)
        fmt.setFontUnderline(run.get("u") is True)
        fmt.setFontStrikeOut(run.get("s") is True)
        if run.get("raise") in _UP:
            fmt.setVerticalAlignment(_UP[run["raise"]])
        for key, prop in (("font", OWN_FONT), ("size", OWN_SIZE)):
            if key in run:
                fmt.setProperty(prop, run[key])
        return fmt

    def cite_format(self, source, where="", run=None) -> QTextCharFormat:
        fmt = self.char_format({k: v for k, v in (run or {}).items() if k in ("font", "size")})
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
                self.set_line(cursor.block(), p)
            kind = cursor.block().blockFormat().property(KIND) or ""
            cursor.setBlockCharFormat(self.char_format(kind=kind))
            for run in p["runs"]:
                if "cite" in run:
                    cursor.insertText(MARK, self.cite_format(run["cite"], run["where"], run))
                else:
                    cursor.insertText(run["text"], self.char_format(run, kind))
        if whole and not paragraphs:
            cursor.setBlockFormat(self.block_format(""))

    def cursor(self) -> QTextCursor:
        cursor = QTextCursor(self.doc)
        cursor.setPosition(min(self.at, self.doc.characterCount() - 1))
        return cursor

    @staticmethod
    def own_at(cursor) -> dict:
        """The font and size the words there have of their own."""
        return {k: v for k, v in run_of(cursor.charFormat()).items() if k in ("font", "size")}

    def cite(self, source, where=""):
        """Cited where you're writing. Just after a full stop, it goes before it (as MLA, APA and CSE have it), or straight after, for a number."""
        one, cursor = self.one, self.cursor()
        own = self.own_at(cursor)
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
                cursor.insertText(" ", self.char_format(own))
        cursor.insertText(MARK, self.cite_format(source["id"], where, own))
        cursor.setPosition(cursor.position() + back)
        cursor.endEditBlock()
        self.at, self.focused = cursor.position(), True

    def quote(self, source, quote):
        """A quotation of yours, with its citation, as the style writes it."""
        one, cursor = self.one, self.cursor()
        own = self.own_at(cursor)
        where = quote["where"] or pdf_source.printed(source, quote["leaf"])
        paragraphs, block = citations.quotation(source, {**quote, "where": where}, one["style"], one["sources"], cited=[(MARK, "cite")])
        run = lambda text, how: {**own, "cite": source["id"], "where": where} if how == "cite" else {**own, "text": text}  # noqa: E731
        some = [{"kind": "quote" if block else "", "runs": [run(*r) for r in runs if r[0]]} for runs in paragraphs]
        cursor.beginEditBlock()
        if block and cursor.block().length() > 1:
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            cursor.insertBlock(self.block_format("quote"))
        elif not block and cursor.positionInBlock() and self.doc.characterAt(cursor.position() - 1).strip():
            cursor.insertText(" ", self.char_format(own))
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

    # --- How it looks ------------------------------------------------------------------------------------------

    def _spans(self):
        """What's selected: [(its line's kind, from, how long, its format)]."""
        cursor = self.textCursor()
        start, end = cursor.selectionStart(), cursor.selectionEnd()
        return [(block.blockFormat().property(KIND) or "", max(at, start), min(at + length, end) - max(at, start), was)
                for block in self.draft.lines(start, end) for at, length, was in fragments(block) if at < end and at + length > start]

    def letters(self, **values):
        """The words selected, or what's typed next, given these. (None: as they come.)"""
        cursor = self.textCursor()
        if not cursor.hasSelection():
            run = {k: v for k, v in {**run_of(self.currentCharFormat()), **values}.items() if v is not None}
            self.setCurrentCharFormat(self.draft.char_format(run, self.kind()))
        else:
            within = QTextCursor(self.document())
            within.beginEditBlock()
            for kind, at, length, was in self._spans():
                self.draft._dress(within, at, length, was, kind, **values)
            within.endEditBlock()
        self.view.kind_changed()

    def now(self) -> dict:
        """How the words selected look, or those where you're writing: {"b", "i", "u", "s", "raise", "font", "size"}."""
        paper = {**draft_text.LOOK, **self.draft.paper()}
        spans = [(kind, was) for kind, _at, _length, was in self._spans()] if self.textCursor().hasSelection() else []
        some = []
        spans = [(kind, fmt) for kind, fmt in spans if fmt.objectType() != CITE] or spans  # (a citation's own italics aren't yours)
        for kind, fmt in spans or [(self.kind(), self.currentCharFormat())]:
            run = run_of(fmt)
            some.append({"b": run.get("b", draft_text.bold(kind, self.draft.one["style"])), "i": run.get("i", False), "u": run.get("u", False), "s": run.get("s", False),
                         "raise": run.get("raise", ""), "font": run.get("font", paper["font"]), "size": run.get("size", paper["size"])})
        return {key: some[0][key] if all(r[key] == some[0][key] for r in some) else None for key in some[0]}  # (None: some of each)

    def mark(self, how):
        """Bold, italic, underlined or struck out: on, or off if all of it is."""
        self.letters(**{how: not self.now()[how]} if how == "b" else {how: None if self.now()[how] else True})

    def some(self) -> bool:
        """Only some of it is selected. (All of it's the whole paper: what it cites, and what's put in later, go along.)"""
        cursor = self.textCursor()
        return cursor.hasSelection() and (cursor.selectionStart() > 0 or cursor.selectionEnd() < self.document().characterCount() - 1)

    def set_letters(self, key, value):
        """A font or a size: for the words selected, or the whole paper."""
        self.letters(**{key: value}) if self.some() else self.draft.set_paper(**{key: value})
        self.view.kind_changed()

    def line(self) -> dict:
        """How the line you're on is laid out."""
        return draft_text.set_as(self.draft.about_line(self.textCursor().block()), {**draft_text.LOOK, **self.draft.paper()}, self.draft.one["style"])

    def set_lines(self, change):
        """`change` each line selected: what draft_text has of it, to what it should."""
        cursor = self.textCursor()
        within = QTextCursor(self.document())
        within.beginEditBlock()
        for block in list(self.draft.lines(cursor.selectionStart(), cursor.selectionEnd())):
            self.draft.set_line(block, change(self.draft.about_line(block)))
        within.endEditBlock()
        self.view.kind_changed()

    def set_own(self, **values):
        """The lines selected, or the one you're on, given these."""
        self.set_lines(lambda p: {**p, "as": {**p.get("as", {}), **values}})

    def set_spaced(self, **values):
        """Spacing, or how far in a first line goes: for the lines selected, or the whole paper."""
        self.set_own(**values) if self.some() else self.draft.set_paper(**values)
        self.view.kind_changed()

    def move_in(self, way):
        """Half an inch further in, or back. In a list, a list in it."""
        paper = {**draft_text.LOOK, **self.draft.paper()}

        def moved(p):
            if p.get("list"):
                return {**p, "level": min(max(p["level"] + way, 0), draft_text.DEEPEST - 1)}
            left = draft_text.set_as(p, paper, self.draft.one["style"])["left"] + way * draft_text.STEP
            return {**p, "as": {**p.get("as", {}), "left": min(max(left, 0), draft_text.STEP * draft_text.DEEPEST)}}
        self.set_lines(moved)

    def set_list(self, which):
        """The lines selected in a list, or, if they are, out of it."""
        off = not which or self.draft.about_line(self.textCursor().block()).get("list") == which
        self.set_lines(lambda p: {"kind": ""} if off else {"kind": "", "list": which, "level": p.get("level", 0)})

    def kind(self) -> str:
        return self.textCursor().blockFormat().property(KIND) or ""

    def set_kind(self, kind):
        self.set_lines(lambda _p: {"kind": kind})
        self.setCurrentCharFormat(self.draft.char_format(kind=kind))
        self.view.kind_changed()
        self.setFocus()

    def keyPressEvent(self, event):
        # (what's typed right after a citation isn't another citation)
        if self.textCursor().charFormat().objectType() == CITE:
            self.setCurrentCharFormat(self.draft.char_format(self.draft.own_at(self.textCursor()), self.kind()))
        cursor = self.textCursor()
        if event.key() == Qt.Key.Key_Backspace and not cursor.hasSelection() and cursor.atBlockStart() and cursor.block().textList() is not None:
            self.set_lines(lambda _p: {"kind": ""})  # (out of its list. Qt's own way left it further in)
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            kind, ends = self.kind(), self.textCursor().atBlockEnd()
            cursor = self.textCursor()
            if (kind == "quote" or cursor.block().textList() is not None) and not cursor.block().text():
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
    """What's on the clipboard, as paragraphs: the letters, bold, italics and underlining, and lists. No fonts, colors or pictures."""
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
                runs.append({"text": text, **({"b": True} if fmt.fontWeight() >= QFont.Weight.Bold.value and not level else {}), "i": fmt.fontItalic(), "u": fmt.fontUnderline() and not fmt.isAnchor()})
        if runs:
            out.append({"kind": "h1" if level == 1 else "h2" if level else "", **({} if level else list_of(block)), "runs": runs})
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
        self.saves = _button("Save ▾", lambda: page.pop(self.saves, self.fill_saves), says="Save the paper as a Word file")
        self.top = _button("Heading…", self.edit_head, says="Your name, class and the date, at the top of the paper")
        self.top.setToolTip("Your name, class and the date, and page numbers in Word")
        self.top_says = _label("", "Hint")
        self.count = _label("", "Hint", wrap=False)
        pops = lambda name, fill, says: _button("", lambda: page.pop(getattr(self, name), fill), says=says)  # noqa: E731
        self.font = pops("font", self.fill_fonts, "Font")
        self.size = pops("size", self.fill_sizes, "Font size")
        self.align = pops("align", self.fill_aligns, "Line it up")
        self.spaced = _button("Spacing ▾", lambda: page.pop(self.spaced, self.fill_spacing), says="Space between lines and paragraphs")
        self.inset = _button("Indent ▾", lambda: page.pop(self.inset, self.fill_indents), says="How far in it goes")
        self.lists = _button("List ▾", lambda: page.pop(self.lists, self.fill_lists), says="Make it a list")
        self.more = _button("•••", lambda: page.pop(self.more, self.fill_more), says="More ways it can look")
        marks = QFrame()
        marks.setObjectName("Segments")
        inside = QHBoxLayout(marks)
        inside.setContentsMargins(3, 3, 3, 3)
        inside.setSpacing(2)
        self.marks = {}
        for key, letter, called in (("b", "B", "Bold"), ("i", "I", "Italic"), ("u", "U", "Underline")):
            button = self.marks[key] = _button(letter, lambda k=key: self.editor.mark(k), "Segment", called)
            button.setToolTip(for_here(f"{called} (⌘{letter})"))
            face = button.font()
            face.setBold(key == "b")
            face.setItalic(key == "i")
            face.setUnderline(key == "u")
            button.setFont(face)
            button.setCheckable(True)
            inside.addWidget(button)
        for button in (self.copy_all, self.cite, self.what, self.menu, self.saves, self.top, self.font, self.size, self.align, self.spaced, self.inset, self.lists, self.more, *self.marks.values()):
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # (clicked, you're still writing where you were)
        v.addLayout(_row(self.what, self.font, self.size, marks, self.align, self.spaced, self.inset, self.lists, self.more))
        self.bar = _row(self.copy_all, self.saves, self.cite, self.top, self.menu, self.count)  # (the page puts it, in line with its own buttons)
        v.addWidget(self.top_says)
        across = QHBoxLayout()
        across.setSpacing(16)
        self.editor = Editor(self, draft)
        across.addWidget(self.editor, 1)
        self.beside = QWidget()
        self.beside.setFixedWidth(220)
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
        wide = self.width() >= BESIDE and bool(self.one["sources"])  # (with none, the page has it all to write in)
        self.beside.setVisible(wide)
        self.menu.setVisible(not wide and bool(self.one["sources"]))

    def _fill_beside(self, v):
        one, button, label = self.one, self._button, self._label
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        v.addWidget(label("Your sources", "InfoTitle"))
        v.addWidget(label("Click one to cite it where you're writing.", "Hint"))
        self.chips = []
        for source in citations.in_order(one["sources"], one["style"]):
            named = line(citations.as_text(citations.named(source, one["style"], one["sources"])) or source["title"] or source["url"], 60)
            chip = button(line(named, 26), lambda s=source: self.put(s), "DraftSource", f"Cite {named}")
            chip.setToolTip(line(source["title"], 200))
            v.addWidget(chip)
            self.chips.append(chip)
            for quote in self.page.store.quotes(one, source):
                chip = button(f"“{line(quote['text'], 24)}”", lambda s=source, q=quote: self.put(s, q), "DraftQuote", f"Put in the quotation “{line(quote['text'], 80)}”")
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
        if not hasattr(self, "editor"):
            return
        now = self.editor.now()
        for button, said in ((self.what, KINDS[self.editor.kind()]), (self.font, now["font"] or "Fonts"), (self.size, f"{now['size']:g}" if now["size"] else "Sizes"),
                             (self.align, draft_text.ALIGNS[self.editor.line()["align"]])):
            if button.text() != f"{said} ▾":
                button.setText(f"{said} ▾")
                button.setAccessibleDescription(said)
        for key, button in self.marks.items():
            button.setChecked(bool(now[key]))

    def fill_kinds(self, menu):
        for kind, called in KINDS.items():
            self._choice(menu, called, kind == self.editor.kind(), lambda k=kind: self.editor.set_kind(k))

    def _choice(self, menu, called, on, action):
        one = menu.addAction(called, action)
        one.setCheckable(True)
        one.setChecked(on)

    def _whose(self, menu, lines=False):
        """What a choice in this menu is for."""
        said = ("For the Lines Selected" if lines else "For the Words Selected") if self.editor.some() else "For the Whole Paper"
        menu.addAction(said).setEnabled(False)

    def fill_fonts(self, menu):
        self._whose(menu)
        have, now = set(QFontDatabase.families()), self.editor.now()["font"]
        for font in draft_text.FONTS:
            self._choice(menu, font if font in have else f"{font} (not on this computer)", font == now, lambda f=font: self.editor.set_letters("font", f))

    def fill_sizes(self, menu):
        self._whose(menu)
        now = self.editor.now()["size"]
        for size in draft_text.SIZES:
            self._choice(menu, str(size), size == now, lambda n=size: self.editor.set_letters("size", n))

    def fill_aligns(self, menu):
        now = self.editor.line()["align"]
        for align, called in draft_text.ALIGNS.items():
            self._choice(menu, called, align == now, lambda a=align: self.editor.set_own(align=a))

    def fill_spacing(self, menu):
        self._whose(menu, lines=True)
        now = self.editor.line()
        for spacing, called in draft_text.SPACINGS.items():
            self._choice(menu, called, spacing == now["spacing"], lambda n=spacing: self.editor.set_spaced(spacing=n))
        menu.addSeparator()
        for after, called in ((0, "No Space After a Paragraph"), (6, "A Little Space After"), (12, "A Line's Space After")):
            self._choice(menu, called, after == now["after"], lambda n=after: self.editor.set_spaced(after=n))

    def fill_indents(self, menu):
        menu.addAction("Move In", lambda: self.editor.move_in(1))
        menu.addAction("Move Out", lambda: self.editor.move_in(-1))
        menu.addSeparator()
        self._whose(menu, lines=True)
        now = self.editor.line()["first"]
        for first, called in ((0.5, "Indent the First Line"), (-0.5, "Indent All but the First Line"), (0, "No First-Line Indent")):
            self._choice(menu, called, first == now, lambda n=first: self.editor.set_spaced(first=n) if n >= 0 else self.editor.set_own(first=n, left=0.5))

    def fill_lists(self, menu):
        now = self.draft.about_line(self.editor.textCursor().block()).get("list", "")
        for which, called in draft_text.LISTS.items():
            self._choice(menu, called, which == now, lambda w=which: self.editor.set_list(w))
        self._choice(menu, "Not a List", not now, lambda: self.editor.set_list(""))

    def fill_more(self, menu):
        now = self.editor.now()
        self._choice(menu, "Struck Out", bool(now["s"]), lambda: self.editor.mark("s"))
        for up, called in (("sup", "Raised (Superscript)"), ("sub", "Lowered (Subscript)")):
            self._choice(menu, called, now["raise"] == up, lambda u=up: self.editor.letters(**{"raise": None if now["raise"] == u else u}))
        menu.addSeparator()
        some = self.editor.some()
        self.page.browser._act(menu, "ph.eraser", "Clear Formatting of What's Selected" if some else f"Put the Paper Back to {citations.STYLES[self.one['style']]}", self.clear)

    def clear(self):
        """What's selected as the paper has it, or the paper as it came."""
        cursor = self.editor.textCursor()
        if self.editor.some():
            self.draft.as_it_was(cursor.selectionStart(), cursor.selectionEnd())
        else:
            self.draft.set_paper(**draft_text.LOOK)
        self.kind_changed()

    # --- Saved -------------------------------------------------------------------------------------------------

    def fill_saves(self, menu):
        act = self.page.browser._act
        act(menu, "ph.article", "Save as Word…", self.save)
        act(menu, "ph.google-logo", "Save for Google Docs…", lambda: self.save(google=True))

    def save(self, google=False):
        from .constellation_pdf import save_as
        from . import docx
        data, one = self.draft.data(), self.one
        save_as(self.page.browser, "Save Paper", one["name"], ".docx", "Word (*.docx)",
                lambda: docx.whole(one["name"], draft_text.worked_out(data, one["sources"], one["style"], one["assignment"]["access"], called=one["name"]),
                                   draft_text.paper_look(data), draft_text.corner(data, one["style"])),
                "https://docs.google.com/document/u/0/" if google else "")

    # --- Its list, and how far along it is -----------------------------------------------------------------------

    def _moved(self):
        from .constellation_page import shown
        one, draft = self.one, self.draft
        if sip.isdeleted(self) or draft.one is not one:
            return
        data = draft.data()
        words, cited = draft_text.words(data), draft._cited
        self.count.setText(f"{words:,} word{'' if words == 1 else 's'}" if words else "")
        for button in (self.copy_all, self.saves):
            button.setEnabled(bool(words or cited))
        head = data.get("head")
        self.top_says.setText(f"{'At the top' if one['style'] == 'mla' else 'On a title page'}: {' · '.join(draft_text.heading(head, one['style']))}" if head else "")
        self.top_says.setVisible(bool(head))
        self.kind_changed()  # (Undo may have changed how it looks)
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
                cursor.insertText(MARK, self.draft.cite_format(fmt.property(SOURCE), " ".join(text.split())[:40], run_of(fmt)))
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
        constellations.put_on_clipboard(*draft_text.page(self.draft.data(), one["sources"], one["style"], one["assignment"]["access"], called=one["name"]))
        gone = sum(i not in {s["id"] for s in one["sources"]} for i in draft_text.cited(self.draft.data()))
        self.page.browser.toast("Paper copied" + (f" · {gone} citation{'' if gone == 1 else 's'} to a source you've removed" if gone else "")
                                + (". Save as Word has its page numbers too" if self.draft.head else ""))

    def edit_head(self):
        self.page.feature._show(HeadForm(self.page.feature, self.one, self.draft))

    def check(self):
        self.page.feature._show(CheckForm(self.page.feature, self.one))


# --- What's at its top ----------------------------------------------------------------------------------------------

NAME, SCHOOL = "paper_name", "paper_school"  # (settings, on this computer only: as you last typed them, for your next paper)


def HeadForm(feature, one, draft):
    from .constellation_page import _button, _Form, _label, _row
    settings, mla, now = feature.window.store.settings, one["style"] == "mla", draft.head

    class Head(_Form):
        def __init__(self):
            super().__init__(feature, "Heading")
            self.v.insertWidget(0, _label(
                "MLA has these at the top of the first page. Saved as Word, each page has your last name and its number in the corner." if mla else
                f"These go on a page of their own, under your title{', as APA has it' if one['style'] == 'apa' else ''}. Saved as Word, each page has its number in the corner.", "Hint"))
            said = lambda key, other="": now.get(key, "") if now else str(settings.get(other) or "")  # noqa: E731
            day = now.get("date", "") if now else one["assignment"]["due"] or datetime.date.today().isoformat()
            self.boxes = {}
            for key, called, text, hint in (("name", "Your name", said("name", NAME), "Jane Doe"), ("last", "Last name", now.get("last", ""), ""),
                                            ("school", "School", said("school", SCHOOL), "Department of Biology, State University"),
                                            ("teacher", "Instructor", said("teacher"), "Professor Lee"),
                                            ("course", "Course", said("course"), "English 101" if mla else "BIO 201: Cell Biology"),
                                            ("date", "Date", draft_text.dated(day, one["style"]), draft_text.dated("2027-01-15", one["style"]))):
                if key == ("school" if mla else "last"):
                    continue
                box = self.boxes[key] = QLineEdit(text)
                box.setPlaceholderText(hint)
                box.setAccessibleName(called)
                box.setMaxLength(200)
                box.textEdited.connect(lambda _text: self.say(""))
                self.form.addRow(called, box)
            if mla:
                corner = lambda text: self.boxes["last"].setPlaceholderText(draft_text.last_name(text) or "Doe")  # noqa: E731
                self.boxes["name"].textChanged.connect(corner)
                corner(self.boxes["name"].text())
            if now:
                off = _button("Take It Off the Paper", self.take_off, "Link", "Leave the heading and page numbers out")
                off.setAutoDefault(False)
                self.v.addLayout(_row(off))
            self.finish("Save")
            self.resize(480, 0)
            next((box for box in self.boxes.values() if not box.text()), self.boxes["name"]).setFocus()

        def take_off(self):
            self.close()
            draft.set_head({})

        def save(self):
            typed = {key: " ".join(box.text().split()) for key, box in self.boxes.items()}
            if not typed["name"]:
                self.say("Type your name first")
                self.boxes["name"].setFocus()
                return
            if draft.one is not one:
                self.say("This Constellation was deleted")
                return
            typed["date"] = (days.day_in(typed["date"]) if re.search(r"\d{4}", typed["date"]) else "") or typed["date"]
            settings[NAME] = typed["name"]
            if "school" in typed:
                settings[SCHOOL] = typed["school"]
            feature.window.store.schedule_save()
            draft.set_head({**now, **typed})
            self.close()
    return Head()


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

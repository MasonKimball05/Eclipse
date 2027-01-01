# A Constellation's page: a tab ("constellation:<id>") with its sources in the order their list goes in, each written as it
# will be pasted, with its quotations under it and what's missing said beside it. At the top, how far along you are, and
# Copy Works Cited. Or, instead of the list, a map of them as stars (star_map_view.py), or what you ask Claude about them
# (constellation_ask.py). One for code has parts of its own (code_page.py).
#
# What pages say is only ever shown as plain words, or escaped first (citations.as_html). It's drawn again whenever the
# Constellation changes, wherever that was from.

import datetime
import re

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QBoxLayout, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout, QLineEdit, QPlainTextEdit,
                             QPushButton, QScrollArea, QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from . import assignment_text, chem_page, citations, code_page, code_repo, constellations, days, documents, flashcards, open_library, page_photo, pdf_source, prompt_fit, storage
from .cards_page import SHOWN as CARDS_SHOWN
from .cards_page import CardsView
from .constellation_ask import AskView
from .constellation_sidebar import Sign
from .documents_page import DocumentsView
from .downloads import open_folder
from .draft_page import DraftView
from .errand import Errand
from .icons import icon
from .models import walk_tabs
from .prompt_fit import foldable
from .prompts import ask_text
from .shortcuts import for_here
from .sidebar_common import allow
from .source_details import clean, date, date_words, doi_in, line, people, person
from .slide_view import PICTURES
from .slides_page import SlidesView
from .star_map_view import StarMap
from .theme import quiet_scrollbars, stylesheet

WIDE, MAP_WIDE, NARROW = 780, 1100, 480
GUIDE = "constellation_guide"  # (the setting: False once you've been through how it works, or hidden it)
MANY = 6  # (cards, before the box that finds one is there without ⌘F)


def _label(text="", name="", wrap=True) -> QLabel:
    label = QLabel(foldable(text) if wrap else text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    if name:
        label.setObjectName(name)
    return label


def _button(text, action, name="", says="") -> QPushButton:
    button = QPushButton(text.replace("&", "&&"))
    if name:
        button.setObjectName(name)
    button.setAccessibleName(says or text)
    if says and not any(c.isalnum() for c in text):
        button.setToolTip(says)  # ("•••" alone says nothing)
    button.clicked.connect(lambda _on=False: action())
    return button


def shown(runs, hanging=True) -> str:
    """Runs for a label: escaped, the italics kept, the lines after the first further in."""
    said = citations.as_html(runs)
    # (left to right whatever it starts with: an Arabic title's first letters were off the edge, hung on the wrong side)
    return f'<p dir="ltr" style="margin: 0 0 0 {24 if hanging else 0}px; text-indent: {-24 if hanging else 0}px;">{said}</p>'


class Flow(QLayout):
    """Side by side, going on to another line where there's no more room (a Split View's half)."""

    def __init__(self, *widgets, spacing=6):
        super().__init__()
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)
        self._items = []
        for widget in widgets:
            self.addWidget(widget)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._place(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._place(rect, True)

    def sizeHint(self):
        return QSize(sum(i.sizeHint().width() + self.spacing() for i in self._items), self.minimumSize().height())

    def minimumSize(self):
        sizes = [i.minimumSize() for i in self._items]
        return QSize(max((s.width() for s in sizes), default=0), max((s.height() for s in sizes), default=0))

    def _place(self, rect, move) -> int:
        lines, x = [[]], 0
        for item in self._items:
            if item.isEmpty():
                continue  # (hidden: it takes no room, nor the space beside it)
            wide = item.sizeHint().width()
            if lines[-1] and x + wide > rect.width():
                lines.append([])
                x = 0
            lines[-1].append(item)
            x += wide + self.spacing()
        y = 0
        for line in filter(None, lines):
            x, tall = 0, max(i.sizeHint().height() for i in line)
            for item in line:
                size = item.sizeHint()
                if move:  # (each in the middle of its line, whatever its height)
                    item.setGeometry(QRect(rect.x() + x, rect.y() + y + (tall - size.height()) // 2, min(size.width(), rect.width()), size.height()))
                x += size.width() + self.spacing()
            y += tall + self.spacing()
        return max(0, y - self.spacing())


def _row(*widgets, spacing=6) -> Flow:
    return Flow(*widgets, spacing=spacing)


class Guide(QFrame):
    """How one works, a step at a time: the ones you've done are ticked, and the next is the one that stands out."""

    def __init__(self, theme, steps, hide):
        super().__init__()
        self.setObjectName("OptionsCard")
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 14)
        v.setSpacing(12)
        v.addLayout(_row(_label("How it works", "InfoTitle", wrap=False), _button("Hide", hide, "Link", "Hide how it works"), spacing=8))
        self.steps, self.at = [], next((i for i, step in enumerate(steps) if not step[0]), -1)
        for i, (done, title, about, *press) in enumerate(steps):
            across, picture, words = QHBoxLayout(), QLabel(), QVBoxLayout()
            across.setSpacing(12)
            color = theme.accent_text if i == self.at else theme.panel_text
            picture.setPixmap(icon("ph.check-circle" if done else "ph.circle", color).pixmap(20, 20))
            across.addWidget(picture, 0, Qt.AlignmentFlag.AlignTop)
            words.setSpacing(1)
            name = _label(title, "InfoTitle" if i == self.at else "Hint" if done else "")
            name.setAccessibleName(f"{title}{': done' if done else ''}")
            words.addWidget(name)
            if not done:
                words.addWidget(_label(about, "Hint"))
            across.addLayout(words, 1)
            if press and i == self.at:
                across.addWidget(_button(*press[0]), 0, Qt.AlignmentFlag.AlignVCenter)
            self.steps.append((title, done))
            v.addLayout(across)


class ConstellationPage(QWidget):
    title_changed = pyqtSignal(str)

    def __init__(self, feature, its_id):
        super().__init__()
        self.feature, self.store, self.browser, self.id = feature, feature.store, feature.window, its_id
        self.setProperty("panel", True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = quiet_scrollbars(QScrollArea())
        self.scroll.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # (Tab goes on to what's in it)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFocusProxy(self.scroll)
        outer.addWidget(self.scroll)
        self.cards: list[SourceCard] = []
        self.ask = self.code = self.molecules = self.writing = self.documents = None
        self.setAcceptDrops(True)  # (files, to attach)
        self.going, self.cards_shown = None, CARDS_SHOWN  # (the flashcards being gone over: {"left": [ids], "shown": the answer is})
        self.opened = set()  # (pieces of code shown whole)
        self.finding = False  # (⌘F: the box to find one's there, however few they are)
        self.adding, self.add_wrong = "", ""  # (what's typed to add, and what came of it)
        self.looking, self.finder = "", None  # (what's typed to find in here, and its box)
        self.map, self.star, self.drawn, self._to_show = None, "", {}, ""  # (the star chosen; where each was drawn last)
        self.title = "Constellation"
        self.edges = None  # (the layout of all of it)
        self.top = None  # (its name and buttons, one beside the other or one under the other)
        self._soon = QTimer(self, singleShot=True, interval=0, timeout=self.refresh)
        self._later = QTimer(self, singleShot=True, interval=180, timeout=self.refresh)  # (once you've stopped typing)
        self._said = {}  # (each piece of code's words, once they've been looked through)
        self.slides, self.slide, self.slide_typing, self.holding = None, "", None, False  # (a presentation's: which you're on, where in it you were typing, and whether it's only that being kept)
        self.store.changed.connect(lambda which: self._soon.start() if which == self.id and not self.holding else None)
        if constellations.is_code(self.one):
            feature.project(its_id).changed.connect(self._soon.start)
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        if constellations.is_code(self.one):
            self.feature.project(self.id).look()  # (you may have been changing things in there)
        elif self.day != datetime.date.today():
            self._soon.start()  # (how long there is till it's due)
        self.look_at_open()

    @property
    def one(self):
        return self.store.get(self.id) if self.id else None

    def _typing_in(self, box) -> bool:
        """The keyboard's in `box`, or will be once this window's in front again (hasFocus() is False while it isn't:
        a sync from another computer then took it out of your paper)."""
        return box.hasFocus() or box.window().focusWidget() is box

    def refresh(self):
        one, at = self.one, self.scroll.verticalScrollBar().value()
        body = QWidget()
        down = QVBoxLayout(body)
        self.edges = down
        self._fit_edges()
        down.setSpacing(12)
        across = QHBoxLayout()
        down.addLayout(across)
        column = QWidget()
        column.setMaximumWidth(WIDE)
        across.addStretch(1)
        across.addWidget(column, 100)
        across.addStretch(1)
        v = QVBoxLayout(column)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        if self.writing is not None:
            self.writing.draft.focused |= self._typing_in(self.writing.editor)
        if self.ask is not None:
            self.ask.helper.focused = self._typing_in(self.ask.box)
        if self.code is not None and self.code.box is not None:
            self.code.project.focused |= self._typing_in(self.code.box) and one is not None and self.code.shows == one["view"]
            self._typed_at = self.code.box.cursorPosition()
        if self.slides is not None:
            self.slides.flush()
            self.slide_typing = self.slide_typing or self.slides.typing()
        finding = self.finder.cursorPosition() if self.finder is not None and self._typing_in(self.finder) else -1
        self.open_here, self.day = None, datetime.date.today()
        self.writing = self.slides = None
        self.cards, self.map, self.ask, self.code, self.molecules, self.finder, self.documents = [], None, None, None, None, None, None
        if one is None:
            v.addWidget(_label("This Constellation isn't on this computer", "PanelTitle"))
            v.addWidget(_label("A newer Eclipse made it, or changed it in a way this one can't read. Update this one to open it. Nothing in it is lost."
                               if self.id in self.store.later else "It was deleted, or it's kept on another one.", "Hint"))
        else:
            more, below = QHBoxLayout(), QWidget()
            below.setMaximumWidth(MAP_WIDE)
            self.wide = QVBoxLayout(below)
            self.wide.setContentsMargins(0, 0, 0, 0)
            self._fill(v, one)
            if self.map is not None:
                more.addStretch(1)
                more.addWidget(below, 100)
                more.addStretch(1)
                down.addLayout(more)
        down.addStretch(1)
        self.scroll.setWidget(body)
        for behind in (body, self.scroll.viewport()):
            behind.setAutoFillBackground(False)  # (or it's the Mac's own dark or light, whatever the Space's is)
        self.scroll.widget().layout().activate()
        if self.code is not None and self.code.box is not None and self.code.project.focused:
            self.code.project.focused = False
            self.code.box.setFocus()
            self.code.box.setCursorPosition(min(getattr(self, "_typed_at", 999), len(self.code.box.text())))
        if self.finder is not None:
            self._filter()
            if finding >= 0:
                self.finder.setFocus()
                self.finder.setCursorPosition(finding)
        self.scroll.verticalScrollBar().setValue(at)
        QTimer.singleShot(0, lambda: sip.isdeleted(self) or self._settle(at))
        if one is not None and one["name"] != self.title:
            self.title = one["name"]
            self.title_changed.emit(self.title)

    def _fit_top(self):
        """In a narrow window its buttons go under its name, which had room for one word a line."""
        if self.top is not None and not sip.isdeleted(self.top):
            down = self.width() < NARROW
            way = QBoxLayout.Direction.TopToBottom if down else QBoxLayout.Direction.LeftToRight
            if self.top.direction() != way:
                self.top.setDirection(way)
                self.top.setSpacing(12 if down else 4)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_edges()
        self._fit_top()

    def _fit_edges(self):
        """Less room around it where there's little to spare (half of a Split View in a small window)."""
        side = 32 if self.width() >= 520 else 14
        if self.edges is not None and not sip.isdeleted(self.edges):
            self.edges.setContentsMargins(side, 36 if side == 32 else 20, side, 48)

    def _settle(self, at, tries=10):
        """Scrolled to where it was, or to the source you asked to be shown."""
        bar, body = self.scroll.verticalScrollBar(), self.scroll.widget()
        cards = self.code.pieces if self.code is not None else self.cards
        card = next((c for c in cards if getattr(c, "source", None) is not None and c.source["id"] == self._to_show
                     or getattr(c, "piece", None) is not None and c.piece["id"] == self._to_show), None)
        bar.setValue(at if card is None else card.mapTo(body, QPoint(0, 0)).y() - 24)
        if card is not None and tries and bar.maximum() < body.sizeHint().height() - self.scroll.viewport().height():
            QTimer.singleShot(16, lambda: sip.isdeleted(self) or self._settle(at, tries - 1))  # (not all laid out yet)
        elif card is not None or cards:  # (not by one still to come from before you asked)
            self._to_show = ""

    def _fill(self, v, one):
        name = _label(one["name"], "PanelTitle")
        name.setStyleSheet("font-size: 24px; font-weight: 700;")
        code = constellations.is_code(one)
        self.top = top = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        top.setSpacing(4)
        said = QHBoxLayout()
        said.setSpacing(4)
        self.sign = Sign(one["sign"], self.browser.theme.accent_text, 64)
        said.addWidget(self.sign)
        said.addSpacing(12)
        self.progress = _label(constellations.progress(one), "Hint")
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addStretch(1)
        words.addWidget(name)
        words.addWidget(self.progress)
        self.due = _label(constellations.due_words(one, long=True), "Hint")
        self.due.setVisible(bool(self.due.text()))
        words.addWidget(self.due)
        words.addStretch(1)
        said.addLayout(words, 1)
        top.addLayout(said, 1)
        buttons = QHBoxLayout()
        buttons.setSpacing(4)
        buttons.addWidget(self._share(), 0, Qt.AlignmentFlag.AlignVCenter)
        called = "Name and Folder…" if code else "Name and Assignment…"
        self.more = _button("•••", lambda: self.pop(self.more, self.fill_more), says="Rename it, choose its folder, or delete it" if code else
                            "Its name, its assignment, or delete it")
        self.more.setToolTip(f"{called}, Delete")
        buttons.addWidget(self.more, 0, Qt.AlignmentFlag.AlignVCenter)
        buttons.addStretch(0)
        top.addLayout(buttons)
        v.addLayout(top)
        self._fit_top()
        places = QFrame()
        places.setObjectName("Segments")
        around = QVBoxLayout(places)
        around.setContentsMargins(3, 3, 3, 3)
        beside = Flow(spacing=2)  # (on two lines where there isn't room for all of them)
        around.addLayout(beside)
        self.views = {}
        attached = ("documents", "Documents", "Files that go with it")
        for view, called, says in (*code_page.VIEWS, attached) if code else (
                *([("cards", "Flashcards", "Cards to learn it by")] if constellations.is_study(one) else []),
                *([("molecules", "Molecules", "Its molecules")] if constellations.is_biochem(one) else []),
                *([("slides", "Slides", "Write the slides, and show them")] if constellations.is_talk(one) else []),
                ("list", "Sources", "The sources as a list"),
                *([] if constellations.is_study(one) or constellations.is_talk(one) and one["view"] != "draft" and not self.store.draft_file(one).exists() else [("draft", "Draft", "Write the paper here, with your sources beside it")]), ("map", "Star Map", "The sources as a star map"), ("ask", "Ask Claude", "Ask Claude about the sources"), attached,
                *([("cards", "Flashcards", "Cards to learn it by")] if not constellations.is_study(one) and (one["cards"] or one["view"] == "cards") else [])):
            button = self.views[view] = _button(called, lambda w=view: self.set_view(w), "Segment", says)
            button.setCheckable(True)
            button.setChecked(view == ("files" if one["view"] == "history" else one["view"]))  # (its commits are in with its files)
            button.setToolTip(says)
            beside.addWidget(button)
        line_ = QHBoxLayout()
        line_.addWidget(places)
        line_.addStretch(1)
        v.addLayout(line_)
        if (said := one["assignment"]["notes"]) and one["view"] in ("list", "molecules"):
            short = len(said) > 280 and one["id"] not in self.feature.unfolded
            notes = _label(" ".join(said[:240].split()) + "…" if short else said)
            prompt_fit.selectable(notes)
            v.addWidget(notes)
            if len(said) > 280:
                v.addLayout(_row(_button("Show All of It" if short else "Show Less", self._unfold, "Link", "The whole assignment" if short else "Less of the assignment")))
        if one["view"] == "documents":
            self.documents = DocumentsView(self, one)
            v.addWidget(self.documents)
            self.look_at_open()
            return
        if code:
            if one["view"] == "ask":
                self.ask = AskView(self, one, self.feature.helper(one["id"]))
                v.addWidget(self.ask)
                return
            self.code = code_page.CodeView(self, one, self.feature.project(one["id"]))
            v.addWidget(self.code)
            return
        if one["view"] == "slides":
            self.slides = SlidesView(self, one, self.feature.slide_maker(one["id"]))
            v.addWidget(self.slides)
            return
        if one["view"] == "molecules":
            self.molecules = chem_page.MoleculesView(self, one)
            v.addWidget(self.molecules)
            return
        if one["view"] == "ask":
            self.ask = AskView(self, one, self.feature.helper(one["id"]))
            v.addWidget(self.ask)
            return
        if one["view"] == "map":
            sky = self.store.sky(one)
            self.map = StarMap(self, one, sky, self.drawn, self.star)
            self.wide.addWidget(self.map)  # (wider than the rest, which stays where it was: the button you pressed too)
            self.map.sky.arrive()
            self.drawn = {s["id"]: p for s, p in zip(sky["sources"], sky["places"])}
            return
        if one["view"] == "cards":
            if constellations.is_study(one) and self.going is None:
                self._guide(v, one)
            v.addWidget(CardsView(self, one, self.feature.maker(one["id"])))
            return
        if one["view"] == "draft":
            self.writing = DraftView(self, one, self.feature.draft(one["id"]))
            v.addLayout(self.writing.bar)
            v.addWidget(self.writing)
            return
        self.copy_all = _button(f"Copy {citations.LIST_NAME[one['style']]}", self.copy_list, "Primary")
        self.copy_all.setEnabled(bool(one["sources"]))
        self.cite = _button(f"{citations.STYLES[one['style']]} ▾", lambda: self.pop(self.cite, self.fill_styles), says="Choose the citation style")
        self.cite.setToolTip("Citation style")
        for button in (self.copy_all, self.cite):
            button.setVisible(bool(one["sources"]) and not constellations.is_study(one))
        self.copy_all.setToolTip(f"The whole {citations.LIST_NAME[one['style']]}, to paste in Word or Google Docs")
        self._adder(v)
        self.offer_open(v)
        self.guide = None
        if not constellations.is_study(one) and not constellations.is_talk(one):
            self._guide(v, one)
        if self.guide is None and not one["sources"]:
            v.addWidget(_label("Nothing in it yet. Paste a link above, or open a page in here and press Add This Page in the sidebar.", "Hint"))
        if one["sources"]:
            v.addLayout(_row(self.copy_all, self.cite))
        self._left(v, one)
        self._finder(v, one, "Find in the sources, quotations and notes here", len(one["sources"]))
        if one["style"] in citations.NUMBERED and len(one["sources"]) > 1 and not constellations.is_study(one):
            said = "Numbered as you've put them" if any(s["cited"] for s in one["sources"]) else "Numbered in the order you added them"
            v.addWidget(_label(f"{said}. {citations.STYLES[one['style']]} wants the order your paper first cites them in: Change Its Number…, in its •••, moves one.", "Hint"))
        for source in citations.in_order(one["sources"], one["style"]):
            card = SourceCard(self, one, source)
            self.cards.append(card)
            v.addWidget(card)

    def _guide(self, v, one):
        steps = self.steps(one)
        if self.browser.store.settings.get(GUIDE) is not False and not all(step[0] for step in steps):
            self.guide = Guide(self.browser.theme, steps, lambda: self.set_guide(False))
            v.addWidget(self.guide)

    def _left(self, v, one):
        """What the assignment still wants, and somewhere to look for it."""
        says = constellations.left(one) if one["sources"] else ""  # (before there are any, the steps say what to do)
        self.left_says = _label(says, "Hint", wrap=False)
        self.scholar = _button("Look in Google Scholar", lambda: self.browser.open_url(
            f"https://scholar.google.com/scholar?q={constellations.quote_plain(one['name'])}"), "Link", "Look in Google Scholar for more sources")
        self.scholar.setToolTip(f"Searches it for “{one['name']}”. You can change the words there")
        self.scholar.setStyleSheet(f"color: {self.browser.theme.accent_text.name()};")
        for part in (self.left_says, self.scholar):
            part.setVisible(bool(says))
        if says:
            v.addLayout(_row(self.left_says, self.scholar))

    # --- Adding to it, and how it all works ------------------------------------------------------------------

    def _adder(self, v):
        """The one box things are added with, whatever they are."""
        self.add_box = QLineEdit(self.adding)
        self.add_box.setPlaceholderText("Paste a link, DOI or ISBN, or type a topic to search for")
        self.add_box.setAccessibleName("Add a source")
        self.add_box.setMaxLength(2000)
        self.add_box.returnPressed.connect(self.add_typed)
        self.add_button = _button("Add", self.add_typed)
        self.book = _button("Find a Book…", lambda: self.feature._show(BookForm(self.feature, self.one)), says="Find a printed book by its title or ISBN")
        self.others = _button("More ▾", lambda: self.pop(self.others, self.fill_others), says="Other ways to add a source")
        self.add_says = _label("", "Hint")

        def typed(text):
            self.adding, self.add_wrong = text, ""
            self._adder_says()
        self.add_box.textEdited.connect(typed)
        self.add_box.textChanged.connect(lambda text: typed(text) if text != self.adding else None)
        across = QHBoxLayout()
        across.setSpacing(8)
        across.addWidget(self.add_box, 1)
        across.addWidget(self.add_button)
        across.addWidget(self.book)
        across.addWidget(self.others)
        v.addLayout(across)
        v.addWidget(self.add_says)
        self._adder_says()

    def _adder_says(self):
        from .command_bar import to_url
        typed, busy = " ".join(self.adding.split()), self.add_wrong == "…"
        isbn, doi = open_library.isbn_in(typed), doi_in(typed)
        self.add_button.setText("Adding…" if busy else "Add" if not typed or doi or isbn or to_url(typed) else "Search")
        self.add_button.setEnabled(bool(typed) and not busy)
        self.add_says.setText("" if busy else self.add_wrong or ("Looked up in Open Library, which is sent only this ISBN" if isbn else
                                                                     "Looked up at doi.org, which is sent only this DOI" if doi else ""))
        self.add_says.setVisible(bool(self.add_says.text()))

    def add_typed(self):
        typed = self.adding.strip()
        if not typed or self.add_wrong == "…":
            return
        self.add_wrong = "…"
        self._adder_says()

        def done(wrong):
            if sip.isdeleted(self):
                return
            self.add_wrong = wrong
            if not wrong:
                self.adding = ""
            self._soon.start()
        self.feature.add_typed(self.one, typed, done)

    def fill_others(self, menu):
        act = self.browser._act
        act(menu, "ph.file-pdf", "Add a PDF…", lambda: self.feature.choose_pdfs(self.one))
        act(menu, "ph.pencil-simple", "Type One In…", self.add_by_hand)
        menu.addSeparator()
        act(menu, "ph.paperclip", "Attach a Document…", lambda: self.feature.choose_documents(self.one))

    def steps(self, one) -> list:
        room = self.browser.store.room(one["id"])
        some = bool(one["sources"])
        listed = citations.LIST_NAME[one["style"]]
        if constellations.is_study(one):
            return [(some or bool(room and list(walk_tabs(room.pinned + room.today))), "Open what you're learning from",
                     "A page, an article or a PDF. The tabs you open in here stay with this.", ("Search the Web", lambda: self.browser.open_command_bar("new"))),
                    (some, "Add it", f"With the page open, press Add This Page in the sidebar, under “{one['name']}”. Its text is kept, to make cards from."),
                    (bool(one["cards"]), "Make some cards", "Write your own, or have Claude make some from what you've added."),
                    (any(c["box"] or c["due"] for c in one["cards"]), "Go over them", "A few minutes most days beats one long evening. The better you know one, the longer till you see it again.")]
        return [(some or bool(room and list(walk_tabs(room.pinned + room.today))), "Find a page to use",
                 "Search as you would anywhere. The tabs you open in here stay with this paper. For a book on paper, press Find a Book above.",
                 ("Search the Web", lambda: self.browser.open_command_bar("new"))),
                (some, "Add it", f"With the page open, press Add This Page in the sidebar, under “{one['name']}”. Eclipse writes its citation for you."),
                (bool(one["quotes"]), "Quote from it", "Select some words on the page, and press Quote Selected Words in the sidebar. They're kept with where they're from. For a printed book, press Add a Quotation under it."),
                (False, "Put it in your paper", f"Write it under Draft, with your sources beside it. Or, for one in Word or Google Docs, Copy {listed} gives you the whole list.")]

    def set_guide(self, on):
        self.browser.store.settings[GUIDE] = on
        self.browser.store.schedule_save()
        self._soon.start()

    def show_guide(self):
        self.set_guide(True)
        self.set_view("cards" if constellations.is_study(self.one) else "list")

    def _unfold(self):
        self.feature.unfolded ^= {self.id}
        self._soon.start()

    # --- Finding something in it -----------------------------------------------------------------------------

    def _finder(self, v, one, asks, count):
        """The box that leaves only the cards that say what's typed (once there's more than one to choose from)."""
        if count < (2 if self.finding or constellations.is_code(one) else MANY) and not self.looking:
            return
        self.finder = QLineEdit(self.looking)
        self.finder.setPlaceholderText(asks)
        self.finder.setAccessibleName("Find in this Constellation")
        self.finder.setClearButtonEnabled(True)
        self.finder.setMaxLength(200)
        self.finder.textChanged.connect(self._look_for)
        self.found = _label("", "Hint", wrap=False)
        self.also = _button("", lambda: self.set_view("list" if self.one["view"] == "molecules" else "molecules"), "Link")
        v.addWidget(self.finder)
        v.addLayout(_row(self.found, self.also))

    def _look_for(self, text):
        self.looking = text
        if self.code is not None or self.one["view"] == "cards":
            self._later.start()  # (there can be thousands: only those that say it are made)
        else:
            self._filter()

    def kept(self, name) -> list:
        """A code project's "pieces" (by their code too) or "sources": those that say what's being looked for, or all."""
        one, words = self.one, citations._plain(self.looking).split()
        if not words:
            return one[name]
        found = constellations.matching(one, self.looking)[name]

        def says(piece):
            if piece["id"] not in self._said and (code := self.store.code(one, piece)):
                self._said[piece["id"]] = citations._plain(code)
            return all(word in self._said.get(piece["id"], "") for word in words)
        return [e for e in one[name] if e["id"] in found or name == "pieces" and says(e)]

    def _filter(self):
        """Only the cards that say it, and how many do."""
        one, words = self.one, self.looking.strip()
        found = constellations.matching(one, words)
        cards = [(card, card.source["id"] in found["sources"]) for card in self.cards]
        if self.slides is not None:
            self.slides.find(found["slides"] if words else None)
            self.found.setText(f"{len(found['slides']) or 'None'} of {len(one['slides'])}")
            self.found.setVisible(bool(words))
            self.also.hide()
            return
        if self.molecules is not None:
            cards = [(card, card.entry["id"] in found[name]) for name, some in (("reactions", self.molecules.reactions), ("molecules", self.molecules.cards))
                     for card in some]
        elif self.documents is not None:
            cards = [(card, card.entry["id"] in found["documents"]) for card in self.documents.cards]
        for card, fits in cards:
            card.setVisible(fits or not words)
        count, total = sum(fits for _card, fits in cards), len(cards)
        if self.code is not None:
            count, total = self.code.fit, len(one["pieces"]) + len(one["sources"])
        elif one["view"] == "cards":
            count, total = len(found["cards"]), len(one["cards"])
        self.found.setText(f"{count or 'None'} of {total}")
        self.found.setVisible(bool(words) and bool(total))
        there, where = 0, ""
        if constellations.is_biochem(one) and self.documents is None:
            there, where = (len(found["sources"]), "Sources") if self.molecules is not None else (len(found["molecules"]) + len(found["reactions"]), "Molecules")
        self.also.setText(f"{there} in {where}")
        self.also.setVisible(bool(words and there))

    def find_here(self):
        """⌘F: its box, on whichever page of it has one."""
        if self.one is None:
            return
        if self.finder is None:
            self.finding = True
            first = "molecules" if constellations.is_biochem(self.one) and not self.one["sources"] else "slides" if constellations.is_talk(self.one) and self.one["slides"] else "list"
            if self.one["view"] not in (first, "list", "molecules") and not (self.one["view"] == "documents" and self.one["documents"]) and not (self.one["view"] == "cards" and self.one["cards"] and self.going is None):
                self.set_view(first)
            self.refresh()
        if self.finder is not None:
            self.finder.setFocus()
            self.finder.selectAll()
            self.scroll.ensureWidgetVisible(self.finder)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.finder is not None and self.finder.hasFocus():
            self.finder.clear()
            self.scroll.setFocus()
            return
        super().keyPressEvent(event)

    # --- Files dragged onto it ------------------------------------------------------------------------------------

    @staticmethod
    def _files(event) -> list:
        return [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]

    def dragEnterEvent(self, event):
        if self.one is not None and self._files(event):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        """Attached; or, on the list of a paper's sources, a PDF is one of those."""
        some = self._files(event)
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        listed = self.one["view"] == "list" and not constellations.is_code(self.one)
        sources = [p for p in some if listed and pdf_source.is_pdf(p)][:30]
        # (once the drag's over: the Finder waits for it)
        QTimer.singleShot(0, lambda: sip.isdeleted(self) or self._take(sources, [p for p in some if p not in sources]))

    def show_slide(self, its_id):
        self.slide = its_id
        self.set_view("slides")

    def _take(self, sources, rest):
        if self.slides is not None and self.slides.slide is not None and len(rest) == 1 and documents.ending(rest[0]) in PICTURES:
            self.feature.picture_on(self.one, self.slides.slide, rest[0])
            return
        for path in sources:
            self.feature.add_pdf(path, self.one)
        self.feature.attach(rest, self.one)

    def _share(self):
        self.share = _button("Share…", self.share_menu, says="Send this Constellation, or save it as a file or a PDF")
        return self.share

    # --- What its buttons do ---------------------------------------------------------------------------------

    def set_style(self, style):
        one = self.one
        if one["style"] != style:
            one["style"] = style
            self.store.save(one)
        else:
            self._soon.start()

    def set_view(self, view):
        one = self.one
        if one["view"] != view:
            one["view"] = view
            self.store.save(one)
        else:
            self._soon.start()

    def show_source(self, source_id):
        """In the list, scrolled to. (A code project's: one of its files opens under Files, and a page as itself.)"""
        one = self.one
        if constellations.is_code(one):
            if source_id.startswith("file:"):
                self.feature.open_in(one["id"], "files", source_id.removeprefix("file:"))
                return
            if (source := self.store.source(one, source_id)) is not None:
                self.browser.open_url(source["url"]) if source["url"] else self.feature.open_kept(one, source)
                return
            project = self.feature.project(one["id"])
            project.showing = max(project.showing, len(one["pieces"]) - next((i for i, p in enumerate(one["pieces"]) if p["id"] == source_id), 0))
        self._to_show, self.looking = source_id, ""  # (it's shown, whatever was being looked for)
        self.set_view("list")

    def search(self, words):
        if constellations.is_code(self.one):
            project = self.feature.project(self.id)
            project.query, project.place = words, "github"
            self.set_view("find")
            project.search()
            return
        from .command_bar import search_url
        self.browser.open_url(search_url(words, self.browser.store.settings.get("search_engine", "google")))

    def copied(self, paragraphs, says, **how):
        constellations.put_on_clipboard(*citations.page(paragraphs, **how))
        self.browser.toast(says)

    def pop(self, button, fill):
        """The menu under a button."""
        menu = self.browser._menu()
        fill(menu)
        menu.exec(button.mapToGlobal(QPoint(0, button.height() + 4)))

    def fill_styles(self, menu):
        for style, called in citations.STYLES.items():
            one = menu.addAction(f"{called} ({citations.WHICH[style]})", lambda s=style: self.set_style(s))
            one.setCheckable(True)
            one.setChecked(style == self.one["style"])

    def offer_open(self, v):
        self.open_here = QFrame()
        self.open_here.setObjectName("OptionsCard")
        beside = QHBoxLayout(self.open_here)
        beside.setContentsMargins(18, 10, 12, 10)
        self.open_says = _label("", "Hint")
        self.open_add = _button("Add", self.add_open, says="Add what's open in here")
        beside.addWidget(self.open_says, 1)
        beside.addWidget(self.open_add)
        beside.addWidget(_button("Not Now", self.not_open, "Link", "Don't offer these pages again"))
        v.addWidget(self.open_here)
        self.look_at_open()

    def look_at_open(self):
        """The pages that are open in here and aren't sources yet, offered; and first, a Google Doc that isn't attached."""
        if self.open_here is None or sip.isdeleted(self.open_here):
            return
        if some := self.feature.open_online(self.one):
            self.open_says.setText(f"“{line(documents.online_name(some[0].title, some[0].url), 80)}” is open in here, and isn't attached yet" if len(some) == 1 else
                                   f"{len(some)} documents open in here aren't attached yet")
            self.open_add.setText("Attach" if len(some) == 1 else "Attach All")
            self.open_here.show()
            return
        some = self.feature.open_pages(self.one) if self.documents is None else []
        self.open_says.setText(f"“{line(some[0].title or some[0].url, 80)}” is open in here, and isn't a source yet" if len(some) == 1 else
                               f"{len(some)} pages open in here aren't sources yet")
        self.open_add.setText("Add" if len(some) == 1 else "Add…")
        self.open_here.setVisible(bool(some))

    def add_open(self):
        if some := self.feature.open_online(self.one):
            self.feature.attach_open(self.one, some)
            return
        some = self.feature.open_pages(self.one)
        if len(some) > 1:
            self.pop(self.open_add, self.fill_open)
        else:
            self.feature.add_open(self.one, some)

    def fill_open(self, menu):
        some = self.feature.open_pages(self.one)
        for tab in some:
            menu.addAction(line(tab.title or tab.url, 60).replace("&", "&&"), lambda t=tab: self.feature.add_open(self.one, [t]))
        menu.addSeparator()
        menu.addAction(f"Add All {len(some)}", lambda: self.feature.add_open(self.one, some))

    def not_open(self):
        self.feature.not_offered(self.one, self.feature.open_online(self.one) or self.feature.open_pages(self.one))
        self.look_at_open()

    def fill_more(self, menu):
        act = self.browser._act
        act(menu, "ph.pencil-simple", "Name and Folder…" if constellations.is_code(self.one) else "Name and Assignment…", self.edit_assignment)
        if self.one["assignment"]["due"] and (moons := self.browser.feature("moons")) is not None and \
                not any(m["kind"] == "countdown" and m["what"]["paper"] == self.id for m in moons.moons.kept):
            act(menu, "ph.moon", "Count Down in a Moon", lambda: moons.make(
                "countdown", {"day": self.one["assignment"]["due"], "of": self.one["name"], "paper": self.id}))
        if self.one["assignment"]["due"]:
            quiet = self.one["assignment"]["quiet"]
            act(menu, "ph.bell" if quiet else "ph.bell-slash", ("Remind Me Before the Exam" if quiet else "Don't Remind Me of the Exam") if constellations.is_study(self.one) else
                "Remind Me Before It's Due" if quiet else "Don't Remind Me It's Due", self.set_quiet)
        if self.one["kind"] in ("paper", "talk"):
            talk = constellations.is_talk(self.one)
            act(menu, "ph.article" if talk else "ph.presentation", "Make It a Paper" if talk else "Make It a Presentation", lambda: self.feature.set_kind(self.one, "paper" if talk else "talk"))
        if not constellations.is_code(self.one) and "cards" not in self.views:
            act(menu, "ph.cards", "Flashcards", lambda: self.set_view("cards"))
        if self.one["repo"]:
            act(menu, "ph.folder-open", for_here("Show in Finder"), lambda: open_folder(self.one["repo"]))
        if not constellations.is_code(self.one) and not constellations.is_talk(self.one) and self.browser.store.settings.get(GUIDE) is False:
            act(menu, "ph.question", "How It Works", self.show_guide)
        menu.addSeparator()
        self.feature.finish_item(menu, self.one)
        act(menu, "ph.trash", "Delete", self.delete)

    def set_quiet(self):
        one = self.one
        one["assignment"]["quiet"] = not one["assignment"]["quiet"]
        self.store.save(one)
        self.browser.toast("You won't be reminded" if one["assignment"]["quiet"] else "You'll be reminded 3 days before, the day before, and on the day")

    def share_menu(self):
        from .constellation_share import fill_menu
        menu = self.browser._menu()
        fill_menu(self.feature, menu, self.one, QRect(self.share.mapTo(self.browser, QPoint(0, 0)), self.share.size()))
        menu.exec(self.share.mapToGlobal(QPoint(0, self.share.height() + 4)))

    def copy_list(self):
        one = self.one
        listed = citations.LIST_NAME[one["style"]]
        lacking = sum(bool(citations.missing(s, one["style"])) for s in one["sources"])
        entries = citations.entries(one["sources"], one["style"], one["assignment"]["access"])
        if self.browser.store.settings.get(GUIDE) is not False:
            self.set_guide(False)  # (you've been all the way through it)
        self.copied(entries, f"{listed} copied" + (f" · {lacking} still {'has' if lacking == 1 else 'have'} something missing"
                                                   if lacking else ""), style=one["style"], hanging=True, heading=listed)

    def add_by_hand(self):
        self.feature._show(SourceForm(self.feature, self.one, None))

    def edit_assignment(self):
        self.feature.edit(self.one)

    def delete(self):
        self.feature.delete(self.one)  # (its toast has Undo)


class SourceCard(QFrame):
    def __init__(self, page, one, source):
        super().__init__()
        self.page, self.store, self.browser, self.one, self.source = page, page.store, page.browser, one, source
        self.setObjectName("OptionsCard")
        style = one["style"]
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 12)
        v.setSpacing(8)
        v.addWidget(_label(" · ".join(filter(None, [citations.KINDS[source["kind"]], "PDF" if source["leaves"] or source["file"] else "", source["file"]])), "Hint"))  # (it decides what's in italics: yours to check)
        self.entry = QLabel(shown(citations.entry(source, style, one["sources"], one["assignment"]["access"])))
        self.entry.setTextFormat(Qt.TextFormat.RichText)
        self.entry.setWordWrap(True)
        prompt_fit.selectable(self.entry)
        v.addWidget(self.entry)
        self.lacks = {}
        asks = f"color: {page.browser.theme.accent_text.name()};"
        if lacking := [] if constellations.is_study(one) else citations.missing(source, style):  # (all on one line, however many)
            words = [citations.words_for(field, source) for field in lacking]
            words = words[0] if len(words) == 1 else f"{', '.join(words[:-1])} or {words[-1]}"
            fill = _button("Fill In…", lambda: self.edit(lacking[0]), "Link", f"Fill in the {words}")
            none = _button("It Has None", lambda: self.none_of(lacking), "Link", f"It has no {words}")
            none.setToolTip("Leave it out of the citation, as the style says to")
            fill.setStyleSheet(asks)
            look = _button("Look It Up", lambda: page.feature.fill_in(one, source), "Link", "Look up its details from its DOI")
            look.setToolTip("Asks doi.org about its DOI")
            look.setStyleSheet(asks)
            self.lacks = {field: (fill, none) for field in lacking}
            v.addLayout(_row(_label(f"No {words} found", "Hint", wrap=False), *([look] if source["doi"] else []), fill,
                             *([none] if lacking != ["title"] else []), spacing=2))
        for check in citations.checks(source, style):
            fine = _button("It's Fine", self._capitals_fine, "Link", "The capitals are fine")
            change = _button("Change It…", lambda: self.edit("title"), "Link", "Change the title")
            change.setStyleSheet(asks)
            v.addLayout(_row(_label(check, "Hint", wrap=False), change, fine, spacing=2))
        if source.get("check_day") and source["date"]:
            change = _button("Change It…", lambda: self.edit("date"), "Link", "Change the date")
            change.setStyleSheet(asks)
            v.addLayout(_row(_label("Check the day: the page's could be one off", "Hint", wrap=False), change,
                             _button("It's Fine", self._day_fine, "Link", "The day is right"), spacing=2))
        if citations.shouted(source):
            change = _button("Change It…", lambda: self.edit("author"), "Link", "Change the authors")
            change.setStyleSheet(asks)
            v.addLayout(_row(_label("The names are in capitals", "Hint", wrap=False), change, spacing=2))
        buttons = [_button("Copy Citation", self.copy_entry)]
        kept = _button("Kept Text", self.open_kept, says="Open the text that was kept")
        if source["url"]:
            buttons.append(_button("Open", lambda: page.feature.open_source(source), says="Open its page"))
        elif source["offline"]:
            buttons.append(kept)
        else:  # (a book on your desk: nowhere to select its words)
            buttons.append(_button("Add a Quotation…", self.add_quote))
        if constellations.waiting(source):
            v.addWidget(_label("Its text is on its way from your other computer", "Hint"))
        self.more = _button("•••", lambda: page.pop(self.more, self.fill_more), says="More for this source")
        v.addLayout(_row(*buttons, self.more))
        if source["note"]:
            self.note = _label(f"Note: {source['note']}")
            prompt_fit.selectable(self.note)
            v.insertWidget(2, self.note)  # (under its citation)
        self.quotes = []
        for quote in self.store.quotes(one, source):
            row = QuoteRow(self, quote)
            self.quotes.append(row)
            v.addWidget(row)

    def fill_more(self, menu):
        act = self.browser._act
        said = citations.as_text(citations.in_text(self.source, self.one["style"], self.one["sources"]))
        act(menu, "ph.brackets-round", f"Copy {said[:50]} for Your Text".replace("&", "&&"), self.copy_in_text)
        act(menu, "ph.pencil-simple", "Edit Details…", self.edit)
        if self.source["url"] or self.source["offline"]:
            act(menu, "ph.quotes", "Type a Quotation…", self.add_quote)
        act(menu, "ph.note-pencil", "Edit Note…" if self.source["note"] else "Add a Note…", self.edit_note)
        if self.source["offline"] and self.source["url"]:
            act(menu, "ph.article", "Open Kept Text", self.open_kept)
        if self.source["kind"] == "book":
            act(menu, "ph.book-open", "Cite a Chapter by Someone Else…", self.add_chapter)
            act(menu, "ph.books", "Find It in a Library", self.find_in_library)
        if self.one["style"] in citations.NUMBERED and len(self.one["sources"]) > 1:
            act(menu, "ph.list-numbers", "Change Its Number…", self.ask_number)
        menu.addSeparator()
        act(menu, "ph.trash", "Remove", self.remove)

    def open_kept(self):
        self.page.feature.open_kept(self.one, self.source)

    def none_of(self, fields):
        for field in fields:
            if field != "title":
                self.store.settle(self.one, self.source, field)

    def _capitals_fine(self):
        self.source["capitals_fine"] = self.one["style"]
        self.store.save(self.one)

    def _day_fine(self):
        self.source["check_day"] = False
        self.store.save(self.one)

    def copy_entry(self):
        self.page.copied([citations.entry(self.source, self.one["style"], self.one["sources"], self.one["assignment"]["access"])],
                         "Citation copied", style=self.one["style"], hanging=True)

    def copy_in_text(self):
        runs = citations.in_text(self.source, self.one["style"], self.one["sources"])
        self.page.copied([runs], f"{citations.as_text(runs)} copied")

    def add_quote(self):
        self.page.feature._show(QuoteForm(self.page.feature, self.one, self.source))

    def add_chapter(self):
        """One chapter of a book that others wrote the rest of: the book's details are there already. (Not its address: by that,
        it'd be taken for the book itself.)"""
        book = self.source
        start = clean({"kind": "chapter", "container": book["title"], "editors": book["editors"] or book["authors"],
                       **{k: book[k] for k in ("publisher", "date", "edition")}})
        self.page.feature._show(SourceForm(self.page.feature, self.one, None, "author", start))

    def find_in_library(self):
        words = " ".join(filter(None, [self.source["title"], *(citations.family(a) for a in citations.people(self.source)[:1])]))
        self.browser.open_url(f"https://search.worldcat.org/search?q={constellations.quote_plain(words)}")

    def edit_note(self):
        self.page.feature._show(NoteForm(self.page.feature, self.one, self.source))

    def ask_number(self):
        now = citations.numbers(self.one["sources"], self.one["style"])[self.source["id"]]
        ask_text(self.browser, "Number", f"Where your paper first cites it: 1 to {len(self.one['sources'])}. The others move to make room.",
                 self.set_number, text=str(now), action="Save")

    def set_number(self, text):
        if text.strip().isdecimal() and len(text.strip()) < 5 and 0 < (place := int(text)) <= len(self.one["sources"]):
            self.store.number(self.one, self.source, place)
        else:
            self.browser.toast(f"Its number has to be from 1 to {len(self.one['sources'])}")

    def edit(self, field=""):
        self.page.feature._show(SourceForm(self.page.feature, self.one, self.source, field))

    def remove(self):
        self.browser.toast("Source removed", self.store.remove_source(self.one, self.source))


class QuoteRow(QWidget):
    def __init__(self, card, quote):
        super().__init__()
        self.card, self.quote = card, quote
        across = QHBoxLayout(self)
        across.setContentsMargins(8, 4, 0, 0)
        across.setSpacing(12)
        line = QFrame()
        line.setObjectName("SettingsLine")
        line.setFixedWidth(3)
        across.addWidget(line)
        v = QVBoxLayout()
        v.setSpacing(4)
        style = card.one["style"]
        # (a PDF's page: the number that's printed on it, once its details say which pages it has)
        self.where = quote["where"] or pdf_source.printed(card.source, quote["leaf"])
        paragraphs, self.block = citations.quotation(card.source, {**quote, "where": self.where}, style, card.one["sources"])
        said = QLabel("".join(shown(runs, hanging=False) for runs in paragraphs))
        said.setTextFormat(Qt.TextFormat.RichText)
        said.setWordWrap(True)
        prompt_fit.selectable(said)
        self.said = said
        v.addWidget(said)
        leaf = quote["leaf"] if not self.where else 0
        hint = (f"On page {leaf} of the PDF. The number printed on the page may be another" if leaf else "APA wants a page or paragraph number with a quotation" if style == "apa" and not self.where else
                "AMA wants a page number with a quotation" if style == "ama" and not self.where else
                f"{citations.STYLES[style]}’s guide doesn't say how to give a page here, so it's left out" if self.where and citations.placeless(style) else
                "If this runs past four lines in your paper, MLA wants it as a block" if style == "mla" and not self.block
                and len(quote["text"].split()) > 45 else "")
        wants = hint and not self.where and not citations.placeless(style)
        if hint:
            add = _button("Add It…", self.ask_where, "Link", "Add the page number")
            add.setStyleSheet(f"color: {card.page.browser.theme.accent_text.name()};")
            add.setVisible(bool(wants))
            line = QHBoxLayout()
            line.addWidget(_label(hint, "Hint"), 1)
            line.addWidget(add)
            v.addLayout(line)
        shows = [_button("Show It", lambda: card.page.feature.show_quote(card.source, quote), "ShowQuote", "Open where this quotation is from")] \
            if card.source["url"] else []
        more = _button("•••", lambda: card.page.pop(more, self.fill_more), says="More for this quotation")
        v.addLayout(_row(_button("Copy Quotation", self.copy), *shows, more))
        across.addLayout(v, 1)

    def copy(self):
        card = self.card
        paragraphs, block = citations.quotation(card.source, {**self.quote, "where": self.where}, card.one["style"], card.one["sources"])
        card.page.copied(paragraphs, "Quotation copied", block=block)

    def fill_more(self, menu):
        act = self.browser_window()._act
        act(menu, "ph.hash", "Change Its Page Number…" if self.where else "Add a Page Number…", self.ask_where)
        menu.addSeparator()
        act(menu, "ph.trash", "Remove", self.remove)

    def ask_where(self):
        ask_text(self.browser_window(), "Page Number", "Where the quotation is: 12, 12-13, or “para. 4” where there are no pages.",
                 self.set_where, text=self.where or str(self.quote["leaf"] or ""), action="Save")

    def browser_window(self):
        return self.card.browser

    def set_where(self, text):
        self.quote["where"] = " ".join(text.split())[:40]
        self.card.store.save(self.card.one)

    def remove(self):
        self.card.browser.toast("Quotation removed", self.card.store.remove_quote(self.card.one, self.quote))


# --- Forms ----------------------------------------------------------------------------------------------------------

class _Form(QDialog):
    def __init__(self, feature, title):
        super().__init__(feature.window)
        self.feature = feature
        self.setWindowTitle(title)
        self.setProperty("panel", True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setStyleSheet(stylesheet(feature.window.theme))
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(22, 18, 22, 18)
        self.v.setSpacing(12)
        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        self.v.addLayout(self.form)
        self.wrong = _label("", "Hint")
        self.wrong.hide()

    def finish(self, save):
        for box in self.findChildren(QComboBox):
            box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)  # (as wide as the boxes under it)
        self.v.addWidget(self.wrong)
        self.save_btn = _button(save, self.save, "Primary")
        self.save_btn.setDefault(True)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = _button("Cancel", self.close)
        cancel.setAutoDefault(False)
        row.addWidget(cancel)
        row.addWidget(self.save_btn)
        self.v.addLayout(row)

    def say(self, wrong):
        self.wrong.setText(wrong)
        self.wrong.setVisible(bool(wrong))
        self.fit()

    def showEvent(self, event):
        super().showEvent(event)
        self.fit()

    def event(self, event):
        done = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest:  # (something in it has come, gone or grown)
            self.fit()
        return done

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.fit()

    def fit(self):
        """Tall enough for all of it: words that go on to more lines aren't counted in the least height Qt gives a window
        (they were cut off, and the buttons lay over the box above them)."""
        if self.isVisible():
            self.v.activate()
            needs = max(self.v.totalHeightForWidth(self.width()), self.v.totalMinimumSize().height())
            loose = self.height() <= self.minimumHeight()  # (not made taller by hand: it can be shorter again)
            self.setMinimumHeight(needs)
            if loose:
                self.resize(self.width(), needs)


class NoteForm(_Form):
    """What you think of a source."""

    def __init__(self, feature, one, source):
        super().__init__(feature, "Note")
        self.store, self.one, self.source = feature.store, one, source
        self.v.addWidget(_label(source["title"] or source["file"] or source["url"] or "Untitled", "InfoTitle"))
        self.note = QPlainTextEdit(source["note"])
        self.note.setPlaceholderText("What it says, how far you trust it, where it goes in your paper…")
        self.note.setAccessibleName("Note")
        self.note.setTabChangesFocus(True)
        self.note.setMinimumHeight(150)
        self.v.addWidget(self.note)
        self.v.addWidget(_label("It's never in your citations. It goes along when you share this Constellation, and Claude sees it when you Ask.", "Hint"))
        self.finish("Save")
        self.resize(480, 0)
        self.note.setFocus()

    def save(self):
        if self.store.get(self.one["id"]) is not self.one or self.source not in self.one["sources"]:
            self.say("That source isn't here any more")
            return
        if len(self.note.toPlainText().strip()) > constellations.MAX_NOTE:
            self.say(f"That's too long: {constellations.MAX_NOTE:,} letters at most")
            return
        self.store.note(self.one, self.source, self.note.toPlainText())
        self.close()


class Choice(QPushButton):
    """One of a few things to choose between: a picture, what it is, and what it's for."""

    def __init__(self, theme, picture, title, about):
        super().__init__()
        self.setObjectName("Choice")
        self.setCheckable(True)
        self.setAutoDefault(False)
        self.setAccessibleName(f"{title}: {about}")
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(3)
        image = QLabel()
        if picture:
            image.setPixmap(icon(picture, theme.accent_text).pixmap(22, 22))
        for part in (*([image] if picture else []), _label(title, "InfoTitle"), _label(about, "Hint")):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            v.addWidget(part)
        v.addStretch(1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def sizeHint(self):  # (a button's own is its text's, and it has none)
        return QSize(150, self.layout().heightForWidth(max(self.width(), 150)))

    def minimumSizeHint(self):
        return self.sizeHint()


CHOICES = {"paper": ("ph.article", "A Paper", "Sources, quotations, and citations written for you"),
           "talk": ("ph.presentation", "A Presentation", "Slides, from an outline or one by one, and what to say"),
           "biochem": ("ph.flask", "Biochemistry", "A paper, with molecules and reactions to draw"),
           "study": ("ph.cards", "Studying", "Pages and PDFs for a class or an exam, with flashcards"),
           "code": ("ph.code", "Code", "Code you find, beside your own project")}


class AssignmentForm(_Form):
    """What it's called, the style, and what's asked for; or, for code, the folder its repo's in. A new one asks for its name
    and reads the rest from the assignment, if it's pasted in; the rest is under More Options.
    on_saved({"name", "style", "assignment", "kind", "repo"})."""

    def __init__(self, feature, one, on_saved):
        super().__init__(feature, "New Constellation" if one is None else "Name and Folder" if constellations.is_code(one) else "Name and Assignment")
        self.one = one
        self.on_saved = on_saved
        self.opened = one is not None  # (its options shown)
        asked = one["assignment"] if one else {"sources": 0, "journal": 0, "book": 0, "access": False, "notes": "", "due": ""}
        self.name = QLineEdit(one["name"] if one else "")
        self.name.setMaxLength(120)
        self.name.textEdited.connect(self._named)
        self.kind = QComboBox(self)  # (which it is: chosen with the cards)
        self.kind.hide()
        for kind, called in constellations.KINDS.items():
            self.kind.addItem(called, kind)
        self.kind.setCurrentIndex(self.kind.findData(one["kind"] if one else "paper"))
        self.kind.currentIndexChanged.connect(lambda _i: self._kind_changed())
        self.choices = {}
        if one is None:
            self.v.insertWidget(0, _label("What's it for?", "InfoTitle"))
            across = QGridLayout()
            across.setSpacing(8)
            for n, (kind, (picture, title, about)) in enumerate(CHOICES.items()):
                button = self.choices[kind] = Choice(feature.window.theme, picture, title, about)
                button.clicked.connect(lambda _on=False, k=kind: self.pick_kind(k))
                across.addWidget(button, n // 2, n % 2)
            self.v.insertLayout(1, across)
        self.folder = QLineEdit(one["repo"] if one else "")
        self.folder.setPlaceholderText("Where its code goes")
        self.folder.textEdited.connect(lambda _text: self.say(""))
        choose = _button("Choose…", self._choose, says="Choose the folder")
        choose.setAutoDefault(False)
        self.beside = QWidget()
        across = QHBoxLayout(self.beside)
        across.setContentsMargins(0, 0, 0, 0)
        across.addWidget(self.folder, 1)
        across.addWidget(choose)
        self.about = _label("", "Hint")
        self.yours = None  # (your own repos, once it's for code)
        self.use = _button("", self._use_it, "Link", "Use the repo you have already")
        self.use.setAutoDefault(False)
        link = f"color: {feature.window.theme.accent_text.name()}; text-align: left; padding-left: 0;"
        self.use.setStyleSheet(link)
        self.folder.textChanged.connect(lambda _text: self._about_folder())
        self.about.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)  # (as wide as the boxes)
        self.cite = QComboBox()
        for style, called in citations.STYLES.items():
            self.cite.addItem(f"{called} ({citations.WHICH[style]})", style)
        self.cite.setCurrentIndex(max(0, self.cite.findData(one["style"] if one else "mla")))
        self.notes = QPlainTextEdit(asked["notes"])
        self.notes.setFixedHeight(90)
        self.notes.setTabChangesFocus(True)
        self.found_says = _label("", "Hint")
        self.found_says.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.options = _button("More Options", self.show_options, "Link", "Citation style, how many sources, and when it's due")
        self.options.setAutoDefault(False)
        self.options.setStyleSheet(link)
        self.form.addRow("Name", self.name)
        self.form.addRow("Folder", self.beside)
        self.form.addRow("", self.about)
        self.form.addRow("", self.use)
        self.form.addRow("Assignment", self.notes)
        self.form.addRow("", self.found_says)
        self.form.addRow("", self.options)
        self.form.addRow("Citations in", self.cite)
        self.counts = {}
        for key, label in (("sources", "Sources needed"), ("journal", "From journals"), ("book", "Books")):
            box = self.counts[key] = QSpinBox()
            box.setRange(0, constellations.MOST_ASKED)
            box.setSpecialValueText("Any")
            box.setValue(asked[key])
            self.form.addRow(label, box)
        self.access = QCheckBox("Always give the date you opened each page")
        self.access.setChecked(asked["access"])
        self.form.addRow("", self.access)
        self.due = QLineEdit(days.day_words(asked["due"]))
        self.due.setPlaceholderText("Jan 15")
        self.due.setMaxLength(40)
        self.due.setMaximumWidth(180)
        self.due.textEdited.connect(lambda _text: self.say(""))
        self.form.addRow("Due", self.due)
        # What's yours already isn't filled in over
        self.read, self._filling = {}, False
        self.yours_already = {k for k in ("sources", "journal", "book", "access", "due") if asked[k]} | ({"style"} if one else set())
        by_hand = lambda key: lambda *_said: self._filling or self.yours_already.add(key)  # noqa: E731
        self.cite.currentIndexChanged.connect(by_hand("style"))
        self.access.toggled.connect(by_hand("access"))
        self.due.textChanged.connect(by_hand("due"))
        for key, box in self.counts.items():
            box.valueChanged.connect(by_hand(key))
        self.notes.textChanged.connect(self._read)
        self._kind_changed()
        self.setMinimumWidth(560)
        self.finish("Save" if one else "Create")
        self.resize(560, 0)
        self.name.setFocus()

    def pick_kind(self, kind):
        self.kind.setCurrentIndex(self.kind.findData(kind))
        for key, button in self.choices.items():
            button.setChecked(key == kind)  # (one's always chosen: pressed again, it stays)
        self.name.setFocus()

    def show_options(self):
        self.opened = True
        self._kind_changed()

    def _read(self):
        """What the assignment asks for, put in its options: not over what you've set yourself."""
        found = assignment_text.read(self.notes.toPlainText())
        self._filling = True
        for key in ({*found} | {*self.read}) - self.yours_already:
            if key == "style":
                self.cite.setCurrentIndex(self.cite.findData(found.get("style", "mla")))
            elif key == "access":
                self.access.setChecked(key in found)
            elif key == "due":
                self.due.setText(days.day_words(found.get("due", "")))
            elif key in self.counts:
                self.counts[key].setValue(found.get(key, 0))
        self._filling = False
        self.read = found
        self._say_found()

    def take_assignment(self, said):
        """The words of a document that's attached (documents.py), after what was here."""
        self.yours_already.discard("style")  # (what it asks for goes, unless you choose here)
        before = self.notes.toPlainText().strip()
        said = said.strip()[:20_000 - len(before) - 2]
        self.notes.setPlainText(before if said in before else "\n\n".join(filter(None, [before, said])))

    def _say_found(self):
        used = {k: v for k, v in self.read.items() if k not in self.yours_already}
        said = assignment_text.said(used)
        words = [f"Filled in from it: {said}." if said else ""]
        if "other" in used:
            words.append(f"It asks for {used['other']}, which Eclipse doesn't write. Choose the nearest under More Options." if not self.opened else
                         f"It asks for {used['other']}, which Eclipse doesn't write.")
        self.found_says.setText(" ".join(filter(None, words)) or
                                ("" if self.opened else "Paste it in, and Eclipse reads the citation style, how many sources, and when it's due. You can leave it empty."))
        self.form.setRowVisible(self.found_says, self.kind.currentData() not in ("code", "study") and bool(self.found_says.text()))
        self.fit()

    def _named(self, text):
        self.say("")
        if self.one is None and not self.folder.isModified():
            self.folder.setText(str(code_repo.called(text, self.yours or []) or code_repo.suggested(text)) if text.strip() else "")
        self._about_folder()

    def _about_folder(self):
        """What'll come of the folder that's typed; and the repo you have by its name, if it's another."""
        code, typed = self.kind.currentData() == "code", self.folder.text().strip()
        if code and self.yours is None:
            self.yours = code_repo.yours()
        path = code_repo.Path(typed).expanduser()
        if not typed or not path.is_absolute():
            says = "The folder your project's in. One that isn't there yet is made."
        elif code_repo.is_repo(path):
            says = "This is a Git repo you have already. It's used as it is: its files and commits show in here."
        elif path.is_dir():
            says = "This folder has no Git repo yet. One's started in it, and what's in there stays as it is."
        else:
            says = "There's nothing here yet. A new, empty folder is made, with a Git repo in it."
        self.about.setText(f"{says} Eclipse never deletes it, and never sends it anywhere.")
        self.other = code_repo.called(self.name.text(), self.yours) if code else None
        if self.other is not None and typed and (self.other == path or path.exists() and self.other.samefile(path)):
            self.other = None
        if self.other is not None:
            self.use.setText(f"Use {code_page.said_path(str(self.other))} instead".replace("&", "&&"))
        self.form.setRowVisible(self.use, self.other is not None)
        self.fit()

    def _use_it(self):
        self.folder.setText(str(self.other))
        self.folder.setModified(True)
        self.say("")

    def _kind_changed(self):
        code, study, talk = (self.kind.currentData() == kind for kind in ("code", "study", "talk"))
        for row in (self.beside, self.about):
            self.form.setRowVisible(row, code)
        for row in (self.cite, *self.counts.values(), self.access):
            self.form.setRowVisible(row, not code and not study and self.opened)
        self.form.setRowVisible(self.due, study or talk or not code and self.opened)
        self.form.labelForField(self.due).setText("Exam day" if study else "Presenting" if talk else "Due")
        self.form.setRowVisible(self.notes, not code or self.opened)
        self.form.setRowVisible(self.options, not code and not study and not self.opened)
        for kind, button in self.choices.items():
            button.setChecked(kind == self.kind.currentData())
        self._say_found()
        self._about_folder()
        self.form.labelForField(self.notes).setText("Notes" if code or study else "Assignment")
        self.notes.setPlaceholderText("What it's for" if code else "What it covers (optional)" if study else "Who it's for, how long you have, or what you were asked for (optional)" if talk else "Paste what you were given (optional)")
        self.name.setPlaceholderText("Search box" if code else "Biology midterm" if study else "Budget pitch" if talk else "Enzyme kinetics" if self.kind.currentData() == "biochem" else "Biology paper")
        self.fit()

    def start_folder(self) -> str:
        """Where Choose… opens: the folder that's typed, or the nearest one to it that's there."""
        typed = code_repo.Path(self.folder.text().strip()).expanduser()
        there = next((p for p in (typed, *typed.parents) if p.is_dir()), None) if typed.is_absolute() else None
        return str(there or code_repo.Path.home())

    def _choose(self):
        picked = QFileDialog.getExistingDirectory(self, "Its Folder", self.start_folder())
        if picked:
            self.folder.setText(picked)
            self.folder.setModified(True)
            self.say("")

    def save(self):
        name = " ".join(self.name.text().split())
        if not name:
            self.say("Give it a name first")
            self.name.setFocus()
            return
        due = days.day_in(self.due.text())
        if self.due.text().strip() and not due and self.kind.currentData() != "code":
            self.show_options()
            self.say("Type the day as Jan 15, 1/15 or 2027-01-15")
            self.due.setFocus()
            return
        repo = self.one["repo"] if self.one else ""
        if self.kind.currentData() == "code":
            typed = self.folder.text().strip()
            if self.one is None or typed != repo or not code_repo.is_repo(repo):
                try:
                    repo = str(code_repo.make(typed, storage.data_dir()))
                except code_repo.Refused as why:
                    self.say(str(why))
                    self.folder.setFocus()
                    return
        values = {"name": name, "kind": self.kind.currentData(), "repo": repo, "style": self.cite.currentData(),
                  "assignment": {**{k: box.value() for k, box in self.counts.items()}, "access": self.access.isChecked(),
                                 "due": due, "notes": self.notes.toPlainText().strip()[:20_000]}}
        self.close()
        self.on_saved(values)


def names_text(authors) -> str:
    """The authors for a box, one on each line: a person family name first, an organization as it is (in quotation
    marks if it has a comma)."""
    lines = []
    for a in authors:
        if a.get("literal"):
            lines.append(f'"{a["literal"]}"' if "," in a["literal"] else a["literal"])
        else:
            lines.append(", ".join(filter(None, [a["family"], a.get("given"), a.get("suffix")])) + ("" if a.get("given") else ","))
    return "\n".join(lines)


def names_from(text) -> list[dict]:
    out = []
    for typed in filter(None, (" ".join(t.split()) for t in text.splitlines())):
        quoted = re.fullmatch(r"[\"“](.+)[\"”]", typed)
        if quoted or "," not in typed:
            out.append({"literal": quoted[1] if quoted else typed})
            continue
        family, *rest = [part.strip() for part in typed.split(",")]
        found = person(typed) or {}
        out.append({"family": family, **({"given": rest[0]} if rest and rest[0] else {}),
                    **({"suffix": found["suffix"]} if found.get("suffix") and len(rest) > 1 else {})} if family else {"literal": typed})
    return out


FIELDS = [("container", ("web", "news", "journal", "chapter", "entry")), ("editors", ("book", "chapter")), ("short", ("journal",)), ("publisher", ("web", "book", "chapter", "entry")), ("date", None), ("edition", ("book", "chapter")),
          ("volume", ("news", "journal")), ("issue", ("news", "journal")), ("pages", ("news", "journal", "chapter")), ("url", None)]
LABELS = {"editors": "Editors", "short": "Short name", "publisher": "Publisher", "date": "Date", "edition": "Edition", "volume": "Volume", "issue": "Issue",
          "pages": "Pages", "url": "Address"}
HINTS = {"editors": "Lee, Ann; Bo, Carl", "short": "N Engl J Med (AMA and CSE use it)", "date": "2026-12-23, March 2019 or 2019", "edition": "2", "pages": "90-94", "url": "https://"}


USUAL = {"web": ("url",), "news": ("url",), "journal": ("volume", "issue", "pages"), "book": ("publisher",), "chapter": ("editors", "publisher", "pages"), "entry": ()}


def _in_box(source, field) -> str:
    """A detail, as its box has it."""
    if field == "editors":
        return "; ".join(names_text(source["editors"]).splitlines())
    return date_words(source["date"]) if field == "date" else source[field]


class SourceForm(_Form):
    """A source's details, with its citation as you type. `source` None: one you're adding by hand."""

    def __init__(self, feature, one, source, focus="", start=None):
        super().__init__(feature, "Source" if source else "Add a Source")
        self.store, self.one, self.source = feature.store, one, source
        now = source or start or clean({"kind": "book"})
        self.kind = QComboBox()
        for kind, called in citations.KINDS.items():
            self.kind.addItem(called, kind)
        self.kind.setCurrentIndex(self.kind.findData(now["kind"]))
        self.doi = QLineEdit(now["doi"])
        self.doi.setPlaceholderText("10.1000/xyz123")
        self.look = _button("Look Up", self.look_up, says="Fill in the details from this DOI")
        self.look.setAutoDefault(False)
        self.look.setToolTip("Asks doi.org about this DOI")
        beside = QHBoxLayout()
        beside.addWidget(self.doi, 1)
        beside.addWidget(self.look)
        self.form.addRow("Kind", self.kind)
        self.form.addRow("DOI", beside)
        self.authors = QPlainTextEdit(names_text(now["authors"]))
        self.authors.setPlaceholderText("Doe, Jane")
        self.authors.setTabChangesFocus(True)
        self.authors.setFixedHeight(68)
        self.form.addRow("Authors", self.authors)
        self.form.addRow("", _label("One on each line, family name first. A line with no comma is an organization.", "Hint"))
        self.title = QLineEdit(now["title"])
        self.form.addRow("Title", self.title)
        self.boxes = {}
        for field, _kinds in FIELDS:
            box = self.boxes[field] = QLineEdit(_in_box(now, field))
            box.setPlaceholderText(HINTS.get(field, ""))
            self.form.addRow(LABELS.get(field, "Site"), box)
        self.details = _button("More Details", self.show_details, "Link", "Show every detail it can have")
        self.details.setAutoDefault(False)
        self.details.setStyleSheet(f"color: {feature.window.theme.accent_text.name()}; text-align: left; padding-left: 0;")
        self.form.addRow("", self.details)
        self.opened, self.doi_row = False, beside
        self.wanted = {focus, *(citations.missing(source, one["style"]) if source else ())}
        self.preview = QLabel()
        self.preview.setTextFormat(Qt.TextFormat.RichText)
        self.preview.setWordWrap(True)
        self.preview.setMinimumHeight(56)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.v.addWidget(self.preview)
        self.finish("Save" if source else "Add")
        self.kind.currentIndexChanged.connect(self._kind_changed)
        for box in (self.title, self.doi, *self.boxes.values()):
            box.textChanged.connect(self._typed)
        self.authors.textChanged.connect(self._typed)
        self.resize(560, 0)
        self._kind_changed()
        {"author": self.authors, "title": self.title, **self.boxes}.get(focus, self.title if source else self.doi).setFocus()

    def _kind_changed(self):
        kind = self.kind.currentData()
        more = False
        for field, kinds in FIELDS:
            can = kinds is None or kind in kinds
            # (what every one of its kind has, what's there, and what's missing: the rest is under More Details)
            shows = can and (self.opened or field in ("container", "date") or field in USUAL[kind] or field in self.wanted or bool(self.boxes[field].text()))
            more |= can and not shows
            self.form.setRowVisible(self.boxes[field], shows)
        doi = self.opened or self.source is None or kind == "journal" or bool(self.doi.text())
        self.form.setRowVisible(self.doi_row, doi)
        self.form.setRowVisible(self.details, more or not doi)
        self.form.labelForField(self.boxes["container"]).setText({"news": "Newspaper", "journal": "Journal", "chapter": "Book", "entry": "Found in"}.get(kind, "Site"))
        self._typed()
        self.adjustSize()

    def show_details(self):
        self.opened = True
        self._kind_changed()

    def values(self) -> dict:
        typed = {field: box.text() for field, box in self.boxes.items()}
        return {**typed, "kind": self.kind.currentData(), "title": self.title.text(), "authors": names_from(self.authors.toPlainText()),
                "doi": doi_in(self.doi.text()), "date": date(typed["date"]),
                "editors": people(typed["editors"])}

    def _typed(self):
        self.say("")
        source = {**(self.source or {"id": "new"}), **clean({**(self.source or {}), **self.values()})}
        listed = [source if s["id"] == source["id"] else s for s in self.one["sources"]]
        self.preview.setText(shown(citations.entry(source, self.one["style"], listed if self.source else [*listed, source], self.one["assignment"]["access"])))
        allow(self.look, source["doi"], "Type its DOI first: 10. and what comes after")

    def look_up(self):
        doi = doi_in(self.doi.text())
        if not doi:
            return
        self.look.setEnabled(False)
        self.look.setText("Looking…")

        def got(found, wrong):
            if sip.isdeleted(self):
                return
            self.look.setText("Look Up")
            self.look.setEnabled(True)
            if found is None:
                self.say(wrong)
            else:
                self.fill(found)
        self.feature.look_up(doi, got)

    def fill(self, found):
        """What was found, in the boxes (what it doesn't say stays as it was): nothing's kept till you press Save."""
        self.kind.setCurrentIndex(self.kind.findData(found["kind"]))
        if found["authors"]:
            self.authors.setPlainText(names_text(found["authors"]))
        if found["title"]:
            self.title.setText(found["title"])
        for field, box in self.boxes.items():
            if found[field]:
                box.setText(_in_box(found, field))
        self._kind_changed()  # (what's filled in shows)
        self.say("Filled in from doi.org. Look it over before you save it." if self._is_it(found) else
                 "doi.org says that DOI is another work's: its title isn't at the start of this PDF. Check it before you save.")

    def _is_it(self, found) -> bool:
        """Whether what a PDF's DOI turned out to be is what the PDF is (the first DOI in it may be one it cites)."""
        article = self.store.article(self.one, self.source) if self.source and self.source["leaves"] else None
        if article is None:
            return True
        from .constellation_helper import words_of
        start = set(re.findall(r"\w+", words_of(article)[:4000].lower()))
        title = [w for w in re.findall(r"\w+", found["title"].lower()) if len(w) > 3]
        return not title or sum(w in start for w in title) >= 0.7 * len(title)

    def save(self):
        values, typed = self.values(), " ".join(self.boxes["date"].text().split())
        if not values["title"].strip():
            self.say("Give it a title first")
            self.title.setFocus()
            return
        if typed and (not values["date"] or len(values["date"]) == 1 and not re.fullmatch(r"\d{4}", typed)):
            self.say("Type the date as 2026-12-23, March 2019 or 2019")
            self.boxes["date"].setFocus()
            return
        if self.doi.text().strip() and not values["doi"]:
            self.say("That isn't a DOI: they start with 10. and have a / in them")
            self.doi.setFocus()
            return
        if values["url"].strip() and "://" not in values["url"]:
            values["url"] = f"https://{values['url'].strip()}"
        if self.store.get(self.one["id"]) is not self.one:
            self.say("This Constellation was deleted")
            return
        if self.source is None:
            source, fresh = self.store.add(self.one, values)
            if fresh:
                source["edited"] = [f for f, v in clean(values).items() if v]
                self.store.save(self.one)
            else:
                self.feature.window.toast("That one's already here")
        else:
            self.store.edit(self.one, self.source, values)
        self.close()


class QuoteForm(_Form):
    """Words typed from a source that's on paper, with the page they're on."""

    def __init__(self, feature, one, source):
        super().__init__(feature, "Quotation")
        self.store, self.one, self.source, self.kept = feature.store, one, source, 0
        self.v.insertWidget(0, _label(source["title"] or source["file"] or source["url"] or "Untitled", "InfoTitle"))
        self.words = QPlainTextEdit()
        self.words.setPlaceholderText("The words, just as they're printed")
        self.words.setAccessibleName("Quotation")
        self.words.setTabChangesFocus(True)
        self.words.setMinimumHeight(130)
        self.v.insertWidget(1, self.words)
        self.where = QLineEdit()
        self.where.setPlaceholderText("12 or 12-13")
        self.where.setMaxLength(40)
        self.form.addRow("Page", self.where)
        self.where.setAccessibleName("Page")
        photo = _button("Read a Photo of the Page…", self.from_photo, "Link", "Fill it in from a photo of the page")
        photo.setAutoDefault(False)
        photo.setStyleSheet(f"color: {feature.window.theme.accent_text.name()};")
        photo.setToolTip("Read on this computer. The photo isn't kept or sent anywhere")
        photo.setVisible(page_photo.available())
        self.v.addLayout(_row(photo))
        self.preview = QLabel()
        self.preview.setTextFormat(Qt.TextFormat.RichText)
        self.preview.setWordWrap(True)
        self.v.addWidget(self.preview)
        self.errand = Errand(self)
        self.finish("Add")
        self.another = _button("Add and Type Another", self.add_another)
        self.another.setAutoDefault(False)
        row = self.v.itemAt(self.v.count() - 1).layout()
        row.insertWidget(row.count() - 1, self.another)
        self.words.textChanged.connect(self._typed)
        self.where.textChanged.connect(self._typed)
        self._typed()
        self.resize(520, 0)
        self.words.setFocus()

    def typed(self) -> str:
        """The words, without the marks round them: those are the style's to put."""
        said = self.words.toPlainText().strip()
        for first, last in ("“”", '""'):
            if len(said) > 2 and said[0] == first and said[-1] == last and first not in said[1:-1] and last not in said[1:-1]:
                said = said[1:-1].strip()
        return said

    def _typed(self):
        said = self.typed()
        self.say("")
        self.another.setEnabled(bool(said))
        paragraphs = citations.quotation(self.source, {"text": said, "where": self.where.text()}, self.one["style"], self.one["sources"])[0] if 0 < len(said) <= 1500 else []
        self.preview.setText("".join(shown(runs, hanging=False) for runs in paragraphs))
        self.preview.setVisible(bool(paragraphs))

    def from_photo(self):
        path = page_photo.choose(self, "A Photo of the Page")
        if not path:
            return
        self.say("Reading it…")

        def got(said):
            text = page_photo.words(said["lines"])
            if not text:
                self.say("No words could be read in that photo")
                return
            self.words.appendPlainText(text)
            self.say("Keep only the words you're quoting, and check them against the page.")
        self.errand.run(lambda: page_photo.read(path), lambda said: sip.isdeleted(self) or got(said), lambda wrong: sip.isdeleted(self) or self.say(wrong))

    def _kept(self) -> bool:
        said = self.typed()
        if self.store.get(self.one["id"]) is not self.one or self.source not in self.one["sources"]:
            self.say("That source isn't here any more")
        elif not said:
            self.say("Type the words first")
        elif len(said) > constellations.MAX_NOTE:
            self.say(f"That's too long: {constellations.MAX_NOTE:,} letters at most")
        else:
            quote, where = self.store.quote(self.one, self.source, said, self.where.text()), " ".join(self.where.text().split())
            if where and quote["where"] != where:  # (it was here already, without its page or with another)
                quote["where"] = where
                self.store.save(self.one)
            return True
        return False

    def add_another(self):
        if self._kept():
            self.kept += 1
            self.words.clear()
            self.say(f"{self.kept} added")
            self.words.setFocus()

    def save(self):
        if self.kept and not self.typed() or self._kept():
            self.close()


SHOWN = 6  # (of the books found, or of one's editions)


class BookForm(_Form):
    """A book, found by its title or its ISBN in Open Library."""

    def __init__(self, feature, one):
        super().__init__(feature, "Find a Book")
        self.one, self.busy = one, False
        self.found, self.which, self.shown = [], None, []
        self.typed = QLineEdit()
        self.typed.setPlaceholderText("Its title and author, or the ISBN by its barcode")
        self.typed.setAccessibleName("Title or ISBN")
        self.typed.setMaxLength(300)
        self.typed.textEdited.connect(lambda _text: self.say(""))
        self.v.insertWidget(0, self.typed)
        self.v.insertWidget(1, _label("Looked up in Open Library, a free catalog, which is sent only what you type here.", "Hint"))
        self.some = QVBoxLayout()
        self.some.setSpacing(6)
        self.v.addLayout(self.some)
        by_hand = _button("Type It In Instead…", self.by_hand, "Link", "Type its details in yourself")
        by_hand.setAutoDefault(False)
        by_hand.setStyleSheet(f"color: {feature.window.theme.accent_text.name()};")
        photo = _button("Read a Photo of Its Barcode…", self.from_photo, "Link", "Find it from a photo of its barcode")
        photo.setAutoDefault(False)
        photo.setStyleSheet(by_hand.styleSheet())
        photo.setVisible(page_photo.available())
        self.v.addLayout(_row(by_hand, photo))
        self.errand = Errand(self)
        self.finish("Find")
        self.resize(520, 0)
        self.typed.setFocus()

    def by_hand(self):
        self.close()
        self.feature._show(SourceForm(self.feature, self.one, None))

    def from_photo(self):
        path = page_photo.choose(self, "A Photo of Its Barcode")
        if not path:
            return
        self.say("Reading it…")

        def got(said):
            found = next(filter(None, map(open_library.isbn_in, said["codes"])), "")
            if found:
                self.typed.setText(found)
                self.save()
            else:
                self.say("There's no book's barcode in that photo. Its number starts with 978 or 979")
        self.errand.run(lambda: page_photo.read(path), lambda said: sip.isdeleted(self) or got(said), lambda wrong: sip.isdeleted(self) or self.say(wrong))

    def closeEvent(self, event):
        self.feature.books.stop()
        super().closeEvent(event)

    def _clear(self):
        while (item := self.some.takeAt(0)) is not None:
            item.widget().hide()
            item.widget().deleteLater()

    def save(self):
        if self.which is not None and not sip.isdeleted(self.which) and self.focusWidget() is self.which:  # (Return, in the box that finds an edition)
            if len(self.shown) == 1:
                self.add(self.shown[0])
            else:
                self.say("Click the one you have" if self.shown else "None like that here")
            return
        typed = " ".join(self.typed.text().split())
        if not typed:
            self.say("Type its title or ISBN first")
            return
        self._clear()
        self.say("Looking…")
        self.save_btn.setEnabled(False)
        if isbn := open_library.isbn_in(typed):
            self.feature.books.isbn(isbn, lambda book, wrong: self._came([book] if book else [], wrong))
        else:
            self.feature.books.search(typed, self._came)

    def _came(self, some, wrong):
        if sip.isdeleted(self):
            return
        self.save_btn.setEnabled(True)
        self.say(wrong)
        self.found = some
        if some:
            self.some.addWidget(_label("Click the one you have.", "Hint"))
        for book in some[:SHOWN]:
            who = ", ".join(citations.family(a) if a.get("literal") else f"{a.get('given', '')} {a['family']}".strip() for a in citations.people(book)[:2])
            several = f"{book['count']} editions" if book.get("count", 0) > 1 else ""
            self._choice(book, [who, *([several] if several else [book["publisher"], self._year(book)])], self.choose)
        self.fit()

    @staticmethod
    def _year(book) -> str:
        return str(book["date"][0]) if book["date"] else ""

    def _choice(self, book, about, action, called=""):
        said = " · ".join(filter(None, about))
        button = Choice(self.feature.window.theme, "" if called else "ph.book", called or line(book["title"], 90), line(said, 90) or ("" if called else "No details"))
        button.setCheckable(False)
        button.clicked.connect(lambda _on=False: action(book))
        self.some.addWidget(button)

    def choose(self, book):
        """One the search gave: added, or, if it's been printed more than once, which one have you got? (Its citation says.)"""
        if book.get("count", 0) < 2:
            self.add(book)
            return
        self._clear()
        self.say("Looking…")
        self.save_btn.setEnabled(False)
        self.feature.books.editions(book, lambda some, wrong: self._editions(book, some, wrong))

    def _editions(self, book, some, wrong):
        if sip.isdeleted(self):
            return
        self.save_btn.setEnabled(True)
        if len(some) < 2 and not wrong:
            self.add(some[0] if some else book)
            return
        self.say(wrong)
        self.found = some or [book]
        self.some.addWidget(_label("Which one do you have? Its year and publisher are on the back of its title page.", "Hint"))
        self.which = QLineEdit()
        self.which.setPlaceholderText("Its year or publisher")
        self.which.setAccessibleName("Year or publisher")
        self.which.textChanged.connect(lambda _text: self._narrow(book))
        self.which.setVisible(len(self.found) > SHOWN)
        self.some.addWidget(self.which)
        self._narrow(book)
        (self.which if len(self.found) > SHOWN else self.typed).setFocus()

    def _narrow(self, book):
        """The editions that have what's typed in them."""
        while self.some.count() > 2:
            widget = self.some.takeAt(2).widget()
            widget.hide()
            widget.deleteLater()
        words = self.which.text().casefold().split()
        about = lambda b: [b["publisher"], self._year(b), f"{citations.ordinal(b['edition'])} edition" if b["edition"] else ""]  # noqa: E731
        some = [b for b in self.found if all(w in " ".join([b["title"], *about(b)]).casefold() for w in words)]
        self.shown = some
        for each in some[:SHOWN]:
            self._choice(each, [about(each)[2], each["title"] if each["title"].casefold() != book["title"].casefold() else ""], self.add,
                         " · ".join(filter(None, about(each)[:2])))
        if len(some) > SHOWN:
            self.some.addWidget(_label(f"and {len(some) - SHOWN} more. Type its year or publisher to find it", "Hint"))
        elif not some:
            self.some.addWidget(_label("None like that here. You can add it anyway, and change its year and publisher after", "Hint"))
        unsure = _button("It's None of These", lambda: self.add({**book, "publisher": "", "date": []}), "Link", "Add it without a year or publisher")
        unsure.setAutoDefault(False)
        unsure.setToolTip("Adds it with no year or publisher, to fill in from the book")
        unsure.setStyleSheet(f"color: {self.feature.window.theme.accent_text.name()};")
        self.some.addWidget(unsure, 0, Qt.AlignmentFlag.AlignLeft)
        self.fit()

    def add(self, book):
        self.close()
        self.feature.add_found(self.one, book)

# The slides on a presentation's page (slides.py): all of them small in a strip, the one you're on, and what it says to type in
# under it. Made one by one, from an outline, or by Claude from an outline and your sources. Shown (slides_show.py), or saved as a
# PowerPoint file or a PDF.

from PyQt6 import sip
from PyQt6.QtCore import QObject, QRectF, QSize, QSizeF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QKeySequence, QPainter, QPen, QPixmap, QShortcut, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import QBoxLayout, QFrame, QHBoxLayout, QLineEdit, QPlainTextEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from . import constellation_helper as helper
from . import constellations, documents, slide_view, slides
from .ai import page_block
from .constellation_pdf import put, save_as
from .shortcuts import for_here
from .source_details import line
from .theme import quiet_scrollbars

THUMB, GAP = QSize(144, 81), 10
BESIDE = 620  # (px: narrower, what a slide says is under it, not beside it)
ASKS = {"points": ("What this slide says, in a line", "A point on each line. Start one with two spaces to put it under the one above"), "title": ("What it's called", "Who's giving it, and when"),
        "line": ("One thing to remember", "A few words under it, if it needs them"), "quote": ("Who said it", "What they said"), "picture": ("What the picture shows", "")}
MOST_BRIEF = 24_000  # (letters of an outline sent to Claude)


class Maker(QObject):
    """Claude, writing slides: the feature's, so it goes on whatever its page is doing."""
    moved = pyqtSignal()

    def __init__(self, feature, its_id):
        super().__init__(feature.window)
        self.feature, self.store, self.id, self.request = feature, feature.store, its_id, None

    def can(self) -> bool:
        return self.feature.window.assistant() is not None and self.store.get(self.id) is not None

    def make(self, brief=""):
        one, asks = self.store.get(self.id), self.feature.helper(self.id)
        if self.request is not None or not self.can():
            return
        allowed = asks.sources()
        texts = {s["id"]: helper.words_of(article) for s in allowed if (article := self.store.article(one, s))}
        brief = brief.strip()[:MOST_BRIEF]
        how = ("Follow their outline below: its order, its facts and its numbers." if brief else "They've given no outline: add what's missing from their slides below, and don't repeat those." if one["slides"]
               else "They've given no outline: work from what they say it's for, and their sources.")
        claude, ai = self.feature.window.feature("claude"), self.feature.window.assistant()
        text, tags = helper.prompt(one, allowed, texts, slides.ASK.format(how=how), final=True, room=helper.ROOM if claude is None or ai is claude.claude else helper.SMALL_ROOM,
                                   more=(page_block("Their outline", "", brief),) if brief else ())
        request = self.request = ai.ask(text)

        def finished(said):
            if self.request is not request:
                return
            self.request = None
            if self.store.get(self.id) is one:
                some, _before = slides.read(said, tags)
                if some:
                    self.feature.add_slides(one, some, "Look them over: Claude can be wrong")
                else:
                    self.feature.window.toast("There were no slides in the answer. Try again, or give it an outline")
            self.moved.emit()

        def failed(why):
            if self.request is request:
                self.request = None
                self.feature.window.toast(why)
                self.moved.emit()
        request.finished.connect(finished)
        request.failed.connect(failed)
        self.moved.emit()

    def stop(self):
        request, self.request = self.request, None
        if request is not None:
            request.cancel()
            self.moved.emit()


class Strip(QWidget):
    """All of them, small. Drag one to move it."""
    chose = pyqtSignal(int)
    dropped = pyqtSignal(int, int)  # (which, to before which)

    def __init__(self, deck, theme, at):
        super().__init__()
        self.deck, self.at, self.accent, self.ink = deck, at, theme.accent_text, theme.panel_text
        self.small, self.fits = {}, None  # ({id: its picture}; those that say what's being looked for)
        self.pressed, self.to = None, -1  # (where it's being dragged)
        self.setFixedSize(max(1, len(deck) * (THUMB.width() + GAP) + 6), THUMB.height() + 30)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setProperty("own_focus", True)
        self.setAccessibleName("Slides")
        self._say()

    def _say(self):
        slide = self.deck.slides[self.at] if self.at < len(self.deck) else None
        self.setAccessibleDescription(f"Slide {self.at + 1} of {len(self.deck)}: {slide['title'] or 'no title'}. The arrow keys go from one to another." if slide else "No slides")

    def renew(self, its_id):
        self.small.pop(its_id, None)
        self.update()

    def room(self, i) -> QRectF:
        return QRectF(3 + i * (THUMB.width() + GAP), 3, THUMB.width(), THUMB.height())

    def _picture(self, i) -> QPixmap:
        slide = self.deck.slides[i]
        if slide["id"] not in self.small:
            sharp = self.devicePixelRatioF()
            made = QPixmap((THUMB * sharp).expandedTo(QSize(1, 1)))
            made.setDevicePixelRatio(sharp)
            p = QPainter(made)
            self.deck.paint(p, i, QRectF(0, 0, THUMB.width(), THUMB.height()))
            p.end()
            self.small[slide["id"]] = made
        return self.small[slide["id"]]

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i in range(len(self.deck)):
            room = self.room(i)
            if not room.adjusted(-4, 0, 4, 30).intersects(QRectF(event.rect())):
                continue
            p.setOpacity(1.0 if self.fits is None or self.deck.slides[i]["id"] in self.fits else 0.25)
            p.drawPixmap(room.topLeft(), self._picture(i))
            p.setBrush(Qt.BrushStyle.NoBrush)
            edge = QColor(self.accent if i == self.at else self.ink)
            edge.setAlphaF(1.0 if i == self.at else 0.18)
            p.setPen(QPen(edge, 2.5 if i == self.at else 1))
            p.drawRect(room.adjusted(-1, -1, 1, 1) if i == self.at else room)
            words = QColor(self.accent if i == self.at else self.ink)
            words.setAlphaF(1.0 if i == self.at else 0.6)
            p.setPen(words)
            p.setFont(slide_view.font(12))
            p.drawText(QRectF(room.x(), room.bottom() + 4, room.width(), 18), Qt.AlignmentFlag.AlignCenter, str(i + 1))
        p.setOpacity(1)
        if self.to >= 0:
            x = self.room(self.to).x() - GAP / 2 - 1
            p.fillRect(QRectF(x, 0, 3, THUMB.height() + 6), self.accent)

    def at_point(self, x) -> int:
        return min(max(int((x - 3) // (THUMB.width() + GAP)), 0), len(self.deck) - 1)

    def choose(self, i):
        i = min(max(i, 0), len(self.deck) - 1)
        if i != self.at and i >= 0:
            self.at = i
            self._say()
            self.update()
            self.chose.emit(i)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and len(self.deck):
            i = self.at_point(event.position().x())
            self.pressed = (i, event.position().x())
            self.choose(i)

    def mouseMoveEvent(self, event):
        x = event.position().x()
        if self.pressed is None or self.pressed[0] >= self.deck.own or self.to < 0 and abs(x - self.pressed[1]) < 8:
            return
        self.to = min(max(round((x - 3) / (THUMB.width() + GAP)), 0), self.deck.own)
        self.update()

    def mouseReleaseEvent(self, _event):
        pressed, to, self.pressed, self.to = self.pressed, self.to, None, -1
        self.update()
        if pressed is not None and to >= 0 and to not in (pressed[0], pressed[0] + 1):
            self.dropped.emit(pressed[0], to)

    def keyPressEvent(self, event):
        way = {Qt.Key.Key_Left: -1, Qt.Key.Key_Up: -1, Qt.Key.Key_Right: 1, Qt.Key.Key_Down: 1}.get(event.key())
        if way and event.modifiers() & Qt.KeyboardModifier.AltModifier:
            if self.at < self.deck.own and 0 <= self.at + way < self.deck.own:
                self.dropped.emit(self.at, self.at + (2 if way > 0 else -1))
        elif way:
            self.choose(self.at + way)
        elif event.key() in (Qt.Key.Key_Home, Qt.Key.Key_End):
            self.choose(0 if event.key() == Qt.Key.Key_Home else len(self.deck) - 1)
        else:
            super().keyPressEvent(event)


class Big(QWidget):
    """The one you're on."""

    def __init__(self, view):
        super().__init__()
        self.view = view
        self.setMinimumWidth(160)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setFixedHeight(round(self.width() * slide_view.TALL / slide_view.WIDE))  # (never a width: the page couldn't get narrower)

    def paintEvent(self, _event):
        deck, at = self.view.deck, self.view.at
        if at < len(deck):
            deck.paint(QPainter(self), at, slide_view.fitted(QSizeF(slide_view.WIDE, slide_view.TALL), QRectF(self.rect())))


class Marks(QSyntaxHighlighter):
    """**Bold** and *italic* words look it where they're typed too, and their stars step back."""

    def __init__(self, box, dim):
        super().__init__(box.document())
        self.dim = QTextCharFormat()
        self.dim.setForeground(dim)

    def highlightBlock(self, text):
        long = lambda some: len(some.encode("utf-16-le", "surrogatepass")) // 2  # noqa: E731 (as Qt counts)
        for found in slides._MARKED.finditer(text):
            how, stars = QTextCharFormat(), len(found[1])
            if stars > 1:
                how.setFontWeight(QFont.Weight.Bold)
            if stars != 2:
                how.setFontItalic(True)
            at, said = long(text[:found.start()]), long(found[2])
            self.setFormat(at, stars, self.dim)
            self.setFormat(at + stars, said, how)
            self.setFormat(at + stars + said, stars, self.dim)


def starred(text, stars) -> str:
    """Each line of it with that many more stars round its words, or, if they all have them, without."""
    rows = [slides._BULLET.match(row) for row in text.split("\n")]
    has = lambda said: len(said) - len(said.lstrip("*")) if len(said) > 2 and said.startswith("*") and len(slides.marks(said)) == 1 else 0  # noqa: E731
    some = [r["said"].rstrip() for r in rows if r["said"].strip()]
    off = bool(some) and all(has(said) & stars for said in some)

    def one(row):
        said = row["said"].rstrip()
        if not said:
            return row[0]
        now = has(said)
        want = now - stars if off else now | stars
        return row[0][:row.start("said")] + "*" * want + said[now:len(said) - now] + "*" * want + row["said"][len(said):]
    return "\n".join(one(row) for row in rows)


class SlidesView(QWidget):
    def __init__(self, page, one, maker):
        super().__init__()
        from .constellation_page import _button, _label, _row
        self.page, self.one, self.store, self.feature, self.maker = page, one, page.store, page.feature, maker
        self.deck = slide_view.Deck(self.store, one)
        self.at = max(0, next((i for i, s in enumerate(self.deck.slides) if s["id"] == page.slide), 0))
        self.strip = self.big = self.title = self.body = self.notes = None
        self._keep, self._filling = QTimer(self, singleShot=True, interval=500, timeout=self.flush), False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        some, busy = bool(self.deck.own), maker.request is not None
        name = self.feature.helper(one["id"]).name()
        self.present = _button("Present", self.show_it, "Primary", "Show the slides full screen")
        self.present.setToolTip("Full screen, from the slide you're on. With a second screen, your notes are on this one")
        self.rehearse = _button("Rehearse", lambda: self.show_it(True), says="Practice with your notes and a clock, in a window")
        self.rehearse.setToolTip("Your notes, the next slide and a clock, in a window")
        self.add = _button("Add a Slide", self.add_one)
        self.start = _button("From an Outline…", lambda: self.feature.outline(one), "" if some else "Primary", "Make slides from an outline")
        self.looks = _button(f"Look: {slides.LOOKS[one['look'] if one['look'] in slides.LOOKS else slides.FIRST][0]} ▾", lambda: page.pop(self.looks, self.fill_looks), says="Choose how the slides look")
        self.face = _button(f"{one['face']} ▾", lambda: page.pop(self.face, self.fill_faces), says="Choose the slides' font")
        self.saves = _button("Save ▾", lambda: page.pop(self.saves, self.fill_saves), says="Save the slides as PowerPoint or PDF")
        v.addLayout(_row(self.present, self.rehearse, self.add, self.start, self.looks, self.face, self.saves) if some else _row(self.start, self.add))
        if not some:
            self.add.setText("Start with a Blank Slide")
            for button in (self.present, self.rehearse, self.looks, self.face, self.saves):
                button.setParent(self)
                button.hide()
        if busy:
            v.addLayout(_row(_label(f"{name} is writing slides…", "Hint", wrap=False), _button("Stop", maker.stop, "Link", "Stop writing slides")))
        maker.moved.connect(page._soon.start)
        if not some:
            v.addWidget(_label("Paste an outline, and each part of it becomes a slide. Or start with one, and type.", "Hint"))
            return
        page._finder(v, one, "Find a slide", self.deck.own)
        self.strip = Strip(self.deck, page.browser.theme, self.at)
        self.strip.chose.connect(self._chose)
        self.strip.dropped.connect(self._dropped)
        self.around = quiet_scrollbars(QScrollArea())
        self.around.setFrameShape(QFrame.Shape.NoFrame)
        self.around.setWidget(self.strip)
        self.around.setFixedHeight(self.strip.height() + 12)
        self.around.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.around.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for behind in (self.strip, self.around.viewport()):
            behind.setAutoFillBackground(False)
        v.addWidget(self.around)
        self.sources_say = _label("Eclipse makes this one from the sources your slides cite. To change it, change what they cite.", "Hint")
        self.edits, self.said, self.tools = QWidget(), QWidget(), QWidget()
        tools = QVBoxLayout(self.tools)
        tools.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.tools)
        self.beside = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.beside.setSpacing(14)
        self.big = Big(self)
        self.beside.addWidget(self.big, 3, Qt.AlignmentFlag.AlignTop)
        self.beside.addWidget(self.said, 2)
        v.addLayout(self.beside)
        v.addWidget(self.sources_say)
        v.addWidget(self.edits)
        beside = QVBoxLayout(self.said)
        beside.setContentsMargins(0, 0, 0, 0)
        beside.setSpacing(8)
        e = QVBoxLayout(self.edits)
        e.setContentsMargins(0, 0, 0, 0)
        e.setSpacing(10)
        kinds = QFrame()
        kinds.setObjectName("Segments")
        across = QHBoxLayout(kinds)
        across.setContentsMargins(3, 3, 3, 3)
        across.setSpacing(2)
        self.kinds = {}
        for kind, called in slides.LAYOUTS.items():
            button = self.kinds[kind] = _button(called, lambda k=kind: self.set_layout(k), "Segment", f"Lay it out as: {called}")
            button.setCheckable(True)
            across.addWidget(button)
        self.picture = _button("Picture ▾", lambda: page.pop(self.picture, self.fill_pictures), says="Put a picture on this slide")
        self.cite = _button("Cite ▾", lambda: page.pop(self.cite, self.fill_cites), says="Say which sources this slide uses")
        self.more = _button("•••", lambda: page.pop(self.more, self.fill_more), says="More for this slide")
        tools.setSpacing(8)
        tools.addLayout(_row(kinds, self.picture, self.cite, self.more))
        pops = lambda name, called, fill, says: _button(f"{called} ▾", lambda: page.pop(getattr(self, name), fill), says=says)  # noqa: E731
        self.title_size = pops("title_size", "Title", lambda menu: self.fill_sizes(menu, "title"), "Size of the title")
        self.text_size = pops("text_size", "Text", lambda menu: self.fill_sizes(menu, "text"), "Size of the text")
        self.align = pops("align", "Left", self.fill_aligns, "Line it up")
        self.spaced = pops("spaced", "Spacing", self.fill_spacing, "Space between lines")
        self.bullets = pops("bullets", "Bullets", self.fill_bullets, "What's before each point")
        styled = QFrame()
        styled.setObjectName("Segments")
        inside = QHBoxLayout(styled)
        inside.setContentsMargins(3, 3, 3, 3)
        inside.setSpacing(2)
        self.marks = []
        for letter, called, stars in (("B", "Bold", 2), ("I", "Italic", 1)):
            button = _button(letter, lambda n=stars: self.mark(n), "Segment", called)
            button.setToolTip(for_here(f"{called}: the words selected, or the one you're in (⌘{letter})"))
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # (clicked, you're still in what you're typing)
            look = button.font()
            look.setBold(stars == 2)
            look.setItalic(stars == 1)
            button.setFont(look)
            inside.addWidget(button)
            self.marks.append(button)
        self.every = _button("Use on Every Slide", self.use_on_all, "Link", "Give every slide this one's sizes, spacing and bullets")
        self.every.setStyleSheet(f"color: {page.browser.theme.accent_text.name()};")
        tools.addLayout(_row(self.title_size, self.text_size, styled, self.align, self.spaced, self.bullets, self.every))
        self.title = QLineEdit()
        self.title.setMaxLength(slides.LONG_TITLE)
        self.title.setAccessibleName("Title")
        self.body, self.notes = QPlainTextEdit(), QPlainTextEdit()
        dim = QColor(page.browser.theme.panel_text)
        dim.setAlphaF(0.4)
        self.shown_marks = Marks(self.body, dim)
        for keys, stars in (("Ctrl+B", 2), ("Ctrl+I", 1)):
            shortcut = QShortcut(QKeySequence(keys), self.body)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(lambda n=stars: self.mark(n))
        self.crowded = _label("", "Hint")
        beside.addWidget(self.title)
        beside.addWidget(self.body, 1)
        e.addWidget(self.crowded)
        e.addWidget(_label("What to say", "InfoTitle"))
        e.addWidget(self.notes)
        self.long = _label("", "Hint")
        e.addWidget(self.long)
        for box, called in ((self.body, "What's on it"), (self.notes, "What to say")):
            box.setAccessibleName(called)
            box.setTabChangesFocus(True)
        self.body.setMinimumHeight(120)
        self.notes.setFixedHeight(96)
        self.notes.setPlaceholderText("Only you see this while you present")
        self._fill()
        self.title.textEdited.connect(self._typed)
        self.body.textChanged.connect(self._typed)
        self.notes.textChanged.connect(self._typed)
        if page.slide_typing is not None:
            which, spot = page.slide_typing
            page.slide_typing = None
            QTimer.singleShot(0, lambda: sip.isdeleted(self) or self._back_to(which, spot))
        QTimer.singleShot(0, lambda: sip.isdeleted(self) or self._see())

    # --- The one you're on -----------------------------------------------------------------------------------------

    @property
    def slide(self) -> dict | None:
        return self.deck.slides[self.at] if self.at < self.deck.own else None

    def _fill(self):
        slide = self.slide
        self._filling = True
        for part in (self.edits, self.said, self.tools):
            part.setVisible(slide is not None)
        self._fit()
        self.sources_say.setVisible(slide is None)
        if slide is not None:
            for kind, button in self.kinds.items():
                button.setChecked(kind == slide["layout"])
            asks = ASKS[slide["layout"]]
            self.title.setText(slide["title"])
            self.title.setCursorPosition(0)  # (longer than its box: its start, not its end)
            self.title.setPlaceholderText(asks[0])
            self.body.setPlainText(slide["body"])
            self.body.setPlaceholderText(asks[1])
            self.body.setVisible(bool(asks[1]))
            self.notes.setPlainText(slide["notes"])
            count = len([i for i in slide["cites"] if self.store.source(self.one, i) is not None])
            self.cite.setText(f"Cite{f' ({count})' if count else ''} ▾")
            self.cite.setVisible(bool(self.one["sources"]))
            how = self.how()
            self.align.setText(f"{slides.ALIGNS[how['align']]} ▾")
            self.bullets.setVisible(slide["layout"] == "points")
            for part in (self.text_size, *self.marks):
                part.setVisible(bool(asks[1]))
            self.every.setVisible(bool(slide["as"]) and self.deck.own > 1)
            self._say()
        self._filling = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        """What it says beside it, or under it where it's narrow."""
        if self.big is None:
            return
        self.beside.setDirection(QBoxLayout.Direction.LeftToRight if self.width() >= BESIDE else QBoxLayout.Direction.TopToBottom)
        self.big.setMaximumWidth(640)

    def _say(self):
        slide = self.slide
        pictured = self.deck.picture(slide) is not None
        words = {what: some for _x, _y, some, what in slide_view.laid(slide, pictured, self.deck.face)}
        for button, called, what in ((self.title_size, "Title", "title"), (self.text_size, "Text", "body")):
            button.setText(f"{called} {round(words[what].points())} ▾" if what in words and not words[what].empty else f"{called} ▾")
        crowded = "" if slide_view.readable(slide, pictured, self.deck.face) else "That's a lot for one slide: people at the back won't be able to read it. Some of it could go in what you say." \
            if any(not some.empty and (not some.fits or some.scale < 1) for some in words.values()) else "That's small: people at the back won't be able to read it. 20 or more is easier."
        if slide["picture"] and slide_view.shows_picture(slide) and not pictured:
            crowded = "Its picture isn't on this computer."
        elif slide["layout"] == "picture" and not slide["picture"]:
            crowded = "Choose its picture under Picture, or drag one onto the page."
        self.crowded.setText(crowded)
        self.crowded.setVisible(bool(crowded))
        every = slides.minutes_words(self.deck.slides)
        self.long.setText(f"All of it takes {every} to say." if every else "")
        self.long.setVisible(bool(every))

    def _typed(self, *_text):
        slide = self.slide
        if self._filling or slide is None:
            return
        slide.update({k: val for k, val in slides.checked({**slide, "title": self.title.text(), "body": self.body.toPlainText(), "notes": self.notes.toPlainText()}).items()
                      if k in ("title", "body", "notes")})
        self.big.update()
        self.strip.renew(slide["id"])
        self._say()
        self.feature.typed_slides[self.one["id"]] = self.one
        self._keep.start()

    def flush(self):
        """What's typed is kept, without the page being made again under you."""
        self._keep.stop()
        if self.feature.typed_slides.pop(self.one["id"], None) is self.one and self.store.get(self.one["id"]) is self.one:
            self.page.holding = True
            try:
                self.store.save(self.one)
            finally:
                self.page.holding = False
            if not sip.isdeleted(self.page.progress):
                self.page.progress.setText(constellations.progress(self.one))

    def hideEvent(self, event):
        super().hideEvent(event)
        self.flush()

    def typing(self):
        """(which box you're in, where in it), for when the page is made again."""
        for which in ("title", "body", "notes"):
            box = getattr(self, which)
            if box is not None and self.page._typing_in(box):
                return which, box.cursorPosition() if which == "title" else box.textCursor().position()
        return ("strip", 0) if self.strip is not None and self.page._typing_in(self.strip) else None

    def _back_to(self, which, spot):
        box = getattr(self, which)
        box.setFocus()
        if which == "title":
            box.setCursorPosition(spot)
        elif which in ("body", "notes"):
            cursor = box.textCursor()
            cursor.setPosition(min(spot, len(box.toPlainText())))
            box.setTextCursor(cursor)

    def _chose(self, i):
        self.flush()
        self.at = i
        self.page.slide = self.deck.slides[i]["id"]
        self._fill()
        self.big.update()
        self._see()

    def find(self, some):
        """Those that say what's being looked for stand out, and it goes to the first of them. (None: all.)"""
        if self.strip is None:
            return
        self.strip.fits = some
        self.strip.update()
        first = next((i for i, s in enumerate(self.deck.slides) if some and s["id"] in some), None)
        if first is not None and self.deck.slides[self.at]["id"] not in some:
            self.strip.choose(first)

    def _see(self):
        room = self.strip.room(self.strip.at)
        self.around.ensureVisible(round(room.center().x()), 0, THUMB.width(), 0)

    def _changed(self, **values):
        """Something but its words: kept at once, and the page made again."""
        self._keep.stop()
        self.slide.update(values)
        self.store.save(self.one)

    def set_layout(self, kind):
        self._changed(layout=kind)

    # --- How it looks ----------------------------------------------------------------------------------------------

    def how(self) -> dict:
        return {**slides.AS_IT_COMES, **self.slide["as"]}

    def set_how(self, **values):
        self.flush()
        self._changed(**{"as": slides.looks({**self.slide["as"], **values})})

    def _choice(self, menu, called, on, action):
        one = menu.addAction(called, action)
        one.setCheckable(True)
        one.setChecked(on)

    def fill_faces(self, menu):
        menu.addAction("For Every Slide").setEnabled(False)
        have = set(QFontDatabase.families())
        for face in slides.FONTS:
            self._choice(menu, face if face in have else f"{face} (not on this computer)", face == self.one["face"], lambda f=face: self._face(f))

    def _face(self, face):
        self.flush()
        self.one["face"] = face
        self.store.save(self.one)

    def fill_sizes(self, menu, which):
        now = self.how()[which]
        self._choice(menu, "As It Comes", not now, lambda: self.set_how(**{which: 0}))
        for size in slides.SIZES[which]:
            self._choice(menu, str(size), size == now, lambda n=size: self.set_how(**{which: n}))

    def fill_aligns(self, menu):
        for align, called in slides.ALIGNS.items():
            self._choice(menu, called, align == self.how()["align"], lambda a=align: self.set_how(align=a))

    def fill_spacing(self, menu):
        for spacing, called in slides.SPACINGS.items():
            self._choice(menu, called, spacing == self.how()["spacing"], lambda n=spacing: self.set_how(spacing=n))

    def fill_bullets(self, menu):
        for kind, called in slides.BULLETS.items():
            self._choice(menu, called, kind == self.how()["bullets"], lambda k=kind: self.set_how(bullets=k))

    def use_on_all(self):
        """This one's look for all of them. (A title page's or a quotation's sizes are its own: they only take the rest.)"""
        self.flush()
        some, kind = self.deck.slides[:self.deck.own], self.slide["layout"]
        before = [(s, s["as"]) for s in some]
        for slide in some:
            new = self.slide["as"] if slide["layout"] == kind else {**{k: v for k, v in slide["as"].items() if k in ("title", "text")},
                                                                    **{k: v for k, v in self.slide["as"].items() if k not in ("title", "text", "align")},
                                                                    **{k: v for k, v in slide["as"].items() if k == "align"}}
            slide["as"] = slides.looks(new)
        self.store.save(self.one)

        def undo():
            for slide, was in before:
                slide["as"] = was
            if self.store.get(self.one["id"]) is self.one:
                self.store.save(self.one)
        self.page.browser.toast("Every slide has this look", undo, "Undo")

    def mark(self, stars):
        """The words selected in what's on it, or the one you're in, bold (2) or italic (1), or not."""
        cursor = self.body.textCursor()
        if not cursor.hasSelection():
            text, at = cursor.block().text(), cursor.positionInBlock()
            there = next((m for m in slides._MARKED.finditer(text) if m.start() <= at <= m.end()), None)
            if there is None:
                cursor.select(QTextCursor.SelectionType.WordUnderCursor)
            else:
                cursor.setPosition(cursor.block().position() + there.start())
                cursor.setPosition(cursor.block().position() + there.end(), QTextCursor.MoveMode.KeepAnchor)
        else:  # (just inside its stars: those go along)
            text, start, end = self.body.toPlainText(), cursor.selectionStart(), cursor.selectionEnd()
            while start and end < len(text) and text[start - 1] == text[end] == "*":
                start, end = start - 1, end + 1
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        text = cursor.selectedText().replace("\u2029", "\n")
        if not text.strip():
            return
        start, new = cursor.selectionStart(), starred(text, stars)
        cursor.insertText(new)
        cursor.setPosition(start)
        cursor.setPosition(start + len(new), QTextCursor.MoveMode.KeepAnchor)
        self.body.setTextCursor(cursor)
        self.body.setFocus()

    # --- All of them ------------------------------------------------------------------------------------------------

    def add_one(self):
        self._keep.stop()
        after = min(self.at, self.deck.own - 1)  # (on the sources at the end: after your last. -1: there are none)
        first = not self.deck.own
        like = self.deck.slides[after]["as"] if after >= 0 and self.deck.slides[after]["layout"] == "points" else {}  # (as the one before it looks)
        added = self.store.add_slides(self.one, [{"layout": "title" if first else "points", "as": like}], after)
        if added:
            self.page.slide, self.page.slide_typing = added[0]["id"], ("title", 0)
            self.page._soon.start()
        else:
            self.page.browser.toast(f"{slides.MOST} slides is the most one can have")

    def _dropped(self, i, to):
        self._keep.stop()
        self.page.slide, self.page.slide_typing = self.deck.slides[i]["id"], ("strip", 0)
        self.store.move_slide(self.one, self.deck.slides[i], to)

    def show_it(self, rehearse=False):
        self.flush()
        self.feature.present(self.one, self.at, rehearse)

    def fill_looks(self, menu):
        for key, (called, *_colors) in slides.LOOKS.items():
            act = menu.addAction(called, lambda k=key: self._look(k))
            act.setCheckable(True)
            act.setChecked(self.deck.look == slides.look({"look": key}))

    def _look(self, key):
        self._keep.stop()
        self.one["look"] = key
        self.store.save(self.one)

    def fill_saves(self, menu):
        self.flush()
        fill_saves(self.feature, menu, self.one)

    def fill_pictures(self, menu):
        act, slide = self.page.browser._act, self.slide
        act(menu, "ph.image", "Choose a Picture…", lambda: self.feature.choose_picture(self.one, slide))
        some = [d for d in self.one["documents"] if documents.ending(d["name"]) in slide_view.PICTURES and self.store.document(self.one, d) is not None]
        if some:
            menu.addSeparator()
        for entry in some[:20]:
            one = menu.addAction(line(entry["name"], 60).replace("&", "&&"), lambda d=entry: self._put(d["id"]))
            one.setCheckable(True)
            one.setChecked(entry["id"] == slide["picture"])
        if slide["picture"]:
            menu.addSeparator()
            act(menu, "ph.x", "Take It Off", lambda: self._put(""))

    def _put(self, its_id):
        self._changed(picture=its_id, **({} if slide_view.shows_picture(self.slide) or not its_id else {"layout": "points"}))

    def fill_cites(self, menu):
        slide = self.slide
        for source in self.one["sources"]:
            one = menu.addAction(line(source["title"] or source["url"] or "Untitled", 60).replace("&", "&&"), lambda s=source: self._cite(s["id"]))
            one.setCheckable(True)
            one.setChecked(source["id"] in slide["cites"])

    def _cite(self, its_id):
        cites = self.slide["cites"]
        self._changed(cites=[c for c in cites if c != its_id] if its_id in cites else [*cites, its_id][-20:])

    def fill_more(self, menu):
        act = self.page.browser._act
        act(menu, "ph.copy", "Duplicate", self._again)
        if self.at:
            act(menu, "ph.arrow-left", "Move Earlier", lambda: self._dropped(self.at, self.at - 1))
        if self.at < self.deck.own - 1:
            act(menu, "ph.arrow-right", "Move Later", lambda: self._dropped(self.at, self.at + 2))
        menu.addSeparator()
        act(menu, "ph.trash", "Remove", self.remove)

    def _again(self):
        self.flush()
        if added := self.store.add_slides(self.one, [self.slide], self.at):
            self.page.slide = added[0]["id"]
            self.page._soon.start()

    def remove(self):
        self._keep.stop()
        slide = self.slide
        beside = self.deck.slides[self.at + 1 if self.at + 1 < self.deck.own else max(0, self.at - 1)]
        self.page.slide = beside["id"]
        undo = self.store.remove_slides(self.one, [slide])
        self.page.browser.toast("Slide removed", undo, "Undo")


def fill_saves(feature, menu, one, what=""):
    """`what`: "Slides ", where it isn't plain what they are."""
    act = feature.window._act
    act(menu, "ph.presentation-chart", f"{what}as PowerPoint…" if what else "Save as PowerPoint…", lambda: save(feature, one, ".pptx"))
    act(menu, "ph.google-logo", f"{what}for Google Slides…" if what else "Save for Google Slides…", lambda: save(feature, one, ".pptx", google=True))
    act(menu, "ph.file-pdf", f"{what}as PDF…" if what else "Save as PDF…", lambda: save(feature, one, ".pdf"))


def save(feature, one, end, google=False):
    save_as(feature.window, "Save Presentation", one["name"], end, {".pptx": "PowerPoint (*.pptx)", ".pdf": "PDF (*.pdf)"}[end], lambda: made(feature.store, one, end),
            "https://docs.google.com/presentation/u/0/" if google else "")


def made(store, one, end) -> bytes:
    from . import pptx
    deck = slide_view.Deck(store, one)
    return pptx.whole(deck) if end == ".pptx" else slide_view.pdf(deck)


def write(store, one, path) -> bool:
    return put(made(store, one, ".pptx" if str(path).lower().endswith(".pptx") else ".pdf"), path)


def OutlineForm(feature, one, given=""):
    from .constellation_page import _button, _Form, _label, _row

    class Outline(_Form):
        def __init__(self):
            super().__init__(feature, "Slides from an Outline")
            self.v.insertWidget(0, _label("Paste an outline: from a Google Doc, Word, or anywhere. “Slide 1: …”, headings, or a gap between parts starts a new slide. "
                                          "What comes after “Notes:” is what you'll say.", "Hint"))
            self.box = QPlainTextEdit(given)
            self.box.setAccessibleName("Your outline")
            self.box.setPlaceholderText("Slide 1: An AI lab for every student\nSpring 2027\n\nSlide 2: Why now\n- Most students use it every week\n- Few were shown how\nNotes: Start with the survey.")
            self.box.setTabChangesFocus(True)
            self.box.setMinimumHeight(QFontMetrics(self.box.font()).lineSpacing() * 14)
            self.v.addWidget(self.box)
            self.says = _label("", "Hint")
            self.v.addWidget(self.says)
            self.maker = feature.slide_maker(one["id"])
            name = feature.helper(one["id"]).name()
            self.claude = _button(f"Have {name} Write Them", self.ask)
            self.claude.setAutoDefault(False)
            self.claude.setVisible(self.maker.can())
            self.sent = _label(f"{name} is sent this and parts of the sources you've kept here, and writes the slides and what to say.", "Hint")
            self.sent.setVisible(self.maker.can())
            self.v.addLayout(_row(self.claude))
            self.v.addWidget(self.sent)
            self.finish("Make Slides")
            self.box.textChanged.connect(self._look)
            self._look()
            self.resize(600, 0)
            self.box.setFocus()

        def _look(self):
            self.found, before = slides.read(self.box.toPlainText()[:200_000])
            count = len(self.found)
            words = [f"That makes {count} slide{'' if count == 1 else 's'}." if count else ""]
            if before:
                words.append(f"What comes before the first (“{line(before, 40)}”) is left out.")
            self.says.setText(" ".join(filter(None, words)))
            self.says.setVisible(bool(count))
            self.save_btn.setEnabled(bool(count)) if hasattr(self, "save_btn") else None
            self.fit()

        def save(self):
            if self.found and feature.store.get(one["id"]) is one:
                feature.add_slides(one, self.found)
            self.close()

        def ask(self):
            if feature.store.get(one["id"]) is one:
                self.maker.make(self.box.toPlainText())
            self.close()
    form = Outline()
    form.save_btn.setEnabled(bool(form.found))
    return form



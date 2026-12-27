# Moons: a live piece of a page, in a tiny window that stays on top: a score, a build's status, a price, a timer.
# Make a Moon (⌘T, the View menu, or right-click a page), click the piece you want, and it's pulled off. Drag it
# anywhere, resize it from an edge, double-click it to open the page. They come back when Eclipse opens: each one's last
# picture at once (moon_looks.py), then its page, one after another.
#
# A Moon isn't a tab: it's in no sidebar, history or ⌃Tab. It's in every Space, or, if you say so, only in one. It's a small record in the settings ("moons"), and
# three parts that know as little as they can of each other:
#
#   - the record    clean_moon(): what every Moon has (id, kind, title, place, width), and `what`, its kind's own
#   - its window    MoonWindow: moving, resizing, its controls and menu. It knows nothing of what's in it
#   - its kind      a Kind (moon_kinds.py): what's in it. PagePiece, a piece of a web page, was the first; the ones
#                   in moon_native.py (a status page, GitHub checks, weather, a timer, a clock, the next eclipse) have no page in them
#
# A page a native one knows (NATIVE's offers()) is offered as that too: in ⌘T, its right-click menu, once you've picked
# a piece of it, and in the menu of a Moon made of one.
#
# So another kind (a download, a note) is a Kind of its own added to KINDS, and another place for them is another holder
# of a Kind's widget, in MoonWindow's stead: moon_cards.py is one, for the hidden ones on the start page.

import re
import secrets
import sys
import time
from datetime import datetime, timezone

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QLineF, QObject, QPoint, QPointF, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QToolButton, QWidget

from . import icons, macos, motion, prompts, screens
from .features import Feature
from .moon_cards import PART, HiddenMoons, MoonCard, about, called
from .mini_player import Grip
from .moon_kinds import KINDS as PAGE_KINDS
from .moon_kinds import WHERE, PagePiece
from .moon_numbers import STRIP, Numbers, Trail
from .moon_pick import PICK_HELD, PICK_OVER, PICKED, PickCard, held_piece, pick_script, picked_piece
from . import eclipse_days, moon_names, moon_native, moon_offer, moon_rules
from .moon_alerts import ROOM_FOR_IT, Alerts, Mark
from .moon_glances import Glances
from .moon_looks import Looks
from .moon_native import NATIVE as ASKED, PAD, WIDE, typed_moon
from .page_menu import menu_item
from .start_view import hidden_parts, shown_in
from .moon_script import Script, Written
from .moon_yours import YOURS, NextEvent
from .theme import stylesheet
from .webview import DEFAULT_PROFILE

SETTING = "moons"
OLD_HIDDEN = "moons_hidden"  # (all of them hidden, before each could be: read once)
NATIVE = {**ASKED, **YOURS, "script": Script}
KINDS = {**PAGE_KINDS, **NATIVE}
MOST = 12  # with a page in them (each takes about a tab's memory)
MOST_NATIVE = 24
WIDEST_FIRST = 360  # a new one's width, at most…
READABLE = 0.7      # …unless that's less of its full size than this (a wide row of small words)
NARROWEST, WIDEST = 90, 1600
OF_SCREEN = 0.6     # how much of the screen's width a new one takes, at most
BAR, SHORT = 30, 76  # its controls' height; and shorter than this, they're only at its end, not over all of it
HANDLE, EDGE = 30, 12  # (how big a corner to resize it by is, and an edge)
SLIM_HANDLE, SLIM_EDGE = 20, 8  # (…of one you click in: they're over what's there to click)
END = 26               # (a short one's ends, all of their height)
TWO_ENDS = 320         # (as wide as this, a short one's controls come to the end you're near)
POINTED_MS = 200         # (how often it's seen where the pointer is, another app being in front)
LINGER, NEAR = 600, 14  # ms its controls stay once you've left it, and for as long as you're this close
PINS = {"all": "Over Every App", "app": "Just in Eclipse", "off": "Not on Top"}
SETTLED_MS = 300      # (in a Space this long, you're there: not swiping past it, or its picture being taken)
TURN_MS = 10_000      # (a page that hasn't come by now: the next one's turn)
STAYS = 5 * 60        # seconds a Moon's page is kept once you've left its Space, for when you're soon back
PIN_SETTING = "moon_pin"  # (a new one's)
CLEAR_SETTING = "moon_clear"  # (whether a new one's see-through)
FADED = 0.4  # (how solid a see-through one is while you aren't pointing at it)
STEP = 1.25  # Bigger, Smaller
MAIN_ROOM = 170  # (as wide as this, its bar has the button it's most used for)
ARROWS = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
NUDGE_FAR = 20
SNAP, APART = 8, 10  # dragged this near a line, it's on it; and how far apart Moons beside each other are
KEYS = "Ctrl+Shift+M"
SHORTEST = 40
TALLEST = 0.7  # of the screen
TYPED = {"timer": "ph.timer", "weather": "ph.cloud-sun", "clock": "ph.clock", "note": "ph.note-pencil",
         "countdown": "ph.calendar-check"}  # (in ⌘T, with what comes after it)
HINTS = {"timer": "Say how long: timer 10, timer 1h 30m", "weather": "Say where: weather Boston",
         "clock": "Say where: clock Tokyo", "countdown": "Say what and when: countdown Trip Jan 15",
         "note": "Write it here, or right in the Moon"}
DOWNLOADS = re.compile(r"downloads? moon")  # (in ⌘T, and the next)
NEXT_EVENT = re.compile(r"(?:(?:next|calendar) )?event moon|(?:my )?next event|up next(?: moon)?")
ECLIPSE = re.compile(r"(?:(?:when(?:'s| is) )?(?:the )?next )?(?:solar |total )?eclipse(?: moon| countdown)?\??")  # (in ⌘T)
ONE_PART = 220  # (as tall as one part of a status page is, with its days of history)
ASK_AGAIN = 600  # seconds, before a site that had no status to read is asked again
UNSHARED_SETTING = "moon_unshared"  # (left out when you share your screen: macos.keep_out_of_pictures)
AGAIN = (112, 28, 96)  # (the button on one whose piece is gone: how big; and how tall the Moon has to be for it)
PICK_WAIT_S = 30  # (for its page to load, to pick it again on)
ROOM = 180  # (as tall as one with rows gets)
MARGIN, RADIUS, BORDER = 20, 12, 0.22
STYLE = """
#Moon { background: #1c1c1f; border-radius: 12px; }  /* (RADIUS) */
#MoonBar { background: rgba(20, 20, 24, 215); }
#MoonBar[short="true"] { background: rgba(20, 20, 24, 235); border-radius: 8px; }
#MoonBar[drawn="true"] { background: #141418; }  /* (its own title's right under it, and showed through) */
#MoonTitle { color: white; font-size: 11px; font-weight: 600; }
#MoonNote { color: rgba(255, 255, 255, 190); font-size: 12px; background: #1c1c1f; padding: 8px; }
#MoonNote[small="true"] { font-size: 10px; padding: 3px; }
#MoonAgain { background: #7c6cf0; color: white; border: none; border-radius: 8px; font-size: 12px; font-weight: 600; }
#MoonAgain:hover { background: #8b7cf6; }
QToolButton#MoonButton { background: transparent; border: none; border-radius: 6px; padding: 4px; }
QToolButton#MoonButton:hover { background: rgba(255, 255, 255, 40); }
"""


def clean_moon(data) -> dict | None:
    """A Moon as kept (from the settings, which a backup or another version could have written oddly), or None if it
    isn't one this Eclipse knows."""
    if not isinstance(data, dict) or data.get("kind") not in KINDS:
        return None
    what = KINDS[data["kind"]].clean(data.get("what"))
    if what is None:
        return None
    place, width = data.get("place"), data.get("width")
    number = lambda n: isinstance(n, (int, float)) and not isinstance(n, bool) and abs(n) < 1e7  # (nor "not a number")
    rule = moon_rules.clean(data.get("rule")) if KINDS[data["kind"]].RULES else None
    track = moon_rules.clean_track(data.get("track")) if KINDS[data["kind"]].RULES else None
    lost = track is None and rule is not None and rule["when"] in moon_rules.YET  # (the lowest of nothing)
    return {
        "id": data["id"][:40] if isinstance(data.get("id"), str) and data["id"] else secrets.token_hex(6),
        "kind": data["kind"],
        "title": data["title"][:200] if isinstance(data.get("title"), str) else "",
        "name": " ".join(data["name"].split())[:200] if isinstance(data.get("name"), str) else "",  # (yours for it)
        "given": data["given"][:40] if isinstance(data.get("given"), str) else "",  # (a moon's: moon_names.py)
        "place": [int(n) for n in place] if isinstance(place, list) and len(place) == 2 and all(map(number, place))
        else None,
        "width": min(max(int(width), NARROWEST), WIDEST) if number(width) else None,
        "away": data.get("away") is True,  # (hidden: on the start page instead, moon_cards.py)
        "pin": data["pin"] if data.get("pin") in list(PINS) else "all",  # (what it stays on top of)
        "space": data["space"][:80] if isinstance(data.get("space"), str) and data["space"] else None,  # (only there)
        "clear": data.get("clear") is True,  # (see-through till you point at it)
        "group": data["group"][:40] if isinstance(data.get("group"), str) and data["group"] else None,  # (Moons.mates)
        "alert": data.get("alert") is True and not lost,  # (you're told when it changes: moon_alerts.py)
        "rule": None if lost else rule,  # (…or when this is so)
        "track": track,  # (the number it remembers: moon_numbers.py)
        "what": what,
    }


def full(kept, kind) -> bool:
    """There are as many as there can be of this sort."""
    page = KINDS[kind].PAGE
    return sum(1 for m in kept if KINDS[m["kind"]].PAGE == page) >= (MOST if page else MOST_NATIVE)


def native_at(url, text="") -> tuple[str, dict] | None:
    """(kind, what) of the native Moon there could be about the page at `url`."""
    for name, kind in NATIVE.items():
        what = kind.offers(url, text)
        if what is not None:
            return name, what
    return None


def native_for(moon) -> tuple[str, dict] | None:
    """The native Moon that could take the place of this piece of a page."""
    if moon["kind"] != "page":
        return None
    what = moon["what"]  # (its words say which part it is, unless it's a good many of them together)
    return native_at(what["url"], what["text"] if what["size"][1] <= ONE_PART else "")


def first_width(natural, screen_width) -> int:
    """How wide a new one is: small, but not so small that what's in it can't be read."""
    width = min(natural, max(WIDEST_FIRST, round(natural * READABLE)), round(screen_width * OF_SCREEN))
    return min(max(width, NARROWEST), WIDEST)


class Handle(Grip):
    """An edge or corner to resize it by. It always works; while the pointer's over the Moon it's drawn, too: the
    corners, or the ends of a short one."""

    def mouseMoveEvent(self, event):
        if self._from is not None:
            self.window_.kind.hold()
        super().mouseMoveEvent(event)

    def paintEvent(self, _event):
        moon = self.window_
        if not moon.over or (len(self.edges) == 1) != moon.short or self.edges == "b":
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        if moon.short:
            p.fillRect(self.rect(), QColor(20, 20, 24, 235))
            lines = [(w / 2 + x, h / 2 - 7, w / 2 + x, h / 2 + 7) for x in (-2.5, 2.5)]
        else:
            lines = [(w - 5 - n, h - 5, w - 5, h - 5 - n) for n in (15, 10, 5)]
            if self.edges == "bl":
                lines = [(w - x1, y1, w - x2, y2) for x1, y1, x2, y2 in lines]
        for color, width in ((QColor(0, 0, 0, 150), 3.5), (QColor(255, 255, 255, 220), 1.6)):  # (seen on any page)
            p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for line in lines:
                p.drawLine(QLineF(*line))
        p.end()


class Glass(QWidget):
    """Over what's in a Moon: drag it to move the Moon, double-click it to open where it's from. (Taken away while the
    Moon's set to let clicks through.)"""

    def __init__(self, window):
        super().__init__(window)
        self.window_ = window
        self._from = None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            motion.stop(self.window_)
            # (where in it it's held: Linux tells pos() a moment late, so one caught mid-glide hopped back)
            self._from = self.mapTo(self.window_, event.position().toPoint())

    def mouseMoveEvent(self, event):
        if self._from is not None:
            moon, was = self.window_, self.window_.pos()
            moon.move(moon.moons.lined_up(moon, event.globalPosition().toPoint() - self._from))
            moon.moons.bring_along(moon, moon.pos() - was)

    def mouseReleaseEvent(self, _event):
        if self._from is not None:
            self._from = None
            self.window_.moons.set_down(self.window_)

    def mouseDoubleClickEvent(self, _event):
        self._from = None
        self.window_.kind.open()

    def event(self, event):
        if event.type() == QEvent.Type.NativeGesture:  # (pinched, on a trackpad)
            if event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
                self.window_.kind.hold()
                self.window_.scale_by(1 + event.value())
                return True
            if event.gestureType() == Qt.NativeGestureType.EndNativeGesture:
                self.window_.settle()
                return True
        return super().event(event)


class MoonWindow(QFrame):
    """A Moon on the screen: a frame round its kind's widget."""

    def __init__(self, moons, moon):
        super().__init__(None)
        self._be(moon["pin"])
        self.moons, self.moon = moons, moon
        self.over, self.short = False, False  # (its controls are up; it's too short for them along its top)
        self._end = "r"  # (which end of a short one they're at)
        self._left = QTimer(self, singleShot=True, interval=LINGER, timeout=self._gone)
        self._air = QObject(self)  # (what its fading goes by: the window itself is what a drag stops)
        self.setObjectName("Moon")
        self.setWindowTitle(called(moon))
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        if sys.platform == "darwin":
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)  # (macos.round_window)
        self.kind = KINDS[moon["kind"]](moons.window, moon["what"], self)
        self.kind.set_name(moon["name"])
        self.kind.changed.connect(lambda: self.fit())
        self.kind.noted.connect(self._note)
        self.kind.kept.connect(self._kept)
        self.kind.calls.connect(self.show_through)
        self.kind.pictured.connect(lambda picture: moons.looks.save(moon["id"], picture))
        moons.alerts.connect(moon, self.kind)
        self.body = self.kind.widget
        self.body.setParent(self)
        self.note = QLabel(self)
        self.note.setObjectName("MoonNote")
        self.note.setWordWrap(True)
        self.note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.hide()
        self.again = QPushButton("Pick It Again…", self)
        self.again.setObjectName("MoonAgain")
        self.again.setCursor(Qt.CursorShape.PointingHandCursor)
        self.again.clicked.connect(lambda: moons.window.feature("moons").pick_again(self.kind.what))
        self.again.hide()
        self.trail = Trail(self, moons.numbers, moon)
        self.mark = Mark(self)
        self.glass = Glass(self)
        self.bar = Glass(self)
        self.bar.setObjectName("MoonBar")
        self.bar.setProperty("drawn", not self.kind.PAGE)
        self.bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(10, 2, 2, 2)
        row.setSpacing(2)
        self.row = row
        self.title = QLabel()
        self.title.setObjectName("MoonTitle")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setMinimumWidth(0)
        row.addWidget(self.title, 1)
        self.more_btn = self._button("ph.dots-three-outline-fill", "More", self._show_menu)
        self.close_btn = self._button("ph.x-bold", "Remove This Moon", lambda: moons.take_away(moon["id"]))
        self.hide_btn = self._button("ph.minus-bold", "Hide This Moon (it's on the start page)",
                                     lambda: moons.put_away(moon["id"]))
        self.main_btn = self._button("ph.moon", "", self._main)
        self._main_is = None  # (what it shows)
        row.addWidget(self.main_btn)
        row.addWidget(self.more_btn)
        row.addWidget(self.hide_btn)
        row.addWidget(self.close_btn)
        self.bar.hide()
        self.grips = [Handle(self, edges) for edges in ("l", "r", "b", "bl", "br")]
        if not self.kind.PAGE:
            self.kind.drawn.connect(self.show_main)
        self.player = self  # (Grip's word for whom to tell it's let go)
        self.restyle()
        self.fit()

    # --- What it's most used for, on its bar, and its keys ------------------------------------------------------

    def _main(self):
        if (main := self.kind.main()) is not None:
            main[2]()
            self.show_main()

    def show_main(self):
        """(A timer's is Pause, then Go On.)"""
        main = self.kind.main()
        is_now = main and main[:2]
        if is_now != self._main_is:
            self._main_is = is_now
            if main is not None:
                self.main_btn.setIcon(icons.icon(main[0], "white"))
                self.main_btn.setToolTip(main[1])
                self.main_btn.setAccessibleName(main[1])
        self.main_btn.setVisible(main is not None and self.width() >= MAIN_ROOM)

    def _kept(self):
        if self.moon["kind"] == "timer":  # (it can be another length by now)
            self.moon["title"] = self.kind.title(self.kind.what)
        self.moons.save()

    def keyPressEvent(self, event):
        """Once you've clicked it: Return opens it, Space does what it's most used for, the arrows move it (⇧, further), + and
        − make it bigger and smaller, and Delete removes it (which can be undone)."""
        key, mods = event.key(), event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        far = mods == Qt.KeyboardModifier.ShiftModifier
        if self.kind.lets_clicks_in() or mods and not far:
            super().keyPressEvent(event)  # (they're for what's in it)
        elif key in ARROWS:
            x, y = ARROWS[key]
            by = QPoint(x, y) * (NUDGE_FAR if far else 1)
            motion.stop(self)
            self.move(self.pos() + by)
            self.moons.bring_along(self, by)
            self.moons.set_down(self)
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal, Qt.Key.Key_Minus):
            self.set_scale(1 / STEP if key == Qt.Key.Key_Minus else STEP)
        elif event.isAutoRepeat():
            event.accept()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.kind.open()
        elif key == Qt.Key.Key_Space:
            self._main()
        elif key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            self.moons.take_away(self.moon["id"])
        else:
            super().keyPressEvent(event)

    def _button(self, icon, tip, slot):
        button = QToolButton()
        button.setObjectName("MoonButton")
        button.setIcon(icons.icon(icon, "white"))
        button.setIconSize(QSize(18, 18))
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(slot)
        return button

    def restyle(self):
        self.setStyleSheet(stylesheet(self.moons.window.theme) + STYLE)

    # --- Its size: as wide as you made it, as tall as what's in it is then ---------------------------------------

    def fit(self, place=None):
        """What's in it changed size, or its width did. place(its new size): where that goes, if it moves too (in one
        go: made bigger and then moved, it was seen in between)."""
        size = self.moons.size_for(self.kind, self.moon, self) + QSize(0, self.strip())
        if place is None:
            self.resize(size)
        else:
            self.setGeometry(QRect(place(size), size))
        self._lay_out()

    def strip(self) -> int:
        """What its number's line takes, under what's in it."""
        return STRIP if self.moon["track"] else 0

    def _lay_out(self):
        width, height = self.width(), self.height()
        inside = height - self.strip()
        self.kind.lay_out(QSize(width, inside))
        self.trail.setGeometry(0, inside, width, self.strip())
        self.trail.setVisible(inside < height)
        self.glass.setGeometry(0, 0, width, height)
        wide, tall, least = AGAIN
        again = getattr(self.kind, "missing", False) and inside >= least and width >= wide + 16 and not self.note.isHidden()
        self.again.setVisible(again)
        self.again.setGeometry((width - wide) // 2, inside - tall - 12, wide, tall)
        self._fit_note(width, inside - (tall + 12 if again else 0))
        self.mark.setGeometry(0, 0, width, height)
        short = self.short = height < SHORT  # (over all of one this short, they hid what's in it)
        if self.bar.property("short") != short:
            self.bar.setProperty("short", short)
            self.bar.style().unpolish(self.bar)
            self.bar.style().polish(self.bar)
            self.row.setContentsMargins(2 if short else 10, 2, 2, 2)
        self.title.setVisible(width >= 190 and not short)
        self.hide_btn.setVisible(width >= 130)  # (it's in the menu too)
        self.show_main()
        if short:
            self.bar.adjustSize()
            wide = self.bar.sizeHint().width()
            at = END + 2 if self._end == "l" and width >= TWO_ENDS else max(width - END - 2 - wide, 0)
            self.bar.setGeometry(at, (height - BAR) // 2, wide, BAR)
        else:
            self.bar.setGeometry(0, 0, width, BAR)
        self.title.setToolTip(about(self.moon))
        self.title.setText(self.title.fontMetrics().elidedText(called(self.moon), Qt.TextElideMode.ElideRight,
                                                               max(width - (142 if self._main_is and width >= MAIN_ROOM else 112), 0)))
        corner, edge = (SLIM_HANDLE, SLIM_EDGE) if self.kind.lets_clicks_in() else (HANDLE, EDGE)
        if short:
            places = {"l": (0, 0, min(END, self.bar.x()), height), "r": (width - END, 0, END, height)}
        else:
            side, low = height - BAR - corner, height - corner
            places = {"l": (0, BAR, edge, side), "r": (width - edge, BAR, edge, side),
                      "b": (corner, height - edge, width - 2 * corner, edge),
                      "bl": (0, low, corner, corner), "br": (width - corner, low, corner, corner)}
        for grip in self.grips:
            grip.setVisible(grip.edges in places)
            if grip.edges in places:
                grip.setGeometry(*places[grip.edges])
                grip.update()
        self._stack()

    def _fit_note(self, width, height):
        """Smaller, if it has to be; and all of it when it's pointed at."""
        note = self.note
        note.setGeometry(0, 0, width, height)
        if note.isHidden():
            small = False
        else:
            font = QFont(note.font())
            font.setPixelSize(12)
            words = QFontMetrics(font).boundingRect(QRect(0, 0, max(width - 16, 1), 10_000),
                                                    Qt.TextFlag.TextWordWrap, note.text())
            small = words.height() + 16 > height
        if bool(note.property("small")) != small:
            note.setProperty("small", small)
            note.style().unpolish(note)
            note.style().polish(note)
        self.hint()
        self._bare()

    def hint(self):
        """What it has no room to say, when it's pointed at."""
        news = self.moons.alerts.news.get(self.moon["id"], "")
        self.glass.setToolTip(news if news and self.height() < ROOM_FOR_IT else
                              self.note.text() if self.note.property("small") else "")

    def _bare(self):
        """The title of one with no page is left out while the bar's over it: it was cut in half."""
        if not self.kind.PAGE:
            self.body.set_bare(self.over and not self.short and PAD * self.width() / WIDE < BAR)

    def _stack(self):
        self.glass.setVisible(not self.kind.lets_clicks_in())
        for part in (self.trail, self.note, self.mark, self.glass, self.again, self.bar, *self.grips):
            part.raise_()

    def resize_from(self, edges, start: QRect, delta: QPoint):
        """(Grip: dragged by `edges`, `delta` from `start`.) Its width is yours; its height follows what's in it."""
        width = round(start.width() * (1 + delta.y() / max(start.height() - self.strip(), 1))) if edges == "b" else \
            start.width() + (delta.x() if "r" in edges else -delta.x())
        self.moon["width"] = min(max(width, NARROWEST), WIDEST)
        self.fit((lambda size: QPoint(start.right() + 1 - size.width(), start.y())) if "l" in edges else None)

    def scale_by(self, times):
        """Bigger or smaller, about its middle."""
        middle = self.geometry().center()
        self.moon["width"] = min(max(round(self.width() * times), NARROWEST), WIDEST)
        self.fit(lambda size: middle - QRect(QPoint(0, 0), size).center())

    def set_scale(self, times=None):
        """(Its menu.) That much bigger, or its full size."""
        self.scale_by(times if times else self.kind.size().width() / self.width())
        self.settle()

    def settle(self):
        """Let go after a move or a resize: kept on the screen, and remembered."""
        area = screens.area_at(self.geometry().center(), self)
        self.move(screens.fit(self.geometry(), area).topLeft())
        self.moon["place"] = [self.x(), self.y()]
        self.moons.save()
        self.kind.settled()

    # --- What shows over it -----------------------------------------------------------------------------------

    def _note(self, text):
        """What it says in place of its piece ("" once that's there)."""
        self.note.setText(text)
        self.note.setVisible(bool(text))
        self._lay_out()
        self.moons.came(self)

    def event(self, event):
        # (any move over it, not only coming in: that isn't always said, as when a menu of its own closes, or it's
        # made bigger under the pointer)
        if event.type() in (QEvent.Type.Enter, QEvent.Type.HoverMove):
            self._pointed(event.position().x())
            self._point_trail(event.position())
        elif event.type() == QEvent.Type.Show:
            QTimer.singleShot(0, self._dress)  # (its page was put in it while it's up: Qt made the window again)
        return super().event(event)

    def _point_trail(self, at):
        self.trail.point(at.x() if self.trail.geometry().contains(at.toPoint()) else None)

    def _pointed(self, x):
        self._left.stop()
        if self.short and self.width() >= TWO_ENDS and not QApplication.mouseButtons():
            part = x / self.width()
            end = "l" if part < (1 / 3 if self.over else 1 / 2) else "r" if part > 2 / 3 or not self.over else self._end
            if end != self._end:
                self._end = end
                self._lay_out()
        if not self.over:
            self._controls(True)

    def _controls(self, shown):
        self.over = shown
        if shown:
            self.show_main()
            several = len(self.moons.mates(self.moon)) > 1
            self.hide_btn.setToolTip("Hide This Group (it's on the start page)" if several else
                                     "Hide This Moon (it's on the start page)")
        self.show_through()
        self._bare()
        motion.fade(self.bar, shown)
        for grip in self.grips:
            grip.update()
        if shown:
            self._stack()

    def leaveEvent(self, event):
        self.trail.point(None)
        self.kind.calling = False  # (you've seen it)
        self._left.start()  # (not at once: what you resize it by is at its very edge, easily overshot)
        self.moons.alerts.looked(self.moon)
        super().leaveEvent(event)

    def _gone(self):
        if QApplication.mouseButtons() or QApplication.activePopupWidget() is not None or \
                self.geometry().adjusted(-NEAR, -NEAR, NEAR, NEAR).contains(QCursor.pos()):
            self._left.start()
        else:
            self._controls(False)

    # --- See-through ------------------------------------------------------------------------------------------

    def show_through(self, now=False):
        """As solid as it should be: a see-through one's faded, unless you're pointing at it or it has news."""
        faded = self.moon["clear"] and not self.over and not self.kind.calling and self.moon["id"] not in self.moons.alerts.news
        motion.animate(self._air, self.windowOpacity(), FADED if faded else 1.0, self.setWindowOpacity,
                       ms=0 if now else motion.NORMAL)

    def set_clear(self, on):
        self.moon["clear"] = on
        self.moons.save()
        self.show_through()

    # --- What it stays on top of ------------------------------------------------------------------------------

    def _be(self, pin):
        """The sort of window that stays on top of that, as macOS and Qt have them. (By its flags, not its level: Qt
        sets that again each time you switch apps.)"""
        kind = Qt.WindowType.Window if pin == "off" else Qt.WindowType.Tool  # (a tool's over Eclipse's other windows)
        if pin == "all" or pin == "app" and sys.platform != "darwin":
            kind |= Qt.WindowType.WindowStaysOnTopHint
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        if sys.platform == "darwin":  # (it hides a tool window while another app's in front, unless it's told not to)
            self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, pin != "app")
        self.setWindowFlags(kind | Qt.WindowType.FramelessWindowHint)

    def set_pin(self, pin):
        if pin == self.moon["pin"]:
            return
        self.moon["pin"] = pin
        self.moons.save()
        at = self.geometry()
        self._be(pin)
        self.setGeometry(at)
        if not self.moons.elsewhere(self.moon):
            self.appear()  # (a window's put away when its flags change)

    def app_active(self, active):
        """Eclipse is in front, or another app is."""
        if self.moon["pin"] != "app" or self.moons.elsewhere(self.moon):
            return
        if sys.platform != "darwin":  # (macOS does this itself)
            self.setVisible(active)
        if active:
            self.raise_()

    def _pin_menu(self, menu, act):
        sub = self.moons.window._submenu(menu, "ph.push-pin", "Keep on Top")
        for pin, words in PINS.items():
            action = sub.addAction(words, lambda p=pin: self.set_pin(p))
            action.setCheckable(True)
            action.setChecked(self.moon["pin"] == pin)
        sub.addSeparator()
        act(sub, "ph.moon-stars", "Do This for Every Moon", lambda: self.moons.pin_all(self.moon["pin"]))

    def fill_menu(self, menu):
        act = self.moons.window._act
        self.kind.fill_menu(menu, act)
        self.moons.alerts.fill_menu(menu, self.moon, type(self.kind))
        menu.addSeparator()
        size = self.moons.window._submenu(menu, "ph.arrows-out-simple", "Size")
        act(size, "ph.plus", "Bigger", lambda: self.set_scale(STEP))
        act(size, "ph.minus", "Smaller", lambda: self.set_scale(1 / STEP))
        act(size, "ph.frame-corners", "Full Size", self.set_scale)
        self._pin_menu(menu, act)
        clear = menu.addAction("See-Through Until You Point at It")
        clear.setCheckable(True)
        clear.setChecked(self.moon["clear"])
        clear.triggered.connect(self.set_clear)
        self.moons.fill_group(menu, self.moon)
        self.moons.fill_spaces(menu, self.moon)
        if (offer := self.moons.known(native_for(self.moon))) is not None:
            act(menu, "ph.leaf", NATIVE[offer[0]].OFFER,
                lambda: self.moons.make_native(*offer, instead_of=self.moon["id"]))
        act(menu, "ph.pencil-simple", "Rename…", lambda: self.moons.rename(self.moon))
        menu.addSeparator()
        act(menu, "ph.eye-slash", "Hide This Group" if len(self.moons.mates(self.moon)) > 1 else "Hide This Moon", lambda: self.moons.put_away(self.moon["id"]))
        if len(self.moons.shown()) > 1:
            act(menu, "ph.eye-slash", "Hide All Moons", lambda: self.moons.set_hidden(True))
        act(menu, "ph.trash", "Remove This Moon", lambda: self.moons.take_away(self.moon["id"]))
        return menu

    def _show_menu(self):
        self.fill_menu(self.moons.window._menu(self)).popup(self.more_btn.mapToGlobal(QPoint(0, self.more_btn.height() + 2)))

    def contextMenuEvent(self, event):
        self.fill_menu(self.moons.window._menu(self)).popup(event.globalPos())

    def paintEvent(self, event):
        if sys.platform != "darwin":
            super().paintEvent(event)
            return
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#1c1c1f"))
        painter.end()

    def appear(self):
        self.show()
        self._dress()
        self._stack()
        self.app_active(QApplication.applicationState() == Qt.ApplicationState.ApplicationActive)

    def _dress(self):
        """What macOS's own window has to be told, each time there's a new one."""
        if self.isHidden():
            return
        self.show_through(now=True)
        macos.round_window(self, RADIUS, BORDER)
        macos.follow_spaces(self, self.moon["pin"] != "off")
        macos.keep_out_of_pictures(self, self.moons.window.store.settings.get(UNSHARED_SETTING) is True)
        macos.hide_with_app(self, self.moon["pin"] == "app")  # (Qt says so only as it makes a window)


class Moons(QObject):
    """All of them: kept in the settings, and their windows."""

    changed = pyqtSignal()  # (one's made, hidden, renamed, moved…)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.windows: dict[str, MoonWindow] = {}
        self._sites = {}  # {a status page: (whether Eclipse can read it, when that was found out)}
        self.alerts = Alerts(self)
        self.glances = Glances(self)
        self.looks = Looks()
        self.numbers = Numbers(self)
        self.written = Written(self)  # (by scripts)
        self._turns = []     # (ids of the ones whose page is still to be loaded, in turn; and the one whose is now)
        self._turn = None
        self._late = QTimer(self, singleShot=True, interval=TURN_MS, timeout=self._next)
        self._soon = QTimer(self, singleShot=True, interval=0, timeout=self._next)
        self._arrived = QTimer(self, singleShot=True, interval=SETTLED_MS, timeout=self.space_settled)
        self._pointing = QTimer(self, interval=POINTED_MS, timeout=self._point)
        self._left = {}      # {id: (when you left its Space, how it looked)}
        self._leaving = QTimer(self, interval=30_000, timeout=self.let_pages_go)
        self._live = {}    # {id: the Kind of a hidden one on the start page, with no page in it, and so going on}
        self.removed = []  # [(where among them it was, the Moon)], newest last
        self._watched = time.time()
        self._alarm = QTimer(self, singleShot=True, timeout=self._watch_timers)
        settings = window.store.settings
        kept, seen = settings.get(SETTING), set()
        self.kept = []
        for moon in map(clean_moon, kept if isinstance(kept, list) else []):
            if moon is not None and moon["id"] not in seen:
                # (more than can be made here: from your other computers, moon_sync.py. Left out, one would look removed)
                moon["away"] = moon["away"] or full(self.kept, moon["kind"])
                seen.add(moon["id"])
                self.kept.append(moon)
        if settings.pop(OLD_HIDDEN, False) is True:
            for moon in self.kept:
                moon["away"] = True
            self.save()
        if nameless := [moon for moon in self.kept if not moon["given"]]:  # (from before they had them)
            for moon in nameless:
                moon["given"] = self._new_name()
            self.save()

    @staticmethod
    def class_of(moon):
        return KINDS[moon["kind"]]

    @staticmethod
    def size_for(kind, moon, on) -> QSize:
        """How big it is, with `kind` in it, on the screen `on` is on."""
        natural = kind.size()
        area = (on.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        width = min(moon["width"] or first_width(natural.width(), area.width()), area.width() - 2 * MARGIN)
        least, most = (round(natural.width() * scale) for scale in kind.SCALES)
        width = max(min(width, most), least)  # (as far as it can be scaled: past that it'd be cut off)
        scale = width / max(natural.width(), 1)
        return QSize(width, min(max(round(natural.height() * scale), SHORTEST), round(area.height() * TALLEST)))

    # --- Whether a native one would work --------------------------------------------------------------------------

    def check(self, offer, then=None):
        """then(whether there could be this native Moon), asking the site once if its address isn't enough to say."""
        kind, what = offer
        if NATIVE[kind].SURE:
            if then:
                then(True)
            return
        site, now = what["url"], time.monotonic()
        works, at = self._sites.get(site, (None, 0.0))
        if works or works is False and now - at < ASK_AGAIN:
            if then:
                then(works)
            return

        def told(found, _title):
            self._sites[site] = (found is not None, time.monotonic())
            if then and not sip.isdeleted(self):
                then(found is not None)
        NATIVE[kind].prepare(self.window, what, told)

    def known(self, offer):
        """`offer`, if it's known to work (if it isn't yet, that's found out for the next time)."""
        if offer is None:
            return None
        said = []
        self.check(offer, said.append)
        return offer if said and said[0] else None

    # --- Timers go on while Moons are put away ---------------------------------------------------------------------

    def _watch_timers(self):
        now = time.time()
        timers = [m for m in self.away() if m["kind"] == "timer" and m["what"]["until"]]
        going = [{**m["what"], "name": m["name"]} for m in timers]
        for entry, what in zip(timers, going):
            if self._watched < what["until"] <= now:
                moon_native.ring(self.window, what, lambda entry=entry: self._more(entry))
        self._watched = now
        ahead = [what["until"] - now for what in going if what["until"] > now]
        self._alarm.start(round(min(min(ahead), 30) * 1000) + 20) if ahead else self._alarm.stop()

    def _more(self, entry):
        """Five more minutes for a hidden timer that's up. (Shown since, it does so itself.)"""
        if (made := self.windows.get(entry["id"])) is not None:
            made.kind._more()
        elif entry in self.kept:
            entry["what"].update(until=time.time() + 300, left=0.0)
            if (live := self._live.get(entry["id"])) is not None:  # (its card had stopped at "Time's Up")
                live.start()
            self.save()
            self._watched = time.time()
            self._watch_timers()

    def away(self) -> list[dict]:
        """The hidden ones."""
        return [m for m in self.kept if m["away"]]

    @property
    def hidden(self) -> bool:
        """All of this Space's are."""
        here = self.here()
        return bool(here) and all(m["away"] for m in here)

    # --- Groups: moved, hidden and brought back together ----------------------------------------------------------

    def mates(self, moon) -> list[dict]:
        """It and the others in its group. (A group is the Moons that say the same one: one left on its own is in
        none, until you undo removing another.)"""
        if moon["group"] is None:
            return [moon]
        return [m for m in self.kept if m is moon or m["group"] == moon["group"]]

    def all_called(self, moon) -> str:
        """ "Ganymede is", or "Ganymede and 2 others are"."""
        others = len(self.mates(moon)) - 1
        return f"{called(moon)} and {others} other{'s' if others > 1 else ''} are" if others else f"{called(moon)} is"

    def put_together(self, moon, other):
        """`other`, and any it's in a group with, in `moon`'s group."""
        if moon not in self.kept or other not in self.kept:
            return
        joining = [m for m in self.mates(other) if m is not moon]
        if len(self.mates(moon)) < 2:
            moon["group"] = secrets.token_hex(6)
        for one in joining:
            one["group"], one["space"] = moon["group"], moon["space"]
        self._hide([m for m in joining if m["away"] != moon["away"]], moon["away"])
        self.space_settled()

    def take_out(self, moon):
        moon["group"] = None
        self.save()

    def take_apart(self, moon):
        for one in self.mates(moon):
            one["group"] = None
        self.save()

    def fill_group(self, menu, moon):
        others = [m for m in self.here() if m is not moon]
        mates = self.mates(moon)
        if not others:
            return
        sub = self.window._submenu(menu, "ph.link-simple", "Group With")
        for other in others:
            of = about(other)
            choice = sub.addAction(" · ".join(filter(None, (called(other), of[:40] if of != called(other) else "")))
                                   .replace("&", "&&"))
            choice.setCheckable(True)
            choice.setChecked(any(m is other for m in mates))
            choice.triggered.connect(lambda on, o=other: self.put_together(moon, o) if on else self.take_out(o))
        if len(mates) > 1:
            sub.addSeparator()
            if len(mates) > 2:
                sub.addAction("Take This Moon Out", lambda: self.take_out(moon))
            sub.addAction("Take the Group Apart", lambda: self.take_apart(moon))

    def bring_along(self, made, by: QPoint):
        """`made` was dragged that far: the rest of its group goes with it."""
        if not by.isNull():
            for mate in self._mates_out(made):
                motion.stop(mate)
                mate.move(mate.pos() + by)

    def _mates_out(self, made) -> list:
        return [w for m in self.mates(made.moon) if (w := self.windows.get(m["id"])) is not None and w is not made]

    def set_down(self, made):
        """Let go of after a drag: it and its group kept on the screen, as they are to each other, and remembered."""
        mates = self._mates_out(made)
        area, whole = screens.area_at(made.geometry().center(), made), made.geometry()
        for mate in mates:
            whole = whole.united(mate.geometry())
        together = area is not None and area.width() >= whole.width() and area.height() >= whole.height() and all(
            screens.area_at(mate.geometry().center(), mate) == area for mate in mates)
        whole = whole if together else made.geometry()  # (over two displays, say: by the one you've hold of)
        by, was = screens.fit(whole, area).topLeft() - whole.topLeft(), made.moon["place"]
        made.move(made.pos() + by)
        self.bring_along(made, by)
        for mate in mates:
            mate.moon["place"] = [mate.x(), mate.y()]
        if was is not None:
            for moon in self.mates(made.moon):  # (one with no window now: it'll be where it would have been)
                if moon["id"] not in self.windows and moon["place"] is not None:
                    moon["place"] = [moon["place"][0] + made.x() - was[0], moon["place"][1] + made.y() - was[1]]
        made.settle()

    # --- In one Space only ----------------------------------------------------------------------------------------

    def elsewhere(self, moon) -> bool:
        """It's in another Space. (One whose Space is gone is in them all.)"""
        return not self.belongs(moon, self.window.store.outer_space.id)

    def belongs(self, moon, space_id) -> bool:
        return moon["space"] in (None, space_id) or self.window.store.space(moon["space"]) is None

    def here(self) -> list[dict]:
        return [m for m in self.kept if not self.elsewhere(m)]

    def shown(self) -> list:
        """The windows of this Space's."""
        return [made for made in self.windows.values() if not self.elsewhere(made.moon)]

    def unseen(self, moon) -> bool:
        """It has no window to go on in."""
        return moon["away"] or self.elsewhere(moon) and moon["id"] not in self.windows

    def set_space(self, moon, space):
        """Only in `space`, or (None) in every one."""
        if moon not in self.kept:
            return
        for one in self.mates(moon):
            one["space"] = space.id if space is not None else None
        self.space_settled()
        self.save()
        self.tell_start_page()
        if self.elsewhere(moon):
            self.window.toast(f"{self.all_called(moon)} only in {space.name} now",
                              lambda: space in self.window.store.spaces and self.window.switch_space(space), "Go There")

    def fill_spaces(self, menu, moon):
        spaces = self.window.store.spaces
        if len(spaces) < 2:
            return
        sub = self.window._submenu(menu, "ph.squares-four", "Show In")

        def add(name, on, space):
            choice = sub.addAction(name.replace("&", "&&"), lambda: self.set_space(moon, space))
            choice.setCheckable(True)
            choice.setChecked(on)
        there = self.window.store.space(moon["space"]) if moon["space"] is not None else None
        add("Every Space", there is None, None)
        sub.addSeparator()
        for space in spaces:
            add(f"Only {space.name}", space is there, space)

    def space_settled(self):
        """You're in another Space, or a Moon is: those that belong here out, and the others in."""
        self.show_all(gently=True)

    def space_deleted(self, space):
        for moon in self.kept:
            if moon["space"] == space.id:
                moon["space"] = None  # (kept: it's in every Space again)
        self.save()
        self._arrived.start()

    def _leave(self, made):
        """You've left its Space. It goes on unseen; a page only for a while."""
        moon = made.moon
        if self.class_of(moon).PAGE and moon["id"] not in self._left:
            seen = made.isVisible() and made.kind.there()
            self._left[moon["id"]] = (time.monotonic(), made.body.grab() if seen else None)
            self._leaving.start() if not self._leaving.isActive() else None
        made.hide()

    def let_pages_go(self):
        for key, (at, picture) in list(self._left.items()):
            made = self.windows.get(key)
            if made is None or not self.elsewhere(made.moon):
                del self._left[key]
                continue
            what = made.moon["what"]
            if time.monotonic() - at < STAYS or what["clicks"] or what["live"] or what["sound"] or not what["reload"]:
                continue  # (one you use, or that never reloads, would be started over)
            del self._left[key], self.windows[key]
            if picture is not None:
                self.looks.save(key, picture)
            self.alerts.put_away(made.moon, made.kind)
            if key in self.alerts.said:
                self.glances.looked(made.moon)
            self._let_go(made)
        if not self._left:
            self._leaving.stop()
        self.watch_hidden()

    # --- Their pages, one after another --------------------------------------------------------------------------

    def look(self, moon):
        """How it last looked, or None."""
        picture = self.looks.load(moon["id"])
        if picture is not None and moon["away"]:
            self.looks.held[moon["id"]] = picture  # (its card is drawn often)
        return picture

    def _next(self):
        self._late.stop()
        self._turn = None
        while self._turns:
            made = self.windows.get(self._turns.pop(0))
            if made is not None and made.kind.waiting and not self.elsewhere(made.moon):
                self._turn = made.moon["id"]
                self._late.start()
                made.kind.wake()
                return

    def came(self, made):
        """Its piece is there, or it's known not to be."""
        if made.moon["id"] == self._turn and not made.kind.waiting:
            self._soon.start()

    def save(self):
        settings = self.window.store.settings
        if self.kept:
            settings[SETTING] = self.kept
        else:
            settings.pop(SETTING, None)
        self.window.store.schedule_save()
        self.changed.emit()

    def pin_all(self, pin):
        """Every Moon, the hidden ones and those you've yet to make too."""
        self.window.store.settings[PIN_SETTING] = pin
        for made in self.windows.values():
            made.set_pin(pin)
        for moon in self.kept:
            moon["pin"] = pin
        self.save()

    def clear_all(self, on):
        """Every Moon see-through, or none; and those you've yet to make."""
        self.window.store.settings[CLEAR_SETTING] = on
        for moon in self.kept:
            moon["clear"] = on
        for made in self.windows.values():
            made.show_through()
        self.save()

    def set_unshared(self, on):
        """Every Moon left out of what's shared or pictured of the screen, or not."""
        self.window.store.settings[UNSHARED_SETTING] = on
        self.window.store.schedule_save()
        for made in self.windows.values():
            if not made.isHidden():  # (one that's hidden is told as it comes up)
                macos.keep_out_of_pictures(made, on)
        self.redraw_cards()  # (they're in Eclipse's own window: they show no picture)

    def bring_forward(self):
        for made in self.shown():
            made.raise_()

    def app_state(self, state):
        for made in self.windows.values():
            made.app_active(state == Qt.ApplicationState.ApplicationActive)
        self.look_out()

    def look_out(self):
        """Another app's in front: macOS says nothing then of the pointer coming over a window, or leaving it, so it's
        looked for (while there's a Moon to point at)."""
        if QApplication.applicationState() != Qt.ApplicationState.ApplicationActive and self.shown():
            if not self._pointing.isActive():
                self._pointing.start()
        elif self._pointing.isActive():
            self._point()  # (one it's left since)
            self._pointing.stop()

    def _point(self):
        at, seen = QCursor.pos(), False
        for made in self.shown():
            if not made.isVisible():
                continue
            seen = True
            if made.geometry().contains(at):
                made._pointed(at.x() - made.x())
                made._point_trail(QPointF(at - made.pos()))
            elif made.over and not made._left.isActive():
                made._left.start()
        if not seen:
            self._pointing.stop()

    def _new_name(self) -> str:
        return moon_names.next_name(self.window.store.settings, {m["given"] for m in self.kept})

    def add(self, kind, title, what, width=None, near: QPoint | None = None, named=None,
            named_for="") -> MoonWindow | None:
        """`named`: the Moon whose name (and Space, and so on) it takes on. `named_for`: or what to call it."""
        moon = clean_moon({"kind": kind, "name": named_for, "title": title, "what": what, "width": width,
                           "pin": self.window.store.settings.get(PIN_SETTING),
                           "clear": self.window.store.settings.get(CLEAR_SETTING),
                           **({key: named[key] for key in ("name", "given", "alert", "rule", "pin", "clear", "group", "space")} if named else {})})
        if moon is None:
            return None
        moon["given"] = moon["given"] or self._new_name()
        self.kept.append(moon)
        made = self._show(moon)
        area = screens.area_at(near or self.window.geometry().center(), self.window)
        spot = near or self._free_spot(area, made)
        made.move(screens.fit(QRect(spot, made.size()), area).topLeft())
        moon["place"] = [made.x(), made.y()]
        self.look_out()
        if moon["clear"]:  # (solid to start with, so you see where it went)
            made._controls(True)
            made._left.start()
        self.save()
        return made

    def _free_spot(self, area, made) -> QPoint:
        """Down the right side, under the ones already there; then down another column beside them."""
        def room(window):  # (one that's still asking gets taller)
            asking = getattr(window.kind, "known", window) is None
            return QSize(window.width(), max(window.height(), ROOM if asking else 0))
        size = room(made)
        others = [QRect(w.pos(), room(w)) for w in self.shown() if w is not made]
        first = QRect(QPoint(area.right() - MARGIN - size.width(), area.top() + MARGIN), size)
        spot = QRect(first)
        while spot.left() > area.left():
            hit = next((r for r in others if spot.intersects(r)), None)
            if hit is None:
                return spot.topLeft()
            spot.moveTop(hit.bottom() + 1 + MARGIN // 2)
            if spot.bottom() > area.bottom():
                spot.moveTopLeft(QPoint(spot.left() - size.width() - MARGIN // 2, first.top()))
        return first.topLeft()

    def make_native(self, kind, what, instead_of=None, then=None):
        """One with no page in it, once it's found out what it needs; in the place of the Moon `instead_of`.
        then(why it couldn't be, or ""): or else that's said in a toast."""
        say = then or (lambda wrong: wrong and self.window.toast(wrong))

        def ready(found, title):
            if sip.isdeleted(self):
                return
            if found is None:
                say(title)  # (why not)
                return
            old = next((m for m in self.kept if m["id"] == instead_of), None)
            if instead_of is not None and old is None:
                return  # (removed meanwhile)
            if full(self.kept, kind):
                say(f"{MOST_NATIVE} of these Moons at most: remove one first")
                return
            near = QPoint(*old["place"]) if old is not None and old["place"] else None
            if self.add(kind, title, found, near=near, named=old) is not None and old is not None:
                self.remove(old["id"])
            say("")
        NATIVE[kind].prepare(self.window, what, ready)

    def make_script(self, what) -> str:
        """One a script writes in. Why it couldn't be, or ""."""
        if full(self.kept, "script"):
            return f"There are {MOST_NATIVE} of these Moons already: remove one first."
        self.add("script", what["name"], what, named_for=what["name"])
        self.tell_start_page()
        return ""

    def _show(self, moon, gently=False) -> MoonWindow:
        """`gently`: its page in its turn."""
        if moon is self.glances.moon:  # (its page let go before it's loaded again)
            self.glances.let_go()
        made = self.windows[moon["id"]] = MoonWindow(self, moon)
        if moon["place"] is not None:
            at = QRect(QPoint(*moon["place"]), made.size())
            made.move(screens.fit(at, screens.area_at(at.center(), self.window)).topLeft())  # (a display that's gone)
        # (its page in it first: put in a window that's up, Qt makes the window again, its corners square)
        picture = self.look(moon) if made.kind.PAGE else None
        if gently and made.kind.PAGE:
            made.kind.wait(picture)
            self._turns.append(moon["id"])
        elif picture is not None:
            made.kind.wait(picture)
            made.kind.wake()
        else:
            made.kind.start()
        self.looks.held.pop(moon["id"], None)
        if not self.elsewhere(moon):
            made.appear()
        self.alerts.show(moon)
        self.known(native_for(moon))
        return made

    def show_all(self, gently=False):
        for moon in self.kept:
            if moon["away"]:
                continue
            made, elsewhere = self.windows.get(moon["id"]), self.elsewhere(moon)
            if made is not None:
                if elsewhere:
                    self._leave(made)
                elif made.isHidden():
                    self._left.pop(moon["id"], None)
                    made.appear()
                    if made.moon["kind"] == "page" and made.kind.waiting and moon["id"] not in self._turns:
                        self._turns.append(moon["id"])
            elif not elsewhere or not KINDS[moon["kind"]].PAGE:  # (one with no page goes on, unseen: a timer)
                if (kind := self._live.get(moon["id"])) is not None:  # (its window has one of its own)
                    kind.stop()
                    kind.going = False
                self._show(moon, gently)
        if self._turns and self._turn is None:
            self._soon.start()
        self.watch_hidden()
        self.look_out()

    def kind_of(self, moon_id):
        made = self.windows.get(moon_id)
        return made.kind if made is not None else self._live.get(moon_id)

    def _watched_away(self) -> set[str]:
        """The hidden ones that go on, start page or no: you want to know when they change, and they've no page."""
        return {m["id"] for m in self.kept if m["away"] and m["alert"] and KINDS[m["kind"]].TELLS
                and not KINDS[m["kind"]].PAGE}

    def watch_hidden(self):
        self.glances.follow()
        ids = self._watched_away()
        for moon in self.kept:
            if moon["id"] in ids:
                self.live_one(moon).tell(True)  # (one made for its card, before you asked to be told)
        self.start_live(ids)

    def redraw_cards(self):
        for card in self.window.content.empty.findChildren(MoonCard):
            card.redraw()

    # --- Hidden, and back ---------------------------------------------------------------------------------------

    def _hide(self, moons, hidden):
        if not hidden:  # (there can be more in all, from your other computers: only so many pages at once)
            room = MOST - sum(1 for m in self.kept if not m["away"] and KINDS[m["kind"]].PAGE)
            pages = [m for m in moons if KINDS[m["kind"]].PAGE]
            if len(pages) > max(room, 0):
                left = pages[max(room, 0):]
                moons = [m for m in moons if not any(m is one for one in left)]
                self.window.toast(f"{MOST} Moons of pages can be out at once: hide one first")
        for moon in moons:
            moon["away"] = hidden
            if not hidden and moon is self.glances.moon:  # (its page let go before it's loaded again)
                self.glances.let_go()
            made = self.windows.pop(moon["id"], None) if hidden else None
            if made is not None:
                if made.kind.PAGE and made.note.isHidden():
                    old = self._left.pop(moon["id"], (0, None))[1]
                    self.looks.hold(moon["id"], made.body.grab() if made.isVisible() or old is None else old)
                self.alerts.put_away(moon, made.kind)
                if moon["id"] in self.alerts.said:
                    self.glances.looked(moon)
                self._let_go(made)
        self._watched = time.time()  # (one that was up while it was out has said so)
        self._watch_timers()
        self.show_all()
        self.save()
        self.tell_start_page()

    def set_hidden(self, hidden):
        """All of this Space's hidden (their pages let go, too), or back."""
        quiet = hidden and any(self._goes_quiet(m) for m in self.here() if not m["away"])
        self._hide([m for m in self.here() if m["away"] != hidden], hidden)
        if quiet:
            self.window.toast("Hidden · Moons that never reload won’t tell you of changes till they’re out")

    @staticmethod
    def _goes_quiet(moon) -> bool:
        """Hidden, it can't tell you when it changes."""
        return moon["alert"] and KINDS[moon["kind"]].PAGE and not moon["what"]["reload"]

    def put_away(self, moon_id):
        """This one hidden, and its group."""
        moon = next((m for m in self.kept if m["id"] == moon_id), None)
        if moon is None:
            return
        going = self.mates(moon)
        self._hide(going, True)
        window, it = self.window, "they" if len(going) > 1 else "it"
        space = window.store.outer_space if not self.elsewhere(moon) else window.store.space(moon["space"])
        there = shown_in(space) and PART not in hidden_parts(window.store)
        quiet = any(map(self._goes_quiet, going))
        whose = "your" if space is window.store.outer_space else f"{space.name}’s"
        are = "'re" if it == "they" else "'s"
        where = f"{it}{are} on {whose} start page" if there else f"Show Moons in ⌘T has {'them' if it == 'they' else 'it'} back"
        window.toast(f"{self.all_called(moon)} hidden{f', and won’t tell you of changes till {it}’{are[1:]} out' if quiet else ''}"
                     f" · {where}",
                     lambda: self.show_one(moon_id), "Show")

    def show_one(self, moon_id):
        """It and its group back out."""
        moon = next((m for m in self.kept if m["id"] == moon_id), None)
        if moon is not None:
            self._hide([m for m in self.mates(moon) if m["away"]], False)

    def tell_start_page(self):
        content = getattr(self.window, "content", None)
        if content is not None and content.blank:
            content.empty.refresh()

    # (on the start page, the ones with no page in them go on)

    def live_one(self, moon):
        """The Kind of a hidden Moon with no page in it, for its card there; None if it has one."""
        if KINDS[moon["kind"]].PAGE:
            return None
        if moon["id"] not in self._live:
            kind = self._live[moon["id"]] = KINDS[moon["kind"]](self.window, moon["what"], self)
            kind.going, kind.on_card = False, True
            kind.set_name(moon["name"])
            kind.kept.connect(self.save)
            self.alerts.connect(moon, kind)
            kind.ring = lambda: None  # (_watch_timers does)
        return self._live[moon["id"]]

    def start_live(self, ids):
        for key in ids:
            kind = self._live.get(key)
            if kind is not None and not kind.going:
                kind.going = True
                kind.start()

    def stop_live(self, everything=False):
        """Those that aren't on the start page any more. (One whose card is still there, only not to be seen, is kept,
        stopped: the card draws it when it's back.)"""
        parts = [] if everything else self.window.content.empty.column.findChildren(
            HiddenMoons, options=Qt.FindChildOption.FindDirectChildrenOnly)
        held = {card.live: part.isVisible() for part in parts if not part.isHidden() for card in part.cards if card.live}
        watched = set() if everything else self._watched_away()
        for key, kind in list(self._live.items()):
            if held.get(kind) or key in watched:
                continue
            kind.stop()
            kind.going = False
            if kind in held:
                continue
            del self._live[key]
            kind.widget.deleteLater()
            kind.deleteLater()

    # --- Lined up as they're dragged -----------------------------------------------------------------------------

    def lined_up(self, made, to: QPoint) -> QPoint:
        """Where to put `made`, being dragged to `to`: on the line of a screen's edge or another Moon's, if it's near
        one."""
        rect, mates = QRect(to, made.size()), self.mates(made.moon)
        area = screens.area_at(rect.center(), made)
        across, down = [], []  # (where its left could be, and its top)
        if area is not None:
            across += [area.left() + MARGIN, area.right() + 1 - MARGIN - rect.width()]
            down += [area.top() + MARGIN, area.bottom() + 1 - MARGIN - rect.height()]
        for other in self.shown():
            if other is made or any(m is other.moon for m in mates):  # (they go with it)
                continue
            it, near = other.geometry(), 3 * APART
            if rect.top() < it.bottom() + near and rect.bottom() > it.top() - near:  # (beside it, or over it)
                across += [it.right() + 1 + APART, it.left() - APART - rect.width()]
                down += [it.top(), it.bottom() + 1 - rect.height()]
            if rect.left() < it.right() + near and rect.right() > it.left() - near:
                down += [it.bottom() + 1 + APART, it.top() - APART - rect.height()]
                across += [it.left(), it.right() + 1 - rect.width()]

        def nearest(at, lines):
            best = min(lines, key=lambda line: abs(line - at), default=at)
            return best if abs(best - at) <= SNAP else at
        return QPoint(nearest(rect.left(), across), nearest(rect.top(), down))

    def move_to(self, moon, what):
        """You picked its piece again."""
        self.alerts.moved(moon)
        made = self.windows.get(moon["id"])
        if made is not None:
            made.kind.move_to(what)
        else:  # (put away meanwhile)
            moon["what"].update({key: what[key] for key in WHERE}, moves=False)
            self.looks.forget(moon["id"])
        self.save()

    # --- Its name ------------------------------------------------------------------------------------------------

    def rename(self, moon, over=None):
        """`over`: the window that asks (Settings), if it isn't Eclipse's own."""
        def named(text):
            name = " ".join(text.split())[:200]
            if moon not in self.kept:
                return
            moon["name"] = name  # (none: it goes by what it's of again)
            self.named(moon)
            if (live := self._live.get(moon["id"])) is not None:
                live.set_name(name)
            self.save()
            self.tell_start_page()
        prompts.ask_text(over or self.window, "Rename Moon", f"What to call it (nothing, for {moon['given']}):", named,
                         text=moon["name"], placeholder=moon["given"], action="Rename")

    def named(self, moon):
        made = self.windows.get(moon["id"])
        if made is not None:
            made.setWindowTitle(called(moon))
            made.kind.set_name(moon["name"])
            made.fit()

    def _let_go(self, made, now=False):
        if made.moon["id"] == self._turn:
            self._soon.start()
        made.kind.stop()
        made.hide()
        if now:
            sip.delete(made)
        else:
            made.deleteLater()

    def remove(self, moon_id):
        self.kept[:] = [m for m in self.kept if m["id"] != moon_id]
        made = self.windows.pop(moon_id, None)
        if made is not None:
            self._let_go(made)
        if (kind := self._live.get(moon_id)) is not None:
            kind.stop()
            kind.going = False
        self.alerts.forget(moon_id)
        self.glances.follow()
        self.looks.forget(moon_id)
        self.numbers.forget(moon_id)
        self._left.pop(moon_id, None)
        self._watch_timers()
        self.save()
        self.tell_start_page()

    def take_away(self, moon_id):
        """(You asked.) Removed, and it can be undone until Eclipse quits."""
        at = next((i for i, m in enumerate(self.kept) if m["id"] == moon_id), None)
        if at is None:
            return
        entry = (at, self.kept[at])
        if entry[1]["track"]:
            self.numbers.of(entry[1])  # (read from its file, which goes, should it be undone)
        self.remove(moon_id)
        self.written.taken_away(entry[1])
        self.removed = [*self.removed[-9:], entry]
        self.changed.emit()
        self.window.toast(f"{called(entry[1])} is removed", lambda: self.bring_back(entry))

    def bring_back(self, entry=None):
        """The last one removed (or that one)."""
        entry = entry or (self.removed[-1] if self.removed else None)
        if entry not in self.removed:
            return
        at, moon = entry
        if full(self.kept, moon["kind"]):
            self.window.toast("There are as many Moons as there can be: remove one first")
            return
        self.removed.remove(entry)
        self.kept.insert(min(at, len(self.kept)), moon)
        self.numbers.back(moon)
        if (syncing := self.window.feature("sync")) is not None:
            syncing.sync.claim(f"moon:{moon['id']}")
        if len(mates := self.mates(moon)) > 1:  # (where its group is by now)
            first = next(m for m in mates if m is not moon)
            moon["space"], moon["away"] = first["space"], first["away"]
        self.show_all()
        self._watch_timers()
        self.save()
        self.tell_start_page()

    def close_all(self, now=False):
        """`now`: gone when this returns (Eclipse is quitting: a page has to go before its profile does)."""
        self.glances.stop()
        self._turns, self._turn = [], None
        for made in self.windows.values():
            if made.kind.PAGE and made.kind.there() and made.isVisible():
                self.looks.save(made.moon["id"], made.body.grab())
            self._let_go(made, now)
        for timer in (self._soon, self._late, self._arrived, self._leaving, self._pointing):
            timer.stop()
        self.windows.clear()


class MoonsFeature(Feature):
    name = "moons"

    def __init__(self, window):
        super().__init__(window)
        self.moons = Moons(window)
        self.net = None  # (what the native ones ask with: moon_native.ask_json)
        self._back_yet = False  # (they're out: till then, being in a Space brings none)
        self._again = None    # (the id of the Moon a piece is being picked for again)
        self._looking = None  # (…and till its page has loaded: what's waited for)
        self._picking = None  # (the tab a piece is being picked on, and the word its script answers with)
        self._panel = None    # (New Moon…: moon_panel.py)
        self.card = None      # (beside the piece that's held: moon_pick.PickCard)

    def ready(self):
        QApplication.instance().applicationStateChanged.connect(self.moons.app_state)
        QTimer.singleShot(1500, self._back)  # (once the window's up: each loads a page)

    def _back(self):
        if not sip.isdeleted(self.window):
            self.moons.looks.tidy({moon["id"] for moon in self.moons.kept})
            self.moons.numbers.tidy(self.moons.kept)
            self.moons.show_all(gently=True)
            self._back_yet = True

    def history_cleared(self):
        self.moons.looks.tidy()
        self.moons.numbers.clear()
        self.moons._left = {key: (at, None) for key, (at, _picture) in self.moons._left.items()}
        self.moons.redraw_cards()

    def space_deleted(self, space):
        self.moons.space_deleted(space)

    def shutdown(self):
        self.moons._alarm.stop()
        if (panel := self.panel()) is not None:
            panel.close()
        self.moons.stop_live(everything=True)
        self.moons.close_all(now=True)

    def theme_changed(self):
        for made in self.moons.windows.values():
            made.restyle()
        if (panel := self.panel()) is not None:
            panel.theme_changed()
        if self._back_yet and self.moons.kept:
            self.moons._arrived.start()  # (a Space's colors come with it, however you got there)

    def settings_pages(self):
        return [("moons", "ph.moon-stars", "Moons", self._settings_page, "privacy")]

    def _settings_page(self, settings):
        from .moon_settings import MoonsPage
        self._page = MoonsPage(self.moons, settings)
        return self._page

    def settings_shown(self, settings):
        page = getattr(self, "_page", None)
        if page is not None and not sip.isdeleted(page):
            page.fill()  # (a Space's name can have changed)

    # --- Making one -------------------------------------------------------------------------------------------

    def panel(self):
        """New Moon…, while it's open."""
        panel = self._panel  # (closed, it's still there for a moment)
        return panel if panel is not None and not sip.isdeleted(panel) and panel.isVisible() else None

    def open_panel(self):
        from .moon_panel import NewMoonPanel
        panel = self.panel()
        if panel is None:
            panel = self._panel = NewMoonPanel(self)
            panel.adjustSize()
            middle = panel.rect()
            middle.moveCenter(self.window.frameGeometry().center())
            panel.move(screens.fit(middle, screens.area_at(middle.center(), self.window)).topLeft())
        panel.refresh()
        panel.show()
        panel.raise_()
        panel.activateWindow()

    def tab_shown(self, tab):
        if (panel := self.panel()) is not None:
            panel.refresh()

    def _can_pick(self, tab) -> bool:
        view = getattr(tab, "view", None)
        return (view is not None and hasattr(view, "page") and tab.url.startswith(("http://", "https://"))
                and not view.page().profile().isOffTheRecord())

    def pick(self):
        """Point at a piece of the page you're on, and click it."""
        window, tab = self.window, self.window.current_tab
        if not self._can_pick(tab):
            window.toast("Open a web page first, then make a Moon from part of it")
            return
        if full(self.moons.kept, "page"):
            window.toast(f"{MOST} Moons at most: remove one first")
            return
        self._start_picking(tab)

    def _start_picking(self, tab, again=None):
        token = secrets.token_hex(8)  # (the script's in a world of its own: the page can't know this, or answer for it)
        self._stop_picking()
        self._picking, self._again = (tab, token), again and again["id"]
        tab.view.setFocus()
        tab.view.page().runJavaScript(pick_script(token, called(again) if again else ""), PagePiece.WORLD)

    def pick_again(self, what):
        """The page of the Moon that has `what` in it, to click where its piece is now. (A site's made over, say, and
        it can't be found.) It's the same Moon after, but for that."""
        window, moon = self.window, self._moon_of(what)
        if moon is None:
            return
        PagePiece.open_page(window, what)
        tab, until = window.current_tab, time.monotonic() + PICK_WAIT_S
        if self._looking is not None:
            self._looking.stop()
        look = self._looking = QTimer(self.moons, interval=200)

        def ready():
            if self._looking is not look or tab is not window.current_tab or moon not in self.moons.kept or \
                    time.monotonic() > until:
                look.stop()  # (you've gone somewhere else)
                look.deleteLater()
                if self._looking is look:
                    self._looking = None
            elif self._can_pick(tab) and tab.view.url().host() and not tab.view.page().isLoading():
                look.stop()
                look.deleteLater()
                self._looking = None
                self._start_picking(tab, moon)
        look.timeout.connect(ready)
        look.start()

    def _moon_of(self, what):
        return next((m for m in self.moons.kept if m["what"] is what), None)

    def console_message(self, tab, message):
        if self._picking is None or tab is not self._picking[0]:
            return False
        token = self._picking[1]
        if message == PICK_OVER + token:
            self._stop_picking()
            return True
        if message.startswith(PICK_HELD + token):
            self._held(tab.view, held_piece(message[len(PICK_HELD + token):], tab.view.zoomFactor()))
            return True
        if not message.startswith(PICKED + token):
            return False
        again = next((m for m in self.moons.kept if m["id"] == self._again), None) if self._again else None
        self._stop_picking()
        view = tab.view
        what, rect = picked_piece(message[len(PICKED + token):], tab.url, self._profile_of(tab), view.zoomFactor())
        if what is None:
            self.window.toast("That piece can't be a Moon")
            return True
        if again is not None:
            self.moons.move_to(again, what)
            self.window.toast(f"{called(again)} shows this piece now")
            return True
        width = self._first_size(view, rect.size()).width()
        made = self.moons.add("page", tab.label, what, width, view.mapToGlobal(rect.topLeft() + QPoint(24, 24)))
        if made is not None:
            self._say_made(made.moon)
        return True

    @staticmethod
    def _first_size(view, piece: QSize) -> QSize:
        """How big a Moon a piece this size makes (as MoonWindow.fit has it)."""
        area = (view.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        width = first_width(piece.width(), area.width())
        return QSize(width, min(max(round(piece.height() * width / max(piece.width(), 1)), SHORTEST),
                                round(area.height() * TALLEST)))

    def _held(self, view, held):
        """A piece of the page is held (or, None, let go of): the card beside it."""
        if held is None:
            if self.card is not None and not sip.isdeleted(self.card):
                self.card.hide()
            return
        if self.card is None or sip.isdeleted(self.card) or self.card.view is not view:
            self.card = PickCard(view, lambda piece: self._first_size(view, piece), lambda what: view.page().runJavaScript(
                f"window.__eclipseMoon?.{what}()", PagePiece.WORLD), again=self._again is not None)
        self.card.hold(*held)

    def _stop_picking(self):
        tab, self._picking, self._again = self._picking[0] if self._picking else None, None, None
        view = getattr(tab, "view", None)
        if view is not None and not sip.isdeleted(view):  # (still up there, if you've gone to pick on another tab)
            view.page().runJavaScript("window.__eclipseMoon?.()", PagePiece.WORLD)
        card, self.card = self.card, None
        if card is not None and not sip.isdeleted(card):  # (it can have gone with its page)
            card.hide()
            card.deleteLater()

    def _say_made(self, moon):
        self.window.toast(f"Your new Moon is {called(moon)} · double-click it to open its page")
        offer = native_for(moon)
        if offer is not None and NATIVE[offer[0]].SAME:
            self.moons.check(offer, lambda works: works and moon in self.moons.kept and self.window.toast(
                f"Your new Moon is {called(moon)}. Eclipse can show this one with no page, for far less memory",
                lambda: self.moons.make_native(*offer, instead_of=moon["id"]), NATIVE[offer[0]].OFFER))

    def _native_here(self):
        """(its name, how to make it) for the page you're on, if a native Moon knows it."""
        tab = self.window.current_tab
        offer = self.moons.known(native_at(tab.url)) if self._can_pick(tab) else None
        return offer and (NATIVE[offer[0]].COMMAND, lambda: self.moons.make_native(*offer))

    def _profile_of(self, tab):
        located = self.window.store.locate(tab)
        space = located[1] if located else None
        return space.profile if space is not None else DEFAULT_PROFILE

    def url_changed(self, tab, url):
        if self._picking is not None and tab is self._picking[0] and tab.view is not None and tab.view.page().isLoading():
            self._stop_picking()
        if tab is self.window.current_tab:
            self.tab_shown(tab)

    def load_finished(self, tab, ok):
        if ok and tab is self.window.current_tab:
            self._native_here()  # (so it's known by the time you'd look for it)

    def view_destroyed(self, tab):
        if self._picking is not None and tab is self._picking[0]:
            self._stop_picking()

    def downloads_listed(self):
        for kind in [*(made.kind for made in self.moons.windows.values()), *self.moons._live.values()]:
            if isinstance(kind, YOURS["downloads"]):
                kind.follow()

    def start_page_parts(self, space) -> list:
        away = [m for m in self.moons.away() if self.moons.belongs(m, space.id)] if PART not in hidden_parts(self.window.store) else []
        parts = [(PART, HiddenMoons(self.moons, away))] if away else []
        if moon_offer.wanted(self.moons):
            parts.append((moon_offer.PART, moon_offer.EclipseOffer(self.moons, self.make_eclipse)))
        return parts

    # --- Where it's offered -----------------------------------------------------------------------------------

    def page_menu(self, menu, request, view, tab):
        if tab is not None and tab is self.window.current_tab and self._can_pick(tab):
            menu_item(menu.addAction("Make a Moon…", self.pick), "page", "ph.moon")
            if (here := self._native_here()) is not None:
                menu_item(menu.addAction(*here), "page", "ph.moon")

    def commands(self):
        rows = [("Make a Moon from This Page", "ph.moon", self.pick)]
        if (here := self._native_here()) is not None:
            rows.append((here[0], "ph.moon", here[1]))
        if self.moons.here():
            rows.append(("Show Moons" if self.moons.hidden else "Hide Moons", "ph.moon-stars", self.toggle_hidden))
            if any(made.moon["pin"] == "off" for made in self.moons.shown()):
                rows.append(("Bring Moons to the Front", "ph.moon-stars", self.moons.bring_forward))
            if any(m["away"] for m in self.moons.here()) and not self.moons.hidden:
                rows.append(("Show Hidden Moons", "ph.moon-stars", lambda: self.moons.set_hidden(False)))
        rows.append(("Moon Settings", "ph.gear-six", lambda: self.window.open_settings("moons")))
        if self.moons.removed:
            rows.append(("Bring Back the Last Moon You Removed", "ph.arrow-counter-clockwise", self.moons.bring_back))
        return rows

    def _type(self, word):
        """⌘T, with "timer " in it, for you to say how long."""
        if not sip.isdeleted(self.window):
            bar = self.window.command_bar
            bar.open("new", f"{word} ")
            bar.input.end(False)  # (after it, and it isn't selected)

    def command_results(self, bar, query, seen):
        """"timer 10", "weather boston", "clock tokyo"; and "timer", or "moon", says there are those."""
        from .command_bar import Result
        if bar.mode != "new":
            return []
        typed = " ".join(query.lower().split()).removeprefix("new ")
        if ECLIPSE.fullmatch(typed):
            return [self._eclipse_row(Result, bar)]
        if DOWNLOADS.fullmatch(typed):
            return [self._downloads_row(Result, bar)]
        if NEXT_EVENT.fullmatch(typed) and NextEvent.can_be(self.window):
            return [self._event_row(Result, bar)]
        if typed in ("moo", "moon", "moons") or query.lower().split()[:1] == ["new"] and len(typed) > 1 and "moon".startswith(typed):
            new = Result("New Moon…", "All the kinds there are, with a picture of each", "Moon", bar._icon("ph.moon"),
                         lambda: QTimer.singleShot(0, self.open_panel))
            if typed not in ("moon", "moons"):
                return [new]
        words = [w for w in TYPED if typed in ("moon", "moons") or len(typed) >= 4 and w.startswith(typed)]
        if words:
            rows = [Result(f"New {w.title()} Moon", HINTS[w], "Moon", bar._icon(TYPED[w]),
                           lambda w=w: QTimer.singleShot(0, lambda: self._ask_for(w))) for w in words]
            if typed in ("moon", "moons"):
                rows.insert(0, new)
                rows += [self._downloads_row(Result, bar), self._eclipse_row(Result, bar)]
                if NextEvent.can_be(self.window):
                    rows.append(self._event_row(Result, bar))
            return rows
        found = typed_moon(query)
        if found is None:
            return []
        kind, what, title, icon = found
        return [Result(title, "In a small window of its own", "Moon", bar._icon(icon),
                       lambda: self.make_typed(kind, what))]

    def _eclipse_row(self, Result, bar):
        one = eclipse_days.next_eclipse(datetime.now(timezone.utc))[1]
        when = f"The next is {one.at.astimezone():%B} {one.at.astimezone().day}, {one.at.astimezone().year}, {one.where}" if one else ""
        return Result("New Eclipse Moon", when, "Moon", bar._icon("ph.sun"), self.make_eclipse)

    def _downloads_row(self, Result, bar):
        return Result("New Downloads Moon", "What's downloading, and how far it is", "Moon",
                      bar._icon("ph.download-simple"), self.make_downloads)

    def _event_row(self, Result, bar):
        return Result("New Next Event Moon", "Today's events, from Daybook", "Moon", bar._icon("ph.calendar-blank"),
                      self.make_event)

    def _ask_for(self, word):
        """A new one of those: a note's empty, to be written in; the rest are asked about in ⌘T."""
        if word == "note":
            self.make_typed("note", {"text": ""})
        else:
            self._type(word)

    def make_downloads(self):
        self.make("downloads", {})

    def make_event(self):
        self.make("event", {})

    def make_eclipse(self):
        self.make("eclipse", {})

    def make_typed(self, kind, what):
        self.make(kind, what)

    def make(self, kind, what, then=None):
        """One with no page in it, just asked for. `then`: as for Moons.make_native."""
        if kind == "timer":
            what = {**what, "until": time.time() + what["seconds"]}  # (from now, not from when it was typed)
        before = set(self.moons.windows)
        self.moons.make_native(kind, what, then=then)
        if kind == "eclipse":
            moon_offer.answered(self.window)
            self.moons.tell_start_page()
        if kind == "note" and not what["text"]:
            for key, made in self.moons.windows.items():
                if key not in before:
                    made.kind.open()

    def toggle_hidden(self):
        if not self.moons.kept:
            self.window.toast("There are no Moons yet", self.open_panel, "New Moon…")
            return
        if not self.moons.here():
            self.window.toast("Your Moons are in other Spaces")
            return
        self.moons.set_hidden(not self.moons.hidden)

    def menus(self, add, menus, bar):
        add(menus["View"], "New Moon…", "", self.open_panel)
        add(menus["View"], "Make a Moon from This Page…", "", self.pick)
        add(menus["View"], "Show / Hide Moons", KEYS, self.toggle_hidden)


FEATURE = MoonsFeature

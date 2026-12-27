# New Moon… (View menu, ⌘T, the start page's Hidden Moons): every sort of Moon in one place, each with a picture of what
# it looks like. A piece of the page you're on is at the top; the rest have no page in them (moon_native.py, moon_yours.py).
#
# Click one and it's made. The ones with something to ask (how long, which place, whose status) ask it here, under the
# pictures, and say here why they can't be made. The pictures are drawn by what draws the real ones (Drawn), with made-up
# words in them: nothing's looked up for them, nor anything of yours shown.

import datetime
import re
from types import SimpleNamespace

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (QAbstractButton, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
                             QWidget)

from . import screens
from .answers import find_zone
from .days import day_and_name
from .downloads import find_tool
from .moon_native import WIDE, Drawn, Eclipse, GitHubChecks, StatusPage, timer_seconds
from .moon_yours import NextEvent
from .motion import FadesIn
from .models import display_host
from .theme import stylesheet

ACROSS = 3  # (one more if they'd be over three rows: taller, what they ask was off the foot of a small screen)
PICTURE = QSize(190, 100)
NAME = 26  # (the room for its name, under the picture)
RADIUS = 10
LENGTHS = (5, 10, 25, 60)  # minutes

# (kind, its name, a face for its picture)
SORTS = [
    ("timer", "Timer", {"icon": "ph.timer", "title": "10 min timer", "big": "6:24", "small": "Ends at 3:45 PM", "done": 0.36}),
    ("weather", "Weather", {"icon": "ph.cloud-sun", "title": "Boston", "big": "72° Partly Cloudy", "small": "High 78° · Low 61°"}),
    ("clock", "Clock", {"icon": "ph.clock", "title": "Tokyo", "big": "9:41 AM", "small": "Friday · 14 hours ahead"}),
    ("countdown", "Countdown", {"icon": "ph.calendar-check", "title": "Biology paper", "big": "23 Days", "small": "Friday, Jan 15"}),
    ("note", "Note", {"icon": "ph.note-pencil", "title": "Note", "text": "Milk, eggs, coffee\nCall about the bike",
                      "tone": "plain"}),
    ("downloads", "Downloads", {"icon": "ph.download-simple", "title": "Downloading", "big": "Holiday Photos.zip",
                                "small": "Downloading 64%", "done": 0.64}),
    ("eclipse", "Eclipse", None),  # (the real one: it's the same for everybody)
    ("event", "Next Event", {"icon": "ph.calendar-blank", "title": "Up Next", "big": "Lunch with Sam",
                             "small": "12:30 PM · in 40 minutes"}),
    ("status", "Service Status", {"icon": "ph.heartbeat", "title": "A Service", "big": "Minor Outage", "tone": "busy",
                                  "rows": [("busy", "Sign In", "Slow")]}),
    ("github", "GitHub Checks", {"icon": "ph.github-logo", "title": "your-app", "big": "1 Failing", "tone": "bad",
                                 "small": "main · A new icon", "rows": [("bad", "Tests", "")]}),
]
# (what it asks, what's in the box till you type, what's under it)
ASKS = {
    "timer": ("How long?", "10, 1h 30m, 90s", ""),
    "weather": ("Where?", "Boston, or Paris, France", "Looked up with Open-Meteo."),
    "clock": ("Where?", "Tokyo", ""),
    "countdown": ("To what, and which day?", "Biology paper, Jan 15", ""),
    "status": ("Which status page?", "status.example.com", "Works with the status pages most services use."),
    "github": ("Which repo, or pull request?", "owner/repo, or its address", "Asked for through GitHub's command line tool, gh."),
}


def understood(kind, typed) -> tuple[dict | None, str]:
    """What's typed for one of ASKS: (its `what`, ""), or (None, what's wrong with it)."""
    typed = " ".join(typed.split())
    if not typed:
        return None, {"timer": "Say how long first", "countdown": "Say which day first", "status": "Type its address first",
                      "github": "Type the repo first"}.get(kind, "Type a place first")
    if kind == "timer":
        seconds = timer_seconds(typed)
        return ({"seconds": seconds, "left": seconds}, "") if seconds else (None, "Try 10, 1h 30m or 90s (100 hours at most)")
    if kind == "countdown":
        day, name = day_and_name(typed)
        if day and day < datetime.date.today().isoformat():
            return None, "That day has gone"
        return ({"day": day, "of": name}, "") if day else (None, "Put the day in it, as Jan 15, 1/15 or 2027-01-15")
    place = typed.title() if typed.islower() else typed
    if kind == "weather":
        return {"place": place}, ""
    if kind == "clock":
        zone = find_zone(typed)
        return ({"zone": zone, "place": place}, "") if zone else (None, f"Eclipse doesn't know the time in {place}. Try a big city")
    if kind == "status":
        what = StatusPage.clean({"url": typed if "://" in typed else f"https://{typed}"}) if "." in typed else None
        return (what, "") if what else (None, "That isn't the address of a page")
    if re.fullmatch(r"[\w.-]+/[\w.-]+", typed):
        typed = f"github.com/{typed}"
    what = GitHubChecks.offers(typed if "://" in typed else f"https://{typed}")
    return (what, "") if what else (None, "Type it as owner/repo, or paste a repo's or pull request's address")


class Sort(QAbstractButton):
    """One sort of Moon: its picture, and its name."""

    def __init__(self, panel, kind, name, face):
        super().__init__(panel)
        self.panel, self.kind = panel, kind
        self.setText(name)
        self.setAccessibleName(f"New {name} Moon")
        self.setProperty("own_focus", True)
        self.setCheckable(kind in ASKS)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(PICTURE.width() + 8, PICTURE.height() + 8 + NAME)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        drawn = Drawn()
        drawn.set_face(face or Eclipse.look(SimpleNamespace(what={"total": False}))[2])
        drawn.resize(PICTURE.width(), max(PICTURE.height(), round(drawn.tall() * PICTURE.width() / WIDE)))
        ratio = panel.devicePixelRatioF()
        self.picture = QPixmap(PICTURE * ratio)
        self.picture.setDevicePixelRatio(ratio)
        self.picture.fill(QColor("#1c1c1f"))
        drawn.render(self.picture)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):
        theme = self.panel.window_.theme
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if not self.isEnabled():
            p.setOpacity(0.4)
        box = QRectF(4, 4, PICTURE.width(), PICTURE.height())
        path = QPainterPath()
        path.addRoundedRect(box, RADIUS, RADIUS)
        p.setClipPath(path)
        p.drawPixmap(box.topLeft(), self.picture)
        p.setClipping(False)
        ring = self.isChecked() or self.hasFocus()
        color = QColor(theme.accent_text if ring else theme.panel_text)
        color.setAlphaF(1.0 if ring else 0.45 if self.underMouse() and self.isEnabled() else 0.14)
        p.setPen(QPen(color, 2 if ring else 1))
        out = 1.5 if ring else 0
        p.drawRoundedRect(box.adjusted(-out, -out, out, out), RADIUS + out, RADIUS + out)
        p.setPen(theme.panel_text)
        font = self.font()
        font.setPixelSize(12)
        p.setFont(font)
        p.drawText(QRectF(0, 8 + PICTURE.height(), self.width(), NAME - 6), Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()


class NewMoonPanel(FadesIn, QWidget):
    def __init__(self, feature):
        super().__init__(None, Qt.WindowType.Window)
        self.feature, self.moons, self.window_ = feature, feature.moons, feature.window
        self.kind = None  # (the sort that's being asked about)
        self._asked = 0   # (which answer is waited for: an earlier one, given up on, says nothing here)
        self.setWindowTitle("New Moon")
        self.setProperty("panel", True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setStyleSheet(stylesheet(self.window_.theme))
        v = QVBoxLayout(self)
        v.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(12)
        about = QLabel("A small window that floats over your other apps and stays up to date.")
        about.setObjectName("Hint")
        v.addWidget(about)

        piece = QFrame()
        piece.setObjectName("OptionsCard")
        row = QHBoxLayout(piece)
        row.setContentsMargins(14, 12, 12, 12)
        words = QVBoxLayout()
        words.setSpacing(2)
        title = QLabel("A Piece of This Page")
        title.setObjectName("InfoTitle")
        self.page = QLabel()
        self.page.setObjectName("Hint")
        self.page.setTextFormat(Qt.TextFormat.PlainText)
        words.addWidget(title)
        words.addWidget(self.page)
        row.addLayout(words, 1)
        self.pick = QPushButton("Pick It…")
        self.pick.setObjectName("Primary")
        self.pick.setAccessibleName("Pick a piece of this page")
        self.pick.clicked.connect(self._pick)
        row.addWidget(self.pick)
        v.addWidget(piece)

        self.full = QLabel()
        self.full.setObjectName("Hint")
        v.addWidget(self.full)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.sorts = {}
        there = [sort for sort in SORTS if not (sort[0] == "event" and not NextEvent.can_be(self.window_) or
                                                sort[0] == "github" and find_tool("gh") is None)]
        across = max(ACROSS, -(-len(there) // 3))
        for kind, name, face in there:
            sort = self.sorts[kind] = Sort(self, kind, name, face)
            sort.clicked.connect(lambda _on=False, k=kind: self.choose(k))
            grid.addWidget(sort, (len(self.sorts) - 1) // across, (len(self.sorts) - 1) % across)
        v.addLayout(grid)

        self.question = QFrame()
        self.question.setObjectName("OptionsCard")
        q = QVBoxLayout(self.question)
        q.setContentsMargins(14, 12, 12, 12)
        q.setSpacing(8)
        self.asks = QLabel()
        self.asks.setObjectName("InfoTitle")
        q.addWidget(self.asks)
        self.lengths = QWidget()
        quick = QHBoxLayout(self.lengths)
        quick.setContentsMargins(0, 0, 0, 0)
        for minutes in LENGTHS:
            button = QPushButton("1 hour" if minutes == 60 else f"{minutes} min")
            button.clicked.connect(lambda _on=False, m=minutes: self._make("timer", {"seconds": m * 60, "left": m * 60}))
            quick.addWidget(button)
        quick.addStretch(1)
        q.addWidget(self.lengths)
        line = QHBoxLayout()
        self.box = QLineEdit()
        self.box.returnPressed.connect(self._answer)
        self.box.textEdited.connect(lambda _text: self._say(""))
        self.make = QPushButton("Make Moon")
        self.make.setObjectName("Primary")
        self.make.clicked.connect(self._answer)
        line.addWidget(self.box, 1)
        line.addWidget(self.make)
        q.addLayout(line)
        self.says = QLabel()
        self.says.setObjectName("Hint")
        self.says.setWordWrap(True)
        self.says.setTextFormat(Qt.TextFormat.PlainText)
        q.addWidget(self.says)
        self.question.hide()
        v.addWidget(self.question)
        self.refresh()

    # --- How things stand ---------------------------------------------------------------------------------------

    def refresh(self):
        """The page you're on, and whether there's room for more."""
        from .moons import MOST, MOST_NATIVE, full
        tab = self.window_.current_tab
        can, kept = self.feature._can_pick(tab), self.moons.kept
        room = not full(kept, "page")
        said = ("Open a web page first, then pick a score, a price or anything else on it." if not can else
                f"There are {MOST} already: remove one first." if not room else
                f"From {display_host(tab.url)}: a score, a price, anything on it, still live.")
        self.page.setText(said)
        self.pick.setEnabled(can and room)
        crowded = full(kept, "timer")
        self.full.setText(f"There are {MOST_NATIVE} of these already: remove one first.")
        self.full.setVisible(crowded)
        for sort in self.sorts.values():
            sort.setEnabled(not crowded)
        if crowded:
            self._ask_nothing()

    def theme_changed(self):
        self.setStyleSheet(stylesheet(self.window_.theme))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.isVisible():  # (what it asks is under the pictures: it's taller now)
            QTimer.singleShot(0, self._keep_on_screen)

    def _keep_on_screen(self):
        if not sip.isdeleted(self):
            frame = self.frameGeometry()
            self.move(screens.fit(frame, screens.area_at(frame.center(), self)).topLeft())

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.refresh()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    # --- Making one ----------------------------------------------------------------------------------------------

    def _pick(self):
        self.close()
        self.window_.raise_()
        self.window_.activateWindow()
        self.feature.pick()

    def choose(self, kind):
        """A sort's been clicked: made, or asked about."""
        if kind not in ASKS:
            self._ask_nothing()
            self._make(kind, {"text": ""} if kind == "note" else {})
            return
        self._asked += 1
        self.kind = kind
        for key, sort in self.sorts.items():
            sort.setChecked(key == kind)
        asks, hint, _under = ASKS[kind]
        self.asks.setText(asks)
        self.box.setAccessibleName(asks)
        self.box.setPlaceholderText(hint)
        self.box.setText(self._here(kind))
        self.lengths.setVisible(kind == "timer")
        self._say("")
        self._wait(False)
        self.question.show()
        self.box.setFocus()
        self.box.selectAll()

    def _here(self, kind) -> str:
        """The address of the page you're on, if it's one there could be this sort about."""
        from .moons import native_at
        tab = self.window_.current_tab
        offer = native_at(tab.url) if kind in ("status", "github") and self.feature._can_pick(tab) else None
        return tab.url if offer is not None and offer[0] == kind else ""

    def _ask_nothing(self):
        self._asked += 1
        self.kind = None
        self.question.hide()
        for sort in self.sorts.values():
            sort.setChecked(False)

    def _say(self, problem):
        under = problem or (ASKS[self.kind][2] if self.kind else "")
        self.says.setText(under)
        self.says.setVisible(bool(under))

    def _wait(self, on):
        self.make.setEnabled(not on)
        self.make.setText("Looking…" if on else "Make Moon")

    def _answer(self):
        if self.kind is None or not self.make.isEnabled():
            return
        what, wrong = understood(self.kind, self.box.text())
        if what is None:
            self._say(wrong)
        else:
            self._make(self.kind, what)

    def _make(self, kind, what):
        self._asked += 1
        asked = self._asked

        def done(wrong):
            if sip.isdeleted(self) or not self.isVisible():
                if wrong:
                    self.window_.toast(wrong)
            elif asked != self._asked:
                pass  # (another sort's being asked about by now)
            elif not wrong:
                self.close()
            elif self.kind is None:
                self.window_.toast(wrong)
            else:
                self._wait(False)
                self._say(wrong)
        self._wait(True)
        self.feature.make(kind, what, done)

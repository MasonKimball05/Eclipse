# Showing a presentation (slides.py). Full screen, one slide at a time; with a second screen, the slides are on that one and yours
# has the notes, what's next and how long it's been. Rehearsing is that by itself, in a window.
#
# On: → ↓ space, Return, Page Down or a click. Back: ← ↑ Page Up, ⌫ or a right-click. B: black. Home, End. Esc: done.

import copy
import time

from PyQt6 import sip
from PyQt6.QtCore import QObject, QPointF, QRectF, QSizeF, Qt, QTime, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from . import slide_view
from .stay_awake import Screen as Awake

FULL = True  # (False in tests: nothing takes over the screen)
HIDE_MS = 2000
ON = (Qt.Key.Key_Right, Qt.Key.Key_Down, Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_PageDown, Qt.Key.Key_N)
BACK = (Qt.Key.Key_Left, Qt.Key.Key_Up, Qt.Key.Key_PageUp, Qt.Key.Key_Backspace, Qt.Key.Key_P)


def clock(seconds) -> str:
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes // 60}:{minutes % 60:02}:{seconds:02}" if minutes >= 60 else f"{minutes}:{seconds:02}"


class Show(QObject):
    """One going on: which slide it's at, and the windows it's in. `ended` says which it was at."""
    moved = pyqtSignal()
    ended = pyqtSignal(int)

    def __init__(self, window, store, one, at=0, rehearse=False):
        super().__init__(window)
        self.deck = slide_view.Deck(store, copy.deepcopy(one))  # (as it is now, whatever comes from another computer meanwhile)
        self.at, self.dark, self.over, self.started = min(max(at, 0), max(0, len(self.deck) - 1)), False, False, time.monotonic()
        self.awake = Awake()
        self.awake.keep(True)
        here = window.screen()
        other = next((s for s in QGuiApplication.screens() if s is not here and s.geometry() != here.geometry()), None)
        self.stage = self.speaker = None
        if rehearse:
            self.speaker = Speaker(self, "Rehearse")
            self.speaker.resize(1040, 660)
            self.speaker.show()
        else:
            self.stage = Stage(self)
            _fill(self.stage, other or here)
            if other is not None:
                self.speaker = Speaker(self, "Your Notes")
                _fill(self.speaker, here)
        if FULL:
            (self.speaker or self.stage).activateWindow()

    def go(self, i):
        self.dark, self.at = False, min(max(i, 0), len(self.deck))  # (past the last: the end)
        self.moved.emit()

    def key(self, key) -> bool:
        if key in ON:
            self.go(self.at + 1)
        elif key in BACK:
            self.go(self.at - 1)
        elif key == Qt.Key.Key_Home:
            self.go(0)
        elif key == Qt.Key.Key_End:
            self.go(len(self.deck) - 1)
        elif key in (Qt.Key.Key_B, Qt.Key.Key_Period):
            self.dark = not self.dark
            self.moved.emit()
        elif key == Qt.Key.Key_Escape:
            self.end()
        else:
            return False
        return True

    def end(self):
        if self.over:
            return
        self.over = True
        self.awake.keep(False)
        for window in (self.stage, self.speaker):
            if window is not None and not sip.isdeleted(window):
                window.close()
        self.ended.emit(min(self.at, len(self.deck) - 1))
        self.deleteLater()


def _fill(window, screen):
    window.setGeometry(screen.geometry() if FULL else window.geometry())
    window.showFullScreen() if FULL else window.show()


class Stage(QWidget):
    """What the audience sees."""

    def __init__(self, show):
        super().__init__(None, Qt.WindowType.Window)
        self.show_ = show
        self.setWindowTitle(show.deck.one["name"])
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.resize(960, 540)
        self.quiet = QTimer(self, singleShot=True, interval=HIDE_MS, timeout=lambda: self.setCursor(Qt.CursorShape.BlankCursor))
        self.quiet.start()
        show.moved.connect(self._moved)
        self._moved()

    def _moved(self):
        deck, at = self.show_.deck, self.show_.at
        self.setAccessibleName("The end" if at >= len(deck) else f"Slide {at + 1} of {len(deck)}: {deck.slides[at]['title']}")
        self.update()

    def paintEvent(self, _event):
        p, show = QPainter(self), self.show_
        p.fillRect(self.rect(), QColor("#000000"))
        if show.dark:
            return
        if show.at >= len(show.deck):
            p.setPen(QColor("#8a8a92"))
            p.setFont(slide_view.font(18))
            p.drawText(self.rect().adjusted(0, 0, 0, -40), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, "The end. Press Esc to go back")
            return
        show.deck.paint(p, show.at, slide_view.fitted(QSizeF(slide_view.WIDE, slide_view.TALL), QRectF(self.rect())))

    def keyPressEvent(self, event):
        self.show_.key(event.key()) or super().keyPressEvent(event)

    def mouseMoveEvent(self, _event):
        self.unsetCursor()
        self.quiet.start()

    def mousePressEvent(self, event):
        self.show_.go(self.show_.at + (-1 if event.button() == Qt.MouseButton.RightButton else 1))

    def closeEvent(self, event):
        super().closeEvent(event)
        self.show_.end()


class Small(QWidget):
    """A slide of the show, on the speaker's screen: `ahead` of the one that's up."""

    def __init__(self, show, ahead):
        super().__init__()
        self.show_, self.ahead = show, ahead
        self.setMinimumSize(200, 112)

    def paintEvent(self, _event):
        p, show, i = QPainter(self), self.show_, self.show_.at + self.ahead
        room = slide_view.fitted(QSizeF(slide_view.WIDE, slide_view.TALL), QRectF(self.rect()))
        room.moveTopLeft(QPointF(0, 0))
        if i < len(show.deck) and not (show.dark and not self.ahead):
            show.deck.paint(p, i, room)
            return
        p.fillRect(room, QColor("#000000"))
        p.setPen(QColor("#8a8a92"))
        p.setFont(slide_view.font(15))
        p.drawText(room, Qt.AlignmentFlag.AlignCenter, "The screen is black. Press B" if show.dark and not self.ahead else "The end")


class Speaker(QWidget):
    """What you see: this slide and the next, what to say, and the time."""

    def __init__(self, show, title):
        super().__init__(None, Qt.WindowType.Window)
        self.show_ = show
        self.setWindowTitle(f"{title}: {show.deck.one['name']}")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setObjectName("Speaker")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet("#Speaker { background: #24262e; } QLabel { color: #f2f2f5; background: transparent; } QLabel#Dim { color: #a2a4ae; font-size: 14px; } "
                           "QPlainTextEdit { background: transparent; color: #f2f2f5; border: none; font-size: 22px; } "
                           "QPushButton { background: #3a3d48; color: #f2f2f5; border: none; border-radius: 8px; padding: 8px 14px; font-size: 14px; } QPushButton:hover { background: #4a4e5c; }")
        self.resize(1040, 660)
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 18, 24, 18)
        v.setSpacing(12)
        top = QHBoxLayout()
        self.time = QPushButton("0:00")
        self.time.setToolTip("How long it's been. Click to start again from 0")
        self.time.setStyleSheet("font-size: 28px; font-weight: 600; background: transparent; padding: 0;")
        self.time.clicked.connect(self._again)
        self.where, self.now = QLabel(), QLabel()
        for label in (self.where, self.now):
            label.setObjectName("Dim")
        top.addWidget(self.time)
        top.addStretch(1)
        top.addWidget(self.where)
        top.addStretch(1)
        top.addWidget(self.now)
        v.addLayout(top)
        across = QHBoxLayout()
        across.setSpacing(20)
        self.this, self.next = Small(show, 0), Small(show, 1)
        across.addWidget(self.this, 3)
        side = QVBoxLayout()
        ahead = QLabel("Next")
        ahead.setObjectName("Dim")
        side.addWidget(ahead)
        side.addWidget(self.next, 1)
        across.addLayout(side, 2)
        v.addLayout(across, 5)
        self.notes = QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setAccessibleName("What to say")
        self.notes.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        v.addWidget(self.notes, 4)
        row = QHBoxLayout()
        for words, action in (("← Back", lambda: show.go(show.at - 1)), ("Next →", lambda: show.go(show.at + 1)), ("Black (B)", lambda: show.key(Qt.Key.Key_B))):
            row.addWidget(self._button(words, action))
        row.addStretch(1)
        row.addWidget(self._button("End (Esc)", show.end))
        v.addLayout(row)
        self.time.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tick = QTimer(self, interval=500, timeout=self._tick)
        self.tick.start()
        show.moved.connect(self._moved)
        self._moved()
        self._tick()

    @staticmethod
    def _button(words, action):
        button = QPushButton(words)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # (the keys go from slide to slide)
        button.clicked.connect(lambda _on=False: action())
        return button

    def _again(self):
        self.show_.started = time.monotonic()
        self._tick()

    def _tick(self):
        self.time.setText(clock(time.monotonic() - self.show_.started))
        self.now.setText(self.locale().toString(QTime.currentTime(), self.locale().FormatType.ShortFormat))

    def _moved(self):
        deck, at = self.show_.deck, self.show_.at
        self.where.setText(f"Slide {at + 1} of {len(deck)}" if at < len(deck) else "The end")
        said = deck.slides[at]["notes"].strip() if at < len(deck) else ""
        self.notes.setPlainText(said or ("Nothing written to say for this one." if at < len(deck) else "That's all of them."))
        self.this.update()
        self.next.update()

    def keyPressEvent(self, event):
        self.show_.key(event.key()) or super().keyPressEvent(event)

    def closeEvent(self, event):
        super().closeEvent(event)
        self.show_.end()

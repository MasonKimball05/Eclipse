# An Eclipse Moon, offered once: a row on the start page with how long there is to the next one, Add It and a ✕. Either
# is the end of it, as is making one yourself, and so is leaving it there for a day: it isn't asked again.

import time
from datetime import datetime, timezone

from PyQt6.QtCore import QPointF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget

from . import eclipse_days, moon_sky, storage
from .shortcuts import for_here

SETTING = "eclipse_moon_offered"  # (when it was first seen; or 1, once it's answered)
PART = "offer"  # (not one of start_view.PARTS: it goes by itself)
LASTS = 24 * 3600
SEEN_MS = 2000  # (up this long, it's been seen: not as the start page goes by while Eclipse opens)


def wanted(moons) -> bool:
    settings = moons.window.store.settings
    seen = settings.get(SETTING)
    if storage.throwaway() or any(moon["kind"] == "eclipse" for moon in moons.kept):
        return False  # (nor in tests, nor --fresh)
    if SETTING in settings and not (isinstance(seen, (int, float)) and 0 <= time.time() - seen < LASTS):
        return False
    return eclipse_days.next_eclipse(datetime.now(timezone.utc))[1] is not None


def answered(window):
    if window.store.settings.get(SETTING) != 1:
        window.store.settings[SETTING] = 1
        window.store.schedule_save()


class Sky(QWidget):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.setFixedSize(48, 48)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(moon_sky.SKY))
        painter.drawRoundedRect(self.rect(), 10, 10)
        moon_sky.paint(painter, QPointF(24, 24), 12, self.kind, 0.74)
        painter.end()


class EclipseOffer(QWidget):
    def __init__(self, moons, make):
        """make(): makes one."""
        super().__init__()
        self.moons, self._make = moons, make
        self.setObjectName("StartBanner")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        now = datetime.now(timezone.utc)
        one = eclipse_days.next_eclipse(now)[1]
        days = (one.at.astimezone().date() - now.astimezone().date()).days
        when = "today" if days <= 0 else "tomorrow" if days == 1 else f"in {days} days"
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 10, 8, 10)
        row.setSpacing(12)
        row.addWidget(Sky(one.kind))
        words = QVBoxLayout()
        words.setSpacing(2)
        for text, name in ((f"The next solar eclipse is {when}", "StartOfferTitle"),
                           ("An Eclipse Moon counts down to it in a small window.", "StartBannerText")):
            label = QLabel(text)
            label.setObjectName(name)
            label.setWordWrap(True)
            words.addWidget(label)
        row.addLayout(words, 1)
        self.add = QPushButton("Add It")
        self.add.setObjectName("StartBannerButton")
        self.add.setAccessibleName("Add an Eclipse Moon")
        self.add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add.clicked.connect(self._add)
        row.addWidget(self.add)
        self.close_btn = QToolButton()
        self.close_btn.setObjectName("StartBannerClose")
        self.close_btn.setText("✕")
        self.close_btn.setToolTip(for_here("No thanks (type eclipse in ⌘T if you'd like one later)"))
        self.close_btn.setAccessibleName("No thanks")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self._no)
        row.addWidget(self.close_btn)
        self._seen = QTimer(self, singleShot=True, interval=SEEN_MS, timeout=self._been_seen)

    def showEvent(self, event):
        super().showEvent(event)
        self._seen.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._seen.stop()

    def _been_seen(self):
        store = self.moons.window.store
        if self.moons.window.content.blank and SETTING not in store.settings:  # (it can be up behind a page)
            store.settings[SETTING] = time.time()
            store.schedule_save()

    def _add(self):
        self._make()
        self.moons.window.toast(for_here("Drag it anywhere · Make a Moon… in ⌘T makes one from part of a page"))

    def _no(self):
        answered(self.moons.window)
        self.hide()

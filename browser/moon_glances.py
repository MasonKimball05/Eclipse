# Hidden Moons of a page still tell you when they change (moon_alerts.py). Its page was let go when you hid it, so it's
# loaded for a few seconds each time it's due, as often as the Moon reloads by itself: never on your screen, without a
# sound, one at a time. What it says is heard as if it were out, its picture on the start page is taken again, and the
# page is let go.
#
# One set never to reload isn't looked at: it's one you use, or you said so.

import time

from PyQt6 import sip
from PyQt6.QtCore import QObject, Qt, QTimer
from PyQt6.QtWidgets import QWidget

from .moon_kinds import DRAWN_MS, SAVING, PagePiece

TICK_MS = 20_000
LONGEST_MS = 45_000  # (its piece isn't there, or the site doesn't answer: let go, and tried again when it's next due)
NEXT_MS = 1000


class Glance(PagePiece):
    """The piece, for as long as it takes to hear what it says."""

    QUIET = True

    def start(self):
        self._open_page()

    def rest(self):
        pass


class Glances(QObject):
    def __init__(self, moons):
        super().__init__(moons)
        self.moons = moons
        self.at = {}  # {a Moon's id: when it was last looked at}
        self.moon = self.kind = self.holder = None  # (the one being looked at)
        self._timer = QTimer(self, interval=TICK_MS, timeout=self.tick)
        self._soon = QTimer(self, singleShot=True, interval=NEXT_MS, timeout=self.tick)
        self._late = QTimer(self, singleShot=True, interval=LONGEST_MS, timeout=self.let_go)
        self._seen = QTimer(self, singleShot=True, interval=DRAWN_MS, timeout=self._heard)

    def wanted(self, moon) -> bool:
        what = moon["what"]
        return (moon["kind"] == "page" and self.moons.unseen(moon) and moon["alert"] and bool(what["reload"])
                and PagePiece.can_tell(what) and moon in self.moons.kept)

    def follow(self):
        """Which are hidden, or to be told of, may have changed."""
        if self.moon is not None and not self.wanted(self.moon):
            self.let_go()
        ids = {moon["id"] for moon in self.moons.kept if self.wanted(moon)}
        self.at = {key: at for key, at in self.at.items() if key in ids}
        if not ids:
            self._timer.stop()
            self._soon.stop()
        elif not self._timer.isActive():
            self._timer.start()

    def looked(self, moon):
        """It's known what it says (it was out till now)."""
        self.at[moon["id"]] = time.monotonic()

    def _wait(self, moon) -> float:
        saver = self.moons.window.feature("power_saver")
        return moon["what"]["reload"] * 60 * (SAVING if saver is not None and saver.saving else 1)

    def tick(self):
        """The one that's been due the longest."""
        if self.moon is not None:
            return
        now = time.monotonic()
        late = [(now - self.at[m["id"]] - self._wait(m) if m["id"] in self.at else float("inf"), i, m)
                for i, m in enumerate(self.moons.kept) if self.wanted(m)]
        due = [entry for entry in late if entry[0] >= -5]
        if due:
            self._look(max(due, key=lambda entry: (entry[0], -entry[1]))[2])

    def _look(self, moon):
        self.moon = moon
        holder = self.holder = QWidget(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        # (up as far as the page knows, so it's laid out and drawn; and nowhere on your screen)
        holder.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        holder.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        holder.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        kind = self.kind = Glance(self.moons.window, moon["what"], holder)
        kind.widget.setParent(holder)
        kind.changed.connect(self._fit)
        kind.kept.connect(self.moons.save)
        self.moons.alerts.connect(moon, kind)
        kind.says.connect(lambda *_: self._seen.start())  # (after Alerts has heard it)
        self._fit()
        kind.start()
        holder.show()
        self._late.start()

    def _fit(self):
        if self.kind is not None:
            size = self.moons.size_for(self.kind, self.moon, self.moons.window)
            self.holder.resize(size)
            self.kind.lay_out(size)

    def _heard(self):
        moon = self.moon
        if moon is None:
            return
        self.moons.looks.hold(moon["id"], self.kind.widget.grab())
        self.let_go()
        self.moons.redraw_cards()

    def let_go(self, now=False):
        """`now`: its page is gone when this returns (Eclipse is quitting)."""
        self._late.stop()
        self._seen.stop()
        moon, kind, holder = self.moon, self.kind, self.holder
        self.moon = self.kind = self.holder = None
        if moon is None or sip.isdeleted(holder):
            return
        self.at[moon["id"]] = time.monotonic()
        kind.stop()
        holder.hide()
        if now:
            sip.delete(holder)
        else:
            holder.deleteLater()
            self._soon.start()  # (another may be due)

    def stop(self):
        self._timer.stop()
        self._soon.stop()
        self.let_go(now=True)
        self._soon.stop()

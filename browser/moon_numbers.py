# "Remember Its Number", in the menu of a Moon of a piece of a page: a price or a score, each time it changes, drawn as a
# line along the Moon's foot with its lowest and highest. Tell Me When can then offer "It's the Lowest Yet".
#
# Only for a Moon you ask it of. Which number is as moon_rules.py has it (`track` in the Moon's record), read once what the
# Moon says has held still, so a page half put together isn't a price of $0. What's kept is the numbers and when they
# changed, and none of the page's words: in a file each, beside the Moons' pictures, that only your account can open. It
# goes when the Moon does, or you say so, or you clear your history.

import hashlib
import time

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from . import moon_rules, prompts, storage
from .moon_cards import called
from .moon_looks import FOLDER
from .timefmt import portable

STRIP = 46       # how much taller it makes the Moon
MOST_SEEN = 400  # (then the older half is thinned out; the lowest and the highest are kept apart)
MOST_CHOICES = 6
ROOMY = 190      # (narrower, "Lowest" is an arrow)
INK, QUIET, GROUND = QColor(255, 255, 255, 225), QColor(255, 255, 255, 150), QColor("#1c1c1f")
YET = {"lowest": "Lowest yet", "highest": "Highest yet"}


def _pair(data) -> list | None:
    number = lambda n: isinstance(n, (int, float)) and not isinstance(n, bool) and abs(n) < 1e15
    return [float(n) for n in data] if isinstance(data, list) and len(data) == 2 and all(map(number, data)) else None


def clean_seen(data) -> dict | None:
    """What a Moon's file says, checked, or None."""
    data = data if isinstance(data, dict) else {}
    seen = [pair for pair in map(_pair, data["seen"]) if pair] if isinstance(data.get("seen"), list) else []
    if not seen:
        return None
    seen = sorted(seen[-MOST_SEEN:])
    ends = [pair for pair in (_pair(data.get("low")), _pair(data.get("high"))) if pair] + seen
    return {"seen": seen, "low": min(ends, key=lambda p: p[1]), "high": max(ends, key=lambda p: p[1])}


def add_seen(record, value, now) -> tuple[dict, str | None]:
    """(the record with `value` in it, "lowest" or "highest" if it's never been that)."""
    if record is None:
        return {"seen": [[now, value]], "low": [now, value], "high": [now, value]}, None
    seen, new = record["seen"], None
    if value == seen[-1][1]:
        return record, None
    seen = [*seen, [max(now, seen[-1][0]), value]]
    if len(seen) > MOST_SEEN:
        half = len(seen) // 2
        seen = seen[:half:2] + seen[half + half % 2:]
    record = {**record, "seen": seen}
    if value < record["low"][1]:
        record["low"], new = [now, value], "lowest"
    elif value > record["high"][1]:
        record["high"], new = [now, value], "highest"
    return record, new


def day(at, now=None) -> str:
    """ "2:40 PM" today, or else "Dec 12"."""
    then, today = time.localtime(at), time.localtime(now)
    return time.strftime(portable("%-I:%M %p" if then[:3] == today[:3] else "%b %-d" if then[0] == today[0] else
                                  "%b %-d, %Y"), then)


class Numbers(QObject):
    def __init__(self, moons):
        super().__init__(moons)
        self.moons = moons
        self.held = {}  # {a Moon's id: its record}

    @staticmethod
    def _path(moon_id):
        # (a name of its own, as in moon_looks.py)
        return storage.data_dir() / FOLDER / (hashlib.sha256(moon_id.encode()).hexdigest()[:32] + ".json")

    def of(self, moon) -> dict | None:
        key = moon["id"]
        if key not in self.held:
            self.held[key] = clean_seen(storage.read_json(self._path(key)))
        return self.held[key]

    def _keep(self, moon, record):
        self.held[moon["id"]] = record
        try:
            storage.private_folder(self._path("").parent)
            storage.write_json(self._path(moon["id"]), record, private=True)
        except OSError:
            pass  # (no room for it, say)

    def hear(self, moon, words) -> str | None:
        """What it says now. "lowest" or "highest", if its number's never been that."""
        now = moon_rules.now(moon["track"], words)
        if now is None or not now.value and moon_rules.is_money(now.unit):  # (a price of nothing is a page not ready)
            return None
        was = self.of(moon)
        record, new = add_seen(was, now.value, time.time())
        if record is not was:
            self._keep(moon, record)
            self.redraw(moon)
        return new

    def redraw(self, moon):
        made = self.moons.windows.get(moon["id"])
        if made is not None:
            made.trail.refresh()

    # --- Its files ------------------------------------------------------------------------------------------------

    def forget(self, moon_id):
        """(Held till Eclipse quits, should it be undone.)"""
        self._path(moon_id).unlink(missing_ok=True)

    def back(self, moon):
        """It was undone."""
        if moon["track"] and self.held.get(moon["id"]):
            self._keep(moon, self.held[moon["id"]])

    def clear(self):
        for path in (storage.data_dir() / FOLDER).glob("*.json"):
            path.unlink(missing_ok=True)
        self.held.clear()
        for made in self.moons.windows.values():
            made.trail.refresh()

    def tidy(self, moons):
        """Only the files of these."""
        keep = {self._path(m["id"]).name for m in moons if m["track"]}
        for path in (storage.data_dir() / FOLDER).glob("*.json"):
            if path.name not in keep:
                path.unlink(missing_ok=True)

    # --- Asked for, or not any more -------------------------------------------------------------------------------

    def fill_menu(self, menu, moon):
        act = self.moons.window._act
        if not moon["track"]:
            act(menu, "ph.chart-line", "Remember Its Number…", lambda: self.ask(moon))
            return
        sub = self.moons.window._submenu(menu, "ph.chart-line", "Its Number")
        act(sub, "ph.crosshair", "Another Number…", lambda: self.ask(moon))
        act(sub, "ph.arrow-counter-clockwise", "Start Over from Now", lambda: self.start_over(moon))
        act(sub, "ph.x", "Stop Remembering It", lambda: self.stop(moon))

    def ask(self, moon):
        """Which of the numbers in it?"""
        window, words = self.moons.window, self.moons.alerts.words_of(moon)
        ones = moon_rules.each(words)
        if not ones:
            window.toast(f"There's no number in {called(moon)}" if words.strip() else
                         f"Eclipse hasn't read {called(moon)} yet: {'bring it out first' if moon['away'] else 'try again in a moment'}")
            return

        def chosen(index):
            if moon in self.moons.kept:
                self.follow(moon, moon_rules.tracked(ones[index], words), words)
        if len(ones) == 1:
            chosen(0)
            return
        name = lambda n: n.text if moon_rules.is_money(n.unit) else " ".join(filter(None, (n.near[0], n.text, n.near[1])))
        prompts.choose(window, "Which Number?", "Which number should it remember?",
                       [name(n) for n in ones[:MOST_CHOICES]], chosen)

    def follow(self, moon, track, words):
        self.forget(moon["id"])
        self.held[moon["id"]] = None
        moon["track"] = track
        self.hear(moon, words)
        self._changed(moon)
        kind = self.moons.kind_of(moon["id"])
        self.moons.window.toast(f"{called(moon)} remembers its number from now on{self.moons.alerts._often(moon, kind)}")

    def start_over(self, moon):
        self.follow(moon, moon["track"], self.moons.alerts.words_of(moon))

    def stop(self, moon):
        was = {key: moon[key] for key in ("track", "alert", "rule")}
        if moon["rule"] is not None and moon["rule"]["when"] in YET:  # (it can't be told without them)
            moon["alert"], moon["rule"] = False, None
        moon["track"] = None
        self.forget(moon["id"])
        self._changed(moon)

        def undo():
            if moon in self.moons.kept and moon["track"] is None:
                moon.update(was)
                self.back(moon)
                self._changed(moon)
        self.moons.window.toast(f"{called(moon)}’s numbers are forgotten", undo)

    def _changed(self, moon):
        self.moons.save()
        kind = self.moons.kind_of(moon["id"])
        if kind is not None:
            kind.tell(self.moons.alerts.listens(moon))
        made = self.moons.windows.get(moon["id"])
        if made is not None:
            made.fit()
            made.settle()  # (taller, it's kept on the screen)
        self.redraw(moon)
        self.moons.watch_hidden()


class Trail(QWidget):
    """The line, along a Moon's foot: its number over time. It holds till it changes, so the line is in steps."""

    def __init__(self, parent, numbers, moon):
        super().__init__(parent)
        self.numbers, self.moon = numbers, moon
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.at = None  # (where the pointer is over it)
        self.refresh()

    def refresh(self):
        record = self.numbers.of(self.moon) if self.moon["track"] else None
        self.setAccessibleName("Its number: nothing yet" if record is None else ", ".join(
            [f"Its number: {self.put(record['seen'][-1])}", *(f"{name} {self.put(record[key])} on {day(record[key][0])}"
                                                               for key, name in (("low", "lowest"), ("high", "highest")))]))
        self.update()

    def put(self, pair) -> str:
        return moon_rules.limit({"than": pair[1], "unit": self.moon["track"]["unit"]})

    def point(self, x):
        """The pointer's there (None: it's gone)."""
        if x != self.at:
            self.at = x
            self.update()

    def words(self, record, now) -> tuple[str, str]:
        """What's at its left and right."""
        if record is None:
            return "No number yet", ""
        if record["low"][1] == record["high"][1]:
            return f"{self.put(record['low'])} since {day(record['seen'][0][0], now)}", ""
        low, high = ("Lowest", "Highest") if self.width() >= ROOMY else ("↓", "↑")
        return f"{low} {self.put(record['low'])}", f"{high} {self.put(record['high'])}"

    def paintEvent(self, _event):
        p, now = QPainter(self), time.time()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), GROUND)
        p.fillRect(QRectF(0, 0, self.width(), 1), QColor(255, 255, 255, 30))
        record = self.numbers.of(self.moon) if self.moon["track"] else None
        plot = QRectF(10, 23, self.width() - 22, STRIP - 32)
        left, right = self.words(record, now)
        spot = None
        if record is not None:
            seen = record["seen"]
            start, low, high = seen[0][0], record["low"][1], record["high"][1]
            span = max(now - start, 1)
            across = lambda at: plot.left() + (min(max(at, start), now) - start) / span * plot.width()
            up = lambda v: plot.center().y() if high == low else plot.bottom() - (v - low) / (high - low) * plot.height()
            path = QPainterPath(QPointF(plot.left(), up(seen[0][1])))
            for (_, before), (at, value) in zip(seen, seen[1:]):
                path.lineTo(across(at), up(before))
                path.lineTo(across(at), up(value))
            path.lineTo(plot.right(), up(seen[-1][1]))
            color = QColor(self.numbers.moons.window.theme.accent)
            if color.lightnessF() < 0.62:  # (seen on the dark)
                color = QColor.fromHslF(max(color.hslHueF(), 0), color.hslSaturationF(), 0.68)
            p.setPen(QPen(color, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path)
            if self.at is None:
                spot = QPointF(plot.right(), up(seen[-1][1]))
            else:
                when = start + min(max((self.at - plot.left()) / max(plot.width(), 1), 0), 1) * span
                there = next((pair for pair in reversed(seen) if pair[0] <= when), seen[0])
                spot = QPointF(across(when), up(there[1]))
                p.setPen(QPen(QUIET, 1))
                p.drawLine(QPointF(spot.x(), plot.top() - 3), QPointF(spot.x(), plot.bottom() + 3))
                left, right = self.put(there), f"{'since ' if self.width() >= ROOMY else ''}{day(there[0], now)}"
            p.setPen(QPen(GROUND, 2))
            p.setBrush(color)
            p.drawEllipse(spot, 5, 5)
        font = self.font()
        font.setPixelSize(11)
        p.setFont(font)
        room = QRectF(10, 4, self.width() - 20, 15)
        p.setPen(INK)
        p.drawText(room, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, left)
        if p.fontMetrics().horizontalAdvance(left) + p.fontMetrics().horizontalAdvance(right) + 12 <= room.width():
            p.setPen(INK if self.at is None else QUIET)
            p.drawText(room, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, right)
        p.end()

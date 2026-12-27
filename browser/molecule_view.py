# A molecule drawn as chemists do (molecule.py is what it is): carbons are corners, other atoms their letters with their
# hydrogens, and each type of bond its own line. Sketch is the same drawing with a pen: pick a bond, an element or the eraser,
# and draw on it.

import functools
import itertools
import math

from PyQt6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF
from PyQt6.QtWidgets import QSizePolicy, QWidget

from . import handed
from .molecule import DIRECTED, MOST_ATOMS, TO_RINGS, Molecule
from .theme import mix

LENGTH = 34.0  # (px: a bond, at most)
MARGIN = 26
REACH = 0.36  # (how near an atom a click has to be, of a bond's length)
LIGHT = {"O": "#c62828", "N": "#2450c8", "S": "#8a6a00", "P": "#b4530a", "F": "#2e7d32", "Cl": "#2e7d32", "Br": "#8d3b2a", "I": "#6a2fa0", "Fe": "#a84a10"}
DARK = {"O": "#ff7b72", "N": "#8ab4ff", "S": "#e3c04b", "P": "#ffa657", "F": "#7ee787", "Cl": "#7ee787", "Br": "#e59a86", "I": "#c9a2ff", "Fe": "#f0a070"}
SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
SUPER = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")


# The keys for the tools used most
KEYS = {**{el: ("atom", el) for el in "CNOHPSF"}, "1": ("bond", "single"), "2": ("bond", "double"), "3": ("bond", "triple"), "W": ("bond", "wedge"),
        "D": ("bond", "hash"), "5": ("ring", (5, False)), "6": ("ring", (6, False)), "B": ("ring", (6, True)), "M": ("move", None), "E": ("erase", None), "A": ("arrow", None),
        "+": ("charge", 1), "-": ("charge", -1)}


@functools.lru_cache(maxsize=2000)
def _roomiest(ways, many) -> tuple:
    """`many` directions (in steps of 15°) as far as they can be from those taken, and from each other."""
    step, away = (15 if many < 3 else 30), lambda a, b: abs((a - b + 180) % 360 - 180)
    def room(some):  # noqa: E306
        apart = [away(a, b) * 0.8 for a, b in itertools.combinations(some, 2)]  # (nearer to a bond than to each other, if it must be)
        return round(min([away(a, w) for a in some for w in ways] + apart, default=180.0), 2), -sum(min(a % 90, 90 - a % 90) for a in some)
    return max(itertools.combinations(range(0, 360, step), many), key=room)


class Paper:
    """A theme for a picture to put in a paper: black on white."""
    dark, text, panel, accent_text = False, QColor("#111111"), QColor("#ffffff"), QColor("#3a5fd0")


def charge_text(charge) -> str:
    return "" if not charge else f"{abs(charge) if abs(charge) > 1 else ''}{'+' if charge > 0 else '-'}".translate(SUPER)


def formula_text(made) -> str:
    """Its formula with its numbers small, and its charge up."""
    said, charge = made.formula(), charge_text(made.charge)
    return said[:len(said) - len(charge)].translate(SUB) + charge


def bond_length(record) -> float:
    """The usual length of its bonds, in its own units."""
    atoms = record["atoms"]
    long = sorted(math.dist((atoms[b["a"]]["x"], atoms[b["a"]]["y"]), (atoms[b["b"]]["x"], atoms[b["b"]]["y"])) for b in record["bonds"])
    return (long[len(long) // 2] if long else 1.0) or 1.0


def painted(what, sharp) -> QImage:
    """Something with a `draw(painter)`, as a picture."""
    out = QImage(what.width() * sharp, what.height() * sharp, QImage.Format.Format_RGB32)
    out.setDevicePixelRatio(sharp)
    out.fill(what.theme.panel)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    what.draw(painter)
    painter.end()
    return out


class Drawing(QWidget):
    """A molecule. `lit`: the bonds to pick out (a link's)."""

    def __init__(self, theme, record, tall=300):
        super().__init__()
        self.theme, self.record, self.tall = theme, record, tall
        self.lit: set[int] = set()
        self._bridged, self._named = (None, []), (None, ({}, {}))
        self.names = self.pairs = False  # (whether it shows R, S, E and Z, and its lone pairs)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.made = Molecule(record)
        self.setMinimumWidth(200)
        self.setFixedHeight(self._height())
        self.setAccessibleName(f"Structure, {self.made.formula()}")

    def _height(self) -> int:
        box = self._box()
        return round(max(96, min(self.tall, box.height() * LENGTH / bond_length(self.record) + 2 * MARGIN)))

    def sizeHint(self):
        return QSize(520, self.height())

    def light(self, bonds):
        self.lit = set(bonds)
        self.update()

    def picture(self) -> QImage:
        """It on white, big enough to print."""
        box, unit = self._box(), LENGTH / bond_length(self.record)
        on = Drawing(Paper, self.record)
        on.setFixedSize(min(3000, round(box.width() * unit + 3 * MARGIN)), min(1200, round(box.height() * unit + 3 * MARGIN)))
        on.lit, on.names, on.pairs = self.lit, self.names, self.pairs
        return painted(on, 4)

    # --- Where things go -----------------------------------------------------------------------------------

    def _box(self) -> QRectF:
        xs, ys = [a["x"] for a in self.record["atoms"]] or [0], [a["y"] for a in self.record["atoms"]] or [0]
        room = (0.5 + 0.4 * len(self._bridges())) * bond_length(self.record) if self._bridges() else 0.0
        return QRectF(min(xs), min(ys) - room, max(xs) - min(xs), max(ys) - min(ys) + 2 * room)

    def _bridges(self) -> list[int]:
        """The disulfides between cysteines that are drawn far apart: they go round the outside, not across what's between."""
        atoms = self.record["atoms"]
        if self._bridged[0] is not self.record:
            usual = bond_length(self.record)
            self._bridged = self.record, [i for i, b in enumerate(self.record["bonds"]) if b["type"] == "single"
                                          and atoms[b["a"]]["el"] == atoms[b["b"]]["el"] == "S"
                                          and math.dist((atoms[b["a"]]["x"], atoms[b["a"]]["y"]), (atoms[b["b"]]["x"], atoms[b["b"]]["y"])) > 3 * usual]
        return self._bridged[1]

    def _fit(self):
        """(px for a unit, where the middle is)"""
        box = self._box()
        scale = min([LENGTH / bond_length(self.record), *((there - 2 * MARGIN) / wanted for there, wanted in ((self.width(), box.width()), (self.height(), box.height())) if wanted * LENGTH >= bond_length(self.record))])  # (less than a px across has no say in it)
        return scale, box.center()

    def places(self) -> list[QPointF]:
        self.scale, self.middle = self._fit()
        return [self.to_px(a["x"], a["y"]) for a in self.record["atoms"]]

    def to_px(self, x, y) -> QPointF:
        return QPointF(self.width() / 2 + (x - self.middle.x()) * self.scale, self.height() / 2 - (y - self.middle.y()) * self.scale)

    def from_px(self, at) -> tuple[float, float]:
        return (at.x() - self.width() / 2) / self.scale + self.middle.x(), self.middle.y() - (at.y() - self.height() / 2) / self.scale

    # --- Drawing -------------------------------------------------------------------------------------------

    def said(self, i) -> tuple[str, str, str]:
        """An atom's label: (what's before its letters, them, what's after). ("", "", "") for a corner."""
        atom, made = self.record["atoms"][i], self.made
        h = made.hydrogens(i)
        if atom["el"] == "C" and made.near[i] and not atom["charge"] and not atom["iso"] and atom["h"] is None:
            return "", "", ""
        iso = str(atom["iso"]).translate(SUPER) if atom["iso"] else ""
        water = f"H{str(h).translate(SUB) if h > 1 else ''}" if h else ""
        charge = charge_text(atom["charge"])
        x = atom["x"]
        around = [self.record["atoms"][o]["x"] - x for o, _b in made.near[i]]
        left = water and around and sum(around) > 0.05 and min(around) > -0.3  # (bonds on its right: its hydrogens go left)
        if water and not left and around and max(around) > 0.3:  # (and with one on each side, over or under it)
            return "|", iso + atom["el"] + charge, water
        return (water, iso + atom["el"] + charge, "") if left else ("", iso + atom["el"], water + charge)

    def color_of(self, el) -> QColor:
        color = (DARK if self.theme.dark else LIGHT).get(el)
        return QColor(color) if color else QColor(self.theme.text)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.draw(painter, QRectF(event.rect()))

    def draw(self, painter, only=None):
        """`only`: the part that's showing (a long one's mostly off to the side)."""
        at = self.places()
        unit = self.scale * bond_length(self.record)
        self.font_ = QFont(self.font())
        self.font_.setPixelSize(max(7, round(unit * 0.42)))
        self.font_.setWeight(QFont.Weight.Medium)
        metrics = QFontMetricsF(self.font_)
        labels = [self.said(i) for i in range(len(at))]
        half = [metrics.horizontalAdvance(self.record["atoms"][i]["el"]) / 2 + 2.5 if any(label) else 0.0 for i, label in enumerate(labels)]
        wide = max(1.1, min(2.0, unit / 20))
        near = only.adjusted(-2 * unit, -2 * unit, 2 * unit, 2 * unit) if only is not None else None
        shows = [near is None or near.contains(p) for p in at]
        for i, bond in enumerate(self.record["bonds"]):
            if shows[bond["a"]] or shows[bond["b"]] or bond["type"] in TO_RINGS or i in self._bridges():
                self._bond(painter, i, bond, at, half, unit, wide)
        painter.setFont(self.font_)
        wrong = set(self.made.wrong())
        for i, (before, letters, after) in enumerate(labels):
            if not shows[i]:
                continue
            if i in wrong:
                painter.setPen(QPen(QColor("#e5484d"), 1.6))
                painter.drawEllipse(at[i], unit * 0.36, unit * 0.36)
            if not letters:
                continue
            painter.setPen(self.color_of(self.record["atoms"][i]["el"]))
            middle, base = metrics.horizontalAdvance(letters), at[i].y() + metrics.capHeight() / 2
            left = at[i].x() - metrics.horizontalAdvance(self.record["atoms"][i]["el"]) / 2 - metrics.horizontalAdvance(letters.split(self.record["atoms"][i]["el"])[0])
            painter.drawText(QPointF(left, base), letters)
            if before == "|":
                up = sum(self.record["atoms"][o]["y"] - self.record["atoms"][i]["y"] for o, _b in self.made.near[i]) <= 0
                painter.drawText(QPointF(at[i].x() - metrics.horizontalAdvance("H") / 2, base + metrics.capHeight() * (-1.35 if up else 1.35)), after)
                continue
            painter.drawText(QPointF(left - metrics.horizontalAdvance(before), base), before)
            painter.drawText(QPointF(left + middle, base), after)
        if self.pairs:
            painter.setPen(Qt.PenStyle.NoPen)
            for i in range(len(at)):
                if shows[i]:
                    self._pairs(painter, i, at, labels[i], unit, metrics)
        if self.names:
            self._names(painter, at, shows, unit)
        for start, end in self.record.get("arrows", ()):
            self._arrow(painter, *self._curve(start, end, at, unit), wide)

    def _around(self, i, at, label) -> list[float]:
        """The ways (in radians, as on the screen) that are taken round an atom, by its bonds and by the letters beside it."""
        ways = [math.atan2(at[o].y() - at[i].y(), at[o].x() - at[i].x()) for o, _b in self.made.near[i] if o != i]
        before, letters, after = label
        if before == "|":
            up = sum(self.record["atoms"][o]["y"] - self.record["atoms"][i]["y"] for o, _b in self.made.near[i]) <= 0
            ways.append(-math.pi / 2 if up else math.pi / 2)
        elif before:
            ways.append(math.pi)
        if after and before != "|" or len(letters) > len(self.record["atoms"][i]["el"]):
            ways.append(0.0)
        return ways

    def _pairs(self, painter, i, at, label, unit, metrics):
        """Its electrons that aren't in a bond, as dots, where there's room."""
        left = self.made.unshared(i)
        if not left or left > 8:
            return
        wide, high = (metrics.horizontalAdvance(self.record["atoms"][i]["el"]) / 2 + unit * 0.1, metrics.capHeight() / 2 + unit * 0.12) if any(label) else (unit * 0.2,) * 2
        ways = tuple(round(math.degrees(w)) % 360 for w in self._around(i, at, label))
        painter.setBrush(self.color_of(self.record["atoms"][i]["el"]))
        dot, apart = max(1.1, unit * 0.045), unit * 0.085
        for way in map(math.radians, _roomiest(ways, (left + 1) // 2)):
            two, left = left > 1, left - 2
            spot, side = at[i] + QPointF(math.cos(way) * wide, math.sin(way) * high), QPointF(-math.sin(way), math.cos(way)) * apart
            for p in ((spot + side, spot - side) if two else (spot,)):
                painter.drawEllipse(p, dot, dot)

    def named(self) -> tuple[dict, dict]:
        """(its centers, its double bonds), each with its letter: handed.labels."""
        if self._named[0] is not self.record:
            self._named = self.record, handed.labels(self.record)
        return self._named[1]

    def _names(self, painter, at, shows, unit):
        small = QFont(self.font_)
        small.setPixelSize(max(7, round(unit * 0.34)))
        small.setItalic(True)
        painter.setFont(small)
        painter.setPen(self.theme.accent_text)
        centers, doubles = self.named()

        def write(spot, letter):
            painter.drawText(QRectF(spot.x() - 20, spot.y() - 12, 40, 24), Qt.AlignmentFlag.AlignCenter, letter or "?")
        for i, letter in centers.items():
            if shows[i]:
                ways = self._around(i, at, ("", "", ""))
                way = max((math.radians(d) for d in range(0, 360, 15)), key=lambda t: round(min(abs(math.remainder(t - o, math.tau)) for o in ways), 3))
                write(at[i] + QPointF(math.cos(way), math.sin(way)) * unit * 0.36, letter)
        for i, letter in doubles.items():
            a, b = (at[self.record["bonds"][i][end]] for end in "ab")
            if shows[self.record["bonds"][i]["a"]]:
                long = math.hypot(b.x() - a.x(), b.y() - a.y()) or 1.0
                side = QPointF(-(b.y() - a.y()) / long, (b.x() - a.x()) / long)
                inside = self._inside(self.record["bonds"][i], at, side) or 1  # (not where its second line is)
                write((a + b) / 2 - side * inside * unit * 0.36, letter)

    # --- Curved arrows -------------------------------------------------------------------------------------

    def _curve(self, start, end, at, unit) -> tuple[QPointF, QPointF, QPointF]:
        """(where an arrow starts, what it bends toward, where it ends). `start`, `end`: ("a", an atom), ("b", a bond), or a place."""
        def spot(what):
            if isinstance(what, QPointF):
                return what
            kind, n = what
            return at[n] if kind == "a" else (at[self.record["bonds"][n]["a"]] + at[self.record["bonds"][n]["b"]]) / 2
        a, b = spot(start), spot(end)
        long = math.hypot(b.x() - a.x(), b.y() - a.y()) or 1.0
        across = QPointF(-(b.y() - a.y()) / long, (b.x() - a.x()) / long)
        bend = max(0.38 * long, unit * 0.95)
        sides = [(a + b) / 2 + across * bend * s for s in (1, -1)]
        turn = max(sides, key=lambda p: min((math.hypot(q.x() - p.x(), q.y() - p.y()) for q in at if (q - a).manhattanLength() > 1 and (q - b).manhattanLength() > 1),
                                             default=0.0) + (0.01 if p.y() < (a.y() + b.y()) / 2 else 0))

        def back(p, what):
            """Off the letters, or the line."""
            far = math.hypot(turn.x() - p.x(), turn.y() - p.y()) or 1.0
            room = 0.0 if isinstance(what, QPointF) else unit * (0.14 if what[0] == "b" else 0.36 if any(self.said(what[1])) else 0.2)
            return p + (turn - p) * (room / far)
        return back(a, start), turn, back(b, end)

    def _arrow(self, painter, a, turn, b, wide):
        color = QColor("#ff8f70" if self.theme.dark else "#c2410c")
        long = math.hypot(b.x() - turn.x(), b.y() - turn.y()) or 1.0
        along = (b - turn) / long
        side, head = QPointF(-along.y(), along.x()), 3.2 * wide + 2.5
        path = QPainterPath(a)
        path.quadTo(turn, b - along * head * 0.7)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, wide * 1.1, cap=Qt.PenCapStyle.RoundCap))
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(QPolygonF([b, b - along * head + side * head * 0.5, b - along * head * 0.72, b - along * head - side * head * 0.5]))

    def _bond(self, painter, i, bond, at, half, unit, wide):
        a, b = at[bond["a"]], at[bond["b"]]
        if i in self._bridges():
            path = self._round(i, at, unit)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if i in self.lit:
                painter.setPen(QPen(mix(QColor(self.theme.panel), self.theme.accent_text, 0.45), unit * 0.36, cap=Qt.PenCapStyle.RoundCap))
                painter.drawPath(path)
            painter.setPen(QPen(self.color_of("S"), wide, cap=Qt.PenCapStyle.RoundCap))
            painter.drawPath(path)
            return
        if bond["type"] in TO_RINGS:  # (from the ring's middle)
            half = [0.0 if self.made.flat_ring(k) else half[k] or 0.1 for k in (bond["a"], bond["b"])]
            a, b = (sum((at[n] for n in ring), QPointF()) / len(ring) if (ring := self.made.flat_ring(k)) else at[k] for k in (bond["a"], bond["b"]))
            bond = {"a": 0, "b": 1, "type": bond["type"]}
        long = math.hypot(b.x() - a.x(), b.y() - a.y()) or 1.0
        along = QPointF((b.x() - a.x()) / long, (b.y() - a.y()) / long)
        side = QPointF(-along.y(), along.x())
        a, b = a + along * min(half[bond["a"]], long * 0.4), b - along * min(half[bond["b"]], long * 0.4)
        long = math.hypot(b.x() - a.x(), b.y() - a.y()) or 1.0
        ink = QColor(self.theme.text)
        if i in self.lit:
            painter.setPen(QPen(mix(QColor(self.theme.panel), self.theme.accent_text, 0.45), unit * 0.36, cap=Qt.PenCapStyle.RoundCap))
            painter.drawLine(a, b)
        pen = QPen(ink, wide, cap=Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        kind, gap = bond["type"], unit * 0.13

        def line(shift=0.0, short=0.0, style=None):
            if style:
                dashed = QPen(ink, wide)
                dashed.setDashPattern(style)
                painter.setPen(dashed)
            painter.drawLine(a + side * shift + along * short, b + side * shift - along * short)
            painter.setPen(pen)
        if kind in ("double", "aromatic"):
            inside = self._inside(bond, at, side)
            second = [2.2, 2.2] if kind == "aromatic" else None
            if inside:  # (in a ring, or beside a chain: one line where the bond is, the other on that side)
                line()
                line(inside * gap * 1.35, unit * 0.13, second)
            else:
                line(-gap * 0.65)
                line(gap * 0.65, 0, second)
        elif kind == "triple":
            line(), line(gap * 1.2), line(-gap * 1.2)
        elif kind == "wedge":
            painter.setPen(QPen(ink, 0.6, join=Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(ink)
            painter.drawPolygon(QPolygonF([a, b + side * gap, b - side * gap]))
        elif kind == "hash":
            steps = max(4, round(long / max(3.2, wide * 2.4)))
            for n in range(steps + 1):
                at_, spread = a + along * (long * n / steps), gap * (0.12 + 0.88 * n / steps)
                painter.drawLine(at_ + side * spread, at_ - side * spread)
        elif kind == "wavy":
            path, waves = QPainterPath(a), max(3, round(long / 6))
            for n in range(waves):
                start, end = a + along * (long * n / waves), a + along * (long * (n + 1) / waves)
                path.quadTo((start + end) / 2 + side * (gap * 1.3 if n % 2 else -gap * 1.3), end)
            painter.drawPath(path)
        elif kind == "coordinate":  # (an arrow: from who gives the electrons)
            painter.drawLine(a, b - along * gap)
            painter.setBrush(ink)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(QPolygonF([b, b - along * gap * 2.4 + side * gap, b - along * gap * 2.4 - side * gap]))
        elif kind == "ionic":  # (a pull, not a shared pair: long dashes, faint)
            faint = QPen(mix(QColor(self.theme.panel), ink, 0.6), wide)
            faint.setDashPattern([5, 3.5])
            painter.setPen(faint)
            painter.drawLine(a, b)
        elif kind == "hydrogen":
            line(style=[2.4, 2.4])
        elif kind == "partial":  # (half made: a line, and a dashed one beside it)
            line(-gap * 0.65)
            line(gap * 0.65, 0, [1.2, 2.2])
        elif kind in TO_RINGS:
            line(style=[4, 3])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ink)
            for end, inside in ((a, half[0]), (b, half[1])):
                if not inside:  # (a ring's middle)
                    painter.drawEllipse(end, wide * 1.5, wide * 1.5)
        elif kind in ("hydrophobic", "vdw"):
            dots = QPen(mix(QColor(self.theme.panel), ink, 0.75), wide * (1.9 if kind == "hydrophobic" else 1.3), cap=Qt.PenCapStyle.RoundCap)
            dots.setDashPattern([0.01, 2.0 if kind == "hydrophobic" else 3.6])
            painter.setPen(dots)
            painter.drawLine(a, b)
        else:
            line()

    def _round(self, i, at, unit) -> QPainterPath:
        """The way of a bond that goes over (or under) everything between its two ends."""
        a, b = (at[self.record["bonds"][i][end]] for end in "ab")
        between = [p.y() for p in at if min(a.x(), b.x()) - unit <= p.x() <= max(a.x(), b.x()) + unit]
        over, under = min(between), max(between)
        up, out = a.y() + b.y() - 2 * over <= 2 * under - a.y() - b.y(), unit * (0.55 + 0.4 * self._bridges().index(i))
        level, clear = over - out if up else under + out, unit * (-0.36 if up else 0.36)
        path, turn = QPainterPath(), min(unit * 0.4, abs(b.x() - a.x()) / 2) * (1 if b.x() > a.x() else -1)
        down = min(abs(turn), abs(level - a.y() - clear), abs(level - b.y() - clear)) * (1 if up else -1)
        middle, legs = (over + under) / 2, []
        for end, way in ((a, 1), (b, -1)):  # (one that has to cross the backbone steps out first, to go between its atoms)
            across = (end.y() > middle) == up
            aside = -way * math.copysign(unit * 0.43, turn) if across else 0.0
            legs.append((QPointF(end.x() + math.copysign(unit * 0.2, aside), end.y()) if across else QPointF(end.x(), end.y() + clear), end.x() + aside, end.y() if across else end.y() + clear))
        (first, left, low), (last, right, deep) = legs
        path.moveTo(first)
        path.lineTo(left, low)
        path.lineTo(left, level + down)
        path.quadTo(left, level, left + turn, level)
        path.lineTo(right - turn, level)
        path.quadTo(right, level, right, level + down)
        path.lineTo(right, deep)
        path.lineTo(last)
        return path

    def _inside(self, bond, at, side) -> int:
        """Which side a double bond's second line goes: into its ring, or where more is joined (0: neither, one each side)."""
        index = next(i for i, b in enumerate(self.record["bonds"]) if b is bond)
        ring = self.made.ring(index)
        if ring:
            others = [i for i in ring if i not in (bond["a"], bond["b"])]
        else:
            one, two = (len(self.made.near[bond[e]]) for e in "ab")
            if one == 1 or two == 1:
                if max(one, two) != 2 or any(self.record["atoms"][bond[e]]["el"] != "C" for e in "ab"):
                    return 0
            others = [o for e in "ab" for o, _b in self.made.near[bond[e]] if o not in (bond["a"], bond["b"])]
        middle = (at[bond["a"]] + at[bond["b"]]) / 2
        lean = sum(QPointF.dotProduct(at[o] - middle, side) for o in others)
        return 0 if abs(lean) < 0.5 else 1 if lean > 0 else -1


class Sketch(Drawing):
    """One you can draw on. `tool`: ("bond", a type), ("ring", (how many, whether it's aromatic)), ("atom", an element), ("charge", 1 or -1),
    ("move", None), ("erase", None), ("arrow", None) (dragged from a lone pair or a bond). What a click would do shows, faint, before you click."""
    changed = pyqtSignal()
    wants = pyqtSignal(object)  # (a tool, by its key)

    def __init__(self, theme, record=None, tall=420):
        super().__init__(theme, record or {"atoms": [], "bonds": []}, tall)
        self.setFixedHeight(tall)
        self.setAccessibleName("Draw a molecule")
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.tool = ("bond", "single")
        self.done, self.undone = [], []
        self.scale, self.middle = self._fit()
        self.pressed = None  # (what's under the press: an atom, or -1)
        self.start = self.now = QPointF()
        self.over = -1
        self.inside = False  # (whether the pointer's on it)

    def _fit(self):
        if self.record["bonds"] and not hasattr(self, "start"):
            return super()._fit()
        return getattr(self, "scale", LENGTH), getattr(self, "middle", QPointF(0, 0))  # (it stays put while you draw)

    def set(self, record, keep=True):
        """Another molecule in it, or the same one changed."""
        if keep:
            self.done = [*self.done[-99:], self.record]
            self.undone = []
        self.record, self.made = record, Molecule(record)
        self.over = -1
        self.update()
        self.changed.emit()

    def add(self, record):
        """Another molecule beside what's drawn."""
        mine = self._copy()
        if len(mine["atoms"]) + len(record["atoms"]) > MOST_ATOMS:
            return
        size, dx, dy = 1.0, 0.0, 0.0
        if mine["atoms"]:
            size = (bond_length(mine) if mine["bonds"] else 1.0) / bond_length(record)
            here, new = self._box(), Drawing(self.theme, record)._box()
            dx, dy = here.right() + 1.6 * size * bond_length(record) - new.left() * size, here.center().y() - new.center().y() * size
        start = len(mine["atoms"])
        mine["atoms"] += [{**a, "x": round(a["x"] * size + dx, 4), "y": round(a["y"] * size + dy, 4)} for a in record["atoms"]]
        first = len(mine["bonds"])
        mine["bonds"] += [{**b, "a": b["a"] + start, "b": b["b"] + start} for b in record["bonds"]]
        if more := [tuple((k, n + (start if k == "a" else first)) for k, n in arrow) for arrow in record.get("arrows", ())]:
            mine["arrows"] = [*mine.get("arrows", ()), *more]
        self.set(mine)
        self.fit()

    def fit(self):
        """All of it in view."""
        self.scale, self.middle = Drawing._fit(self)
        self.update()

    def undo(self):
        if self.done:
            self.undone.append(self.record)
            self.set(self.done.pop(), False)

    def redo(self):
        if self.undone:
            self.done.append(self.record)
            self.set(self.undone.pop(), False)

    # --- What's where --------------------------------------------------------------------------------------

    def atom_at(self, at) -> int:
        places = self.places()
        near = min(range(len(places)), key=lambda i: (places[i] - at).manhattanLength(), default=-1)
        return near if near >= 0 and math.hypot(places[near].x() - at.x(), places[near].y() - at.y()) < REACH * self.unit() else -1

    def unit(self) -> float:
        return self.scale * (bond_length(self.record) if self.record["bonds"] else 1.0)

    def bond_at(self, at) -> int:
        places = self.places()
        for i, bond in enumerate(self.record["bonds"]):
            if i in self._bridges():  # (where it's drawn, not straight across)
                wide = QPainterPathStroker()
                wide.setWidth(16)
                if wide.createStroke(self._round(i, places, self.unit())).contains(at):
                    return i
                continue
            a, b = places[bond["a"]], places[bond["b"]]
            long = math.hypot(b.x() - a.x(), b.y() - a.y()) or 1.0
            t = QPointF.dotProduct(at - a, b - a) / long ** 2
            if 0 < t < 1 and abs((b.x() - a.x()) * (at.y() - a.y()) - (b.y() - a.y()) * (at.x() - a.x())) / long < 8:
                return i
        return -1

    def _copy(self) -> dict:
        return {"atoms": [dict(a) for a in self.record["atoms"]], "bonds": [dict(b) for b in self.record["bonds"]],
                **({"arrows": list(self.record["arrows"])} if self.record.get("arrows") else {})}

    def end_at(self, at):
        """What an arrow could start or end at there: ("a", an atom), ("b", a bond), or None."""
        atom = self.atom_at(at)
        if atom >= 0:
            return "a", atom
        bond = self.bond_at(at)
        return ("b", bond) if bond >= 0 else None

    def arrow_at(self, at) -> int:
        places = self.places()
        for i, (start, end) in enumerate(self.record.get("arrows", ())):
            a, turn, b = self._curve(start, end, places, self.unit())
            path, wide = QPainterPath(a), QPainterPathStroker()
            path.quadTo(turn, b)
            wide.setWidth(12)
            if wide.createStroke(path).contains(at):
                return i
        return -1

    def _atom(self, x, y, el="C") -> dict:
        return {"el": el, "x": round(x, 4), "y": round(y, 4), "charge": 0, "h": None, "iso": 0}

    def onward(self, i) -> tuple[float, float]:
        """Where the next atom from this one goes: as far from its others as can be, at the angles they're drawn at."""
        atom, long = self.record["atoms"][i], self.unit() / self.scale
        taken = [math.atan2(self.record["atoms"][o]["y"] - atom["y"], self.record["atoms"][o]["x"] - atom["x"]) for o, _ in self.made.near[i]]
        if not taken:
            best = math.radians(30)
        elif len(taken) == 1:  # (a zigzag, the way the chain's going)
            best = min((taken[0] + math.radians(d) for d in (120, 240)), key=lambda t: (abs(math.sin(t)) > 0.95, -math.cos(t), -math.sin(t)))
        else:
            best = max((math.radians(d) for d in range(0, 360, 15)), key=lambda t: min(abs(math.remainder(t - o, math.tau)) for o in taken))
        return atom["x"] + long * math.cos(best), atom["y"] + long * math.sin(best)

    # --- The pen -------------------------------------------------------------------------------------------

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.setFocus()
        self.start = self.now = event.position()
        self.pressed = self.atom_at(self.start)

    def mouseMoveEvent(self, event):
        self.now, self.inside = event.position(), True
        if self.pressed is None:
            self.over = self.atom_at(self.now)
        self.update()

    def mouseReleaseEvent(self, event):
        if self.pressed is None or event.button() != Qt.MouseButton.LeftButton:
            return
        frm, self.pressed, self.now = self.pressed, None, event.position()
        dragged = (self.now - self.start).manhattanLength() > 8
        self.use(self.start, self.now if dragged else None, frm)
        self.over = self.atom_at(self.now)
        self.update()

    def leaveEvent(self, event):
        self.inside, self.over = False, -1
        self.update()
        super().leaveEvent(event)

    def use(self, at, to=None, frm=-1):
        """The tool, at a place (and dragged to another)."""
        if (record := self.after(at, to, frm)) != self.record:
            self.set(record)

    def after(self, at, to=None, frm=-1) -> dict:
        """What there'd be if it were used so."""
        what, which = self.tool
        record = self._copy()
        atoms, bonds = record["atoms"], record["bonds"]
        bond = self.bond_at(at) if frm < 0 else -1
        if len(atoms) >= MOST_ATOMS - 8 and what in ("bond", "ring", "atom"):
            return record
        if what == "bond":
            if frm < 0 and bond >= 0 and to is None:
                there = bonds[bond]
                if there["type"] == which and which in DIRECTED:  # (again: the other way round)
                    there["a"], there["b"] = there["b"], there["a"]
                there["type"] = which
            else:
                if frm < 0:
                    atoms.append(self._atom(*self.from_px(at)))
                    frm = len(atoms) - 1
                end = self.atom_at(to) if to is not None else -1
                if end == frm:
                    return self.record
                if end < 0:
                    if to is not None:
                        spot = self._snapped(atoms[frm], to)
                    elif frm < len(self.record["atoms"]):
                        spot = self.onward(frm)
                    else:
                        long = self.unit() / self.scale
                        spot = atoms[frm]["x"] + long * math.cos(math.pi / 6), atoms[frm]["y"] + long * math.sin(math.pi / 6)
                    end = self._joined(atoms, *spot, frm)
                there = next((b for b in bonds if {b["a"], b["b"]} == {frm, end}), None)
                if there is not None:
                    there.update(a=frm, b=end, type=which)
                else:
                    bonds.append({"a": frm, "b": end, "type": which})
        elif what == "ring":
            self._ring(atoms, bonds, at, frm, bond, *which)
        elif what == "atom":
            if frm >= 0:
                atoms[frm].update(el=which, h=None, iso=0)
            else:
                atoms.append(self._atom(*self.from_px(at), which))
        elif what == "charge" and frm >= 0:
            atoms[frm]["charge"] = max(-9, min(9, atoms[frm]["charge"] + which))
        elif what == "move" and to is not None:
            shift = (to - at) / self.scale
            for i in [frm] if frm >= 0 else range(len(atoms)):
                atoms[i]["x"], atoms[i]["y"] = round(atoms[i]["x"] + shift.x(), 4), round(atoms[i]["y"] - shift.y(), 4)
        elif what == "arrow":
            start, end = self.end_at(at), self.end_at(to) if to is not None else None
            if start and end and start != end:
                arrow, had = (start, end), record.get("arrows", [])
                record["arrows"] = [a for a in had if a != arrow] if arrow in had else [*had, arrow]  # (again: it goes)
        elif what == "erase":
            if frm < 0 and (arrow := self.arrow_at(at)) >= 0:
                record["arrows"].pop(arrow)
            elif frm >= 0:
                atoms.pop(frm)
                stay = [i for i, b in enumerate(bonds) if frm not in (b["a"], b["b"])]
                record["bonds"] = [{**b, "a": b["a"] - (b["a"] > frm), "b": b["b"] - (b["b"] > frm)} for b in (bonds[i] for i in stay)]
                self._left(record, {i: i - (i > frm) for i in range(len(atoms) + 1) if i != frm}, {i: n for n, i in enumerate(stay)})
            elif bond >= 0:
                bonds.pop(bond)
                self._left(record, {i: i for i in range(len(atoms))}, {i: i - (i > bond) for i in range(len(bonds) + 1) if i != bond})
        if "arrows" in record and not record["arrows"]:
            del record["arrows"]
        return record

    @staticmethod
    def _left(record, atoms, bonds):
        """The arrows whose two ends are still there, with where those are now."""
        if "arrows" in record:
            now = {"a": atoms, "b": bonds}
            record["arrows"] = [tuple((k, now[k][n]) for k, n in arrow) for arrow in record["arrows"] if all(n in now[k] for k, n in arrow)]

    def _joined(self, atoms, x, y, but=-1) -> int:
        """The atom there already, if one is (a ring's last bond meets its first atom), or else a new one."""
        near = 0.3 * self.unit() / self.scale
        found = next((i for i, a in enumerate(atoms) if i != but and math.hypot(a["x"] - x, a["y"] - y) < near), -1)
        if found < 0:
            atoms.append(self._atom(x, y))
            found = len(atoms) - 1
        return found

    def _ring(self, atoms, bonds, at, frm, bond, many, aromatic):
        """A ring: round where you click, with the atom you click in it, or sharing the bond you do."""
        long = self.unit() / self.scale
        out, high = long / (2 * math.sin(math.pi / many)), long / (2 * math.tan(math.pi / many))
        first = -1
        if frm >= 0:
            x, y = self.onward(frm)
            turn = math.atan2(y - atoms[frm]["y"], x - atoms[frm]["x"])
            middle = atoms[frm]["x"] + out * math.cos(turn), atoms[frm]["y"] + out * math.sin(turn)
            start, first = turn + math.pi, frm
        elif bond >= 0:  # (on the side with less there already)
            a, b = atoms[bonds[bond]["a"]], atoms[bonds[bond]["b"]]
            half, across = ((a["x"] + b["x"]) / 2, (a["y"] + b["y"]) / 2), math.atan2(b["y"] - a["y"], b["x"] - a["x"]) + math.pi / 2
            sides = [(half[0] + s * high * math.cos(across), half[1] + s * high * math.sin(across)) for s in (1, -1)]
            middle = min(sides, key=lambda m: sum(math.hypot(o["x"] - m[0], o["y"] - m[1]) < out * 1.25 for o in atoms))
            start, first = math.atan2(a["y"] - middle[1], a["x"] - middle[0]), bonds[bond]["a"]
        else:
            middle, start = self.from_px(at), math.pi / 2
        way = 1
        if bond >= 0:  # (round the long way, from the bond's second atom to its first: the bond itself last)
            b = atoms[bonds[bond]["b"]]
            way = -1 if math.remainder(math.atan2(b["y"] - middle[1], b["x"] - middle[0]) - start, math.tau) > 0 else 1
        round_ = [first if n == 0 and first >= 0 else self._joined(atoms, middle[0] + out * math.cos(start + way * n * math.tau / many),
                                                                    middle[1] + out * math.sin(start + way * n * math.tau / many)) for n in range(many)]
        double = {b[e] for b in bonds if b["type"] == "double" for e in "ab"}
        for a, b in zip(round_, round_[1:] + round_[:1]):
            if a == b or any({o["a"], o["b"]} == {a, b} for o in bonds):
                continue
            two = aromatic and not {a, b} & double
            double |= {a, b} if two else set()
            bonds.append({"a": a, "b": b, "type": "double" if two else "single"})

    def _snapped(self, atom, to) -> tuple[float, float]:
        """Where a bond dragged that way ends: as long as the others, at a multiple of 15°."""
        x, y = self.from_px(to)
        turn = round(math.atan2(y - atom["y"], x - atom["x"]) / math.radians(15)) * math.radians(15)
        long = self.unit() / self.scale
        return atom["x"] + long * math.cos(turn), atom["y"] + long * math.sin(turn)

    def wheelEvent(self, event):
        """Two fingers move the page, and a mouse's wheel, or ⌘ and either, makes it bigger."""
        if event.pixelDelta().isNull() or event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom(1.0015 ** (event.angleDelta().y() or event.pixelDelta().y() * 3), event.position())
        else:
            self.middle -= QPointF(event.pixelDelta().x(), -event.pixelDelta().y()) / self.scale
            self.update()
        event.accept()

    def event(self, event):
        if event.type() == QEvent.Type.NativeGesture and event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
            self.zoom(1 + event.value(), event.position())
            return True
        return super().event(event)

    def zoom(self, by, at):
        """Bigger or smaller, with what's under the pointer staying there."""
        x, y = self.from_px(at)
        unit = self.unit() / self.scale
        self.scale = max(6 / unit, min(120 / unit, self.scale * by))
        now = self.from_px(at)
        self.middle += QPointF(x - now[0], y - now[1])
        self.update()

    def paintEvent(self, event):
        moving = self.pressed is not None and self.tool[0] == "move" and (self.now - self.start).manhattanLength() > 8
        if moving:  # (it comes along as you drag)
            had, was = self.record, self.made
            self.record = self.after(self.start, self.now, self.pressed)
            self.made = Molecule(self.record)
        try:
            super().paintEvent(event)
        finally:
            if moving:
                self.record, self.made = had, was
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = self.theme.accent_text
        places = self.places()
        if self.pressed is None and 0 <= self.over < len(places):
            painter.setPen(QPen(accent, 1.4))
            painter.drawEllipse(places[self.over], self.unit() * REACH, self.unit() * REACH)
        self._faint(painter)
        if self.tool[0] == "erase" and self.inside and self.pressed is None:  # (what would go)
            painter.setPen(QPen(QColor("#e5484d"), 2.4))
            if 0 <= self.over < len(places):
                painter.drawEllipse(places[self.over], self.unit() * REACH, self.unit() * REACH)
            elif (arrow := self.arrow_at(self.now)) >= 0:
                a, turn, b = self._curve(*self.record["arrows"][arrow], places, self.unit())
                path = QPainterPath(a)
                path.quadTo(turn, b)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(path)
            elif (bond := self.bond_at(self.now)) >= 0:
                painter.drawLine(*(places[self.record["bonds"][bond][e]] for e in "ab"))
        if self.tool[0] == "arrow" and places and (self.inside or self.pressed is not None):
            self._aimed(painter, places)
        if not places and not self.inside:
            painter.setPen(mix(QColor(self.theme.panel), QColor(self.theme.text), 0.55))
            painter.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, "Click to start drawing")

    def _aimed(self, painter, places):
        """Where an arrow would start, and once it's dragged, the arrow."""
        start = self.end_at(self.start if self.pressed is not None else self.now)
        if start is None:
            return
        end = self.end_at(self.now) if self.pressed is not None else None
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for what in {start, end} - {None}:
            painter.setPen(QPen(self.theme.accent_text, 1.8))
            if what[0] == "a":
                painter.drawEllipse(places[what[1]], self.unit() * REACH, self.unit() * REACH)
            else:
                painter.setPen(QPen(self.theme.accent_text, 3.2, cap=Qt.PenCapStyle.RoundCap))
                painter.drawLine(*(places[self.record["bonds"][what[1]][e]] for e in "ab"))
        if self.pressed is not None and end != start and (self.now - self.start).manhattanLength() > 8:
            painter.setOpacity(1.0 if end else 0.5)
            self._arrow(painter, *self._curve(start, end or self.now, places, self.unit()), 1.6)
            painter.setOpacity(1.0)

    def _faint(self, painter):
        """What letting go here, or clicking here, would add."""
        if self.tool[0] not in ("bond", "ring") or not (self.inside or self.pressed is not None):
            return
        if self.pressed is None:
            would = self.after(self.now, None, self.over)
        else:
            would = self.after(self.start, self.now if (self.now - self.start).manhattanLength() > 8 else None, self.pressed)
        had, was = self.record, self.made
        new = [i for i, b in enumerate(would["bonds"]) if i >= len(had["bonds"]) or b != had["bonds"][i]]
        if not new:
            return
        self.record, self.made = would, Molecule(would)
        try:
            at, unit = self.places(), self.unit()
            painter.save()
            painter.setOpacity(0.5)
            for i in new:
                self._bond(painter, i, would["bonds"][i], at, [0.0] * len(at), unit, 2.0)
            painter.restore()
            for end in {would["bonds"][i][e] for i in new for e in "ab"}:
                if end < len(had["atoms"]) and self.pressed is not None and end != self.pressed:  # (it'll join up with that one)
                    painter.setPen(QPen(self.theme.accent_text, 1.8))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(at[end], unit * REACH, unit * REACH)
        finally:
            self.record, self.made = had, was

    def keyPressEvent(self, event):
        from PyQt6.QtGui import QKeySequence
        if event.matches(QKeySequence.StandardKey.Undo):
            self.undo()
        elif event.matches(QKeySequence.StandardKey.Redo):
            self.redo()
        elif event.key() in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete) and self.inside:  # (what's under the pointer)
            tool, self.tool = self.tool, ("erase", None)
            self.use(self.now, None, self.atom_at(self.now))
            self.tool = tool
        elif event.text().upper() in KEYS and not event.modifiers() & ~Qt.KeyboardModifier.ShiftModifier:
            self.wants.emit(KEYS[event.text().upper()])
        else:
            super().keyPressEvent(event)

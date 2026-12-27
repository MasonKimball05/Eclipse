# A molecule as a model you can turn (shape.py works out where its atoms are). Balls and sticks, or as much room as each atom takes
# up; every type of bond drawn its own way; and what an atom or a bond is, when you click it. Drawn with QPainter, back to front:
# the release has no 3D library in it.

import math
import threading
from collections import OrderedDict

from PyQt6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QPolygonF, QRadialGradient
from PyQt6.QtWidgets import QSizePolicy, QVBoxLayout, QWidget

from .molecule import BONDS, COVALENT, NAMES, TO_RINGS, Molecule, pack
from .molecule_view import Paper, charge_text, painted
from .shape import MOST, NOT_METAL, RADII, SIZES, Shape
from .theme import mix

COLORS = {"H": "#f4f4f6", "C": "#5b616b", "N": "#3f6df2", "O": "#e5443b", "S": "#e2b93b", "P": "#f0882e", "F": "#5fce6a", "Cl": "#3fb950", "Br": "#a8482f", "I": "#8b45c9",
          "Fe": "#d0672f", "Mg": "#3fae5a", "Zn": "#7d86b8", "Ca": "#52b788", "Na": "#9a6bea", "K": "#8757d6", "Co": "#e08aa0", "Cu": "#c9803f", "Mn": "#9c7ac7",
          "Pt": "#b9bcc6"}
MARGIN = 14
BALLS = (24, 48, 96, 192)  # (px across: the sizes balls are kept in, each drawn smaller to fit. Bigger ones are drawn as they are)
MOST_BALLS = 160
_balls = {}  # {(its color, px): a picture of it}
START = "What you draw shows here in 3D"
HOW = "Drag to turn it. Click a bond or an atom to see what it is."
WHAT = "An approximate shape, worked out by Eclipse: single bonds can turn, so the real one moves between many, and a long chain folds or coils in ways this doesn't show."
FAR = 26.0  # (Å: how far off it's looked at from: nearer atoms are a little bigger)


def describe_bond(shape, i) -> str:
    """"Double bond between carbon and oxygen, about 1.22 Å · in an ester link"."""
    a, b, kind, drawn = shape.bonds[i]
    called = {"wedge": "Single bond", "hash": "Single bond", "wavy": "Single bond", "coordinate": "Coordinate bond", "partial": "Partial bond",
              "hydrogen": "Hydrogen bond", "hydrophobic": "Hydrophobic contact", "vdw": "Van der Waals contact"}.get(kind, f"{BONDS[kind][0]} bond")
    names = [NAMES.get(shape.atoms[k][0], shape.atoms[k][0]).lower() for k in (a, b)]
    said = f"{called} from {names[0]} to {names[1]}" if kind == "coordinate" else f"{called} between {names[0]} and {names[1]}" if names[0] != names[1] else \
        f"{called} between two {names[0]}s"
    if kind in TO_RINGS and (rings := shape.middles.get((a, b))):
        return "Pi stacking: two flat rings, one over the other" if all(rings) else f"Cation–pi contact: {names[1 if rings[0] else 0]} over a flat ring"
    if kind in COVALENT:
        said += f", about {math.dist(shape.places[a], shape.places[b]):.2f} Å"
    link = next((k["name"] for k in shape.made.links() if drawn in k["bonds"]), "") if drawn >= 0 else ""
    return said + (f" · part of its {link} link" if link else "")


def describe_atom(shape, i) -> str:
    """"Carbon, joined to 4: tetrahedral, about 109° apart"."""
    el, drawn, extra = shape.atoms[i]
    near = [n for n, _o in shape.near[i]]
    charge = 0 if extra else shape.made.atoms[drawn]["charge"]
    said = NAMES.get(el, el) + (f" {charge_text(charge)}" if charge else "")
    if not near:
        return said
    said += f", joined to {len(near)}"
    if len(near) == 1 or not hasattr(shape, "steric") or len(near) > 4 or el not in NOT_METAL:  # (a metal's could be flat or not: it isn't said)
        return said
    p, turns = shape.places, []
    for x, one in enumerate(near):
        for two in near[x + 1:]:
            u, v = [p[one][k] - p[i][k] for k in (0, 1, 2)], [p[two][k] - p[i][k] for k in (0, 1, 2)]
            turns.append(math.degrees(math.acos(max(-1.0, min(1.0, sum(s * t for s, t in zip(u, v)) / (math.hypot(*u) * math.hypot(*v) or 1))))))
    form = {(2, 2): "in a line", (2, 3): "bent", (2, 4): "bent", (3, 3): "flat (trigonal planar)", (3, 4): "a pyramid (trigonal pyramidal)",
            (4, 4): "tetrahedral"}.get((len(near), shape.steric[i]), "")
    return said + (f": {form}, about {sum(turns) / len(turns):.0f}° apart" if form else "")


class Model(QWidget):
    """`picked` says what was clicked, and which bond of the drawing it is (-1 for none)."""
    picked = pyqtSignal(str, int)
    moved_to = pyqtSignal(object)  # (how it's turned now)

    def __init__(self, theme, shape=None, tall=300, zooms=False):
        super().__init__()
        self.theme, self.shape, self.zooms = theme, None, zooms  # (`zooms`: the wheel does, where there's nothing to scroll)
        self.lit: set[int] = set()
        self._colors = {}
        self.filling, self.hydrogens = False, True
        self.chosen = None  # (("atom" or "bond", which))
        self.zoom, self.last, self.moved = 1.0, None, False
        self.waiting = START
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(tall)
        self.setMinimumWidth(200)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setAccessibleName("3D model")
        self.setAccessibleDescription("Drag, or press the arrow keys, to turn it")
        self.reset()
        if shape is not None:
            self.show_shape(shape)

    def sizeHint(self):
        return QSize(420, self.height())

    def reset(self):
        """As it was drawn, tipped a little so that it isn't flat on."""
        self.turned = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        self.zoom = 1.0
        self.turn(0.45, -0.35)

    def show_shape(self, shape):
        self.shape, self.chosen = shape, None
        self.reach = max((math.hypot(*p) + 1.3 for p in (shape.places if shape is not None else ())), default=2.0)
        self.update()

    def light(self, bonds):
        self.lit = set(bonds)
        self.update()

    def set_filling(self, on):
        self.filling = on
        self.update()

    def set_hydrogens(self, on):
        self.hydrogens, self.chosen = on, None
        self.update()

    def turn(self, across, down):
        """By so many radians, as seen from where you are."""
        c, s, k, t = math.cos(across), math.sin(across), math.cos(down), math.sin(down)
        by = ((c, 0.0, s), (t * s, k, -t * c), (-k * s, t, k * c))
        m = self.turned
        self.turned = tuple(tuple(sum(by[r][n] * m[n][col] for n in (0, 1, 2)) for col in (0, 1, 2)) for r in (0, 1, 2))
        self.moved_to.emit(self.turned)
        self.update()

    def picture(self) -> QImage:
        """It as it's turned now, on white, big enough to print."""
        on = Model(Paper, self.shape, 640)
        on.resize(640, 640)
        on.turned, on.filling, on.hydrogens, on.lit = self.turned, self.filling, self.hydrogens, self.lit
        seen = [(x, y, on._size(on.shape.atoms[i][0]) * size + 8) for i, (x, y, _d, size) in enumerate(on._seen()) if on._shows(i)]
        whole = painted(on, 3)
        room = QRectF(QPointF(min(x - r for x, _y, r in seen), min(y - r for _x, y, r in seen)), QPointF(max(x + r for x, _y, r in seen), max(y + r for _x, y, r in seen)))
        room = QRectF(room.x() * 3, room.y() * 3, room.width() * 3, room.height() * 3).toRect() & whole.rect()
        return whole.copy(room)

    # --- Where things are ----------------------------------------------------------------------------------

    def _seen(self) -> list[tuple]:
        """Each atom as you see it: (x, y, how near you, px for an Å there)."""
        (a, b, c), (d, e, f), (g, h, i) = self.turned
        scale = (min(self.width(), self.height()) / 2 - MARGIN) / max(self.reach, 2.2) * self.zoom
        half_w, half_h, out = self.width() / 2, self.height() / 2, []
        for x, y, z in self.shape.places:
            deep = g * x + h * y + i * z
            size = scale * FAR / (FAR - min(deep, FAR / 2))
            out.append((half_w + (a * x + b * y + c * z) * size, half_h - (d * x + e * y + f * z) * size, deep, size))
        return out

    def _size(self, el) -> float:
        """A ball's, in Å."""
        return SIZES.get(el, 1.9) if self.filling else 0.24 if el == "H" else 0.30 + 0.12 * min(RADII.get(el, 1.4), 1.6)

    def _shows(self, i) -> bool:
        return self.hydrogens or not self.shape.atoms[i][2]

    def at(self, spot) -> tuple | None:
        """What's nearest you there: ("atom" or "bond", which)."""
        if self.shape is None:
            return None
        seen, best = self._seen(), None
        for i, (x, y, deep, size) in enumerate(seen):
            if self._shows(i) and math.hypot(spot.x() - x, spot.y() - y) <= max(5.0, self._size(self.shape.atoms[i][0]) * size) and (best is None or deep > best[0]):
                best = deep + 0.2, "atom", i
        for n, (i, j, _kind, _d) in enumerate(self.shape.bonds) if not self.filling else ():
            (x1, y1, d1, s1), (x2, y2, d2, _s) = seen[i], seen[j]
            long = math.hypot(x2 - x1, y2 - y1)
            if not self._shows(i) or not self._shows(j) or long < 1:
                continue
            t = ((spot.x() - x1) * (x2 - x1) + (spot.y() - y1) * (y2 - y1)) / long ** 2
            off = abs((x2 - x1) * (spot.y() - y1) - (y2 - y1) * (spot.x() - x1)) / long
            if 0.05 < t < 0.95 and off < max(6.0, 0.22 * s1) and (best is None or d1 + (d2 - d1) * t > best[0]):
                best = d1 + (d2 - d1) * t, "bond", n
        return best and best[1:]

    # --- Turning it ----------------------------------------------------------------------------------------

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.last, self.first, self.moved = event.position(), event.position(), False
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.last is None:
            return
        now = event.position()
        self.moved = self.moved or (now - self.first).manhattanLength() > 4
        if self.moved:
            self.turn((now.x() - self.last.x()) * 0.011, (now.y() - self.last.y()) * 0.011)
            self.last = now

    def mouseReleaseEvent(self, event):
        if self.last is None or event.button() != Qt.MouseButton.LeftButton:
            return
        self.last = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        if not self.moved:
            self.choose(self.at(event.position()))

    def mouseDoubleClickEvent(self, _event):
        self.reset()

    def choose(self, what):
        self.chosen = what
        said, bond = "", -1
        if what and what[0] == "bond":
            said, bond = describe_bond(self.shape, what[1]), self.shape.bonds[what[1]][3]
        elif what:
            said = describe_atom(self.shape, what[1])
        self.picked.emit(said, bond)
        self.update()

    def wheelEvent(self, event):
        if self.zooms:
            self._zoom(1.0015 ** (event.angleDelta().y() or event.pixelDelta().y() * 3))
        else:
            event.ignore()

    def event(self, event):
        if event.type() == QEvent.Type.NativeGesture and event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
            self._zoom(1 + event.value())
            return True
        return super().event(event)

    def _zoom(self, by):
        self.zoom = max(0.4, min(6.0, self.zoom * by))
        self.update()

    def keyPressEvent(self, event):
        ways = {Qt.Key.Key_Left: (-0.15, 0), Qt.Key.Key_Right: (0.15, 0), Qt.Key.Key_Up: (0, -0.15), Qt.Key.Key_Down: (0, 0.15)}
        if event.key() in ways:
            self.turn(*ways[event.key()])
        elif event.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal, Qt.Key.Key_Minus):
            self._zoom(0.87 if event.key() == Qt.Key.Key_Minus else 1.15)
        else:
            super().keyPressEvent(event)

    # --- Drawing -------------------------------------------------------------------------------------------

    def _color(self, el, faded=0) -> QColor:
        """An atom's, and further off a little more like the page behind it. (Asked for thousands of times a second.)"""
        color = self._colors.get((el, faded))
        if color is None:
            color = QColor(COLORS.get(el, "#c77dbb"))
            color = color.lighter(135) if el == "C" and self.theme.dark else color
            color = self._colors[el, faded] = mix(color, QColor(self.theme.panel), 0.09 * faded)
        return color

    def _ball(self, painter, el, x, y, big, faded):
        """A ball, lit from above on the left. Small ones are pictures, drawn once in each of a few sizes and shared by every
        model: a turn draws a hundred of them, again and again. (Not one in every size it's been: that's hundreds of MB.)"""
        color, sharp = self._color(el, faded), painter.device().devicePixelRatioF()
        side = next((s for s in BALLS if s >= big * 2 * sharp), 0)
        if not side:
            self._sphere(painter, color, x - big, y - big, big * 2, 0.7)
            return
        key = color.rgb(), side
        ball = _balls.get(key)
        if ball is None:
            if len(_balls) >= MOST_BALLS:
                _balls.clear()
            ball = _balls[key] = QPixmap(side + 2, side + 2)
            ball.fill(Qt.GlobalColor.transparent)
            on_it = QPainter(ball)
            on_it.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._sphere(on_it, color, 1, 1, side, side / 40)
            on_it.end()
        out = big * (side + 2) / side
        painter.drawPixmap(QRectF(x - out, y - out, out * 2, out * 2), ball, QRectF(ball.rect()))

    @staticmethod
    def _sphere(painter, color, x, y, across, edge):
        glow = QRadialGradient(QPointF(x + across * 0.36, y + across * 0.32), across * 0.74)
        glow.setColorAt(0, mix(color, QColor("white"), 0.72))
        glow.setColorAt(0.28, mix(color, QColor("white"), 0.16))
        glow.setColorAt(0.7, color.darker(118))
        glow.setColorAt(1, color.darker(175))
        painter.setBrush(glow)
        painter.setPen(QPen(color.darker(190), edge))
        painter.drawEllipse(QRectF(x, y, across, across))

    def paintEvent(self, _event):
        self.draw(QPainter(self))

    def draw(self, painter):
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if self.shape is None or not self.shape.atoms:
            painter.setPen(mix(QColor(self.theme.panel), QColor(self.theme.text), 0.55))
            painter.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, self.waiting)
            return
        seen, things = self._seen(), []
        nearest, furthest = max(p[2] for p in seen), min(p[2] for p in seen)
        self._range = furthest, max(nearest - furthest, 3.0)
        for i, p in enumerate(seen):
            if self._shows(i):
                things.append((p[2], 1, i, 0))
        for n, (i, j, _kind, _d) in enumerate(self.shape.bonds) if not self.filling else ():
            if self._shows(i) and self._shows(j):
                things.append((seen[i][2] * 0.75 + seen[j][2] * 0.25 - 0.05, 0, n, 0))
                things.append((seen[i][2] * 0.25 + seen[j][2] * 0.75 - 0.05, 0, n, 1))
        for _deep, atom, which, half in sorted(things):
            if atom:
                self._atom(painter, seen, which)
            else:
                self._half(painter, seen, which, half)

    def _faded(self, deep) -> int:
        """0 for what's nearest, to 5 for what's furthest: it goes a little into the page."""
        return round(5 * (1 - (deep - self._range[0]) / self._range[1]))

    def _atom(self, painter, seen, i):
        x, y, deep, size = seen[i]
        el, drawn, extra = self.shape.atoms[i]
        big = self._size(el) * size
        if x + big < 0 or y + big < 0 or x - big > self.width() or y - big > self.height():
            return  # (zoomed in past it)
        self._ball(painter, el, x, y, big, self._faded(deep))
        if self.chosen == ("atom", i):
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(self.theme.accent_text, 2.4))
            painter.drawEllipse(QPointF(x, y), big + 3, big + 3)
        if not extra and el != "C" and big > 9 and not self.filling:
            font = self.font()
            font.setPixelSize(max(8, round(big * 0.95)))
            painter.setFont(font)
            painter.setPen(QColor("#1d1d22") if self._color(el).lightnessF() > 0.55 else QColor("white"))
            painter.drawText(QRectF(x - 40, y - 40, 80, 80), Qt.AlignmentFlag.AlignCenter, el + charge_text(self.shape.made.atoms[drawn]["charge"]))

    def _half(self, painter, seen, n, half):
        """Half a bond: each half its own atom's color, and as far back as that atom."""
        i, j, kind, drawn = self.shape.bonds[n]
        (x1, y1, d1, s1), (x2, y2, d2, s2) = seen[i], seen[j]
        for end, ring in enumerate(self.shape.middles.get((i, j), ()) if kind in TO_RINGS else ()):
            if ring:  # (from the ring's middle)
                x, y, d, s = (sum(seen[k][n] for k in ring) / len(ring) for n in range(4))
                if end:
                    x2, y2, d2, s2 = x, y, d, s
                else:
                    x1, y1, d1, s1 = x, y, d, s
        long = math.hypot(x2 - x1, y2 - y1)
        if long < 0.5:
            return
        side = QPointF(-(y2 - y1) / long, (x2 - x1) / long)
        a, b, middle = QPointF(x1, y1), QPointF(x2, y2), QPointF((x1 + x2) / 2, (y1 + y2) / 2)
        far = math.dist(self.shape.places[i], self.shape.places[j]) or 1.0  # (each comes out of its ball, not from its middle)
        a, b = (at + (middle - at) * 2 * min(0.45, 0.88 * self._size(self.shape.atoms[k][0]) / far) for at, k in ((a, i), (b, j)))
        start, end = (a, middle) if half == 0 else (middle, b)
        size, faded = (s1 + s2) / 2, self._faded(d1 * 0.75 + d2 * 0.25 if half == 0 else d1 * 0.25 + d2 * 0.75)
        panel = QColor(self.theme.panel)
        color = self._color(self.shape.atoms[i if half == 0 else j][0], faded)
        if drawn in self.lit and drawn >= 0 or self.chosen == ("bond", n):
            painter.setPen(QPen(mix(panel, self.theme.accent_text, 0.75), size * 0.62, cap=Qt.PenCapStyle.FlatCap))
            painter.drawLine(start, end)

        def stick(shift, wide, style=None):
            """A round one: dark at its edges, a light along it."""
            for part, tone in ((1.0, color.darker(165)), (0.72, color), (0.24, mix(color, QColor("white"), 0.5))):
                pen = QPen(tone, max(1.0, size * wide * part), cap=Qt.PenCapStyle.FlatCap)
                if style:
                    pen.setDashPattern([v * wide / part / 0.1 if size * wide * part > 1 else v * 3 for v in style])
                painter.setPen(pen)
                painter.drawLine(start + side * shift * size, end + side * shift * size)
        if kind in ("double", "aromatic"):
            stick(-0.13, 0.13)
            stick(0.13, 0.13, [0.7, 0.6] if kind == "aromatic" else None)
        elif kind == "triple":
            stick(-0.2, 0.11), stick(0, 0.11), stick(0.2, 0.11)
        elif kind in ("ionic", "hydrogen", "partial", "hydrophobic", "vdw", *TO_RINGS):  # (nothing solid between them)
            ink = mix(panel, QColor(self.theme.text), {"ionic": 0.75, "hydrogen": 0.85, "partial": 0.9, "stacking": 0.8, "cation-pi": 0.8}.get(kind, 0.55))
            pen = QPen(ink, max(1.4, size * {"partial": 0.12, "hydrophobic": 0.10, "ionic": 0.08, "stacking": 0.09, "cation-pi": 0.09}.get(kind, 0.06)), cap=Qt.PenCapStyle.RoundCap)
            pen.setDashPattern({"ionic": [4, 3], "hydrogen": [2, 3], "partial": [1.6, 1.8], "hydrophobic": [0.01, 2.2], "stacking": [3, 2.4], "cation-pi": [3, 2.4]}.get(kind, [0.01, 4]))
            painter.setPen(pen)
            # (from the atom outward, each half: the two meet evenly in the middle)
            painter.drawLine(a if half == 0 else b, middle)
        else:
            stick(0, 0.2)
            if kind == "coordinate" and half == 1:  # (an arrow on it, to who's given the electrons)
                along = QPointF(side.y(), -side.x())
                tip = middle + along * size * 0.28
                painter.setPen(QPen(color.darker(170), 0.8))
                painter.setBrush(mix(color, QColor("white"), 0.25))
                painter.drawPolygon(QPolygonF([tip, tip - along * size * 0.42 + side * size * 0.24, tip - along * size * 0.42 - side * size * 0.24]))


class ModelBox(QWidget):
    """The model, with what turns its hydrogens and its look on and off, and what you've clicked in it."""

    def __init__(self, theme, tall=300, zooms=False):
        from .constellation_page import _button, _label, _row
        super().__init__()
        self.model = Model(theme, None, tall, zooms)
        self.hydrogens = _button("Hydrogens", lambda: self.model.set_hydrogens(self.hydrogens.isChecked()), "Segment", "Show its hydrogens")
        self.filling = _button("Full Size", lambda: self.model.set_filling(self.filling.isChecked()), "Segment", "Show how much room each atom takes up")
        again = _button("Reset", self.model.reset, "Link", "Turn it back to how it's drawn")
        for button in (self.hydrogens, self.filling, again):
            button.setAutoDefault(False)
        self.hydrogens.setCheckable(True)
        self.filling.setCheckable(True)
        self.hydrogens.setChecked(True)
        self.said = _label(HOW, "Hint")
        self.said.setMinimumHeight(2 * self.said.fontMetrics().lineSpacing() if zooms else 0)  # (what it says can take two lines there)
        self.said.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        v.addWidget(self.model)
        v.addLayout(_row(self.hydrogens, self.filling, again))
        v.addWidget(self.said)
        v.addWidget(_label(WHAT, "Hint"))
        self.model.picked.connect(lambda said, _bond: self.said.setText(said or HOW))

    def show_shape(self, shape):
        self.model.show_shape(shape)
        self.said.setText(HOW)


_one_at_a_time, _made = threading.Lock(), OrderedDict()  # (the last shapes worked out: a page is made again whenever something on it changes)
MOST_MADE = 48


def made_already(record) -> Shape | None:
    return _made.get(pack(record))


def make(record, still=lambda: True) -> Shape | None:
    """Its shape, or None if there's too much of it (on a thread: it can take a fifth of a second). `still()`: whether it's wanted
    when its turn comes."""
    made, key = Molecule(record), pack(record)
    if not record["atoms"] or len(record["atoms"]) + sum(made.hydrogens(i) for i in range(len(record["atoms"]))) > MOST:
        return None
    with _one_at_a_time:  # (many at once would only take turns with the page itself)
        shape = _made.pop(key, None)
        if shape is None:
            if not still():
                return None
            shape = Shape(record)
            shape.finish()
        _made[key] = shape
        while len(_made) > MOST_MADE:
            _made.popitem(last=False)
    return shape

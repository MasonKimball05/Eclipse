# The star map on a Constellation's page: each source a star, the nearer the more alike (star_map.py works that out), joined
# to those it's most like. Point at one to see its lines drawn and the words on them; click it (or go from star to star with
# the arrow keys) and what's under the map says what it's near, and why.
#
# It's night on it whether the Space is light or dark. A star's bigger for each quotation you've taken from it; one that's a
# ring has only its title to go by (typed in by hand, or a page with no text to keep). A dashed line with an arrow goes from
# a page to one you opened from it.

import math

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PyQt6.QtWidgets import QFrame, QSizePolicy, QVBoxLayout, QWidget

from . import citations, motion
from .theme import mix

TALL = 440
SIDE, TOP, BOTTOM = 84, 44, 48  # (room round the edge, for the names)
CLOSEST = 34  # (no two stars nearer than this: each can be seen and clicked)
REACH = 22  # (how near the pointer has to be to a star)
LONGEST = 420  # (two sources with nothing between them aren't put at each end of it)
NAME_WIDTH = 150
ARRIVE_MS, LIGHT_MS = 520, 320


def short(title: str) -> str:
    """A title without what comes after its colon."""
    head = title.split(": ")[0].strip()
    return head if len(head) > 3 else title


class Sky(QWidget):
    """`stars`: [{"id", "name", "quotes", "ring"}]; `places`: where each is, in no particular units; `lines`: [(i, j, how
    alike, [words])]; `led`: [(from, to)]. `before` {id: place}: where they were last drawn, to move from."""
    chose = pyqtSignal(int)  # (which star; -1 for none)
    opened = pyqtSignal(int)

    def __init__(self, theme, stars, places, lines, led, before=None, chosen=-1):
        super().__init__()
        self.stars, self.places, self.lines, self.led, self.before = stars, places, lines, led, before or {}
        self.chosen, self.over, self.lit, self.here = chosen, -1, 1.0 if chosen >= 0 else 0.0, 1.0
        self.paper = False
        self.night = mix(QColor("#0c0f1e"), theme.accent, 0.10)
        self.edge = mix(QColor("#171c33"), theme.accent, 0.16)
        self.white = mix(QColor("#ffffff"), theme.accent, 0.08)
        self.glow = mix(QColor("#cfe0ff"), theme.accent, 0.35)
        self.setFixedHeight(TALL)
        self.setMinimumWidth(240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setProperty("own_focus", True)  # (round the star it's on)
        self.setAccessibleName("Star map")
        self._say()
        self.at: list[QPointF] = []
        self.names: dict[int, QRectF] = {}
        self._light = QObject(self)  # (what lighting up is animated on: arriving has its own)
        self.setFont(self._font(11.5))

    def _font(self, size, weight=QFont.Weight.Medium):
        font = QFont(self.font())
        font.setPixelSize(round(size))
        font.setWeight(weight)
        return font

    # --- Where things go -----------------------------------------------------------------------------------

    def arrive(self):
        """From where they were, the new ones appearing."""
        if self.before and all(s["id"] in self.before and math.dist(self.before[s["id"]], p) < 0.01
                               for s, p in zip(self.stars, self.places)):
            return
        self.here = 0.0
        motion.animate(self, 0, 1, self._arrived, ARRIVE_MS)

    def _arrived(self, here):
        self.here = here
        self._place()
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()

    def _place(self):
        places = [p if self.here >= 1 or s["id"] not in self.before else
                  tuple(a + (b - a) * self.here for a, b in zip(self.before[s["id"]], p)) for s, p in zip(self.stars, self.places)]
        if not places:
            self.at, self.names = [], {}
            return
        xs, ys = [x for x, _ in places], [y for _, y in places]
        wide, tall = max(1.0, self.width() - 2 * SIDE), self.height() - TOP - BOTTOM
        scale = min(wide / (max(xs) - min(xs) or 1e-6), tall / (max(ys) - min(ys) or 1e-6), LONGEST)
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        mx, my = self.width() / 2, TOP + tall / 2
        at = [[mx + (x - cx) * scale, my + (y - cy) * scale] for x, y in places]
        low, high = min(SIDE, self.width() / 2), max(self.width() - SIDE, self.width() / 2)
        for _ in range(40):
            moved = False
            for i, a in enumerate(at):
                for b in at[:i]:
                    dx, dy = a[0] - b[0], a[1] - b[1]
                    far = math.hypot(dx, dy)
                    if far >= CLOSEST - 0.5:
                        continue
                    if far < 0.01:
                        dx, dy, far = math.cos(i), math.sin(i), 1.0
                        push = CLOSEST / 2
                    else:
                        push = (CLOSEST - far) / 2
                    for star, way in ((a, 1), (b, -1)):
                        star[0] += dx / far * push * way
                        star[1] += dy / far * push * way
                    moved = True
            for star in at:
                star[0] = min(max(star[0], low), high)
                star[1] = min(max(star[1], TOP), self.height() - BOTTOM)
            if not moved:
                break
        self.at = [QPointF(x, y) for x, y in at]
        self._name()

    def size_of(self, i) -> float:
        return 4.2 + min(self.stars[i]["quotes"], 6) * 0.8

    def _name(self):
        """Which names there's room for, and where: those with the most lines first, under the star, or over it, or beside it."""
        metrics = QFontMetricsF(self._font(11.5))
        self.names, taken = {}, [QRectF(p.x() - 9, p.y() - 9, 18, 18) for p in self.at]
        joined = [sum(i in line[:2] for line in self.lines) for i in range(len(self.at))]
        order = sorted(range(len(self.at)), key=lambda i: (i != self.chosen, -joined[i], -self.stars[i]["quotes"], i))
        for i in order:
            wide = min(NAME_WIDTH, metrics.horizontalAdvance(self.stars[i]["name"]) + 4)
            tall, p, off = metrics.height(), self.at[i], self.size_of(i) + 6
            inside = self._round(p, wide, tall, off)
            found = next((r for r in inside if not any(r.intersects(other) for other in taken)), None)
            if found is None and i == self.chosen and inside:
                found = inside[0]
            if found is not None:
                self.names[i] = found
                taken.append(found)

    def _round(self, p, wide, tall, off) -> list[QRectF]:
        """The places for a name about a star that are inside the map, the best first."""
        tries = [(p.x() - wide / 2, p.y() + off), (p.x() - wide / 2, p.y() - off - tall), (p.x() + off, p.y() - tall / 2),
                 (p.x() - off - wide, p.y() - tall / 2), (p.x() - 8, p.y() + off), (p.x() - wide + 8, p.y() + off),
                 (p.x() - 8, p.y() - off - tall), (p.x() - wide + 8, p.y() - off - tall)]
        return [QRectF(x, y, wide, tall) for x, y in tries
                if x >= 8 and x + wide <= self.width() - 8 and y >= 6 and y + tall <= self.height() - 6]

    # --- Pointing and choosing -----------------------------------------------------------------------------

    def star_at(self, point) -> int:
        far, i = min(((math.hypot(p.x() - point.x(), p.y() - point.y()), i) for i, p in enumerate(self.at)), default=(REACH, -1))
        if far < REACH:
            return i
        return next((i for i, r in self.names.items() if r.contains(point)), -1)

    @property
    def shown(self) -> int:
        """The star whose lines are lit: the one pointed at, or chosen."""
        return self.over if self.over >= 0 else self.chosen

    def _look(self, over=None, chosen=None):
        was = self.shown
        self.over = self.over if over is None else over
        self.chosen = self.chosen if chosen is None else chosen
        if self.shown != was:
            self.lit = 0.0
            if self.shown >= 0:
                motion.animate(self._light, 0, 1, self._lighten, LIGHT_MS)
            else:
                motion.stop(self._light)
        self.update()

    def _lighten(self, lit):
        self.lit = lit
        self.update()

    def choose(self, i):
        if i != self.chosen:
            self._look(chosen=i)
            self._name()
            self._say()
            self.chose.emit(i)

    def _say(self):
        self.setAccessibleDescription(self.stars[self.chosen]["name"] if self.chosen >= 0 else
                                      f"{len(self.stars)} sources. The arrow keys go from star to star." if self.stars else "No sources yet")

    def mouseMoveEvent(self, event):
        over = self.star_at(event.position())
        if over != self.over:
            self.setCursor(Qt.CursorShape.PointingHandCursor if over >= 0 else Qt.CursorShape.ArrowCursor)
            self._look(over=over)

    def leaveEvent(self, _event):
        self._look(over=-1)

    def mousePressEvent(self, event):
        event.accept()  # (or it's the window's, to drag it by)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.choose(self.star_at(event.position()))

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and (i := self.star_at(event.position())) >= 0:
            self.opened.emit(i)

    def keyPressEvent(self, event):
        way = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}.get(event.key())
        if way is not None and self.at:
            self.choose(self.beside(self.chosen, way))
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.chosen >= 0:
            self.opened.emit(self.chosen)
        elif event.key() == Qt.Key.Key_Escape and self.chosen >= 0:
            self.choose(-1)
        else:
            super().keyPressEvent(event)

    def beside(self, i, way) -> int:
        """The star you get to going that way from one; the same if there are none that way."""
        if i < 0:
            return min(range(len(self.at)), key=lambda j: self.at[j].x() + self.at[j].y())
        found = []
        for j, p in enumerate(self.at):
            dx, dy = p.x() - self.at[i].x(), p.y() - self.at[i].y()
            along, off = dx * way[0] + dy * way[1], abs(dx * way[1]) + abs(dy * way[0])
            if j != i and along > 0 and off <= along * 2:
                found.append((along + 2 * off, j))
        return min(found)[1] if found else i

    # --- Drawing -------------------------------------------------------------------------------------------

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.draw(p)
        p.end()

    def on_paper(self, wide, tall):
        """Dark on white, for a page of that size: with nothing chosen, and all of it there."""
        self.night = self.edge = QColor("#ffffff")
        self.white, self.glow, self.paper = QColor("#141a33"), QColor("#4a63b8"), True
        self.over, self.here, self.before = -1, 1.0, {}
        self.setFixedSize(wide, tall)
        self._place()

    def draw(self, p):
        card = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        sky = QLinearGradient(card.topLeft(), card.bottomLeft())
        sky.setColorAt(0, self.night)
        sky.setColorAt(1, self.edge)
        focus = self.hasFocus()
        p.setPen(QPen(self._faded(self.white, 0.55 if focus else 0.10), 1.5 if focus else 1))
        p.setBrush(sky)
        p.drawRoundedRect(card, 14, 14)
        shown = self.shown
        near = {j for a, b, *_ in self.lines for j in (a, b) if shown in (a, b)} | \
            {j for pair in self.led for j in pair if shown in pair} | {shown}
        for a, b, much, _words in self.lines:
            strong = 0.16 + 0.34 * much
            p.setPen(QPen(self._faded(self.white, self.here * strong * (1 if shown < 0 else 0.35)), 1 + much))
            p.drawLine(self.at[a], self.at[b])
        for a, b in self.led:
            self._arrow(p, a, b, self.here * (0.45 if shown < 0 else 0.9 if shown in (a, b) else 0.15))
        if shown >= 0:
            for a, b, much, _words in self.lines:
                if shown in (a, b):
                    start, end = (self.at[a], self.at[b]) if a == shown else (self.at[b], self.at[a])
                    p.setPen(QPen(self._faded(self.glow, 0.95), 1.4 + much))
                    p.drawLine(start, start + (end - start) * self.lit)
        for i in range(len(self.at)):
            self._star(p, i, 1.0 if shown < 0 or i in near else 0.4, i == shown)
        p.setFont(self._font(11.5))
        for i, room in self.names.items():
            if i != shown:
                self._written(p, room, self.stars[i]["name"], self.here * (0.82 if shown < 0 or i in near else 0.28))
        if shown >= 0:
            self._explain(p, shown)
        if not self.stars:
            p.setFont(self._font(13))
            p.setPen(self._faded(self.white, 0.6))
            p.drawText(card, Qt.AlignmentFlag.AlignCenter, "No stars yet")

    @staticmethod
    def _faded(color, alpha) -> QColor:
        color = QColor(color)
        color.setAlphaF(min(1.0, max(0.0, alpha)))
        return color

    def _star(self, p, i, bright, shown):
        fresh = self.stars[i]["id"] not in self.before
        size = self.size_of(i) * (self.here if fresh else 1.0) * (1 + 0.25 * self.lit if shown else 1)
        if size < 0.1:
            return
        at, wide = self.at[i], size * (3.6 if shown else 2.8)
        p.setPen(Qt.PenStyle.NoPen)
        if not self.paper:
            halo = QRadialGradient(at, wide)
            halo.setColorAt(0, self._faded(self.glow, 0.55 * bright))
            halo.setColorAt(1, self._faded(self.glow, 0))
            p.setBrush(halo)
            p.drawEllipse(at, wide, wide)
        if self.stars[i]["ring"]:
            p.setPen(QPen(self._faded(self.white, bright), 1.6))
            p.setBrush(self.night)
        else:
            p.setBrush(self._faded(self.white, bright))
        p.drawEllipse(at, size, size)
        if i == self.chosen:
            p.setPen(QPen(self._faded(self.glow, 0.9), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(at, size + 5, size + 5)

    def _arrow(self, p, a, b, alpha):
        start, end = self.at[a], self.at[b]
        dx, dy = end.x() - start.x(), end.y() - start.y()
        far = math.hypot(dx, dy)
        if far < 30:
            return
        # (bowed, so it's not lost under a line between the same two)
        bow = min(26.0, far * 0.16)
        turn = QPointF((start.x() + end.x()) / 2 - dy / far * bow, (start.y() + end.y()) / 2 + dx / far * bow)
        path = QPainterPath(start)
        path.quadTo(turn, end)
        pen = QPen(self._faded(self.glow, alpha), 1.3)
        pen.setDashPattern([4, 4])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        tip, angle = path.pointAtPercent(0.5), math.atan2(dy, dx)
        head = QPainterPath(tip + QPointF(math.cos(angle) * 5, math.sin(angle) * 5))
        for side in (2.5, -2.5):
            head.lineTo(tip + QPointF(math.cos(angle + side) * 5.5, math.sin(angle + side) * 5.5))
        head.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._faded(self.glow, alpha))
        p.drawPath(head)

    def _written(self, p, room, text, alpha):
        # (the sky behind it, over any line that runs through it)
        down = room.center().y() / max(1, self.height())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._faded(mix(self.night, self.edge, down), 0.85 * min(1.0, alpha * 1.3)))
        p.drawRoundedRect(room.adjusted(-2, 1, 2, -1), 5, 5)
        p.setPen(self._faded(self.white, alpha))
        text = QFontMetricsF(p.font()).elidedText(text, Qt.TextElideMode.ElideRight, room.width() + 1)
        p.drawText(room, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextSingleLine, text)

    def _tag(self, p, room, text, alpha, back=0.86):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._faded(self.night, back * alpha))
        p.drawRoundedRect(room.adjusted(-5, -2, 5, 2), 6, 6)
        self._written(p, room, text, alpha)

    def _explain(self, p, shown):
        """The whole name of the star that's lit, and on its lines the words they're there for."""
        p.setFont(self._font(12.5, QFont.Weight.DemiBold))
        metrics, at = QFontMetricsF(p.font()), self.at[shown]
        wide = min(metrics.horizontalAdvance(self.stars[shown]["name"]) + 2, self.width() - 40)
        near = {j for line in self.lines if shown in line[:2] for j in line[:2]} - {shown}
        keep = [QRectF(self.at[j].x() - 12, self.at[j].y() - 12, 24, 24) for j in near] + [self.names[j] for j in near if j in self.names]
        # (where it hides the least of what it's joined to)
        tries = self._round(at, wide, metrics.height(), self.size_of(shown) + 12) or \
            [QRectF((self.width() - wide) / 2, max(8.0, at.y() - 40), wide, metrics.height())]
        name = min(tries, key=lambda r: sum(r.adjusted(-6, -3, 6, 3).intersects(k) for k in keep))
        taken = [name.adjusted(-6, -3, 6, 3), *keep, *(QRectF(q.x() - 9, q.y() - 9, 18, 18) for q in self.at)]
        p.setFont(self._font(11))
        metrics = QFontMetricsF(p.font())
        for a, b, _much, words in sorted((x for x in self.lines if shown in x[:2]), key=lambda x: -x[2]):
            text = ", ".join(words[:2])
            other = self.at[b if a == shown else a]
            wide = min(metrics.horizontalAdvance(text) + 2, 190)
            for along in (0.5, 0.6, 0.4, 0.7, 0.3):
                spot = at + (other - at) * along
                room = QRectF(spot.x() - wide / 2, spot.y() - metrics.height() / 2, wide, metrics.height())
                if self.rect().toRectF().adjusted(8, 4, -8, -4).contains(room) and not any(room.adjusted(-5, -2, 5, 2).intersects(t) for t in taken):
                    taken.append(room.adjusted(-6, -3, 6, 3))
                    self._tag(p, room, text, self.lit)
                    break
        p.setFont(self._font(12.5, QFont.Weight.DemiBold))
        self._tag(p, name, self.stars[shown]["name"], 1.0)


def drawn(theme, one, sky, before=None, chosen="") -> Sky:
    """`sky`: what the store works out for it (constellations.sky)."""
    sources, near = sky["sources"], sky["near"]
    most = max((v for row in near.like for v in row), default=0) or 1
    where = {s["id"]: i for i, s in enumerate(sources)}
    stars = [{"id": s["id"], "name": short(s["title"] or "Untitled"), "ring": s["id"] in sky["bare"],
              "quotes": sum(q["source"] == s["id"] for q in one["quotes"])} for s in sources]
    lines = [(a, b, near.like[a][b] / most, near.why(a, b)) for a, b in near.lines()]
    led = [(where[s["led"]], i) for i, s in enumerate(sources) if s.get("led") in where]
    return Sky(theme, stars, sky["places"], lines, led, before, where.get(chosen, -1))


def legend(one, sky, led) -> str:
    says = ["Nearer stars are more alike, by the words they share."]
    if one["quotes"]:
        says.append("A bigger one has more quotations from it.")
    if sky["bare"]:
        says.append("A ring has only its title to go by.")
    if led:
        says.append("A dashed arrow goes from a page to one you opened from it.")
    return " ".join(says)


class StarMap(QWidget):
    """The sky, and under it what there is to say about the star you chose."""

    def __init__(self, page, one, sky, before, chosen=""):
        super().__init__()
        self.page, self.one, self.sources, self.near, self.bare = page, one, sky["sources"], sky["near"], sky["bare"]
        self.sky, self.legend = drawn(page.browser.theme, one, sky, before, chosen), sky
        self.led = self.sky.led
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        v.addWidget(self.sky)
        self.about = QFrame()
        self.about.setObjectName("OptionsCard")
        self.inside = QVBoxLayout(self.about)
        self.inside.setContentsMargins(18, 14, 18, 14)
        v.addWidget(self.about)
        self.said = None
        self.sky.chose.connect(self._chose)
        self.sky.opened.connect(lambda i: page.show_source(self.sources[i]["id"]))
        self._say(self.sky.chosen)

    def _chose(self, i):
        self.page.star = self.sources[i]["id"] if i >= 0 else ""
        self._say(i)

    def _say(self, i):
        if self.said is not None:
            self.said.hide()  # (gone in a moment: what was pressed may be in it)
            self.said.deleteLater()
        self.said = QWidget()
        self.inside.addWidget(self.said)
        v = QVBoxLayout(self.said)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.beside = {}  # {which star: the button that goes to it}
        self._legend(v) if i < 0 else self._star(v, i)

    def _legend(self, v):
        from .constellation_page import _button, _label, _row
        if not self.sources:
            v.addWidget(_label("Each source you add is a star here", "InfoTitle"))
            v.addWidget(_label("The nearer two are, the more alike they are, and lines join the ones that go together.", "Hint"))
            v.addSpacing(4)
            v.addLayout(_row(_button("Add a Source", lambda: self.page.set_view("list"), says="Go to Sources, to add one")))
            return
        v.addWidget(_label("Click a star to see what it's near, and why", "InfoTitle"))
        more = " There's more to see with a few more sources." if len(self.sources) < 3 else ""
        v.addWidget(_label(legend(self.one, self.legend, self.led) + more, "Hint"))

    def _star(self, v, i):
        from .constellation_page import _button, _label, _row
        source, near = self.sources[i], self.near.nearest(i)
        v.addWidget(_label(source["title"] or "Untitled", "InfoTitle"))
        about = self.near.about(i)
        v.addWidget(_label(citations.KINDS[source["kind"]] + (f" · mostly about {', '.join(about)}" if about else ""), "Hint"))
        if source["id"] in self.bare:
            v.addWidget(_label("No text was kept for it, so there's only its title to go by.", "Hint"))
        for j in near:
            self._other(v, "Near", j, "both say " + ", ".join(self.near.why(i, j)))
        if not near:
            v.addWidget(_label("Nothing else here is much like it." if len(self.sources) > 1 else "It's the only one here so far.", "Hint"))
        for a, b in self.led:
            if i in (a, b):
                self._other(v, "Led to" if a == i else "Opened from", b if a == i else a, "")
        buttons = [_button("Show in List", lambda: self.page.show_source(source["id"]))]
        if source["url"]:
            buttons.append(_button("Open", lambda: self.page.browser.open_url(source["url"]), says="Open its page"))
        if about:
            self.more = _button("Search for More Like It", lambda: self.page.search(" ".join(about)))
            self.more.setToolTip("Searches the web for the words it's mostly about")
            buttons.append(self.more)
        v.addSpacing(4)
        v.addLayout(_row(*buttons))

    def _other(self, v, how, j, why):
        from .constellation_page import _button, _label, _row
        name = short(self.sources[j]["title"] or "Untitled")
        go = _button(name if len(name) <= 48 else name[:47].rstrip() + "…", lambda: self.sky.choose(j), "Link", f"{how} {name}")
        go.setStyleSheet(f"color: {self.page.browser.theme.accent_text.name()};")
        self.beside[j] = go
        v.addLayout(_row(_label(how, "Hint", wrap=False), go, *([_label(why, "Hint", wrap=False)] if why else []), spacing=2))

# A Constellation's own sign: one of the sky's real constellations, picked at random when it's made, drawn small beside its
# name in the sidebar and larger inside it. As the sky has them: each star by its place (right ascension in hours,
# declination in degrees) and how bright it is (its magnitude), laid flat round their middle, north up and east on the left.

import math
import random
from functools import lru_cache

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

# key: (name, [(hours, degrees, magnitude)], [the stars a line goes through])
SIGNS = {
    "andromeda": ("Andromeda", [(0.140, 29.09, 2.1), (0.655, 30.86, 3.3), (1.162, 35.62, 2.1), (2.065, 42.33, 2.1),
                                (0.946, 38.50, 3.9), (0.830, 41.08, 4.5)], [(0, 1, 2, 3), (2, 4, 5)]),
    "aquila": ("Aquila", [(19.846, 8.87, 0.8), (19.771, 10.61, 2.7), (19.922, 6.41, 3.7), (19.425, 3.11, 3.4),
                          (19.090, 13.86, 3.0), (19.104, -4.88, 3.4), (20.188, -0.82, 3.2)], [(1, 0, 2, 6), (0, 3, 5), (3, 4)]),
    "bootes": ("Boötes", [(14.261, 19.18, 0.0), (14.750, 27.07, 2.4), (15.258, 33.31, 3.5), (15.032, 40.39, 3.5),
                          (14.535, 38.31, 3.0), (14.531, 30.37, 3.6), (13.911, 18.40, 2.7)], [(0, 1, 2, 3, 4, 5, 0, 6)]),
    "cassiopeia": ("Cassiopeia", [(0.153, 59.15, 2.3), (0.675, 56.54, 2.2), (0.945, 60.72, 2.2), (1.430, 60.24, 2.7),
                                  (1.907, 63.67, 3.4)], [(0, 1, 2, 3, 4)]),
    "cepheus": ("Cepheus", [(21.310, 62.59, 2.5), (21.478, 70.56, 3.2), (23.656, 77.63, 3.2), (22.828, 66.20, 3.5),
                            (22.181, 58.20, 3.4)], [(0, 1, 2, 3, 4, 0), (1, 3)]),
    "corona": ("Corona Borealis", [(15.549, 31.36, 4.1), (15.464, 29.11, 3.7), (15.578, 26.71, 2.2), (15.712, 26.30, 3.8),
                                   (15.827, 26.07, 4.6), (15.960, 26.88, 4.1), (16.024, 29.85, 5.0)], [(0, 1, 2, 3, 4, 5, 6)]),
    "crux": ("Southern Cross", [(12.443, -63.10, 0.8), (12.519, -57.11, 1.6), (12.795, -59.69, 1.3), (12.252, -58.75, 2.8)],
             [(0, 1), (2, 3)]),
    "cygnus": ("Cygnus", [(20.690, 45.28, 1.3), (20.370, 40.26, 2.2), (20.770, 33.97, 2.5), (19.750, 45.13, 2.9),
                          (19.512, 27.96, 3.1), (19.938, 35.08, 3.9)], [(0, 1, 5, 4), (2, 1, 3)]),
    "delphinus": ("Delphinus", [(20.554, 11.30, 4.0), (20.626, 14.60, 3.6), (20.661, 15.91, 3.8), (20.777, 16.12, 3.9),
                                (20.724, 15.07, 4.4)], [(0, 1, 2, 3, 4, 1)]),
    "gemini": ("Gemini", [(7.577, 31.89, 1.6), (7.755, 28.03, 1.1), (7.186, 30.25, 4.4), (6.732, 25.13, 3.0),
                          (6.383, 22.51, 2.9), (7.335, 21.98, 3.5), (7.068, 20.57, 4.0), (6.629, 16.40, 1.9)],
               [(0, 2, 3, 4), (0, 1, 5, 6, 7)]),
    "leo": ("Leo", [(10.139, 11.97, 1.4), (10.122, 16.76, 3.5), (10.333, 19.84, 2.0), (10.278, 23.42, 3.4),
                    (9.879, 26.01, 3.9), (9.764, 23.77, 3.0), (11.235, 20.52, 2.6), (11.818, 14.57, 2.1), (11.237, 15.43, 3.3)],
            [(5, 4, 3, 2, 1, 0, 8, 7, 6, 2), (6, 8)]),
    "lyra": ("Lyra", [(18.616, 38.78, 0.0), (18.746, 37.61, 4.3), (18.908, 36.90, 4.2), (18.982, 32.69, 3.2),
                      (18.835, 33.36, 3.5)], [(0, 1, 2, 3, 4, 1)]),
    "orion": ("Orion", [(5.919, 7.41, 0.5), (5.419, 6.35, 1.6), (5.533, -0.30, 2.2), (5.604, -1.20, 1.7), (5.679, -1.94, 1.7),
                        (5.796, -9.67, 2.1), (5.242, -8.20, 0.1), (5.585, 9.93, 3.3)], [(0, 7, 1, 2, 3, 4, 0), (4, 5, 6, 2)]),
    "pegasus": ("Pegasus", [(0.140, 29.09, 2.1), (23.063, 28.08, 2.4), (23.079, 15.21, 2.5), (0.220, 15.18, 2.8),
                            (21.736, 9.88, 2.4), (22.170, 6.20, 3.5), (22.691, 10.83, 3.4), (22.717, 30.22, 2.9)],
                [(0, 1, 2, 3, 0), (2, 6, 5, 4), (1, 7)]),
    "scorpius": ("Scorpius", [(16.006, -22.62, 2.3), (16.091, -19.81, 2.6), (15.981, -26.11, 2.9), (16.490, -26.43, 1.0),
                              (16.598, -28.22, 2.8), (16.836, -34.29, 2.3), (16.864, -38.05, 3.0), (16.900, -42.36, 3.6),
                              (17.203, -43.24, 3.3), (17.622, -43.00, 1.9), (17.793, -40.13, 3.0), (17.708, -39.03, 2.4),
                              (17.560, -37.10, 1.6)], [(1, 0, 2), (0, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12)]),
    "taurus": ("Taurus", [(4.599, 16.51, 0.9), (5.438, 28.61, 1.7), (5.627, 21.14, 3.0), (4.330, 15.63, 3.7), (4.382, 17.54, 3.8),
                          (4.477, 19.18, 3.5), (4.011, 12.49, 3.5)], [(2, 0, 3, 4, 5, 1), (3, 6)]),
    "ursa_major": ("Big Dipper", [(11.062, 61.75, 1.8), (11.031, 56.38, 2.4), (11.897, 53.69, 2.4), (12.257, 57.03, 3.3),
                                  (12.900, 55.96, 1.8), (13.399, 54.93, 2.2), (13.792, 49.31, 1.9)], [(3, 0, 1, 2, 3, 4, 5, 6)]),
    "ursa_minor": ("Little Dipper", [(2.530, 89.26, 2.0), (17.537, 86.59, 4.4), (16.766, 82.04, 4.2), (15.734, 77.79, 4.3),
                                     (14.845, 74.16, 2.1), (15.345, 71.83, 3.0), (16.292, 75.76, 5.0)], [(0, 1, 2, 3, 4, 5, 6, 3)]),
}


def pick(used=()) -> str:
    """One at random, not one of those `used` while there are others."""
    return random.choice([k for k in SIGNS if k not in set(used)] or list(SIGNS))


def for_id(its_id: str) -> str:
    """The one for a Constellation that hasn't got one kept: always the same."""
    return sorted(SIGNS)[sum(its_id.encode()) % len(SIGNS)]


@lru_cache(maxsize=None)
def shape(key: str) -> tuple:
    """((x, y, size), …), ((a, b), …): its stars in a square from 0 to 1, how big each is (1 the brightest), and which are
    joined."""
    _name, stars, lines = SIGNS[key]
    at = []
    for hours, degrees, _m in stars:
        a, d = math.radians(hours * 15), math.radians(degrees)
        at.append((math.cos(d) * math.cos(a), math.cos(d) * math.sin(a), math.sin(d)))
    middle = [sum(p[i] for p in at) for i in range(3)]
    long = math.sqrt(sum(m * m for m in middle))
    cx, cy, cz = (m / long for m in middle)
    flat = math.hypot(cx, cy)
    east = (-cy / flat, cx / flat, 0.0)
    north = (-cz * cx / flat, -cz * cy / flat, flat)
    flat_at = [(-sum(p * e for p, e in zip(s, east)), -sum(p * n for p, n in zip(s, north))) for s in at]
    left, top = min(x for x, _ in flat_at), min(y for _, y in flat_at)
    wide, tall = max(x for x, _ in flat_at) - left, max(y for _, y in flat_at) - top
    side = max(wide, tall)
    points = tuple((round((x - left + (side - wide) / 2) / side, 4), round((y - top + (side - tall) / 2) / side, 4),
                    round(max(0.45, min(1.0, 1.1 - 0.14 * m)), 3)) for (x, y), (_h, _d, m) in zip(flat_at, stars))
    return points, tuple((a, b) for line in lines for a, b in zip(line, line[1:]))


def reached(count: int, lines) -> list:
    """When a line drawn through them all, one after the other, gets to each star (0 the start, 1 the end)."""
    at = [1.0] * count
    for i, (a, b) in enumerate(lines):
        at[a], at[b] = min(at[a], i / len(lines)), min(at[b], (i + 1) / len(lines))
    return at


def paint(p: QPainter, rect: QRectF, key: str, color: QColor, star=1.0, trace=0.0, shine=0.0):
    """The sign in `rect`, its lines faint. `star`: how big its stars are, times what suits its size. Pointed at, a bright
    line is drawn through it, `trace` of the way, each star swelling as it's reached; `shine` is how bright that line is."""
    points, lines = shape(key if key in SIGNS else "cassiopeia")
    side = min(rect.width(), rect.height())
    big = max(1.3, side * 0.055) * star
    room = side - 2 * big
    at = [QPointF(rect.center().x() - room / 2 + x * room, rect.center().y() - room / 2 + y * room) for x, y, _s in points]
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    faint = QColor(color)
    faint.setAlphaF(color.alphaF() * 0.45)
    p.setPen(QPen(faint, max(0.8, side * 0.018)))
    for a, b in lines:
        p.drawLine(at[a], at[b])
    if shine > 0:
        bright = QColor(color)
        bright.setAlphaF(color.alphaF() * shine)
        p.setPen(QPen(bright, max(1.1, side * 0.026)))
        for i, (a, b) in enumerate(lines):
            if (part := min(1.0, trace * 1.3 * len(lines) - i)) > 0:
                p.drawLine(at[a], at[a] + (at[b] - at[a]) * part)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    for point, (_x, _y, size), when in zip(at, points, reached(len(points), lines)):
        since = min(1.0, max(0.0, (trace * 1.3 - when) / 0.3))  # (1.3: the last one swells and settles too)
        swell = 1 + shine * (0.7 * math.sin(math.pi * since) + 0.12 * since)
        p.drawEllipse(point, big * size * swell, big * size * swell)
    p.restore()


@lru_cache(maxsize=256)
def _picture(key, rgba, size) -> QIcon:
    picture = QPixmap(size * 2, size * 2)
    picture.setDevicePixelRatio(2)
    picture.fill(Qt.GlobalColor.transparent)
    p = QPainter(picture)
    paint(p, QRectF(0, 0, size, size), key, QColor.fromRgba(rgba))
    p.end()
    return QIcon(picture)


def icon(key: str, color: QColor, size=20) -> QIcon:
    return _picture(key, QColor(color).rgba(), size)

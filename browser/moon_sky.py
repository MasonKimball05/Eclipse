# The picture in an Eclipse Moon (moon_native.Eclipse): the Sun, and the Moon on its way over it. The nearer the day, the
# more of it is covered; and as it happens, it's as that kind of eclipse looks at its fullest.

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QRadialGradient

FAR = 1.7          # (how far apart they start, in the Sun's widths)
RING = 0.86        # (an annular one's Moon is this much of the Sun's width, and so leaves a ring)
PARTLY = 0.42      # (how near a partial one's gets)
SUN, GLOW, SKY = "#ffc84a", "#ffdf94", "#1c1c1f"


def paint(painter: QPainter, middle: QPointF, radius: float, kind: str, near: float):
    """`near`: from 0, just after the last one, to 1, as it happens."""
    near = min(max(near, 0.0), 1.0)
    least = PARTLY if kind == "partial" else 0.0
    apart = (least + (FAR - least) * (1 - near)) * 2 * radius
    covered = kind in ("total", "hybrid") and near >= 1
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    glow = QRadialGradient(middle, radius * 1.75)
    for at, color, alpha in ((0.5, "#ffffff" if covered else GLOW, 0.95 if covered else 0.45), (0.72, GLOW, 0.22), (1.0, GLOW, 0.0)):
        shade = QColor(color)
        shade.setAlphaF(alpha)
        glow.setColorAt(at, shade)
    painter.setBrush(glow)
    painter.drawEllipse(middle, radius * 1.75, radius * 1.75)
    sun, moon = QPainterPath(), QPainterPath()
    sun.addEllipse(middle, radius, radius)
    size = radius * (RING if kind == "annular" else 1.03)
    moon.addEllipse(middle + QPointF(apart * 0.94, -apart * 0.34), size, size)  # (from up on the right)
    painter.fillPath(sun, QColor(SUN))
    painter.fillPath(moon.intersected(sun), QColor(SKY))
    painter.restore()

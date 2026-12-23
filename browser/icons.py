# Space icons: either a line icon from the Phosphor set ("ph.planet") or an emoji ("🎮").
# Line icons are drawn in the theme's text color, so a row of them stays calm and readable;
# emoji keep their own colors. No icon falls back to a dot in the Space's color.

from functools import lru_cache

import qtawesome as qta
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QIconEngine, QPainter, QPixmap

from .theme import dot_icon

# The icon sets Eclipse draws from, of the twelve qtawesome brings: loading them all, at the first icon, was 40 ms of
# every launch (tests/test_icons.py: none from another set is used)
ICON_SETS = ("ph", "msc")
if hasattr(qta, "_BUNDLED_FONTS"):
    qta._BUNDLED_FONTS = tuple(font for font in qta._BUNDLED_FONTS if font[0] in ICON_SETS)

# Curated for Spaces, in the order the picker shows them
SYMBOLS = [
    "ph.house", "ph.briefcase", "ph.code", "ph.terminal-window", "ph.book-open", "ph.graduation-cap",
    "ph.notebook", "ph.pencil", "ph.palette", "ph.paint-brush-broad", "ph.camera", "ph.film-strip",
    "ph.music-notes", "ph.headphones", "ph.game-controller", "ph.trophy", "ph.barbell", "ph.bicycle",
    "ph.heart", "ph.star", "ph.sparkle", "ph.crown", "ph.diamond", "ph.gift",
    "ph.planet", "ph.globe", "ph.rocket", "ph.lightning", "ph.fire", "ph.sun",
    "ph.moon", "ph.leaf", "ph.tree", "ph.coffee", "ph.pizza", "ph.shopping-cart",
    "ph.airplane", "ph.car", "ph.compass", "ph.anchor", "ph.flag", "ph.chart-line",
    "ph.currency-dollar", "ph.bank", "ph.buildings", "ph.flask", "ph.atom", "ph.cpu",
    "ph.wrench", "ph.bug", "ph.newspaper", "ph.calendar", "ph.chat-circle", "ph.envelope",
    "ph.users", "ph.user", "ph.dog", "ph.cat", "ph.first-aid", "ph.smiley",
]

EMOJI = ["🏠", "💼", "💻", "📚", "🎓", "🎨", "🎵", "🎮", "⚽️", "🏋️", "✈️", "🌍",
         "🔥", "⭐️", "🚀", "💡", "🧪", "💰", "🛒", "🍕", "☕️", "🌱", "❤️", "✝️"]


def is_symbol(value: str) -> bool:
    return value.startswith("ph.")


@lru_cache(maxsize=256)  # drawing emoji is slow (Apple Color Emoji), and the same few repeat
def emoji_icon(text: str, size: int = 32) -> QIcon:
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    font = QFont()
    font.setPixelSize(int(size * 0.82))
    p.setFont(font)
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, text)
    p.end()
    return QIcon(pm)


# A row of three dots, by name: how big across each is and how far apart, of the icon's size. Drawn here, as the icon
# font's own aren't alike: one of its three is up to half the size of the others.
DOTS = {"ph.dots-three-outline-fill": (0.215, 0.28), "ph.dots-three-bold": (0.155, 0.23), "ph.dots-three": (0.12, 0.22)}


class _Dots(QIconEngine):
    def __init__(self, name, color, active=None, disabled=None):
        super().__init__()
        self.name, self.colors = name, (color, active or color, disabled or color)

    def clone(self):
        return _Dots(self.name, *self.colors)

    def pixmap(self, size, mode, state):
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        self.paint(painter, pixmap.rect(), mode, state)
        painter.end()
        return pixmap

    def paint(self, painter, rect, mode, _state):
        # (whole pixels of the screen, each dot and each step: the edges of all three come out the same)
        ratio = painter.device().devicePixelRatioF()
        side = min(rect.width(), rect.height()) * ratio
        across, step = (max(round(part * side), 2) for part in DOTS[self.name])
        x = round(rect.x() * ratio + (rect.width() * ratio - 2 * step - across) / 2)
        y = round(rect.y() * ratio + (rect.height() * ratio - across) / 2)
        normal, active, disabled = self.colors
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(disabled if mode == QIcon.Mode.Disabled else normal if mode == QIcon.Mode.Normal else active)
        for n in range(3):
            painter.drawEllipse(QRectF((x + n * step) / ratio, y / ratio, across / ratio, across / ratio))
        painter.restore()


def icon(name, color, **colors) -> QIcon:
    """qta.icon, but for three dots."""
    if name in DOTS:
        return QIcon(_Dots(name, QColor(color), *(QColor(c) if (c := colors.get(k)) is not None else None
                                                  for k in ("color_active", "color_disabled"))))
    return qta.icon(name, color=color, **colors)


@lru_cache(maxsize=1024)
def _symbol(name: str, rgba: int, active_rgba: int | None) -> QIcon:
    active = {} if active_rgba is None else {"color_active": QColor.fromRgba(active_rgba)}
    return icon(name, QColor.fromRgba(rgba), **active)


def symbol(name: str, color, active=None) -> QIcon:
    """A cached line icon. The sidebar asks for the same few icons on every tab switch."""
    color = QColor(color)
    return _symbol(name, color.rgba(), QColor(active).rgba() if active is not None else None)


def space_icon(space, color: QColor, size: int = 32) -> QIcon:
    """The icon for a Space: its symbol (tinted), its emoji, or a dot in its color."""
    value = getattr(space, "icon", "") or ""
    if is_symbol(value):
        try:
            return symbol(value, color)
        except Exception:  # an icon name from a newer icon set; fall through to the dot
            pass
    elif value:
        return emoji_icon(value, size)
    return dot_icon(space.color, max(size // 2, 10))

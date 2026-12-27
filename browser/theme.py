# Colors, per-Space theming and the app-wide stylesheet.
#
# Like Arc, every Space has an accent color; the whole window chrome is tinted
# with a soft gradient of it. Light/dark follows the macOS appearance setting.

import html
import random
import sys
import textwrap
import time
from collections import OrderedDict
from dataclasses import dataclass
from functools import lru_cache

from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import (QBrush, QColor, QCursor, QFont, QGuiApplication, QIcon, QImage, QLinearGradient, QPainter,
                         QPainterPath, QPixmap, QTransform)
from PyQt6.QtWidgets import QComboBox, QLabel, QMenu, QStyledItemDelegate, QWidget

from . import linux_frame, textures

LOADING_HEIGHT = 3  # a loading page's bar

PALETTE = [
    ("Lavender", "#8b7cf6"),
    ("Ocean", "#3b82f6"),
    ("Mint", "#14b8a6"),
    ("Rose", "#f43f5e"),
    ("Peach", "#f97316"),
    ("Sunflower", "#eab308"),
    ("Grape", "#a855f7"),
    ("Slate", "#64748b"),
]


def mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor.fromRgbF(a.redF() * (1 - t) + b.redF() * t,
                           a.greenF() * (1 - t) + b.greenF() * t,
                           a.blueF() * (1 - t) + b.blueF() * t)


def right_to_left(text: str) -> bool:
    """Whether a title reads from the right (its first letter with a direction: Arabic, Hebrew)."""
    import unicodedata
    kind = next((k for k in map(unicodedata.bidirectional, text) if k in ("L", "R", "AL")), "L")
    return kind != "L"


FADE = 18  # (the end of a title too long for its row, fading out over this many points)


def faded_title(text: str, font, color: QColor, width: int, height: int, ratio: float) -> QPixmap:
    """A title too long for its row, as a picture that fades out at its end: no dots, so more of it is there. One
    that reads from the right keeps the dots (cut at the right, it would lose its beginning)."""
    from PyQt6.QtGui import QFontMetrics
    picture = QPixmap(round(width * ratio), round(height * ratio))
    picture.setDevicePixelRatio(ratio)
    picture.fill(Qt.GlobalColor.transparent)
    p = QPainter(picture)
    p.setFont(font)
    p.setPen(color)
    area = QRectF(0, 0, width, height)
    if right_to_left(text):
        text = QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideRight, width)
    p.drawText(area, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextSingleLine), text)
    if not right_to_left(text):
        fade = QLinearGradient(max(width - FADE, 0), 0, width, 0)
        fade.setColorAt(0, QColor(0, 0, 0, 255))
        fade.setColorAt(1, QColor(0, 0, 0, 0))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.fillRect(area, fade)
    p.end()
    return picture


INKS = {QColor(name).rgb() for name in ("#f2f2f4", "#1d1d22", "#ffffff", "#000000")}  # (what words are written in)
_contrast = None  # (a test's own answer, rather than the computer's)


def more_contrast() -> bool:
    """You've asked your computer for more contrast (macOS: Accessibility → Display → Increase Contrast; Windows'
    contrast themes; GNOME's High Contrast)."""
    if _contrast is not None:
        return _contrast
    return QGuiApplication.styleHints().accessibility().contrastPreference() == Qt.ContrastPreference.HighContrast


def ink(c: QColor, alpha: float) -> float:
    """How strongly to write in `c`: faint words nearly as strong as the rest, for who's asked for more contrast. (A
    fill or a line, fainter than any words are, stays as it is: a line's own is line().)"""
    return max(alpha, 0.88) if 0.4 <= alpha < 1 and c.rgb() in INKS and more_contrast() else alpha


def line(alpha: float) -> float:
    """How strong an edge or a line between things is."""
    return max(alpha, 0.38) if more_contrast() else alpha  # (3:1, and under what ink() takes for words)


def rgba(c: QColor, alpha: float | None = None) -> str:
    a = c.alphaF() if alpha is None else ink(c, alpha)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {round(a * 255)})"


def system_is_dark() -> bool:
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


DEFAULT_SPACE_THEME = {"colors": [], "intensity": 0.5, "mode": "auto", "grain": False, "texture": "", "texture_amount": textures.USUAL}


@dataclass(frozen=True)
class Theme:
    accent: QColor
    stops: tuple  # gradient colors, top-left to bottom-right
    text: QColor
    dark: bool
    texture: str = ""  # what's over them (textures.py), and how much
    amount: float = 0.0
    colors: tuple = ()  # the Space's own colors, as they were picked

    @property
    def top(self) -> QColor:
        return self.stops[0]

    @property
    def bottom(self) -> QColor:
        return self.stops[-1]

    @property
    def panel(self) -> QColor:
        # Floating surfaces: command bar, find bar, toasts
        return QColor("#242428") if self.dark else QColor("#ffffff")

    @property
    def menu(self) -> QColor:
        """A menu's: a panel with a little of the Space's color in it."""
        return mix(self.panel, self.accent, 0.10 if self.dark else 0.05)

    @property
    def panel_text(self) -> QColor:
        if more_contrast():
            return QColor("#ffffff") if self.dark else QColor("#000000")
        return QColor("#f2f2f4") if self.dark else QColor("#1d1d22")

    @property
    def on_accent(self) -> QColor:
        """Text on an accent-colored background: white, unless the accent is too pale for white to read
        (a peach or butter Space), then near-black."""
        return QColor("white") if contrast(QColor("white"), self.accent) >= 2.6 else QColor("#1d1d22")

    @property
    def loading(self) -> str:
        """A loading page's bar, for a stylesheet: the Space's colors, all of them, each kept from being so dark or so
        pale that a thin line of it can't be seen over a page."""
        low, high = (0.52, 0.72) if self.dark else (0.40, 0.58)
        shown = []
        for color in self.colors or (self.accent,):
            hue, saturation, lightness, _ = color.getHslF()
            lightness = min(max(lightness, low), high)
            seen = QColor.fromHslF(max(hue, 0), saturation, lightness)
            while not self.dark and contrast(seen, QColor("white")) < 1.8 and lightness > 0.2:
                lightness -= 0.03  # (yellow: bright at any lightness)
                seen = QColor.fromHslF(max(hue, 0), saturation, lightness)
            shown.append(seen)
        if len(shown) == 1:
            return rgba(shown[0])
        stops = ", ".join(f"stop:{i / (len(shown) - 1):.2f} {rgba(c)}" for i, c in enumerate(shown))
        return f"qlineargradient(x1:0, y1:0, x2:1, y2:0, {stops})"

    @property
    def accent_text(self) -> QColor:
        """The accent as text on a panel: a pale Space color (peach on white) is deepened, and a deep
        one lightened on dark, until it reads (4.5:1, as for body text)."""
        color = QColor(self.accent)
        for _ in range(16):
            if contrast(color, self.panel) >= 4.5:
                break
            color = color.lighter(112) if self.dark else color.darker(112)
        # (a black Space, lightened, stays black: lighter() scales a value of 0 by any amount to 0. Mixed toward
        # white (or black) instead, a little at a time, till it reads)
        toward = QColor("white") if self.dark else QColor("black")
        step = 0.0
        while contrast(color, self.panel) < 4.5 and step < 1:
            step = min(1.0, step + 0.1)
            color = mix(QColor(self.accent), toward, step)
        return color

    def gradient(self, width: float, height: float, offset_x: float = 0, offset_y: float = 0) -> QLinearGradient:
        # The window background (a diagonal gradient), in a child widget's coordinates
        g = QLinearGradient(-offset_x, -offset_y, width * 0.6 - offset_x, height - offset_y)
        for i, color in enumerate(self.stops):
            g.setColorAt(i / max(len(self.stops) - 1, 1), color)
        return g

    def paint(self, p, target, width: float, height: float, offset_x: float = 0, offset_y: float = 0):
        """That gradient, painted into `target` (a rect, or a path) without the lines between its shades: see
        _smooth_gradient."""
        ratio = p.device().devicePixelRatioF()
        image = _smooth_gradient(self, max(1, round(width * ratio)), max(1, round(height * ratio)), ratio)
        if isinstance(target, QPainterPath):
            brush = QBrush(image)
            brush.setTransform(QTransform().translate(-offset_x, -offset_y).scale(1 / ratio, 1 / ratio))
            p.fillPath(target, brush)
            return
        target = QRectF(target)
        p.drawImage(target, image, QRectF((target.x() + offset_x) * ratio, (target.y() + offset_y) * ratio,
                                          target.width() * ratio, target.height() * ratio))


def make_theme(color: str, dark: bool | None = None, colors=None, intensity=0.5, mode="auto",
               texture="", amount=0.0) -> Theme:
    """Arc-style Space theme: 1-3 colors, how strongly they tint the window, and light/dark."""
    how_much = amount
    if dark is None:
        dark = system_is_dark() if mode == "auto" else mode == "dark"
    colors = [QColor(c) for c in (colors or [color])]
    if dark:
        amount = 0.95 - 0.5 * intensity  # how much of the near-black base shows through
        bases = (QColor("#151517"), QColor("#0d0d0f"))
    else:
        amount = 0.9 - 0.65 * intensity  # how much white shows through
        bases = (QColor("#ffffff"), QColor("#ffffff"))
    def stops_for(amount):
        if len(colors) == 1:
            # One color: a gentle two-tone of it, lighter at the top
            lift = 0.12
            return (mix(colors[0], bases[0], min(amount + lift, 1)), mix(colors[0], bases[1], max(amount - lift, 0)))
        return tuple(mix(c, bases[0], amount) for c in colors)
    text = QColor("#f2f2f4") if dark else QColor("#1d1d22")
    enough = 4.5
    if more_contrast():
        text, enough = QColor("#ffffff") if dark else QColor("#000000"), 7
        texture = ""  # (nothing behind the words)
    if texture:
        enough += 1.5 * how_much  # (it's a little harder to read over)
    stops = stops_for(amount)
    # Readable, whatever the color: a black or navy Space in light mode (or a white or butter one in dark), at full
    # intensity, put the sidebar's text on its own color (1:1). The base shows through a little more till it reads
    while min(contrast(text, s) for s in stops) < enough and amount < 1:
        amount = min(1.0, amount + 0.05)
        stops = stops_for(amount)
    return Theme(colors[0], stops, text, dark, texture, how_much if texture else 0.0, tuple(colors))


def theme_for_space(space) -> Theme:
    t = {**DEFAULT_SPACE_THEME, **space.theme}
    texture, amount = textures.of(t)
    strong = t["intensity"] if isinstance(t["intensity"], (int, float)) and 0 <= t["intensity"] <= 1 else DEFAULT_SPACE_THEME["intensity"]
    return make_theme(space.color, colors=t["colors"] or [space.color], intensity=strong,
                      mode=t["mode"], texture=texture, amount=amount)


_dither = None
_smooth = OrderedDict()  # (stops, width, height): its picture, the last used at the end
SMOOTH_BYTES = 48 * 1024 * 1024  # kept at once (two at least: a fade goes from one to another)


def _dither_tile() -> QImage:
    """Random amounts under one of the screen's steps, in each color."""
    global _dither
    if _dither is None:
        size, rng = 128, random.Random(11)
        _dither = QImage(size, size, QImage.Format.Format_RGBA64)
        for y in range(size):
            for x in range(size):
                _dither.setPixelColor(x, y, QColor.fromRgba64(*(rng.randrange(258) for _ in range(3)), 65535))
    return _dither


def _smooth_gradient(theme, width: int, height: int, ratio=1.0) -> QImage:
    """The gradient at this size (in the screen's own pixels), without bands. A dark one goes through a dozen shades
    across a whole window, and where one ends and the next begins showed as diagonal lines. Worked out finer than the
    screen's steps, with noise smaller than a step added before it's rounded to them, one shade melts into the next.
    (A few ms for a big window, then kept.)"""
    key = (tuple(c.rgba() for c in theme.stops), width, height, theme.texture, theme.amount, theme.dark, ratio)
    image = _smooth.get(key)
    if image is not None:
        _smooth.move_to_end(key)
        return image
    fine = QImage(width, height, QImage.Format.Format_RGBX64)
    p = QPainter(fine)
    p.fillRect(fine.rect(), theme.gradient(width, height))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    p.fillRect(fine.rect(), QBrush(_dither_tile()))
    p.end()
    image = _smooth[key] = fine.convertToFormat(QImage.Format.Format_RGB32)
    if theme.texture:
        textures.lay(image, theme.texture, theme.amount, ratio, theme.dark)
    while len(_smooth) > 2 and sum(i.sizeInBytes() for i in _smooth.values()) > SMOOTH_BYTES:
        _smooth.popitem(last=False)
    return image


class PlainMenu(QMenu):
    """A popup menu that shows "&" as itself: titles and site names often have one ("Ads & Trackers",
    "Q&A"), and Qt would otherwise eat it as a keyboard-accelerator marker."""

    @staticmethod
    def _plain(args):
        return [a.replace("&", "&&") if isinstance(a, str) else a for a in args]

    def addAction(self, *args, **kwargs):
        return super().addAction(*self._plain(args), **kwargs)

    def addMenu(self, *args, **kwargs):
        if any(isinstance(a, QMenu) for a in args):
            return super().addMenu(*args, **kwargs)
        # (one like this: in a plain one, what's inside still lost its "&")
        *icon, title = args
        menu = PlainMenu(self)
        menu.setTitle(title)
        if icon:
            menu.setIcon(*icon)
        super().addMenu(menu)
        return menu

    def addSection(self, *args, **kwargs):
        return super().addSection(*self._plain(args), **kwargs)

    def setTitle(self, title):
        super().setTitle(title.replace("&", "&&"))


class DropdownLists(QObject):
    """Every dropdown in the app (installed on the QApplication): its list styled like the menus. Qt draws a
    dropdown's list as macOS's own (over the box, narrower, square), whatever the stylesheet says, unless the box
    has a styled item delegate; and the list's window needs to see through for its rounded corners. Both have
    to happen before the list is first shown, which Polish is. (The ring round what Tab reached is told of it from here
    too: a second watcher of every event would cost as much again.)"""

    def __init__(self, parent=None):
        super().__init__(parent)
        from .focus_ring import FocusRing
        self.ring = FocusRing(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Polish and isinstance(obj, QComboBox) and not obj.property("dropdown"):
            obj.setProperty("dropdown", True)
            obj.setItemDelegate(QStyledItemDelegate(obj))
            container = obj.view().window()  # (made now, not shown yet)
            container.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
            container.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            container.setProperty("dropdown_of", obj)
            container.installEventFilter(self)
        elif event.type() == QEvent.Type.Show and isinstance(box := obj.property("dropdown_of"), QComboBox):
            self.place(box, obj)
        elif event.type() == QEvent.Type.FocusIn:
            self.ring.focused(obj, event.reason())
        return False

    @staticmethod
    def place(box, container):
        """Just under the box and as wide as it (macOS puts it over the box, narrower), or above it if there's
        no room below."""
        gap = 4
        below = box.mapToGlobal(box.rect().bottomLeft()) + QPoint(0, gap + 1)
        width = max(box.width(), container.sizeHint().width() if box.width() < 80 else 0)
        height = container.height()
        screen = box.screen().availableGeometry()
        if below.y() + height > screen.bottom():
            below.setY(box.mapToGlobal(box.rect().topLeft()).y() - gap - height)
        container.setGeometry(below.x(), max(screen.top(), below.y()), width, height)


def control_color(theme) -> QColor:
    """A main button's fill: the Space's color, or the system blue where that's too pale to look like one."""
    return theme.accent if theme.accent.hsvSaturationF() > 0.25 else QColor("#0a84ff")


def on_control(theme) -> QColor:
    return theme.on_accent if control_color(theme) == theme.accent else QColor("white")


class ThemedBackground(QWidget):
    """The window's root widget: paints the Space gradient (and its texture) behind everything."""

    def __init__(self, browser):
        super().__init__()
        self.browser = browser

    def paintEvent(self, event):
        theme = self.browser.theme
        p = QPainter(self)
        linux_frame.clip(p, self)
        theme.paint(p, self.rect(), self.width(), self.height())
        if self.window() is self.browser and (top_bar := self.browser.feature("top_bar")) is not None:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            top_bar.paint_panel(p, theme)  # (the page's part of the top bar)
        if self.window() is self.browser and (out := getattr(self.browser, "floating_sidebar", None)) is not None:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            out.paint_behind_bar(p)  # (the hidden sidebar's card, out over the page)
        linux_frame.outline(p, self)


class FittedLabel(QLabel):
    """A wrapped note that's as tall as its text at the width it's given. In a form layout a plain
    word-wrapped QLabel is sized as if it were narrow, leaving a gap of empty lines under it."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setWordWrap(True)

    def sizeHint(self):
        hint = super().sizeHint()
        return QSize(hint.width(), self.heightForWidth(self.width())) if self.width() > 50 else hint

    def minimumSizeHint(self):
        return self.sizeHint()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.updateGeometry()  # (the height that fits changes with the width)


TIP_WIDE = 72  # (letters in a tooltip's line)


def plain_tip(text: str, tip=True) -> str:
    """Text from a page (a title, a site's name) for a tooltip or a message box, shown as it is. Qt takes
    anything that starts like HTML as HTML, so "<b>accounts.google.com</b><!--" would draw a fake site name and
    hide the rest; escaped and wrapped like this, it's only ever text."""
    if not tip:
        return '<p style="white-space:pre-wrap">' + html.escape(str(text)) + "</p>"
    # (broken into lines here: left to Qt, a tooltip this short was made narrow and tall)
    lines = [part for line_ in str(text).split("\n") for part in textwrap.wrap(line_, TIP_WIDE, replace_whitespace=False) or [""]]
    return '<p style="white-space:pre">' + html.escape("\n".join(lines)) + "</p>"


def set_plain_tip(widget, text: str):
    """plain_tip() as `widget`'s tooltip. A screen reader's given the words alone: with no description of its own, it
    was read the tooltip as it's written, "<p style=…" and all."""
    widget.setToolTip(plain_tip(text))
    widget.setAccessibleDescription(str(text))


def quiet_scrollbars(area):
    """Hide a scroll area's scrollbars until you scroll it (or point at them), then hide them again a
    moment later."""
    for bar in (area.verticalScrollBar(), area.horizontalScrollBar()):
        _quiet(bar)
    return area


def _quiet(bar, scrolled_by=()):
    """`bar` hides until it's scrolled (or by any of the bars in `scrolled_by`) or pointed at."""
    bar.setProperty("quiet", True)
    # Styled again now: it was styled when it was made, before it was quiet, and Qt doesn't look
    # again by itself, so the bar (and macOS's track behind it) would always show
    bar.style().unpolish(bar)
    bar.style().polish(bar)
    timer = QTimer(bar, singleShot=True, interval=900)

    # (an overlay bar lies over rows' close buttons: it only takes the mouse while it's showing)
    overlay = bar.objectName() == "OverlayScrollBar"
    if overlay:
        bar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def show(_value=None, b=bar, t=timer):
        if overlay:
            b.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        if b.property("active") is not True:
            b.setProperty("active", True)
            b.style().unpolish(b)
            b.style().polish(b)
        if not b.underMouse():  # (the pointer's on it: it stays until it leaves)
            t.start()

    def hide(b=bar):
        if overlay:
            b.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        b.setProperty("active", False)
        b.style().unpolish(b)
        b.style().polish(b)
    # Only when it's you scrolling (wheel, trackpad, dragging, keys): not when the content changes
    # under it, or the sidebar would flash a scrollbar every time it's rebuilt
    for source in (bar, *scrolled_by):
        source.actionTriggered.connect(show)
    timer.timeout.connect(hide)
    bar.installEventFilter(_PointedAt(bar, show, timer))


MENU_SLOP = 8  # points the pointer drifts during the click that opened a menu, and it's still just a click
MENU_HOLD_S = 0.5  # and as long as the click lasts, however far: let go after, having moved, picks an item


class _HeldOpen(QObject):
    """A menu opened as a button went down (a page's right-click menu: on a Mac it opens then): letting go of that
    button, the click done, picks nothing and leaves it open, as macOS's own menus do. A click drifts a point or two
    as it goes: Qt took the item drifted onto (the first: the menu opens with its corner under the pointer) for the
    one picked, ran it and closed. Held down and moved onto an item, letting go still picks it."""

    def __init__(self, menu):
        super().__init__(menu)
        self.start, self.opened, self.moved, self.armed = QCursor.pos(), time.monotonic(), 0, True
        menu.installEventFilter(self)

    def eventFilter(self, obj, event):
        if not self.armed:
            return False
        if event.type() == QEvent.Type.MouseMove:
            self.moved = max(self.moved, (event.globalPosition().toPoint() - self.start).manhattanLength())
        elif event.type() == QEvent.Type.MouseButtonRelease:
            self.armed = False
            return time.monotonic() - self.opened < MENU_HOLD_S or self.moved <= MENU_SLOP  # (the click's own)
        return False


def held_open(menu: QMenu) -> QMenu:
    """`menu`, kept open when the click that opened it lets go where it went down (_HeldOpen)."""
    _HeldOpen(menu)
    return menu


class _Overlay(QObject):
    """Keeps an overlay scrollbar along its scroll area's right edge, there only when there's scrolling."""

    def __init__(self, area, bar):
        super().__init__(area)
        self.area, self.bar = area, bar
        area.installEventFilter(self)

    def place(self):
        inner = self.area.verticalScrollBar()
        self.bar.setVisible(inner.maximum() > 0)
        self.bar.setGeometry(self.area.width() - 10, 0, 10, self.area.height())
        self.bar.raise_()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.place()
        return False


def overlay_scrollbar(area):
    """A quiet vertical scrollbar that floats over the content, as macOS's do, rather than taking a strip
    of its width (which made rows end short of everything above them, and change width when the list
    started to scroll)."""
    from PyQt6.QtWidgets import QScrollBar
    inner = area.verticalScrollBar()  # (still keeps the range and position: just never shown)
    area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    bar = QScrollBar(Qt.Orientation.Vertical, area)
    bar.setObjectName("OverlayScrollBar")
    overlay = _Overlay(area, bar)

    def ranged(low, high):
        bar.setRange(low, high)
        bar.setPageStep(inner.pageStep())
        bar.setSingleStep(inner.singleStep())
        overlay.place()
    inner.rangeChanged.connect(ranged)
    inner.valueChanged.connect(lambda v: bar.value() != v and bar.setValue(v))
    bar.valueChanged.connect(lambda v: inner.value() != v and inner.setValue(v))
    ranged(inner.minimum(), inner.maximum())
    bar.setValue(inner.value())
    _quiet(bar, scrolled_by=(inner,))
    _quiet(area.horizontalScrollBar())
    area.overlay_scrollbar = bar
    return area


class _PointedAt(QObject):
    """A quiet scrollbar shows while the pointer's on it, and hides a moment after it leaves."""

    def __init__(self, bar, show, timer):
        super().__init__(bar)
        self.show, self.timer = show, timer

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Enter:
            self.show()
            self.timer.stop()  # (stays while you're on it)
        elif event.type() == QEvent.Type.Leave:
            self.timer.start()
        return False


_legible: dict = {}
LEGIBLE_KEPT = 1000  # (icons made legible, remembered: more, and they start again)


# Code and passwords: a Mac's Menlo, Windows' Consolas, or another monospaced font. Qt has no generic "monospace" (a
# family it doesn't have is quietly swapped for the proportional default), so the families are named
MONO_CSS = 'Menlo, Consolas, "Cascadia Mono", "DejaVu Sans Mono"'


def mono_font(size: int | None = None) -> QFont:
    font = QFont()
    font.setFamilies(["Menlo", "Consolas", "Cascadia Mono"])
    font.setStyleHint(QFont.StyleHint.Monospace)  # (none of them: the system's own monospaced font)
    if size:
        font.setPointSize(size)
    return font


def legible(icon: QIcon, theme: "Theme") -> QIcon:
    """A site icon that shows up against this theme. Some sites serve an all-white icon in dark mode
    (GitHub, Notion…) that vanishes on a light sidebar, or an all-black one that vanishes on a dark
    one: those get a small contrasting tile behind them."""
    if icon is None or icon.isNull():
        return icon
    key = (icon.cacheKey(), theme.dark)
    if key in _legible:
        return _legible[key]
    if len(_legible) > LEGIBLE_KEPT:
        _legible.clear()  # (an icon that changes all day, an inbox's count, kept every version for good)
    image = icon.pixmap(32, 32).toImage().convertToFormat(QImage.Format.Format_ARGB32)
    total = weight = color = 0.0
    for y in range(0, image.height(), 2):
        for x in range(0, image.width(), 2):
            c = image.pixelColor(x, y)
            if c.alpha() > 40:
                a = c.alphaF()
                total += a * (0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF())
                color += a * (max(c.redF(), c.greenF(), c.blueF()) - min(c.redF(), c.greenF(), c.blueF()))
                weight += a
    result = icon
    if weight > 4:
        lum, gray = total / weight, color / weight < 0.15
        # (a colorful icon, YouTube's red say, shows up on either; a gray one only if it's light or dark
        # enough: GitHub's #24292e octocat is nearly lost on a dark sidebar)
        if gray and ((not theme.dark and lum > 0.82) or (theme.dark and lum < 0.25)):
            size = 64
            out = QPixmap(size, size)
            out.fill(Qt.GlobalColor.transparent)
            p = QPainter(out)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#2c2c31") if not theme.dark else QColor("#e9e9ec"))
            p.drawRoundedRect(0, 0, size, size, 14, 14)
            inner = icon.pixmap(44, 44)
            p.drawPixmap((size - 44) // 2, (size - 44) // 2, 44, 44, inner)
            p.end()
            result = QIcon(out)
    _legible[key] = result
    return result


def contrast(a: QColor, b: QColor) -> float:
    """WCAG contrast ratio between two colors: 1 (the same) to 21 (black on white)."""
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _luminance(color: QColor) -> float:
    """WCAG relative luminance: 0 for black, 1 for white."""
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(color.red()) + 0.7152 * channel(color.green()) + 0.0722 * channel(color.blue())


_SECOND_LEVEL = {"co", "com", "org", "net", "ac", "gov", "edu", "ne", "or"}  # (bbc.co.uk, abc.net.au…)


def site_letter(text: str) -> str:
    """The letter for a site: its name's, not a subdomain's (en.wikipedia.org is W, mail.google.com G)."""
    labels = text.strip().lower().split(".")
    if len(labels) >= 2 and " " not in text and not text.replace(".", "").isdigit():
        name = labels[-3] if len(labels) >= 3 and labels[-2] in _SECOND_LEVEL and len(labels[-1]) == 2 else labels[-2]
        text = name or text
    return (text[:1] or "?").upper()


def letter_icon(text: str, color: QColor, size: int = 32) -> QIcon:
    # Fallback favicon: the first letter of the site on a rounded square
    return _letter_icon(site_letter(text), QColor(color).rgba(), size)


@lru_cache(maxsize=512)
def _letter_icon(letter: str, rgba: int, size: int) -> QIcon:
    color = QColor.fromRgba(rgba)
    for _ in range(12):  # a pale Space color (peach, mint…) would leave the white letter unreadable:
        if _luminance(color) <= 0.32:  # deepen it, same hue, until white stands out (about 3:1)
            break
        color = color.darker(112)
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.28, size * 0.28)
    font = QFont()
    font.setBold(True)
    font.setPixelSize(int(size * 0.56))
    p.setFont(font)
    p.setPen(QColor("white"))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, letter)
    p.end()
    return QIcon(pm)


@lru_cache(maxsize=256)
def dot_icon(color: str, size: int = 14) -> QIcon:
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(1, 1, size - 2, size - 2))
    p.end()
    return QIcon(pm)


def switch_images(accent: QColor, dark: bool) -> tuple[str, str]:
    """macOS-style switch pictures (off, on) for every checkbox, written once per color into the temp
    folder with @2x copies for Retina. Paths use forward slashes, as stylesheets want."""
    import tempfile
    from pathlib import Path
    folder = Path(tempfile.gettempdir()) / "eclipse-ui"
    folder.mkdir(exist_ok=True)
    names = []
    for on in (False, True):
        name = f"switch-{'on' if on else 'off'}-{accent.name()[1:]}-{'d' if dark else 'l'}"
        for scale, suffix in ((1, ""), (2, "@2x")):
            path = folder / f"{name}{suffix}.png"
            if not path.exists():
                w, h = 30 * scale, 18 * scale
                image = QImage(w, h, QImage.Format.Format_ARGB32)
                image.fill(Qt.GlobalColor.transparent)
                p = QPainter(image)
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setPen(Qt.PenStyle.NoPen)
                track = QColor(accent) if on else (QColor(255, 255, 255, 46) if dark else QColor(0, 0, 0, 38))
                p.setBrush(track)
                p.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
                knob = h - 4 * scale
                x = w - knob - 2 * scale if on else 2 * scale
                p.setBrush(QColor(0, 0, 0, 40))
                p.drawEllipse(QRectF(x, 2.5 * scale, knob, knob))  # a hint of shadow under the knob
                p.setBrush(QColor("white"))
                p.drawEllipse(QRectF(x, 2 * scale, knob, knob))
                p.end()
                image.save(str(path))
        names.append((folder / f"{name}.png").as_posix())
    return names[0], names[1]


def _ui_image(name: str, w: int, h: int, draw) -> str:
    """A small picture for the stylesheet, written once into the temp folder (with an @2x copy):
    draw(painter, scale) paints it."""
    import tempfile
    from pathlib import Path
    folder = Path(tempfile.gettempdir()) / "eclipse-ui"
    folder.mkdir(exist_ok=True)
    for scale, suffix in ((1, ""), (2, "@2x")):
        path = folder / f"{name}{suffix}.png"
        if not path.exists():
            image = QImage(w * scale, h * scale, QImage.Format.Format_ARGB32)
            image.fill(Qt.GlobalColor.transparent)
            p = QPainter(image)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            draw(p, scale)
            p.end()
            image.save(str(path))
    return (folder / f"{name}.png").as_posix()


def chevron_image(color: QColor, up=False) -> str:
    """A combo box's ▾, as macOS draws it: a thin chevron. `up`: ▴, for a number's box."""
    def draw(p, scale):
        from PyQt6.QtGui import QPen
        p.setPen(QPen(color, 1.5 * scale, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        ends, tip = (5.5, 2) if up else (2, 5.5)
        p.drawPolyline([QPointF(1.5 * scale, ends * scale), QPointF(5 * scale, tip * scale), QPointF(8.5 * scale, ends * scale)])
    return _ui_image(f"chevron-{'up-' if up else ''}v1-{color.name(QColor.NameFormat.HexArgb)[1:]}", 10, 7, draw)


def knob_image() -> str:
    """A slider's knob: white, with a soft edge drawn in one piece (a 1px border showed seams), dark
    enough to see on a light Space's white."""
    def draw(p, scale):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 52))
        p.drawEllipse(QRectF(0.5 * scale, 1 * scale, 17 * scale, 17 * scale))
        p.setBrush(QColor(0, 0, 0, 120))
        p.drawEllipse(QRectF(0.5 * scale, 0.5 * scale, 17 * scale, 17 * scale))
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(1 * scale, 1 * scale, 16 * scale, 16 * scale))
    return _ui_image("slider-knob-v4", 18, 19, draw)  # (a new name when the drawing changes: they're cached)


def hover_color(t: Theme) -> QColor:
    """The sidebar's hover highlight (rows and buttons paint it themselves, so it can fade): a lift of
    white with a hint of the Space's own color in it, so it reads as part of the Space, not a gray film."""
    color = mix(QColor("white"), t.accent, 0.28 if t.dark else 0.14)
    color.setAlphaF(0.12 if t.dark else 0.5)
    return color


def opaque(color) -> QColor:
    solid = QColor(color)
    solid.setAlpha(255)
    return solid


def stylesheet(t: Theme) -> str:
    # A gray Space would make "on" look like "off": those switches (and sliders) use the system blue
    control = control_color(t)
    switch_off, switch_on = switch_images(control, t.dark)
    on_control_ = on_control(t)
    text = rgba(t.text)
    dim = rgba(t.text, 0.55)
    faint = rgba(t.text, 0.10)
    # (the one you're on has an edge too, for who's asked for more contrast: only a shade lighter, it's hard to tell)
    chosen = f"border: 1.5px solid {rgba(t.text, 0.7)};" if more_contrast() else ""
    white = QColor("white")
    hover = rgba(hover_color(t))
    selected = rgba(white, 0.14) if t.dark else rgba(white, 0.82)
    tile = rgba(white, 0.05) if t.dark else rgba(white, 0.28)
    content_bg = "#1b1b1e" if t.dark else "#ffffff"
    panel = rgba(t.panel)
    panel_text = rgba(t.panel_text)
    panel_dim = rgba(t.panel_text, 0.5)
    panel_line = rgba(t.panel_text, line(0.10))
    menu_edge = rgba(t.panel_text, line(0.22)) if sys.platform == "linux" else panel_line  # (no shadow around it there)
    # Everything that floats over a page (the command bar, find, toasts, previews, questions) is made of the same
    # thing: a breath of the Space's color at the top, and an edge that leans toward it
    floating = (f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                f"stop:0 {rgba(mix(t.panel, t.accent, 0.10 if t.dark else 0.06))}, stop:1 {panel}); "
                f"border: 1px solid {rgba(mix(t.panel_text, t.accent, 0.5), line(0.20))};")
    return f"""
    QCheckBox {{ spacing: 8px; }}
    /* (the system's own mark of the keyboard's place, a patch behind the words: focus_ring.py draws a ring instead) */
    QPushButton, QToolButton, QCheckBox, QComboBox, QSlider {{ outline: 0; }}
    QCheckBox::indicator {{ width: 30px; height: 18px; image: url({switch_off}); }}
    QCheckBox::indicator:checked {{ image: url({switch_on}); }}
    QSlider::groove:horizontal {{ height: 4px; background: {rgba(t.panel_text, 0.15)}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {rgba(control)}; border-radius: 2px; }}
    QSlider::handle:horizontal {{
        width: 18px; height: 19px; margin: -7px 0 -8px 0; background: transparent; border: none;
        image: url({knob_image()});
    }}
    #Sidebar QLabel {{ color: {text}; background: transparent; }}
    #Sidebar QLabel[dim="true"] {{ color: {dim}; font-size: 11px; }}
    #Sidebar QScrollArea, #SidebarScrollBody {{ background: transparent; border: none; }}
    /* Scrollbars that stay out of sight until you scroll or point at them, like macOS's own */
    QScrollBar[quiet="true"]:vertical {{ width: 8px; background: transparent; margin: 2px 1px; }}
    QScrollBar[quiet="true"]:horizontal {{ height: 8px; background: transparent; margin: 1px 2px; }}
    QScrollBar[quiet="true"]::handle {{ background: transparent; border-radius: 3px; min-height: 28px; min-width: 28px; }}
    /* ("active" while you scroll or point at it: Qt's :hover matched macOS's bars all the time) */
    QScrollBar[quiet="true"][active="true"]::handle {{ background: {rgba(t.text, 0.22)}; }}
    *[panel="true"] QScrollBar[quiet="true"][active="true"]::handle {{ background: {rgba(t.panel_text, 0.22)}; }}
    QScrollBar[quiet="true"]::add-line, QScrollBar[quiet="true"]::sub-line,
    QScrollBar[quiet="true"]::add-page, QScrollBar[quiet="true"]::sub-page {{
        width: 0; height: 0; background: none;
    }}

    QToolButton#IconButton {{ background: transparent; border: none; border-radius: 6px; padding: 3px; }}
    QToolButton#IconButton:pressed {{ background: {faint}; }}
    QToolButton#IconButton:disabled {{ background: transparent; }}

    QPushButton#UrlPill {{
        background: {tile}; color: {text}; border: none; border-radius: 10px;
        padding: 8px 10px; text-align: left; font-size: 13px; font-weight: 500;
    }}
    QPushButton#UrlPill[plain="true"] {{ background: transparent; }}
    QPushButton#UrlPill:hover, QPushButton#UrlPill[plain="true"]:hover {{ background: {hover}; }}

    QFrame#TabRow {{ background: transparent; border-radius: 9px; }}
    QFrame#TabRow[selected="true"] {{ background: {selected}; {chosen} }}
    /* Arc's sidebar is SF Pro Medium, not the Regular weight Qt starts with */
    QFrame#TabRow QLabel {{ font-size: 13px; font-weight: 500; }}
    QFrame#TabRow QLabel[unloaded="true"] {{ color: {rgba(t.text, 0.72)}; }}
    QFrame#TabRow QLabel[fresh="true"] {{ font-weight: 700; }}

    QToolButton#JumpPill {{
        background: {rgba(t.text, 0.10) if t.dark else rgba(white, 0.85)};
        border: 1px solid {rgba(t.text, line(0.14))}; border-radius: 13px; padding: 0;
    }}
    QToolButton#JumpPill:hover {{ background: {rgba(t.text, 0.16) if t.dark else rgba(white, 1.0)}; }}

    QToolButton#FavoriteTile {{ background: {tile}; border: none; border-radius: 14px; }}
    /* (the one you're on: lit, and ringed in its site's own color, drawn by the tile: see FavoriteTile) */
    QToolButton#FavoriteTile[selected="true"] {{ background: {selected}; }}

    QToolButton#SpaceDot {{
        background: transparent; border: none; border-radius: 6px; padding: 3px; font-size: 14px;
    }}
    QToolButton#SpaceDot:hover {{ background: {hover}; }}
    QToolButton#SpaceDot[selected="true"] {{ background: {selected}; {chosen} }}
    QToolButton#SpaceDot[drop="true"] {{ background: {selected}; border: 1.5px solid {rgba(t.accent_text)}; }}

    QToolButton#IconChoice {{
        background: transparent; border: 2px solid transparent; border-radius: 14px; padding: 2px;
    }}
    QToolButton#IconChoice:hover {{ background: {hover}; }}
    QToolButton#IconChoice:checked {{ border-color: {rgba(t.accent)}; }}

    QFrame#DropLine {{ background: {text}; border-radius: 1px; }}
    QFrame#DropBox {{ background: transparent; border: 2px solid {text}; border-radius: 9px; }}
    QFrame#Divider {{ background: {rgba(t.text, line(0.10))}; }}
    QPushButton#ClearButton {{
        background: transparent; border: none; color: {dim}; font-size: 11px;
        padding: 2px 6px; border-radius: 5px;
    }}
    QPushButton#ClearButton:hover {{ background: {hover}; color: {text}; }}
    QPushButton#SpaceTitle {{
        background: transparent; border: none; border-radius: 7px; color: {text};
        font-size: 13px; font-weight: 600; padding: 4px 8px 4px 10px; text-align: left;
    }}
    QPushButton#SpaceTitle:hover {{ background: {hover}; }}
    QLabel#ProfileBadge {{
        background: {faint}; color: {dim}; border-radius: 6px; padding: 1px 7px; font-size: 11px; font-weight: 600;
    }}

    QSplitter::handle {{ background: transparent; }}
    QSplitter::handle:hover, QSplitter::handle:pressed {{
        background: {faint}; border-radius: 3px; margin: 12px 2px;
    }}
    /* (the sidebar's edge is wider: a slim bar down the middle of it) */
    QSplitter#SidebarSplitter::handle:hover, QSplitter#SidebarSplitter::handle:pressed {{ margin: 12px 4px; }}
    #ContentFrame {{ background: {content_bg}; border-radius: 10px; }}
    /* Nothing open: no page, just the Space's colors (like Arc), a shade off so the sidebar stands apart */
    #ContentFrame[blank="true"] {{ background: {"rgba(0, 0, 0, 0.18)" if t.dark else "rgba(255, 255, 255, 0.42)"}; }}
    QLabel#PanelEmptyTitle {{ color: {panel_text}; font-size: 15px; font-weight: 600; }}
    #ProgressBar {{ background: {t.loading}; border-radius: 1px; }}
    #ProgressShimmer {{ background: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 0, stop: 0 rgba(255, 255, 255, 0),
                        stop: 0.5 rgba(255, 255, 255, 0.85), stop: 1 rgba(255, 255, 255, 0)); }}

    #LinkLabel, #Toast {{
        {floating} color: {panel_text};
        border-radius: 9px; padding: 4px 10px; font-size: 12px;
    }}
    #Toast {{ padding: 0; border-radius: 14px; }}
    QLabel#Toast {{ padding: 8px 14px; }}  /* (a small window's: just its words) */
    #ToastText {{ color: {panel_text}; font-size: 13px; background: transparent; border: none; padding: 1px 0; }}
    QPushButton#ToastAction {{
        background: {rgba(t.accent, 0.18)}; color: {panel_text}; border: none; border-radius: 8px;
        padding: 3px 10px; font-size: 12px; font-weight: 600;
    }}
    QPushButton#ToastAction:hover {{ background: {rgba(t.accent, 0.32)}; }}
    /* (in a light Space a white toast vanished against a white page: there it's a dark heads-up instead) */
    {"" if t.dark else """
    #Toast { background: rgba(28, 28, 32, 0.94); color: #f2f2f4; border: 1px solid rgba(255, 255, 255, 0.08); }
    #ToastText { color: #f2f2f4; }
    QPushButton#ToastAction { background: rgba(255, 255, 255, 0.14); color: #f2f2f4; }
    QPushButton#ToastAction:hover { background: rgba(255, 255, 255, 0.24); }
    """}

    #FindBar {{ {floating} border-radius: 14px; }}
    #NotificationBanner {{ {floating} border-radius: 16px; }}
    #BannerTitle {{ color: {panel_text}; font-weight: 600; font-size: 13px; }}
    #BannerBody {{ color: {panel_text}; font-size: 12px; }}
    #BannerSite {{ color: {rgba(t.accent_text)}; font-size: 11px; }}
    QToolButton#BannerClose {{ background: transparent; border: none; padding: 2px; }}
    QLabel#UnreadBadge {{
        background: {rgba(t.accent)}; color: {rgba(t.on_accent)}; border-radius: 8px; padding: 0 5px;
        font-size: 10px; font-weight: 700; min-width: 6px;
    }}
    #PermissionPrompt {{ {floating} border-radius: 16px; }}
    #PermissionPrompt QLabel {{ color: {panel_text}; font-size: 13px; }}
    #PermissionPrompt QLabel#PromptDetail {{ color: {panel_dim}; font-size: 11px; }}
    #PermissionPrompt QLineEdit {{
        background: {rgba(t.panel_text, 0.07)}; color: {panel_text}; border: 1px solid {panel_line}; border-radius: 9px;
        padding: 6px 9px; font-size: 13px; selection-background-color: {rgba(t.accent, 0.45)};
    }}
    #PermissionPrompt QLineEdit:focus {{ border: 1px solid {rgba(t.accent)}; }}
    #PermissionPrompt QPushButton {{
        padding: 5px 12px; border-radius: 9px; border: 1px solid {panel_line}; background: transparent;
        color: {panel_text};
    }}
    #PermissionPrompt QPushButton:hover {{ background: {rgba(t.accent, 0.12)}; }}
    #PermissionPrompt QPushButton#PermissionPick {{
        padding: 6px 10px; border: none; border-radius: 8px; text-align: left; font-weight: 500;
        background: {rgba(t.panel_text, 0.07)};
    }}
    #PermissionPrompt QPushButton#PermissionPick:hover {{ background: {rgba(t.accent, 0.28)}; }}
    #PermissionPrompt QPushButton#PermissionClose {{ padding: 0; border: none; border-radius: 6px; }}
    #PermissionPrompt QPushButton#PermissionMore {{
        padding: 2px 10px; border: none; border-radius: 6px; text-align: left; font-size: 11px; color: {panel_dim};
    }}
    #PermissionPrompt QPushButton#PermissionClose:hover, #PermissionPrompt QPushButton#PermissionMore:hover {{
        background: {rgba(t.panel_text, 0.08)};
    }}
    /* (a pale Space color would look like a disabled button: those get the system blue, as switches do) */
    QPushButton#PermissionAllow {{ background: {rgba(control)}; color: {rgba(on_control_)}; border: none; border-radius: 9px; }}
    QPushButton#PermissionAllow:disabled {{ background: {rgba(control, 0.45)}; }}

    /* Every button answers the pointer: a little brighter, or a soft backdrop behind an icon */
    QPushButton#PermissionAllow:hover:enabled {{ background: {rgba(control, 0.85)}; }}
    QToolButton#CardChoice {{ background: transparent; border: 2px solid transparent; border-radius: 9px; padding: 2px; }}
    QToolButton#CardChoice:hover {{ background: {rgba(t.panel_text, 0.07)}; }}
    QToolButton#CardChoice:checked {{ border: 2px solid {rgba(t.accent_text)}; }}
    QPushButton#PermissionClose:hover, QToolButton#BannerClose:hover {{ background: {rgba(t.panel_text, 0.09)}; border-radius: 6px; }}
    QPushButton#PermissionClose:pressed, QToolButton#BannerClose:pressed {{ background: {rgba(t.panel_text, 0.16)}; border-radius: 6px; }}
    QPushButton#CrashReload:hover {{ background: {rgba(t.accent, 0.85)}; }}
    QToolButton#DevChip:hover {{ background: {rgba(t.accent, 0.34)}; }}
    QToolButton#DevChip[errors="true"]:hover {{ background: rgba(229, 72, 77, 1); }}
    QToolButton#DevChip[compact="true"]:hover {{ background: {rgba(t.accent_text, 1)}; }}
    QToolButton#PrChip:hover {{ background: {rgba(t.accent, 0.28)}; }}
    QToolButton#PrChip[state="pass"]:hover {{ background: rgba(48, 164, 108, 1); }}
    QToolButton#PrChip[state="fail"]:hover {{ background: rgba(229, 72, 77, 1); }}
    QToolButton#PrChip[state="running"]:hover {{ background: rgba(245, 166, 35, 1); }}
    QToolButton#PrChip[state="merged"]:hover {{ background: rgba(130, 80, 223, 1); }}
    QToolButton#PaneClose:hover {{ background: {rgba(t.panel_text, 0.12)}; }}
    QToolButton#EaselSwatch:hover {{ border: 2px solid #d6d3d1; }}
    QToolButton#EaselSwatch:checked:hover {{ border: 2px solid {rgba(t.accent)}; }}
    #SpaceEditor QToolButton#ColorDot:hover {{ border: 2px solid {rgba(t.panel_text, 0.35)}; }}
    #SpaceEditor QToolButton#ColorDot[selected="true"]:hover {{ border: 2px solid {panel_text}; }}
    #SpaceEditor QPushButton#MiniTab:hover {{ background: {rgba(t.panel_text, 0.06)}; color: {panel_text}; }}
    #SpaceEditor QPushButton#LinkButton:hover {{ text-decoration: underline; }}
    *[panel="true"] QPushButton#Link:hover {{ color: {panel_text}; }}
    QPushButton#PermissionClose {{ background: transparent; border: none; padding: 4px; }}
    #FindBar QLineEdit {{
        background: transparent; border: none; color: {panel_text}; font-size: 13px; padding: 4px;
    }}
    #FindBar QLabel {{ color: {panel_dim}; font-size: 12px; }}

    QTextBrowser#Answer {{
        background: transparent; border: none; color: {panel_text}; font-size: 13px;
        selection-background-color: {rgba(t.accent, 0.45)}; selection-color: {panel_text};
    }}
    #CommandPanel QTextBrowser#Answer {{ font-size: 14px; }}

    #PreviewCard {{ {floating} border-radius: 16px; }}
    /* Ask About This Page: a second sidebar on the window's own colors, made like the first */
    #PageChat {{ background: transparent; }}
    #WebPanel {{ background: transparent; }}
    QToolButton#WebPanelSite {{ background: transparent; border: none; border-radius: 6px; padding: 3px; }}
    QToolButton#WebPanelSite:hover {{ background: {hover}; }}
    QToolButton#WebPanelSite[selected="true"] {{ background: {selected}; {chosen} }}  /* (as the Space buttons) */
    #PageChat QLabel#PageChatTitle {{ color: {text}; font-size: 13px; font-weight: 600; }}
    #PageChat QLabel#PageChatSite {{ color: {dim}; font-size: 11px; }}
    #PageChat QTextBrowser#Answer {{
        background: transparent; color: {text}; font-size: 13px; border: none;
        selection-background-color: {rgba(t.accent, 0.45)}; selection-color: {text};
    }}
    QPushButton#PageChatButton {{ background: transparent; border: none; border-radius: 6px; padding: 4px; }}
    QPushButton#PageChatButton:hover {{ background: {hover}; }}
    QPushButton#PageChatStarter {{
        background: {tile}; color: {text}; border: none; border-radius: 10px;
        padding: 8px 10px; font-size: 13px; font-weight: 500; text-align: left;
    }}
    QPushButton#PageChatStarter:hover {{ background: {hover}; }}
    QPushButton#PageChatAdd {{
        background: transparent; color: {dim}; border: 1px solid {rgba(t.text, line(0.14))}; border-radius: 13px;
        padding: 4px 10px; font-size: 12px; font-weight: 500;
    }}
    QPushButton#PageChatAdd:hover {{ background: {hover}; color: {text}; }}
    QPushButton#PageChatAdd:disabled {{ color: {rgba(t.text, 0.3)}; }}
    QPushButton#PageChatChip {{
        background: {tile}; color: {text}; border: none; border-radius: 8px;
        padding: 5px 8px; font-size: 12px; text-align: left;
    }}
    QPushButton#PageChatChip:hover {{ background: {hover}; }}
    QLineEdit#PageChatInput {{
        background: {tile}; color: {text}; border: 1px solid transparent; border-radius: 10px;
        padding: 8px 10px; font-size: 13px; selection-background-color: {rgba(t.accent, 0.45)};
    }}
    QLineEdit#PageChatInput:focus {{ border: 1px solid {rgba(t.accent_text, 0.7)}; }}
    #TabPreview {{ {floating} border-radius: 16px; }}
    #SearchPanel {{ {floating} border-radius: 16px; }}
    #SearchPanelInput {{ background: {rgba(t.panel_text, 0.07)}; border: none; border-radius: 10px; padding: 8px 8px;
                        color: {panel_text}; font-size: 13px; }}
    #SearchPanelList {{ background: transparent; border: none; outline: 0; }}
    #TabPreviewTitle {{ color: {panel_text}; font-size: 13px; font-weight: 600; }}
    #TabPreviewHost {{ color: {rgba(t.panel_text, 0.6)}; font-size: 11px; }}
    QToolButton#TabPreviewPlay {{ background: {rgba(t.panel_text, 0.08)}; border: none; border-radius: 15px; }}
    QToolButton#TabPreviewPlay:hover {{ background: {rgba(t.panel_text, 0.16)}; }}
    QToolButton#TabPreviewAction {{ background: {rgba(t.panel_text, 0.07)}; border: none; border-radius: 8px; }}
    QToolButton#TabPreviewAction:hover {{ background: {rgba(t.panel_text, 0.15)}; }}
    #TabPreviewLive {{ color: {panel_text}; font-size: 12px; background: {rgba(t.panel_text, 0.05)}; border-radius: 7px; }}
    #PreviewHost {{ color: {rgba(t.accent_text)}; font-size: 11px; font-weight: 600; }}
    #PreviewTitle {{ color: {panel_text}; font-size: 14px; font-weight: 600; }}
    #PreviewSummary {{ color: {panel_dim}; font-size: 13px; }}

    #CommandPanel {{ {floating} border-radius: 20px; }}  /* (as command_bar.PANEL_RADIUS) */
    #CommandInput {{
        background: transparent; border: none; color: {panel_text}; font-size: 19px;
        padding: 18px 20px 18px 54px; selection-background-color: {rgba(t.accent, 0.45)}; selection-color: {panel_text};
    }}
    #CommandInput[inplace="true"] {{ font-size: 13px; font-weight: 500; padding: 11px 14px 11px 38px; }}
    QPushButton#CommandAdd, QPushButton#CommandMic {{
        background: transparent; color: {panel_dim}; border: 1px solid {panel_line}; border-radius: 13px;
        padding: 5px 12px; font-size: 12px;
    }}
    QPushButton#CommandMic {{ border: none; padding: 5px 7px; }}
    QPushButton#CommandAdd:hover, QPushButton#CommandMic:hover {{
        background: {rgba(t.panel_text, 0.08)}; color: {panel_text};
    }}
    QPushButton#CommandGo {{
        background: {rgba(control)}; color: {rgba(on_control_)}; border: none; border-radius: 13px;
        padding: 6px 20px; font-size: 12px; font-weight: 600;
    }}
    QPushButton#CommandGo:hover {{ background: {rgba(control, 0.85)}; }}
    #SitePill {{
        background: {rgba(t.accent, 0.9)}; color: {rgba(t.on_accent)}; font-size: 14px; font-weight: 600;
        border-radius: 8px; padding: 3px 9px;
    }}
    #TabHint {{
        background: {rgba(t.panel_text, 0.08)}; color: {rgba(t.panel_text, 0.65)}; font-size: 11px; font-weight: 600;
        border-radius: 8px; padding: 4px 9px;
    }}
    #CommandDivider {{ background: {panel_line}; margin: 0 20px; }}
    #CommandList {{ background: transparent; border: none; outline: 0; padding: 8px; }}

    QToolButton#ShieldButton, QToolButton#ExtButton {{
        background: transparent; border: none; border-radius: 6px; padding: 1px 5px;
        color: {dim}; font-size: 11px;
    }}
    QToolButton#ShieldButton:hover, QToolButton#ExtButton:hover {{ background: {hover}; color: {text}; }}
    QToolButton#DevChip {{
        background: {rgba(t.accent, 0.22)}; color: {text}; border: none; border-radius: 6px;
        padding: 1px 6px; font-size: 10px; font-weight: 700;
    }}
    QToolButton#DevChip[errors="true"] {{ background: rgba(229, 72, 77, 0.85); color: white; }}
    QToolButton#DevChip[open="true"] {{ border: 1px solid {rgba(t.accent, 0.9)}; }}
    QToolButton#DevChip[compact="true"] {{ padding: 0 4px; border-radius: 4px; background: {rgba(t.accent_text, 0.85)}; }}
    QToolButton#DevChip[compact="true"][errors="true"] {{ background: rgba(229, 72, 77, 0.85); border-radius: 6px; }}
    QToolButton#PrChip {{
        background: {rgba(t.accent, 0.16)}; color: {text}; border: none; border-radius: 6px;
        padding: 1px 6px; font-size: 10px; font-weight: 700;
    }}
    QToolButton#PrChip[state="pass"] {{ background: rgba(48, 164, 108, 0.85); color: white; }}
    QToolButton#PrChip[state="fail"] {{ background: rgba(229, 72, 77, 0.85); color: white; }}
    QToolButton#PrChip[state="running"] {{ background: rgba(245, 166, 35, 0.9); color: #1d1d22; }}
    QToolButton#PrChip[state="merged"] {{ background: rgba(130, 80, 223, 0.85); color: white; }}
    #CrashedCard {{ background: {panel}; border: 1px solid {panel_line}; border-radius: 14px; }}
    #CrashedTitle {{ color: {panel_text}; font-size: 15px; font-weight: 600; }}
    #CrashedDetail {{ color: {panel_text}; font-size: 12px; }}
    QPushButton#CrashReload {{
        background: {rgba(t.accent)}; color: {rgba(t.on_accent)}; border: none; border-radius: 8px;
        padding: 6px 22px; font-size: 13px; font-weight: 600; margin-top: 6px;
    }}
    QPushButton#CardChoice {{
        background: transparent; color: {panel_text}; border: 1px solid {panel_line}; border-radius: 8px;
        padding: 5px 16px; font-size: 13px; margin-top: 6px;
    }}
    QPushButton#CardChoice:hover {{ background: {rgba(t.panel_text, 0.08)}; }}
    #CrashedCode {{ color: {panel_dim}; font-size: 11px; }}
    #Reader {{ background: {panel}; }}
    #ReaderBar {{ background: {panel}; border-bottom: 1px solid {panel_line}; }}
    #ReaderLabel {{ color: {panel_text}; font-size: 12px; font-weight: 600; }}
    QToolButton#ReaderTool {{ background: transparent; border: none; border-radius: 6px; padding: 3px 5px; }}
    QToolButton#ReaderTool:hover {{ background: {rgba(t.accent, 0.15)}; }}
    QPushButton#ReaderButton {{
        background: transparent; color: {panel_text}; border: 1px solid {panel_line}; border-radius: 6px;
        padding: 2px 9px; font-size: 11px;
    }}
    QPushButton#ReaderButton:hover {{ background: {rgba(t.accent, 0.15)}; }}
    #NowPlaying {{ background: {hover}; border-radius: 10px; }}
    #NowPlaying:hover {{ background: {rgba(t.accent, 0.22)}; }}
    #NowPlayingTitle {{ color: {text}; font-size: 12px; font-weight: 600; }}
    #NowPlayingSub {{ color: {dim}; font-size: 11px; }}
    QPushButton#UpNextJoin {{
        background: {rgba(t.accent)}; color: {rgba(t.on_accent)}; border: none; border-radius: 7px; padding: 3px 10px;
        font-size: 11px; font-weight: 600;
    }}
    QPushButton#UpNextJoin:hover {{ background: {rgba(t.accent.lighter(115))}; }}
    QToolButton#NowPlayingButton {{ background: transparent; border: none; border-radius: 6px; padding: 3px; }}
    QToolButton#NowPlayingButton:hover {{ background: {hover}; }}
    #DevConsole {{ background: {panel}; border-top: 1px solid {panel_line}; }}
    #DevTitle {{ color: {panel_text}; font-weight: 600; font-size: 12px; }}
    QPushButton#DevButton {{
        background: transparent; color: {panel_text}; border: 1px solid {panel_line}; border-radius: 6px;
        padding: 2px 8px; font-size: 11px;
    }}
    QPushButton#DevButton:hover {{ background: {rgba(t.accent, 0.15)}; }}
    QTextEdit#DevLog {{
        background: transparent; border: none; color: {panel_text};
        font-family: {MONO_CSS}; font-size: 11px;
    }}
    QLineEdit#DevInput {{
        background: {rgba(t.accent, 0.08)}; border: 1px solid {panel_line}; border-radius: 6px; color: {panel_text};
        font-family: {MONO_CSS}; font-size: 11px; padding: 4px 6px;
    }}

    *[panel="true"] {{ background: {panel}; }}
    *[panel="true"] QLabel, *[panel="true"] QCheckBox {{
        color: {panel_text}; font-size: 13px;
    }}
    *[panel="true"] QLabel#PanelTitle {{ font-size: 15px; font-weight: 600; }}
    *[panel="true"] QLabel#InfoTitle {{ font-size: 14px; font-weight: 600; }}
    QLabel#Hint, QLabel#DownloadStatus {{ color: {panel_dim}; font-size: 12px; }}
    QLabel#DownloadStatus[failed="true"] {{ color: {"#ff6961" if t.dark else "#c4302b"}; }}
    QLabel#DownloadTitle {{ font-weight: 500; }}
    *[panel="true"] QLineEdit, *[panel="true"] QComboBox, *[panel="true"] QSpinBox, *[panel="true"] QDoubleSpinBox {{
        background: {rgba(t.panel_text, 0.06)}; color: {panel_text}; border: 1px solid {panel_line};
        border-radius: 7px; padding: 6px 9px; font-size: 13px; selection-background-color: {rgba(t.accent, 0.45)}; selection-color: {panel_text};
    }}
    *[panel="true"] QLineEdit:focus {{ border: 1px solid {rgba(t.accent)}; }}
    /* Typing boxes of more than a line (Send Feedback), like the one-line ones, not the system's black well */
    *[panel="true"] QPlainTextEdit {{
        background: {rgba(t.panel_text, 0.06)}; color: {panel_text}; border: 1px solid {panel_line};
        border-radius: 8px; padding: 6px; font-size: 13px; selection-background-color: {rgba(t.accent, 0.45)}; selection-color: {panel_text};
    }}
    *[panel="true"] QPlainTextEdit:focus {{ border: 1px solid {rgba(t.accent)}; }}
    /* The arrow part, drawn as part of the box (natively it was a lighter square cutting the corners) */
    *[panel="true"] QComboBox, #SpaceEditor QComboBox#SpaceCombo {{ padding-right: 26px; }}
    *[panel="true"] QComboBox::drop-down, #SpaceEditor QComboBox#SpaceCombo::drop-down {{
        subcontrol-origin: padding; subcontrol-position: center right; width: 24px; border: none; background: transparent;
    }}
    *[panel="true"] QComboBox::down-arrow, #SpaceEditor QComboBox#SpaceCombo::down-arrow {{
        image: url({chevron_image(QColor(t.panel_text.red(), t.panel_text.green(), t.panel_text.blue(), 150))});
        width: 10px; height: 7px; margin-right: 8px;
    }}
    /* A time (Space Rules): the same box, and not the system's black one */
    *[panel="true"] QTimeEdit {{
        background: {rgba(t.panel_text, 0.06)}; color: {panel_text}; border: 1px solid {panel_line};
        border-radius: 7px; padding: 6px 2px 6px 9px; font-size: 13px;
        selection-background-color: {rgba(t.accent, 0.45)}; selection-color: {panel_text};
    }}
    *[panel="true"] QTimeEdit:focus {{ border: 1px solid {rgba(t.accent)}; }}
    *[panel="true"] QTimeEdit:disabled {{ color: {panel_dim}; }}
    *[panel="true"] QToolButton#DayButton {{
        background: {rgba(t.panel_text, 0.08)}; color: {panel_text}; border: none; border-radius: 15px;
        font-size: 12px; font-weight: 600;
    }}
    *[panel="true"] QToolButton#DayButton:hover {{ background: {rgba(t.panel_text, 0.15)}; }}
    *[panel="true"] QToolButton#DayButton:checked {{ background: {rgba(t.accent)}; color: {rgba(t.on_accent)}; }}
    *[panel="true"] QToolButton#DayButton:disabled {{ background: {rgba(t.panel_text, 0.05)}; color: {panel_dim}; }}
    *[panel="true"] QToolButton#DayButton:checked:disabled {{ background: {rgba(t.accent, 0.3)}; }}
    /* A number's box: its two arrows, big enough to see and press */
    *[panel="true"] QSpinBox {{ padding-right: 28px; }}  /* (a pH has none) */
    *[panel="true"] QAbstractSpinBox::up-button, *[panel="true"] QAbstractSpinBox::down-button {{
        subcontrol-origin: border; width: 26px; height: 14px; border: none; background: transparent; border-radius: 5px;
    }}
    *[panel="true"] QAbstractSpinBox::up-button {{ subcontrol-position: top right; margin: 1px 1px 0 0; }}
    *[panel="true"] QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; margin: 0 1px 1px 0; }}
    *[panel="true"] QAbstractSpinBox::up-button:hover, *[panel="true"] QAbstractSpinBox::down-button:hover {{ background: {rgba(t.panel_text, 0.12)}; }}
    *[panel="true"] QAbstractSpinBox::up-arrow {{
        image: url({chevron_image(QColor(t.panel_text.red(), t.panel_text.green(), t.panel_text.blue(), 170), up=True)}); width: 10px; height: 7px;
    }}
    *[panel="true"] QAbstractSpinBox::down-arrow {{
        image: url({chevron_image(QColor(t.panel_text.red(), t.panel_text.green(), t.panel_text.blue(), 170))}); width: 10px; height: 7px;
    }}
    *[panel="true"] QPushButton {{
        background: {rgba(t.panel_text, 0.15 if t.dark else 0.08)}; color: {panel_text}; border: none; border-radius: 7px;
        padding: 7px 14px; font-size: 13px;
    }}
    /* (a button with a menu says so with "▾" in its text: Qt's own arrow showed as a stray dot) */
    *[panel="true"] QPushButton::menu-indicator {{ image: none; width: 0; }}
    *[panel="true"] QPushButton:hover {{ background: {rgba(t.panel_text, 0.21 if t.dark else 0.14)}; }}
    *[panel="true"] QPushButton:disabled {{ color: {panel_dim}; }}
    *[panel="true"] QPushButton#Primary {{
        background: {rgba(t.accent)}; color: {rgba(t.on_accent)}; font-weight: 600; padding: 8px 20px;
    }}
    *[panel="true"] QPushButton#Primary:hover {{ background: {rgba(t.accent, 0.85)}; }}
    *[panel="true"] QPushButton#Primary:disabled {{ background: {rgba(t.accent, 0.35)};
        color: {rgba(t.on_accent, 0.6) if t.dark else rgba(t.panel_text, 0.55)}; }}
    *[panel="true"] QPushButton#Segment:checked {{
        background: {rgba(t.accent)}; color: {rgba(t.on_accent)};
    }}
    /* (places to go, one of them lit: not in the accent, which is for what to press next) */
    *[panel="true"] QFrame#Segments {{ background: {rgba(t.panel_text, 0.06)}; border-radius: 9px; }}
    *[panel="true"] QFrame#Segments QPushButton {{ background: transparent; color: {panel_dim}; }}
    *[panel="true"] QFrame#Segments QPushButton:hover {{ color: {panel_text}; }}
    *[panel="true"] QFrame#Segments QPushButton:checked {{ background: {rgba(t.panel_text, 0.16 if t.dark else 0.1)}; color: {panel_text}; }}
    *[panel="true"] QPushButton#Link {{ background: transparent; color: {panel_dim}; padding: 2px 6px; }}
    *[panel="true"] QPushButton#Choice {{ background: {rgba(t.panel_text, 0.05)}; border: 1px solid {panel_line}; border-radius: 12px; }}
    *[panel="true"] QPushButton#Choice:hover {{ background: {rgba(t.panel_text, 0.1)}; }}
    *[panel="true"] QPushButton#Choice:checked {{ background: {rgba(t.accent, 0.18)}; border: 2px solid {rgba(t.accent)}; }}
    *[panel="true"] QPushButton#FolderButton {{ text-align: left; }}
    *[panel="true"] QFrame#OptionsCard {{ background: {rgba(t.panel_text, 0.04)}; border: 1px solid {panel_line}; border-radius: 12px; }}
    *[panel="true"] QFrame#DownloadRow {{ background: {rgba(t.panel_text, 0.04)}; border-radius: 10px; }}
    *[panel="true"] QFrame#DownloadRow:focus {{ background: {rgba(t.accent, 0.16)}; }}
    *[panel="true"] QScrollArea, #DownloadList {{ background: transparent; }}
    *[panel="true"] QProgressBar {{ background: {panel_line}; border: none; border-radius: 2px; }}
    *[panel="true"] QProgressBar::chunk {{ background: {rgba(t.accent)}; border-radius: 2px; }}
    *[panel="true"] QToolButton#IconButton:hover {{ background: {rgba(t.panel_text, 0.08)}; }}

    QLineEdit#SettingsSearch {{
        background: {rgba(t.panel_text, 0.06)}; border: 1px solid {panel_line}; border-radius: 8px;
        color: {panel_text}; padding: 6px 9px; font-size: 13px; margin-right: 10px;
    }}
    *[panel="true"] *[match="true"] {{ background: {rgba(t.accent, 0.16)}; border-radius: 8px; }}
    QFrame#SettingsSide {{ background: {rgba(t.panel_text, 0.035)}; border-right: 1px solid {panel_line}; }}
    QListWidget#SettingsNav {{
        background: transparent; border: none; padding: 4px 10px 10px 0; outline: 0; font-size: 13px;
    }}
    QListWidget#SettingsNav::item {{ color: {panel_text}; padding: 7px 8px; border-radius: 7px; margin-bottom: 2px; }}
    QListWidget#SettingsNav::item:selected {{ background: {rgba(t.accent)}; color: {rgba(t.on_accent)}; }}
    QListWidget#SettingsNav::item:hover:!selected {{ background: {rgba(t.accent, 0.14)}; }}
    #SettingsBody {{ background: {panel}; }}
    *[panel="true"] QLabel#SettingTitle {{ font-weight: 600; }}
    *[panel="true"] QLabel#EditorSection {{ color: {panel_dim}; font-size: 10px; font-weight: 700; }}
    *[panel="true"] QFrame#SettingsLine {{ background: {panel_line}; }}
    QListWidget#SettingsList {{
        background: {rgba(t.panel_text, 0.04)}; border: 1px solid {panel_line}; border-radius: 8px;
        color: {panel_text}; font-size: 13px; outline: 0; padding: 4px;
    }}
    QListWidget#SettingsList::item {{ padding: 5px 6px; border-radius: 5px; }}
    QListWidget#SettingsList::item:selected {{ background: {rgba(t.accent)}; color: {rgba(t.on_accent)}; }}
    QListWidget#LibraryList {{ background: transparent; border: none; outline: 0; }}
    QLabel#KeyCap, QPushButton#KeyCap {{
        background: {rgba(t.panel_text, 0.08)}; color: {panel_text}; border: 1px solid {panel_line};
        border-bottom-width: 2px; border-radius: 6px; padding: 2px 8px; font-size: 12px; font-weight: 600;
    }}
    QPushButton#KeyCap:hover {{ background: {rgba(t.panel_text, 0.14)}; }}
    QPushButton#KeyCap[recording="true"] {{ border: 2px solid {rgba(t.accent)}; color: {panel_dim}; }}

    #ContentFrame[split="true"] {{ background: transparent; }}
    QSplitter#SplitView::handle {{ background: transparent; }}
    QFrame#Pane {{ background: {content_bg}; border-radius: 10px; }}
    QFrame#PaneFocus {{ background: transparent; border: 2px solid {rgba(t.accent, 0.9)}; border-radius: 10px; }}
    QToolButton#PaneClose {{ background: {panel}; border: 1px solid {panel_line}; border-radius: 12px; }}
    QFrame#TabRow[insplit="true"] {{ background: {hover}; }}
    QFrame#TabRow[marked="true"] {{ background: {selected}; }}

    #PeekBackdrop {{ background: rgba(0, 0, 0, {70 if t.dark else 40}); }}
    QFrame#PeekCard {{ background: {panel}; border: 1px solid {panel_line}; border-radius: 14px; }}
    QLabel#PeekHost {{ color: {panel_dim}; font-size: 12px; font-weight: 600; }}

    #EaselToolbar {{ background: white; border: 1px solid #e7e5e4; border-radius: 12px; }}
    #EaselTitle {{ background: transparent; border: none; color: #1f2937; font-weight: 600; font-size: 13px; }}
    QToolButton#EaselTool {{ background: transparent; border: none; border-radius: 7px; padding: 5px; }}
    QToolButton#EaselTool:hover {{ background: #f5f5f4; }}
    QToolButton#EaselTool:checked {{ background: #1f2937; }}  /* (white icon: reads whatever the Space color) */
    QToolButton#EaselSwatch {{ border-radius: 9px; border: 2px solid white; }}
    QToolButton#EaselSwatch:checked {{ border: 2px solid {rgba(t.accent)}; }}
    QTextEdit#DraftEditor {{
        background: {rgba(t.panel_text, 0.05)}; color: {panel_text}; border: 1px solid {panel_line}; border-radius: 10px;
        selection-background-color: {rgba(t.accent, 0.4)}; selection-color: {panel_text};
    }}
    *[panel="true"] QPushButton#DraftSource, *[panel="true"] QPushButton#DraftQuote {{ text-align: left; padding: 6px 10px; }}
    *[panel="true"] QPushButton#DraftQuote {{ background: transparent; color: {panel_dim}; padding: 3px 10px 3px 20px; }}
    *[panel="true"] QPushButton#DraftQuote:hover {{ background: {rgba(t.panel_text, 0.08)}; color: {panel_text}; }}
    QTextEdit#NoteEditor {{
        background: {content_bg}; color: {rgba(QColor("#f2f2f4") if t.dark else QColor("#1d1d22"))}; border: none;
        font-size: 15px; selection-background-color: {rgba(t.accent, 0.35)}; selection-color: {panel_text};
    }}

    #Sidebar[floating="true"] {{
        background: transparent; border: 1px solid transparent; border-radius: 12px;  /* (Sidebar.paintEvent's) */
    }}

    QToolTip {{
        background: {rgba(opaque(t.menu))}; color: {panel_text}; border: 1px solid {menu_edge}; padding: 1px 3px; font-size: 12px;  /* (Qt counts it more than once) */
    }}
    QMenu {{
        background: {rgba(t.menu)}; border: 1px solid {menu_edge}; border-radius: 12px; padding: 6px;
    }}
    QMenu::item {{ color: {panel_text}; padding: 6px 22px 6px 8px; border-radius: 7px; font-size: 13px; }}
    QMenu::item:selected {{ background: {rgba(t.accent)}; color: {rgba(t.on_accent)}; }}
    QMenu::item:disabled {{ color: {panel_dim}; background: transparent; }}
    QMenu::separator {{ height: 1px; background: {panel_line}; margin: 4px 6px; }}
    QMenu::icon {{ padding-left: 8px; }}
    QMenu::right-arrow {{ width: 8px; height: 8px; margin-right: 6px; }}

    /* A dropdown's list looks like the menus: under its box, as wide as it, rounded (see DropdownLists) */
    QComboBox {{ combobox-popup: 0; }}
    QComboBoxPrivateContainer {{ background: transparent; border: none; }}
    QComboBox QAbstractItemView {{
        background: {panel}; color: {panel_text}; border: 1px solid {panel_line}; border-radius: 10px;
        padding: 5px; outline: 0; font-size: 13px;
    }}
    QComboBox QAbstractItemView::item {{ min-height: 26px; padding: 0 8px; border-radius: 6px; color: {panel_text}; }}
    QComboBox QAbstractItemView::item:selected, QComboBox QAbstractItemView::item:hover {{
        background: {rgba(t.accent)}; color: {rgba(t.on_accent)};
    }}

    QFrame#SpaceEditor {{ background: {panel}; border: 1px solid {panel_line}; border-radius: 14px; }}
    #SpaceEditor QLabel {{ color: {panel_text}; }}
    #SpaceEditor QCheckBox {{ color: {panel_text}; }}
    #SpaceEditor QLabel#EditorSection {{ color: {panel_dim}; font-size: 10px; font-weight: 700; }}
    #SpaceEditor QLabel#SpacePreview {{ background: {rgba(t.panel_text, 0.07)}; border-radius: 8px; }}
    #SpaceEditor QLineEdit#SpaceName, #SpaceEditor QComboBox#SpaceCombo {{
        background: {rgba(t.panel_text, 0.06)}; color: {panel_text}; border: 1px solid {panel_line};
        border-radius: 7px; padding: 5px 8px; font-size: 13px; selection-background-color: {rgba(t.accent, 0.45)}; selection-color: {panel_text};
    }}
    #SpaceEditor QComboBox#SpaceCombo {{ padding-right: 26px; }}
    #SpaceEditor QLineEdit#SpaceName:focus {{ border: 1px solid {rgba(t.accent)}; }}
    #SpaceEditor QToolButton#IconChoice {{ background: transparent; border: none; border-radius: 7px; }}
    #SpaceEditor QToolButton#IconChoice:hover {{ background: {rgba(t.panel_text, 0.09)}; }}
    #SpaceEditor QToolButton#IconChoice[selected="true"] {{ background: {rgba(t.accent, 0.35)}; }}
    #SpaceEditor QToolButton#ColorDot {{ border: 2px solid transparent; border-radius: 11px; }}
    #SpaceEditor QToolButton#ColorDot[selected="true"] {{ border: 2px solid {panel_text}; }}
    #SpaceEditor QPushButton#MiniTab {{
        background: transparent; color: {panel_dim}; border: none; border-radius: 6px; padding: 2px 8px; font-size: 12px;
    }}
    #SpaceEditor QPushButton#MiniTab:checked {{ background: {rgba(t.panel_text, 0.1)}; color: {panel_text}; }}
    #SpaceEditor QPushButton#LinkButton {{
        background: transparent; color: {rgba(t.accent_text)}; border: none; font-size: 12px; font-weight: 600;
    }}
    #SpaceEditor QPushButton#ActionRow, #SpaceEditor QPushButton#DangerRow {{
        background: transparent; color: {panel_text}; border: none; border-radius: 7px;
        padding: 6px 8px; font-size: 13px; text-align: left;
    }}
    #SpaceEditor QPushButton#DangerRow {{ color: #ef4444; }}
    #SpaceEditor QPushButton#ActionRow:hover, #SpaceEditor QPushButton#DangerRow:hover {{
        background: {rgba(t.panel_text, 0.07)};
    }}
    #SpaceEditor QFrame#EditorLine {{ background: {panel_line}; }}

    QFrame#LittleCard {{ background: {content_bg}; border-radius: 10px; }}
    QPushButton#UrlPill[little="true"] {{ padding: 0 10px; border-radius: 8px; }}
    QLineEdit#LittleUrl {{
        background: {tile}; color: {text}; border: none; border-radius: 7px; padding: 5px 9px; font-size: 13px;
        selection-background-color: {rgba(t.accent, 0.45)}; selection-color: {panel_text};
    }}
    #LittleSuggestions {{ {floating} border-radius: 10px; outline: 0; padding: 4px; font-size: 13px; }}
    #LittleSuggestions::item {{ border-radius: 6px; padding: 0 6px; color: {panel_text}; }}
    #LittleSuggestions::item:selected {{ background: {rgba(t.panel_text, 0.1)}; color: {panel_text}; }}
    QPushButton#LittleOpen, QPushButton#LittleWhere {{
        background: {rgba(control)}; color: {rgba(on_control_)}; border: none; font-size: 12px; font-weight: 600;
    }}
    QPushButton#LittleOpen {{
        padding: 0 10px 0 12px; border-top-left-radius: 8px; border-bottom-left-radius: 8px;
    }}
    QPushButton#LittleWhere {{ padding: 0; border-top-right-radius: 8px; border-bottom-right-radius: 8px; }}
    QPushButton#LittleOpen:hover, QPushButton#LittleWhere:hover {{ background: {rgba(control, 0.85)}; }}
    QPushButton#LittleOpen:disabled, QPushButton#LittleWhere:disabled {{ background: {rgba(control, 0.45)}; }}
    """

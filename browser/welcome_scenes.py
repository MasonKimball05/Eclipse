# The welcome's pictures: a little Eclipse window, drawn in your Space's colors, showing what each page is about.
# Drawn rather than photographs, so they're sharp at any size and always in the light or dark you use.

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import QWidget

from . import brand, motion
from .theme import PALETTE, make_theme

HEIGHT = 210
SLIDE_EVERY_MS = 2200  # (the Spaces picture: how long each stays)
SIDEBAR = 132.0


def _faded(color: QColor, alpha: float) -> QColor:
    color = QColor(color)
    color.setAlphaF(alpha)
    return color


class Scene(QWidget):
    """kind: "hello", "yours", "sidebar", "spaces" or "command"."""

    def __init__(self, kind, theme, label, parent=None):
        super().__init__(parent)
        self.kind, self.theme = kind, theme
        self.setFixedHeight(HEIGHT)
        self.setAccessibleName(label)
        self.at = 0.0  # (which Space is showing; between two, part way)
        self.looks = [theme] + [make_theme(color, dark=theme.dark) for _name, color in PALETTE[1:4]
                                if QColor(color) != theme.accent][:2]
        self._next = QTimer(self, interval=SLIDE_EVERY_MS, timeout=self._slide)
        self._moon = None

    def set_theme(self, theme):
        self.theme = self.looks[0] = theme
        self.update()

    # --- The Spaces slide while they're on screen, unless macOS is set to reduce motion --------------------

    def showEvent(self, event):
        super().showEvent(event)
        if self.kind == "spaces" and not motion.reduced():
            self._next.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._next.stop()

    def _slide(self):
        start = round(self.at) % len(self.looks)

        def step(value):
            self.at = value
            self.update()
        motion.animate(self, start, start + 1, step, 450)

    # --- Drawing ---------------------------------------------------------------------------------------------

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        whole = QPainterPath()
        whole.addRoundedRect(QRectF(self.rect()), 12, 12)
        p.setClipPath(whole)
        if self.kind == "hello":
            self._hello(p)
            return
        p.fillRect(self.rect(), _faded(self.theme.panel_text, 0.06))
        window = QRectF(self.width() / 2 - 200, 22, 400, HEIGHT)  # (its foot runs off the picture)
        edge = QPainterPath()
        edge.addRoundedRect(window, 10, 10)
        p.setClipPath(edge, Qt.ClipOperation.IntersectClip)
        self._window(p, window)
        if self.kind == "command":
            self._command(p, window)

    def _hello(self, p):
        p.fillRect(self.rect(), self.theme.gradient(self.width(), self.height()))
        size, ratio = 190, self.devicePixelRatioF()
        if self._moon is None or self._moon.devicePixelRatio() != ratio:
            self._moon = QPixmap.fromImage(brand.icon_image(round(size * ratio), tile=True))
            self._moon.setDevicePixelRatio(ratio)
        p.drawPixmap(QPointF((self.width() - size) / 2, (HEIGHT - size) / 2), self._moon)

    def _window(self, p, r):
        here, there = int(self.at) % len(self.looks), (int(self.at) + 1) % len(self.looks)
        part = self.at - int(self.at)
        p.fillRect(r, self.looks[here].gradient(r.width(), r.height(), -r.x(), -r.y()))
        if part:
            p.setOpacity(part)
            p.fillRect(r, self.looks[there].gradient(r.width(), r.height(), -r.x(), -r.y()))
            p.setOpacity(1)
        for i, color in enumerate(("#ff5f57", "#febc2e", "#28c840")):
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(r.x() + 15 + i * 12, r.y() + 14), 4, 4)
        page = QRectF(r.x() + SIDEBAR + 8, r.y() + 8, r.width() - SIDEBAR - 16, r.height())
        p.setBrush(QColor("#1b1b1e") if self.theme.dark else QColor("white"))
        p.drawRoundedRect(page, 7, 7)
        ink = self.theme.panel_text
        p.setBrush(_faded(ink, 0.16))
        p.drawRoundedRect(QRectF(page.x() + 18, page.y() + 20, 110, 10), 5, 5)
        p.setBrush(_faded(ink, 0.08))
        for i, width in enumerate((210, 190, 204, 150)):
            p.drawRoundedRect(QRectF(page.x() + 18, page.y() + 42 + i * 15, width, 7), 3.5, 3.5)
        p.save()
        p.setClipRect(QRectF(r.x(), r.y(), SIDEBAR, r.height()), Qt.ClipOperation.IntersectClip)
        self._tabs(p, r, here, -part * SIDEBAR)
        if part:
            self._tabs(p, r, there, (1 - part) * SIDEBAR)
        p.restore()
        if self.kind == "spaces":  # (a dot each at the foot of the sidebar, the one you're in lit)
            lit = round(self.at) % len(self.looks)
            for i, look in enumerate(self.looks):
                p.setBrush(_faded(look.accent_text, 1.0 if i == lit else 0.35))
                p.drawEllipse(QPointF(r.x() + SIDEBAR / 2 + (i - 1) * 16, HEIGHT - 14), 4.5, 4.5)

    def _tabs(self, p, r, which, shift):
        look = self.looks[which]
        x, width = r.x() + 10 + shift, SIDEBAR - 14
        parts = self.kind == "sidebar"
        p.setBrush(_faded(look.text, 0.13))
        for i in range(4):  # (Favorites)
            p.drawRoundedRect(QRectF(x + i * 29.6, r.y() + 30, 25, 22), 6, 6)
        rows = [(62, "pinned"), (80, "pinned"), (106, "today"), (124, "today"), (142, "today")]
        for n, (y, kind) in enumerate(rows):
            row = QRectF(x, r.y() + y, width, 15)
            if n == (2 + which) % len(rows):
                p.setBrush(_faded(look.text, 0.18))
                p.drawRoundedRect(row.adjusted(-2, -1, 2, 1), 5, 5)
            p.setBrush(_faded(look.accent_text, 0.9 if kind == "pinned" else 0.5))
            p.drawEllipse(QPointF(x + 9, row.center().y()), 4, 4)
            p.setBrush(_faded(look.text, 0.4))
            p.drawRoundedRect(QRectF(x + 19, row.center().y() - 3, 40 + (n * 23 + which * 17) % 46, 6), 3, 3)
        p.setBrush(_faded(look.text, 0.2))
        p.drawRect(QRectF(x, r.y() + 100, width, 1))
        if parts:  # (which part is which, named beside it over the page)
            font = QFont(self.font())
            font.setPixelSize(11)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            p.save()
            p.setClipping(False)
            for y, name in ((41, "Favorites"), (80, "Pinned"), (133, "Today")):
                tag = QRectF(r.x() + SIDEBAR + 2, r.y() + y - 10, p.fontMetrics().horizontalAdvance(name) + 18, 20)
                p.setBrush(self.theme.accent)
                p.drawRoundedRect(tag, 10, 10)
                p.setPen(self.theme.on_accent)
                p.drawText(tag, Qt.AlignmentFlag.AlignCenter, name)
                p.setPen(Qt.PenStyle.NoPen)
            p.restore()

    def _command(self, p, r):
        p.fillRect(r, QColor(0, 0, 0, 70))
        bar = QRectF(r.center().x() - 135, r.y() + 34, 270, 124)
        for spread in range(8, 0, -2):
            p.setBrush(QColor(0, 0, 0, 14))
            p.drawRoundedRect(bar.adjusted(-spread, -spread + 3, spread, spread + 3), 12 + spread, 12 + spread)
        p.setBrush(self.theme.panel)
        p.drawRoundedRect(bar, 12, 12)
        ink = self.theme.panel_text
        font = QFont(self.font())
        font.setPixelSize(13)
        p.setFont(font)
        p.setPen(ink)
        p.drawText(QRectF(bar.x() + 16, bar.y(), 220, 36), Qt.AlignmentFlag.AlignVCenter, "weather")
        caret = bar.x() + 17 + p.fontMetrics().horizontalAdvance("weather")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.theme.accent_text)
        p.drawRect(QRectF(caret, bar.y() + 10, 1.5, 16))
        p.setBrush(_faded(ink, 0.1))
        p.drawRect(QRectF(bar.x(), bar.y() + 36, bar.width(), 1))
        font.setPixelSize(11)
        p.setFont(font)
        for i, (name, what) in enumerate((("Search for “weather”", "Search"), ("Weekend weather", "Open tab"),
                                          ("weather.example", "History"))):
            row = QRectF(bar.x() + 6, bar.y() + 42 + i * 26, bar.width() - 12, 24)
            p.setPen(Qt.PenStyle.NoPen)
            if i == 0:
                p.setBrush(_faded(self.theme.accent, 0.25))
                p.drawRoundedRect(row, 6, 6)
            p.setPen(ink)
            p.drawText(row.adjusted(10, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, name)
            p.setPen(_faded(ink, 0.5))
            p.drawText(row.adjusted(0, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, what)
        p.setPen(Qt.PenStyle.NoPen)

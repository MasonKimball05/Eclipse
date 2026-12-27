# What a Space's background can have over its colors (theme.py, chosen in theme_editor.py): one of these at a time, and how much of
# it. From hardly there to plain to see: static at its most is like rough paper.
#
# Each is drawn once into the picture of the whole background (theme._smooth_gradient), which is kept: nothing's drawn again as
# you scroll or type. All but the last three are a relief: a tile of grays where the middle one is flat, a lighter one catches the
# light and a darker one is in shadow, so a Space keeps its color.

import math
import random

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPixmap, QRadialGradient, QTransform

KINDS = {"static": "Static", "paper": "Paper", "linen": "Linen", "brushed": "Brushed", "dots": "Dots", "grid": "Grid", "stars": "Stars"}
USUAL = 0.4  # (how much, when one's first chosen)
AS_GRAIN = 0.2  # (static, as "Grain texture" was, before there was a choice)
_LEAST, _MOST = 0.04, {"static": 0.5, "paper": 0.8, "linen": 0.42, "brushed": 0.3, "dots": 0.42, "grid": 0.3, "stars": 1.0}
SIZE = 256  # (a tile's side)
_tiles = {}


def of(look: dict) -> tuple[str, float]:
    """(which, how much) from a Space's saved look; ("", …) for none."""
    kind, amount = look.get("texture"), look.get("texture_amount")
    if not isinstance(kind, str) or kind not in KINDS:
        return ("static", AS_GRAIN) if look.get("grain") is True else ("", USUAL)
    known = isinstance(amount, (int, float)) and not isinstance(amount, bool) and 0 <= amount <= 1
    return kind, float(amount) if known else USUAL


def saved(kind, amount) -> dict:
    """As a Space's look keeps it. (`grain`: what an Eclipse from before knows of it.)"""
    kind = kind if kind in KINDS else ""
    return {"texture": kind, "texture_amount": round(min(max(float(amount), 0.0), 1.0), 3), "grain": kind == "static"}


# --- The tiles ----------------------------------------------------------------------------------------------------------

def _grays(data: bytes, wide: int, tall: int) -> QImage:
    return QImage(data, wide, tall, wide, QImage.Format.Format_Grayscale8).copy()


def _bell(rng, count: int, spread: float) -> bytes:
    """Random grays about the middle one."""
    to = bytes(min(max(round(128 + spread * _QUANTILES[i]), 0), 255) for i in range(256))
    return rng.randbytes(count).translate(to)


def _quantiles() -> list[float]:
    from statistics import NormalDist
    return [NormalDist().inv_cdf((i + 0.5) / 256) for i in range(256)]


_QUANTILES = _quantiles()


def _clouds(rng, cells: int, spread: float) -> QImage:
    """Soft patches, `cells` across a tile, that meet at its edges."""
    small = _grays(_bell(rng, cells * cells, spread), cells, cells)
    wide = QImage(3 * cells, 3 * cells, QImage.Format.Format_Grayscale8)
    p = QPainter(wide)
    p.fillRect(wide.rect(), QBrush(small))
    p.end()
    wide = wide.scaled(3 * SIZE, 3 * SIZE, transformMode=Qt.TransformationMode.SmoothTransformation)
    return wide.copy(SIZE, SIZE, SIZE, SIZE)


def _threads(rng, spread: float, across: bool, run: int) -> QImage:
    """Lines side by side, each changing a little along its length (`run`: how many times across a tile)."""
    wide, tall = (run, SIZE) if across else (SIZE, run)
    lines = _grays(_bell(rng, SIZE, spread), *((1, SIZE) if across else (SIZE, 1))).scaled(wide, tall)
    p = QPainter(lines)
    p.setOpacity(0.35)
    p.drawImage(0, 0, _grays(_bell(rng, wide * tall, spread), wide, tall))
    p.end()
    tiled = QImage(wide * (3 if across else 1), tall * (1 if across else 3), QImage.Format.Format_Grayscale8)
    p = QPainter(tiled)
    p.fillRect(tiled.rect(), QBrush(lines))
    p.end()
    tiled = tiled.scaled(3 * SIZE if across else SIZE, SIZE if across else 3 * SIZE, transformMode=Qt.TransformationMode.SmoothTransformation)
    return tiled.copy(SIZE if across else 0, 0 if across else SIZE, SIZE, SIZE)


def _raised(relief: QImage) -> QImage:
    """White where it's lighter than the middle and black where it's darker, as strong as it's far from it."""
    relief = relief.convertToFormat(QImage.Format.Format_Grayscale8)
    data = b"".join(bytes(relief.constScanLine(y).asarray(SIZE)) for y in range(SIZE))
    side = _grays(data.translate(bytes(255 if v >= 128 else 0 for v in range(256))), SIZE, SIZE)
    strong = _grays(data.translate(bytes(min(255, abs(v - 128) * 2) for v in range(256))), SIZE, SIZE)
    out = side.convertToFormat(QImage.Format.Format_ARGB32)
    out.setAlphaChannel(strong)
    return out.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


def _tile(kind: str) -> QImage:
    if kind not in _tiles:
        rng = random.Random(7)
        fine = _grays(_bell(rng, SIZE * SIZE, 46), SIZE, SIZE)
        if kind == "paper":
            relief = _clouds(rng, 7, 9)
            p = QPainter(relief)
            for picture, how in ((_clouds(rng, 110, 60), 0.3), (fine, 0.38)):
                p.setOpacity(how)
                p.drawImage(0, 0, picture)
            p.setOpacity(1)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            for _ in range(230):  # (its fibers, each drawn again past an edge it goes over)
                x, y, turn, long = rng.random() * SIZE, rng.random() * SIZE, rng.random() * math.pi, 4 + rng.random() * 11
                shade = QColor(255, 255, 255, 75) if rng.random() < 0.5 else QColor(0, 0, 0, 60)
                p.setPen(QPen(shade, 0.8))
                away = QPointF(math.cos(turn) * long, math.sin(turn) * long)
                for dx in (-SIZE, 0, SIZE):
                    for dy in (-SIZE, 0, SIZE):
                        p.drawLine(QPointF(x + dx, y + dy), QPointF(x + dx, y + dy) + away)
            p.end()
        elif kind == "linen":
            relief = _threads(rng, 46, True, 24)
            p = QPainter(relief)
            p.setOpacity(0.5)
            p.drawImage(0, 0, _threads(rng, 46, False, 24))
            p.setOpacity(0.15)
            p.drawImage(0, 0, fine)
            p.end()
        elif kind == "brushed":
            relief = _threads(rng, 40, True, 5)
        else:
            relief = fine
        _tiles[kind] = _raised(relief)
    return _tiles[kind]


# --- Over a background --------------------------------------------------------------------------------------------------

def lay(image: QImage, kind: str, amount: float, ratio: float, dark: bool):
    """`kind`, over the whole of `image` (in the screen's own pixels, `ratio` to a point)."""
    p = QPainter(image)
    strong = _LEAST + (_MOST[kind] - _LEAST) * amount
    ink = QColor("white") if dark else QColor("black")
    if kind == "stars":
        _stars(p, image.width() / ratio, image.height() / ratio, ratio, amount, dark)
    elif kind in ("dots", "grid"):
        p.fillRect(image.rect(), QBrush(_pattern(kind, ratio, ink, strong)))
    else:
        p.setOpacity(strong)
        brush = QBrush(_tile(kind))
        if kind != "static" and ratio != 1:
            brush.setTransform(QTransform.fromScale(ratio / 1.25, ratio / 1.25))
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(image.rect(), brush)
    p.end()


def _pattern(kind, ratio, ink, strong) -> QPixmap:
    apart = max(2, round((16 if kind == "dots" else 24) * ratio))
    tile = QPixmap(apart, apart)
    tile.fill(Qt.GlobalColor.transparent)
    p = QPainter(tile)
    p.setOpacity(strong)
    if kind == "dots":
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ink)
        p.drawEllipse(QPointF(apart / 2, apart / 2), 1.1 * ratio, 1.1 * ratio)
    else:
        thin = max(1, round(ratio / 2))
        p.fillRect(QRect(0, 0, apart, thin), ink)
        p.fillRect(QRect(0, thin, thin, apart - thin), ink)
    p.end()
    return tile


FIELD = 420  # (stars are placed a square of this many points at a time, so a window made bigger only has more of them)


def _stars(p, wide, tall, ratio, amount, dark):
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.scale(ratio, ratio)
    ink = QColor("white") if dark else QColor("#2b2f55")
    for column in range(int(wide // FIELD) + 1):
        for row in range(int(tall // FIELD) + 1):
            rng = random.Random(1000 * column + row)
            for n in range(190):
                x, y, big, light = (column + rng.random()) * FIELD, (row + rng.random()) * FIELD, rng.random() ** 4, rng.random()
                if n >= 30 + 160 * amount:
                    continue  # (more of them come out, as it gets darker)
                size = 0.5 + 0.95 * big
                color = QColor(ink)
                color.setAlphaF((0.2 + 0.8 * min(1, 1.5 * amount)) * (0.3 + 0.6 * light) * (1 if dark else 0.8))
                if big > 0.55:  # (the brightest have a glow)
                    glow = QRadialGradient(QPointF(x, y), size * 4)
                    soft = QColor(color)
                    soft.setAlphaF(color.alphaF() * 0.35)
                    glow.setColorAt(0, soft)
                    glow.setColorAt(1, QColor(ink.red(), ink.green(), ink.blue(), 0))
                    p.setBrush(glow)
                    p.drawEllipse(QPointF(x, y), size * 4, size * 4)
                p.setBrush(color)
                p.drawEllipse(QRectF(x - size, y - size, 2 * size, 2 * size))

"""The three dots of a ••• button are the same size as each other (the icon font's own aren't)."""
import pytest
from PyQt6.QtCore import QSize
from PyQt6.QtGui import QColor, QIcon

from browser import icons


def dots(image):
    """Each dot's own columns of ink, left to right."""
    found, now = [], []
    for x in range(image.width() + 1):
        column = [image.pixelColor(x, y).alpha() for y in range(image.height())] if x < image.width() else [0]
        if any(column):
            now.append(column)
        elif now:
            found, now = [*found, now], []
    return found


@pytest.mark.parametrize("name", icons.DOTS)
def test_all_three_are_alike(name):
    for size in range(14, 25):
        for ratio in (1.0, 1.25, 1.5, 2.0, 3.0):
            three = dots(icons.icon(name, "white").pixmap(QSize(size, size), ratio).toImage())
            assert len(three) == 3 and three[0] == three[1] == three[2], (size, ratio)


def test_their_colors():
    icon = icons.icon("ph.dots-three", "white", color_active="red", color_disabled="blue")
    for mode, color in ((QIcon.Mode.Normal, "white"), (QIcon.Mode.Selected, "red"), (QIcon.Mode.Disabled, "blue")):
        image = icon.pixmap(QSize(64, 64), 1.0, mode).toImage()
        assert image.pixelColor(32, 32) == QColor(color)

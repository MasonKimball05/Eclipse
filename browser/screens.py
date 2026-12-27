# Where a window or popup goes: on the screen it's meant for, and all of it on that screen (not under the Dock or
# the menu bar, nor across onto the next display).

import struct
import sys

from PyQt6.QtCore import QByteArray, QPoint, QRect, QSize, Qt
from PyQt6.QtGui import QGuiApplication


def area_at(pos: QPoint, widget=None) -> QRect | None:
    """The usable part (without the menu bar and Dock) of the screen at `pos`, a global point: the one you clicked
    on, which needn't be the one most of the window is on. Else `widget`'s screen's, else the primary's."""
    screen = QGuiApplication.screenAt(pos) or (widget.screen() if widget is not None else None) \
        or QGuiApplication.primaryScreen()
    return screen.availableGeometry() if screen is not None else None


def fit(rect: QRect, area: QRect | None) -> QRect:
    """`rect`, no bigger than `area` and moved in so all of it is inside."""
    if area is None:
        return QRect(rect)
    width, height = min(rect.width(), area.width()), min(rect.height(), area.height())
    x = max(area.left(), min(rect.left(), area.right() + 1 - width))
    y = max(area.top(), min(rect.top(), area.bottom() + 1 - height))
    return QRect(x, y, width, height)


USUAL = QSize(1280, 820)


def saved_window(data: bytes) -> tuple[QSize, bool] | None:
    """The size and "it was maximized" in what Qt's saveGeometry() wrote (its layout's in qwidget.cpp)."""
    try:
        magic, major, _, *_, left, top, right, bottom, _, maximized, _ = struct.unpack_from(">IHH4i4iiBB", data)
    except struct.error:
        return None
    if magic != 0x1D9D0CB or major < 1 or right <= left or bottom <= top:
        return None
    return QSize(right - left + 1, bottom - top + 1), bool(maximized)


def reopen(window, saved: str | None, usual: QSize = USUAL):
    """`window` as it was when `saved` (saveGeometry's, in base64). Qt won't have one from a screen a quarter wider or
    narrower than this (your data brought over from another computer), and left the window as small as it goes: then
    it's that size, or as much of it as there's room for, in the middle. (On Linux that small window may have been saved
    since: it isn't kept either.)"""
    data = QByteArray.fromBase64((saved or "").encode())
    kept = bool(saved) and window.restoreGeometry(data)
    least, size = window.minimumSize(), window.normalGeometry().size() if window.isMaximized() else window.size()
    tiny = sys.platform == "linux" and size.width() <= least.width() + 40 and size.height() <= least.height() + 40
    if kept and not tiny:
        return
    was = saved_window(bytes(data))
    size = usual if kept or was is None else was[0]
    screen = window.screen()
    if screen is not None:
        area = screen.availableGeometry()
        size = size.boundedTo(area.size()).expandedTo(least)
        place = QRect(area.topLeft(), size)
        place.moveCenter(area.center())
        window.setGeometry(place)
    else:
        window.resize(size)
    if was is not None and was[1] and not window.isMaximized():
        window.setWindowState(window.windowState() | Qt.WindowState.WindowMaximized)

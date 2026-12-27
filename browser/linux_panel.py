# Eclipse's other windows on Linux (Settings, the Library, Downloads, its forms and questions) with a top of their own,
# as the browser's have: its three buttons, the title in the middle, round corners, and edges to resize them by. The
# desktop's title bar was in the desktop's colors: black over a light Space's Settings.
#
# The top is room the window's own layout leaves (its contents margins), so no window knows about it. A form or a
# question has no buttons in it: the ones it asks with are what closes it (and Esc).

import sys

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QRegion
from PyQt6.QtWidgets import QDialog, QFileDialog, QWidget

from . import linux_frame
from .theme import ink as as_ink
from .linux_frame import RADIUS

ours = sys.platform == "linux"
HEIGHT = 38
TITLE_SIZE = 13
_held = set()  # (the windows made in C++)


def _theme(window):
    from .linux_box import _theme as found
    return found(window.parentWidget() or window)


def dress(window):
    """`window`, just made, with a top of ours (before there's anything in it: on Settings, whole, it took longer than
    all the rest of opening it). Not one with no title bar anyway (a menu's kind, or a card)."""
    if not ours or getattr(window, "_top", None) is not None or window.isVisible() or not window.isWindow():
        return
    if window.windowType() not in (Qt.WindowType.Window, Qt.WindowType.Dialog, Qt.WindowType.Tool) or \
            window.windowFlags() & (Qt.WindowType.FramelessWindowHint | Qt.WindowType.BypassWindowManagerHint):
        return
    linux_frame.dress(window, lights=not isinstance(window, QDialog))
    linux_frame.shift(window, 4, HEIGHT / 2 - linux_frame.HOME[1] - linux_frame.SIZE / 2)  # (in the top's middle)
    room = window.contentsMargins()
    window.setContentsMargins(room.left(), room.top() + HEIGHT, room.right(), room.bottom())
    window._top = Top(window)
    window._ring = Ring(window)
    window._keeps = _Keeps(window)


def make_room(window):
    """Its size, chosen for what's in it, with the top on: once, as it's first shown."""
    if getattr(window, "_top", None) is not None and not window._top.counted:
        window._top.counted = True
        if window.testAttribute(Qt.WidgetAttribute.WA_Resized):
            window.resize(window.width(), window.height() + HEIGHT)


def keep_on_screen(window):
    """A form taller than the window it's over, near the top of the screen, had its own top past the edge."""
    top = window.screen().availableGeometry().top()
    if window.isVisible() and window.y() < top:
        window.move(window.x(), top)


def dress_form(dialog):
    """A form or a question, as it's given its title: by the time it's polished, its window is made."""
    if not isinstance(dialog, QFileDialog) and not dialog.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
        dress(dialog)


class Top(QWidget):
    """The window's own color, all of it, under everything else; with its title at the top, to move it by."""

    def __init__(self, window):
        super().__init__(window)
        self.counted = False
        self.lower()

    def paintEvent(self, _event):
        window, theme = self.window(), _theme(self.window())
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.panel))
        color = QColor(theme.panel_text)
        if not window.isActiveWindow():
            color.setAlphaF(as_ink(color, 0.55))
        p.setPen(color)
        font = self.font()
        font.setPixelSize(TITLE_SIZE)
        font.setBold(True)
        p.setFont(font)
        side = 84 if window._own_lights is not None else 16
        room = QRectF(side, 0, self.width() - 2 * side, HEIGHT)
        title = p.fontMetrics().elidedText(window.windowTitle(), Qt.TextElideMode.ElideRight, int(room.width()))
        p.drawText(room, Qt.AlignmentFlag.AlignCenter, title)

    def mousePressEvent(self, event):
        if event.position().y() < HEIGHT:
            linux_frame.press(self.window(), event)

    def mouseMoveEvent(self, event):
        linux_frame.drag(self.window(), event)

    def mouseDoubleClickEvent(self, event):
        window = self.window()
        if event.position().y() < HEIGHT and window._own_lights is not None:
            linux_frame.button(window, "full_screen")


class Ring(QWidget):
    """What makes the corners round: over everything, it takes away what's past them, and draws the hairline round
    the window (its colors are often those of the one it's over)."""

    def __init__(self, window):
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def place(self):
        window, all_of = self.window(), self.window().rect()
        self.setGeometry(all_of)
        middle = QRegion(all_of.adjusted(RADIUS, 1, -RADIUS, -1)) | QRegion(all_of.adjusted(1, RADIUS, -1, -RADIUS))
        self.setMask(QRegion(all_of) - middle)
        self.setVisible(linux_frame.rounded(window))
        self.raise_()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        inside, past = QPainterPath(), QPainterPath()
        inside.addRoundedRect(QRectF(self.rect()), RADIUS, RADIUS)
        past.addRect(QRectF(self.rect()))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
        p.fillPath(past.subtracted(inside), QColor(0, 0, 0))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        linux_frame.outline(p, self)


class _Keeps(QObject):
    """All of it where the window's edges are now, and its title as it is."""

    def __init__(self, window):
        super().__init__(window)
        if not sip.ispycreated(window):
            # (Qt's own questions, QInputDialog's, are made in C++: Python's side of one went at once, and its top with
            # it. Held from out here till it's gone: holding each other, they were both cleaned up)
            _held.add(window)
            window.destroyed.connect(lambda: _held.discard(window))
        window.installEventFilter(self)

    def eventFilter(self, window, event):
        kind = event.type()
        if getattr(window, "_ring", None) is None or sip.isdeleted(window._ring):
            return False  # (going, while it's still on screen: what's left of it is no window of ours)
        if kind == QEvent.Type.Polish and isinstance(window, QDialog):  # (the others: motion.FadesIn)
            make_room(window)
        if kind in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.WindowStateChange):
            window._top.setGeometry(window.rect())
            window._top.lower()
            window._ring.place()
            linux_frame.lay_out(window)
            if kind == QEvent.Type.Show and isinstance(window, QDialog):
                QTimer.singleShot(0, lambda: sip.isdeleted(window) or keep_on_screen(window))
        elif kind in (QEvent.Type.WindowTitleChange, QEvent.Type.ActivationChange, QEvent.Type.StyleChange):
            window._top.update()
            if window._own_lights is not None:
                window._own_lights.update()
        return False

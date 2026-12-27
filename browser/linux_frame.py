# The window's own top on Linux, as on a Mac: no title bar, the three window buttons in the sidebar (traffic_lights.py
# draws them on both), and the menus behind a button at the bottom of the sidebar rather than in a row across the window.
#
# A window without the system's frame has no edges to resize by and no rounded corners, so those are here too: strips
# along the window's edges that hand a drag to the desktop, and a rounded, see-through outline.
#
# Everything that lines up with the traffic lights asks macos.py where they are, which asks here on Linux.

import sys

from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, Qt
from PyQt6.QtGui import QBitmap, QColor, QPainter, QPainterPath, QPen, QRegion
from PyQt6.QtWidgets import QMenu, QMenuBar, QWidget

HERE = sys.platform == "linux"
IN_SIDEBAR = HERE or sys.platform == "darwin"  # (the window's buttons are Eclipse's to place)
HOME = (12.0, 9.0)  # (the first one, from the window's corner, before traffic_lights.DROP: about where a Mac's are)
APART, SIZE = 20.0, 13.0
RADIUS = 12  # (GNOME's own windows')
EDGE, THIN, CORNER = 8, 5, 24  # (how wide the edges you resize by are: the margin around the page; where the page goes right up
#                               to them, in Little and private windows; and how much of one counts as the corner)


def dress(window, lights=False):
    """`window` without the system's frame. `lights`: draw its three buttons here (the main window's has its own)."""
    if not HERE:
        return
    window.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    window._own_frame = (0.0, 0.0)  # (how far the buttons are from HOME: shift)
    window._edges = [Edge(window, side) for side in (Qt.Edge.LeftEdge, Qt.Edge.TopEdge, Qt.Edge.RightEdge,
                                                     Qt.Edge.BottomEdge)]
    window._own_lights = window._pressed_at = None
    window._reshaped = _Reshaped(window)
    if lights:
        from .traffic_lights import LightsOverlay
        window._own_lights = LightsOverlay(window)


class _Reshaped(QObject):
    """Maximized, or not any more. (Its size changes before it says so: laid out at that alone, a window dragged out of
    maximized still counted as it, and had no edges to resize by.)"""

    def __init__(self, window):
        super().__init__(window)
        window.installEventFilter(self)

    def eventFilter(self, window, event):
        if event.type() == QEvent.Type.WindowStateChange:
            lay_out(window)
        return False


def lay_out(window):
    """The edges (and its own buttons) where the window's are now: on every resize, and as it's shown."""
    if getattr(window, "_own_frame", None) is None:
        return
    for edge in window._edges:
        edge.place()
    if window._own_lights is not None:
        window._own_lights.place(frames(window))
        window._own_lights.setVisible(not window.isFullScreen())
        window._own_lights.raise_()


def frames(widget) -> list[tuple[float, float, float, float]]:
    window = widget.window()
    at = getattr(window, "_own_frame", None)
    if at is None or window.isFullScreen():
        return []
    return [(HOME[0] + at[0] + i * APART, HOME[1] + at[1], SIZE, SIZE) for i in range(3)]


def lights(widget) -> tuple[float, float] | None:
    found = frames(widget)
    return (found[-1][0] + SIZE, found[-1][1] + SIZE / 2) if found else None


def shift(widget, dx, dy) -> bool:
    if getattr(widget.window(), "_own_frame", None) is None:
        return False
    widget.window()._own_frame = (dx, dy)
    return True


def button(widget, action) -> bool:
    window = widget.window()
    if action == "close":
        window.close()
    elif action == "minimize":
        window.showMinimized()
    else:  # (a Mac's green button is full screen: here it's the desktop's Maximize)
        window.showNormal() if window.isMaximized() else window.showMaximized()
    return True


def rounded(window) -> bool:
    return getattr(window, "_own_frame", None) is not None and not (window.isMaximized() or window.isFullScreen())


def clip(painter, widget):
    """Paint `widget`, which fills its window, only inside the window's rounded corners."""
    if rounded(widget.window()):
        painter.setRenderHint(painter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(widget.rect()), RADIUS, RADIUS)
        painter.setClipPath(path)


def outline(painter, widget):
    """A hairline round it: with no shadow, a window over another of the same color had no edge."""
    if rounded(widget.window()):
        painter.setClipping(False)
        painter.setPen(QPen(QColor(128, 128, 128, 90), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(widget.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)


class Rim(QWidget):
    """The round corners of a Moon or the mini player, which have no frame at all, and an edge just inside them. The
    window is cut to that shape: what's in one is often a page, which nothing drawn over it can take a corner off."""

    def __init__(self, window, radius, border):
        super().__init__(window)
        self.radius, self.border = radius, border
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        window.installEventFilter(self)
        self.place()

    def place(self):
        window, all_of = self.parentWidget(), self.parentWidget().rect()
        shape = QBitmap(all_of.size())
        shape.clear()
        p = QPainter(shape)
        p.setBrush(Qt.GlobalColor.color1)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(all_of, self.radius, self.radius)
        p.end()
        window.setMask(shape)
        self.setGeometry(all_of)
        corner = int(self.radius)
        middle = QRegion(all_of.adjusted(corner, 2, -corner, -2)) | QRegion(all_of.adjusted(2, corner, -2, -corner))
        self.setMask(QRegion(all_of) - middle)  # (only its edge: a page under all of it would be drawn slower)
        self.show()
        self.raise_()

    def eventFilter(self, window, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show) and window is self.parentWidget():
            self.place()
        return False

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor.fromRgbF(1, 1, 1, self.border), 1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.radius, self.radius)


def round_card(window, radius, border) -> bool:
    """macos.round_window's, here."""
    if getattr(window, "_rim", None) is None:
        window._rim = Rim(window, radius, border)
    return True


# --- Moving it -------------------------------------------------------------------------------------------

def press(window, event):
    """A press on the window's own background: it moves once dragged. (Moved from the press, as on a Mac, the desktop
    had the pointer from then on, and a double-click never came.)"""
    window._pressed_at = event.globalPosition() if event.button() == Qt.MouseButton.LeftButton else None


def drag(window, event):
    start = getattr(window, "_pressed_at", None)
    if start is not None and event.buttons() & Qt.MouseButton.LeftButton and \
            (event.globalPosition() - start).manhattanLength() > 4 and window.windowHandle():
        window._pressed_at = None
        window.windowHandle().startSystemMove()


class Held(QObject):
    """A button that fills a window's bar (a Little window's address): dragged, it moves the window; clicked, it's a
    button as ever."""

    def __init__(self, button):
        super().__init__(button)
        self.moving = False
        if HERE:
            button.installEventFilter(self)

    def eventFilter(self, button, event):
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            self.moving = False
            press(button.window(), event)
        elif kind == QEvent.Type.MouseMove and not self.moving and button.window()._pressed_at is not None:
            drag(button.window(), event)
            if button.window()._pressed_at is None:
                self.moving = True
                button.setDown(False)
        # (from then on it's the desktop's: passed on, the button took letting go for a click)
        return self.moving and kind in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease)


class Edge(QWidget):
    """One side of the window, to resize it by."""

    def __init__(self, window, side):
        super().__init__(window)
        self.side = side
        self.setMouseTracking(True)

    def place(self):
        window = self.window()
        if window.isMaximized() or window.isFullScreen() or window.minimumSize() == window.maximumSize():
            self.hide()
            return
        w, h, wide = window.width(), window.height(), THIN if window._own_lights is not None or hasattr(window, "_top") else EDGE
        self.setGeometry(*{Qt.Edge.LeftEdge: (0, 0, wide, h), Qt.Edge.RightEdge: (w - wide, 0, wide, h),
                           Qt.Edge.TopEdge: (0, 0, w, wide), Qt.Edge.BottomEdge: (0, h - wide, w, wide)}[self.side])
        self.show()
        self.raise_()

    def edges(self, pos: QPointF):
        """The side here, and the one it meets near a corner."""
        found = self.side
        if self.side in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
            found |= Qt.Edge.TopEdge if pos.y() < CORNER else \
                Qt.Edge.BottomEdge if pos.y() > self.height() - CORNER else self.side
        else:
            found |= Qt.Edge.LeftEdge if pos.x() < CORNER else \
                Qt.Edge.RightEdge if pos.x() > self.width() - CORNER else self.side
        return found

    def cursor_for(self, edges):
        left, right = bool(edges & Qt.Edge.LeftEdge), bool(edges & Qt.Edge.RightEdge)
        top, bottom = bool(edges & Qt.Edge.TopEdge), bool(edges & Qt.Edge.BottomEdge)
        if (left or right) and (top or bottom):
            return Qt.CursorShape.SizeFDiagCursor if left == top else Qt.CursorShape.SizeBDiagCursor
        return Qt.CursorShape.SizeHorCursor if left or right else Qt.CursorShape.SizeVerCursor

    def mouseMoveEvent(self, event):
        self.setCursor(self.cursor_for(self.edges(event.position())))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.window().windowHandle():
            self.window().windowHandle().startSystemResize(self.edges(event.position()))


# --- The menus ---------------------------------------------------------------------------------------------

class NoBar(QMenuBar):
    """The menu bar, taking up no room: there (not hidden, or its shortcuts would stop working), with nothing to see."""

    def sizeHint(self):
        return super().sizeHint() * 0

    minimumSizeHint = sizeHint

    def heightForWidth(self, _width):
        return 0


def menus(window) -> QMenu:
    """File, Edit, View and the rest, as one menu."""
    menu = window._menu()
    for item in window.menuBar().actions():
        if item.menu() is not None and item.isVisible():
            round_off(item.menu())
            menu.addMenu(item.menu())
    return menu


def round_off(menu):
    """A menu of the menu bar's, and those inside it, with round corners like the right-click ones: once."""
    from .page_menu import rounded as see_through
    if not menu.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground):
        see_through(menu)
    for item in menu.actions():
        if item.menu() is not None:
            round_off(item.menu())


def open_menus(window, button=None):
    """Up from the button (at the bottom of the sidebar), or, by its key with the sidebar away, at the window's corner."""
    from PyQt6.QtCore import QPoint
    menu = menus(window)
    menu.aboutToHide.connect(menu.deleteLater)
    if button is not None and button.isVisible():
        menu.popup(button.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 4)))
    else:
        menu.popup(window.mapToGlobal(QPoint(12, 40)))
    return menu

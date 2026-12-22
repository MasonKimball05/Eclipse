# The sidebar's resize edge where it looks like it is: on the page's edge. The splitter between them
# only takes hold in the gap beside the page, so the edge you can see (the page's rounded side) wasn't
# grabbable and the spot that was sat just to one side of it. This strip straddles that edge, over the
# gap and a few points onto the page, as in Arc: drag it to resize, double-click to reset. (Only with the
# sidebar on the left: on the right, the page's edge is its scrollbar, which keeps every point it has.)
#
# Out over the page (the hidden one, or the collapsed one spread out: floating_sidebar.py), it has the same edge, along
# the side of it that's over the page.

from PyQt6.QtCore import QEvent, QPoint, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QWidget

from .sidebar_common import SIDEBAR_MAX, SIDEBAR_MIN

ONTO_PAGE = 5  # points of the page's own edge that also take hold
INTO_CARD, OFF_CARD = 3, 7  # (floating: this much inside its edge, where it has nothing, and this much outside)


class SidebarEdge(QWidget):
    def __init__(self, window):
        super().__init__(window.centralWidget())
        self.window_ = window
        self.setObjectName("SidebarEdge")
        self.setCursor(Qt.CursorShape.SplitHCursor)
        self.setToolTip("Drag to resize the sidebar · double-click to reset")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self._drag = None  # (where the pointer started, the sidebar's width then) while dragging
        self.hide()
        window.content.installEventFilter(self)  # (it follows the page's edge wherever that goes)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show, QEvent.Type.Hide):
            QTimer.singleShot(0, self.place)  # (once the layout's settled)
        return False

    @property
    def dragging(self) -> bool:
        return self._drag is not None

    def _floating(self):
        """What has it out over the page, all the way out: the hidden sidebar, or the spread-out one."""
        w = self.window_
        out, spread = getattr(w, "floating_sidebar", None), getattr(w, "spread_sidebar", None)
        if out is not None and out.at_rest:
            return out
        return spread if spread is not None and spread.active else None

    def _place_floating(self):
        w = self.window_
        card = w.sidebar.geometry()
        left = card.left() - OFF_CARD if w.sidebar_on_right else card.right() + 1 - INTO_CARD
        self.setGeometry(left, card.y(), INTO_CARD + OFF_CARD, card.height())
        self.show()
        self.raise_()
        self._under_overlays()

    def _under_overlays(self):
        w = self.window_
        for overlay in (w.peek, w.command_bar, w.tab_switcher):  # (never over something that's opened over it all)
            if overlay.isVisible():
                overlay.raise_()

    def place(self):
        w = self.window_
        if w.isVisible() and not getattr(w, "_fullscreen", False) and self._floating() is not None:
            self._place_floating()
            return
        sidebar, page = w.sidebar, w.content
        # (nor the collapsed strip's: it can't be resized, and the edge showed a resize pointer and bar that did nothing)
        docked = (not sidebar.isHidden() and sidebar.property("floating") is not True and not sidebar.compact
                  and not getattr(w, "_fullscreen", False) and sidebar.parentWidget() is w.splitter)
        if not docked or not w.isVisible():
            self.hide()
            return
        root = w.centralWidget()
        handle = w.splitter.handle(1)
        gap = handle.mapTo(root, QPoint(0, 0))
        top = page.mapTo(root, QPoint(0, 0)).y()
        if w.sidebar_on_right:
            left, right = gap.x(), gap.x() + handle.width()
        else:
            left, right = gap.x(), gap.x() + handle.width() + ONTO_PAGE
        self.setGeometry(left, top, right - left, page.height())
        self.show()
        self.raise_()
        self._under_overlays()

    # --- Dragging ----------------------------------------------------------------------------------

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = (event.globalPosition().x(), self.window_.sidebar.width())
            self.update()

    def mouseMoveEvent(self, event):
        if self._drag is None:
            return
        start, width = self._drag
        moved = event.globalPosition().x() - start
        wanted = width - moved if self.window_.sidebar_on_right else width + moved
        self._resize(round(min(max(wanted, SIDEBAR_MIN), SIDEBAR_MAX)))
        self.place()
        if self._floating() is not None:
            return
        if self.window_.sidebar_on_right:
            self.window_.place_traffic_lights()  # (they ride on the sidebar's left edge, which is moving)

    def mouseReleaseEvent(self, event):
        if self._drag is not None:
            self._drag = None
            if self._floating() is not None:
                self.window_.store.schedule_save()
                self.update()
                return
            self.window_._on_splitter_moved()  # (remembered, and everything that follows the edge moves)
            self.update()

    def mouseDoubleClickEvent(self, event):
        from .window_layout import SIDEBAR_WIDTH
        self._drag = None
        if self._floating() is not None:
            self._resize(SIDEBAR_WIDTH)
            self.window_.store.schedule_save()
        else:
            self.window_.reset_sidebar_width()
        self.place()

    def _resize(self, width):
        w, floating = self.window_, self._floating()
        if floating is None:
            w._set_sidebar_size(width)
            return
        # (as wide when it's docked, too; never wider than the window has room for)
        w.store.settings["sidebar_width"] = max(SIDEBAR_MIN, min(width, w.centralWidget().width() - 24))
        floating.place()

    # --- Looks -------------------------------------------------------------------------------------

    def event(self, event):
        if event.type() in (event.Type.HoverEnter, event.Type.HoverLeave):
            self.update()
        return super().event(event)

    def paintEvent(self, event):
        """While pointed at or dragged, a slim bar down the middle of the gap (as the splitter's own did)."""
        if self._drag is None and not self.underMouse():
            return
        handle = self.window_.splitter.handle(1)
        if self._floating() is not None:
            middle = OFF_CARD - 3 if self.window_.sidebar_on_right else INTO_CARD + 3
        else:
            middle = handle.mapTo(self, QPoint(handle.width() // 2, 0)).x()
        color = QColor(self.window_.theme.text)
        color.setAlphaF(0.10 if self._drag is None else 0.16)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(middle - 2, 12, 4, max(self.height() - 24, 0)), 2, 2)
        p.end()

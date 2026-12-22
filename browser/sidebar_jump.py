# The tab you're on, scrolled out of sight in the sidebar: a pill at that edge of the list points to it, as Dia's
# does. Clicked, the list goes to it; clicked again, back to where you'd scrolled. (The native sidebar's own is
# SpaceList's jumpPill, in native/Sources/SidebarBody.swift.)

from PyQt6 import sip
from PyQt6.QtCore import QPoint, QSize, Qt, QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QToolButton

from .sidebar_common import compact

EDGE = 10  # (how near the edge a row may be and still be in sight)


class JumpPill(QToolButton):
    def __init__(self, sidebar, scroll, fade_height):
        super().__init__(scroll)
        self.sidebar, self.scroll, self.fade_height = sidebar, scroll, fade_height
        self.setObjectName("JumpPill")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.jumped_from = None  # (where the list was before going to the tab)
        self.arrived = False
        self.edge = 0
        self.clicked.connect(self.jump)
        scroll.verticalScrollBar().valueChanged.connect(self.place)
        self.hide()

    def _row(self):
        current = self.sidebar.browser.current_tab
        if current is None:
            return None
        return next((r for r in self.sidebar.pinned.rows + self.sidebar.today.rows
                     if r.tab is current and not sip.isdeleted(r) and r.isVisibleTo(self.sidebar)), None)

    def _edge(self, row) -> int:
        """-1: the row's above what's in sight; 1, below (under the list's fade counts); 0, in sight."""
        viewport = self.scroll.viewport()
        top = row.mapTo(viewport, QPoint(0, 0)).y()
        if top + row.height() < EDGE:
            return -1
        if top > viewport.height() - self.fade_height - EDGE:
            return 1
        return 0

    def tab_changed(self):
        self.jumped_from, self.arrived = None, False
        QTimer.singleShot(0, self.place)  # (once the list has scrolled to it, if it does)

    def place(self, *_):
        row = None if compact(self.sidebar.browser) else self._row()
        self.edge = self._edge(row) if row is not None else 0
        if self.jumped_from is not None:
            if self.edge == 0:
                self.arrived = True
            elif self.arrived:  # (scrolled away by hand after going there: it points to the tab again)
                self.jumped_from, self.arrived = None, False
        back = self.edge == 0 and self.jumped_from is not None and self.arrived
        if row is None or (self.edge == 0 and not back):
            self.hide()
            return
        from .sidebar_common import _row_icon
        arrow = "ph.arrow-u-up-left" if back else "ph.arrow-up" if self.edge < 0 else "ph.arrow-down"
        self.setIcon(_pair(row, _row_icon(arrow, self.sidebar.browser.theme.text)))
        self.setToolTip("Back to where you were" if back else f"Go to the tab you're on: {row.tab.label}")
        self.setIconSize(QSize(34, 14))
        self.resize(54, 26)
        viewport = self.scroll.viewport()
        y = 4 if self.edge < 0 else viewport.height() - self.height() - self.fade_height - 2
        self.move((viewport.width() - self.width()) // 2, max(0, y))
        self.show()
        self.raise_()

    def jump(self):
        bar = self.scroll.verticalScrollBar()
        row = self._row()
        if self.edge == 0 and self.jumped_from is not None:
            target, self.jumped_from, self.arrived = self.jumped_from, None, False
        elif row is not None:
            self.jumped_from, self.arrived = bar.value(), False
            middle = row.mapTo(self.scroll.widget(), QPoint(0, row.height() // 2)).y()
            target = middle - self.scroll.viewport().height() // 2
        else:
            return
        from . import motion
        target = max(bar.minimum(), min(bar.maximum(), target))
        if motion.reduced():
            bar.setValue(target)
        else:
            motion.animate(bar, bar.value(), target, lambda v: bar.setValue(round(v)), 250)


def _pair(row, arrow: QIcon) -> QIcon:
    """The tab's icon and the arrow, side by side, as one picture."""
    from PyQt6.QtGui import QPainter, QPixmap
    ratio = row.devicePixelRatioF()
    picture = QPixmap(round(34 * ratio), round(14 * ratio))
    picture.setDevicePixelRatio(ratio)
    picture.fill(Qt.GlobalColor.transparent)
    p = QPainter(picture)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    icon = getattr(row, "icon_picture", None)
    if icon is not None and not icon.isNull():
        p.drawPixmap(0, 0, 14, 14, icon)
    p.drawPixmap(20, 1, arrow.pixmap(QSize(12, 12), ratio))
    p.end()
    return QIcon(picture)

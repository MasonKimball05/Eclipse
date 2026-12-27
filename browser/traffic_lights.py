# The traffic lights, Arc's way: they belong to the sidebar. They're there while it is (on the right
# too: they move over into it), gone while it's hidden, and come out with it when it slides out over
# the page. They stay gray until the pointer comes near them, then light up in their colors.
#
# They're drawn by Eclipse, as Arc draws its own: macOS's buttons stay where they are (moved with the sidebar,
# so everything that lines up with them still can) but hidden, and three circles of ours sit exactly on top.
# Dimming macOS's own buttons had them jump: while their brightness changed, macOS drew them a few points up
# and to the left. Ours dim and light up by being painted again, so nothing moves. Clicking one does what the
# button does, through macOS (a close as from the red button: Eclipse keeps running if it's set to). In full
# screen, macOS's own show (they're in its menu bar there) and ours don't.
#
# Whether the pointer's near is checked a few times a second while they're showing.

from PyQt6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QCursor, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from . import linux_frame, macos

DROP = 5  # points lower than macOS puts them (with the sidebar's top row, centered on them): about as far from the
          # top as the bottom bar's buttons are from the bottom (23), where macOS's 16 left the top row looking jammed
          # against it (7, all the way, felt like too much)
GRAY = (0.30, 0.22)  # how strong their gray is until you point at them: in the window you're using, in one behind
REACH = 6    # points round the circles that already count as pointing at them
CHECK_MS = 80
KEEP_AFTER_MS = 250  # after they're placed, a look to see macOS hasn't laid them out again meanwhile
# macOS's own colors: (fill, edge, the symbol drawn on it as you point at them)
COLORS = [("#ff5f57", "#e14640", "#4d0000"), ("#febc2e", "#dfa023", "#995700"), ("#28c840", "#1dad2b", "#006500")]
ACTIONS = ["close", "minimize", "full_screen"]
NAMES = ["Close", "Minimize", "Maximize" if linux_frame.HERE else "Full Screen"]


class LightsOverlay(QWidget):
    """The three circles, over where macOS's hidden buttons are."""

    def __init__(self, window):
        super().__init__(window)
        self.window_ = window
        self.lit = False       # (the pointer's near)
        self.hover = False     # (the pointer's on them: their symbols show)
        self.pressed = None    # (the one held down)
        self.centers: list[QPointF] = []
        self.diameter = 14.0
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAccessibleName("Window controls")
        self.hide()

    def place(self, frames):
        """frames: macOS's buttons, (x, y, w, h) in the window."""
        if not frames:
            return
        area = QRectF()
        for x, y, w, h in frames:
            area = area.united(QRectF(x, y, w, h))
        self.setGeometry(area.toAlignedRect())
        origin = QPointF(self.x(), self.y())
        self.centers = [QPointF(x + w / 2, y + h / 2) - origin for x, y, w, h in frames]
        self.diameter = min(frames[0][2], frames[0][3])
        self.update()

    def which(self, pos) -> int | None:
        for i, center in enumerate(self.centers):
            if (QPointF(pos) - center).manhattanLength() <= self.diameter * 0.75:
                return i
        return None

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        active = self.window_.isActiveWindow()
        colored = self.hover or (active and self.lit)
        radius = self.diameter / 2 - 0.5
        if not colored:  # (gray till the pointer's near, as in a window in the background on macOS)
            gray = QColor(self.window_.theme.text if hasattr(self.window_, "theme") else QColor("#888"))
            gray.setAlphaF(GRAY[0] if active else GRAY[1])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(gray)
            for center in self.centers:
                painter.drawEllipse(center, radius, radius)
            return
        for i, center in enumerate(self.centers):
            fill, edge, mark = COLORS[i]
            color = QColor(fill).darker(115) if self.pressed == i else QColor(fill)
            painter.setPen(QPen(QColor(edge), 0.6))
            painter.setBrush(color)
            painter.drawEllipse(center, radius, radius)
            if self.hover:
                self._symbol(painter, i, center, radius, QColor(mark))

    @staticmethod
    def _symbol(painter, i, center, radius, color):
        size = radius * 0.4
        painter.setPen(QPen(color, 1.0, cap=Qt.PenCapStyle.RoundCap))
        if i == 0:  # ×
            painter.drawLine(center + QPointF(-size, -size), center + QPointF(size, size))
            painter.drawLine(center + QPointF(-size, size), center + QPointF(size, -size))
        elif i == 1:  # −
            painter.drawLine(center + QPointF(-size * 1.4, 0), center + QPointF(size * 1.4, 0))
        else:  # full screen: two little triangles pointing apart
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            s = size * 1.15
            for sign in (1, -1):
                tip = center + QPointF(-s * sign, -s * sign)
                painter.drawPolygon(tip, tip + QPointF(s * 1.2 * sign, 0), tip + QPointF(0, s * 1.2 * sign))

    def enterEvent(self, _event):
        self.hover = True
        self.update()

    def leaveEvent(self, _event):
        self.hover, self.pressed = False, None
        self.update()

    def mousePressEvent(self, event):
        self.pressed = self.which(event.position())
        self.update()

    def mouseReleaseEvent(self, event):
        pressed, self.pressed = self.pressed, None
        self.update()
        if pressed is not None and self.which(event.position()) == pressed:
            action = ACTIONS[pressed]
            if action == "full_screen" and event.modifiers() & Qt.KeyboardModifier.AltModifier:
                action = "zoom"  # (⌥-click: zoom, as macOS's own green button does)
            macos.window_button_action(self.window_, action)

    def mouseMoveEvent(self, event):
        index = self.which(event.position())
        self.setToolTip(NAMES[index] if index is not None else "")


class TrafficLights(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.showing = True
        self.offset = (0, 0)
        self._lit = None
        self.overlay = LightsOverlay(window)
        self.timer = QTimer(self, interval=CHECK_MS, timeout=self._check)
        # The window laid out again with another smallest size (Ask opening beside the page): macOS lays its title bar
        # out again too, and shows its own buttons, so there were two sets, one a little off the other
        self._laid_out = QTimer(self, singleShot=True, interval=0, timeout=self.keep)
        if not linux_frame.HERE:
            window.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.LayoutRequest and obj is self.window:
            self._laid_out.start()
        return False

    def _native(self) -> bool:
        """Full screen: macOS's own buttons, in its menu bar."""
        return self.window.isFullScreen() or getattr(self.window, "_fullscreen", False)

    def place(self, showing: bool, dx: float = 0, dy: float = 0):
        """Put them `dx` right and `dy` down from where macOS puts them (and DROP lower, but in full screen, where
        they're macOS's own in its menu bar), showing or not."""
        if not self._native():
            dy += DROP
        self.showing, self.offset = showing, (dx, dy)
        self._lit = self.near()
        native = self._native()
        # macOS's: hidden unless in full screen (and never dimmed: that's what had them jump), then moved
        macos.style_traffic_lights(self.window, not (showing and native))
        macos.shift_traffic_lights(self.window, dx, dy)
        QTimer.singleShot(0, lambda: self.offset == (dx, dy) and (macos.shift_traffic_lights(self.window, dx, dy),
                                                                   self._sync()))
        QTimer.singleShot(KEEP_AFTER_MS, self._settle)  # (macOS lays them out again as a window first shows, say)
        self._sync()
        self.activity()

    def _sync(self):
        """Ours, exactly over macOS's, showing when they should be."""
        overlay = self.overlay
        frames = macos.traffic_light_frames(self.window)
        overlay.place(frames)
        overlay.lit = bool(self._lit)
        shown = bool(frames) and self.showing and not self._native()
        if shown:
            overlay.show()
            overlay.raise_()  # (over the sidebar, as macOS's are)
        else:
            overlay.hide()
        overlay.update()

    def activity(self):
        """Watch for the pointer only while they're showing and the window is the one you're using."""
        if self.showing and self.window.isActiveWindow():
            self.timer.start()
        else:
            self.timer.stop()
            if self.showing and self._lit:  # (dim again, the pointer having gone elsewhere)
                self._lit = False
        self.overlay.lit = bool(self._lit)
        self.overlay.update()  # (gray in a window in the background, like macOS's)

    def keep(self):
        """Put them back where they belong if macOS has laid them out again (it does when the window's
        title changes, say): a no-op when they're where they should be. The sidebar's top row, centered on them,
        comes back with them. And hidden again, if it's shown them."""
        if not self._native() and macos.own_lights_showing(self.window):  # (left alone otherwise: see style_traffic_lights)
            macos.style_traffic_lights(self.window, True)
        if self.offset != (0, 0):
            before = macos.traffic_lights(self.window)
            macos.shift_traffic_lights(self.window, *self.offset)
            sidebar, floating = getattr(self.window, "sidebar", None), getattr(self.window, "floating_sidebar", None)
            if macos.traffic_lights(self.window) != before and sidebar is not None and \
                    not (floating is not None and floating.active):
                sidebar.align_with_traffic_lights()
        if self.overlay.isVisible():
            self.overlay.place(macos.traffic_light_frames(self.window))

    def _settle(self):
        """A moment after they're placed: still there, and the sidebar's row on their line (it may have been lined up
        with where they were before)."""
        self.keep()
        sidebar, floating = getattr(self.window, "sidebar", None), getattr(self.window, "floating_sidebar", None)
        if self.showing and sidebar is not None and not sidebar.isHidden() and \
                not (floating is not None and floating.active):
            sidebar.align_with_traffic_lights()

    def zone(self) -> QRect | None:
        """Where the circles are in the window, give or take REACH."""
        frames = macos.traffic_light_frames(self.window)
        if not frames:
            return None
        area = QRectF()
        for x, y, w, h in frames:
            area = area.united(QRectF(x, y, w, h))
        return area.toAlignedRect().adjusted(-REACH, -REACH, REACH, REACH)

    def near(self) -> bool:
        zone = self.zone()
        return zone is not None and self.window.isActiveWindow() and \
            zone.contains(self.window.mapFromGlobal(QCursor.pos()))

    def _check(self):
        self.keep()
        lit = self.near()
        if lit != self._lit and self.showing:
            self._lit = lit
            self.overlay.lit = lit
            self.overlay.update()

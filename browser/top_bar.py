# The top bar, as Dia has it (Settings → General → Top bar, off unless turned on): one slim bar across the top of
# the window holding the window's buttons, the sidebar's toggle, back, forward and reload, and the address, with a
# "+ Add" button for a new tab at its end if you'd like one. The sidebar keeps the rest (Favorites, Spaces, tabs).
#
# The address isn't made again: the sidebar's own pill, with all it holds (the shield, extensions, the DEV chip…),
# moves up into the bar and back down when it's turned off. Back, forward and reload are the bar's own buttons,
# enabled as the sidebar's are.
#
# The other two of Dia's touches in the same card work with or without the bar, and live where they act: the
# address as "site / page title" (sidebar.py, ADDRESS_TITLE) and every extension's icon shown (ext/ui.py).

import sys

from PyQt6.QtCore import QEvent, QObject, QTimer, Qt
from PyQt6.QtWidgets import (QHBoxLayout, QPushButton, QSizePolicy, QSpacerItem, QToolButton, QVBoxLayout,
                             QWidget)

from . import macos
from .address_pill import PLAIN_SETTING
from .features import Feature
from .sidebar_common import IconButton
from .theme import rgba

SETTING = "top_bar"
ADD_SETTING = "top_bar_add"
HEIGHT = 40
LIGHTS_ROOM = 78  # (off macOS, or before the window's there to ask: room for the traffic lights)


class TopBar(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.setObjectName("TopBar")
        self.setFixedHeight(HEIGHT)
        row = self.row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 10, 0)
        row.setSpacing(4)
        self.lights = QSpacerItem(LIGHTS_ROOM if sys.platform == "darwin" else 8, 0, QSizePolicy.Policy.Fixed)
        row.addItem(self.lights)
        self.toggle_btn = IconButton("msc.layout-sidebar-left", "Toggle Sidebar (⌘S)")
        self.back_btn = IconButton("ph.arrow-left", "Back (⌘[)", icon_size=19)
        self.forward_btn = IconButton("ph.arrow-right", "Forward (⌘])", icon_size=19)
        self.reload_btn = IconButton("ph.arrow-clockwise", "Reload (⌘R)")
        self.toggle_btn.clicked.connect(window.toggle_sidebar)
        self.back_btn.clicked.connect(window.go_back)
        self.forward_btn.clicked.connect(window.go_forward)
        self.reload_btn.clicked.connect(window.reload)
        for button, forward in ((self.back_btn, False), (self.forward_btn, True)):
            menu = window._menu(button)  # (held down or right-clicked: the pages back, as the sidebar's)
            menu.aboutToShow.connect(lambda m=menu, f=forward: window.fill_history_menu(m, f))
            button.setMenu(menu)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.DelayedPopup)
            button.setStyleSheet("QToolButton::menu-indicator { image: none; width: 0; }")
            button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            button.customContextMenuRequested.connect(lambda _pos, b=button: b.showMenu())
        for button in (self.toggle_btn, self.back_btn, self.forward_btn, self.reload_btn):
            row.addWidget(button)
        row.addSpacing(8)
        self.address_at = row.count()  # (where the address goes)
        self.add_btn = QPushButton("+  Add")
        self.add_btn.setObjectName("TopBarAdd")
        self.add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_btn.setToolTip("New Tab (⌘T)")
        self.add_btn.clicked.connect(lambda: window.open_command_bar("new"))
        row.addSpacing(6)
        row.addWidget(self.add_btn)
        self.hide()

    def theme_changed(self):
        color = self.window_.theme.text
        for button in (self.toggle_btn, self.back_btn, self.forward_btn, self.reload_btn):
            button.set_color(color)
        self.add_btn.setStyleSheet(
            f"QPushButton#TopBarAdd {{ background: {rgba(color, 0.10)}; border: none; "
            f"border-radius: 13px; padding: 5px 14px; font-weight: 600; }}"
            f"QPushButton#TopBarAdd:hover {{ background: {rgba(color, 0.17)}; }}")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self.window_.sidebar.fit_pill)  # (once it's laid out: the address has more room, or less)

    def align(self):
        """Its buttons on the traffic lights' line, just after them (as the sidebar's row is)."""
        if self.window_.isFullScreen():  # (they're in macOS's menu bar: no room left for them)
            self.lights.changeSize(8, 0, QSizePolicy.Policy.Fixed)
            self.row.setContentsMargins(0, 0, self.row.contentsMargins().right(), 0)
            self.row.invalidate()
            return
        lights = macos.traffic_lights(self) if self.isVisible() else None
        if lights is None:
            return
        right, center = lights
        top = self.mapTo(self.window(), self.rect().topLeft()).y()
        size = self.toggle_btn.height()
        margins = self.row.contentsMargins()
        self.row.setContentsMargins(margins.left(), max(round(center - top - size / 2), 0), margins.right(), 0)
        self.lights.changeSize(max(round(right + 10), 0), 0, QSizePolicy.Policy.Fixed)
        self.row.invalidate()


class _SameEnabled(QObject):
    """The bar's back and forward, enabled when the sidebar's are (the window keeps those up to date)."""

    def __init__(self, pairs, parent):
        super().__init__(parent)
        self.pairs = pairs
        for source, _ in pairs:
            source.installEventFilter(self)
        self.sync()

    def sync(self):
        for source, mirror in self.pairs:
            mirror.setEnabled(source.isEnabled())

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.EnabledChange:
            self.sync()
        return False


class TopBarFeature(Feature):
    name = "top_bar"

    def __init__(self, window):
        super().__init__(window)
        self.bar = None
        self.on = False

    def ready(self):
        window = self.window
        self.bar = TopBar(window)
        # Above the sidebar and the page: the window's root holds the splitter; a column takes its place, the bar
        # over the splitter
        root = window.centralWidget().layout()
        column = QWidget()
        column.setObjectName("TopBarColumn")
        stack = QVBoxLayout(column)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(0)
        root.removeWidget(window.splitter)
        stack.addWidget(self.bar)
        stack.addWidget(window.splitter, 1)
        root.addWidget(column)
        sidebar = window.sidebar
        self._enabled = _SameEnabled([(sidebar.back_btn, self.bar.back_btn),
                                      (sidebar.forward_btn, self.bar.forward_btn)], self.bar)
        self.bar.theme_changed()
        self.setting_changed()

    def theme_changed(self):
        if self.bar is not None:
            self.bar.theme_changed()

    def setting_changed(self):
        """Turned on or off (or its Add button), in Settings: the address goes up into the bar, or back."""
        window, sidebar, bar = self.window, self.window.sidebar, self.bar
        if bar is None:
            return
        on = bool(window.store.settings.get(SETTING, False))
        bar.add_btn.setVisible(bool(window.store.settings.get(ADD_SETTING, False)))
        plain = on and bool(window.store.settings.get(PLAIN_SETTING, True))
        if plain != sidebar.url_pill.plain:
            sidebar.url_pill.set_plain(plain)
            QTimer.singleShot(0, sidebar.update_nav)  # (its shield, and what room there is)
        if on == self.on:
            return
        self.on = on
        window.top_bar_on = on  # (the traffic lights, the sidebar's top row: see window_layout and sidebar)
        pill = sidebar.url_pill
        if on:
            self._pill_place = sidebar.layout().indexOf(pill)
            sidebar.layout().removeWidget(pill)
            bar.row.insertWidget(bar.address_at, pill, 1)
            pill.setVisible(True)
        else:
            bar.row.removeWidget(pill)
            sidebar.layout().insertWidget(getattr(self, "_pill_place", 1), pill)
        self.fit_fullscreen()
        sidebar.top_bar_changed(on)
        self._enabled.sync()
        window._update_content_margins()  # (and the traffic lights)
        if window.floating_sidebar.state is not None:
            window.floating_sidebar.place()  # (out over the page: under the bar, or back up)
        QTimer.singleShot(0, bar.align)
        QTimer.singleShot(0, sidebar.fit_pill)

    def fit_fullscreen(self):
        """There while it's on, but not over a video filling the screen."""
        if self.bar is not None:
            self.bar.setVisible(self.on and not self.window._fullscreen)

    def lights_placed(self):
        if self.bar is not None and self.on:
            QTimer.singleShot(0, self.bar.align)


FEATURE = TopBarFeature

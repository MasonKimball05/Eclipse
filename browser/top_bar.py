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

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, QTimer, Qt
from PyQt6.QtGui import QColor, QPainterPath, QRegion
from PyQt6.QtWidgets import (QHBoxLayout, QPushButton, QSizePolicy, QSpacerItem, QToolButton, QVBoxLayout,
                             QWidget)

from . import linux_frame, macos, motion
from .address_pill import PLAIN_SETTING
from .features import Feature
from .floating_sidebar import MARGIN as FLOATING_MARGIN
from .sidebar_common import COMPACT_WIDTH, SIDEBAR_ICON, IconButton, TipButton
from .theme import rgba
from .window_layout import SIDEBAR_WIDTH

SETTING = "top_bar"
ADD_SETTING = "top_bar_add"
HEIGHT = 40
PANEL_TOP, PANEL_RADIUS, PANEL_PAD = 4, 10, 6  # the page's part of the bar: see TopBarFeature.panel
AFTER = 10  # (between the sidebar's last button up here and the page's part)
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
        self.lights = QSpacerItem(LIGHTS_ROOM if linux_frame.IN_SIDEBAR else 8, 0, QSizePolicy.Policy.Fixed)
        row.addItem(self.lights)
        self.toggle_btn = IconButton(SIDEBAR_ICON, "Toggle Sidebar (⌘S)", icon_size=17)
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
        row.addWidget(self.toggle_btn)  # (and the Space's name after it: space_name.py)
        self.before = QSpacerItem(0, 0, QSizePolicy.Policy.Fixed)  # (to where the page's part begins)
        row.addItem(self.before)
        self.after = QSpacerItem(0, 0, QSizePolicy.Policy.Fixed)  # (after the sidebar's buttons there: space_name.py)
        for button in (self.back_btn, self.forward_btn, self.reload_btn):
            row.addWidget(button)
        row.addSpacing(8)
        self.address_at = row.count()  # (where the address goes)
        self.add_btn = TipButton("+  Add")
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
            f"QPushButton#TopBarAdd {{ background: {rgba(color, 0.10)}; color: {rgba(color)}; border: none; "
            f"border-radius: 13px; padding: 5px 14px; font-weight: 600; }}"
            f"QPushButton#TopBarAdd:hover {{ background: {rgba(color, 0.17)}; }}")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self.window_.sidebar.fit_pill)  # (once it's laid out: the address has more room, or less)

    def event(self, event):
        if event.type() == QEvent.Type.LayoutRequest:  # (the Space's name came, went or changed)
            QTimer.singleShot(0, self.window_.feature("top_bar").place_panel)
        return super().event(event)

    def names_end(self, named=True, buttons=False) -> int:
        """Where the sidebar's part of it ends at the least: after its button, (`named`) the Space's name and (`buttons`)
        the start page's and extensions'."""
        x = self.row.contentsMargins().left() + self.lights.sizeHint().width()
        name = self.name()
        for widget in (self.toggle_btn, name if named else None):
            if widget is not None:
                x += widget.width() + self.row.spacing()
        names = self.window_.feature("space_name")
        if buttons and names is not None and (wide := names.buttons_width()):
            x += wide + AFTER
        return x

    def name(self):
        """The Space's name in it (hidden or not), or None if it doesn't go here."""
        names = self.window_.feature("space_name")
        return names.in_bar if names is not None and names.in_bar is not None and names.there else None

    def align(self):
        """Its buttons on the traffic lights' line, just after them (as the sidebar's row is)."""
        if self.window_.isFullScreen():  # (they're in macOS's menu bar: no room left for them)
            self.lights.changeSize(8, 0, QSizePolicy.Policy.Fixed)
            self.row.setContentsMargins(0, 0, self.row.contentsMargins().right(), 0)
            self.row.invalidate()
            self.fit_names()
            return
        lights = macos.traffic_lights(self) if self.isVisible() else None
        if lights is None:
            return
        right, center = lights
        top = self.mapTo(self.window(), self.rect().topLeft()).y()
        margins, off = self.row.contentsMargins(), round(2 * (center - top) - self.height())
        # (the row's middle on theirs: what's above it less what's below)
        self.row.setContentsMargins(margins.left(), max(off, 0), margins.right(), max(-off, 0))
        self.lights.changeSize(max(round(right + 10), 0), 0, QSizePolicy.Policy.Fixed)
        self.row.invalidate()
        self.fit_names()  # (what's before the page's part is wider, or narrower)

    def fit_names(self):
        if (names := self.window_.feature("space_name")) is not None:
            names.update()
        self.window_.feature("top_bar").place_panel()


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


class _Moved(QObject):
    """The page's area moved or changed size: the bar's part over it goes with it."""

    def __init__(self, feature):
        super().__init__(feature.window)
        self.feature = feature

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            self.feature.place_panel()
        return False


class TopBarFeature(Feature):
    LIGHTS_IN = (5, 3)  # the traffic lights, in from where macOS has them: inside the hidden sidebar's card when it's out
    name = "top_bar"

    def __init__(self, window):
        super().__init__(window)
        self.bar = None
        self.on = False
        self._watch = _Moved(self)
        self._sliding = None  # (as reach() has it, while the docked sidebar slides)
        self._whole = (FLOATING_MARGIN, FLOATING_MARGIN)

    # --- Where the sidebar ends (as Dia shows it) -----------------------------------------------------------
    # The page's part of the bar, over the page, is a shade of its own from where the sidebar ends, joined to the page
    # under it. It's painted on the window's background (theme.ThemedBackground, and the page's rounded corners over
    # it). With the sidebar hidden there's no part of it to show: the bar's all the page's, and the Space's name goes
    # too. As the sidebar slides in or out (docked, or over the page) its part of the bar goes with its edge.

    def slid(self, at):
        """The docked sidebar's this far in (0 to 1) as it slides; None, it's done."""
        self._sliding = at
        self.place_panel()

    def slide_away(self):
        """The docked sidebar's been hidden, and is sliding out (window_layout.toggle_sidebar)."""
        if self.bar is not None and not self.bar.isHidden():
            self.slid(1.0)
            motion.animate(self.bar, 1.0, 0.0, self.slid, motion.NORMAL, lambda: self.slid(None))

    def reach(self) -> float:
        """How much of the sidebar's part of the bar there is: 0, it's hidden, to 1."""
        out, sidebar = self.window.floating_sidebar, self.window.sidebar
        if out.active:
            card, wide = out.card(), self.window.centralWidget().width()
            shown = wide - card.left() if self.window.sidebar_on_right else card.right() + 1
            return min(max(shown / (card.width() + FLOATING_MARGIN), 0.0), 1.0)
        if self._sliding is not None:
            return self._sliding
        return 0.0 if sidebar.isHidden() else 1.0

    def panel(self) -> QRect | None:
        """The page's part, in the window; None with the bar off."""
        window, bar = self.window, self.bar
        if bar is None or bar.isHidden():
            return None
        root, wrap, sidebar = window.centralWidget(), window.content_wrap, window.sidebar
        margins, corner = window.content_layout.contentsMargins(), wrap.mapTo(window.centralWidget(), QPoint(0, 0))
        left, right = corner.x() + margins.left(), corner.x() + wrap.width() - margins.right()
        reach = self.reach()
        if sidebar.isHidden() or window.floating_sidebar.active:
            self._whole = (left, root.width() - right)  # (its ends with no sidebar, in from the window's)
            width = COMPACT_WIDTH if sidebar.compact else window.store.settings.get("sidebar_width", SIDEBAR_WIDTH)
            width += FLOATING_MARGIN  # (its edge where the sidebar has its own, out over the page)
            if window.sidebar_on_right:
                right = root.width() - width
            else:
                left = width
        if window.sidebar_on_right:
            right += round((root.width() - self._whole[1] - right) * (1 - reach))
        else:
            left = max(left, bar.names_end() - PANEL_PAD)
            left += round((self._whole[0] - left) * (1 - reach))
        return QRect(left, PANEL_TOP, max(right - left, 0), corner.y() + margins.top() + PANEL_RADIUS - PANEL_TOP)

    def place_panel(self):
        """The bar's buttons and address inside the page's part, wherever that is now."""
        window, bar = self.window, self.bar
        if bar is None or sip.isdeleted(bar):
            return
        if (downloads := window.feature("downloads_button")) is not None:
            downloads.place()  # (its ring's here while the sidebar's hidden)
        panel = self.panel()
        if panel is not None:
            right, at = window.sidebar_on_right, panel.left() + PANEL_PAD
            named = right or at >= bar.names_end()
            buttons = named and (self.reach() > 0 if right else at >= bar.names_end(True, True))
            if (names := window.feature("space_name")) is not None:
                names.make_room(named, buttons)
                after = AFTER if buttons and names.buttons_width() else 0
                if after != bar.after.sizeHint().width():
                    bar.after.changeSize(after, 0, QSizePolicy.Policy.Fixed)
                    bar.row.invalidate()
            gap = 0 if right else max(at - bar.names_end(named, buttons), 0)
            if gap != bar.before.sizeHint().width():
                bar.before.changeSize(gap, 0, QSizePolicy.Policy.Fixed)
                bar.row.invalidate()
                bar.row.activate()  # (now: left for later, the buttons stayed where the sidebar had been)
            margins, end = bar.row.contentsMargins(), max(window.centralWidget().width() - panel.right() - 1, 0)
            if margins.right() != end + PANEL_PAD:
                bar.row.setContentsMargins(margins.left(), margins.top(), end + PANEL_PAD, margins.bottom())
                bar.row.activate()
        if (panel, window.content.blank) != self._panel:
            self._panel = (panel, window.content.blank)
            root = window.centralWidget()
            root.update(0, 0, root.width(), bar.height() + 40)
            for corner in window.content.corners:
                corner.update()

    def paint_panel(self, p, theme, offset_x=0.0, offset_y=0.0, clip=None):
        """Its shade, over the window's own colors: darker in dark mode, as the page is lighter in light. `clip`: only
        there (a path in the painter's own place, `offset` from the window's)."""
        panel = self.panel()
        if panel is None:
            return
        out = self.window.floating_sidebar
        if out.lift > 0:  # (the sidebar's card beside it, all the way up: it goes on behind the card's round corner)
            card = out.card()
            if self.window.sidebar_on_right and card.left() <= panel.right() + 1:
                panel = panel.adjusted(0, 0, 2 * PANEL_RADIUS, 0)
            elif not self.window.sidebar_on_right and card.right() + 1 >= panel.left():
                panel = panel.adjusted(-2 * PANEL_RADIUS, 0, 0, 0)
        at, path, only = QRectF(panel).translated(-offset_x, -offset_y), QPainterPath(), QPainterPath()
        path.addRoundedRect(at.adjusted(0, 0, 0, PANEL_RADIUS), PANEL_RADIUS, PANEL_RADIUS)
        only.addRect(at)  # (square at the bottom, where the page's own round corners are over it)
        path = path.intersected(only)
        # Only round the page's top corners below the bar, not under the page: with no tab open it's see-through, and
        # the shade showed through its top as a darker strip
        content = self.window.content
        page = QPainterPath()
        page.addRoundedRect(QRectF(QRect(content.mapTo(self.window.centralWidget(), QPoint(0, 0)), content.size()))
                            .translated(-offset_x, -offset_y), PANEL_RADIUS, PANEL_RADIUS)
        path = path.subtracted(page)
        if clip is not None:
            path = path.intersected(clip)
        if content.blank:  # (as the empty page's own shade, theme.py's #ContentFrame[blank]: one surface)
            shade = QColor(0, 0, 0, 46) if theme.dark else QColor(255, 255, 255, 107)
        else:
            shade = QColor(0, 0, 0, 72) if theme.dark else QColor(255, 255, 255, 120)
        # Below the bar only over the page's own width, and on to the sidebar's side, behind its card's round corner:
        # beside the page on its other side (Ask, the web panel) its end cut through their titles. (A region rather than
        # one more path: with edges on top of each other, intersecting paths lost the bar's whole shade)
        round_page, all_of = page.boundingRect().toRect(), at.toAlignedRect()
        above = QRect(all_of.left(), all_of.top(), all_of.width(), max(round_page.top() - all_of.top(), 0))
        reach = 2 * PANEL_RADIUS
        beside = round_page.adjusted(0, 0, reach, 0) if self.window.sidebar_on_right else \
            round_page.adjusted(-reach, 0, 0, 0)
        p.save()
        p.setClipRegion(QRegion(above) | QRegion(beside), Qt.ClipOperation.IntersectClip)
        p.fillPath(path, shade)
        p.restore()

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
        self._panel = None
        window.content_wrap.installEventFilter(self._watch)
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
        QTimer.singleShot(0, self.place_panel)
        QTimer.singleShot(0, sidebar.fit_pill)

    def fit_fullscreen(self):
        """There while it's on, but not over a video filling the screen."""
        if self.bar is not None:
            self.bar.setVisible(self.on and not self.window._fullscreen)
            self.place_panel()

    def lights_placed(self):
        if self.bar is not None and self.on:
            QTimer.singleShot(0, self.bar.align)
            QTimer.singleShot(0, self.place_panel)


FEATURE = TopBarFeature

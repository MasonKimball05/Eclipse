# The window's layout: its theme, the sidebar's width and side (left or right), collapsed to icons or hidden, the
# sidebar floating over the page when hidden, and the macOS window buttons placed beside it.
# (A part of MainWindow, kept in a file of its own: window.py's MainWindow takes it in. Its methods use the
# window's own attributes as if they were written there.)

import sys

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, QTimer, Qt
from PyQt6.QtGui import QPainterPath
from PyQt6.QtWidgets import QApplication

from . import linux_frame, motion, native
from .floating_sidebar import PADDING
from .sidebar import COMPACT_WIDTH
from .theme import stylesheet, theme_for_space

MAC = sys.platform == "darwin"
SIDEBAR_WIDTH = 250  # default; drag the sidebar's edge to change it
MIN_SIZE = (640, 420)  # the window's smallest (wider while panels are open beside the page: _fit_minimum)
PAGE_GAP = 8  # between the window's edge and the page, with the sidebar hidden
COMPACT_SETTING = "sidebar_compact"  # (collapsed to its icons: Sidebar.set_compact)


class Layout:
    theme_preview = None  # a Space that isn't yet, to show the colors of

    def apply_theme(self):
        # (or the Space being made, its colors tried on the window: new_space.py)
        self.theme = theme_for_space(self.theme_preview or self.store.active_space)
        self.theme_space_id = self.store.active_space_id  # (which Space it was made for: sidebar_native.py)
        self.setStyleSheet(stylesheet(self.theme))
        body = getattr(getattr(self, "sidebar", None), "native", None)
        if body is not None:
            body.window_themed()  # (the colors the Spaces' scroll was showing over it: the window's own now)
        if getattr(self, "features", None) is not None:
            self.emit("theme_changed")
        self.centralWidget().update()
        self.sidebar.rebuild()
        for window in getattr(self, "_extra_windows", ()):
            if hasattr(window, "theme_changed") and not sip.isdeleted(window):
                window.theme_changed()  # (a Little window: its background changed, and its words stayed the old color)
        from .reader import ReaderView
        for reader in self.content.findChildren(ReaderView):  # (the one over pages, and each article kept in a tab)
            reader.theme_changed()
        if getattr(self, "devmode", None) is not None:
            self.devmode.theme_changed()
        self.unreachable.theme_changed()
        if self._downloads is not None:
            self._downloads.apply_theme()
        if self._native_downloads is not None:
            self._native_downloads.apply_theme()
        for panel in (self._settings, self._library):
            if panel is not None:
                panel.apply_theme()
        native.retheme(self, self.theme)  # (the forms and pages open over it too)
        for corner in self.content.corners:
            corner.update()
        if self.content.blank:
            self.content.empty.refresh()  # (the start view, in the new Space's colors and name)

    def _schedule_rebuild(self):
        # Many store changes can land in one event loop pass; rebuild the sidebar once
        if not self._rebuild_pending:
            self._rebuild_pending = True
            QTimer.singleShot(0, self._rebuild_now)

    def _rebuild_now(self):
        self._rebuild_pending = False
        self.sidebar.rebuild()

    @property
    def sidebar_on_right(self) -> bool:
        return self.store.settings.get("sidebar_side") == "right"

    @property
    def _sidebar_index(self) -> int:
        return 1 if self.sidebar_on_right else 0

    @property
    def _content_index(self) -> int:
        return 1 - self._sidebar_index

    def _dress_handle(self):
        # (a new handle object after the sidebar moves sides or docks again)
        self.splitter.handle(1).setCursor(Qt.CursorShape.SplitHCursor)
        self.splitter.handle(1).setToolTip("Drag to resize the sidebar · double-click to reset")

    def _set_sidebar_size(self, width):
        rest = max(self.splitter.width() - width, 1000)
        self.splitter.setSizes([rest, width] if self.sidebar_on_right else [width, rest])

    def set_sidebar_side(self, side):
        """"left" or "right", like Arc's Sidebar Position."""
        if side == ("right" if self.sidebar_on_right else "left"):
            return
        self.spread_sidebar.fold(animate=False)
        if self.floating_sidebar.active:
            self.sidebar.hide()
            self._dock_sidebar()
        self.store.settings["sidebar_side"] = side
        self.store.schedule_save()
        width = COMPACT_WIDTH if self.sidebar.compact else self.store.settings.get("sidebar_width", SIDEBAR_WIDTH)

        def change():
            self.splitter.insertWidget(self._sidebar_index, self.sidebar)
            self.splitter.setStretchFactor(self._sidebar_index, 0)
            self.splitter.setStretchFactor(self._content_index, 1)
            self._set_sidebar_size(width)
            self._dress_handle()
            self._update_content_margins()
            self.sidebar.align_with_traffic_lights()
            self.emit("sidebar_side_changed")  # (the web panel goes to the far side of the page with it)
        motion.crossfade(self.centralWidget(), self.splitter, change)

    def _sidebar_margins(self):
        """The sidebar's padding: none on the page's side when it's docked (the gap there is the resize
        edge); floating over the page, the same on both sides inside its card."""
        floating = self.sidebar.property("floating") is True
        inner, outer = (PADDING, PADDING) if floating else (0, 10)
        left, right = (inner, outer) if self.sidebar_on_right else (outer, inner)
        top = self.sidebar.layout().contentsMargins().top()  # (set to line up with the traffic lights: kept)
        self.sidebar.layout().setContentsMargins(left, top, right, 10)

    def _update_content_margins(self):
        self._sidebar_margins()
        if self._fullscreen:
            self.content_layout.setContentsMargins(0, 0, 0, 0)
        elif not self.sidebar.isHidden() and self.sidebar_on_right:
            self.content_layout.setContentsMargins(8, 8, 0, 8)
        elif not self.sidebar.isHidden():  # (not isVisible(): before the window first shows, nothing is)
            self.content_layout.setContentsMargins(0, 8, 8, 8)
        else:  # (the traffic lights go with the sidebar: the page has all of the window)
            self.content_layout.setContentsMargins(PAGE_GAP, 8, 8, 8)
        self.place_traffic_lights()
        if getattr(self, "sidebar_edge", None) is not None:
            QTimer.singleShot(0, self.sidebar_edge.place)

    def place_traffic_lights(self):
        """Arc's traffic lights: in the sidebar (moved over to it when it's on the right), hidden with it.
        The hidden sidebar brings them out with it when it slides out (see floating_sidebar.py)."""
        if not linux_frame.IN_SIDEBAR or not self.isVisible():
            return  # (before it's shown: asking for the native window then would make it too soon)
        if (top_bar := self.feature("top_bar")) is not None:
            top_bar.lights_placed()
        if self._fullscreen or self.isFullScreen():  # (full screen: where macOS puts them, in its menu bar)
            self.traffic_lights.place(True, 0, 0)
            return
        if getattr(self, "top_bar_on", False):  # (in the top bar, across the window: there with or without the sidebar)
            self.traffic_lights.place(True, *top_bar.LIGHTS_IN)
            return
        if self.floating_sidebar.active:
            return
        if self.sidebar.isHidden():
            self.traffic_lights.place(False)
        elif self.sidebar_on_right:
            self.traffic_lights.place(True, self.sidebar.mapTo(self, QPoint(0, 0)).x(), 0)
            QTimer.singleShot(0, self.sidebar.align_with_traffic_lights)  # (its buttons sit after them now)
        else:
            self.traffic_lights.place(True)

    def _fit_minimum(self):
        """At least MIN_SIZE wide, or wider while panels are open beside the page (the web panel, Ask About This
        Page): room for each at its narrowest and the page at PAGE_MIN, so opening one in a small window widens
        the window rather than crushing the page (or pushing the panels off its edge)."""
        if sip.isdeleted(self) or self._fullscreen or self.isFullScreen():
            return
        QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)  # (laid out as it is now, not before)
        width = max(MIN_SIZE[0], self.centralWidget().minimumSizeHint().width())
        if (screen := self.screen()) is not None:  # (never wider than the screen: past its edge is worse than tight)
            width = min(width, screen.availableGeometry().width())
        if width != self.minimumWidth():
            self.setMinimumWidth(width)

    def reset_sidebar_width(self):
        self._set_sidebar_size(SIDEBAR_WIDTH)
        self._on_splitter_moved()

    def toggle_compact_sidebar(self):
        """Collapse the sidebar to a strip of its tabs' icons, or back (Zen's collapsed sidebar). ⌥⌘S."""
        self.spread_sidebar.fold(animate=False)  # (spread out over the page: the strip it's from)
        on = not self.sidebar.compact
        self.store.settings[COMPACT_SETTING] = on
        self.store.schedule_save()
        if self.sidebar.isHidden() and not self.floating_sidebar.active:
            self.toggle_sidebar()  # (hidden: it comes back, in the way asked for)

        def change():
            self.sidebar.set_compact(on)
            self._set_sidebar_size(COMPACT_WIDTH if on else self.store.settings.get("sidebar_width", SIDEBAR_WIDTH))
            self._update_content_margins()
            if self.floating_sidebar.active:  # (the hidden one, out over the page: at its new width)
                self.floating_sidebar.place()
        motion.crossfade(self.centralWidget(), self.splitter, change)

    def _on_splitter_moved(self, *_):
        if self.sidebar.compact or self.spread_sidebar.active:
            return  # (collapsed, it's fixed at its icons' width: the width you chose is kept for when it's back)
        self.store.settings["sidebar_width"] = self.splitter.sizes()[self._sidebar_index]
        self.store.schedule_save()
        if self.sidebar_on_right:
            self.place_traffic_lights()  # (they're on the sidebar's left edge, which just moved)

    def _align_sidebar_row(self):
        if not sip.isdeleted(self) and not self.floating_sidebar.active:
            self.sidebar.align_with_traffic_lights()

    def toggle_sidebar(self):
        if self._fullscreen:
            return  # (a video filling the screen: no sidebar to show, nor the setting to change behind your back)
        self.spread_sidebar.fold(animate=False)
        if self.floating_sidebar.active:
            self._dock_sidebar()
            visible = True
        else:
            visible = not self.sidebar.isVisible()
        if (arriving := self._arriving) is not None:  # (clicked again before it was in)
            arriving.finish()
        root = self.centralWidget()
        animate = self.isVisible() and visible != self.sidebar.isVisible() and not self._fullscreen
        native_body, top_bar = self.sidebar.native, self.feature("top_bar")
        if animate:
            # The strip the sidebar takes up
            width = COMPACT_WIDTH if self.sidebar.compact else self.store.settings.get("sidebar_width", SIDEBAR_WIDTH)
            left = self.splitter.width() - width if self.sidebar_on_right else 0
            rect = QRect(self.splitter.mapTo(root, QPoint(left, 0)), QSize(width, self.splitter.height()))
        if animate and not visible:
            leaving = self._picture_sidebar(rect)
        elif animate and not motion.reduced():
            area = QRect(self.splitter.mapTo(root, QPoint(0, 0)), self.splitter.size())
            arriving = self._arriving = motion.SidebarArrival(root, area, width, width - PAGE_GAP, root.grab(area),
                                                              lambda p: self._paint_ground(p, area), self.sidebar_on_right)
            if native_body is not None:
                native_body.see_through(True)
            if top_bar is not None:
                if top_bar.bar is not None:
                    motion.stop(top_bar.bar)  # (still on its way out)
                top_bar.slid(0.0)  # (it waits for it)
        self.sidebar.setVisible(visible)
        self.store.settings["sidebar_visible"] = visible
        self.store.schedule_save()
        self._update_content_margins()
        if animate and not visible:  # (it slides over the page itself: see SidebarSlide)
            if top_bar is not None:
                top_bar.slide_away()
            motion.SidebarSlide(root, rect, leaving, None, showing=False, right=self.sidebar_on_right,
                                done=self._float_if_empty)  # (no tab open: it comes straight back, floating)
        elif arriving is not None and arriving is self._arriving and not arriving.over:
            def arrived():
                self._arriving = None
                if self.sidebar.native is not None:
                    self.sidebar.native.see_through(False)
                if top_bar is not None:
                    top_bar.slid(None)

            def slide_in():  # (it has to be laid out before it can be pictured)
                if sip.isdeleted(self) or self._arriving is not arriving:
                    return
                if native_body is not None:  # (there again for its picture: nothing's drawn on screen till this is done)
                    native_body.see_through(False)
                if top_bar is not None:
                    top_bar.slid(1.0)  # (as it'll be: the bar's shade came down over the top of the sidebar)
                picture = arriving.picture(lambda: self._picture_sidebar(rect))
                if top_bar is not None:
                    top_bar.slid(0.0)
                if native_body is not None:
                    native_body.see_through(True)
                arriving.go(picture, lambda at: top_bar is not None and top_bar.slid(at), arrived)
            arriving._done = arrived
            QTimer.singleShot(0, slide_in)

    _arriving = None  # (the sidebar sliding back in: motion.SidebarArrival)

    def _picture_sidebar(self, rect):
        """How the window looks there, with the sidebar's native tabs, which Qt's pictures leave out."""
        picture = self.centralWidget().grab(rect)
        self.sidebar.draw_native(picture, self.sidebar.mapTo(self.centralWidget(), QPoint(0, 0)) - rect.topLeft())
        return picture

    def _paint_ground(self, p, area):
        """The window's own background, where `area` of it is."""
        root, path = self.centralWidget(), QPainterPath()
        path.addRect(QRectF(0, 0, area.width(), area.height()))
        self.theme.paint(p, path, root.width(), root.height(), area.x(), area.y())

    def _reveal_sidebar(self):
        self.floating_sidebar.edge_touched()  # (floating_sidebar.py: sliding out, staying, going back)

    def _float_sidebar(self):
        """Take the sidebar out of the layout to float over the page."""
        self.sidebar.setParent(self.centralWidget())
        self.sidebar.setProperty("floating", True)
        self.sidebar.style().unpolish(self.sidebar)
        self.sidebar.style().polish(self.sidebar)
        self._sidebar_margins()

    def _place_floating_sidebar(self):
        self.floating_sidebar.place()

    def sidebar_mouse_left(self):
        pass  # (the floating sidebar watches the pointer itself)

    def sidebar_mouse_entered(self):
        self.spread_sidebar.entered()  # (collapsed to icons: resting there spreads it out)

    def _dock_sidebar(self):
        # Put it back in its normal place in the layout (hidden or shown by the caller)
        self.floating_sidebar.finish()
        self.sidebar.setProperty("floating", False)
        self.sidebar.style().unpolish(self.sidebar)
        self.sidebar.style().polish(self.sidebar)
        self._sidebar_margins()
        self.splitter.insertWidget(self._sidebar_index, self.sidebar)
        self._set_sidebar_size(self.store.settings.get("sidebar_width", SIDEBAR_WIDTH))
        self._dress_handle()
        self.place_traffic_lights()
        self.sidebar.align_with_traffic_lights()

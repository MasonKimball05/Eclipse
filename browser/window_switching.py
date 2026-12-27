# Going from one Space to another, and making one. (A part of MainWindow, kept in a file of its own: window.py's
# MainWindow takes it in. Its methods use MainWindow's own attributes as if they were written there.)

from PyQt6.QtCore import QPoint, QRect, QTimer

from . import motion, native, webengine
from .models import Room, walk_tabs
from .space_slide import slide_region

# After a swipe's let go, before the window lands on its Space (its text colors, its tab): some 60 ms of work. Swiping on
# through several, the next one starts about 80 ms after, and that work, for a Space only passed, held it up under your
# fingers. The Space's own colors show behind meanwhile, and it's still gliding in when this is up
SWIPE_SETTLE_MS = 150
UNLOADED_TAB_WAIT_MS = 350  # (after a swipe lands, before a Space's tab whose page was never made is opened)


class SpaceSwitching:
    def _set_active_space(self, space):
        self.store.active_space_id = space.id
        self.store.schedule_save()
        self.apply_theme()

    def _restore_space_tab(self):
        # The page being left, pictured once: held over the page area till the new Space's page has drawn (PageVeil),
        # and the tab's thumbnail for its preview too
        leaving = self.current_tab
        picture = None
        if webengine.is_page(leaving and leaving.view) and leaving.view.isVisible():
            picture = leaving.view.grab()
            self._left_picture = (leaving.id, picture)
        elif leaving is None and self.content.empty.isVisible() and not motion.reduced():
            # The start view, held the same way: the page area went dark for a few frames till the page had drawn
            stack = self.content.stack
            picture = self.grab(QRect(stack.mapTo(self, QPoint(0, 0)), stack.size()))
        space = self.store.active_space
        tab = self.store.find_tab(space.active_tab_id)
        if space.active_tab_id and tab not in self.store.visible_tabs():
            # Its tab's gone from it (moved to another Space, say): the one used last that's still here, if it's open
            # (awake, its page there). Not one that isn't: opened then, its page loading as the Space came in, a swipe
            # there slowed and stuck, for a tab you hadn't asked for. The empty Space instead, as with none remembered
            own = {t.id: t for t in list(walk_tabs(space.pinned)) + list(walk_tabs(space.today))}
            tab = next((own[i] for i in self._mru if i in own and own[i].view is not None
                        and not self.is_sleeping(own[i])), None)
        if tab in self.store.visible_tabs():
            self.activate_tab(tab)
            if picture is not None and tab is not leaving and (leaving is not None or webengine.is_page(tab.view)):
                self.content.veil(picture, tab.view)
        else:
            self._show_nothing()
            if picture is not None and leaving is not None:
                self.content.veil(picture, None)  # (the page left fades into the start view: no cut)
        self._left_picture = None

    def switch_space(self, space, direction=None, swiped=False):
        """`swiped`: the native sidebar's own scroll has already moved to it (sidebar_native.py)."""
        if space.id == self.store.active_space_id:
            return
        self.tab_preview.dismiss()
        if self._fullscreen:
            self._leave_page_fullscreen()  # (another Space: the video filling the screen gives way)
        if isinstance(space, Room) or isinstance(self.store.active_space, Room):
            self._go_through(space)
            return
        spaces = self.store.spaces

        def change():
            self._set_active_space(space)
            self._restore_space_tab()
        gestures = self.feature("gestures")
        if gestures is not None:
            gestures.space_swipe.abandon()  # (a swipe under way gives way to this switch)
        native = self.sidebar.native
        if native is not None and native.container.isVisible() and self.isVisible():
            # The native sidebar scrolls over to it on its own (the system animates it); the window takes the
            # Space's colors and page as it goes
            if not swiped:
                native.go(space)
            self.store.active_space_id = space.id
            # (a swipe's scroll has landed; a newer switch meanwhile has the last word)
            # The rest of the window fades over to the Space's colors, once nothing's moving
            # (not over the sidebar, a native view Qt's painting can't show over, nor the page, which fades over by
            # itself: only the window's own colors round them)
            central = self.centralWidget()

            def land():
                # The colors, then the Space's tab on the next pass (its page has a fade of its own): together, 35 ms
                # in one go, two or three frames that never came as the Spaces came to rest
                # (its fade drawn by Core Animation: Qt's repaints the whole window every frame of it)
                # The picture, the colors and the tab each on a frame of its own, and only for a Space you're still in
                here = lambda: self.store.active_space_id == space.id  # noqa: E731
                wait = motion.FRAME_MS if motion.fade_away(
                    self, central, lambda: self._set_active_space(space) if here() else None, ms=220,
                    later=motion.FRAME_MS) else 0
                # A tab whose page was never made (the first visit since launch): making it holds everything up a
                # third of a second, so not as the Spaces land, or the swipe after it stalls; not at all when that swipe
                # has already gone on past this Space
                remembered = self.store.find_tab(space.active_tab_id)
                if not (swiped and remembered is not None and remembered.view is None):
                    QTimer.singleShot(wait * 2, lambda: self._restore_space_tab() if here() else None)
                    return

                def restore():
                    if self.store.active_space_id != space.id:
                        return  # (swiped on past it)
                    if getattr(native, "_moving", False):  # (a swipe under way: wait for where it stops)
                        QTimer.singleShot(UNLOADED_TAB_WAIT_MS, restore)
                        return
                    self._restore_space_tab()
                QTimer.singleShot(UNLOADED_TAB_WAIT_MS, restore)
            self._landing = landing = getattr(self, "_landing", 0) + 1
            swipes = native._swipes

            def settled():
                if self._landing != landing or self.store.active_space_id != space.id:
                    return  # (on to another since: that one's landing has the last word)
                wait = native.swiping_since(swipes) if swiped else 0
                if wait:  # (swiping on already: if that goes to another Space, this one was only passed)
                    QTimer.singleShot(wait, settled)
                    return
                land()
            QTimer.singleShot(SWIPE_SETTLE_MS if swiped else native.CHANGE_AFTER_MS, settled)
            return
        if self.sidebar.isVisible() and self.isVisible() and self.store.active_space in spaces:
            # The sidebar slides over to the new Space, like Arc's
            direction = direction or (1 if spaces.index(space) > spaces.index(self.store.active_space) else -1)
            chosen = lambda: setattr(self.store, "active_space_id", space.id)  # noqa: E731 (at once, if it waits)
            slide_region(self, self.sidebar, change, direction, space, chosen)
        else:
            change()

    def _go_through(self, space):
        """Into a Constellation, or out of one: nothing slides (it isn't beside your Spaces, it's in one), the window
        fades over to it."""
        gestures = self.feature("gestures")
        if gestures is not None:
            gestures.space_swipe.abandon()
        self._landing = getattr(self, "_landing", 0) + 1  # (a switch still landing gives way to this one)

        def change():
            self._set_active_space(space)
            self._restore_space_tab()
        motion.fade_away(self, self.centralWidget(), change, ms=220)

    def cycle_space(self, step):
        spaces = self.store.spaces
        i = spaces.index(self.store.outer_space)
        self.switch_space(spaces[(i + step) % len(spaces)], direction=1 if step > 0 else -1)

    def switch_to_space_number(self, n):
        if n <= len(self.store.spaces):
            self.switch_space(self.store.spaces[n - 1])

    def new_space(self):
        from .new_space import new_space
        return new_space(self)

    def _new_space_named(self, name):
        if not name.strip():
            return
        from .new_space import next_color
        self.switch_space(self.store.add_space(name.strip(), next_color(self.store)))

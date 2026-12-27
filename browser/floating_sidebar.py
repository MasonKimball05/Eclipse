# The hidden sidebar, Arc style: touch the window's left edge and it slides out over the page; move
# away and it slides back. It stays out while the pointer is anywhere between the edge and just past
# the sidebar (or a menu from it is open), and reverses smoothly from wherever it is if you come back
# while it's on its way out.
#
# Whether the pointer is still "in" is checked a few times a second instead of from enter/leave
# events: those don't come when the sidebar slides in under a pointer that hasn't moved, or when the
# pointer goes onto a menu.
#
# With no tab open there's nothing to hide it for: it comes out by itself and stays (keep), and goes back
# to coming and going with the pointer once a tab opens.
#
# The sidebar collapsed to its icons spreads out to the same place when the pointer rests on it (SpreadSidebar).

import sys
import time

from PyQt6.QtCore import QAbstractAnimation, QEvent, QPoint, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import QApplication, QWidget

from . import linux_frame, motion

MAC_LIGHTS = linux_frame.IN_SIDEBAR  # (the window's buttons go with the sidebar: a Mac's, and Linux's)

EDGE = 8          # points from the window's edge that bring it out
MARGIN = 3        # where it sits: this far in from the window's edges (as Dia's)
PADDING = 4       # and what's in it, from its own edges: the same on both sides
LINGER = 16       # points past its right edge the pointer can stray before it goes
HIDE_DELAY = 320  # ms out of bounds before it goes
CARD_TOP = MARGIN      # with the top bar on, its card goes on up behind the bar, to here (as Dia's does)
CARD_RADIUS = 12



def dragging(sidebar) -> bool:
    """A tab's being dragged from (or within) the sidebar, Qt's or the native one's: it stays out till the drop. Gone
    from under the drag, the hidden sidebar took the tab being dragged with it, and nothing could bring it back (a
    drag sends no mouse moves to the edge)."""
    if getattr(sidebar, "drag_active", False):
        return True
    native = getattr(sidebar, "native", None)
    timer = getattr(native, "_dragging", None)
    return bool(timer is not None and timer.isActive())


def resizing(window) -> bool:
    """Its edge is being dragged: it stays out, however far the pointer gets from it."""
    edge = getattr(window, "sidebar_edge", None)
    return edge is not None and edge.dragging


def _top(window) -> int:
    """How far down it starts: under the top bar, if that's on (top_bar.py: over it, it hid its buttons)."""
    bar = getattr(window.feature("top_bar"), "bar", None)
    return MARGIN + (bar.height() if bar is not None and not bar.isHidden() else 0)


class Shadow(QWidget):
    """A soft shadow under the floating sidebar, painted once for each size (not a blur effect redrawing the whole
    sidebar on every frame of its slide; nor drawn again every time it comes out, the same size)."""

    SPREAD = 36
    _pictures = {}  # (width, height, ratio): its picture

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hollow = False  # (nothing under the card itself: its part behind the top bar is under this)

    def follow(self, rect):
        s = self.SPREAD
        self.setGeometry(rect.adjusted(-s, -s + 8, s, s + 8))

    def paintEvent(self, event):
        p = QPainter(self)
        if self.hollow:
            s, around, card = self.SPREAD, QPainterPath(), QPainterPath()
            around.addRect(QRectF(self.rect()))
            card.addRoundedRect(QRectF(self.rect()).adjusted(s, s - 8, -s, -s - 8), CARD_RADIUS, CARD_RADIUS)
            p.setClipPath(around.subtracted(card))
        p.drawPixmap(0, 0, self.picture())
        p.end()

    def picture(self):
        key = (self.width(), self.height(), self.devicePixelRatioF())
        if key not in Shadow._pictures:
            if len(Shadow._pictures) > 8:  # (sizes from window sizes gone by)
                Shadow._pictures.clear()
            Shadow._pictures[key] = self._paint()
        return Shadow._pictures[key]

    def _paint(self):
        ratio = self.devicePixelRatioF()
        picture = QPixmap(self.size() * ratio)
        picture.setDevicePixelRatio(ratio)
        picture.fill(Qt.GlobalColor.transparent)
        p = QPainter(picture)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        s = self.SPREAD
        steps = 14
        for i in range(steps):  # rings of faint shadow, each a little smaller and darker: a soft edge
            inset = s * i / steps
            shape = QPainterPath()
            shape.addRoundedRect(QRectF(self.rect()).adjusted(inset, inset, -inset, -inset), 14 + s - inset, 14 + s - inset)
            p.fillPath(shape, QColor(0, 0, 0, 5))
        p.end()
        return picture


def cut_out(window, picture, area):
    """`picture` (of `area` of `window`: the page being left, held over it by Core Animation, so over all Qt draws) with
    the sidebar out over the page left clear, and its shadow kept: it covered the sidebar's card and its Favorites as a
    swipe between Spaces landed. The picture itself where there's no sidebar over it."""
    out = next((s for s in (getattr(window, "floating_sidebar", None), getattr(window, "spread_sidebar", None))
                if s is not None and s.active), None)
    if out is None or out.shadow is None or not window.sidebar.isVisible():
        return picture
    root = window.centralWidget()
    from_root = root.mapTo(window, QPoint(0, 0)) - area.topLeft()
    s = Shadow.SPREAD
    card = out.shadow.geometry().adjusted(s, s - 8, -s, -s - 8).translated(from_root)  # (as Shadow.follow placed it)
    if not card.intersects(QRect(QPoint(0, 0), area.size())):
        return picture
    cut = QPixmap(picture.size())  # (one that can be see-through: a page's own picture can't, and came out black there)
    cut.setDevicePixelRatio(picture.devicePixelRatio())
    cut.fill(Qt.GlobalColor.transparent)
    p = QPainter(cut)
    p.drawPixmap(0, 0, picture)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.drawPixmap(out.shadow.geometry().topLeft() + from_root, out.shadow.picture())
    path = QPainterPath()
    path.addRoundedRect(QRectF(card), CARD_RADIUS, CARD_RADIUS)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
    p.fillPath(path, Qt.GlobalColor.black)
    p.end()
    return cut


class FloatingSidebar:
    def __init__(self, window):
        self.window = window
        self.state = None  # None (docked, or hidden) · "in" (coming out, or out) · "out" (going back)
        self.kept = False  # (out while no tab is open, wherever the pointer is)
        self.shadow = None
        self._away_since = None
        self.timer = QTimer(window)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self._check)

    @property
    def active(self) -> bool:
        return self.state is not None

    @property
    def at_rest(self) -> bool:
        """All the way out."""
        return self.state == "in" and self.sidebar.x() == self._out_x()

    @property
    def lift(self) -> int:
        """How far its card goes on above it: behind the traffic lights and the Space's name, with the top bar on. (It
        stopped under the bar: its round corner and the shade over the page, side by side, left a wedge between.)"""
        return self.sidebar.y() - CARD_TOP if self.active and _top(self.window) > MARGIN else 0

    def card(self) -> QRect:
        """All of its card, in the window."""
        return self.sidebar.geometry().adjusted(0, -self.lift, 0, 0)

    def _follow(self):
        """Its shadow and the part of its card behind the top bar, where it is now."""
        if self.shadow is not None:
            self.shadow.hollow = self.lift > 0
            self.shadow.follow(self.card())
        root = self.window.centralWidget()
        root.update(0, 0, root.width(), _top(self.window))
        if (bar := self.window.feature("top_bar")) is not None:
            bar.place_panel()  # (the sidebar's part of the bar goes with its edge)

    def paint_behind_bar(self, p):
        """The part of its card behind the top bar, on the window's background (theme.ThemedBackground)."""
        if self.lift <= 0 or self.sidebar.isHidden():
            return
        p.save()
        root = self.window.centralWidget()
        p.setClipRect(QRect(0, 0, root.width(), self.sidebar.y()))
        self.paint_card(p, QRectF(self.card()))
        p.restore()

    def paint_card(self, p, at: QRectF):
        """The Space's gradient, and a faint edge."""
        theme, card, edge = self.window.theme, QPainterPath(), QPainterPath()
        card.addRoundedRect(at, CARD_RADIUS, CARD_RADIUS)
        theme.paint(p, card, at.width(), at.height(), -at.x(), -at.y())
        edge.addRoundedRect(at.adjusted(0.5, 0.5, -0.5, -0.5), CARD_RADIUS - 0.5, CARD_RADIUS - 0.5)
        line = QColor(theme.text)
        line.setAlphaF(0.10)
        p.strokePath(edge, line)

    def _edge(self):
        """Its resize edge, there while it's all the way out."""
        if (edge := getattr(self.window, "sidebar_edge", None)) is not None:
            edge.place()

    @property
    def sidebar(self):
        return self.window.sidebar

    @property
    def _right(self) -> bool:
        return self.window.sidebar_on_right

    def _out_x(self):
        """Where it sits when it's out."""
        root = self.window.centralWidget()
        return root.width() - self.sidebar.width() - MARGIN if self._right else MARGIN

    def _away_x(self):
        """Just past the window's edge, shadow and all."""
        root = self.window.centralWidget()
        return root.width() + Shadow.SPREAD if self._right else -self.sidebar.width() - Shadow.SPREAD

    def _x(self, x):
        self.sidebar.move(round(x), _top(self.window))
        self._follow()
        self._edge()

    def edge_touched(self):
        if not self.active and self.window.peek.isVisible():
            return  # (not out over a Peek: macOS would draw its tabs through the card)
        """The pointer reached the window's edge (the sidebar's side)."""
        w = self.window
        if self.state == "in" or w.command_bar.isVisible() or not w.isActiveWindow():
            return
        self._come_out()

    def keep(self, on: bool):
        """Out and staying out (no tab is open), or back to following the pointer."""
        self.kept = on
        if on and self.state != "in":
            self._come_out()
        self._start_page()

    def _start_page(self):
        """The start page, in the middle of what this leaves of the window (start_view.py)."""
        content = getattr(self.window, "content", None)
        if content is not None and getattr(content, "empty", None) is not None:
            content.empty.make_room()
        self._notices()

    def _notices(self):
        """And what's said over the page (a toast, a link's address), beside this while it's out."""
        content = getattr(self.window, "content", None)
        if content is not None and hasattr(content, "preview_card"):
            content.keep_beside_sidebar()

    def _come_out(self):
        w = self.window
        if self.state is None:
            w._float_sidebar()  # out of the layout, over the page
            self.shadow = Shadow(w.centralWidget())
            self.place()
            self._x(self._away_x())
            self.shadow.show()
            self.sidebar.show()
            self.shadow.stackUnder(self.sidebar)
            self.sidebar.raise_()
            self._lights(False)  # (where they'll be once it's out, so its buttons line up with them)
            self.sidebar.align_with_traffic_lights(QPoint(round(self._out_x()), MARGIN))
            self.timer.start()
        self.state = "in"
        self._notices()
        self._away_since = None
        motion.animate(self.sidebar, self.sidebar.x(), self._out_x(), self._x, motion.NORMAL,  # (from wherever it is)
                       lambda: self.state == "in" and self._lights(True))

    def place(self):
        root = self.window.centralWidget()
        width = self.sidebar.minimumWidth() if self.sidebar.compact else self.window.store.settings.get("sidebar_width", 250)
        moving = getattr(getattr(self.sidebar, "_pb_animation", None), "state", lambda: None)() == \
            QAbstractAnimation.State.Running
        x = self.sidebar.x() if moving or self.state == "out" else (
            root.width() - width - MARGIN if self._right else MARGIN)
        top = _top(self.window)
        self.sidebar.setGeometry(x, top, width, root.height() - top - MARGIN)
        if moving and self.state == "in":  # the window changed size on its way out: aim for the new spot
            motion.animate(self.sidebar, x, self._out_x(), self._x, motion.FAST,
                           lambda: self.state == "in" and self._lights(True))  # (this replaced the one that would)
        self.sidebar.update()
        self._follow()
        self._edge()
        self._start_page()
        if self.state == "in":  # (a resize: macOS may have laid the lights out again, and it's moved)
            showing = not moving and self.window.traffic_lights.showing
            self._lights(showing)
            QTimer.singleShot(0, lambda: self.state == "in" and self._lights(showing))

    def _lights(self, showing):
        """The traffic lights, in the sidebar as it sits when it's out: where they are on the docked
        sidebar, but MARGIN in from its corner with it (rather than squeezed into its rounded corner).
        They come out once it has, and go as it leaves."""
        if self.window.isFullScreen():  # (full screen: macOS shows them in its menu bar, where they are)
            self.window.traffic_lights.place(True, 0, 0)
            return
        if getattr(self.window, "top_bar_on", False):
            self.window.place_traffic_lights()  # (the bar's, whether or not it's out)
            return
        self.window.traffic_lights.place(showing, self._out_x(), MARGIN)

    def resume(self):
        """The window's back: out (or on its way), it goes on watching the pointer."""
        if self.state is not None and not self.timer.isActive():
            self.timer.start()

    def _wanted(self) -> bool:
        if self.kept:
            return True  # (no tab open: nothing to hide it for)
        if resizing(self.window):
            return True
        if QApplication.activePopupWidget() or QApplication.activeModalWidget():
            return True  # a menu from it (or a dialog) is open
        if self.window.tab_preview.pointed_at():
            return True  # (on the card of one of its tabs, for its buttons)
        if dragging(self.sidebar):
            return True
        pos = self.window.centralWidget().mapFromGlobal(QCursor.pos())
        inside_window = -4 <= pos.y() <= self.window.centralWidget().height() + 4
        if self._right:
            return inside_window and self.sidebar.geometry().left() - LINGER <= pos.x() <= self.window.centralWidget().width() + 40
        return inside_window and -40 <= pos.x() <= self.sidebar.geometry().right() + LINGER

    def _check(self):
        if self.state is None:
            self.timer.stop()
            return
        if not self.window.isVisible():
            self.timer.stop()  # (a window closed while Eclipse runs on: 16 looks a second at nothing; resume() on show)
            return
        wanted = self._wanted()
        if self.state == "out":
            if wanted:
                self.edge_touched()  # came back on its way out: turn round
            return
        if wanted:
            self._away_since = None
            return
        now = time.monotonic()
        if self._away_since is None:
            self._away_since = now
        elif (now - self._away_since) * 1000 >= HIDE_DELAY:
            self.slide_away()

    def slide_away(self):
        if self.state != "in":
            return
        self.state = "out"
        self.window.content.unveil()  # (a page still held has this cut out of it: a patch where it was)
        self._edge()
        self._notices()
        self._lights(False)
        motion.animate(self.sidebar, self.sidebar.x(), self._away_x(), self._x,
                       motion.FAST + 40, self._gone)

    def _gone(self):
        if self.state != "out":
            return
        self.sidebar.hide()
        self.finish()
        self.window._dock_sidebar()

    def finish(self):
        """Back to normal (docked by the window, or about to be)."""
        self.state = None
        self.kept = False
        self._edge()
        self.timer.stop()
        animation = getattr(self.sidebar, "_pb_animation", None)
        if animation is not None:
            animation.stop()
        if self.shadow is not None:
            self.shadow.hide()
            self.shadow.deleteLater()
            self.shadow = None
        self._follow()  # (nothing behind the bar any more)
        self._start_page()


REST_MS = 350  # resting on the collapsed strip this long spreads it out


def held() -> bool:
    """A mouse button's down (on its own, so the tests can say what yours are doing)."""
    return QApplication.mouseButtons() != Qt.MouseButton.NoButton
SPREAD_SETTING = "sidebar_spread"  # (whether it does: on unless turned off)
SHOWN_BY = 0.35  # how far through unfolding it's all there (it fades in from the strip as it grows)


class Unfold(QWidget):
    """The collapsed sidebar spreading out, or folding back: its card, pictured, uncovered from the strip's width to
    its own over a picture of what's beside it, so nothing is laid out on the way (a crossfade washed it out)."""

    def __init__(self, parent, area, under, card, card_rect, shadow, shadow_rect, start, right):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setGeometry(area)
        self.under, self.card, self.shadow = under, card, shadow
        self.card_rect = QRectF(card_rect.translated(-area.topLeft()))
        self.shadow_rect = QRectF(shadow_rect.translated(-area.topLeft()))
        self.start, self.right = start, right
        self.t = 0.0
        self.show()
        self.raise_()

    def step(self, t):
        self.t = t
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawPixmap(0, 0, self.under)
        card = self.card_rect
        width = self.start + (card.width() - self.start) * self.t
        shown = QRectF(card)
        if self.right:
            shown.setLeft(card.right() - width)
        else:
            shown.setWidth(width)
        p.setOpacity(min(1.0, self.t / SHOWN_BY))
        grow = shown.width() - card.width()  # (its shadow, as wide as the card is so far)
        p.drawPixmap(self.shadow_rect.adjusted(-grow if self.right else 0, 0, 0 if self.right else grow, 0),
                     self.shadow, QRectF(self.shadow.rect()))
        edge = QPainterPath()
        edge.addRoundedRect(shown, 12, 12)
        p.setClipPath(edge)
        p.drawPixmap(card.topLeft(), self.card)
        p.end()


class SpreadSidebar:
    """Collapsed to its icons (Zen's expand on hover): rest the pointer on the strip and the whole sidebar spreads out
    over the page, where the hidden one slides out to; move off it and it folds back to the strip. A placeholder
    keeps the strip's room in the layout meanwhile, so the page beside it doesn't move. A click on the strip first
    means it's being used as it is: it waits till the pointer comes back."""

    def __init__(self, window):
        self.window = window
        self.active = False
        self.shadow = None
        self.placeholder = None
        self.unfolding = None
        self._away_since = None
        self.rest = QTimer(window)
        self.rest.setSingleShot(True)
        self.rest.setInterval(REST_MS)
        self.rest.timeout.connect(self._rested)
        self.timer = QTimer(window)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self._check)

    @property
    def sidebar(self):
        return self.window.sidebar

    def _can(self) -> bool:
        w, s = self.window, self.sidebar
        return (s.compact and not self.active and not w.floating_sidebar.active and s.isVisible()
                and not w._fullscreen and w.isActiveWindow() and not w.command_bar.isVisible()
                and not getattr(s, "drag_active", False) and not held()
                and QApplication.activePopupWidget() is None and QApplication.activeModalWidget() is None
                and w.store.settings.get(SPREAD_SETTING, True))

    def entered(self):
        """The pointer came onto the docked strip."""
        if self._can():
            self.rest.start()
            self.timer.start()

    def pressed(self):
        self.rest.stop()

    def _over_strip(self) -> bool:
        return self.sidebar.rect().contains(self.sidebar.mapFromGlobal(QCursor.pos()))

    def _rested(self):
        if self._can() and self._over_strip():
            self.spread()

    def _rect(self):
        root = self.window.centralWidget()
        width = self.window.store.settings.get("sidebar_width", 250)
        x = root.width() - width - MARGIN if self.window.sidebar_on_right else MARGIN
        top = _top(self.window)
        return QRect(x, top, width, root.height() - top - MARGIN)

    def spread(self):
        w, s = self.window, self.sidebar
        root = w.centralWidget()
        rect = self._rect()
        strip = QRect(s.mapTo(root, QPoint(0, 0)), s.size())
        self._stop_unfolding()
        area = self._area(strip, rect)
        under = root.grab(area) if self._animating() else None
        self.placeholder = QWidget()
        self.placeholder.setFixedWidth(s.width())
        w.splitter.replaceWidget(w._sidebar_index, self.placeholder)
        s.set_compact(False)
        w._float_sidebar()
        s.setGeometry(rect)
        self.shadow = Shadow(root)
        self.shadow.follow(rect)
        self.shadow.show()
        s.show()
        self.shadow.stackUnder(s)
        s.raise_()
        self._lights()
        s.align_with_traffic_lights(rect.topLeft())
        self.active = True
        w.content.keep_beside_sidebar()
        w.sidebar_edge.place()
        self._away_since = None
        self.timer.start()
        if under is not None:
            QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)  # (laid out as it'll be, to be pictured)
            self._unfold(area, under, s.grab(QRect(QPoint(0, 0), s.size())), rect, strip, 0.0, 1.0)

    def _animating(self) -> bool:
        return not motion.reduced() and self.window.isVisible()

    def _area(self, strip, card):
        return strip.united(card).adjusted(-Shadow.SPREAD, 0, Shadow.SPREAD, Shadow.SPREAD).intersected(
            self.window.centralWidget().rect())

    def _unfold(self, area, under, picture, card, strip, start, end, done=None):
        """Uncover the card (start 0 → end 1), or cover it back up to the strip (1 → 0)."""
        right = self.window.sidebar_on_right
        across = card.right() - strip.left() + 1 if right else strip.right() - card.x() + 1  # (the strip's width of it)
        self.unfolding = Unfold(self.window.centralWidget(), area, under, picture, card, self._shadow_picture(card),
                                self._shadow_rect(card), max(across, 0), right)
        self.unfolding.step(start)
        unfolding = self.unfolding
        motion.animate(unfolding, start, end, unfolding.step, motion.NORMAL,
                       lambda: unfolding is self.unfolding and (self._stop_unfolding(), done and done()))

    @staticmethod
    def _shadow_rect(card):
        spread = Shadow.SPREAD
        return card.adjusted(-spread, -spread + 8, spread, spread + 8)

    def _shadow_picture(self, card):
        shadow = Shadow(None)  # (the picture's the one the shadow under it shows: drawn once for its size)
        shadow.resize(self._shadow_rect(card).size())
        picture = shadow.picture()
        shadow.deleteLater()
        return picture

    def _stop_unfolding(self):
        unfolding, self.unfolding = self.unfolding, None
        if unfolding is None:
            return
        # Its animation stopped first, while everything's still there: deleted running (with the picture, later), Qt
        # would call its finish from inside the deletion, a crash (as when ⌥⌘S folds it before it's quite out)
        animation = getattr(unfolding, "_pb_animation", None)
        if animation is not None:
            animation.stop()  # (its finish: `unfolding is self.unfolding` is no longer so, and nothing happens)
        unfolding.hide()
        unfolding.deleteLater()

    def _lights(self):
        if MAC_LIGHTS and not self.window.isFullScreen() and not getattr(self.window, "top_bar_on", False):
            self.window.traffic_lights.place(self.window.traffic_lights.showing, self.sidebar.x(), MARGIN)

    def place(self):
        """The window changed size while it's out."""
        rect = self._rect()
        self.sidebar.setGeometry(rect)
        self.shadow.follow(rect)
        self._lights()
        self.window.sidebar_edge.place()

    def _wanted(self) -> bool:
        if QApplication.activePopupWidget() or QApplication.activeModalWidget():
            return True  # a menu from it (or a dialog) is open
        if self.window.tab_preview.pointed_at():
            return True  # (on the card of one of its tabs, for its buttons)
        if dragging(self.sidebar) or resizing(self.window):
            return True
        root = self.window.centralWidget()
        pos = root.mapFromGlobal(QCursor.pos())
        card = self.sidebar.geometry()
        if self.window.sidebar_on_right:
            return -4 <= pos.y() <= root.height() + 4 and card.left() - LINGER <= pos.x() <= root.width() + 40
        return -4 <= pos.y() <= root.height() + 4 and -40 <= pos.x() <= card.right() + LINGER

    def _check(self):
        if not self.active:  # (waiting to spread: off the strip, or a click on it, and it doesn't)
            if not self._over_strip() or held():
                self.rest.stop()
            if not self.rest.isActive():
                self.timer.stop()
            return
        if self._wanted():
            self._away_since = None
            return
        now = time.monotonic()
        if self._away_since is None:
            self._away_since = now
        elif (now - self._away_since) * 1000 >= HIDE_DELAY:
            self.fold()

    def fold(self, animate=True):
        """Back to the strip (at once, for something about to change the sidebar itself)."""
        if not self.active:
            return
        w, s = self.window, self.sidebar
        root = w.centralWidget()
        self._stop_unfolding()
        strip = QRect(self.placeholder.mapTo(root, QPoint(0, 0)), self.placeholder.size())
        card = s.geometry()
        animate = animate and self._animating()
        if animate:  # (the card as it is, to fold back over the strip once that's there again)
            picture = s.grab(QRect(QPoint(0, 0), s.size()))
        self.active = False
        w.content.keep_beside_sidebar()
        w.sidebar_edge.place()
        self.timer.stop()
        self.shadow.hide()
        self.shadow.deleteLater()
        self.shadow = None
        s.setProperty("floating", False)
        s.style().unpolish(s)
        s.style().polish(s)
        s.set_compact(True)
        w.splitter.replaceWidget(w._sidebar_index, s)
        s.show()
        self.placeholder.deleteLater()
        self.placeholder = None
        w._sidebar_margins()
        w._set_sidebar_size(s.width())
        w._dress_handle()
        if animate and MAC_LIGHTS and not w.isFullScreen():
            # The lights go as it folds, as they do with the hidden one sliding away (rather than jumping to the
            # strip ahead of it), and come back where they belong once it has
            if not getattr(w, "top_bar_on", False):
                w.traffic_lights.place(False, card.x(), MARGIN)
        else:
            w.place_traffic_lights()
        s.align_with_traffic_lights()
        if animate:
            QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
            area = self._area(strip, card)
            self._unfold(area, root.grab(area), picture, card, strip, 1.0, 0.0,
                         done=lambda: not self.active and (w.place_traffic_lights(), s.align_with_traffic_lights()))

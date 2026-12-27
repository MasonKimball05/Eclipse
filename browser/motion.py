# Small animations, so things slide and fade instead of jumping: the sidebar, the command bar,
# toasts. Short (under a quarter of a second) and eased, the way Arc moves. With "Reduce motion"
# turned on in macOS's Accessibility settings (or Windows' "Animation effects" off), everything just appears.

import subprocess
import sys

from PyQt6 import sip
from PyQt6.QtCore import QEasingCurve, Qt, QTimer, QVariantAnimation
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import QGraphicsOpacityEffect, QLineEdit

FAST, NORMAL = 140, 200
FRAME_MS = 16
SPRING_OVERSHOOT = 0.8  # (Qt's own is 1.7: a third of a bounce)


def spring() -> QEasingCurve:
    """For things arriving (a card, Peek, the command bar): eased in with a touch of spring at the end, a few
    percent past and back, as Zen's are. Never for things leaving: a bounce on the way out looks wrong."""
    curve = QEasingCurve(QEasingCurve.Type.OutBack)
    curve.setOvershoot(SPRING_OVERSHOOT)
    return curve


SPI_GETCLIENTAREAANIMATION = 0x1042  # (Windows: Settings → Accessibility → Visual effects → Animation effects)


def _reduce_motion() -> bool:
    if sys.platform == "win32":
        return _windows_animations_off()
    if sys.platform == "linux":
        return _gnome_animations_off()
    if sys.platform != "darwin":
        return False
    try:
        out = subprocess.run(["defaults", "read", "com.apple.universalaccess", "reduceMotion"],
                             capture_output=True, text=True, timeout=1).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return False
    return out == "1"


def _gnome_animations_off() -> bool:
    """GNOME's Settings → Accessibility → Seeing → Reduce Animation."""
    try:
        return subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "enable-animations"],
                              capture_output=True, text=True, timeout=1).stdout.strip() == "false"
    except (OSError, subprocess.TimeoutExpired):
        return False


def _windows_animations_off() -> bool:
    """Windows' "Animation effects" switched off: its Reduce Motion."""
    import ctypes
    animations = ctypes.c_int(1)
    try:
        if not ctypes.windll.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(animations), 0):
            return False
    except (AttributeError, OSError):
        return False
    return not animations.value


_reduced = None  # looked up the first time something animates (asking `defaults` costs ~10 ms)


saving = False  # (Low Power Mode: everything just appears too. power_saver.py)


def forget(*_):
    """Reduce Motion was turned on or off (it was asked about once, and heard of at the next start): looked up again."""
    global _reduced
    _reduced = None


def reduced() -> bool:
    global _reduced
    if _reduced is None:
        _reduced = _reduce_motion()
    return _reduced or saving


# Each animation going, with what it calls. Qt goes on with one whose window Python has no more use for (closed, say, and
# still fading), and Python, tidying up, would take apart what it calls first: a crash as it ended.
_going = {}


def _hold(animation=None, *calls):
    for other in [a for a in _going if sip.isdeleted(a) or a.state() == QVariantAnimation.State.Stopped]:
        del _going[other]
    if animation is not None:
        _going[animation] = calls


def animate(owner, start, end, on_value, ms=NORMAL, done=None, easing=QEasingCurve.Type.OutCubic):  # (or spring())
    """Run on_value(v) from start to end over ms, then done(). Replaces any animation `owner` was
    already running, so a quick second click picks up from wherever the first one got to."""
    previous = getattr(owner, "_pb_animation", None)
    if previous is not None:
        previous.stop()
        # (gone, not kept: each one was a child of its owner for good, one more for every hover and slide, all session)
        if not sip.isdeleted(previous):
            previous.deleteLater()
        owner._pb_animation = None
    if ms <= 0 or reduced():
        on_value(end)
        if done:
            done()
        return None
    animation = QVariantAnimation(owner, startValue=float(start), endValue=float(end), duration=ms)
    animation.setEasingCurve(easing)
    animation.valueChanged.connect(on_value)
    if done:
        animation.finished.connect(done)
    owner._pb_animation = animation
    animation.start()
    _hold(animation, on_value, done)
    animation.finished.connect(_let_go)
    return animation


def _let_go():
    """(One's ended: those that have aren't held any more, once it's done with what it was calling.)"""
    QTimer.singleShot(0, _hold)


def stop(owner):
    """Stop what animate() is running on `owner`, where it's got to (a drag taking over from a glide, say)."""
    previous = getattr(owner, "_pb_animation", None)
    if previous is not None:
        previous.stop()


def fade(widget, show, ms=FAST, done=None):
    """Fade a widget in (showing it first) or out (hiding it at the end). Reversing half-way picks up
    from the current opacity."""
    effect = widget.graphicsEffect()
    if not isinstance(effect, QGraphicsOpacityEffect):
        if effect is not None:  # it already has another effect (a shadow): no fading, just show/hide
            widget.setVisible(show)
            if done:
                done()
            return
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
    was_fading_out = getattr(widget, "_pb_fade_target", True) is False
    if show:
        start = effect.opacity() if widget.isVisible() and was_fading_out else 1.0 if widget.isVisible() else 0.0
        widget.show()
    else:
        start = effect.opacity()
    widget._pb_fade_target = show

    def finished():
        if not show:
            widget.hide()
            effect.setOpacity(1.0)
        if done:
            done()
    animate(widget, start, 1.0 if show else 0.0, effect.setOpacity, ms, finished)


class SidebarSlide:
    """The sidebar sliding away (or back): a picture of it moves over a picture of what's left
    behind, while the real layout has already changed underneath. Moving pictures instead of the
    widgets keeps the tab titles from squashing and reflowing on the way. With no picture of what's
    behind (behind_image None), the sidebar's slides over the real thing instead: going away, the page
    has just been made wider and hasn't drawn its new part yet, so a picture of it would be an empty box."""

    def __init__(self, window, rect, sidebar_image, behind_image, showing, done=None, hold=False, right=False):
        from PyQt6.QtCore import QPointF
        from PyQt6.QtGui import QPainter
        from PyQt6.QtWidgets import QWidget

        class Cover(QWidget):
            def paintEvent(cover, event):
                p = QPainter(cover)
                if behind_image is not None:
                    p.drawPixmap(QPointF(0, 0), behind_image)
                p.drawPixmap(QPointF(cover.offset if right else -cover.offset, 0), sidebar_image)  # (off its own edge)
                p.end()

        self.cover = Cover(window)
        self.cover.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.cover.offset = rect.width() if showing else 0
        self.cover.setGeometry(rect)
        self.cover.show()
        self.cover.raise_()

        def step(value):
            self.cover.offset = value
            self.cover.update()

        def finished():
            self.cover.hide()
            self.cover.deleteLater()
            if done:
                done()
        if not hold:  # hold: just stand still over the strip until the caller replaces it
            animate(self.cover, self.cover.offset, 0 if showing else rect.width(), step, NORMAL, finished)


class SidebarArrival:
    """The sidebar sliding back in, all of one piece, pushing the page along: pictures over the real layout, which has
    changed underneath already (so the page's own work of getting narrower isn't seen). The page's picture is squeezed
    into the room it has left, as the page will be (only pushed, a page centered in its window, as most are, ended half the
    sidebar's width from where it then was), and as it settles it gives way to the page itself.
    First it holds still, the old look over everything; go() starts it once there's a picture of the sidebar.
    Core Animation moves them where it can (hold_picture), as redrawing a whole window's picture each frame is slow; Qt
    does where it can't. `area`: the page's and the sidebar's, in `host`; `pushed`: how far the page's edge goes.
    `ground(painter)`: the window's own background, over all of `area`."""

    def __init__(self, host, area, width, pushed, before, ground, right=False):
        from PyQt6.QtCore import QObject, QPoint, QRect, QRectF
        from PyQt6.QtGui import QPainter
        from PyQt6.QtWidgets import QWidget
        self.host, self.right, self.pushed = host, right, pushed
        self.there = 0.0  # (how far in it is, 0 to 1)
        self.over, self._done, self._ground = False, None, ground
        self.at = area.translated(host.mapTo(host.window(), QPoint(0, 0)))
        self.strip = QRect(area.width() - width if right else 0, 0, width, area.height())
        self.page = hold_picture(host.window(), self.at, before, longest_ms=NORMAL + COVER_GRACE_MS) \
            if _native("eclipse_native_move_held") is not None else 0
        self.held = [self.page] if self.page else []
        self.cover = None
        if self.page:
            self._mover = QObject(host)  # (what else moves with them is still moved from here)
            return

        class Cover(QWidget):
            sidebar = None

            def paintEvent(cover, event):
                p = QPainter(cover)
                if self.there:  # (where the sidebar's going: not the real one, there already)
                    p.setClipRect(self.strip)
                    ground(p)
                    p.setClipping(False)
                p.setOpacity(min((1 - self.there) / GIVES_WAY, 1.0))
                p.drawPixmap(QRectF(0 if right else self.there * pushed, 0, area.width() - self.there * pushed,
                                    area.height()), before, QRectF(before.rect()))
                p.setOpacity(1)
                if cover.sidebar is not None:
                    away = round((1 - self.there) * width)
                    p.drawPixmap(self.strip.x() + (away if right else -away), 0, cover.sidebar)
                p.end()

        self.cover = self._mover = Cover(host)
        self.cover.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.cover.setGeometry(area)
        self.cover.show()
        self.cover.raise_()

    def picture(self, take):
        """take(), without its own pictures in the way."""
        if self.cover is None:
            return take()
        self.cover.hide()
        found = take()
        self.cover.show()
        return found

    def go(self, sidebar, along, done):
        """along(0 to 1): what moves with it. done(): it's there (or it was cut short)."""
        from PyQt6.QtGui import QPainter, QPixmap
        self._done = done

        def step(value):
            self.there = value
            if self.cover is not None:
                self.cover.update()
            along(value)
        if self.cover is not None:
            self.cover.sidebar = sidebar
        else:
            window, strip = self.host.window(), self.strip.translated(self.at.topLeft())
            back = QPixmap(sidebar.size())
            back.setDevicePixelRatio(sidebar.devicePixelRatio())
            p = QPainter(back)
            p.translate(-self.strip.topLeft())
            self._ground(p)
            p.end()
            longest = NORMAL + COVER_GRACE_MS
            away = strip.translated(strip.width() if self.right else -strip.width(), 0)
            arriving = hold_picture(window, away, sidebar, longest_ms=longest)
            self.held += [arriving, hold_picture(window, strip, back, longest_ms=longest)]  # (the last one lowest)
            narrow = self.at.adjusted(0, 0, -self.pushed, 0) if self.right else self.at.adjusted(self.pushed, 0, 0, 0)
            _move_held(self.page, 0, narrow, NORMAL, 1 - GIVES_WAY ** (1 / 3))  # (in time: it eases out)
            _move_held(arriving, self.page, strip, NORMAL, 1)
        animate(self._mover, 0.0, 1.0, step, NORMAL, self.finish)
        QTimer.singleShot(NORMAL + COVER_GRACE_MS, self.finish)  # (a picture left over the window is the window frozen)

    def finish(self):
        if self.over:
            return
        self.over = True
        done, self._done = self._done, None
        if done is not None:
            done()
        for number in self.held:
            fade_held(number, 0)
        if not sip.isdeleted(self._mover):
            stop(self._mover)
            if self.cover is not None:
                self.cover.hide()
            self._mover.deleteLater()


def crossfade(host, widget, change, ms=FAST + 40):
    """Run change() (which rearranges `widget`), fading a picture of how it looked away over the
    new arrangement, so it doesn't jump (or flash half laid out on the way)."""
    if reduced() or not widget.isVisible() or not host.isVisible():
        change()
        return
    from PyQt6.QtCore import QPoint, QRect
    from PyQt6.QtGui import QPainter
    from PyQt6.QtWidgets import QWidget

    rect = QRect(widget.mapTo(host, QPoint(0, 0)), widget.size())
    picture = host.grab(rect)

    class Cover(QWidget):
        opacity = 1.0

        def paintEvent(cover, event):
            p = QPainter(cover)
            p.setOpacity(cover.opacity)
            p.drawPixmap(0, 0, picture)
            p.end()

    cover = Cover(host)
    cover.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    cover.setGeometry(rect)
    cover.show()
    cover.raise_()
    change()

    def step(value):
        cover.opacity = value
        cover.update()
    animate(cover, 1.0, 0.0, step, ms, lambda: (cover.hide(), cover.deleteLater()))

    def gone_anyway():
        # A picture of the window left over it was the window frozen (a fade that never got to its end, however
        # that came about): gone a moment after it should have, whatever happened to its fade
        if sip.isdeleted(cover) or not cover.isVisible():
            return
        cover.hide()
        cover.deleteLater()
    QTimer.singleShot(ms + COVER_GRACE_MS, gone_anyway)


def leave(widget, ms=FAST):
    """Something over the page going away: hidden now (so nothing about it has to wait), a picture of it fading where
    it was. Things that eased in went in a single frame."""
    if reduced() or not widget.isVisible() or widget.isWindow():
        widget.hide()
        return
    from PyQt6.QtCore import QPoint, QRect
    from PyQt6.QtGui import QPainter
    from PyQt6.QtWidgets import QWidget
    host, window = widget.parentWidget(), widget.window()
    picture = widget.grab()
    held = hold_picture(window, QRect(widget.mapTo(window, QPoint(0, 0)), widget.size()), picture)
    if held:  # (faded by the render server: nothing of the page under it is drawn again for it)
        widget.hide()
        fade_held(held, ms)
        return

    class Leaving(QWidget):
        opacity = 1.0

        def paintEvent(leaving, event):
            p = QPainter(leaving)
            p.setOpacity(leaving.opacity)
            p.drawPixmap(0, 0, picture)
            p.end()

    leaving = Leaving(host)
    leaving.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    leaving.setGeometry(widget.geometry())
    leaving.show()
    leaving.raise_()
    widget.hide()

    def step(value):
        leaving.opacity = value
        leaving.update()
    animate(leaving, 1.0, 0.0, step, ms, lambda: (leaving.hide(), leaving.deleteLater()))


GIVES_WAY = 0.06  # (of the way in, at the end)
COVER_GRACE_MS = 1000  # (after a crossfade's fade should have ended, its picture's taken away whatever happened)


def fade_away(window, host, change, ms=FAST + 40, later=0):
    """crossfade, with the fading picture drawn by Core Animation where it can be (macOS, the native pages built):
    Qt's fades by repainting the whole window under it every frame, on the main thread (35–50 ms a frame on a big
    window), and a swipe between Spaces lands with one, just as the next swipe often starts. Here the picture's
    handed over once and the render server fades it. Qt's crossfade where it can't.

    later: change() that many ms on, the picture already over the window (a frame each, not one long one). Says
    whether it's still to come."""
    if reduced() or not host.isVisible() or not window.isVisible():
        change()
        return
    fade = _native_fade()
    if fade is None:
        crossfade(host, host, change, ms)
        return
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QImage
    rect = host.rect().translated(host.mapTo(window, QPoint(0, 0)))
    # (of the window, not `host` alone: what's the window's own over it, its buttons or a toast, is under the picture
    # too, and went out while it faded)
    image = window.grab(rect).toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    # (its pixels where Qt has them: copied once, into the layer's picture)
    done = fade(int(window.winId()), int(image.constBits()), image.width(), image.height(), image.bytesPerLine(),
                rect.x(), rect.y(), rect.width(), rect.height(), ms / 1000)
    if not done:
        crossfade(host, host, change, ms)
        return
    if later:
        QTimer.singleShot(later, lambda: None if sip.isdeleted(window) else change())
        return True
    change()


def _native(name):
    """One of the native pages' picture functions (native/Sources/Fade.swift), or None (not macOS, not built, or an
    older build without it)."""
    if sys.platform != "darwin":
        return None
    from . import native
    lib = native._load() if native.available() else None
    found = getattr(lib, name, None) if lib is not None else None
    if found is not None:
        import ctypes
        picture = [ctypes.c_size_t, ctypes.c_void_p, ctypes.c_long, ctypes.c_long, ctypes.c_long,
                   ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double]
        found.argtypes, found.restype = {
            "eclipse_native_fade_picture": (picture + [ctypes.c_double], ctypes.c_bool),
            "eclipse_native_hold_picture": (picture + [ctypes.c_double, ctypes.c_double], ctypes.c_long),
            "eclipse_native_fade_held": ([ctypes.c_long, ctypes.c_double], ctypes.c_bool),
            "eclipse_native_move_held": ([ctypes.c_long] * 2 + [ctypes.c_double] * 6, ctypes.c_bool),
        }[name]
    return found


def _native_fade():
    return _native("eclipse_native_fade_picture")


def hold_picture(window, rect, picture, radius=0, longest_ms=1000) -> int:
    """`picture` (a QPixmap) held over `rect` of `window` by Core Animation, under its native views, till
    fade_held(): its number, or 0 where it can't be (not macOS, the native pages not built, Reduce Motion)."""
    hold = _native("eclipse_native_hold_picture")
    if hold is None or reduced() or not window.isVisible() or picture.isNull():
        return 0
    from PyQt6.QtGui import QImage
    image = picture.toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    return hold(int(window.winId()), int(image.constBits()), image.width(), image.height(), image.bytesPerLine(),
                rect.x(), rect.y(), rect.width(), rect.height(), radius, longest_ms / 1000) or 0


def _move_held(number, over, rect, ms, fades):
    """A held picture moved to `rect` of its window in `ms`, over the held one `over`; fading from `fades` of that time."""
    move = _native("eclipse_native_move_held")
    if move is not None and number:
        move(number, over, rect.x(), rect.y(), rect.width(), rect.height(), ms / 1000, fades)


def fade_held(number, ms):
    """A picture hold_picture() put up, faded away in `ms` (0: gone at once)."""
    fade = _native("eclipse_native_fade_held")
    if fade is not None and number:
        fade(number, ms / 1000)


class FadesIn:
    """Mixin for panel windows (Settings, the Library, Downloads…): a quick fade in when one appears,
    instead of popping up. It starts see-through before it's ever drawn, so nothing flashes. Esc closes one, and
    Ctrl+W: the browser window's own Close Tab doesn't reach them. (Esc empties a search in it first.)"""

    esc_closes = True

    def keyPressEvent(self, event):
        if not self.isWindow():
            super().keyPressEvent(event)
        elif event.matches(QKeySequence.StandardKey.Close):
            self.close()
        elif event.key() == Qt.Key.Key_Escape and self.esc_closes:
            search = getattr(self, "search", None)
            if isinstance(search, QLineEdit) and search.text():
                search.clear()
            else:
                self.close()
        else:
            super().keyPressEvent(event)

    def __init__(self, *args):
        super().__init__(*args)
        if sys.platform == "linux":
            from . import linux_panel
            linux_panel.dress(self)

    def setVisible(self, visible):
        appearing = visible and not self.isVisible() and self.isWindow() and not reduced()
        first = visible and sys.platform == "linux" and self.isWindow() and not self.isVisible()
        if first:  # (before it's shown: the desktop leaves a window that says where it goes there)
            from . import linux_panel, linux_system
            linux_panel.make_room(self)
            linux_system.put_over(self)
        if appearing:
            self.setWindowOpacity(0.0)
        super().setVisible(visible)
        if first:
            linux_system.come_with(self)
        if appearing:
            animate(self, 0.0, 1.0, self.setWindowOpacity, FAST + 30)

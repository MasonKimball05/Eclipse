# The last picture of a page that's gone, given back. Qt WebEngine on a Mac (6.12, and its newest code) never lets go of
# the last picture it drew of a page (issue 343): 6 MB for a small window and 16 for a big one, each time a tab closes,
# sleeps or goes to another site, which gives it a new surface to draw on. native/Sources/LastPicture.swift notes the
# textures each surface makes, and empties the one it leaves a second after the surface is gone.
#
# watch(view), once for each view made: webview.py, webengine.new_view and reader.py do. Where the native library isn't
# there (or is older than this), nothing happens here, and letting_go.py still sees to pages that close and sleep.

import ctypes
import sys
from functools import partial
from itertools import count

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, Qt, QTimer

GONE_MS = 1000  # (after its surface: by then nothing's still drawing with it)

_numbers = count(1)
_lib = None
_tried = False
_watcher = None


def _load():
    """The native library, noting textures by now; None where it can't."""
    global _lib, _tried
    if _tried:
        return _lib
    _tried = True
    if sys.platform != "darwin":
        return None
    from . import macos, native
    lib = native.library() if macos._cocoa() else None  # (even with the native pages turned off: this isn't one)
    if lib is None:
        return None
    try:  # (apart from native.py's own: a library without these still draws every native page)
        lib.eclipse_picture_watch.restype = ctypes.c_bool
        lib.eclipse_picture_drawing.argtypes = [ctypes.c_int32]
        lib.eclipse_picture_drawing.restype = None
        lib.eclipse_picture_gone.argtypes = [ctypes.c_int32]
        lib.eclipse_picture_gone.restype = ctypes.c_int32
        lib.eclipse_picture_emptied.restype = ctypes.c_int64
        if lib.eclipse_picture_watch():
            _lib = lib
    except AttributeError:
        pass
    return _lib


def emptied() -> int:
    """Bytes given back since Eclipse opened."""
    return _lib.eclipse_picture_emptied() if _lib is not None else 0


class _Watcher(QObject):
    """Sees each surface a view is given (a new one for each site)."""

    def eventFilter(self, view, event):
        if event.type() == QEvent.Type.ChildAdded and event.child().isWidgetType():
            QTimer.singleShot(0, lambda: self.look(view))  # (it isn't all there yet)
        elif event.type() == QEvent.Type.ParentChange:
            self.look(view)  # (in another window now, perhaps: before it's drawn there)
        return False

    def look(self, view):
        if sip.isdeleted(view):
            return
        from PyQt6.QtQuickWidgets import QQuickWidget
        for surface in view.findChildren(QQuickWidget):
            number = surface.property("eclipsePicture")
            if not number:
                number = next(_numbers)
                surface.setProperty("eclipsePicture", number)
                surface.destroyed.connect(partial(self._gone, number))
            self._follow(surface, number)

    def _follow(self, surface, number):
        """Hear as `surface` draws. What it draws with is made anew each time it's in another window (a Peek opened as
        a tab, a tab taken to a window of its own)."""
        if sip.isdeleted(surface):
            return
        window = surface.quickWindow()
        if window is None or window.property("eclipsePicture"):
            return
        window.setProperty("eclipsePicture", number)
        window.beforeSynchronizing.connect(partial(_lib.eclipse_picture_drawing, number), Qt.ConnectionType.DirectConnection)
        window.afterSynchronizing.connect(partial(_lib.eclipse_picture_drawing, 0), Qt.ConnectionType.DirectConnection)
        # (later: this may be the surface itself going, and it's half gone by now)
        window.destroyed.connect(lambda *_: QTimer.singleShot(0, lambda: self._follow(surface, number)))

    def _gone(self, number, *_):
        QTimer.singleShot(GONE_MS, lambda: _lib.eclipse_picture_gone(number))


def watch(view):
    global _watcher
    if _load() is None:
        return
    if _watcher is None:
        _watcher = _Watcher()
    view.installEventFilter(_watcher)
    _watcher.look(view)

# Something that waits (a program, a big file, the network), done on a thread, with what it found given back on the app's own.
#
# A thread never touches anything a window owns. It did, signaling to an object of the window's: one that's gone already says
# so, but one that's going just then was used as it was freed, and Eclipse crashed.

import threading

from PyQt6 import sip
from PyQt6.QtCore import QObject, pyqtSignal

from .refused import Refused


class _Box(QObject):
    """Where threads leave what's to be done on the app's own. Nobody's, so it never goes."""
    left = pyqtSignal(object)


_box = _Box()
_box.left.connect(lambda call: call())


def tell(owner, call):
    """From any thread: call() on the app's own, unless `owner` (a QObject) is gone by then."""
    _box.left.emit(lambda: None if sip.isdeleted(owner) else call())


class Errand(QObject):
    def run(self, work, done, failed):
        """`work()` on a thread, then done(what it gave), or failed(why not, in words)."""
        def go():
            try:
                result, then = work(), done
            except Refused as why:
                result, then = str(why), failed
            except Exception as error:  # noqa: BLE001 (whatever it is, nothing's to wait for ever)
                result, then = f"That didn't work: {type(error).__name__}", failed
            tell(self, lambda: then(result))
        threading.Thread(target=go, name="errand", daemon=True).start()

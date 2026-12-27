# Something that waits (a program, a big file, the network), done on a thread, with what it found given back on the app's own.

import threading

from PyQt6.QtCore import QObject, pyqtSignal

from .refused import Refused


class Errand(QObject):
    _back = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._back.connect(lambda then: then())

    def run(self, work, done, failed):
        """`work()` on a thread, then done(what it gave), or failed(why not, in words)."""
        def go():
            try:
                result, then = work(), done
            except Refused as why:
                result, then = str(why), failed
            except Exception as error:  # noqa: BLE001 (whatever it is, nothing's to wait for ever)
                result, then = f"That didn't work: {type(error).__name__}", failed
            try:
                self._back.emit(lambda: then(result))
            except RuntimeError:
                pass  # (Eclipse is closing)
        threading.Thread(target=go, name="errand", daemon=True).start()

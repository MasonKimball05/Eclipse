# Quitting: which quits are Eclipse's own (an update restarting it, a backup put back), so that nothing's asked then.
# Qt says the same thing for those, ⌘Q and the Dock's Quit, so whoever quits from code says so first.

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

GIVEN_UP_MS = 10_000  # still here after this long: the quit was called off, and the next ⌘Q is yours again

_own = False


def own() -> bool:
    return _own


def expected():
    """Eclipse is about to quit by itself (or has already asked you): let it."""
    global _own
    _own = True
    QTimer.singleShot(GIVEN_UP_MS, given_up)


def given_up():
    global _own
    _own = False


def quit_now():
    expected()
    QApplication.instance().quit()

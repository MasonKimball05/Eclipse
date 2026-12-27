# Checking it's you, before Eclipse shows or fills in what it keeps: passwords, cards, passkeys. A Mac asks for Touch ID
# or its password (macos.py). Linux has nothing like that an app can count on, so there Eclipse asks for your recovery
# PIN (recovery.py), once you've set one: without one, nothing's asked, and Settings says so.
#
# It's a question at Eclipse's own door: what you keep is still locked with a key in the desktop's keyring, which other
# programs you run could ask for. Changing the PIN needs the old one (passwords_page.py), or this would keep nobody out.

import sys
import threading

from PyQt6 import sip
from PyQt6.QtCore import QObject, pyqtSignal

from . import macos, recovery

LINUX = sys.platform == "linux"
_open = None  # (the box that's asking, one at a time)


def by_pin() -> bool:
    """Whether it's the recovery PIN that's asked for. (Set is enough, though its key isn't on this computer: the PIN's
    checked against what was saved with it. Were the key wanted too, taking it away would open the door.)"""
    return LINUX and recovery.is_set()


def can() -> bool:
    return macos.can_verify_owner() or by_pin()


def asks_for() -> str:
    """What saved passwords and cards ask for here, for a sentence ("": nothing does, so nothing may say it does. On
    Windows, only passkeys are checked, by Windows Hello: passkeys.check_owner)."""
    return "Touch ID" if sys.platform == "darwin" else "your recovery PIN" if can() else ""


def ask(parent, reason: str, done) -> bool:
    """Check it's you ("fill your card on example.com"): done(bool), later, on a thread of macOS's or on Qt's. False if
    it can't be asked."""
    if macos.can_verify_owner():
        return macos.verify_owner(reason, done)
    if not by_pin():
        return False
    _ask_pin(parent, reason, done)
    return True


class _Checked(QObject):
    done = pyqtSignal(bool)


def _ask_pin(parent, reason, done):
    global _open
    from . import linux_box
    if _open is not None and not sip.isdeleted(_open):
        _open.reject()  # (the question before this one: not answered)

    class PinBox(linux_box.Box):
        def __init__(self):
            super().__init__(parent, "Checking It's You", f"Enter your recovery PIN to {reason}.", ["Continue", "Cancel"],
                             field={"secret": True, "placeholder": "Recovery PIN"}, detail=" ")
            self.hint = next(label for label in self.findChildren(linux_box.QLabel) if label.objectName() == "Hint")
            self.result_of = _Checked(self)
            self.result_of.done.connect(self._found)

        def _press(self, number):
            if number:
                self.reject()
                return
            pin = self.field.text()
            if not pin or not self.buttons[0].isEnabled():
                return
            self._busy(True)
            told = self.result_of

            def work():  # (half a second's sums: not on the thread that draws)
                right = recovery.verify(pin)
                try:
                    told.done.emit(right)
                except RuntimeError:
                    pass  # (the box went meanwhile)
            threading.Thread(target=work, daemon=True).start()

        def _busy(self, on):
            self.buttons[0].setEnabled(not on)
            self.field.setReadOnly(on)
            self.hint.setText("Checking…" if on else " ")

        def _found(self, right):
            if not self.isVisible():
                return  # (cancelled while it was looked at)
            if right:
                self.accept()
                return
            self._busy(False)
            self.hint.setText("That isn't your recovery PIN.")
            self.field.selectAll()
            self.field.setFocus()

    box = _open = PinBox()

    def over(result):
        global _open
        if _open is box:
            _open = None
        box.field.clear()
        box.deleteLater()
        done(result == linux_box.QDialog.DialogCode.Accepted)
    box.finished.connect(over)
    box.open()  # (over the window that asked, the rest of Eclipse carrying on)

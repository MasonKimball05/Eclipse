# Eclipse's small questions on Linux, where there's no Mac alert to ask them (prompts.py): a box of its own, in the
# Space's colors, its buttons named for what they do. Qt's own had GNOME's old icons in it, and "No" and "Yes" where
# the question's answer was "Delete".

import sys

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from . import linux_panel
from .theme import make_theme, stylesheet

ours = sys.platform == "linux"  # (the tests that answer Qt's boxes turn it off)
WIDE = 380


def _theme(parent):
    """The colors of the window that's asking, or of the browser window behind it."""
    top = parent.window() if parent is not None else None
    for one in (top, getattr(top, "browser", None), *QApplication.topLevelWidgets()):
        theme = getattr(one, "theme", None)
        if hasattr(theme, "panel_text"):
            return theme
    return make_theme("#8f7bf7")


class Box(QDialog):
    """`buttons`, the last of them the one for backing out. `chosen` is the one pressed, by number (Esc, or closing
    the box, is the last)."""

    def __init__(self, parent, title, text, buttons, *, detail="", field=None, destructive=None, safe=False):
        super().__init__(parent.window() if parent is not None else None)
        self.chosen = len(buttons) - 1
        self.setWindowTitle(title)
        self.setProperty("panel", True)
        theme = _theme(parent)
        red, on_red = ("#e5484d", "#ffffff") if theme.dark else ("#d32f3a", "#ffffff")
        self.setStyleSheet(stylesheet(theme) + f'*[panel="true"] QPushButton#Destructive {{ background: {red}; '
                                               f'color: {on_red}; }}')
        v = QVBoxLayout(self)
        v.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)  # (just big enough for what it says)
        v.setContentsMargins(22, 18, 22, 18)
        v.setSpacing(8)
        for said, name in ((text, ""), (detail, "Hint")):
            if said:
                label = QLabel(said)
                label.setTextFormat(Qt.TextFormat.PlainText)  # (a name in it is whatever a page or a file said)
                label.setWordWrap(True)
                label.setFixedWidth(WIDE)
                label.setObjectName(name)
                v.addWidget(label)
        self.field = None
        if field is not None:
            self.field = QLineEdit(field.get("value", ""))
            self.field.setPlaceholderText(field.get("placeholder", ""))
            self.field.setAccessibleName(text)
            if field.get("secret"):
                self.field.setEchoMode(QLineEdit.EchoMode.Password)
            self.field.selectAll()
            v.addWidget(self.field)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        self.buttons = [QPushButton(label) for label in buttons]
        for number, button in enumerate(self.buttons):
            button.setAutoDefault(False)
            button.clicked.connect(lambda _=False, n=number: self._press(n))
        for number in reversed(range(len(buttons))):  # (backing out on the left, the main one last)
            row.addWidget(self.buttons[number])
        self.buttons[0].setObjectName("Destructive" if destructive == 0 else "Primary")
        if destructive:
            self.buttons[destructive].setObjectName("Destructive")
        v.addSpacing(8)
        v.addLayout(row)
        first = self.buttons[-1] if safe or destructive is not None else self.buttons[0]  # (Return's)
        first.setDefault(True)
        (self.field or first).setFocus()

    def _press(self, number):
        self.chosen = number
        self.accept()


def ask(parent, title, text, buttons, **how) -> tuple[int, str]:
    """(the number of the button pressed, what's typed in its field)."""
    box = Box(parent, title, text, buttons, **how)
    box.exec()
    answer = box.chosen, box.field.text() if box.field is not None else ""
    box.deleteLater()
    return answer


class Dressed(QObject):
    """Every form with OK and Cancel (a password added, an address) in Eclipse's colors too, as it first opens."""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.WindowTitleChange and isinstance(obj, QDialog):
            linux_panel.dress_form(obj)
        elif event.type() == QEvent.Type.Polish:
            if isinstance(obj, QDialogButtonBox):
                dress_buttons(obj)
            elif isinstance(obj, QDialog) and not isinstance(obj, QFileDialog):
                dress(obj)
        return False


def dress_buttons(box):
    for button in box.buttons():
        button.setIcon(QIcon())  # (GNOME's red crosses and green ticks)
        words = button.text().replace("&&", "\0").replace("&", "").replace("\0", "&&")
        if words != button.text():  # (GNOME's "&Close": its C underlined, as nothing else of Eclipse's is)
            button.setText(words)
        if box.buttonRole(button) == QDialogButtonBox.ButtonRole.AcceptRole and not button.objectName():
            button.setObjectName("Primary")
            button.style().unpolish(button)  # (one with its look already, Download Settings', stayed gray)
            button.style().polish(button)


def dress(dialog):
    if dialog.property("dressed"):
        return
    dialog.setProperty("dressed", True)  # (first: its new colors polish it again)
    for box in dialog.findChildren(QDialogButtonBox):  # (before its colors: a button's look goes by its name)
        dress_buttons(box)
    if not dialog.property("panel"):
        dialog.setProperty("panel", True)
        dialog.setStyleSheet(stylesheet(_theme(dialog.parentWidget())))

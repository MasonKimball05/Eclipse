# What a Little window's address suggests as you type it: the rest of a site you use, filled in ahead of you, and pages
# from your history in a list under it, ranked as ⌘T ranks them. ↓ and ↑ go through them, Return opens one.

from PyQt6 import sip
from PyQt6.QtCore import QPoint, QSize, Qt
from PyQt6.QtWidgets import QFrame, QListWidget, QListWidgetItem

from . import storage
from .models import display_host
from .theme import letter_icon

MOST = 6
ROW = 30
URL = Qt.ItemDataRole.UserRole


class Suggestions(QListWidget):
    def __init__(self, little):
        super().__init__(little)
        self.little, self.edit = little, little.url_edit
        self.setObjectName("LittleSuggestions")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # (the address keeps the keys)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setIconSize(QSize(16, 16))
        self.setMouseTracking(True)
        self.setAccessibleName("Suggestions")
        self.itemEntered.connect(self.setCurrentItem)
        self.itemClicked.connect(lambda item: self._open(item))
        self._typed, self._completion = "", None
        self.edit.textEdited.connect(self.typed)
        self.hide()

    def typed(self, text):
        grew = len(text) > len(self._typed) and text.startswith(self._typed)
        self._typed, self._completion = text, None
        if not text.strip() or self.little._private():
            self.hide()
            return
        completion, pages = self.little.browser.command_bar.suggest(text.strip(), MOST)
        if completion is not None and grew and text == text.strip():  # (not while you're deleting)
            self._completion = completion[:2]
            self.edit.setText(completion[0])
            self.edit.setSelection(len(text), len(completion[0]) - len(text))
        self.clear()
        for page in pages:
            host = display_host(page["url"])
            title = " ".join((page.get("title") or "").split())
            item = QListWidgetItem(storage.favicon(page["url"]) or letter_icon(host, self.little.browser.theme.accent),
                                   f"{title}  ·  {host}" if title and title != host else page["url"])
            item.setData(URL, page["url"])
            item.setToolTip(page["url"])
            item.setSizeHint(QSize(0, ROW))
            self.addItem(item)
        self.setCurrentRow(-1)
        self.setVisible(bool(pages))
        self.place()

    def place(self):
        if self.isHidden():
            return
        at = self.edit.mapTo(self.little, QPoint(0, self.edit.height() + 4))
        # (at least a readable width, in a narrow window: it can go under the buttons beside the address)
        left, room = at.x(), self.little.width() - 16
        width = min(max(self.edit.width(), 300), room)
        self.setGeometry(max(min(left, self.little.width() - 8 - width), 8), at.y(), width, self.count() * ROW + 10)
        self.raise_()

    def key(self, key) -> bool:
        """A key pressed in the address: True if it was for the list."""
        if self.isHidden():
            return False
        if key == Qt.Key.Key_Escape:
            self.hide()  # (once more leaves the address)
            return True
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = 1 if key == Qt.Key.Key_Down else -1
            row = self.currentRow() + step
            self.setCurrentRow(-1 if row >= self.count() or row == -1 else self.count() - 1 if row < -1 else row)
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentItem() is not None:
            self._open(self.currentItem())
            return True
        return False

    def chosen(self, text) -> str | None:
        """Return pressed on `text`: the address it was filled in from (its own http or www), if it was."""
        return self._completion[1] if self._completion is not None and text == self._completion[0] else None

    def _open(self, item):
        self._completion = None
        self.edit.setText(item.data(URL))
        self.little._go()

    def put_away(self):
        self._typed, self._completion = "", None
        if not sip.isdeleted(self):
            self.hide()

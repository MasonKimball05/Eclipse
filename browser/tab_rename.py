# Renaming a tab where it is: double-click it in the sidebar and type (in a Space or in a Constellation, pinned or not).
# Return keeps the name, as clicking elsewhere does; Esc doesn't. Nothing typed gives back the page's own title, and a name
# you leave as it was isn't one you gave: the title goes on changing with the page.
#
# One box for both sidebars, over the row: a small window of its own, as Qt can't draw over the native one, and what's typed
# goes to it whatever had the keyboard. (Rename… in a tab's menu asks in a dialog: the way for a Favorite or the collapsed
# sidebar, which have no name to click on.)

import ctypes

from PyQt6.QtCore import QRect, Qt
from PyQt6.QtWidgets import QLineEdit

from .sidebar_common import INDENT, ROW_SPACING, row_font_size, row_icon_size
from .tab_titles import shown_title
from .theme import rgba

LONGEST = 200


class NameBox(QLineEdit):
    def __init__(self, browser, tab, place: QRect):
        """`place`: where the row's name is, on the screen."""
        super().__init__(browser)
        self.browser, self.tab = browser, tab
        self.was, self.done = shown_title(tab, browser.store.settings), False
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMaxLength(LONGEST)
        self.setPlaceholderText(tab.title or "Name")
        self.setAccessibleName("Tab name")
        theme = browser.theme
        self.setStyleSheet(f"QLineEdit {{ background: {rgba(theme.panel)}; color: {rgba(theme.panel_text)}; border: 1px solid "
                           f"{rgba(theme.accent)}; border-radius: 6px; padding: 0 5px; font-size: {row_font_size(13)}px; "
                           f"font-weight: 500; selection-background-color: {rgba(theme.accent, 0.45)}; "
                           f"selection-color: {rgba(theme.panel_text)}; }}")
        self.setText(self.was)
        self.selectAll()
        self.setGeometry(place)
        self.returnPressed.connect(self.close)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.done = True
            self.close()
            return
        super().keyPressEvent(event)

    def hideEvent(self, event):
        super().hideEvent(event)
        if not self.done:  # (Return, or a click elsewhere)
            self.done = True
            name = " ".join(self.text().split())
            if name != self.was:
                self.browser.name_tab(self.tab, name)


def _keys_to_qt(window):
    """macOS gives a popup no keys: they go to what has the keyboard in the window under it, and Qt hands them on, if that's
    a view of its own. The native sidebar, clicked, mustn't be what has it."""
    from . import macos
    if macos._cocoa():
        view = ctypes.c_void_p(int(window.winId()))
        macos._send(macos._send(view, "window"), "makeFirstResponder:", view, restype=ctypes.c_bool, argtypes=(ctypes.c_void_p,))


def rename_at(browser, tab, row: QRect, depth=0, away=False):
    """The box over the name in a row, which is at `row` on the screen."""
    start = 10 + depth * INDENT + row_icon_size() + ROW_SPACING - 8 + (12 if away else 0)
    tall = min(row.height() - 4, 28)
    place = QRect(row.x() + start, row.y() + (row.height() - tall) // 2, max(60, row.width() - start - 5), tall)
    browser.tab_preview.dismiss()
    _keys_to_qt(browser)
    box = browser.name_box = NameBox(browser, tab, place)
    box.show()
    box.setFocus(Qt.FocusReason.PopupFocusReason)

# Two buttons at the end of the sidebar's top row (or of its part of the top bar): the Space's start page, and your
# extensions with a way to browse for more. space_name.py says how many there's room for beside the Space's name: on a
# narrow sidebar the house goes first, then the puzzle piece, and in the sidebar's own row the ⋯ has what's left out.
# Each can be hidden: right-click it, or Settings → General.

from PyQt6.QtCore import QPoint, Qt

from . import motion
from .sidebar_common import IconButton

HOUSE, EXTENSIONS = "sidebar_house", "sidebar_extensions"  # (their settings)


class SidebarButtons:
    """The pair, for one row. `house` and `puzzle` are in the order they're drawn."""

    def __init__(self, feature):
        self.feature, self.window = feature, feature.window
        self.house = IconButton("ph.house", "Start Page (⇧⌘H)", icon_size=17)
        self.puzzle = IconButton("ph.puzzle-piece", "Extensions", icon_size=17)
        self.house.clicked.connect(lambda: self.window.show_start_page())
        self.puzzle.clicked.connect(self.open_extensions)
        for button, setting in ((self.house, HOUSE), (self.puzzle, EXTENSIONS)):
            button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            button.customContextMenuRequested.connect(
                lambda pos, b=button, s=setting: self.hide_menu(b.mapToGlobal(pos), s))
            button.hide()
        self.fitted = []

    def wanted(self) -> list:
        """Those turned on, the one to keep longest first."""
        return [b for b, setting in ((self.puzzle, EXTENSIONS), (self.house, HOUSE)) if self.feature.has(setting)]

    def fit(self, count, now=True):
        """The first `count` of them out (unless they aren't to be `now`)."""
        self.fitted = self.wanted()[:max(count, 0)]
        self.show(now)

    def show(self, now):
        for button in (self.house, self.puzzle):
            out = now and button in self.fitted
            if out and button.isHidden() and self.sliding():
                motion.fade(button, True)  # (as the sidebar's edge comes past: they popped in)
            else:
                button.setVisible(out)
        extensions = self.window.feature("extensions")
        if extensions is not None:
            extensions.fit_puzzle()  # (the address's gives way to this one, or is back)

    def sliding(self) -> bool:
        """The sidebar's on its way in, the top bar's part with it."""
        bar = self.window.feature("top_bar")
        return bar is not None and bar.on and 0 < bar.reach() < 1

    def set_color(self, color):
        self.house.icon_name = "ph.house-fill" if self.window.current_tab is None else "ph.house"  # (you're there)
        self.house.set_color(color)
        self.puzzle.set_color(color)

    def open_extensions(self):
        from .ext.ui import extensions_menu
        menu = self.window._menu(self.puzzle)
        extensions_menu(self.window, menu, self.puzzle)
        menu.exec(self.puzzle.mapToGlobal(QPoint(0, self.puzzle.height() + 4)))

    def hide_menu(self, pos, setting):
        menu = self.window._menu()
        self.window._act(menu, "ph.eye-slash", "Hide This Button", lambda: self.hide(setting))
        menu.exec(pos)

    def hide(self, setting):
        self.feature.set_button(setting, False)
        self.window.toast("Hidden. Settings → General brings it back", lambda: self.feature.set_button(setting, True))

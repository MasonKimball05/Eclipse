# Two or more tabs side by side. (A part of MainWindow, kept in a file of its own: window.py's MainWindow takes it in.
# Its methods use MainWindow's own attributes as if they were written there.)

from . import motion
from .models import Tab, TODAY
from .split import MAX_PANES


class SplitTabs:
    def room_in_split(self) -> bool:
        base = self.current_tab
        return base is not None and len(self.store.split_here(base) or [base]) < MAX_PANES

    def _relayout_split(self):
        # A tab in the visible Split View went away: lay the remaining panes out again
        if self.content.splitting and self.current_tab is not None and self.store.locate(self.current_tab):
            self.activate_tab(self.current_tab)

    def add_to_split(self, tab, base=None):
        base = base or self.current_tab
        if base is None or tab is base or not any(t is tab for t in self.store.visible_tabs()):  # (or it's another Space's)
            self.activate_tab(tab)
            return
        def change():
            if not self.store.add_to_split(base, tab, MAX_PANES):
                self.toast(f"Split View holds up to {MAX_PANES} tabs")
                return
            self.activate_tab(tab)
        motion.crossfade(self.centralWidget(), self.content, change)  # (the panes settle in, not jump)

    def open_in_split(self, url):
        base = self.current_tab
        if base is not None and len(self.store.split_here(base) or []) >= MAX_PANES:
            # (full: told so, before a tab's made for it, which was left behind, never opened, at the top of Today)
            self.toast(f"Split View holds up to {MAX_PANES} tabs")
            return
        tab = Tab(url)
        self.store.add_tab(tab, TODAY, self.store.active_space, 0)
        self.add_to_split(tab, base)

    def remove_from_split(self, tab):
        rest = [t for t in (self.store.split_here(tab) or []) if t is not tab]

        def change():
            self.store.remove_from_split(tab)
            current = self.current_tab
            if current is not None:
                # (the tab taken out was the current one, as a click on its pane's × makes it: the panes left, not
                # it alone, the rest gone from the screen)
                self.activate_tab(rest[0] if current is tab and rest else current)
        motion.crossfade(self.centralWidget(), self.content, change)

    def separate_split(self):
        if self.store.split_here(self.current_tab):
            def change():
                self.store.separate_split(self.current_tab)
                self.activate_tab(self.current_tab)
            motion.crossfade(self.centralWidget(), self.content, change)

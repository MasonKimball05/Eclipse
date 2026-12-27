# The page you're on: back and forward (and their menus), reloading, zoom, Find, copying its address, Reader View
# and the developer tools.
# (A part of MainWindow, kept in a file of its own: window.py's MainWindow takes it in. Its methods use the
# window's own attributes as if they were written there.)

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication

from . import clean_links, webengine
from .devmode import is_dev_url
from .models import TODAY, display_host
from .shortcuts import for_here
from .theme import plain_tip
from .zoom import remember_zoom, step_zoom, zoom_for, zoom_key

HISTORY_MENU = 15  # (pages in the back and forward buttons' menus)


def _short(name: str) -> str:
    return name if len(name) <= 60 else name[:59] + "…"


class CurrentPage:
    def _current_view(self) -> webengine.View | None:
        """The current tab's web page (None for notes and empty tabs)."""
        view = self.current_tab.view if self.current_tab else None
        return view if webengine.is_page(view) else None

    def focus_current(self):
        if self.current_tab is not None and self.current_tab.view is not None:
            self.current_tab.view.setFocus()

    def go_back(self):
        view = self._current_view()
        if view is None:
            return
        if self.back_leaves(view):
            here, before = self.current_tab, self.current_tab.opened_from
            self.activate_tab(before)
            self.close_tab(here)
        else:
            view.back()

    def back_leaves(self, view) -> bool:
        """Whether Back, from the page in `view`, has nowhere left in its tab but the one whose menu opened it (Open Link in
        New Tab): it goes there, and this tab closes. Not once you've pinned it: it's one you're keeping."""
        tab = self.current_tab
        if tab is None or tab.view is not view or tab.opened_from is None or view.history().canGoBack():
            return False
        here, before = self.store.locate(tab), self.store.locate(tab.opened_from)
        return bool(here and before and here[0] == TODAY)

    def go_forward(self):
        if view := self._current_view():
            view.forward()

    def fill_history_menu(self, menu, forward=False, view=None):
        """The pages back (or forward) from this one, nearest first, for the back and forward buttons' menus (held
        down, or right-clicked): pick one to jump straight there. `view`: a Little window's page, rather than the tab you're on."""
        menu.clear()
        view = view or self._current_view()
        history = view.history() if view is not None else None
        items = (history.forwardItems(HISTORY_MENU) if forward else list(reversed(history.backItems(HISTORY_MENU)))) \
            if history is not None else []
        for item in items:
            url = item.url().toString()
            title = item.title() or display_host(url) or url
            action = menu.addAction(title if len(title) <= 60 else title[:59] + "…")
            action.setToolTip(url)
            action.triggered.connect(lambda _=False, it=item: history.goToItem(it))
        if not forward and not items and view is not None and self.back_leaves(view):
            label = self.current_tab.opened_from.label
            menu.addAction("Close and Go Back to " + (label if len(label) <= 40 else label[:39] + "…"), self.go_back)
        elif not items:
            menu.addAction("Nothing further " + ("forward" if forward else "back")).setEnabled(False)

    def history_tip(self, forward=False, view=None) -> str:
        """The Back (or Forward) button's tooltip: the page it goes to. "" with nowhere to go (its own says enough)."""
        view = view or self._current_view()
        history = view.history() if view is not None else None
        there = (history.forwardItems(2) if forward else history.backItems(2)) if history is not None else []
        keys = "(⌘])" if forward else "(⌘[)"
        if not there:
            if forward or view is None or not self.back_leaves(view):
                return ""
            return plain_tip(for_here(f"Close and go back to {_short(self.current_tab.opened_from.label)}  {keys}"))
        item = there[0] if forward else there[-1]
        url = item.url().toString()
        name = _short(item.title() or display_host(url) or url)
        return plain_tip(for_here(f"{'Forward' if forward else 'Back'} to {name}  {keys}")
                         + ("\nRight-click for the pages " + ("after" if forward else "before") if len(there) > 1 else ""))

    def reload(self):
        if view := self._current_view():
            view.reload()

    def hard_reload(self):
        if view := self._current_view():
            webengine.reload_fresh(view.page())

    def zoom(self, direction, view=None):
        """⌘+ / ⌘- / ⌘0. The level is remembered for the site, so it opens that way from now on."""
        view = view if webengine.is_page(view) else self._current_view()
        if not view:
            return
        factor = step_zoom(view.zoomFactor(), direction)
        if factor is None:
            return
        view.setZoomFactor(factor)
        remember_zoom(self.store.settings, view.url(), factor)
        view.zoom_site = zoom_key(view.url())
        self.store.schedule_save()
        if view is not self._current_view():
            return  # (a Little window's page: said in this window, it was said behind it, about a page not here)
        self.sidebar.update_zoom()
        site = zoom_key(view.url())
        self.toast(f"Zoom {round(factor * 100)}%" + (f" for {site.split(':')[0]}" if site else ""))

    def _apply_site_zoom(self, view):
        """A page arrived at a (new) site: use that site's remembered zoom."""
        if view.page().profile().isOffTheRecord():
            return  # (a private window keeps its zoom as you set it, and remembers none: PrivateWindow.zoom)
        site = zoom_key(view.url())
        target = zoom_for(self.store.settings, view.url())
        if abs(view.zoomFactor() - target) > 0.001:  # Qt keeps a view's zoom across sites; we don't
            view.setZoomFactor(target)
        view.zoom_site = site
        if view is self._current_view():
            self.sidebar.update_zoom()

    def copy_url(self, tab=None):
        tab = tab or self.current_tab
        if tab and tab.url:
            QGuiApplication.clipboard().setText(clean_links.for_copy(getattr(tab.view, "original_url", "") or tab.url, self.store.settings))
            self.toast("Copied URL to clipboard")

    def open_find(self):
        if self._current_view():
            self.content.find_bar.open()
        elif hasattr(page := self.current_tab.view if self.current_tab else None, "find_here"):
            page.find_here()  # (a page of Eclipse's own that has a search of its own: a Constellation's)

    def find_in_page(self, text, backward=False):
        if view := self._current_view():
            webengine.find(view.page(), text, backward)

    def toggle_reader(self):
        if self.reader.isVisible():
            self.reader.close_gently()
            return
        view = self._current_view()
        if view is None:
            return
        self.reader.open_for(self.current_tab, view)

    def toggle_dev_console(self):
        view = self._current_view()
        if view is None or not is_dev_url(view.url().toString()):
            self.toast("The console drawer is for pages you're building (localhost, .test, files). "
                       "Use Developer Tools (⌥⌘I) here.")
            return
        self.devmode.toggle_drawer()

    def open_devtools(self):
        view = self._current_view()
        if not view:
            return
        dev = webengine.new_view()
        dev.setPage(webengine.new_page(self.profile, dev))
        dev.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dev.setWindowTitle(f"Developer Tools — {self.current_tab.label}")
        dev.resize(1000, 650)
        view.page().setDevToolsPage(dev.page())
        self._track(dev).show()

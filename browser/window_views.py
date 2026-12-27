# Each tab's web page: which profile it's in, made, wired up, let go of, and what it says as it loads. (A part of
# MainWindow, kept in a file of its own: window.py's MainWindow takes it in. Its methods use MainWindow's own attributes
# as if they were written there.)

from PyQt6 import sip
from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication

from . import dark_pages, macos, memory, prompts, spelling, storage, webengine
from .devmode import is_dev_url
from .models import Folder, Tab, TODAY, walk_tabs
from .webview import build_profile, DEFAULT_PROFILE, WebView

THUMBNAILS = (40, 20)  # (small pictures of pages, for previews and ⌃Tab: 20 without much memory, or in Low Memory Mode)
DARK_PAGE_BLANK = "#1b1b1e"  # (theme.py's page-area color on a dark Space)
STAYED_MS = 3000  # (on a page that changed itself, before it's a visit)
FULL_HISTORY = 50  # (steps a tab's Back and Forward keep: at the last, a new one takes the first one's place)
AUTOPLAY_SETTING = "media_waits_for_click"  # (Settings → Privacy: videos don't play until you click)


def _save_editor(view):
    """A tab that isn't a web page (a note, an easel) keeps its work: saved before it goes. One that can't be saved
    never stops the rest being (quitting saved each in turn, and stopped at the first that failed)."""
    if view is not None and not webengine.is_page(view) and hasattr(view, "save"):
        try:
            view.save()
        except Exception:
            import traceback
            traceback.print_exc()


def _no_part(url: str) -> str:
    return url.partition("#")[0]


def page_address(view) -> str:
    """Where a view's page is, or is going: until it commits (a Peek or Little window opened as a tab at once), its
    address is empty, and a tab made from that was blank (opened again in another Space's profile, from nothing)."""
    url = view.url()
    if url.isEmpty():
        url = view.page().requestedUrl()
    return url.toString()


class WebViews:
    def _register_profile(self, name, profile):
        self._profiles[name] = profile
        profile.downloadRequested.connect(self._on_download)
        self.adblock.attach(profile)
        self.permissions.attach_profile(profile)
        self.passkeys.attach_profile(profile)
        self.passwords.attach_profile(profile)
        self.notifications.attach_profile(profile)
        self.emit("profile_ready", profile)
        spelling.apply([profile], self.store.settings)
        self.apply_autoplay([profile])
        self.apply_pdfs([profile])

    def apply_autoplay(self, profiles=None):
        """Videos and sound wait for a click (Settings → Privacy), or play when a page starts them."""
        wait = self.store.settings.get(AUTOPLAY_SETTING, False)
        if profiles is None:
            profiles = list(self._profiles.values()) + ([self.private.profile] if self.private.profile else [])
        for profile in profiles:
            webengine.wait_for_a_click(profile, wait)

    def apply_pdfs(self, profiles=None):
        """PDFs open in a tab, or download (Settings → Downloads)."""
        self.pdf_tabs.apply(profiles if profiles is not None else
                            list(self._profiles.values()) + ([self.private.profile] if self.private.profile else []))

    def apply_spelling(self) -> bool:
        profiles = list(self._profiles.values()) + ([self.private.profile] if self.private.profile else [])
        return spelling.apply(profiles, self.store.settings)

    def profile_named(self, name):
        if name not in self._profiles:
            self._register_profile(name, build_profile(QApplication.instance(), name))
        return self._profiles[name]

    def profile_for_tab(self, tab):
        loc = self.store.locate(tab)
        space = loc[1] if loc else None  # favorites use the default profile
        return self.profile_named(space.profile if space else DEFAULT_PROFILE)

    def profile_names(self) -> list[str]:
        return sorted({DEFAULT_PROFILE, *(s.profile for s in self.store.spaces), *self._profiles},
                      key=lambda n: (n != DEFAULT_PROFILE, n.lower()))

    def set_space_profile(self, space, name):
        if name is None:
            def named(typed):
                if cleaned := storage.profile_name(typed):
                    self.set_space_profile(space, cleaned)
            prompts.ask_text(self, "New Profile", "Profile name (e.g. Work, School):", named, action="Create")
            return
        if space.profile == name:
            return
        space.profile = name
        for place in (space, *self.store.rooms_in(space)):
            for tab in list(walk_tabs(place.pinned + place.today)):
                self._destroy_view(tab)  # pages reload with the new profile's cookies
        self.store._changed()
        if space is self.store.outer_space:
            self._restore_space_tab()
        self.toast(f"{space.name} now uses the “{name}” profile")

    def create_view(self, profile=None) -> WebView:
        view = WebView(profile or self.profile)
        view.page().dark_rule = lambda url: dark_pages.wanted(self.store.settings, url)
        self.permissions.attach(view)
        self.site_asks.attach(view)
        self.passkeys.attach(view)
        self.passwords.attach(view)
        self.devmode.attach(view)
        self.crashes.attach(view)
        self.certificates.attach(view)
        self.unreachable.attach(view)
        view.urlChanged.connect(lambda _url, v=view: self._apply_site_zoom(v))
        view.loadFinished.connect(lambda _ok, v=view: self._apply_site_zoom(v))  # pages can reset it
        self.emit("view_created", view, None)
        # A site's own Print button: only the main frame's (Qt says a main frame's on both signals: taken from both,
        # the dialog came twice; and a frame's, an ad's, printed the whole page), and only the page you're looking at
        view.printRequested.connect(lambda v=view: self._page_asks_to_print(v))
        view.context_menu_hook = self._extend_context_menu
        self._count_loading(view)
        self._dark_until_painted(view)
        return view

    def _dark_until_painted(self, view):
        """A new page is blank until its first frame (half a second or more: longer for a big site), and Qt
        paints that blank white: on a dark Space, a white flash each time a Space's tab (or a sleeping one) opens.
        So until it's about to draw its first frame, the blank is the page area's own dark color; from then it's
        the web's white again (the color of pages that leave their background to the browser)."""
        if not self.theme.dark:
            return
        page = view.page()
        page.setBackgroundColor(QColor(DARK_PAGE_BLANK))

        def white():
            page.first_paint = None
            if not sip.isdeleted(page):
                page.setBackgroundColor(QColor(Qt.GlobalColor.white))
        page.first_paint = white

        def loaded(_ok):  # (a page in the background doesn't draw: white once it's loaded, whatever)
            view.loadFinished.disconnect(loaded)
            QTimer.singleShot(600, lambda: page.first_paint is not None and white())
        view.loadFinished.connect(loaded)

    @staticmethod
    def _count_loading(view):
        # While a page loads, macOS mustn't nap the app (see macos.busy); once per load, however it ends
        state = {"loading": False}

        def started():
            if not state["loading"]:
                state["loading"] = True
                macos.busy(True)

        def stopped(*_):
            if state["loading"]:
                state["loading"] = False
                macos.busy(False)
        view.loadStarted.connect(started)
        view.loadFinished.connect(stopped)
        view.destroyed.connect(stopped)

    def _ensure_view(self, tab, load=True):
        if tab.view is None and not tab.url.startswith(("http://", "https://", "file:", "about:", "data:")):
            view = self.first("view_for", tab)  # (a feature's own kind of tab: a note, an easel)
            if view is not None:
                tab.view = view
                if hasattr(view, "title_changed"):
                    view.title_changed.connect(lambda title: self._on_title(tab, title))
                tab.title = getattr(view, "title", tab.title)
                self.content.stack.addWidget(view)
                tab.changed.emit()
        if tab.view is None:
            tab.view = self.create_view(self.profile_for_tab(tab))
            self._wire(tab, tab.view)
            self.content.stack.addWidget(tab.view)
            if load and tab.url:
                tab.view.load(QUrl(tab.url))
            tab.changed.emit()
        return tab.view

    def _wire(self, tab, view):
        page = view.page()
        view.urlChanged.connect(lambda url: self._on_url(tab, url))
        view.titleChanged.connect(lambda title: self._on_title(tab, title))
        view.iconChanged.connect(lambda icon: self._on_icon(tab, icon))
        view.loadStarted.connect(lambda: self._on_load_started(tab))
        view.loadProgress.connect(lambda p: tab is self.current_tab and self.content.set_progress(p))
        view.loadFinished.connect(lambda ok: self._on_load_finished(tab, ok))
        page.linkHovered.connect(lambda url: tab is self.current_tab and self._on_link_hovered(url))
        page.newWindowRequested.connect(lambda req: self.handle_new_window(tab, req))
        page.windowCloseRequested.connect(lambda: self.close_tab(tab))
        page.fullScreenRequested.connect(lambda request, v=view: self._on_fullscreen(request, v))
        page.console_message.connect(lambda message: self._on_console(tab, message))
        page.lifecycleStateChanged.connect(lambda _state: tab.changed.emit())  # dim/undim in the sidebar
        page.recentlyAudibleChanged.connect(lambda _audible: self._on_audible(tab))  # the speaker icon
        page.audioMutedChanged.connect(lambda _muted: tab.changed.emit())
        page.findTextFinished.connect(
            lambda r: tab is self.current_tab and self.content.find_bar.show_result(r.activeMatch(),
                                                                                   r.numberOfMatches()))

    def _trim_thumbnails(self):
        while len(self.thumbnails) > memory.kept(*THUMBNAILS):
            self.thumbnails.popitem(last=False)

    def keep_fewer_pictures(self):
        """Low Memory Mode was turned on: the pictures over what it keeps go now."""
        self._trim_thumbnails()
        if getattr(self, "space_pictures", None) is not None:
            self.space_pictures.drop()
        self.emit("keep_fewer_pictures")

    def _destroy_view(self, tab):
        if self._fullscreen and tab.view is not None and tab.view is getattr(self, "_fullscreen_view", None):
            self._set_fullscreen(False)  # its page was the one filling the screen (current or not)
        self.thumbnails.pop(tab.id, None)
        self._places.pop(tab.id, None)
        self.mini_player.release(tab)
        self.emit("view_destroyed", tab)
        view, tab.view = tab.view, None
        tab.opened_from = None  # (its way back went with its page: Back would close it from wherever you'd got to)
        _save_editor(view)
        if view is not None:
            self.content.remove_view(view)
            self.letting_go.close(view)
            tab.changed.emit()  # (its row: unloaded, nothing playing, nothing to close)

    def _on_url(self, tab, url):
        if self.reader.is_open_for(tab) and \
                url.adjusted(QUrl.UrlFormattingOption.RemoveFragment) != getattr(self.reader, "page_url", None):
            # The page under it went somewhere else (back, a redirect, a link in it): left up, Reader went on showing
            # the article from before over it. (Not a #section of the same page)
            self.reader.close_reader()
        blocked = getattr(tab.view.page(), "eclipse_blocked", None) if webengine.is_page(tab.view) else None
        if blocked and url.scheme() in ("data", "about", ""):
            # Space Rules' blocked page, drawn in its place: the tab keeps where it was going (saved as the page's own
            # address, it was lost, Open Anyway the only thing that still had it)
            url = QUrl(blocked)
        elif blocked:
            tab.view.page().eclipse_blocked = None
        another = _no_part(tab.url) != _no_part(url.toString())
        tab.url = url.toString()
        tab.changed.emit()
        if tab is self.current_tab:
            self.sidebar.update_nav()
            if another:
                self.content.find_bar.forget()
        self.store.schedule_save()
        self._changed_itself(tab)
        self.emit("url_changed", tab, url)

    def follow_visits(self, tab) -> list:
        """A Little window's or a Peek's page, in no tab: what's opened there is in your history too. (A link from Mail,
        read and closed, was nowhere to be found again.) `tab` is its stand-in, told its address and title before this.
        Returns the connections, to be cut when the page moves to a tab."""
        view = tab.view
        return [view.loadFinished.connect(lambda ok: self._visited(tab, ok)),
                view.urlChanged.connect(lambda _url: self._changed_itself(tab))]

    def _visited(self, tab, ok):
        """A page finished loading: in your history, and in the pages you've read."""
        page = webengine.is_page(tab.view)
        if page and tab.view.page().profile().isOffTheRecord():
            return
        if ok:
            self.store.record_history(tab.url, tab.title)
            if page:
                self._places[tab.id] = (self._place_in(tab.view), tab.url)
        self.page_index.page_loaded(tab, ok)

    def _changed_itself(self, tab):
        """A page went to another without loading one (a video from YouTube's front page, a file on GitHub): a visit
        too, once you've stayed a moment. Only what a load finished was kept, so none of these were in your history,
        nor in the pages you've read. Not an address the page only rewrote where it stood (a map, as it's moved): that
        adds no step to go Back from."""
        if not tab.url.startswith(("http://", "https://")) or not webengine.is_page(tab.view) \
                or tab.view.page().isLoading() or tab.view.page().profile().isOffTheRecord():
            return
        view, url, when = tab.view, tab.url, self.page_index._generation  # (history cleared meanwhile: left out)

        def stayed():
            if sip.isdeleted(view) or tab.view is not view or view.page().isLoading() or tab.url != url \
                    or when != self.page_index._generation:
                return
            place = self._place_in(view)
            before, place_url = self._places.get(tab.id, (None, ""))
            self._places[tab.id] = (place, url)
            if place == before and place < FULL_HISTORY - 1 or _no_part(url) == _no_part(place_url):
                return
            self.store.record_history(url, tab.title)
            self.page_index.page_changed(tab)
        QTimer.singleShot(STAYED_MS, stayed)

    @staticmethod
    def _place_in(view) -> int:
        return view.history().currentItemIndex()

    def _on_title(self, tab, title):
        tab.title = title
        self.notifications.title_changed(tab)  # "(3) Inbox" → a badge on the tab, and on the Dock
        tab.changed.emit()
        if tab is self.current_tab:
            self.setWindowTitle(tab.label)
            if self.store.settings.get("address_shows_title"):
                self.sidebar.update_nav()  # (the address shows the page's title: a new one, as it comes)
        self.store.schedule_save()

    def _want_icons(self):
        """Icons for your own tabs' sites: not for a Live Folder's items (a feed's links are sites you
        haven't chosen to visit), nor for pages you're building (localhost: one icon for every port)."""
        store = self.store

        def own(nodes):
            for node in nodes:
                if isinstance(node, Folder):
                    if not node.live:
                        yield from own(node.children)
                else:
                    yield node
        tabs = [*store.favorites, *(t for space in store.everywhere for t in own(space.pinned)),
                *(t for space in store.everywhere for t in own(space.today))]
        self.favicons.want([u for u in (t.home_url or t.url for t in tabs) if not is_dev_url(u)])

    def _icon_fetched(self, home):
        host = QUrl(home).host().lower().removeprefix("www.")
        for tab in self.store.all_tabs():
            if QUrl(tab.url).host().lower().removeprefix("www.") == host:
                tab.changed.emit()

    def _on_icon(self, tab, icon):
        storage.save_favicon(tab.url, icon)
        tab.changed.emit()

    def _on_load_started(self, tab):
        tab.loading = True
        if tab is self.current_tab:
            self.content.set_progress(5)

    def _note_scroll(self, tab):
        """Where its page is scrolled to, kept with the tab: a page that sleeps, or comes back after a
        restart, reloads at the top otherwise."""
        view = tab.view
        if not webengine.is_page(view) or not tab.url:
            return
        if not webengine.is_awake(view.page()) or self.letting_go.holds(view):
            return  # (asleep: what it noted before it slept still stands)
        at = view.page().scrollPosition()
        tab.scroll = {"url": view.url().toString(), "x": round(at.x()), "y": round(at.y())} if at.y() > 40 or at.x() > 40 else None

    def _put_scroll_back(self, tab):
        scroll, view = tab.scroll, tab.view
        if not scroll or not webengine.is_page(view):
            return
        tab.scroll = None  # (once, on the first load: after that it's wherever you scroll it)
        if view.url().toString() != scroll.get("url"):
            return  # it ended up somewhere else
        x, y = int(scroll.get("x", 0)), int(scroll.get("y", 0))
        page = view.page()
        if page.scrollPosition().y() > 40:
            return  # it scrolled itself (an anchor, the site's own restore): leave it
        script = f"window.scrollTo({x}, {y})"
        page.runJavaScript(script)
        # A page that grows as it loads (images, feeds) may not be tall enough yet: once more, shortly
        QTimer.singleShot(450, lambda v=view: not sip.isdeleted(v) and v.page().scrollPosition().y() < y - 40
                          and v.page().runJavaScript(script))

    def _on_load_finished(self, tab, ok):
        tab.loading = False
        if ok and tab.scroll:
            self._put_scroll_back(tab)
        self._visited(tab, ok)
        if tab is self.current_tab:
            self.content.set_progress(100)
            self.sidebar.update_nav()
            self.content.find_bar.page_loaded()
        self.mini_player.page_loaded(tab)  # (a floated tab that went to a new page: its video again, or back)
        self.emit("load_finished", tab, ok)

    def adopt_view(self, view, space=None, split=False):
        """Take a live view from a Little window and make it a Today tab: in `space` (this one, unless given), or
        beside the tab you're on (`split`). Returns the tab."""
        beside = self.current_tab if split and self.room_in_split() else None
        space = space if space in self.store.everywhere and beside is None else self.store.active_space
        tab = Tab(page_address(view), view.title())
        self.store.add_tab(tab, TODAY, space, 0)
        show = self.activate_tab if beside is None else lambda new: self.add_to_split(new, beside)
        if view.page().profile() is not self.profile_for_tab(tab):
            # This Space signs in with another profile: the page opens again there, rather than its
            # sign-ins landing in the wrong one
            self.letting_go.close(view)
            show(tab)
        else:
            tab.view = view
            self._places[tab.id] = (self._place_in(view), tab.url)  # (its visit's kept already)
            self._wire(tab, view)
            self.content.stack.addWidget(view)
            show(tab)
        # (shown too: put away with the red button, or minimized, it stayed so, and the page seemed to vanish)
        self.bring_to_front()
        return tab

    def _stop_watching(self, slot):
        try:
            self.store.structure_changed.disconnect(slot)
        except TypeError:
            pass  # (already done)

    def _on_console(self, tab, message):
        """A page said something on the console that might be for us (Zap's picks, the store's Add button)."""
        for feature in list(self.features.values()):
            if feature.console_message(tab, message):
                return

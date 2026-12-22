# Mute This Site: every page of a site quiet, in any tab, panel or window, now and whenever it's opened again, until you
# unmute it. For exactly that site, as zoom is (muting google.com leaves meet.google.com alone). A tab can still be
# unmuted by itself, till it goes to another site and back.

from PyQt6 import sip
from PyQt6.QtWebEngineCore import QWebEnginePage

from .features import Feature
from .models import display_host
from .zoom import zoom_key

SETTING = "muted_sites"


class SiteMute(Feature):
    name = "site_mute"

    def __init__(self, window):
        super().__init__(window)
        self._pages = {}  # page: {"site": where it is, "ours": whether this muted it (not you)}
        self._changing = False

    def sites(self) -> list:
        kept = self.window.store.settings.get(SETTING)
        return [s for s in kept if isinstance(s, str)] if isinstance(kept, list) else []

    def is_muted(self, url) -> bool:
        key = zoom_key(url)
        return key is not None and key in self.sites()

    @staticmethod
    def can(tab) -> bool:
        return tab is not None and zoom_key(tab.url) is not None

    def view_created(self, view, tab):
        page = view.page()
        self._pages[page] = {"site": None, "ours": False}
        page.destroyed.connect(lambda _=None, p=page: self._pages.pop(p, None))
        page.urlChanged.connect(lambda url, p=page: self._moved(p, url))
        page.audioMutedChanged.connect(lambda _muted, p=page: self._by_hand(p))
        page.lifecycleStateChanged.connect(lambda state, p=page: self._slept(p, state))

    def _mute(self, page, on):
        self._changing = True
        page.setAudioMuted(on)
        self._changing = False

    def _moved(self, page, url):
        state, site = self._pages.get(page), zoom_key(url)
        if state is None or site == state["site"]:
            return  # (still on it: unmuted by hand there, it stays so)
        state["site"] = site
        if site is not None and site in self.sites():
            if not page.isAudioMuted():
                self._mute(page, True)
                state["ours"] = True
        elif state["ours"]:
            state["ours"] = False
            self._mute(page, False)

    def _by_hand(self, page):
        if not self._changing and page in self._pages:
            self._pages[page]["ours"] = False

    def _slept(self, page, state):
        """Awake again, it loads afresh: quiet from the start, if its site is."""
        if state != QWebEnginePage.LifecycleState.Discarded and page in self._pages and self._pages[page]["ours"] \
                and not page.isAudioMuted():
            self._mute(page, True)

    def set_muted(self, url, on):
        """Mute (or unmute) a site everywhere, its open pages too."""
        key = zoom_key(url)
        if key is None:
            return
        sites = [s for s in self.sites() if s != key]
        self.window.store.settings[SETTING] = sites + [key] if on else sites
        self.window.store.schedule_save()
        for page, state in list(self._pages.items()):
            if sip.isdeleted(page):
                self._pages.pop(page)
            elif zoom_key(page.url()) == key:
                state.update(site=key, ours=on)
                self._mute(page, on)

    def toggle(self, tab=None):
        tab = tab or self.window.current_tab
        if not self.can(tab):
            self.window.toast("Open a web page to mute its site")
            return
        url = tab.url
        on = not self.is_muted(url)
        self.set_muted(url, on)
        name = display_host(url)
        self.window.toast(f"{name} is muted, in every tab, until you unmute it" if on else f"{name} can play sound again",
                          lambda: self.set_muted(url, not on))

    def commands(self):
        tab = self.window.current_tab
        muted = tab is not None and self.is_muted(tab.url)
        return [("Unmute This Site" if muted else "Mute This Site", "ph.speaker-high" if muted else "ph.speaker-slash",
                 self.toggle)]


FEATURE = SiteMute

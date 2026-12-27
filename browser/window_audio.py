# What's playing in which tab: muting it, or all the others, and keeping a tab awake. (A part of MainWindow, kept in a
# file of its own: window.py's MainWindow takes it in. Its methods use MainWindow's own attributes as if they were
# written there.)

from PyQt6 import sip

from . import webengine


class Audio:
    def tab_audio(self, tab) -> tuple[bool, bool]:
        """(playing sound, muted) for a tab with a loaded page."""
        if not webengine.is_page(tab.view):
            return False, False
        page = tab.view.page()
        return page.recentlyAudible(), page.isAudioMuted()

    def toggle_dnd(self):
        on = not self.store.settings.get("notifications_dnd", False)
        self.store.settings["notifications_dnd"] = on
        self.store.schedule_save()
        self.toast("Do Not Disturb is on: no notification banners" if on else "Notification banners are back on")

    def toggle_mute(self, tab=None):
        tab = tab or self.current_tab
        if tab is not None and webengine.is_page(tab.view):
            page = tab.view.page()
            page.setAudioMuted(not page.isAudioMuted())

    def mute_other_tabs(self, tab=None):
        """Quiet everything else that's playing; Undo turns them back up."""
        tab = tab or self.current_tab
        muted = []
        for other in self.store.all_tabs():
            if other is not tab and webengine.is_page(other.view):
                page = other.view.page()
                if page.recentlyAudible() and not page.isAudioMuted():
                    page.setAudioMuted(True)
                    muted.append(other)
        if not muted:
            self.toast("No other tabs are playing sound")
            return
        self.toast(f"Muted {len(muted)} tab{'s' if len(muted) != 1 else ''}", lambda: self._unmute(muted))

    def _unmute(self, tabs):
        for tab in tabs:
            if webengine.is_page(tab.view):
                tab.view.page().setAudioMuted(False)

    def others_audible(self, tab) -> bool:
        return any(t is not tab and self.tab_audio(t) == (True, False) for t in self.store.all_tabs())

    def toggle_awake(self, tab=None):
        tab = tab or self.current_tab
        if tab is None:
            return
        tab.awake = not tab.awake
        self._wake(tab)
        tab.changed.emit()
        self.store.schedule_save()
        self.toast("This tab will stay awake" if tab.awake else "This tab can sleep again when it's idle")

    def _on_audible(self, tab):
        if sip.isdeleted(tab):
            return  # (its page went quiet after the tab itself was gone: closing, or the window shutting)
        tab.changed.emit()
        self.mini_player.audible_changed(tab)
        self.emit("audible_changed", tab)

# Eclipse from other apps on Linux, as scripting.py is on a Mac: over D-Bus, the way apps there talk to each other. Hop
# (its app launcher) lists your open tabs and brings one up, opens links, closes tabs and switches Spaces.
#
#     gdbus call --session --dest io.github.masonkimball05.Eclipse --object-path /io/github/masonkimball05/Eclipse \
#         --method io.github.masonkimball05.Eclipse1.ListTabs
#
#   ListTabs() -> s          [{"id", "title", "url", "space"}]: Favorites (no Space), then each Space's, and those inside
#                            its Constellations under the Space they're in. Never a private window's
#   ListSpaces() -> s        [{"id", "name", "active"}]
#   ActivateTab(id, token) -> b, SwitchSpace(id) -> b: Eclipse comes to the front with it
#   OpenURL(url, token) -> b: a web address, opened as a link from another app is
#   CloseTab(id) -> b        (a pinned one goes back to where it's pinned)
#
# `token` is what the desktop gives the app you clicked in, so the next one may come to the front. It isn't needed as things
# are ("" will do: see linux_system.come_forward); it's there for when Eclipse's windows are Wayland's own.
# Any app of yours can ask. Settings → General turns it off: the name goes from the bus, so nothing's there to ask.
# Nor is it there in a throwaway profile (the tests, --fresh): your own Eclipse answers for your tabs.

import json
import sys

from PyQt6.QtCore import QObject, QUrl, pyqtClassInfo, pyqtSlot

from . import linux_system, storage
from .features import Feature
from .models import Room

NAME = linux_system.APP_ID
PATH = "/" + NAME.replace(".", "/")
SETTING = "linux_bus"


@pyqtClassInfo("D-Bus Interface", NAME + "1")
class Desk(QObject):
    """What answers. (Slots only: each is a method on the bus, with these names and kinds of value.)"""

    def __init__(self, feature):
        super().__init__(feature.window)
        self.feature = feature

    @pyqtSlot(result=str)
    def ListTabs(self):
        return json.dumps(self.feature.tabs(), ensure_ascii=False)

    @pyqtSlot(result=str)
    def ListSpaces(self):
        return json.dumps(self.feature.spaces(), ensure_ascii=False)

    @pyqtSlot(str, str, result=bool)
    def ActivateTab(self, tab_id, token):
        return self.feature.activate(tab_id, token)

    @pyqtSlot(str, str, result=bool)
    def OpenURL(self, url, token):
        return self.feature.open(url, token)

    @pyqtSlot(str, result=bool)
    def CloseTab(self, tab_id):
        return self.feature.close(tab_id)

    @pyqtSlot(str, result=bool)
    def SwitchSpace(self, space_id):
        return self.feature.switch(space_id)


class LinuxBusFeature(Feature):
    name = "linux_bus"

    def __init__(self, window):
        super().__init__(window)
        self.desk = self.bus = None

    def ready(self):
        self.setting_changed()

    def setting_changed(self):
        wanted = self.window.store.settings.get(SETTING, True) and not storage.throwaway()
        self.start() if wanted else self.shutdown()

    def start(self, bus=None):
        """`bus`: a test's own."""
        if self.bus is not None:
            return
        from PyQt6.QtDBus import QDBusConnection
        bus = bus or QDBusConnection.sessionBus()
        self.desk = self.desk or Desk(self)
        # (the methods before the name: Hop asks as soon as the name's there)
        if bus.isConnected() and bus.registerObject(PATH, self.desk, QDBusConnection.RegisterOption.ExportAllSlots):
            if bus.registerService(NAME):
                self.bus = bus
            else:  # (another Eclipse has it)
                bus.unregisterObject(PATH)

    def shutdown(self):
        if self.bus is not None:
            self.bus.unregisterService(NAME)
            self.bus.unregisterObject(PATH)
            self.bus = None

    # --- What's asked ---------------------------------------------------------------------------------------

    def tabs(self) -> list[dict]:
        store, found = self.window.store, []
        for tab in store.all_tabs():
            space = (store.locate(tab) or (None, None))[1]
            space = space.home if isinstance(space, Room) else space
            found.append({"id": tab.id, "title": tab.label, "url": tab.url, "space": space.name if space else ""})
        return found

    def spaces(self) -> list[dict]:
        store = self.window.store
        return [{"id": s.id, "name": s.name, "active": s is store.outer_space} for s in store.spaces]

    def activate(self, tab_id, token="") -> bool:
        tab = self.window.store.find_tab(tab_id)
        if tab is None:
            return False
        self.window.feature("scripting")._show(tab)
        return True

    def open(self, url, token="") -> bool:
        if QUrl(url).scheme().lower() not in ("http", "https") or not QUrl(url).host():
            return False
        self.window.open_external(url)
        return True

    def close(self, tab_id) -> bool:
        tab = self.window.store.find_tab(tab_id)
        if tab is None:
            return False
        self.window.close_tab(tab)
        return True

    def switch(self, space_id) -> bool:
        space = next((s for s in self.window.store.spaces if s.id == space_id), None)
        if space is None:
            return False
        self.window.switch_space(space)
        self.window.bring_to_front()
        return True


FEATURE = LinuxBusFeature if sys.platform == "linux" else None

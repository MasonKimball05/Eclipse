# Low Power Mode: when the Mac's saving its battery (System Settings → Battery), or running hot enough to slow
# itself down, Eclipse saves energy too (and on Windows, while Battery saver's on: windows_system.py):
#   - background tabs you haven't looked at for a couple of minutes are frozen (kept, but their scripts stop
#     running: no timers, no animations), and wake as you switch to them;
#   - idle tabs go to sleep sooner (after 10 minutes, if your own setting's longer; "Never" stays never);
#   - the sidebar, toasts and the rest just appear instead of moving.
# Everything goes back as it was when Low Power Mode's turned off. macOS's state is looked at every half
# minute (asking is cheap). Settings → General → "Save energy in Low Power Mode" turns it off.

import sys
import time

from PyQt6 import sip
from PyQt6.QtCore import QTimer

from . import linux_system, macos, motion, webengine, windows_system
from .features import Feature

SETTING = "power_saver"
CHECK_MS = 30 * 1000
FREEZE_AFTER = 2 * 60   # seconds in the background before a tab's frozen
SLEEP_MINUTES = 10      # idle tabs sleep after this, at most
NAME = {"win32": "Battery saver", "linux": "Power Saver"}.get(sys.platform, "Low Power Mode")  # (what the system calls it)


def known() -> bool:
    """Whether the system can say it's saving power (on Linux, only one with power modes to pick from)."""
    return sys.platform != "linux" or linux_system.power_mode() is not None


def system_saving() -> bool:
    if sys.platform == "linux":
        return linux_system.power_mode() == "power-saver"
    return windows_system.battery_saver_on() if sys.platform == "win32" else macos.low_power()


class PowerSaverFeature(Feature):
    name = "power_saver"
    system_name, known = NAME, staticmethod(known)

    def __init__(self, window):
        super().__init__(window)
        self.saving = False
        self.timer = QTimer(window, interval=CHECK_MS, timeout=self.check)

    def on(self) -> bool:
        return self.window.store.settings.get(SETTING, True)

    def ready(self):
        self.timer.start()
        self.check(announce=False)

    def check(self, announce=True):
        saving = self.on() and system_saving()
        if saving != self.saving:
            self.saving = saving
            motion.saving = saving
            self.window.saving_minutes = SLEEP_MINUTES if saving else None
            if saving:
                if announce:
                    self.window.toast(f"{NAME}: Eclipse is saving energy too")
                self.window.sleep_idle_tabs()
            else:
                self.thaw()
        if saving:
            self.freeze_idle()

    def freeze_idle(self):
        cutoff = time.time() - FREEZE_AFTER
        from .window import TYPED_IN  # (window imports this module)
        for tab in list(self.window.resting_tabs()):
            page = tab.view.page()
            if webengine.is_awake(page) and tab.last_active < cutoff:
                # Whether something's typed in it and not sent, asked first: frozen, it can't say, and put to sleep
                # later (sooner than ever, in Low Power Mode) a half-written comment went with it
                page.runJavaScript(TYPED_IN, webengine.OURS,
                                   lambda typed, t=tab, p=page: self._freeze(t, p, typed))

    @staticmethod
    def _freeze(tab, page, typed):
        if sip.isdeleted(page) or getattr(tab.view, "page", lambda: None)() is not page:
            return
        if webengine.is_awake(page) and not tab.view.isVisible():
            tab.typed_when_frozen = typed is True
            webengine.freeze(page)

    def thaw(self):
        """Low Power Mode's over: frozen tabs carry on (sleeping ones stay asleep until you look at them)."""
        for tab in self.window.store.all_tabs():
            page = tab.view.page() if hasattr(tab.view, "page") else None
            if page is not None and webengine.is_frozen(page):
                webengine.wake(page)

    def tab_shown(self, tab):
        page = tab.view.page() if tab is not None and hasattr(tab.view, "page") else None
        if page is not None and webengine.is_frozen(page):
            webengine.wake(page)  # (a frozen page shown carries on)

    def setting_changed(self):
        self.check(announce=False)

    def shutdown(self):
        self.timer.stop()
        motion.saving = False


FEATURE = PowerSaverFeature

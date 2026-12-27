# Low Memory Mode, a switch in Settings → Tabs (off unless you turn it on): Eclipse keeps less in memory all the time,
# where Memory Saver (memory_saver.py) only steps in once the computer's running short.
#   - Tabs you haven't looked at for 5 minutes sleep, whatever your own setting (Never included), and no more than
#     KEEP_AWAKE stay awake behind the ones you're on, however lately you looked at them.
#   - Nothing's loaded before you ask for it: not the tab the pointer rests on, nor the next Spaces' (window_sleep.py),
#     and fewer pictures of pages are kept (memory.kept, asked as they're added).
# The same tabs never sleep as ever: the ones on screen, playing sound, on a call, allowed to notify you, kept awake,
# or with something typed into them.

import time

from PyQt6.QtCore import QTimer

from . import memory
from .features import Feature

SETTING = "low_memory"
CHECK_MS = 20 * 1000
SLEEP_MINUTES = 5
KEEP_AWAKE = 4       # (tabs awake behind the ones you're on)
JUST_LEFT = 30       # seconds: going back and forth between a few tabs doesn't put one to sleep each time


class LowMemoryFeature(Feature):
    name = "low_memory"

    def __init__(self, window):
        super().__init__(window)
        self.timer = QTimer(window, interval=CHECK_MS, timeout=self.check)
        self.declined: dict[str, float] = {}  # (tabs with something typed in them, as they were when they said so)
        memory.light = self.on()

    def on(self) -> bool:
        return bool(self.window.store.settings.get(SETTING, False))

    def ready(self):
        if self.on():
            self.timer.start()

    def check(self) -> int:
        """Put to sleep the tabs that needn't be awake; how many were asked."""
        if not self.on():
            return 0
        now = time.time()
        awake = sorted(self.window.resting_tabs(), key=lambda t: t.last_active, reverse=True)
        chosen = [t for i, t in enumerate(awake) if self.declined.get(t.id) != t.last_active
                  and now - t.last_active > (SLEEP_MINUTES * 60 if i < KEEP_AWAKE else JUST_LEFT)]
        for tab in chosen:
            self.window.sleep_unless_typed_in(tab, lambda slept, t=tab, at=tab.last_active: self._done(t, at, slept))
        return len(chosen)

    def _done(self, tab, at, slept):
        if slept:
            self.declined.pop(tab.id, None)
        else:
            self.declined[tab.id] = at  # (not asked again till you've looked at it again)

    def tab_closed(self, tab):
        self.declined.pop(tab.id, None)

    def setting_changed(self):
        memory.light = self.on()
        if self.on():
            self.timer.start()
            self.window.keep_fewer_pictures()
            self.check()
        else:
            self.timer.stop()

    def shutdown(self):
        self.timer.stop()
        memory.light = False


FEATURE = LowMemoryFeature

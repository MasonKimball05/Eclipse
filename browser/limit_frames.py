# "Limit animations to 60 frames a second", a switch in Settings → General (off unless you turn it on), for the native
# parts drawn at the screen's own rate (native/Sources/Frames.swift). Qt's own animations are already about 60.

import ctypes

from . import native
from .features import Feature

SETTING = "limit_frames"


class LimitFramesFeature(Feature):
    name = SETTING

    def ready(self):
        if self.window.store.settings.get(SETTING, False):
            self.setting_changed()

    def setting_changed(self) -> bool:
        """Tell the native library; whether it's limited now."""
        lib = native._load() if native.available() else None
        limit = getattr(lib, "eclipse_native_limit_frames", None) if lib is not None else None
        if limit is None:  # (not a Mac, or a library built before this)
            return False
        limit.argtypes, limit.restype = [ctypes.c_bool], ctypes.c_bool
        return limit(bool(self.window.store.settings.get(SETTING, False)))


FEATURE = LimitFramesFeature

# A page that asks to keep the screen on (a recipe, a slideshow, a timer: the Screen Wake Lock API). Chromium has it, but
# Qt's engine turns every page down, with nobody asked. So navigator.wakeLock.request is Eclipse's own here, as the standard
# has it: only a page you're looking at can ask, and what it was given ends as you leave it (it's told, and asks again when
# you're back). It asks through the console, as Eclipse's other page scripts do: all a page can say is on or off.
#
# The screen's kept on by the system's own means, for as long as a page that asked is in sight.

import ctypes
import ctypes.util
import sys

from PyQt6 import sip
from PyQt6.QtCore import QTimer

from . import webengine, webview
from .features import Feature

SETTING = "sites_keep_screen_on"
NAME = "eclipse-awake"
CALL = webview.AWAKE_CALL
CHECK_MS = 5000
SOURCE = """
(() => {
  if (!window.isSecureContext || !navigator.wakeLock) return;
  const say = console.debug.bind(console), held = new Set(), private_ = new WeakMap();
  class Lock extends EventTarget {
    constructor() { super(); private_.set(this, {released: false, onrelease: null}); }
    get released() { return private_.get(this).released; }
    get type() { return 'screen'; }
    get onrelease() { return private_.get(this).onrelease; }
    set onrelease(f) {
      const p = private_.get(this);
      if (p.onrelease) this.removeEventListener('release', p.onrelease);
      p.onrelease = typeof f === 'function' ? f : null;
      if (p.onrelease) this.addEventListener('release', p.onrelease);
    }
    async release() { end(this); }
  }
  const end = lock => {
    const p = private_.get(lock);
    if (p.released) return;
    p.released = true;
    held.delete(lock);
    if (!held.size) say(%(call)s + 'off');
    lock.dispatchEvent(new Event('release'));
  };
  const no = why => Promise.reject(new DOMException(why, 'NotAllowedError'));
  navigator.wakeLock.request = function request(type = 'screen') {
    if (type !== 'screen') return Promise.reject(new TypeError(`'${type}' isn't a kind of wake lock`));
    if (document.visibilityState !== 'visible') return no('The page is not visible');
    const lock = new Lock();
    held.add(lock);
    if (held.size === 1) say(%(call)s + 'on');
    return Promise.resolve(lock);
  };
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState !== 'visible') [...held].forEach(end);
  });
  const query = Permissions.prototype.query;
  Permissions.prototype.query = function (what) {
    const asked = query.apply(this, arguments);
    return what && what.name === 'screen-wake-lock'
      ? asked.then(s => Object.defineProperty(s, 'state', {value: 'granted'})) : asked;
  };
})();
""" % {"call": repr(CALL)}


class Screen:
    """The system's screen, kept on or not."""

    def __init__(self):
        self.held = None

    def keep(self, on: bool):
        if on and self.held is None:
            self.held = self._hold()
        elif not on and self.held is not None:
            held, self.held = self.held, None
            self._let_go(held)

    @staticmethod
    def _hold():
        try:
            if sys.platform == "darwin":
                cf, io = Screen._mac()
                text = [cf.CFStringCreateWithCString(None, words, 0x08000100) for words in (b"PreventUserIdleDisplaySleep", b"A page in Eclipse")]
                held = ctypes.c_uint32(0)
                failed = io.IOPMAssertionCreateWithName(text[0], 255, text[1], ctypes.byref(held))
                for one in text:
                    cf.CFRelease(one)
                return None if failed else held.value
            if sys.platform == "win32":
                return ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000002) or None  # (continuous, the display)
            from . import linux_system
            return linux_system.keep_screen_on("A page asked to keep the screen on")
        except (OSError, AttributeError):
            return None

    @staticmethod
    def _let_go(held):
        try:
            if sys.platform == "darwin":
                Screen._mac()[1].IOPMAssertionRelease(held)
            elif sys.platform == "win32":
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            else:
                from . import linux_system
                linux_system.let_screen_sleep(held)
        except (OSError, AttributeError):
            pass

    @staticmethod
    def _mac():
        cf, io = (ctypes.cdll.LoadLibrary(ctypes.util.find_library(name)) for name in ("CoreFoundation", "IOKit"))
        cf.CFStringCreateWithCString.restype = ctypes.c_void_p
        cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        cf.CFRelease.argtypes = [ctypes.c_void_p]
        io.IOPMAssertionCreateWithName.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        io.IOPMAssertionRelease.argtypes = [ctypes.c_uint32]
        return cf, io


class StayAwakeFeature(Feature):
    name = "stay_awake"

    def __init__(self, window):
        super().__init__(window)
        self.asking = []     # (the views whose pages asked)
        self._followed = []
        self.screen = Screen()
        self.timer = QTimer(window, interval=CHECK_MS, timeout=self.check)  # (a window minimized, or behind the lock screen)

    def ready(self):
        webview.WebPage.awake = self.asked

    def on(self) -> bool:
        return self.window.store.settings.get(SETTING, True) is not False

    def set_on(self, on):
        self.window.store.settings[SETTING] = on
        self.window.store.schedule_save()
        for profile in self.window._profiles.values():
            self.profile_ready(profile)
        self.check()

    def profile_ready(self, profile):
        """(Not a private window's: there it's the engine that answers, no.)"""
        scripts = profile.scripts()
        for old in scripts.find(NAME):
            scripts.remove(old)
        if self.on():
            scripts.insert(webengine.script(NAME, SOURCE, world=webengine.THEIRS))

    def asked(self, page, on: bool):
        """A page (a tab's, or a Little window's) has a use for the screen, or no more."""
        view = webengine.view_of(page)
        if view is None or sip.isdeleted(view):
            return
        if on and self.on() and webengine.in_sight(view):
            if view not in self.asking:
                self.asking.append(view)
                self.window.site_asked(page, "awake", "given")
                if view not in self._followed:
                    self._followed.append(view)
                    view.loadStarted.connect(lambda v=view: self.over(v))  # (its page is gone, and can't say so)
        else:
            self.over(view)
        self.check()

    def over(self, view):
        if view in self.asking:
            self.asking.remove(view)
            self.check()

    def tab_shown(self, tab):
        self.check()

    def check(self):
        self.asking = [view for view in self.asking if not sip.isdeleted(view)]
        self._followed = [view for view in self._followed if not sip.isdeleted(view)]
        wanted = self.on() and any(webengine.in_sight(view) and not view.window().isMinimized() for view in self.asking)
        self.screen.keep(wanted)
        if self.asking and not self.timer.isActive():
            self.timer.start()
        elif not self.asking:
            self.timer.stop()

    def shutdown(self):
        self.asking = []
        self.timer.stop()
        self.screen.keep(False)
        webview.WebPage.awake = None


FEATURE = StayAwakeFeature

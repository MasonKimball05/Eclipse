# What's playing in Eclipse, for other apps: the AppleScript commands "now playing", "play or pause media", "next media",
# "previous media", "seek media" and "set media speed", "captions", "like" and "mini player" (scripting.py), which Hop shows around the camera notch.
#
# Unlike the sidebar's card (now_playing.py, a tab you've left) this covers every tab that plays, the one on screen too.
# Not web panels and little windows, which aren't tabs, nor Listen, which isn't a page's sound and has its own card.
# An Apple event has to be answered there and then and a page can't be, so what each page said last is kept here, and
# read again every POLL_MS while something plays and an app has asked lately (never otherwise).
#
# Other apps are told that something changed, not what: every app on the Mac can hear an announcement, and what you're
# watching is none of their business. Asking takes the permission macOS gives per app. Private windows are never included.

import json
import time

from PyQt6.QtCore import QTimer
from PyQt6.QtWebEngineCore import QWebEnginePage
from PyQt6.QtWebEngineWidgets import QWebEngineView

from . import macos
from .features import Feature
from .now_playing import FIND, NEXT, PAUSE, TOGGLE, WORLD

CHANGED = "com.masonkimball.eclipse.media-changed"  # (Hop listens for this name: keep it)
POLL_MS = 2000
AD_POLL_MS = 500  # while one of them is on an ad
ASKED_SECONDS = 600  # (an app that asked this lately is still showing it. Hop asks again every few minutes while it is)
BLIP_MS = 4000  # a sound over sooner than this (a chat's ping) isn't something playing
DRIFT = 3  # seconds: an app that's this far off from where it plays is told
CAN = {"captions": "captions", "like": "liked"}  # (command: whether it's on, None where it can't be, in what a page says)
SHORTEST = 15  # seconds: a recording this long is, right away
MOST = 5  # tabs, the latest to start first

PREVIOUS_BUTTON = """['.ytp-prev-button', '[data-testid="control-button-skip-back"]', '.skipControl__previous',
   'button[aria-label="Previous"]', 'button[aria-label="Previous track"]', 'ytmusic-player-bar .previous-button']
  .map((s) => document.querySelector(s)).find((b) => b && b.offsetParent !== null)"""
# YouTube's own buttons, where they'd do something: captions if the video has them, like if you're signed in and it's the
# page's video that plays
YOUTUBE_BUTTONS = """
  const seen = (b) => b && b.offsetParent !== null && !b.disabled && b.getAttribute('aria-disabled') !== 'true';
  const pressed = (b) => b.getAttribute('aria-pressed') === 'true';
  const captions = player && el && player.contains(el) && [player.querySelector('.ytp-subtitles-button')].find((b) =>
    seen(b) && !b.querySelector('svg[fill-opacity="0.3"]') && b.hasAttribute('aria-pressed'));
  const like = watching && player && el && player.contains(el) && document.querySelector('ytd-masthead #avatar-btn') &&
    [...document.querySelectorAll('ytd-watch-metadata like-button-view-model button')].find((b) =>
      seen(b) && b.hasAttribute('aria-pressed'));
"""
# A YouTube video's chapters, [[second, title]]: from the page's own lists of them (more than one, so each second once),
# whose links name their video. The page goes on to the next video before its lists do
CHAPTERS = """
  const chapters = new Map();
  if (watching && player && el && player.contains(el))
    for (const a of document.querySelectorAll('ytd-macro-markers-list-item-renderer a[href*="/watch"]')) {
      const to = new URL(a.href, location.href).searchParams, at = parseFloat(to.get('t') || 0);  // (the first has no time)
      const title = a.textContent.split('\\n').map((s) => s.replace(/\\s+/g, ' ').trim())
        .find((s) => s && !/^[\\d:.]+$/.test(s));
      if (to.get('v') === watching && at >= 0 && title && !chapters.has(at)) chapters.set(at, title);
    }
"""
INFO = "(() => {" + FIND + YOUTUBE_BUTTONS + CHAPTERS + f"const previous = {PREVIOUS_BUTTON};" + """
  return {...said, ad, captions: captions ? pressed(captions) : null, liked: like ? pressed(like) : null, video: watching,
          chapters: [...chapters].sort((a, b) => a[0] - b[0]), fast: !!el && isFinite(el.duration),  // (what's live can't go faster)

          pictures: !!el && el.tagName === 'VIDEO' && el.videoWidth > 0, paused: el ? el.paused : detached ? detached === 'paused' : null,
          duration: el && isFinite(el.duration) ? el.duration : null, position: el ? el.currentTime : null,
          rate: el ? el.playbackRate : 1,
          next: !!next, previous: !!previous};
})()"""
PREVIOUS = "(() => {" + f"const previous = {PREVIOUS_BUTTON};" + " if (previous) previous.click(); return !!previous; })()"


def set_speed(rate: float) -> str:
    return "(() => {" + FIND + f" if (el && !ad) el.playbackRate = {float(rate)!r}; }})()"


def set_button(name: str, on: bool, video=None) -> str:
    """Press YouTube's captions or like button, unless it's that way already (or, for like, the page has gone on to
    another video than the one that was shown)."""
    same = f"watching === {json.dumps(video)}" if name == "like" else "true"
    return ("(() => {" + FIND + YOUTUBE_BUTTONS
            + f" if ({name} && {same} && pressed({name}) !== {json.dumps(on)}) {name}.click(); }})()")


def seek(seconds: float) -> str:
    return "(() => {" + FIND + f" if (el && isFinite(el.duration)) el.currentTime = Math.min({float(seconds)!r}, el.duration); }})()"


class MediaControl(Feature):
    name = "media_control"

    def __init__(self, window):
        super().__init__(window)
        self.media = {}  # tab: what its page said last ({} till it has), the latest to start last
        self._told = {}  # the same, as it was when other apps were last told: they count on from there
        self._minis = {}  # {tab: mini()}, likewise
        self._asked = None
        self._poll = QTimer(window, interval=POLL_MS, timeout=self._read_playing)

    # --- What plays ------------------------------------------------------------------------------------

    def _audible(self, tab) -> bool:
        return self.window.tab_audio(tab)[0]

    def audible_changed(self, tab):
        if self.window.store.locate(tab) is None:
            return  # (a private window's, or a tab that's just gone)
        if self._audible(tab):
            if tab not in self.media:
                if self._on_call(tab):
                    return
                self.media[tab] = {}
                self._watch_sleep(tab)
                QTimer.singleShot(BLIP_MS, lambda: self._still_playing(tab))
            elif self.media[tab].get("paused"):
                self.media[tab] = self.media.pop(tab)  # (playing again: the latest)
            self._watch()
        self._read(tab)

    def _watch_sleep(self, tab):
        page = tab.view.page()
        if not getattr(page, "eclipse_media_watched", False):
            page.eclipse_media_watched = True
            page.lifecycleStateChanged.connect(lambda _state: self.media.get(tab, {}).get("shown") and self._announce())

    @staticmethod
    def _awake(tab) -> bool:
        """Whether its page can answer and do as it's told: asleep or frozen, a button for it would do nothing."""
        return (isinstance(tab.view, QWebEngineView)
                and tab.view.page().lifecycleState() == QWebEnginePage.LifecycleState.Active)

    def _on_call(self, tab) -> bool:
        """Given the camera, microphone or screen: "pause" would be pausing the people on it. Asked every time, as a tab
        already here can join one. It stays so till the tab's page goes, not just the call: better no card than that."""
        return self.window.permissions.is_capturing(tab.view)

    def paused_to_keep(self):
        """The paused tab that was the latest to start, while another app's showing it: not put to rest, so its Play still works
        (window_sleep.py). Only the one: keeping them all would defeat Memory Saver."""
        if not self._asked_lately():
            return None
        return next((t for t, i in reversed(self.media.items()) if i.get("shown") and i.get("paused")), None)

    def _asked_lately(self) -> bool:
        return self._asked is not None and time.monotonic() - self._asked < ASKED_SECONDS

    def _still_playing(self, tab):
        if tab not in self.media or self.media[tab].get("shown"):
            return
        if self._audible(tab):
            self.media[tab]["shown"] = True
            self._announce()
        else:
            self.forget(tab)

    def _watch(self):
        if self._asked_lately() and self.media:
            if not self._poll.isActive():
                self._poll.start()
        else:
            self._poll.stop()

    def _read_playing(self):
        self._watch()
        # (one that's gone quiet isn't paused till its page says so: a silent stretch, then Pause, makes no sound change)
        playing = [t for t, i in self.media.items() if self._audible(t) or i.get("paused") is False]
        if not playing:
            self._poll.stop()
        self._poll.setInterval(AD_POLL_MS if any(self.media[t].get("ad") for t in playing) else POLL_MS)
        for tab in playing:
            self._read(tab)

    def _read(self, tab, tell=False):
        """`tell` other apps even if nothing changed."""
        if tab in self.media and self._awake(tab):
            tab.view.page().runJavaScript(INFO, WORLD, lambda info: self._heard(tab, info, tell))

    def _heard(self, tab, info, tell=False):
        if tab not in self.media or not isinstance(info, dict):
            return
        before = self.media[tab]
        if info.get("ad"):
            if "at" in before:  # (the video it's in the way of is what's playing, held where it was)
                self.media[tab] = {**before, "position": before["position"] if before.get("ad") else self.position(before),
                                   "at": time.monotonic(), "ad": True}
                self._poll.setInterval(AD_POLL_MS)
            return
        if before.get("ad"):
            tell = True
            self._poll.setInterval(POLL_MS)
        if info.get("paused") is None:
            if not self._audible(tab):
                return self.forget(tab)  # (the page went somewhere else)
            # A player inside a frame, which can't be reached: that it plays is known, and no more
            info["paused"], info["fixed"] = False, True
        duration = info.get("duration")
        long_enough = not info["paused"] and not info.get("fixed") and (
            info.get("title") or (info.get("position") is not None and (duration is None or duration >= SHORTEST)))
        info["shown"] = bool(before.get("shown") or long_enough)
        info["at"] = time.monotonic()
        info["label"], info["url"] = tab.label, tab.url
        self.media[tab] = info
        # (with what they were told, not the last read: a little off each time adds up, as when a video keeps stalling)
        told = self._told.get(tab, {})
        same = all(told.get(k) == info.get(k) for k in info if k not in ("position", "at"))
        if info["shown"] and (tell or not same or abs((self.position(told) or 0) - (self.position(info) or 0)) >= DRIFT):
            self._announce()

    @staticmethod
    def position(info):
        """Where it is now, going by where it was when the page was read."""
        if info.get("position") is None:
            return None
        now = info["position"] + (0 if info["paused"] or info.get("ad") else (time.monotonic() - info["at"]) * (info.get("rate") or 1))
        return min(now, info["duration"]) if info.get("duration") else now

    def forget(self, tab):
        if self.media.pop(tab, {}).get("shown"):
            self._announce()

    def mini(self, tab):
        """Whether it's in the mini player, or None where it can't be: the mini player takes the tab's page out of the
        window, so not a tab that's on screen there, nor with the window closed."""
        player, info = self.window.mini_player, self.media.get(tab, {})
        if player.tab is tab:
            return True
        return False if info.get("pictures") and not self.window.isHidden() and not player._on_screen(tab) else None

    def mini_changed(self):
        """A tab came on screen or left it, or the mini player took one or gave it back."""
        if any(i.get("shown") and self._minis.get(t) != self.mini(t) for t, i in self.media.items()):
            self._announce()

    def tab_shown(self, tab):
        self.mini_changed()

    def _announce(self):
        self._told = {t: i for t, i in self.media.items() if i.get("shown")}
        self._minis = {t: self.mini(t) for t in self._told}
        macos.tell_other_apps(CHANGED)

    def url_changed(self, tab, url):
        self._read(tab)

    def load_finished(self, tab, ok):
        self._read(tab)

    def view_destroyed(self, tab):
        self.forget(tab)

    def tab_closed(self, tab):
        self.forget(tab)

    def shutdown(self):
        self._poll.stop()

    # --- The commands (scripting.py) -------------------------------------------------------------------

    def playing(self) -> list:
        """[(tab, what it said)], the latest to start first."""
        self._asked = time.monotonic()
        self._watch()
        locate = self.window.store.locate
        found = [(t, i) for t, i in reversed(self.media.items())
                 if i.get("shown") and "at" in i and locate(t) and self._awake(t) and not self._on_call(t)][:MOST]
        for tab, info in found:
            if info["paused"]:
                self._read(tab)  # (the poll leaves it alone, so one moved along while paused is noticed here, and told)
        return found

    def control(self, tab, command, to=0.0):
        """`to`: the second, for seek; the rate, for speed; True or False for captions, like and mini."""
        if tab not in self.media or not self._awake(tab) or self._on_call(tab):
            raise macos.ScriptError("Nothing is playing in that tab.")
        if command == "mini":
            if self.mini(tab) is None:
                raise macos.ScriptError("That tab can't go into the mini player: it's on screen, or has no video.")
            if to != self.mini(tab):
                self.window.mini_player.put(tab) if to else self.window.mini_player.give_back()
            return
        toggle = TOGGLE
        if self.window.isHidden() and command in ("toggle", "next", "previous"):
            # Closed (not minimized): nothing starts playing in a window you can't see. What's still going can be
            # paused, and only paused: if it stopped a moment ago, a toggle would start it again
            if command != "toggle" or self.media[tab].get("paused") is not False:
                raise macos.ScriptError("Eclipse's window is closed. Open it to play this.")
            toggle = PAUSE
        if command in ("captions", "like") and self.media[tab].get(CAN[command]) is None:
            raise macos.ScriptError(f"There's no {command} button for what's playing.")
        script = {"toggle": toggle, "next": NEXT, "previous": PREVIOUS}.get(command)
        if script is None:
            script = (seek(to) if command == "seek" else set_speed(to) if command == "speed"
                      else set_button(command, to, self.media[tab].get("video")))
        wait = 800 if command in ("next", "previous") else 150  # (a moment for the next one to load)
        # (told whatever came of it: the app shows its button as pressed, and a page can leave it undone)
        tab.view.page().runJavaScript(script, WORLD, lambda _: QTimer.singleShot(wait, lambda: self._read(tab, tell=True)))


FEATURE = MediaControl

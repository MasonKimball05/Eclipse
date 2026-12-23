# Now Playing: when a tab you've left is playing music or a video, a small card at the bottom of
# the sidebar shows what it is (from the page's media session: title and artist), with play/pause,
# next track where the site has one, and × to stop. Click the card to go back to the tab; right-click it for those,
# muting or closing the tab, or Dismiss (the card goes, the music plays on, and it's back next time something starts).
#
# Videos you switch away from go to the mini player instead; the card is for everything else
# (Spotify, SoundCloud, a podcast, YouTube Music), and for videos when the mini player is off.

from PyQt6.QtCore import QObject, QSize, Qt, QTimer
from PyQt6.QtWebEngineCore import QWebEngineScript
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout

import qtawesome as qta

from .mini_player import NEXT_BUTTON
from .models import display_host
from .features import Feature
from .theme import plain_tip

WORLD = 1  # the application world: the page's DOM, not its JavaScript
POLL_MS = 1500
STOPPED_MS = 30_000  # (a dismissed tab quiet this long has stopped: its card comes back when it plays again)

# Remembers the last thing that played. Audio made with new Audio() never joins the document, so
# the application world can't find it: a small hook in the page itself keeps hold of that one and
# answers commands sent as a DOM event, reporting its state in an attribute on <html>.
TRACK = """
(() => {
  if (window.__pbNowPlayingWatch) return;
  window.__pbNowPlayingWatch = true;
  document.addEventListener('play', (e) => { window.__pbNowPlaying = e.target; }, true);
})();
"""
TRACK_DETACHED = """
(() => {
  const play = HTMLMediaElement.prototype.play;
  let last = null;
  const going = new Set();  // (every one playing now: a site can have several, fading one into the next)
  // (looked up each time: at document creation there's no <html> yet)
  const report = () => last && document.documentElement && document.documentElement.setAttribute('data-pb-media', last.paused ? 'paused' : 'playing');
  HTMLMediaElement.prototype.play = function () {
    if (!this.isConnected && last !== this) {
      last = this;
      this.addEventListener('play', report);
      this.addEventListener('pause', report);
    }
    const result = play.apply(this, arguments);
    if (!this.isConnected && !this.paused && !going.has(this)) {
      going.add(this);
      const ends = ['pause', 'ended', 'error'];
      const over = (e) => {
        if (e.type === 'pause' && !this.paused) return;  // (playing again already)
        going.delete(this);
        ends.forEach((name) => this.removeEventListener(name, over));
      };
      ends.forEach((name) => this.addEventListener(name, over));
    }
    report();
    return result;
  };
  document.addEventListener('pb-media', () => {
    const command = document.documentElement.getAttribute('data-pb-media-command');
    if (command === 'pause-all') [...going].forEach((m) => m.pause());
    if (!last) return;
    if (command === 'toggle') last.paused ? last.play() : last.pause();
    if (command === 'pause') last.pause();
    report();
  });
})();
"""
# On YouTube, never one of the ads and previews that play in its lists (hidden by the ad blocker, they still play). `ad`:
# what plays is an ad, in the player or in a list. `said`: what the page says is playing. YouTube says it of its ads too, and
# can leave an ad's words up over the video after it, so there the player's own title is what counts.
FIND = """
  const youtube = /(^|\\.)youtube\\.com$/.test(location.hostname);
  const player = youtube && document.querySelector('#movie_player, #shorts-player');
  const listed = (m) => youtube && !!m.closest('ytd-ad-slot-renderer, ytd-in-feed-ad-layout-renderer, ' +
    'ytd-promoted-video-renderer, ytd-promoted-sparkles-web-renderer, ytd-video-preview, #inline-preview-player');
  const everything = [...document.querySelectorAll('video, audio')];
  const media = everything.filter((m) => !listed(m));
  const goes = (m) => !m.paused && !m.ended;
  const last = window.__pbNowPlaying;
  const el = media.find((m) => player && player.contains(m) && goes(m)) || media.find(goes) ||
             (last && !listed(last) ? last : null) || media.find((m) => m.currentTime > 0);
  const ad = el ? !!player && player.contains(el) && /(^|\\s)ad-(showing|interrupting)(\\s|$)/.test(player.className)
                : everything.some((m) => listed(m) && goes(m));
  const words = (s) => { const found = document.querySelector(s); return found ? found.textContent.trim() : ''; };
  const meta = navigator.mediaSession && navigator.mediaSession.metadata;
  const covers = [...((meta && meta.artwork) || [])].map((a) => a.src).filter((s) => s.startsWith('https://'));
  let said = {title: (meta && meta.title) || '', artist: (meta && meta.artist) || '', album: (meta && meta.album) || '',
              artwork: covers.pop() || ''};
  const watching = youtube && location.pathname === '/watch' ? new URLSearchParams(location.search).get('v') : null;
  if (player && el && player.contains(el) && said.title) {
    const named = words('#movie_player .ytp-title-link');
    const page = document.title.replace(/^\\(\\d+\\) /, '').replace(/ - YouTube$/, '');
    if (named && named !== said.title && (!watching || named === page))
      said = {title: named, artist: watching ? words('ytd-watch-metadata ytd-channel-name a') : '', album: '',
              artwork: watching ? `https://i.ytimg.com/vi/${encodeURIComponent(watching)}/hqdefault.jpg` : ''};
  }
  const root = document.documentElement;
  const detached = !el && root.getAttribute('data-pb-media');
  const send = (command) => {
    root.setAttribute('data-pb-media-command', command);
    document.dispatchEvent(new Event('pb-media'));
    return root.getAttribute('data-pb-media') === 'paused';
  };
  const next = """ + NEXT_BUTTON + """;
"""
INFO = "(() => {" + FIND + """
  return {title: said.title, artist: said.artist || said.album, ad,
          paused: el ? el.paused : detached ? detached === 'paused' : null, next: !!next};
})()"""
# What the tab has to play: paused or not, null when nothing. (Not a video that plays with its own sound off, as ads and
# the ones behind a page's words do)
MEDIA = "(() => {" + FIND + """
  if (el) return el.muted || !el.volume ? null : el.paused;
  return detached ? detached === 'paused' : null;
})()"""
TOGGLE = "(() => {" + FIND + """
  if (detached) return send('toggle');
  if (!el) return null;
  el.paused ? el.play() : el.pause();
  return el.paused;
})()"""
NEXT = "(() => {" + FIND + " if (next) next.click(); return !!next; })()"
# Everything the page plays, for when its window's closed. (PAUSE is for the one thing on the card, and leaves music made
# with new Audio() going if the page has a video of its own)
PAUSE_ALL = """(() => {
  document.querySelectorAll('video, audio').forEach((m) => m.pause());
  document.documentElement.setAttribute('data-pb-media-command', 'pause-all');
  document.dispatchEvent(new Event('pb-media'));
})()"""
PAUSE = "(() => {" + FIND + " if (detached) send('pause'); else if (el) el.pause(); })()"


def track_scripts():
    scripts = []
    for name, source, world in (("pb-now-playing", TRACK, WORLD),
                                ("pb-now-playing-page", TRACK_DETACHED, QWebEngineScript.ScriptWorldId.MainWorld)):
        script = QWebEngineScript()
        script.setName(name)
        script.setSourceCode(source)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(world)
        script.setRunsOnSubFrames(False)
        scripts.append(script)
    return scripts


def describe(info: dict, tab_label: str, url: str) -> tuple[str, str]:
    """(first line, second line) for the card: the track and artist, or the tab and its site."""
    title = (info or {}).get("title") or tab_label or display_host(url)
    artist = (info or {}).get("artist") or ""
    second = artist if artist and artist != title else display_host(url)
    return title, second


class NowPlayingCard(QFrame):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setObjectName("NowPlaying")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 6, 4, 6)
        row.setSpacing(8)
        self.icon = QLabel()
        self.icon.setFixedSize(QSize(22, 22))
        text = QVBoxLayout()
        text.setSpacing(0)
        self.title = QLabel()
        self.title.setObjectName("NowPlayingTitle")
        self.title.setTextFormat(Qt.TextFormat.PlainText)  # sites write these
        self.subtitle = QLabel()
        self.subtitle.setObjectName("NowPlayingSub")
        self.subtitle.setTextFormat(Qt.TextFormat.PlainText)
        text.addWidget(self.title)
        text.addWidget(self.subtitle)
        self.play_btn = self._button("Play / Pause", controller.toggle)
        self.next_btn = self._button("Next", controller.next_track)
        self.close_btn = self._button("Stop", controller.stop)
        row.addWidget(self.icon)
        row.addLayout(text, 1)
        for b in (self.play_btn, self.next_btn, self.close_btn):
            row.addWidget(b)
        self.hide()

    def _button(self, tip, slot):
        b = QToolButton()
        b.setObjectName("NowPlayingButton")
        b.setToolTip(tip)
        b.setIconSize(QSize(14, 14))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(slot)
        return b

    def set_state(self, title, subtitle, icon, paused, has_next, color):
        self._full = (title, subtitle)
        self.icon.setPixmap(icon.pixmap(22, 22))
        self.play_btn.setIcon(qta.icon("ph.play-fill" if paused else "ph.pause-fill", color=color))
        self.next_btn.setIcon(qta.icon("ph.skip-forward-fill", color=color))
        self.close_btn.setIcon(qta.icon("ph.x", color=color))
        self.next_btn.setVisible(has_next)
        self.setToolTip(plain_tip(f"{title} — {subtitle}\nClick to go to the tab; right-click for more"))
        self._elide()

    def _elide(self):
        title, subtitle = getattr(self, "_full", ("", ""))
        room = max(self.title.width(), 40)
        self.title.setText(self.title.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, room))
        self.subtitle.setText(self.subtitle.fontMetrics().elidedText(subtitle, Qt.TextElideMode.ElideRight, room))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.controller.go_to_tab()

    def contextMenuEvent(self, event):
        self.controller.show_menu(event.globalPos())


class NowPlaying(QObject):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.tab = None
        self.card: NowPlayingCard | None = None
        self.dismissed = None  # (a tab whose card you dismissed: not shown again till it stops, or you visit it)
        self._paused = False
        self._said = None  # (the last thing its page said that was no ad)
        self._has_next = False
        self._info = {}
        self._poll = QTimer(self, interval=POLL_MS, timeout=self.refresh)

    def attach_profile(self, profile):
        if not any(s.name() == "pb-now-playing" for s in profile.scripts().toList()):
            for script in track_scripts():
                profile.scripts().insert(script)

    def _on_screen(self, tab) -> bool:
        return self.browser.mini_player._on_screen(tab)

    def _eligible(self, tab) -> bool:
        return (tab is not None and tab.view is not None and hasattr(tab.view, "page")
                and not self._on_screen(tab) and tab is not self.browser.mini_player.tab
                and self.browser.store.locate(tab) is not None)

    # --- Called by the window ----------------------------------------------------------------------

    def audible_changed(self, tab):
        audible = self.browser.tab_audio(tab)[0]
        if tab is self.dismissed and not audible:
            # It stopped (the next time it plays, the card's back): stopped a while, not a quiet stretch between
            # tracks, which brought the card you'd dismissed back at the next song
            QTimer.singleShot(STOPPED_MS, lambda t=tab: self._forget_dismissed(t))
        if audible and self._eligible(tab) and tab is not self.dismissed:
            self._follow(tab)
        elif tab is self.tab:
            self.refresh()

    def _forget_dismissed(self, tab):
        if tab is self.dismissed and not (tab.view is not None and self.browser.tab_audio(tab)[0]):
            self.dismissed = None

    def left_tab(self, tab):
        """You switched away from `tab`: if it's still playing (and the mini player didn't take it), show it."""
        if tab is not None and self.browser.tab_audio(tab)[0]:
            QTimer.singleShot(400, lambda: self._eligible(tab) and tab is not self.dismissed
                              and self._follow(tab))  # after the mini player decides

    def tab_shown(self, tab):
        if tab is self.dismissed:
            self.dismissed = None  # (you went back to it: leave it again and the card's there)
        if tab is self.tab or (self.tab is not None and self._on_screen(self.tab)):
            self._hide()

    def forget(self, tab):
        if tab is self.dismissed:
            self.dismissed = None
        if tab is self.tab:
            self.tab = None
            self._hide()

    # --- The card ----------------------------------------------------------------------------------

    def _follow(self, tab):
        self.tab = tab
        self.refresh()
        self._poll.start()

    def _hide(self):
        self._poll.stop()
        self.tab = None
        if self.card is not None:
            self.card.hide()

    def refresh(self):
        tab = self.tab
        if tab is None or not self._eligible(tab):
            self._hide()
            return
        tab.view.page().runJavaScript(INFO, WORLD, lambda info, t=tab: self._show(t, info))

    def _show(self, tab, info):
        if tab is not self.tab or self.card is None:
            return
        info = info if isinstance(info, dict) else {}
        if info.get("ad"):  # (the video's own words stay up, not the ad's)
            info = {**info, "title": "", "artist": "", **(self._said if self._said and self._said["url"] == tab.url else {})}
        else:
            self._said = {"title": info.get("title"), "artist": info.get("artist"), "url": tab.url}
        if info.get("paused") is None and not self.browser.tab_audio(tab)[0]:
            self._hide()  # nothing to control any more (the page navigated away)
            return
        from .sidebar import tab_icon  # (the sidebar holds the card, so it imports this module)
        theme = self.browser.theme
        title, subtitle = describe(info, tab.label, tab.url)
        paused = info.get("paused") is True or (info.get("paused") is None and not self.browser.tab_audio(tab)[0])
        self._paused, self._has_next = paused, bool(info.get("next"))
        self.card.set_state(title, subtitle, tab_icon(tab, theme), paused, self._has_next, theme.text)
        self.card.show()

    def toggle(self):
        if self.tab is not None:
            self.tab.view.page().runJavaScript(TOGGLE, WORLD, lambda _paused: QTimer.singleShot(150, self.refresh))

    def next_track(self):
        if self.tab is not None:
            self.tab.view.page().runJavaScript(NEXT, WORLD, lambda _ok: QTimer.singleShot(800, self.refresh))

    def stop(self):
        if self.tab is not None:
            self.tab.view.page().runJavaScript(PAUSE, WORLD)
        self._hide()

    def go_to_tab(self):
        tab = self.tab
        if tab is not None:
            self.browser.activate_tab(tab)

    # --- Its right-click menu --------------------------------------------------------------------------

    def menu_actions(self) -> list:
        """[(icon, text, slot)] for the card's menu (None: a separator)."""
        tab = self.tab
        if tab is None:
            return []
        muted = self.browser.tab_audio(tab)[1]
        return [("ph.arrow-square-out", "Go to Tab", self.go_to_tab),
                None,
                ("ph.play" if self._paused else "ph.pause", "Play" if self._paused else "Pause", self.toggle),
                *([("ph.skip-forward", "Next Track", self.next_track)] if self._has_next else []),
                ("ph.speaker-high" if muted else "ph.speaker-slash", "Unmute Tab" if muted else "Mute Tab", self.mute),
                None,
                ("ph.eye-slash", "Dismiss", self.dismiss),
                ("ph.stop", "Stop", self.stop),
                ("ph.x", "Close Tab", self.close_tab)]

    def show_menu(self, pos):
        b = self.browser
        menu = b._menu()
        for item in self.menu_actions():
            if item is None:
                menu.addSeparator()
            else:
                b._act(menu, *item)
        if not menu.isEmpty():
            menu.exec(pos)

    def mute(self):
        if self.tab is not None:
            self.browser.toggle_mute(self.tab)
            QTimer.singleShot(150, self.refresh)

    def dismiss(self):
        """The card goes; the music plays on. It's back once the tab stops and plays again, or you visit it."""
        self.dismissed = self.tab
        self._hide()

    def close_tab(self):
        tab = self.tab
        self._hide()
        if tab is not None and self.browser.store.locate(tab):
            self.browser.close_tab(tab)


class NowPlayingFeature(Feature):
    """The sidebar's card for a tab you've left that's playing music or a video."""
    name = "now_playing"

    def __init__(self, window):
        super().__init__(window)
        self.player = NowPlaying(window)

    @property
    def card(self):
        return self.player.card

    def read_media(self, tab, done):
        """done(True: paused, False: playing, None: nothing to play), for a tab's preview card."""
        tab.view.page().runJavaScript(MEDIA, WORLD, done)

    def play_or_pause(self, tab, then):
        """then() a moment later, to read it again: a page can leave it undone."""
        tab.view.page().runJavaScript(TOGGLE, WORLD, lambda _paused: QTimer.singleShot(150, then))
        if tab is self.player.tab:
            QTimer.singleShot(200, self.player.refresh)

    def sidebar_cards(self):
        self.player.card = NowPlayingCard(self.player)
        return [self.player.card]

    def profile_ready(self, profile):
        self.player.attach_profile(profile)

    def view_destroyed(self, tab):
        self.player.forget(tab)

    def audible_changed(self, tab):
        self.player.audible_changed(tab)

    def tab_shown(self, tab):
        if tab is not None:
            self.player.tab_shown(tab)

    def tab_left(self, tab):
        self.player.left_tab(tab)

    def put_away(self):
        """(The window pauses the players in its pages itself: this is for the music that isn't in them)"""
        for tab in self.window.store.all_tabs():
            if isinstance(tab.view, QWebEngineView):
                tab.view.page().runJavaScript(PAUSE_ALL)


FEATURE = NowPlayingFeature

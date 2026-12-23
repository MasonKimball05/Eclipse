# What's playing, for other apps (media_control.py), with stand-ins for the window and the pages. In the real window:
# tests/live/test_live_features.py.

from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QObject

from browser import macos, media_control
from browser.media_control import MediaControl
from browser.scripting import MEDIA_RECORD, ScriptingFeature


class Tab:
    id, label, url = "t", "Song", "https://example.com/"

    def __init__(self, page):
        self.view = SimpleNamespace(page=lambda: page)


class Page:
    """A page with a player: `does` is whether it does as it's told."""

    def __init__(self, clock):
        self.clock, self.since, self.does = clock, clock.now, True
        self.paused, self.position, self.rate, self.stalled = False, 10.0, 1, False
        self.says = {}

    def pass_time(self):
        if not self.paused and not self.stalled:
            self.position += (self.clock.now - self.since) * self.rate
        self.since = self.clock.now

    def runJavaScript(self, script, _world, done):
        self.pass_time()
        if script == media_control.INFO:
            return done({"title": "Song", "artist": "", "album": "", "artwork": "", "paused": self.paused, "duration": 3600.0,
                         "position": self.position, "rate": self.rate, "next": False, "previous": False, **self.says})
        if self.does:
            self.paused = not self.paused
        done(None)


@pytest.fixture
def playing(monkeypatch):
    """(the feature, its tab, the page, what was announced, wait(seconds))"""
    clock, announced = SimpleNamespace(now=1000.0), []
    monkeypatch.setattr(media_control, "time", SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(media_control.QTimer, "singleShot", lambda _ms, act: act())
    monkeypatch.setattr(macos, "tell_other_apps", announced.append)
    monkeypatch.setattr(MediaControl, "_awake", staticmethod(lambda tab: True))
    monkeypatch.setattr(MediaControl, "_watch_sleep", lambda *_: None)
    page = Page(clock)
    tab = Tab(page)
    window = QObject()
    window.store = SimpleNamespace(locate=lambda t: ("today", None))
    window.permissions = SimpleNamespace(is_capturing=lambda view: False)
    window.tab_audio = lambda t: (not page.paused, False)
    window.isHidden = lambda: False
    window.mini_player = SimpleNamespace(tab=None, _on_screen=lambda t: True)
    feature = MediaControl(window)
    feature.audible_changed(tab)
    feature.playing()

    def wait(seconds):
        for _ in range(int(seconds * 1000 / media_control.POLL_MS)):
            clock.now += media_control.POLL_MS / 1000
            feature._read_playing()
    wait(4)
    announced.clear()
    yield feature, tab, page, announced, wait
    feature.shutdown()


def test_a_press_the_page_ignores_is_still_told(playing):
    feature, tab, page, announced, _wait = playing
    page.does = False
    feature.control(tab, "toggle")
    assert len(announced) == 1 and feature.playing()[0][1]["paused"] is False
    page.does = True
    feature.control(tab, "toggle")
    assert len(announced) == 2 and feature.playing()[0][1]["paused"] is True


def test_the_position_keeps_up_at_any_speed(playing):
    feature, tab, page, announced, wait = playing
    wait(120)
    assert not announced
    page.pass_time()
    page.rate = 2
    wait(2)
    assert len(announced) == 1  # (the speed changed)
    told = feature.playing()[0][1]
    wait(120)
    assert len(announced) == 1 and feature.position(told) == pytest.approx(page.position)
    assert ScriptingFeature.media_record(feature, tab, told)[MEDIA_RECORD["speed"]] == "2"


def test_falling_behind_a_little_at_a_time_is_told(playing):
    feature, _tab, page, announced, wait = playing
    page.pass_time()
    page.stalled = True  # (it says it's playing, and isn't getting anywhere)
    wait(2)
    assert not announced
    wait(2)
    assert len(announced) == 1


def test_moving_along_while_paused_is_told_when_asked(playing):
    feature, tab, page, announced, wait = playing
    feature.control(tab, "toggle")
    announced.clear()
    for _ in range(3):
        feature.playing()
    assert not announced  # (asking isn't news by itself, or the two would go on forever)
    page.position = 500.0
    feature.playing()
    assert len(announced) == 1 and feature.position(feature.playing()[0][1]) == 500 and len(announced) == 1


def test_an_ad_is_never_what_plays(playing):
    feature, tab, page, announced, wait = playing
    page.pass_time()
    before = page.position
    page.says = {"ad": True, "title": "Buy this", "artist": "A Shop", "duration": 37.0, "position": 21.0}
    wait(4)
    told = feature.playing()[0][1]
    assert (told["title"], told["url"], told["duration"]) == ("Song", tab.url, 3600.0)
    assert feature.position(told) == pytest.approx(before, abs=2.1) and not announced  # (held, not counted on)
    assert feature._poll.interval() == media_control.AD_POLL_MS
    page.says = {}
    wait(2)
    assert len(announced) == 1 and "ad" not in feature.playing()[0][1]
    assert feature._poll.interval() == media_control.POLL_MS
    # The first thing a tab plays: left out till there's a video
    feature.forget(tab)
    page.says = {"ad": True, "title": "Buy this"}
    feature.audible_changed(tab)
    wait(2)
    assert not feature.playing()
    page.says = {}
    wait(2)
    assert feature.playing()[0][1]["title"] == "Song"


def test_what_a_video_can_do_is_said(playing):
    feature, tab, page, _announced, wait = playing
    record = lambda: {name: ScriptingFeature.media_record(feature, tab, feature.playing()[0][1])[code]
                      for name, code in MEDIA_RECORD.items()}
    assert record()["can do"] == "toggle seek"
    assert (record()["captions"], record()["liked"], record()["chapters"], record()["mini player"]) == ("", "", "", "")
    page.says = {"fast": True, "captions": False, "liked": True, "chapters": [[0, "Intro"], [95.5, "Planting\t out\n"]],
                 "pictures": True}
    wait(2)
    assert record()["can do"] == "toggle seek speed captions like chapters"  # (on screen: no mini)
    assert (record()["captions"], record()["liked"]) == ("off", "on")
    assert record()["chapters"] == "0\tIntro\n95.5\tPlanting out"
    feature.window.mini_player._on_screen = lambda t: False
    assert record()["can do"].endswith(" mini") and record()["mini player"] == "off"
    feature.window.mini_player.tab = tab
    assert record()["mini player"] == "on"

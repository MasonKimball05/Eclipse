"""What other apps are told of a YouTube video, and can do with it: on a made-up page at YouTube's address, never the
real one."""
import pytest
from PyQt6.QtCore import QUrl
from PyQt6.QtWebEngineCore import QWebEngineSettings

from browser import macos, media_control
from browser.scripting import MEDIA_RECORD, SUITE, TO_POSITION
from live_helpers import open_page, pause, run_js, wait_until

PAGE = """<html><head><title>(2) A Garden in May - YouTube</title><style>video { width: 320px; height: 180px }</style></head><body>
<ytd-masthead><button id="avatar-btn">me</button></ytd-masthead>
<ytd-ad-slot-renderer><video id="promoted" muted loop></video></ytd-ad-slot-renderer>
<div id="movie_player" class="html5-video-player"><video id="main" loop></video><a class="ytp-title-link">A Garden in May</a>
  <button class="ytp-subtitles-button" aria-pressed="false">cc</button></div>
<ytd-watch-metadata><ytd-channel-name><a>Gardener</a></ytd-channel-name>
  <like-button-view-model><button aria-pressed="false">like</button></like-button-view-model></ytd-watch-metadata>
<ytd-macro-markers-list-item-renderer><a href="/watch?v=may&t=95s">
  <h4>Planting</h4>
  1:35</a></ytd-macro-markers-list-item-renderer>
<ytd-macro-markers-list-item-renderer><a href="/watch?v=may"><h4>Intro</h4>
  0:00</a></ytd-macro-markers-list-item-renderer>
<ytd-macro-markers-list-item-renderer><a href="/watch?v=april&t=5s"><h4>The one before</h4>
  0:05</a></ytd-macro-markers-list-item-renderer>
<script>
window.presses = [];
for (const b of document.querySelectorAll('.ytp-subtitles-button, like-button-view-model button'))
  b.onclick = () => { presses.push(b.textContent); b.setAttribute('aria-pressed', b.getAttribute('aria-pressed') !== 'true'); };
const says = (title, artist) => navigator.mediaSession.metadata = new MediaMetadata({title, artist});
function film(v, sound) {  // a picture that moves, with a sound too quiet to hear
  const c = document.createElement('canvas'); c.width = 320; c.height = 180;
  const g = c.getContext('2d'); let n = 0;
  setInterval(() => { g.fillStyle = `hsl(${n++ % 360} 80% 50%)`; g.fillRect(0, 0, 320, 180); }, 50);
  const stream = c.captureStream(20);
  if (sound) {
    const a = new AudioContext(), o = a.createOscillator(), quiet = a.createGain(), out = a.createMediaStreamDestination();
    quiet.gain.value = 0.002; o.connect(quiet); quiet.connect(out); o.start();
    stream.addTrack(out.stream.getAudioTracks()[0]);
  }
  v.srcObject = stream; v.play();
}
film(document.getElementById('promoted'), false);
film(document.getElementById('main'), true);
says('A Garden in May', 'Gardener');
</script></body></html>"""


@pytest.fixture
def video(window, site, monkeypatch):
    if macos._objc is None:
        pytest.skip("macOS's Apple events")
    window.profile.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
    monkeypatch.setattr(window, "bring_to_front", lambda: pytest.fail("it came to the front"))
    monkeypatch.setattr(media_control, "SHORTEST", 0)
    tab = open_page(window, f"{site}/index.html")
    tab.view.setHtml(PAGE, QUrl("https://www.youtube.com/watch?v=may"))
    ask = lambda command, **params: macos.ask_self(SUITE, command, params)

    def found():
        said = [{name: m[code] for name, code in MEDIA_RECORD.items()} for m in ask("NwPl")]
        return next((m for m in said if m["id"] == tab.id), {})
    assert wait_until(lambda: found().get("state") == "playing", 12)
    yield tab, found, lambda command, to: ask(command, **{"----": tab.id, TO_POSITION: to})
    window.mini_player.give_back()


def test_its_the_video_that_plays_not_an_ad(window, video):
    tab, found, _tell = video
    assert (found()["title"], found()["artist"]) == ("A Garden in May", "Gardener")
    page = lambda script: run_js(tab.view, script)
    set_player = "document.querySelector('#movie_player').classList.%s('ad-interrupting')"
    in_page = lambda script: tab.view.page().runJavaScript(script)  # (in the page's own world)
    # An ad in the player: the video stays what plays, with its own address
    page(set_player % "add")
    in_page("says('Gifts fast', 'A Shop')")
    pause(2.6)
    assert (found()["title"], found()["artist"]) == ("A Garden in May", "Gardener") and "watch?v=may" in found()["URL"]
    # Over, with the ad's words still up
    page(set_player % "remove")
    pause(1.2)
    assert (found()["title"], found()["artist"], found()["state"]) == ("A Garden in May", "Gardener", "playing")
    assert found()["artwork"] == "https://i.ytimg.com/vi/may/hqdefault.jpg"
    # Paused, with one still going in the page's lists (put away by the ad blocker, it plays on)
    page("document.querySelector('#main').pause()")
    assert wait_until(lambda: found()["state"] == "paused", 5)
    assert found()["title"] == "A Garden in May"
    assert not page("document.querySelector('#promoted').paused")


def test_its_captions_like_and_chapters(window, video):
    tab, found, tell = video
    pressed = lambda: run_js(tab.view, "[...document.querySelectorAll('[aria-pressed]')].map(b => b.ariaPressed).join()")
    assert found()["can do"].split() == ["toggle", "captions", "like", "chapters"]  # (a stream, and on screen)
    assert found()["chapters"] == "0\tIntro\n95\tPlanting"
    for _ in range(2):  # (a state, not a toggle)
        tell("CpMd", "on")
        tell("LkMd", "on")
        assert wait_until(lambda: (found()["captions"], found()["liked"]) == ("on", "on"), 3) and pressed() == "true,true"
    # The page has gone on to another video since it was shown: that one isn't liked
    window.feature("media_control").media[tab]["video"] = "april"
    tell("LkMd", "off")
    pause(0.5)
    assert pressed() == "true,true"
    for command, to in (("SpMd", "3"), ("SpMd", "nan"), ("CpMd", "maybe"), ("LkMd", ""), ("MnMd", "1")):
        with pytest.raises(macos.ScriptError, match="takes"):
            tell(command, to)
    # Signed out: no like to offer
    run_js(tab.view, "document.querySelector('#avatar-btn').remove()")
    assert wait_until(lambda: "like" not in found()["can do"].split() and found()["liked"] == "", 5)
    with pytest.raises(macos.ScriptError, match="no like button"):
        tell("LkMd", "on")


def test_into_the_mini_player_and_back(window, site, video, monkeypatch):
    tab, found, tell = video
    assert found()["mini player"] == ""
    with pytest.raises(macos.ScriptError, match="on screen"):
        tell("MnMd", "on")
    monkeypatch.setitem(window.store.settings, "mini_player_enabled", False)  # (not on its own, only when asked)
    announced = []
    monkeypatch.setattr(macos, "tell_other_apps", announced.append)
    window.open_url(f"{site}/index.html")
    assert wait_until(lambda: found()["mini player"] == "off", 5) and announced and "mini" in found()["can do"].split()
    announced.clear()
    tell("MnMd", "on")
    assert wait_until(lambda: window.mini_player.tab is tab, 4) and found()["mini player"] == "on" and announced
    announced.clear()
    tell("MnMd", "off")
    assert window.mini_player.tab is None and found()["mini player"] == "off" and announced
    assert found()["state"] == "playing"


def test_any_pages_speed(window, site, video):
    tab, _found, _tell = video
    song = open_page(window, f"{site}/index.html")
    run_js(song.view, "const a = document.createElement('audio'); a.src = 'tone.wav'; a.loop = true; document.body.append(a);"
                      "a.play(); 1")
    ask = lambda command, **params: macos.ask_self(SUITE, command, params)
    found = lambda: next(({n: m[c] for n, c in MEDIA_RECORD.items()} for m in ask("NwPl")
                          if m[MEDIA_RECORD["id"]] == song.id), {})
    assert wait_until(lambda: "speed" in found().get("can do", "").split(), 10) and found()["captions"] == ""
    ask("SpMd", **{"----": song.id, TO_POSITION: "1.5"})
    assert wait_until(lambda: found()["speed"] == "1.5", 3)
    with pytest.raises(macos.ScriptError, match="no captions button"):
        ask("CpMd", **{"----": song.id, TO_POSITION: "on"})


REFUSED = """<html><body><ytd-watch-flexy><yt-playability-error-supported-renderers id="error-screen"><div id="container">
<ytd-enforcement-message-view-model id="refused">Ad blockers violate YouTube's Terms of Service</ytd-enforcement-message-view-model>
</div></yt-playability-error-supported-renderers></ytd-watch-flexy>
<tp-yt-paper-dialog><ytd-enforcement-message-view-model id="popup">Ad blockers are not allowed</ytd-enforcement-message-view-model>
</tp-yt-paper-dialog></body></html>"""


def test_a_video_youtube_refuses_says_so(window, site):
    """Its message was hidden in the player too, which left it black; over a video that plays, it's still put away."""
    tab = open_page(window, f"{site}/index.html")
    there = []
    tab.view.loadFinished.connect(there.append)
    tab.view.setHtml(REFUSED, QUrl("https://www.youtube.com/watch?v=refused"))
    assert wait_until(lambda: there, 10)  # (asked while the page is being changed, a question is never answered)
    shown = lambda which: run_js(tab.view, f"document.getElementById('{which}')?.getClientRects().length")
    assert wait_until(lambda: shown("popup") == 0, 5)
    pause(0.6)  # (the skipper has had its look)
    assert shown("refused") == 1 and shown("popup") == 0


def test_turning_ad_blocking_off_loads_the_page_again(window, site):
    tab = open_page(window, f"{site}/index.html")
    was = window.adblock.enabled
    try:
        for _turn in range(2):
            run_js(tab.view, "window.before = 1")
            window.toggle_adblock()
            assert wait_until(lambda: run_js(tab.view, "document.readyState === 'complete' && !window.before"), 8)
    finally:
        if window.adblock.enabled != was:
            window.toggle_adblock()

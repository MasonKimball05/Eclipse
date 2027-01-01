# Eclipse's features, end to end, in the real window: swipes, Now Playing, Browse for Me, Easels, GitHub,
# Boosts and Ask About This Page. Run with:  ./run.sh --live-tests

import json
import os
import sys
import time

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer, QUrl
from PyQt6.QtGui import QMouseEvent, QWheelEvent
from PyQt6.QtWebEngineCore import QWebEngineSettings
from PyQt6.QtWidgets import QApplication

from live_helpers import at_most, lift, loaded, needs_a_camera, open_page, out_of_sight, pause, run_js, swipe, wait_until


def _sidebar_swipe(window, steps, step_dx, gap=0.016, end=True, begin=True, clock=None):
    """Two fingers sideways on the sidebar: `steps` moves of `step_dx` points each. With `clock` (see
    _steady_clock), the swipe's speed is measured as `gap` apart however long the Mac takes per event."""
    target = window.sidebar.scroll.viewport()
    at = QPointF(60, 200)

    def send(phase, dx):
        if clock is not None:
            clock[0] += gap
        QApplication.sendEvent(target, QWheelEvent(at, QPointF(target.mapToGlobal(at.toPoint())), QPoint(int(dx), 0),
                                                   QPoint(int(dx) * 4, 0), Qt.MouseButton.NoButton,
                                                   Qt.KeyboardModifier.NoModifier, phase, False))
        QApplication.processEvents()  # (one event per pass of the event loop, as from a trackpad)
    if begin:
        send(Qt.ScrollPhase.ScrollBegin, 0)
    for _ in range(steps):
        send(Qt.ScrollPhase.ScrollUpdate, step_dx)
        time.sleep(gap)
    if end:
        send(Qt.ScrollPhase.ScrollEnd, 0)


def _steady_clock(monkeypatch):
    """A clock for the gesture code that only moves as _sidebar_swipe sends events: on a busy Mac a quick
    flick would otherwise arrive as a slow drag (each event late), which rightly isn't a flick."""
    import types
    import browser.gestures
    clock = [1000.0]
    monkeypatch.setattr(browser.gestures, "time", types.SimpleNamespace(monotonic=lambda: clock[0]))
    return clock


def _two_spaces(window):
    if len(window.store.spaces) < 2:
        window.store.add_space("Work", "#22c55e")
        window.sidebar.rebuild()
        pause(0.3)
    return window.store.spaces[:2]


GITHUB_RELEASES = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Release notes from qtwebengine</title>
<entry><title>v6.12.0</title><link rel="alternate" type="text/html" href="https://github.com/qt/qtwebengine/releases/tag/v6.12.0"/></entry>
<entry><title>v6.11.2</title><link rel="alternate" type="text/html" href="https://github.com/qt/qtwebengine/releases/tag/v6.11.2"/></entry>
</feed>"""


def test_swipe_goes_back_and_forward_but_not_over_a_scroller(window, site):
    tab = open_page(window, f"{site}/index.html")
    tab.view.load(QUrl(f"{site}/carousel.html"))
    assert loaded(tab.view)
    run_js(tab.view, "document.getElementById('c').scrollLeft = 500")
    swipe(tab.view, 400, QPoint(200, 150))  # over the carousel, which can still scroll left
    pause(1)
    assert tab.view.url().fileName() == "carousel.html"
    swipe(tab.view, 400)  # on the page itself
    assert wait_until(lambda: tab.view.url().fileName() == "index.html", 5)
    swipe(tab.view, -400)
    assert wait_until(lambda: tab.view.url().fileName() == "carousel.html", 5)


def test_now_playing_card_controls_a_background_tab(window, site):
    window.profile.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
    radio = open_page(window, f"{site}/music.html")
    assert wait_until(lambda: window.tab_audio(radio)[0], 8), "the page never played"
    open_page(window, f"{site}/index.html")
    card = window.feature("now_playing").card
    assert wait_until(lambda: card.isVisible(), 5)
    assert card.title.text() == "Blue in Green" and card.subtitle.text() == "Miles Davis"
    card.play_btn.click()
    assert wait_until(lambda: run_js(radio.view, "document.documentElement.getAttribute('data-pb-media')") == "paused", 5)
    # Its right-click menu: what it can do; Dismiss hides it, the music going on, till you visit the tab
    player = window.feature("now_playing").player
    card.play_btn.click()  # (playing again)
    assert wait_until(lambda: run_js(radio.view, "document.documentElement.getAttribute('data-pb-media')") == "playing", 5)
    player.refresh()
    assert wait_until(lambda: [a[1] for a in player.menu_actions() if a][:2] == ["Go to Tab", "Pause"], 5)
    assert {"Mute Tab", "Dismiss", "Stop", "Close Tab"} <= {a[1] for a in player.menu_actions() if a}
    player.dismiss()
    assert not card.isVisible()
    player.audible_changed(radio)  # (still playing: it stays away)
    pause(0.6)
    assert not card.isVisible() and player.dismissed is radio
    window.activate_tab(radio)
    assert player.dismissed is None


@pytest.mark.skipif(sys.platform != "darwin", reason="Metal is a Mac's")
def test_the_first_page_after_a_launch_doesnt_remake_the_window(window, site):
    # (a launch opens on no tab: the first page used to have Qt switch the window to the GPU there and then,
    # remaking it, so everything in it hid, showed again and jumped)
    from PyQt6.QtCore import QEvent, QObject
    from PyQt6.QtGui import QSurface
    assert window.current_tab is None or window.current_tab.view is None
    handle = window.windowHandle()
    assert handle.surfaceType() == QSurface.SurfaceType.MetalSurface  # (already, before any page)
    number = int(handle.winId())
    flickers = []

    class Watch(QObject):
        def eventFilter(self, obj, event):
            if event.type() in (QEvent.Type.Hide, QEvent.Type.Show):
                flickers.append(event.type())
            return False
    watch = Watch()
    window.sidebar.installEventFilter(watch)
    open_page(window, site + "/article.html")
    window.sidebar.removeEventFilter(watch)
    assert int(window.windowHandle().winId()) == number and not flickers


def test_up_next_card_right_click_says_done_or_hides_for_today(window, tmp_path, monkeypatch):
    import datetime
    import json
    from browser import upnext
    now = datetime.datetime.now().astimezone()
    if now.hour >= 22:
        pytest.skip("needs two events still to come today")
    at = lambda minutes: (now + datetime.timedelta(minutes=minutes)).isoformat()  # noqa: E731
    feed = tmp_path / "feed.json"
    feed.write_text(json.dumps({"today": [
        {"title": "Standup", "start": at(10), "end": at(25), "place": "https://meet.google.com/abc-defg-hij"},
        {"title": "Review", "start": at(40), "end": at(70)}]}))
    up = window.feature("up_next").up_next
    monkeypatch.setattr(up, "path", feed)
    monkeypatch.setitem(window.store.settings, upnext.SETTING, True)  # (off in the tests, but for this feed)
    for key in (upnext.HIDDEN, upnext.QUIET):
        monkeypatch.delitem(window.store.settings, key, raising=False)
    up.refresh()
    assert wait_until(lambda: up.event is not None and up.event["title"] == "Standup", 3)
    names = [a[1] for a in up.menu_actions() if a]
    assert names == ["Join Meeting", "Copy Meeting Link", "Open in Daybook", "Done, Show the Next One",
                     "Hide for the Rest of Today"]
    up.done()  # (the next one shows, and Standup stays done)
    assert up.event["title"] == "Review" and "Join Meeting" not in [a[1] for a in up.menu_actions() if a]
    up.refresh()
    assert up.event["title"] == "Review"
    up.quiet_today()
    assert up.event is None
    monkeypatch.delitem(window.store.settings, upnext.QUIET)
    monkeypatch.delitem(window.store.settings, upnext.HIDDEN)
    up.refresh()
    assert up.event["title"] == "Standup"
    monkeypatch.undo()
    up.refresh()


def test_space_swipe_follows_the_fingers_and_springs_back_only_if_barely_moved(window, site):
    open_page(window, f"{site}/index.html")
    first, second = _two_spaces(window)
    width = window.sidebar.width()
    swipe = window.feature("gestures").space_swipe
    _sidebar_swipe(window, 3, -width * 0.02, gap=0.03, end=False)  # a nudge, slowly, fingers still down
    assert wait_until(lambda: swipe.slide is not None and abs(swipe.slide.travel - width * 0.06) < width * 0.03, 1)
    pause(0.15)  # resting before letting go: no flick
    _sidebar_swipe(window, 0, 0, begin=False)
    assert wait_until(lambda: swipe.slide is None, 2)
    pause(0.1)
    assert window.store.active_space is first  # barely moved: back where it was
    # A swipe is meant: 40% of the way, slowly, is enough (it used to take half, and sprang back)
    _sidebar_swipe(window, 10, -width * 0.04, gap=0.03, end=False)
    slide = swipe.slide
    assert slide is not None and slide.after is not None
    assert wait_until(lambda: abs(slide.travel - width * 0.4) < width * 0.05, 1)  # it's where the fingers are
    pause(0.15)
    _sidebar_swipe(window, 0, 0, begin=False)
    assert wait_until(lambda: swipe.slide is None, 2)
    assert wait_until(lambda: window.store.active_space is second, 2)
    window.switch_space(first)
    pause(0.6)


def test_space_swipe_past_halfway_or_a_flick_switches(window, site, monkeypatch):
    open_page(window, f"{site}/index.html")
    first, second = _two_spaces(window)
    width = window.sidebar.width()
    clock = _steady_clock(monkeypatch)
    _sidebar_swipe(window, 14, -width * 0.05, gap=0.03, clock=clock)  # 70%, then let go
    assert wait_until(lambda: window.feature("gestures").space_swipe.slide is None, 2)
    assert window.store.active_space is second
    _sidebar_swipe(window, 4, width * 0.05, gap=0.008, clock=clock)  # a short quick flick back
    assert wait_until(lambda: window.feature("gestures").space_swipe.slide is None, 2)
    assert window.store.active_space is first


def test_space_swipe_with_one_space_only_gives_a_little(window, site):
    open_page(window, f"{site}/index.html")
    only = window.store.active_space
    window.store.spaces[:] = [only]
    window.sidebar.rebuild()
    pause(0.2)
    _sidebar_swipe(window, 20, -30, end=False)
    assert window.feature("gestures").space_swipe.slide.travel < 80  # 600 points of swiping, under 80 of movement
    _sidebar_swipe(window, 0, 0, begin=False)
    assert wait_until(lambda: window.feature("gestures").space_swipe.slide is None, 2)
    assert window.store.active_space is only


def test_the_page_follows_a_back_swipe_over_a_picture_of_the_last_one(window, site):
    tab = open_page(window, f"{site}/index.html")
    pause(0.3)
    tab.view.load(QUrl(f"{site}/links.html"))
    assert loaded(tab.view)
    pause(0.3)
    seen = {}

    def look():
        gesture = window.feature("gestures").swipes._gestures.get(id(tab.view))
        seen["slide"] = gesture and gesture.slide
        seen["travel"] = gesture and gesture.slide and gesture.slide.travel
    swipe(tab.view, 240, end=False, during=look)  # 9 of 12 steps in: 180 points
    slide = seen["slide"]
    assert slide is not None and abs(seen["travel"] - (180 - 14)) < 25  # right under the fingers
    shot = window.feature("gestures").swipes.snapshots.get(tab.view, 0, QUrl(f"{site}/index.html"))
    assert shot is not None and slide.other is shot  # the real page underneath, not a placeholder
    lift(tab.view)  # resting at 240 of ~830: not far enough
    assert wait_until(lambda: out_of_sight(slide), 3)
    pause(0.3)
    assert tab.view.url().fileName() == "links.html"
    swipe(tab.view, 420)  # far enough this time
    assert wait_until(lambda: tab.view.url().fileName() == "index.html", 5)
    assert wait_until(lambda: not window.feature("gestures").swipes._landing, 3)  # the picture lifted once it arrived


def test_swiping_straight_back_shows_only_the_two_spaces(window, site):
    from browser.gestures import SpaceSlide
    first, second = _two_spaces(window)
    open_page(window, f"{site}/index.html")
    width = window.sidebar.width()
    swipes = window.feature("gestures").space_swipe
    _sidebar_swipe(window, 14, -width * 0.05, gap=0.01)  # over to the second, let go
    assert wait_until(lambda: swipes.slide is None, 4)
    _sidebar_swipe(window, 6, width * 0.05, gap=0.01, end=False)  # straight back, while it's still fading
    assert wait_until(lambda: swipes.slide is not None, 2)  # (a busy machine can take a moment to start it)
    # The last one's gone, not baked into this one's pictures
    assert wait_until(lambda: [c for c in window.findChildren(SpaceSlide) if c.isVisible()] == [swipes.slide], 2)
    _sidebar_swipe(window, 8, width * 0.05, gap=0.01, begin=False)
    assert wait_until(lambda: swipes.slide is None, 4)
    assert window.store.active_space is first
    # Its cover fades away once the sidebar's caught up (a moment longer on a busy machine), never left behind
    assert wait_until(lambda: not [c for c in window.findChildren(SpaceSlide) if c.isVisible()], 2)


def test_a_keyboard_switch_mid_swipe_never_wedges_the_sidebar(window, site):
    first, second = _two_spaces(window)
    open_page(window, f"{site}/index.html")
    width = window.sidebar.width()
    _sidebar_swipe(window, 14, -width * 0.05, gap=0.01)  # let go: it's settling…
    assert window.feature("gestures").space_swipe.state == "settling"
    window.cycle_space(1)  # …and ⌃⌥→ (or a Space dot) comes in now
    pause(0.4)
    assert window.feature("gestures").space_swipe.slide is None and window.feature("gestures").space_swipe.state not in ("mine", "settling")
    # The tab list still scrolls, and Space swipes still work
    target = window.sidebar.scroll.viewport()
    at = QPointF(60, 200)
    for phase, dy in ((Qt.ScrollPhase.ScrollBegin, 0), (Qt.ScrollPhase.ScrollUpdate, 20), (Qt.ScrollPhase.ScrollUpdate, 20)):
        event = QWheelEvent(at, QPointF(target.mapToGlobal(at.toPoint())), QPoint(0, dy), QPoint(0, dy * 4),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, phase, False)
        used = window.feature("gestures").space_swipe.wheel(event)
        QApplication.processEvents()
    assert used is False  # a vertical scroll is the tab list's, not swallowed
    _sidebar_swipe(window, 0, 0, begin=False)
    before = window.store.active_space
    _sidebar_swipe(window, 14, -width * 0.05, gap=0.01)
    assert wait_until(lambda: window.feature("gestures").space_swipe.slide is None, 2)
    assert window.store.active_space is not before


def test_a_second_back_swipe_while_the_first_lands_leaves_no_old_picture(window, site):
    from browser.gestures import PageSlide
    tab = open_page(window, f"{site}/index.html")
    for page in ("links.html", "img.html"):
        tab.view.load(QUrl(f"{site}/{page}"))
        assert loaded(tab.view)
        pause(0.2)
    target = tab.view.focusProxy()
    at = QPoint(600, 450)

    def send(phase, dx):
        QApplication.sendEvent(target, QWheelEvent(QPointF(at), QPointF(target.mapToGlobal(at)), QPoint(int(dx), 0),
                                                   QPoint(int(dx) * 4, 0), Qt.MouseButton.NoButton,
                                                   Qt.KeyboardModifier.NoModifier, phase, False))
    for _ in range(2):  # two quick flicks back, the second while the first is still landing
        send(Qt.ScrollPhase.ScrollBegin, 0)
        for _ in range(8):
            send(Qt.ScrollPhase.ScrollUpdate, 60)
            pause(0.016)
        send(Qt.ScrollPhase.ScrollMomentum, 30)
        pause(0.05)
    assert wait_until(lambda: not [s for s in tab.view.findChildren(PageSlide) if s.isVisible()], 4)
    assert tab.view.url().fileName() == "index.html"  # back twice


def test_a_slow_page_swipe_doesnt_swallow_the_mouse_wheel(window, site):
    tab = open_page(window, f"{site}/index.html")
    tab.view.load(QUrl(f"{site}/links.html"))
    assert loaded(tab.view)
    swipe(tab.view, 120)  # a short, slow swipe: it springs back, the fingers lift without a glide
    pause(0.4)
    assert id(tab.view) not in window.feature("gestures").swipes._gliding


def test_closing_a_browse_for_me_tab_stops_its_search(window, monkeypatch):
    from PyQt6.QtCore import QObject, pyqtSignal
    from browser import window as window_module

    class FakeRun(QObject):
        status, sources_found, partial = pyqtSignal(str), pyqtSignal(list), pyqtSignal(str)
        finished, failed = pyqtSignal(str, str), pyqtSignal(str)
        made = []

        def __init__(self, *args):
            super().__init__()
            self.cancelled = False
            FakeRun.made.append(self)

        def start(self):
            pass

        def cancel(self):
            self.cancelled = True
    import browser.claude_feature as claude_module
    claude = window.feature("claude")
    monkeypatch.setattr(claude_module, "BrowseForMe", FakeRun)
    monkeypatch.setattr(type(claude.claude), "available", property(lambda self: True))
    claude.browse_for_me("best espresso grinder")
    run = FakeRun.made[-1]
    tab = window.current_tab
    assert not run.cancelled
    window.close_tab(tab)
    assert wait_until(lambda: run.cancelled, 1)
    assert run not in claude._browse_runs


def test_easel_handles_resize_and_the_easel_exports(window, tmp_path, monkeypatch):
    from PyQt6.QtCore import QRectF
    from PyQt6.QtGui import QColor, QImage
    from PyQt6.QtWidgets import QGraphicsRectItem
    from browser.easel import _movable, geometry
    window.store.settings["ytdlp"] = {"folder": str(tmp_path)}
    tab = window.feature("easels").new_easel()
    easel = tab.view
    assert wait_until(lambda: easel.isVisible(), 3)
    box = _movable(QGraphicsRectItem(QRectF(0, 0, 120, 80)), "rect")
    easel.scene.addItem(box)
    image = QImage(200, 100, QImage.Format.Format_ARGB32)
    image.fill(QColor("teal"))
    picture = easel.add_image(image, at=QRectF(0, 200, 0, 0).topLeft())
    easel.canvas.resetTransform()
    easel.canvas.centerOn(100, 150)
    pause(0.1)
    # Pick the box and drag its bottom-right handle with the mouse
    easel.scene.clearSelection()
    box.setSelected(True)
    viewport = easel.canvas.viewport()
    start = easel.canvas.mapFromScene(geometry(box).bottomRight())
    end = start + QPoint(80, 40)

    def mouse(kind, at, buttons):
        event = QMouseEvent(kind, QPointF(at), QPointF(viewport.mapToGlobal(at)), Qt.MouseButton.LeftButton,
                            buttons, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(viewport, event)

    mouse(QEvent.Type.MouseButtonPress, start, Qt.MouseButton.LeftButton)
    for step in range(1, 6):
        mouse(QEvent.Type.MouseMove, start + (end - start) * step / 5, Qt.MouseButton.LeftButton)
    mouse(QEvent.Type.MouseButtonRelease, end, Qt.MouseButton.NoButton)
    assert geometry(box).size().toSize().width() == 200 and geometry(box).size().toSize().height() == 120
    assert geometry(box).topLeft() == QPointF(0, 0)  # the opposite corner stayed put
    # One undo step for the whole drag
    easel.undo()
    pause(0.05)
    restored = [i for i in easel.scene.items() if i.data(0) == "rect"][0]
    assert geometry(restored).width() == 120
    # A picture keeps its shape however the handle is dragged
    easel.scene.clearSelection()
    picture = [i for i in easel.scene.items() if i.data(0) == "image"][0]
    picture.setSelected(True)
    start = easel.canvas.mapFromScene(geometry(picture).bottomRight())
    mouse(QEvent.Type.MouseButtonPress, start, Qt.MouseButton.LeftButton)
    mouse(QEvent.Type.MouseMove, start + QPoint(200, 0), Qt.MouseButton.LeftButton)
    mouse(QEvent.Type.MouseButtonRelease, start + QPoint(200, 0), Qt.MouseButton.NoButton)
    shape = geometry(picture)
    assert round(shape.width()) == 400 and round(shape.height()) == 200

    # Export: copy, PNG, PDF, each from the toolbar's menu
    saved = {}
    monkeypatch.setattr(window, "toast", lambda text, *a, **k: saved.update(text=text))
    easel.export.emit("copy")
    assert saved["text"] == "Copied the easel as an image" and not QApplication.clipboard().image().isNull()
    easel.export.emit("png")
    easel.export.emit("pdf")
    pngs, pdfs = list(tmp_path.glob("*.png")), list(tmp_path.glob("*.pdf"))
    assert [p.name for p in pngs] == ["Untitled Easel.png"] and [p.name for p in pdfs] == ["Untitled Easel.pdf"]
    assert QImage(str(pngs[0])).width() > 0 and pdfs[0].read_bytes().startswith(b"%PDF")
    easel.export.emit("png")  # a second one doesn't overwrite the first
    assert (tmp_path / "Untitled Easel 2.png").exists()
    from PyQt6.QtWidgets import QToolButton
    share = next(b for b in easel.toolbar.findChildren(QToolButton) if b.menu() is not None)
    assert [a.text() for a in share.menu().actions()] == ["Copy as Image", "Save as PNG", "Save as PDF"]
    window.close_tab(tab)


def test_follow_releases_of_a_github_repo(window, monkeypatch):
    from browser.models import Tab
    asked = []

    def fake_get(url, done, fail, headers=None, secret=False):  # (GitHub, without the network)
        asked.append(url)
        QTimer.singleShot(0, lambda: done(GITHUB_RELEASES, url))
    monkeypatch.setattr(window.feature("live_folders").folders, "_get", fake_get)
    toasts = []
    monkeypatch.setattr(window, "toast", lambda text, *a, **k: toasts.append(text))
    # ⌘T offers it on any page of a repo, and nowhere else
    previous = window.current_tab
    window.current_tab = Tab("https://github.com/qt/qtwebengine/pulls", "Pull requests")
    try:
        follow = [c for c in window.commands() if c[0].startswith("Follow Releases")]
    finally:
        window.current_tab = previous
    assert [c[0] for c in follow] == ["Follow Releases of qt/qtwebengine"]
    assert not [c for c in window.commands() if c[0].startswith("Follow Releases")]
    follow[0][2]()
    assert wait_until(lambda: any("up to date" in t for t in toasts), 3), toasts
    assert asked == ["https://github.com/qt/qtwebengine/releases.atom"]
    folder = next(f for f in window.store.active_space.pinned if getattr(f, "live", None)
                  and f.live.get("url") == "https://github.com/qt/qtwebengine")
    assert folder.name == "qtwebengine Releases"
    assert [t.title for t in folder.children] == ["v6.12.0", "v6.11.2"]
    # A feed folder given a repo's address names itself from GitHub's feed title, tidied
    window.feature("live_folders").create_live_folder({"kind": "feed", "url": "https://github.com/qt/qtbase"}, "qtbase")
    assert wait_until(lambda: any(f.name == "qtwebengine Releases" and f is not folder
                                  for f in window.store.active_space.pinned if getattr(f, "live", None)), 3)


def test_github_folder_fills_its_sub_folders(window, site, monkeypatch):
    from browser.live_folders import OVERVIEW
    from browser.models import Folder, walk_tabs
    from browser.sidebar import FolderRow
    answers = {
        "review": [{"title": "Fix login", "url": f"{site}/index.html?pr7", "repository": {"name": "parliament"},
                    "number": 7, "isPullRequest": True}],
        "mine": [], "assigned": [], "notifications": None,  # (None: gh can't read them)
        "yours": [{"title": "Dark mode", "url": f"{site}/index.html?i9", "repository": {"name": "eclipse"},
                   "number": 9, "isPullRequest": False}],
    }

    def fake_gh(args, done, fail):  # (gh, answered from here)
        key = next(k for k, a in OVERVIEW.items() if a == args)
        QTimer.singleShot(0, lambda: done(answers[key]) if answers[key] is not None else fail("HTTP 403"))
    monkeypatch.setattr(window.feature("live_folders").folders, "_gh", fake_gh)
    monkeypatch.setattr("browser.live_folders.find_tool", lambda name: "/usr/bin/true")
    toasts = []
    monkeypatch.setattr(window, "toast", lambda text, *a, **k: toasts.append(text))
    add = next(c for c in window.commands() if c[0] == "Add GitHub Folder (PRs, Issues, Repos)")
    add[2]()
    assert wait_until(lambda: "“GitHub” is up to date" in toasts, 3), toasts
    folder = next(f for f in window.store.active_space.pinned if isinstance(f, Folder) and f.live
                  and f.live.get("query") == "overview")
    assert [(f.name, [t.title for t in f.children]) for f in folder.children] == \
        [("Review Requested", ["Fix login · parliament"]), ("eclipse", ["#9 Dark mode"])]
    add[2]()  # one is enough
    assert toasts[-1] == "You have one already: “GitHub”"

    # Something new arrives: counted on the folder and on its sub-folder, until opened
    answers["yours"].append({"title": "Menu bug", "url": f"{site}/index.html?i10", "repository": {"name": "eclipse"},
                             "number": 10, "isPullRequest": False})
    window.feature("live_folders").folders.refresh(folder)
    assert wait_until(lambda: any(t.fresh for t in walk_tabs(folder.children)), 3)
    for sub in folder.children:
        sub.expanded = True
    window.store._changed()
    pause(0.2)
    rows = {r.folder.name: r for r in window.sidebar.findChildren(FolderRow) if r.isVisible()}
    assert rows["GitHub"].count_text == "1 new" and rows["eclipse"].count_text == "1 new"
    fresh = next(t for t in walk_tabs(folder.children) if t.fresh)
    window.activate_tab(fresh)
    pause(0.1)
    assert not fresh.fresh and rows["eclipse"].count_text == "" and rows["GitHub"].count_text == ""
    # A sub-folder can't be dragged out, and nothing can be dropped in
    from browser.models import PINNED, TODAY
    window.store.move_tab(folder.children[1], PINNED, index=0)
    assert folder.children[1].name == "eclipse"
    # What you're reading leaves the folder (an issue closed, a notification read): it stays open, in Today
    reading = window.current_tab
    answers["yours"] = [r for r in answers["yours"] if r["url"] != reading.url]
    toasts.clear()
    window.feature("live_folders").folders.refresh(folder)
    assert wait_until(lambda: toasts or not any(t is reading for t in walk_tabs(folder.children)), 3)
    pause(0.1)
    assert window.current_tab is reading and window.store.locate(reading)[0] == TODAY
    assert reading.view is not None


def test_a_pull_requests_chip_shows_its_checks(window, monkeypatch):
    from browser.models import Tab
    answer = {"state": "OPEN", "reviewDecision": "APPROVED", "statusCheckRollup": [
        {"__typename": "CheckRun", "name": "test", "status": "COMPLETED", "conclusion": "FAILURE",
         "detailsUrl": "https://github.com/o/r/actions/runs/1/job/2", "workflowName": "CI"},
        {"__typename": "CheckRun", "name": "lint", "status": "COMPLETED", "conclusion": "SUCCESS",
         "detailsUrl": "https://github.com/o/r/actions/runs/1/job/3", "workflowName": "CI"}]}
    asked = []

    def fake_ask(pull, url):  # (gh, answered from here)
        asked.append(pull)
        QTimer.singleShot(0, lambda: (window.feature("github").pr_status._answers.__setitem__(pull, (time.time(), dict(answer))),
                                      window.feature("github").pr_status.changed.emit(url)))
    monkeypatch.setattr(window.feature("github").pr_status, "_ask", fake_ask)
    chip = window.feature("github").chip
    previous = window.current_tab
    window.current_tab = Tab("https://github.com/o/r/pull/12/files", "PR")
    try:
        window.feature("github").update_pill(window.current_tab)
        assert not chip.isVisible() and asked == [("o", "r", 12)]  # (until gh answers)
        assert wait_until(lambda: chip.isVisible(), 2)
        assert chip.text() == "✕ 1 failing · Approved" and chip.property("state") == "fail"
        # Its menu: each check, failing first, then the checks page and Check Again
        shown = []

        class FakeMenu:
            def __init__(self, real):
                self.real = real

            def __getattr__(self, name):
                return getattr(self.real, name)

            def exec(self, *_):
                shown.extend(a.text() for a in self.real.actions() if a.text())
        real_menu = window._menu
        monkeypatch.setattr(window, "_menu", lambda: FakeMenu(real_menu()))
        window.feature("github").show_checks(QPoint(0, 0))
        assert shown == ["CI · test", "CI · lint", "Open Checks Page", "Check Again"]
        # Checks still running: it looks again by itself while you're there
        answer["statusCheckRollup"][0].update(status="IN_PROGRESS", conclusion="")
        window.feature("github").pr_status.lookup(window.current_tab.url, force=True)
        assert wait_until(lambda: chip.text() == "● 1 running · Approved", 2)
        assert window.feature("github").pr_status._poll.isActive()
    finally:
        window.current_tab = previous
        window.feature("github").update_pill(window.current_tab)
    assert not chip.isVisible() and not window.feature("github").pr_status._poll.isActive()  # elsewhere: no chip, no looking


def test_your_github_repos_are_in_the_command_bar(window):
    window.feature("github").repos.repos = [
        {"name": "gradtrack", "nameWithOwner": "me/gradtrack", "url": "https://github.com/me/gradtrack",
         "description": "Grad school deadlines", "isPrivate": True, "pushedAt": "2026-10-20"},
        {"name": "homebase", "nameWithOwner": "me/homebase", "url": "https://github.com/me/homebase",
         "description": "", "isPrivate": False, "pushedAt": "2026-10-26"}]
    bar = window.command_bar
    window.open_command_bar("new")
    bar.input.setText("grad")
    bar.update_results()
    rows = [bar.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(bar.list.count())]
    hit = next(r for r in rows if r.badge == "GitHub")
    assert (hit.title, hit.subtitle) == ("gradtrack", "Grad school deadlines")
    assert not any(r.badge == "GitHub" and r.title == "homebase" for r in rows)
    bar.close_bar()


def test_zap_only_listens_to_itself(window, site):
    tab = open_page(window, f"{site}/index.html")
    window.feature("boosts").start_zap()
    pause(0.3)
    zapped = []
    real = window.feature("boosts").boosts.add_zapped
    window.feature("boosts").boosts.add_zapped = lambda site_, sel: (zapped.append(sel), real(site_, sel))[1]
    # The page pretending to be Zap: ignored
    run_js(tab.view, "console.log('ECLIPSE_ZAP:x{} input{background:url(//evil/a)}')")
    run_js(tab.view, "console.log('ECLIPSE_ZAP:h1')")
    pause(0.3)
    assert zapped == []
    # A real click with the tool: heard (its message comes from its own world, with its token)
    run_js(tab.view, "document.querySelector('h1').click()")
    assert wait_until(lambda: zapped == ["h1"], 3), zapped
    from browser.boosts import safe_selector
    assert not safe_selector("x{} input{background:url(//evil/a)}") and safe_selector("div.ad > p:nth-of-type(2)")
    window.feature("boosts").boosts.add_zapped = real


def test_ask_about_this_page_keeps_a_conversation_per_tab(window, site):
    from PyQt6.QtCore import QObject, QTimer, pyqtSignal

    class Answer(QObject):
        partial = pyqtSignal(str)
        finished = pyqtSignal(str)
        failed = pyqtSignal(str)

        def cancel(self):
            pass

    asked = []

    class FakeAI:
        def ask(self, prompt):
            asked.append(prompt)
            answer = Answer()
            QTimer.singleShot(50, lambda: answer.finished.emit(f"Answer {len(asked)}"))
            return answer
    window.assistant = lambda other=False: None if other else FakeAI()
    window.assistant_name = lambda ai: "Claude"
    tab = open_page(window, f"{site}/article.html")
    page_width = window.content.width()
    window.feature("page_chat").toggle()
    chat = window.feature("page_chat").chat
    pause(0.1)
    # Beside the page, outside it, with the same gap as the sidebar's
    assert chat.isVisible() and window.content.width() == page_width - chat.width() - 12
    assert chat.mapTo(window, QPoint(0, 0)).x() == window.content.mapTo(window, QPoint(window.content.width(), 0)).x() + 12
    assert all(b.isVisible() for b in chat.starter_buttons)
    chat.starter_buttons[0].click()  # Summarize
    assert wait_until(lambda: "Answer 1" in chat.view.toPlainText(), 5)
    assert "<page>" in asked[0] and not any(b.isVisible() for b in chat.starter_buttons)
    chat.input.setText("And who wrote it?")
    chat.input.returnPressed.emit()
    assert wait_until(lambda: "Answer 2" in chat.view.toPlainText(), 5)
    assert "Answer: Answer 1" in asked[1]  # (the follow-up knows what was said)
    # Another tab has its own conversation; back again, this one's still there
    other = open_page(window, f"{site}/index.html")
    assert "Answer 1" not in chat.view.toPlainText() and chat.starter_buttons[0].isVisible()
    window.activate_tab(tab)
    pause(0.1)
    assert "Answer 2" in chat.view.toPlainText()
    chat.clear()
    assert "Answer" not in chat.view.toPlainText()
    window.feature("page_chat").toggle()
    pause(0.1)
    assert not chat.isVisible() and window.content.width() == page_width
    window.close_tab(other)


def test_the_ask_panel_resizes_and_pops_out_into_its_own_window(window, site):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from browser import page_chat
    window.store.settings[page_chat.ON_TOP_SETTING] = False  # (a test window must never float over yours)
    tab = open_page(window, f"{site}/article.html")
    chat = window.feature("page_chat").chat
    window.feature("page_chat").toggle()
    pause(0.1)
    width = chat.width()
    # Its edge, on the page's side, drags it wider
    edge = chat.edge
    assert edge.isVisible() and edge.mapTo(window, QPoint(0, 0)).x() == chat.mapTo(window, QPoint(0, 0)).x()
    QTest.mousePress(edge, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(3, 100))
    QTest.mouseMove(edge, QPoint(3 - 60, 100))
    QTest.mouseRelease(edge, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(3 - 60, 100))
    pause(0.1)
    assert chat.width() == width + 60 and window.store.settings[page_chat.WIDTH_SETTING] == width + 60
    # Popped out: a window of its own, following the tab you're on
    chat.toggle_popped()
    pause(0.3)
    assert chat.popped and chat.window_.isVisible() and not window.content_layout.indexOf(chat) >= 0
    assert not chat.window_.windowFlags() & Qt.WindowType.WindowStaysOnTopHint and chat.pin_btn.isVisible()
    other = open_page(window, f"{site}/index.html")
    assert chat.tab is other
    chat.toggle_on_top()  # pinned: it stays on top...
    assert chat.window_.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    chat.toggle_on_top()  # ...and let go
    assert not chat.window_.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    # ⇧⌘A puts it away and brings it back where it was: in its window
    window.feature("page_chat").toggle()
    assert not chat.window_.isVisible()
    window.feature("page_chat").toggle()
    pause(0.2)
    assert chat.popped and chat.window_.isVisible()
    # And back beside the page, at the width it had
    chat.toggle_popped()
    pause(0.2)
    assert not chat.popped and chat.isVisible() and not chat.window_.isVisible() and chat.width() == width + 60
    window.feature("page_chat").toggle()
    window.close_tab(other)



def test_a_shortcut_can_be_changed_in_settings(window, monkeypatch):
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QLabel, QMessageBox
    from browser import shortcuts
    window.open_settings("shortcuts")
    settings = window._settings
    item = {key: action for key, _g, _n, action in shortcuts.menu_items(window.menuBar())}

    def recorder(name):
        title = next(l for l in settings.shortcut_box.findChildren(QLabel) if l.text() == name and l.isVisible())
        return title.parentWidget().findChildren(shortcuts.KeyRecorder)[0]

    def type_into(name, key, mods):
        cap = recorder(name)
        cap.click()
        QTest.keyClick(cap, key, mods)
        pause(0.05)
    cmd, shift = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier
    type_into("Reader View", Qt.Key.Key_Y, cmd | shift)
    assert shortcuts.portable(item["View › Reader View"].shortcut()) == "Ctrl+Shift+Y"
    assert window.store.settings["shortcuts"] == {"View › Reader View": "Ctrl+Shift+Y"}
    # Taking another item's shortcut asks first, and that item is left without one
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.No)
    type_into("Reader View", Qt.Key.Key_R, cmd)
    assert shortcuts.portable(item["View › Reload"].shortcut()) == "Ctrl+R"
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    type_into("Reader View", Qt.Key.Key_R, cmd)
    assert shortcuts.portable(item["View › Reader View"].shortcut()) == "Ctrl+R"
    assert shortcuts.portable(item["View › Reload"].shortcut()) == ""
    # Searching finds items without one, to give them one
    settings.shortcut_filter.setText("share")
    pause(0.05)
    type_into("Share…", Qt.Key.Key_U, cmd | shift)
    assert shortcuts.portable(item["File › Share…"].shortcut()) == "Ctrl+Shift+U"
    settings.shortcut_filter.setText("")
    settings._reset_shortcuts(["View › Reload"])
    assert shortcuts.portable(item["View › Reload"].shortcut()) == "Ctrl+R"
    assert shortcuts.portable(item["View › Reader View"].shortcut()) == "Ctrl+Alt+R"  # (never both with it)
    settings._reset_shortcuts()  # (Restore Defaults: asked, and said Yes above)
    assert window.store.settings["shortcuts"] == {}
    assert shortcuts.portable(item["View › Reader View"].shortcut()) == "Ctrl+Alt+R"
    assert shortcuts.portable(item["File › Share…"].shortcut()) == ""


def test_a_video_keeps_playing_in_the_mini_player_when_you_leave_its_tab(window, site):
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QEnterEvent
    from browser import mini_player
    from PyQt6.QtCore import QRect
    player = window.mini_player
    # (its corners on a pretend screen, off yours: a test window mustn't float over yours. Linux's desktop brings a window
    # that's off the screen back onto it, so there it's the screen itself, which is one nobody sees)
    screen = window.screen().availableGeometry() if sys.platform == "linux" else QRect(-6000, -4000, 1600, 1000)
    player._screen_area = lambda: screen
    video = open_page(window, f"{site}/video.html")  # (a video with sound, made in the page)
    assert wait_until(lambda: window.tab_audio(video)[0], 5)
    other = open_page(window, f"{site}/index.html")  # leaving it: it floats, just the video
    assert wait_until(lambda: player.tab is video and player.window.isVisible(), 5)
    assert video.view.parentWidget() is player.window
    assert wait_until(lambda: run_js(video.view, "!!document.getElementById('pb-mini-style')"), 3)
    assert player.window.title.text() == "Video Tab"
    corner = player._corner_spot(window.store.settings.get(mini_player.CORNER_SETTING, "br"), screen)
    assert player.window.pos() == corner  # (in its corner of the screen the browser's on)
    if sys.platform == "darwin":  # rounded like Arc's, the page in it too (macOS clips it: its style can't)
        from browser import macos
        assert macos.window_rounding(player.window) == (mini_player.RADIUS, True, False)
        assert macos.window_border(player.window) == (1.0, mini_player.BORDER)  # (and a light edge just inside)
        # (with you on every desktop, and over a window in full screen: else left behind, or not shown at all)
        assert macos.collection_behavior(player.window) & (macos._NS_JOIN_ALL_SPACES | macos._NS_FULL_SCREEN_AUXILIARY) \
            == macos._NS_JOIN_ALL_SPACES | macos._NS_FULL_SCREEN_AUXILIARY

    controls = player.window.controls
    at = QPointF(50, 50)
    QApplication.sendEvent(player.window, QEnterEvent(at, at, at))  # pointing at it: its controls fade in…
    assert controls.isVisible() and player.window.transport.isVisible()
    assert wait_until(lambda: controls.graphicsEffect().opacity() == 1.0, 2)
    QApplication.sendEvent(player.window, QEvent(QEvent.Type.Leave))  # …and out
    pause(0.05)
    assert controls.isVisible() and controls.graphicsEffect().opacity() < 1.0  # (on its way, not gone at once)
    assert wait_until(lambda: not controls.isVisible(), 2)

    controls_ = player.window
    assert controls_.transport.isHidden()  # (its controls along the bottom come with the hover too)
    controls_.play_btn.click()  # pause from the player
    assert wait_until(lambda: run_js(video.view, "document.getElementById('v').paused"), 3)
    controls_.play_btn.click()
    assert wait_until(lambda: not run_js(video.view, "document.getElementById('v').paused"), 3)
    # (its live stream can't really seek: where it's asked to go is kept instead, in the mini player's script world)
    run_js(video.view, """(() => { let at = 0; window.seeks = [];
        Object.defineProperty(document.getElementById('v'), 'currentTime',
                              {get: () => at, set: (t) => { at = t; window.seeks.push(t); }}); return true; })()""")
    controls_.ahead_btn.click()  # ahead 10 seconds, then back 10
    assert wait_until(lambda: run_js(video.view, "window.seeks") == [mini_player.SKIP], 3)
    controls_.back_btn.click()
    assert wait_until(lambda: run_js(video.view, "window.seeks") == [mini_player.SKIP, 0], 3)
    assert wait_until(lambda: not controls_.next_btn.isHidden(), 3)  # the site has a next video: offered…
    controls_.next_btn.click()
    assert wait_until(lambda: run_js(video.view, "window.nexts", 0) == 1, 3)  # …and skipped to (the site's button)

    # Resized from a corner or an edge: the video's shape kept, the far edges where they were, within its limits
    from PyQt6.QtCore import QPoint, QRect
    mini = player.window
    start = mini.geometry()
    mini.resize_from("br", start, QPoint(80, 999))
    assert mini.width() == start.width() + 80 and abs(mini.width() / mini.height() - 16 / 9) < 0.02
    assert mini.pos() == start.topLeft()
    start = mini.geometry()
    mini.resize_from("tl", start, QPoint(40, 0))  # (smaller, from the other corner: its bottom right stays)
    assert mini.geometry().bottomRight() == start.bottomRight() and mini.width() == start.width() - 40
    mini.resize_from("b", mini.geometry(), QPoint(0, 5000))
    assert mini.size() == mini_player.MAX_SIZE
    mini.resize_from("r", mini.geometry(), QPoint(-5000, 0))
    assert mini.size() == mini_player.MIN_SIZE
    # Let go: it glides to the nearest corner of its screen (the pretend one), and that's kept
    mini.move(screen.left() + 1100, screen.top() + 150)  # (top right of the screen)
    player.settle()
    spot = QPoint(screen.right() + 1 - mini_player.MARGIN - mini.width(), screen.top() + mini_player.MARGIN)
    assert wait_until(lambda: mini.pos() == spot, 2), (mini.pos(), spot)
    assert window.store.settings[mini_player.CORNER_SETTING] == "tr"
    assert window.store.settings[mini_player.SIZE_SETTING] == [mini.width(), mini.height()]
    mini.move(screen.left() + 100, screen.bottom() - 300)  # grabbed again mid-glide: the drag has it, not the glide
    player.settle()
    pause(0.05)
    from PyQt6.QtGui import QMouseEvent
    press = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(5, 5), QPointF(mini.mapToGlobal(QPoint(5, 5))),
                        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(mini, press)
    assert mini._drag_from == QPoint(5, 5)  # (by the point under the pointer, wherever Qt says the window is)
    pause(0.05)  # (Linux says where it was last put a moment late. A glide takes far longer)
    held = mini.pos()
    corner = player._corner_spot("bl", screen)
    assert held != corner
    pause(0.3)
    assert mini.pos() == held  # (stopped where it was)
    mini._drag_from = None

    window.activate_tab(video)  # back to its tab: back in the page, as it was
    assert player.tab is None and not player.window.isVisible()
    assert video.view.parentWidget() is not player.window and video.view.isVisible()
    assert wait_until(lambda: not run_js(video.view, "!!document.getElementById('pb-mini-style')"), 3)

    window.activate_tab(other)  # away again: back in the corner it was left in, then closed: it stops
    assert wait_until(lambda: player.tab is video, 5)
    assert player.window.pos() == player._corner_spot(window.store.settings[mini_player.CORNER_SETTING], screen)
    player.close()
    assert player.tab is None and not player.window.isVisible()
    assert wait_until(lambda: run_js(video.view, "document.getElementById('v').paused"), 3)

    window.activate_tab(video)  # turned off: it stays in its tab
    run_js(video.view, "document.getElementById('v').play(); true")
    assert wait_until(lambda: window.tab_audio(video)[0], 5)
    window.store.settings["mini_player_enabled"] = False
    window.activate_tab(other)
    pause(1)
    assert player.tab is None and not player.window.isVisible()
    window.store.settings["mini_player_enabled"] = True

    window.activate_tab(video)  # the window put away (closed, Eclipse still running): the player goes too
    run_js(video.view, "document.getElementById('v').play(); true")
    assert wait_until(lambda: window.tab_audio(video)[0], 5)
    window.activate_tab(other)
    assert wait_until(lambda: player.tab is video, 5)
    window._put_away()
    assert player.tab is None and not player.window.isVisible()
    window.show()


def test_the_window_menu_lists_the_windows_and_minimizes_the_front_one(window):
    from browser import shortcuts
    menu = next(a.menu() for a in window.menuBar().actions() if a.text() == "Window")
    little = window.new_little_window("about:blank")
    wait_until(little.isVisible, 3)
    menu.aboutToShow.emit()
    listed = [a.text() for a in menu.actions() if a.property(shortcuts.DYNAMIC) and not a.isSeparator()]
    assert listed[0] == window.windowTitle() and "Little Window" in listed and listed[-1] == "Bring All to Front"
    menu.aboutToShow.emit()  # (refilled, not added to)
    assert [a.text() for a in menu.actions() if a.property(shortcuts.DYNAMIC) and not a.isSeparator()] == listed
    assert not any(key.startswith("Window › Little") for key, *_ in shortcuts.menu_items(window.menuBar()))
    # Minimize acts on the window in front (never really minimized here: it'd fly into your Dock as you work)
    minimized = []
    window._front_window = lambda: little
    little.showMinimized = lambda: minimized.append(little)
    window.showMinimized = lambda: minimized.append(window)
    next(a for a in menu.actions() if a.text() == "Minimize").trigger()
    assert minimized == [little]
    little.close()


def test_the_history_menu_lists_recent_pages(window):
    from browser import shortcuts
    for n in range(15):
        window.store.record_history(f"https://example{n}.com/", f"Example {n} & Co")
    menu = next(a.menu() for a in window.menuBar().actions() if a.text() == "History")
    for _ in range(2):  # (refilled each time, not added to)
        menu.aboutToShow.emit()
        pages = [a for a in menu.actions() if a.property(shortcuts.DYNAMIC) and a.isEnabled() and not a.isSeparator()]
        assert len(pages) == 12 and pages[0].text() == "Example 14 && Co" and pages[0].toolTip() == "https://example14.com/"
    assert not any(key.startswith("History › Example") for key, *_ in shortcuts.menu_items(window.menuBar()))
    opened = []
    window.open_url = lambda url, **_: opened.append(url)
    pages[1].trigger()
    assert opened == ["https://example13.com/"]


def test_closing_the_window_keeps_eclipse_running_and_the_dock_brings_it_back(window, site):
    import sys
    from PyQt6.QtGui import QCloseEvent
    if sys.platform != "darwin":
        return

    class RedButton(QCloseEvent):  # (a close from the window system, as clicking the red button is)
        def spontaneous(self):
            return True
    tab = open_page(window, site + "/music.html")
    run_js(tab.view, "window.playing = document.createElement('audio'); window.playing.pause = () => "
                     "(window.paused = true); document.body.append(window.playing); 1", world=0)
    event = RedButton()
    window.closeEvent(event)
    assert not event.isAccepted() and window.isHidden()
    assert not QApplication.instance().quitOnLastWindowClosed()
    assert wait_until(lambda: run_js(tab.view, "window.paused === true", world=0), 3)  # (nothing plays on)
    window._app_state_changed(Qt.ApplicationState.ApplicationActive)  # (the Dock icon, clicked)
    assert wait_until(lambda: not window.isHidden(), 3) and window.current_tab is tab
    # Turned off, the red button closes it as before
    window.store.settings["keep_running"] = False
    window.apply_keep_running()
    assert not window.keeps_running() and QApplication.instance().quitOnLastWindowClosed()
    window.store.settings.pop("keep_running")
    window.apply_keep_running()
    window.close_tab(tab)


def test_a_space_is_shared_and_imported(window, monkeypatch, tmp_path):
    from PyQt6.QtWidgets import QMessageBox
    from browser import macos, space_share
    from browser.models import Folder, Tab
    space = window.store.active_space
    space.pinned.append(Folder("Shared", [Tab("https://example.com/", "Example", home_url="https://example.com/")]))
    shared = []
    monkeypatch.setattr(macos, "share", lambda widget, url, anchor: shared.append(url) or True)
    window.share_space(space)
    assert len(shared) == 1 and shared[0].startswith("file:///") and shared[0].endswith(".eclipse-space")
    assert "%20" in shared[0] or " " not in shared[0]  # (an address macOS takes: spaces encoded)
    from PyQt6.QtCore import QUrl
    path = QUrl(shared[0]).toLocalFile()
    # Opened on the other Mac (here, the same one): asked first, then added as a Space of its own
    answers = iter(["Cancel", "Add Space"])

    def answer(box):
        wanted = next(answers)
        next(b for b in box.buttons() if b.text().replace("&", "") == wanted).click()
    monkeypatch.setattr(QMessageBox, "exec", answer)
    count = len(window.store.spaces)
    window.import_space_file(path)
    assert len(window.store.spaces) == count  # (Cancel)
    window.import_space_file(path)
    added = window.store.spaces[-1]
    assert len(window.store.spaces) == count + 1 and window.store.active_space is added
    assert added.name == space.name and added.id != space.id
    folder = next(n for n in added.pinned if isinstance(n, Folder) and n.name == "Shared")
    assert [t.url for t in folder.children] == ["https://example.com/"]
    # Not a Space: says so, adds nothing
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: warned.append(a[2]))
    bad = tmp_path / "bad.eclipse-space"
    bad.write_text("{}")
    window.import_space_file(str(bad))
    assert warned == ["That isn't a shared Space."] and len(window.store.spaces) == count + 1
    # From Finder (double-clicked, or dropped on the Dock icon): macOS sends it as a file to open
    from PyQt6.QtCore import QEvent
    from PyQt6.QtNetwork import QLocalServer
    from browser.app import LinkReceiver

    class FileOpen:  # (what macOS sends; Qt won't make one of its own here)
        type = staticmethod(lambda: QEvent.Type.FileOpen)
        url = staticmethod(lambda: QUrl.fromLocalFile(path))
        file = staticmethod(lambda: path)
    imported = []
    monkeypatch.setattr(window, "import_space_file", imported.append)
    assert LinkReceiver(window, QLocalServer()).eventFilter(None, FileOpen())
    assert imported == [path]
    window.store.remove_space(added)
    window.switch_space(space)


def test_the_page_youre_on_is_offered_to_your_other_devices(window, site, monkeypatch):
    from PyQt6.QtGui import QCloseEvent
    from browser import macos
    offered = []  # (never really offered from a test: it'd show on your iPhone)
    monkeypatch.setattr(macos, "handoff", lambda url, title="": offered.append((url, title)) or True)
    monkeypatch.setattr(macos, "end_handoff", lambda: offered.append(None))
    window.store.settings["handoff"] = True  # (off in tests: see conftest)
    from browser import handoff
    monkeypatch.setattr(handoff, "offerable", lambda url: url.startswith("http"))  # (the test site's on this Mac)
    tab = open_page(window, site + "/article.html")
    assert wait_until(lambda: offered and offered[-1] == (tab.url, tab.label) and tab.label != tab.url, 5)
    # Closing the window (Eclipse keeps running) stops it; the Dock bringing it back offers it again
    class RedButton(QCloseEvent):
        def spontaneous(self):
            return True
    if window.keeps_running():
        window.closeEvent(RedButton())
        assert offered[-1] is None
        window._app_state_changed(Qt.ApplicationState.ApplicationActive)
        window.feature("handoff")._app_state(Qt.ApplicationState.ApplicationActive)
        assert wait_until(lambda: offered[-1] == (tab.url, tab.label), 2)  # (once the window's back: a moment on)
    # Turned off in Settings: nothing's offered
    window.store.settings["handoff"] = False
    window.feature("handoff").offer()
    assert offered[-1] is None
    window.close_tab(tab)


def test_a_link_from_another_app_or_your_iphone_goes_where_outside_links_go(window, monkeypatch):
    """macOS gives a link clicked in another app (and a page handed over from your iPhone) to Qt's handler for web
    links, not as a file to open: it opened as a plain tab, and the Little window setting and Air Traffic rules
    never applied to links from other apps."""
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QDesktopServices
    from PyQt6.QtNetwork import QLocalServer
    from browser.app import LinkReceiver
    routed = []
    monkeypatch.setattr(window, "open_external", lambda url: routed.append(url))
    receiver = LinkReceiver(window, QLocalServer())
    receiver.listen_for_handoff()
    try:
        # (macOS gives Qt the link; Qt gives it to the app's handler for web links, as openUrl does)
        assert QDesktopServices.openUrl(QUrl("https://example.com/article?from=mail"))
        assert routed == ["https://example.com/article?from=mail"]
        receiver.continue_page(QUrl("file:///etc/passwd"))
        assert len(routed) == 1  # (only web pages)
    finally:
        receiver.stop()


def test_sync_brings_another_macs_changes_into_the_window(window, site, tmp_path, monkeypatch):
    import json
    from browser import sync
    from browser.models import Tab
    monkeypatch.setenv("ECLIPSE_SYNC_DIR", str(tmp_path / "iCloud"))
    (tmp_path / "iCloud").mkdir()
    space = window.store.active_space
    keep = Tab(site + "/index.html", "Kept", home_url=site.replace("127.0.0.1", "localhost") + "/index.html")
    drop = Tab(site + "/article.html", "Dropped", home_url="https://dropped.example/")
    space.pinned += [keep, drop]
    today = open_page(window, site + "/links.html")
    window.activate_tab(drop)
    window.activate_tab(keep)
    kept_view = keep.view
    assert kept_view is not None and drop.view is not None
    engine = window.feature("sync").sync
    window.store.settings["sync"] = True
    engine.refresh_setting()
    engine.run()
    folder = tmp_path / "iCloud" / sync.FOLDER
    mine = json.loads((folder / f"{engine.state['device']}.json").read_text())
    assert f"space:{space.id}" in mine["items"] and engine.devices == []
    # The other Mac renames the Space, unpins one tab, pins another, and adds a Space of its own
    other = json.loads(json.dumps(mine))
    other.update(device="mac2", name="Other Mac", written=mine["written"] + 60)
    item = other["items"][f"space:{space.id}"]
    item["modified"] = mine["written"] + 60
    item["data"]["name"] = "Renamed Elsewhere"
    item["data"]["pinned"] = [n for n in item["data"]["pinned"] if n["id"] != drop.id] + [
        {"id": "new-tab", "url": "https://new.example/", "title": "New", "custom_title": None}]
    other["items"]["space:mac2-space"] = {"modified": mine["written"] + 60, "data": {
        "name": "From the Other Mac", "color": "#22aa66", "icon": "", "theme": {},
        "pinned": [{"id": "x1", "url": "https://x.example/", "title": "X", "custom_title": None}]}}
    other["items"]["order"] = {"modified": mine["written"] + 60, "data": [s.id for s in window.store.spaces] + ["mac2-space"]}
    (folder / "mac2.json").write_text(json.dumps(other))
    engine.run()
    assert space.name == "Renamed Elsewhere" and engine.devices == ["Other Mac"]
    assert [t.id for t in space.pinned][-2:] == [keep.id, "new-tab"]
    assert keep.view is kept_view  # (still there: its page stays open)
    assert drop.view is None and window.current_tab is keep
    assert today in list(space.today)  # (Today's tabs aren't synced)
    added = window.store.space("mac2-space")
    assert added is not None and window.store.spaces[-1] is added and added.pinned[0].home_url == "https://x.example/"
    assert len(list((window.store.path.parent / "sync backups").glob("before-sync-*.zip"))) == 1
    # It settles: nothing more to do, and this Mac's file now has what came
    assert sync.merge(engine.state, engine.others()) == {"apply": {}, "delete": []}
    mine = json.loads((folder / f"{engine.state['device']}.json").read_text())
    assert mine["items"]["space:mac2-space"]["data"]["name"] == "From the Other Mac"
    # The other Mac deletes its Space: it goes here too
    other["items"].pop("space:mac2-space")
    other["deleted"] = {"space:mac2-space": mine["written"] + 120}
    (folder / "mac2.json").write_text(json.dumps(other))
    engine.run()
    assert window.store.space("mac2-space") is None
    window.store.settings["sync"] = False
    engine.refresh_setting()
    window.close_tab(today)


def test_turning_sync_on_can_use_the_other_macs_spaces(window, tmp_path, monkeypatch):
    import json
    from browser import sync
    monkeypatch.setenv("ECLIPSE_SYNC_DIR", str(tmp_path))
    folder = tmp_path / sync.FOLDER
    folder.mkdir()
    (folder / "mac2.json").write_text(json.dumps({
        "format": "eclipse-sync", "device": "mac2", "name": "Studio Mac", "written": 100, "deleted": {},
        "items": {"space:theirs": {"modified": 100, "data": {
            "name": "Their Work", "color": "#aa3366", "icon": "", "theme": {},
            "pinned": [{"id": "p1", "url": "https://their.example/", "title": "Theirs", "custom_title": None}]}},
                  "order": {"modified": 100, "data": ["theirs"]}}}))
    engine = window.feature("sync").sync
    mine = [s.name for s in window.store.spaces]
    assert engine.first_look() == {"name": "Studio Mac", "spaces": ["Their Work"]}
    engine.adopt()
    assert [s.name for s in window.store.spaces] == ["Their Work"] and window.store.active_space.name == "Their Work"
    assert len(list((window.store.path.parent / "sync backups").glob("*.zip"))) == 1  # (yours: kept first)
    assert mine and engine.first_look() is None  # (synced now: no more asking)
    window.store.settings["sync"] = True
    engine.refresh_setting()
    engine.run()
    assert sync.merge(engine.state, engine.others()) == {"apply": {}, "delete": []}
    assert [s.name for s in window.store.spaces] == ["Their Work"]
    window.store.settings["sync"] = False
    engine.refresh_setting()


def test_a_drag_that_goes_wrong_never_leaves_the_page_unclickable(window, site, monkeypatch):
    # Clicking a tab quickly while switching could start a drag that failed half-way: the page area's drop zone
    # (which takes clicks, to take a dropped tab) stayed up over the page, and the sidebar stopped rebuilding
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QDrag
    from PyQt6.QtTest import QTest
    from browser import sidebar as module
    first = open_page(window, site + "/index.html")
    second = open_page(window, site + "/links.html")
    zone = window.content.split_drop

    def broken(*_):
        raise RuntimeError("the row went while it was being dragged")
    monkeypatch.setattr(QDrag, "exec", broken)
    row = next(r for r in window.sidebar.today.rows if r.tab is first)
    try:
        module.start_drag(row, first.id, QPoint(5, 5))
    except RuntimeError:
        pass
    assert zone.isHidden() and not window.sidebar.drag_active
    # And should the zone ever be left up anyway, the first click on it puts it away
    zone.activate(True)
    assert not zone.isHidden()
    QTest.mouseClick(zone, Qt.MouseButton.LeftButton, pos=QPoint(50, 50))
    assert zone.isHidden()
    for tab in (first, second):
        window.close_tab(tab)


def test_a_folder_opens_and_closes_as_one_block(window):
    from browser.models import Folder, Tab
    from browser.sidebar import RowReveal
    space = window.store.active_space
    folder = Folder("Many", [Tab(f"https://example{n}.com/", f"Tab {n}") for n in range(12)], expanded=False)
    space.pinned.append(folder)
    window.store._changed()
    pause(0.3)
    section = window.sidebar.pinned
    window.toggle_folder(folder)
    pause(0.03)
    reveals = [r for r in section._reveals if not r.keep]
    assert len(reveals) == 1 and len(reveals[0].rows) == 12  # (one block, not twelve: and it animates, though it's big)
    block = reveals[0]
    animation = getattr(block, "_pb_animation", None)
    if animation is not None:
        animation.stop()  # (held at its last frame: where each row is then must be where it stays)
    block._set(1.0)
    pause(0.1)
    sliding = [section._rect(r).top() for r in block.rows]
    inserted = []
    real_insert = section.layout_.insertWidget
    # (when its rows go back into the list, their box must be out of it already: both in, for a frame
    # everything below dropped a block's height)
    section.layout_.insertWidget = lambda i, w: (inserted.append(section.layout_.indexOf(block)), real_insert(i, w))
    block._done()
    del section.layout_.insertWidget
    assert inserted and set(inserted) == {-1}
    pause(0.1)
    rows = [r for r, node, *_ in section.entries if node in folder.children]
    assert [section._rect(r).top() for r in rows] == sliding  # (no jump into place)
    assert [r.tab.title for r in rows] == [f"Tab {n}" for n in range(12)]
    assert all(r.parentWidget() is section and r.isVisible() for r in rows)
    tops = [section._rect(r).top() for r in rows]
    assert tops == sorted(tops) and len(set(tops)) == 12  # (in order, one under another)
    folder_row = next(r for r, n, *_ in section.entries if n is folder)
    folder_top = section._rect(folder_row).top()
    window.toggle_folder(folder)
    # (its first frame, before anything else happens: the box right under the folder, the list still tall
    # enough for it: the list was for a frame its closed height, everything in it on top of each other)
    closing = section._reveals[0]
    assert closing.geometry().top() == section._rect(folder_row).bottom() + 1 + section.layout_.spacing()
    assert section.height() >= closing.geometry().bottom()
    tops = []
    while closing in section._reveals:
        tops.append(section._rect(folder_row).top())
        QApplication.processEvents()
    # (the folder's own row only comes up by the room over its card, 2 points, and never back: it bounced as its rows went)
    assert tops == sorted(tops, reverse=True) and tops[0] <= folder_top and tops[-1] >= folder_top - 2, tops
    window.toggle_folder(folder)
    window.toggle_folder(folder)
    pause(0.03)
    assert len(section._reveals) == 1 and len(section._reveals[0].rows) == 12
    assert wait_until(lambda: not section._reveals, 2)
    assert not any(isinstance(r.parentWidget(), RowReveal) for r, *_ in section.entries)
    space.pinned.remove(folder)
    window.store._changed()


def test_a_page_opening_on_a_dark_space_is_never_a_white_flash(window, site):
    # Switching to a Space whose tab had no page yet (each one, the first time after launch; or asleep) showed
    # the page area white for half a second or more, until the page drew: a flash, on a dark Space
    from browser.window import DARK_PAGE_BLANK
    space = window.store.active_space
    space.theme = {**space.theme, "mode": "dark"}
    window.apply_theme()
    assert window.theme.dark
    tab = open_page(window, site + "/index.html")
    window._destroy_view(tab)
    view = window._ensure_view(tab, load=False)
    assert view.page().backgroundColor().name() == DARK_PAGE_BLANK
    view.load(QUrl(tab.url))
    assert wait_until(lambda: view.page().backgroundColor().name() == "#ffffff", 5)  # (then the web's own white)
    space.theme.pop("mode")
    window.apply_theme()
    window.close_tab(tab)


def test_youtubes_ads_are_taken_out_before_its_player_sees_them(window, site):
    from browser import adblock
    names = [(sc.name(), sc.worldId()) for sc in window.profile.scripts().toList()]
    assert ("eclipse-adblock", 0) in names  # (the pruner, in the page's own world, where YouTube's scripts are)
    tab = open_page(window, site + "/index.html")
    # (run here as if this were youtube.com)
    run_js(tab.view, adblock.YOUTUBE_PRUNER.replace("!/(^|\\.)youtube\\.com$/.test(location.hostname)", "false"),
           world=0)
    video = '{"videoDetails": {"title": "A video"}, "adPlacements": [1], "playerAds": [2], "adSlots": [3]}'
    assert run_js(tab.view, f"Object.keys(JSON.parse('{video}')).join()", world=0) == "videoDetails"
    assert run_js(tab.view, f"Object.keys(JSON.parse('{{\"playerResponse\": {video}}}').playerResponse).join()",
                  world=0) == "videoDetails"
    run_js(tab.view, f"window.ytInitialPlayerResponse = JSON.parse('{video}'.replace('adPlacements', 'x')); "
                     f"new Response('{video}').json().then(d => window.fetched = Object.keys(d).join()); 1", world=0)
    assert run_js(tab.view, "Object.keys(window.ytInitialPlayerResponse).join()", world=0) == "videoDetails,x"
    assert wait_until(lambda: run_js(tab.view, "window.fetched", world=0) == "videoDetails", 3)
    assert "native code" in run_js(tab.view, "JSON.parse.toString()", world=0)  # (looks untouched)
    # (and to the way YouTube looks, past a function's own toString: a wrapper of ours showed its source there)
    for real in ("JSON.parse", "Response.prototype.json"):
        assert "native code" in run_js(tab.view, f"Function.prototype.toString.call({real})", world=0)
    assert run_js(tab.view, "JSON.parse.name", world=0) == "parse"
    # (a list of responses, as going to the next video fetches; and "ad blockers aren't allowed", taken out)
    told = ('[{"playerResponse": {"videoDetails": {}, "adPlacements": [1], "auxiliaryUi": {"messageRenderers": '
            '{"enforcementMessageViewModel": {}, "other": {}}}}}]')
    assert run_js(tab.view, f"const t = JSON.parse('{told}')[0].playerResponse; "
                            "Object.keys(t).join() + '|' + Object.keys(t.auxiliaryUi.messageRenderers).join()",
                  world=0) == "videoDetails,auxiliaryUi|other"
    run_js(tab.view, adblock.YOUTUBE_PRUNER.replace("!/(^|\\.)youtube\\.com$/.test(location.hostname)", "false"),
           world=0)  # (a second time, as a page's frames can: wrapped once, not twice)
    assert run_js(tab.view, "Function.prototype.toString.call(JSON.parse).includes('native code')", world=0)
    window.close_tab(tab)


def test_a_narrow_sidebar_fits_its_search_pill_space_buttons_and_favorites(window):
    from browser.models import Tab
    from browser.sidebar import PILL_PLACEHOLDER, SPACE_BUTTON, SPACE_SHOWN
    store, sidebar = window.store, window.sidebar
    for n in range(5):
        store.add_space(f"Space {n}", "#3366aa", "ph.code")
    store.favorites[:] = [Tab(f"https://f{n}.example/", f"F{n}", home_url=f"https://f{n}.example/") for n in range(5)]
    store._changed()
    sidebar.setFixedWidth(187)
    pause(0.5)
    # The placeholder is never cut from the left (only a site's address is): a narrow pill says "Search…"
    if window.current_tab is None:
        assert sidebar.url_pill.text() in (PILL_PLACEHOLDER, "Search…") and not sidebar.url_pill.text().startswith("…")
    # The Space buttons share the room: a few at a time, never too small to hit, never on top of each other
    buttons = [b for b in sidebar.space_buttons if b.isVisible()]
    assert any(b.property("selected") for b in buttons)  # (the Space you're in always shows)
    assert len(buttons) == SPACE_SHOWN
    assert min(b.iconSize().width() for b in buttons if b.property("has_icon")) >= 12
    assert min(b.width() for b in buttons) >= 18
    lefts = [b.geometry().left() for b in buttons]
    rights = [b.geometry().right() for b in buttons]
    assert all(rights[i] < lefts[i + 1] for i in range(len(buttons) - 1))
    sidebar.setFixedWidth(420)
    pause(0.5)
    shown = [b for b in sidebar.space_buttons if b.isVisible()]
    assert len(shown) == len(store.spaces) and all(b.width() == SPACE_BUTTON for b in shown)  # (wide: all of them)
    sidebar.setMinimumWidth(0)
    sidebar.setMaximumWidth(16777215)


def test_a_swipe_over_the_space_buttons_shows_the_hidden_ones(window):
    from PyQt6.QtCore import QPoint, QPointF
    from PyQt6.QtGui import QWheelEvent
    store, sidebar = window.store, window.sidebar
    while len(store.spaces) < 6:
        store.add_space(f"Space {len(store.spaces) + 1}", "#3366aa", "ph.code")
    store._changed()
    sidebar.setFixedWidth(187)
    pause(0.5)
    active = store.active_space

    def shown():
        return [i for i, b in enumerate(sidebar.space_buttons) if b.isVisible()]

    def swipe(dx):
        at = sidebar._switcher_area().center()
        for phase, delta in ((Qt.ScrollPhase.ScrollBegin, 0), (Qt.ScrollPhase.ScrollUpdate, dx),
                             (Qt.ScrollPhase.ScrollUpdate, dx), (Qt.ScrollPhase.ScrollEnd, 0)):
            event = QWheelEvent(QPointF(at), QPointF(sidebar.mapToGlobal(at)), QPoint(int(delta), 0),
                                QPoint(int(delta) * 4, 0), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                phase, False)
            assert sidebar._handle_swipe(event)
    first = shown()
    assert 0 < len(first) < 6 and first[0] == 0
    swipe(-30)  # (fingers to the left: the ones on the right)
    second = shown()
    assert second and second[0] == len(first) and store.active_space is active  # (no Space switched)
    swipe(-30)
    assert shown()[-1] == 5  # (the last page, and no further)
    swipe(30)
    swipe(30)
    swipe(30)
    assert shown() == first
    # An arrow on the side the hidden ones are on (only that side), and clicking it shows them
    back, ahead = sidebar.switcher_more
    assert ahead.isVisible() and not back.isVisible()
    assert ahead.toolTip() == f"{6 - len(first)} more Spaces"
    ahead.click()
    assert shown()[0] == len(first) and back.isVisible() and store.active_space is active
    assert back.toolTip() == f"{len(first)} more Space{'s' if len(first) != 1 else ''}"
    back.click()
    assert shown() == first and not back.isVisible()
    # (the arrows sit inside the bar, clear of the other buttons)
    assert ahead.geometry().right() < sidebar.new_space_btn.geometry().left()
    sidebar.setMinimumWidth(0)
    sidebar.setMaximumWidth(16777215)
    pause(0.3)
    while len(store.spaces) > 2:
        store.remove_space(store.spaces[-1])
    store._changed()
    pause(0.3)
    assert not any(m.isVisible() for m in sidebar.switcher_more)  # (all of them fit: no arrows)


def test_the_spaces_that_fit_show_at_full_size(window):
    from browser.models import Space
    from browser.sidebar import SPACE_BUTTON, SPACE_SHOWN
    store, sidebar = window.store, window.sidebar
    width = sidebar.width()
    if sys.platform == "linux":  # (the menus' button is there too)
        window._set_sidebar_size(width + 60)
    while len(store.spaces) < 5:
        store.spaces.append(Space(f"Extra {len(store.spaces)}", "#3b82f6"))
    store._changed()
    pause(0.3)
    try:
        shown = [b for b in sidebar.space_buttons if b.isVisible()]
        assert SPACE_SHOWN == 3 and len(shown) == 5  # (all of them, in a sidebar this wide: 250)
        assert all(b.width() == SPACE_BUTTON for b in shown)  # (as big as with only a few Spaces)
        while len(store.spaces) < 14:
            store.spaces.append(Space(f"Extra {len(store.spaces)}", "#3b82f6"))
        store._changed()
        pause(0.3)
        shown = [b for b in sidebar.space_buttons if b.isVisible()]
        assert SPACE_SHOWN <= len(shown) < 14 and all(b.width() == SPACE_BUTTON for b in shown)
        assert sidebar.switcher_more[1].isVisible()  # (and the arrow says there are more)
    finally:
        while len(store.spaces) > 2:
            store.remove_space(store.spaces[-1])
        store._changed()
        window._set_sidebar_size(width)
        pause(0.3)


def test_switching_spaces_slides_with_no_tab_open_too(window):
    # With no tab open the sidebar floats over the page (it stays out), and switching Spaces didn't slide at all
    # then: it just jumped. It slides over a floating sidebar as over a docked one.
    import time
    from browser.space_slide import SpaceSlide
    store = window.store
    second = store.spaces[1] if len(store.spaces) > 1 else store.add_space("Two", "#22aa66")
    if not window.sidebar.isHidden():
        window.toggle_sidebar()  # (the hidden sidebar: with no tab open, it floats out over the page and stays)
        pause(0.4)
    for tab in list(store.visible_tabs()):
        window.close_tab(tab)
    window._float_if_empty()
    pause(0.6)
    assert window.current_tab is None and window.floating_sidebar.active
    first = store.active_space
    window.switch_space(second)
    slides = [w for w in window.findChildren(SpaceSlide) if w.isVisible()]
    # Over the whole window: the start view takes on the new Space's colors and name with the rest, past halfway
    assert len(slides) == 1 and slides[0].mask().isEmpty() and slides[0].geometry() == window.rect()
    travels = []
    end = time.monotonic() + 0.5
    from PyQt6 import sip
    while time.monotonic() < end and not sip.isdeleted(slides[0]):
        travels.append(slides[0].travel)
        QApplication.processEvents()
    width = window.sidebar.width()
    assert any(0 < t < width for t in travels)  # (frames part of the way across: a slide)
    assert store.active_space is second
    window.switch_space(first)
    pause(0.6)
    window.toggle_sidebar()
    pause(0.4)


def test_a_folder_opening_or_closing_never_moves_the_rows_below_the_wrong_way(window):
    # Seen in a screen recording: as a folder finished opening, everything below it dropped a block's height for a
    # frame and came back (its rows went back into the list before their sliding box came out)
    import time
    from PyQt6.QtCore import QEvent, QObject
    from browser.models import Folder, Tab

    class Frames(QObject):
        def __init__(self):
            super().__init__()
            self.ys = []

        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.Paint:
                now = time.perf_counter()
                if not self.ys or now - self.ys[-1][0] > 0.004:  # (one a frame, whichever part paints first)
                    self.ys.append((now, section._rect(row).top()))
            return False
    store = window.store
    space = store.active_space
    folder = Folder("Six", [Tab(f"https://f{n}.example/", f"Tab {n}") for n in range(6)], expanded=True)
    after = Tab("https://after.example/", "After", home_url="https://after.example/")
    space.pinned = [Tab("https://a.example/", "A", home_url="https://a.example/"), folder, after]
    store._changed()
    pause(0.6)
    section = window.sidebar.pinned
    row = next(r for r, n, *_ in section.entries if n is after)
    frames = Frames()
    for widget in (section, window.sidebar.scroll.viewport(), window.sidebar):
        widget.installEventFilter(frames)
    for closing in (True, False, True, False):
        frames.ys = []
        window.toggle_folder(folder)
        pause(0.4)
        ys = [y for _t, y in frames.ys]
        assert ys == (sorted(ys, reverse=True) if closing else sorted(ys)), ys  # (only ever the one way)
        # (and gradually: a step between start and end, not a jump. On GitHub's virtual Macs none of a 200 ms animation may be
        # drawn between them)
        assert at_most(2, len(set(ys))), ys
    for widget in (section, window.sidebar.scroll.viewport(), window.sidebar):
        widget.removeEventFilter(frames)
    space.pinned = []
    store._changed()


def test_settings_shows_the_version_and_an_updates_progress(window, tmp_path):
    from PyQt6.QtWidgets import QLabel, QProgressBar, QPushButton
    updater = window.feature("self_update").updater
    window.open_settings("general")
    settings = window._settings
    title = next(l for l in settings.findChildren(QLabel, "SettingTitle") if l.text() == "Updates")
    row = title.parentWidget()
    line = row.findChildren(QLabel, "Hint")[0]
    install = next(b for b in row.findChildren(QPushButton) if b.text() == "Update && Restart")
    bar = row.findChildren(QProgressBar)[0]
    assert line.text().startswith("From source") and install.isHidden() and bar.isHidden()
    updater._set_status({"state": "checking"})
    assert line.text().endswith("Checking…")
    found = {"state": "available", "build": 202611011200, "version": "Eclipse 2026.11.1",
             "subjects": ["Better tabs", "Faster"]}
    updater._set_status(found)
    assert "Eclipse 2026.11.1 is ready: Better tabs; Faster." in line.text() and not install.isHidden()
    updater._set_status({**found, "state": "downloading", "percent": 40})
    assert line.text().endswith("Downloading Eclipse 2026.11.1… 40%") and not bar.isHidden() and bar.value() == 40
    assert install.isHidden()
    # Why it's slow or stopped, under it; and Cancel Download stops it at once, whatever its thread is waiting for
    from browser import release_update
    updater._found = found
    updater.download = download = release_update.Download("https://example.invalid/x", tmp_path / "x", 100)
    updater._preparing, download.phase, download.why = True, "waiting", "you seem to be offline"
    updater._show_download()
    assert "Trying again" in line.text() and "you seem to be offline" in line.text()
    cancel = next(b for b in row.findChildren(QPushButton) if b.text() == "Cancel Download")
    assert not cancel.isHidden()
    cancel.click()
    assert download.canceled.is_set() and updater.download is None and not updater._preparing
    assert "Download canceled" in line.text() and cancel.isHidden() and not install.isHidden()
    updater._prepared(download, None, "")  # (it finishes after all: nothing comes of it)
    assert updater.status["state"] == "available" and updater._staged is None
    updater._set_status({"state": "failed", "reason": "You seem to be offline."})
    assert install.text() == "Try Again" and not install.isHidden() and cancel.isHidden()
    updater._found = {}
    updater._set_status({"state": "current", "behind": 0})
    assert line.text().endswith("Up to date.") and bar.isHidden()
    updater._set_status({"state": "idle"})
    settings.close()


def test_the_welcome_brings_bookmarks_history_and_passwords_over(window, tmp_path, monkeypatch):
    import hashlib
    import json
    import sqlite3
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from PyQt6.QtWidgets import QLabel, QPushButton
    from browser import arc_import, browser_import, password_store, welcome
    from test_live import _stand_ins
    _stand_ins(monkeypatch)
    chrome = tmp_path / "Chrome" / "Default"
    chrome.mkdir(parents=True)
    (chrome / "Bookmarks").write_text(json.dumps({"roots": {"bookmark_bar": {"children": [
        {"type": "url", "name": "Docs", "url": "https://docs.example/"}]}}}))
    with sqlite3.connect(chrome / "History") as db:
        db.execute("CREATE TABLE urls (url TEXT, title TEXT, last_visit_time INTEGER, visit_count INTEGER, hidden INTEGER)")
        db.execute("INSERT INTO urls VALUES ('https://docs.example/', 'Docs', 13340000000000000, 9, 0)")
    key = hashlib.pbkdf2_hmac("sha1", b"chrome-key", b"saltysalt", 1003, 16)
    padder = padding.PKCS7(128).padder()
    sealed = Cipher(algorithms.AES(key), modes.CBC(b" " * 16)).encryptor()
    value = b"v10" + sealed.update(padder.update(b"from chrome") + padder.finalize()) + sealed.finalize()
    with sqlite3.connect(chrome / "Login Data") as db:
        db.execute("CREATE TABLE logins (origin_url TEXT, username_value TEXT, password_value BLOB, "
                   "blacklisted_by_user INTEGER)")
        db.execute("INSERT INTO logins VALUES ('https://docs.example/login', 'me', ?, 0)", (value,))
    monkeypatch.setattr(password_store, "CHROMIUM_BROWSERS", {"Chrome": (tmp_path / "Chrome", "Chrome Safe Storage")})
    monkeypatch.setattr(browser_import, "CHROMIUM_BROWSERS", password_store.CHROMIUM_BROWSERS)
    monkeypatch.setattr(browser_import, "safari_installed", lambda: False)
    monkeypatch.setattr(arc_import, "arc_installed", lambda: False)
    monkeypatch.setattr(password_store, "browser_secret", lambda name: b"chrome-key")
    monkeypatch.setattr(browser_import, "FIREFOX_BROWSERS", {})
    page = welcome.Welcome(window, tour=True)
    page.show()
    page.go_to("import")
    screen = page.importing
    assert [t.accessibleName() for t in screen.tiles] == ["Chrome: Bookmarks and history",
                                                          "Another Browser: From a bookmarks file"]
    assert page.go.isHidden()
    screen.tiles[0].click()
    box, passwords = screen.things, screen.passwords
    assert box.isChecked() and (box.text(), box.accessibleName()) == (
        "Bookmarks and history", "Chrome: Bookmarks and history")
    assert passwords.isChecked() and passwords.accessibleName() == "Chrome's saved passwords"
    next(b for b in page.findChildren(QPushButton) if b.text() == "Import").click()
    assert screen.stage == "going" and not page.go.isEnabled()
    assert wait_until(lambda: screen.stage == "done", 5)
    space = window.store.space("import-chrome-default")
    assert space is not None and space.pinned[0].url == "https://docs.example/"
    assert window.store.history[0]["url"] == "https://docs.example/"
    assert [(e["username"], e["password"]) for e in password_store.logins()] == [("me", "from chrome")]
    assert [l.text() for l in screen.findChildren(QLabel, "ImportResult")] == [
        "1 bookmark", "1 page of history", "1 password"]
    page.go.click()
    assert page.step == "yours"
    from PyQt6.QtWidgets import QApplication
    QApplication.processEvents()
    page.swatches[2].click()  # (Mint)
    assert window.store.active_space.color == "#14b8a6"
    # The Space an import made yours (the starter one made way): named and colored as that one, not the one before
    was = window.store.active_space_id
    window.store.active_space_id = space.id
    page._stepped()
    assert space.name in page.space_label.text()
    window.store.active_space_id = was
    page.close()


def test_closing_the_welcome_while_macos_asks_for_a_browsers_key_still_brings_its_passwords(window, monkeypatch):
    """The key's answer came to a helper that went with the window: Allow, after closing it, brought nothing over,
    and said nothing."""
    import threading
    from PyQt6.QtCore import QCoreApplication, QEvent
    from browser import password_store, welcome
    allowed = threading.Event()
    brought = []
    monkeypatch.setattr(password_store, "browser_secret", lambda name: allowed.wait(5) and b"key")
    monkeypatch.setattr(password_store, "read_browser", lambda name, key: [("row", name)])
    monkeypatch.setattr(password_store, "import_rows", lambda rows, name: brought.append(name) or (1, 0, 0))
    said = []
    monkeypatch.setattr(window, "toast", lambda text, *a, **k: said.append(text))
    monkeypatch.setattr(welcome, "sources", lambda window: [
        {"name": "Chrome", "what": "History", "kind": "chromium", "passwords": True}])
    page = welcome.Welcome(window)
    page.show()
    page.importing.tiles[0].click()
    page.importing.things.setChecked(False)
    page.go.click()
    page.close()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)  # (gone, as a closed welcome is)
    allowed.set()
    assert wait_until(lambda: brought == ["Chrome"], 5)
    assert wait_until(lambda: said == ["Brought over from Chrome: 1 password"], 5), said


def test_feedback_copies_a_report_and_starts_a_github_issue(window, monkeypatch):
    from PyQt6.QtWidgets import QApplication, QPushButton
    from browser import feedback
    opened = []
    monkeypatch.setattr(window, "open_url", opened.append)  # (the issue page isn't loaded from a test)
    window.send_feedback(crashed=True)
    page = window._feedback
    page.said.setPlainText("Opened Settings and it closed")
    next(b for b in page.findChildren(QPushButton) if b.text() == "Copy Report").click()
    copied = QApplication.clipboard().text()
    assert copied.startswith("Crash: Opened Settings and it closed\n\nOpened Settings and it closed\n\n---\nEclipse ")
    page.include.setChecked(False)
    assert page.text() == "Opened Settings and it closed"
    next(b for b in page.findChildren(QPushButton) if b.text() == "Open GitHub Issue").click()
    assert len(opened) == 1 and opened[0].startswith(feedback.ISSUES + "?title=Crash")


def test_settings_checks_for_breached_passwords_and_flags_them(window, monkeypatch):
    from PyQt6.QtWidgets import QLabel, QPushButton
    from browser import password_store
    from test_live import _stand_ins
    _stand_ins(monkeypatch)
    password_store.add("https://leaky.example", "me", "password1")
    password_store.add("https://safe.example", "me", "Long-Unique-Pass-1")
    sent = []
    monkeypatch.setattr(password_store, "breached", lambda passwords: sent.append(sorted(passwords))
                        or {"password1": 2413945})
    window.open_settings("passwords")
    settings = window._settings
    title = next(l for l in settings.findChildren(QLabel, "SettingTitle") if l.text() == "Breached passwords")
    next(b for b in title.parentWidget().findChildren(QPushButton) if b.text() == "Check").click()
    flagged = lambda: [l.text() for l in settings.findChildren(QLabel) if "in a data breach" in l.text()]  # noqa: E731
    assert wait_until(lambda: flagged(), 5), "nothing flagged"
    assert flagged() == ["me · ⚠︎ in a data breach · ⚠︎ easy to guess"]
    assert sent == [["Long-Unique-Pass-1", "password1"]]
    settings.close()


def test_an_address_fills_a_checkout_but_not_a_newsletter(window, site):
    from browser import addresses
    addresses.save({"label": "Home", "name": "Arkan Example", "email": "arkan@example.com", "tel": "555 0100",
                    "street": "1 Main St\nApt 4", "city": "Springfield", "postal": "12345",
                    "country": "United States"})
    manager = window.feature("addresses").addresses
    tab = open_page(window, site.replace("127.0.0.1", "localhost") + "/checkout.html")
    press = "document.getElementById('%s').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true})); 1"
    run_js(tab.view, press % "newsletter", world=0)  # (just an email: not worth a card)
    pause(0.6)
    assert manager.card_for(tab.view) is None
    run_js(tab.view, press % "city", world=0)
    assert wait_until(lambda: manager.card_for(tab.view) is not None, 5), "no card for the checkout"
    from test_live import _click_when_ready
    _click_when_ready(manager.card_for(tab.view), "Home · Arkan Example, 1 Main St")
    values = "['first','last','email','phone','line1','line2','city','zip','country'].map(i => document.getElementById(i).value)"
    assert wait_until(lambda: run_js(tab.view, values, world=0) == [
        "Arkan", "Example", "arkan@example.com", "already typed", "1 Main St", "Apt 4", "Springfield", "12345", "US"], 5)
    assert run_js(tab.view, "document.getElementById('newsletter').value", world=0) == ""  # (another form)
    traps = ("['trap-offscreen','trap-clear','trap-tiny','trap-invisible','trap-right','trap-clipped']"
             ".map(i => document.getElementById(i).value)")
    assert run_js(tab.view, traps, world=0) == [""] * 6  # (fields you can't see: off past the right, cut off too)
    # With no form, only the fields around the one you clicked, not ones anywhere on the page
    run_js(tab.view, press % "loose-name", world=0)
    assert wait_until(lambda: manager.card_for(tab.view) is not None, 5), "no card for the fields without a form"
    _click_when_ready(manager.card_for(tab.view), "Home · Arkan Example, 1 Main St")
    loose = "['loose-name','loose-email','loose-tel','far-street'].map(i => document.getElementById(i).value)"
    assert wait_until(lambda: run_js(tab.view, loose, world=0) == ["Arkan Example", "arkan@example.com", "555 0100", ""], 5)
    addresses.delete(addresses.all_addresses()[0]["id"])


def test_the_update_window_shows_whats_new_downloads_and_can_skip(window, monkeypatch):
    from PyQt6.QtWidgets import QApplication, QLabel, QProgressBar, QPushButton
    from browser.update_window import SKIP_SETTING
    updater = window.feature("self_update").updater
    found = {"state": "available", "build": 202611011200, "version": "Eclipse 2026.11.1", "size": 168_000_000,
             "behind": 1, "subjects": ["Better tabs"], "notes": "- Better tabs\n- Passwords fill faster"}
    asked = []
    monkeypatch.setattr(updater, "update_and_restart", lambda found=None: asked.append(found or 1))
    updater._manual = False
    updater._offer(found)
    page = updater.window
    assert page is not None and page.isVisible()
    words = " ".join(l.text() for l in page.findChildren(QLabel))
    assert "Eclipse 2026.11.1 · 168 MB. You're running it from source." in words
    assert "Passwords fill faster" in page.notes.toPlainText()
    QApplication.processEvents()
    page.grab().save("/private/tmp/claude-501/-Users-masonkimball-projects-GitHub-Eclipse/626a4f58-39ed-47a1-a72d-0f6fa337de5b/scratchpad/update-window.png")
    next(b for b in page.findChildren(QPushButton) if b.text() == "Update && Restart").click()
    assert asked == [found] and not page.go.isEnabled()  # (the update it shows, whatever a check since found)
    updater._set_status({**found, "state": "downloading", "percent": 40})
    assert page.findChildren(QProgressBar)[0].value() == 40 and "40%" in page.state.text()
    assert not page.cancel.isHidden() and page.later.isHidden()
    updater._set_status({**found, "canceled": True})
    assert page.cancel.isHidden() and page.go.isEnabled() and "canceled" in page.state.text()
    updater._set_status({"state": "failed", "reason": "The download didn't finish."})
    assert page.go.isEnabled() and page.go.text() == "Try Again" and "didn't finish" in page.state.text()
    page.skip.click()  # skipped: not offered again by itself...
    assert window.store.settings[SKIP_SETTING] == 202611011200
    QApplication.processEvents()
    updater._offer(found)
    from PyQt6 import sip
    assert updater.window is None or sip.isdeleted(updater.window)  # (the closed one, not a new one)
    updater._manual = True  # ...but Check Now still shows it
    updater._offer(found)
    assert updater.window.isVisible()
    updater.window.close()
    updater._set_status({"state": "idle"})


def test_videos_and_sound_can_wait_for_a_click(window, site):
    from browser.window import AUTOPLAY_SETTING
    window.store.settings[AUTOPLAY_SETTING] = True
    window.apply_autoplay()
    tab = open_page(window, f"{site}/music.html")  # (its audio starts itself)
    pause(0.8)
    assert run_js(tab.view, "a.paused", world=0) is True  # (waiting for a click)
    window.store.settings[AUTOPLAY_SETTING] = False
    window.apply_autoplay()
    tab.view.reload()
    assert wait_until(lambda: run_js(tab.view, "typeof a !== 'undefined' && !a.paused", world=0) is True, 5)
    window.close_tab(tab)


def test_a_download_pauses_and_resumes(window, tmp_path, monkeypatch):
    import http.server
    import threading
    import time as clock
    from PyQt6.QtCore import QUrl
    window.store.settings["ytdlp"] = {"folder": str(tmp_path)}  # (not ~/Downloads)
    monkeypatch.setattr(window, "_download_finished", lambda item, download: None)  # (no Claude renaming it)
    size = 64 * 1024

    class Slow(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="slow.bin"')
            self.send_header("Content-Length", str(size))
            self.end_headers()
            for _ in range(64):  # (a kilobyte at a time, slowly: time to pause it)
                try:
                    self.wfile.write(b"x" * 1024)
                    self.wfile.flush()
                except OSError:
                    return
                clock.sleep(0.05)

        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        window.open_url(f"http://127.0.0.1:{server.server_port}/slow.bin")
        downloads = window.downloads_window
        assert wait_until(lambda: any(getattr(i, "title", "") == "slow.bin" for i in downloads.items), 5)
        item = next(i for i in downloads.items if i.title == "slow.bin")
        assert item.can_pause and item.state == "running"
        from browser import macos
        assert downloads._badged == 1 and macos.dock_badge_text() == "↓1"  # (the Dock icon's count)
        item.toggle_pause()
        assert wait_until(lambda: item.paused and item.status.startswith("Paused"), 3)
        item.toggle_pause()
        assert wait_until(lambda: item.state == "done", 15)
        assert (tmp_path / "slow.bin").stat().st_size == size
        assert downloads._badged == 0 and macos.dock_badge_text() == ""
        # Click the finished one and press space: Quick Look (never really opened here: it'd come to the front)
        from PyQt6.QtTest import QTest
        from browser import downloads as module
        from browser.downloads import DownloadRow
        looked = []
        monkeypatch.setattr(module, "quick_look", lambda path, running=None: looked.append(path))
        row = next(r for r in downloads.findChildren(DownloadRow) if r.item is item)
        QTest.keyClick(row, Qt.Key.Key_Space)
        assert looked == [str(tmp_path / "slow.bin")]
        row.removed.emit(row)
        assert item not in downloads.items
    finally:
        server.shutdown()


def test_applescript_lists_opens_focuses_and_closes_tabs(window, site, monkeypatch):
    from browser import macos
    from browser.scripting import IN_SPACE, SUITE, TAB_RECORD
    if macos._objc is None:
        import pytest
        pytest.skip("macOS's Apple events")
    monkeypatch.setattr(window, "bring_to_front", lambda: None)  # (a test never takes the screen)
    ask = lambda command, **params: macos.ask_self(SUITE, command, params)
    names = [s.name for s in window.store.spaces]
    assert ask("LsSp") == names
    work = window.store.spaces[1]
    made = ask("OpTb", **{"----": site + "/article.html", IN_SPACE: work.name.upper()})  # (any case)
    assert made[TAB_RECORD["URL"]] == site + "/article.html" and made[TAB_RECORD["space"]] == work.name
    assert made[TAB_RECORD["section"]] == "today" and window.store.active_space is work
    tab = window.store.find_tab(made[TAB_RECORD["id"]])
    assert window.current_tab is tab and ask("CrTb")[TAB_RECORD["id"]] == tab.id
    in_work = ask("LsTb", **{IN_SPACE: work.name})
    assert tab.id in [t[TAB_RECORD["id"]] for t in in_work]
    assert len(ask("LsTb")) == len(list(window.store.all_tabs())) > len(in_work)
    # Back to the first Space, then focus brings the tab (and its Space) back
    ask("SwSp", **{"----": names[0]})
    assert wait_until(lambda: window.store.active_space is window.store.spaces[0], 3)
    ask("FcTb", **{"----": tab.id})
    assert wait_until(lambda: window.store.active_space is work and window.current_tab is tab, 3)
    ask("ClTb", **{"----": tab.id})
    assert window.store.find_tab(tab.id) is None
    # What it can't do, it says (and does nothing)
    for command, params, says in (("SwSp", {"----": "Nowhere"}, 'no Space called "Nowhere"'),
                                  ("FcTb", {"----": "gone"}, 'no tab with the id "gone"'),
                                  ("OpTb", {"----": "javascript:alert(1)"}, "web page's address"),
                                  ("OpTb", {"----": "file:///etc/passwd"}, "web page's address")):
        try:
            ask(command, **params)
            raise AssertionError(command)
        except macos.ScriptError as error:
            assert says in str(error), (command, str(error))


def test_applescript_says_and_controls_what_plays(window, site, monkeypatch):
    from browser import macos, media_control
    from browser.scripting import MEDIA_RECORD, SUITE, TO_POSITION
    if macos._objc is None:
        pytest.skip("macOS's Apple events")
    announced, tell = [], macos.tell_other_apps
    monkeypatch.setattr(macos, "tell_other_apps", lambda name: announced.append((name, tell(name))))
    monkeypatch.setattr(window, "bring_to_front", lambda: pytest.fail("it came to the front"))
    window.profile.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
    ask = lambda command, **params: macos.ask_self(SUITE, command, params)

    def found(tab):
        said = [{name: m[code] for name, code in MEDIA_RECORD.items()} for m in ask("NwPl")]
        return next((m for m in said if m["id"] == tab.id), {})
    # The tab on screen counts too, with the page's own words for what it is
    radio = open_page(window, f"{site}/music.html")
    assert wait_until(lambda: found(radio).get("state") == "playing", 10)
    assert announced and set(announced) == {(media_control.CHANGED, True)}
    assert (found(radio)["title"], found(radio)["artist"]) == ("Blue in Green", "Miles Davis")
    ask("PlPs", **{"----": radio.id})
    assert wait_until(lambda: found(radio).get("state") == "paused", 5)  # (kept while it's paused)
    # A video: later to start, so first; with the site's own Next button, and the page's title for want of better
    video = open_page(window, f"{site}/video.html")
    assert wait_until(lambda: found(video).get("state") == "playing", 10)
    assert ask("NwPl")[0][MEDIA_RECORD["id"]] == video.id and found(video)["title"] == "Video Tab"
    assert found(video)["can do"].split()[:2] == ["toggle", "next"] and "seek" not in found(video)["can do"]  # (a live stream)
    ask("NxMd", **{"----": video.id})
    assert wait_until(lambda: run_js(video.view, "document.querySelector('.ytp-next-button') && 1") == 1, 3)
    for params, says in (({"----": "gone"}, "no tab"), ({"----": video.id, TO_POSITION: "nan"}, "seconds"),
                         ({"----": video.id}, "seconds")):
        with pytest.raises(macos.ScriptError, match=says):
            ask("SkMd", **params)
    window.close_tab(video)
    assert wait_until(lambda: not found(video), 5)
    # With the window closed nothing starts, though what's still going can be paused
    paused = lambda: run_js(radio.view, "document.documentElement.getAttribute('data-pb-media')") == "paused"
    assert paused()
    with monkeypatch.context() as closed:
        closed.setattr(window, "isHidden", lambda: True)
        for command in ("PlPs", "NxMd", "PvMd"):
            with pytest.raises(macos.ScriptError, match="window is closed"):
                ask(command, **{"----": radio.id})
        pause(0.5)
        assert paused() and found(radio)["state"] == "paused"
    ask("PlPs", **{"----": radio.id})
    assert wait_until(lambda: found(radio).get("state") == "playing", 5)
    with monkeypatch.context() as closed:
        closed.setattr(window, "isHidden", lambda: True)
        for _ in range(2):  # (the second before it's known to have paused: it mustn't start again)
            ask("PlPs", **{"----": radio.id})
        pause(0.5)
        assert paused()
    assert wait_until(lambda: found(radio).get("state") == "paused", 5)
    # Listed, then on a call: gone, and can't be paused
    with monkeypatch.context() as call:
        call.setattr(window.permissions, "is_capturing", lambda view: view is radio.view)
        assert not found(radio)
        with pytest.raises(macos.ScriptError, match="Nothing is playing"):
            ask("PlPs", **{"----": radio.id})
    assert found(radio)
    # Paused while an app's showing it, it isn't put to rest; put to sleep by you, it's no longer offered
    feature = window.feature("media_control")
    open_page(window, f"{site}/index.html")
    assert found(radio)["state"] == "paused" and feature.paused_to_keep() is radio
    assert all(t is not radio for t in window.resting_tabs())
    monkeypatch.setattr(feature, "_asked", None)
    assert any(t is radio for t in window.resting_tabs())
    announced.clear()
    window.put_to_sleep(radio)
    assert wait_until(lambda: announced, 3) and not found(radio)
    with pytest.raises(macos.ScriptError, match="Nothing is playing"):
        ask("PlPs", **{"----": radio.id})
    # A private window's are never known of, nor a call's
    before = set(feature.media)
    tried = []
    monkeypatch.setattr(feature, "_read", lambda tab: tried.append(tab))
    private = type(radio)(f"{site}/music.html")
    feature.audible_changed(private)
    assert set(feature.media) == before and not tried
    window._wake(radio)
    feature.forget(radio)
    monkeypatch.setattr(window, "tab_audio", lambda tab: (True, False))
    monkeypatch.setattr(window.permissions, "is_capturing", lambda view: True)
    feature.audible_changed(radio)
    assert radio not in feature.media


def test_eclipse_links_from_other_apps_open_pages_and_switch_spaces(window, site, monkeypatch):
    from PyQt6.QtNetwork import QLocalServer
    from browser.app import LinkReceiver
    from browser.webview import WebPage
    monkeypatch.setattr(window, "bring_to_front", lambda: None)
    receiver = LinkReceiver(window, QLocalServer())

    class FileOpen:  # (what macOS sends, as Shortcuts opens the link; Qt won't make one of its own here)
        def __init__(self, text):
            self.url = lambda: QUrl(text)
        type = staticmethod(lambda: QEvent.Type.FileOpen)
        file = staticmethod(lambda: "")
    link = lambda text: receiver.eventFilter(None, FileOpen(text))
    work, first = window.store.spaces[1], window.store.spaces[0]
    page = f"{site}/article.html?a=1&b=2"
    assert link("eclipse-browser://open?url=" + QUrl.toPercentEncoding(page).data().decode() + "&space=" + work.name)
    assert window.store.active_space is work and window.current_tab.url == page  # (its own & kept)
    opened = window.current_tab
    assert link(f"eclipse-browser://space?name={first.name}") and window.store.active_space is first
    # A note by its id (Hop's Eclipse Notes): opened once, then its tab found again rather than a second one
    from browser import storage
    from browser.notes import NOTE_SCHEME, new_id
    note_id = new_id()
    (storage.data_dir() / "notes").mkdir(exist_ok=True)
    (storage.data_dir() / "notes" / f"{note_id}.md").write_text("# From Hop\n")
    assert link(f"eclipse-browser://note?id={note_id}") and window.current_tab.url == NOTE_SCHEME + note_id
    note_tab = window.current_tab
    assert link(f"eclipse-browser://space?name={work.name}")
    assert link(f"eclipse-browser://note?id={note_id}") and window.current_tab is note_tab
    # Only web pages: anything else does nothing but say so
    count = len(list(window.store.all_tabs()))
    for bad in ("eclipse-browser://open?url=javascript:alert(1)", "eclipse-browser://open?url=file:///etc/passwd",
                "eclipse-browser://delete-everything", "eclipse-browser://space?name=Nowhere",
                "eclipse-browser://note?id=../../etc/passwd", f"eclipse-browser://note?id={new_id()}"):
        window.toasts.clear()
        assert link(bad) and window.toasts, bad
    assert len(list(window.store.all_tabs())) == count
    # A page can never use them: they'd let it drive the browser it's in
    view_page = WebPage(window.profile, window)
    assert not view_page.acceptNavigationRequest(QUrl("eclipse-browser://open?url=https://evil.example/"),
                                                 WebPage.NavigationType.NavigationTypeLinkClicked, True)
    view_page.deleteLater()
    window.close_tab(opened)
    window.close_tab(note_tab)


def test_spaces_and_pinned_tabs_go_in_spotlight_and_open_from_it(window, site, monkeypatch):
    from browser import macos
    from browser.models import PINNED, TODAY, Tab
    feature = window.feature("spotlight")
    added, removed = [], []
    monkeypatch.setattr(macos, "is_built_app", lambda: True)  # (only the built app uses Spotlight: and never
    monkeypatch.setattr(macos, "spotlight_add", lambda items: added.append(items) or True)  # really, from a test)
    monkeypatch.setattr(macos, "spotlight_remove", lambda ids: removed.append(ids) or True)
    monkeypatch.setattr(window, "bring_to_front", lambda: None)
    work = window.store.spaces[1]
    pinned, today = Tab(site + "/article.html", "The Article"), Tab(site + "/index.html", "Today's")
    window.store.add_tab(pinned, PINNED, work, 0)
    window.store.add_tab(today, TODAY, work, 0)
    feature.refresh()
    ids = {item[0]: item for item in added[-1]}
    assert f"space:{work.id}" in ids and ids[f"space:{work.id}"][1] == work.name
    assert ids[f"tab:{pinned.id}"][1:3] == ("The Article", f"Pinned in {work.name} · 127.0.0.1")
    assert f"tab:{today.id}" not in ids  # (Today's come and go)
    assert any(i.startswith("tab:") and i[4:] in {t.id for t in window.store.favorites} for i in ids)
    assert window.store.settings["spotlight_ids"] == sorted(ids)
    feature.refresh()
    assert len(added) == 1  # (nothing changed: Spotlight isn't told again)
    # Picked in Spotlight: Eclipse comes up at it, in its Space
    window.switch_space(window.store.spaces[0])
    feature.open(f"tab:{pinned.id}")
    assert wait_until(lambda: window.store.active_space is work and window.current_tab is pinned, 3)
    feature.open(f"space:{window.store.spaces[0].id}")
    assert wait_until(lambda: window.store.active_space is window.store.spaces[0], 3)
    # Unpinned (closed for good): taken out of Spotlight
    window.store.remove_tab(pinned)
    feature.refresh()
    assert removed[-1] == [f"tab:{pinned.id}"]
    # Turned off: everything's taken out
    window.store.settings["spotlight"] = False
    feature.setting_changed()
    assert removed[-1] is None and window.store.settings["spotlight_ids"] == []
    window.close_tab(today)


def test_picking_an_eclipse_item_in_spotlight_reaches_eclipse(window, monkeypatch):
    import ctypes
    from browser import macos
    if not macos._cocoa():
        import pytest
        pytest.skip("macOS's app delegate")
    picked = []
    monkeypatch.setattr(window.feature("spotlight"), "open", picked.append)
    macos.on_spotlight_open(window.feature("spotlight").open)
    send, cls = macos._send, macos._objc.objc_getClass

    def activity(kind, info=None):
        made = send(send(cls(b"NSUserActivity"), "alloc"), "initWithActivityType:", macos._cfstr(kind),
                    argtypes=(ctypes.c_void_p,))
        if info:
            send(made, "setUserInfo:", send(cls(b"NSDictionary"), "dictionaryWithObject:forKey:", macos._cfstr(info[1]),
                                            macos._cfstr(info[0]), argtypes=(ctypes.c_void_p, ctypes.c_void_p)),
                 restype=None, argtypes=(ctypes.c_void_p,))
        return made
    app = send(cls(b"NSApplication"), "sharedApplication")
    delegate = send(app, "delegate")
    continue_ = lambda act: send(delegate, "application:continueUserActivity:restorationHandler:", app, act, None,
                                 restype=ctypes.c_bool, argtypes=(ctypes.c_void_p,) * 3)
    # What macOS sends when you pick one of ours in Spotlight
    assert continue_(activity("com.apple.corespotlightitem", ("kCSSearchableItemActivityIdentifier", "tab:abc")))
    assert picked == ["tab:abc"]
    # Anything else is still Qt's (which says no to an activity it doesn't know)
    continue_(activity("com.example.something-else"))
    assert picked == ["tab:abc"]


def test_low_power_mode_pauses_background_tabs_and_motion(window, site, monkeypatch):
    from PyQt6.QtWebEngineCore import QWebEnginePage
    from browser import motion, power_saver
    feature = window.feature("power_saver")
    low = [True]
    monkeypatch.setattr(power_saver, "system_saving", lambda: low[0])
    State = QWebEnginePage.LifecycleState
    background = open_page(window, site + "/article.html")
    front = open_page(window, site + "/index.html")
    background.last_active = time.time() - power_saver.FREEZE_AFTER - 5
    window.store.settings["power_saver"] = True
    feature.check()
    assert feature.saving and motion.reduced() and window.saving_minutes == power_saver.SLEEP_MINUTES
    assert window.toasts[-1].startswith(power_saver.NAME)
    assert wait_until(lambda: background.view.page().lifecycleState() == State.Frozen, 3)  # (once it's said)
    assert front.view.page().lifecycleState() == State.Active  # (the tab on screen carries on)
    # Switched to, a frozen tab carries on
    window.activate_tab(background)
    assert wait_until(lambda: background.view.page().lifecycleState() == State.Active, 3)
    assert run_js(background.view, "1 + 1") == 2
    # Idle tabs sleep sooner: 10 minutes, where you'd said an hour
    window.store.settings["sleep_after_minutes"] = 60
    front.last_active = time.time() - 11 * 60
    window.sleep_idle_tabs()
    assert wait_until(lambda: window.is_sleeping(front), 3)  # (once it's said nothing's typed into it)
    window.store.settings["sleep_after_minutes"] = 0  # ("Never" stays never)
    window.activate_tab(front)
    assert wait_until(lambda: not window.is_sleeping(front), 3)
    background.last_active = time.time() - 3600
    window.activate_tab(front)
    assert window.sleep_idle_tabs() == 0
    # Something typed in a tab and not sent: frozen, it's still kept from sleep (asked before it was frozen)
    window.activate_tab(background)
    run_js(background.view, "const t = document.createElement('textarea'); document.body.appendChild(t); "
                            "t.value = 'half a comment'; 1", 1)
    window.activate_tab(front)
    background.last_active = time.time() - 3600
    feature.freeze_idle()
    assert wait_until(lambda: background.view.page().lifecycleState() == State.Frozen, 3)
    window.store.settings["sleep_after_minutes"] = 60
    window.sleep_idle_tabs()
    pause(0.5)
    assert not window.is_sleeping(background)
    window.store.settings["sleep_after_minutes"] = 0
    # Low Power Mode off: as it was
    low[0] = False
    feature.check()
    assert not feature.saving and not motion.saving and window.saving_minutes is None
    assert background.view.page().lifecycleState() == State.Active
    # Turned off in Settings: Low Power Mode changes nothing
    low[0] = True
    window.store.settings["power_saver"] = False
    feature.setting_changed()
    assert not feature.saving and not motion.saving
    window.close_tab(background)
    window.close_tab(front)


def test_a_web_panel_keeps_a_site_open_beside_every_tab(window, site):
    from PyQt6.QtWidgets import QMenu
    from browser.web_panel import SETTING
    feature = window.feature("web_panel")
    panel = feature.panel
    chat = open_page(window, f"{site}/links.html")
    menu = QMenu()
    feature.tab_menu(menu, chat, "today")
    assert [a.text() for a in menu.actions()] == ["Open in Web Panel"]
    menu.actions()[0].trigger()
    assert wait_until(lambda: panel.isVisible() and loaded(panel.current.view), 5)
    assert panel.url == f"{site}/links.html" and panel.x() > window.content.x()  # beside the page, on its far side
    other = open_page(window, f"{site}/index.html")
    window.activate_tab(other)
    assert panel.isVisible() and panel.url == f"{site}/links.html"  # still there, whatever tab you're on
    assert window.store.settings[SETTING] == {"sites": [f"{site}/links.html"], "current": 0, "open": True}
    panel.close_panel()
    assert not panel.isVisible() and window.store.settings[SETTING]["open"] is False
    feature.toggle()  # (back, with the same site)
    assert panel.isVisible() and panel.url == f"{site}/links.html"
    tabs_before = len(list(window.store.all_tabs()))
    moving = panel.current.view
    run_js(moving, "window.__typed = 'half a reply'; 1", 1)
    panel.open_as_tab()  # moved into a tab: the panel had only it, so it goes
    assert not panel.isVisible() and len(list(window.store.all_tabs())) == tabs_before + 1 and not panel.sites
    # (the page itself, as it was: opened again from its address, a half-typed reply or the music playing went)
    assert window.current_tab.view is moving and run_js(moving, "window.__typed") == "half a reply"


def test_a_web_panel_holds_several_sites(window, site):
    from browser.web_panel import SETTING, WebPanel
    second_site = site.replace("127.0.0.1", "localhost")  # (another host, as far as the panel's concerned)
    panel = window.feature("web_panel").panel
    panel.open(f"{site}/links.html")
    panel.open(f"{second_site}/index.html")  # another site: added beside it
    assert wait_until(lambda: loaded(panel.current.view), 5)
    first, second = panel.sites
    assert panel.current is second and panel.pages.currentWidget() is second.view
    assert second.button.property("selected") is True and first.button.property("selected") is False
    panel.open(f"{site}/index.html")  # a site it has already: that one again, not another
    assert len(panel.sites) == 2 and panel.current is first and first.url == f"{site}/links.html"
    view = second.view
    panel.show_site(second)  # flipping back: the same page, still loaded
    assert second.view is view and panel.pages.currentWidget() is view
    assert window.store.settings[SETTING]["sites"] == [f"{site}/links.html", f"{second_site}/index.html"]
    assert window.store.settings[SETTING]["current"] == 1
    window.activate_tab(open_page(window, f"{site}/index.html?third"))
    panel.add_current_tab()  # + is the current tab's site, which it has: shown
    assert panel.current is first
    # Kept, as they were, for next time (each loaded once it's shown)
    again = WebPanel(window, window.content_wrap)
    again.load(window.store.settings[SETTING])
    assert [s.url for s in again.sites] == [s.where for s in panel.sites] and again.current is again.sites[0]
    assert all(s.view is None for s in again.sites)
    again.deleteLater()
    old = WebPanel(window, window.content_wrap)  # (as it was kept before there were several)
    old.load({"url": f"{site}/links.html", "open": True})
    assert [s.url for s in old.sites] == [f"{site}/links.html"]
    old.deleteLater()
    # The sidebar to the right: the panel goes to the far side of the page with it, its strip on the window's edge
    window.set_sidebar_side("right")
    assert wait_until(lambda: panel.x() < window.content.x(), 2)
    assert panel.current.view.x() > first.button.x()
    window.set_sidebar_side("left")
    assert wait_until(lambda: panel.x() > window.content.x(), 2)
    size, wide = window.size(), panel.current.view.width()
    window.resize(820, 600)  # a narrow window: the page keeps the larger share
    assert wait_until(lambda: window.content.width() > panel.current.view.width() < wide, 2)
    window.resize(size)
    assert wait_until(lambda: panel.current.view.width() == wide, 2)
    panel.remove(first)  # the one showing goes: its neighbour's out instead
    assert panel.sites == [second] and panel.current is second and panel.isVisible()
    panel.remove(second)
    assert not panel.sites and not panel.isVisible()


def test_panels_beside_the_page_never_crush_it_in_a_small_window(window, site):
    from browser.window import MIN_SIZE, PAGE_MIN
    open_page(window, f"{site}/index.html")
    size = window.size()
    window.resize(1400, size.height())  # Ask opened beside the panel: the panel makes room, and takes it back after
    panel = window.feature("web_panel").panel
    panel.open(f"{site}/links.html")
    assert wait_until(lambda: panel.isVisible(), 3)
    pause(0.3)
    alone = panel.width()
    window.feature("page_chat").toggle()
    assert wait_until(lambda: panel.width() < alone, 3)
    window.feature("page_chat").toggle()
    assert wait_until(lambda: panel.width() == alone, 3)
    panel.close_panel()
    assert wait_until(lambda: window.minimumWidth() == MIN_SIZE[0], 3)  # (once it's faded out)
    window.resize(*MIN_SIZE)
    assert wait_until(lambda: window.width() == MIN_SIZE[0], 2)
    panel = window.feature("web_panel").panel
    panel.open(f"{site}/links.html")  # a panel opened in the smallest window: the window widens, the page stays usable
    assert wait_until(lambda: window.content.width() >= PAGE_MIN and window.width() > MIN_SIZE[0], 3)
    window.feature("page_chat").toggle()  # and another beside it: still all inside the window
    assert wait_until(lambda: window.content.width() >= PAGE_MIN, 3)
    chat = window.feature("page_chat").chat
    needs, room = window.centralWidget().minimumSizeHint().width(), window.screen().availableGeometry().width()
    inside = lambda: panel.geometry().right() <= window.content_wrap.width() or needs > room  # noqa: E731  (a screen too small for both: tight)
    assert wait_until(lambda: inside() and chat.isVisible(), 3), (needs, room, panel.geometry(), window.content_wrap.width())
    window.feature("page_chat").toggle()
    panel.close_panel()  # both closed: it can be small again
    assert wait_until(lambda: window.minimumWidth() == MIN_SIZE[0], 3)
    window.resize(size)


def test_resting_on_a_sleeping_tab_wakes_it_before_the_click(window, site):
    from PyQt6.QtGui import QEnterEvent
    from browser.sidebar import WAKE_AHEAD_MS
    asleep = open_page(window, f"{site}/index.html?asleep")
    open_page(window, f"{site}/links.html")
    window.sleep_idle_tabs(force=True)
    assert window.is_sleeping(asleep)
    row = next(r for r in window.sidebar.today.rows if r.tab is asleep)

    def enter():
        at = QPointF(row.width() / 2, row.height() / 2)
        QApplication.sendEvent(row, QEnterEvent(at, at, QPointF(row.mapToGlobal(at.toPoint()))))

    def leave():
        QApplication.sendEvent(row, QEvent(QEvent.Type.Leave))
    enter()
    leave()  # only passing over it: it sleeps on
    pause(WAKE_AHEAD_MS / 1000 + 0.2)
    assert window.is_sleeping(asleep)
    window.saving_minutes = 10  # (Low Power Mode: nothing wakes early)
    enter()
    pause(WAKE_AHEAD_MS / 1000 + 0.2)
    leave()
    assert window.is_sleeping(asleep)
    window.saving_minutes = None
    enter()  # resting on it…
    assert wait_until(lambda: not window.is_sleeping(asleep), WAKE_AHEAD_MS / 1000 + 1)  # …it wakes, unclicked
    leave()
    assert window.current_tab is not asleep
    assert wait_until(lambda: loaded(asleep.view), 5)


def test_memory_running_low_puts_the_longest_unused_tabs_to_sleep(window, site, monkeypatch):
    from browser import memory, memory_saver
    feature = window.feature("memory_saver")
    level = [memory.NORMAL]
    monkeypatch.setattr(memory, "pressure", lambda: level[0])
    window.store.settings[memory_saver.SETTING] = True  # (the live tests have it off)
    tabs = [open_page(window, f"{site}/index.html?{i}") for i in range(6)]
    now = time.time()
    for i, tab in enumerate(tabs[:5]):
        tab.last_active = now - 3600 + i * 60  # (the first, longest ago)
    tabs[4].last_active = now - 30  # (just now: stays awake)
    assert feature.check() == 0  # (plenty of memory: nothing sleeps)
    assert not any(window.is_sleeping(t) for t in tabs)
    level[0] = memory.LOW
    assert feature.check() == memory_saver.AT_ONCE[memory.LOW]
    # (each asked first whether something's typed into it: asleep once it's answered)
    assert wait_until(lambda: [window.is_sleeping(t) for t in tabs] == [True, True, True, False, False, False], 3)
    assert window.toasts[-1].startswith("Memory's running low")
    told = len(window.toasts)
    assert feature.check() == 1  # (the last one unused long enough; and no second toast so soon)
    assert wait_until(lambda: window.is_sleeping(tabs[3]), 3) and len(window.toasts) == told
    level[0] = memory.CRITICAL  # (critical: a minute unused is enough)
    tabs[4].last_active = now - 90
    assert feature.check() == 1 and wait_until(lambda: window.is_sleeping(tabs[4]), 3)
    assert not window.is_sleeping(tabs[5])  # (never the tab you're on)
    # One with something typed into it, unsent: passed over after it says so, not asked again and again (the
    # oldest few were all that were ever asked, and nothing else slept)
    window.activate_tab(tabs[0])
    assert wait_until(lambda: not window.is_sleeping(tabs[0]), 3) and loaded(tabs[0].view)
    run_js(tabs[0].view, "const t = document.createElement('textarea'); document.body.appendChild(t); "
                         "t.value = 'half a comment'; 1", 1)
    window.activate_tab(tabs[5])
    tabs[0].last_active = now - 7200
    window.activate_tab(tabs[1])
    assert wait_until(lambda: not window.is_sleeping(tabs[1]), 3)
    window.activate_tab(tabs[5])
    tabs[1].last_active = now - 3600
    assert feature.check() == 2  # (both asked)
    assert wait_until(lambda: window.is_sleeping(tabs[1]), 3) and not window.is_sleeping(tabs[0])
    assert wait_until(lambda: tabs[0].id in feature.declined, 3)  # (its page's answer can be the later one)
    assert feature.check() == 0  # (tabs[0], which said no, isn't asked again)
    # Turned off in Settings: nothing sleeps
    window.activate_tab(tabs[0])
    assert wait_until(lambda: not window.is_sleeping(tabs[0]), 3)
    tabs[0].last_active = now - 3600
    window.activate_tab(tabs[5])
    window.store.settings[memory_saver.SETTING] = False
    assert feature.check() == 0 and not window.is_sleeping(tabs[0])
    for tab in tabs:
        window.close_tab(tab)


def test_the_privacy_report_shows_what_each_site_tried(window, site, monkeypatch):
    from PyQt6.QtWidgets import QMenu
    feature = window.feature("privacy_report")
    feature.log.clear()
    tab = open_page(window, site + "/article.html")
    window.adblock.tracker_blocked.emit("127.0.0.1", "doubleclick.net")  # (as the blocker says, from its thread)
    window.adblock.tracker_blocked.emit("127.0.0.1", "facebook.net")
    window.adblock.link_cleaned.emit("127.0.0.1")
    assert wait_until(lambda: feature.log.report("127.0.0.1")["cleaned"] == 1, 2)
    # In the shield's menu: the report for the site on screen
    menu = QMenu()
    window.emit("site_menu", menu, tab)
    item = next(a for a in menu.actions() if a.text().startswith("Privacy Report for"))
    item.trigger()
    text = feature.shown.text.toPlainText()
    assert "2 trackers blocked" in text and "Google" in text and "Meta" in text and "1 link" in text
    feature.shown.close()
    # Clearing history clears it
    window.emit("history_cleared")
    assert feature.log.report()["trackers"] == {}
    window.close_tab(tab)


def test_a_space_comes_forward_on_its_schedule_and_blocks_its_distractions(window, site, monkeypatch):
    import datetime
    feature = window.feature("space_rules")
    first, work = window.store.spaces[0], window.store.spaces[1]
    window.switch_space(first)
    monday_9 = datetime.datetime(2026, 10, 26, 9, 0)
    feature.rules()[work.id] = {"days": [0, 1, 2, 3, 4], "start": "09:00", "end": "17:00"}  # (not set_rule: that
    feature.wanted = feature.wanted_space(monday_9.replace(hour=8))  # acts on the real time) 8 am: nothing yet
    # 9 am, you're using Eclipse: it asks
    monkeypatch.setattr(window, "isActiveWindow", lambda: True)
    monkeypatch.setattr("browser.space_rules.QApplication.applicationState",
                        staticmethod(lambda: __import__("PyQt6.QtCore").QtCore.Qt.ApplicationState.ApplicationActive))
    window.toasts.clear()
    feature.check(monday_9)
    assert window.toasts == [f"Time for {work.name}"] and window.store.active_space is first
    window.toast_action()
    assert wait_until(lambda: window.store.active_space is work, 3)
    # Switched back by hand: it stays, until the next change
    window.switch_space(first)
    feature.check(monday_9.replace(minute=30))
    assert window.store.active_space is first
    # 9 am the next day, Eclipse in the background: it just switches
    feature.check(monday_9.replace(hour=18))
    monkeypatch.setattr(window, "isActiveWindow", lambda: False)
    feature.check(monday_9 + datetime.timedelta(days=1))
    assert wait_until(lambda: window.store.active_space is work, 3)
    # A site blocked in Work: a quiet page, and Open Anyway lets it through
    feature.set_rule(work, {"blocked": ["127.0.0.1"]})
    window.toasts.clear()
    tab = open_page(window, site + "/article.html", wait=False)
    blocked = f"127.0.0.1 is blocked in {work.name}"
    assert wait_until(lambda: blocked in window.toasts, 5)  # (once per try: a slow load can try twice)
    assert set(window.toasts) == {blocked}
    # (its quiet page: a moment longer on a busy machine. Asked often and briefly: a question that lands while the
    # quiet page is being put in is never answered, and one with a long wait of its own used the whole time up)
    shown = wait_until(lambda: "isn't in" in (run_js(tab.view, "document.body && document.body.innerText",
                                                     timeout=0.5) or ""), 10)
    page = tab.view.page()  # (if it doesn't show, how the page was, to tell why)
    assert shown, (page.lifecycleState(), page.url().toString(), window.toasts, window.current_tab is tab)
    assert tab.url == site + "/article.html"  # (kept, not the quiet page's own address: Open Anyway's not all that has it)
    window.toast_action()
    assert wait_until(lambda: tab.view.url().toString() == site + "/article.html", 5)
    # The message gone, the blocked page itself has a way in; a page that only knows the address doesn't
    feature.allowed.clear()
    tab.view.load(__import__("PyQt6.QtCore").QtCore.QUrl(site + "/index.html"))
    assert wait_until(lambda: run_js(tab.view, "document.querySelectorAll('a').length", timeout=0.5) == 1, 10)
    run_js(tab.view, "location.href = document.querySelector('a').href.split('#')[0]; 1")
    pause(0.4)
    assert not feature.allowed
    assert wait_until(lambda: run_js(tab.view, "document.querySelectorAll('a').length", timeout=0.5) == 1, 10)
    run_js(tab.view, "document.querySelector('a').click(); 1")
    assert wait_until(lambda: tab.view.url().toString() == site + "/index.html", 5)
    # The same site in another Space opens as ever
    window.switch_space(first)
    other = open_page(window, site + "/index.html")
    assert other.view.url().toString() == site + "/index.html"
    # A Favorite is in whichever Space you're in: blocked in Work too (taken for in none, it never was)
    from browser.models import Tab
    window.switch_space(work)
    pause(0.4)
    favorite = Tab(site + "/links.html?favorite", "A favorite")
    window.store.favorites.append(favorite)
    feature.allowed.clear()
    window.toasts.clear()
    window.activate_tab(favorite)
    assert wait_until(lambda: blocked in window.toasts, 5)
    window.store.favorites.remove(favorite)
    window._remove_view(favorite)
    window.switch_space(first)
    feature.set_rule(work, {})
    assert work.id not in window.store.settings.get("space_rules", {})
    window.close_tab(tab)
    window.close_tab(other)


def test_a_tab_recipe_saves_and_replays_a_routine(window, site, monkeypatch):
    from browser import macos
    from browser.models import walk_tabs
    from browser.scripting import SUITE
    feature = window.feature("recipes")
    monkeypatch.setattr(window, "bring_to_front", lambda: None)
    space = window.store.active_space
    for tab in list(walk_tabs(space.today)):
        window.close_tab(tab)
    a = open_page(window, site + "/article.html")
    b = open_page(window, site + "/index.html")
    recipe = feature.save_current("Morning")
    assert set(recipe["urls"]) == {a.url, b.url} and not recipe["split"] and recipe["space"] == space.id
    assert "Run Recipe: Morning" in [c[0] for c in window.commands()]
    # Run with one of its pages still open: that one's reused, the other comes back
    window.close_tab(a)
    tabs = feature.run(recipe)
    assert b in tabs and len(tabs) == 2 and window.current_tab is tabs[0]
    assert [t.url for t in walk_tabs(space.today)].count(b.url) == 1
    # Side by side
    recipe["split"] = True
    feature.run(recipe)
    assert window.store.split_of(window.current_tab) and len(window.store.split_of(window.current_tab)) == 2
    # From a link (Shortcuts) and from AppleScript
    ran = []
    monkeypatch.setattr(feature, "run", lambda r: ran.append(r["name"]))
    from browser.app import LinkReceiver
    from PyQt6.QtNetwork import QLocalServer

    class FileOpen:
        def __init__(self, text):
            self.url = lambda: QUrl(text)
        type = staticmethod(lambda: QEvent.Type.FileOpen)
        file = staticmethod(lambda: "")
    LinkReceiver(window, QLocalServer()).eventFilter(None, FileOpen("eclipse-browser://recipe?name=morning"))
    if macos._objc is not None:
        macos.ask_self(SUITE, "RnRc", {"----": "Morning"})
        try:
            macos.ask_self(SUITE, "RnRc", {"----": "Evening"})
            raise AssertionError("no such recipe")
        except macos.ScriptError as error:
            assert "no recipe called" in str(error)
    assert ran[:2] == ["Morning", "Morning"] if macos._objc is not None else ran == ["Morning"]
    window.store.settings["recipes"] = []
    window.separate_split() if window.store.split_of(window.current_tab) else None
    for tab in list(walk_tabs(space.today)):
        window.close_tab(tab)


def test_the_start_view_can_be_just_the_background_from_a_right_click(window, monkeypatch):
    from PyQt6.QtGui import QContextMenuEvent
    from browser import start_view
    view = window.content.empty
    space = window.store.active_space
    space.start_view = None
    view.refresh()
    assert view.body.count() > 0
    chosen = []
    monkeypatch.setattr("browser.window_menus.PlainMenu.exec", lambda menu, *a: chosen.append(menu.actions()[0]))
    view.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(20, 20), QPoint(20, 20)))
    assert chosen[-1].text() == "Show Just the Background"
    chosen[-1].trigger()
    assert space.start_view is False and view.body.count() == 0
    assert all(start_view.shown_in(s) for s in window.store.spaces if s is not space)  # (this Space only)
    assert "bring it back" in window.toasts[-1] and space.name in window.toasts[-1]
    view.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(20, 20), QPoint(20, 20)))
    assert chosen[-1].text().startswith("Show Search")
    chosen[-1].trigger()
    assert space.start_view is True and view.body.count() > 0
    space.start_view = None


def test_each_space_chooses_its_own_start_view(window):
    from browser import start_view
    from browser.models import Space
    from browser.space_editor import SpaceEditor
    view = window.content.empty
    first = window.store.active_space
    second = Space("Plain", "#3b82f6")
    window.store.spaces.append(second)
    window.store.settings["start_view"] = False  # (the old default, turned off: it hid every Space's, unsaid)
    first.start_view = None
    try:
        editor = SpaceEditor(window, second)  # (never shown: editing the Space you're not in)
        assert editor.start_page.isChecked()
        editor.start_page.setChecked(False)
        assert second.start_view is False and first.start_view is None
        assert view.body.count() > 0  # (still showing, in the Space you're in)
        assert "Plain" in window.toasts[-1]
        editor.close()
        window._set_active_space(second)
        assert view.body.count() == 0
        window._set_active_space(first)
        assert view.body.count() > 0
        # Settings sets them all; one can then be changed by itself
        view.set_everywhere(False)
        assert not start_view.shown_in(first) and not start_view.shown_in(second) and view.body.count() == 0
        view.set_shown(True, second)
        assert start_view.shown_in(second) and not start_view.shown_in(first)
        assert SpaceEditor(window, second).start_page.isChecked() is True
        view.set_everywhere(True)
        assert start_view.shown_in(first) and view.body.count() > 0
        second.start_view = True
        assert Space.from_dict(second.to_dict()).start_view is True
        assert Space.from_dict({"name": "Old"}).start_view is None  # (a Space saved before: the default)
    finally:
        window.store.settings.pop("start_view", None)
        if window.store.active_space is not first:
            window._set_active_space(first)
        window.store.spaces.remove(second)
        view.refresh()


def test_settings_has_a_live_folders_guide_with_every_kind(window, monkeypatch):
    from PyQt6.QtWidgets import QLabel, QPushButton
    from browser.live_folder_dialog import KINDS
    from browser.settings import SettingsWindow
    settings = SettingsWindow(window)  # (never shown)
    page = settings.pages.widget(settings.page_index["live"])
    text = " ".join(label.text() for label in page.findChildren(QLabel))
    for _kind, title, _says in KINDS:
        assert title in text, title
    assert "{" not in text.replace("{id}", "")  # (every placeholder filled in)
    started = []
    monkeypatch.setattr(window.feature("live_folders"), "new_live_folder", started.append)
    buttons = [b for b in page.findChildren(QPushButton) if b.text() == "New…"]
    assert len(buttons) == len(KINDS)
    buttons[1].click()
    assert started == [{"kind": KINDS[1][0]}]
    settings.deleteLater()


def test_a_downloads_icon_flies_to_the_button_downloads_is_behind(window, site, monkeypatch):
    from PyQt6.QtCore import QPointF
    from browser import download_arc, motion
    tab = open_page(window, site + "/index.html")
    feature = window.feature("download_arc")
    button = window.feature("downloads_button").button
    size = button.iconSize()

    class Download:
        page = staticmethod(lambda: tab.view.page())
        downloadFileName = staticmethod(lambda: "report.pdf")
    monkeypatch.setattr(motion, "reduced", lambda: False)
    flight = feature.download_started(None, Download())
    assert flight is not None and flight.isVisible()
    end = QPointF(button.mapTo(window.centralWidget(), QPoint(button.width() // 2, button.height() // 2)))
    assert flight.end == end
    top = min(download_arc.arc_point(flight.start, flight.end, i / 50).y() for i in range(51))
    assert top < min(flight.start.y(), flight.end.y())  # (an arc: up, then down, wherever the two ends are)
    assert wait_until(lambda: flight.t == 1.0, 2)
    pause(download_arc.BOUNCE_MS / 1000 + 0.3)
    assert button.iconSize() == size  # (bounced, and back)
    # Not with Reduce Motion, nor with the sidebar hidden, nor from a page that isn't in this window
    monkeypatch.setattr(motion, "reduced", lambda: True)
    assert feature.download_started(None, Download()) is None
    monkeypatch.setattr(motion, "reduced", lambda: False)
    Download.page = staticmethod(lambda: None)
    assert feature.download_started(None, Download()) is None
    window.close_tab(tab)


def test_the_back_and_forward_buttons_list_the_pages_to_jump_to(window, site):
    from PyQt6.QtWidgets import QToolButton
    from browser.window_current_page import HISTORY_MENU
    tab = open_page(window, site + "/index.html")
    for page in ("article.html", "music.html", "index.html?third"):
        tab.view.load(QUrl(f"{site}/{page}"))
        assert wait_until(lambda: tab.view.url().toString() == f"{site}/{page}" and not tab.view.page().isLoading(), 5)
    back = window.sidebar.back_btn
    assert back.popupMode() == QToolButton.ToolButtonPopupMode.DelayedPopup  # (a click still just goes back)
    menu = back.menu()
    window.fill_history_menu(menu)
    titles = [a.text() for a in menu.actions()]
    assert len(titles) == 3 and titles[0] == "Radio Tab"  # (nearest first)
    menu.actions()[2].trigger()  # the first page, three back
    assert wait_until(lambda: tab.view.url().toString() == site + "/index.html", 5)
    window.fill_history_menu(window.sidebar.forward_btn.menu(), forward=True)
    assert len(window.sidebar.forward_btn.menu().actions()) == 3
    window.fill_history_menu(menu)
    assert [a.isEnabled() for a in menu.actions()] == [False]  # (nothing back from here)
    assert HISTORY_MENU >= 10
    window.close_tab(tab)


def test_shift_return_in_the_command_bar_goes_straight_to_the_best_page(window, monkeypatch):
    from PyQt6.QtGui import QKeyEvent
    opened = []
    monkeypatch.setattr(window, "open_url", lambda url, **_: opened.append(url))
    bar = window.command_bar
    window.open_command_bar()
    bar.input.setText("qt webengine docs")
    QApplication.sendEvent(bar.input, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return,
                                                Qt.KeyboardModifier.ShiftModifier))
    assert opened == ["https://duckduckgo.com/?q=%5Cqt%20webengine%20docs"] and not bar.isVisible()


def test_a_link_preview_shows_the_picture_the_page_offers(window, site, site_root):
    from pathlib import Path
    from PyQt6.QtGui import QColor, QImage
    from browser.browse import PageReader
    from browser.content import PREVIEW_IMAGE_HEIGHT
    picture = QImage(800, 420, QImage.Format.Format_RGB32)
    picture.fill(QColor("#3366ff"))
    picture.save(str(Path(site_root) / "preview.png"))
    (Path(site_root) / "og.html").write_text('<html><head><title>With a picture</title>'
                                            '<meta property="og:image" content="preview.png"></head>'
                                            '<body><p>' + "Words. " * 200 + '</p></body></html>')
    found = []
    reader = PageReader(window.profile, f"{site}/og.html", window, timeout_ms=8000, enough_chars=200)
    reader.done.connect(lambda title, text: found.append((title, reader.image)))
    assert wait_until(lambda: found, 10)
    assert found[0] == ("With a picture", f"{site}/preview.png")  # (made absolute)
    card = window.content.preview_card
    card.show_for(f"{site}/og.html")
    card.set_image(found[0][1])
    assert wait_until(lambda: card.image.isVisible(), 5)
    pixmap = card.image.pixmap()
    assert pixmap.height() <= PREVIEW_IMAGE_HEIGHT and pixmap.width() > 300
    assert card.height() > pixmap.height()  # (the card grew to hold it)
    # Not a picture (or not a web address): no picture, no fuss
    card.set_image(f"{site}/og.html")
    pause(1.0)
    assert not card.image.isVisible()
    card.set_image("file:///etc/hosts")
    assert not card.image.isVisible()
    card.dismiss()


def test_a_slow_page_gets_a_sweeping_highlight_on_its_loading_bar(window, monkeypatch):
    from browser import content, motion
    monkeypatch.setattr(motion, "reduced", lambda: False)
    frame = window.content
    frame._slow.setInterval(100)  # (2.5 s in real life)
    frame.set_progress(10)
    assert frame.progress.isVisible() and not frame.shimmer.isVisible()
    assert wait_until(lambda: frame.shimmer.isVisible(), 2)
    first = frame.shimmer.x()
    pause(0.3)
    assert frame.shimmer.x() != first  # (it moves)
    frame.set_progress(60)
    assert frame.shimmer.isVisible()
    frame.set_progress(100)
    assert not frame.shimmer.isVisible() and not frame.progress.isVisible() and frame._sweep is None
    # A quick page never shows it
    frame.set_progress(20)
    frame.set_progress(100)
    pause(0.3)
    assert not frame.shimmer.isVisible()
    frame._slow.setInterval(content.SLOW_LOAD_MS)


def test_dragging_the_theme_intensity_keeps_up_and_cancel_wins(window):
    from browser.theme_editor import DRAG_MS, ThemeEditor
    space = window.store.active_space
    before = dict(space.theme)
    applied = []
    real = window.apply_theme
    window.apply_theme = lambda: (applied.append(space.theme.get("intensity")), real())
    try:
        editor = ThemeEditor(window, space)
        applied.clear()
        for value in range(10, 60):  # (a drag: many values, much faster than the window restyles)
            editor.intensity.setValue(value)
        assert applied == []  # (none yet: the latest comes in a moment)
        pause(DRAG_MS * 3 / 1000)
        assert applied == [0.59]  # (once, and the latest)
        editor.intensity.setValue(70)
        editor.intensity.sliderReleased.emit()  # letting go: where it ended, at once
        assert applied[-1] == 0.7
        assert not editor.amount.isEnabled()
        editor.texture.setCurrentIndex(editor.texture.findData("dots"))
        assert editor.amount.isEnabled() and window.theme.texture == "dots" and space.theme["texture"] == "dots"
        editor.intensity.setValue(80)
        editor.reject()  # Cancel straight after: the old theme, not the last bit of dragging
        pause(DRAG_MS * 3 / 1000)
        assert space.theme == before
    finally:
        window.apply_theme = real
        window.apply_theme()


def test_a_space_swipe_turns_the_colors_over_past_halfway_and_catches_up_smoothly(window):
    from browser.gestures import CATCH_UP_RATE
    from browser.space_slide import _smooth
    # The window looks like the Space you're leaving until past halfway, and the next one's by the end
    assert _smooth(0.0) == _smooth(0.39) == 0.0 and _smooth(0.55) > 0 and _smooth(0.71) == 1.0
    store = window.store
    if len(store.spaces) < 2:
        store.add_space("Two", "#22aa66")
    swipe = window.feature("gestures").space_swipe
    first = store.active_space
    swipe.state, swipe.dx = "deciding", 0.0
    swipe._begin(1)
    try:
        slide = swipe.slide
        swipe.dx = -30  # (the fingers already 30 points along as the swipe begins: the trackpad's first events)
        swipe._follow()
        assert slide.travel == 0  # no leap…
        swipe._chase.stop()
        steps = []
        for _ in range(20):  # (a frame at a time, by hand: a busy test machine can skip some between two looks)
            swipe._catch_up()
            steps.append(slide.travel)
        assert steps[-1] == 30  # …it follows over a few frames
        assert all(b - a <= 30 * CATCH_UP_RATE for a, b in zip([0] + steps, steps))  # (in steps, never one leap)
    finally:
        swipe.dx = 0
        swipe._release()
        assert wait_until(lambda: swipe.slide is None, 3)
        swipe.state = "idle"
        if store.active_space is not first:
            window.switch_space(first)
        pause(0.5)


def test_fingers_down_again_catch_a_swipe_still_settling(window):
    # (a new swipe used to finish the last one at once: springing back, it snapped to the start, then began again)
    store = window.store
    while len(store.spaces) < 2:
        store.add_space(f"Extra {len(store.spaces)}", "#22aa66")
    first = store.active_space
    swipe = window.feature("gestures").space_swipe
    _sidebar_swipe(window, 6, -12)  # (not far enough: it springs back)
    slide = swipe.slide
    assert slide is not None and swipe.state == "settling"
    pause(0.05)
    caught_at = slide.travel
    assert caught_at > 1
    _sidebar_swipe(window, 1, 0, end=False)  # fingers down again
    assert swipe.slide is slide and swipe.state == "mine" and abs(slide.travel - caught_at) < 2  # held where it was
    _sidebar_swipe(window, 4, -12, begin=False)  # …and carried on from there
    assert wait_until(lambda: swipe.slide is None, 3)
    assert wait_until(lambda: not [c for c in window.findChildren(type(slide)) if c.isVisible()], 2)
    if store.active_space is not first:
        window.switch_space(first)
        pause(0.6)


def test_switching_spaces_holds_the_old_page_till_the_new_one_draws(window, site):
    # (the new Space's page, out of sight till then, showed black for a moment before it drew, then cut in)
    from browser.content import PageVeil, VEIL_FADE_MS, VEIL_MAX_MS
    store = window.store
    while len(store.spaces) < 2:
        store.add_space(f"Extra {len(store.spaces)}", "#22aa66")
    first, second = store.spaces[0], store.spaces[1]
    here = open_page(window, f"{site}/index.html")
    window.switch_space(second)
    pause(0.6)
    there = open_page(window, f"{site}/links.html")
    window.switch_space(first)
    assert wait_until(lambda: window.current_tab is here, 3)
    veils = window.content.findChildren(PageVeil)
    assert veils and veils[0].geometry() == window.content.stack.geometry()  # the page just left, over the page area
    assert there.id in window.thumbnails  # (and its thumbnail, from the same picture)
    assert wait_until(lambda: not [v for v in window.content.findChildren(PageVeil) if v.isVisible()],
                      (VEIL_MAX_MS + VEIL_FADE_MS) / 1000 + 1)  # …faded once the new page drew
    # To a Space with no tab open: the page fades into its start view, at once (there's nothing to wait for)
    from PyQt6 import sip
    from browser.space_slide import SpaceSlide
    window.close_tab(there)
    window.switch_space(first)
    assert wait_until(lambda: window.current_tab is here, 3)
    pause(0.8)
    window.switch_space(second)
    assert wait_until(lambda: window.content.blank, 3)
    veil = window.content.findChildren(PageVeil)
    assert veil and wait_until(lambda: not veil[0].isVisible() if not sip.isdeleted(veil[0]) else True,
                                (VEIL_FADE_MS + 300) / 1000 + 0.5)
    # From there, to a page: the slide's cover (over the start view too) stays till the page has drawn
    pause(0.8)
    lifted = []
    real_lift = SpaceSlide.lift
    SpaceSlide.lift = lambda self: (lifted.append(getattr(self, "_waited", False)), real_lift(self))
    try:
        window.switch_space(first)
        assert wait_until(lambda: window.current_tab is here, 3)
        assert wait_until(lambda: not [c for c in window.findChildren(SpaceSlide) if c.isVisible()],
                          (VEIL_MAX_MS + VEIL_FADE_MS) / 1000 + 1)
    finally:
        SpaceSlide.lift = real_lift
    assert lifted[:1] == [False] and True in lifted  # (asked to lift as it landed, it waited, then lifted)


def test_a_swipe_not_far_enough_springs_back_smoothly(window):
    # (it went back on an ease-out, which starts at its fastest: let go with the fingers at rest, it jerked)
    from browser.gestures import spring_back
    from browser.space_slide import SpaceSlide
    store = window.store
    while len(store.spaces) < 2:
        store.add_space(f"Extra {len(store.spaces)}", "#22aa66")
    pause(0.3)
    for speed in (0.0, 0.3, -0.5):  # (at rest, still drifting on, already heading back)
        slide = SpaceSlide(window, 1)
        slide.set_travel(90)
        done = []
        animation = spring_back(slide, 0.0, speed, lambda: done.append(True))
        animation.pause()

        def at(ms):  # (where it is, ms in: the animation stepped by hand, a frame at a time)
            animation.setCurrentTime(ms)
            return slide.travel
        path = [at(ms) for ms in range(0, animation.duration(), 16)] + [at(animation.duration())]
        moves = [b - a for a, b in zip(path, path[1:])]
        # (it starts at the fingers' speed: the old ease-out leapt about 22 points in its first frame from rest)
        assert abs(moves[0]) < abs(speed) * 16 + 5, (speed, moves[:3])
        assert all(abs(b - a) < 10 for a, b in zip(moves, moves[1:])), (speed, moves)  # (no jerk on the way)
        assert min(path) > -0.5 and abs(path[-1]) < 0.5  # (back where it was, never past it)
        animation.resume()
        assert wait_until(lambda: done, 2) and slide.travel == 0.0
        slide.hide()
        slide.deleteLater()


def test_the_address_slides_across_rounded_not_as_a_box(window):
    # (grab() filled the pill's whole rectangle with its color: during a switch it slid across as a box)
    from browser.space_slide import capture, cover_layout
    pause(0.3)
    regions, _mask = cover_layout(window)
    _backdrop, parts = capture(window, regions)
    pill = parts[0][0].toImage()
    assert pill.pixelColor(1, 1).alpha() == 0  # (outside its rounded corner: nothing)
    assert pill.pixelColor(pill.width() // 2, pill.height() // 2).alpha() > 0


def test_the_tabs_dont_dim_as_a_space_switchs_cover_fades(window, site):
    # (faded piece by piece, the cover's picture of the window round the tabs half hid the real tabs under it:
    # they dimmed for a moment at the end of every switch, then snapped back)
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QPainter, QPixmap, QRegion
    from PyQt6.QtWidgets import QWidget
    from browser.models import TODAY, Tab
    from browser.space_slide import SpaceSlide
    store = window.store
    while len(store.spaces) < 2:
        store.add_space(f"Extra {len(store.spaces)}", "#22aa66")
    first, second = store.spaces[0], store.spaces[1]
    for i in range(3):
        store.add_tab(Tab(f"{site}/index.html?{i}", f"Tab number {i}"), TODAY, second)
    window.switch_space(first)
    pause(0.8)
    landed = []
    lift = SpaceSlide.lift
    SpaceSlide.lift = lambda self: landed.append(self)  # (held where it lands, just before it fades)
    try:
        window.switch_space(second)
        assert wait_until(lambda: landed, 3)
    finally:
        SpaceSlide.lift = lift
    slide = landed[0]
    pause(0.3)
    slide.hide()
    real = window.grab()
    slide.show()
    ratio = real.devicePixelRatio()
    row = window.sidebar.today.rows[0]
    top = row.mapTo(window, QPoint(0, 0))

    def brightest(opacity=None):  # (the brightest point of the first tab's row: its title)
        picture = QPixmap(real)
        if opacity is not None:
            slide.opacity = opacity
            cover = QPixmap(real.size())
            cover.setDevicePixelRatio(ratio)
            cover.fill(Qt.GlobalColor.transparent)
            slide.render(cover, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawChildren)
            p = QPainter(picture)
            p.drawPixmap(0, 0, cover)
            p.end()
        image = picture.toImage()
        return max(image.pixelColor(int(x * ratio), int(y * ratio)).value()
                   for x in range(top.x(), top.x() + row.width()) for y in range(top.y(), top.y() + row.height(), 2))
    seen = [brightest()] + [brightest(o) for o in (1.0, 0.5, 0.2)]
    assert max(seen) - min(seen) < 20, seen
    lift(slide)
    assert wait_until(lambda: out_of_sight(slide), 2)


def test_the_spaces_either_side_are_pictured_ahead_so_a_slide_starts_at_once(window, site):
    from PyQt6.QtGui import QImage
    from browser import space_slide
    from browser.space_slide import SpaceSlide, capture, cover_layout, space_pictures
    store = window.store
    while len(store.spaces) < 3:
        store.add_space(f"Extra {len(store.spaces)}", "#22aa66")
    first, second, third = store.spaces[0], store.spaces[1], store.spaces[2]
    window.switch_space(first)
    pause(0.8)
    pictures = space_pictures(window)
    pictures.kept.clear()
    store.settings[space_slide.PREPARE] = True
    try:
        assert wait_until(pictures._quiet, 10)  # (it waits its turn on a busy computer)
        pictures.prepare()  # (both at once, while nothing's happening)
        store.settings[space_slide.PREPARE] = False  # (none made again meanwhile, while the test looks at these)
        assert set(pictures.kept) == {second.id, store.spaces[-1].id}  # the two either side, and only them
        assert store.active_space is first and window.styleSheet()  # (made unseen: still in the first)
        made = pictures.get(second)
        # The same as the real thing
        regions, _mask = cover_layout(window)
        window._set_active_space(second)
        pause(0.5)
        real = capture(window, regions)
        window._set_active_space(first)
        pause(0.5)

        def close(a, b):
            a, b = a.toImage().convertToFormat(QImage.Format.Format_RGB32), b.toImage().convertToFormat(QImage.Format.Format_RGB32)
            if a.size() != b.size():
                return False
            step = max(1, a.width() // 40)
            samples = [(x, y) for x in range(0, a.width(), step) for y in range(0, a.height(), step)]
            same = sum(1 for x, y in samples if abs(a.pixelColor(x, y).value() - b.pixelColor(x, y).value()) < 24)
            return same / len(samples) > 0.9
        assert all(close(m[1], r[1]) for m, r in zip(made[0], real[0]))  # (the colors round the page)
        assert all(close(m[0], r[0]) for m, r in zip(made[1], real[1]))  # (its tabs and address)
        # A slide to it starts at once: you're in it (a tab opened now goes there), its colors wait until it lands
        colors = window.theme
        window.switch_space(second)
        slide = [c for c in window.findChildren(SpaceSlide) if c.isVisible()][0]
        assert slide.after is made and store.active_space is second and window.theme is colors
        assert wait_until(lambda: window.theme is not colors, 2)
        assert wait_until(lambda: not [c for c in window.findChildren(SpaceSlide) if c.isVisible()], 2)
        # Tabs changing: the pictures are made again soon, and still used till then (thrown away, the next swipe
        # switched Spaces mid-slide, and dropped frames)
        kept = dict(pictures.kept)
        store._changed()
        assert pictures.kept == kept and pictures.stale == set(kept)
        store.settings[space_slide.PREPARE] = True
        pictures.prepare()
        pictures.prepare()
        assert not pictures.stale and all(pictures.kept[k][1] is not kept[k][1] for k in pictures.kept if k in kept)
    finally:
        store.settings[space_slide.PREPARE] = False
        pictures.kept.clear()
        window.switch_space(first)
        pause(0.6)


def test_older_pages_kept_for_swiping_back_are_compressed(window):
    from PyQt6.QtGui import QColor, QPixmap
    from browser.gestures import Snapshots
    shots = Snapshots()
    shots._sharp = 2
    pictures, view = [], object()
    key = lambda n: shots.key(view, n, f"u{n}")  # noqa: E731
    for n in range(5):
        pm = QPixmap(1200, 800)
        pm.setDevicePixelRatio(2.0)
        pm.fill(QColor(40 * n, 100, 160))
        pictures.append(pm)
        shots._shots[key(n)] = pm
        shots._squeeze()
    assert wait_until(lambda: not shots._pending, 5)
    kinds = [type(shots._shots[key(n)]).__name__ for n in range(5)]
    assert kinds == ["tuple", "tuple", "tuple", "QPixmap", "QPixmap"]  # (the newest two as they are)
    assert all(len(shots._shots[key(n)][0]) < 1200 * 800 * 4 / 20 for n in range(3))
    back = shots.get(view, 0, "u0")  # opened again, the same picture
    assert back.size() == pictures[0].size() and back.devicePixelRatio() == 2.0
    assert abs(back.toImage().pixelColor(600, 400).green() - 100) < 8


def test_release_notes_open_from_whats_new_and_remember_what_you_looked_at(window, monkeypatch):
    import subprocess
    from browser import native, release_notes
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built (python tools/build_native.py)")
    store = window.store
    store.settings.pop(release_notes.SEEN, None)
    store.settings[release_notes.BEFORE] = "26.1.8.1"
    window.show_whats_new()
    glance = window._whats_new
    glance.page.press("details")
    assert wait_until(lambda: getattr(window, "_release_notes", None) is not None and window._release_notes.isVisible(), 3)
    assert wait_until(lambda: not glance.isVisible(), 3)
    notes = window._release_notes
    window.show_release_notes()
    assert window._release_notes is notes  # (one window)
    state = notes.page.state()
    newest = state["releases"][0]
    assert state["updated"] == "Updated from 26.1.8.1" and all(a["unseen"] for a in newest["areas"])
    first = newest["areas"][0]["name"]
    assert wait_until(lambda: first in release_notes.seen(store.settings, newest["version"]), 3)  # (shown: looked at)
    sidebar = next(a for a in next(r for r in state["releases"] if r["version"] == "26.1.9.0")["areas"]
                   if a["name"] == "Sidebar")
    assert [g["title"] for g in sidebar["groups"]] == ["New", "Changed", "Fixed"]
    if shots := os.environ.get("NATIVE_SHOTS"):
        pause(0.8)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(notes.page.window_number()), f"{shots}/release_notes.png"])
    opened = []
    monkeypatch.setattr(window, "open_settings", opened.append)
    notes._act("settings", {"page": "tabs"})
    assert opened == ["tabs"]
    notes.page.press("close")
    assert wait_until(lambda: not notes.isVisible(), 3)
    assert not notes.state()["releases"][0]["areas"][0]["unseen"]  # (its dot stays gone)


def test_release_notes_in_qt(window, monkeypatch):
    from browser import release_notes
    monkeypatch.setattr(release_notes, "NOTES", "# 9.2\n\n## Sidebar\n+ One.\n\n## Tabs\n~ Two.\n\n## General\n! Three.\n"
                        "\n# 9.1\n\n## Tabs\n+ Four.\n")
    window.store.settings.pop(release_notes.SEEN, None)
    page = release_notes.ReleaseNotes(window)
    try:
        assert page.list.count() == 4 and page.list.item(3).text() == "Tabs  ·  9.1"
        page.list.setCurrentRow(1)
        assert page.list.item(1).text() in page.text.toPlainText() and not page.list.item(1).font().bold()
        assert page.list.item(2).font().bold()  # (not looked at yet)
    finally:
        page.deleteLater()


def test_whats_new_and_the_update_window_open_natively_where_built(window, monkeypatch):
    import subprocess
    from PyQt6 import sip
    from browser import native, whats_new
    from browser.update_window import SKIP_SETTING, NativeUpdateWindow
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built (python tools/build_native.py)")
    shots = os.environ.get("NATIVE_SHOTS")

    window.show_whats_new()
    page = window._whats_new
    assert isinstance(page, whats_new.NativeWhatsNew) and page.isVisible()
    state = page.page.state()
    first = next(line[3:].strip() for line in whats_new.NOTES.splitlines() if line.startswith("## "))
    assert state["page"] == "whats_new" and state["sections"][0]["heading"] == first  # ("This week", or "Lately")
    assert state["dark"] == window.theme.dark and state["accent"] == window.theme.accent.name()
    assert state["sections"][0]["lines"]
    if shots:
        pause(0.4)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(page.page.window_number()), f"{shots}/whats_new.png"])
    page.page.press("close")  # (Close, from SwiftUI back through Python)
    assert wait_until(lambda: not page.isVisible(), 3)

    updater = window.feature("self_update").updater
    found = {"state": "available", "build": 202611011200, "version": "Eclipse 2026.11.1", "size": 168_000_000,
             "notes": "### This week\n- Better tabs\n- Passwords fill faster"}
    asked = []
    monkeypatch.setattr(updater, "update_and_restart", lambda found=None: asked.append(found or 1))
    updater._manual = False
    updater._offer(found)
    offer = updater.window
    assert isinstance(offer, NativeUpdateWindow) and offer.isVisible()
    state = offer.page.state()
    assert state["can_skip"] and state["can_wait"] and "Eclipse 2026.11.1 · 168 MB." in state["about"]

    def shot(name):
        if shots:
            pause(0.4)
            subprocess.run(["screencapture", "-x", "-o", "-l", str(offer.page.window_number()), f"{shots}/{name}.png"])
    shot("update_offered")
    assert [line["text"] for line in state["sections"][0]["lines"]] == ["Better tabs", "Passwords fill faster"]
    offer.page.press("update")
    assert asked == [found] and offer.page.state()["busy"]
    updater._set_status({**found, "state": "downloading", "percent": 40})
    assert offer.page.state()["progress"] == 40 and "40%" in offer.page.state()["status"]
    if shots:
        pause(0.4)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(offer.page.window_number()), f"{shots}/update.png"])
    updater._set_status({**found, "state": "downloading", "percent": 40, "on_quit": True, "paused": True, "can_pause": True,
                         "title": "Paused", "detail": "67 of 168 MB"})
    state = offer.page.state()
    assert state["can_pause"] and state["pause_label"] == "Resume" and not state["can_wait"]
    shot("update_paused")
    updater._set_status({**found, "state": "ready"})
    state = offer.page.state()
    assert not state["can_wait"] and not state["can_cancel"] and state["can_skip"]
    shot("update_ready")
    updater._set_status({"state": "failed", "reason": "The download didn't finish."})
    state = offer.page.state()
    assert not state["busy"] and state["go_label"] == "Try Again" and state["progress"] is None
    # Cancel Download, from SwiftUI: only while there's one
    canceled = []
    monkeypatch.setattr(updater, "cancel", lambda: canceled.append(1))
    updater._set_status({**found, "state": "downloading", "percent": 40, "title": "Downloading… 40%", "detail": "slow"})
    assert offer.page.state()["can_cancel"] and "slow" in offer.page.state()["status"]
    offer.page.press("cancel")
    assert wait_until(lambda: canceled, 3)
    updater._set_status({**found, "state": "available", "canceled": True})
    assert not offer.page.state()["can_cancel"] and not offer.page.state()["busy"]
    offer.page.press("skip")
    assert window.store.settings[SKIP_SETTING] == 202611011200
    assert wait_until(lambda: not offer.isVisible(), 3)
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)  # (the tests run no event loop of their own)
    assert sip.isdeleted(offer)  # (closed, and let go of)
    updater._offer(found)
    assert updater.window is offer  # (skipped: not offered again by itself)
    updater._set_status({"state": "idle"})


def test_settings_open_natively_and_drive_their_qt_pages(window, monkeypatch):
    import json
    import subprocess
    from browser import macos, native, settings_native
    monkeypatch.setattr(macos, "default_browser", lambda: "com.apple.safari")  # (whatever this Mac's really is)
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built (python tools/build_native.py)")
    shots = os.environ.get("NATIVE_SHOTS")
    window.store.settings["download_rules"] = [  # (a rule's row: its menu, text, folder button and Remove, natively)
        {"when": "site", "value": "github.com", "folder": os.path.expanduser("~/Code")}]
    window.open_settings("tabs")
    settings = window._settings
    assert isinstance(settings, settings_native.NativeSettings) and settings.isVisible()
    state = settings.page.state()
    assert state["selected"] == "tabs" and not settings.qt.isVisible()  # (its Qt pages, never shown)
    pages = {p["key"]: p for p in state["pages"]}
    assert {"general", "tabs", "privacy", "passwords", "shortcuts"} <= set(pages)
    # A search left typed: opening Settings to a page (or picking one) shows that page, not the results over it
    settings.page.update({"search": "pass"})
    pause(0.5)
    assert wait_until(lambda: settings.page.state().get("search") == "pass", 2)
    window.open_settings("privacy")
    assert wait_until(lambda: settings.page.state().get("search") == ""
                      and settings.page.state()["selected"] == "privacy", 3)
    # Opened again to the page it's already on: the search goes too (nothing changed for it to notice)
    settings.page.update({"search": "pass"})
    assert wait_until(lambda: settings.page.state().get("search") == "pass", 2)
    window.open_settings("privacy")
    assert wait_until(lambda: settings.page.state().get("search") == "", 3)

    def rows(page):
        found = []
        for item in pages[page]["items"]:
            found += item["items"] if item["kind"] == "card" else [item]
        return {r["title"]: r for r in found if r["kind"] == "row"}

    peek = rows("tabs")["Peek"]["control"]  # a switch: flipped natively, the Qt checkbox's own handler runs
    was = window.store.settings.get("peek_enabled", True)
    assert peek["type"] == "toggle" and peek["checked"] == was
    settings._act("toggle", {"id": peek["id"], "value": not was})
    assert window.store.settings.get("peek_enabled", True) == (not was)
    settings.refresh()
    pages = {p["key"]: p for p in settings.page.state()["pages"]}
    assert rows("tabs")["Peek"]["control"]["checked"] == (not was)  # (read again, and sent over)
    settings._act("toggle", {"id": rows("tabs")["Peek"]["control"]["id"], "value": was})

    rule = json.dumps(pages["downloads"])
    assert all(f'"{text}"' in rule for text in ("Files from", "github.com", "Code", "Remove", "go to")), rule[:2000]
    assert '"picture"' not in rule  # (every part of it a real control: none drawn as a picture)
    engine = rows("general")["Search engine"]["control"]  # a menu
    assert engine["type"] == "menu" and "DuckDuckGo" in engine["options"]
    settings._act("choose", {"id": engine["id"], "value": engine["options"].index("DuckDuckGo")})
    assert window.store.settings["search_engine"] == "duckduckgo"
    settings._act("choose", {"id": engine["id"], "value": engine["index"]})

    card = next(i for i in pages["general"]["items"] if i["kind"] == "card"
                and any(r.get("title") == "App icon" for r in i["items"]))
    icons = card["items"][[r.get("title") for r in card["items"]].index("App icon") + 1]["control"]
    # (the icon grid under it: pictures to pick from, the chosen one ringed)
    assert icons["type"] == "group" and icons["axis"] == "grid"
    assert sum(i["checked"] for i in icons["items"]) == 1 and all(i["type"] == "icon" and i["png"] for i in icons["items"])
    default = rows("general")["Default browser"]  # (its status, added under its title after it was made)
    assert default["description"] and default["control"]["text"] == "Make Default"
    new_tab = rows("shortcuts")["New Tab"]["control"]  # a shortcut, typed natively, given to the menu item
    assert new_tab["type"] == "keys"
    assert settings_native.mac_keys({"key": "t", "cmd": True, "shift": True}) == "Ctrl+Shift+T"
    assert settings_native.mac_keys({"key": "t"}) is None and settings_native.mac_keys({"key": "F5"}) == "F5"
    assert settings_native.mac_keys({"key": "left", "alt": True, "ctrl": True}) == "Meta+Alt+Left"
    settings._act("keys", {"id": new_tab["id"], "key": "y", "cmd": True, "alt": True, "ctrl": True})
    assert window.store.settings["shortcuts"] and "Meta+Ctrl+Alt+Y" in json.dumps(window.store.settings["shortcuts"])
    settings._act("keys", {"id": new_tab["id"], "key": "forwarddelete"})  # (⌦ on its own: no shortcut, as in Qt's)
    assert "Meta+Ctrl+Alt+Y" not in json.dumps(window.store.settings["shortcuts"])
    settings.qt._reset_shortcuts([k for k in window.store.settings["shortcuts"]])
    search = next(i["control"] for i in pages["shortcuts"]["items"]
                  if i["kind"] == "control" and i["control"]["type"] == "text")
    assert search["type"] == "text" and search["placeholder"] == "Search shortcuts…"
    settings._act("text", {"id": search["id"], "value": "reopen", "finished": False})  # (filters as it's typed)
    settings.refresh()
    pages = {p["key"]: p for p in settings.page.state()["pages"]}
    assert set(rows("shortcuts")) == {"Reopen Closed Tab"}
    settings._act("text", {"id": search["id"], "value": "", "finished": True})

    settings._act("select", {"key": "privacy"})
    assert settings.current_key() == "privacy"
    if shots:
        for mode in ("light", "dark"):
            space = window.store.active_space
            space.theme = {**space.theme, "mode": mode}
            window.apply_theme()
            for key in [p["key"] for p in settings.page.state()["pages"] if p["key"] != "card"]:
                window.open_settings(key)
                pause(0.6)
                subprocess.run(["screencapture", "-x", "-o", "-l", str(settings.page.window_number()),
                                f"{shots}/settings_{mode}_{key}.png"])
    assert json.dumps(settings.describe())  # (all of it can be sent)
    tabs = len(list(window.store.all_tabs()))
    assert settings.page.key("w")  # ⌘W closes Settings, not a tab (the menu bar is the browser's)
    assert wait_until(lambda: not settings.isVisible(), 3)
    assert len(list(window.store.all_tabs())) == tabs


def test_the_library_and_downloads_open_natively(window, site, monkeypatch):
    import subprocess
    import time as clock
    from browser import downloads, native
    from browser.downloads_native import NativeDownloads
    from browser.library_native import NativeLibrary
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built (python tools/build_native.py)")
    shots = os.environ.get("NATIVE_SHOTS")
    now = clock.time()
    import datetime
    yesterday = datetime.datetime.combine(datetime.date.today() - datetime.timedelta(days=1), datetime.time(12))
    window.store.history = [{"url": f"{site}/index.html", "title": "Index Page", "ts": now},  # (yesterday at noon:
                            {"url": f"{site}/links.html", "title": "Links Page", "ts": yesterday.timestamp()}]  # any hour)
    window.open_library()
    library = window._library
    assert isinstance(library, NativeLibrary) and library.isVisible()
    state = library.page.state()
    assert [e["title"] for e in state["entries"]] == ["Index Page", "Links Page"]
    assert [e["day"] for e in state["entries"]] == ["Today", "Yesterday"] and state["can_clear"]
    assert all(state["icons"][e["icon"]] for e in state["entries"])  # (each site's icon, as a picture)
    library._act("search", {"value": "links"})  # searched: just what matches
    assert [e["title"] for e in library.page.state()["entries"]] == ["Links Page"]
    library._act("open", {"id": library.page.state()["entries"][0]["id"]})  # opened: a tab for it
    assert wait_until(lambda: window.current_tab is not None and window.current_tab.url.endswith("links.html"), 5)
    library._act("search", {"value": ""})
    index_id = next(e["id"] for e in library.page.state()["entries"] if e["title"] == "Index Page")
    # A page loads while its row's menu is open: a new entry at the top, and Remove still takes the row you chose
    window.store.history.insert(0, {"url": f"{site}/img.html", "title": "Image Page", "ts": clock.time() + 1})
    library.refresh()
    library._act("remove", {"id": index_id})  # removed from history
    assert [h["title"] for h in window.store.history] == ["Image Page", "Links Page"]
    library._act("section", {"key": "notes"})
    assert library.page.state()["entries"] == [] and "notes" in library.page.state()["empty"].lower()
    if shots:
        library._act("section", {"key": "history"})
        pause(0.5)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(library.page.window_number()), f"{shots}/library.png"])
    assert library.page.key("w") and wait_until(lambda: not library.isVisible(), 3)

    window.show_downloads()
    view = window._native_downloads
    assert isinstance(view, NativeDownloads) and view.isVisible()
    item = downloads.DownloadItem("talk.mp4", "ph.film-strip")  # a download coming in, as a page's would
    window.downloads_window.add(item)
    item.fraction, item.status = 0.4, "12.0 MB of 30.0 MB"
    item.changed.emit()
    view.refresh()
    shown = view.page.state()["items"]
    assert len(shown) == 1 and shown[0]["fraction"] == 0.4 and shown[0]["symbol"] == "film"
    assert shown[0]["status"] == "12.0 MB of 30.0 MB" and shown[0]["state"] == "running"
    view.qt.info = {"title": "A Talk", "playlist": False, "count": 1, "uploader": "Someone", "duration": 600,
                    "subtitles": ["en"], "has_video": True, "heights": [720, 1080], "url": f"{site}/video.html"}
    view.qt._show_options(view.qt.info)  # what yt-dlp found at a link: how to save it
    view.refresh()
    options = view.page.state()["options"]
    assert options["title"] == "A Talk" and options["video"] and "1080p" in " ".join(options["qualities"])
    view._act("kind", {"value": "audio"})
    assert view.page.state()["options"]["video"] is False and view.qt.audio_btn.isChecked()
    if shots:
        pause(0.5)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(view.page.window_number()), f"{shots}/downloads.png"])
    item.state, item.status = "done", "Done"
    item.changed.emit()
    view._act("remove", {"id": shown[0]["id"]})  # finished, then taken off the list (by its row)
    assert view.page.state()["items"] == [] and item not in view.qt.items
    # Downloads from before, under Earlier: searched, their page opened, downloaded again, forgotten
    folder = window.download_history.path.parent
    for name in ("Lease Agreement.pdf", "beach.jpg"):
        (folder / name).write_bytes(b"x")
        window.download_history.record(str(folder / name), f"{site}/{name}", f"{site}/index.html")
    assert wait_until(lambda: [p["title"] for p in view.page.state()["past"]] == ["beach.jpg", "Lease Agreement.pdf"], 3)
    view._act("search", {"value": "lease"})
    past = view.page.state()["past"]
    assert [p["title"] for p in past] == ["Lease Agreement.pdf"] and view.page.state()["query"] == "lease"
    assert past[0]["from_page"] and past[0]["can_again"] and past[0]["symbol"] == "doc.text" and past[0]["path"]
    assert past[0]["always"] == "127.0.0.1"  # (Always Save Files from 127.0.0.1 Here)
    rules_before = list(window.store.settings.get("download_rules", []))
    view._act("always", {"id": past[0]["id"]})
    assert window.store.settings["download_rules"][0] == {"when": "site", "value": "127.0.0.1", "folder": str(folder)}
    window.store.settings["download_rules"] = rules_before
    opened, again = [], []
    monkeypatch.setattr(window, "open_url", lambda url, *a, **k: opened.append(url))
    monkeypatch.setattr(window, "download_again", lambda url, page="", video=False: again.append(url))
    view._act("open_page", {"id": past[0]["id"]})
    view._act("again", {"id": past[0]["id"]})
    assert opened == [f"{site}/index.html"] and again == [f"{site}/Lease Agreement.pdf"]
    view._act("remove", {"id": past[0]["id"]})  # (forgotten: the file stays)
    assert view.page.state()["past"] == [] and (folder / "Lease Agreement.pdf").is_file()
    view._act("search", {"value": ""})
    assert [p["title"] for p in view.page.state()["past"]] == ["beach.jpg"]
    if shots:
        pause(0.5)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(view.page.window_number()),
                        f"{shots}/downloads-earlier.png"])
    assert view.page.key("w") and wait_until(lambda: not view.isVisible(), 3)


def test_space_rules_a_recipe_and_a_boost_are_native_forms(window, site, monkeypatch):
    import subprocess
    from browser import native
    from browser.forms import NativeForm
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built (python tools/build_native.py)")
    shots = os.environ.get("NATIVE_SHOTS")
    reloads = []
    monkeypatch.setattr(window, "reload", lambda: reloads.append(1))

    # Space Rules: what's set shows, and Save keeps what's filled in
    rules = window.feature("space_rules")
    work = window.store.spaces[1]
    rules.rules()[work.id] = {"days": [0, 1], "start": "08:00", "end": "12:00", "blocked": ["x.com"]}
    form = rules.edit(work)
    assert isinstance(form, NativeForm) and form.is_open()
    fields = {f["id"]: f for s in form.page.state()["sections"] for f in s["fields"] if f.get("id")}
    assert fields["days"]["value"] == [0, 1] and fields["blocked"]["value"] == "x.com"
    if shots:
        pause(0.5)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(form.page.window_number()), f"{shots}/space_rules.png"])
    form.fill({"days": [2, 3], "start": "10:00", "blocked": "news.example.com\nx.com"}, press="save")
    assert wait_until(lambda: not form.is_open(), 3)
    assert rules.rule(work) == {"days": [2, 3], "start": "10:00", "end": "12:00",
                                "blocked": ["news.example.com", "x.com"]}
    # Closed without saving (⌘W): nothing changes
    form = rules.edit(work)
    form.fill({"blocked": ""})
    assert form.page.key("w") and wait_until(lambda: not form.is_open(), 3)
    assert rules.rule(work)["blocked"] == ["news.example.com", "x.com"]
    rules.set_rule(work, {})

    # A recipe: renamed, then deleted (its confirmation answered)
    recipes = window.feature("recipes")
    recipe = {"name": "Morning", "space": work.id, "urls": [site + "/index.html"], "split": False, "ask": ""}
    window.store.settings["recipes"] = [recipe]
    form = recipes.edit(recipe)
    assert [b["id"] for b in form.page.state()["buttons"]] == ["delete", "cancel", "save"]
    if shots:
        pause(0.5)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(form.page.window_number()), f"{shots}/recipe.png"])
    form.fill({"name": "Evening", "urls": f"{site}/index.html\n{site}/links.html", "split": True}, press="save")
    assert wait_until(lambda: not form.is_open(), 3)
    assert recipe["name"] == "Evening" and len(recipe["urls"]) == 2 and recipe["split"]
    form = recipes.edit(recipe)
    form.fill({}, press="delete")
    assert wait_until(lambda: not form.is_open(), 3) and window.store.settings["recipes"] == []

    # A Boost for the page that's open: saved (and the page reloaded), then deleted
    boosts = window.feature("boosts")
    tab = open_page(window, site + "/index.html")
    form = boosts.boost_site()
    assert [b["id"] for b in form.page.state()["buttons"]] == ["cancel", "save"]  # (a new one: nothing to delete)
    if shots:
        pause(0.5)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(form.page.window_number()), f"{shots}/boost.png"])
    form.fill({"css": "body { color: red }"}, press="save")
    assert wait_until(lambda: not form.is_open(), 3) and reloads == [1]
    saved = boosts.boosts.for_site("127.0.0.1")
    assert len(saved) == 1 and saved[0].css == "body { color: red }"
    form = boosts.boost_site(saved[0])
    assert form.page.state()["buttons"][0]["id"] == "delete"
    form.fill({}, press="delete")
    assert wait_until(lambda: not form.is_open(), 3) and boosts.boosts.for_site("127.0.0.1") == []
    window.close_tab(tab)

    # A Live Folder: something missing says so and stays open; then it's made
    live = window.feature("live_folders")
    made = []
    monkeypatch.setattr(live, "create_live_folder", lambda *a: made.append(a))
    form = live.new_live_folder({"kind": "calendar"})
    assert {f.get("id"): f for s in form.page.state()["sections"] for f in s["fields"]}["kind"]["value"] == "calendar"
    if shots:
        form.fill({"kind": "json", "json_auth": "token"})
        pause(0.5)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(form.page.window_number()), f"{shots}/live_folder.png"])
        form.fill({"kind": "calendar", "json_auth": "browser"})
    form.fill({"calendar_url": ""}, press="create")
    assert wait_until(lambda: "address" in form.page.state().get("error", ""), 3) and form.is_open() and not made
    form.fill({"kind": "feed", "feed_url": "example.com/feed", "name": "News"}, press="create")
    assert wait_until(lambda: not form.is_open(), 3)
    assert made == [({"kind": "feed", "url": "https://example.com/feed", "named": True}, "News", None)]

    # Download Settings: from the native Downloads window, a sheet on it
    saved = dict(window.store.settings.get("ytdlp", {}))
    window.show_downloads()
    view = window._native_downloads
    view._act("settings", {})
    form = next(f for f in window.findChildren(NativeForm) if f.is_open())
    assert form.page.state()["sheet_page"] == view.page.id
    if shots:
        pause(0.5)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(form.page.window_number()), f"{shots}/download_settings.png"])
    form.fill({"max_height": "720", "kind": "audio"}, press="save")
    assert wait_until(lambda: not form.is_open(), 3)
    assert window.store.settings["ytdlp"]["max_height"] == 720 and window.store.settings["ytdlp"]["kind"] == "audio"
    window.store.settings["ytdlp"] = saved
    view.close()

    # Where it can be, a sheet on the browser window (it stays behind with it), put away when closed: a second
    # one comes, not queued behind the first
    monkeypatch.setattr(native, "KEEP_BEHIND", False)
    for cancel in (False, True):  # (⌘W, then Cancel)
        form = rules.edit(work)
        frame, outer = form.page.frame(), window.frameGeometry()
        assert frame is not None and outer.left() <= frame.left() and frame.right() <= outer.right()
        assert abs(frame.center().x() - outer.center().x()) <= 2 and 0 <= frame.top() - outer.top() < 140, (frame, outer)
        form.fill({"blocked": "x.com"}, press="cancel") if cancel else form.page.key("w")
        assert wait_until(lambda: not form.is_open(), 3)
    assert rules.rule(work) == {}


def test_names_and_questions_are_macos_alerts_on_the_window(window, monkeypatch):
    from browser import native, prompts
    from browser.models import Folder, Tab
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built (python tools/build_native.py)")

    def alert():
        assert wait_until(lambda: len(prompts._open) == 1, 3)
        return next(iter(prompts._open))

    def answer(page, button, text=None):
        if text is not None:
            page.update({"text": text})
        page.press(f"button:{button}")
        assert wait_until(lambda: not page.is_open() and page not in prompts._open, 3)

    # A name: typed into the alert's field (Rename, then Cancel: nothing changes)
    space = window.store.active_space
    before = space.name
    window.rename_space(space)
    page = alert()
    state = page.state()
    assert state["title"] == "Rename Space" and state["buttons"] == ["Rename", "Cancel"]
    assert state["field"]["value"] == before
    frame, outer = page.frame(), window.frameGeometry()  # (a sheet: on the window, in its middle)
    assert frame is not None and abs(frame.center().x() - outer.center().x()) <= 2, (frame, outer)
    if shots := os.environ.get("NATIVE_SHOTS"):
        import subprocess
        pause(0.5)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(page.window_number()), f"{shots}/rename_alert.png"])
    answer(page, 1, "Not this")
    assert space.name == before
    window.rename_space(space)
    answer(alert(), 0, "Renamed Natively")
    assert space.name == "Renamed Natively"
    space.name = before
    # A question: Delete Folder asks first (Cancel keeps it; Delete deletes it)
    folder = Folder("Doomed", [Tab("https://example.com/", "Example")])
    space.pinned.append(folder)
    window.delete_folder(folder)
    page = alert()
    assert page.state()["destructive"] == 0 and page.state()["buttons"] == ["Delete", "Cancel"]
    answer(page, 1)
    assert folder in space.pinned
    window.delete_folder(folder)
    answer(alert(), 0)
    assert folder not in space.pinned
    # On a native window that hides its Qt one (Settings): a sheet on the native window
    window.open_settings("general")
    settings = window._settings
    history = list(window.store.history)
    window.store.history = [{"url": "https://example.com/", "title": "Example", "ts": 1}]
    settings.qt._clear_history()
    page = alert()
    assert page.state()["sheet_page"] == settings.page.id
    answer(page, 1)
    assert len(window.store.history) == 1
    window.store.history = history
    settings.close()
    # Two at once (a note, then a question straight after it): the second waits for the first, then is a sheet too
    asked = []
    prompts.tell(window, "Import", "From a file: 2 new.")
    prompts.confirm(window, "Import", "Move it to the Trash?", lambda: asked.append("yes"), action="Move to Trash")
    first = alert()
    assert first.state()["title"] == "Import" and len(prompts._waiting) == 1
    answer(first, 0)
    second = alert()
    assert second.state()["buttons"] == ["Move to Trash", "Cancel"] and not prompts._waiting
    answer(second, 0)
    assert asked == ["yes"]
    # Asked from a form's button: once the form's sheet is away, not Qt's box behind it
    from browser import forms
    told = []
    form = forms.open_form(window, "Recover", [forms.section({"id": "pin", "kind": "text", "label": "PIN"})],
                           [{"id": "cancel", "label": "Cancel", "role": "cancel"},
                            {"id": "ok", "label": "OK", "role": "default"}],
                           lambda *_: told.append(prompts.tell(window, "Recover", "That isn't the PIN.")))
    assert form is not None and wait_until(form.is_open, 3)
    form._action("button", {"id": "ok", "values": {}})  # (OK pressed)
    assert told == [None]  # (waiting, not shown under the form)
    page = alert()
    assert not form_open(form) and page.state()["text"] == "That isn't the PIN."
    answer(page, 0)


def form_open(form):
    from PyQt6 import sip
    return not sip.isdeleted(form) and form.is_open()


def test_the_native_sidebar_shows_and_drives_the_spaces_tabs(window, site, monkeypatch):
    import subprocess
    from browser import native, sidebar_native
    from browser.models import Folder, Tab
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs the native pages built, on macOS 14 or later")
    monkeypatch.delitem(window.store.settings, sidebar_native.SETTING, raising=False)
    assert sidebar_native.wanted(window.store)  # (on unless it's been turned off)
    monkeypatch.setitem(window.store.settings, sidebar_native.SETTING, False)
    assert not sidebar_native.wanted(window.store)
    shots = os.environ.get("NATIVE_SHOTS")
    space = window.store.active_space
    a = open_page(window, site + "/index.html")
    b = open_page(window, site + "/article.html")
    folder = Folder("Reading", [Tab(site + "/links.html", "Links Page", home_url=site + "/links.html")])
    space.pinned.append(folder)
    window.store._changed()
    window.sidebar.use_native(True)
    body = window.sidebar.native
    assert body is not None and body.container.isVisible() and not window.sidebar.scroll.isVisible()
    # Dragged tabs are offered to it (SwiftUI's view never asked for them in Qt's window: they went past it to Qt's,
    # and no row could be dropped on)
    import ctypes
    from browser import macos
    types = macos._send(ctypes.c_void_p(body.page.view()), "registeredDraggedTypes")
    registered = {ctypes.string_at(macos._send(macos._send(types, "objectAtIndex:", i, argtypes=(ctypes.c_ulong,)),
                                               "UTF8String")).decode()
                  for i in range(macos._send(types, "count", restype=ctypes.c_ulong))}
    assert {"com.trolltech.anymime.application--x-eclipse-tab",
            "com.trolltech.anymime.application--x-eclipse-tabs"} <= registered, registered
    # A Space slide's pictures (a swipe on the page, say) leave Qt's hidden list hidden: shown again, it took half
    # the sidebar under the native one
    from browser import space_slide
    space_slide.capture(window, [])
    assert not window.sidebar.scroll.isVisible() and body.container.isVisible()
    pause(0.3)
    state = body.page.state()
    assert state["current"] == space.id and [s["id"] for s in state["spaces"]] == [s.id for s in window.store.spaces]
    shown = next(s for s in state["spaces"] if s["id"] == space.id)
    assert {a.id, b.id} <= {n["id"] for n in shown["today"]}
    assert next(n for n in shown["today"] if n["id"] == a.id)["title"] == a.label
    assert next(n for n in shown["today"] if n["id"] == b.id)["selected"]
    assert any(n["kind"] == "folder" and n["name"] == "Reading" for n in shown["pinned"])
    assert all(n["icon"] for n in shown["today"])  # (each tab's icon, sent as a picture)
    if shots:
        pause(0.5)
        window.raise_()
        subprocess.run(["screencapture", "-x", "-o", "-l", str(int(_window_number(window))), f"{shots}/sidebar.png"])
    # Qt's pictures of the sidebar (the floating sidebar's slide) have the native view in them
    shot = body.page.snapshot()
    assert not shot.isNull() and shot.width() >= body.container.width()
    grabbed = window.sidebar.grab().toImage()
    middle = body.container.geometry().center()
    assert grabbed.pixelColor(middle.x(), middle.y()).alpha() > 0
    # Resting on a row (not the tab you're on): its preview, beside the sidebar at that row's height
    body._act("hover", {"id": a.id, "y": 120, "height": 34})
    assert wait_until(lambda: window.tab_preview.isVisible(), 3)
    middle = window.tab_preview.geometry().center().y()
    row_middle = body.container.mapTo(window, QPoint(0, 137)).y()
    assert abs(middle - row_middle) < 4 or window.tab_preview.geometry().top() == 8, (middle, row_middle)
    body._act("hover", {"id": ""})
    assert wait_until(lambda: not window.tab_preview.isVisible(), 3)
    # A row dragged: the page takes tabs while it's on (and stops once no button's down)
    body._act("drag", {"id": a.id})
    assert window.content.split_drop.isVisible()
    assert wait_until(lambda: not window.content.split_drop.isVisible(), 3)
    # Collapsed to icons: still the native view, drawing just the icons
    window.sidebar.set_compact(True)
    pause(0.3)
    assert body.container.isVisible() and body.page.state()["compact"]
    if shots:
        window.raise_()
        subprocess.run(["screencapture", "-x", "-o", "-l", str(int(_window_number(window))), f"{shots}/sidebar_compact.png"])
    window.sidebar.set_compact(False)
    # Clicked: that tab; ⌘-clicked: marked
    body._act("activate", {"id": a.id})
    assert window.current_tab is a
    body._act("activate", {"id": b.id, "mark": "add"})
    assert {t.id for t in window.sidebar.marked} == {a.id, b.id}
    assert wait_until(lambda: set(body.page.state()["marked"]) == {a.id, b.id}, 3)  # (a drag of one takes both)
    # Both highlighted, one under the other: a gap between the two, not one block (read down a column clear of text)
    pause(0.4)

    def highlights():
        image = body.page.snapshot().toImage()
        scale = image.width() / body.container.width()
        column = [image.pixelColor(int(30 * scale), y).rgba() for y in range(image.height())]
        runs = [[column[0], 0]]
        for color in column:
            if color != runs[-1][0]:
                runs.append([color, 0])
            runs[-1][1] += 1
        return [(color >> 24 > 0, n / scale) for color, n in runs]
    runs = highlights()
    assert any(runs[i][0] and runs[i + 2][0] and not runs[i + 1][0] and 2 <= runs[i + 1][1] <= 4
               and min(runs[i][1], runs[i + 2][1]) > 28 for i in range(len(runs) - 2)), runs
    if shots:
        window.raise_()
        subprocess.run(["screencapture", "-x", "-o", "-l", str(int(_window_number(window))), f"{shots}/sidebar_marked.png"])
    # ⌘T in a smaller window keeps clear of it (macOS draws it over Qt's panel: the tabs' names showed through)
    size = window.size()
    window.resize(1000, 700)
    window.open_command_bar()
    bar = window.command_bar
    edge = body.container.mapTo(window, QPoint(body.container.width(), 0)).x()
    assert wait_until(lambda: bar.panel.mapTo(window, QPoint(0, 0)).x() >= edge, 2)
    assert bar.panel.mapTo(window, QPoint(bar.panel.width(), 0)).x() <= window.width()
    if shots:
        bar.input.setText("yout")
        pause(0.5)
        window.raise_()
        subprocess.run(["screencapture", "-x", "-o", "-l", str(int(_window_number(window))), f"{shots}/sidebar_bar.png"])
    bar.close_bar()
    window.resize(size)
    # Several dropped together (picked here, or dragged from Qt): all of them go, in order
    body._act("move", {"id": f"{a.id},{b.id}", "space": space.id, "section": "pinned", "index": 0})
    assert space.pinned[:2] == [a, b]
    body._act("move", {"id": f"{a.id},{b.id}", "space": space.id, "section": "today", "index": 0})
    assert space.today[:2] == [a, b]
    window.sidebar.clear_marks()
    # One dropped below the next (the line under b: index 2): it goes after it, not back where it was
    body._act("move", {"id": a.id, "space": space.id, "section": "today", "index": 2})
    assert space.today[:2] == [b, a]
    # Into a folder (the middle of its row: its end)
    body._act("move", {"id": a.id, "space": space.id, "section": "pinned", "folder": folder.id,
                       "index": len(folder.children)})
    assert folder.children[-1] is a
    body._act("move", {"id": a.id, "space": space.id, "section": "today", "index": 0})
    assert space.today[0] is a
    # What the rows are told: the tab you're on, its tooltip only without previews, VoiceOver's words
    state = body.page.state()
    assert state["selected_id"] == window.current_tab.id
    shown = next(s for s in state["spaces"] if s["id"] == space.id)
    row = next(n for n in shown["today"] if n["id"] == a.id)
    assert row["label"].startswith(a.label) and row["hint"].startswith("Its menu can")
    reading = next(n for n in shown["pinned"] if n.get("kind") == "folder" and n["id"] == folder.id)
    assert "locked" in reading and "size" in reading
    # Tidy, when it's offered, is on the divider of the Space you're on (its Qt button lives in the hidden list)
    window.sidebar.tidy_btn.setVisible(True)
    body.push()  # (looked at straight away: with no Claude here, the next refresh hides it again)
    spaces = {s["id"]: s for s in body.page.state()["spaces"]}
    assert spaces[space.id]["tidy"]["label"] == "✦ Tidy" and spaces[space.id]["tidy"]["tip"]
    assert not any(s["tidy"]["label"] for i, s in spaces.items() if i != space.id)  # (only on the Space you're on)
    window.sidebar._update_tidy_visibility()
    # A folder opens and closes; a tab dropped first in Today goes first
    body._act("folder", {"id": folder.id})
    assert not folder.expanded
    body._act("move", {"id": b.id, "space": space.id, "section": "today", "index": 0})
    assert space.today[0] is b
    body._act("move", {"id": b.id, "space": space.id, "section": "pinned", "index": 0})
    assert space.pinned[0] is b
    # Switching Spaces: the native view scrolls there, the window follows
    other = window.store.spaces[1] if len(window.store.spaces) > 1 else window.store.add_space("Other", "#10b981")
    window.switch_space(other)
    assert wait_until(lambda: body.page.state()["current"] == other.id and window.store.active_space is other, 3)
    body._act("swiped", {"id": space.id})  # (a swipe that landed back)
    assert wait_until(lambda: window.store.active_space is space, 3)
    # Two switches in quick succession: the second wins, colors and all
    window.switch_space(other)
    window.switch_space(space)
    pause(0.5)
    assert window.store.active_space is space and body.page.state()["current"] == space.id
    assert wait_until(lambda: window.sidebar.space_title.text() == space.name, 3)  # (rebuilt for it, not the one between)
    pause(0.3)
    assert window.sidebar.space_title.text() == space.name  # (and it stays so)
    # The hidden Qt rows aren't made on a switch (nor on later changes), only when something reads them
    from browser.models import walk_tabs
    window.switch_space(other)
    assert wait_until(lambda: window.store.active_space is other and window.sidebar._rows_due is other, 3)
    window.sidebar.rebuild()
    pause(0.6)
    assert window.sidebar._rows_due is other
    theirs = {id(t) for t in walk_tabs(other.pinned)} | {id(t) for t in walk_tabs(other.today)}
    assert all(id(r.tab) in theirs for r in window.sidebar.qt_rows()) and window.sidebar._rows_due is None
    window.switch_space(space)
    assert wait_until(lambda: window.store.active_space is space, 3)
    assert all(r.tab in [*walk_tabs(space.pinned), *walk_tabs(space.today)] for r in window.sidebar.qt_rows())
    # Switched while it's hidden (the sidebar tucked away): it's on that Space when it's back
    went = body._go
    body.container.hide()
    window.switch_space(other)
    assert wait_until(lambda: window.store.active_space is other, 3)
    body.container.show()
    assert wait_until(lambda: body.page.state()["current"] == other.id and body.page.state().get("go", 0) > went, 3)
    window.switch_space(space)
    assert wait_until(lambda: window.store.active_space is space, 3)
    # Switched to Qt's and back: as tall as it was (the old one kept its share of the room till it was deleted)
    pause(0.2)
    tall = body.container.height()
    for _ in range(2):
        window.sidebar.use_native(False)
        window.sidebar.use_native(True)
        pause(0.2)
        assert window.sidebar.native.container.height() == tall
    window.sidebar.use_native(False)
    assert window.sidebar.native is None and window.sidebar.scroll.isVisible()
    space.pinned.remove(b) if b in space.pinned else None
    space.pinned.remove(folder)
    window.store._changed()
    window.close_tab(a)


def _window_number(widget):
    import ctypes
    from browser import macos
    window = macos._send(ctypes.c_void_p(int(widget.winId())), "window")
    return macos._send(window, "windowNumber", restype=ctypes.c_long)


def test_a_question_that_cant_wait_is_still_a_sheet(window, monkeypatch):
    from PyQt6.QtCore import QTimer
    from browser import native, prompts
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built (python tools/build_native.py)")
    answers = iter([1, 0])  # (Cancel, then Allow: pressed while the alert holds the caller)

    def press():
        native._lib.eclipse_native_press(-1, f"button:{next(answers)}".encode())
    for expected in (False, True):
        QTimer.singleShot(300, press)
        assert prompts.confirm_now(window, "Download Files", "A page wants several files.", action="Allow") is expected


def test_more_forms_are_native_sheets(window, monkeypatch):
    from browser import addresses, forms, native, page_index, page_watch, passwords
    from browser.forms import NativeForm
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built (python tools/build_native.py)")

    def opened():
        assert wait_until(lambda: any(f.is_open() for f in window.findChildren(NativeForm)), 3)
        return next(f for f in window.findChildren(NativeForm) if f.is_open())

    def closed(form):
        assert wait_until(lambda: not form.is_open(), 3)

    # The recovery PIN: two that differ say so; matching ones are given back (nothing kept here: a test's PIN)
    pins = []
    form = passwords._pin_dialog(window, window, "Set a Recovery PIN", "Why.", True, pins.append)
    form.fill({"pin": "correct horse 1", "again": "different"}, press="ok")
    assert wait_until(lambda: "match" in form.page.state().get("error", ""), 3) and form.is_open()
    form.fill({"again": "correct horse 1"}, press="ok")
    closed(form)
    assert pins == ["correct horse 1"]
    # A login: Suggest fills a strong password in (shown), and a bad address is caught
    logins = []
    form = passwords._login_dialog(window, window, logins.append)
    form.on_field(form, "suggest", {})
    assert wait_until(lambda: len(form.page.state().get("set", {}).get("values", {}).get("password", "")) >= 16, 3)
    form.fill({"url": "", "password": "x"}, press="save")
    assert wait_until(lambda: "address" in form.page.state().get("error", ""), 3)
    form.fill({"url": "example.com", "username": " me ", "password": "pw"}, press="save")
    closed(form)
    assert logins == [{"url": "https://example.com", "username": "me", "password": "pw", "otp": ""}]
    # An address
    got = []
    form = addresses._address_form(window, window, got.append)
    form.fill({"label": "Home", "street": "1 Main St\nApt 2"}, press="save")
    closed(form)
    assert got[0]["label"] == "Home" and got[0]["street"] == "1 Main St\nApt 2"
    # Watch for Changes: how often, from a menu
    tab = window.current_tab or window.open_url("https://example.com/")
    monkeypatch.setattr(tab, "url", "https://example.com/news")
    watch = window.feature("page_watch")
    added = []
    monkeypatch.setattr(watch.watcher, "add", lambda url, title, interval, profile=None: added.append(interval) or {})
    form = watch.watch_tab(tab)
    form.fill({"every": str(page_watch.INTERVALS[-1])}, press="watch")
    closed(form)
    assert added == [page_watch.INTERVALS[-1]]
    # Excluded Sites: one added, one taken out, done on Done
    settings = window.store.settings
    page_index.excluded_sites_form(window, window)
    form = opened()
    labels = form.page.state()["sections"][0]["fields"][1]["value"]
    assert labels
    form.on_field(form, "add", {"new": "https://www.Example.org/x", "sites": labels})
    assert wait_until(lambda: "example.org" in form.page.state().get("set", {}).get("values", {}).get("sites", []), 3)
    sites = form.page.state()["set"]["values"]["sites"]
    form.fill({"sites": [s for s in sites if s != labels[0]]}, press="done")
    closed(form)
    shown = [site for site, _ in page_index.excluded(settings)]
    assert "example.org" in shown and labels[0].split("  ")[0] not in shown
    page_index.unskip(settings, "example.org")
    # Search shortcut: a bad address says so; a good one's kept
    window.open_settings("general")
    native_settings = window._settings
    native_settings.qt._add_search_shortcut()
    form = next(f for f in window.findChildren(NativeForm) if f.is_open())
    assert form.page.state()["sheet_page"] == native_settings.page.id  # (a sheet on native Settings)
    form.fill({"keyword": "wk", "url": "https://wiki.example/?q="}, press="save")
    assert wait_until(lambda: "%s" in form.page.state().get("error", ""), 3)
    form.fill({"url": "https://wiki.example/?q=%s"}, press="save")
    closed(form)
    from browser.command_bar import CUSTOM_SETTING
    assert any(e["keyword"] == "wk" for e in settings[CUSTOM_SETTING])
    settings[CUSTOM_SETTING] = [e for e in settings[CUSTOM_SETTING] if e["keyword"] != "wk"]
    native_settings.close()


def test_the_space_and_theme_editors_are_native(window, monkeypatch):
    import subprocess
    from browser import native
    from browser.space_editor import native_space_editor
    from browser.theme_editor import edit_theme
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built (python tools/build_native.py)")
    shots = os.environ.get("NATIVE_SHOTS")
    space = window.store.active_space
    before = (space.name, space.icon, space.color, dict(space.theme))
    # The Space editor: a popover from the Space's name, changes applying as they're made
    form = native_space_editor(window, space, window.sidebar.space_title_anchor())
    assert form is not None and form.is_open() and form.page.state()["popover_view"]
    if shots:
        pause(0.6)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(form.page.window_number()), f"{shots}/space_editor.png"])
    form.fill({"name": "Renamed Live", "icon": "ph.code", "color": "#14b8a6"})
    assert wait_until(lambda: space.name == "Renamed Live" and space.icon == "ph.code"
                      and space.color.lower() == "#14b8a6", 3)
    # An emoji typed in, then another change: the grid's picture from before wasn't put back
    form.fill({"emoji": "🦊"})
    assert wait_until(lambda: space.icon == "🦊", 3)
    form.fill({"name": "Renamed Again"})
    assert wait_until(lambda: space.name == "Renamed Again", 3)
    pause(0.3)
    assert space.icon == "🦊"
    # A new profile: the editor opens again, showing it
    from browser import space_editor
    reopened = []
    real = space_editor.native_space_editor
    monkeypatch.setattr(space_editor, "native_space_editor", lambda *a: reopened.append(real(*a)) or reopened[-1])
    monkeypatch.setattr(window, "set_space_profile", lambda s, p: setattr(s, "profile", p))
    profile_before = space.profile
    form.fill({"profile": space_editor.NEW_PROFILE})  # (New Profile… picked, as you would)
    pause(0.3)
    form.on_field(form, "create", {"new_profile": "Work Stuff"})
    assert wait_until(lambda: not form.is_open() and reopened and reopened[-1].is_open(), 3)
    assert space.profile == "work-stuff"
    state = reopened[-1].page.state()
    menu = next(f for section in state["sections"] for f in section["fields"] if f["id"] == "profile")
    assert menu["value"] == "work-stuff"
    space.profile = profile_before
    form = reopened[-1]
    form.close()
    assert wait_until(lambda: not form.is_open(), 3)
    # From the sidebar (edit_space): beside the Space's name, to the right of the sidebar, level with it
    from browser import forms
    window.edit_space()
    opened = [f for f in window.findChildren(forms.NativeForm) if f.is_open()]
    assert opened and "popover_rect" in opened[0].page.state()
    pause(0.4)
    frame, name = opened[0].page.frame(), window.sidebar.space_title_rect()
    assert frame is not None and frame.left() >= name.right() - 4 and frame.top() <= name.center().y() <= frame.bottom()
    opened[0].close()
    assert wait_until(lambda: not opened[0].is_open(), 3)
    # The theme editor: previews as it goes, and Cancel puts the old one back
    window.resize(1100, 860)
    form = edit_theme(window, space)
    if shots:
        pause(0.6)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(form.page.window_number()), f"{shots}/theme_editor.png"])
    form.fill({"colors": ["#f43f5e", "#eab308"], "intensity": 0.9, "mode": "dark"})
    assert wait_until(lambda: space.theme.get("colors") == ["#f43f5e", "#eab308"] and window.theme.dark, 3)
    # (the editor itself, and anything else open over the window, in the new look too)
    assert wait_until(lambda: form.page.state().get("dark") is True
                      and form.page.state().get("accent") == window.theme.accent.name(), 3)
    if shots:
        pause(0.4)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(form.page.window_number()), f"{shots}/theme_editor_two.png"])
    assert window.theme.texture == ""
    form.fill({"texture": "linen", "texture_amount": 0.8})
    assert wait_until(lambda: (window.theme.texture, window.theme.amount) == ("linen", 0.8), 3)
    if shots:
        pause(0.6)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(form.page.window_number()), f"{shots}/theme_editor_texture.png"])
    form.fill({}, press="cancel")
    assert wait_until(lambda: not form.is_open() and space.color.lower() == "#14b8a6", 3)
    form = edit_theme(window, space)
    form.fill({"colors": ["#3b82f6"], "intensity": 0.3}, press="done")
    assert wait_until(lambda: not form.is_open(), 3)
    assert space.color == "#3b82f6" and space.theme["intensity"] == 0.3 and space.theme["colors"] == []
    space.name, space.icon, space.color, space.theme = before
    window.apply_theme()


def test_the_homebase_menu_opens(window, monkeypatch):
    """Its command read the window's homebase, which the window hasn't got (the integrations feature has): the
    menu never opened, and an error was logged each time."""
    feature = window.feature("integrations")
    if feature is None:
        pytest.skip("no integrations here")
    shown = []
    real = window._menu

    def menu(parent=None):
        m = real(parent)
        m.exec = lambda *a: shown.append([a.text() for a in m.actions()])  # (not shown: listed)
        return m
    monkeypatch.setattr(window, "_menu", menu)
    feature.homebase.status = None
    feature.apps.homebase_menu(QPoint(0, 0))
    assert shown and any("isn't reachable" in t for t in shown[0])


def test_right_clicking_a_link_doesnt_select_it(window, site):
    """A Mac's editing ways select what's right-clicked: on a link (a search result), all its text, highlighted
    behind the menu. Its selection is put back as it was; plain text still gets its word picked."""
    from PyQt6.QtWidgets import QMenu
    tab = open_page(window, f"{site}/links.html")
    pause(0.8)
    proxy = tab.view.focusProxy()
    shown = []
    real_popup, as_it_was = QMenu.popup, QMenu.__dict__["popup"]

    def right_click(selector):
        x = run_js(tab.view, f"document.querySelector({selector!r}).getBoundingClientRect().left + 5")
        y = run_js(tab.view, f"(r => r.top + r.height / 2)(document.querySelector({selector!r}).getBoundingClientRect())")
        at = QPointF(x, y)
        for kind, held in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.RightButton),
                           (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
            QApplication.sendEvent(proxy, QMouseEvent(kind, at, proxy.mapToGlobal(at), Qt.MouseButton.RightButton,
                                                      held, Qt.KeyboardModifier.NoModifier))
            pause(0.15)
        assert wait_until(lambda: shown, 3), "no menu"
        shown.clear()
        menu = QApplication.activePopupWidget()
        if menu is not None:
            menu.close()
        return run_js(tab.view, "getSelection().toString()")
    QMenu.popup = lambda self, *a: (shown.append(self), real_popup(self, *a))
    try:
        assert right_click("a") == ""
        assert right_click("h1") == ("Links" if sys.platform == "darwin" else "")  # (a word, still, as everywhere on a Mac)
        run_js(tab.view, "getSelection().selectAllChildren(document.querySelector('h1'))")
        assert right_click("a") == "Links"  # (what you'd selected yourself stays)
    finally:
        QMenu.popup = as_it_was  # (what the class itself holds: put back as real_popup, no menu could open after)


def _ask_for_notifications(view):
    run_js(view, "Notification.requestPermission(); 1", 0)


def _ask_for_camera(view):
    """(The camera, asked and never granted here: a private window refuses notifications outright, and a page in the
    background doesn't ask for your location till it's shown)"""
    run_js(view, "navigator.mediaDevices.getUserMedia({video: true}).catch(() => {}); 1", 0)


def test_a_private_windows_permission_card_stays_with_its_tab(window, site):
    """The private window never told the permissions its tab changed: a card stayed over the next tab, and a
    background tab's request was never shown. (The camera: a private window refuses notifications outright)"""
    private = window.private.new_window(f"{site}/index.html")
    first = private.current
    assert loaded(first)
    second = private.new_tab(select=False, load=False)
    second.load(QUrl(f"{site}/links.html"))
    assert loaded(second)
    manager = window.permissions
    needs_a_camera(first)
    _ask_for_camera(first)
    assert wait_until(lambda: (p := manager._prompts.get(id(first))) is not None and p.isVisible(), 5)
    private.select(second)
    pause(0.2)
    assert not manager._prompts[id(first)].isVisible(), "the first tab's card stayed over the second tab"
    _ask_for_camera(second)  # (asked from the background? no: this one's on screen now)
    private.select(first)
    pause(0.2)
    assert manager._prompts[id(first)].isVisible()
    # A tab in the background asks: shown once you go to it
    third = private.new_tab(select=False, load=False)
    third.load(QUrl(f"{site}/img.html"))
    assert loaded(third)
    _ask_for_camera(third)
    assert wait_until(lambda: manager._waiting.get(id(third)), 5)
    private.select(third)
    assert wait_until(lambda: (p := manager._prompts.get(id(third))) is not None and p.isVisible(), 3), \
        "a background tab's request was never shown"
    private.close()


def test_settings_shows_what_was_changed_elsewhere_and_saves_over_none_of_it(window):
    """Settings is built once and kept: controls whose setting also changes from menus and the command bar (Do Not
    Disturb, say) went stale, and its download options, changed since in the Download Video window, were saved back
    over with their old values at the next change."""
    from browser.settings import SettingsWindow
    settings = SettingsWindow(window)
    try:
        window.toggle_dnd()  # (from the command bar)
        window._set_archive_after(24)
        window.store.settings.setdefault("ytdlp", {})
        from browser.downloads import ytdlp_settings
        changed = dict(ytdlp_settings(window.store), folder="/tmp/eclipse-test-videos")
        window.store.settings["ytdlp"] = changed  # (the Download Video window's own form saved this)
        settings._refresh()  # (as it shows)
        for widget, read in settings._mirrors:
            shown = widget.currentData() if hasattr(widget, "currentData") else widget.isChecked()
            assert shown == read(), (widget, shown, read())
        form = settings._download_form
        form.embed_thumbnail.toggle()  # (any change there saves them all)
        assert window.store.settings["ytdlp"]["folder"] == "/tmp/eclipse-test-videos"
        assert window.store.settings["notifications_dnd"] is True
    finally:
        settings.deleteLater()


def test_switching_tabs_takes_ask_on_pages_answer_away_with_the_find_bar(window, site):
    """The find bar was only hidden as you switched tabs: Ask on Page's answer, and the request still writing it,
    came back on the next page's find bar."""
    first = open_page(window, f"{site}/article.html")
    second = open_page(window, f"{site}/links.html")
    window.activate_tab(first)
    bar = window.content.find_bar
    bar.open()

    class Request:
        cancelled = False

        def cancel(self):
            self.cancelled = True
    request = bar.request = Request()
    bar._show_answer("An answer about the first page")
    bar.answer.show()
    window.activate_tab(second)
    assert request.cancelled and bar.request is None
    assert not bar.isVisible() and not bar.answer.isVisible()
    bar.open()  # (the next page's own find bar: no answer from the last one)
    assert not bar.answer.isVisible()
    bar.close_bar()


def test_picturing_the_spaces_either_side_waits_while_you_have_tabs_picked(window, site):
    """Picturing a neighbouring Space rebuilds the sidebar for it, which dropped the tabs you'd ⌘-clicked: done in
    the background, while you were about to drag or right-click them."""
    from browser import space_slide
    from browser.space_slide import space_pictures
    store = window.store
    while len(store.spaces) < 3:
        store.add_space(f"Extra {len(store.spaces)}", "#22aa66")
    window.switch_space(store.spaces[0])
    first, second = open_page(window, f"{site}/index.html"), open_page(window, f"{site}/links.html")
    pause(0.5)
    window.sidebar.marked = [first, second]
    pictures = space_pictures(window)
    pictures.kept.clear()
    store.settings[space_slide.PREPARE] = True
    try:
        pictures.prepare()
        assert window.sidebar.marked == [first, second]
        assert not pictures.kept  # (put off till you've let them go)
    finally:
        store.settings[space_slide.PREPARE] = False
        window.sidebar.marked = []


def test_a_space_slide_cut_short_still_switches_the_window_or_gives_way_to_a_click(window, site):
    """With the next Space's picture ready, the Space is chosen at once and the window switched as the slide lands:
    stopped by a second slide (a swipe starting), it never landed, and the window kept the last Space's tabs and
    colors while you were in the new one; and a tab clicked in the last Space meanwhile was taken back from you."""
    from browser import space_slide
    from browser.space_slide import SpaceSlide, space_pictures
    store = window.store
    while len(store.spaces) < 3:
        store.add_space(f"Extra {len(store.spaces)}", "#22aa66")
    first, second = store.spaces[0], store.spaces[1]
    window.switch_space(first)
    tab = open_page(window, f"{site}/index.html")
    pause(0.8)

    def ready():
        assert wait_until(lambda: not any(c.isVisible() for c in window.findChildren(SpaceSlide)), 3)
        pictures = space_pictures(window)
        assert wait_until(pictures._quiet, 3), (  # (it puts them off while anything's going on)
            window.isVisible(), window.sidebar.isVisible(), QApplication.mouseButtons(), window.sidebar.marked,
            window.tab_preview.isVisible())
        pictures.kept.clear()
        store.settings[space_slide.PREPARE] = True
        try:
            pictures.prepare()
        finally:
            store.settings[space_slide.PREPARE] = False
        assert pictures.get(second) is not None
    ready()
    window.switch_space(second)
    assert store.active_space is second  # (chosen at once)
    SpaceSlide(window, 1).deleteLater()  # (another starts before it's landed)
    assert window.sidebar._built_space == second.id, "the window stayed on the Space before"
    window.switch_space(first)
    assert wait_until(lambda: window.sidebar._built_space == first.id, 2)
    pause(0.8)
    ready()
    window.switch_space(second)
    window.activate_tab(tab)  # (a tab in the Space you're leaving, clicked before the slide lands)
    pause(0.8)
    assert store.active_space is first and window.current_tab is tab


def test_a_live_folder_ungrouped_while_refreshing_keeps_its_tabs_pages(window, site):
    """Ungroup (Keep Tabs) while a Live Folder was refreshing: the refresh, landing on the folder that wasn't there
    any more, closed the pages of the tabs gone from its feed, though they were ordinary tabs in your sidebar now."""
    from browser.models import PINNED, Tab
    store = window.store
    space = store.active_space
    feed = store.add_folder(space, "Feed", kind=PINNED)
    feed.live = {"kind": "feed", "url": f"{site}/feed.xml"}
    kept = []
    for path in ("index.html", "links.html"):
        tab = Tab(f"{site}/{path}", path)
        tab.home_url = tab.url
        feed.children.append(tab)
        window.activate_tab(tab)
        assert loaded(tab.view)
        kept.append(tab)
    refresher = window.feature("live_folders").folders
    told = []
    refresher._busy.add(feed.id)  # (a refresh under way…)
    store.ungroup_folder(feed)  # (…when you ungroup it)
    refresher._finish(feed, [("Index", f"{site}/index.html")], None, None, told.append)  # (links.html gone from it)
    assert all(t.view is not None for t in kept), "a kept tab's page was closed"
    assert all(store.locate(t) for t in kept) and not told  # (and no word about a folder that isn't there)


def test_a_live_folders_setup_goes_when_its_ungrouped_or_deleted_inside_another(window):
    """Only deleting a Live Folder itself told its feature it was gone: ungrouped, or deleted inside a folder of
    your own, its token stayed in the Keychain."""
    from browser.models import PINNED, Folder
    store = window.store
    gone = []
    window.feature("live_folders").folder_deleted = gone.append
    feed = store.add_folder(store.active_space, "Feed", kind=PINNED)
    feed.live = {"kind": "github", "query": "overview"}
    window.ungroup_folder(feed)
    assert gone == [feed]
    outer = store.add_folder(store.active_space, "Mine", kind=PINNED)
    inner = Folder("Inner feed")
    inner.live = {"kind": "github", "query": "overview"}
    outer.children.append(inner)
    window.delete_folder(outer, asked=True)
    assert gone == [feed, outer, inner]


def test_scripts_never_run_on_the_files_on_your_mac(window, site, site_root):
    """Chrome keeps file:// behind a switch of its own, off by default; here a script for every page ran on your
    files too (one opened by an extension, ~/.ssh/id_rsa say, read and sent anywhere)."""
    from pathlib import Path
    from browser.ext import userscripts
    feature = window.feature("extensions")
    if feature is None:
        pytest.skip("extensions aren't part of this build")
    host = feature.host
    script = userscripts.from_source("// ==UserScript==\n// @name Every page\n// @include *\n// @match *://*/*\n"
                                     "// @grant none\n// ==/UserScript==\n"
                                     "document.documentElement.dataset.everyPage = 'ran';\n")
    host.install_userscript(script)
    try:
        web = open_page(window, f"{site}/index.html")
        assert wait_until(lambda: run_js(web.view, "document.documentElement.dataset.everyPage || ''", 0) == "ran", 5)
        local = open_page(window, Path(site_root, "links.html").as_uri())
        pause(0.5)
        assert run_js(local.view, "document.documentElement.dataset.everyPage || ''", 0) == ""
    finally:
        host.remove_userscript(script.id)


def test_keep_both_keeps_both_macs_favorites(window, tmp_path, monkeypatch):
    """Turning sync on with Keep Both stamped everything here as just changed, so this Mac's Favorites (one item)
    replaced the other Mac's: its favorite tabs were closed there."""
    import json
    from browser import sync
    from browser.models import Tab
    monkeypatch.setenv("ECLIPSE_SYNC_DIR", str(tmp_path))
    folder = tmp_path / sync.FOLDER
    folder.mkdir()
    (folder / "mac2.json").write_text(json.dumps({
        "format": "eclipse-sync", "device": "mac2", "name": "Studio Mac", "written": 100, "deleted": {},
        "items": {"space:theirs": {"modified": 100, "data": {
            "name": "Their Work", "color": "#aa3366", "icon": "", "theme": {}, "pinned": []}},
                  "favorites": {"modified": 100, "data": [
                      {"id": "f-theirs", "url": "https://theirs.example/", "title": "Theirs", "custom_title": None},
                      {"id": "f-both", "url": "https://both.example/", "title": "Both", "custom_title": None}]},
                  "order": {"modified": 100, "data": ["theirs"]}}}))
    window.store.favorites.append(Tab("https://mine.example/", "Mine"))
    both = Tab("https://both.example/on/a/page", "Both", home_url="https://both.example/")
    window.store.favorites.append(both)
    engine = window.feature("sync").sync
    engine.combine()
    assert [t for t in window.store.favorites if t.home_url == "https://both.example/"] == [both]  # (known by its home)
    window.store.settings["sync"] = True
    engine.refresh_setting()
    try:
        engine.run()
        urls = {t.url for t in window.store.favorites}
        assert {"https://mine.example/", "https://theirs.example/"} <= urls
        sent = json.loads((folder / f"{engine.state['device']}.json").read_text())["items"]["favorites"]["data"]
        assert {"https://mine.example/", "https://theirs.example/"} <= {d["url"] for d in sent}  # (theirs, kept there)
        names = [sp.name for sp in window.store.spaces]
        assert "Their Work" in names and len(names) > 1  # (both Macs' Spaces)
    finally:
        window.store.settings["sync"] = False
        engine.refresh_setting()


def test_update_installs_the_version_its_window_shows(window, monkeypatch):
    """Update & Restart read whatever the last check found: one since (hourly, or offline: nothing) changed what was
    installed, or left nothing to install."""
    from browser import self_update
    updater = window.feature("self_update").updater
    shown = {"state": "available", "build": 202611011200, "version": "Eclipse 2026.11.1", "url": "https://example.invalid/x"}
    prepared = []
    monkeypatch.setattr(self_update, "release_bundle", lambda: "/Applications/Eclipse.app")
    monkeypatch.setattr(self_update.release_update, "prepare", lambda download, bundle: (prepared.append(download.url)
                                                                                         or (None, "stopped")))
    monkeypatch.setattr(self_update.prompts, "tell", lambda *a, **k: None)
    updater._found = {}  # (a check since, offline: found nothing)
    updater.update_and_restart(shown)
    assert wait_until(lambda: prepared, 3) and prepared == [shown["url"]]
    assert wait_until(lambda: not updater._preparing, 3)


def test_one_feature_failing_as_you_quit_doesnt_stop_the_others(window, monkeypatch):
    """The update waiting to go in is one of them."""
    from types import SimpleNamespace
    from browser import window as window_module
    done, logged = [], []

    def fails():
        raise RuntimeError("no")
    monkeypatch.setattr(window_module, "log_exception", lambda *a: logged.append(a[0]))
    with monkeypatch.context() as patch:
        patch.setattr(window, "features", {"a": SimpleNamespace(shutdown=fails),
                                           "b": SimpleNamespace(shutdown=lambda: done.append(1))})
        window.emit("shutdown")
    assert done == [1] and logged == [RuntimeError]


def test_an_update_can_wait_until_you_quit(window, tmp_path, monkeypatch):
    from browser import self_update, update_window
    from browser.release_update import Download
    feature = window.feature("self_update")
    updater = feature.updater
    first = {"state": "available", "build": 2, "version": "Eclipse 2", "url": "https://example.invalid/2"}
    started, said, ran, quits = [], [], [], []
    monkeypatch.setattr(self_update, "release_bundle", lambda: tmp_path / "Eclipse.app")
    monkeypatch.setattr(self_update.threading, "Thread", lambda target, daemon=True: type("T", (), {
        "start": lambda s: started.append(1)})())
    monkeypatch.setattr(window, "toast", lambda text, *a, **k: said.append(text))
    monkeypatch.setattr(self_update.QProcess, "startDetached", lambda program, args: ran.append(args))
    monkeypatch.setattr(self_update.QApplication, "instance", lambda: type("A", (), {"quit": lambda s: quits.append(1)})())
    window.store.settings[self_update.ON_QUIT] = True
    try:
        updater._manual = False
        updater._checked(first)  # (found by itself: downloaded without a window, or a word)
        assert isinstance(updater.download, Download) and updater.window is None and started and said == []
        updater.pause()
        assert updater.status["paused"] and updater.download.paused
        updater.pause()
        assert not updater.status["paused"]
        updater._prepared(updater.download, tmp_path / "new2" / "Eclipse.app", "")
        assert updater.status["state"] == "ready" and "goes in when you quit" in said[0] and not quits
        # A look since that finds nothing newer, or can't reach GitHub: still ready
        for result in ({"state": "unavailable", "reason": "offline"}, {"state": "current"}, first):
            updater._checked(result)
            assert updater.status["state"] == "ready"
        # A newer one takes its place; if that one fails, the one waiting still goes in
        updater._checked({**first, "build": 3, "version": "Eclipse 3"})
        updater._prepared(updater.download, None, "You seem to be offline.")
        assert updater.status["on_quit"]  # (Try Again: waits for a quit too, as this one was to)
        updater.update_and_restart()
        assert updater.on_quit and updater.download is not None
        updater._quiet = True  # (no dialog here if it fails)
        # A look that ends while it's coming down doesn't change what it's taken to be
        updater._checked({"state": "unavailable", "reason": "offline"})
        updater._show_download()
        assert updater.status["build"] == 3 and updater.status["state"] == "downloading"
        updater._prepared(updater.download, None, "You seem to be offline.")
        assert updater.status["state"] == "failed" and updater._staged == tmp_path / "new2" / "Eclipse.app"
        feature.shutdown()
        assert str(tmp_path / "new2" / "Eclipse.app") in ran[0] and ran[0][-2] and not ran[0][-1]  # (its signature's checked again)
        feature.shutdown()
        assert len(ran) == 1 and not quits
        # Skipped once it's downloaded: it doesn't go in
        updater._staged = tmp_path / "new3" / "Eclipse.app"
        updater._staged.mkdir(parents=True)
        monkeypatch.setattr(self_update.threading, "Thread", lambda target, daemon=True: type("T", (), {
            "start": lambda s: target()})())
        update_window.skip(updater, {"build": 3, "version": "Eclipse 3"})
        feature.shutdown()
        assert len(ran) == 1 and updater.status["state"] == "available" and not (tmp_path / "new3").exists()
    finally:
        window.store.settings.pop(self_update.ON_QUIT)
        window.store.settings.pop(update_window.SKIP_SETTING, None)
        updater._staged, updater._staged_for, updater._found, updater._stopped = None, {}, {}, None
        updater._set_status({"state": "idle"})


def test_a_userscripts_unsafewindow_is_the_pages_own(window, site):
    """A script asking for unsafeWindow got its own isolated world's window: what it read of the page was undefined,
    and what it set there the page never saw."""
    from browser.ext import userscripts
    feature = window.feature("extensions")
    if feature is None:
        pytest.skip("extensions aren't part of this build")
    host = feature.host
    script = userscripts.from_source("// ==UserScript==\n// @name Page reach\n// @match *://*/*\n"
                                     "// @grant unsafeWindow\n// ==/UserScript==\n"
                                     "unsafeWindow.__fromTheScript = 'reached';\n")
    host.install_userscript(script)
    try:
        tab = open_page(window, f"{site}/index.html")
        assert wait_until(lambda: run_js(tab.view, "window.__fromTheScript || ''", 0) == "reached", 5)
    finally:
        host.remove_userscript(script.id)


def test_a_userscripts_saved_value_reaches_its_other_open_tabs(window, site):
    """Each page kept the values it started with: two tabs of one script saved over each other's (one adding to a
    list the other had already added to, the first's addition lost)."""
    from browser.ext import userscripts
    feature = window.feature("extensions")
    if feature is None:
        pytest.skip("extensions aren't part of this build")
    host = feature.host
    script = userscripts.from_source(
        "// ==UserScript==\n// @name Counter\n// @match *://*/*\n// @grant GM_setValue\n// @grant GM_getValue\n"
        "// ==/UserScript==\n"
        "document.addEventListener('save-it', e => GM_setValue('n', e.detail));\n"
        "setInterval(() => { document.documentElement.dataset.n = String(GM_getValue('n', 'none')); }, 100);\n")
    host.install_userscript(script)
    try:
        first = open_page(window, f"{site}/index.html")
        second = open_page(window, f"{site}/links.html")
        shown = lambda tab: run_js(tab.view, "document.documentElement.dataset.n || ''", 0)  # noqa: E731
        assert wait_until(lambda: shown(first) == "none" and shown(second) == "none", 5)
        run_js(first.view, "document.dispatchEvent(new CustomEvent('save-it', {detail: 7})); 1", 0)
        assert wait_until(lambda: shown(second) == "7", 5), "the other tab still had the old value"
        window.activate_tab(first)  # (a tab in the background runs its timers slowly)
        assert wait_until(lambda: shown(first) == "7", 5)
    finally:
        host.remove_userscript(script.id)



def test_a_floated_tab_that_loads_a_new_page_shows_its_video_or_goes_back(window, site):
    """The video-only look was put on once: a floated tab that loaded a page of its own (a next video that's a new
    page, a reload) showed the whole page in the little player."""
    from PyQt6.QtCore import QRect
    player = window.mini_player
    player._screen_area = lambda: QRect(-6000, -4000, 1600, 1000)  # (off your screen)
    video = open_page(window, f"{site}/video.html")
    assert wait_until(lambda: window.tab_audio(video)[0], 5)
    other = open_page(window, f"{site}/index.html")
    assert wait_until(lambda: player.tab is video and player.window.isVisible(), 5)
    video.view.reload()  # (a page with a video again: just its video)
    assert loaded(video.view)
    assert wait_until(lambda: run_js(video.view, "!!document.getElementById('pb-mini-style')"), 3)
    assert player.tab is video
    # Its video asking for full screen (YouTube does on a double-click): refused, never this window taking it
    from types import SimpleNamespace
    told = []
    request = SimpleNamespace(toggleOn=lambda: True, reject=lambda: told.append("rejected"),
                              accept=lambda: told.append("accepted"), origin=lambda: QUrl(site))
    window._on_fullscreen(request, video.view)
    assert told == ["rejected"] and not window.isFullScreen()
    video.view.load(QUrl(f"{site}/links.html"))  # (one with none: the tab goes back, never the whole page in it)
    assert loaded(video.view)
    assert wait_until(lambda: player.tab is None and not player.window.isVisible(), 3)
    window.close_tab(other)


def test_ctrl_tab_with_no_tab_on_goes_to_the_last_one_you_used(window, site):
    """With the start view up (no tab on), ⌃Tab took the first of the recent tabs for the current one and went to the
    second: never to the one you'd just been using."""
    older, last = open_page(window, f"{site}/index.html"), open_page(window, f"{site}/links.html")
    switcher = window.tab_switcher
    window.current_tab = None  # (as after closing the last tab you had on: the start view)
    switcher.step(1)
    assert switcher.active and switcher.tabs[switcher.index] is last
    switcher.commit()
    assert window.current_tab is last
    window.activate_tab(older)
    switcher.step(1)  # (with one on: the one before it, as ever)
    assert switcher.tabs[switcher.index] is last
    switcher.commit()


def test_the_tab_the_now_playing_card_plays_isnt_put_to_rest(window, site, monkeypatch):
    """Paused from the card and left a few minutes, Low Power Mode froze it (or Memory Saver slept it): the card's
    Play did nothing till you went to the tab."""
    music = open_page(window, f"{site}/index.html")
    other = open_page(window, f"{site}/links.html")
    feature = window.feature("now_playing")
    if feature is None:
        pytest.skip("Now Playing isn't part of this build")
    monkeypatch.setattr(feature.player, "tab", music)
    assert music not in list(window.resting_tabs())
    monkeypatch.setattr(feature.player, "tab", None)
    assert music in list(window.resting_tabs())  # (with no card for it, it can rest as any tab)
    window.close_tab(other)


def test_new_folder_from_another_spaces_menu_goes_in_that_space(window, monkeypatch):
    """Right-clicking another Space's button and choosing New Folder put the folder in the Space you were in."""
    from browser import prompts
    store = window.store
    while len(store.spaces) < 2:
        store.add_space("Second", "#22aa66")
    here, there = store.spaces[0], store.spaces[1]
    window.switch_space(here)
    monkeypatch.setattr(prompts, "ask_text", lambda parent, title, label, done, **k: done("From its menu"))
    window.new_folder(space=there)
    assert any(getattr(n, "name", "") == "From its menu" for n in there.pinned)
    assert not any(getattr(n, "name", "") == "From its menu" for n in here.pinned)


def test_reopening_a_closed_note_thats_open_again_goes_to_it_not_a_second_editor(window):
    """Closed, opened again from the Library, then ⇧⌘T: two editors on one note, and the one saved last wrote over
    the other's changes."""
    from browser.models import Tab
    note = Tab("note:reopen-test", "A note")
    window.store.add_tab(note)
    window.activate_tab(note)
    window.close_tab(note)
    again = Tab("note:reopen-test", "A note")  # (opened again, from the Library)
    window.store.add_tab(again)
    window.activate_tab(again)
    window.reopen_closed_tab()
    assert [t for t in window.store.all_tabs() if t.url == "note:reopen-test"] == [again]
    assert window.current_tab is again
    window.close_tab(again)


def test_pages_read_unseen_are_read_with_none_of_your_logins(window, site, site_root):
    """A link's preview and Browse for Me's sources were read with your logins: a preview of a "Sign out" link signed
    you out, with no click, and the sites read showed your account, which went to Claude."""
    from pathlib import Path
    from browser.browse import PageReader, reader_profile
    (Path(site_root) / "who.html").write_text("<title>Who</title><body><script>document.body.textContent = "
                                             "'cookies: [' + document.cookie + '] ' + 'x'.repeat(300)</script>")
    tab = open_page(window, f"{site}/index.html")
    run_js(tab.view, "document.cookie = 'session=yours; max-age=999'; 1", 0)  # (signed in, in your profile)
    profile = reader_profile(window)
    assert profile.isOffTheRecord() and reader_profile(window) is profile
    found = []
    reader = PageReader(profile, f"{site}/who.html", window, timeout_ms=8000, enough_chars=50)
    reader.done.connect(lambda title, text: found.append(text))
    assert wait_until(lambda: found, 10)
    assert "cookies: []" in found[0] and "session=yours" not in found[0]


def test_two_quick_questions_about_a_page_get_one_answer_each(window, site, monkeypatch):
    """A second question asked while the first's page text was on its way: both were asked, both answers went into
    the second's row (the last one in won), and the one left running couldn't be cancelled. The second waits now."""
    from types import SimpleNamespace
    tab = open_page(window, f"{site}/article.html")
    chat = window.feature("page_chat").chat
    chat.follow(tab)
    held = []
    monkeypatch.setattr(tab.view.page(), "toPlainText", lambda callback: held.append(callback))
    asked = []

    def ask(prompt):
        signal = lambda: SimpleNamespace(connect=lambda fn: None)  # noqa: E731
        asked.append(prompt)
        return SimpleNamespace(partial=signal(), finished=signal(), failed=signal(), cancel=lambda: None)
    monkeypatch.setattr(window, "assistant", lambda *a, **k: SimpleNamespace(ask=ask))
    monkeypatch.setattr(chat, "_askable", lambda tab=None: True)
    chat.ask("First question")
    chat.ask("Second question")
    assert wait_until(lambda: held, 3)
    for callback in held:
        callback("the page's text")  # (both page texts arrive, the first's late)
    assert len(asked) == 1 and "First question" in asked[0]
    held.clear()
    chat.stop()  # (the first, stopped before its answer: gone, and the second's asked)
    assert wait_until(lambda: held, 3)
    held[0]("the page's text")
    assert len(asked) == 2 and "Second question" in asked[1] and "First question" not in asked[1]
    chat.stop_all()
    assert not chat.chats[tab.id]


def test_the_docks_unread_count_goes_when_its_tab_does(window, monkeypatch):
    """Counted only when a title changed: a pinned inbox unpinned, closed or in a deleted Space left its number on
    the Dock until another tab's title changed."""
    from browser import macos
    from browser.models import PINNED, Tab
    shown = []
    monkeypatch.setattr(macos, "set_dock_badge", lambda text, *a: shown.append(text))
    inbox = Tab("https://mail.example/", "(5) Inbox")
    window.store.add_tab(inbox, kind=PINNED)
    window.notifications.title_changed(inbox)
    assert shown[-1] == "5"
    window.store.remove_tab(inbox)
    assert shown[-1] == ""


def test_a_space_whose_current_tab_moved_away_opens_on_one_of_its_own(window, site):
    """Moving the tab you're on to another Space left its old Space remembering it: switching back, the start page,
    though the Space had tabs of its own."""
    store = window.store
    while len(store.spaces) < 2:
        store.add_space("Second", "#22aa66")
    first, second = store.spaces[0], store.spaces[1]
    window.switch_space(first)
    stays = open_page(window, f"{site}/index.html")
    moves = open_page(window, f"{site}/links.html")
    window.move_to_space(moves, second)
    assert store.active_space is second
    window.switch_space(first)
    assert wait_until(lambda: window.current_tab is stays, 3)


def test_pin_toggle_leaves_a_favorite_where_it_is(window):
    """⌃D took a Favorite for a pinned tab: it went into Today, its name and home page gone, archived in a day."""
    from browser.models import Tab
    favorite = Tab("https://favorite.example/", "Fav", custom_title="Mine")
    window.store.favorites.append(favorite)
    window.toggle_pin(favorite)
    assert favorite in window.store.favorites and favorite.custom_title == "Mine"
    window.store.favorites.remove(favorite)


def test_an_archived_tab_comes_back_to_its_own_space_and_leaves_the_archive(window):
    """The sidebar's archive menu opened it as a new tab in the Space you were in, and left it archived: a second
    click made a second tab."""
    store = window.store
    while len(store.spaces) < 2:
        store.add_space("Second", "#22aa66")
    first, second = store.spaces[0], store.spaces[1]
    window.switch_space(first)
    entry = {"url": "https://archived.example/page", "title": "Archived page", "space_id": second.id,
             "archived_at": 1.0}
    store.archive.insert(0, entry)
    window.restore_archived(entry)
    assert entry not in store.archive
    assert store.active_space is second and window.current_tab.url == "https://archived.example/page"
    assert window.current_tab in second.today
    window.close_tab(window.current_tab)
    window.switch_space(first)


def test_a_tab_made_a_favorite_takes_the_favorites_profile(window, site):
    """Added to Favorites from a Space with its own profile, it kept that profile's page and logins (a work account
    showing in every Space) until it happened to reload, and then signed in as someone else."""
    store = window.store
    work = store.add_space("Work profile", "#3366ff")
    window.set_space_profile(work, "Work") if hasattr(window, "set_space_profile") else setattr(work, "profile", "Work")
    window.switch_space(work)
    tab = open_page(window, f"{site}/index.html")
    assert tab.view.page().profile() is window.profile_named("Work")
    window.toggle_favorite(tab)
    assert tab in store.favorites
    assert wait_until(lambda: tab.view is not None and tab.view.page().profile() is window.profile_for_tab(tab), 5)
    assert window.profile_for_tab(tab) is not window.profile_named("Work")
    store.favorites.remove(tab)
    window._remove_view(tab)
    window.switch_space(store.spaces[0])
    store.remove_space(work)


def test_a_recently_closed_row_reopens_the_tab_it_shows(window, site):
    """Each row kept where its tab was in the closed list: a tab closed since moved them along, and clicking a row
    brought back the one beside it."""
    from PyQt6.QtWidgets import QPushButton
    for path in ("index.html", "links.html"):
        window.close_tab(open_page(window, f"{site}/{path}"))
    start = window.content.empty
    start.refresh()
    rows = [b for b in start.findChildren(QPushButton) if b.objectName() == "StartClosed"]
    first = rows[0]
    shown = first.toolTip()
    window.reopen_closed_tab(0)  # (the oldest brought back meanwhile: the rest move down one)
    first.click()
    assert window.current_tab is not None and window.current_tab.url == shown


def test_a_favorites_split_from_another_space_stays_there(window, site):
    """Split with a Favorite in one Space, the other Space's tab came along beside the Favorite in every Space, and
    clicking into it took the window back to its Space."""
    from browser.models import Tab
    store = window.store
    while len(store.spaces) < 2:
        store.add_space("Second", "#22aa66")
    first, second = store.spaces[0], store.spaces[1]
    window.switch_space(first)
    favorite = Tab(f"{site}/index.html", "Fav")
    store.favorites.append(favorite)
    window.activate_tab(favorite)
    other = open_page(window, f"{site}/links.html")
    window.split_tabs([favorite, other])
    window.switch_space(second)
    window.activate_tab(favorite)
    assert store.active_space is second and not (other.view and other.view.isVisible())
    store.favorites.remove(favorite)
    window._remove_view(favorite)
    window.switch_space(first)


def test_the_find_bar_says_what_its_buttons_are_and_gives_the_keys_back(window, site, monkeypatch):
    """Its buttons were icons alone ("button, button, button" to VoiceOver), and Esc left the keyboard in the bar
    sliding away: Space or the arrows searched again instead of scrolling the page."""
    tab = open_page(window, f"{site}/article.html")
    bar = window.content.find_bar
    assert [b.accessibleName() for b in (bar.prev_btn, bar.next_btn, bar.close_btn)] == [
        "Previous Match", "Next Match", "Close Find"]
    focused = []
    monkeypatch.setattr(window, "focus_current", lambda: focused.append(True))
    bar.open()
    bar.close_bar()
    assert focused == [True]


def test_a_live_folder_can_be_edited_from_its_menu(window, monkeypatch):
    """Right-clicking a Live Folder offered no way to change what it follows or what it's called: only delete it
    and make it again."""
    from PyQt6.QtWidgets import QMenu
    from browser.models import PINNED, Tab
    feature = window.feature("live_folders")
    refreshed = []
    monkeypatch.setattr(feature, "_refresh", lambda folder: refreshed.append(folder))
    folder = window.store.add_folder(window.store.active_space, "News", kind=PINNED)
    folder.live = {"kind": "feed", "url": "https://news.example/feed.xml", "seen": ["https://news.example/1"]}
    item = Tab("https://news.example/1", "One")
    item.home_url = item.url
    folder.children.append(item)
    menu = QMenu()
    feature.folder_menu(menu, folder)
    assert "Edit Live Folder…" in [a.text() for a in menu.actions()]
    # Renamed, the same feed: its items and what you've seen stay
    assert feature._edited(folder, {"kind": "feed", "feed_url": "https://news.example/feed.xml",
                                    "name": "Morning News"}) is None
    assert folder.name == "Morning News" and folder.live["named"] and folder.children == [item]
    assert folder.live["seen"] == ["https://news.example/1"] and refreshed == [folder]
    # Another feed: the old items go, and it fills again
    assert feature._edited(folder, {"kind": "feed", "feed_url": "other.example/rss", "name": "Morning News"}) is None
    assert folder.live["url"] == "https://other.example/rss" and folder.children == [] and "seen" not in folder.live
    assert feature._edited(folder, {"kind": "feed", "feed_url": "", "name": "x"})  # (nothing to follow: says so)
    # A token folder's token is kept when none's typed
    folder.live = {"kind": "json", "url": "https://api.example/items", "auth": "token", "header": "Authorization"}
    tokens = []
    monkeypatch.setattr(feature, "set_token", lambda f, token: tokens.append(token) or True)
    assert feature._edited(folder, {"kind": "json", "json_url": "https://api.example/items", "json_auth": "token",
                                    "json_header": "Authorization", "json_token": "", "name": "API"}, True) is None
    assert tokens == [] and folder.live["auth"] == "token"
    window.store.remove_tab(folder)


def test_a_live_folder_has_its_own_refresh_interval_and_item_limit(window, monkeypatch):
    """Every Live Folder refreshed each half hour and showed at most 25 items: now each can say how often, and how
    many (in each of its sub-folders, for the GitHub one)."""
    import time
    from browser.live_folder_dialog import LiveFolderDialog, live_from, live_sections
    from browser.live_folders import apply_items, capped, item_limit
    from browser.models import PINNED
    feature = window.feature("live_folders")
    # The form offers both, filled in from the folder
    fields = {f.get("id"): f for s in live_sections({"kind": "feed", "url": "x", "refresh": 5, "limit": 50})
              for f in s["fields"]}
    assert fields["refresh"]["value"] == "5" and fields["limit"]["value"] == "50"
    live, _name, _token = live_from({"kind": "feed", "feed_url": "a.example/rss", "refresh": "60", "limit": "10"})
    assert live["refresh"] == 60 and live["limit"] == 10
    assert "refresh" not in live_from({"kind": "feed", "feed_url": "a.example/rss", "refresh": "7"})[0]  # (not a choice)
    # Set back to the default, in the edit form: it goes
    edited = window.store.add_folder(window.store.active_space, "E", kind=PINNED)
    edited.live = {"kind": "feed", "url": "https://a.example/rss", "refresh": 5, "limit": 50}
    monkeypatch.setattr(feature, "_refresh", lambda f: None)
    assert feature._edited(edited, {"kind": "feed", "feed_url": "https://a.example/rss", "refresh": "30",
                                    "limit": "25"}) is None
    assert "refresh" not in edited.live and "limit" not in edited.live
    window.store.remove_tab(edited)
    dialog = LiveFolderDialog(window, {"kind": "feed", "url": "x", "refresh": 240, "limit": 100})
    assert dialog.values()["refresh"] == 240 and dialog.values()["limit"] == 100
    dialog.deleteLater()
    # The limit: in a folder, and in each sub-folder
    items = [(f"Item {i}", f"https://a.example/{i}") for i in range(40)]
    assert len(capped(items, 10)) == 10
    assert [len(t) for _n, t in capped([("A", items), ("B", items[:3])], 10)] == [10, 3]
    folder = window.store.add_folder(window.store.active_space, "Feed", kind=PINNED)
    folder.live = {"kind": "feed", "url": "https://a.example/rss", "limit": 10}
    monkeypatch.setattr(feature.folders, "_feed", lambda url, done, *a, **k: done(items, "A"))
    feature.folders.refresh(folder)
    assert len(folder.children) == 10 and item_limit(folder.live) == 10
    # The interval: due once its own minutes have passed since it last asked
    asked = []
    monkeypatch.setattr(feature.folders, "refresh", lambda f, on_done=None: asked.append(f))
    monkeypatch.setattr(feature.folders, "folders", lambda: [folder])
    folder.live.update(refresh=5, refreshed=time.time() - 4 * 60)
    feature.folders._tried.pop(folder.id, None)
    feature.folders.refresh_due()
    assert asked == []
    folder.live["refreshed"] = time.time() - 6 * 60
    feature.folders.refresh_due()
    assert asked == [folder]
    folder.live["refresh"] = 60  # (the half-hour default no longer applies)
    asked.clear()
    feature.folders.refresh_due()
    assert asked == []
    window.store.remove_tab(folder)


def test_a_page_has_most_shortcut_keys_before_the_window(window, site):
    """⌘S toggled the sidebar in Google Docs (where it saves), ⌘K and ⌘F never reached a web app's own search: the
    window's shortcuts took every key first. Now the page has the key first, as in Chrome, and the window's
    shortcut runs when the page lets it go by. The browser's own keys (⌘T, ⌘W, ⌘L, switching tabs) stay the
    window's."""
    from PyQt6.QtTest import QTest
    tab = open_page(window, f"{site}/typing.html")
    pause(0.3)
    tab.view.page().runJavaScript("window.keys = []; document.addEventListener('keydown', e => {"
                                  "keys.push(e.key); if (window.takeIt && e.key === 's') e.preventDefault() })")
    toggled = []
    sidebar = next(a for a in window.actions() if a.text() == "Toggle Sidebar")
    spy = lambda *_: toggled.append(1)  # noqa: E731
    sidebar.triggered.connect(spy)  # (and it toggles too: twice, back as it was)
    tab.view.setFocus()
    pause(0.3)
    cmd = Qt.KeyboardModifier.ControlModifier  # (⌘ on a Mac)

    def keys():
        got = []
        tab.view.page().runJavaScript("window.keys.splice(0)", got.append)
        assert wait_until(lambda: got, 2)
        return [k for k in got[0] if k not in ("Meta", "Control")]
    # A page that doesn't want it: the page sees it, then the window's shortcut runs
    QTest.keyClick(tab.view.focusProxy(), Qt.Key.Key_S, cmd)
    assert wait_until(lambda: toggled, 2) and keys() == ["s"]
    # A page that takes it (preventDefault): only the page's
    tab.view.page().runJavaScript("window.takeIt = true")
    pause(0.2)
    QTest.keyClick(tab.view.focusProxy(), Qt.Key.Key_S, cmd)
    pause(0.6)
    assert toggled == [1] and keys() == ["s"]
    # ⌘S once more, let by: the sidebar's back as it was
    tab.view.page().runJavaScript("window.takeIt = false")
    pause(0.2)
    QTest.keyClick(tab.view.focusProxy(), Qt.Key.Key_S, cmd)
    assert wait_until(lambda: len(toggled) == 2, 2)
    sidebar.triggered.disconnect(spy)
    # The browser's own: the window's, first (the page isn't asked)
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QKeyEvent
    asks = lambda key, mods=cmd: window.page_keys.action_for(QKeyEvent(QEvent.Type.ShortcutOverride, key, mods))
    assert asks(Qt.Key.Key_S).text() == "Toggle Sidebar" and asks(Qt.Key.Key_F).text() == "Find…"
    assert [asks(k) for k in (Qt.Key.Key_T, Qt.Key.Key_W, Qt.Key.Key_L, Qt.Key.Key_1, Qt.Key.Key_R)] == [None] * 5
    assert asks(Qt.Key.Key_Tab, Qt.KeyboardModifier.MetaModifier) is None  # (⌃Tab)


def test_menu_keys_in_a_private_or_little_window_stay_in_it(window, site, monkeypatch):
    """On a Mac the menu bar is the main window's even with a Private or Little window in front, so its keys ran on
    the main window behind: ⌘D pinned its tab, ⌘S folded its sidebar, ⌘P printed its page. Now an item runs in
    the window in front, where it has one there, and does nothing otherwise."""
    import warnings
    from PyQt6.QtWidgets import QApplication
    actions = {a.text(): a for a in window.actions()}
    private = window.private.new_window(f"{site}/index.html")
    assert wait_until(lambda: private.current is not None, 3)
    private.new_tab(f"{site}/article.html")
    first, second = private.views

    def front(w):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            QApplication.setActiveWindow(w)
        assert wait_until(lambda: QApplication.activeWindow() is w, 2)
    current = open_page(window, f"{site}/links.html")
    sidebar_shown, where = window.sidebar.isVisible(), window.store.locate(current)
    front(private)
    actions["Toggle Sidebar"].trigger()
    actions["Pin / Unpin Tab"].trigger()
    assert window.sidebar.isVisible() == sidebar_shown and window.current_tab is current
    assert window.store.locate(current) == where
    actions["Tab 1"].trigger()
    assert private.current is first
    actions["Next Tab"].trigger()
    assert private.current is second
    actions["Close Tab"].trigger()
    assert private.views == [first] and window.current_tab is current
    private.close()
    # A Little window: its own Close and Zoom
    little = window.new_little_window(f"{site}/index.html")
    assert wait_until(lambda: little.view is not None and little.view.url().isValid(), 3)
    front(little)
    zoomed = little.view.zoomFactor()
    actions["Zoom In"].trigger()
    assert little.view.zoomFactor() > zoomed
    actions["Actual Size"].trigger()
    actions["Close Tab"].trigger()
    assert wait_until(lambda: out_of_sight(little), 3) and window.current_tab is current
    front(window)


def test_a_page_card_is_reached_from_the_keyboard_without_stealing_it(window, site, monkeypatch):
    """A permission card (or an app's, or a passkey's) could only be answered with the mouse, and VoiceOver never
    heard it appear. Taking the keyboard as it appears would answer it with a key meant for the page, so it doesn't:
    VoiceOver says it, and ⌥⇧⌘A (Go to Prompt on Page, as in Chrome) moves the keyboard to it."""
    from PyQt6.QtGui import QKeySequence
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QPushButton
    from browser import prompt_keys
    said = []
    monkeypatch.setattr(prompt_keys.macos, "announce", lambda text: said.append(text) or True)
    focused = []
    monkeypatch.setattr(window, "focus_current", lambda: focused.append(True))
    tab = open_page(window, f"{site}/links.html")
    manager = window.permissions
    _ask_for_notifications(tab.view)
    assert wait_until(lambda: (p := manager._prompts.get(id(tab.view))) is not None and p.isVisible(), 5)
    card = manager._prompts[id(tab.view)]
    assert said and "wants to" in said[0] and "to answer" in said[0]
    assert window.focusWidget() is None or not card.isAncestorOf(window.focusWidget())  # (not taken)
    go = next(a for a in window.actions() if a.text() == "Go to Prompt on Page")
    assert go.shortcut().toString() == QKeySequence(prompt_keys.KEYS).toString()
    go.trigger()
    buttons = {b.text(): b for b in card.findChildren(QPushButton)}
    assert window.focusWidget() in (buttons["Allow"], buttons["Don't Allow"])  # (Allow, once it can be clicked)
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Escape)
    assert focused == [True] and card.isVisible()  # (back to the page, the card still there)
    buttons["Don't Allow"].setFocus()
    QTest.keyClick(buttons["Don't Allow"], Qt.Key.Key_Return)
    assert wait_until(lambda: manager._prompts.get(id(tab.view)) is None or not card.isVisible(), 3)
    assert not prompt_keys.focus_card(window)  # (nothing to go to)


def test_a_certificate_warning_has_the_keyboard(window, site, bad_https):
    """The warning covers the whole page, so there's nothing a key could be meant for: it takes the keyboard, and
    Return goes back."""
    from PyQt6.QtTest import QTest
    tab = open_page(window, f"{site}/index.html")
    tab.view.load(QUrl(f"{bad_https}/links.html"))
    card = wait_until(lambda: window.certificates.warning(tab.view), 8)
    assert card and window.focusWidget() is card.back_btn
    QTest.keyClick(card.back_btn, Qt.Key.Key_Return)
    assert wait_until(lambda: tab.view.url().toString() == f"{site}/index.html", 5)


def test_a_toasts_button_waits_and_is_reached_from_the_keyboard(window, monkeypatch):
    """Undo (or Open Anyway) went after five seconds, mouse or no mouse, and only a click could reach it. Now it
    waits while the pointer or the keyboard's on it, VoiceOver says it, and ⌥⇧⌘A reaches its button."""
    from PyQt6.QtGui import QEnterEvent
    from PyQt6.QtTest import QTest
    from browser import content, prompt_keys
    said = []
    monkeypatch.setattr(content.macos, "announce", lambda text: said.append(text) or True)
    focused = []
    monkeypatch.setattr(window, "focus_current", lambda: focused.append(True))
    pressed = []
    frame = window.content
    window.real_toast("Archived 3 tabs", lambda: pressed.append(True))
    assert wait_until(lambda: frame.toast.isVisible(), 1)
    assert said[-1].startswith("Archived 3 tabs. Undo:") and frame._toast_timer.interval() == content.TOAST_ACTION_MS
    at = QPointF(5, 5)
    QApplication.sendEvent(frame.toast, QEnterEvent(at, at, at))  # (pointing at it: it waits)
    assert not frame._toast_timer.isActive()
    QApplication.sendEvent(frame.toast, QEvent(QEvent.Type.Leave))
    assert frame._toast_timer.isActive()
    assert prompt_keys.focus_card(window) and window.focusWidget() is frame.toast_button  # (⌥⇧⌘A: no card up)
    assert not frame._toast_timer.isActive()  # (the keyboard's on it: it waits)
    QTest.keyClick(frame.toast_button, Qt.Key.Key_Return)
    assert pressed == [True] and wait_until(lambda: not frame.toast.isVisible(), 1)
    # Esc: gone, back to the page
    window.real_toast("Closed “Mail”", lambda: pressed.append(True))
    assert wait_until(lambda: frame.toast_waiting(), 1) and frame.focus_toast()
    QTest.keyClick(frame.toast_button, Qt.Key.Key_Escape)
    assert pressed == [True] and focused and wait_until(lambda: not frame.toast.isVisible(), 1)
    window.real_toast("Copied URL to clipboard")  # (a plain one: nothing to reach)
    assert said[-1] == "Copied URL to clipboard" and not prompt_keys.focus_card(window)


def test_the_mini_player_works_from_the_keyboard_and_its_menu(window, site):
    """Its controls showed only under the pointer: View › Mini Player has them all now, and with the keyboard on
    one of its buttons they show and stay."""
    from PyQt6.QtCore import QRect
    from PyQt6.QtTest import QTest
    player = window.mini_player
    player._screen_area = lambda: QRect(-6000, -4000, 1600, 1000)  # (off your screen)
    menu = next(a.menu() for a in window.menuBar().actions() if a.text() == "View")
    mini = next(a.menu() for a in menu.actions() if a.text() == "Mini Player")
    window._fill_mini_player_menu(mini)
    assert [a.text() for a in mini.actions()][:3] == ["Play / Pause", "Skip Back 10 Seconds", "Skip Ahead 10 Seconds"]
    assert not any(a.isEnabled() for a in mini.actions())  # (nothing in it)
    video = open_page(window, f"{site}/video.html")
    assert wait_until(lambda: window.tab_audio(video)[0], 5)
    open_page(window, f"{site}/index.html")
    assert wait_until(lambda: player.tab is video and player.window.isVisible(), 5)
    window._fill_mini_player_menu(mini)
    items = {a.text(): a for a in mini.actions()}
    assert items["Play / Pause"].isEnabled() and items["Close Mini Player"].isEnabled()
    items["Play / Pause"].trigger()
    assert wait_until(lambda: run_js(video.view, "document.getElementById('v').paused"), 3)
    # The keyboard on its play button: the controls show, and stay
    controls = player.window.controls
    player.window.play_btn.setFocus()
    from PyQt6.QtGui import QFocusEvent
    QApplication.sendEvent(player.window.play_btn, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason))
    assert wait_until(lambda: controls.isVisible(), 1)
    QTest.keyClick(player.window.play_btn, Qt.Key.Key_Return)
    assert wait_until(lambda: not run_js(video.view, "document.getElementById('v').paused"), 3)
    items["Close Mini Player"].trigger()
    assert wait_until(lambda: player.tab is None and not player.window.isVisible(), 3)


def test_the_command_bar_and_tab_switcher_say_whats_highlighted(window, site, monkeypatch):
    """The keyboard stays in the command bar's box (and on the page, with ⌃Tab), so VoiceOver never said the row
    or tab the arrows had moved to."""
    from PyQt6.QtGui import QKeyEvent
    from browser import command_bar, tab_switcher
    said = []
    monkeypatch.setattr(command_bar.macos, "announce", lambda text: said.append(text) or True)
    monkeypatch.setattr(tab_switcher.macos, "announce", lambda text: said.append(text) or True)
    for url in ("https://github.com/", "https://gitlab.com/"):
        window.store.record_history(url, url)
    open_page(window, f"{site}/index.html")
    window.open_command_bar("new")
    bar = window.command_bar
    bar.input.setText("git")
    bar.update_results()
    assert bar.list.count() >= 2
    QApplication.sendEvent(bar.input, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier))
    assert wait_until(lambda: said, 2) and said[-1] == bar.said_text() and bar.said_text().startswith(
        bar.list.currentItem().text())
    bar.hide()
    # ⌃Tab: the tab it's on, and where in the list
    open_page(window, f"{site}/links.html")
    said.clear()
    window.tab_switcher.step(1)
    assert said and said[-1].endswith(f"2 of {len(window.tab_switcher.tabs)}")
    window.tab_switcher.cancel()


def test_editing_a_suggested_live_folder_keeps_its_items_and_a_stale_refresh_is_ignored(window, monkeypatch):
    """An app's suggested folder (a public API, "auth": "none", some settings left out) counted as a new source when
    only its refresh was changed: its tabs went, and it was read with cookies instead. And a refresh already out when
    you edited answered with the old source's items."""
    from browser.models import PINNED, Tab
    feature = window.feature("live_folders")
    folder = window.store.add_folder(window.store.active_space, "Recently Pushed", kind=PINNED)
    folder.live = {"kind": "json", "auth": "none", "url": "https://api.example/repos", "items": "", "title": "name",
                   "link": "html_url", "seen": ["https://example/a"], "refreshed": 1.0}
    item = Tab("https://example/a", "a")
    item.home_url = item.url
    folder.children.append(item)
    asked = []
    monkeypatch.setattr(feature, "_refresh", lambda f: asked.append(f))
    from browser.live_folder_dialog import live_sections
    fields = {f.get("id"): f for s in live_sections({**folder.live, "name": ""}) for f in s["fields"]}
    assert fields["json_auth"]["value"] == "none"
    values = {"kind": "json", "json_url": "https://api.example/repos", "json_items": "", "json_title": "name",
              "json_link": "html_url", "json_auth": "none", "json_header": "Authorization", "refresh": "60",
              "name": ""}
    assert feature._edited(folder, values) is None
    assert folder.live["auth"] == "none" and folder.live["refresh"] == 60 and folder.children == [item]
    assert folder.live["seen"] == ["https://example/a"]
    # A refresh out when the address changes: what it brings back is the old address's, so it's dropped
    finished = []
    monkeypatch.setattr(feature.folders, "_finish", lambda *a: finished.append(a))
    held = []
    monkeypatch.setattr(feature.folders, "_json", lambda f, done: held.append(done))
    feature.folders.refresh(folder)
    assert held and folder.id in feature.folders._busy
    assert feature._edited(folder, {**values, "json_url": "https://api.example/other"}) is None
    assert folder.id not in feature.folders._busy  # (free to ask again, for the new address)
    held[0]([("old", "https://example/old")])
    assert finished == []
    window.store.remove_tab(folder)


def test_a_live_folders_tab_you_are_reading_goes_cleanly_when_its_source_changes(window, site, monkeypatch):
    """Changing the address while reading one of its tabs left the page area blank on a tab that was gone, unless
    the refresh after worked."""
    from browser.models import PINNED
    feature = window.feature("live_folders")
    monkeypatch.setattr(feature, "_refresh", lambda f: None)
    other = open_page(window, f"{site}/index.html")
    folder = window.store.add_folder(window.store.active_space, "Feed", kind=PINNED)
    folder.live = {"kind": "feed", "url": f"{site}/feed.xml"}
    tab = window.open_url(f"{site}/links.html")
    window.store.remove_tab(tab)
    folder.children.append(tab)  # (one of its items, as a refresh would put it there)
    tab.home_url = tab.url
    window.activate_tab(tab)
    assert window.current_tab is tab
    assert feature._edited(folder, {"kind": "feed", "feed_url": f"{site}/other.xml", "name": "Feed"}) is None
    assert window.current_tab is not tab and window.current_tab is not None
    assert window.store.locate(window.current_tab) is not None
    window.store.remove_tab(folder)
    assert other is not None


def test_page_first_keys_held_or_pressed_twice_and_menu_items_from_other_windows(window, site, monkeypatch):
    """A held key's repeats skipped the page and went to the window; a key pressed twice before the page answered
    ran once. From a Little window, ⌘T did nothing at all (it isn't about that page) and ⌥⇧⌘A missed its cards."""
    import warnings
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication
    from browser import prompt_keys
    tab = open_page(window, f"{site}/typing.html")
    keys = window.page_keys
    proxy = tab.view.focusProxy()
    sidebar = next(a for a in window.actions() if a.text() == "Toggle Sidebar")
    ran = []
    spy = lambda *_: ran.append(1)  # noqa: E731
    sidebar.triggered.connect(spy)
    cmd = Qt.KeyboardModifier.ControlModifier

    def offer(repeat=False):
        event = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_S, cmd, "s", repeat)
        return keys.eventFilter(proxy, event)

    def back():
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_S, cmd)
        return keys.eventFilter(tab.view.parentWidget(), event)
    assert offer() and offer(repeat=True)  # (a repeat goes to the page first too)
    assert back() and back() and len(ran) == 2  # (both let go by: twice)
    sidebar.triggered.disconnect(spy)
    window.toggle_sidebar() if len(ran) % 2 else None
    # From a Little window: New Tab brings the main window forward and opens it there; Toggle Sidebar does nothing
    little = window.new_little_window(f"{site}/index.html")
    assert wait_until(lambda: little.view is not None, 3)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        QApplication.setActiveWindow(little)
    assert wait_until(lambda: QApplication.activeWindow() is little, 2)
    opened, fronted = [], []
    monkeypatch.setattr(window, "open_command_bar", lambda mode="new": opened.append(mode))
    monkeypatch.setattr(window, "bring_to_front", lambda: fronted.append(1))
    window._menu_for_front("New Tab", lambda: window.open_command_bar("new"))
    assert opened == ["new"] and fronted == [1]
    window._menu_for_front("Toggle Sidebar", lambda: opened.append("sidebar"))
    assert opened == ["new"]
    # ⌥⇧⌘A finds a card in the window in front
    from PyQt6.QtWidgets import QFrame, QPushButton, QHBoxLayout
    card = QFrame(little)
    card.setObjectName(prompt_keys.CARD)
    QHBoxLayout(card).addWidget(button := QPushButton("Allow"))
    button.setObjectName("PermissionAllow")
    card.show()
    assert prompt_keys.focus_card(window._front_window()) and little.focusWidget() is button
    little.close()


def test_zap_keeps_listening_when_started_twice_or_the_page_moves_its_address(window, site):
    """Started again before Esc, the page kept the first go's picker (and its token) while the browser listened for
    the new one: every click hid something, and none was saved. A page setting its own address (a #section) ended
    it the same way."""
    feature = window.feature("boosts")
    tab = open_page(window, f"{site}/index.html")
    zapped = []
    real = feature.boosts.add_zapped
    feature.boosts.add_zapped = lambda site_, sel: (zapped.append(sel), real(site_, sel))[1]
    try:
        feature.start_zap()
        pause(0.3)
        feature.start_zap()  # (again, before Esc)
        pause(0.3)
        run_js(tab.view, "history.replaceState(null, '', '#further-down'); 1")
        assert wait_until(lambda: tab.view.url().fragment() == "further-down", 2)
        pause(0.2)
        assert feature.zap_tab is tab
        run_js(tab.view, "document.querySelector('h1').click()")
        assert wait_until(lambda: zapped == ["h1"], 3), zapped
    finally:
        feature.boosts.add_zapped = real
        for boost in [b for b in feature.boosts.boosts if b.zapped == ["h1"]]:
            feature.boosts.delete(boost)


def test_a_split_recipe_is_just_its_own_pages(window, site):
    """Run with its first page already in a split, the recipe's split took that split's other tab too (or, full,
    showed the old one). Two of its addresses for one open page put that tab beside itself."""
    from browser.models import walk_tabs
    feature = window.feature("recipes")
    space = window.store.active_space
    for tab in list(walk_tabs(space.today)):
        window.close_tab(tab)
    a = open_page(window, f"{site}/article.html")
    x = open_page(window, f"{site}/links.html")
    window.store.add_to_split(a, x)
    recipe = {"name": "Reading", "urls": [a.url, a.url + "#top", f"{site}/index.html"], "split": True,
              "space": space.id}
    tabs = feature.run(recipe)
    group = window.store.split_of(window.current_tab)
    assert group is not None and len(group) == 2 and x not in group and a in group
    assert len({id(t) for t in group}) == len(group)
    assert not window.store.add_to_split(a, a)
    window.separate_split()
    for tab in list(walk_tabs(space.today)):
        window.close_tab(tab)
    assert tabs


def test_a_moved_watch_finds_the_text_not_a_pages_script_data_and_page_words_stay_plain(window, site):
    """When a watched part moved, the fallback took the last element whose text matched: on a page with its data as
    JSON in a script after the content, the script. And a watched page's title went into Settings as HTML."""
    from browser.page_watch import read_script
    tab = open_page(window, f"{site}/index.html")
    run_js(tab.view, """(() => { const p = document.createElement('p'); p.id = 'moved';
        p.textContent = 'The latest headline on the front page today: rain later'; document.body.appendChild(p);
        const s = document.createElement('script'); s.type = 'application/json';
        s.textContent = JSON.stringify({text: 'The latest headline on the front page today: sun', build: 7});
        document.body.appendChild(s);
        return 1 })()""")
    found = run_js(tab.view, read_script("#gone-now", "The latest headline on the front page today: sun"))
    assert found == {"text": "The latest headline on the front page today: rain later"}, found
    # Page words in Settings: plain
    settings_row = window.settings_window() if hasattr(window, "settings_window") else None
    from browser.settings import SettingsWindow
    from PyQt6.QtWidgets import QLabel
    s = SettingsWindow.__new__(SettingsWindow)
    row = SettingsWindow._row(s, "<b>Sale</b> page", "<img src=x>", plain=True)
    labels = row.findChildren(QLabel)
    assert labels and all(label.textFormat() == Qt.TextFormat.PlainText for label in labels)
    assert settings_row is None or settings_row is not None


def test_a_boost_works_on_a_site_that_forbids_eval_and_inline_styles(window, site):
    """A Boost's JavaScript ran through new Function(), which a strict Content Security Policy (GitHub's, a bank's)
    refuses, and its <style> was refused with inline styles: neither worked, and nothing said so."""
    import conftest
    from pathlib import Path
    from urllib.parse import urlparse
    from browser.boosts import Boost
    root = Path(conftest._site_root[0])
    (root / "strict.html").write_text(
        "<!doctype html><meta http-equiv=\"Content-Security-Policy\" content=\"script-src 'self'; style-src 'self'\">"
        "<title>Strict</title><h1>Strict page</h1>")
    host = urlparse(site).hostname
    manager = window.feature("boosts").boosts
    boost = Boost(host, css="h1 { color: rgb(1, 2, 3) }", js="document.title = 'Boosted';")
    manager.save(boost)
    try:
        tab = open_page(window, f"{site}/strict.html")
        assert wait_until(lambda: tab.view.title() == "Boosted", 3), tab.view.title()
        assert wait_until(lambda: run_js(tab.view, "getComputedStyle(document.querySelector('h1')).color")
                          == "rgb(1, 2, 3)", 3)
    finally:
        manager.delete(boost)


def test_a_video_download_to_a_folder_that_cant_be_made_says_so_and_a_stale_lookup_is_ignored(window, tmp_path):
    """With the download folder on a drive that isn't plugged in, Download did nothing at all (the error was only
    logged). And an earlier link's lookup, answering late, cleared the new one's and showed its own."""
    downloads = window.downloads_window
    blocker = tmp_path / "a-file"
    blocker.write_text("")
    before = len(downloads.items)
    downloads.info = {"url": "https://videos.example/v", "title": "Talk", "playlist": False, "count": 0}
    downloads.folder.folder = str(blocker / "Downloads")  # (inside a file: can't be made)
    downloads.start_download()
    assert len(downloads.items) == before and "Can't save to" in downloads.message.text()
    downloads.info = None
    # A late answer from a lookup that's been replaced
    seen = []
    downloads._show_options = lambda info: seen.append(info)
    old, new = object(), object()
    downloads._fetch = new

    class Stale:
        def deleteLater(self):
            seen.append("let go")
    stale = Stale()
    downloads._fetched({"url": "https://old.example"}, "", stale)
    assert downloads._fetch is new and seen == ["let go"]
    downloads._fetch = None
    del downloads._show_options
    assert old is not None


def test_a_swipe_whose_fingers_up_never_came_leaves_no_picture_over_the_page(window, site):
    """A back swipe's end never arrived (the page's renderer swapped mid-swipe): the next swipe started over it, and
    its picture of the old page stayed over the live one for good, letting clicks through to a page you couldn't
    see."""
    from browser.gestures import PageSlide
    tab = open_page(window, f"{site}/index.html")
    tab.view.load(QUrl(f"{site}/links.html"))
    assert loaded(tab.view)
    pause(0.2)
    target = tab.view.focusProxy()
    at = QPoint(600, 450)

    def send(phase, dx):
        QApplication.sendEvent(target, QWheelEvent(QPointF(at), QPointF(target.mapToGlobal(at)), QPoint(int(dx), 0),
                                                   QPoint(int(dx) * 4, 0), Qt.MouseButton.NoButton,
                                                   Qt.KeyboardModifier.NoModifier, phase, False))
    send(Qt.ScrollPhase.ScrollBegin, 0)
    for _ in range(4):  # (a little way: it would spring back)
        send(Qt.ScrollPhase.ScrollUpdate, 15)
        pause(0.016)
    assert wait_until(lambda: [s for s in tab.view.findChildren(PageSlide) if s.isVisible()], 2)
    send(Qt.ScrollPhase.ScrollBegin, 0)  # (no end: the next swipe begins)
    send(Qt.ScrollPhase.ScrollEnd, 0)
    assert wait_until(lambda: not [s for s in tab.view.findChildren(PageSlide) if s.isVisible()], 3)
    assert tab.view.url().fileName() in ("links.html", "index.html")  # (decided either way: by how it moved)


def test_the_updater_never_sticks_runs_twice_or_tidies_under_a_download(window, monkeypatch):
    """A problem unpacking an update left it "downloading" for good (and no check ever ran again); a check that
    failed the same way left it "checking" for good; the checkout's update ran twice at once from two buttons; and
    the clean-up two minutes after opening deleted an update still coming down into the same folder."""
    import threading
    from browser import release_update, self_update
    feature = window.feature("self_update")
    updater = feature.updater
    monkeypatch.setattr(threading, "Thread", lambda target, daemon=True, args=(): type("T", (), {"start": lambda s: target(*args)})())
    monkeypatch.setattr(updater, "_offer", lambda result: None)
    monkeypatch.setattr(self_update.prompts, "tell", lambda *a, **k: None)
    monkeypatch.setattr(window, "toast", lambda *a, **k: None)
    # A check that raises: it ends, and another can run
    monkeypatch.setattr(self_update, "inspect", lambda: 1 / 0)
    updater._busy = False
    updater.check()
    assert wait_until(lambda: not updater._busy, 2) and updater.status["state"] == "failed"
    # Unpacking that raises: the download ends, it isn't stuck
    def broken(download, bundle):
        raise FileExistsError("new")
    monkeypatch.setattr(release_update, "prepare", broken)
    updater._set_status({"state": "idle"})
    monkeypatch.setattr(self_update, "release_bundle", lambda: "/Applications/Eclipse.app")
    updater.update_and_restart({"state": "available", "build": 1, "url": "https://example.invalid/x"})
    assert wait_until(lambda: not getattr(updater, "_preparing", False), 2)
    assert updater.status["state"] == "failed"
    # The checkout's update: once, however many buttons
    ran = []
    monkeypatch.setattr(self_update, "release_bundle", lambda: None)
    monkeypatch.setattr(self_update, "apply_update", lambda: ran.append(1) or (False, "stopped here"))
    monkeypatch.setattr(threading, "Thread", lambda target, daemon=True, **_kw: type("T", (), {"start": lambda s: None})())
    updater._preparing = False
    updater.update_and_restart({"state": "available"})
    updater.update_and_restart({"state": "available"})
    assert updater._preparing  # (the second is refused while the first's on its way)
    # Tidying waits for an update coming down
    tidied = []
    monkeypatch.setattr(release_update, "tidy", lambda: tidied.append(1))
    monkeypatch.setattr(self_update.QTimer, "singleShot", lambda ms, fn: None)
    feature._tidy()
    assert tidied == []
    updater._preparing = False
    updater._staged = None
    monkeypatch.setattr(threading, "Thread", lambda target, daemon=True: type("T", (), {"start": lambda s: target()})())
    feature._tidy()
    assert tidied == [1]


def test_a_tab_with_something_typed_in_it_isnt_put_to_sleep_by_itself(window, site):
    """Memory Saver (or the idle timer) put a tab to sleep with a half-written comment in it: it reloaded, and the
    comment was gone."""
    from PyQt6.QtWebEngineCore import QWebEnginePage
    typing = open_page(window, f"{site}/typing.html")
    plain = open_page(window, f"{site}/links.html")
    run_js(typing.view, "document.getElementById('t').value = 'half a comment'; 1")
    open_page(window, f"{site}/index.html")  # (both in the background now)
    for tab in (typing, plain):
        window.sleep_unless_typed_in(tab)
    discarded = QWebEnginePage.LifecycleState.Discarded
    assert wait_until(lambda: plain.view.page().lifecycleState() == discarded, 3)
    pause(0.3)
    assert typing.view.page().lifecycleState() != discarded


def test_a_library_archive_row_brought_back_elsewhere_doesnt_make_a_second_tab(window, site):
    """Brought back from the sidebar's archive menu, the archived tab's row stayed in an open Library, and a
    double-click there made a second tab of it."""
    from browser.library import LibraryWindow
    from browser.models import walk_tabs
    tab = open_page(window, f"{site}/article.html?archived")
    space = window.store.active_space
    entry = window.store.archive_tab(tab, space)
    assert entry is not None
    library = LibraryWindow(window)
    library.show_section("archive")
    row = next(e for e in library._entries() if e["source"] == entry)
    window.restore_archived(entry)  # (from the sidebar)
    library.open_entry(row)  # (then the stale row)
    url = entry["url"]
    assert [t.url for t in walk_tabs(space.today)].count(url) == 1
    library.deleteLater()
    for t in [t for t in walk_tabs(space.today) if t.url == url]:
        window.close_tab(t)


def test_a_private_window_asks_afresh_and_a_page_asking_again_gets_its_answer(window, site):
    """A camera allowed once in a normal window was granted in a private one without asking; a page that asked
    again after a reload lost its request (the old, dead one counted as "already asking"); and Clear Cookies & Site
    Data left camera and microphone answers behind."""
    from PyQt6.QtWebEngineCore import QWebEnginePermission
    from browser import permissions
    manager = window.permissions
    T = QWebEnginePermission.PermissionType
    origin = permissions.origin_key(QUrl(site))
    permissions.set_capture_rule(manager.settings, origin, T.MediaVideoCapture.name, "allow")

    class Request:
        def __init__(self, valid=True):
            self.valid, self.granted, self.denied = valid, False, False
        def permissionType(self): return T.MediaVideoCapture
        def origin(self): return QUrl(site)
        def isValid(self): return self.valid
        def grant(self): self.granted = True
        def deny(self): self.denied = True
    import browser.permissions as pm
    real = pm.QWebEnginePermission
    pm.QWebEnginePermission = lambda p: p  # (the stand-in, as it is)
    try:
        private = window.private.new_window(f"{site}/index.html")
        assert wait_until(lambda: private.current is not None, 3)
        asked = Request()
        manager._requested(private.current, asked)
        assert not asked.granted and manager._waiting.get(id(private.current))  # (asked, not granted)
        manager._waiting[id(private.current)] = [(private.current, Request(valid=False))]  # (from before a reload)
        again = Request()
        permissions.set_capture_rule(manager.settings, origin, T.MediaVideoCapture.name, None)
        manager._requested(private.current, again)
        assert any(p is again for _v, p in manager._waiting[id(private.current)])
        manager.set_rule(private.session.profile, origin, T.MediaVideoCapture, "allow")
        assert permissions.capture_rule(manager.settings, origin, T.MediaVideoCapture.name) is None
        private.close()
    finally:
        pm.QWebEnginePermission = real


def _pretend_full_screen(window, monkeypatch, state=Qt.WindowState.WindowNoState):
    """The window's full-screen calls recorded, never made (a real one takes over the screen and moves you to a new
    desktop), and the window state `state` before the video."""
    calls = []
    for name in ("showFullScreen", "showNormal", "showMaximized"):
        monkeypatch.setattr(window, name, lambda n=name: calls.append(n))
    monkeypatch.setattr(window, "windowState", lambda: state)
    return calls


def _video_request(site, told):
    from types import SimpleNamespace
    return lambda on: SimpleNamespace(toggleOn=lambda: on, reject=lambda: told.append("rejected"),
                                      accept=lambda: told.append("accepted"), origin=lambda: QUrl(site))


def test_leaving_a_full_screen_video_puts_the_window_back_as_it_was(window, site, monkeypatch):
    """Leaving a video's full screen always made the window a normal one: out of macOS full screen too, or unzoomed.
    And quitting meanwhile saved the full-screen window, so Eclipse opened full screen next time."""
    tab = open_page(window, f"{site}/index.html")
    told = []
    request = _video_request(site, told)
    for state, after in ((Qt.WindowState.WindowNoState, ["showNormal"]),
                         (Qt.WindowState.WindowMaximized, ["showMaximized"]),
                         (Qt.WindowState.WindowFullScreen, [])):
        calls = _pretend_full_screen(window, monkeypatch, state)
        before = window.saveGeometry()
        window._on_fullscreen(request(True), tab.view)
        assert window._fullscreen and calls == ["showFullScreen"]
        from PyQt6.QtCore import QByteArray
        monkeypatch.setattr(window, "saveGeometry", lambda: QByteArray(b"full screen"))  # (what Qt has now)
        assert window.geometry_to_save() == before  # (as it was before the video)
        window._on_fullscreen(request(False), tab.view)
        assert not window._fullscreen and calls[1:] == after, (state, calls)
        monkeypatch.undo()
    assert window.sidebar.isVisible()


def test_another_tab_or_space_takes_you_out_of_a_full_screen_video(window, site, monkeypatch):
    """Switching tabs (or Spaces) while a video filled the screen left the window in full screen, with the other tab
    and no sidebar or way out but Esc; closing the video's tab from elsewhere left it so for good."""
    video, other = open_page(window, f"{site}/index.html"), open_page(window, f"{site}/links.html")
    window.activate_tab(video)
    _pretend_full_screen(window, monkeypatch)
    told = []
    request = _video_request(site, told)
    left = []
    monkeypatch.setattr(window, "_leave_page_fullscreen", lambda: (left.append(True), window._set_fullscreen(False)))
    window._on_fullscreen(request(True), video.view)
    window.activate_tab(video)  # (its own tab: stays)
    assert window._fullscreen and not left
    window.activate_tab(other)
    assert left and not window._fullscreen
    # Another Space
    window.activate_tab(video)
    window._on_fullscreen(request(True), video.view)
    spaces = _two_spaces(window)
    window.switch_space(spaces[1])
    assert len(left) == 2 and not window._fullscreen
    window.switch_space(spaces[0])
    # The video's tab closed while another's on: out of it
    window.activate_tab(video)
    window._on_fullscreen(request(True), video.view)
    window._fullscreen_view = video.view
    monkeypatch.setattr(window, "current_tab", other)
    window._destroy_view(video)
    assert not window._fullscreen


def test_a_full_screen_video_fills_the_screen_alone(window, site, monkeypatch):
    """What's beside the page (Ask About This Page, the web panel) stayed beside the video filling the screen; ⌘S
    meanwhile changed the saved sidebar setting the window then didn't follow."""
    from PyQt6.QtWidgets import QWidget
    tab = open_page(window, f"{site}/index.html")
    _pretend_full_screen(window, monkeypatch)
    panel = QWidget()
    window.content_layout.addWidget(panel)
    panel.show()
    told = []
    request = _video_request(site, told)
    try:
        window._on_fullscreen(request(True), tab.view)
        assert panel.isHidden()
        shown = window.store.settings.get("sidebar_visible", True)
        window.toggle_sidebar()
        assert window.store.settings.get("sidebar_visible", True) == shown and window.sidebar.isHidden()
        window._on_fullscreen(request(False), tab.view)
        assert not panel.isHidden() and window.sidebar.isVisible() == shown
    finally:
        window.content_layout.removeWidget(panel)
        panel.deleteLater()


def test_a_video_in_a_little_window_goes_full_screen_from_a_tab(window, site, monkeypatch):
    """A Little window's (or Peek's) page asking for full screen was ignored, so the video's button did nothing."""
    from browser.little import LittleWindow
    little = window._track(LittleWindow(window, url=f"{site}/index.html"))
    little.show()
    assert loaded(little.view)
    view = little.view
    asked = []
    monkeypatch.setattr(window, "_on_fullscreen", lambda request, v: asked.append(v))
    told = []
    little._full_screen(_video_request(site, told)(True))
    assert asked == [view] and window.current_tab is not None and window.current_tab.view is view
    window.close_tab(window.current_tab)


def test_reopening_a_closed_tab_puts_it_back_in_its_folder(window, site):
    """⇧⌘T brought a tab back at the top of Today, out of its folder (gone with it, if it was the last)."""
    store = window.store
    space = store.active_space
    other, inside = open_page(window, f"{site}/index.html"), open_page(window, f"{site}/links.html")
    folder = store.add_folder(space, "Reading", index=0, kind="today")
    store.move_tab(inside, "today", space, folder=folder) if False else None
    space.today.remove(inside)
    folder.children.append(inside)
    store._changed()
    url = inside.url
    window.close_tab(inside)
    assert folder not in space.today  # (its last tab: it went with it)
    window.reopen_closed_tab()
    back = window.current_tab
    assert back.url == url and folder in space.today and back in folder.children
    window.close_tab(back)
    window.close_tab(other)


def test_a_deleted_folders_tabs_leave_split_view(window, site):
    """They stayed in the split's group, unseen, counted against its four panes."""
    store = window.store
    space = store.active_space
    a, b = open_page(window, f"{site}/index.html"), open_page(window, f"{site}/links.html")
    window.split_tabs([a, b])
    folder = store.add_folder(space, "Gone", index=0, kind="today")
    space.today.remove(b)
    folder.children.append(b)
    store._changed()
    window.delete_folder(folder, asked=True)
    assert all(b.id not in group for group in store.splits)
    window.close_tab(a)


def test_another_tab_closes_the_peek(window, site):
    """A Peek stayed over the tab or Space you went to (⌃Tab, ⌘1, a new tab)."""
    a, b = open_page(window, f"{site}/index.html"), open_page(window, f"{site}/links.html")
    window.activate_tab(a)
    window.peek.open(window.profile, url=f"{site}/article.html")
    assert wait_until(lambda: window.peek.isVisible(), 2)
    window.activate_tab(b)
    assert not window.peek.isVisible()
    window.close_tab(a)
    window.close_tab(b)


def test_a_split_pane_moved_to_another_profile_gets_its_page_again(window, site, monkeypatch):
    """Into or out of Favorites, in a Space with its own profile: its page went, and its pane stayed blank."""
    from PyQt6.QtWebEngineCore import QWebEngineProfile
    a, b = open_page(window, f"{site}/index.html"), open_page(window, f"{site}/links.html")
    window.split_tabs([a, b])
    window.activate_tab(a)
    other = QWebEngineProfile("eclipse-test-other", window)
    real = window.profile_for_tab
    monkeypatch.setattr(window, "profile_for_tab", lambda t: other if t is b else real(t))
    window._profile_follows(b)
    assert wait_until(lambda: b.view is not None and b.view.isVisible(), 3)
    monkeypatch.undo()
    window.close_tab(a)
    window.close_tab(b)


def test_whats_new_twice_is_one_window(window, monkeypatch):
    """Each Help › What's New (or one after the launch's own) opened another window over the last."""
    from types import SimpleNamespace
    from browser import whats_new
    made = []

    def window_for(browser):
        made.append(SimpleNamespace(shown=False, raised=0))
        page = made[-1]
        page.show = lambda: setattr(page, "shown", True)
        page.isVisible = lambda: page.shown
        page.raise_ = lambda: setattr(page, "raised", page.raised + 1)
        return page
    monkeypatch.setattr(whats_new, "window_for", window_for)
    monkeypatch.setattr(window, "_whats_new", None, raising=False)
    window.show_whats_new()
    window.show_whats_new()
    assert len(made) == 1 and made[0].raised == 1


def test_site_settings_change_a_sites_permissions_zoom_ads_and_apps(window, site, monkeypatch):
    """Everything kept about a site was spread over the shield's menu, Settings and the cards that first asked."""
    from browser import external_links, native, site_settings
    from browser.zoom import zoom_for
    from PyQt6.QtWebEngineCore import QWebEnginePermission
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built (python tools/build_native.py)")
    tab = open_page(window, f"{site}/index.html")
    host, origin = site_settings.site_of(tab)
    settings = window.store.settings
    external_links.set_allowed(settings, origin, "zoommtg", True)
    profile = tab.view.page().profile()
    try:
        form = site_settings.open_for(window, tab)
        assert form is not None and form.is_open()
        # (a popover beside the address, closed by clicking away: not a sheet over the window with no buttons)
        assert form.page.state().get("popover_view") or not window.sidebar.isVisible()
        fields = {f["id"]: f for section in form.page.state()["sections"] for f in section["fields"]}
        assert {"perm:MediaVideoCapture", "perm:Geolocation", "ads", "zoom", "app:zoommtg", "clear"} <= set(fields)
        assert fields["perm:Geolocation"]["value"] == "ask" and fields["zoom"]["value"] == "100"
        form.fill({"perm:Geolocation": "block", "zoom": "125", "app:zoommtg": False})
        assert wait_until(lambda: zoom_for(settings, tab.url) == 1.25, 3)
        assert abs(tab.view.zoomFactor() - 1.25) < 0.01
        assert any(kind == QWebEnginePermission.PermissionType.Geolocation and value == "block"
                   for _label, kind, value in window.permissions.rules_for(profile, origin))
        assert not external_links.allowed(settings, origin, "zoommtg")
        form.fill({"ads": False})  # (its ads let through: and the page loads again to show them)
        assert wait_until(lambda: window.adblock.is_allowed(host), 3)
        form.close()
        assert wait_until(lambda: not form.is_open(), 3)
    finally:
        window.adblock.set_allowed(host, False)
        window.permissions.reset_site(profile, origin)
        settings.get("site_zoom", {}).clear()
        external_links.set_allowed(settings, origin, "zoommtg", False)
        window.close_tab(tab)


def test_clearing_a_sites_data_signs_it_out(window, site):
    from browser import site_settings
    tab = open_page(window, f"{site}/index.html")
    run_js(tab.view, "document.cookie = 'kept=1; path=/'; localStorage.setItem('kept', '1'); true")
    assert "kept=1" in run_js(tab.view, "document.cookie")
    cleared = []
    host, _origin = site_settings.site_of(tab)
    site_settings.clear_site_data(window, tab, host, tab.view.page().profile(), done=cleared.append)
    assert wait_until(lambda: cleared, 5) and cleared[0] >= 1
    assert loaded(tab.view)
    assert wait_until(lambda: "kept" not in (run_js(tab.view, "document.cookie") or "")
                      and run_js(tab.view, "localStorage.getItem('kept')") is None, 5)
    window.close_tab(tab)


def test_the_shield_opens_site_settings_or_its_menu_where_theres_no_native(window, site, monkeypatch):
    from browser import native, site_settings
    tab = open_page(window, f"{site}/index.html")
    opened, menus = [], []
    monkeypatch.setattr(site_settings, "open_for", lambda browser, t, under: opened.append((t, under)) or object())
    monkeypatch.setattr(window, "show_adblock_menu", lambda pos: menus.append(pos))
    monkeypatch.setattr(native, "available", lambda: True)
    window.sidebar.shield_btn.click()
    assert opened == [(tab, window.sidebar.shield_btn)] and not menus
    monkeypatch.setattr(native, "available", lambda: False)  # (Windows: the shield's menu, as before)
    window.sidebar.shield_btn.click()
    assert len(opened) == 1 and len(menus) == 1
    window.close_tab(tab)


def _select_across_the_bold(view):
    """"quick brown fox" in the second paragraph, starting inside its <b> and ending after it."""
    return run_js(view, """(() => {
      const b = document.querySelector('#two b'), after = b.nextSibling;
      const range = document.createRange();
      range.setStart(b.firstChild, 0); range.setEnd(after, 4);
      const s = window.getSelection(); s.removeAllRanges(); s.addRange(range);
      return s.toString(); })()""")


def test_a_highlight_is_marked_kept_in_its_sites_note_and_back_after_a_reload(window, site):
    from browser import highlights
    from browser.notes import _path
    feature = window.feature("highlights")
    tab = open_page(window, f"{site}/highlight.html")
    view = tab.view
    assert _select_across_the_bold(view) == "quick brown fox"
    made = []
    feature.highlight_selection(view, done=made.append)
    assert wait_until(lambda: made, 3) and made[0] is not None
    item = made[0]
    try:
        assert item["text"] == "quick brown fox" and item["prefix"].endswith("A ")
        marked = "Array.from(document.querySelectorAll('mark[data-eclipse-highlight]')).map(m => m.closest('p').id + ':' + m.textContent).join('|')"
        assert run_js(view, marked) == "two:quick brown|two: fox"
        # Across two paragraphs (the selection's text as drawn differs from the page's): back after a reload too
        run_js(view, """(() => { const a = document.querySelector('#three').firstChild, b = document.querySelector('#four').firstChild;
          const r = document.createRange(); r.setStart(a, 11); r.setEnd(b, 15);
          const s = getSelection(); s.removeAllRanges(); s.addRange(r); return 1; })()""")
        both = []
        feature.highlight_selection(view, done=both.append)
        assert wait_until(lambda: both and both[0] is not None, 3)
        # In its site's note, linked to its page
        note = window.store.settings[highlights.NOTES_SETTING][highlights.site_of(tab.url)]
        assert "“quick brown fox” — [Highlight Me]" in _path(note).read_text()
        # Back after a reload, on the same words (not the first "quick brown fox" on the page)
        view.reload()
        assert loaded(view)
        assert wait_until(lambda: run_js(view, marked).startswith("two:quick brown|two: fox"), 3)
        across = "Array.from(document.querySelectorAll('mark[data-eclipse-highlight]')).filter(m => m.closest('#three, #four')).length"
        assert wait_until(lambda: run_js(view, across) >= 2, 3)  # (both paragraphs' parts, found again)
        feature.remove(both[0], view)
        # ⌘T finds it by what it says
        from types import SimpleNamespace
        bar = SimpleNamespace(mode="", _icon=lambda name: None, _open=lambda url: url)
        rows = feature.command_results(bar, "brown fox", set())
        assert rows and "quick brown fox" in rows[0].title
        # Right-clicking it offers to take it off; then it's gone from the page and the note
        assert feature.store.overlapping(tab.url, "brown") is item
        feature.remove(item, view)
        assert wait_until(lambda: run_js(view, "document.querySelectorAll('mark[data-eclipse-highlight]').length") == 0, 3)
        assert "quick brown fox" not in _path(note).read_text() and not feature.store.for_page(tab.url)
    finally:
        if item in feature.store.items:
            feature.remove(item)
        window.close_tab(tab)


def test_no_highlights_in_a_private_window(window, site):
    from PyQt6.QtWidgets import QMenu
    feature = window.feature("highlights")
    private = window.private.new_window(f"{site}/highlight.html")
    view = private.current if hasattr(private, "current") else private.view
    assert loaded(view)
    assert feature.selection_menu(QMenu(), view, "quick brown") == []
    private.close()


def test_a_saved_card_fills_a_checkout_after_touch_id_and_a_new_one_is_offered_to_save(window, site, monkeypatch):
    """(Stripe's published test card numbers: never a real card)"""
    from test_live import _click_when_ready, _stand_ins
    from browser import cards
    asked = _stand_ins(monkeypatch)
    cards.save({"number": "4242 4242 4242 4242", "name": "Arkan Example", "month": "4", "year": "2031",
                "label": "Personal"})
    manager = window.feature("cards").cards
    tab = open_page(window, site.replace("127.0.0.1", "localhost") + "/pay.html")
    press = "document.getElementById('%s').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true})); 1"
    try:
        run_js(tab.view, press % "number", world=0)
        assert wait_until(lambda: manager.card_for(tab.view) is not None, 5), "no card for the checkout"
        _click_when_ready(manager.card_for(tab.view), "Personal · Visa ••••4242, expires 04/31")
        values = "['number','holder','month','year','csc','trap'].map(i => document.getElementById(i).value)"
        assert wait_until(lambda: run_js(tab.view, values, world=0) == [
            "4242424242424242", "Arkan Example", "04", "2031", "", ""], 5)  # (never the security code, nor a trap)
        assert asked == ["fill your card on localhost"]  # (Touch ID first, every time)
        # Paying with a card that isn't saved: offered to keep it (its security code never is)
        run_js(tab.view, "document.getElementById('number2').value = '5555 5555 5555 4444';"
                         "document.getElementById('exp2').value = '09 / 32';"
                         "document.getElementById('name2').value = 'Arkan Example';"
                         "document.querySelector('#other button').click(); 1", world=0)
        assert wait_until(lambda: isinstance(manager.card_for(tab.view), cards.SaveCard), 5), "no offer to save"
        _click_when_ready(manager.card_for(tab.view), "Save")
        kept = {c["number"]: c for c in cards.all_cards()}
        assert set(kept) == {"4242424242424242", "5555555555554444"}
        assert (kept["5555555555554444"]["month"], kept["5555555555554444"]["year"]) == (9, 2032)
        assert "csc" not in kept["5555555555554444"] and "cvc" not in json.dumps(kept)
        # And filled into a form with one field for when it expires ("MM / YY", seven characters)
        tab.view.reload()
        assert loaded(tab.view)
        run_js(tab.view, press % "number2", world=0)
        assert wait_until(lambda: isinstance(manager.card_for(tab.view), cards.FillCard), 5)
        _click_when_ready(manager.card_for(tab.view), "Mastercard ••••4444, expires 09/32")
        assert run_js(tab.view, "document.getElementById('number3').value", world=0) == ""  # (only the form clicked)
        other = "['number2','exp2','name2'].map(i => document.getElementById(i).value)"
        assert wait_until(lambda: run_js(tab.view, other, world=0) == ["5555555555554444", "09 / 32", "Arkan Example"], 5)
        # Two-digit years in a menu ("31")
        run_js(tab.view, press % "number3", world=0)
        assert wait_until(lambda: isinstance(manager.card_for(tab.view), cards.FillCard), 5)
        _click_when_ready(manager.card_for(tab.view), "Personal · Visa ••••4242, expires 04/31")
        third = "['number3','month3','year3'].map(i => document.getElementById(i).value)"
        assert wait_until(lambda: run_js(tab.view, third, world=0) == ["4242424242424242", "4", "31"], 5)
    finally:
        for card in cards.all_cards():
            cards.delete(card["id"])
        window.close_tab(tab)


def test_no_card_on_an_http_page(window, site, monkeypatch):
    from test_live import _stand_ins
    from browser import cards
    _stand_ins(monkeypatch)
    cards.save({"number": "4242424242424242", "month": "4", "year": "2031"})
    manager = window.feature("cards").cards
    tab = open_page(window, f"{site}/pay.html")  # (http on 127.0.0.1: not a secure page)
    try:
        run_js(tab.view, "document.getElementById('number').dispatchEvent(new PointerEvent('pointerdown', "
                         "{bubbles: true})); 1", world=0)
        pause(0.8)
        assert manager.card_for(tab.view) is None
    finally:
        for card in cards.all_cards():
            cards.delete(card["id"])
        window.close_tab(tab)


def test_a_focus_session_keeps_sites_away_counts_down_and_ends(window, site):
    feature = window.feature("focus")
    space = window.store.active_space
    try:
        feature.start(50, ["127.0.0.1"], space)
        assert feature.session is not None and feature.card.isVisible()
        assert feature.card.title.text() == f"Focusing in {space.name}" and feature.card.left.text() == "50 min left"
        tab = open_page(window, f"{site}/index.html")
        page, url = tab.view.page(), QUrl(f"{site}/index.html")
        # (what was decided, not what was drawn: with the screen locked, a hidden page's quiet page may not be drawn)
        assert not feature._allow_navigation(page, url)  # (kept away)
        assert wait_until(lambda: getattr(page, "eclipse_blocked", None) == url.toString(), 5)
        # (the tab keeps its address, not the quiet page's, once the quiet page's own address has come and gone)
        assert wait_until(lambda: tab.url.endswith("/index.html") and not tab.view.page().isLoading(), 5), tab.url
        feature.open_anyway(page, url)  # (let through for a while)
        assert feature._allow_navigation(page, url)
        # The time's up: everything as it was, and said
        window.store.settings["focus_session"]["until"] = time.time() + 0.3
        feature.tick()
        assert wait_until(lambda: feature.session is None and not feature.card.isVisible(), 5)
        assert "focus_session" not in window.store.settings
        feature.allowed.clear()
        assert feature._allow_navigation(page, QUrl(f"{site}/links.html"))  # (nothing kept away now)
        window.close_tab(tab)
    finally:
        window.store.settings.pop("focus_session", None)
        feature.tick()


def test_focus_starts_from_its_form_with_the_spaces_blocked_sites(window, monkeypatch):
    from browser import native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built (python tools/build_native.py)")
    feature, rules = window.feature("focus"), window.feature("space_rules")
    space = window.store.active_space
    before = dict(rules.rule(space))
    rules.rules()[space.id] = {"blocked": ["news.example"]}
    try:
        form = feature.ask(space)
        fields = {f["id"]: f for section in form.page.state()["sections"] for f in section["fields"]}
        assert fields["sites"]["value"] == "news.example" and fields["minutes"]["value"] == "50"
        form.fill({"minutes": "25", "sites": "news.example\nhttps://www.video.example/watch"}, press="start")
        assert wait_until(lambda: feature.session is not None, 3)
        assert feature.session["minutes"] == 25 and feature.session["blocked"] == ["news.example", "video.example"]
    finally:
        rules.rules()[space.id] = before
        if not before:
            rules.rules().pop(space.id, None)
        feature.end(early=True)


def test_a_peek_or_little_window_opened_as_a_tab_at_once_isnt_blank(window, site, monkeypatch):
    """Before its page committed, its address was empty: in a Space with another profile the tab opened again from
    nothing, and a Little window's page was dropped."""
    from PyQt6.QtWebEngineCore import QWebEngineProfile
    from browser.little import LittleWindow
    other = QWebEngineProfile("eclipse-test-peek", window)
    monkeypatch.setattr(window, "profile_for_tab", lambda tab: other)  # (this Space: another profile)
    window.peek.open(window.profile, url=f"{site}/article.html")
    window.peek.promote()  # (at once)
    tab = window.current_tab
    assert tab.url.endswith("/article.html")
    assert wait_until(lambda: tab.view is not None and tab.view.url().toString().endswith("/article.html"), 5)
    monkeypatch.undo()
    window.close_tab(tab)
    little = window._track(LittleWindow(window, url=f"{site}/links.html"))
    little.promote()  # (at once)
    tab = window.current_tab
    assert tab is not None and tab.url.endswith("/links.html")
    window.close_tab(tab)


def test_a_private_session_ends_with_its_last_window_even_while_a_download_finishes(window, site):
    """Closed with a download still coming, the private profile stayed, and the next private window had its cookies
    and logins (signed in where you'd been)."""
    session = window.private
    first = session.new_window(f"{site}/index.html")
    profile = session.profile
    coming = object()
    session.downloads[coming] = profile  # (a download still coming, from that session)
    first.close()
    assert wait_until(lambda: session.profile is None, 3) and profile in session._dying
    second = session.new_window(f"{site}/index.html")
    assert session.profile is not None and session.profile is not profile  # (afresh: signed in nowhere)
    session._download_done(coming)
    assert profile not in session._dying  # (and the old one goes once its download's done)
    second.close()


def test_private_windows_get_no_notifications(window, site, monkeypatch):
    """Allowed, a private site's notifications went to macOS' Notification Center, kept on disk."""
    from browser import permissions
    from PyQt6.QtWebEngineCore import QWebEnginePermission
    private = window.private.new_window(f"{site}/index.html")
    view = private.current if hasattr(private, "current") else private.view
    denied = []
    fake = type("P", (), {"permissionType": lambda s: QWebEnginePermission.PermissionType.Notifications,
                          "origin": lambda s: QUrl(site), "deny": lambda s: denied.append(1),
                          "isValid": lambda s: True})()
    monkeypatch.setattr(permissions, "QWebEnginePermission", lambda p: p)
    monkeypatch.setattr(permissions.QWebEnginePermission, "PermissionType",
                        QWebEnginePermission.PermissionType, raising=False)
    window.permissions._requested(view, fake)
    assert denied == [1]
    private.close()


def test_a_closed_pinned_tabs_unread_count_goes_with_its_page(window, site):
    from browser.models import PINNED, Tab
    tab = Tab(f"{site}/index.html", home_url=f"{site}/index.html")
    window.store.add_tab(tab, PINNED, window.store.active_space)
    window.activate_tab(tab)
    assert loaded(tab.view)
    tab.unread = "3"
    window.close_tab(tab)
    assert tab.unread is None
    window.store.remove_tab(tab)


def test_ending_a_focus_session_brings_back_the_pages_it_kept_away(window, site):
    feature = window.feature("focus")
    try:
        feature.start(50, ["127.0.0.1"], window.store.active_space)
        tab = open_page(window, f"{site}/index.html")
        page = tab.view.page()
        assert wait_until(lambda: getattr(page, "eclipse_blocked", None), 5)
        feature.end(early=True)
        assert wait_until(lambda: not getattr(page, "eclipse_blocked", None)
                          and tab.view.url().toString().endswith("/index.html"), 5)
        window.close_tab(tab)
    finally:
        window.store.settings.pop("focus_session", None)
        feature.tick()


def test_what_pages_youve_read_keeps_is_asked_again_and_wiped(window, site):
    """A site kept out (or history cleared) within the seconds a page waits to be read: kept anyway."""
    index = window.page_index
    url = "https://news.example/story"
    when = index._generation
    assert index._still_wanted(url, when)
    index.skip_site("news.example")
    assert not index._still_wanted(url, when)  # (read now, it isn't kept)
    connection = index._connect()
    assert connection.execute("PRAGMA secure_delete").fetchone()[0] == 1  # (what's taken out is overwritten)
    connection.close()
    from browser.page_index import SKIP_SETTING
    window.store.settings[SKIP_SETTING].remove("news.example")


def test_tidy_titles_never_sends_a_kept_out_site_by_itself(window, monkeypatch):
    from browser.models import Tab
    feature = window.feature("claude")
    asked = []
    monkeypatch.setattr(type(feature.claude), "available", property(lambda self: True))
    monkeypatch.setattr(feature.claude, "ask", lambda prompt, *a, **k: asked.append(prompt) or
                        type("R", (), {"finished": type("S", (), {"connect": lambda s, f: None})(),
                                       "failed": type("S", (), {"connect": lambda s, f: None})()})())
    mail = Tab("https://mail.google.com/mail/u/0/?account=me#inbox/123", "Inbox (3) - me@example.com")
    feature.tidy_title(mail)
    assert asked == []  # (pinning it: nothing sent)
    feature.tidy_title(mail, force=True)  # (asked for: the address without who you are, and no title)
    assert asked and "me@example.com" not in asked[0] and "account=me" not in asked[0] and "inbox/123" not in asked[0]


def test_a_recipe_link_that_would_ask_claude_asks_you_first(window, monkeypatch):
    from browser import prompts, recipes
    feature = window.feature("recipes")
    recipe = {"name": "Morning", "urls": [], "ask": "What's new on my feeds?"}
    monkeypatch.setattr(feature, "find", lambda name: recipe)
    ran, asked = [], []
    monkeypatch.setattr(feature, "run", lambda r: ran.append(r))
    monkeypatch.setattr(prompts, "confirm", lambda parent, title, text, yes, **k: asked.append(text))
    feature.app_link(QUrl(f"{recipes.OWN_SCHEME}://recipe?name=Morning"))
    assert ran == [] and asked and "What's new on my feeds?" in asked[0]


def test_the_web_panels_music_stops_with_the_window(window, site):
    """Closed while Eclipse keeps running, the tabs' media paused, the web panel's played on, from nowhere."""
    feature = window.feature("web_panel")
    feature.panel.open(f"{site}/video.html")
    site_view = feature.panel.current.view
    assert loaded(site_view)
    assert wait_until(lambda: run_js(site_view, "document.querySelector('video, audio') && "
                                                "!document.querySelector('video, audio').paused"), 5)
    feature.put_away()
    assert wait_until(lambda: run_js(site_view, "document.querySelector('video, audio').paused"), 3)
    feature.panel.close() if hasattr(feature.panel, "close") else None


def test_a_window_a_page_opened_never_gets_the_sites_always_allow(window, site, monkeypatch):
    """window.open a site you'd allowed an app's links on, then send it to the app's link: opened, with no card."""
    from PyQt6.QtGui import QDesktopServices
    from browser import external_links, macos
    tab = open_page(window, f"{site}/index.html")
    page = tab.view.page()
    origin = external_links.origin_key(page.url()) if hasattr(external_links, "origin_key") else None
    from browser.permissions import origin_key
    origin = origin_key(page.url())
    settings = window.store.settings
    external_links.set_allowed(settings, origin, "eclipsetest", True)
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    monkeypatch.setattr(macos, "app_for_url", lambda url: "Test App")
    manager = window.external_links
    try:
        manager.requested(page, QUrl("eclipsetest://join/1"), True, False)  # (the site's own: allowed)
        assert opened == ["eclipsetest://join/1"]
        page.opened_by_a_page = True  # (as a page's window.open makes it)
        manager._opened.clear()
        manager.requested(page, QUrl("eclipsetest://join/2"), True, False)
        assert opened == ["eclipsetest://join/1"]  # (asked, not opened)
    finally:
        external_links.set_allowed(settings, origin, "eclipsetest", False)
        window.close_tab(tab)


def test_dark_pages_follow_where_a_page_is_not_where_it_set_out_for(window, site):
    from PyQt6.QtWebEngineCore import QWebEngineSettings
    tab = open_page(window, f"{site}/index.html")
    page = tab.view.page()
    dark = QWebEngineSettings.WebAttribute.ForceDarkMode
    page.settings().setAttribute(dark, True)  # (as if set for a page it set out for, and never got to)
    rule, page.dark_rule = page.dark_rule, (lambda url: False)
    try:
        page._dark_again()
        assert page.settings().testAttribute(dark) is False
    finally:
        page.dark_rule = rule
        window.close_tab(tab)


def test_a_highlight_added_to_an_open_note_keeps_its_undo(window, site):
    feature = window.feature("highlights")
    item = {"id": "undo1", "url": f"{site}/highlight.html", "title": "Highlight Me", "text": "quick brown fox",
            "prefix": "", "suffix": ""}
    note = feature._note_for("127.0.0.1", create=True)
    from browser.models import TODAY, Tab
    tab = Tab(note, "Highlights")
    window.store.add_tab(tab, TODAY, window.store.active_space, 0)
    window.activate_tab(tab)
    editor = tab.view
    editor.insertPlainText("my own words")  # (typed: something to undo)
    feature.add_to_note(item)
    assert "quick brown fox" in editor.toPlainText() and "my own words" in editor.toPlainText()
    assert editor.document().isUndoAvailable()  # (reloaded whole, the note lost its undo)
    window.close_tab(tab)


def test_the_collapsed_strip_has_no_resize_edge(window):
    window.toggle_compact_sidebar()
    try:
        window.sidebar_edge.place()
        assert window.sidebar_edge.isHidden()
    finally:
        window.toggle_compact_sidebar()


def test_settings_keeps_up_with_changes_made_elsewhere_and_keeps_what_it_cant_show(window, monkeypatch):
    """Built once for the session: the ad and cookie switches and the sidebar's side went stale when changed from
    menus; shortcuts added from My Apps never showed; an Air Traffic rule for a deleted Space showed as the first
    Space, and saving any rule pointed it there; the spelling note was cleared as soon as it was said."""
    from browser import spelling
    from browser.settings import SettingsWindow
    store = window.store
    rules_before = list(store.settings.get("air_traffic", []))
    shortcuts_before = list(store.settings.get("search_shortcuts", []))
    store.settings["air_traffic"] = [{"match": "zoom.us", "space": "deleted-space"},
                                     {"match": "figma.com", "space": store.spaces[0].id}]
    settings = SettingsWindow(window)  # (never shown)
    try:
        settings._refresh()
        blocker = window.adblock
        was_blocking, was_rejecting = blocker.enabled, blocker.reject_cookies
        window.toggle_adblock()  # (from the shield's menu)
        blocker.set_reject_cookies(not was_rejecting)
        settings._refresh()
        assert settings.block_box.isChecked() == blocker.enabled != was_blocking
        # Saving any rule keeps the deleted Space's rule as it was
        first_row = settings.air_rows.itemAt(1).widget()
        first_row.air[0].setText("figma.com/file")
        assert store.settings["air_traffic"][0] == {"match": "zoom.us", "space": "deleted-space"}
        # Shortcuts added elsewhere show
        store.settings["search_shortcuts"] = shortcuts_before + [{"keyword": "mdn", "name": "MDN",
                                                                   "url": "https://developer.mozilla.org/search?q=%s"}]
        settings._refresh()
        assert any("mdn" in settings.shortcut_list.item(i).text() for i in range(settings.shortcut_list.count()))
        # No dictionary for the Mac's language: it says so, and stays said
        monkeypatch.setattr(spelling, "language", lambda *a: None)
        settings.spell_box.setChecked(True)
        assert not settings.spell_box.isChecked() and "dictionary" in settings.spell_status.text()
        window.toggle_adblock()
        blocker.set_reject_cookies(was_rejecting)
    finally:
        store.settings["air_traffic"] = rules_before
        store.settings["search_shortcuts"] = shortcuts_before
        settings.deleteLater()


def test_a_pages_print_asks_once_and_only_from_the_page_in_front(window, site, monkeypatch):
    """window.print() opened the dialog twice (it came on two signals), and from a tab in the background it came up
    over the one you were looking at, then printed the hidden one."""
    asked = []
    monkeypatch.setattr(window, "print_page", lambda view=None: asked.append(view))
    monkeypatch.setattr(window, "isActiveWindow", lambda: True)
    behind = open_page(window, site + "/article.html")
    front = open_page(window, site + "/index.html")
    run_js(front.view, "setTimeout(() => window.print(), 0); 1", 1)
    assert wait_until(lambda: asked, 3)
    pause(0.5)
    assert asked == [front.view]  # (once)
    run_js(behind.view, "setTimeout(() => window.print(), 0); 1", 1)
    pause(0.8)
    assert asked == [front.view]  # (not from the tab behind)
    window.close_tab(behind)
    window.close_tab(front)


def test_leaving_a_tab_for_a_space_with_none_counts_it_as_used_till_then(window, site, monkeypatch):
    """Showing no tab (a new, empty Space) skipped what leaving a tab does: read for an hour, it went to sleep a
    minute later (last used when it was opened), back at its top, and a video in it didn't go to the mini player."""
    tab = open_page(window, site + "/long.html")
    tab.last_active = time.time() - 3600
    run_js(tab.view, "window.scrollTo(0, 1500)", 0)
    pause(0.3)
    left = []
    monkeypatch.setattr(window.mini_player, "left_tab", left.append)
    window._show_nothing()
    assert time.time() - tab.last_active < 5 and left == [tab]
    window.activate_tab(tab)
    window.close_tab(tab)


def test_several_tabs_dropped_above_a_today_folder_of_some_of_them_all_land(window, monkeypatch):
    """Dropped on the line above a Today folder holding only some of the dragged tabs: once they'd left it, it went,
    and the rest of the move stopped there (the others left where they were)."""
    from browser.models import TODAY, Tab
    space = window.store.active_space
    before = list(space.today)
    a, x, b, z = (Tab(f"https://{n}.example/", n) for n in "axbz")
    folder = window.store.add_folder(space, "F", kind=TODAY)
    folder.children.append(x)
    space.today[:] = [a, folder, b, z]
    try:
        window.move_tabs([x, z], TODAY, index=1)
        assert [n for n in space.today] == [a, x, z, b]
    finally:
        space.today[:] = before


def test_deleting_a_space_lets_its_live_folders_tokens_go(window, monkeypatch):
    """Deleting a folder took its token out of the Keychain; deleting its whole Space didn't."""
    from browser.models import PINNED
    space = window.store.add_space("Doomed", "#888888")
    folder = window.store.add_folder(space, "Issues", kind=PINNED)
    folder.live = {"kind": "github", "query": "review", "auth": "token"}
    told = []
    monkeypatch.setattr(window.feature("live_folders"), "folder_deleted", told.append)
    window._delete_space_now(space)
    assert told == [folder] and space not in window.store.spaces


def test_whats_new_opens_again_after_its_qt_window_was_closed(window, monkeypatch):
    """Qt's What's New deletes itself when closed: asked whether it was still showing, the gone window raised, and
    What's New never opened again that session."""
    from PyQt6 import sip
    from PyQt6.QtWidgets import QWidget
    from browser import whats_new
    gone = QWidget()
    window._whats_new = gone
    sip.delete(gone)
    opened = []

    class Fresh:
        def show(self):
            opened.append(self)

        def isVisible(self):
            return False
    monkeypatch.setattr(whats_new, "window_for", lambda browser: Fresh())
    window.show_whats_new()
    assert opened
    window._whats_new = None


def test_menu_keys_with_a_peek_up_act_on_its_page_not_the_tab_under_it(window, site, monkeypatch):
    """The card is part of the main window: ⌘W closed the tab under it (a pinned one reset to its home), ⌘R reloaded
    that one, ⇧⌘C copied its address."""
    tab = open_page(window, site + "/index.html")
    window.peek.open(window.profile, url=f"{site}/article.html")
    assert wait_until(lambda: window.peek.isVisible() and window.peek.view is not None, 3)
    monkeypatch.setattr("browser.window_menus.QApplication.activeWindow", staticmethod(lambda: window))
    ran = []
    window._menu_for_front("Close Tab", lambda: ran.append("closed the tab"))
    assert ran == [] and wait_until(lambda: not window.peek.isVisible(), 3)
    assert window.store.locate(tab) is not None and tab.view is not None
    window.close_tab(tab)


def test_find_with_a_peek_up_looks_in_its_page(window, site, monkeypatch):
    """⌘F did nothing with the card up."""
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QKeyEvent
    tab = open_page(window, site + "/index.html")
    peek = window.peek
    peek.open(window.profile, url=f"{site}/article.html")
    assert wait_until(lambda: "tostadores" in (run_js(peek.view, "document.body && document.body.innerText") or ""), 8)
    assert wait_until(lambda: peek.card.isVisible() and peek.ghost is None, 5)
    monkeypatch.setattr("browser.window_menus.QApplication.activeWindow", staticmethod(lambda: window))
    window._menu_for_front("Find…", lambda: 1 / 0)
    bar = peek._find_bar
    assert peek.finding() and not window.content.find_bar.isVisible()
    bar.input.setText("tostadores")
    assert wait_until(lambda: bar.count.text().startswith("1/"), 5), bar.count.text()
    assert wait_until(lambda: bar.y() == bar.TOP, 3) and peek.card.rect().contains(bar.geometry())
    assert not bar.geometry().intersects(peek.close_btn.geometry())
    esc = lambda: window.eventFilter(window, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,  # noqa: E731
                                                       Qt.KeyboardModifier.NoModifier))
    esc()
    assert peek.isVisible() and not peek.finding()  # (the bar first, then the card)
    esc()
    assert wait_until(lambda: not peek.isVisible(), 3)
    # Opened as a tab with the bar up: the tab hasn't got it, and the next card starts without it
    peek.open(window.profile, url=f"{site}/article.html")
    peek.open_find()
    peek.promote()
    assert not bar.isVisible()
    window.close_tab(window.current_tab)
    window.close_tab(tab)


def test_opening_a_little_windows_page_shows_a_put_away_main_window(window, site):
    """The main window put away (the red button, Eclipse still running): Open in a Little window made its page a tab
    there, and it stayed hidden, the page gone from sight."""
    from browser.little import LittleWindow
    little = window._track(LittleWindow(window, url=f"{site}/links.html"))
    window.hide()
    try:
        little.promote()
        assert window.isVisible() and window.current_tab.url.endswith("/links.html")
    finally:
        window.show()
    window.close_tab(window.current_tab)


def test_undoing_tidy_tabs_puts_back_only_whats_still_there(window, monkeypatch):
    """Every folder from before came back: one deleted since, with its closed tabs; one moved to Pinned, in both;
    and a tab moved into a folder since was listed twice."""
    from browser.models import PINNED, TODAY, Folder, Tab
    feature = window.feature("claude")
    space = window.store.active_space
    before_today = list(space.today)
    a, b, c, x = (Tab(f"https://{n}.example/", n) for n in "abcx")
    doomed = Folder("Doomed", [Tab("https://closed.example/", "closed")])
    keeper = Folder("Keeper", [Tab("https://k.example/", "k")])
    space.today[:] = [a, b, c, x, doomed, keeper]
    try:
        feature._apply_groups(space, [a, b, c, x], '{"folders": [{"name": "Reading", "tabs": [1, 2]}]}')
        assert any(isinstance(n, Folder) and n.name == "Reading" for n in space.today)
        window.store.remove_tab(doomed)  # (deleted since)
        space.today.remove(x)
        keeper.children.append(x)  # (moved into a folder since)
        feature.undo_tidy()
        assert doomed not in space.today and keeper in space.today
        assert [t for t in space.today if t is x] == [] and x in keeper.children
        assert a in space.today and b in space.today
    finally:
        space.today[:] = before_today


def test_the_web_panel_isnt_saved_closed_while_a_video_has_the_screen(window, site):
    """Hidden while a page was full screen, a change of its page then saved it as closed: it started closed."""
    from browser.web_panel import SETTING
    panel = window.feature("web_panel").panel
    panel.open(f"{site}/links.html")
    assert wait_until(lambda: panel.isVisible(), 3)
    try:
        window._hidden_for_fullscreen = [panel]
        panel.hide()
        panel._save()
        assert window.store.settings[SETTING]["open"] is True
    finally:
        window._hidden_for_fullscreen = []
        panel.show()
        panel.remove(panel.current)


def test_a_link_from_the_web_panel_opens_in_its_spaces_profile(window, site, monkeypatch):
    """A link out of the panel (always the default profile) opened in a Space signing in with another: the new tab
    had the panel's sign-ins, then another account (or none) once it slept or Eclipse restarted."""
    from PyQt6.QtWebEngineCore import QWebEngineProfile
    other = QWebEngineProfile("eclipse-test-panel-link", window)
    monkeypatch.setattr(window, "profile_for_tab", lambda tab: other)  # (this Space: another profile)
    panel = window.feature("web_panel").panel
    panel.open(f"{site}/links.html")
    assert wait_until(lambda: panel.current is not None and loaded(panel.current.view), 5)
    before = window.current_tab
    try:
        from types import SimpleNamespace
        from PyQt6.QtCore import QUrl
        from PyQt6.QtWebEngineCore import QWebEngineNewWindowRequest
        request = SimpleNamespace(destination=lambda: QWebEngineNewWindowRequest.DestinationType.InNewTab,
                                  requestedUrl=lambda: QUrl(f"{site}/article.html"),
                                  openIn=lambda page: page.load(QUrl(f"{site}/article.html")))
        window.handle_new_window(None, request, panel.current.view.page().profile())  # (as the panel's page asks)
        assert wait_until(lambda: window.current_tab is not before and window.current_tab is not None
                          and window.current_tab.view is not None, 5)
        tab = window.current_tab
        assert tab.view.page().profile() is other
        assert wait_until(lambda: tab.view.url().toString().endswith("/article.html"), 5)
        window.close_tab(tab)
    finally:
        panel.remove(panel.current)


def test_a_space_whose_tab_is_gone_doesnt_open_one_you_didnt_ask_for(window, site):
    """Its remembered tab gone (closed, moved), switching to a Space opened the one used last there, open or not: its
    page loading as the Space came in, a swipe there slowed and stuck, for a tab you hadn't asked for. Now only one
    that's already open; else the Space shows empty, as one with nothing remembered does."""
    from browser.models import PINNED, TODAY, Tab
    store = window.store
    home = store.active_space
    space = store.add_space("Gone tab", "#10b981")
    pinned = Tab(f"{site}/article.html?pinned", "Pinned")
    store.add_tab(pinned, PINNED, space)
    try:
        window._mru.insert(0, pinned.id)  # (used there before, but not open now)
        space.active_tab_id = "a-tab-closed-since"
        window.switch_space(space)
        assert wait_until(lambda: store.active_space is space, 3)
        pause(0.5)
        assert window.current_tab is None and pinned.view is None  # (nothing opened)
        # One that is open: shown, as before
        window.switch_space(home)
        assert wait_until(lambda: store.active_space is home, 3)
        open_tab = Tab(f"{site}/index.html?open", "Open")
        store.add_tab(open_tab, TODAY, space)
        window._ensure_view(open_tab)
        window._mru.insert(0, open_tab.id)
        space.active_tab_id = "another-closed-since"
        window.switch_space(space)
        assert wait_until(lambda: window.current_tab is open_tab, 3)
    finally:
        window.switch_space(home)
        wait_until(lambda: store.active_space is home, 3)
        store.remove_space(space)


def test_ask_about_this_page_takes_other_tabs_and_files_along(window, site, tmp_path):
    from PyQt6.QtCore import QObject, QTimer, pyqtSignal
    from browser import page_chat

    class Answer(QObject):
        partial = pyqtSignal(str)
        finished = pyqtSignal(str)
        failed = pyqtSignal(str)

        def cancel(self):
            pass

    asked = []

    class FakeAI:
        def ask(self, prompt):
            asked.append(prompt)
            answer = Answer()
            QTimer.singleShot(50, lambda: answer.finished.emit("Compared."))
            return answer
    window.assistant = lambda other=False: None if other else FakeAI()
    window.assistant_name = lambda ai: "Claude"
    other = open_page(window, f"{site}/index.html")
    tab = open_page(window, f"{site}/article.html")
    window.feature("page_chat").toggle()
    chat = window.feature("page_chat").chat
    pause(0.1)
    assert other in chat.addable_tabs() and tab not in chat.addable_tabs()
    chat.add_tab(other)
    notes = tmp_path / "notes.md"
    notes.write_text("My own notes about it.")
    chat.add_files([str(notes)])
    assert len(chat._added()) == 2 and other not in chat.addable_tabs()
    window.store.settings[page_chat.PROMPTS_SETTING] = [{"name": "Compare", "text": "Compare these, briefly."}]
    chat.input.setText("/compare")
    chat.input.returnPressed.emit()
    assert wait_until(lambda: "Compared." in chat.view.toPlainText(), 5)
    assert asked[0].count("<page>") == 2 and "My own notes about it." in asked[0]
    assert asked[0].rstrip().endswith("Question: Compare these, briefly.")
    assert "/compare" in chat.view.toPlainText()  # (what you typed, in the conversation)
    chat.clear()
    assert chat._added() == []
    window.store.settings.pop(page_chat.PROMPTS_SETTING)
    window.feature("page_chat").toggle()
    window.close_tab(other)
    window.close_tab(tab)

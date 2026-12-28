# Swiping between Spaces on the native sidebar (native/Sources/SidebarBody.swift), with real trackpad scroll events:
# made with Core Graphics and handed straight to the sidebar's scroll view, each the app's current event while it's
# handled, as a delivered one is (nothing posted to the system, so the pointer and focus stay where they are).
# Run with:  ./run.sh --live-tests

import ctypes
import ctypes.util
import time

import pytest

from tests.live.live_helpers import at_most
from tests.live.test_spaces_benchmark import _no_app_nap, _spaces, wait_until

PIXEL, CONTINUOUS, POINT_DELTA_X, FIXED_DELTA_X, PHASE, MOMENTUM = 0, 88, 97, 94, 99, 123
BEGAN, CHANGED, ENDED = 1, 2, 4
MOMENTUM_BEGIN, MOMENTUM_CONTINUE, MOMENTUM_END = 1, 2, 3


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


def _quartz():
    cg = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreGraphics"))
    cg.CGEventCreateScrollWheelEvent2.restype = ctypes.c_void_p
    cg.CGEventCreateScrollWheelEvent2.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int32,
                                                  ctypes.c_int32, ctypes.c_int32]
    cg.CGEventSetIntegerValueField.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int64]
    cg.CGEventSetDoubleValueField.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_double]
    cg.CGEventSetLocation.argtypes = [ctypes.c_void_p, _Point]
    cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    return cg, cf


def _scroll_view(view):
    """The Spaces' sideways NSScrollView in `view`: the one whose content is wider than it is (each Space's own list
    has a scroll view too, inside it; the first found could be one of those, and the swipes went nowhere)."""
    from browser import macos

    class Rect(ctypes.Structure):
        _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double), ("w", ctypes.c_double), ("h", ctypes.c_double)]
    found = []

    def walk(v):
        if macos._send(v, "isKindOfClass:", macos._objc.objc_getClass(b"NSScrollView"), restype=ctypes.c_bool,
                       argtypes=(ctypes.c_void_p,)):
            content = macos._send(macos._send(v, "documentView"), "frame", restype=Rect)
            frame = macos._send(v, "frame", restype=Rect)
            found.append((content.w / max(frame.w, 1), v))
        subviews = macos._send(v, "subviews")
        for i in range(macos._send(subviews, "count", restype=ctypes.c_ulong)):
            walk(macos._send(subviews, "objectAtIndex:", i, argtypes=(ctypes.c_ulong,)))
    walk(view)
    wide = [v for ratio, v in found if ratio > 1.5]
    return wide[0] if wide else (found[0][1] if found else None)


def _swipe(target, at, dx, gaps, then=900, coast_ms=240, frame=None, changes=8):
    """Two fingers across, let go, and `coast_ms` of momentum after (as a trackpad sends it), a frame every 8 ms;
    `gaps` gets the main thread's waits meanwhile; `then`: ms waited after; `frame()` is called every frame."""
    from PyQt6.QtCore import QCoreApplication
    from browser import macos
    cg, cf = _quartz()

    def send(delta, phase=0, momentum=0):
        event = cg.CGEventCreateScrollWheelEvent2(None, PIXEL, 2, 0, int(delta), 0)
        for field, value in ((CONTINUOUS, 1), (POINT_DELTA_X, int(delta)), (PHASE, phase), (MOMENTUM, momentum)):
            cg.CGEventSetIntegerValueField(event, field, value)
        cg.CGEventSetDoubleValueField(event, FIXED_DELTA_X, float(delta))
        cg.CGEventSetLocation(event, _Point(*at))
        ns = macos._send(macos._objc.objc_getClass(b"NSEvent"), "eventWithCGEvent:", event,
                         argtypes=(ctypes.c_void_p,))
        app = macos._send(macos._objc.objc_getClass(b"NSApplication"), "sharedApplication")
        macos._send(app, "_setCurrentEvent:", ns, restype=None, argtypes=(ctypes.c_void_p,))
        macos._send(target, "scrollWheel:", ns, restype=None, argtypes=(ctypes.c_void_p,))
        macos._send(app, "_setCurrentEvent:", None, restype=None, argtypes=(ctypes.c_void_p,))
        cf.CFRelease(event)

    def run(ms):
        last, end = time.perf_counter(), time.perf_counter() + ms / 1000
        while time.perf_counter() < end:
            QCoreApplication.processEvents()
            now = time.perf_counter()
            gaps.append((now - last) * 1000)
            last = now
            if frame is not None:
                frame()
    for phase in [BEGAN] + [CHANGED] * changes:
        send(dx, phase=phase)
        run(8)
    send(0, phase=ENDED)
    run(8)
    frames = max(2, coast_ms // 8)
    coast = [dx * (0.85 ** i if coast_ms <= 240 else max(0.97 ** i, 0.04)) for i in range(frames)]
    for i, delta in enumerate(coast):
        send(delta, momentum=MOMENTUM_BEGIN if i == 0 else MOMENTUM_END if i == len(coast) - 1 else MOMENTUM_CONTINUE)
        run(8)
    run(then)


def test_a_swipe_goes_one_space_over_and_says_so_once_its_at_rest(window, monkeypatch):
    from browser import sidebar_native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    _no_app_nap()
    spaces = _spaces(window)
    window.resize(1100, 760)
    window.show()
    window.sidebar.use_native(True)
    body = window.sidebar.native
    wait_until(lambda: False, 0.8)
    target = _scroll_view(ctypes.c_void_p(body.page.view()))
    assert target, "no scroll view in the native sidebar"
    middle = body.container.mapToGlobal(body.container.rect().center())
    at = (middle.x(), middle.y())
    told = []
    body.page.action.connect(lambda name, event: told.append((name, body.page.state()["current"]))
                             if name in ("swiped", "hover", "heading") else None)
    from PyQt6.QtCore import QRect
    from PyQt6.QtGui import QCursor
    sidebar = QRect(body.container.mapToGlobal(body.container.rect().topLeft()), body.container.size())
    for flick in (-12, -45, 45, 12):  # (a gentle swipe and a hard flick, each way)
        before = spaces.index(window.store.active_space)
        told.clear()
        yours = []  # (your own pointer over where the sidebar is, behind your windows: its hover's real)
        _swipe(target, at, flick, [], frame=lambda: yours.append(sidebar.contains(QCursor.pos())))
        after = spaces.index(window.store.active_space)
        # One Space over, however hard (the system's paging let a flick's momentum carry it two)
        assert after == before + (1 if flick < 0 else -1), (flick, before, after)
        # Said once, when it's settled (said as soon as it was halfway over, the window's change of Space stopped
        # the scroll), and nothing pointed at on the way
        names = [name for name, _ in told]
        # (a hover before it's heading anywhere is the pointer arriving where the test swipes, never moved there)
        assert names.count("swiped") == 1 and set(names[names.index("swiped"):]) <= {"swiped", "hover"}, names
        assert "heading" in names and set(names[:names.index("heading")]) <= {"hover"}, names  # (where it's going said on the way, for its page to start loading)
        assert "hover" not in names[names.index("heading"):names.index("swiped")] or any(yours), names  # (after: what's under it now)
    # Several quick swipes in a row: the window changes Space once, at the end (after each, it stalled the next)
    window.switch_space(spaces[0])
    wait_until(lambda: False, 0.8)
    told.clear()
    gaps = []
    for _ in range(3):
        # (each one's momentum cut short by the next, as fingers put down again stop it: a full coast and a pause after
        # is longer than the settling wait, and was a race with the spring snapping into place)
        _swipe(target, at, -30, gaps, then=40, coast_ms=48)
    assert wait_until(lambda: window.store.active_space is spaces[3], 2)
    assert [t for t in told if t[0] == "swiped"] == [("swiped", spaces[3].id)]  # (none for the Spaces passed)
    assert at_most(max(gaps), 60), max(gaps)  # (no Space change in the middle of it)
    # A nudge that hardly goes anywhere stays put
    before = window.store.active_space
    _swipe(target, at, -2, [])
    assert window.store.active_space is before


def test_a_swipe_lands_straight_away_with_pages_open_and_after_quick_switches(window, site, monkeypatch):
    """The scroll position's id wasn't always told of a swipe, so the window changed Space only when something
    redrew the sidebar (a page in a tab: seconds late), and switches from Python interrupting each other could leave
    every swipe after taken for theirs."""
    from browser import sidebar_native
    from tests.live.live_helpers import open_page
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    _no_app_nap()
    spaces = _spaces(window)
    window.resize(1100, 760)
    window.show()
    window.sidebar.use_native(True)
    for space in spaces[:3]:  # (switched to quickly, each animation cut short by the next)
        window.switch_space(space)
        assert wait_until(lambda: window.store.active_space is space, 2)
        open_page(window, f"{site}/article.html")
    window.switch_space(spaces[0])
    wait_until(lambda: False, 1.5)
    body = window.sidebar.native
    target = _scroll_view(ctypes.c_void_p(body.page.view()))
    middle = body.container.mapToGlobal(body.container.rect().center())
    told = []  # (what the sidebar said, to tell why, should a swipe not land)
    body.page.action.connect(lambda name, event: told.append((name, event.get("id", event.get("on"))))
                             if name in ("swiped", "heading", "moving") else None)
    for flick, expected in ((-30, 1), (-30, 2), (30, 1)):
        started = time.perf_counter()
        told.clear()
        _swipe(target, (middle.x(), middle.y()), flick, [], then=0)
        assert wait_until(lambda: window.store.active_space is spaces[expected], 1.5), \
            (flick, spaces.index(window.store.active_space), told, round(body.page.state().get("current") == spaces[expected].id))
        assert at_most(time.perf_counter() - started, 1.2)  # (a swipe, its momentum and a moment after: not seconds)


def test_a_spaces_unopened_tab_waits_till_youve_stopped_there(window, site, monkeypatch):
    """A Space's remembered tab whose page was never made (its first visit since launch) was made as the Spaces landed:
    a third of a second the window held everything up, and the next swipe stalled on it. Now not till a moment after,
    and not at all when you've swiped on past it."""
    from browser import sidebar_native
    from browser.models import TODAY, Tab
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    _no_app_nap()
    monkeypatch.setattr(window, "_prepare_soon", lambda: None)  # (the Spaces either side made ahead, once idle: not this)
    from browser import window_switching as window_module
    monkeypatch.setattr(window_module, "UNLOADED_TAB_WAIT_MS", 1500)  # (the next swipe made here can be slow to start)
    spaces = _spaces(window)
    tab = Tab(f"{site}/article.html?unopened", "Never opened")
    window.store.add_tab(tab, TODAY, spaces[1])
    spaces[1].active_tab_id = tab.id
    window.resize(1100, 760)
    window.show()
    window.sidebar.use_native(True)
    window.switch_space(spaces[0])
    wait_until(lambda: False, 1.5)
    body = window.sidebar.native
    target = _scroll_view(ctypes.c_void_p(body.page.view()))
    middle = body.container.mapToGlobal(body.container.rect().center())
    _swipe(target, (middle.x(), middle.y()), -30, [], then=0)
    assert wait_until(lambda: window.store.active_space is spaces[1], 1.5)
    _swipe(target, (middle.x(), middle.y()), -30, [], then=0)  # (straight on past it)
    assert wait_until(lambda: window.store.active_space is spaces[2], 1.5)
    wait_until(lambda: False, 0.8)
    assert tab.view is None  # (never made: you didn't stop there)
    _swipe(target, (middle.x(), middle.y()), 30, [], then=0)
    assert wait_until(lambda: window.store.active_space is spaces[1], 1.5)
    assert wait_until(lambda: window.current_tab is tab and tab.view is not None, 2)  # (stopped there: it opens)


@pytest.mark.parametrize("how", ["swiped", "clicked"])
@pytest.mark.parametrize("there", ["open", "never opened", "empty", "gone"])
def test_a_swipe_away_from_a_loading_page_shows_the_spaces_own(window, site, monkeypatch, there, how):
    """Swiped away from a Space while its page was still loading, the window changed Space but kept showing that
    page. Now the page area shows what the Space you're on has: its tab, opened if it wasn't, or nothing."""
    import http.server
    import threading
    from browser import sidebar_native
    from browser.models import TODAY, Tab
    from tests.live.live_helpers import loaded

    class Slow(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            time.sleep(4)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<p>slow</p>")

        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    _no_app_nap()
    monkeypatch.setattr(window, "_prepare_soon", lambda: None)
    try:
        spaces = _spaces(window)
        slow = Tab(f"http://127.0.0.1:{server.server_port}/slow", "Slow")
        window.store.add_tab(slow, TODAY, spaces[0])
        other = None
        if there == "gone":
            spaces[1].active_tab_id = "a-tab-closed-since"
        if there not in ("empty", "gone"):
            other = Tab(f"{site}/article.html?other", "Other")
            window.store.add_tab(other, TODAY, spaces[1])
            spaces[1].active_tab_id = other.id
        window.resize(1100, 760)
        window.show()
        window.sidebar.use_native(True)
        if there == "open":
            window.switch_space(spaces[1])
            assert wait_until(lambda: window.store.active_space is spaces[1], 2)
            window.activate_tab(other)
            loaded(other.view, 10)
        window.switch_space(spaces[0])
        assert wait_until(lambda: window.store.active_space is spaces[0], 2)
        window.activate_tab(slow)  # (loading: the server answers in four seconds)
        wait_until(lambda: False, 1.0)
        assert slow.view.page().isLoading() if hasattr(slow.view.page(), "isLoading") else True
        body = window.sidebar.native
        target = _scroll_view(ctypes.c_void_p(body.page.view()))
        middle = body.container.mapToGlobal(body.container.rect().center())
        if how == "swiped":
            _swipe(target, (middle.x(), middle.y()), -30, [], then=0)
        else:
            window.switch_space(spaces[1])
        assert wait_until(lambda: window.store.active_space is spaces[1], 1.5)
        shown = lambda: window.content.stack.currentWidget()
        if there in ("empty", "gone"):
            assert wait_until(lambda: shown() is window.content.empty, 2), shown()
            assert window.current_tab is None
        else:
            assert wait_until(lambda: window.current_tab is other and shown() is other.view, 2), \
                (window.current_tab and window.current_tab.title, shown())
        wait_until(lambda: False, 4)  # (and still, once the slow page has loaded behind it)
        assert shown() is (window.content.empty if other is None else other.view)
        assert window.store.active_space is spaces[1]
    finally:
        server.shutdown()


def test_a_swipes_glide_goes_on_while_the_app_is_busy(window, monkeypatch, tmp_path):
    """The glide after your fingers let go was drawn a frame at a time from the main thread, which Python and Qt share:
    any moment they held it (a page, the window's colors, other apps keeping the Mac busy), the Spaces stuck, then
    jumped. Arc's carries on regardless. Now Core Animation draws it, in the system's render server: pictures of the
    window taken while the main thread's held from the moment the fingers lift (nothing of Qt's or AppKit's own is
    drawn meanwhile) still show the Spaces moving."""
    import subprocess
    from PyQt6.QtGui import QImage
    from browser import macos, sidebar_native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    _no_app_nap()
    spaces = _spaces(window)
    window.resize(1100, 760)
    window.show()
    window.sidebar.use_native(True)
    window.switch_space(spaces[0])
    wait_until(lambda: False, 1.5)
    body = window.sidebar.native
    target = _scroll_view(ctypes.c_void_p(body.page.view()))
    middle = body.container.mapToGlobal(body.container.rect().center())
    number = macos._send(macos._send(ctypes.c_void_p(int(window.winId())), "window"), "windowNumber",
                         restype=ctypes.c_long)
    box = body.container.geometry()
    box.moveTopLeft(body.container.mapTo(window, box.topLeft() * 0))

    def band(path):
        # (a band across the middle of the Spaces' rows: not the scroll bar, which fades by itself at the bottom)
        image = QImage(str(path))
        if image.isNull():
            return None
        ratio = image.height() / window.height()
        top, high = int((box.top() + box.height() * 0.3) * ratio), int(box.height() * 0.3 * ratio)
        return bytes(image.copy(int((box.left() + 4) * ratio), top, int((box.width() - 8) * ratio), high)
                     .bits().asarray(int((box.width() - 8) * ratio) * high * 4))
    shot = lambda at, name: f"sleep {at}; screencapture -x -o -l {number} {tmp_path}/{name}.png"
    subprocess.run(shot(0, "test"), shell=True)
    if band(tmp_path / "test.png") is None:
        pytest.skip("pictures of the window can't be taken here")
    monkeypatch.setenv("ECLIPSE_GLIDE_SLOWER", "6")  # (long enough for pictures taken by another program)
    _swipe(target, (middle.x(), middle.y()), -12, [], then=0, coast_ms=16, changes=5)  # (a third of the way, let go)
    released = time.perf_counter()
    taking = subprocess.Popen(" & ".join(shot(at, n) for n, at in enumerate((0.15, 0.6, 1.05))) + "; wait", shell=True)
    while time.perf_counter() - released < 1.6:  # (the main thread held: nothing of Qt's or AppKit's is drawn)
        time.sleep(0.005)
    taking.wait()
    import hashlib
    pictures = [band(tmp_path / f"{n}.png") for n in range(3)]
    assert None not in pictures
    assert len({hashlib.sha1(p).hexdigest() for p in pictures}) == 3  # (the Spaces moving all the while)
    assert wait_until(lambda: window.store.active_space is spaces[1], 1.5)  # (and onto the next Space)


def test_a_flicks_long_momentum_doesnt_hold_the_window_back(window, monkeypatch):
    """A trackpad's momentum runs on a second or more after a flick, long after the Space has snapped into place:
    waited out, the window changed Space seconds after the sidebar."""
    from browser import sidebar_native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    _no_app_nap()
    spaces = _spaces(window)
    window.resize(1100, 760)
    window.show()
    window.sidebar.use_native(True)
    wait_until(lambda: False, 0.8)
    body = window.sidebar.native
    target = _scroll_view(ctypes.c_void_p(body.page.view()))
    middle = body.container.mapToGlobal(body.container.rect().center())
    started, changed = time.perf_counter(), []

    def frame():
        if not changed and window.store.active_space is spaces[1]:
            changed.append(time.perf_counter() - started)
    _swipe(target, (middle.x(), middle.y()), -30, [], then=300, coast_ms=1600, frame=frame)
    assert changed, "the window never changed Space"
    assert changed[0] < 0.9, changed[0]  # (the momentum runs till about 1.7 s)


def test_the_spaces_either_side_are_ready_before_you_get_there(window, site, monkeypatch):
    """A tab's page is only made the first time it's shown, so the first switch to a Space after opening Eclipse
    showed its page a second or two late. The Spaces beside the one you're on have theirs made in the background,
    and a swipe heading for a Space starts its page on the way."""
    from browser.models import TODAY, Tab
    monkeypatch.setattr(type(window), "PREPARE_AFTER_MS", 50)
    window._preparing = None
    store = window.store
    while len(store.spaces) < 4:
        store.add_space(f"Space {len(store.spaces) + 1}", "#3b82f6")
    tabs = []
    for n, space in enumerate(store.spaces[:4]):
        tab = Tab(f"{site}/article.html#{n}", f"Page {n}")
        store.add_tab(tab, TODAY, space)
        space.active_tab_id = tab.id
        tabs.append(tab)
    window.activate_tab(tabs[1])
    assert wait_until(lambda: tabs[0].view is not None and tabs[2].view is not None, 3)
    assert tabs[3].view is None  # (two over: not yet)
    assert wait_until(lambda: tabs[2].view.url().toString().endswith("#2"), 5)  # (loading, hidden, before you go)
    # In Low Power Mode, nothing's made ahead
    window.saving_minutes = 5
    window.prepare_space(store.spaces[3])
    assert tabs[3].view is None
    window.saving_minutes = None
    # A swipe heading for a Space whose page was never made: not made on the way (that held the scroll up a third of a
    # second, mid-swipe), only once you've stopped (the native sidebar says where it's heading)
    from browser import sidebar_native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if sidebar_native.available():
        window.sidebar.use_native(True)
        window.sidebar.native._act("heading", {"id": store.spaces[3].id})
        assert tabs[3].view is None


def test_the_windows_colors_follow_a_swipe_as_it_goes(window, monkeypatch):
    """The window kept the Space you were leaving's colors till the scroll had stopped, then faded over: the Spaces
    slid across one background, and then it changed. Now its colors are part way between as the scroll goes."""
    from browser import sidebar_native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    _no_app_nap()
    spaces = _spaces(window)
    window.resize(1100, 760)
    window.show()
    window.sidebar.use_native(True)
    window.switch_space(spaces[0])
    wait_until(lambda: False, 0.8)
    body = window.sidebar.native
    target = _scroll_view(ctypes.c_void_p(body.page.view()))
    middle = body.container.mapToGlobal(body.container.rect().center())
    seen = []

    def frame():
        backdrop = getattr(body, "_space_backdrop", None)
        if backdrop is not None and backdrop.isVisible() and backdrop.themes is not None:
            seen.append(backdrop.mix)
    gaps = []
    # (gently: the colors turn over from 40% to 70% of the way, which a quick swipe can cross between two frames)
    _swipe(target, (middle.x(), middle.y()), -10, gaps, frame=frame, changes=20)
    assert any(0.05 < mix < 0.95 for mix in seen), (  # (part way, on the way)
        f"{len(seen)} looks, at {sorted({round(mix, 2) for mix in seen})}; the longest wait {max(gaps):.0f} ms; "
        f"now on {[s.id for s in spaces].index(window.store.active_space.id)}")
    assert wait_until(lambda: window.store.active_space is spaces[1] and window.theme_space_id == spaces[1].id, 2)
    assert not body._space_backdrop.isVisible()  # (at rest: the window's own colors, nothing over them)


def test_the_sidebars_changes_wait_for_the_spaces_to_stop_scrolling(window, monkeypatch):
    """A page loading in the Space a swipe was heading for sent the sidebar its titles and icons as they came, and
    each redrew every row of every Space under your fingers. Held till the scroll stops (or a while, at most)."""
    from browser import sidebar_native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    monkeypatch.setattr(sidebar_native, "MOST_HELD_MS", 300)
    window.show()
    window.sidebar.use_native(True)
    body = window.sidebar.native
    wait_until(lambda: False, 0.5)
    sent = []
    real = body.page.update
    monkeypatch.setattr(body.page, "update", lambda change: (sent.append(change), real(change)))
    body._act("moving", {"on": True})
    window.store.active_space.name += " (renamed)"
    body.push()
    assert sent == [] and body._held
    body._act("moving", {"on": False})
    assert wait_until(lambda: sent, 1)  # (sent once it stops)
    sent.clear()
    body._act("moving", {"on": True})  # (and a stop never said: let go after a while)
    window.store.active_space.name = window.store.active_space.name.removesuffix(" (renamed)")
    body.push()
    assert sent == [] and wait_until(lambda: sent, 2)


def test_a_swipe_goes_as_far_as_the_fingers_and_glides_on_at_their_speed(window, monkeypatch):
    """The Spaces went as your fingers did for half a Space, then eased to three quarters and stopped, and the system's
    paging crept the rest at a twentieth of the speed: a quick swipe felt like it slowed down. Now they go as far as
    your fingers (a whole Space), and as they let go, glide on at their speed onto the Space."""
    from browser import sidebar_native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    _no_app_nap()
    spaces = _spaces(window)
    window.resize(1100, 760)
    window.show()
    window.sidebar.use_native(True)
    body = window.sidebar.native
    for dx in (-30, -12):  # (a quick swipe, then a gentle one that lets go not halfway over)
        window.switch_space(spaces[0])
        wait_until(lambda: False, 1.0)
        target = _scroll_view(ctypes.c_void_p(body.page.view()))
        middle = body.container.mapToGlobal(body.container.rect().center())
        points, fingers = [], {}
        started = time.perf_counter()
        real = body._scrolled
        monkeypatch.setattr(body, "_scrolled", lambda at, real=real: (points.append((time.perf_counter() - started, at)),
                                                                      real(at)))
        _swipe(target, (middle.x(), middle.y()), dx, [], then=500, coast_ms=8,
               frame=lambda: fingers.setdefault("up", None))
        lifted = 10 * 0.008  # (nine scrolls and the ending, a frame apart)
        if dx == -30:
            # Halfway to nearly there as quick as the fingers go (by speed, not by the clock: a busy Mac tells it later).
            # Held at three quarters, it crept the last of it at a twentieth of their speed, three times as long
            half = next((t for t, at in points if at >= 0.5), None)
            nearly = next((t for t, at in points if at >= 0.95), None)
            assert half is not None and nearly is not None and nearly - half < 0.11, \
                (half, nearly, [(round(t * 1000), round(a, 2)) for t, a in points[:16]])
        else:
            there = next((t for t, at in points if at >= 0.9), None)
            assert there is not None and there - lifted < 0.22, (there, points[-5:])  # (glided on, not crept)
        monkeypatch.setattr(body, "_scrolled", real)
        assert wait_until(lambda: window.store.active_space is spaces[1], 1.5)


def test_a_swipes_landing_fade_is_drawn_by_core_animation(window, monkeypatch, tmp_path):
    """A swipe lands with the window fading over to the Space's colors. Qt's fade (a widget painting a picture of the
    window a little fainter each frame) repainted the whole window every frame, on the main thread: 35–50 ms a frame
    on a big window, for a quarter of a second, just as the next swipe often started. Now the picture's a layer Core
    Animation fades: no widget of Qt's over the window while it fades, and pictures of the window show it where Qt
    drew it (the window as it was, just after; the new Space's colors once it's gone)."""
    import subprocess
    from PyQt6.QtCore import QRect
    from PyQt6.QtGui import QImage
    from PyQt6.QtWidgets import QWidget
    from browser import macos, motion, sidebar_native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available() or motion._native_fade() is None:
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    monkeypatch.setattr(motion, "reduced", lambda: False)
    _no_app_nap()
    spaces = _spaces(window)
    window.resize(1100, 760)
    window.show()
    window.sidebar.use_native(True)
    window.switch_space(spaces[0])
    wait_until(lambda: False, 1.5)
    number = macos._send(macos._send(ctypes.c_void_p(int(window.winId())), "window"), "windowNumber",
                         restype=ctypes.c_long)
    body = window.sidebar.native
    sidebar = QRect(body.container.mapTo(window, body.container.rect().topLeft()), body.container.size())

    def picture(name):
        subprocess.run(["screencapture", "-x", "-o", "-l", str(number), f"{tmp_path}/{name}.png"])
        image = QImage(str(tmp_path / f"{name}.png"))
        return None if image.isNull() else image

    def apart(a, b):
        # (how different two pictures of the window are, out of 255: its own colors, not the native sidebar's rows)
        ratio = a.height() / window.height()
        total = count = 0
        for y in range(10, window.height() - 10, 12):
            for x in range(10, window.width() - 10, 12):
                if sidebar.contains(x, y):
                    continue
                p, q = a.pixelColor(int(x * ratio), int(y * ratio)), b.pixelColor(int(x * ratio), int(y * ratio))
                total += abs(p.red() - q.red()) + abs(p.green() - q.green()) + abs(p.blue() - q.blue())
                count += 3
        return total / count
    before = picture("before")
    if before is None:
        pytest.skip("pictures of the window can't be taken here")
    central = window.centralWidget()
    covers = lambda: [w for w in central.findChildren(QWidget) if type(w).__name__ == "Cover" and w.isVisible()]
    motion.fade_away(window, central, lambda: window._set_active_space(spaces[1]), ms=8000)
    assert covers() == []  # (no picture of Qt's painted over it)
    wait_until(lambda: False, 0.4)  # (Qt has drawn the new colors under it)
    just_after = picture("just_after")
    wait_until(lambda: False, 8.6)
    after = picture("after")
    assert apart(before, after) > 12  # (the Spaces' colors do differ)
    assert apart(before, just_after) < apart(before, after) / 4  # (the picture over it, where Qt drew it)


def test_a_landing_fade_doesnt_cover_the_windows_buttons(window, monkeypatch, tmp_path):
    """The window's buttons are Eclipse's own, beside the central widget: the landing's picture was of that alone,
    laid over them too, so they went out at every swipe and faded back in."""
    import subprocess
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QImage
    from PyQt6.QtWidgets import QWidget
    from browser import macos, motion, sidebar_native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available() or motion._native_fade() is None:
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    monkeypatch.setattr(motion, "reduced", lambda: False)
    window.resize(1100, 760)
    window.show()
    window.sidebar.use_native(True)
    wait_until(lambda: False, 1.0)
    # (something as they are: a widget of the window's own, over the central widget, in a color nothing else has)
    mark = QWidget(window)
    mark.setStyleSheet("background: #00ff00")
    mark.setGeometry(600, 300, 60, 60)
    mark.show()
    mark.raise_()
    number = macos._send(macos._send(ctypes.c_void_p(int(window.winId())), "window"), "windowNumber",
                         restype=ctypes.c_long)

    def color(name):
        wait_until(lambda: False, 0.4)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(number), f"{tmp_path}/{name}.png"])
        image = QImage(str(tmp_path / f"{name}.png"))
        if image.isNull():
            pytest.skip("pictures of the window can't be taken here")
        c = image.pixelColor(QPoint(630, 330) * (image.height() / window.height()))
        return c.red(), c.green(), c.blue()
    for _ in range(10):  # (covered by your windows, it can be a while before a picture of it has the mark)
        before = color("before")
        if before[1] > 200 and before[0] < 100:
            break
        mark.update()
    assert before[1] > 200 and before[0] < 100, before
    motion.fade_away(window, window.centralWidget(), lambda: None, ms=8000)
    during = color("during")
    mark.deleteLater()
    assert max(abs(a - b) for a, b in zip(before, during)) < 12, (before, during)


def test_the_page_left_is_held_and_faded_by_core_animation(window, monkeypatch, tmp_path):
    """Changing Space, the page just left is held over the page area till the new one has drawn, then faded (PageVeil).
    Painted by Qt, each frame of that fade repainted the page area on the main thread, just as the swipe glided on and
    the next began. Now Core Animation holds and fades it: no widget of Qt's shown, and pictures of the window show it
    over the page, its corners rounded as the page's are, till it's faded."""
    import subprocess
    from PyQt6.QtCore import QPoint, QRect
    from PyQt6.QtGui import QColor, QImage, QPixmap
    from browser import macos, motion
    from browser.content import PageVeil, RADIUS, VEIL_FADE_MS
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if motion._native("eclipse_native_hold_picture") is None:
        pytest.skip("the native pages aren't built")
    monkeypatch.setattr(motion, "reduced", lambda: False)
    window.resize(1000, 700)
    window.show()
    wait_until(lambda: False, 0.8)
    number = macos._send(macos._send(ctypes.c_void_p(int(window.winId())), "window"), "windowNumber",
                         restype=ctypes.c_long)

    def picture(name):
        subprocess.run(["screencapture", "-x", "-o", "-l", str(number), f"{tmp_path}/{name}.png"])
        image = QImage(str(tmp_path / f"{name}.png"))
        return None if image.isNull() else image
    content = window.content
    area = QRect(content.mapTo(window, content.stack.geometry().topLeft()), content.stack.size())
    magenta = QPixmap(area.size() * 2)
    magenta.setDevicePixelRatio(2)
    magenta.fill(QColor(255, 0, 255))
    content.veil(magenta, None)  # (to the start view: it fades a moment later)
    veil = content.findChildren(PageVeil)[-1]
    assert veil.held and not veil.isVisible()  # (Core Animation's: no widget painting it)
    shot = picture("held")
    if shot is None:
        pytest.skip("pictures of the window can't be taken here")
    ratio = shot.height() / window.height()
    at = lambda image, p: image.pixelColor(int(p.x() * ratio), int(p.y() * ratio))  # noqa: E731
    middle = at(shot, area.center())
    assert (middle.red(), middle.green(), middle.blue()) == (255, 0, 255)  # over the page area…
    corner = at(shot, area.topLeft() + QPoint(1, 1))
    assert (corner.red(), corner.green(), corner.blue()) != (255, 0, 255)  # …its corners rounded (RADIUS) as the page's
    assert RADIUS > 2
    wait_until(lambda: False, (VEIL_FADE_MS + 600) / 1000)
    gone = at(picture("gone"), area.center())
    assert (gone.red(), gone.green(), gone.blue()) != (255, 0, 255)  # …and faded away


def test_the_page_left_isnt_held_over_a_floating_sidebar(window, site, monkeypatch):
    """The sidebar hidden and out over the page, a swipe landing: the old page's picture, drawn over all Qt draws, covered
    its card and Favorites till it had faded. And the start page left for a tab is held too (the page area went dark)."""
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QColor, QPixmap
    from browser import motion
    from live_helpers import open_page
    held = []
    monkeypatch.setattr(motion, "reduced", lambda: False)
    monkeypatch.setattr(motion, "hold_picture", lambda w, rect, picture, *a, **k: held.append((rect, picture)) or 7)
    monkeypatch.setattr(motion, "fade_held", lambda *a: None)
    window.resize(1000, 700)
    window.show()
    tab = open_page(window, f"{site}/links.html")
    floating = window.floating_sidebar
    window.toggle_sidebar()
    try:
        floating.keep(True)
        assert wait_until(lambda: floating.active and floating.at_rest, 3)
        content = window.content
        page = QPixmap(content.stack.size())
        page.fill(QColor(255, 0, 255))
        held.clear()
        content.veil(page, None)
        rect, picture = held[-1]
        image = picture.toImage()
        middle = floating.card().center() - rect.topLeft()
        assert image.pixelColor(middle).alpha() == 0  # (clear: the sidebar shows)
        assert image.pixelColor(image.width() - 40, 300) == QColor(255, 0, 255)
        assert page.toImage().pixelColor(middle) == QColor(255, 0, 255)  # (the page's own picture, for its preview, whole)
        beside = QPoint(floating.card().right() + 3, middle.y()) - QPoint(rect.x(), 0)
        assert 0 < image.pixelColor(beside).red() < 255  # (its shadow on the page still)
        faded = []
        monkeypatch.setattr(motion, "fade_held", lambda *a: faded.append(a))
        content.veil(page, tab.view)
        faded.clear()
        content.unveil()  # (as when the sidebar slides away: no patch where it was)
        assert len(faded) == 1
        window._show_nothing()
        window.store.active_space.active_tab_id = tab.id
        assert wait_until(lambda: content.empty.isVisible(), 2)
        held.clear()
        window._restore_space_tab()
        assert window.current_tab is tab and len(held) == 1
    finally:
        floating.keep(False)
        window.toggle_sidebar()


def test_spaces_swiped_past_arent_landed_on(window, monkeypatch):
    """The window lands on a Space (its text colors, its tab: some 60 ms) a moment after a swipe brings it there.
    Swiping on through several, each landing held the next swipe up under your fingers, for a Space only passed: now
    only the last is landed on. And a swipe begun meanwhile that comes back to where it was still is."""
    from browser import sidebar_native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    _no_app_nap()
    spaces = _spaces(window)
    assert len(spaces) >= 3
    window.resize(1100, 760)
    window.show()
    window.sidebar.use_native(True)
    window.switch_space(spaces[0])
    assert wait_until(lambda: window.theme_space_id == spaces[0].id, 3)
    wait_until(lambda: False, 0.8)
    body = window.sidebar.native
    target = _scroll_view(ctypes.c_void_p(body.page.view()))
    middle = body.container.mapToGlobal(body.container.rect().center())
    at = (middle.x(), middle.y())
    landed, real = [], window.apply_theme
    monkeypatch.setattr(window, "apply_theme", lambda: (landed.append(window.store.active_space.id), real()))
    for _ in range(2):  # (the second about 80 ms after the first has changed Space, as swiped for real)
        _swipe(target, at, -30, [], then=90, coast_ms=120)
    assert wait_until(lambda: window.store.active_space is spaces[2], 2)
    assert wait_until(lambda: window.theme_space_id == spaces[2].id, 2)  # (the last one is, soon)
    wait_until(lambda: False, 0.5)
    assert landed == [spaces[2].id]
    # Swiped back one, then a touch that starts a swipe and goes nowhere, before it has landed
    landed.clear()
    _swipe(target, at, 30, [], then=40, coast_ms=120)
    assert wait_until(lambda: window.store.active_space is spaces[1], 2) and landed == []  # (a slow Mac takes a while)
    body._act("moving", {"on": True})
    body._act("moving", {"on": False})
    assert wait_until(lambda: window.theme_space_id == spaces[1].id, 2)
    wait_until(lambda: False, 0.5)
    assert landed == [spaces[1].id]


def test_the_space_buttons_follow_a_swipe_as_it_goes(window, monkeypatch):
    """The buttons at the bottom lit the Space you're in once the window had landed on it: waiting till you've stopped
    swiping, that was seconds behind after several quick swipes. They follow the Spaces' own scroll now."""
    from browser import sidebar_native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    _no_app_nap()
    spaces = _spaces(window)
    window.resize(1100, 760)
    window.show()
    window.sidebar.use_native(True)
    window.switch_space(spaces[0])
    assert wait_until(lambda: window.theme_space_id == spaces[0].id, 3)
    wait_until(lambda: False, 0.8)
    body = window.sidebar.native

    def lit():
        return [spaces.index(b.space) for b in window.sidebar.space_buttons if b.property("selected")]
    target = _scroll_view(ctypes.c_void_p(body.page.view()))
    middle = body.container.mapToGlobal(body.container.rect().center())
    at = (middle.x(), middle.y())
    assert lit() == [0]
    landed, real = [], window.apply_theme
    monkeypatch.setattr(window, "apply_theme", lambda: (landed.append(1), real()))
    for n in (1, 2):  # (quick swipes, one after another: lit as each gets there, before the window lands on any)
        _swipe(target, at, -30, [], then=0, coast_ms=80)
        assert lit() == [n] and not landed, (n, lit(), landed)
        wait_until(lambda: False, 0.11)
    assert wait_until(lambda: window.theme_space_id == spaces[2].id, 3)
    assert lit() == [2]
    # Turned back part way: lit as it passes the middle, and back again
    body._scrolled(1.4)
    assert lit() == [1]
    body._scrolled(2.0)
    assert lit() == [2]
    # A click: lit at once, and not each Space it scrolls past
    seen = []
    window.switch_space(spaces[0])
    assert lit() == [0]
    assert not wait_until(lambda: seen.append(lit()) or lit() != [0], 1.0), seen[-1]


def test_the_next_spaces_pictures_are_only_made_once_a_slide_needs_them(window, monkeypatch):
    """The native sidebar's own swipes use none: making them anyway held the app up 160 ms, 4 seconds into a launch."""
    from browser import sidebar_native
    from browser.space_slide import slide_pictures, space_pictures
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    _spaces(window)
    window.store.settings["prepare_spaces"] = True
    window.sidebar.use_native(True)
    pictures = space_pictures(window)
    monkeypatch.setattr(pictures, "_quiet", lambda: True)
    pictures.prepare()
    assert not pictures.kept
    slide_pictures(window).prepare()  # (a swipe over the Favorites or the Space buttons)
    assert pictures.kept


def test_making_a_sidebar_opens_no_window_of_its_own(window, qapp):
    """The tidy button was shown before it was in the sidebar: macOS made it a window, at every launch."""
    from PyQt6.QtCore import QEvent, QObject
    from browser.sidebar import Sidebar
    shown = []

    class Watch(QObject):
        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.Show and getattr(obj, "isWindow", lambda: False)():
                shown.append(type(obj).__name__)
            return False
    watch = Watch()
    qapp.installEventFilter(watch)
    try:
        Sidebar(window).deleteLater()
    finally:
        qapp.removeEventFilter(watch)
    assert shown == []

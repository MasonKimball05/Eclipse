# How smooth a swipe between Spaces is with real pages open: how long the main thread is held up, frame by frame,
# while the native sidebar's scroll runs (AppKit draws each of its frames on the main thread, Python and Qt's too:
# a 40 ms piece of Python there is two or three frames the scroll never draws), and which of the window's own steps
# took that time. Only run when asked (it measures; it doesn't pass or fail on how smooth):
#   ECLIPSE_SWIPE_BENCH=results.json pytest tests/live/test_swipe_smoothness.py --live

import ctypes
import functools
import json
import os
import statistics
import time

import pytest

from tests.live.test_native_swipe import _scroll_view, _swipe
from tests.live.test_spaces_benchmark import _no_app_nap, wait_until

FRAME_MS = 1000 / 60
SWIPES = int(os.environ.get("ECLIPSE_SWIPES", "8"))


def _timed(window, log):
    """The window's steps a swipe sets off, each timed into `log` while it runs ([name, ms, started])."""
    targets = [(window, "prepare_space"), (window, "switch_space"), (window, "_set_active_space"),
               (window, "_restore_space_tab"), (window, "apply_theme"), (window, "activate_tab"),
               (window, "_ensure_view"), (window, "create_view"), (window.sidebar.native, "push"),
               (window.sidebar.native, "refresh"), (window.sidebar, "update_selection"), (window.sidebar, "rebuild"),
               (window, "setStyleSheet"), (window.centralWidget(), "grab"), (window.sidebar.native, "window_themed"),
               (window.sidebar.native, "_scrolled"), (window.sidebar.native, "_on_action"),
               (window, "grab"), (window.sidebar, "_rebuild_switcher"), (window.sidebar, "update_nav"),
               (window.sidebar, "update_selection")]
    from browser import motion
    originals = []
    for owner, name in targets:
        original = getattr(owner, name, None)
        if original is None:
            continue

        def wrapped(*args, __original=original, __name=name, **kwargs):
            started = time.perf_counter()
            try:
                return __original(*args, **kwargs)
            finally:
                log.append([__name, (time.perf_counter() - started) * 1000, started])
        setattr(owner, name, functools.wraps(original)(wrapped))
        originals.append((owner, name))
    import gc
    collecting = {}

    def collected(phase, info):
        if phase == "start":
            collecting["at"] = time.perf_counter()
        elif "at" in collecting:
            log.append([f"gc{info.get('generation')}", (time.perf_counter() - collecting.pop("at")) * 1000,
                        time.perf_counter()])
    gc.callbacks.append(collected)
    real = motion.crossfade

    def crossfade(host, widget, change, *args, **kwargs):
        started = time.perf_counter()
        try:
            return real(host, widget, change, *args, **kwargs)
        finally:
            log.append(["crossfade", (time.perf_counter() - started) * 1000, started])
    motion.crossfade = crossfade
    real_native = motion._native_fade

    def native_fade():
        fade = real_native()
        if fade is None:
            return None

        def timed(*args):
            started = time.perf_counter()
            try:
                return fade(*args)
            finally:
                log.append(["native_fade", (time.perf_counter() - started) * 1000, started])
        return timed
    motion._native_fade = native_fade
    import browser.native as native_module
    real_retheme = native_module.retheme

    def retheme(*args, **kwargs):
        started = time.perf_counter()
        try:
            return real_retheme(*args, **kwargs)
        finally:
            log.append(["native.retheme", (time.perf_counter() - started) * 1000, started])
    native_module.retheme = retheme
    return lambda: ([owner.__dict__.pop(name, None) for owner, name in originals],
                    setattr(motion, "crossfade", real), setattr(motion, "_native_fade", real_native),
                    setattr(native_module, "retheme", real_retheme), gc.callbacks.remove(collected))


@pytest.mark.skipif(not os.environ.get("ECLIPSE_SWIPE_BENCH"), reason="a benchmark: ECLIPSE_SWIPE_BENCH=results.json")
def test_swipes_between_spaces_with_pages_open(window, site, monkeypatch):
    from browser import sidebar_native
    from browser.models import TODAY, Tab
    from tests.live.live_helpers import loaded
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    _no_app_nap()
    store = window.store
    colors = ["#3b82f6", "#f59e0b", "#10b981", "#ec4899"]
    while len(store.spaces) < 4:
        store.add_space(f"Space {len(store.spaces) + 1}", colors[len(store.spaces)])
    spaces = store.spaces[:4]
    pages = ["article.html", "long.html", "mail.html", "youtube.html"]
    for n, space in enumerate(spaces):
        space.theme = {"colors": [colors[n]], "intensity": 0.6}
        for i in range(int(os.environ.get("ECLIPSE_SWIPE_TABS", "12"))):  # (yours may have hundreds)
            store.add_tab(Tab(f"{site}/{pages[(n + i) % 4]}?{n}-{i}", f"Tab {i} in {space.name}"), TODAY, space)
    wide, high = (int(n) for n in os.environ.get("ECLIPSE_SWIPE_WINDOW", "1200x800").split("x"))
    window.resize(wide, high)
    window.show()
    window.sidebar.use_native(True)
    # Each Space's tab shown once (its page made and loaded), as after using Eclipse a while
    for space in spaces:
        window.switch_space(space)
        wait_until(lambda: window.store.active_space is space, 2)
        tab = next(t for t in space.today)
        window.activate_tab(tab)
        loaded(tab.view, 10)
    if os.environ.get("ECLIPSE_SETTLE_MS"):  # (how long a swipe's landing waits for another: to compare)
        from browser import window_switching as window_module
        monkeypatch.setattr(window_module, "SWIPE_SETTLE_MS", int(os.environ["ECLIPSE_SETTLE_MS"]))
    if os.environ.get("ECLIPSE_SWIPE_BLANK"):  # (no page open in any Space: swiped through, as many are)
        for space in spaces:
            window.switch_space(space)
            wait_until(lambda: window.store.active_space is space, 2)
            window._show_nothing()
            space.active_tab_id = None
        window._mru.clear()
    window.switch_space(spaces[0])
    wait_until(lambda: False, 1.5)
    body = window.sidebar.native
    target = _scroll_view(ctypes.c_void_p(body.page.view()))
    middle = body.container.mapToGlobal(body.container.rect().center())
    if os.environ.get("ECLIPSE_SWIPE_READY"):  # (a file said once it's ready to swipe: for sampling it from outside)
        with open(os.environ["ECLIPSE_SWIPE_READY"], "w") as f:
            f.write(str(os.getpid()))
        wait_until(lambda: False, 1.5)
    if os.environ.get("ECLIPSE_SWIPE_SHOTS"):  # (pictures of the window at rest and part way through a swipe)
        import subprocess
        folder = os.environ["ECLIPSE_SWIPE_SHOTS"]
        number = int(window.winId())
        from browser import macos
        handle = macos._send(ctypes.c_void_p(number), "window")
        wid = macos._send(handle, "windowNumber", restype=ctypes.c_long)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(wid), f"{folder}/rest.png"])
        shots = []
        _swipe(target, (middle.x(), middle.y()), -30, [], then=0, coast_ms=8,
               frame=lambda: len(shots) < 1 and time.perf_counter() and None)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(wid), f"{folder}/mid.png"])
        wait_until(lambda: False, 1.2)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(wid), f"{folder}/landed.png"])
    if os.environ.get("ECLIPSE_NO_BACKDROP"):  # (the window's colors not following the scroll: to compare)
        monkeypatch.setattr(window.sidebar.native, "_scrolled", lambda at: None)
    if os.environ.get("ECLIPSE_CLEAR_ROWS"):  # (the hidden Qt rows gone: what they cost a change of colors)
        window.sidebar.pinned.set_tabs([])
        window.sidebar.today.set_tabs([])
    if os.environ.get("ECLIPSE_SWIPE_WIDGETS"):  # (how many widgets the window has: a stylesheet change re-styles each)
        from collections import Counter
        from PyQt6.QtWidgets import QWidget
        found = window.findChildren(QWidget)
        with open(os.environ["ECLIPSE_SWIPE_WIDGETS"], "w") as f:
            json.dump({"total": len(found), "hidden": sum(not w.isVisible() for w in found),
                       "kinds": Counter(type(w).__name__ for w in found).most_common(12)}, f)
    if os.environ.get("ECLIPSE_QT_VEIL"):  # (the page left faded by Qt, as it was: to compare)
        from browser import motion
        monkeypatch.setattr(motion, "hold_picture", lambda *args, **kwargs: 0)
    if os.environ.get("ECLIPSE_QT_FADE"):  # (the landing's fade drawn by Qt, as it was: to compare)
        from browser import motion
        monkeypatch.setattr(motion, "_native_fade", lambda: None)
    log, results = [], []
    undo = _timed(window, log)
    import cProfile
    profile = cProfile.Profile() if os.environ.get("ECLIPSE_SWIPE_PROFILE") else None
    if profile is not None:
        profile.enable()
    try:
        for n in range(SWIPES):
            going = -1 if n % 6 < 3 else 1  # (three over, three back, …)
            log.clear()
            gaps = []
            left = window.store.active_space
            started = time.perf_counter()
            times = []
            chained = os.environ.get("ECLIPSE_SWIPE_CHAINED")  # (the next swipe 80 ms after, as when swiping on through)
            _swipe(target, (middle.x(), middle.y()), 30 * going, gaps, then=90 if chained else 700,
                   **({"coast_ms": 120} if chained else {}),
                   frame=lambda: times.append((time.perf_counter() - started) * 1000))
            assert window.store.active_space is not left, f"swipe {n} didn't change Space: nothing to measure"
            steps = sorted(((name, round(ms, 1), round((at - started) * 1000)) for name, ms, at in log),
                           key=lambda s: s[2])
            results.append({"max_ms": round(max(gaps), 1), "late_frames": sum(g > FRAME_MS * 1.5 for g in gaps),
                            "frames_over_33": sum(g > 33 for g in gaps), "median": round(statistics.median(gaps), 2),
                            "worst": sorted((round(g, 1) for g in gaps), reverse=True)[:6],
                            "late_at": [(round(t - g), round(g)) for g, t in zip(gaps, times) if g > FRAME_MS * 1.5],
                            # (the main thread's work while the scroll runs: every wait over a millisecond, added up)
                            "busy_in_scroll": round(sum(g for g, t in zip(gaps, times) if g > 1 and t < 480), 1),
                            "busy_after": round(sum(g for g, t in zip(gaps, times) if g > 1 and t >= 480), 1),
                            "after_frames": [(round(t - g), round(g, 1)) for g, t in zip(gaps, times) if g > 1 and t >= 480],
                            "frames": [(round(t - g), round(g, 1)) for g, t in zip(gaps, times) if g > 1],
                            "all_steps": steps, "fingers_ms": round(sum(g for g, t in zip(gaps, times) if g > 1 and t - g < 72), 1),
                            "fingers_max": round(max(g for g, t in zip(gaps, times) if t - g < 72), 1),
                            "landed_on": window.store.active_space.name,
                            "steps": [s for s in steps if s[1] > 2 or s[0].startswith("gc")]})
    finally:
        undo()
        if profile is not None:
            profile.disable()
            profile.dump_stats(os.environ["ECLIPSE_SWIPE_PROFILE"])
    with open(os.environ["ECLIPSE_SWIPE_BENCH"], "w") as f:
        json.dump(results, f, indent=1)

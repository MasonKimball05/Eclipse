"""Low Memory Mode, and pages let go without leaving their last picture in memory (letting_go.py)."""
import sys
import time

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QEvent
from PyQt6.QtWebEngineCore import QWebEnginePage

from PyQt6.QtWidgets import QApplication

from browser.webview import WebView
from live_helpers import loaded, open_page, pause, run_js, wait_until

mac_only = pytest.mark.skipif(sys.platform != "darwin", reason="the pictures are only left behind on a Mac")
DISCARDED = QWebEnginePage.LifecycleState.Discarded


def gone(view):
    def look():
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)  # (the tests run no event loop of their own)
        return sip.isdeleted(view)
    return look


@mac_only
def test_a_closed_page_is_gone_from_sight_at_once_and_for_good_soon(window, site):
    open_page(window, f"{site}/index.html")
    tab = open_page(window, f"{site}/links.html")
    view = tab.view
    said = []
    view.page().titleChanged.connect(said.append)
    window.close_tab(tab)
    assert tab.view is None and window.letting_go.holds(view, closing=True)
    assert not view.isVisible() or view.width() == 40
    before = len(list(window.store.all_tabs()))
    view.page().runJavaScript("document.title = 'Still here'; window.open('about:blank'); alert('hello'); location = '/index.html'")
    pause(0.4)
    assert not said and len(list(window.store.all_tabs())) == before  # (it can't tell, ask or open anything any more)
    assert wait_until(gone(view), 5)
    assert window.letting_go.going == [] and window.letting_go.waiting == []


@mac_only
def test_a_sleeping_page_hears_nothing_and_comes_back_as_it_was_if_clicked_meanwhile(window, site):
    tab = open_page(window, f"{site}/links.html")
    run_js(tab.view, "window.kept = 'as it was'; window.seen = []; document.addEventListener('visibilitychange', "
                     "() => seen.push(document.visibilityState)); 1", 0)
    open_page(window, f"{site}/index.html")
    pause(0.3)
    run_js(tab.view, "window.seen = []; 1", 0)
    view = tab.view
    window.put_to_sleep(tab)
    assert window.is_sleeping(tab)  # (as good as)
    assert tab not in list(window.resting_tabs())
    pause(0.8)
    assert view.isVisible() and view.width() == 40
    assert run_js(view, "[document.hidden, document.visibilityState, seen.length]", 0) == [True, "hidden", 0]
    assert wait_until(lambda: run_js(view, "document.documentElement.lastElementChild.tagName", 0) == "DIV", 2)  # (repainting)
    window.activate_tab(tab)
    assert not window.is_sleeping(tab) and tab.view is view
    pause(0.4)
    assert run_js(view, "[window.kept, document.hidden, document.visibilityState, seen.length, "
                        "document.documentElement.lastElementChild.tagName]", 0) \
        == ["as it was", False, "visible", 1, "BODY"]
    assert view.width() > 300
    pause(1.5)
    assert view.page().lifecycleState() != DISCARDED  # (what was under way doesn't finish later)


@mac_only
def test_a_page_put_to_sleep_does_sleep_and_wakes_its_own_size(window, site):
    tab = open_page(window, f"{site}/links.html")
    open_page(window, f"{site}/index.html")
    window.put_to_sleep(tab)
    assert wait_until(lambda: tab.view.page().lifecycleState() == DISCARDED, 4)
    assert not window.letting_go.holds(tab.view) and window.content.stack.indexOf(tab.view) >= 0
    window.activate_tab(tab)
    assert wait_until(lambda: loaded(tab.view), 5) and tab.view.width() > 300


@mac_only
def test_a_page_wanted_back_is_where_you_had_scrolled_to(window, site):
    tab = open_page(window, f"{site}/long.html")
    run_js(tab.view, "const d = document.createElement('div'); d.id = 'inner'; d.style.cssText = 'height:200px;overflow:auto';"
                     "d.innerHTML = '<p>' + 'some words that wrap '.repeat(2000); document.body.prepend(d); "
                     "d.scrollTop = 700; window.scrollTo(0, 900); 1", 0)
    where = "[Math.round(scrollY), document.getElementById('inner').scrollTop]"
    before = run_js(tab.view, where, 0)
    assert before[1] == 700 and before[0] > 0
    open_page(window, f"{site}/index.html")
    window.put_to_sleep(tab)
    pause(1.1)
    assert tab.view.width() == 40
    told = []
    tab.changed.connect(lambda: told.append(1))
    window.activate_tab(tab)
    assert told
    assert wait_until(lambda: run_js(tab.view, where, 0) == before, 3)


@mac_only
def test_quitting_with_pages_on_their_way(window, site):
    """The going ones' pages are deleted with everything else, once each, before their profile."""
    asleep, closed = open_page(window, f"{site}/links.html"), open_page(window, f"{site}/article.html")
    open_page(window, f"{site}/index.html")
    views = [asleep.view, closed.view]
    window.put_to_sleep(asleep)
    window.close_tab(closed)
    window.letting_go.shutdown()
    assert sip.isdeleted(views[1]) and not sip.isdeleted(views[0])  # (the tab's own goes with its tab, as ever)
    pause(1.8)  # (and what was under way does nothing)
    # (the window's own shutdown, as the fixture ends, does the rest)


@mac_only
def test_closing_a_tab_on_its_way_to_sleep(window, site):
    tab = open_page(window, f"{site}/links.html")
    open_page(window, f"{site}/index.html")
    view = tab.view
    window.put_to_sleep(tab)
    pause(0.3)
    window.close_tab(tab)
    assert tab.view is None and window.letting_go.holds(view, closing=True)
    assert wait_until(gone(view), 5)


def test_a_private_page_doesnt_outlast_its_window(window, site):
    private = window.private.new_window(f"{site}/index.html")
    assert wait_until(lambda: [v for v in private.findChildren(WebView) if loaded(v)], 5)
    views = private.findChildren(WebView)
    private.close()
    assert not any(window.letting_go.holds(v) for v in views if not sip.isdeleted(v))
    assert all([wait_until(gone(v), 3) for v in views])


@mac_only
def test_closing_a_great_many_tabs_doesnt_leave_them_waiting(window, site):
    from browser import letting_go
    tabs = [open_page(window, f"{site}/index.html?{i}") for i in range(4)]
    views = [t.view for t in tabs]
    was = letting_go.MOST_CLOSING
    letting_go.MOST_CLOSING = 2
    try:
        for tab in tabs:
            window.close_tab(tab)
        assert len(window.letting_go.going) == 2 and not window.letting_go.waiting
        assert all(wait_until(gone(v), 5) for v in views)
    finally:
        letting_go.MOST_CLOSING = was


def test_low_memory_mode_keeps_only_a_few_tabs_awake(window, site):
    from browser import low_memory, memory
    feature = window.feature("low_memory")
    tabs = [open_page(window, f"{site}/index.html?{i}") for i in range(8)]
    now = time.time()
    for i, tab in enumerate(tabs):
        tab.last_active = now - 200 + i * 10
    assert feature.check() == 0  # (off)
    typed = tabs[0]
    run_js(typed.view, "const t = document.createElement('textarea'); document.body.appendChild(t); "
                       "t.value = 'half a comment'; 1", 0)
    window.store.settings[low_memory.SETTING] = True
    try:
        feature.setting_changed()  # (tabs[7] is the one you're on; four behind it stay awake)
        assert memory.light and memory.kept(40, 20) == 20
        assert wait_until(lambda: [window.is_sleeping(t) for t in tabs] == [False] + [True] * 2 + [False] * 5, 4)
        assert wait_until(lambda: feature.declined, 4) and feature.check() == 0  # (the one half typed isn't asked again)
        tabs[5].last_active = now - 6 * 60  # (one of the few, but not looked at for five minutes)
        tabs[6].last_active = now
        feature.check()
        assert wait_until(lambda: window.is_sleeping(tabs[5]), 4) and not window.is_sleeping(tabs[6])
        window.wake_ahead(tabs[5])  # (the pointer resting on it wakes nothing)
        assert window.is_sleeping(tabs[5])
    finally:
        window.store.settings[low_memory.SETTING] = False
        feature.setting_changed()
    assert not memory.light and not feature.timer.isActive()


def test_both_switches_are_in_settings(window):
    window.open_settings()
    from PyQt6.QtWidgets import QLabel
    words = [label.text() for label in window._settings.findChildren(QLabel)]
    if not words:
        pytest.skip("the Mac's own Settings has no Qt labels")
    assert "Low Memory Mode" in words
    assert any(w.startswith("Limit animations") for w in words)


@mac_only
def test_the_native_glide_can_be_limited_to_60(window):
    from browser import native
    if not native.available():
        pytest.skip("the native library isn't built")
    feature = window.feature("limit_frames")
    window.store.settings["limit_frames"] = True
    assert feature.setting_changed()
    window.store.settings["limit_frames"] = False
    assert not feature.setting_changed()

"""New since you were here: what was added to a page while you were away is tinted, and nothing else is."""
import os
import time

import pytest

from browser import since
from live_helpers import open_page, pause, run_js, wait_until

DAY = 86_400
TINTED = "CSS.highlights.has('eclipse-new') ? CSS.highlights.get('eclipse-new').size : 0"


@pytest.fixture
def feature(window, site):
    found = window.feature("since")
    found._timer.stop()
    window.page_index.clear()
    yield found
    window.page_index.clear()
    for name in (since.SETTING, since.OFF_SETTING):
        window.store.settings.pop(name, None)
    found.visits.clear()
    found._timer.start()


def look(feature, tab):
    """What it sees now, without waiting for its timer."""
    feature._soon.stop()
    feature.look(tab)
    assert wait_until(lambda: tab.id in feature.visits and feature.visits[tab.id].looked, 5)
    pause(0.1)
    return feature.visits[tab.id]


def away(window, feature, tab, seconds=DAY):
    """As if you were last on the page `seconds` ago."""
    index, key = window.page_index, since.page_key(tab.url)
    assert wait_until(lambda: index.seen(key)[3], 5)
    index._writes.put(("still_seen", key, time.time() - seconds))
    assert wait_until(lambda: time.time() - index.seen(key)[3] > seconds - 60, 5)


def thread(window, site, many):
    """The same page, with `many` comments on it."""
    tab = window.current_tab
    if tab is None or "thread.html" not in tab.url:
        tab = open_page(window, f"{site}/thread.html")
    run_js(tab.view, f"localStorage.many = {many}; 1", 0)
    tab.view.reload()
    pause(0.1)
    assert wait_until(lambda: not tab.loading and run_js(tab.view, "document.querySelectorAll('p').length") == many, 5)
    return tab


@pytest.fixture
def read(window, site, feature):
    """A thread read a day ago, with three more comments on it now."""
    tab = thread(window, site, 12)
    visit = look(feature, tab)
    assert not visit.new and feature.chip.isHidden()  # (the first time: nothing to go by)
    away(window, feature, tab)
    thread(window, site, 15)
    yield tab
    if window.store.locate(tab):
        run_js(tab.view, "localStorage.clear(); 1")
        window.close_tab(tab)


def test_whats_been_added_is_tinted(window, read, feature):
    visit = look(feature, read)
    assert visit.count == 3 and feature.chip.text() == "3 new" and not feature.chip.isHidden()
    assert "yesterday" in feature.chip.toolTip()
    assert run_js(read.view, "document.documentElement.outerHTML.includes('eclipse')") is False  # (the page is as it was)
    from browser.since import WORLD
    got = []
    read.view.page().runJavaScript(TINTED, WORLD, got.append)
    assert wait_until(lambda: got, 3) and got[0] == 9  # (three pieces of text in each: before, in and after its <b>)
    feature.next()
    assert wait_until(lambda: run_js(read.view, "(() => { const r = document.querySelector('#c12')"
                                                ".getBoundingClientRect(); return r.top > 0 && r.bottom < innerHeight; })()"), 4)
    if shots := os.environ.get("NATIVE_SHOTS"):
        pause(0.6)
        window.grab().save(f"{shots}/since.png")
    names = [row[0] for row in feature.commands()]
    assert names == ["Go to What's New Since You Were Here", "Hide What's New on This Page"]


def test_loaded_again_in_the_same_visit_its_still_new(window, site, read, feature):
    look(feature, read)
    thread(window, site, 15)
    assert look(feature, read).count == 3
    away(window, feature, read)  # and the next day, it's been seen
    thread(window, site, 15)
    assert look(feature, read).count == 0 and feature.chip.isHidden()


def test_what_comes_while_youre_there_isnt_new(window, read, feature):
    visit = look(feature, read)
    visit.came -= 60
    run_js(read.view, "say(20); say(21); 1", 0)
    feature.look(read)
    pause(0.3)
    assert visit.count == 3 and len(visit.seen) == 17
    run_js(read.view, "document.querySelector('#c13').remove(); 1", 0)
    feature.look(read)
    assert wait_until(lambda: visit.count == 2, 3) and feature.chip.text() == "2 new"


def test_banners_and_whats_hidden_arent_new(window, site, read, feature):
    """What a site puts over its pages, and what isn't shown, isn't something new on the page."""
    tab, visit = read, look(feature, read)
    had = visit.count
    run_js(tab.view, """document.querySelector('p').insertAdjacentHTML('beforebegin',
        '<div id="centralNotice"><style>' + '.a { color: red } '.repeat(2000) + '</style><div>Please give two dollars and seventy-five cents</div></div>' +
        '<dialog><div>Other ways you could be giving today</div></dialog>' +
        '<div style="display:none"><div>Nobody can see these words at all</div></div>' +
        '<div>These words can be seen by everybody</div>'); 1""", 0)
    feature.look(tab)
    assert wait_until(lambda: visit.count == had + 1, 5)


def test_lists_of_other_pages_arent_new(window, read, feature):
    """What a site suggests beside a page is something else every time."""
    visit = look(feature, read)
    had = visit.count
    run_js(read.view, """document.querySelector('p').insertAdjacentHTML('beforebegin',
        '<div id="related"><a href="#a">Another story you might like to read</a></div>' +
        '<div class="post-recommendations"><a href="#b">People also read this other story</a></div>' +
        '<div class="unrelated">These words can be seen by everybody</div>'); 1""", 0)
    feature.look(read)
    assert wait_until(lambda: visit.count == had + 1, 5)


def test_left_open_overnight_its_another_visit(window, read, feature):
    visit = look(feature, read)
    assert visit.count == 3
    away(window, feature, read)
    visit.last -= DAY
    run_js(read.view, "say(20); 1", 0)
    assert look(feature, read) is not visit and feature.visits[read.id].count == 1


def test_hidden_or_off_for_the_site(window, site, read, feature):
    from PyQt6.QtWidgets import QMenu
    look(feature, read)
    menu = feature.fill_menu(QMenu())
    assert [a.text() for a in menu.actions()] == ["Next New Part", "Hide on This Page", "Never on 127.0.0.1"] or \
        menu.actions()[2].text().startswith("Never on 127.0.0.1")
    feature.hide()
    assert feature.chip.isHidden() and not feature.commands()
    feature.look(read)
    pause(0.3)
    assert feature.chip.isHidden()
    feature.off_here()
    assert not feature._wanted(read)
    window.store.settings.pop(since.OFF_SETTING)
    assert feature._wanted(read)
    window.store.settings[since.SETTING] = False
    assert not feature._wanted(read)


def test_forgotten_with_the_page_and_the_history(window, read, feature):
    look(feature, read)
    index, key = window.page_index, since.page_key(read.url)
    assert wait_until(lambda: index.seen(key)[3], 3)
    index.forget_url(read.url + "#c3")
    assert wait_until(lambda: not index.seen(key)[3], 3)
    feature.visits.clear()
    look(feature, read)
    assert wait_until(lambda: index.seen(key)[3], 3)
    index.clear()
    assert wait_until(lambda: not index.seen(key)[3], 3)


def test_going_to_one_thats_cut_short_doesnt_scroll_it(window, read, feature):
    """A title cut off at three lines (YouTube's) was scrolled inside its own box, to its middle: the top of it was gone."""
    visit = look(feature, read)
    had = visit.count
    run_js(read.view, """document.querySelector('p').insertAdjacentHTML('beforebegin',
        '<h3 id="cut" style="width: 120px; font: 16px/20px sans-serif; height: 60px; overflow: hidden; margin: 1500px 0"><a href="#a">' +
        'A title that is a good deal longer than the three lines there are for it here, and goes on and on for many more' +
        '</a></h3>'); 1""", 0)
    feature.look(read)
    assert wait_until(lambda: visit.count == had + 1, 5)
    feature.next()
    assert wait_until(lambda: run_js(read.view, "(() => { const r = document.querySelector('#cut')"
                                                ".getBoundingClientRect(); return r.top > 0 && r.bottom < innerHeight; })()"), 4)
    pause(0.4)
    assert run_js(read.view, "document.querySelector('#cut').scrollTop") == 0

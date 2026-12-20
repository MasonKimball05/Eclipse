# Focus sessions and pages that were open before they started, a session started over another, and what plays in a
# window you close.

import time

import pytest
from PyQt6.QtCore import QUrl
from PyQt6.QtWidgets import QMenu

from browser import macos
from live_helpers import open_page, pause, run_js, wait_until


def kept_away(tab):
    return getattr(tab.view.page(), "eclipse_blocked", None)


def back(tab):
    return lambda: not kept_away(tab) and tab.view.url().path() == "/index.html"


@pytest.fixture
def focus(window, monkeypatch):
    """(the focus feature, what was said about sites kept away)"""
    feature = window.feature("focus")
    said, toast = [], window.toast
    monkeypatch.setattr(window, "toast", lambda text, *a, **k: (said.append(text), toast(text, *a, **k))[1])
    yield feature, said
    window.store.settings.pop("focus_session", None)
    feature._kept.clear()
    feature.allowed.clear()
    feature.tick()


def two_pages(window, site):
    """A page at 127.0.0.1 and one at localhost: two sites, to keep one away and not the other."""
    return (open_page(window, f"{site}/index.html"),
            open_page(window, f"{site}/index.html".replace("127.0.0.1", "localhost")))


def test_a_distracting_tab_open_before_the_session_is_kept_away_once_you_go_to_it(window, site, focus):
    feature, said = focus
    distracting, work = two_pages(window, site)
    feature.start(50, ["127.0.0.1"], window.store.active_space)
    assert not kept_away(distracting) and not kept_away(work)  # (in the background it keeps its place)
    window.activate_tab(distracting)
    assert kept_away(distracting) == f"{site}/index.html"
    pause(0.5)
    window.activate_tab(work)
    window.activate_tab(distracting)  # (there already: not drawn, or said, again)
    assert sum("kept away" in text for text in said) == 1, said
    assert not kept_away(work)
    # Open Anyway holds as you go between tabs
    feature.open_anyway(distracting.view.page(), QUrl(kept_away(distracting)))
    assert wait_until(back(distracting), 5)
    window.activate_tab(work)
    window.activate_tab(distracting)
    pause(0.5)
    assert back(distracting)()
    window.close_tab(distracting)
    window.close_tab(work)


def test_split_views_other_pane_is_kept_away_too(window, site, focus):
    feature, _said = focus
    distracting, work = two_pages(window, site)
    window.add_to_split(distracting, work)
    window.activate_tab(work)
    assert window.current_tab is work and window.store.split_of(work)
    feature.start(50, ["127.0.0.1"], window.store.active_space)
    assert kept_away(distracting) and not kept_away(work)
    feature.end(early=True)
    assert wait_until(back(distracting), 5)
    window.close_tab(distracting)
    window.close_tab(work)


def test_a_session_started_over_another_brings_back_what_only_the_first_kept_away(window, site, focus):
    feature, said = focus
    first, second = two_pages(window, site)
    feature.start(50, ["127.0.0.1", "localhost"], window.store.active_space)
    window.activate_tab(first)
    assert kept_away(first) and kept_away(second)
    feature.start(25, ["localhost"], window.store.active_space)  # (at once: the quiet pages may not be drawn yet)
    assert wait_until(back(first), 5)
    assert kept_away(second)
    feature.start(1, ["localhost"], window.store.active_space)
    assert said[-1].startswith("Focusing for 1 minute in")
    feature.end(early=True)
    assert wait_until(back(second), 5)
    assert not feature._kept
    window.close_tab(first)
    window.close_tab(second)


def test_a_page_kept_away_that_went_elsewhere_stays_there_when_the_session_ends(window, site, focus):
    feature, _said = focus
    tab = open_page(window, f"{site}/index.html")
    feature.start(50, ["127.0.0.1"], window.store.active_space)
    assert kept_away(tab)
    pause(0.5)
    elsewhere = f"{site}/links.html".replace("127.0.0.1", "localhost")
    tab.view.load(QUrl(elsewhere))
    assert wait_until(lambda: tab.url == elsewhere and not kept_away(tab), 5)
    feature.end(early=True)
    pause(0.5)
    assert tab.view.url().toString() == elsewhere
    window.close_tab(tab)


def test_closing_the_window_stops_sound_the_page_made_itself(window, site):
    """new Audio() is never in the document, so looking through the document missed it: here two at once, on a page
    that has a player of its own as well."""
    tab = open_page(window, f"{site}/music.html")
    run_js(tab.view, "window.other = new Audio('tone.wav'); other.loop = true; other.play();"
                     "window.own = document.createElement('audio'); own.src = 'tone.wav'; own.loop = true;"
                     "document.body.append(own); own.play(); 1", world=0)
    playing = "[!a.paused, !other.paused, !own.paused].join()"
    assert wait_until(lambda: run_js(tab.view, playing, world=0) == "true,true,true", 10)
    window._put_away()
    try:
        assert window.isHidden()
        assert wait_until(lambda: run_js(tab.view, playing, world=0) == "false,false,false", 5)
        assert wait_until(lambda: not window.tab_audio(tab)[0], 8)
    finally:
        window.show()
    window.close_tab(tab)


def test_closing_the_window_stops_sound_a_web_panels_page_made_itself(window, site):
    feature = window.feature("web_panel")
    tab = open_page(window, f"{site}/music.html")
    menu = QMenu()
    feature.tab_menu(menu, tab, "today")
    menu.actions()[0].trigger()  # (Open in Web Panel)
    assert wait_until(lambda: feature.panel.isVisible() and feature.panel.current is not None, 5)
    view = feature.panel.current.view
    assert wait_until(lambda: run_js(view, "!a.paused", world=0) is True, 10)
    window._put_away()
    try:
        assert wait_until(lambda: run_js(view, "a.paused", world=0) is True, 5)
    finally:
        window.show()
    feature.panel.open_as_tab()
    window.close_tab(window.current_tab)


@pytest.fixture
def told(monkeypatch):
    """What other apps were told (and not really: a timer running on this Mac would stop)."""
    names = []
    monkeypatch.setattr(macos, "tell_other_apps", lambda name: names.append(name) or True, raising=False)
    return names


def test_a_scripts_session_you_end_or_replace_is_told_to_it_and_no_other(window, focus, told):
    feature, _said = focus
    space, settings = window.store.active_space, window.store.settings

    def by_a_script():
        feature.start(50, ["elsewhere.example"], space)
        settings["focus_session"]["by"] = "script"
    by_a_script()
    feature.end(early=True)
    assert told == ["com.masonkimball.eclipse.focus-ended"]
    feature.end(early=True)  # (none on)
    told.clear()
    by_a_script()
    feature.start(25, ["elsewhere.example"], space)  # (yours, over it)
    assert told == ["com.masonkimball.eclipse.focus-replaced"] and "by" not in settings["focus_session"]
    feature.start(50, ["elsewhere.example"], space)
    feature.end(early=True)  # (yours: nobody else's timer)
    assert len(told) == 1
    by_a_script()
    settings["focus_session"]["until"] = time.time() - 1
    feature.tick()  # (its time's up: the timer it goes with is up too)
    assert "focus_session" not in settings and len(told) == 1

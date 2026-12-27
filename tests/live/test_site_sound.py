"""Muting a whole site, and playing and pausing a tab from its preview card."""

import os

import pytest
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QEnterEvent
from PyQt6.QtWebEngineCore import QWebEngineSettings
from PyQt6.QtWidgets import QApplication

from live_helpers import open_page, pause, run_js, wait_until


@pytest.fixture
def sites(window):
    yield window.feature("site_mute")
    window.store.settings.pop("muted_sites", None)


def muted(tab):
    return tab.view.page().isAudioMuted()


def test_a_muted_site_is_quiet_in_every_tab_and_only_there(window, site, sites):
    elsewhere = site.replace("127.0.0.1", "localhost")
    a, b = open_page(window, f"{site}/index.html"), open_page(window, f"{elsewhere}/index.html")
    sites.toggle(a)
    assert muted(a) and not muted(b) and sites.is_muted(a.url)
    c = open_page(window, f"{site}/links.html")  # (one opened later)
    assert muted(c)
    window.toggle_mute(c)  # (this tab only, by hand: it stays so as you go round the site)
    c.view.load(c.view.url().resolved(type(c.view.url())("article.html")))
    assert wait_until(lambda: c.url.endswith("article.html") and not c.view.page().isLoading(), 8) and not muted(c)
    for tab in (a, c):  # (on to another site: heard again)
        tab.view.load(b.view.url())
        assert wait_until(lambda: "localhost" in tab.url, 8) and not muted(tab)
    window.toggle_mute(b)  # (muted by hand: not ours to undo)
    b.view.load(type(b.view.url())(f"{elsewhere}/links.html"))
    assert wait_until(lambda: b.url.endswith("links.html"), 8) and muted(b)
    sites.toggle(b)
    sites.toggle(b)
    assert not muted(b) and not sites.is_muted(b.url)
    for tab in (a, b, c):
        window.close_tab(tab)


def test_a_muted_sites_tab_is_still_quiet_after_a_sleep(window, site, sites):
    tab = open_page(window, f"{site}/index.html")
    sites.toggle(tab)
    other = open_page(window, f"{site}/links.html")
    window.put_to_sleep(tab)
    window.activate_tab(tab)
    assert wait_until(lambda: not window.is_sleeping(tab) and not tab.view.page().isLoading(), 8)
    pause(0.2)
    assert muted(tab)
    for opened in (tab, other):
        window.close_tab(opened)


def test_muting_a_site_is_in_a_tabs_menu_and_the_command_bar(window, site, sites):
    tab = open_page(window, f"{site}/index.html")
    names = lambda: [c[0] for c in window.commands()]  # noqa: E731
    assert "Mute This Site" in names()
    sites.toggle(tab)
    assert "Unmute This Site" in names() and "Mute This Site" not in names()
    from browser import site_settings
    fields = {f["id"]: f for s in site_settings.describe(window, tab)[0] for f in s["fields"]}
    assert fields["sound"]["value"] is False
    host, origin = site_settings.site_of(tab)
    site_settings.apply_changes(window, tab, host, origin, tab.view.page().profile(), {"sound": False}, {"sound": True})
    assert not sites.is_muted(tab.url) and not muted(tab)
    window.close_tab(tab)


@pytest.fixture
def radio(window, site):
    window.profile.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
    tab = open_page(window, f"{site}/music.html")
    assert wait_until(lambda: window.tab_audio(tab)[0], 8), "the page never played"
    front = open_page(window, f"{site}/index.html")
    yield tab
    window.tab_preview.dismiss()
    for opened in (tab, front):
        window.close_tab(opened)


def state(tab):
    return run_js(tab.view, "document.documentElement.getAttribute('data-pb-media')")


def test_a_playing_tabs_preview_pauses_and_plays_it(window, radio):
    from browser.tab_preview import GRACE_MS
    preview = window.tab_preview
    row = next(r for r in window.sidebar.today.rows if r.tab is radio)
    transparent = lambda: preview.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # noqa: E731
    preview.hover(row)
    assert wait_until(lambda: preview.isVisible() and preview.play_btn.isVisible(), 3) and not transparent()
    assert preview.play_btn.toolTip() == "Pause"
    # Across to the card: it stays, though its row's been left
    preview.leave(row)
    pause(0.05)
    here = QPointF(20, 20)
    QApplication.sendEvent(preview, QEnterEvent(here, here, here))
    pause(GRACE_MS / 1000 + 0.3)
    assert preview.isVisible()
    preview.play_btn.click()
    assert wait_until(lambda: state(radio) == "paused" and preview.play_btn.toolTip() == "Play", 5)
    preview.play_btn.click()
    assert wait_until(lambda: state(radio) == "playing" and preview.play_btn.toolTip() == "Pause", 5)
    QApplication.sendEvent(preview, QEvent(QEvent.Type.Leave))
    assert wait_until(lambda: not preview.isVisible(), 2) and transparent()
    # Off the tab and not to the card: gone after a moment
    preview.hover(row)
    assert wait_until(lambda: preview.isVisible(), 3)
    preview.leave(row)
    assert wait_until(lambda: not preview.isVisible(), 2)


def test_a_tab_with_nothing_to_play_has_a_card_the_pointer_goes_through(window, site, radio):
    preview = window.tab_preview
    quiet = open_page(window, f"{site}/article.html")
    open_page(window, f"{site}/links.html")
    rows = {id(r.tab): r for r in window.sidebar.today.rows}
    preview.hover(rows[id(radio)])
    assert wait_until(lambda: preview.isVisible() and preview.play_btn.isVisible(), 3)
    preview.hover(rows[id(quiet)])  # (straight on to the next tab)
    assert wait_until(lambda: preview.play_btn.isHidden(), 2) and preview.isVisible()
    assert not preview.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # (its other buttons)
    preview.leave(rows[id(quiet)])
    assert wait_until(lambda: not preview.isVisible(), 0.3)


def test_the_way_to_the_button_over_another_tab_keeps_its_card(window, site, radio):
    from browser.tab_preview import GRACE_MS
    preview = window.tab_preview
    under = open_page(window, f"{site}/article.html")
    open_page(window, f"{site}/links.html")
    rows = {id(r.tab): r for r in window.sidebar.today.rows}
    preview.hover(rows[id(radio)])
    assert wait_until(lambda: preview.isVisible() and preview.play_btn.isVisible(), 3)
    preview.leave(rows[id(radio)])
    preview.hover(rows[id(under)])  # (crossed on the way)
    pause(0.1)
    assert preview._tab is radio and preview.play_btn.isVisible()
    here = QPointF(20, 20)
    QApplication.sendEvent(preview, QEnterEvent(here, here, here))
    preview.leave(rows[id(under)])
    pause(GRACE_MS / 1000 + 0.2)
    assert preview.isVisible() and preview._tab is radio
    QApplication.sendEvent(preview, QEvent(QEvent.Type.Leave))
    preview.hover(rows[id(under)])  # (rested on: its own comes)
    assert wait_until(lambda: preview._tab is under and preview.play_btn.isHidden(), 2) and preview.isVisible()


def test_the_button_works_from_the_native_sidebar_whose_row_is_gone_by_then(window, radio):
    from PyQt6.QtWidgets import QWidget
    from browser.sidebar_native import RowPlace
    preview, body = window.tab_preview, QWidget(window)
    body.container = window.sidebar
    place = RowPlace(body, radio, 300.0, 34.0)
    preview.hover(place)
    assert wait_until(lambda: preview.isVisible() and preview.play_btn.isVisible(), 3)
    preview.leave(place)
    place.deleteLater()
    here = QPointF(20, 20)
    QApplication.sendEvent(preview, QEnterEvent(here, here, here))
    pause(0.5)
    preview.play_btn.click()
    assert wait_until(lambda: state(radio) == "paused" and preview.play_btn.toolTip() == "Play", 5)
    body.deleteLater()


def test_a_long_title_leaves_the_button_its_place_and_its_icon_follows_the_page(window, radio):
    preview = window.tab_preview
    radio.title = "Averyveryverylongtitlewithnospacesinitatallthatgoesonandonandon " * 3
    row = next(r for r in window.sidebar.today.rows if r.tab is radio)
    preview.hover(row)
    assert wait_until(lambda: preview.isVisible() and preview.play_btn.isVisible(), 3)
    pause(0.3)
    if os.environ.get("NATIVE_SHOTS"):
        preview.setGraphicsEffect(None)
        preview.grab().save(os.environ["NATIVE_SHOTS"] + "/preview-play.png")
    assert preview.play_btn.geometry().right() <= preview.width() - 8
    run_js(radio.view, "document.documentElement.setAttribute('data-pb-media-command', 'pause');"
                       "document.dispatchEvent(new Event('pb-media')); 1")
    preview.leave(row)
    preview.hover(row)  # (back on it: paused by its page since)
    assert wait_until(lambda: preview.play_btn.toolTip() == "Play", 3)

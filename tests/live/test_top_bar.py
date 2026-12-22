# Dia's top bar and its touches (Settings → General), each off until it's turned on.

import pytest

from live_helpers import open_page, wait_until


def _set(window, key, on):
    window.store.settings[key] = on
    window.feature("top_bar").setting_changed()
    window.sidebar.update_nav()


def test_the_top_bar_takes_the_address_up_and_gives_it_back(window, site):
    bar = window.feature("top_bar").bar
    sidebar, pill = window.sidebar, window.sidebar.url_pill
    assert not window.store.settings.get("top_bar") and bar.isHidden()  # (off unless it's turned on)
    assert pill.parentWidget() is sidebar
    _set(window, "top_bar", True)
    try:
        assert bar.isVisibleTo(window) and pill.parentWidget() is bar
        assert sidebar.back_btn.isHidden() and sidebar.toggle_btn.isHidden()  # (the bar's own, instead)
        assert bar.add_btn.isHidden()  # (its own switch)
        _set(window, "top_bar_add", True)
        assert not bar.add_btn.isHidden()
        tab = open_page(window, f"{site}/index.html")
        assert wait_until(lambda: bar.back_btn.isEnabled() == sidebar.back_btn.isEnabled(), 2)
        window.toggle_sidebar()  # (hidden sidebar: the bar, the address and the window's buttons stay)
        assert wait_until(lambda: sidebar.isHidden(), 2) and pill.isVisibleTo(window)
        window.toggle_sidebar()
        window.close_tab(tab)
    finally:
        _set(window, "top_bar_add", False)
        _set(window, "top_bar", False)
    assert bar.isHidden() and pill.parentWidget() is sidebar
    assert not sidebar.back_btn.isHidden()
    assert sidebar.layout().indexOf(pill) >= 0


def test_the_top_bar_makes_way_for_a_video_and_keeps_its_place_over_the_hidden_sidebar(window, site, monkeypatch):
    bar, sidebar = window.feature("top_bar").bar, window.sidebar
    monkeypatch.setattr(window, "showFullScreen", lambda: None)  # (the real thing would take the screen)
    monkeypatch.setattr(window, "showNormal", lambda: None)
    tab = open_page(window, f"{site}/index.html")
    _set(window, "top_bar", True)
    try:
        window._set_fullscreen(True)
        assert bar.isHidden()
        window._set_fullscreen(False)
        assert not bar.isHidden()
        window.toggle_sidebar()
        assert wait_until(lambda: sidebar.isHidden(), 2)
        window.floating_sidebar.keep(True)
        root = window.centralWidget()
        from PyQt6.QtCore import QPoint
        under = bar.mapTo(root, QPoint(0, bar.height())).y()
        assert wait_until(lambda: window.floating_sidebar.state == "in", 2) and sidebar.y() >= under
        assert sidebar.geometry().bottom() < root.height()
        window.floating_sidebar.keep(False)
        window.toggle_sidebar()
        # Collapsed to icons, the search button's there only while the address isn't in the bar
        window.collapse_sidebar() if hasattr(window, "collapse_sidebar") else sidebar.set_compact(True)
        assert sidebar.compact and sidebar.compact_search.isHidden()
        _set(window, "top_bar", False)
        assert not sidebar.compact_search.isHidden()
    finally:
        window.collapse_sidebar() if hasattr(window, "collapse_sidebar") and sidebar.compact else None
        sidebar.set_compact(False)
        _set(window, "top_bar", False)
    window.close_tab(tab)


def test_a_title_never_hides_whose_site_it_is(window, site, monkeypatch):
    from browser import sidebar
    monkeypatch.setattr(sidebar, "is_dev_url", lambda url: False)
    monkeypatch.setattr(sidebar, "display_host", lambda url: "accounts.google.com.login.somewhere-evil.example")
    tab = open_page(window, f"{site}/index.html")
    tab.title = "Sign in"
    _set(window, "address_shows_title", True)
    try:
        assert "accounts" not in window.sidebar.url_pill.text()
        assert window.sidebar.url_pill.text().split(" / ")[0].endswith("evil.example")
    finally:
        _set(window, "address_shows_title", False)
        window.close_tab(tab)


def test_the_address_can_show_the_pages_title_after_its_site(window, site, monkeypatch):
    from browser import sidebar
    monkeypatch.setattr(sidebar, "is_dev_url", lambda url: False)  # (as a site out on the web: this one's local)
    tab = open_page(window, f"{site}/index.html")
    tab.title = "A page about things"
    _set(window, "address_shows_title", True)
    try:
        assert wait_until(lambda: "/ A" in window.sidebar.url_pill.text(), 2)
        assert window.sidebar.url_pill.text().startswith("127.0.0.1")  # (the site first)
    finally:
        _set(window, "address_shows_title", False)
    assert "/" not in window.sidebar.url_pill.text()
    window.close_tab(tab)


def test_the_add_buttons_option_shows_under_the_top_bars_only_while_its_on(window):
    from PyQt6.QtWidgets import QWidget
    from browser.settings_native import NativeSettings
    native = NativeSettings(window)  # (never opened: just its reading of the Qt pages)
    settings = native.qt

    def rows(items):
        return [r for i in items for r in (rows(i["items"]) if i["kind"] == "card" else [i]) if r["kind"] == "row"]

    def shown():
        general = next(p for p in native.describe() if p["key"] == "general")
        found = rows(general["items"])
        titles = [r["title"] for r in found]
        return titles, found, titles.index("Top bar")
    try:
        titles, found, at = shown()
        assert "“Add” button" not in titles
        # (these two work without the bar)
        assert titles[at + 1:at + 3] == ["Show the page's title in the address", "Show every extension's icon"]
        _set(window, "top_bar", True)
        settings._sync_mirrors()  # (turned on elsewhere: right the next time Settings shows)
        titles, found, at = shown()
        assert titles[at + 1] == "“Add” button" and found[at + 1]["sub"] and "sub" not in found[at]
        top = next(r.setting[2] for r in settings.findChildren(QWidget)
                   if getattr(r, "setting", None) and r.setting[0].text() == "Top bar")
        top.click()  # (off again, from the switch itself)
        assert not window.store.settings["top_bar"] and "“Add” button" not in shown()[0]
    finally:
        _set(window, "top_bar", False)
        settings.deleteLater()
        native.deleteLater()


@pytest.mark.parametrize("sidebar", [
    pytest.param(True, marks=pytest.mark.start_with({"top_bar": True, "top_bar_add": True})),
    pytest.param(False, marks=pytest.mark.start_with({"top_bar": True, "sidebar_visible": False}))])
def test_eclipse_opens_with_the_top_bar_already_on(window, site, sidebar):
    bar, pill = window.feature("top_bar").bar, window.sidebar.url_pill
    assert not bar.isHidden() and pill.parentWidget() is bar and pill.isVisibleTo(window)
    assert bar.add_btn.isHidden() is not sidebar
    tab = open_page(window, f"{site}/index.html")
    assert wait_until(lambda: "127.0.0.1" in pill.text(), 3)
    assert window.sidebar.back_btn.isHidden()
    window.resize(1000, 700)
    window.close_tab(tab)

# Dia's top bar and its touches (Settings → General), each off until it's turned on.

import pytest

from live_helpers import open_page, pause, wait_until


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
        assert titles[at + 1:at + 3] == ["Plain address", "“Add” button"]
        assert found[at + 1]["sub"] and found[at + 2]["sub"] and "sub" not in found[at]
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


def test_loading_shows_in_the_address_only_while_the_top_bar_is_on(window, site):
    tab = open_page(window, f"{site}/index.html")
    frame, pill = window.content, window.sidebar.url_pill
    try:
        frame.set_progress(50)
        assert frame.loading.parentWidget() is frame and frame.progress.isVisible()  # (off: over the page)
        assert abs(frame.progress.width() - frame.width() / 2) <= 1
        _set(window, "top_bar", True)
        assert wait_until(lambda: pill.isVisible() and pill.width() > 300, 2)
        frame.set_progress(60)
        assert frame.loading.parentWidget() is pill and frame.progress.isVisible()
        assert frame.loading.geometry().bottom() == pill.rect().bottom()
        assert abs(frame.progress.width() - frame.loading.width() * 0.6) <= 1
        frame.set_progress(100)
        assert not frame.loading.isVisible()
    finally:
        _set(window, "top_bar", False)
    frame.set_progress(30)
    assert frame.loading.parentWidget() is frame and frame.progress.isVisible()
    frame.set_progress(100)
    window.close_tab(tab)


def test_the_top_bars_address_is_plain_text_until_its_pointed_at(window, site, monkeypatch):
    from browser import sidebar as sidebar_module
    monkeypatch.setattr(sidebar_module, "is_dev_url", lambda url: False)
    tab = open_page(window, f"{site}/index.html")
    tab.title = "Pull requests"
    sidebar, pill = window.sidebar, window.sidebar.url_pill
    _set(window, "address_shows_title", True)
    try:
        assert not pill.plain and sidebar.shield_btn.isVisible()  # (in the sidebar, as ever)
        _set(window, "top_bar", True)
        assert wait_until(lambda: pill.plain and pill.width() > 300 and not sidebar.shield_btn.isVisible(), 2)
        pill._point(False)
        assert pill.text() == "127.0.0.1 / Pull requests" and pill.text()[:pill.site_ends] == "127.0.0.1"
        assert not pill.icon().isNull()  # (not a secure page: that still shows)
        pill._point(True)
        assert pill.text() == "127.0.0.1/index.html" and sidebar.shield_btn.isVisible()
        assert sidebar.site_btn.isVisible()
        opened = []
        monkeypatch.setattr(window, "show_site_settings", lambda *a: opened.append(a))
        sidebar.site_btn.click()
        assert len(opened) == 1
        pill._point(False)
        assert pill.text() == "127.0.0.1 / Pull requests" and not sidebar.shield_btn.isVisible()
        assert not sidebar.site_btn.isVisible()
        tab.url = "https://example.com/a/b"  # (a secure one: no lock, plain)
        sidebar.update_nav()
        assert pill.icon().isNull()
        monkeypatch.setattr(window.certificates, "overridden", lambda url: True)
        sidebar.update_nav()
        assert not pill.icon().isNull()  # (Visit Anyway: its warning stays)
        _set(window, "top_bar_plain", False)
        assert wait_until(lambda: not pill.plain and sidebar.shield_btn.isVisible(), 2)
    finally:
        _set(window, "top_bar_plain", True)
        _set(window, "top_bar", False)
        _set(window, "address_shows_title", False)
        window.close_tab(tab)
    assert not pill.plain


def test_the_top_bars_address_opens_in_its_own_place(window, site):
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest
    window.resize(1200, 760)
    tab = open_page(window, f"{site}/index.html")
    bar, pill = window.command_bar, window.sidebar.url_pill
    try:
        window.open_command_bar("current")
        assert not bar.in_place and not bar.foot.isVisible()  # (no top bar: the middle, as ever)
        bar.close_bar()
        _set(window, "top_bar", True)
        assert wait_until(lambda: pill.isVisible() and pill.width() > 300, 2)
        pill.click()
        assert bar.isVisible() and bar.in_place and bar.foot.isVisible()
        at = pill.mapTo(window, QPoint(0, 0))
        panel = bar.panel.geometry()
        box = bar.input.mapTo(window, bar.input.rect().center())
        assert abs(box.y() - (at.y() + pill.height() / 2)) <= 2  # (on the address's own line)
        begins = bar.input.mapTo(window, QPoint(bar.text_left, 0)).x()
        assert abs(begins - (at.x() + 10)) <= 1  # (and its text where the address's was)
        assert at.x() - panel.left() == panel.right() - (at.x() + pill.width() - 1) == 4  # (hardly wider)
        assert bar.input.selectedText() == tab.url and not bar.list.isVisible()  # (just the address, at first)
        QTest.keyClick(bar.input, Qt.Key.Key_Down)
        assert bar.list.isVisible()
        bar.close_bar()
        window.open_command_bar("current")
        assert not bar.list.isVisible()
        bar.input.setText("something to look for")
        assert bar.list.isVisible() and bar.panel.geometry().bottom() < bar.height()
        gone = []
        was = window.navigate_current
        window.navigate_current = gone.append
        try:
            bar.go_btn.click()
        finally:
            window.navigate_current = was
        assert len(gone) <= 1 and (gone or bar.answer.isVisible())
        bar.close_bar()
        window.open_command_bar("new")  # (a new tab's: the middle)
        assert not bar.in_place
        bar.close_bar()
    finally:
        _set(window, "top_bar", False)
        window.close_tab(tab)


def test_the_top_bar_shows_where_the_sidebar_ends(window, site):
    from PyQt6.QtCore import QPoint
    window.resize(1200, 760)
    tab = open_page(window, f"{site}/index.html")
    feature, root = window.feature("top_bar"), window.centralWidget()
    bar, visible = feature.bar, window.sidebar.isVisible()

    def left(widget):
        return widget.mapTo(root, QPoint(0, 0)).x()

    def settled():
        panel = feature.panel()
        return panel is not None and left(bar.back_btn) >= panel.left() and panel.right() < root.width()
    try:
        assert feature.panel() is None  # (no bar, no edge in it)
        _set(window, "top_bar", True)
        assert wait_until(settled, 2)
        panel, page = feature.panel(), left(window.content)
        assert panel.left() == page and panel.right() + 1 == page + window.content.width()  # (over the page, just)
        assert panel.bottom() > window.content.mapTo(root, QPoint(0, 0)).y()  # (joined to it)
        assert wait_until(lambda: abs(left(bar.back_btn) - (page + 6)) <= 1, 2)
        window._set_sidebar_size(320)
        assert wait_until(lambda: feature.panel().left() == left(window.content) != page, 2)  # (it goes with the edge)
        assert wait_until(lambda: abs(left(bar.back_btn) - (left(window.content) + 6)) <= 1, 2)
        window._on_splitter_moved()
        docked, back = feature.panel().left(), left(bar.back_btn)
        window.toggle_sidebar()
        assert wait_until(lambda: window.sidebar.isHidden(), 2)
        pause(0.5)
        assert feature.panel().left() == docked and left(bar.back_btn) == back  # (hidden: nothing in the bar moves)
        window.toggle_sidebar()
        assert wait_until(lambda: not window.sidebar.isHidden(), 2)
        window.set_sidebar_side("right")
        assert wait_until(lambda: feature.panel().right() + 1 == left(window.content) + window.content.width(), 2)
        pill = window.sidebar.url_pill
        assert wait_until(lambda: left(pill) + pill.width() <= feature.panel().right() + 1, 2)
    finally:
        window.set_sidebar_side("left")
        window.reset_sidebar_width()
        if window.sidebar.isVisible() != visible:
            window.toggle_sidebar()
        _set(window, "top_bar", False)
        window.close_tab(tab)

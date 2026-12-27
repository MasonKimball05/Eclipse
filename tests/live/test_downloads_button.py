"""The Downloads button at the foot of the sidebar: there, filling as a file comes in, and giving way when narrow."""

import pytest

from live_helpers import open_page, pause, wait_until


@pytest.fixture
def feature(window, site):
    open_page(window, f"{site}/index.html")
    feature = window.feature("downloads_button")
    width = window.sidebar.width()
    yield feature
    listed = window._downloads
    for row in list(getattr(listed, "_test_rows", [])):
        listed._remove(row)
    window.store.settings.pop("sidebar_downloads", None)
    feature.button.setProperty("off", False)
    feature.button.new = False
    window._set_sidebar_size(width)
    feature.refresh()
    window.sidebar._fit_switcher()


def coming(window, title="report.pdf"):
    from browser.downloads import DownloadItem, DownloadRow
    item, listed = DownloadItem(title, "ph.file"), window.downloads_window
    listed.add(item)
    listed._test_rows = getattr(listed, "_test_rows", []) + [
        next(r for r in listed.list_body.findChildren(DownloadRow) if r.item is item)]
    return item


def test_its_there_and_opens_downloads(window, feature, monkeypatch):
    opened = []
    monkeypatch.setattr(type(window), "show_downloads", lambda self, url="": opened.append(True))
    button = feature.button
    assert button.isVisible() and button.x() < window.sidebar.space_buttons[0].x()
    button.click()
    assert opened


def test_a_ring_fills_and_a_dot_stays_till_youve_looked(window, feature, monkeypatch):
    from browser import downloads_native
    button = feature.button
    one, two = coming(window), coming(window, "b.zip")
    assert button.running == 2 and button.part is None
    one.fraction, two.fraction = 0.2, 0.6
    one.changed.emit(), two.changed.emit()
    assert button.part == pytest.approx(0.4) and "2 downloading, 40%" in button.toolTip()
    for item in (one, two):
        item.state, item.fraction = "done", 1.0
        item.changed.emit()
    assert not button.busy and button.new
    feature.looked()
    assert not button.new and "\n" not in button.toolTip()


def test_it_gives_way_when_narrow_but_not_while_somethings_coming(window, feature):
    sidebar, store, button = window.sidebar, window.store, feature.button
    from browser.models import Space
    from browser.sidebar_common import SIDEBAR_MIN
    made = [Space(name=f"S{i}", color="#5588cc") for i in range(4)]
    store.spaces.extend(made)
    try:
        sidebar._rebuild_switcher()
        window._set_sidebar_size(SIDEBAR_MIN)
        pause(0.3)
        sidebar._fit_switcher()
        narrow = button.isVisible()
        shown = sum(b.isVisible() for b in sidebar.space_buttons)
        assert shown >= 3
        item = coming(window)
        assert button.isVisible()
        item.state = "cancelled"
        item.changed.emit()
        assert button.isVisible() == narrow
    finally:
        for space in made:
            store.spaces.remove(space)
        sidebar._rebuild_switcher()


def test_it_can_be_hidden(window, feature):
    feature.hide()
    assert not feature.button.isVisible()
    window.sidebar.set_compact(True)
    window.sidebar.set_compact(False)
    assert wait_until(lambda: not feature.button.isVisible(), 1)
    feature.set_button("sidebar_downloads", True)
    assert feature.button.isVisible()


@pytest.fixture
def hidden(window, feature):
    """The top bar on, and the sidebar hidden."""
    settings, bar = window.store.settings, window.feature("top_bar")
    before = settings.get("top_bar", False)
    settings["top_bar"] = True
    bar.setting_changed()
    window.toggle_sidebar()
    assert wait_until(lambda: window.sidebar.isHidden(), 3)
    pause(0.4)
    yield feature
    feature._linger.stop()
    if window.floating_sidebar.active:
        window.floating_sidebar.kept = False
        window.floating_sidebar.slide_away()
        assert wait_until(lambda: not window.floating_sidebar.active, 3)
    if window.sidebar.isHidden():
        window.toggle_sidebar()
        assert wait_until(lambda: not window.sidebar.isHidden(), 3)
    settings["top_bar"] = before
    bar.setting_changed()
    pause(0.4)


def test_with_the_sidebar_hidden_the_ring_is_in_the_top_bar_while_somethings_coming(window, hidden, monkeypatch):
    ring, bar = hidden.in_bar, window.feature("top_bar").bar
    assert not ring.isVisible()
    item = coming(window)
    item.fraction = 0.5
    item.changed.emit()
    assert ring.isVisible() and ring.part == 0.5 and "1 downloading, 50%" in ring.toolTip()
    assert bar.rect().contains(ring.geometry()) and ring.x() > bar.reload_btn.geometry().right()
    # The sidebar out over the page: it stays, so the address doesn't jump about
    window.floating_sidebar.keep(True)
    assert wait_until(lambda: window.floating_sidebar.at_rest, 3) and ring.isVisible()
    # Done: its dot's there a little, then it goes; the sidebar's own dot waits for you
    item.state, item.fraction = "done", 1.0
    item.changed.emit()
    assert ring.isVisible() and ring.new and not ring.busy and hidden._linger.isActive()
    hidden._linger.stop()
    hidden._lingered()
    assert wait_until(lambda: not ring.isVisible(), 2) and hidden.button.new


def test_the_top_bars_ring_goes_as_you_look_and_as_the_sidebar_comes_back(window, hidden, monkeypatch):
    ring = hidden.in_bar
    item = coming(window)
    assert ring.isVisible()
    window.toggle_sidebar()
    assert wait_until(lambda: not ring.isVisible(), 3) and hidden.button.isVisible()
    window.toggle_sidebar()
    assert wait_until(lambda: ring.isVisible(), 3)
    item.state, item.fraction = "done", 1.0
    item.changed.emit()
    hidden.looked()
    assert wait_until(lambda: not ring.isVisible(), 2) and not hidden.button.new
    failed = coming(window, "b.zip")
    assert ring.isVisible()
    failed.state = "failed"
    failed.changed.emit()
    assert wait_until(lambda: not ring.isVisible(), 2)


def test_hidden_from_the_sidebar_its_not_in_the_top_bar_either(window, hidden):
    hidden.set_button("sidebar_downloads", False)
    coming(window)
    assert not hidden.in_bar.isVisible()
    hidden.set_button("sidebar_downloads", True)
    assert hidden.in_bar.isVisible()


def test_a_files_icon_flies_to_the_ring_in_the_top_bar(window, hidden, monkeypatch):
    from types import SimpleNamespace
    from browser import download_arc
    monkeypatch.setattr(download_arc.motion, "reduced", lambda: False)
    flights = []
    monkeypatch.setattr(download_arc, "Flight", lambda host, pixmap, start, end, done: flights.append((host, end)))
    item, page = coming(window), window.current_tab.view.page()
    window.feature("download_arc").download_started(
        item, SimpleNamespace(page=lambda: page, downloadFileName=lambda: "report.pdf"))
    (host, end), ring = flights[0], hidden.in_bar
    assert ring.rect().contains(ring.mapFrom(host, end.toPoint()))

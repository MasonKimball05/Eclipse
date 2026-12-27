# The sidebar touches taken from Dia: an open folder drawn as a card, the pill pointing to the tab you're on
# when it's scrolled out of sight, and the Favorite you're on ringed, its unread a dot.

import os

import pytest

from live_helpers import open_page, pause, wait_until


def test_an_open_folder_is_one_card_around_its_tabs(window, site):
    from browser.models import Folder, Tab
    from browser.sidebar import FolderRow
    folder = Folder("Reading", [Tab(f"{site}/index.html", "a"), Tab(f"{site}/links.html", "b")])
    folder.expanded = True
    window.store.active_space.pinned.append(folder)
    window.store.structure_changed.emit()
    pinned = window.sidebar.pinned
    row = wait_until(lambda: next((r for r in pinned.findChildren(FolderRow) if r.folder is folder), None), 2)
    cards = wait_until(lambda: pinned.folder_cards(), 2)
    assert len(cards) == 1
    rows = [r for r, node, parent, _ in pinned.entries if node is folder or parent is folder]
    assert len(rows) == 3  # (the folder, and both its tabs, inside the one card)
    for each in rows:
        assert cards[0].contains(pinned._rect(each))
    window.toggle_folder(folder)  # (closed: a row like any other)
    assert wait_until(lambda: not pinned.folder_cards(), 2)
    window.store.active_space.pinned.remove(folder)
    window.store.structure_changed.emit()
    assert row is not None


def test_a_pill_points_to_the_tab_youre_on_when_its_out_of_sight(window, site):
    from PyQt6.QtWidgets import QApplication
    tabs = [open_page(window, f"{site}/index.html") for _ in range(30)]
    sidebar = window.sidebar
    window.activate_tab(tabs[-1])
    pill, bar = sidebar.jump_pill, sidebar.scroll.verticalScrollBar()
    assert wait_until(lambda: bar.maximum() > 0, 3), "the list should be longer than the window"
    assert wait_until(lambda: not pill.isVisible(), 2)  # (in sight: no pill)
    bar.setValue(bar.maximum())  # (scrolled away from it, by hand: new tabs go at Today's top)
    assert wait_until(lambda: pill.isVisible() and pill.edge != 0, 2)
    where = bar.value()
    pill.click()  # (to the tab)
    assert wait_until(lambda: pill.edge == 0 and pill.isVisible(), 3)  # (there; the pill now goes back)
    assert "Back" in pill.toolTip()
    pill.click()
    assert wait_until(lambda: abs(bar.value() - where) <= 1, 3)
    QApplication.processEvents()
    for tab in tabs:
        window.close_tab(tab)


def test_the_favorite_youre_on_is_ringed_and_its_unread_is_in_its_tip(window, site):
    from browser.sidebar_rows import FavoriteTile
    tab = open_page(window, f"{site}/index.html")
    window.move_tab(tab, "favorites", 0, None)
    tile = wait_until(lambda: next((t for t in window.sidebar.findChildren(FavoriteTile) if t.tab is tab), None), 2)
    window.activate_tab(tab)
    assert wait_until(lambda: tile.property("selected") is True, 2)
    tab.unread = 3
    tile.refresh()
    assert "3 unread" in tile.toolTip()
    tile.grab()  # (the dot draws)
    tab.unread = 0
    window.close_tab(tab)


def test_a_favorites_ring_is_its_sites_own_color(qapp):
    from PyQt6.QtGui import QColor, QIcon, QPixmap
    from browser.sidebar_rows import site_color
    red = QPixmap(24, 24)
    red.fill(QColor("#ff0033"))  # (YouTube's)
    color = site_color(QIcon(red), QColor("white"))
    assert color.red() > 200 and color.green() < 60
    gray = QPixmap(24, 24)
    gray.fill(QColor("#24292e"))  # (GitHub's: no color of its own)
    assert site_color(QIcon(gray), QColor("white")) == QColor("white")


def test_a_favorites_ring_has_each_color_where_it_is_on_the_icon(qapp):
    from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
    from browser.sidebar_rows import SWEEP, site_sweep
    icon = QPixmap(24, 24)
    icon.fill(QColor("#111111"))  # (black, with red at the top right, as X's unread dot)
    p = QPainter(icon)
    p.fillRect(15, 0, 9, 9, QColor("#ff2020"))
    p.end()
    sweep = site_sweep(QIcon(icon), QColor("white"))
    assert len(sweep) == SWEEP
    top_right, bottom_left = sweep[SWEEP // 8], sweep[SWEEP * 5 // 8]  # (45° and 225°, counterclockwise from 3:00)
    assert top_right.red() > 150 and top_right.green() < 80  # (red, where the red is)
    assert max(bottom_left.red(), bottom_left.green(), bottom_left.blue()) < 40  # (black, where the black is)
    gray = QPixmap(24, 24)
    gray.fill(QColor("#24292e"))  # (no color of its own: the sidebar's, all round)
    assert set(c.name() for c in site_sweep(QIcon(gray), QColor("white"))) == {"#ffffff"}


def test_the_start_page_asks_to_be_the_default_browser_until_told_not_to(window, monkeypatch):
    from browser import macos, start_view, storage
    view = start_view.StartView(window)
    monkeypatch.setattr(start_view.sys, "platform", "darwin")
    monkeypatch.setattr(macos, "is_built_app", lambda: True)
    monkeypatch.setattr(macos, "default_browser", lambda: "company.thebrowser.browser")
    monkeypatch.setattr(storage, "throwaway", lambda: False)
    window.store.settings.pop(start_view.BANNER_DISMISSED, None)
    assert view._banner_wanted()
    monkeypatch.setattr(macos, "default_browser", lambda: macos.DEV_BUNDLE_ID)
    assert not view._banner_wanted()  # (it is the default: nothing to ask)
    monkeypatch.setattr(macos, "default_browser", lambda: "com.apple.safari")
    view._dismiss_banner()
    assert not view._banner_wanted() and window.store.settings[start_view.BANNER_DISMISSED] is True
    window.store.settings.pop(start_view.BANNER_DISMISSED)
    view.deleteLater()


def test_the_tab_size_setting_scales_every_row_and_default_is_as_it_was(window, site):
    from browser.sidebar_common import ROW_HEIGHT, TAB_SIZE_SETTING, set_tab_size, tab_scale, tab_size
    from browser.sidebar_rows import TabRow
    for odd in ("nonsense", None, True, float("nan"), [15]):
        assert set_tab_size(odd) == 1.0  # (anything odd: the default)
    assert [tab_size(v) for v in (3, 99, "small", "default", "large", "larger")] == [10, 20, 11, 13, 15, 16]
    tab = open_page(window, f"{site}/index.html")
    sidebar = window.sidebar

    def row():
        return next(r for r in sidebar.findChildren(TabRow) if r.tab is tab)
    assert row().height() == ROW_HEIGHT == 34  # (Default: the size it always was)
    try:
        window.store.settings[TAB_SIZE_SETTING] = 16
        sidebar.tab_size_changed()
        pause(0.1)
        assert tab_scale() == 16 / 13 and row().height() == 42 and sidebar.new_tab_row.height() == 42
        assert row().parts["icon"].width() == 20
        if sidebar.native is not None:
            assert sidebar.native.state()["tab_scale"] == 16 / 13
        window.store.settings[TAB_SIZE_SETTING] = 10
        sidebar.tab_size_changed()
        pause(0.1)
        assert row().height() == 26
    finally:
        window.store.settings.pop(TAB_SIZE_SETTING, None)
        sidebar.tab_size_changed()
    assert row().height() == 34 and tab_scale() == 1.0
    window.close_tab(tab)


def test_the_tab_size_is_a_number_typed_in_settings(window, monkeypatch):
    from browser import native
    from browser.sidebar_common import TAB_SIZE_SETTING, tab_scale
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built (python tools/build_native.py)")
    window.open_settings("general")
    settings = window._settings

    def controls():
        settings.refresh()
        page = next(p for p in settings.page.state()["pages"] if p["key"] == "general")
        rows = [r for card in page["items"] for r in card.get("items", [card])]
        items = next(r for r in rows if r.get("title") == "Tab size")["control"]["items"]
        return {i["type"]: i for i in items}
    try:
        number = controls()["number"]
        assert (number["value"], number["least"], number["most"], number["unit"]) == (13, 10, 20, "px")
        assert "button" not in controls()  # (Reset: only once there's something to go back from)
        settings._act("number", {"id": number["id"], "value": 17})
        assert window.store.settings[TAB_SIZE_SETTING] == 17 and tab_scale() == 17 / 13
        if os.environ.get("NATIVE_SHOTS"):
            settings.page.update({"search": "tab size"})
            pause(0.8)
            import subprocess
            subprocess.run(["screencapture", "-x", "-o", "-l", str(settings.page.window_number()),
                            os.environ["NATIVE_SHOTS"] + "/tab-size.png"])
            settings.page.update({"search": ""})
        settings._act("number", {"id": number["id"], "value": 400})
        assert controls()["number"]["value"] == 20
        settings._act("press", {"id": controls()["button"]["id"]})
        assert window.store.settings[TAB_SIZE_SETTING] == 13 and controls()["number"]["value"] == 13
    finally:
        window.store.settings.pop(TAB_SIZE_SETTING, None)
        window.sidebar.tab_size_changed()
        settings.close()


def _two_folders(window):
    from browser.models import Folder, Tab
    folders = [Folder(f"Folder {n}", [Tab(f"about:blank#{n}{i}", f"{n}{i}", home_url=f"about:blank#{n}{i}") for i in range(3)])
               for n in range(2)]
    for folder in folders:
        folder.expanded = True
    space = window.store.active_space
    space.pinned = [*folders, Tab("about:blank#p", "Pinned", home_url="about:blank#p")]
    window.store.structure_changed.emit()
    return space, folders


def test_two_open_folders_dont_touch(window):
    from PyQt6.QtCore import QPoint
    space, folders = _two_folders(window)
    pinned = window.sidebar.pinned
    pause(0.4)
    one, two = pinned.folder_cards()
    assert two.top() - one.bottom() - 1 == 6
    after = pinned._rect(pinned.entries[-1][0])
    assert after.top() - two.bottom() - 1 == 4 and after.bottom() < pinned.height()
    # A tab held in the room between them still has somewhere to go
    parent, index, _rect, into = pinned.drop_target(QPoint(60, one.bottom() + 3))
    assert (parent, index, into) == (None, 1, False)
    # Closing one, what's under it only ever comes up: no jump back as its card's room goes
    seen = []
    window.toggle_folder(folders[0])
    wait_until(lambda: seen.append(pinned._rect(pinned.entries[-1][0]).top()) or not pinned._reveals, 2)
    pause(0.1)
    seen.append(pinned._rect(pinned.entries[-1][0]).top())
    assert seen == sorted(seen, reverse=True), str(seen)
    assert len(pinned.folder_cards()) == 1 and after.top() - seen[-1] == 3 * 36 + 4
    seen = seen[-1:]
    window.toggle_folder(folders[0])
    wait_until(lambda: seen.append(pinned._rect(pinned.entries[-1][0]).top()) or not pinned._reveals, 2)
    pause(0.1)
    seen.append(pinned._rect(pinned.entries[-1][0]).top())
    assert seen[1] == seen[0]  # (it starts from where it was)
    assert seen == sorted(seen) and seen[-1] == after.top(), (after.top(), str(seen))


def test_two_open_folders_dont_touch_natively(window, monkeypatch):
    from browser import sidebar_native
    from tests.live.test_native_drag import _ask
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    space, folders = _two_folders(window)
    window.sidebar.use_native(True)
    pause(0.8)
    spots = _ask(window.sidebar.native, {"spots": True})["spots"]
    last, first = spots[f"row {space.id} {folders[0].children[-1].id}"], spots[f"row {space.id} {folders[1].id}"]
    assert abs(first[1] - last[1] - 34 - 6) < 1, (last, first)
    if os.environ.get("OUT"):
        window.sidebar.native.page.snapshot().save(os.environ["OUT"] + "/native.png")
        window.sidebar.use_native(False)
        pause(0.4)
        window.sidebar.grab().save(os.environ["OUT"] + "/qt.png")

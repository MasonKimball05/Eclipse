# The start page's and extensions' buttons at the end of the sidebar's top row (sidebar_buttons.py).

import os

import pytest

from live_helpers import open_page, pause, wait_until

SHOTS = os.environ.get("NATIVE_SHOTS")


@pytest.fixture
def house(window):
    names = window.feature("space_name")
    before = window.sidebar.width()
    yield names
    window.store.settings["top_bar"] = False
    window.feature("top_bar").setting_changed()
    _width(window, before)
    window.store.settings.pop("sidebar_house", None)
    window.store.settings.pop("sidebar_extensions", None)
    names.update()


def _width(window, width):
    window._set_sidebar_size(width)
    window._on_splitter_moved()
    pause(0.15)


def _shot(window, name):
    if SHOTS:
        window.centralWidget().grab().copy(0, 0, 1100, 240).save(f"{SHOTS}/{name}.png")


def _bar(window, on=True):
    window.store.settings["top_bar"] = on
    window.feature("top_bar").setting_changed()
    pause(0.3)


def _left(window, widget):
    from PyQt6.QtCore import QPoint
    return widget.mapTo(window.centralWidget(), QPoint(0, 0)).x()


def test_in_the_top_bar_theyre_at_the_sidebars_edge_and_go_with_it(window, site, house):
    tab, buttons = open_page(window, f"{site}/index.html"), house.bar_buttons
    space = window.store.active_space
    old, space.name = space.name, "Personal"
    try:
        _bar(window)
        _width(window, 250)
        both = lambda: buttons.house.isVisibleTo(window) and buttons.puzzle.isVisibleTo(window)
        assert wait_until(both, 2)
        _shot(window, "buttons_bar_250")
        bar = window.feature("top_bar").bar
        edge = _left(window, window.content)
        ends = _left(window, buttons.puzzle) + buttons.puzzle.width()
        assert edge - 16 <= ends <= edge  # (at the sidebar's edge, on its side of it)
        assert abs(_left(window, bar.back_btn) - (edge + 6)) <= 1  # (and the page's part is where it was)
        assert _left(window, house.in_bar) + house.in_bar.width() <= _left(window, buttons.house)
        assert house.in_bar.text() == "Personal"
        assert not house.buttons.puzzle.isVisibleTo(window)  # (not in the sidebar's own row too)
        space.name = "A Space with quite a long name to it"
        house.update()
        pause(0.2)
        _shot(window, "buttons_bar_long")
        assert buttons.puzzle.isVisibleTo(window)
        assert abs(_left(window, bar.back_btn) - (edge + 6)) <= 1  # (a long name gives way: the bar's part stays put)
        space.name = "Personal"
        _width(window, 190)
        assert wait_until(lambda: abs(_left(window, bar.back_btn) - (_left(window, window.content) + 6)) <= 1, 2)
        _shot(window, "buttons_bar_190")
        _width(window, 250)
        window.toggle_sidebar()
        assert wait_until(lambda: window.sidebar.isHidden() and not buttons.house.isVisibleTo(window)
                          and not buttons.puzzle.isVisibleTo(window), 2)
        pause(0.4)
        after = _left(window, bar.toggle_btn) + bar.toggle_btn.width()
        assert _left(window, bar.back_btn) - after <= 8  # (nothing left of the room they had)
        window.toggle_sidebar()
        assert wait_until(both, 2)
    finally:
        space.name = old
        window.close_tab(tab)


def test_in_the_sidebars_own_row_the_more_menu_has_what_doesnt_fit(window, site, house):
    tab, buttons = open_page(window, f"{site}/index.html"), house.buttons
    try:
        _width(window, 420)
        assert wait_until(lambda: buttons.house.isVisibleTo(window) and buttons.puzzle.isVisibleTo(window), 2)
        _shot(window, "buttons_row_420")
        assert house.more.isHidden()
        _width(window, 200)
        _shot(window, "buttons_row_200")
        assert not buttons.house.isVisibleTo(window) and not house.more.isHidden()
        menu = window._menu()
        house.fill_more(menu)
        words = [a.text().split("\t")[0] for a in menu.actions()]
        assert "Start Page" in words and "Extensions" in words
    finally:
        window.close_tab(tab)


def test_at_every_width_each_is_out_or_in_the_more_menu(window, site, house):
    tab, buttons, was = open_page(window, f"{site}/index.html"), house.buttons, 0
    sidebar, space = window.sidebar, window.store.active_space
    old, space.name = space.name, "Work"
    try:
        for width in range(190, 501, 4):
            window._set_sidebar_size(width)
            pause(0.02)
            out = [b for b in (buttons.house, buttons.puzzle) if b.isVisibleTo(window)]
            assert len(out) == 2 or not house.more.isHidden(), window.sidebar.width()
            all_out = [b for b in (sidebar.forward_btn, sidebar.reload_btn, sidebar.toggle_btn, *out) if b.isVisibleTo(window)]
            assert len(all_out) >= was, sidebar.width()  # (never fewer as it gets wider)
            assert not out or sidebar.reload_btn.isVisibleTo(window), sidebar.width()  # (reload comes before them)
            was = len(all_out)
            if width == 250:
                assert sidebar.reload_btn.isVisibleTo(window)
                _shot(window, "buttons_row_250")
        assert was == 5 and house.more.isHidden()
    finally:
        space.name = old
        window.close_tab(tab)


def test_the_address_has_no_second_puzzle_piece_beside_the_sidebars(window, site, house, monkeypatch, tmp_path):
    from browser.ext.chrome import ChromeExtension
    feature = window.feature("extensions")
    tab = open_page(window, f"{site}/index.html")
    badge = [""]
    monkeypatch.setattr(feature.host, "badge_text", lambda ext, url: badge[0])
    monkeypatch.setattr(feature.host, "extensions", {
        "a": ChromeExtension("a", tmp_path, {"name": "Dark Pages", "version": "1", "manifest_version": 3})})
    try:
        _bar(window)
        _width(window, 250)
        feature.update_pill(tab)
        pause(0.1)
        _shot(window, "buttons_one_puzzle")
        assert house.extensions_button() is house.bar_buttons.puzzle and feature.puzzle.isHidden()
        badge[0] = "3"
        feature.update_pill(tab)
        assert not feature.puzzle.isHidden() and feature.puzzle.text() == "3"  # (the sidebar's has nowhere for it)
        badge[0] = ""
        feature.update_pill(tab)
        window.toggle_sidebar()
        assert wait_until(lambda: feature.puzzle.isVisibleTo(window), 2)  # (the sidebar's went with it)
        window.toggle_sidebar()
        assert wait_until(lambda: not feature.puzzle.isVisibleTo(window), 2)
    finally:
        monkeypatch.undo()
        feature.update_pill(window.current_tab)
        window.close_tab(tab)


def test_the_house_goes_to_the_start_page_and_back_and_each_can_be_hidden(window, site, house):
    tab, buttons = open_page(window, f"{site}/index.html"), house.buttons
    _width(window, 420)
    buttons.house.click()
    assert window.current_tab is None and buttons.house.icon_name == "ph.house-fill"
    buttons.house.click()
    assert window.current_tab is tab and buttons.house.icon_name == "ph.house"
    buttons.hide("sidebar_extensions")
    assert not buttons.puzzle.isVisibleTo(window) and buttons.house.isVisibleTo(window)
    house.set_button("sidebar_extensions", True)
    assert buttons.puzzle.isVisibleTo(window)
    window.close_tab(tab)


def test_both_are_there_from_the_start(window):
    names = window.feature("space_name")
    assert names.has("sidebar_house") and names.has("sidebar_extensions")


def test_the_extensions_menu_has_yours_and_a_way_to_find_more(window, monkeypatch):
    from types import SimpleNamespace
    from browser.ext import ui
    feature = window.feature("extensions")
    opened, clicked = [], []
    monkeypatch.setattr(feature.installer, "open_store", lambda: opened.append(1))
    monkeypatch.setattr(feature, "click_extension", lambda ext, button=None: clicked.append((ext.name, button)))
    monkeypatch.setattr(feature.host, "extensions", {})

    def menu():
        made = window._menu()
        ui.extensions_menu(window, made, "the button")
        return {a.text(): a for a in made.actions() if a.text()}, made
    actions, made = menu()
    assert not actions["No extensions yet"].isEnabled() and "Manage Extensions…" in actions
    actions["Browse New Extensions"].trigger()
    assert opened == [1]
    one = dict(icon_file=None, badge="", popup="", id="a")
    monkeypatch.setattr(feature.host, "badge_text", lambda ext, url: "")
    monkeypatch.setattr(feature.host, "extensions", {
        "a": SimpleNamespace(name="Dark Pages", enabled=True, **one),
        "b": SimpleNamespace(name="Notes", enabled=False, **{**one, "id": "b"})})
    actions, made = menu()
    assert "Notes  ·  Off" in actions and "No extensions yet" not in actions
    actions["Dark Pages"].trigger()
    assert clicked == [("Dark Pages", "the button")]  # (its popup opens under the button it was picked from)

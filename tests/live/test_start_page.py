"""The start page: hiding parts of it, and going to it with tabs open."""

from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QContextMenuEvent
from PyQt6.QtWidgets import QPushButton, QToolButton, QWidget

from live_helpers import open_page, pause, wait_until


def _shown(view):
    names = {"StartTitle": "title", "StartSearch": "search", "StartTile": "visited", "StartClosed": "closed"}
    return {names[w.objectName()] for w in view.column.findChildren((QPushButton, QToolButton))
            if w.objectName() in names and w.isVisibleTo(view)}


def test_each_part_can_be_hidden(window, site, monkeypatch):
    from browser import start_view
    view, store = window.content.empty, window.store
    store.record_history("https://github.com/", "GitHub")
    window.close_tab(open_page(window, f"{site}/index.html"))
    pause(0.1)
    everything = {"title", "search", "visited", "closed"}
    assert _shown(view) == everything
    menus = []
    monkeypatch.setattr("browser.window.PlainMenu.exec", lambda menu, *a: menus.append(menu))

    def switches():
        view.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(20, 20), QPoint(20, 20)))
        return {a.text(): a for a in menus[-1].actions() if a.isCheckable()}
    for part, label in start_view.PARTS:
        assert switches()[label].isChecked()
        switches()[label].trigger()
        pause(0.05)
        assert _shown(view) == everything - {part}
        switches()[label].trigger()
        pause(0.05)
        assert _shown(view) == everything
    for part, _ in start_view.PARTS:
        view.set_part(part, False)
    pause(0.05)
    assert _shown(view) == set() and all(not a.isChecked() for a in switches().values())
    store.settings[start_view.HIDDEN] = "nonsense"  # (a file from elsewhere: nothing's hidden)
    view.refresh()
    pause(0.05)
    assert _shown(view) == everything


def test_settings_has_a_switch_for_each_part_while_the_start_view_is_on(window):
    from browser import start_view
    window.open_settings("tabs")
    settings = window._settings
    rows = {r.setting[0].text(): r for r in settings.findChildren(QWidget) if getattr(r, "setting", None)}
    row, start = rows["Recently closed"], rows["Start view with no tab open"]
    assert not row.isHidden() and row.sub_option
    row.setting[2].setChecked(False)
    assert start_view.hidden_parts(window.store) == {"closed"}
    start.setting[2].setChecked(False)
    assert row.isHidden()
    start.setting[2].setChecked(True)
    assert not row.isHidden()
    window._settings.close()


def test_native_settings_has_them_too(window, monkeypatch):
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    from browser import start_view
    work = window.store.add_space("Office", "#3366cc")
    work.profile = "work"
    window.open_settings("tabs")
    settings = window._settings

    def rows(key):
        settings.refresh()
        page = next(p for p in settings.page.state()["pages"] if p["key"] == key)
        return {r.get("title"): r for card in page["items"] for r in card.get("items", [card])}
    names = [label for _, label in start_view.PARTS]
    shown = rows("tabs")
    assert all(shown[n]["sub"] and shown[n]["control"]["checked"] is True for n in names)

    def flip(row, value):
        settings._act("toggle", {"id": row["control"]["id"], "value": value})
    flip(shown["Recently closed"], False)
    assert start_view.hidden_parts(window.store) == {"closed"}
    flip(shown["Start view with no tab open"], False)
    assert not set(names) & set(rows("tabs"))
    assert "Space's name at the top" in rows("general")
    settings.close()


def test_the_start_page_with_tabs_open_and_back(window, site):
    tab = open_page(window, f"{site}/index.html")
    space = window.store.active_space
    window.show_start_page()
    assert window.current_tab is None and window.content.stack.currentWidget() is window.content.empty
    assert tab in window.store.visible_tabs() and tab.view is not None  # (still open, its page as it was)
    assert space.active_tab_id is None
    window.show_start_page()
    assert window.current_tab is tab
    window.show_start_page()
    window.close_tab(tab)
    window.show_start_page()  # (the tab you'd go back to has gone: it stays)
    assert window.current_tab is None


def test_the_spaces_name_at_the_top_opens_the_profiles(window):
    feature, store = window.feature("space_name"), window.store
    sidebar, name = window.sidebar, feature.in_sidebar
    first = store.active_space
    sidebar.setFixedWidth(330)
    assert wait_until(lambda: name.isVisibleTo(window) and name.text() == first.name, 3)
    assert not sidebar.space_title.isVisibleTo(window)  # (said once)
    edited = []
    window.edit_space, real = lambda *a: edited.append(a), window.edit_space
    try:
        name.click()  # (one profile: nothing to choose)
    finally:
        window.edit_space = real
    assert edited
    work = store.add_space("Office", "#3366cc")
    work.profile = "work"
    other = store.add_space("Clients & Co", "#33cc66")
    other.profile = "work"
    menu = window._menu()
    feature.fill(menu)
    acts = {a.text(): a for a in menu.actions()}
    default = next(a for text, a in acts.items() if text.startswith("Default") and first.name in text)
    assert default.isChecked() and not acts["Work  ·  Office, Clients && Co"].isChecked()
    acts["Work  ·  Office, Clients && Co"].trigger()
    assert store.active_space is work and wait_until(lambda: name.text() == "Office", 2)
    window.switch_space(other)
    assert wait_until(lambda: name.text() == "Clients && Co", 2)  # (as Qt spells an "&" that's just an "&")
    feature.go_to("default")
    assert store.active_space is first
    feature.go_to("work")
    assert store.active_space is other  # (where that profile was last used)
    store.settings["top_bar"] = True
    window.feature("top_bar").setting_changed()
    pause(0.1)
    assert feature.in_bar.isVisibleTo(window) and not name.isVisibleTo(window) and feature.more.isHidden()
    bar = window.feature("top_bar").bar
    assert bar.row.indexOf(feature.in_bar) == bar.row.indexOf(bar.toggle_btn) + 1
    assert bar.row.indexOf(sidebar.url_pill) > bar.row.indexOf(bar.reload_btn)
    store.settings["space_name_top"] = False  # (turned off: over the tabs, as it was)
    feature.update()
    assert not feature.in_bar.isVisibleTo(window) and not sidebar.space_title.isHidden()


def test_the_top_row_puts_in_its_menu_what_it_has_no_room_for(window, site):
    from live_helpers import open_page
    open_page(window, f"{site}/index.html")
    feature, sidebar = window.feature("space_name"), window.sidebar
    row = {"toggle": sidebar.toggle_btn, "forward": sidebar.forward_btn, "reload": sidebar.reload_btn,
           "more": feature.more}
    out = {}
    for width in (190, 215, 250, 340, 500):
        window._set_sidebar_size(width)
        pause(0.2)
        assert sidebar.width() == width
        shown = {key for key, button in row.items() if button.isVisibleTo(window)}
        there = [b for b in (sidebar.toggle_btn, feature.in_sidebar, sidebar.back_btn, sidebar.forward_btn,
                             sidebar.reload_btn, feature.more) if b.isVisibleTo(window)]
        assert feature.in_sidebar in there and sidebar.back_btn in there, width
        assert all(a.geometry().right() < b.x() for a, b in zip(there, there[1:])), width  # (none over another)
        assert there[-1].geometry().right() < width
        menu = window._menu()
        feature.fill_more(menu)
        words = [a.text().split("\t")[0] for a in menu.actions()]
        assert ("Forward" in words) == ("forward" not in shown)
        assert shown >= {"toggle", "reload"} or ("more" in shown and {"Reload", "Hide Sidebar"} <= set(words))
        out[width] = shown
    assert out[190] == {"more"} and out[500] == {"toggle", "forward", "reload"}
    assert len(out[190]) <= len(out[250]) <= len(out[340])

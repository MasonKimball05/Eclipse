"""The start page: hiding parts of it, and going to it with tabs open."""

import os
import sys

import pytest
from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QContextMenuEvent
from PyQt6.QtWidgets import QPushButton, QToolButton, QWidget

from browser.theme import PlainMenu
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
    monkeypatch.setattr("browser.window_menus.PlainMenu.exec", lambda menu, *a: menus.append(menu))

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
    row, start = rows["Recently closed"], rows["Start page with no tab open"]
    assert not row.isHidden() and row.sub_option
    row.setting[2].setChecked(False)
    assert start_view.hidden_parts(window.store) == {"closed"}
    start.setting[2].setChecked(False)
    assert row.isHidden()
    start.setting[2].setChecked(True)
    assert not row.isHidden()
    window._settings.close()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS's own Settings page")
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
    flip(shown["Start page with no tab open"], False)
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


def test_the_icon_of_the_space_youre_in_goes_to_its_start_page_and_back(window, site):
    store, sidebar = window.store, window.sidebar
    tab, first = open_page(window, f"{site}/index.html"), store.active_space
    other = store.add_space("Other", "#3366cc")
    sidebar.rebuild()
    icon = lambda space: next(b for b in sidebar.space_buttons if b.space is space)  # noqa: E731
    assert "start page" in icon(first).toolTip() and "start page" not in icon(other).toolTip()
    icon(first).click()
    assert window.current_tab is None and window.content.stack.currentWidget() is window.content.empty
    icon(first).click()
    assert window.current_tab is tab
    icon(other).click()  # (another's: only to it)
    assert wait_until(lambda: store.active_space is other, 3)
    assert wait_until(lambda: "start page" in icon(other).toolTip() and "start page" not in icon(first).toolTip(), 3)


def test_the_spaces_name_opens_a_list_of_them(window, monkeypatch):
    feature, store = window.feature("space_name"), window.store
    sidebar, name = window.sidebar, feature.in_sidebar
    first = store.active_space
    sidebar.setFixedWidth(330)
    assert wait_until(lambda: name.isVisibleTo(window) and name.text() == first.name, 3)
    assert not sidebar.space_title.isVisibleTo(window)  # (said once)
    opened, edited = [], []
    monkeypatch.setattr(PlainMenu, "exec", lambda menu, at: opened.append((menu, at)))
    monkeypatch.setattr(window, "edit_space", lambda *a: edited.append(a))
    name.click()
    menu, at = opened[0]
    words = [a.text().split("\t")[0] for a in menu.actions() if a.text()]
    assert words == [*(s.name + ("  ✓" if s is first else "") for s in store.spaces), "New Space…", f"Edit {first.name}…"] and not edited
    assert at == sidebar.space_title_anchor() and menu.actions()[0].isChecked()
    menu.actions()[-1].trigger()
    name.customContextMenuRequested.emit(QPoint())
    assert len(edited) == 2
    sidebar.space_title.click()  # (the one over the tabs, when that's where it is)
    assert len(opened) == 2
    if sidebar.native is not None:
        sidebar.native._act("space_title", {})
        assert len(opened) == 3
        sidebar.native._act("space_edit", {})
        assert len(edited) == 3
    work = store.add_space("Office", "#3366cc")
    work.profile = "work"
    other = store.add_space("Clients & Co", "#33cc66")
    other.profile = "work"
    menu = window._menu()
    feature.fill(menu)
    spaces = {a.text().split("\t")[0]: a for a in menu.actions()}
    assert spaces[f"{first.name}  ·  Default  ✓"].isChecked() and not spaces["Clients && Co  ·  Work"].isChecked()
    if SHOTS := os.environ.get("NATIVE_SHOTS"):
        menu.grab().save(f"{SHOTS}/spaces_menu.png")
    spaces["Office  ·  Work"].trigger()
    assert store.active_space is work
    window.switch_space(first)
    menu = window._menu()
    feature.fill(menu)
    menu = next(a.menu() for a in menu.actions() if a.text() == "Profiles")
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


def _filled(window, site):
    for host in ("github.com", "youtube.com", "a.example", "b.example", "c.example", "d.example", "e.example", "f.example"):
        window.store.record_history(f"https://{host}/", f"Site at {host}")
    for path in ("index.html", "links.html", "article.html", "moon.html"):
        window.close_tab(open_page(window, f"{site}/{path}"))
    return window.content.empty


def test_nothings_on_top_of_anything_in_any_window(window, site):
    view = _filled(window, site)
    window.store.active_space.name, was = "A Space with a very long name that goes on & on, past the end", window.store.active_space.name
    window._closed[-1][0]["title"] = "Q&A: a title that says everything it's about, twice over, and then says it all again for anyone who missed it, and then the site it came from"
    size = window.size()
    try:
        for wide, high in ((1180, 800), (720, 560), (560, 460), (560, 900), (1180, 420), (1600, 1000)):
            window.resize(wide, high)
            view.refresh()
            pause(0.15)
            seen = [w for w in view.column.findChildren((QPushButton, QToolButton)) if w.isVisibleTo(view)]
            assert seen
            boxes = [(w, w.rect().translated(w.mapTo(view, QPoint(0, 0)))) for w in seen]
            for i, (one, box) in enumerate(boxes):
                assert view.rect().contains(box), (wide, high, one.objectName())
                assert not any(box.intersects(other) for _, other in boxes[i + 1:]), (wide, high, one.text())
            rows = [w for w in seen if w.objectName() == "StartClosed"]
            assert not rows or "Q&&A" in rows[0].text() and rows[0].text().endswith("…")
        window.resize(560, 460)
        pause(0.15)
        few = _shown(view)
        window.resize(1180, 800)  # (all of it back, with the room)
        pause(0.15)
        assert {"title", "search"} <= few and _shown(view) == {"title", "search", "visited", "closed"}
        assert len([t for t in view.tiles.tiles if t.isVisibleTo(view)]) == 8
    finally:
        window.store.active_space.name = was
        window.resize(size)


def test_a_site_can_be_taken_off_and_put_back(window, site, monkeypatch):
    view = _filled(window, site)
    view.refresh()
    menus, toasts = [], []
    monkeypatch.setattr("browser.window_menus.PlainMenu.exec", lambda menu, *a: menus.append(menu))
    monkeypatch.setattr(window, "toast", lambda text, action=None, label="Undo": toasts.append((text, action)))
    tile = next(t for t in view.tiles.tiles if t.site["host"] == "a.example")
    behind = len(window.store.active_space.today)
    tile.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(5, 5), QPoint(5, 5)))
    acts = {a.text(): a for a in menus[-1].actions()}
    assert list(filter(None, acts)) == ["Open", "Open in Background", "Don't Show This Site"]
    acts["Don't Show This Site"].trigger()
    hosts = lambda: [t.site["host"] for t in view.tiles.tiles]  # noqa: E731
    assert "a.example" not in hosts() and len(window.store.active_space.today) == behind
    toasts[-1][1]()
    assert "a.example" in hosts()
    view.hide_site({"host": "a.example", "title": "A"})
    view.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(20, 20), QPoint(20, 20)))
    next(a for a in menus[-1].actions() if a.text() == "Show the Site You Removed").trigger()
    assert "a.example" in hosts()


def _all_apart(view, said):
    seen = [w for w in view.column.findChildren((QPushButton, QToolButton)) if w.isVisibleTo(view)]
    boxes = [(w, w.rect().translated(w.mapTo(view, QPoint(0, 0)))) for w in seen]
    for i, (one, box) in enumerate(boxes):
        assert view.rect().contains(box), (*said, one.objectName(), one.text())
        for other, its in boxes[i + 1:]:
            assert not box.intersects(its) or one.isAncestorOf(other) or other.isAncestorOf(one), (*said, one.text(), other.text())


def test_filled_in_again_with_no_resize_after(window, site):
    """As closing the last tab does it: the tiles are new, and nothing's laid out yet."""
    view = _filled(window, site)
    size = window.size()
    try:
        for wide in (560, 720, 1180):
            for high in range(420, 901, 60):
                window.resize(wide, high)
                pause(0.05)
                view.refresh()
                pause(0.05)
                _all_apart(view, (wide, high))
    finally:
        window.resize(size)


def test_with_where_you_were_and_hidden_moons_there(window, site, monkeypatch):
    from browser import start_view
    view = _filled(window, site)

    def parts(space):
        made = QWidget()
        made.setFixedHeight(190)
        return [("where", made)]
    gather = window.gather
    monkeypatch.setattr(window, "gather", lambda name, *a: parts(*a) if name == "start_page_parts" else gather(name, *a))
    size = window.size()
    try:
        for wide, high in ((560, 460), (720, 560), (720, 700), (1180, 800)):
            window.resize(wide, high)
            pause(0.05)
            view.refresh()
            pause(0.05)
            _all_apart(view, (wide, high))
        assert start_view.PARTS
    finally:
        window.resize(size)


def test_a_site_opens_behind_the_page(window, site):
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QApplication
    view = _filled(window, site)
    window.store.record_history(f"{site}/moon.html", "The Match")
    view.refresh()
    pause(0.1)
    tile = next(t for t in view.tiles.tiles if t.site["url"].startswith(site))
    today = window.store.active_space.today

    def press(button, keys):
        for kind, held in ((QEvent.Type.MouseButtonPress, button), (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
            at = QPointF(20, 20)
            QApplication.sendEvent(tile, QMouseEvent(kind, at, tile.mapToGlobal(at), button, held, keys))
    for button, keys in ((Qt.MouseButton.MiddleButton, Qt.KeyboardModifier.NoModifier),
                         (Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier)):
        count = len(today)
        press(button, keys)
        assert len(today) == count + 1 and window.current_tab is None and view.isVisible(), button
    press(Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    assert window.current_tab is not None
    for tab in list(today):
        window.close_tab(tab)

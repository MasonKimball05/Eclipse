"""Constellations inside a Space: their rows and star signs, going in and out, and the tabs that stay in there."""
import os

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt, QUrl
from PyQt6.QtGui import QEnterEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLabel, QMenu

from browser import prompts, star_signs, storage
from browser.constellation_sidebar import Sign
from browser.models import Store, Tab
from live_helpers import open_page, pause, wait_until


def shot(window, name):
    if folder := os.environ.get("NATIVE_SHOTS"):
        pause(0.5)
        window.grab().save(f"{folder}/{name}.png")


def click(row, button=Qt.MouseButton.LeftButton):
    QTest.mouseClick(row, button, pos=QPoint(row.width() // 2, row.height() // 2))


@pytest.fixture
def feature(window):
    feature = window.feature("constellations")
    space = window.store.active_space
    yield feature
    for one in list(feature.store.all()):
        feature.delete(one)
    if window.store.active_space is not space and space in window.store.spaces:
        window.switch_space(space)
    assert not window.store.rooms


def part(window):
    return window.sidebar.constellations


def test_in_and_out_and_its_tabs_stay_there(window, site, feature):
    space = window.store.active_space
    outside = open_page(window, site + "/index.html") or window.current_tab
    one, two = feature.store.new("Biology paper", "mla", {"sources": 8}), feature.store.new("History essay")
    assert one["sign"] != two["sign"] and one["sign"] in star_signs.SIGNS
    assert sorted(r.accessibleName() for r in part(window).rows) == ["Biology paper", "History essay"]
    shot(window, "rooms_space")
    row = next(r for r in part(window).rows if r.accessibleName() == "Biology paper")
    click(row)
    room = window.store.active_space
    assert room.id == one["id"] and room.home is space and window.store.outer_space is space
    assert window.current_tab is room.front and part(window).card.lit and not part(window).rows
    assert wait_until(lambda: room.front.view.isVisible(), 3)
    assert not window.sidebar.space_title.isVisible()
    open_page(window, site + "/journal.html")
    inside = window.current_tab
    assert window.store.locate(inside) == ("today", room) and not part(window).card.lit
    shot(window, "rooms_inside")
    # Added from in there: to the one you're in, whichever was used last
    feature.store.use(two)
    got = []
    feature.add_tab(done=lambda *a: got.append(a))
    assert wait_until(lambda: got, 10) and got[0][0] is one
    click(part(window).back)
    assert window.store.active_space is space and window.current_tab is outside
    assert inside not in window.store.visible_tabs() and window.store.find_tab(inside.id) is inside
    assert next(r for r in part(window).rows if r.accessibleName() == "Biology paper").toolTip().endswith("1 of 8 sources")
    # In again: on the page you were on; and going to its tab from anywhere goes in
    feature.enter(one["id"])
    assert window.current_tab is inside
    feature.leave()
    window.activate_tab(inside)
    assert window.store.active_space is room and part(window).card is not None
    # Its own page is always there
    window.close_tab(inside)
    assert window.current_tab is room.front
    window.close_tab()
    assert window.current_tab is room.front and room.front.view is not None
    window.store.move_tab(room.front, "today", space)
    window.toggle_pin(room.front)
    window.delete_tab(room.front)
    assert window.store.locate(room.front) == ("pinned", room)
    # Another Space from in there, by its shortcut, and the shortcut in and out
    window.cycle_space(1)
    assert window.store.active_space in window.store.spaces
    window.switch_space(space)
    feature.in_or_out()
    assert window.store.active_space.id in (one["id"], two["id"])
    feature.in_or_out()
    assert window.store.active_space is space


def test_it_all_comes_back_the_next_time(window, site, feature, tmp_path):
    space = window.store.active_space
    one = feature.store.new("Paper")
    feature.enter(one["id"])
    window.open_url(site + "/index.html")
    window.move_tab(window.current_tab, "pinned")
    tab, room = window.current_tab, window.store.active_space
    window.store.save()
    again = Store(window.store.path)
    back = again.room(one["id"])
    assert back.home.id == space.id and [t.id for t in back.pinned] == [tab.id] and back.front.id == room.front.id
    assert again.active_space.id == space.id and again.find_tab(tab.id) and back.active_tab_id == tab.id
    # Not archived for being left, nor by clearing Today outside
    tab.last_active = 0
    window.move_tab(tab, "today")
    feature.leave()
    tab.last_active = 0
    window.archive_stale_tabs()
    assert window.store.find_tab(tab.id)


def test_deleting_one_and_undo(window, site, feature):
    one = feature.store.new("Paper")
    feature.enter(one["id"])
    open_page(window, site + "/index.html")
    tab, space = window.current_tab, window.store.outer_space
    feature.delete(one)
    assert window.store.active_space is space and not window.store.rooms and not window.store.find_tab(tab.id)
    assert window.toasts[-1] == "“Paper” deleted with its 1 tab" and not part(window).rows
    window.toast_action()
    assert window.store.find_tab(tab.id) is tab and len(window.store.rooms) == 1 and part(window).rows
    feature.enter(one["id"])
    window.activate_tab(tab)
    assert tab.view is not None and window.store.active_space.id == one["id"]


def test_a_space_deleted_leaves_its_constellations(window, feature, monkeypatch):
    first = window.store.active_space
    space = window.store.add_space("Classes", "#14b8a6")
    window.switch_space(space)
    one = feature.store.new("Paper")
    room = window.store.room(one["id"])
    assert room.home is space and room.color == "#14b8a6"
    asked = []
    monkeypatch.setattr(prompts, "confirm", lambda _w, _t, text, then, **_k: (asked.append(text), then()))
    feature.enter(one["id"])
    window.delete_space(space)
    assert "Its Constellation moves to another Space" in asked[0]
    assert room.home in window.store.spaces and window.store.active_space is room and window.theme_space_id == room.id
    window.switch_space(first)


def test_a_tab_moved_in_and_the_right_click_menu(window, site, feature):
    one = feature.store.new("Paper")
    open_page(window, site + "/index.html")
    tab = window.current_tab
    menu = window._menu()
    window.emit("tab_menu", menu, tab, "today")
    into = next(a.menu() for a in menu.actions() if a.menu() and a.text() == "Move into Constellation")
    into.actions()[0].trigger()
    assert window.store.active_space.id == one["id"] and window.current_tab is tab  # (the tab you're on: you go with it)
    menu = window._menu()
    feature.fill_sign_menu(menu, one["id"])
    signs = next(a.menu() for a in menu.actions() if a.menu() and a.text() == "Star Sign")
    next(a for a in signs.actions() if a.text() == "Orion").trigger()
    assert one["sign"] == "orion" and window.current_tab.view is not None
    assert "Add This Page to It" in [a.text() for a in menu.actions()]


def test_one_with_no_room_gets_one_and_an_old_tab_of_it_goes(window, feature):
    one = feature.store.new("Paper")
    room = window.store.room(one["id"])
    window.store.rooms.remove(room)
    window.store.add_tab(Tab("constellation:" + one["id"], "Paper"))
    feature.settle()
    assert window.store.room(one["id"]).home is window.store.active_space
    assert [t.url for t in window.store.all_tabs()].count("constellation:" + one["id"]) == 1


def test_pointing_at_the_stars_names_and_draws_them(window, feature):
    one = feature.store.new("Paper", "mla", {"sources": 8})
    feature.set_sign(one, "orion")
    QTest.qWait(20)
    row = part(window).rows[0]
    sign, words = row.findChild(Sign), lambda: [w.text() for w in row.findChildren(QLabel)]
    assert sign.toolTip() == "Orion" and words() == ["Paper", "0/8"]
    seen = []
    at = QPointF(12, 12)
    QApplication.sendEvent(sign, QEnterEvent(at, at, at))
    assert words() == ["Paper", "Orion"]
    assert wait_until(lambda: seen.append(sign.trace) or sign.trace == 1, 3)
    assert any(0 < t < 1 for t in seen) and sign.shine == 1
    QApplication.sendEvent(sign, QEvent(QEvent.Type.Leave))
    assert words() == ["Paper", "0/8"] and wait_until(lambda: sign.shine == 0, 2)
    click(sign)  # (a click on the stars is the row's)
    assert window.store.active_space.id == one["id"]


def test_renamed_and_moved_to_a_space_with_another_profile(window, site, feature):
    space, other = window.store.spaces[:2]
    one = feature.store.new("Paper")
    room = window.store.room(one["id"])
    feature.enter(one["id"])
    tab = open_page(window, site + "/index.html") and window.current_tab or window.current_tab
    one["name"] = "Better name"
    feature.store.save(one)
    assert room.name == room.front.title == part(window).card.accessibleName() == "Better name"
    before = other.profile
    other.profile = "school"
    view = tab.view
    feature.move(room, other)
    assert room.home is other and window.store.outer_space is other and window.store.active_space is room
    assert tab.view is not None and tab.view is not view
    assert window.profile_for_tab(tab) is window.profile_named("school")
    # The Space's profile changed while you're in there: its Constellations' pages too
    view = tab.view
    window.set_space_profile(other, before)
    assert tab.view is not view and window.profile_for_tab(tab) is window.profile_named(before)
    window.set_space_color(other, "#14b8a6")
    assert window.theme.accent.isValid() and room.color == "#14b8a6" and window.store.active_space is room


def test_its_space_s_rules_hold_inside(window, site, feature):
    rules, space = window.feature("space_rules"), window.store.active_space
    one = feature.store.new("Paper")
    feature.enter(one["id"])
    open_page(window, site + "/index.html")
    page = window.current_tab.view.page()
    assert rules._space_of(page) is space
    rules.set_rule(space, {"blocked": ["example.com"]})
    try:
        assert not rules._allow_navigation(page, QUrl("https://example.com/"))
        assert rules._allow_navigation(page, QUrl("https://example.org/"))
    finally:
        rules.set_rule(space, {})


def test_everything_that_asks_for_the_space_works_inside(window, site, feature):
    space, other = window.store.spaces[:2]
    one = feature.store.new("Paper")
    feature.enter(one["id"])
    room = window.store.active_space
    window._prepare_neighbors()
    window.sidebar.point_at_space(space)
    focus = window.feature("focus")
    focus.start(5, [], None, remember=False)
    assert window.store.active_space is room and focus.session["space"] == space.id
    focus.end()
    window.feature("where").tab_shown(window.current_tab)
    window.show_start_page()
    assert window.current_tab is room.front
    # Its address is never a tab: it's where the Constellation is
    window.switch_space(other)
    assert window.open_url("constellation:" + one["id"]) is room.front and window.store.active_space is room
    assert [t.url for t in window.store.all_tabs()].count("constellation:" + one["id"]) == 1
    window.switch_to_space_number(2)
    assert window.store.active_space is other
    window.switch_space(space)


def test_an_older_eclipse_does_not_lose_its_tabs(window, site, feature):
    one = feature.store.new("Paper")
    feature.enter(one["id"])
    open_page(window, site + "/index.html")
    tab, store = window.current_tab, window.store
    store.save()
    kept = storage.read_json(store.path)
    try:
        storage.write_json(store.path, {k: v for k, v in kept.items() if k != "rooms"})  # (as 26.1.9.3 saves it)
        assert Store(store.path).find_tab(tab.id) is not None
        storage.write_json(store.path, {**kept, "rooms": []})  # (deleted here: they stay deleted)
        assert not Store(store.path).rooms
    finally:
        storage.write_json(store.path, kept)


def test_its_old_page_open_as_a_tab_when_eclipse_starts(window, site, feature):
    """From before they had rooms: its page was a tab, the one you were on, maybe, or half of a Split View."""
    space = window.store.active_space
    one = feature.store.new("Paper")
    open_page(window, site + "/index.html")
    beside = window.current_tab
    window.store.rooms.clear()
    old = Tab("constellation:" + one["id"], "Paper")
    window.store.add_tab(old)
    window.activate_tab(old)
    window.store.splits.append([beside.id, old.id])
    feature.settle()
    assert window.store.locate(old) is None and not any(old.id in g for g in window.store.splits)
    assert window.store.active_space is space and window.current_tab is not old
    assert window.current_tab is None or window.store.locate(window.current_tab)
    feature.enter(one["id"])
    assert window.current_tab is window.store.room(one["id"]).front


def test_straight_from_inside_one_to_another_space(window, feature):
    space, other = window.store.spaces[:2]
    moons = window.feature("moons").moons
    here = lambda s: moons.belongs({"space": s.id}, window.store.outer_space.id)  # noqa: E731
    feature.enter(feature.store.new("Paper")["id"])
    assert here(space) and not here(other)  # (its Space's Moons stay while you're inside)
    window.switch_space(other)
    assert window.store.active_space is other and here(other) and not here(space)
    assert window.theme_space_id == other.id and part(window).card is None
    window.switch_space(space)


# --- The native sidebar (native/Sources/SidebarBody.swift) ---------------------------------------------------------

@pytest.fixture
def native(window, feature, monkeypatch):
    from browser import sidebar_native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs the native pages built, on macOS 14 or later")
    window.sidebar.use_native(True)
    yield window.sidebar.native
    window.sidebar.set_compact(False)
    window.sidebar.use_native(False)


def native_shot(native, name):
    pause(0.7)
    picture = native.page.snapshot()
    assert not picture.isNull()
    if folder := os.environ.get("NATIVE_SHOTS"):
        from PyQt6.QtCore import QRect
        from PyQt6.QtGui import QPainter
        window, box = native.browser, native.container
        under = window.grab()  # (it leaves the native part out)
        p = QPainter(under)
        p.drawPixmap(QRect(box.mapTo(window, QPoint(0, 0)), box.size()), picture)
        p.end()
        under.copy(0, 0, 560, 1000).save(f"{folder}/{name}.png")
    return picture


def test_the_native_sidebar_goes_in_and_out(window, site, feature, native):
    space = window.store.active_space
    open_page(window, site + "/index.html")
    one = feature.store.new("Biology paper", "mla", {"sources": 8})
    feature.store.new("History essay on the causes of the First World War")
    state = native.state()
    here = next(s for s in state["spaces"] if s["id"] == space.id)
    assert {c["name"] for c in here["constellations"]} >= {"Biology paper"} and len(state["spaces"]) == len(window.store.spaces)
    outside = native_shot(native, "rooms_native_space")
    native.page.action.emit("constellation", {"id": one["id"]})
    assert wait_until(lambda: window.store.active_space.id == one["id"], 3)
    state = native.state()
    assert [s["id"] for s in state["spaces"]] == [one["id"]] == [state["current"]]
    assert state["spaces"][0]["room"]["back"] == space.name and state["spaces"][0]["room"]["lit"]
    open_page(window, site + "/journal.html")
    assert not native.state()["spaces"][0]["room"]["lit"]
    inside = native_shot(native, "rooms_native_inside")
    assert inside.toImage() != outside.toImage()
    window.sidebar.set_compact(True)
    native_shot(native, "rooms_native_compact")
    window.sidebar.set_compact(False)
    native.page.action.emit("leave", {})
    assert wait_until(lambda: window.store.active_space is space, 3)
    assert len(native.state()["spaces"]) == len(window.store.spaces) and native.state()["current"] == space.id
    # In a light Space
    before = space.theme
    space.theme = {"colors": ["#fde68a", "#fca5a5"], "intensity": 0.6, "mode": "light"}
    window.apply_theme()
    feature.enter(one["id"])
    native_shot(native, "rooms_native_light")
    # Another Space's button, from in there
    other = next(s for s in window.store.spaces if s is not space)
    window.switch_space(other)
    assert window.store.active_space is other and wait_until(lambda: native.state()["current"] == other.id, 2)
    native_shot(native, "rooms_native_other")
    space.theme = before
    window.switch_space(space)
    window.apply_theme()


def test_the_native_stars_come_alive(window, feature, native, monkeypatch):
    drawn = feature.sign_of
    monkeypatch.setattr(feature, "sign_of", lambda room: {**drawn(room), "pointed": True})
    one = feature.store.new("Paper", "mla", {"sources": 8})
    feature.set_sign(one, "orion")
    pause(0.35)
    halfway = native.page.snapshot().toImage()
    done = native_shot(native, "rooms_native_pointed").toImage()
    assert halfway != done
    feature.enter(one["id"])
    native_shot(native, "rooms_native_pointed_inside")


def dragged(widget, tab, drop=True):
    """`tab` held over `widget`, and dropped: whether it would take it."""
    from PyQt6.QtCore import QMimeData
    from PyQt6.QtGui import QDragEnterEvent, QDropEvent
    from browser.sidebar_common import TAB_MIME
    mime = QMimeData()
    mime.setData(TAB_MIME, tab.id.encode())
    how = Qt.DropAction.MoveAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    held = QDragEnterEvent(QPoint(5, 5), *how)
    QApplication.sendEvent(widget, held)
    lit = widget.over
    if drop:
        QApplication.sendEvent(widget, QDropEvent(QPointF(5, 5), *how))
    assert not (drop and widget.over)
    return held.isAccepted() and lit


def test_dragging_a_tab_in_and_out(window, site, feature):
    space = window.store.active_space
    open_page(window, site + "/index.html")
    tab = window.current_tab
    open_page(window, site + "/links.html")
    one = feature.store.new("Paper")
    room = window.store.room(one["id"])
    assert dragged(part(window).rows[0], tab)
    assert wait_until(lambda: window.store.locate(tab) == ("today", room), 3) and window.store.active_space is space
    feature.enter(one["id"])
    assert dragged(part(window).back, tab)
    assert wait_until(lambda: window.store.locate(tab) == ("today", space), 3) and window.store.active_space is room
    window.move_tab(tab, "favorites")  # (Favorites are in every Space: they don't go in one)
    assert not dragged(part(window).back, tab, drop=False)
    window.move_tab(tab, "today")


def test_dragging_tabs_in_and_out_natively(window, feature, native):
    from test_native_drag import _ask

    def carry(ids, spot):
        """A whole drag onto it, through the sidebar view's own handlers. ("stale": this sidebar knows what it's carrying.)"""
        x, y, w, h = spot
        result = _ask(native, {"ids": ids, "stale": ids, "path": [[x + w / 2, y + h + 60], [x + w / 2, y + h * 0.6], [x + w / 2, y + h / 2]]})
        return result["updated"][-1] > 0 and result.get("performed") is True
    space, one = window.store.active_space, feature.store.new("Paper")
    room, tabs = window.store.room(one["id"]), [Tab(f"about:blank#{n}", f"Tab {n}") for n in "abc"]
    space.today[:0] = tabs
    window.store._changed()
    pause(0.6)
    spots = lambda: _ask(native, {"spots": True})["spots"]  # noqa: E731
    assert carry(tabs[0].id, spots()[f"at {space.id} into {one['id']}"])
    assert wait_until(lambda: window.store.locate(tabs[0]) == ("today", room), 3)
    pause(0.4)
    assert not carry("nobody", spots()[f"at {space.id} into {one['id']}"])  # (not a tab of this Space's: a Favorite, a folder)
    assert carry(f"{tabs[1].id},{tabs[2].id}", spots()[f"at {space.id} into {one['id']}"])
    assert wait_until(lambda: all(window.store.locate(t) == ("today", room) for t in tabs), 3)
    assert window.store.active_space is space
    feature.enter(one["id"])
    pause(0.8)
    assert carry(tabs[0].id, spots()[f"at {room.id} out"])
    assert wait_until(lambda: window.store.locate(tabs[0]) == ("today", space), 3) and window.store.active_space is room
    # Deleted, its place in the sidebar takes nothing any more (the rows under it moved up into it)
    feature.leave()
    pause(0.8)
    assert f"at {space.id} into {one['id']}" in spots()
    feature.delete(one)
    pause(0.8)
    left = lambda: [k for k in spots() if one["id"] in k]  # noqa: E731  (a busy Mac takes longer over it)
    assert wait_until(lambda: not left(), 5), left()
    space.today.remove(tabs[0])
    window.store._changed()


def test_the_button_that_makes_one(window, feature):
    from browser.constellation_page import AssignmentForm
    button = part(window).new
    assert part(window).isVisible() and not part(window).rows  # (there with none yet)
    shot(window, "button_none")
    click(button)
    form = feature.dialog
    assert isinstance(form, AssignmentForm)
    form.name.setText("Biology paper")
    form.save()
    room = window.store.active_space
    assert room.name == "Biology paper" and part(window).new is None  # (inside it: not there)
    feature.leave()
    assert len(part(window).rows) == 1 and part(window).new is not None
    feature.hide_button()
    assert part(window).new is None and len(part(window).rows) == 1
    feature.set_button(True)
    assert part(window).new is not None
    window.sidebar.set_compact(True)
    pause(0.3)
    shot(window, "button_compact")
    window.sidebar.set_compact(False)


def test_the_native_button_that_makes_one(window, feature, native):
    def there():
        return next(s for s in native.state()["spaces"] if s["id"] == window.store.active_space.id).get("new_constellation")
    assert there() is True
    native_shot(native, "button_native_none")
    native.page.action.emit("new_constellation", {})
    form = feature.dialog
    form.name.setText("Biology paper")
    form.save()
    assert not there()
    feature.leave()
    native_shot(native, "button_native")
    feature.set_button(False)
    assert there() is False
    feature.set_button(True)


def test_a_finished_one_leaves_the_sidebar(window, feature):
    one, other = feature.store.new("Old paper"), feature.store.new("New paper")
    feature.enter(one["id"])
    assert feature.here() is one
    feature.set_finished(one)
    assert window.store.active_space is window.store.outer_space or window.store.room(one["id"]) is not window.store.active_space  # (out of it)
    assert len(part(window).rows) == 1 and feature.here() is other
    assert next(e for e in feature.library_sections()[0].entries() if e["source"] is one)["subtitle"].startswith("Finished · ") if hasattr(
        feature, "library_sections") else True
    feature.set_finished(other)
    assert feature.here() is None and not part(window).rows  # (what's added now starts a new one)
    menu = QMenu(window)
    feature.finish_item(menu, one)
    menu.actions()[0].trigger()
    assert len(part(window).rows) == 1 and feature.here() is one and not one["finished"]

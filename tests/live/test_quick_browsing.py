# Everyday browsing kept quick, without anything going stale: the sidebar's rows drawn again only when theirs has
# changed, ⌘T's history kept from one opening to the next while it's the same, and a switch working out only the two
# rows it changes. (How long each takes: tests/live/test_browsing_benchmark.py.)

import pytest
from PyQt6.QtCore import QUrl

from live_helpers import open_page, pause, wait_until


def _revs(node, found):
    found[node["id"]] = node.get("rev")
    for child in node.get("children", []):
        _revs(child, found)
    return found


def _numbers(body):
    found = {}
    for space in body.state()["spaces"]:
        found[space["id"]] = space["rev"]
        for node in space["pinned"] + space["today"]:
            _revs(node, found)
    return found


def test_a_title_changing_numbers_its_row_and_whats_around_it_anew(window, monkeypatch):
    from browser import sidebar_native
    from browser.models import Folder, Tab
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    space = window.store.active_space
    inside, beside = Tab("about:blank#in", "Inside"), Tab("about:blank#beside", "Beside")
    folder = Folder("Reading", [inside])
    space.pinned, space.today = [folder, beside], [Tab("about:blank#t", "Today")]
    window.store._changed()
    window.sidebar.use_native(True)
    body = window.sidebar.native
    before = _numbers(body)
    assert all(isinstance(n, int) for n in before.values())  # (one without a number is always drawn again)
    assert _numbers(body) == before  # (nothing changed: the same numbers, nothing drawn)
    inside.title = "Inside, retitled"
    after = _numbers(body)
    changed = {key for key in before if after[key] != before[key]}
    assert changed == {inside.id, folder.id, space.id}  # (it, the folder it's in, and its Space: no other row)
    assert body.state()["spaces"][0]["pinned"][0]["children"][0]["title"] == "Inside, retitled"
    # Each change the sidebar's shown: a selection, a mark, a tab going to sleep
    window.activate_tab(beside)
    pause(0.3)
    assert _numbers(body)[beside.id] != after[beside.id]
    again = _numbers(body)
    today = space.today[0]
    window.sidebar.mark(today)
    assert today in window.sidebar.marked
    assert _numbers(body)[today.id] != again[today.id]


def _titles(bar):
    return [bar.list.item(i).text() for i in range(bar.list.count())]


def test_command_bar_history_is_kept_between_openings_and_follows_every_change(window, site):
    store, bar = window.store, window.command_bar
    store.record_history("https://first.example/", "First visit")
    window.open_command_bar("new")
    bar.input.setText("visit")
    assert "First visit" in _titles(bar)
    ranked = bar._ranked
    bar.close_bar()
    window.open_command_bar("new")
    assert bar._ranked is ranked  # (the same history: not sorted again)
    bar.close_bar()
    store.record_history("https://second.example/", "Second visit")
    window.open_command_bar("new")
    bar.input.setText("second visit")
    assert "Second visit" in _titles(bar)
    bar.close_bar()
    store.history = []  # (cleared, in Settings or the Library)
    window.open_command_bar("new")
    bar.input.setText("visit")
    assert not {"First visit", "Second visit"} & set(_titles(bar))
    bar.close_bar()


def test_closing_the_command_bar_looks_nothing_up(window, monkeypatch):
    window.open_command_bar("new")
    window.command_bar.input.setText("something")
    looked = []
    monkeypatch.setattr(window.command_bar, "update_results", lambda: looked.append(1))
    window.command_bar.close_bar()
    assert not looked and window.command_bar.input.text() == ""


def test_switching_tabs_works_out_only_the_rows_it_changes_and_they_say_so(window, site, monkeypatch):
    from browser.models import Tab
    monkeypatch.setenv("ECLIPSE_NATIVE", "0")
    # (with previews on, only the tab you're on has a tooltip, having no preview: what changes with a switch)
    window.store.settings["tab_previews"] = True
    a = open_page(window, f"{site}/index.html")
    b = open_page(window, f"{site}/links.html")
    others = [Tab(f"about:blank#{n}", f"Other {n}") for n in range(5)]
    for tab in others:
        window.store.add_tab(tab)
    window.sidebar.rebuild()
    pause(0.2)
    rows = {id(r.tab): r for r in window.sidebar.today.rows}
    refreshed = []
    for row in rows.values():
        real = row.refresh
        row.refresh = lambda real=real, row=row: (refreshed.append(row.tab), real())
    window.activate_tab(a)
    assert {id(t) for t in refreshed} == {id(a), id(b)}
    assert rows[id(a)]._title_tip and rows[id(b)]._title_tip == ""  # (the tab you're on has one; the one left, a preview)
    # A pinned tab unloaded: its row dims (the page is gone: told by the tab, not by the next switch)
    pinned = Tab(f"{site}/article.html", "Pinned", home_url=f"{site}/article.html")
    window.store.active_space.pinned.append(pinned)
    window.store._changed()
    window.activate_tab(pinned)
    window.activate_tab(a)
    pause(0.2)
    row = next(r for r in window.sidebar.pinned.rows if r.tab is pinned)
    assert not row._unloaded
    window.close_tab(pinned)
    assert row._unloaded
    # Previews turned off (Settings rebuilds the sidebar): every row's tooltip says it at once, not at its next switch
    window.store.settings["tab_previews"] = False
    window.sidebar.rebuild()
    pause(0.2)
    assert all(r._title_tip for r in window.sidebar.today.rows)


def test_rows_not_drawn_again_still_take_drops_where_they_are_now(window, monkeypatch):
    """A row whose tab hasn't changed isn't drawn again (its number's the same), but where it is still follows the
    rows above it: added, opened, closed."""
    from browser import sidebar_native
    from browser.models import Folder, Tab
    from tests.live.test_native_drag import _ask
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs macOS 14 and the native pages built")
    store, space = window.store, window.store.active_space
    space.pinned = [Tab(f"https://example.com/p{n}", f"P{n}", home_url=f"https://example.com/p{n}") for n in range(3)]
    space.today = [Tab(f"https://example.com/t{n}", f"T{n}") for n in range(3)]
    store._changed()
    window.sidebar.use_native(True)
    body = window.sidebar.native
    pause(0.8)
    key = f"row {space.id} {space.today[1].id}"
    row = _ask(body, {"spots": True})["spots"][key][1]
    changes = [(lambda: space.pinned.insert(0, Tab("https://example.com/new", "New", home_url="https://example.com/new")), 1),
               (lambda: space.today.insert(0, Tab("https://example.com/x", "X")), 1),
               (lambda: space.pinned.insert(0, Folder("F", [Tab("about:blank#a", "a"), Tab("about:blank#b", "b")])), 3, 6),
               (lambda: setattr(space.pinned[0], "expanded", False), -2, -6)]  # (and the room round its card: 3 each side)
    for change, rows, *room in changes:
        change()
        store._changed()
        pause(0.8)
        now = _ask(body, {"spots": True})["spots"][key][1]
        assert abs(now - row - rows * 34 - sum(room)) < 1, (rows, row, now)
        row = now


def test_a_tab_left_open_doesnt_keep_something_for_every_page_it_went_to(window, site):
    """Each page's connection to the extensions goes with the page: kept, one more stayed for every page, till the tab closed."""
    from browser.ext.host import PageBridge
    page = open_page(window, f"{site}/index.html").view.page()
    for i in range(5):
        for name in ("article", "links"):
            page.load(QUrl(f"{site}/{name}.html?{i}"))
            assert wait_until(lambda: page.url().toString().endswith(f"{name}.html?{i}"), 5)
    assert wait_until(lambda: len(page.findChildren(PageBridge)) == 1, 3), len(page.findChildren(PageBridge))


def test_an_open_tab_is_found_by_its_words_in_any_order(window, site):
    from PyQt6.QtCore import Qt
    tab = open_page(window, f"{site}/index.html?words")
    open_page(window, f"{site}/index.html?front")
    was, tab.custom_title = tab.custom_title, "Zebra Crossing Notes"
    bar = window.command_bar
    try:
        bar.open("new")
        bar.input.setText("notes zebra")
        rows = [bar.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(bar.list.count())]
        assert any(r.badge == "Switch to Tab" and r.title == "Zebra Crossing Notes" for r in rows)
    finally:
        bar.close_bar()
        tab.custom_title = was

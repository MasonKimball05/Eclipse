"""The search button at the bottom of the sidebar, and its panel."""

from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication

from live_helpers import open_page, pause, wait_until


def _rows(panel):
    from browser.search_panel import KIND
    return [(panel.list.item(i).data(KIND), panel.list.item(i).text()) for i in range(panel.list.count())]


def _key(panel, key):
    QApplication.sendEvent(panel.input, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))


def _open(window):
    window.feature("search_panel").open()
    return window.feature("search_panel").panel


def test_it_finds_open_closed_and_visited(window, site):
    feature = window.feature("search_panel")
    sidebar = window.sidebar
    row = sidebar.new_space_btn.parentWidget()
    assert feature.button.isVisibleTo(row) and feature.button.x() < sidebar.new_space_btn.x()
    tabs = [open_page(window, f"{site}/index.html?{i}") for i in range(7)]
    for i, tab in enumerate(tabs):
        tab.custom_title = f"Page {i}"
    window.close_tab(tabs[2])
    window.store.record_history("https://example.com/plans", "Plans for spring")
    window.activate_tab(tabs[6])
    panel = _open(window)
    rows = _rows(panel)
    assert rows[:6] == [("heading", "Open Tabs"), ("row", "Page 5"), ("row", "Page 4"), ("row", "Page 3"),
                        ("row", "Page 1"), ("row", "Page 0")]  # (last used first, not the one you're on)
    assert ("row", "Archived Tabs") in rows and ("row", "Downloads") in rows
    assert ("heading", "Recently Closed") in rows and ("row", "History") in rows and ("row", "Start Page") in rows
    assert panel.list.currentItem().text() == "Page 5"
    panel.input.setText("page 1")
    assert _rows(panel)[1] == ("row", "Page 1")  # (its title says it: before those whose address only does)
    _key(panel, Qt.Key.Key_Return)
    assert window.current_tab is tabs[1] and wait_until(lambda: feature.panel is None, 3)
    panel = _open(window)
    panel.input.setText("spring")
    assert ("row", "Plans for spring") in _rows(panel) and ("heading", "Open Tabs") not in _rows(panel)
    panel.input.setText("nothing like it")
    assert _rows(panel)[0][0] == "heading" and _rows(panel)[-1][1].startswith("Search the web")
    panel.close()


def test_show_all_and_a_closed_tab_comes_back(window, site):
    tabs = [open_page(window, f"{site}/index.html?{i}") for i in range(8)]
    for i, tab in enumerate(tabs):
        tab.custom_title = f"Page {i}"
    panel = _open(window)
    more = next(panel.list.item(i) for i in range(panel.list.count()) if panel.list.item(i).text() == "Show All")
    panel._run(more)
    assert [t for k, t in _rows(panel) if t.startswith("Page")] == [f"Page {i}" for i in range(6, -1, -1)]
    _key(panel, Qt.Key.Key_Up)  # (round to the last row)
    assert panel.list.currentItem().text() == "Start Page"
    panel.close()
    window.close_tab(tabs[0])
    count = len(window.store.active_space.today)
    panel = _open(window)
    at = _rows(panel).index(("heading", "Recently Closed")) + 1
    panel._run(panel.list.item(at))
    assert len(window.store.active_space.today) == count + 1
    pause(0.1)


def test_it_opens_with_the_sidebar_away_or_on_the_right(window, site):
    open_page(window, f"{site}/index.html")
    area = window.screen().availableGeometry()
    for change in (lambda: None, lambda: window.set_sidebar_side("right"), window.toggle_compact_sidebar,
                   window.toggle_sidebar):
        change()
        pause(0.4)
        panel = _open(window)
        assert area.contains(panel.geometry()) and panel.list.count() > 0
        panel.close()
        pause(0.05)


def test_a_narrow_sidebar_shows_three_spaces(window):
    """Archive and Downloads, as buttons down there, left room for two."""
    store, sidebar = window.store, window.sidebar
    while len(store.spaces) < 5:
        store.add_space(f"Space {len(store.spaces)}", "#3366cc")
    sidebar.setFixedWidth(sidebar.minimumWidth())
    sidebar.rebuild()
    assert wait_until(lambda: sum(b.isVisibleTo(sidebar) for b in sidebar.space_buttons) == 3, 3)
    pause(0.1)
    row = [b for b in sidebar.space_buttons if b.isVisibleTo(sidebar)]
    assert all(a.geometry().right() < b.x() for a, b in zip(row, row[1:]))  # (none over another)
    assert row[-1].geometry().right() < window.feature("search_panel").button.x()

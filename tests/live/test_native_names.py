"""Every control on the native pages has a name of its own for VoiceOver, and none is called what its picture is."""
import sys

import pytest

import ax_tree
from live_helpers import open_page, pause, wait_until

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="the native pages are the Mac's")
PICTURES = {"Gear Shape", "Move", "Add", "Folder", "Remove", "Close", "Go Down", "Magnifying Glass", "Loud"}


@pytest.fixture(autouse=True)
def natively(monkeypatch):
    from browser import native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("needs the native pages built")
    ax_tree.wake()


def names(rows):
    return {row[2] or row[3] for row in rows if row[1] in ax_tree.CONTROLS}


def test_settings(window):
    window.open_settings("general")
    settings, wrong = window._settings, {}
    assert wait_until(lambda: settings.page is not None and settings.page.is_open(), 3)
    for key, _icon, _title in settings.qt.page_list:
        settings.open(key)
        pause(0.2)
        rows = ax_tree.of_page(settings.page)
        assert len(rows) > 30, key
        if ax_tree.unnamed(rows):
            wrong[key] = [(row, rows[n - 2:n + 2]) for n, row in enumerate(rows) if row in ax_tree.unnamed(rows)]
    settings.page.close()
    assert not wrong


def test_downloads_and_the_rest(window, site):
    from browser import downloads
    window.show_downloads()
    view = window._native_downloads
    item = downloads.DownloadItem("talk.mp4", "ph.film-strip")
    window.downloads_window.add(item)
    item.fraction, item.status = 0.4, "12.0 MB of 30.0 MB"
    item.changed.emit()
    view.qt.info = {"title": "A Talk", "playlist": False, "count": 1, "uploader": "Someone", "duration": 600,
                    "subtitles": ["en"], "has_video": True, "heights": [720, 1080], "url": f"{site}/video.html"}
    view.qt._show_options(view.qt.info)
    view.refresh()
    pause(0.4)
    rows = ax_tree.of_page(view.page)
    view.page.close()
    assert not ax_tree.unnamed(rows)
    assert {"Video link", "Open the Downloads folder", "Cancel", "Subtitles"} <= names(rows)
    assert not names(rows) & PICTURES
    window.open_library("history")
    pause(0.4)
    rows = ax_tree.of_page(window._library.page)
    window._library.page.close()
    assert not ax_tree.unnamed(rows)
    window.show_release_notes()
    pause(0.4)
    rows = ax_tree.of_page(window._release_notes.page)
    window._release_notes.page.close()
    assert not ax_tree.unnamed(rows)
    assert not [r for r in rows if r[1] == "AXImage"]


def test_the_sidebars_tabs_can_be_found(window, site):
    """Qt's window left out what Qt didn't draw: VoiceOver found no tabs, pinned tabs or folders at all."""
    import ctypes
    from browser import macos
    from browser.models import Folder, Tab
    store = window.store
    open_page(window, f"{site}/article.html")
    tab_of = window.current_tab
    one = window.feature("constellations").store.new("Biology paper", "mla", {"sources": 4})
    store.active_space.pinned = [Tab("https://a.example/", "Pinned One", home_url="https://a.example/"),
                                 Folder("Reading", [], expanded=False)]
    store._changed()
    window.sidebar.use_native(True)
    try:
        pause(0.6)
        root = macos._send(ctypes.c_void_p(int(window.winId())), "window")
        rows = ax_tree.tree(root)
        said = [row[2] for row in rows]
        today = window.current_tab.label
        for name in (today, "Pinned One", "Reading, folder, closed", "Biology paper, Constellation, "):
            assert sum(each.startswith(name) for each in said) == 1, (name, said)  # (there, and once)
            assert next(row for row in rows if row[2].startswith(name))[1] == "AXButton", name
        here = said[:max(n for n, each in enumerate(said) if each == today) + 1]  # (this Space's: the next one's after)
        assert here.count("New Tab") == 1 and here.count("New Constellation") == 1
        # Pressed, each does what a click does
        told = []
        window.sidebar.native.page.action.connect(lambda name, event: told.append((name, event.get("mark", ""))))
        paper = next(each for each in said if each.startswith("Biology paper"))
        for name, does in (("Pinned One", ("activate", "")), ("Reading, folder, closed", ("folder", "")),
                           (paper, ("constellation", "")), ("New Tab", ("new_tab", ""))):
            told.clear()
            assert ax_tree.press(root, name), name
            assert wait_until(lambda: does in told, 2), (name, told)
            pause(0.2)
            window.command_bar.close_bar()
            if name == paper:
                window.activate_tab(tab_of)
                pause(0.4)
        assert not [each for each in said if "<p" in each]
        assert not names(rows) & PICTURES
        window.sidebar.hide()
        assert not [row for row in ax_tree.tree(root) if "Pinned One" in row[2]]  # (nor told of what isn't shown)
        window.sidebar.show()
    finally:
        window.sidebar.use_native(False)
        window.feature("constellations").delete(one)
        store.active_space.pinned = []
        store._changed()

"""Closing, Undo, Split View across Spaces, and full screen: what a read of the window's own code turned up."""
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import Qt, QUrl

from browser import notes, webengine
from browser.models import Folder, PINNED, Tab, TODAY, walk_tabs
from live_helpers import open_page, wait_until


@pytest.fixture
def two(window):
    store = window.store
    while len(store.spaces) < 2:
        store.add_space("Second", "#22aa66")
    window.switch_space(store.spaces[0])
    yield store.spaces[0], store.spaces[1]
    window.switch_space(store.spaces[0])


def _asked_for(site, told):
    return lambda on: SimpleNamespace(toggleOn=lambda: on, reject=lambda: None, accept=lambda: told.append(on), origin=lambda: QUrl(site))


def _note(window, space):
    tab = Tab(notes.new_note_url(), "A note")
    window.store.add_tab(tab, TODAY, space, 0)
    return tab


def _editors(window, url):
    return [t for t in window.store.all_tabs() if t.url == url]


@pytest.mark.parametrize("way", ["clear", "close", "archive"])
def test_a_note_opened_meanwhile_never_gets_a_second_editor(window, site, two, way):
    first, second = two
    page = open_page(window, f"{site}/index.html")
    note = _note(window, first)
    if way == "close":
        window.close_tabs([note, page])
    else:
        window.clear_today()
    undo = window.toast_action
    window.switch_space(second)
    window.open_url(note.url)
    entry = next((a for a in window.store.archive if a["url"] == note.url), None)
    window.restore_archived(entry) if way == "archive" else undo()
    assert len(_editors(window, note.url)) == 1
    if way == "archive":
        assert entry not in window.store.archive and window.current_tab.url == note.url
    else:
        assert any(t.url == page.url for t in walk_tabs(first.today))  # (the rest is back)
    for tab in _editors(window, note.url):
        window.delete_tab(tab)


def test_a_favorite_split_in_one_space_can_be_split_in_another(window, site, two):
    first, second = two
    store = window.store
    favorite = Tab(f"{site}/index.html", "Fav")
    store.favorites.append(favorite)
    a = open_page(window, f"{site}/links.html")
    window.split_tabs([favorite, a])
    window.switch_space(second)
    b = open_page(window, f"{site}/article.html")
    window.activate_tab(favorite)
    assert store.split_here(favorite) is None and window.room_in_split()
    assert not window.mini_player._on_screen(a)
    window.remove_from_split(b)  # (nothing of this Space's: stays here)
    assert store.active_space is second
    window.add_to_split(b)
    assert store.split_here(b) == [favorite, b] and window.content.splitting and store.active_space is second
    window.remove_from_split(favorite)
    assert store.active_space is second and window.current_tab is b
    window.add_to_split(a)  # (another Space's tab: gone to, never half a split here)
    assert store.split_of(b) is None and store.split_of(a) is None
    store.favorites.remove(favorite)
    window._remove_view(favorite)


def test_split_with_offers_this_spaces_tabs(window, site, two):
    first, second = two
    window.store.add_tab(Tab(f"{site}/index.html", "Zebra elsewhere"), TODAY, second, 0)
    window.store.add_tab(Tab(f"{site}/links.html", "Zebra here"), TODAY, first, 0)
    open_page(window, f"{site}/article.html")
    bar = window.command_bar
    bar.open("split")
    bar.input.setText("zebra")
    rows = lambda: [bar.list.item(i).data(Qt.ItemDataRole.UserRole).title for i in range(bar.list.count())]  # noqa: E731
    assert wait_until(lambda: "Zebra here" in rows(), 3) and "Zebra elsewhere" not in rows()
    bar.close_bar()


def test_closing_a_pane_leaves_the_one_beside_it(window, site):
    older = open_page(window, f"{site}/index.html")
    a, b = open_page(window, f"{site}/links.html"), open_page(window, f"{site}/article.html")
    window.split_tabs([a, b])
    window._mru[:] = [a.id, older.id]  # (b never clicked, as after a launch)
    window.close_tab(a)
    assert window.current_tab is b


def test_undoing_clear_puts_split_views_back(window, site):
    a, b = open_page(window, f"{site}/links.html"), open_page(window, f"{site}/article.html")
    window.split_tabs([a, b])
    window.clear_today()
    assert not window.store.splits
    window.toast_action()
    assert window.store.split_here(a) == [a, b] and window.content.splitting
    window.close_tabs([a, b])
    window.toast_action()
    assert [[window.store.find_tab(i).url for i in g] for g in window.store.splits] == [[a.url, b.url]]


def test_a_closed_tab_comes_back_where_youd_read_to(window, site, monkeypatch):
    tab = open_page(window, f"{site}/article.html")
    tab.scroll = {"url": tab.url, "x": 0, "y": 200}  # (the time before)

    def note(t):
        t.scroll = {"url": t.url, "x": 0, "y": 900}
    monkeypatch.setattr(window, "_note_scroll", note)
    window.close_tab(tab)
    assert window._closed[-1][0]["scroll"]["y"] == 900


def test_the_window_closed_under_a_full_screen_video_tells_its_page(window, site, monkeypatch):
    tab = open_page(window, f"{site}/index.html")
    back = "showMaximized" if window.isMaximized() else "showNormal"  # (on a small screen it fills it already)
    calls, told = [], []
    for name in ("showFullScreen", "showNormal", "showMaximized", "hide"):
        monkeypatch.setattr(window, name, lambda n=name: calls.append(n))
    monkeypatch.setattr(webengine, "leave_full_screen", lambda page: told.append(page))
    request = lambda on: SimpleNamespace(toggleOn=lambda: on, reject=lambda: None, accept=lambda: None, origin=lambda: QUrl(site))  # noqa: E731
    window._on_fullscreen(request(True), tab.view)
    window._put_away()
    assert told == [tab.view.page()] and not window._fullscreen and calls == ["showFullScreen", back, "hide"]
    window._on_fullscreen(request(False), tab.view)  # (its answer, later: nothing more)
    assert calls == ["showFullScreen", back, "hide"]


def test_a_live_folders_own_folders_arent_offered(window, site):
    tab = open_page(window, f"{site}/index.html")
    space = window.store.active_space
    live, inside, plain = Folder("Feed"), Folder("Repo"), Folder("Mine")
    live.live = {"kind": "rss", "url": ""}
    live.children.append(inside)
    space.pinned += [live, plain]
    try:
        menu = window._menu()
        window._folder_acts(menu, tab, TODAY)
        said = [a.text() for a in menu.actions()[-1].menu().actions()]
        assert "Mine" in said and "Repo" not in said and "Feed" not in said
    finally:
        space.pinned[:] = [n for n in space.pinned if n not in (live, plain)]


def test_a_private_windows_video_fills_the_screen(window, site, monkeypatch):
    private = window.private.new_window(f"{site}/index.html")
    calls, told = [], []
    for name in ("showFullScreen", "showNormal", "showMaximized"):
        monkeypatch.setattr(private, name, lambda n=name: calls.append(n))
    monkeypatch.setattr(webengine, "leave_full_screen", lambda page: told.append(page))
    request = lambda on: SimpleNamespace(toggleOn=lambda: on, reject=lambda: calls.append("no"), accept=lambda: None, origin=lambda: QUrl(site))  # noqa: E731
    view = private.current
    assert view.page().receivers(view.page().fullScreenRequested) > 0  # (it wasn't)
    private._on_fullscreen(request(True), view)
    assert calls == ["showFullScreen"] and private.side.isHidden() and "Esc" in private.says.text() and not private.says.isHidden()
    assert private.leave_fullscreen() and told == [view.page()]
    assert calls[-1] == "showNormal" and not private.side.isHidden() and private.says.isHidden() and not private.leave_fullscreen()
    private._on_fullscreen(request(True), view)
    private.new_tab(f"{site}/links.html")  # (another tab: the video gives way)
    assert private.filling is None and not private.side.isHidden()
    private._on_fullscreen(request(True), view)
    assert calls[-1] == "no"
    private.close()


def test_a_page_with_something_typed_in_it_isnt_archived(window, site):
    typed, plain = open_page(window, f"{site}/index.html"), open_page(window, f"{site}/links.html")
    open_page(window, f"{site}/article.html")
    done = []
    typed.view.page().runJavaScript("document.body.append(Object.assign(document.createElement('textarea'), {id: 'c'})); c.value = 'half a comment'; 1", done.append)
    assert wait_until(lambda: done, 3)
    for tab in (typed, plain):
        tab.last_active = 1
    window.archive_stale_tabs()
    assert wait_until(lambda: not window.store.locate(plain), 5)
    assert window.store.locate(typed) and typed.view is not None
    assert window.toasts[-1] == "Archived 1 inactive tab"


def test_toggle_full_screen_under_a_private_windows_video(window, site, monkeypatch):
    private = window.private.new_window(f"{site}/index.html")
    calls, told = [], []
    for name in ("showFullScreen", "showNormal", "showMaximized"):
        monkeypatch.setattr(private, name, lambda n=name: calls.append(n))
    monkeypatch.setattr(webengine, "leave_full_screen", lambda page: told.append(page))
    monkeypatch.setattr(window, "_front_window", lambda: private)
    monkeypatch.setattr(private, "windowState", lambda: Qt.WindowState.WindowFullScreen)  # (it was before the video)
    private._on_fullscreen(_asked_for(site, [])(True), private.current)
    window._toggle_full_screen()
    assert private.filling is None and not private.side.isHidden() and told and calls == ["showFullScreen", "showNormal"]
    private.close()


def test_a_private_windows_download_speaks_in_it(window, site, monkeypatch):
    from browser import prompts
    private = window.private.new_window(f"{site}/index.html")
    page, over = private.current.page(), []
    assert window._window_showing(page) is private and window._window_showing(None) is None
    monkeypatch.setattr(prompts, "confirm_now", lambda parent, *_a, **_k: over.append(parent))
    cancelled = []
    download = SimpleNamespace(isSavePageDownload=lambda: False, page=lambda: page, url=lambda: QUrl(f"{site}/run.command"),
                               downloadFileName=lambda: "run.command", cancel=lambda: cancelled.append(True))
    monkeypatch.setattr(window.pdf_tabs, "takes", lambda _d: False)
    window._downloading_again[f"{site}/run.command"] = ""
    window._on_download(download)
    assert over == [private] and cancelled and not window._downloading_again  # (said no to: not left for the next click)
    private._say("Downloading a file…")
    assert not private.says.isHidden()
    private.close()

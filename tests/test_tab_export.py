# Spaces and tabs as a bookmarks file (browser/tab_export.py).
from types import SimpleNamespace

from browser.browser_import import parse_bookmarks_html
from browser.models import Folder, Tab, walk_tabs
from browser.tab_export import bookmarks_html


def test_the_file_reads_back_with_its_folders():
    work = SimpleNamespace(name="Work & <Play>", pinned=[Folder("Docs", [Tab("https://a.example/?x=1&y=2", 'A "quoted"')])],
                           today=[Tab("https://b.example/", "B"), Tab("eclipse://note/1", "A note")])
    store = SimpleNamespace(favorites=[Tab("https://moved.example/", "F", home_url="https://f.example/")], spaces=[work],
                            everywhere=[work])
    text, count = bookmarks_html(store)
    assert count == 3 and "eclipse://" not in text
    nodes = parse_bookmarks_html(text)
    favorite, space = nodes  # (an importer puts what's in Favorites first, out of its folder)
    assert favorite.title == "F" and space.name == "Work & <Play>"
    assert [t.url for t in walk_tabs(nodes)] == ["https://f.example/", "https://a.example/?x=1&y=2", "https://b.example/"]
    assert space.children[0].name == "Docs" and space.children[0].children[0].title == 'A "quoted"'

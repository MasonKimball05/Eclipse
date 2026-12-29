"""Bookmarks and history from Chrome-like browsers and Safari: fake profiles, never your real ones."""

import json
import plistlib
import sqlite3

from browser import browser_import as bi
from browser.models import Folder, Store, Tab, walk_tabs

CHROME_TS = lambda unix: int((unix + 11_644_473_600) * 1_000_000)  # noqa: E731


def _chrome_profile(folder, bar, other=(), history=()):
    folder.mkdir(parents=True)
    (folder / "Bookmarks").write_text(json.dumps({"roots": {
        "bookmark_bar": {"children": bar}, "other": {"children": list(other)}, "synced": {"children": []}}}))
    with sqlite3.connect(folder / "History") as db:
        db.execute("CREATE TABLE urls (url TEXT, title TEXT, last_visit_time INTEGER, visit_count INTEGER, "
                   "hidden INTEGER)")
        db.executemany("INSERT INTO urls VALUES (?, ?, ?, ?, 0)", history)


def _url(name, url):
    return {"type": "url", "name": name, "url": url}


def test_a_chrome_profile_becomes_a_space_with_its_folders(tmp_path):
    chrome = tmp_path / "Chrome"
    _chrome_profile(chrome / "Default", [
        _url("GitHub", "https://github.com/"),
        {"type": "folder", "name": "Reading", "children": [_url("HN", "https://news.ycombinator.com/"),
                                                           _url("Settings", "chrome://settings")]}],
        other=[_url("Bank", "https://bank.example/")],
        history=[("https://github.com/", "GitHub", CHROME_TS(1_700_000_000), 42)])
    _chrome_profile(chrome / "Profile 1", [_url("Work", "https://work.example/")])
    (chrome / "Local State").write_text(json.dumps({"profile": {"info_cache": {
        "Default": {"name": "Personal"}, "Profile 1": {"name": "Work"}}}}))
    found = bi.read_chromium("Chrome", chrome)
    assert [s.name for s in found.spaces] == ["Chrome · Personal", "Chrome · Work"]
    personal = found.spaces[0].pinned
    assert isinstance(personal[0], Tab) and personal[0].home_url == "https://github.com/"
    assert isinstance(personal[1], Folder) and [t.title for t in personal[1].children] == ["HN"]  # (no chrome://)
    assert personal[2].name == "Other Bookmarks" and personal[2].children[0].url == "https://bank.example/"
    assert found.history == [{"url": "https://github.com/", "title": "GitHub", "ts": 1_700_000_000, "visits": 42}]
    assert found.bookmark_count == 4


def test_safaris_own_files(tmp_path):
    leaf = lambda title, url: {"WebBookmarkType": "WebBookmarkTypeLeaf", "URLString": url,  # noqa: E731
                               "URIDictionary": {"title": title}}
    plist = {"Children": [
        {"WebBookmarkType": "WebBookmarkTypeList", "Title": "BookmarksBar", "Children": [leaf("Apple", "https://apple.com/")]},
        {"WebBookmarkType": "WebBookmarkTypeList", "Title": "BookmarksMenu", "Children": [leaf("Docs", "https://docs.example/")]},
        {"WebBookmarkType": "WebBookmarkTypeList", "Title": "com.apple.ReadingList", "Children": [leaf("Later", "https://later.example/")]}]}
    (tmp_path / "Bookmarks.plist").write_bytes(plistlib.dumps(plist, fmt=plistlib.FMT_BINARY))
    nodes = bi.safari_bookmarks(tmp_path / "Bookmarks.plist")
    assert nodes[0].url == "https://apple.com/" and nodes[1].name == "Bookmarks Menu"
    assert [t.url for t in walk_tabs(nodes)] == ["https://apple.com/", "https://docs.example/"]  # (no Reading List)
    with sqlite3.connect(tmp_path / "History.db") as db:
        db.execute("CREATE TABLE history_items (id INTEGER, url TEXT, visit_count INTEGER)")
        db.execute("CREATE TABLE history_visits (history_item INTEGER, visit_time REAL, title TEXT)")
        db.execute("INSERT INTO history_items VALUES (1, 'https://apple.com/', 7)")
        db.executemany("INSERT INTO history_visits VALUES (1, ?, 'Apple')", [(700_000_000.0,), (721_692_800.0,)])
    assert bi.safari_history(tmp_path / "History.db") == [
        {"url": "https://apple.com/", "title": "Apple", "ts": 721_692_800.0 + 978_307_200, "visits": 7}]


SAFARI_EXPORT = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<HTML><META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8"><Title>Bookmarks</Title><H1>Bookmarks</H1>
<DT><H3 FOLDED>Favourites</H3>
<DL><p>
<DT><A HREF="https://apple.com/">Apple</A>
<DT><H3 FOLDED>News</H3>
<DL><p><DT><A HREF="https://bbc.co.uk/news">BBC &amp; more</A></DL><p>
</DL><p>
<DT><H3 FOLDED>Bookmarks Menu</H3>
<DL><p><DT><A HREF="https://docs.example/">Docs</A></DL><p>
<DT><H3 id="com.apple.ReadingList">Reading List</H3>
<DL><p><DT><A HREF="javascript:void(0)">Not a page</A></DL><p>
</HTML>"""

CHROME_EXPORT = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<TITLE>Bookmarks</TITLE><H1>Bookmarks</H1>
<DL><p>
    <DT><H3 PERSONAL_TOOLBAR_FOLDER="true">Bookmarks bar</H3>
    <DL><p>
        <DT><A HREF="https://github.com/">GitHub</A>
    </DL><p>
    <DT><A HREF="https://loose.example/">Loose</A>
</DL><p>"""


def test_an_exported_bookmarks_file_from_safari_or_chrome():
    safari = bi.parse_bookmarks_html(SAFARI_EXPORT)
    assert [n.title if isinstance(n, Tab) else n.name for n in safari] == ["Apple", "News", "Bookmarks Menu"]
    assert safari[1].children[0].title == "BBC & more"
    assert [n.name if isinstance(n, Folder) else n.url for n in safari[2].children] == [
        "https://docs.example/"]  # (the Reading List, holding only a javascript: link, is gone)
    assert len(safari) == 3
    chrome = bi.parse_bookmarks_html(CHROME_EXPORT)
    assert chrome[0].url == "https://github.com/" and chrome[1].name == "Other Bookmarks"


def test_bringing_it_in_replaces_the_starter_spaces_once(tmp_path):
    store = Store(tmp_path / "session.json")
    assert store.is_new and [s.name for s in store.spaces] == ["Personal", "Work"]
    imported = bi.BrowserImport("Chrome", spaces=[bi._space("Chrome", 0, "chrome-default",
                                                            [Tab("https://a.example/", "A", home_url="https://a.example/")])],
                                history=[{"url": "https://a.example/", "title": "A", "ts": 1.0, "visits": 3}])
    bi.apply(store, imported)
    assert [s.name for s in store.spaces] == ["Chrome"] and store.active_space_id == "import-chrome-default"
    assert store.history[0]["url"] == "https://a.example/"
    space = store.spaces[0]
    space.name, space.today = "My Chrome", [Tab("https://open.example/", "Open")]
    store.spaces.append(type(space)("Mine", "#000000"))  # (an empty Space of your own, made later)
    again = bi.BrowserImport("Chrome", spaces=[bi._space("Chrome", 0, "chrome-default",
                                                         [Tab("https://b.example/", "B", home_url="https://b.example/")])])
    bi.apply(store, again)  # (again: the bookmarks refreshed, the rest kept, your empty Space left alone)
    assert [s.name for s in store.spaces] == ["My Chrome", "Mine"]
    assert [t.url for t in store.spaces[0].pinned] == ["https://b.example/"]
    assert [t.url for t in store.spaces[0].today] == ["https://open.example/"]


def test_safari_imported_either_way_is_the_same_space(tmp_path):
    """Read directly it was "import-safari", from an exported file "import-Safari-file": imported once each way,
    there were two Safari Spaces with the same bookmarks."""
    from browser import browser_import
    exported = tmp_path / "Bookmarks.html"
    exported.write_text('<DL><DT><A HREF="https://example.com/">Example</A></DL>')
    from_file = browser_import.read_bookmarks_file(exported)
    direct_id = browser_import._space("Safari", 0, "safari", []).id
    assert from_file.spaces[0].id == direct_id


def _firefox(folder, name="default-release", path=None, history=()):
    """A Firefox profile, with only the tables and columns that are read."""
    profile = path or folder / "Profiles" / f"abc.{name}"
    profile.mkdir(parents=True)
    with sqlite3.connect(profile / "places.sqlite") as db:
        db.execute("CREATE TABLE moz_places (id INTEGER, url TEXT, title TEXT, last_visit_date INTEGER, "
                   "visit_count INTEGER, hidden INTEGER)")
        db.execute("CREATE TABLE moz_bookmarks (id INTEGER, type INTEGER, parent INTEGER, title TEXT, guid TEXT, "
                   "fk INTEGER, position INTEGER)")
        db.executemany("INSERT INTO moz_places VALUES (?, ?, ?, ?, ?, 0)", [
            (1, "https://bar.example/", "Bar", 1_700_000_000_000_000, 7), (2, "https://deep.example/", "Deep", None, 0),
            (3, "about:config", "Config", None, 0), (4, "https://phone.example/", "Phone", None, 0)])
        db.executemany("INSERT INTO moz_bookmarks VALUES (?, ?, ?, ?, ?, ?, ?)", [
            (1, 2, 0, "", "root________", None, 0), (2, 2, 1, "menu", "menu________", None, 0),
            (3, 2, 1, "toolbar", "toolbar_____", None, 1), (5, 2, 1, "mobile", "mobile______", None, 3),
            (10, 2, 3, "Reading", "f1", None, 0), (11, 1, 3, "My Bar", "b1", 1, 1), (12, 1, 10, None, "b2", 2, 0),
            (13, 1, 3, "Config", "b3", 3, 2), (14, 1, 5, "Phone", "b4", 4, 0), (15, 3, 3, None, "sep", None, 3)])
    return profile


def test_a_firefox_profile_becomes_a_space(tmp_path):
    fox = tmp_path / "Firefox"
    profile = _firefox(fox)
    (fox / "profiles.ini").write_text("[Install1]\nDefault=x\n[Profile0]\nName=default-release\nIsRelative=1\n"
                                      "Path=Profiles/abc.default-release\n[Profile1]\nName=never-used\nPath=Profiles/none\n")
    with sqlite3.connect(profile / "favicons.sqlite") as db:
        db.execute("CREATE TABLE moz_pages_w_icons (id INTEGER, page_url TEXT)")
        db.execute("CREATE TABLE moz_icons (id INTEGER, width INTEGER, data BLOB)")
        db.execute("CREATE TABLE moz_icons_to_pages (page_id INTEGER, icon_id INTEGER)")
        db.execute("INSERT INTO moz_pages_w_icons VALUES (1, 'https://bar.example/')")
        db.executemany("INSERT INTO moz_icons VALUES (?, ?, ?)", [(1, 16, b"\x89PNG small"), (2, 32, b"\x89PNG big"),
                                                                  (3, 64, b"<svg>")])
        db.executemany("INSERT INTO moz_icons_to_pages VALUES (1, ?)", [(1,), (2,), (3,)])
    found = bi.read_firefox("Firefox", fox)
    assert [s.name for s in found.spaces] == ["Firefox"]
    folder, bar, phone = found.spaces[0].pinned
    assert folder.name == "Reading" and [t.url for t in folder.children] == ["https://deep.example/"]
    assert bar.custom_title == "My Bar" and phone.name == "Mobile Bookmarks"
    assert found.history == [{"url": "https://bar.example/", "title": "Bar", "ts": 1_700_000_000, "visits": 7}]
    assert found.favicons == {"https://bar.example/": b"\x89PNG big"}


def test_firefoxs_newest_bookmarks_are_read_while_its_open(tmp_path):
    """Firefox writes ahead: what's newest is in a file beside the database until it's closed."""
    fox = tmp_path / "Firefox"
    profile = _firefox(fox)
    (fox / "profiles.ini").write_text("[Profile0]\nName=me\nPath=Profiles/abc.default-release\n")
    db = sqlite3.connect(profile / "places.sqlite")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("INSERT INTO moz_places VALUES (9, 'https://new.example/', 'New', NULL, 0, 0)")
    db.execute("INSERT INTO moz_bookmarks VALUES (20, 1, 3, 'New', 'b9', 9, 9)")
    db.commit()
    try:
        assert "https://new.example/" in [t.url for t in walk_tabs(bi.read_firefox("Firefox", fox).spaces[0].pinned)]
    finally:
        db.close()


def test_two_firefox_profiles_one_damaged(tmp_path):
    zen = tmp_path / "zen"
    elsewhere = _firefox(zen, path=tmp_path / "elsewhere")
    broken = zen / "Profiles" / "broken"
    broken.mkdir(parents=True)
    (broken / "places.sqlite").write_text("not a database")
    (zen / "profiles.ini").write_text(f"[Profile0]\nName=Work\nIsRelative=0\nPath={elsewhere}\n"
                                      "[Profile1]\nName=Old\nPath=Profiles/broken\n")
    assert [s.name for s in bi.read_firefox("Zen", zen).spaces] == ["Zen · Work"]


def test_operas_profile_is_its_own_folder(tmp_path):
    opera = tmp_path / "Opera"
    _chrome_profile(opera, [_url("News", "https://news.example/")])
    (opera / "NativeMessagingHosts").mkdir()
    found = bi.read_chromium("Opera", opera)
    assert [s.name for s in found.spaces] == ["Opera"] and found.spaces[0].pinned[0].url == "https://news.example/"


def test_dia_has_history_and_no_bookmarks(tmp_path, monkeypatch):
    dia = tmp_path / "Dia"
    _chrome_profile(dia / "Default", [], history=[("https://dia.example/", "Dia", CHROME_TS(1_700_000_000), 3)])
    (dia / "Default" / "Bookmarks").unlink()
    monkeypatch.setattr(bi, "CHROMIUM_BROWSERS", {"Dia": (dia, "Dia Safe Storage")})
    assert bi.chromium_installed() == ["Dia"] and not bi.has_bookmarks("Dia")
    found = bi.read_chromium("Dia")
    assert found.spaces == [] and [h["url"] for h in found.history] == ["https://dia.example/"]


def test_a_signed_in_chromes_account_bookmarks_come_too(tmp_path):
    chrome = tmp_path / "Chrome"
    _chrome_profile(chrome / "Default", [_url("Here", "https://here.example/")])
    (chrome / "Default" / "AccountBookmarks").write_text(json.dumps({"roots": {"bookmark_bar": {"children": [
        _url("Here", "https://here.example/"), _url("Account", "https://account.example/")]}}}))
    pinned = bi.read_chromium("Chrome", chrome).spaces[0].pinned
    assert [t.url for t in walk_tabs(pinned)] == ["https://here.example/", "https://account.example/"]


def test_where_browsers_keep_things_on_windows(tmp_path):
    from browser import password_store
    env = {"LOCALAPPDATA": str(tmp_path / "Local"), "APPDATA": str(tmp_path / "Roaming")}
    folders = password_store.data_folders(True, env)
    assert folders["Edge"] == (tmp_path / "Local" / "Microsoft" / "Edge" / "User Data", "")
    assert folders["Opera"][0] == tmp_path / "Roaming" / "Opera Software" / "Opera Stable" and "Arc" not in folders
    assert bi.firefox_folders(True, env)["Firefox"] == tmp_path / "Roaming" / "Mozilla" / "Firefox"
    assert password_store.data_folders(False, {}, tmp_path, linux=False)["Chrome"] == (
        tmp_path / "Library" / "Application Support" / "Google" / "Chrome", "Chrome Safe Storage")


def test_windows_passwords_arent_offered_directly(tmp_path, monkeypatch):
    """There each browser locks them so only it can read them: they come from the file it exports."""
    from browser import password_store
    profile = tmp_path / "Default"
    profile.mkdir()
    (profile / "Login Data").write_text("")
    monkeypatch.setattr(password_store, "CHROMIUM_BROWSERS", {"Chrome": (tmp_path, "")})
    assert password_store.browsers_installed() == []


def test_a_second_bookmarks_file_adds_to_the_first(tmp_path):
    """Any browser's file goes in the same Space: the second one's bookmarks replaced the first one's."""
    from browser.import_screen import _read
    store = Store(tmp_path / "state.json")
    for name, links in (("orion", ("a", "b")), ("other", ("b", "c"))):
        path = tmp_path / f"{name}.html"
        path.write_text("<DL>" + "".join(f'<DT><A HREF="https://{x}.example/">{x}</A>' for x in links) + "</DL>")
        bi.apply(store, _read({"name": "Another Browser", "kind": "file", "file": str(path)}))
    space = store.space("import-imported-bookmarks")
    assert [t.url for t in space.pinned] == ["https://a.example/", "https://b.example/", "https://c.example/"]


def test_where_browsers_keep_things_on_linux(tmp_path):
    from browser import password_store
    chromium = lambda env=None: password_store.data_folders(False, env or {}, tmp_path, linux=True)  # noqa: E731
    firefox = lambda env=None: bi.firefox_folders(False, env or {}, tmp_path, linux=True)  # noqa: E731
    assert chromium()["Chrome"] == (tmp_path / ".config" / "google-chrome", "") and "Arc" not in chromium() and "Dia" not in chromium()
    assert firefox()["Firefox"] == tmp_path / ".mozilla" / "firefox"
    assert chromium({"XDG_CONFIG_HOME": str(tmp_path / "mine")})["Edge"][0] == tmp_path / "mine" / "microsoft-edge"
    # From a Snap or a Flatpak: a corner of its own
    snap, flat = tmp_path / "snap/chromium/common/chromium", tmp_path / ".var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser"
    for folder in (snap, flat):
        folder.mkdir(parents=True)
    assert chromium()["Chromium"][0] == snap and chromium()["Brave"][0] == flat
    for place in ("snap/firefox/common/.mozilla/firefox", ".config/mozilla/firefox"):
        (tmp_path / place).mkdir(parents=True)
        (tmp_path / place / "profiles.ini").write_text("")
        assert firefox()["Firefox"] == tmp_path / place  # (Firefox's newer place comes before a Snap's)
    (tmp_path / ".mozilla/firefox").mkdir(parents=True)  # (left empty, as an older one can be)
    assert firefox()["Firefox"] == tmp_path / ".config/mozilla/firefox"

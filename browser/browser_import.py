# Bookmarks and history from the browser you're coming from: Chrome and the browsers built like it (Brave,
# Edge, Vivaldi, Opera, Dia…), Firefox and the ones built like that (Zen, LibreWolf…), Safari, and any other from the
# bookmarks file it exports. (Arc has its own, fuller import: arc_import.py. Passwords are in
# password_store.py.)
#
# Each browser's bookmarks become a Space of its own: the bookmarks bar as pinned tabs, its folders as folders,
# the rest of the bookmarks in a folder after them. History goes into ⌘T's suggestions, visit counts and all.
# Everything is only ever read, from copies (the browser may have its files open).
#
# Safari keeps its bookmarks where macOS asks for Full Disk Access before any other app reads them. Rather than
# ask for that, Eclipse takes the file Safari exports (File → Export → Bookmarks), which is the same format
# Firefox and Chrome export too; with Full Disk Access granted it reads Safari's own, history included.
#
# Dia has no bookmarks, and its pinned tabs are in files locked with its own key: its history and passwords come over.

import configparser
import json
import os
import plistlib
import shutil
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

from . import storage
from .arc_import import HISTORY_IMPORT_LIMIT, _read_favicons, _read_history
from .models import Folder, Space, Tab, walk_tabs
from .password_store import CHROMIUM_BROWSERS, LINUX, WINDOWS, profile_folders
from .theme import PALETTE

SAFARI = Path.home() / "Library" / "Safari"
MAC_EPOCH_OFFSET = 978_307_200  # seconds between 1970-01-01 and 2001-01-01 (Safari's dates)
BAR_NAMES = {"bookmarks bar", "bookmarks toolbar", "favorites", "favourites", "favorites bar", "bookmarksbar"}  # (Safari in British English says Favourites)


def _pruned(nodes) -> list:
    """Without empty folders (one holding only a javascript: bookmarklet, say) or a Reading List."""
    kept = []
    for node in nodes:
        if isinstance(node, Folder):
            node.children = _pruned(node.children)
            if not node.children or node.name in ("Reading List", "com.apple.ReadingList"):
                continue
        kept.append(node)
    return kept


@dataclass
class BrowserImport:
    name: str
    spaces: list[Space] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)
    favicons: dict[str, bytes] = field(default_factory=dict)
    adds: bool = False  # (its bookmarks join what an import before it brought, rather than taking their place)

    @property
    def bookmark_count(self) -> int:
        return sum(len(list(walk_tabs(s.pinned))) for s in self.spaces)


# --- Chrome and the browsers built like it ------------------------------------------------------------

BOOKMARK_FILES = ("Bookmarks", "AccountBookmarks")  # (this computer's, and those of the account Chrome's signed in to)

def chromium_installed() -> list[str]:
    """The Chromium browsers here with bookmarks or history (Arc left out: it has its own import)."""
    return [name for name in CHROMIUM_BROWSERS if name != "Arc" and chromium_profiles(name)]


def chromium_profiles(name: str, folder: Path | None = None) -> list[tuple[Path, str]]:
    """A browser's profiles: (folder, the name you gave it), the ones with bookmarks or history."""
    folder = folder or CHROMIUM_BROWSERS[name][0]
    try:
        names = json.loads((folder / "Local State").read_text()).get("profile", {}).get("info_cache", {})
    except (OSError, ValueError):
        names = {}
    try:
        found = [p for p in profile_folders(folder) if any((p / f).exists() for f in (*BOOKMARK_FILES, "History"))]
    except OSError:
        return []
    return [(p, (names.get(p.name) or {}).get("name") or p.name) for p in found]


def _chromium_nodes(children) -> list:
    nodes = []
    for child in children or []:
        if child.get("type") == "url" and str(child.get("url", "")).startswith(("http://", "https://")):
            nodes.append(Tab(child["url"], child.get("name") or "", home_url=child["url"],
                             custom_title=child.get("name") or None))
        elif child.get("type") == "folder":
            nodes.append(Folder(child.get("name") or "Folder", _chromium_nodes(child.get("children")),
                                expanded=False))
    return nodes


def chromium_bookmarks(path: Path) -> list:
    """A profile's bookmarks as pinned tabs and folders: the bar's first, then the rest in folders."""
    roots = json.loads(path.read_text()).get("roots", {})
    nodes = _chromium_nodes(roots.get("bookmark_bar", {}).get("children"))
    for key, title in (("other", "Other Bookmarks"), ("synced", "Mobile Bookmarks")):
        rest = _chromium_nodes(roots.get(key, {}).get("children"))
        if rest:
            nodes.append(Folder(title, rest, expanded=False))
    return _pruned(nodes)


def has_bookmarks(name: str) -> bool:
    return any((p / f).exists() for p, _label in chromium_profiles(name) for f in BOOKMARK_FILES)


def _profile_bookmarks(profile: Path) -> list:
    """Both of a profile's bookmarks files, the second's only where the first hasn't got them."""
    nodes = []
    for name in BOOKMARK_FILES:
        try:
            more = chromium_bookmarks(profile / name) if (profile / name).exists() else []
        except (OSError, ValueError, AttributeError):
            continue
        have = {t.url for t in walk_tabs(nodes)}
        nodes += _pruned(_without(more, have))
    return nodes


def _without(nodes, urls) -> list:
    kept = []
    for node in nodes:
        if isinstance(node, Folder):
            node.children = _without(node.children, urls)
        elif node.url in urls:
            continue
        kept.append(node)
    return kept


def read_chromium(name: str, folder: Path | None = None) -> BrowserImport:
    result = BrowserImport(name)
    profiles, held = chromium_profiles(name, folder), None
    with tempfile.TemporaryDirectory() as scratch:
        for index, (profile, label) in enumerate(profiles):
            pinned = _profile_bookmarks(profile)
            if pinned:
                title = name if len(profiles) == 1 else f"{name} · {label}"
                result.spaces.append(_space(title, len(result.spaces), f"{name}-{profile.name}", pinned))
            work = Path(scratch) / str(index)
            work.mkdir()
            try:
                result.history += _read_history(profile / "History", work)
            except (OSError, sqlite3.Error) as error:
                held = error if isinstance(error, PermissionError) else held
                pass  # (a history file it was halfway through writing: the bookmarks still come)
        urls = {t.url for s in result.spaces for t in walk_tabs(s.pinned)}
        if profiles:
            try:
                result.favicons = _read_favicons(profiles[0][0] / "Favicons", Path(scratch), urls)
            except (OSError, sqlite3.Error):
                pass
    if held is not None and not result.spaces and not result.history:
        raise held  # (its files held open, on Windows: said, rather than "nothing to bring")
    return result


def _space(title, index, key, pinned) -> Space:
    slug = "".join(c if c.isalnum() else "-" for c in key.lower())
    return Space(title, PALETTE[(index + 2) % len(PALETTE)][1], "", space_id=f"import-{slug}", pinned=pinned)


def _copied(db: Path, scratch: Path) -> Path:
    """A copy of a database, with what's still to be written into it (-wal: the newest visits are there)."""
    copy = scratch / db.name
    shutil.copy2(db, copy)
    for extra in ("-wal", "-shm"):
        if Path(f"{db}{extra}").exists():
            shutil.copy2(f"{db}{extra}", f"{copy}{extra}")
    return copy


# --- Firefox and the browsers built like it ---------------------------------------------------------------


def firefox_folders(windows=WINDOWS, env=os.environ, home=None, linux=LINUX) -> dict[str, Path]:
    home = home or Path.home()
    if linux and not windows:
        config = Path(env.get("XDG_CONFIG_HOME") or home / ".config")

        def place(old, new, snap, flatpak):  # (in the home folder till lately, now in ~/.config; or a Snap's or a Flatpak's own)
            boxes = [home, *([home / "snap" / snap / "common"] if snap else []), home / ".var" / "app" / flatpak]
            places = [box / name for box in boxes for name in (old, f".config/{new}", f"config/{new}")]
            places.insert(1, config / new)
            return next((p for p in places if (p / "profiles.ini").is_file()), places[0])
        return {"Firefox": place(".mozilla/firefox", "mozilla/firefox", "firefox", "org.mozilla.firefox"),
                "Zen": place(".zen", "zen", "", "app.zen_browser.zen"),
                "LibreWolf": place(".librewolf", "librewolf/librewolf", "", "io.gitlab.librewolf-community"),
                "Waterfox": place(".waterfox", "waterfox", "", "net.waterfox.waterfox"),
                "Floorp": place(".floorp", "floorp", "", "one.ablaze.floorp")}
    base = Path(env.get("APPDATA") or home / "AppData" / "Roaming") if windows else home / "Library" / "Application Support"
    return {"Firefox": base / "Mozilla" / "Firefox" if windows else base / "Firefox", "Zen": base / "zen",
            "LibreWolf": base / "librewolf", "Waterfox": base / "Waterfox", "Floorp": base / "Floorp"}


FIREFOX_BROWSERS = firefox_folders()
FIREFOX_BAR, FIREFOX_REST = "toolbar_____", (("menu________", "Bookmarks Menu"), ("unfiled_____", "Other Bookmarks"),
                                               ("mobile______", "Mobile Bookmarks"))


def firefox_installed() -> list[str]:
    return [name for name in FIREFOX_BROWSERS if firefox_profiles(name)]


def firefox_profiles(name: str, folder: Path | None = None) -> list[tuple[Path, str]]:
    """A browser's profiles: (folder, its name), the ones that have been used."""
    folder = folder or FIREFOX_BROWSERS[name]
    listed = configparser.ConfigParser(interpolation=None)
    try:
        listed.read_string((folder / "profiles.ini").read_text(encoding="utf-8"))
    except (OSError, ValueError, configparser.Error):
        return []
    found = []
    for section in listed.sections():
        path = listed[section].get("Path")
        if section.startswith("Profile") and path:
            profile = folder / path  # (one kept elsewhere has its whole path: that wins)
            if (profile / "places.sqlite").exists():
                found.append((profile, listed[section].get("Name") or profile.name))
    return found


def _firefox_nodes(rows, parent, depth=0) -> list:
    nodes = []
    for number, kind, title, url in rows.get(parent, []) if depth < 50 else []:
        if kind == 1 and str(url or "").startswith(("http://", "https://")):
            nodes.append(Tab(url, title or "", home_url=url, custom_title=title or None))
        elif kind == 2:
            nodes.append(Folder(title or "Folder", _firefox_nodes(rows, number, depth + 1), expanded=False))
    return nodes


def firefox_places(path: Path) -> tuple[list, list[dict]]:
    """A profile's bookmarks, as pinned tabs and folders, and its history (from places.sqlite, copied)."""
    with tempfile.TemporaryDirectory() as scratch, closing(sqlite3.connect(_copied(path, Path(scratch)))) as conn:
        roots, rows = {}, {}
        for number, kind, parent, title, guid, url in conn.execute(
                "SELECT b.id, b.type, b.parent, b.title, b.guid, p.url FROM moz_bookmarks b "
                "LEFT JOIN moz_places p ON p.id = b.fk ORDER BY b.parent, b.position"):
            roots[guid] = number
            rows.setdefault(parent, []).append((number, kind, title, url))
        visits = conn.execute(
            "SELECT url, title, last_visit_date, visit_count FROM moz_places WHERE hidden = 0 AND "
            "last_visit_date IS NOT NULL ORDER BY last_visit_date DESC LIMIT ?", (HISTORY_IMPORT_LIMIT,)).fetchall()
    nodes = _firefox_nodes(rows, roots.get(FIREFOX_BAR))
    for guid, title in FIREFOX_REST:
        if rest := _firefox_nodes(rows, roots.get(guid)):
            nodes.append(Folder(title, rest, expanded=False))
    return _pruned(nodes), [{"url": url, "title": title or "", "ts": when / 1_000_000, "visits": max(count or 1, 1)}
                            for url, title, when, count in visits if url.startswith(("http://", "https://"))]


def firefox_favicons(path: Path, urls: set[str]) -> dict[str, bytes]:
    """The icons of these pages (PNG ones: Firefox keeps some as SVG)."""
    icons = {}
    with tempfile.TemporaryDirectory() as scratch, closing(sqlite3.connect(_copied(path, Path(scratch)))) as conn:
        for url, image in conn.execute(
                "SELECT p.page_url, i.data FROM moz_pages_w_icons p JOIN moz_icons_to_pages m ON m.page_id = p.id "
                "JOIN moz_icons i ON i.id = m.icon_id WHERE i.width <= 256 ORDER BY i.width"):
            if url in urls and bytes(image or b"").startswith(b"\x89PNG"):
                icons[url] = bytes(image)
    return icons


def read_firefox(name: str, folder: Path | None = None) -> BrowserImport:
    result = BrowserImport(name)
    profiles = firefox_profiles(name, folder)
    for profile, label in profiles:
        try:
            pinned, history = firefox_places(profile / "places.sqlite")
        except (OSError, sqlite3.Error):
            if len(profiles) == 1:
                raise
            continue  # (one profile's damaged: the others still come)
        result.history += history
        if pinned:
            title = name if len(profiles) == 1 else f"{name} · {label}"
            result.spaces.append(_space(title, len(result.spaces), f"{name}-{profile.name}", pinned))
            try:
                result.favicons.update(firefox_favicons(profile / "favicons.sqlite", {t.url for t in walk_tabs(pinned)}))
            except (OSError, sqlite3.Error):
                pass  # (they come as each page is opened)
    return result


# --- Safari -----------------------------------------------------------------------------------------------

def safari_installed() -> bool:
    return (Path("/Applications/Safari.app").exists() or SAFARI.exists())


def _safari_nodes(children) -> list:
    nodes = []
    for child in children or []:
        kind = child.get("WebBookmarkType")
        if kind == "WebBookmarkTypeLeaf" and str(child.get("URLString", "")).startswith(("http://", "https://")):
            title = (child.get("URIDictionary") or {}).get("title") or ""
            nodes.append(Tab(child["URLString"], title, home_url=child["URLString"], custom_title=title or None))
        elif kind == "WebBookmarkTypeList" and child.get("Title") != "com.apple.ReadingList":
            nodes.append(Folder(child.get("Title") or "Folder", _safari_nodes(child.get("Children")), expanded=False))
    return nodes


def safari_bookmarks(path: Path | None = None) -> list:
    """Safari's own bookmarks (raises PermissionError without Full Disk Access): Favorites, then the rest."""
    data = plistlib.loads((path or SAFARI / "Bookmarks.plist").read_bytes())
    nodes, rest = [], []
    for top in _safari_nodes(data.get("Children")):
        if isinstance(top, Folder) and top.name.lower() in BAR_NAMES:
            nodes = top.children + nodes
        elif isinstance(top, Folder) and top.name == "BookmarksMenu":
            rest += top.children
        else:
            rest.append(top)
    return _pruned(nodes + ([Folder("Bookmarks Menu", rest, expanded=False)] if rest else []))


def safari_history(path: Path | None = None) -> list[dict]:
    with tempfile.TemporaryDirectory() as scratch:
        copy = _copied(path or SAFARI / "History.db", Path(scratch))
        with closing(sqlite3.connect(copy)) as conn:  # (closed: Windows can't delete an open copy)
            rows = conn.execute(
                "SELECT i.url, v.title, MAX(v.visit_time), i.visit_count FROM history_items i "
                "JOIN history_visits v ON v.history_item = i.id GROUP BY i.id ORDER BY MAX(v.visit_time) DESC "
                "LIMIT ?", (HISTORY_IMPORT_LIMIT,)).fetchall()
    return [{"url": url, "title": title or "", "ts": t + MAC_EPOCH_OFFSET, "visits": max(count or 1, 1)}
            for url, title, t, count in rows if url.startswith(("http://", "https://"))]


def read_safari() -> BrowserImport:
    """Safari's bookmarks and history, read directly: PermissionError without Full Disk Access."""
    result = BrowserImport("Safari")
    pinned = safari_bookmarks()
    if pinned:
        result.spaces.append(_space("Safari", 0, "safari", pinned))
    try:
        result.history = safari_history()
    except (OSError, sqlite3.Error):
        pass
    return result


# --- An exported bookmarks file (Safari, Firefox, Chrome: all the same format) ----------------------------

class _Netscape(HTMLParser):
    """<DT><H3>Folder</H3><DL><DT><A HREF="…">Title</A>…</DL>: the bookmarks file every browser exports."""

    def __init__(self):
        super().__init__()
        self.stack = [[]]
        self.pending_folder = None
        self.text, self.href, self.into = "", None, None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href, self.text, self.into = dict(attrs).get("href") or "", "", "a"
        elif tag == "h3":
            self.text, self.into = "", "h3"
        elif tag == "dl":
            folder = Folder(self.pending_folder or "Folder", [], expanded=False)
            self.stack[-1].append(folder)
            self.stack.append(folder.children)
            self.pending_folder = None

    def handle_endtag(self, tag):
        if tag == "a" and self.into == "a":
            if self.href.startswith(("http://", "https://")):
                title = self.text.strip()
                self.stack[-1].append(Tab(self.href, title, home_url=self.href, custom_title=title or None))
            self.into = None
        elif tag == "h3" and self.into == "h3":
            self.pending_folder, self.into = self.text.strip(), None
        elif tag == "dl" and len(self.stack) > 1:
            self.stack.pop()

    def handle_data(self, data):
        if self.into:
            self.text += data


def parse_bookmarks_html(text: str) -> list:
    parser = _Netscape()
    parser.feed(text)
    nodes = _pruned(parser.stack[0])
    # (the file's outermost list is a folder of its own: open it)
    while len(nodes) == 1 and isinstance(nodes[0], Folder) and nodes[0].name in ("Folder", "Bookmarks"):
        nodes = nodes[0].children
    bar = [n for n in nodes if isinstance(n, Folder) and n.name.lower() in BAR_NAMES]
    rest = [n for n in nodes if n not in bar]
    first = [child for folder in bar for child in folder.children]
    if not first or (len(rest) == 1 and isinstance(rest[0], Folder)):
        return first + rest  # (one folder needs no folder round it)
    return first + ([Folder("Other Bookmarks", rest, expanded=False)] if rest else [])


def read_bookmarks_file(path: Path, name="Safari") -> BrowserImport:
    result = BrowserImport(name)
    pinned = parse_bookmarks_html(path.read_text(encoding="utf-8", errors="replace"))
    if pinned:
        # (the same Space as reading it directly: one each, and imported again by the other way, two "Safari"s)
        result.spaces.append(_space(name, 0, name.lower(), pinned))
    return result


# --- Bringing it in ---------------------------------------------------------------------------------------

def apply(store, imported: BrowserImport):
    """Add an import's Spaces and history. Importing again refreshes a Space's bookmarks (its pinned tabs) and
    keeps the rest: its Today tabs, name and color. (From a file, which could be any browser's, only what's new is added:
    a second browser's file replaced the first one's.) On a first launch's first import, the empty starter Spaces
    make way."""
    for page_url, image in imported.favicons.items():
        storage.save_favicon_png(page_url, image)
    if imported.spaces and store.is_new:
        store.spaces = [s for s in store.spaces if s.pinned or s.today or s.id.startswith(("arc-", "import-"))]
    for space in imported.spaces:
        existing = store.space(space.id)
        if existing is not None and imported.adds:
            existing.pinned += _pruned(_without(space.pinned, {t.url for t in walk_tabs(existing.pinned)}))
        elif existing is not None:
            existing.pinned = space.pinned
        else:
            store.spaces.append(space)
    store.merge_history(imported.history)
    if imported.spaces and store.is_new:
        store.active_space_id = imported.spaces[0].id
        store.is_new = False  # (once: an import later on leaves your own empty Spaces alone)
    store._changed()

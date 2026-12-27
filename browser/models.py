# The data side of the browser, kept free of any widgets.
#
# Arc's model, which we copy:
#   - Favorites: a small grid of tabs shared by every Space
#   - Spaces: each has its own name, color, pinned tabs and "Today" tabs
#   - Pinned tabs remember a home URL; closing one just unloads it
#   - Today tabs are ephemeral and get archived after sitting unused for a while
#   - Pinned and Today tabs can be grouped into (nested) folders (Tidy Tabs makes Today ones)

import json
import threading
import time
import uuid

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal

from . import sound, storage
from .theme import PALETTE

FAVORITES, PINNED, TODAY = "favorites", "pinned", "today"

HISTORY_LIMIT = 5000
HISTORY_SAVE_MS = 15_000  # (history saved this long after it changes: the session file, half a second)
ARCHIVE_LIMIT = 300


def frecency(entry: dict, now: float | None = None) -> float:
    """How likely you want this history entry: visits, weighted by how recently (like Firefox's frecency)."""
    age_days = ((now or time.time()) - entry.get("ts", 0)) / 86400
    weight = 100 if age_days <= 4 else 70 if age_days <= 14 else 50 if age_days <= 31 else 30 if age_days <= 90 else 10
    return entry.get("visits", 1) * weight


def new_id() -> str:
    return uuid.uuid4().hex[:12]


DEFAULT_FAVORITES = [
    ("https://www.google.com/", "Google"),
    ("https://github.com/", "GitHub"),
    ("https://www.youtube.com/", "YouTube"),
    ("https://en.wikipedia.org/", "Wikipedia"),
]


@storage.remembered
def display_host(url: str) -> str:
    return QUrl(url).host().removeprefix("www.")


class Unknown:
    """What's saved with a tab, folder or Space that this Eclipse doesn't know (`extra`): something a newer one added.
    It's saved back as it was: dropped, going back a version for a day lost it for good."""
    KNOWN: frozenset = frozenset()
    extra: dict = {}

    def keep_unknown(self, d: dict):
        extra = {key: value for key, value in d.items() if key not in self.KNOWN}
        if extra:
            self.extra = extra
        return self


SESSION_VERSION = 1  # (raise it if what's saved changes so that an older Eclipse would read it wrong)


ONE_EDITOR = ("note:", "easel:", "constellation:")  # (tabs that save a file of their own: never two on one)


class Tab(Unknown, QObject):
    KNOWN = frozenset({"id", "url", "title", "home_url", "custom_title", "last_active", "scroll", "awake", "named"})
    # Emitted whenever anything the sidebar draws (title, icon, loaded state) changes
    changed = pyqtSignal()

    def __init__(self, url="", title="", home_url=None, custom_title=None, tab_id=None, last_active=None):
        super().__init__()
        self.id = tab_id or new_id()
        self.url = url
        self.title = title
        self.home_url = home_url          # only pinned tabs and favorites have one
        self.custom_title = custom_title  # set when the user renames the tab
        self.named = False                # (its custom title is one you typed: it stays with it when it's unpinned)
        self.last_active = last_active or time.time()
        self.view = None                  # the WebView, created lazily on first activation
        self.loading = False
        self.fresh = False                # new in a Live Folder, not opened yet (shows a dot)
        self.unread = None                # unread count from the page title ("3", "99+", "•"), not saved
        self.app_unread = None            # the same, from the site's own API (Parliament), not saved
        self.notified = False             # sent a notification you haven't looked at yet
        self.scroll = None                # {"url", "x", "y"}: where its page was scrolled, to go back to
        self.opened_from = None           # the tab whose menu opened it (Back's last stop), not saved
        self.came_from = ""               # the address of the page a link in it opened this tab from, not saved
        self.awake = False                # never put to sleep (a dashboard you keep an eye on)

    @property
    def label(self) -> str:
        return self.custom_title or self.title or display_host(self.url) or "New Tab"

    @property
    def icon(self):
        return storage.favicon(self.url)

    def to_dict(self) -> dict:
        return {
            **self.extra, "id": self.id, "url": self.url, "title": self.title, "home_url": self.home_url,
            "custom_title": self.custom_title, "last_active": self.last_active,
            **({"scroll": self.scroll} if self.scroll else {}),
            **({"awake": True} if self.awake else {}),
            **({"named": True} if self.named and self.custom_title else {}),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Tab":
        tab = cls(d.get("url", ""), d.get("title", ""), d.get("home_url"), d.get("custom_title"),
                  d.get("id"), d.get("last_active"))
        scroll = d.get("scroll")
        if isinstance(scroll, dict) and isinstance(scroll.get("y"), (int, float)):
            tab.scroll = scroll
        tab.awake = d.get("awake") is True
        tab.named = d.get("named") is True
        return tab.keep_unknown(d)




class Folder(Unknown):
    """A group of tabs (and other folders), in a Space's Pinned or Today section."""
    KNOWN = frozenset({"type", "id", "name", "expanded", "children", "live", "color", "icon"})

    def __init__(self, name="New Folder", children=None, folder_id=None, expanded=True, live=None, color=None,
                 icon=None):
        self.id = folder_id or new_id()
        self.name = name
        self.color: str | None = color  # (its icon's color, "#3b82f6", and a symbol in place of the folder's own:
        self.icon: str | None = icon    # picked in its menu; None for the usual)
        self.children: list = children or []
        self.expanded = expanded
        # A Live Folder's source, e.g. {"kind": "feed", "url": …} or {"kind": "github", "query": "review"},
        # plus what's been seen (see live_folders.py). None for an ordinary folder.
        self.live: dict | None = live
        if live:
            seen = set(live.get("seen", []))
            for child in walk_tabs(self.children):  # (its sub-folders' too: a GitHub folder has some)
                child.fresh = (child.home_url or child.url) not in seen

    def to_dict(self) -> dict:
        d = {**self.extra, "type": "folder", "id": self.id, "name": self.name, "expanded": self.expanded,
             "children": [n.to_dict() for n in self.children]}
        if self.live:
            d["live"] = self.live
        for key in ("color", "icon"):
            if getattr(self, key):
                d[key] = getattr(self, key)
        return d


def node_from_dict(d: dict):
    if d.get("type") == "folder":
        return Folder(d.get("name", "Folder"), [node_from_dict(c) for c in d.get("children", [])],
                      d.get("id"), d.get("expanded", True), d.get("live"), d.get("color"), d.get("icon")).keep_unknown(d)
    return Tab.from_dict(d)


def walk_tabs(nodes):
    for node in nodes:
        if isinstance(node, Folder):
            yield from walk_tabs(node.children)
        else:
            yield node


def walk_folders(nodes):
    for node in nodes:
        if isinstance(node, Folder):
            yield node
            yield from walk_folders(node.children)


def node_path(nodes, node, leaving=()) -> list[tuple[int, object, object]] | None:
    """Where `node` is in a tree, top down: [(index, folder, next), …, (index, node, next)]. `next` is what
    comes after it there and stays when the tabs in `leaving` go (a folder stays if it keeps a tab), so it
    can go back before that again, whatever has opened or closed elsewhere since."""
    going = {id(t) for t in leaving}

    def stays(n):
        return any(id(t) not in going for t in walk_tabs(n.children)) if isinstance(n, Folder) else id(n) not in going
    for i, n in enumerate(nodes):
        after = next((m for m in nodes[i + 1:] if stays(m)), None)
        if n is node:
            return [(i, n, after)]
        if isinstance(n, Folder):
            below = node_path(n.children, node, leaving)
            if below is not None:
                return [(i, n, after), *below]
    return None


def _containing_list(nodes, node):
    # The list (top-level or a folder's children) that directly holds `node`
    if any(n is node for n in nodes):
        return nodes
    for n in nodes:
        if isinstance(n, Folder):
            found = _containing_list(n.children, node)
            if found is not None:
                return found
    return None


class Space(Unknown):
    KNOWN = frozenset({"id", "name", "color", "icon", "emoji", "active_tab_id", "profile", "theme", "start_view", "pinned",
                       "today"})

    def __init__(self, name, color, icon="", space_id=None, pinned=None, today=None, active_tab_id=None,
                 profile="default", theme=None, start_view=None):
        self.id = space_id or new_id()
        self.start_view = start_view  # whether its start page shows (False: turned off here; else it does)
        self.theme: dict = theme or {}  # extra colors, intensity, light/dark, texture (see theme.py)
        self.profile = profile  # which browser profile (cookies, logins) this Space's tabs use
        self.name = name
        self.color = color
        self.icon = icon  # an emoji, or a line-icon name like "ph.planet" (see icons.py)
        self.pinned: list = pinned or []  # Tabs and Folders
        self.today: list = today or []  # Tabs and Folders
        self.active_tab_id = active_tab_id

    def to_dict(self) -> dict:
        return {
            **self.extra, "id": self.id, "name": self.name, "color": self.color, "icon": self.icon,
            "active_tab_id": self.active_tab_id, "profile": self.profile, "theme": self.theme,
            "start_view": self.start_view,
            "pinned": [t.to_dict() for t in self.pinned],
            "today": [t.to_dict() for t in self.today],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Space":
        return cls(d.get("name", "Space"), d.get("color", PALETTE[0][1]), d.get("icon", d.get("emoji", "")), d.get("id"),
                   [node_from_dict(t) for t in d.get("pinned", [])],
                   [node_from_dict(t) for t in d.get("today", [])],
                   d.get("active_tab_id"), d.get("profile", "default"), d.get("theme"), d.get("start_view")).keep_unknown(d)


class Room(Space):
    """The inside of a Constellation (constellations.py): tabs, Split Views and a last page of its own, as a Space has,
    but in a Space, not beside them. Its colors, profile and icon are that Space's, whatever they're changed to. Its `front`
    is the Constellation's own page: always there, and never a row, closed for good or moved."""
    KNOWN = frozenset({"id", "name", "home", "front", "active_tab_id", "pinned", "today"})

    def __init__(self, room_id, name, store, home_id, front=None, pinned=None, today=None, active_tab_id=None):
        self.id, self.name, self._store, self.home_id = room_id, name, store, home_id
        self.front = front or Tab(f"constellation:{room_id}", name)
        self.pinned: list = pinned or []
        self.today: list = today or []
        self.active_tab_id = active_tab_id

    @property
    def home(self) -> Space:
        """The Space it's in (the first, if that one's gone)."""
        spaces = self._store.spaces
        return next((s for s in spaces if s.id == self.home_id), spaces[0])

    def to_dict(self) -> dict:
        return {**self.extra, "id": self.id, "name": self.name, "home": self.home.id, "front": self.front.id, "active_tab_id": self.active_tab_id,
                "pinned": [t.to_dict() for t in self.pinned], "today": [t.to_dict() for t in self.today]}

    @classmethod
    def from_dict(cls, d: dict, store) -> "Room":
        front = Tab(f"constellation:{d['id']}", d.get("name", ""), tab_id=d.get("front"))
        return cls(d["id"], d.get("name", "Constellation"), store, d.get("home"), front,
                   [node_from_dict(t) for t in d.get("pinned", [])], [node_from_dict(t) for t in d.get("today", [])],
                   d.get("active_tab_id")).keep_unknown(d)


def _of_home(name):
    return property(lambda self: getattr(self.home, name), lambda self, value: setattr(self.home, name, value))


for _name in ("color", "theme", "profile", "icon", "start_view"):
    setattr(Room, _name, _of_home(_name))


SAVE_RETRY_MS = 5000  # (a save that failed: tried again this long after)


class Store(QObject):
    # Tabs/spaces were added, removed or reordered: the sidebar needs a rebuild
    structure_changed = pyqtSignal()
    save_failed = pyqtSignal(str)  # (your tabs couldn't be saved: why)
    KNOWN = frozenset({"version", "active_space_id", "favorites", "spaces", "rooms", "archive", "settings", "window_geometry",
                       "splits", "history"})

    def __init__(self, path):
        super().__init__()
        self.path = path
        self._save_timer = QTimer(self, singleShot=True, interval=500, timeout=self.save)
        # History in a file of its own, saved less often: in the session file, the whole of it (most of the file,
        # a couple of MB) was written out again after every page you went to and every title change
        self._history_timer = QTimer(self, singleShot=True, interval=HISTORY_SAVE_MS,
                                     timeout=lambda: self.save_history(background=True))
        self._history_dirty = False
        self._unsaved = False  # (something's changed that isn't on the disk yet)
        self._history_writing = threading.Lock()  # (one write at a time, and never an older one over a newer)
        self._history_saves = self._history_written = 0

        # If the session file is unreadable (or missing after a crash mid-save), the copy before it
        data, whole = self._read(path)
        self.mended = not whole  # (not as it was last saved: lost, or damaged, or the copy before it. Sync asks)
        self.is_new = not data  # first launch: nothing saved yet
        self._extra = {key: value for key, value in data.items() if key not in self.KNOWN}  # (as Unknown's)
        self._saved_as = max(data.get("version") if isinstance(data.get("version"), int) else 1, SESSION_VERSION)
        if data.get("spaces"):
            self.spaces = [Space.from_dict(s) for s in data["spaces"]]
            self.favorites = [Tab.from_dict(t) for t in data.get("favorites", [])]
        else:
            self._seed_defaults()
        # (An Eclipse from before Constellations had tabs saves the session without them, both sharing one folder: they're
        # in a file of their own too, taken when the session's lost them, or is lost itself)
        self.rooms_path = path.with_name("constellation_tabs.json")
        beside, _all = sound.session(storage.read_json(self.rooms_path) or {})
        self._rooms_kept = beside.get("rooms")
        rooms = data["rooms"] if "rooms" in data else self._rooms_kept or []
        self.rooms: list[Room] = [Room.from_dict(r, self) for r in rooms if isinstance(r, dict) and r.get("id")]
        self.active_space_id = data.get("active_space_id", self.spaces[0].id)
        if (inside := self.room(self.active_space_id)) is not None:
            self.active_space_id = inside.home.id  # (a launch opens on a Space, not inside something in it)
        if not self.space(self.active_space_id):
            self.active_space_id = self.spaces[0].id
        self.archive: list[dict] = data.get("archive", [])
        kept = storage.read_json(self.history_path)
        kept = sound.session(kept)[0] if kept else None
        self._history: list[dict] = kept.get("history", []) if kept else data.get("history", [])  # (or as it was)
        self._history_dirty = kept is None and bool(data.get("history"))  # (moved to its own file at the next save)
        self.settings: dict = {"archive_after_hours": 12, "sidebar_visible": True, "sidebar_width": 250,
                               **data.get("settings", {})}
        self.window_geometry: str | None = data.get("window_geometry")
        self.splits: list[list[str]] = data.get("splits", [])  # Split View groups of tab ids

    @staticmethod
    def _read(path) -> tuple[dict, bool]:
        """(What was saved, without anything damaged in it (sound.py), whether that's all of it as it was last saved.)
        The file as it was is kept beside it, if it's damaged."""
        rest = {}  # (settings can be sound where no Space is)
        for file in (path, storage.previous_copy(path)):
            found = storage.read_json(file)
            if not found:
                continue
            data, whole = sound.session(found)
            if not whole:
                storage.keep_aside(file)
            if data.get("spaces"):
                return data, whole and file == path
            rest = rest or data
        return rest, False

    def _seed_defaults(self):
        self.spaces = [Space("Personal", PALETTE[0][1]), Space("Work", PALETTE[1][1])]
        self.favorites = [
Tab(url, title, home_url=url) for url, title in DEFAULT_FAVORITES]

    # --- Persistence ---------------------------------------------------------

    def schedule_save(self):
        # Coalesce bursts of changes (e.g. a page updating its title repeatedly) into one write
        self._unsaved = True
        self._save_timer.start()

    @property
    def history_path(self):
        return self.path.with_name("history.json")

    @property
    def history(self) -> list[dict]:
        return self._history

    @history.setter
    def history(self, entries):
        self._history = entries
        self._history_dirty = True
        self._history_timer.start()

    def save_history(self, background=False):
        """History to its file, if it's changed. `background`: written on a thread (the timer's, while you browse:
        about 13 ms, most of it waiting for the disk, every 15 seconds you go from page to page); now otherwise
        (quitting, a backup: it's there before they go on)."""
        self._history_timer.stop()
        if not background:
            with self._history_writing:
                pass  # (one on its way on a thread finishes first: quitting could end it half done, a backup copy the file before it)
        if not self._history_dirty:
            return
        self._history_dirty = False
        self._history_saves += 1
        # (made into text here: on the thread too it held the window up, only one thread runs Python at a time. The
        # thread has the writing, and the wait for the disk)
        text = json.dumps({"version": 1, "history": self._history[:HISTORY_LIMIT]}, indent=1)
        if background:
            threading.Thread(target=self._write_history, args=(text, self._history_saves), name="history",
                             daemon=True).start()
        else:
            self._write_history(text, self._history_saves, quietly=False)

    def _write_history(self, text, number, quietly=True):
        with self._history_writing:
            if number < self._history_written:
                return  # (a newer save got there first: this one's older history isn't written over it)
            try:
                storage.write_encoded(self.history_path, text)
            except OSError:
                self._history_dirty = True  # (a full disk, say: written again with the next change)
                if not quietly:
                    raise
                return
            self._history_written = number

    def flush(self):
        """Save now if a save is waiting (quitting: the window's own save is only made when it's closed, and a
        window put away, hidden while Eclipse keeps running, isn't closed by quitting), history too."""
        if self._unsaved:  # (or one that failed, and hasn't been tried again yet)
            self.save()
        self.save_history_too()

    def save_history_too(self):
        """History, now, as a window closes or Eclipse quits: a full disk is told, and doesn't stop the rest."""
        try:
            self.save_history()
        except OSError as error:
            self.save_failed.emit(str(error))

    def save(self):
        self._save_timer.stop()
        self._unsaved = False
        try:
            self._write()
        except OSError as error:  # (a full disk, say: told, and tried again, never just lost)
            self._unsaved = True
            self.save_failed.emit(str(error))
            QTimer.singleShot(SAVE_RETRY_MS, self.schedule_save)

    def saved(self) -> bool:
        """Everything's on the disk, by the end of this. (False: it can't be, on a full one, say.)"""
        if self._unsaved:
            self.save()
        return not self._unsaved

    def _write(self):
        rooms = [r.to_dict() for r in self.rooms]
        if rooms != (self._rooms_kept or []):
            storage.write_json(self.rooms_path, {"rooms": rooms})
            self._rooms_kept = rooms
        storage.write_json(self.path, {
            **self._extra,
            "version": self._saved_as,
            "active_space_id": self.active_space_id,
            "favorites": [t.to_dict() for t in self.favorites],
            "spaces": [s.to_dict() for s in self.spaces],
            "rooms": rooms,
            "archive": self.archive[:ARCHIVE_LIMIT],
            "settings": self.settings,
            "window_geometry": self.window_geometry,
            "splits": [g for g in ([i for i in g if self.find_tab(i)] for g in self.splits) if len(g) >= 2],
        }, keep_previous=True)

    def _changed(self):
        self.structure_changed.emit()
        self.schedule_save()

    # --- Lookups ---------------------------------------------------------------

    @property
    def active_space(self) -> Space:
        return self.space(self.active_space_id)

    @property
    def everywhere(self) -> list[Space]:
        """Every Space, then the inside of every Constellation: anywhere a tab can be. (`spaces` is your Spaces only.)"""
        return [*self.spaces, *self.rooms]

    @property
    def outer_space(self) -> Space:
        """The Space you're in, or that the Constellation you're in is in."""
        space = self.active_space
        return space.home if isinstance(space, Room) else space

    def home_of(self, space) -> Space:
        """`space`, or the Space it's in if it's the inside of a Constellation."""
        return space.home if isinstance(space, Room) else space

    def room(self, room_id) -> Room | None:
        return next((r for r in self.rooms if r.id == room_id), None)

    def rooms_in(self, space) -> list[Room]:
        return [r for r in self.rooms if r.home is space]

    def is_front(self, node) -> bool:
        return any(r.front is node for r in self.rooms)

    def space(self, space_id) -> Space | None:
        """A Space, or the inside of a Constellation, by its id."""
        return next((s for s in self.everywhere if s.id == space_id), None)

    def tab_list(self, kind, space=None) -> list[Tab]:
        return self.favorites if kind == FAVORITES else getattr(space, kind)

    def _parent(self, node) -> tuple[list, str, Space | None] | None:
        """(the list holding node, which section it's in, its Space)."""
        if any(n is node for n in self.favorites):
            return self.favorites, FAVORITES, None
        for room in self.rooms:
            if room.front is node:
                return [room.front], PINNED, room  # (a list of its own: nothing goes in or out of it)
        for space in self.everywhere:
            parent = _containing_list(space.pinned, node)
            if parent is not None:
                return parent, PINNED, space
            parent = _containing_list(space.today, node)
            if parent is not None:
                return parent, TODAY, space
        return None

    def locate(self, node) -> tuple[str, Space | None] | None:
        found = self._parent(node)
        return found[1:] if found else None

    def all_tabs(self):
        yield from self.favorites
        for space in self.everywhere:
            if isinstance(space, Room):
                yield space.front
            yield from walk_tabs(space.pinned)
            yield from walk_tabs(space.today)

    def find_tab(self, tab_id) -> Tab | None:
        return next((t for t in self.all_tabs() if t.id == tab_id), None)

    def find_node(self, node_id):
        """A Tab or a Folder by id."""
        for space in self.everywhere:
            for folder in walk_folders(space.pinned + space.today):
                if folder.id == node_id:
                    return folder
        return self.find_tab(node_id)

    def folder_of(self, node) -> Folder | None:
        for space in self.everywhere:
            for folder in walk_folders(space.pinned + space.today):
                if any(n is node for n in folder.children):
                    return folder
        return None

    def live_folder_of(self, node) -> Folder | None:
        """The Live Folder holding `node`, however deep (in one of its sub-folders, say), or None."""
        def find(nodes, live):  # one walk, knowing the nearest Live Folder above
            for n in nodes:
                if n is node:
                    return live
                if isinstance(n, Folder):
                    found = find(n.children, n if n.live else live)
                    if found is not False:
                        return found
            return False
        for space in self.everywhere:
            for section in (space.pinned, space.today):
                found = find(section, None)
                if found is not False:
                    return found
        return None

    def visible_tabs(self) -> list[Tab]:
        space = self.active_space
        front = [space.front] if isinstance(space, Room) else []
        return self.favorites + front + list(walk_tabs(space.pinned)) + list(walk_tabs(space.today))

    # --- Mutations -------------------------------------------------------------

    def add_tab(self, tab, kind=TODAY, space=None, index=0):
        if kind != TODAY and tab.home_url is None:
            tab.home_url = tab.url
        self.tab_list(kind, space or self.active_space).insert(index, tab)
        self._changed()

    def move_tab(self, node, kind, space=None, index=None, folder=None):
        """Move a Tab or Folder. `folder` (pinned only) puts it inside that folder."""
        if self.is_front(node):
            return
        if folder is not None and (folder.live or self.live_folder_of(folder)):
            return  # a Live Folder's contents come from its feed; refreshing would drop anything added
        if isinstance(node, Folder) and self.live_folder_of(node):
            return  # (one of its sub-folders: the next refresh would only make it again)
        if isinstance(node, Folder) and kind != PINNED and any(f.live for f in [node, *walk_folders(node.children)]):
            # (a Live Folder stays in Pinned: in Today it was never refreshed, its tabs lost the feed links they're
            # matched by, and archiving or Clear threw it and its setup away. Inside a plain folder too: moved in
            # one, it went to Today with it)
            return
        space = space or self.active_space
        if isinstance(node, Folder):
            # Folders live in Pinned or Today (not Favorites), and never inside themselves
            if kind == FAVORITES or (folder is not None and (folder is node or folder in walk_folders(node.children))):
                return
        dest = folder.children if folder is not None and kind != FAVORITES else self.tab_list(kind, space)
        from_live = isinstance(node, Tab) and self.live_folder_of(node) is not None
        found = self._parent(node)
        holder = self.folder_of(node)  # (the folder it leaves: a Today one goes when it's emptied)
        if found:
            src = found[0]
            old = next(i for i, n in enumerate(src) if n is node)
            del src[old]
            if src is dest and index is not None and old < index:
                index -= 1
        index = len(dest) if index is None else max(0, min(index, len(dest)))
        dest.insert(index, node)
        if from_live:
            node.fresh = False  # (taken out of its Live Folder, it's your tab: its "new" dot stayed for good)
        if isinstance(node, Tab):
            converted = [node]
        elif found and found[1] != kind:  # a folder changing section: its tabs change with it
            converted = list(walk_tabs(node.children))
        else:
            converted = []
        for tab in converted:
            if kind == TODAY:  # (Today tabs have no home page, nor a name but one you gave it: an import's, or a tidied
                tab.home_url = None  # one, would hide its page's title for good)
                if not tab.named:
                    tab.custom_title = None
            elif tab.home_url is None:
                tab.home_url = tab.url
        # A Today folder it emptied goes (closing its last tab does the same), and so does a folder that held only
        # that one (left behind, it showed "0 tabs")
        while holder is not None and holder is not folder and not holder.children and \
                (self.locate(holder) or (None,))[0] == TODAY:
            above, parent = self.folder_of(holder), self._parent(holder)
            parent[0][:] = [n for n in parent[0] if n is not holder]
            holder = above
        if folder is not None:
            folder.expanded = True
        self._changed()

    def remove_tab(self, node):
        """Remove a Tab or a Folder (with everything inside it)."""
        if self.is_front(node):
            return
        found = self._parent(node)
        if found:
            found[0][:] = [n for n in found[0] if n is not node]
            if found[1] == TODAY:
                self._prune_empty_folders(found[2].today)  # a Today folder goes away with its last tab
            self._changed()

    def _prune_empty_folders(self, nodes):
        for folder in [n for n in nodes if isinstance(n, Folder)]:
            self._prune_empty_folders(folder.children)
        nodes[:] = [n for n in nodes if not (isinstance(n, Folder) and not n.children)]

    def add_folder(self, space, name, index=None, kind=PINNED) -> Folder:
        folder = Folder(name)
        nodes = self.tab_list(kind, space)
        nodes.insert(len(nodes) if index is None else index, folder)
        self._changed()
        return folder

    def ungroup_folder(self, folder):
        found = self._parent(folder)
        if found:
            parent = found[0]
            i = next(i for i, n in enumerate(parent) if n is folder)
            if folder.live:  # (a Live Folder's new-item dots: nothing clears them out of it)
                for tab in walk_tabs(folder.children):
                    tab.fresh = False
            parent[i:i + 1] = folder.children
            self._changed()

    def set_folder_expanded(self, folder, expanded):
        folder.expanded = expanded
        self._changed()

    def today_shape(self, space):
        """Today's tabs and folders as they are now, nested (folders lose children as tabs go)."""
        def shape(nodes):
            return [(node, shape(node.children) if isinstance(node, Folder) else None) for node in nodes]
        return shape(space.today)

    def restore_today(self, space, shape, archived=()) -> dict:
        """Put Today back the way today_shape() saw it, keeping anything added since (on top), and take
        those tabs out of the archive again. {a tab's id: the one that has its place now, where that's another}."""
        keep = {id(n) for n, _ in shape}
        # (one reopened since is there already, as a new tab: brought back too, it was there twice. The new one goes where
        # the old one was, with the name you'd given it. In a folder made since, it stays there)
        since = [n for n in space.today if id(n) not in keep]
        again = {t.url: t for t in since if isinstance(t, Tab) and t.url}
        there = {t.url for t in walk_tabs(since)} - set(again)
        instead, skipped = {}, set()
        # (nor a second editor on a note or board that's open in any Space: the one saved last wrote over the other's)
        ours = set()

        def walk(saved):
            for node, children in saved:
                ours.add(id(node))
                walk(children or ())
        walk(shape)
        there |= {t.url for t in self.all_tabs() if t.url.startswith(ONE_EDITOR) and id(t) not in ours}

        def rebuild(saved):
            nodes = []
            for node, children in saved:
                if isinstance(node, Folder):
                    node.children = rebuild(children)
                elif (new := again.pop(node.url, None)) is not None:
                    if node.custom_title and not new.custom_title:
                        new.custom_title, new.named = node.custom_title, node.named
                    instead[node.id], node = new, new
                elif node.url in there:
                    skipped.add(node.url)
                    continue
                nodes.append(node)
            return nodes
        restored = rebuild(shape)
        moved = {id(t) for t in instead.values()}
        space.today[:] = [n for n in since if id(n) not in moved] + restored
        gone = {id(entry) for entry in archived if entry["url"] not in skipped}
        self.archive[:] = [entry for entry in self.archive if id(entry) not in gone]
        self._changed()
        return instead

    def put_back(self, space, path, node):
        """Put `node` back in Today where node_path() saw it: in the same folders (each brought back too if
        it went away with its last tab), before what came after it (or where it was, if that's gone too)."""
        nodes = space.today
        for depth, (index, item, after) in enumerate(path):
            where = next((i for i, n in enumerate(nodes) if n is after), None) if after is not None else len(nodes)
            where = min(index, len(nodes)) if where is None else where
            if depth == len(path) - 1:
                nodes.insert(where, node)
                break
            found = self._parent(item)
            if found is None:  # (emptied, so it went: back it comes, empty, ready for the tab)
                item.children = []
                nodes.insert(where, item)
            elif found[0] is not nodes:  # the folder's been moved somewhere else since: Today's top
                space.today.insert(0, node)
                break
            nodes = item.children
        self._changed()

    def archive_tab(self, tab, space) -> dict | None:
        """Into the archive (a tab with no address just closes); returns its archive entry, if any."""
        entry = self.archive_entry(tab, space)
        self.remove_tab(tab)
        return entry

    def archive_entry(self, tab, space) -> dict | None:
        """`tab` noted in the archive, wherever it is itself (a whole Space may be going). None: it has no address."""
        if not tab.url:
            return None
        entry = {"url": tab.url, "title": tab.label, "space_id": space.id, "archived_at": time.time()}
        self.archive.insert(0, entry)
        del self.archive[ARCHIVE_LIMIT:]
        return entry

    def stale_today_tabs(self, exclude=()) -> list[tuple[Tab, Space]]:
        """Today tabs idle for longer than the archive setting. `exclude`: tabs to keep (on screen)."""
        hours = self.settings.get("archive_after_hours", 12)
        if not hours:
            return []
        cutoff = time.time() - hours * 3600
        keep = {id(t) for t in exclude if t is not None}
        return [(t, s) for s in self.spaces for t in walk_tabs(s.today) if id(t) not in keep and t.last_active < cutoff]

    def add_space(self, name, color, icon="") -> Space:
        space = Space(name, color, icon)
        self.spaces.append(space)
        self._changed()
        return space

    def add_room(self, room_id, name, home) -> Room:
        """The inside of a Constellation, in the Space `home`."""
        room = Room(room_id, name, self, home.id)
        self.rooms.append(room)
        self._changed()
        return room

    def remove_space(self, space):
        self.spaces.remove(space)
        if self.active_space_id == space.id:
            self.active_space_id = self.spaces[0].id
        self._changed()

    # --- Split View ----------------------------------------------------------------------

    def split_of(self, tab) -> list[Tab] | None:
        """The tabs shown side by side with `tab`, in order, or None if it isn't split."""
        for group in self.splits:
            if tab.id in group:
                tabs = [t for t in map(self.find_tab, group) if t is not None]
                return tabs if len(tabs) >= 2 else None
        return None

    def split_here(self, tab) -> list[Tab] | None:
        """Its Split View as it's shown in the Space you're in. A Favorite's made in another Space isn't: that Space's
        tab is beside it there, and here the Favorite is on its own."""
        split = self.split_of(tab) if tab is not None else None
        if split is None:
            return None
        here = {id(t) for t in self.visible_tabs()}
        return split if all(id(t) in here for t in split) else None

    def add_to_split(self, base, tab, limit=4) -> bool:
        if tab is base or tab.id == base.id:
            return False  # (a tab beside itself: two panes on one page)
        if self.split_of(base) and not self.split_here(base) and base in self.visible_tabs():
            self._drop_from_splits(base)  # (a Favorite split in another Space: it's this one's now)
        group = next((g for g in self.splits if base.id in g), None)
        if group is not None and tab.id in group:
            return True
        if group is not None and len(group) >= limit:
            return False
        self._drop_from_splits(tab)
        if group is None:
            group = [base.id]
            self.splits.append(group)
        group.append(tab.id)
        self._changed()
        return True

    def remove_from_split(self, tab):
        self._drop_from_splits(tab)
        self._changed()

    def separate_split(self, tab):
        self.splits = [g for g in self.splits if tab.id not in g]
        self._changed()

    def splits_with(self, tabs) -> list[list[str]]:
        """The Split Views any of `tabs` is in, as they are now (for put_splits_back)."""
        ids = {t.id for t in tabs}
        return [list(g) for g in self.splits if ids & set(g)]

    def put_splits_back(self, groups):
        """Split Views as they were before some of their tabs went (Undo), those whose tabs are all back and in no other."""
        for group in groups:
            left = [g for g in self.splits if not set(g) <= set(group)]  # (the panes that stayed, still side by side)
            if all(map(self.find_tab, group)) and not any(set(g) & set(group) for g in left):
                self.splits = [*left, list(group)]
        self._changed()

    def _drop_from_splits(self, tab):
        for group in self.splits:
            if tab.id in group:
                group.remove(tab.id)
        self.splits = [g for g in self.splits if len(g) >= 2]

    def merge_history(self, entries):
        """Add entries ({url, title, ts}) from elsewhere, keeping the newest per URL."""
        newest = {}
        for entry in self.history + entries:
            old = newest.get(entry["url"])
            if old is None or entry["ts"] > old["ts"]:
                visits = max(entry.get("visits", 1), old.get("visits", 1) if old else 1)
                newest[entry["url"]] = {**entry, "visits": visits}
            else:
                old["visits"] = max(old.get("visits", 1), entry.get("visits", 1))
        self.history = sorted(newest.values(), key=lambda e: e["ts"], reverse=True)[:HISTORY_LIMIT]
        self.schedule_save()

    def record_history(self, url, title):
        if not url.startswith(("http://", "https://")):
            return
        # Most recent first, one entry per URL, counting visits (for ranking command bar suggestions)
        old = next((h for h in self.history if h["url"] == url), None)
        self.history = [h for h in self.history if h["url"] != url]
        self.history.insert(0, {"url": url, "title": title, "ts": time.time(),
                                "visits": (old or {}).get("visits", 0) + 1})
        del self.history[HISTORY_LIMIT:]

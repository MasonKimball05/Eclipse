# Sync: your Spaces (name, icon, colors, look), their pinned tabs and folders, and your Favorites, the same on
# each Mac (and PC) you turn it on on, through iCloud Drive: no account of Eclipse's, no server. Today's tabs
# stay on each Mac, as in Arc (the others can list them, if you turn that on: other_tabs.py). Settings → General → Sync.
#
# Each device writes its own file in iCloud Drive's "Eclipse Sync" folder (so two never write the same file), and
# reads the others'. What's compared is a Space at a time (and Favorites, and the Spaces' order, each as one):
# whichever device changed it last wins, and a deletion counts as a change. Change one Space on one Mac and
# another on the other, and both changes stay; change the same Space on both before they've synced, and the
# later one wins. Before it first changes anything after Eclipse opens, it keeps a backup (in the data folder's
# "sync backups", the last five), restorable from File → Restore from Backup….
#
# The merging is plain data (state, snapshots, plans) so it can be tested as two Macs; SyncFeature applies a
# plan to the open window, keeping the pages of tabs that are still there.

import copy
import ctypes
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer

from . import storage
from .features import Feature
from .models import FAVORITES, PINNED, Folder, Space, Tab, new_id, walk_tabs
from .space_share import _text, _url, color_of, icon_of, look_of

SETTING = "sync"
FORMAT = "eclipse-sync"
FOLDER = "Eclipse Sync"
ORDER = "order"  # (the Spaces' order: synced as an item of its own)
EVERY_MS = 20_000
BACKUPS = 5


# --- Where ------------------------------------------------------------------------------------------------

def cloud_folder() -> Path | None:
    """iCloud Drive's folder on this computer, or None if it isn't set up."""
    if os.environ.get("ECLIPSE_SYNC_DIR"):
        return Path(os.environ["ECLIPSE_SYNC_DIR"])
    home = Path.home()
    found = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs" if sys.platform == "darwin" else \
        home / "iCloudDrive"  # (iCloud for Windows)
    return found if found.is_dir() else None


def sync_folder() -> Path | None:
    base = cloud_folder()
    return base / FOLDER if base is not None else None


LOCAL_LIVE_KEYS = {"seen", "refreshed"}  # (a Live Folder's own on each Mac: never synced)
FIRST_SYNC_WAITS = 15  # (looks: about five minutes, for iCloud to bring down the other Macs' copies)

def device_name() -> str:
    name = socket.gethostname().removesuffix(".local").replace("-", " ")
    return name[:60] or "This computer"


# --- What's synced ----------------------------------------------------------------------------------------

def _node(n) -> dict:
    if isinstance(n, Folder):
        d = {"type": "folder", "id": n.id, "name": n.name}
        if n.live:
            # (its items fill themselves on each Mac: what it's seen, and when it last looked, are each Mac's own. Sent,
            # every refresh was an edit of its Space, and that Space went back and forth, over newer edits)
            d["live"] = {k: v for k, v in n.live.items() if k not in LOCAL_LIVE_KEYS}
        else:
            d["children"] = [_node(c) for c in n.children]
        return d
    return {"id": n.id, "url": n.home_url or n.url, "title": n.title, "custom_title": n.custom_title}


def snapshot(store) -> dict:
    """{key: data} for everything synced: "space:<id>" for each Space, FAVORITES, and ORDER."""
    items = {f"space:{s.id}": {"name": s.name, "color": s.color, "icon": s.icon, "theme": s.theme,
                               "pinned": [_node(n) for n in s.pinned]} for s in store.spaces}
    items[FAVORITES] = [_node(t) for t in store.favorites]
    items[ORDER] = [s.id for s in store.spaces]
    return items


def digest(data) -> str:
    """What an item is, for telling whether it changed. Not its tabs' page titles: they change as the pages do
    (an inbox's unread count), each Mac's its own, and counted, two Macs sent a Space back and forth every look."""
    return hashlib.sha256(json.dumps(_without_titles(data), sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]


def _without_titles(data):
    if isinstance(data, list):
        return [_without_titles(d) for d in data]
    if isinstance(data, dict):
        # (a tab's title: not a JSON Live Folder's "title" setting, which has a url too, and a kind)
        return {k: _without_titles(v) for k, v in data.items()
                if not (k == "title" and "url" in data and "kind" not in data)}
    return data


def machine_id() -> str | None:
    """This Mac's own hardware id (None where it can't be had)."""
    if sys.platform != "darwin":
        return None
    try:  # (asked of the system itself: running ioreg for it was 15 ms of every launch)
        found, wait = (ctypes.c_ubyte * 16)(), (ctypes.c_long * 2)(5, 0)
        if ctypes.CDLL(None).gethostuuid(found, wait) == 0 and any(found):
            return str(uuid.UUID(bytes=bytes(found))).upper()
    except (OSError, AttributeError):
        pass
    try:
        out = subprocess.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], capture_output=True, text=True,
                             timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = re.search(r'"IOPlatformUUID" = "([^"]+)"', out)
    return found.group(1) if found else None


def own_state(state: dict, machine: str | None) -> dict:
    """The sync state, as this Mac's. Brought over from another (Migration Assistant, a copied data folder), it had
    that Mac's device id: both wrote the same file, each skipped it as its own, and they never merged. A new id
    here, keeping what it knows of the items (started over, everything here would count as just changed, and win
    over the other Mac's newer changes)."""
    if machine is None:
        return state
    if state.get("machine") not in (None, machine):
        state["device"] = new_id()
    state["machine"] = machine
    return state


def new_state() -> dict:
    return {"device": new_id(), "known": {}, "deleted": {}}


def note_local(state: dict, items: dict, now: float, elsewhere=frozenset()) -> bool:
    """What changed here since last time (each changed item, or deleted one, stamped `now`, or just after the change
    it replaces if that's later: another Mac's clock running fast stamped its change ahead, and an edit here, stamped
    earlier, was put back to it at once). True if anything.

    An item this Mac has never synced that another device has (`elsewhere`: a first sync, Keep Both, a backup
    restored) isn't stamped: stamped now, a week-old copy beat the other Mac's newer one. Theirs comes, and from then
    on it's synced as usual."""
    changed = False
    for key, data in items.items():
        h = digest(data)
        known = state["known"].get(key)
        if known is None and key in elsewhere:
            continue
        if (known or {}).get("hash") != h:
            state["known"][key] = {"hash": h, "modified": max(now, (known or {}).get("modified", now) + 0.001)}
            state["deleted"].pop(key, None)
            changed = True
    for key in [k for k in state["known"] if k not in items]:
        # (just after the change it replaces, as an edit is: stamped now, behind another Mac's fast clock, the Space
        # came straight back)
        state["deleted"][key] = max(now, state["known"][key].get("modified", now) + 0.001)
        del state["known"][key]
        changed = True
    return changed


def device_file(state: dict, items: dict, now: float) -> dict:
    return {"format": FORMAT, "version": 1, "device": state["device"], "name": device_name(), "written": now,
            # (not an item another device has that this one hasn't taken in yet: theirs comes first, note_local)
            "items": {k: {"modified": state["known"][k]["modified"], "data": d} for k, d in items.items()
                      if k in state["known"]},
            "deleted": dict(state["deleted"])}


def merge(state: dict, remotes: list[dict], here=frozenset()) -> dict:
    """What to change here from the other devices' files: {"apply": {key: data}, "delete": [keys]}, newest change
    of each item winning. The state is updated as if it's done (so the next look doesn't do it again)."""
    best = {}  # key → (modified, data or None for deleted, device)
    for remote in remotes:
        for key, item in (remote.get("items") or {}).items():
            when = item.get("modified") if isinstance(item, dict) else None
            if isinstance(when, (int, float)) and (key not in best or when > best[key][0]):
                best[key] = (when, item.get("data"), remote.get("device"))
        for key, when in (remote.get("deleted") or {}).items():
            if isinstance(when, (int, float)) and (key not in best or when > best[key][0]):
                best[key] = (when, None, remote.get("device"))
    plan = {"apply": {}, "delete": []}
    for key, (when, data, _device) in best.items():
        mine = state["known"].get(key, {}).get("modified", state["deleted"].get(key, float("-inf")))
        if when <= mine:
            continue
        if data is None:
            if key in state["known"] or key in here:  # (or here, never synced: a Space restored that's gone since)
                plan["delete"].append(key)
                state["known"].pop(key, None)
            state["deleted"][key] = when
        else:
            h = digest(data)
            if state["known"].get(key, {}).get("hash") != h:
                plan["apply"][key] = data
            state["known"][key] = {"hash": h, "modified": when}
            state["deleted"].pop(key, None)
    return plan


# --- Reading another device's (made safe: it's yours, but it came through the cloud) ---------------------

def _clean_node(d, depth=0):
    if not isinstance(d, dict) or not isinstance(d.get("id"), str) or depth > 8:
        return None
    if d.get("type") == "folder":
        out = {"type": "folder", "id": d["id"][:64], "name": _text(d.get("name"), 80) or "Folder"}
        if isinstance(d.get("live"), dict):
            live = {k: v for k, v in d["live"].items() if isinstance(k, str) and isinstance(v, (str, int, float, bool))}
            # A folder that reads an address (a feed, an app's JSON, a page, a calendar) only ever reads the web:
            # never file:, which would read this Mac's own files into tabs and sync them back out. (Running git
            # and sending a Keychain token wait for this Mac's say-so: live_folders.allowed_here.)
            reads_address = live.get("kind") not in ("github", "repos")
            if (reads_address or "url" in live) and not _url(live.get("url")):
                return None
            out["live"] = live
        else:
            out["children"] = [c for c in (_clean_node(c, depth + 1) for c in _list(d.get("children"))) if c]
        return out
    url = _url(d.get("url"))
    if url is None:
        return None
    custom = d.get("custom_title")
    return {"id": d["id"][:64], "url": url, "title": _text(d.get("title"), 300),
            "custom_title": _text(custom, 300) if isinstance(custom, str) else None}


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def clean_item(key: str, data):
    """An item from another device's file, checked, or None if it doesn't make sense."""
    if key == ORDER:
        return [i[:64] for i in data if isinstance(i, str)] if isinstance(data, list) else None
    if key == FAVORITES:
        return [n for n in (_clean_node(t) for t in data) if n and "url" in n] if isinstance(data, list) else None
    if key.startswith("space:") and isinstance(data, dict):
        return {"name": _text(data.get("name"), 60) or "Space", "color": color_of(data.get("color")) or "#6b7280",
                "icon": icon_of(data.get("icon")), "theme": look_of(data.get("theme")),
                "pinned": [n for n in (_clean_node(c) for c in _list(data.get("pinned"))) if n]}
    return None


def clean_remote(data) -> dict | None:
    """Another device's file, each part checked for what it should be (None if it isn't a sync file): one broken
    part is left out, never stopping every device's sync. (EclipseKit's SyncFile.clean does the same in Swift.)"""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        return None
    items = {}
    for key, item in _dict(data.get("items")).items():
        clean = clean_item(key, item.get("data")) if isinstance(item, dict) else None
        if clean is not None and isinstance(item.get("modified"), (int, float)):
            items[key] = {"modified": item["modified"], "data": clean}
    deleted = {k: v for k, v in _dict(data.get("deleted")).items() if isinstance(v, (int, float))}
    return {"device": data.get("device"), "name": _text(data.get("name"), 60), "items": items,
            "deleted": deleted, "written": data.get("written", 0)}


def read_remotes(folder: Path, mine: str) -> list[dict]:
    """The other devices' files in the sync folder (not yet downloaded ones are asked for, and read next time)."""
    found = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        if path.stem == mine:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.stat().st_size < 20_000_000 else None
        except (OSError, ValueError, RecursionError):  # (RecursionError: nested thousands deep, which json can't read)
            continue
        if (remote := clean_remote(data)) is not None:
            found.append(remote)
    if sys.platform == "darwin" and os.path.exists("/usr/bin/brctl"):
        for placeholder in folder.glob(".*.json.icloud") if folder.is_dir() else []:
            subprocess.Popen(["/usr/bin/brctl", "download", str(placeholder)], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)  # (a list, never a shell: the name came from elsewhere)
    return found


# --- Applying to the open window ---------------------------------------------------------------------------

def build_nodes(nodes: list, pool: dict, live_children: dict, avoid=frozenset(), looks=None) -> list:
    """Tabs and folders from synced data, reusing the tab objects (and so the open pages) already here. A new
    tab whose id a tab here already has (one of Today's) gets an id of its own."""
    out = []
    for d in nodes:
        if d.get("type") == "folder":
            if d.get("live"):
                live = {**d["live"], "seen": []}
                old = live_children.get(d["id"])
                folder = Folder(d["name"], old[0] if old else [], d["id"], True, old[1] if old else live)
                if old:
                    folder.live = {**old[1], **d["live"]}
                    # (its items, kept, are still here: left in the pool, they were taken for gone and their pages
                    # closed, though still listed in it)
                    for t in walk_tabs(old[0]):
                        pool.pop(t.id, None)
            else:
                folder = Folder(d["name"], build_nodes(d.get("children", []), pool, live_children, avoid, looks), d["id"])
            # (its color, icon and whether it's open are this Mac's: never sent, they went back to none, open, at each
            # change from another Mac)
            mine = looks.get(d["id"]) if looks else None
            if mine is not None:
                folder.color, folder.icon, folder.expanded = mine
            out.append(folder)
            continue
        tab = pool.pop(d["id"], None)
        if tab is None:
            tab = Tab(d["url"], d["title"], home_url=d["url"], custom_title=d.get("custom_title"),
                      tab_id=new_id() if d["id"] in avoid else d["id"])
        else:
            if tab.view is None:
                tab.url = d["url"]  # (asleep or never opened: it opens where it's pinned to)
            tab.home_url = d["url"]
            tab.custom_title = d.get("custom_title")
            tab.title = tab.title or d["title"]
        out.append(tab)
    return out


class Sync(QObject):
    """Turned on: looks every 20 seconds (and soon after opening) for changes here and on other devices."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.store = window.store
        self.state = own_state(storage.read_json(self._state_path()) or new_state(), machine_id())
        self.last = None  # (when it last synced, and with which devices)
        self.devices: list[str] = []
        self._backed_up = False
        self._timer = QTimer(self, interval=EVERY_MS, timeout=self.run)
        self.refresh_setting()

    @staticmethod
    def _state_path():
        return storage.data_dir() / "sync-state.json"

    def on(self) -> bool:
        return bool(self.store.settings.get(SETTING)) and sync_folder() is not None

    def refresh_setting(self):
        if self.on():
            self._timer.start()
            QTimer.singleShot(3000, self.run)
        else:
            self._timer.stop()

    def others(self) -> list[dict]:
        folder = sync_folder()
        return read_remotes(folder, self.state["device"]) if folder is not None else []

    def run(self, send_only=False):
        """One look: what changed here goes up, what changed elsewhere comes down (not when quitting)."""
        folder = sync_folder()
        if not self.on() or folder is None:
            return
        if not self.state["known"] and self._still_downloading(folder):
            return  # (a first sync: the other Macs' copies, still coming down from iCloud, are waited for)
        now = time.time()
        remotes = [] if send_only else self.others()
        elsewhere = {key for r in remotes for key in [*(r.get("items") or {}), *(r.get("deleted") or {})]}
        elsewhere -= set(self.state.get("claim", []))  # (Keep Both's combined Favorites: this Mac's, to send)
        if note_local(self.state, snapshot(self.store), now, elsewhere) or \
                not (folder / f"{self.state['device']}.json").exists():
            self._write(folder, now)
        self.state.pop("claim", None)
        if send_only:
            storage.write_json(self._state_path(), self.state)
            return
        self.devices = [r["name"] for r in remotes if r.get("name")]
        here = set(snapshot(self.store))
        before = copy.deepcopy(self.state)
        plan = merge(self.state, remotes, here)
        if plan["apply"] or plan["delete"]:
            try:
                self._back_up()
                self.apply(plan)
            except Exception:
                # (merge counted it as done: the next look skipped it, took this Mac's older copy for a change of
                # its own, and sent that out over the newer one everywhere)
                self.state = before
                import traceback
                traceback.print_exc()  # (tried again at the next look)
                return
            # What's here now is what came (with this Mac's own tabs a copy can't carry put back): the change it
            # came with, not one of ours, so it keeps that change's time. Stamped now, it went back to the Mac it
            # came from and undid that Mac's next edit
            after = snapshot(self.store)
            for key in plan["apply"]:
                if key in after and key in self.state["known"]:
                    self.state["known"][key]["hash"] = digest(after[key])
            note_local(self.state, after, now, elsewhere)
            self._write(folder, now)
        storage.write_json(self._state_path(), self.state)
        self.last = now

    def _still_downloading(self, folder) -> bool:
        """Other devices' copies still only placeholders here (iCloud hasn't brought them down yet), for a few minutes
        at most: looked at before they're here, this Mac's Spaces and Favorites (a new Mac's starter ones) were
        stamped as just changed, and replaced the real ones everywhere."""
        waiting = folder.is_dir() and any(folder.glob(".*.json.icloud"))
        if not waiting:
            return False
        self._waited = getattr(self, "_waited", 0) + 1
        return self._waited <= FIRST_SYNC_WAITS

    def first_look(self) -> dict | None:
        """Turning sync on: if another device already syncs, {"name", "spaces"} of the one that wrote last, to
        ask whether to use its Spaces here or combine them with these."""
        if self.state["known"]:
            return None  # (synced before: carries on)
        remotes = [r for r in self.others() if any(k.startswith("space:") for k in r["items"])]
        if not remotes:
            return None
        latest = max(remotes, key=lambda r: r.get("written") or 0)
        return {"name": latest["name"] or "your other computer",
                "spaces": [i["data"]["name"] for k, i in latest["items"].items() if k.startswith("space:")]}

    def combine(self):
        """Keep Both: the other devices' Favorites taken in with these before the first look. That
        stamps everything here as just changed, so it wins everywhere: one Mac's Favorites, a single item, replaced
        the other's (theirs closed), though Keep Both was asked for. Spaces each sync on their own: both kept."""
        remotes = self.others()
        if not remotes:
            return
        latest = max(remotes, key=lambda r: r.get("written") or 0)
        items = latest.get("items") or {}
        self._back_up()
        theirs = clean_item(FAVORITES, (items.get(FAVORITES) or {}).get("data"))
        if theirs:
            have = {t.home_url or t.url for t in self.store.favorites}  # (as they're synced: not the page each is on)
            used = {t.id for t in self.store.all_tabs()}
            came = build_nodes([d for d in theirs if d["url"] not in have], {}, {}, used)
            self.store.favorites = list(self.store.favorites) + came
        self.state["claim"] = [FAVORITES]  # (both Macs' Favorites, now: sent as this Mac's change, not replaced)
        self.store._changed()
        self.window.apply_theme()

    def adopt(self):
        """Use the other devices' Spaces here in place of these (kept in a backup first)."""
        remotes = self.others()
        plan = merge(self.state, remotes)
        theirs = {k for r in remotes for k in r["items"] if k.startswith("space:")}
        plan["delete"] = [f"space:{s.id}" for s in self.store.spaces if f"space:{s.id}" not in theirs]
        self._back_up()
        self.apply(plan)
        self.state["known"] = {}  # (what's here now is what they have: stamped as theirs below)
        note_local(self.state, snapshot(self.store), 0)
        storage.write_json(self._state_path(), self.state)

    def _write(self, folder, now):
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{self.state['device']}.json"
        temporary = path.with_suffix(".writing")
        temporary.write_text(json.dumps(device_file(self.state, snapshot(self.store), now), ensure_ascii=False))
        os.replace(temporary, path)  # (never half a file for another device to read)

    def _back_up(self):
        if self._backed_up:
            return
        from . import backup
        folder = storage.data_dir() / "sync backups"
        folder.mkdir(exist_ok=True)
        self.store.save()
        backup.create(folder / time.strftime("before-sync-%Y-%m-%d-%H%M%S.zip"))
        for old in sorted(folder.glob("before-sync-*.zip"))[:-BACKUPS]:
            old.unlink(missing_ok=True)
        self._backed_up = True

    def apply(self, plan: dict):
        """Change the window's Spaces and Favorites to what came, keeping the pages of tabs that are still there."""
        store, window = self.store, self.window
        was_active = store.active_space_id
        before = {t.id: t for t in list(store.favorites) + [t for s in store.spaces for t in walk_tabs(s.pinned)]}
        live_children = {f.id: (f.children, f.live) for s in store.spaces
                         for f in _folders(s.pinned) if f.live}
        looks = {f.id: (f.color, f.icon, f.expanded) for s in store.spaces for f in _folders(s.pinned)}
        pool = dict(before)
        avoid = {t.id for s in store.spaces for t in walk_tabs(s.today)}
        # (and tabs staying where they are, below: a tab moved there on another Mac, still where it was in a Space
        # this Mac changed meanwhile, was made again with the same id, two tabs of one id)
        # Tabs staying where they are (in Spaces and Favorites nothing changed in) aren't free to be reused
        changed = set(plan["apply"]) | set(plan["delete"])
        for space in store.spaces:
            if f"space:{space.id}" not in changed:
                for t in walk_tabs(space.pinned):
                    pool.pop(t.id, None)
                    avoid.add(t.id)
        if FAVORITES not in changed:
            for t in store.favorites:
                pool.pop(t.id, None)
                avoid.add(t.id)
        for key, data in plan["apply"].items():
            if key == FAVORITES:
                kept = local_only(store.favorites)
                store.favorites = put_back(build_nodes(data, pool, live_children, avoid, looks), kept, pool)
            elif key.startswith("space:"):
                space_id = key.removeprefix("space:")
                space = store.space(space_id)
                if space is None:
                    space = Space(data["name"], data["color"], data["icon"], space_id)
                    store.spaces.append(space)
                space.name, space.color, space.icon = data["name"], data["color"], data["icon"]
                space.theme = data.get("theme") or {}
                kept = local_only(space.pinned)
                space.pinned = put_back(build_nodes(data["pinned"], pool, live_children, avoid, looks), kept, pool)
        # (after what came is in: so a Space can go even when it was the last one here, replaced)
        for key in plan["delete"]:
            space = store.space(key.removeprefix("space:")) if key.startswith("space:") else None
            if space is not None and len(store.spaces) > 1:
                if space is store.active_space:
                    other = next(s for s in store.spaces if s is not space)
                    store.active_space_id = other.id
                for tab in walk_tabs(space.today):
                    window._remove_view(tab)
                store.spaces.remove(space)
        if ORDER in plan["apply"]:
            order = {space_id: i for i, space_id in enumerate(plan["apply"][ORDER])}
            store.spaces.sort(key=lambda s: order.get(s.id, len(order)))
        # Tabs that went everywhere else: their pages go too
        current = window.current_tab
        gone = [t for t in pool.values() if t.id in before]
        for tab in gone:
            store.remove_from_split(tab)
            window._remove_view(tab)
        if store.active_space is None:
            store.active_space_id = store.spaces[0].id
        store._changed()
        window.apply_theme()
        if store.active_space_id != was_active:
            window._restore_space_tab()  # (the Space you were in went: you're in another now, with its tab)
        elif current is not None and current in gone:
            window._activate_fallback()


def local_only(nodes) -> list:
    """This Mac's tabs synced data can't carry (a note, an easel, a file: only web addresses go), as (tab, the folder
    it's in or None, where), to be kept here when what came replaces the rest. Rebuilt from another Mac's copy
    alone, they were taken away as gone, from every Mac but none."""
    found = []

    def walk(items, folder_id):
        for i, node in enumerate(items):
            if isinstance(node, Folder):
                if not node.live:
                    walk(node.children, node.id)
            elif _url(node.home_url or node.url) is None:  # (as it's synced: its pinned address, not where it is)
                found.append((node, folder_id, i))
    walk(nodes, None)
    return found


def put_back(nodes: list, kept: list, pool: dict) -> list:
    """`nodes` with local_only()'s tabs back where they were (their folder, if it's still there), and not gone."""
    folders = {f.id: f for f in _folders(nodes)}
    for tab, folder_id, index in kept:
        target = folders[folder_id].children if folder_id in folders else nodes
        target.insert(min(index, len(target)), tab)
        pool.pop(tab.id, None)
    return nodes


def _folders(nodes):
    for n in nodes:
        if isinstance(n, Folder):
            yield n
            yield from _folders(n.children)


class SyncFeature(Feature):
    name = "sync"

    def __init__(self, window):
        super().__init__(window)
        self.sync = Sync(window)

    def shutdown(self):
        if self.sync.on():
            self.sync.run(send_only=True)  # (the last changes go up before quitting)


FEATURE = SyncFeature

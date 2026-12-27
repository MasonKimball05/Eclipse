# Tabs from your other computers: each one's Today tabs, listed in ⌘T and in the Library (Other Computers) on the
# others, to open here. Only listed: what's opened here is a tab of this computer's, and nothing here changes theirs.
#
# Through the same iCloud Drive folder as Sync, beside it: each computer writes "Eclipse Sync/Today/<device>.json",
# its own only, and reads the rest. (A file apart, not a part of Sync's: Today's tabs change all day, and merging,
# the iPhone app and older versions needn't know of them.) Off until you turn it on, on each computer (Settings →
# General): Sync alone never sends Today's tabs. Turned off, this computer's list is taken away from the others.
#
# Sent: the address, title and Space of each web page in Today (handoff.offerable: not your own network's, nor one
# with a password in its address). Never a private window's, notes, easels or files.

import json
import os
import subprocess
import sys
import time

from PyQt6.QtCore import QTimer

from .features import Feature, LibrarySection
from .models import display_host, walk_tabs
from .space_share import _text, _url

SETTING = "other_tabs"
FORMAT = "eclipse-today"
FOLDER = "Today"
EVERY_MS = 60_000
REFRESH = 10  # (seconds: how old the list may be when the Library shows it)
ANYWAY = 6 * 3600  # (written again unchanged this often: still in use)
GONE = 30 * 86400  # (a computer not heard from in a month isn't listed)
MOST_TABS, MOST_DEVICES, MOST_BYTES = 200, 20, 2_000_000
NOT_HERE = 0x40000000  # (SF_DATALESS: iCloud has it, this Mac hasn't; reading it would wait for the download)


def today(store) -> list[dict]:
    """This computer's Today tabs worth listing elsewhere, most recently used first."""
    from .handoff import offerable
    found = [{"url": t.url, "title": t.label, "space": s.name, "active": t.last_active}
             for s in store.everywhere for t in walk_tabs(s.today) if offerable(t.url)]
    return sorted(found, key=lambda t: t["active"], reverse=True)[:MOST_TABS]


def clean(data) -> dict | None:
    """Another computer's list, each part checked (it came through the cloud), or None if it isn't one."""
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("device"), str):
        return None
    written = data.get("written")
    if not isinstance(written, (int, float)) or isinstance(written, bool):
        return None
    tabs = []
    for tab in (data["tabs"] if isinstance(data.get("tabs"), list) else [])[:MOST_TABS]:
        url = _url(tab.get("url")) if isinstance(tab, dict) else None
        if url:
            active = tab.get("active")
            tabs.append({"url": url, "title": _text(tab.get("title"), 300) or display_host(url),
                         "space": _text(tab.get("space"), 60),
                         "active": min(active, time.time()) if isinstance(active, (int, float)) and active > 0 else 0})
    return {"device": data["device"], "name": _text(data.get("name"), 60) or "Another computer", "written": written,
            "tabs": tabs}


def read(folder, mine: str, now: float) -> list[dict]:
    """The other computers' lists, the one used last first."""
    found = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        if path.stem == mine:
            continue
        try:
            stat = path.stat()
            if getattr(stat, "st_flags", 0) & NOT_HERE:
                _fetch(path)
                continue
            data = json.loads(path.read_text(encoding="utf-8")) if stat.st_size < MOST_BYTES else None
        except (OSError, ValueError, RecursionError):
            continue
        device = clean(data)
        if device is not None and device["device"] != mine and now - device["written"] < GONE:
            found.append(device)
    for placeholder in folder.glob(".*.json.icloud") if folder.is_dir() else []:
        _fetch(placeholder)
    return sorted(found, key=lambda d: d["written"], reverse=True)[:MOST_DEVICES]


def _fetch(path):
    if sys.platform == "darwin" and os.path.exists("/usr/bin/brctl"):
        subprocess.Popen(["/usr/bin/brctl", "download", str(path)], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)  # (here by the next look)


class OtherComputers(LibrarySection):
    key, icon, symbol, title = "computers", "ph.laptop", "laptopcomputer", "Other Computers"
    grouped, removable = True, False

    def __init__(self, feature):
        self.feature = feature

    def entries(self):
        return [{"url": t["url"], "title": t["title"], "ts": t["active"], "group": device["name"],
                 "subtitle": " · ".join(filter(None, [display_host(t["url"]), t["space"]]))}
                for device in self.feature.latest() for t in device["tabs"]]

    def empty(self):
        return "Nothing from your other computers yet.\nTurn this on in Settings → General there, too."

    def open(self, entry):
        self.feature.window.open_url(entry["url"])


class OtherTabsFeature(Feature):
    name = "other_tabs"

    def __init__(self, window):
        super().__init__(window)
        self.devices: list[dict] = []
        self._read_at = 0.0
        self._sent = None  # (what the last list written had: its addresses, and which had a title yet)
        self._sent_at = 0.0
        self._timer = QTimer(window, interval=EVERY_MS, timeout=self.run)

    def ready(self):
        if self.on():
            self._timer.start()
            QTimer.singleShot(5000, self.run)

    def _engine(self):
        feature = self.window.feature("sync")
        return feature.sync if feature is not None else None

    def on(self) -> bool:
        engine = self._engine()
        return bool(self.window.store.settings.get(SETTING)) and engine is not None and engine.on()

    def folder(self):
        from .sync import sync_folder
        base = sync_folder()
        return base / FOLDER if base is not None else None

    def _own(self):
        folder = self.folder()
        return folder / f"{self._engine().state['device']}.json" if folder is not None else None

    def setting_changed(self):
        """Turned on or off, or Sync was."""
        if self.on():
            self._timer.start()
            self.run()
        else:
            self._timer.stop()
            self.devices, self._sent = [], None
            own = self._own() if self._engine() is not None else None
            if own is not None:
                own.unlink(missing_ok=True)  # (the others stop listing this one)
        # (the Library's sections are made with it: made again, with or without this one)
        library, self.window._library = self.window._library, None
        if library is not None:
            library.close()

    def run(self):
        if self.on():
            self._send()
            self._read()

    def _send(self):
        now, tabs = time.time(), today(self.window.store)
        what = [(t["url"], t["space"], t["title"] != display_host(t["url"])) for t in tabs]
        # (not each new title: an inbox's count changes all day. In any order: the one used last moves at every switch)
        if self._sent is not None and sorted(what) == self._sent and now - self._sent_at < ANYWAY:
            return
        from .sync import device_name
        path = self._own()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".writing")
            temporary.write_text(json.dumps({"format": FORMAT, "version": 1, "device": path.stem,
                                             "name": device_name(), "written": now, "tabs": tabs},
                                            ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, path)
        except OSError:
            return  # (tried again at the next look)
        self._sent, self._sent_at = sorted(what), now

    def _read(self):
        self._read_at = time.time()
        self.devices = read(self.folder(), self._engine().state["device"], self._read_at)

    def latest(self) -> list[dict]:
        if self.on() and time.time() - self._read_at > REFRESH:
            self._read()
        return self.devices

    # --- Where they're offered -----------------------------------------------------------------------------

    def library_sections(self):
        return [OtherComputers(self)] if self.on() else []

    def commands(self):
        return [("Tabs from Other Computers", "ph.laptop", lambda: self.window.open_library("computers"))] \
            if self.on() else []

    def command_results(self, bar, query, seen):
        from .command_bar import Result
        words = query.lower().split()
        if not self.devices or len(query.strip()) < 2 or getattr(bar, "mode", "") == "split":
            return []
        found = []
        for device in self.devices:
            for tab in device["tabs"]:
                text = f"{tab['title']} {tab['url']}".lower()
                if len(found) < 3 and tab["url"] not in seen and all(w in text for w in words):
                    seen.add(tab["url"])
                    found.append(Result(tab["title"], display_host(tab["url"]), f"On {device['name']}",
                                        bar._icon("ph.laptop"), lambda u=tab["url"]: self.window.open_url(u)))
        return found

    def shutdown(self):
        if self.on():
            self._send()


FEATURE = OtherTabsFeature

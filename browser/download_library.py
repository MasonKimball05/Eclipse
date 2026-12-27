# Downloads, organized: what you've downloaded is remembered (downloads.json, across restarts) and can be searched
# (the Downloads window, ⌘T); a page's files can go straight into a folder by your rules; and downloading a file you
# already have offers the copy you have instead of a second one.
#
# Where a page's file goes, first match wins (Settings → Downloads → Organize):
#   1. your rules, in order: files from a site (the page you downloaded it from, or the file's own address, and
#      their subdomains), or files of a type (pdf, docx…)
#   2. the folder of the Space whose tab it came from (a rule "in the Space …")
#   3. with "Sort by kind" on, a folder for its kind inside the Save-to folder (Images, Documents, Installers…)
#   4. the Save-to folder
# A folder that can't be made or written to falls back to the Save-to folder: a rule never stops a download.
# Only pages' files are sorted; yt-dlp's videos keep their own Save-to folder and file names (Download Settings).
#
# Never kept: private windows' downloads. Clearing history clears this list too (the files stay).

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from . import storage, webengine

FILE = "downloads.json"
KEPT = 2000  # (the newest; older ones are forgotten, the files themselves stay)
SAVE_DELAY_MS = 1500
HASH_LIMIT = 4 * 1024 ** 3  # (bigger files aren't compared by their contents: hashing them would take minutes)
RULES_SETTING = "download_rules"     # [{"when": "site" | "type" | "space", "value": …, "folder": …}]
BY_KIND_SETTING = "download_by_kind"  # bool, off by default
REPEATS_SETTING = "download_repeats"  # bool, on by default: ask before downloading a file you already have

KINDS = {
    "Images": {"jpg", "jpeg", "png", "gif", "webp", "heic", "heif", "svg", "bmp", "tif", "tiff", "avif", "ico", "raw"},
    "Documents": {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "pages", "numbers", "key", "txt", "rtf", "md",
                  "csv", "odt", "ods", "odp", "epub", "json", "xml"},
    "Installers": {"dmg", "pkg", "mpkg", "exe", "msi", "msix", "appx", "deb", "rpm", "apk", "appimage"},
    "Archives": {"zip", "rar", "7z", "tar", "gz", "tgz", "bz2", "xz", "zst"},
    "Video": {"mp4", "mov", "m4v", "mkv", "webm", "avi", "wmv", "flv"},
    "Audio": {"mp3", "m4a", "aac", "wav", "flac", "ogg", "opus", "aiff", "aif", "alac", "wma"},
}
KIND_OF = {ext: kind for kind, exts in KINDS.items() for ext in exts}
SYMBOLS = {"Images": "ph.image", "Documents": "ph.file-text", "Installers": "ph.package", "Archives": "ph.archive",
           "Video": "ph.film-strip", "Audio": "ph.music-note"}


def extension(name: str) -> str:
    """"report.PDF" → "pdf"; "archive.tar.gz" → "gz"."""
    return Path(name).suffix.lower().lstrip(".")


def kind_of(name: str) -> str | None:
    return KIND_OF.get(extension(name))


def host_of(url: str) -> str:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def site_matches(site: str, *urls: str) -> bool:
    """Whether any of the addresses is on `site` or a subdomain of it ("github.com": not "notgithub.com")."""
    site = site.strip().lower().removeprefix("www.").strip(".")
    if not site:
        return False
    for url in urls:
        host = host_of(url)
        if host and (host == site or host.endswith("." + site)):
            return True
    return False


def type_matches(types: str, name: str) -> bool:
    """`types`: "pdf, .docx  xlsx" → whether the file is one of them."""
    wanted = {t.strip().lower().lstrip(".") for t in types.replace(",", " ").split()}
    return extension(name) in wanted


def _usable(folder: Path) -> bool:
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False
    return folder.is_dir() and os.access(folder, os.W_OK)


def folder_for(settings: dict, base: str, name: str, url: str = "", page_url: str = "",
               space_id: str | None = None) -> tuple[Path, str]:
    """Where a page's file goes, and why ("" for the Save-to folder itself): see the top of this file."""
    home = Path(base).expanduser()
    rules = [r for r in settings.get(RULES_SETTING, []) if isinstance(r, dict) and r.get("folder")]
    picked = None
    for rule in rules:
        when, value = rule.get("when"), str(rule.get("value", ""))
        if when == "site" and site_matches(value, page_url, url):
            picked = (Path(rule["folder"]).expanduser(), f"from {value}")
        elif when == "type" and type_matches(value, name):
            picked = (Path(rule["folder"]).expanduser(), f".{extension(name)} files")
        if picked:
            break
    if picked is None and space_id:
        rule = next((r for r in rules if r.get("when") == "space" and r.get("value") == space_id), None)
        if rule is not None:
            picked = (Path(rule["folder"]).expanduser(), "this Space's folder")
    if picked is None and settings.get(BY_KIND_SETTING) and (kind := kind_of(name)):
        picked = (home / kind, kind)
    if picked is not None and _usable(picked[0]):
        return picked
    return home, ""


def sha256(path: Path) -> str | None:
    try:
        if path.stat().st_size > HASH_LIMIT:
            return None
        digest = hashlib.sha256()
        with path.open("rb") as f:
            for block in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError:
        return None


def when_said(ts: float, now: float | None = None) -> str:
    """"Today", "Yesterday", "Mar 4", "Mar 4, 2025"."""
    now = time.time() if now is None else now
    day, today, yesterday = time.localtime(ts), time.localtime(now), time.localtime(now - 86400)
    if (day.tm_year, day.tm_yday) == (today.tm_year, today.tm_yday):
        return "Today"
    if (day.tm_year, day.tm_yday) == (yesterday.tm_year, yesterday.tm_yday):
        return "Yesterday"
    said = f"{time.strftime('%b', day)} {day.tm_mday}"  # (not %-d: Windows has no such thing)
    return said if day.tm_year == today.tm_year else f"{said}, {day.tm_year}"


def size_said(size: int | None) -> str:
    if not size:
        return ""
    for unit, scale in (("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if size >= scale:
            return f"{size / scale:.1f} {unit}".replace(".0 ", " ")
    return "1 byte" if size == 1 else f"{size} bytes"


def _keepable(url: str) -> str:
    """An address worth keeping: not data: or blob: (a whole file, or one only the page that made it could read)."""
    return url if url.startswith(("http://", "https://", "ftp://")) else ""


class DownloadHistory(QObject):
    """The downloads you've made, newest first: [{id, name, path, url, page, host, time, size, sha256, kind}]."""
    changed = pyqtSignal()
    hashed = pyqtSignal(str)  # (an entry's id, once its contents are known: a twin of it is looked for)

    def __init__(self, path: Path | None = None, parent=None):
        super().__init__(parent)
        self.path = path or storage.data_dir() / FILE
        data = storage.read_json(self.path) or {}
        self.entries: list[dict] = [e for e in data.get("downloads", []) if isinstance(e, dict) and e.get("path")]
        self._haystacks: dict[str, str] = {}
        self._writer = _Writer(self.path)  # (what the save thread holds: never this, a QObject, see _Writer)
        self._timer = QTimer(self, singleShot=True, interval=SAVE_DELAY_MS, timeout=self.save)
        self._same_now: dict[str, bool] = {}  # (an entry's id: whether its file's still what was downloaded)
        self._hashes_done = []  # (finished on a thread: picked up on the main one)
        self._pickup = QTimer(self, interval=200, timeout=self._take_hashes)

    # --- Kept ------------------------------------------------------------------------------------------------

    def record(self, path: str, url: str = "", page_url: str = "", title: str = "") -> dict:
        """A finished file (or one of a playlist's): remembered, newest first. Returns its entry."""
        file = Path(path)
        try:
            size = file.stat().st_size
        except OSError:
            size = None
        url, page_url = _keepable(url), _keepable(page_url)
        entry = {"id": os.urandom(6).hex(), "name": file.name, "path": str(file), "url": url, "page": page_url,
                 "host": host_of(page_url or url), "time": time.time(), "size": size, "title": title,
                 "kind": kind_of(file.name)}
        self.entries.insert(0, entry)
        del self.entries[KEPT:]
        self._hash_later(entry)
        self._changed()
        return entry

    def moved(self, entry: dict, path: str):
        """Its file renamed or moved by Eclipse (Tidy Downloads, say)."""
        if entry.get("path") != path:
            entry["path"], entry["name"] = path, Path(path).name
            entry["kind"] = kind_of(entry["name"])
            self._changed()

    def forget(self, entry_id: str):
        self.entries = [e for e in self.entries if e.get("id") != entry_id]
        self._changed()

    def clear(self):
        self.entries = []
        self._changed()

    def find(self, entry_id: str) -> dict | None:
        return next((e for e in self.entries if e.get("id") == entry_id), None)

    def _changed(self):
        self._haystacks = {}
        self._timer.start()
        self.changed.emit()

    # --- Found ----------------------------------------------------------------------------------------------

    def search(self, query: str, limit: int = 200) -> list[dict]:
        """Newest first; every word of `query` in its name, site, page title or address."""
        words = query.lower().split()
        if not words:
            return self.entries[:limit]
        found = []
        for entry in self.entries:
            within = self._haystacks.get(entry["id"])
            if within is None:
                within = self._haystacks[entry["id"]] = " ".join(
                    str(entry.get(k) or "") for k in ("name", "host", "title", "url", "page")).lower()
            if all(word in within for word in words):
                found.append(entry)
                if len(found) >= limit:
                    break
        return found

    def earlier_copy(self, url: str) -> dict | None:
        """The newest download of this address whose file is still where it was (None if there's none)."""
        url = _keepable(url)
        if not url:
            return None
        for entry in self.entries:
            if entry.get("url") == url and _unchanged_size(entry):
                return entry
        return None

    def twin(self, entry: dict) -> dict | None:
        """An earlier download with the same contents, still there (by size, then by hash)."""
        if not entry.get("sha256"):
            return None
        for other in self.entries:
            if other is entry or other.get("path") == entry.get("path"):
                continue
            if other.get("size") == entry.get("size") and other.get("sha256") == entry["sha256"] \
                    and _unchanged_size(other) and self._same_now.get(other["id"], True):
                return other
        return None

    # --- Contents, on a thread ------------------------------------------------------------------------------

    def _hash_later(self, entry: dict):
        path, done, entry_id = Path(entry["path"]), self._hashes_done, entry["id"]
        # (the ones it may be a copy of are looked at again, as they are now: one you'd since filled in was "the same
        # file", and the untouched one was offered to the Trash)
        alike = [(e["id"], Path(e["path"]), e["sha256"]) for e in self.entries
                 if e is not entry and e.get("sha256") and e.get("size") == entry.get("size")]

        def work():  # (holds the list, never self: see _Writer)
            digest = sha256(path)
            now = {i: sha256(p) == digest for i, p, was in alike if was == digest and digest and p.is_file()}
            done.append((entry_id, str(path), digest, now))
        threading.Thread(target=work, name="download-hash", daemon=True).start()
        self._pickup.start()

    def _take_hashes(self):
        while self._hashes_done:
            entry_id, path, digest, now = self._hashes_done.pop(0)
            self._same_now.update(now)
            entry = self.find(entry_id)
            if entry is not None and digest and entry.get("path") == path:
                entry["sha256"] = digest
                self._timer.start()
                self.hashed.emit(entry_id)
        if not self._hashes_done and not any(t.name == "download-hash" for t in threading.enumerate()):
            self._pickup.stop()

    # --- Saved ----------------------------------------------------------------------------------------------

    def save(self, background=True):
        """Made into text here; written (and synced to disk) on a thread. A newer save is never written over."""
        self._timer.stop()
        self._writer.save(json.dumps({"version": 1, "downloads": self.entries}, indent=1), background)

    def flush(self):
        """At quit: anything still to save, saved now (after any write already on its way)."""
        with self._writer.lock:
            pass
        if self._timer.isActive():
            self.save(background=False)


class _Writer:
    """Writes downloads.json on a thread. A plain object, so the thread never holds the DownloadHistory: if it held
    the last reference, the QObject (and its timers) would be destroyed on that thread, which crashes Qt."""

    def __init__(self, path: Path):
        self.path, self.lock, self.saves, self.written = path, threading.Lock(), 0, 0

    def save(self, text: str, background: bool):
        self.saves += 1
        if background:
            threading.Thread(target=self.write, args=(text, self.saves), name="downloads-save", daemon=True).start()
        else:
            self.write(text, self.saves)

    def write(self, text: str, number: int):
        with self.lock:
            if number < self.written:
                return
            try:
                storage.write_encoded(self.path, text)
                self.written = number
            except OSError:
                pass  # (saved with the next change)


def watch(history: DownloadHistory, item):
    """Remember `item` (a downloads.DownloadItem) once it's done, and follow its file if Eclipse renames it (Tidy
    Downloads). yt-dlp's are remembered file by file, as a playlist's come in. A private window's never are."""
    if getattr(item, "private", False) or item.entry is not None:
        return
    each = getattr(item, "records_each_file", False)
    seen = set()

    def changed():
        path = item.path
        if not path:
            return
        if each and path not in seen and (item.state in ("running", "done")) and Path(path).is_file():
            seen.add(path)
            item.entry = history.record(path, getattr(item, "url", ""), getattr(item, "page_url", ""), item.title)
            item.entry["video"] = True  # (its address is the video's page: downloaded again by yt-dlp)
        elif not each and item.state == "done":
            if item.entry is None:
                item.entry = history.record(path, getattr(item, "url", ""), getattr(item, "page_url", ""),
                                            getattr(item, "page_title", ""))
            else:
                history.moved(item.entry, path)
    item.changed.connect(changed)
    changed()


# --- What the window asks (window._on_download) ---------------------------------------------------------------

def _source_tab(browser, download):
    """The tab whose page started it (None from a Little or private window, or a page with no tab)."""
    page = download.page()
    view = webengine.view_of(page)
    if view is None:
        return None
    return next((t for t in browser.store.all_tabs() if t.view is view), None)


def go_ahead(browser, download, private: bool, again: bool = False) -> bool:
    """Whether to download it. A file downloaded before from the same address, still there, is offered instead
    (Show My Copy); no answer, or another question up, downloads it (confirm_now says no to a second question)."""
    url = download.url().toString()
    if again:  # (Download Again: asked for, so a copy isn't news)
        _meant(browser, url)
        return True
    history = getattr(browser, "download_history", None)
    if private or history is None or not browser.store.settings.get(REPEATS_SETTING, True):
        return True
    earlier = history.earlier_copy(url)
    if earlier is None:
        return True
    from . import prompts
    from .downloads import reveal_in_finder
    where = f" from {earlier['host']}" if earlier.get("host") else ""
    show = prompts.confirm_now(browser, "Already Downloaded",
                               f"You already downloaded “{earlier['name']}”{where} "
                               f"({when_said(earlier.get('time', 0))}), and it's still in the folder "
                               f"“{Path(earlier['path']).parent.name}”. Show that copy, or download it again?",
                               action="Show My Copy", cancel="Download Again")
    if show:
        reveal_in_finder(earlier["path"])
        return False
    _meant(browser, url)
    return True


def _meant(browser, url: str):
    """A second copy, asked for: not then offered to the Trash (offer_twin)."""
    browser.__dict__.setdefault("_copies_meant", set()).add(url)


def _unchanged_size(entry: dict) -> bool:
    """A download's file is still where it was, and no other size than it was."""
    try:
        path = Path(entry["path"])
        return path.is_file() and (not entry.get("size") or path.stat().st_size == entry["size"])
    except OSError:
        return False


def place(browser, download, private: bool, page_url: str | None = None) -> str:
    """Point the download at its folder (by the rules); returns that folder's name if a rule picked it ("" for the
    Save-to folder). `page_url`: the page it came from, if not the one downloading it (Download Again: no Space)."""
    from .downloads import ytdlp_settings
    store = browser.store
    tab = None if private or page_url is not None else _source_tab(browser, download)
    located = store.locate(tab) if tab is not None else None
    space = located[1] if located else None
    if page_url is None:
        page = download.page()
        page_url = page.url().toString() if page is not None else ""
    folder, why = folder_for(store.settings, ytdlp_settings(store)["folder"], download.downloadFileName(),
                             download.url().toString(), page_url, store.home_of(space).id if space is not None else None)
    download.setDownloadDirectory(str(folder))
    return folder.name if why else ""


def offer_twin(browser, entry_id: str):
    """A download whose contents turn out to be a file you already have: say so, with its new copy to the Trash."""
    history = browser.download_history
    entry = history.find(entry_id)
    if entry is None or not browser.store.settings.get(REPEATS_SETTING, True):
        return
    meant = getattr(browser, "_copies_meant", set())
    if entry.get("url") in meant:
        meant.discard(entry["url"])
        return
    twin = history.twin(entry)
    if twin is None:
        return

    def to_trash():
        from PyQt6.QtCore import QFile
        moved, _ = QFile.moveToTrash(entry["path"])  # (to the Trash, never deleted: you can put it back)
        if moved:
            history.forget(entry["id"])
            browser.toast(f"Moved “{entry['name']}” to the Trash")
        else:
            browser.toast(f"Couldn't move “{entry['name']}” to the Trash")
    when = when_said(twin.get("time", 0))
    browser.toast(f"“{entry['name']}” is the same file as “{twin['name']}” ({when})", to_trash, "Move New Copy to Trash")


def always_here(store, host: str, folder: str) -> str:
    """A rule (from a download's menu): files from `host` go to `folder` from now on. Replaces one for the same site.
    Returns what to say."""
    rules = [r for r in store.settings.get(RULES_SETTING, [])
             if not (r.get("when") == "site" and str(r.get("value", "")).lower().removeprefix("www.") == host)]
    rules.insert(0, {"when": "site", "value": host, "folder": folder})  # (first: ahead of a type's rule)
    store.settings[RULES_SETTING] = rules
    store.schedule_save()
    return f"Files from {host} now go to “{Path(folder).name}” (Settings → Downloads)"

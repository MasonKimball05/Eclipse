# Everything that touches the disk lives here: where the app keeps its data,
# reading/writing the session JSON, and a small favicon cache keyed by host.

import json
import os
import re
import shutil
import unicodedata
from functools import lru_cache, wraps
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QUrl
from PyQt6.QtGui import QIcon, QPixmap


LONG_ADDRESS = 2000  # (a data: address can be a whole picture: worked out each time, never kept)


def remembered(work):
    """Remembers what `work` answers for an address: for something worked out from the address alone (its host, what
    you'd type for it), never from a setting or a file, which change. The sidebar and ⌘T ask about the same few
    thousand again at every change and every letter."""
    kept = lru_cache(maxsize=8192)(work)  # (more than your tabs and the history ⌘T looks through, together)

    @wraps(work)
    def answer(url):
        return kept(url) if len(url) <= LONG_ADDRESS else work(url)
    answer.kept = kept  # (its cache_info, for the tests)
    return answer


def data_dir() -> Path:
    # ECLIPSE_DATA_DIR lets you run a throwaway profile without touching your real one
    override = os.environ.get("ECLIPSE_DATA_DIR")
    if override:
        path = Path(override)
    else:
        path = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
        _move_old_folder(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _move_old_folder(path: Path, caches: Path | None = None):
    """The data folder from before the rename (…/MasonKimball05/PythonBrowser), moved to its new name the first
    time: your tabs, passwords and settings come along. Its cache, which is only a cache, is dropped."""
    from . import brand
    old = path.with_name(brand.OLD_INTERNAL_NAME)
    if path.name == brand.OLD_INTERNAL_NAME or not old.is_dir():
        return
    if path.exists():
        if (path / "session.json").exists() or not (old / "session.json").exists():
            return  # (the new folder is in use: the old one is left as it is)
        path.rename(path.with_name(f"{path.name} (made before the move)"))  # (something made it early: kept)
    old.rename(path)
    caches = caches or Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation))
    shutil.rmtree(caches.with_name(brand.OLD_INTERNAL_NAME), ignore_errors=True)


def throwaway() -> bool:
    """A throwaway profile (tests, ./run.sh --fresh): nothing that reaches outside it, like updating the app."""
    return bool(os.environ.get("ECLIPSE_DATA_DIR"))


def session_path() -> Path:
    return data_dir() / "session.json"


def profile_dir(name="default") -> Path:
    # The default profile keeps its original location; extra ones live under profiles/
    path = data_dir() / "profile" if name == "default" else data_dir() / "profiles" / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def profile_name(typed) -> str:
    """What you called a profile as it's kept, which is its folder's name too: small letters of any alphabet, digits,
    "-" and "_" ("" if there's none of those)."""
    text = unicodedata.normalize("NFC", str(typed)).strip().lower()
    kept = "".join(c if c.isalnum() or c in "-_" or unicodedata.category(c)[0] == "M" else " " for c in text)
    return "-".join(kept.split()).strip("-")[:60].strip("-")


def profiles_kept() -> list[str]:
    """The profiles with a folder on this computer, whether or not a Space uses them."""
    try:
        return sorted(unicodedata.normalize("NFC", p.name) for p in (data_dir() / "profiles").iterdir()
                      if p.is_dir() and not p.name.startswith("."))
    except OSError:
        return []


def has_profile(name) -> bool:
    """There's one called that on this computer. (Not made by asking; and a name that's a path to somewhere else isn't.)"""
    path = data_dir() / "profiles" / name
    return path.name == name and path.is_dir()


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        # Keep the broken file around so nothing is silently lost, then start fresh
        path.replace(_aside(path))
        return None


def _aside(path: Path) -> Path:
    """Where a damaged file's kept (beside any kept before: a second one went over the first)."""
    aside, n = path.with_suffix(".corrupt.json"), 2
    while aside.exists():
        aside, n = path.with_suffix(f".corrupt-{n}.json"), n + 1
    return aside


def keep_aside(path: Path):
    """A copy of a file that could only be read in part."""
    try:
        shutil.copy2(path, _aside(path))
    except OSError:
        pass


def private_folder(folder: Path) -> Path:
    """A folder only your account can open, and the files in it only you can read (made if it isn't there)."""
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    for item in folder.iterdir():
        if item.is_file():
            os.chmod(item, 0o600)
    return folder


# A profile's site data that Chromium keeps open while it runs: cleared before the profile next opens
SITE_DATA_FOLDERS = ("Local Storage", "Session Storage", "IndexedDB", "Service Worker", "databases", "File System",
                     "WebStorage", "shared_proto_db")
CLEAR_SITE_DATA = "clear-site-data"  # (the mark asking for it)


def ask_to_clear_site_data(folder: Path) -> None:
    """Clear a profile's site data (logins kept in a page's storage, offline copies…) the next time it opens."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / CLEAR_SITE_DATA).write_text("")


def clear_site_data_if_asked(folder: Path) -> bool:
    """Before the profile opens: its site data gone, if that was asked for. Whether it was."""
    mark = folder / CLEAR_SITE_DATA
    if not mark.exists():
        return False
    for name in SITE_DATA_FOLDERS:
        shutil.rmtree(folder / name, ignore_errors=True)
    mark.unlink(missing_ok=True)
    return True


@lru_cache(maxsize=1)
def clear_unopened_site_data() -> None:
    """Once, before the first profile opens: the same for every profile there is. One no Space uses is never opened, so
    what was asked for would have waited for good."""
    for name in profiles_kept():
        clear_site_data_if_asked(data_dir() / "profiles" / name)


def previous_copy(path: Path) -> Path:
    return path.with_suffix(".prev.json")


def write_json(path: Path, data: dict, keep_previous=False, private=False) -> None:
    # Write to a temp file and swap it in, so a crash mid-write can't corrupt the session.
    # keep_previous: the last good version stays next to it, in case this one turns out unreadable.
    # private: only your account can read it (passwords, passkeys: encrypted anyway, but nobody else's business)
    write_encoded(path, json.dumps(data, indent=1), keep_previous, private)


def write_encoded(path: Path, text: str, keep_previous=False, private=False) -> None:
    """write_json's writing, for JSON already made (on a thread, say: making it holds every thread up anyway)."""
    tmp = path.with_suffix(".tmp")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if private else 0o644)
        if private:
            os.fchmod(fd, 0o600)  # (whatever it was before, and whatever the umask says)
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            # On the disk before it's swapped in: left to the system, a power cut soon after a save could leave both
            # this and the copy before it empty (the copy's only one save older)
            os.fsync(f.fileno())
        if keep_previous and path.exists():
            os.replace(path, previous_copy(path))
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)  # (a full disk, say: no half-written file left behind)
        raise


def write_text(path: Path, text: str) -> None:
    """`text` into `path` whole or not at all: written beside it, on the disk, then swapped in (written over in
    place, or swapped in before it was on the disk, a crash, a full disk or a power cut could leave it empty)."""
    tmp = path.with_name(path.name + ".saving")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


# --- Favicons -----------------------------------------------------------------
#
# One icon per site, except where part of a site has its own: Google Maps' pin isn't Google's "G", and a
# Maps tab mustn't turn your Google Favorite into a pin. So a page whose icon differs from its site's keeps
# it for its section ("google.com/maps"); the site's own comes from its home page (or the first page seen).

_icons: dict[str, QIcon | None] = {}


@remembered
def _host_key(url: str) -> str:
    host = QUrl(url).host().lower()
    # (as ASCII, its punycode: a name in another script was turned into underscores for its file, so bücher.de and
    # bächer.de, or any two six-letter .рф names, shared one icon, a lookalike's shown for the real site)
    ace = bytes(QUrl.toAce(host)).decode("ascii", errors="ignore") if host and not host.isascii() else host
    return (ace or host).removeprefix("www.")


@remembered
def _section_key(url: str) -> str:
    """"google.com/maps" for any page under google.com/maps/…, "reddit.com/r/python" for a subreddit; "" for a
    site's home page."""
    host = _host_key(url)
    parts = [p.lower() for p in QUrl(url).path().strip("/").split("/") if p]
    if not host or not parts or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", parts[0]):
        return ""
    if len(parts[0]) <= 2 and len(parts) > 1 and re.fullmatch(r"[a-z0-9_-]{1,40}", parts[1]):
        return f"{host}/{parts[0]}/{parts[1]}"  # ("reddit.com/r/python": each subreddit has its own)
    return f"{host}/{parts[0]}"


def _icon_path(key: str) -> Path:
    folder = data_dir() / "favicons"
    folder.mkdir(exist_ok=True)
    return folder / (re.sub(r"[^a-z0-9.-]", "_", key) + ".png")


def _cached(key: str) -> QIcon | None:
    if key not in _icons:
        path = _icon_path(key)
        _icons[key] = QIcon(str(path)) if path.exists() else None
    return _icons[key]


def favicon(url: str) -> QIcon | None:
    host, section = _host_key(url), _section_key(url)
    if not host:
        return None
    return (_cached(section) if section else None) or _cached(host)


def save_favicon_png(url: str, data: bytes) -> None:
    # For favicons that arrive as raw image bytes (e.g. imported from another browser)
    pixmap = QPixmap()
    if pixmap.loadFromData(data):
        save_favicon(url, QIcon(pixmap))


def save_favicon(url: str, icon: QIcon) -> None:
    host, section = _host_key(url), _section_key(url)
    if not host or icon.isNull():
        return
    pixmap = icon.pixmap(64, 64)
    if not section or _cached(host) is None:  # (the home page, or the first we've seen of the site)
        _write(host, pixmap)
    if section:
        site = _cached(host)
        if site is not None and _same(site.pixmap(64, 64), pixmap):
            if _cached(section) is not None:  # (no longer different: the site's own does)
                _icon_path(section).unlink(missing_ok=True)
                _icons[section] = None
        else:
            _write(section, pixmap)


def _same(a: QPixmap, b: QPixmap) -> bool:
    from PyQt6.QtGui import QImage
    fmt = QImage.Format.Format_ARGB32
    return a.toImage().convertToFormat(fmt) == b.toImage().convertToFormat(fmt)


def _write(key, pixmap):
    current = _icons.get(key)
    if current is not None and _same(current.pixmap(64, 64), pixmap):
        return  # (the same picture again: told on every change, it was written out, and cached anew, each time)
    pixmap.save(str(_icon_path(key)), "PNG")
    _icons[key] = QIcon(pixmap)

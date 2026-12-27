# Updates for the release app (tools/release.py): the app with everything inside it, signed and notarized.
#
# A release can't fast-forward a checkout the way the development app does (self_update.py), so it updates
# the way other Mac apps do: once a day it asks GitHub for the newest release (a tag like release-202610271452,
# with Eclipse.zip attached), and when that's newer than this copy it offers to download it.
#
# Nothing downloaded runs, or replaces this copy, until macOS has checked it:
#   - codesign: every file is as signed, by a Developer ID certificate from Eclipse's maker's team
#   - spctl: Apple notarized it
#   - its bundle ID is Eclipse's, and its build number is newer than this one's (no going backwards)
# So a tampered download, or someone else's build, is refused, whatever GitHub served.
#
# The swap happens after Eclipse quits: the old copy is moved aside, the new one put in its place, and if
# that fails the old one goes back. The copy set aside is deleted the next time Eclipse starts.

import errno
import json
import os
import platform
import plistlib
import re
import shutil
import ssl
import subprocess
import threading
import time
import uuid
from collections import deque
from pathlib import Path

from PyQt6.QtCore import QStandardPaths

from . import brand, macos, net, verified

REPOSITORY = f"{brand.ORGANIZATION}/{brand.NAME}"
LATEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
TAG_PREFIX = "release-"
ASSET = f"{brand.NAME}.zip"
TIMEOUT = 30
READ_TIMEOUT = 20  # (nothing at all for this long: the download's connection is made again)
TRANSLOCATED = "/AppTranslocation/"  # (macOS runs a downloaded app from here until it's moved out of Downloads)


def work_dir() -> Path:
    """Where downloads are unpacked and the old copy is set aside (on the same disk as the app, usually)."""
    base = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation))
    return base / "update"


def on_installer(bundle: Path) -> bool:
    """Whether this copy runs from its installer's disk (or where macOS runs one from that was never moved): a disk
    nothing can be written to, so it can't be updated there."""
    if TRANSLOCATED in bundle.as_posix():
        return True
    try:
        return bundle.as_posix().startswith("/Volumes/") and bool(os.statvfs(bundle).f_flag & os.ST_RDONLY)
    except OSError:
        return False


def build_of(bundle: Path) -> int:
    """A copy's build number (CFBundleVersion: the time it was built, like 202610271452); 0 if unknown."""
    try:
        version = plistlib.loads((bundle / "Contents" / "Info.plist").read_bytes()).get("CFBundleVersion", "")
        return int(version)
    except (OSError, ValueError, plistlib.InvalidFileException):
        return 0


def _fetch_json(url):
    import urllib.request  # (here, not at launch: it brings in the whole web stack, and the first look is later)
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                                   "User-Agent": f"{brand.NAME} updater"})
    with net.urlopen(request, timeout=TIMEOUT) as response:  # (macOS's trusted certificates: see net.py)
        return json.loads(response.read())


def notes(body: str, limit=8) -> list[str]:
    """A release's notes as a few lines for the offer ("- Better tabs" → "Better tabs")."""
    lines = [line.strip().lstrip("-*•").strip() for line in (body or "").splitlines()]
    return [line for line in lines if line and not line.startswith("#")][:limit]


NEEDS = re.compile(r"\s*<!-- needs macOS ([\d.]+) -->")  # (in a release's notes, unseen: tools/release.py puts it there)


def needs_macos(body: str) -> str:
    """The oldest macOS a release runs on, as its notes say ("" if they don't), before it's downloaded."""
    found = NEEDS.search(body or "")
    return found.group(1) if found else ""


def runs_on(needs: str, have: str | None = None) -> bool:
    """Whether this Mac's macOS is new enough (yes, when that can't be told)."""
    def number(version):
        return tuple(int(n) for n in re.findall(r"\d+", version))
    have = number(platform.mac_ver()[0] if have is None else have)
    return not have or have + (0,) * 3 >= number(needs)


def inspect(bundle: Path, fetch=_fetch_json) -> dict:
    """Like self_update.inspect, for a release: {"state": …, "build": n, "url": …, "subjects": […], …}."""
    if TRANSLOCATED in bundle.as_posix():
        return {"state": "unavailable", "reason": f"Move {brand.NAME} to the Applications folder to get updates."}
    try:
        release = fetch(LATEST)
    except Exception as error:  # (offline, GitHub down, rate limited: all just "try later")
        return {"state": "unavailable", "reason": f"Couldn't reach GitHub: {net.describe(error)}."}
    tag = str(release.get("tag_name", ""))
    build = int(tag[len(TAG_PREFIX):]) if tag.startswith(TAG_PREFIX) and tag[len(TAG_PREFIX):].isdigit() else 0
    asset = next((a for a in release.get("assets", []) if a.get("name") == ASSET), None)
    if not build or asset is None or build <= build_of(bundle):
        return {"state": "current", "behind": 0}
    found = {"behind": 1, "build": build, "url": asset["browser_download_url"], "size": asset.get("size", 0),
             "version": release.get("name") or tag, "subjects": notes(release.get("body", "")),
             "notes": NEEDS.sub("", release.get("body") or "").strip()[:6000]}  # (the whole of them, for the update window)
    if (needs := needs_macos(release.get("body", ""))) and not runs_on(needs):
        return {**found, "state": "blocked", "reason": f"This version of {brand.NAME} needs macOS {needs} or later. "
                                                       "Yours keeps working, but gets no more updates."}
    if on_installer(bundle):
        return {**found, "state": "blocked", "reason": f"Move {brand.NAME} to the Applications folder to get updates."}
    if not (os.access(bundle, os.W_OK) and os.access(bundle.parent, os.W_OK)):
        return {**found, "state": "blocked", "reason": f"This account can't change {bundle}."}
    return {**found, "state": "available"}


class Canceled(Exception):
    pass


class Paused(Exception):
    pass


class Failed(Exception):
    """A download that can't go on: its message is why, in plain words."""


class Download:
    """A release's zip coming in, on a thread of its own. A connection that drops or goes quiet is made again, and
    carries on from what's already here; view() says how it's going, and why when it isn't (asked from the main
    thread, about once a second)."""
    WAITS = (2, 5, 10, 20, 30)  # (seconds before each new try: they start over once anything comes in)
    QUIET = 6  # (seconds with nothing coming in before it's said)
    SLOW = 500_000  # (bytes a second: 170 MB takes over five minutes)
    WINDOW = 10  # (seconds its speed is measured over)

    def __init__(self, url, to: Path, size=0, opener=None, clock=time.monotonic):
        self.url, self.to, self.total = url, to, size
        self._open, self._clock = opener or net.urlopen, clock
        self.canceled = threading.Event()
        self.paused = False
        self.found = {}  # (the release it is, as inspect() gave it)
        self._wake = threading.Event()  # (paused, or waiting to try again: something's been pressed)
        self.phase = "connecting"  # (then downloading, waiting (to try again), unpacking, checking)
        self.done, self.tries, self.why = 0, 0, ""
        self._etag = None
        self._lock = threading.Lock()
        self._start_clock()

    def _start_clock(self):
        with self._lock:
            self._began = self._heard = self._clock()
            self._seen = deque([(self._began, self.done)])

    def cancel(self):
        self.canceled.set()
        self._wake.set()

    def pause(self, on=True):
        """Stop the download where it is, or carry on from there. (Its connection's let go of: one held open for an
        hour is dropped anyway.)"""
        self.paused = on
        self._wake.set()

    @property
    def can_pause(self) -> bool:
        return self.phase not in ("unpacking", "installing", "checking")

    def check(self):
        if self.canceled.is_set():
            raise Canceled

    def _wait(self, seconds=None):
        """That long, or until it's paused, carried on or canceled."""
        self._wake.wait(seconds)
        self._wake.clear()
        self.check()

    # --- Fetching it (on its thread) ------------------------------------------------------------------------

    def fetch(self) -> Path:
        self.to.parent.mkdir(parents=True, exist_ok=True)
        self.done = self.to.stat().st_size if self.to.exists() else 0  # (what a try before this one left)
        if self.total and self.done >= self.total:
            self.done = 0
        while True:
            self.check()
            while self.paused:
                self._wait()
            before = self.done
            try:
                self._fetch_rest()
                return self.to
            except (Canceled, Failed):
                raise
            except Paused:
                continue
            except Exception as error:
                if self.paused:
                    continue  # (it went quiet while it was meant to)
                self.why = self._reason(error)
            if self.done > before:
                self.tries = 0
            if self.tries >= len(self.WAITS):
                raise Failed(f"{self.why[:1].upper()}{self.why[1:]}, and trying {self.tries} more times didn't help. "
                             + (f"{_mb(self.done)} MB is kept: Try Again carries on from there."
                                if self.done else "Try again in a while."))
            self.phase = "waiting"
            self._wait(self.WAITS[self.tries])
            self.tries += 0 if self.paused else 1

    def _reason(self, error) -> str:
        """Why a try ended, if it's worth another; raises Failed when it isn't."""
        code = getattr(error, "code", None)
        if code == 416:  # (what's here isn't a part of that file: from the start)
            self.done = 0
            return "GitHub couldn't carry on from where it stopped"
        if code in (403, 429):
            raise Failed("GitHub is limiting downloads from your connection right now. Try again in an hour or so.")
        if code in (404, 410):
            raise Failed("GitHub doesn't have this version's file any more. Check for updates again.")
        if isinstance(code, int):
            return f"GitHub is having trouble (error {code})"
        if getattr(error, "errno", None) == errno.ENOSPC:
            self.to.unlink(missing_ok=True)
            raise Failed("There isn't enough room on this disk for it.")
        if isinstance(error, PermissionError):
            raise Failed(f"{brand.NAME} couldn't save it: this account can't write to {self.to.parent}.")
        why = net.describe(error)
        if isinstance(getattr(error, "reason", error), ssl.SSLCertVerificationError):  # (a sign-in page, a proxy)
            raise Failed(f"It stopped because {why}. A network that asks you to sign in first can cause this.")
        return why

    def _fetch_rest(self):
        import urllib.request
        self.phase = "connecting"
        self._start_clock()
        headers = {"User-Agent": f"{brand.NAME} updater"}
        if self.done:
            headers["Range"] = f"bytes={self.done}-"
            if self._etag:
                headers["If-Range"] = self._etag  # (only if it's still the same file; else all of it comes)
        with self._open(urllib.request.Request(self.url, headers=headers), timeout=READ_TIMEOUT) as response:
            if self.done and getattr(response, "status", 200) != 206:
                self.done = 0
            length = int(response.headers.get("Content-Length") or 0)
            self.total = self.done + length if length else self.total
            self._etag = response.headers.get("ETag") or None
            with open(self.to, "r+b" if self.done else "wb") as out:
                out.seek(self.done)
                out.truncate()
                self._start_clock()
                self.phase = "downloading"
                while chunk := response.read1(1 << 20):  # (what's there, not a whole megabyte: a slow one shows)
                    self.check()
                    if self.paused:
                        raise Paused
                    out.write(chunk)
                    with self._lock:
                        self.done += len(chunk)
                        self._heard = self._clock()
                        self._seen.append((self._heard, self.done))
                        while len(self._seen) > 2 and self._heard - self._seen[1][0] > self.WINDOW:
                            self._seen.popleft()
        if self.total and self.done < self.total:
            raise ConnectionResetError("cut off")

    # --- How it's going (from the main thread) -----------------------------------------------------------------

    def view(self) -> dict:
        """{"percent", "title", "detail"}: what's happening, then how fast, how long, and why it's slow or stopped."""
        now = self._clock()
        with self._lock:
            done, heard, began, (first, had) = self.done, self._heard, self._began, self._seen[0]
        total = self.total
        percent = min(100, int(done * 100 / total)) if total else 0
        so_far = f"{_mb(done)} of {_mb(total)} MB" if total else f"{_mb(done)} MB"
        phase, quiet = self.phase, now - heard
        if self.paused and self.can_pause:
            title, detail = "Paused", f"{so_far} so far. Resume carries on from there." if done else ""
        elif phase == "connecting":
            title, detail = "Connecting to GitHub…", "GitHub is taking a while to answer." if quiet >= self.QUIET else ""
        elif phase == "waiting":
            title = f"Trying again ({min(self.tries + 1, len(self.WAITS))} of {len(self.WAITS)})…"
            detail = f"The download stopped: {self.why}." + (f" It carries on from {so_far}." if done else "")
        elif phase == "unpacking":
            percent, title, detail = 100, "Unpacking…", "It's downloaded. This takes a few seconds."
        elif phase == "installing":  # (on Linux: linux_update.py)
            percent, title, detail = 100, "Installing what it needs…", "This can take a few minutes."
        elif phase == "checking":
            percent, title = 100, "Checking it…"
            detail = f"macOS is making sure it's really {brand.NAME}, unchanged. This can take a minute."
        else:
            rate = (done - had) / max(now - first, 0.5)
            title, detail = f"Downloading… {percent}%", so_far
            if quiet >= self.QUIET:
                detail += (f". Nothing has come from GitHub for {int(quiet)} seconds: your connection may have dropped. "
                           "If it stays quiet, it reconnects and carries on from here.")
            elif now - first >= 1 and rate > 0:
                detail += f" · {_speed(rate)}" + (f" · {_left((total - done) / rate)}" if total else "")
                if now - began >= self.WINDOW and rate < self.SLOW:
                    detail += ". The connection to GitHub is slow right now, so this takes longer. You can keep browsing."
        return {"percent": percent, "title": title, "detail": detail}


def _mb(size) -> str:
    return f"{size / 1_000_000:.0f}"


def _speed(rate) -> str:
    return f"{rate / 1_000_000:.1f} MB/s" if rate >= 1_000_000 else f"{max(1, rate / 1000):.0f} KB/s"


def _left(seconds) -> str:
    if seconds < 60:
        return "less than a minute left"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"about {minutes} minute{'s' if minutes != 1 else ''} left"
    hours = round(minutes / 60)
    return f"about {hours} hour{'s' if hours != 1 else ''} left"


def _run(*command) -> tuple[int, str]:
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as error:
        return 1, str(error)
    return done.returncode, (done.stderr or done.stdout).strip()


def unpack(archive: Path, into: Path) -> Path | None:
    """The app inside the zip (ditto keeps the signature's extended attributes and links intact)."""
    shutil.rmtree(into, ignore_errors=True)
    into.mkdir(parents=True)
    code, _ = _run("/usr/bin/ditto", "-x", "-k", str(archive), str(into))
    apps = list(into.glob("*.app"))
    return apps[0] if code == 0 and len(apps) == 1 else None


def problem(app: Path, newer_than: int, team=verified.TEAM_ID, run=_run) -> str | None:
    """Why a downloaded app mustn't be installed, or None when macOS vouches for it."""
    try:
        info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    except (OSError, plistlib.InvalidFileException):
        return "It isn't an app."
    if info.get("CFBundleIdentifier") != macos.APP_BUNDLE_ID:
        return f"It isn't {brand.NAME}."
    if build_of(app) <= newer_than:
        return "It isn't newer than this copy."
    needs = str(info.get("LSMinimumSystemVersion") or "")
    if needs and not runs_on(needs):
        return f"It needs macOS {needs} or later."
    code, output = run("/usr/bin/codesign", "--verify", "--deep", "--strict",
                       f"-R={verified.REQUIREMENT.format(team=team)}", str(app))
    if code != 0:
        return f"Its signature isn't {brand.NAME}'s maker's ({output.splitlines()[-1] if output else 'no detail'})."
    code, _ = run("/usr/sbin/spctl", "--assess", "--type", "execute", str(app))
    if code != 0:
        return "Apple hasn't notarized it."
    return None


def start(found: dict, after: "Download | None" = None, folder: Path | None = None, kind=".zip") -> Download:
    """The download of the release `found` describes. after: one of the same release that failed, whose file this
    one carries on with. (Each has files of its own: a canceled one can still be finishing with its.)"""
    carry_on = after is not None and after.url == found["url"] and not after.canceled.is_set()
    to = after.to if carry_on else (folder or work_dir()) / f"{brand.NAME}-{uuid.uuid4().hex[:8]}{kind}"
    download = Download(found["url"], to, found.get("size", 0))
    download.found = dict(found)
    if carry_on:
        download._etag = after._etag
    return download


def prepare(download: Download, bundle: Path) -> tuple[Path | None, str]:
    """Fetch and check a release: (the checked app ready to swap in, "") or (None, why). Canceled part way, what
    came of it is deleted."""
    archive, folder = download.to, download.to.with_suffix("")
    try:
        download.fetch()
        download.check()
        download.phase = "unpacking"
        app = unpack(archive, folder)
        archive.unlink(missing_ok=True)
        download.check()
        if app is None:
            room = shutil.disk_usage(archive.parent).free
            shutil.rmtree(folder, ignore_errors=True)
            return None, ("There isn't enough room on this disk to unpack it." if room < download.done * 4 else
                          "The download wasn't a working app. Try again in a while.")
        download.phase = "checking"
        why = problem(app, build_of(bundle))
        download.check()
    except Canceled:
        archive.unlink(missing_ok=True)
        shutil.rmtree(folder, ignore_errors=True)
        return None, "Canceled"
    except Failed as error:
        return None, str(error)
    if why:
        shutil.rmtree(folder, ignore_errors=True)
        return None, f"The update was refused: {why}"
    return app, ""


STARTED = "started"  # (in work_dir: the new copy writes it once it's been running a few seconds, UpdatesFeature)

# Run by /bin/sh once this process has quit: $0 the pid, $1 this copy, $2 the new one, $3 where the old goes, $4 the
# file the new copy writes once it's started, $5 what the new one's signature must be, $6 "open", or nothing when it's
# installing as you quit. Then:
#   - another copy still running from here (a link clicked in Mail as this one quit, or another account's): nothing's
#     swapped (moved, the copy running from it went on from a folder that was then deleted); if it isn't this
#     account's, this one's opened again. Looked for again right before the swap: Eclipse can be opened meanwhile
#   - the new copy's signature is checked again (it can have waited for days in a folder macOS clears out)
#   - it's brought beside this copy first, so the swap itself is only renames: a copy between disks that's cut short
#     (a full disk, one that's unplugged) never touches the app that's here
#   - opened, and not started in a minute and a half, and not running: the old one's put back (one that quit as it
#     opened, as 26.1.3.0 did, left nothing to go back to: its first act was to delete the old copy)
SWAP = ('open="${ECLIPSE_OPEN:-/usr/bin/open}"; wait="${ECLIPSE_SWAP_WAIT:-450}"; '
        'quit_wait="${ECLIPSE_QUIT_WAIT:-300}"; '
        # (the path as a pattern, its (, ), . and the like taken as themselves: "Eclipse (1).app" never matched)
        "pat=$(printf '%s' \"$1/Contents/\" | sed 's/[][\\.*^$(){}?+|]/\\\\&/g'); "
        'running() { pgrep -f "$pat" >/dev/null; }; mine() { pgrep -u "$(id -u)" -f "$pat" >/dev/null; }; '
        # (left as it was: opened again, if that was asked for and it isn't open already)
        'leave() { [ -z "$6" ] || mine || exec "$open" -n "$1"; exit 0; }; '
        'while kill -0 "$0" 2>/dev/null; do sleep 0.2; done; '
        'i=0; while running && [ $i -lt "$quit_wait" ]; do sleep 0.2; i=$((i+1)); done; '
        'running && leave "$@"; '
        '"${ECLIPSE_CODESIGN:-/usr/bin/codesign}" --verify --deep --strict -R="$5" "$2" || leave "$@"; '
        'near="${1%/*}/.eclipse-new.app"; was="${1%/*}/.eclipse-old.app"; '
        'rm -rf "$near" "$was" "$3" "$4"; '
        'mv "$2" "$near" || { rm -rf "$near"; leave "$@"; }; '
        'if running; then mv "$near" "$2"; leave "$@"; fi; '
        # (the icon picked in Settings goes with it, or the Dock showed the default until Eclipse was open again: after
        # the check above, which doesn't allow one, and once nothing's left to put the copy back where it waited)
        "icon=$(printf 'Icon\\r'); "
        'if [ -f "$1/$icon" ]; then cp -p "$1/$icon" "$near/$icon" && '
        'xattr -wx com.apple.FinderInfo "$(xattr -px com.apple.FinderInfo "$1")" "$near" || rm -f "$near/$icon"; fi; '
        'mv "$1" "$was" || { rm -rf "$near"; leave "$@"; }; '
        'mv "$near" "$1" || { mv "$was" "$1"; rm -rf "$near"; leave "$@"; }; '
        'mv "$was" "$3"; '
        '[ -n "$6" ] || exit 0; '
        '"$open" -n "$1"; '
        'i=0; while [ ! -e "$4" ] && [ $i -lt "$wait" ]; do sleep 0.2; i=$((i+1)); done; '
        'if [ ! -e "$4" ] && ! running; then '
        'mv "$1" "$near" && { mv "$3" "$1" || { rm -rf "$1"; mv "$near" "$1"; }; }; rm -rf "$near"; '
        'exec "$open" -n "$1"; fi')


def swap_command(bundle: Path, new: Path, pid: int, opening=True) -> list[str]:
    """What puts the new copy in place once this one's quit, and opens it (opening=False: only puts it there)."""
    return ["/bin/sh", "-c", SWAP, str(pid), str(bundle), str(new), str(work_dir() / "old.app"),
            str(work_dir() / STARTED), verified.REQUIREMENT.format(team=verified.TEAM_ID), "open" if opening else ""]


def mark_started():
    """This copy has been running a while: if it's the one an update just put in place, it's kept."""
    folder = work_dir()
    if folder.exists():
        (folder / STARTED).touch()


def tidy():
    """Delete what the last update left (the old copy, a half-finished download). Quick when there's none."""
    shutil.rmtree(work_dir(), ignore_errors=True)

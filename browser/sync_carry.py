# Sync's folder on another computer of yours, carried there and back over ssh: for one with no iCloud Drive (a Linux one),
# and nothing else that keeps a folder the same on both. This computer does all of it, about once a minute, while Sync is on;
# the other needs only to be one you can `ssh` to without a password, with python3. There it's "Eclipse Sync" in your home
# folder, which Eclipse there syncs through ("Carried Here by Another Computer").
#
# Only Sync's own files are looked at, on either side, by their names. A file's the same if its size and time are, and
# `seen` is what each was when both last had it: so what's new on one side is told from what's been taken away on the other.
# Only the lists that Eclipse itself takes away are ever deleted (a computer's tabs, its passkeys, a text nobody uses): never a
# computer's Spaces, and nothing at all if one side is empty.

import base64
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer

from .errand import Errand
from .refused import Refused

EVERY_MS, SLOWEST_MS = 60_000, 300_000
FOLDER = "Eclipse Sync"
AT_ONCE = 40_000_000  # (bytes each way in one go: the rest goes with the next)
LARGEST = 20_000_000
HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.@:-]{0,200}")
MARK = "eclipse-sync:"

# What both sides do: this file's own functions, and the text run by python3 on the other computer
WORK = r'''
import base64, json, os, re, stat, sys
NAME = re.compile(r"(?:(?:Today|Passkeys|texts)/)?[A-Za-z0-9_-]{1,80}\.json")

def look(folder):
    """{name: [size, when it was changed, in milliseconds]}"""
    found = {}
    for part in ("", "Today", "Passkeys", "texts"):
        try:
            entries = list(os.scandir(os.path.join(folder, part)))
        except OSError:
            continue
        for entry in entries:
            name = (part + "/" if part else "") + entry.name
            try:
                about = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if NAME.fullmatch(name) and stat.S_ISREG(about.st_mode):
                found[name] = [about.st_size, about.st_mtime_ns // 1000000]
    return found

def give(folder, names):
    out = {}
    for name in names:
        try:
            with open(os.path.join(folder, name), "rb") as file:
                out[name] = base64.b64encode(file.read()).decode()
        except OSError:
            pass
    return out

def take(folder, files, gone):
    """files: {name: [what's in it, when, what was here]}; gone: {name: what was here}. One changed here meanwhile is left."""
    now = look(folder)
    for name, (data, when, was) in files.items():
        if not NAME.fullmatch(name) or now.get(name) != was:
            continue
        path = os.path.join(folder, name)
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        new = path[:-5] + "." + str(os.getpid()) + ".writing"
        with open(new, "wb") as file:
            file.write(base64.b64decode(data))
        os.utime(new, ns=(when * 1000000, when * 1000000))
        os.replace(new, path)
    for name, was in gone.items():
        if NAME.fullmatch(name) and "/" in name and now.get(name) == was:
            os.unlink(os.path.join(folder, name))
'''
THERE = WORK + rf'''
os.umask(0o077)
folder = os.path.join(os.path.expanduser("~"), "{FOLDER}")
asked = json.load(sys.stdin)
take(folder, asked["put"], asked["gone"])
print("{MARK}" + json.dumps({{"has": look(folder), "gave": give(folder, [n for n in asked["take"] if NAME.fullmatch(n)])}}))
'''
_work: dict = {}
exec(WORK, _work)  # noqa: S102 (the text above, and nothing else: the same on both sides, never two versions of it)
look, give, take, NAME = (_work[name] for name in ("look", "give", "take", "NAME"))


def plan(here: dict, there: dict, seen: dict, waiting=frozenset()) -> dict:
    """What goes where: {"up": [names], "down": [names], "gone_here": [names], "gone_there": [names]}. `waiting`: the ones iCloud
    hasn't brought down here yet, left alone."""
    out: dict = {"up": [], "down": [], "gone_here": [], "gone_there": []}
    for name in sorted({*here, *there} - set(waiting)):
        ours, theirs, was = here.get(name), there.get(name), seen.get(name)
        if ours == theirs or max((ours or [0])[0], (theirs or [0])[0]) > LARGEST:
            continue
        may_go = "/" in name and bool(here) and bool(there)
        if theirs is None:
            out["gone_here" if may_go and ours == was else "up"].append(name)
        elif ours is None:
            out["gone_there" if may_go and theirs == was else "down"].append(name)
        elif theirs == was or (ours != was and ours[1] > theirs[1]):
            out["up"].append(name)
        else:
            out["down"].append(name)
    return out


def some(names: list, files: dict) -> list:
    """As many of them as go at once (one, at least)."""
    out, size = [], 0
    for name in names:
        size += files[name][0]
        if out and size > AT_ONCE:
            break
        out.append(name)
    return out


def ask(host: str, put=None, gone=None, wanted=()) -> dict:
    """The other computer does its part, over ssh: {"has": {name: [size, when]}, "gave": {name: what's in it}}. Refused, in words."""
    program = "/usr/bin/ssh" if os.path.exists("/usr/bin/ssh") else shutil.which("ssh")
    if not program:
        raise Refused("There's no ssh on this computer")
    if not HOST.fullmatch(host):
        raise Refused("That isn't a computer's name")
    try:
        done = subprocess.run(
            [program, "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=2",
             "--", host, "python3 -c " + shlex.quote(THERE)],
            input=json.dumps({"put": put or {}, "gone": gone or {}, "take": list(wanted)}), capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        raise Refused(f"{host} stopped answering") from None
    except OSError:
        raise Refused("ssh didn't start") from None
    said = next((line for line in done.stdout.splitlines() if line.startswith(MARK)), "")  # (a shell can say things of its own first)
    if done.returncode == 0 and said:
        try:
            got = json.loads(said.removeprefix(MARK))
            has = {n: s for n, s in got["has"].items() if NAME.fullmatch(n) and isinstance(s, list) and len(s) == 2 and all(type(x) is int for x in s)}
            return {"has": has, "gave": {n: d for n, d in got["gave"].items() if n in wanted and isinstance(d, str)}}
        except (ValueError, KeyError, TypeError, AttributeError):
            raise Refused(f"{host} answered something else") from None
    if done.returncode == 255:
        if "denied" in done.stderr:
            raise Refused(f"{host} wants a password. It has to let you in with a key")
        if "verification failed" in done.stderr:
            raise Refused(f"ssh doesn't know {host} yet. Run “ssh {host}” in a terminal once")
        raise Refused(f"Couldn't reach {host}")
    raise Refused(f"There's no python3 on {host}" if done.returncode == 127 else f"It didn't work on {host}")


def carry(host: str, folder: Path, seen: dict, asking=ask) -> dict:
    """Both sides made the same (on a thread): what each file is now that both have it."""
    waiting = {f"{part}{p.name[1:].removesuffix('.icloud')}" for part in ("", "Today/", "Passkeys/", "texts/")
               for p in (folder / part).glob(".*.json.icloud")}
    here, there = look(folder), asking(host)["has"]
    do = plan(here, there, seen, waiting)
    up, down = some(do["up"], here), some(do["down"], there)
    if up or down or do["gone_there"]:
        ours = give(folder, up)
        answer = asking(host, {n: [data, here[n][1], there.get(n)] for n, data in ours.items()}, {n: there[n] for n in do["gone_there"]}, down)
        there_now = answer["has"]
        # (one that changed there between the two asks isn't what was listed: next time)
        came = {n: [data, there[n][1], here.get(n)] for n, data in answer["gave"].items()
                if there_now.get(n) == there[n] and len(base64.b64decode(data)) == there[n][0]}
    else:
        there_now, came = there, {}
    if folder.parent.is_dir():  # (never made again: gone, its disk is)
        take(folder, came, {n: here[n] for n in do["gone_here"]})
    here_now = look(folder)
    return {n: s for n, s in here_now.items() if there_now.get(n) == s}


class Carrier(QObject):
    """Kept by Sync (sync.py), which says when it's on. Where it carries to is in Sync's state, not the settings: it's this
    computer's own, and not another's that a backup of it is put on."""

    def __init__(self, engine):
        super().__init__(engine)
        self.engine, self.errand = engine, Errand(self)
        self.busy, self.last, self.why, self.fails = False, None, "", 0
        self._timer = QTimer(self, singleShot=True, timeout=self.run)

    def _kept(self) -> dict:
        kept = self.engine.state.get("carry")
        return kept if isinstance(kept, dict) else {}

    @property
    def host(self) -> str:
        host = self._kept().get("host")
        return host if isinstance(host, str) and HOST.fullmatch(host) and sys.platform != "win32" else ""

    def set_host(self, host: str):
        self.engine.state.pop("carry", None)
        if host:
            self.engine.state["carry"] = {"host": host, "seen": {}}
        self.last, self.why, self.fails = None, "", 0
        self.engine._keep_state()
        self.soon()

    def soon(self, wait=1500):
        """At the next moment: something here's changed, or Sync's just been turned on. (Not sooner than its turn if it's failing.)"""
        if not self.host or not self.engine.on():
            self._timer.stop()
        elif not self.busy and not (self.fails and self._timer.isActive()):
            self._timer.start(wait)

    def run(self):
        from .sync import sync_folder
        folder, host = sync_folder(), self.host
        if self.busy or not host:
            return
        if not self.engine.on() or folder is None:
            if self.engine.store.settings.get("sync"):
                self._timer.start(EVERY_MS)  # (its folder isn't here now, a disk that's out: looked for again)
            return
        self.busy = True
        seen = dict(self._kept().get("seen") or {})

        def over(why):
            self.busy = False
            self.why, self.fails = why, self.fails + 1 if why else 0
            if self.host == host:
                self._timer.start(min(SLOWEST_MS, EVERY_MS * 2 ** min(self.fails, 5)) if why else EVERY_MS)
            else:
                self.soon()  # (another, chosen meanwhile)

        def done(now):
            if self.host == host and folder == sync_folder():
                import time
                self.last = time.time()
                if now != seen:
                    self.engine.state["carry"] = {"host": host, "seen": now}
                    self.engine._keep_state()
            over("")
        self.errand.run(lambda: carry(host, folder, seen), done, over)

    def words(self) -> str:
        """How it's going, for Settings."""
        import time

        from .timefmt import portable
        if not self.host:
            return ""
        if not self.engine.on():
            return f"To {self.host}, once Sync is on."
        if self.why:
            return f"{self.why}. It's tried again every few minutes."
        return f"Carried to {self.host} at {time.strftime(portable('%-I:%M %p'), time.localtime(self.last))}." if self.last else f"Carrying to {self.host}…"

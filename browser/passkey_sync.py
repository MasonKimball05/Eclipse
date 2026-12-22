# Your passkeys on your other computers, through the same iCloud Drive folder as Sync: "Eclipse Sync/Passkeys/
# <device>.json", each computer writing only its own and reading the rest. Off until it's turned on, on each computer
# (Settings → Passwords & Passkeys), and only with Sync on and a recovery PIN set.
#
# What's written is everything about them (keys, sites, accounts, and which were removed) sealed with a key made up for
# that file, and that key sealed with the recovery key made from that computer's PIN: iCloud Drive holds nothing it
# could read. But whoever got the file could try PINs against it for as long as they liked, which is why it's a switch
# of its own, and says so.
#
# Every computer's key has a salt of its own, so even the same PIN makes a different key on each: a file carries its
# salt, and its PIN is entered here once (by itself, if it's the PIN just set or entered here). The key made from it is
# kept in the Keychain till that computer changes its PIN. From then on, files written here open there without asking:
# their own key is sealed for that computer too. (Never this computer's recovery key itself: passwords use it.)
#
# Passkeys are only ever added from another's file. One that's missing from it means nothing; one goes from here only
# if you removed it there, and that's done once (so a backup restored here later isn't undone by an old removal).

import json
import os
import time

from PyQt6 import sip
from PyQt6.QtCore import QTimer

from . import other_tabs, passkey_store, recovery, secure_store, storage
from .features import Feature
from .space_share import _text

SETTING = "passkey_sync"
FORMAT = "eclipse-passkeys"
FOLDER = "Passkeys"
EVERY_MS = 60_000
SOON_MS = 1000
MOST_BYTES = 5_000_000
MOST_KEYS = 50
MOST_SCRYPT = 2 ** 18  # (a file says how its key's made: never more work, or memory, than this)
KEY_ACCOUNT = "passkey-sync:{}"  # (another computer's key, by its salt)


def _label(device: str) -> bytes:
    return b"eclipse-passkey-sync-v1:" + device.encode()  # (sealed for one device's file: no other's can pass for it)


def _key_label(device: str, salt: str) -> bytes:
    return b"eclipse-passkey-sync-key-v1:" + device.encode() + b":" + salt.encode()


def sealed_file(device: str, name: str, key: bytes, how: dict, passkeys: list, removed: dict, now: float,
                others: dict | None = None) -> dict:
    """This computer's file. `how`: recovery.json's scrypt numbers and salt. `others`: {salt: key} of the computers
    that can open it with their own."""
    said, own = json.dumps({"passkeys": passkeys, "removed": removed}).encode(), os.urandom(32)
    return {"format": FORMAT, "version": 1, "device": device, "name": name, "written": now, "kdf": "scrypt",
            **{k: how[k] for k in ("n", "r", "p", "salt")},
            "keys": {salt: recovery.seal(k, own, _key_label(device, salt))
                     for salt, k in {**(others or {}), how["salt"]: key}.items()},
            **recovery.seal(own, said, _label(device))}


def clean(data) -> dict | None:
    """Another computer's file, checked as far as it can be while it's sealed, or None if it isn't one."""
    if not isinstance(data, dict) or data.get("format") != FORMAT or data.get("version") != 1:
        return None
    if not all(isinstance(data.get(k), str) for k in ("device", "salt", "nonce", "sealed")):
        return None
    try:
        if len(bytes.fromhex(data["salt"])) != 16 or len(bytes.fromhex(data["nonce"])) != 12:
            return None
        bytes.fromhex(data["sealed"])
    except ValueError:
        return None
    n = data.get("n")
    if type(n) is not int or not 2 <= n <= MOST_SCRYPT or n & (n - 1) or (data.get("r"), data.get("p")) != (8, 1):
        return None
    keys = data.get("keys")
    if not isinstance(keys, dict) or not all(isinstance(k, dict) for k in keys.values()) or len(keys) > MOST_KEYS:
        return None
    return {**{k: data[k] for k in ("device", "salt", "nonce", "sealed", "n", "r", "p", "keys")},
            "name": _text(data.get("name"), 60) or "Another computer"}


def opened(file: dict, salt: str, key: bytes) -> dict | None:
    """What's in it ({"passkeys", "removed"}), with the key made from a PIN and that salt: or None if it isn't sealed for
    that key (or it's been changed)."""
    try:
        own = recovery.unseal(key, file["keys"][salt], _key_label(file["device"], salt))
        said = json.loads(recovery.unseal(own, file, _label(file["device"])))
    except Exception:  # (KeyError: not for it; InvalidTag: another key)
        return None
    if not isinstance(said, dict):
        return None
    passkeys, removed = said.get("passkeys"), said.get("removed")
    return {"passkeys": passkeys if isinstance(passkeys, list) else [],
            "removed": {k: v for k, v in (removed if isinstance(removed, dict) else {}).items()
                        if isinstance(v, (int, float))}}


def read(folder, mine: str) -> list[dict]:
    """The other computers' files (one iCloud hasn't brought down yet is asked for, and read next time)."""
    found = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        if path.stem == mine:
            continue
        try:
            stat = path.stat()
            if getattr(stat, "st_flags", 0) & other_tabs.NOT_HERE:
                other_tabs._fetch(path)
                continue
            data = json.loads(path.read_text(encoding="utf-8")) if stat.st_size < MOST_BYTES else None
        except (OSError, ValueError, RecursionError):
            continue
        file = clean(data)
        if file is not None and file["device"] == path.stem:
            found.append(file)
    for placeholder in folder.glob(".*.json.icloud") if folder.is_dir() else []:
        other_tabs._fetch(placeholder)
    return found


def looks(folder) -> list | None:
    """What the folder's files are now, to tell whether any changed: None while iCloud's still bringing some down."""
    found = []
    for path in sorted(folder.iterdir()) if folder.is_dir() else []:
        try:
            stat = path.stat()
        except OSError:
            return None
        if path.suffix == ".icloud" or getattr(stat, "st_flags", 0) & other_tabs.NOT_HERE:
            return None
        if path.suffix == ".json":
            found.append((path.name, stat.st_mtime_ns, stat.st_size))
    return found


class PasskeySync(Feature):
    name = "passkey_sync"
    setting = SETTING

    def __init__(self, window):
        super().__init__(window)
        self.locked: list[dict] = []  # (other computers' files whose PIN hasn't been entered here)
        self._sent = None  # (what the last file written had, if it had everything)
        self._wrote = None  # (what it had)
        self._seen = None  # (what the last look took in, with nothing left to do: not opened again till it changes)
        self._known: dict[str, bytes] | None = None  # (the others' keys kept here, by salt: ours is sealed for them)
        self._timer = QTimer(window, interval=EVERY_MS, timeout=self.run)
        self._soon = QTimer(window, singleShot=True, interval=SOON_MS, timeout=self.run)

    def ready(self):
        passkey_store.changed.append(self._changed)
        recovery.entered.append(self._pin_entered)
        if self.on():
            self._timer.start()
            QTimer.singleShot(6000, self._soon.start)

    def shutdown(self):
        for calls, mine in ((passkey_store.changed, self._changed), (recovery.entered, self._pin_entered)):
            if mine in calls:
                calls.remove(mine)
        if self.on():
            self._send()

    def _changed(self):
        if sip.isdeleted(self._soon):  # (its window's gone)
            passkey_store.changed.remove(self._changed)
            return
        self._note_own()
        if self.on():
            self._soon.start()

    def _kept(self) -> dict:
        saved = storage.read_json(self._done_path())
        saved = saved if isinstance(saved, dict) else {}
        return {k: saved[k] if isinstance(saved.get(k), dict) else {} for k in ("removed", "peers")}

    def _keep(self, **changes):
        kept = self._kept()
        if {**kept, **changes} != kept:
            storage.write_json(self._done_path(), {**kept, **changes}, private=True)

    def _note_own(self):
        """What's removed here is known here for good: a backup restored to bring one back forgets it was removed, and
        another computer's word of the same removal then took it again."""
        done = self._kept()["removed"]
        own = passkey_store.let_go()[passkey_store.REMOVED]
        self._keep(removed={**done, **{i: when for i, when in own.items() if when > done.get(i, float("-inf"))}})

    def _peers(self) -> dict[str, bytes]:
        """The others' keys, from the last look (or the last time Eclipse was open: closed before its first look, or
        with one's file not down from iCloud yet, this computer's was sealed for itself alone)."""
        if self._known is None:
            keys = {salt: secure_store.load(KEY_ACCOUNT.format(salt)) for salt in self._kept()["peers"].values()
                    if isinstance(salt, str)}
            self._known = {salt: key for salt, key in keys.items() if key}
        return self._known

    # --- On or off ---------------------------------------------------------------------------------------------

    def _engine(self):
        feature = self.window.feature("sync")
        return feature.sync if feature is not None else None

    def possible(self) -> bool:
        engine = self._engine()
        return engine is not None and engine.on() and recovery.is_set() and not recovery.needs_entering()

    def on(self) -> bool:
        return bool(self.window.store.settings.get(SETTING)) and self.possible()

    def folder(self):
        from .sync import sync_folder
        base = sync_folder()
        return base / FOLDER if base is not None else None

    def _own(self):
        folder, engine = self.folder(), self._engine()
        return folder / f"{engine.state['device']}.json" if folder is not None and engine is not None else None

    def setting_changed(self):
        """Turned on or off, or Sync was."""
        self._sent = self._wrote = self._seen = None
        if self.on():
            self._timer.start()
            self.run()
            return
        self._timer.stop()
        self.locked = []
        engine, own = self._engine(), self._own()
        if own is not None and not (engine.on() and self.window.store.settings.get(SETTING)):
            own.unlink(missing_ok=True)  # (what the others already have stays theirs)

    # --- Each look ---------------------------------------------------------------------------------------------

    def run(self):
        if self.on():
            self._take_in()
            self._send()

    def _send(self):
        how, key, own = storage.read_json(recovery._path()), recovery.key(), self._own()
        if not how or key is None or own is None:
            return
        removed = passkey_store.let_go()[passkey_store.REMOVED]
        what = (how["salt"], sorted(p["id"] for p in passkey_store.all_passkeys()), sorted(removed.items()),
                sorted(self._peers()))
        if what == self._sent and own.exists():
            return
        from .sync import device_name
        try:
            passkeys = passkey_store.for_others()
            with_keys = (what, sorted(p["id"] for p in passkeys))
            if with_keys == self._wrote and own.exists():
                return  # (the Keychain still won't give the rest)
            file = sealed_file(own.stem, device_name(), key, how, passkeys, removed, time.time(), self._peers())
            own.parent.mkdir(parents=True, exist_ok=True)
            temporary = own.with_suffix(".writing")
            temporary.write_text(json.dumps(file), encoding="utf-8")
            os.replace(temporary, own)
        except (OSError, ValueError):  # (ValueError: the list can't be read, so the last file stands)
            return  # (tried again at the next look)
        self._wrote = with_keys
        self._sent = what if with_keys[1] == what[1] else None  # (some keys wouldn't come: looked for again)

    @staticmethod
    def _done_path():
        return storage.data_dir() / "passkey-sync.json"  # (not in backups: what's been done here stays known)

    def _take_in(self) -> int:
        files = looks(self.folder())
        now = None if files is None else (files, sorted(p["id"] for p in passkey_store.all_passkeys()))
        if now is not None and now == self._seen:
            return 0  # (every minute: opening them all, and asking the Keychain for each key, only when there's news)
        self._seen = None
        self._note_own()
        self.locked, theirs, removed = [], [], {}
        peers, known = dict(self._kept()["peers"]), dict(self._peers())
        mine = (storage.read_json(recovery._path()) or {}).get("salt", "")
        for file in read(self.folder(), self._engine().state["device"]):
            key = secure_store.load(KEY_ACCOUNT.format(file["salt"]))
            said = opened(file, file["salt"], key) if key else None
            old = peers.get(file["device"])
            if old is not None and old != file["salt"]:  # (its PIN changed: the key from the last one is no use)
                known.pop(old, None)
                del peers[file["device"]]
                if old not in peers.values():
                    secure_store.delete(KEY_ACCOUNT.format(old))
            if said is not None:
                known[file["salt"]], peers[file["device"]] = key, file["salt"]
            elif (own := recovery.key()) is not None:
                said = opened(file, mine, own)  # (that computer knows this one: sealed for it)
            if said is None:
                self.locked.append(file)
                continue
            theirs += said["passkeys"]
            for passkey_id, when in said["removed"].items():
                removed[passkey_id] = max(when, removed.get(passkey_id, when))
        self._known = known
        self._keep(peers=peers)
        done = self._kept()["removed"]
        fresh = {i: when for i, when in removed.items() if when > done.get(i, float("-inf"))}
        try:
            added, _dropped, failed = passkey_store.take_in(theirs, fresh, {*removed, *done})
        except OSError:
            return 0  # (the Keychain or the list wouldn't: tried again at the next look)
        if fresh and passkey_store.readable():
            self._keep(removed={**done, **fresh})
        if not added and not fresh and not failed and passkey_store.readable():
            self._seen = now
        return added

    # --- Another computer's PIN ---------------------------------------------------------------------------------

    def unlock(self, pin: str) -> int | None:
        """Open what's locked with this PIN: how many passkeys came, or None if it's no other computer's PIN."""
        opens = 0
        for file in self.locked:
            try:
                key = recovery._derive(pin, bytes.fromhex(file["salt"]), file["n"], file["r"], file["p"])
            except ValueError:
                continue
            if opened(file, file["salt"], key) is not None and secure_store.store(KEY_ACCOUNT.format(file["salt"]), key):
                opens += 1
        self._seen = None
        return self._take_in() if opens else None

    def _pin_entered(self, pin: str):
        """The recovery PIN was set, changed or entered here: it may well be the others' too."""
        if sip.isdeleted(self._soon):
            recovery.entered.remove(self._pin_entered)
            return
        self._sent = self._wrote = self._seen = None
        if self.on():
            self._take_in()
            self.unlock(pin)
            self._send()


FEATURE = PasskeySync

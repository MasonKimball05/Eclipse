# Backup & restore: everything you've set up, in one .zip.
#
# In a backup: Spaces, tabs, folders, favorites, history, the archive and every setting (which
# includes Boosts, Air Traffic rules and the extension lists), plus notes, easels, Browse for Me answers,
# userscripts, extensions and their saved data, and your passwords and passkeys (encrypted, with their keys
# only in the copy locked with your recovery PIN: without the PIN, a backup can't sign in anywhere).
# Not in it: the browser profiles (cookies, logins, cache), which are private and large, and
# favicons and ad-block lists, which rebuild themselves.
#
# Restoring never happens under the running browser (which would save over it on the way out):
# the backup is unpacked next to the data as "restore-pending", and swapped in at the next launch.
# What it replaced is kept in a "before-restore-…" folder.

import json
import shutil
import time
from pathlib import Path

from . import brand, storage

FORMAT = "eclipse-backup"
OLD_FORMATS = ("pythonbrowser-backup",)  # (made before the rename: restored the same)
INCLUDED = ["session.json", "notes", "easels", "browse", "userscripts", "extension_storage", "extensions",
            "NativeMessagingHosts", "passkeys", "passwords", "recovery.json", "addresses.json", "history.json",
            "highlights.json", "cards.json", "downloads.json", "read_later.json", "read later"]  # (AutoFill: left out, a restore had none)
PENDING = "restore-pending"
# What runs code: in your pages (extensions, userscripts) or on your Mac (the apps extensions may talk to). A backup
# from someone else could carry any of it, so restoring says what's there, and can leave it out.
CODE = ["extensions", "extension_storage", "userscripts", "NativeMessagingHosts"]
KEEP_CODE = "keep-current-extensions"  # (in a staged restore: leave the extensions you have now)
# Kept when a backup hasn't any (made before they were backed up): else restoring an older backup left you with no
# saved passwords or passkeys at all, kept only in the before-restore folder
KEEP_IF_MISSING = ["passkeys", "passwords", "recovery.json", "addresses.json", "cards.json"]
DONE = "restored.json"  # (in a restore under way: what's swapped in already, so a second try finishes, never undoes)


def create(dest: Path) -> int:
    """Write a backup to dest; returns how many files it holds."""
    import zipfile  # (here, not at launch: only backing up and restoring need it)
    root = storage.data_dir()
    dest = Path(dest)
    count = 0
    # Written beside it, and named only once it's all there: stopped part way (a full disk), it had already written
    # over the backup of the same name (made the same day), and left half a zip in its place
    partial = dest.with_name(dest.name + ".partial")
    try:
        # (strict_timestamps off: a file dated before 1980 raised ValueError, and the backup failed saying nothing)
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as archive:
            for name in INCLUDED:
                path = root / name
                files = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file()) if path.exists() else []
                for file in files:
                    archive.write(file, file.relative_to(root).as_posix())
                    count += 1
            archive.writestr("backup.json", json.dumps({"format": FORMAT, "version": 1, "created": time.time(),
                                                        "files": count}))
        partial.replace(dest)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    return count


def describe(path: Path) -> dict:
    """What's in a backup (for the confirmation), or raises ValueError if it isn't one."""
    import zipfile
    try:
        with zipfile.ZipFile(path) as archive:
            info = json.loads(archive.read("backup.json"))
            session = json.loads(archive.read("session.json")) if "session.json" in archive.namelist() else {}
            names = archive.namelist()
    except (KeyError, ValueError, zipfile.BadZipFile) as error:
        raise ValueError(f"That isn't a {brand.NAME} backup.") from error
    except (OSError, NotImplementedError, RuntimeError) as error:  # (unreadable, a compression it can't open…)
        raise ValueError(f"That backup can't be read ({error}).") from error
    if not isinstance(info, dict) or not isinstance(session, dict):
        raise ValueError(f"That isn't a {brand.NAME} backup.")
    if info.get("format") not in (FORMAT, *OLD_FORMATS):
        raise ValueError(f"That isn't a {brand.NAME} backup.")
    spaces = session.get("spaces", [])
    return {"created": info.get("created", 0), "files": info.get("files", 0),
            "spaces": [s.get("name", "") for s in spaces],
            "tabs": sum(len(s.get("pinned", [])) + len(s.get("today", [])) for s in spaces),
            **code_in(names)}


def code_in(names: list[str]) -> dict:
    """What in a backup's files runs code: {"extensions": n, "userscripts": n, "native": n}."""
    def under(top, depth):
        return {"/".join(n.split("/")[:depth]) for n in names if n.startswith(top + "/") and n.count("/") >= depth - 1
                and not n.endswith("/")}
    return {"extensions": len(under("extensions", 2)),
            "userscripts": len([n for n in under("userscripts", 2) if n.endswith(".js")]),
            "native": len([n for n in under("NativeMessagingHosts", 2) if n.endswith(".json")])}


def stage(path: Path, with_code=True):
    """Unpack a backup so the next launch restores it. Without code: not its extensions, userscripts or apps
    for extensions, and the ones you have now stay."""
    import zipfile
    describe(path)  # refuses anything that isn't a backup
    final = storage.data_dir() / PENDING
    # Made beside it, and only named as the restore once every file's out: stopped part way (a full disk, a damaged
    # file in the zip), the half that was there was swapped in at the next launch, the rest coming back empty
    pending = final.with_name(PENDING + ".partial")
    for old in (pending, final):
        if old.exists():
            shutil.rmtree(old)
    pending.mkdir()
    try:
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                top = name.split("/", 1)[0]
                target = (pending / name).resolve()
                # Only what a backup can contain, and nothing that climbs out of the folder
                if top not in INCLUDED or not target.is_relative_to(pending.resolve()) or name.endswith("/"):
                    continue
                if top in CODE and not with_code:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(name))
        if not with_code:
            (pending / KEEP_CODE).touch()
    except Exception as error:
        shutil.rmtree(pending, ignore_errors=True)
        if isinstance(error, OSError):
            raise
        raise ValueError(f"That backup is damaged ({error})") from error  # (a bad zip, a file in it that won't read)
    pending.rename(final)


def apply_pending() -> Path | None:
    """At startup, before anything is loaded: swap in a staged backup. Returns where the replaced data went."""
    root = storage.data_dir()
    pending = root / PENDING
    if not pending.is_dir():
        return None
    stamp, n = time.strftime("before-restore-%Y-%m-%d-%H%M%S"), 1
    kept = root / stamp
    while kept.exists():  # (two restores in a second, or a try that stopped part way)
        n += 1
        kept = root / f"{stamp}-{n}"
    kept.mkdir()
    keep_code = (pending / KEEP_CODE).exists()
    done_path = pending / DONE
    done = storage.read_json(done_path) or []
    # Passkeys made since the backup: their keys are in this Mac's Keychain, and only the list was the backup's, so
    # they went from it (unusable, though nothing had changed for them). The backup's list, and them after it
    passkeys_now = (storage.read_json(root / "passkeys" / "passkeys.json") or {}).get("passkeys", []) \
        if "passkeys" not in done else []
    for name in INCLUDED:
        if name in done or (keep_code and name in CODE):
            continue  # (swapped in by a try that stopped part way: moving it out now would leave nothing there)
        if name in KEEP_IF_MISSING and not (pending / name).exists():
            continue
        if (root / name).exists():
            shutil.move(str(root / name), str(kept / name))
        if (pending / name).exists():
            shutil.move(str(pending / name), str(root / name))
        if name == "passkeys" and passkeys_now:
            _merge_passkeys(root, passkeys_now)
        done.append(name)
        storage.write_json(done_path, done)
    shutil.rmtree(pending, ignore_errors=True)
    _forget_what_sync_knew(root)
    return kept


def _merge_passkeys(root, passkeys_now):
    path = root / "passkeys" / "passkeys.json"
    restored = (storage.read_json(path) or {}).get("passkeys", [])
    known = {p.get("id") for p in restored}
    newer = [p for p in passkeys_now if isinstance(p, dict) and p.get("id") not in known]
    if newer:
        path.parent.mkdir(parents=True, exist_ok=True)
        storage.write_json(path, {"version": 1, "passkeys": restored + newer}, private=True)


def _forget_what_sync_knew(root):
    """A backup's Spaces are in now, but sync still knew the ones since: missing here, they'd have been sent as
    deleted, from every Mac (ones made on other Macs too). Forgotten, the next look brings back what's only there, and
    sends what's here as it is now (sync.note_local)."""
    path = root / "sync-state.json"
    state = storage.read_json(path)
    if state:
        state["known"], state["deleted"] = {}, {}
        # What the backup had is what you went back to: claimed as this Mac's change, made now. Taken as an old copy,
        # the other Macs' current ones replaced it at once, and a restore couldn't undo a bad sync ("before-sync"
        # backups are for just that)
        from .models import FAVORITES
        session = storage.read_json(root / "session.json") or {}
        spaces = session.get("spaces") if isinstance(session, dict) else None
        state["claim"] = [f"space:{s['id']}" for s in spaces or [] if isinstance(s, dict) and isinstance(s.get("id"), str)]
        state["claim"] += [FAVORITES, "order"]  # (sync.ORDER)
        storage.write_json(path, state)

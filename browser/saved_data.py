# What you've saved, kept safe as Eclipse changes: before a new version first touches it, a copy of it is put by (the
# last three are kept, in "before-updates" beside the data; Settings' Restore opens one like any backup). Going back to
# an older Eclipse makes one too. And what an older Eclipse doesn't know in the session file it keeps and saves back,
# rather than dropping it (Unknown, in models.py).

import logging
import re
import time

from . import backup, storage

FOLDER = "before-updates"
KEEP = 3
VERSIONS = "versions.json"  # {"seen": every version that's run here, "last": the one before this}


def number(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version or ""))


def running() -> str:
    """This Eclipse's version: the app's, or, run from its source, the one it'll be."""
    from . import release_notes
    now = release_notes.app_version().split(" ")[0]
    if now[:1].isdigit():
        return now
    found = re.search(r"^# (\S+)", release_notes.NOTES, re.M)
    return found.group(1) if found else ""


def put_by(now: str | None = None):
    """At startup, before anything's loaded: a copy, if this version hasn't run on this data before, or a newer one
    was the last to. Where it is, or None. (Never the extensions themselves: big, and their store has them.)"""
    root, now = storage.data_dir(), running() if now is None else now
    if not now:
        return None
    known = storage.read_json(root / VERSIONS) or {}
    seen = [v for v in known.get("seen", []) if isinstance(v, str)]
    last = known.get("last") or ""
    if now == last:
        return None
    made = None
    if storage.session_path().exists() and (now not in seen or number(last) > number(now)):
        folder = storage.private_folder(root / FOLDER)
        made = folder / f"{time.strftime('%Y-%m-%d-%H%M%S')} before {now}.zip"
        backup.create(made, code=False)
        made.chmod(0o600)
        for old in sorted(folder.glob("*.zip"))[:-KEEP]:
            old.unlink(missing_ok=True)
    storage.write_json(root / VERSIONS, {"seen": [*seen, *([] if now in seen else [now])], "last": now})
    return made


def put_by_or_carry_on():
    """put_by, but never what stops Eclipse opening (a full disk, say)."""
    try:
        return put_by()
    except Exception:
        logging.getLogger(__name__).exception("Couldn't keep a copy before this version")
        return None

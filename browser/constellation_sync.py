# Your Constellations on your other computers, through Sync (sync.py). Only if you turn it on, on each one (Settings → General →
# Sync).
#
# Each part is an item of its own: "star:<id>" (its name, style, assignment, and the Space it's in), and "star:<id>/s/<id>" for a
# source, /q/ a quotation, /p/ a piece of code, /m/ a molecule, /r/ a
# reaction, /c/ a flashcard, /t/ a slide. So a source added on one and a quotation on another both stay.
#
# A part only makes sense with what it's in, and the merging (sync.merge) knows nothing of that:
# - A part whose Constellation isn't there, or is a kind this Eclipse doesn't know, or a quotation whose source isn't, is left
#   alone (`tidy`). Taken in and then not kept, it would look removed here, and go everywhere.
# - When a whole Constellation is deleted, only it is said to be, not each part (`forget`). So if it was changed on another computer
#   after that, it comes back whole, not as an empty one.
#   (And if it's a source or a note in it that was changed after: `keep_changed`. So does a source, with its quotations.)
# - One whose file here is damaged, or from a later Eclipse, isn't one you've deleted (`not_gone`): the others keep theirs.
# - What's back here after it was removed (Undo) is this computer's change, though the others say it's gone (`brought_back`).
#
# Texts (articles, code) are files of their own, in "texts" beside the devices' files, called by their hash: a device's file is
# read whole every few seconds, and must stay small. An item says which text it has ("hash"), and each computer which one it's got
# ("held", its own): fetched when it's there, however long after. Carried on a thread, since iCloud makes a read wait.
#
# Not sent: which folder a code project is in and where a piece was put in it (Git is for that), the star map's places, what its
# page shows, the documents attached to it (and so the pictures on slides), when it was last used, its tabs, what you've asked Claude, and your draft: two computers' paragraphs can't be merged,
# and one of them would lose what was written.

import json
import os
import re
import subprocess
import sys
import time

from . import slides
from .errand import Errand

SETTING = "sync_constellations"
KEY = "star:"
FOLDER = "texts"
LARGEST = 20_000_000  # (a text's file)
OLD = 30 * 86400  # (s: a text nothing uses any more is kept this long, for a computer that's been off)
_KEY = re.compile(r"star:([A-Za-z0-9_-]{1,64})(?:/([sqpmrct])/([A-Za-z0-9_-]{1,64}))?")
WHOLE = ("kind", "name", "style", "sign", "created", "assignment", "finished")
OWN = {"s": ("id", "offline", "held"), "q": ("id",), "p": ("id", "held", "placed"), "m": ("id",), "r": ("id",), "c": ("id",), "t": ("id",)}
LISTS = {"s": "sources", "q": "quotes", "p": "pieces", "m": "molecules", "r": "reactions", "c": "cards", "t": "slides"}


def on(settings) -> bool:
    return settings.get(SETTING) is True


def without(items: dict) -> dict:
    """(It's off here.) Neither sent nor taken; and not removed from the others either."""
    return {key: value for key, value in items.items() if not key.startswith(KEY)}


def _whole(key) -> str:
    """The key of the Constellation a part is in ("" for what isn't a part)."""
    return key.split("/", 1)[0] if key.startswith(KEY) and "/" in key else ""


def part(which, entry) -> dict:
    return {k: v for k, v in entry.items() if k not in OWN[which]}


def whole_of(one) -> dict:
    """What it is. (How its slides look goes only with a presentation: the others would all seem changed.)"""
    return {k: one[k] for k in (*WHOLE, *(("look", "face") if one["kind"] == "talk" else ()))}


def items_of(one, space="") -> dict:
    key = KEY + one["id"]
    out = {key: {**whole_of(one), "space": space}}
    for which, name in LISTS.items():
        out.update({f"{key}/{which}/{entry['id']}": part(which, entry) for entry in one[name]})
    return out


def snapshot(feature) -> dict:
    out = {}
    for one in feature.store.all():
        _marked(feature.store, one)
        room = feature.window.store.room(one["id"])
        out.update(items_of(one, room.home.id if room is not None else ""))
    return out


def _marked(store, one):
    """What was kept before texts had hashes gets them, once."""
    from . import storage
    from .constellations import hash_of
    found = False
    for entry in [*(s for s in one["sources"] if s["offline"]), *one["pieces"]]:
        if not entry["hash"] and isinstance(content := storage.read_json(store.text_file(one, entry)), dict):
            entry["hash"] = entry["held"] = hash_of(content)
            found = True
    if found:
        store.save(one, used=False)


def clean_item(key, data) -> dict | None:
    """One from another computer's file, or None if it makes no sense here."""
    from .constellations import KINDS, _card, _checked, _molecule, _piece, _quote, _reaction, _source
    found = _KEY.fullmatch(key)
    if found is None or not isinstance(data, dict):
        return None
    if found[2] is None:
        if data.get("kind") not in KINDS:
            return None  # (a later Eclipse's: read as a paper, it'd be made one)
        space = data.get("space")
        return {**whole_of(_checked(data, found[1])), "space": space[:64] if isinstance(space, str) else ""}
    made = {"s": _source, "q": _quote, "p": _piece, "m": _molecule, "r": _reaction, "c": _card, "t": slides.checked}[found[2]]({**data, "id": found[3]})
    return part(found[2], made) if made is not None else None


def tidy(remotes, state, mine) -> list[dict]:
    """The others' files without the parts that would have nothing to be in here."""
    latest = {}  # {a Constellation's key: (when, whether it's there)}

    def say(key, when, there):
        if key.startswith(KEY) and "/" not in key and (key not in latest or when > latest[key][0]):
            latest[key] = when, there
    for key, known in state["known"].items():
        # (known, and not here: you've just deleted it, and that's about to be said)
        say(key, *((known.get("modified", 0), True) if key in mine or "/" in key else (time.time(), False)))
    for key, when in state["deleted"].items():
        say(key, float("inf") if key in mine else when, key in mine)  # (back again, and about to be said)
    for remote in remotes:
        for key, item in remote["items"].items():
            say(key, item["modified"], True)
        for key, when in remote["deleted"].items():
            say(key, when, False)

    def fits(key, item, items):
        whole = _whole(key)
        return not whole or (whole in items and latest[whole][1] and
                             ("/q/" not in key or f"{whole}/s/{item['data']['source']}" in items))
    return [{**r, "items": {k: i for k, i in r["items"].items() if fits(k, i, r["items"])}} for r in remotes]


def forget(state, mine):
    """The parts of a Constellation that's gone go with it, without a word."""
    for key in [k for k in state["known"] if _whole(k) and _whole(k) not in mine]:
        del state["known"][key]


def not_gone(state, store):
    """One that couldn't be read isn't one that was removed: it's as if it had never been here, so the others' comes."""
    store.all()
    gone = {KEY + its_id for its_id in store.lost | store.later}
    for key in [k for k in state["known"] if (_whole(k) or k) in gone]:
        del state["known"][key]


def readable(remotes, store) -> list[dict]:
    """The others' files without what this Eclipse has a later one's file of: it'd be written over with half of it."""
    store.all()
    kept = {KEY + its_id for its_id in store.later}
    return [{**r, "items": {k: i for k, i in r["items"].items() if (_whole(k) or k) not in kept}} for r in remotes] if kept else remotes


def keep_changed(state, remotes, mine, now) -> bool:
    """What was removed on another computer, before what you've changed in it here: it stays, and all that went with it. Each
    is this computer's change then. True if there was any."""
    known, gone, found = state["known"], {}, False
    for remote in remotes:
        for key, when in remote["deleted"].items():
            if key.startswith(KEY) and key in known and when > known[key]["modified"]:
                gone[key] = max(when, gone.get(key, 0))
    for key, when in sorted(gone.items(), key=lambda g: ("/" in g[0], "/q/" in g[0])):  # (what others are in, first)
        if "/" not in key:
            parts = [k for k in known if _whole(k) == key]
            stays = any(known[k]["modified"] > when for k in parts)
            back = [key, *parts] if stays else []
        elif "/s/" in key:
            # (a passage you've quoted from it since, or a word changed in one: it's wanted, with all its quotations)
            quoted = [k for k in known if k.startswith(f"{_whole(key)}/q/") and mine.get(k, {}).get("source") == key.rsplit("/", 1)[1]]
            back = [key, *quoted] if any(known[k]["modified"] > when for k in quoted) else []
        elif "/q/" in key:
            # (its source, changed here since it was removed there, with this in it: both at one look, so at one time)
            source = f"{_whole(key)}/s/{mine.get(key, {}).get('source')}"
            there = max((r["deleted"].get(source, 0) for r in remotes), default=0)
            back = [key] if source in known and known[source]["modified"] > there > 0 and abs(there - when) < 1 else []
        else:
            back = []
        for k in back:
            known[k] = {**known[k], "modified": max(now, when + 0.001, known[k]["modified"])}
            found = True
    return found


def brought_back(state, mine) -> set:
    return {key for key in mine if key.startswith(KEY) and key in state["deleted"]}


def take_in(feature, plan):
    """`plan`: as sync.merge has it."""
    from .constellations import _checked
    store, tabs = feature.store, feature.window.store
    came, touched = [], {}
    parts = sorted(((found, data) for key, data in plan["apply"].items() if (found := _KEY.fullmatch(key))),
                   key=lambda p: " spqmrct".index(p[0][2] or " "))  # (what others are in, first)
    for key in plan["delete"]:
        found = _KEY.fullmatch(key)
        if found and found[2] is None and (one := store.get(found[1])) is not None:
            feature.delete(one, " on your other computer")
    for found, data in parts:
        one = store.get(found[1])
        if found[2] is None:
            space, whole = tabs.space(data["space"]), {k: data[k] for k in (*WHOLE, "look", "face") if k in data}
            if one is None:
                # (never the one you used last: that's where what you add here goes)
                used = min([data["created"] or time.time(), *(c["used"] - 1 for c in store.all())])
                one = store.take(_checked({**whole, "used": used}, found[1]))
                came.append(one)
                if tabs.room(one["id"]) is None:
                    tabs.add_room(one["id"], one["name"], space or tabs.outer_space)
            else:
                one.update(whole)
                room = tabs.room(one["id"])
                if space is not None and room is not None and room.home is not space:
                    feature.move(room, space)
        elif one is not None:
            entries = one[LISTS[found[2]]]
            old = next((e for e in entries if e["id"] == found[3]), None)
            if old is not None:
                old.update(data)  # (the same one: what's on screen has hold of it)
            elif found[2] != "q" or store.source(one, data["source"]) is not None:
                own = {"s": {"offline": False, "held": ""}, "p": {"held": "", "placed": {}}, "q": {}, "m": {}, "r": {}, "c": {}, "t": {}}[found[2]]
                entries.append({"id": found[3], **data, **own})
                entries.sort(key=lambda e: e["added"], reverse=found[2] in ("m", "r"))  # (molecules and reactions: the newest first)
        if one is not None:
            touched[one["id"]] = one
    for key in plan["delete"]:
        found = _KEY.fullmatch(key)
        if found and found[2] and (one := store.get(found[1])) is not None:
            name = LISTS[found[2]]
            one[name] = [e for e in one[name] if e["id"] != found[3]]
            if found[2] == "s":
                one["quotes"] = [q for q in one["quotes"] if q["source"] != found[3]]
            touched[one["id"]] = one
    for one in touched.values():
        store.save(one, used=False)
    if came:
        feature.window.toast(f"“{came[0]['name']}” came from your other computer" if len(came) == 1 else
                             f"{len(came)} Constellations came from your other computer", lambda: feature.open(came[0]), "Show")


# --- Their texts ------------------------------------------------------------------------------------------------

def clean_text(content, which) -> dict | None:
    from .constellations import MAX_HTML
    if not isinstance(content, dict):
        return None
    if which == "p":
        return {"code": content["code"]} if isinstance(content.get("code"), str) else None
    good = isinstance(content.get("html"), str) and 0 < len(content["html"]) <= MAX_HTML
    return {k: v for k, v in content.items() if isinstance(v, (str, int, float))} if good else None


def carry(folder, put, want, used, now) -> dict:
    """On a thread: `put` [(a text's file here, its hash)] up, and `want` {hashes} down ({hash: what's in it}), those that are there.
    Then what nobody uses goes, once it's old (`used`: every hash that somebody does. One whose list couldn't be read just now
    puts its texts up again)."""
    from .constellations import canonical, hash_of
    folder.mkdir(parents=True, exist_ok=True)
    there = set(os.listdir(folder))
    for path, name in put:
        if f"{name}.json" in there or f".{name}.json.icloud" in there:
            continue
        try:
            content = json.loads(path.read_text(encoding="utf-8"))
            if hash_of(content) != name:
                continue  # (changed since: the next look has it)
            temporary = folder / f"{name}.{os.getpid()}.writing"
            temporary.write_bytes(canonical(content))
            os.replace(temporary, folder / f"{name}.json")
        except (OSError, ValueError, RecursionError):
            continue
    got = {}
    for name in want:
        path, placeholder = folder / f"{name}.json", f".{name}.json.icloud"
        if placeholder in there and sys.platform == "darwin" and os.path.exists("/usr/bin/brctl"):
            subprocess.Popen(["/usr/bin/brctl", "download", str(folder / placeholder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if path.name not in there:
            continue
        try:
            content = json.loads(path.read_bytes()) if path.stat().st_size <= LARGEST else None
            if content is not None and hash_of(content) == name:
                got[name] = content
        except (OSError, ValueError, RecursionError):
            continue
    for name in there if used is not None else ():
        stem = name.removesuffix(".json")
        try:
            if re.fullmatch(r"[0-9a-f]{64}\.json", name) and stem not in used and now - (folder / name).stat().st_mtime > OLD:
                (folder / name).unlink()
        except OSError:
            continue
    return got


class Texts:
    def __init__(self, window):
        self.window, self.errand, self.busy = window, Errand(window), False

    def look(self, store, folder, remotes):
        """What's to go up and come down, after each look at the items. `remotes`: the others' files as they came (what this
        Eclipse can't use still has its texts); None if not every one could be read, when nothing's cleared away."""
        put, want = [], set()
        for one in store.all():
            for entry in one["sources"] + one["pieces"]:
                if entry["hash"]:
                    if entry["held"] == entry["hash"]:
                        put.append((store.text_file(one, entry), entry["hash"]))
                    else:
                        want.add(entry["hash"])
        used = None if remotes is None else {name for _path, name in put} | want | {name for r in remotes for item in r["items"].values()
                                                                                   if isinstance(item["data"], dict) and (name := item["data"].get("hash"))}
        if self.busy or not (put or want):
            return
        self.busy = True

        def done(got):
            self.busy = False
            self._take(store, got)

        def failed(_why):
            self.busy = False  # (tried again at the next look)
        self.errand.run(lambda: carry(folder / FOLDER, put, want, used, time.time()), done, failed)

    @staticmethod
    def _take(store, got):
        for one in store.all() if got else []:
            changed = False
            for which in ("s", "p"):
                for entry in one[LISTS[which]]:
                    if entry["hash"] in got and entry["held"] != entry["hash"]:
                        content = clean_text(got[entry["hash"]], which)
                        if content is None:
                            continue
                        wanted = entry["hash"]
                        store.write_text(one, entry, content)
                        entry["hash"] = entry["held"] = wanted  # (however little of it was kept)
                        if which == "s":
                            entry["offline"] = True
                        changed = True
            if changed:
                store.save(one, used=False)

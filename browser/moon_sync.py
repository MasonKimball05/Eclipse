# Your Moons on your other computers, through Sync (sync.py): each Moon is an item, "moon:<its id>". Only if you turn it
# on, on each one (Settings → General → Sync).
#
# What goes is what a Moon is: what's in it, its name, its Space and group, and what you want to be told of. Not where it
# is, how wide, whether it's hidden, or the numbers it remembers: those are each computer's. And not what its page says
# of itself as it goes (LOCAL): sent, two computers would send it back and forth for ever.
#
# One that comes from another computer is on the start page, hidden, so a dozen don't open over what you're doing. A piece
# of a page you're signed in to needs you to be signed in there too, and in a profile this computer hasn't, it's the usual
# one's page. Moons that are a computer's own stay on it: your downloads, your next event, timers and those a script
# writes; and GitHub checks, which run a program (gh) here.

SETTING = "sync_moons"
KEY = "moon:"
SYNCED = ("page", "note", "clock", "weather", "status", "eclipse", "countdown")
SHARED = ("title", "name", "given", "space", "group", "alert", "rule", "track")
LOCAL = {"page": ("size", "frames", "media", "moves"), "eclipse": ("told",), "countdown": ("told",)}


def on(settings) -> bool:
    return settings.get(SETTING) is True


def item(moon) -> dict:
    """What's sent of it. (`moon`: a cleaned record.)"""
    rule = moon["rule"] and {k: v for k, v in moon["rule"].items() if k != "met"}
    track = moon["track"] and {k: v for k, v in moon["track"].items() if k != "met"}
    return {"kind": moon["kind"], **{key: moon[key] for key in SHARED}, "rule": rule, "track": track,
            "what": {k: v for k, v in moon["what"].items() if k not in LOCAL.get(moon["kind"], ())}}


def clean_item(key, data) -> dict | None:
    """One from another computer's file, or None: also one of a kind this Eclipse doesn't know. (Taken in and then not
    kept, it would look removed here, and go everywhere.)"""
    from .moons import clean_moon
    if not isinstance(data, dict) or data.get("kind") not in SYNCED or not 1 <= len(key) - len(KEY) <= 40:
        return None
    moon = clean_moon({**data, "id": key.removeprefix(KEY)})
    return item(moon) if moon is not None else None


def snapshot(settings) -> dict:
    from .moons import SETTING as MOONS, clean_moon
    kept = settings.get(MOONS)
    moons = [clean_moon(m) for m in kept if isinstance(m, dict) and isinstance(m.get("id"), str)] \
        if isinstance(kept, list) else []
    return {KEY + m["id"]: item(m) for m in moons if m is not None and m["kind"] in SYNCED}


def without(items: dict) -> dict:
    """(It's off here.) Neither sent nor taken; and not removed from the others either."""
    return {key: value for key, value in items.items() if not key.startswith(KEY)}


def take_in(moons, plan):
    """`plan`: as sync.merge has it."""
    from .moons import clean_moon
    came = []
    for key in plan["delete"]:
        if key.startswith(KEY):
            moons.remove(key.removeprefix(KEY))
    for key, data in plan["apply"].items():
        if not key.startswith(KEY):
            continue
        moon_id = key.removeprefix(KEY)
        old = next((m for m in moons.kept if m["id"] == moon_id), None)
        # (as many as there are: one left out for want of room would look removed)
        new = clean_moon({**(old or {"away": True}), **data, "id": moon_id,
                          "what": {**(old["what"] if old is not None and old["kind"] == data["kind"] else {}), **data["what"]}})
        if new is None:
            continue
        if old is None:
            moons.kept.append(new)
            came.append(new)
        else:
            _change(moons, old, new)
    moons.space_settled()
    moons.save()
    moons.tell_start_page()
    if came:
        what = "A Moon" if len(came) == 1 else f"{len(came)} Moons"
        ids = {m["id"] for m in came}
        moons.window.toast(f"{what} came from your other computer", lambda: moons._hide(
            [m for m in moons.kept if m["id"] in ids and m["away"]], False), "Show")


def _change(moons, moon, new):
    """`moon`, as it's become on another computer."""
    for key in ("rule", "track"):  # (whether it's met is each one's own)
        if moon[key] and new[key] and {**moon[key], "met": None} == {**new[key], "met": None}:
            new[key]["met"] = moon[key]["met"]
    if (moon["track"] and {**moon["track"], "met": None}) != (new["track"] and {**new["track"], "met": None}):
        moons.numbers.forget(moon["id"])
        moons.numbers.held[moon["id"]] = None  # (another number's, or none's)
    remade = any(moon[key] != new[key] for key in ("kind", "what", "alert", "rule", "track"))
    if moon["what"] != new["what"]:
        moons.alerts.forget(moon["id"])
    what = moon["what"]
    if (pad := getattr(moons.kind_of(moon["id"]), "finish", None)) is not None:
        pad()  # (a note being written in: what came is later)
    what.clear()
    what.update(new["what"])
    moon.update({**new, "what": what})
    made = moons.windows.get(moon["id"])
    live = moons._live.get(moon["id"])
    if made is not None and remade:
        del moons.windows[moon["id"]]
        moons._let_go(made)
        moons._show(moon)
    elif made is not None:
        moons.named(moon)
    if live is not None:
        live.set_name(moon["name"])
        live.words = what.get("text", live.words)
        if live.going:
            live.stop()
            live.start()
        live.show_face()

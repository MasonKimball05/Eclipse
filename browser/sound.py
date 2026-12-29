# What's saved, made sound before it's used: a tab whose address isn't words, a width that's a list. One wrong value anywhere
# in the session file stopped Eclipse opening, that time and every time after. Only the damaged piece goes; the rest is as it
# was. No Qt.

NUMBER, SWITCH = (int, float), (bool, int)
MAY_BE_NONE = frozenset({"id", "home_url", "custom_title", "last_active", "live", "color", "icon", "active_tab_id", "theme", "start_view", "home",
                         "front"})  # (as they're saved with nothing in them)
TAB = {"id": str, "url": str, "title": str, "home_url": str, "custom_title": str, "last_active": NUMBER}
FOLDER = {"id": str, "name": str, "live": dict, "color": str, "icon": str, "children": list}
SPACE = {"id": str, "name": str, "color": str, "icon": str, "emoji": str, "active_tab_id": str, "profile": str, "theme": dict,
         "pinned": list, "today": list}
ROOM = {"id": str, "name": str, "home": str, "front": str, "active_tab_id": str, "pinned": list, "today": list}
WORDS = "words"  # (a list of them)
SETTINGS = {  # (the ones a launch can't do without; the rest are looked at where they're used)
    "archive_after_hours": NUMBER, "sidebar_width": NUMBER, "page_chat_width": NUMBER, "whats_new_seen": NUMBER, "extensions_checked_at": NUMBER,
    "sidebar_visible": SWITCH, "media_waits_for_click": SWITCH, "pdfs_in_tabs": SWITCH, "adblock_enabled": SWITCH,
    "claude_enabled": SWITCH, "spell_check_language": str, "web_panel": dict, "my_apps": dict, "site_permissions": dict, "space_rules": dict,
    "dev_servers": dict, "umbra_workspaces": dict,
    "adblock_allowed_sites": WORDS, "page_index_skip": WORDS, "page_index_unskipped": WORDS, "pinned_extensions": WORDS}


def session(data) -> tuple[dict, bool]:
    """(the session, whether all of it was sound)."""
    lost = []
    if not isinstance(data, dict):
        return {}, False
    out = dict(data)

    def fields(entry, kinds):
        kept = dict(entry)
        for key, kind in kinds.items():
            none = kept.get(key) is None and key in MAY_BE_NONE and not (kinds is SPACE and key in ("color", "icon"))  # (a folder's may be)
            if key in kept and not (isinstance(kept[key], kind) or none):
                lost.append(key)
                del kept[key]
        return kept

    def dicts(some, make):
        good = [x for x in map(make, some if isinstance(some, list) else []) if x is not None]
        if not isinstance(some, list) or len(good) != len(some):
            lost.append("entries")
        return good

    def node(entry):
        if not isinstance(entry, dict):
            return None
        if entry.get("type") == "folder":
            kept = fields(entry, FOLDER)
            if isinstance(live := kept.get("live"), dict) and not isinstance(live.get("seen", []), list):
                lost.append("seen")
                kept["live"] = {**live, "seen": []}
            return {**kept, "children": dicts(kept.get("children", []), node)}
        kept = fields(entry, TAB)
        return kept if "url" in kept else None

    def space(kinds):
        def make(entry):
            if not isinstance(entry, dict):
                return None
            kept = fields(entry, kinds)
            return {**kept, **{key: dicts(kept[key], node) for key in ("pinned", "today") if key in kept}}
        return make

    def entry(found):
        good = isinstance(found, dict) and isinstance(found.get("url"), str) and isinstance(found.get("title", ""), (str, type(None)))
        return found if good and all(isinstance(found.get(key, 0), NUMBER) for key in ("ts", "archived_at", "visits")) else None

    for key, make in (("spaces", space(SPACE)), ("rooms", space(ROOM)), ("favorites", node), ("archive", entry), ("history", entry)):
        if out.get(key) is not None:
            out[key] = dicts(out[key], make)
        elif key in out:
            del out[key]
    if "splits" in out:
        out["splits"] = dicts(out["splits"], lambda s: s if isinstance(s, list) and all(isinstance(i, str) for i in s) else None)
    for key, kind in (("window_geometry", (str, type(None))), ("active_space_id", str), ("settings", dict)):
        if key in out and not isinstance(out[key], kind):
            lost.append(key)
            del out[key]
    out["settings"] = settings(out.get("settings", {}), lost)
    return out, not lost


def settings(given, lost=None) -> dict:
    out = dict(given)
    for key, kind in SETTINGS.items():
        if key not in out or out[key] is None and key == "archive_after_hours":
            continue
        if kind is WORDS:
            some = out[key]
            good = [w for w in some if isinstance(w, str)] if isinstance(some, list) else None
            if good is not None and good == some:
                continue
            if good is None:
                del out[key]
            else:
                out[key] = good
        elif isinstance(out[key], kind):
            continue
        else:
            del out[key]
        if lost is not None:
            lost.append(key)
    return out

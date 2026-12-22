# What Eclipse remembers about a site's Little windows (little.py): the size you gave one, and whether links to it from
# other apps open as a tab instead. By the site's address as zoom.py has it ("github.com"), in the settings.
#
# A link is judged by the address it was sent with: one that goes through a redirector (t.co, a mail's click tracker)
# is the redirector's as it opens, whatever site it ends up on.

from .zoom import zoom_key as site_key

SETTING = "little_sites"  # {site: {"size": [width, height], "tab": True}}, the last changed last
MOST = 200  # (sites with a size; the longest unchanged goes first. One you chose tabs for is never dropped)


def _all(settings: dict) -> dict:
    kept = settings.get(SETTING)
    return kept if isinstance(kept, dict) else {}


def _entry(settings: dict, url) -> dict:
    entry = _all(settings).get(site_key(url))
    return entry if isinstance(entry, dict) else {}


def size_for(settings: dict, url) -> tuple[int, int] | None:
    size = _entry(settings, url).get("size")
    if isinstance(size, list) and len(size) == 2 and all(isinstance(n, int) and n > 0 for n in size):
        return size[0], size[1]
    return None


def opens_as_tab(settings: dict, url) -> bool:
    return _entry(settings, url).get("tab") is True


def _change(settings: dict, url, key: str, value):
    site = site_key(url)
    if not site:
        return
    sites = settings[SETTING] = dict(_all(settings))
    old = sites.pop(site, None)
    entry = dict(old) if isinstance(old, dict) else {}
    entry.pop(key, None)
    if value is not None:
        entry[key] = value
    if entry:
        sites[site] = entry
    sized = [s for s, e in sites.items() if isinstance(e, dict) and "size" in e]
    for old_site in sized[:max(len(sized) - MOST, 0)]:
        sites[old_site] = {k: v for k, v in sites[old_site].items() if k != "size"}
        if not sites[old_site]:
            del sites[old_site]
    if not sites:
        settings.pop(SETTING)


def remember_size(settings: dict, url, width: int, height: int):
    _change(settings, url, "size", [width, height])


def set_opens_as_tab(settings: dict, url, on: bool):
    _change(settings, url, "tab", True if on else None)

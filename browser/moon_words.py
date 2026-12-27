# Whether what a Moon says has changed (moon_alerts.py): its words, but for dates, times and "3 minutes ago".

import re

from .page_watch import CLOCK as _CLOCK, NOISE

_TIMELY = ("at by from until till to since on updated posted published time am pm a p gmt utc est edt cst cdt mst mdt pst pdt bst ist cet cest jst uhr h hrs local "
           "in ends left remaining starts closes opens last next today tonight now mon tue wed thu fri sat sun monday tuesday wednesday thursday friday saturday sunday").split()


def _is_score(m) -> bool:
    """"Lakers 98:95 Celtics" or "24:26" is a score: no time of day, or a name right at each side of it."""
    found = re.fullmatch(r"(\d{1,2}):(\d{2})\s*", m[0])
    if found is None:
        return False  # (it has seconds, or am or pm)
    text = m.string
    sides = re.search(r"([^\W\d_]+)[^\S\n]*$", text[:m.start()]), re.match(r"[^\S\n]*([^\W\d_]+)", text[m.start() + len(m[0].rstrip()):])
    if any(s is not None and s[1].casefold() in _TIMELY for s in sides):
        return False
    if int(found[1]) > 23 or int(found[2]) > 59:
        return True
    # (clocks of a few cities are at the same minute: "London 14:32 Paris 15:32")
    return all(sides) and not any(o.start() != m.start() and re.match(rf"\d{{1,2}}:{found[2]}(?!\d)", o[0]) for o in _CLOCK.finditer(text))


def timeless(text, put) -> str:
    """Without its dates, times and "3 minutes ago". `put`: what each becomes. (Not the last of the patterns, counts of views, stars
    and points: here they're what you'd want told.)"""
    for pattern in NOISE[:-1]:
        text = pattern.sub((lambda m: m[0] if _is_score(m) else put(m)) if pattern is _CLOCK else put, text)
    return text


def _bare(text) -> str:
    return " ".join(timeless(text, lambda _m: " ").split())


def differs(before: str, after: str) -> bool:
    was, now = _bare(before), _bare(after)
    if not any(c.isalnum() for c in was + now):  # (a date or a time is all there is)
        return before.split() != after.split()
    return was != now

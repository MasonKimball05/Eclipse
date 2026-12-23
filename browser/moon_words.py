# Whether what a Moon says has changed (moon_alerts.py): its words, but for dates, times and "3 minutes ago".

from .page_watch import NOISE


def _bare(text) -> str:
    for pattern in NOISE[:-1]:  # (not the last, counts of views, stars and points: here they're what you'd want told)
        text = pattern.sub(" ", text)
    return " ".join(text.split())


def differs(before: str, after: str) -> bool:
    was, now = _bare(before), _bare(after)
    if not any(c.isalnum() for c in was + now):  # (a date or a time is all there is)
        return before.split() != after.split()
    return was != now

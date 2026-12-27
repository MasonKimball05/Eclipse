# What an assignment asks for, read from its own words when they're pasted in: how many sources, how many of them from
# journals or books, which citation style, and the day it's due. Only what it plainly says: what isn't found is left as it
# was, and the page shows what was found, to be put right. Nothing's sent anywhere.

import datetime
import re

from .citations import STYLES
from .days import day_in

_SMALL = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
          "sixteen", "seventeen", "eighteen", "nineteen", "twenty")
_N = rf"\b(\d{{1,2}}|{'|'.join(sorted(_SMALL, key=len, reverse=True))})(?:\s*(?:-|–|to|or)\s*(?:\d{{1,2}}|{'|'.join(_SMALL)}))?(?:\s*\(\d{{1,2}}\))?\+?"
_KIND = r"(?:[a-z][a-z-]*,?\s+(?:and\s+|or\s+)?){0,4}?"  # ("credible, scholarly": up to four words between)
_JOURNAL = r"(?:journals?\b|journal\s+articles?|peer[- ]reviewed|scholarly\s+articles?)"
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DAY = rf"({_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?\b(?:,?\s+\d{{4}}\b)?|\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}(?:,?\s+\d{{4}}\b)?|\d{{4}}-\d{{1,2}}-\d{{1,2}}|\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?)"
_OTHERS = {"chicago": "Chicago", "turabian": "Turabian", "harvard": "Harvard", "ieee": "IEEE", "vancouver": "Vancouver"}


def _count(said) -> int:
    return int(said) if said.isdecimal() else _SMALL.index(said) + 1


def _most(pattern, text) -> int:
    return max((_count(m[1]) for m in re.finditer(pattern, text)), default=0)


def read(text, today=None) -> dict:
    """{"style", "sources", "journal", "book", "due", "access"}: only those it says; and "other", a style Eclipse doesn't write."""
    today = today or datetime.date.today()
    said, found = " ".join(text.split()), {}
    low = said.lower()
    styles = {s for s, name in STYLES.items() if re.search(rf"\b{name}\b", said)}
    others = [name for word, name in _OTHERS.items() if re.search(rf"\b{word}(?:[- ](?:style|format|manual|citations?|referencing))", low)]
    if len(styles) == 1 and not others:
        found["style"] = styles.pop()
    elif others and not styles:
        found["other"] = others[0]
    counts = {"sources": _most(rf"{_N}\s+{_KIND}(?:sources?|references)\b", low),
              "journal": max(_most(rf"{_N}\s+{_KIND}{_JOURNAL}", low), _most(rf"{_N}\s+of\s+(?:which|them|these|those|your sources)\b[^.;]{{0,40}}?{_JOURNAL}", low)),
              "book": _most(rf"{_N}\s+(?:[a-z-]+\s+)?books?\b", low)}
    if counts["sources"]:  # (more journals than sources in all: it says something else)
        counts = {k: n for k, n in counts.items() if n <= counts["sources"]}
    found.update({k: n for k, n in counts.items() if n})
    for m in re.finditer(rf"\b(?:due|deadline|submit(?:ted)?|turn(?:ed)? in|hand(?:ed)? in)\b[^.;!?]{{0,50}}?\b{_DAY}", low.replace("sept.", "sept")):
        if (day := day_in(m[1], today)) and day >= today.isoformat():
            found["due"] = day
            break
    if re.search(r"\b(?:access dates?|dates? (?:of access|accessed|you accessed|retrieved))\b", low) and not re.search(r"\b(?:no|without|omit)\b[^.]{0,20}access", low):
        found["access"] = True
    return found


def said(found, today=None) -> str:
    """"APA · 8 sources · 3 from journals · due Jan 15"."""
    from .days import day_words
    many = lambda n, word: f"{n} {word}{'' if n == 1 else 's'}"  # noqa: E731
    return " · ".join(filter(None, [
        STYLES[found["style"]] + " citations" if "style" in found else "", many(found["sources"], "source") if "sources" in found else "",
        f"{found['journal']} from journals" if "journal" in found else "", many(found["book"], "book") if "book" in found else "",
        f"due {day_words(found['due'], today or datetime.date.today())}" if "due" in found else "", "the date you opened each page" if "access" in found else ""]))

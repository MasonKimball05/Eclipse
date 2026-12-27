# Flashcards in a Constellation: when each is gone over next, and reading the ones Claude writes. No Qt.
#
# Each card is in a box. Got it: the next box, and longer till you see it again. Not yet: back to the first, and it comes round
# again today. (Leitner's way, from 1972: simple enough to say in a line.)

import datetime
import re

from .days import date_of

WAITS = (0, 1, 3, 7, 16, 35, 80)  # (days till one in each box is due again)
MOST, LONGEST = 1000, 2000
MAKE = 12  # (how many are asked for at a time)


def due(card, today=None) -> bool:
    when = date_of(card["due"])
    return when is None or when <= (today or datetime.date.today())


def to_study(cards, today=None) -> list[dict]:
    """Those due, the ones known least first."""
    return sorted((c for c in cards if due(c, today)), key=lambda c: (c["box"], c["due"], c["added"]))


def gone_over(card, knew, today=None):
    today = today or datetime.date.today()
    card["box"] = min(card["box"] + 1, len(WAITS) - 1) if knew else 0
    card["due"] = (today + datetime.timedelta(days=WAITS[card["box"]])).isoformat()


def next_day(cards) -> str:
    """When the next is due, if none is now."""
    return min((c["due"] for c in cards if c["due"]), default="")


ASK = (f"Write up to {MAKE} flashcards for studying these sources. Each asks one thing that matters, answered in a sentence or less, from the sources "
       "alone. Give nothing but the cards, each as three lines with a blank line after it:\n"
       "Q: the question\nA: the answer\nFrom: \"the words in the source that say so, exactly\" [@1]")
_CARD = re.compile(r"(?ms)^\W*Q\W*?:\W*?[ \t]*(?P<front>.+?)\s*^\W*A\W*?:\W*?[ \t]*(?P<back>.+?)\s*^\W*From\W*?:\s*[\"“](?P<words>.+?)[\"”]\s*[\[(](?P<tag>@\d+)")


def read(answer, tags, text_of) -> tuple[list[dict], int]:
    """(the cards in what Claude wrote, how many were left out: their words aren't in the source they name, or in any)."""
    out, left = [], 0
    for found in _CARD.finditer(answer):
        named = [tags[found["tag"]]] if found["tag"] in tags else []
        for source in [*named, *(s for s in tags.values() if s not in named)]:
            text = text_of(source)
            if text is not None and (exact := text.find(found["words"])):
                clean = lambda said: re.sub(r"\*\*|__|`", "", " ".join(said.split())).strip()[:LONGEST]  # noqa: E731
                out.append({"front": clean(found["front"]), "back": clean(found["back"]), "source": source, "words": exact[:LONGEST]})
                break
        else:
            left += 1
    return out, left

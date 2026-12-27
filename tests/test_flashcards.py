# When a flashcard comes round again, and reading the ones Claude writes (browser/flashcards.py).

import datetime

from browser import flashcards as cards
from browser.constellation_helper import Text

DAY = datetime.date(2026, 12, 26)
new = lambda **more: {"box": 0, "due": "", "added": 1.0, **more}  # noqa: E731


def test_the_better_you_know_it_the_longer_it_waits():
    card, waited = new(), []
    day = DAY
    for _ in range(8):
        assert cards.due(card, day)
        cards.gone_over(card, True, day)
        after = datetime.date.fromisoformat(card["due"])
        waited.append((after - day).days)
        day = after
    assert waited == [1, 3, 7, 16, 35, 80, 80, 80]
    cards.gone_over(card, False, day)
    assert card["box"] == 0 and cards.due(card, day)


def test_whats_due():
    known, today, later = new(box=3, due="2026-12-20"), new(), new(box=1, due="2026-12-27")
    assert cards.to_study([known, later, today], DAY) == [today, known]
    assert cards.next_day([later]) == "2026-12-27" and cards.next_day([today]) == ""


def test_claudes_cards_are_only_kept_with_words_that_are_there():
    texts = {"s1": Text("Enzymes lower the activation energy of a reaction. They are not used up."), "s2": Text("Bees dance.")}
    answer = """Here you go:

**Q:** What do enzymes do to activation energy?
**A:** They lower it.
From: "Enzymes lower the activation energy" [@1]

Q: Are enzymes used up?
A: No.
From: “they are not used up” [@2]

Q: Do bees sing?
A: Yes.
From: "Bees sing every day" [@2]
"""
    made, left = cards.read(answer, {"@1": "s1", "@2": "s2"}, texts.get)
    assert left == 1
    assert [(c["front"], c["back"], c["source"]) for c in made] == [
        ("What do enzymes do to activation energy?", "They lower it.", "s1"), ("Are enzymes used up?", "No.", "s1")]
    assert made[1]["words"] == "They are not used up"
    assert cards.read("I can't do that.", {"@1": "s1"}, texts.get) == ([], 0)

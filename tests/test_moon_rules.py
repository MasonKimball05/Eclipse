"""What counts, for a Moon that tells you when it changes: words, and the right number of all there are in a piece."""
import json

import pytest

from browser import moon_rules as rules
from browser.moon_rules import clean, limit, look, numbered, numbers, worded


def made(when, typed, text, pick=0):
    wanted, ones = rules.choices(when, typed, text)
    return numbered(when, wanted, ones[pick], text)


@pytest.mark.parametrize("text, found", [
    ("$1,299.99", [(1299.99, "$")]), ("$ 199", [(199, "$")]), ("1.299,00 €", [(1299, "€")]), ("1.299 €", [(1299, "€")]),
    ("199,95 €", [(199.95, "€")]), ("1\u202f299 €", [(1299, "€")]), ("$3.999", [(3.999, "$")]), ("4.125%", [(4.125, "%")]),
    ("₹1,23,456", [(123456, "₹")]), ("USD 45", [(45, "USD")]), ("-3°", [(-3, "°")]), ("-$5.20", [(-5.2, "$")]),
    ("1.2M views of 3K", [(1.2e6, ""), (3000, "")]), ("2-1", [(2, ""), (1, "")]), ("2 – 1", [(2, ""), (1, "")]),
    ("$199.00$199.00", [(199, "$"), (199, "$")]), ("5 left $199", [(5, ""), (199, "$")]),
    ("Dec 22, 2026 at 10:41, 3 minutes ago: 7", [(7, "")]), ("iPhone15 M4", []), ("None", []), ("", []),
])
def test_numbers(text, found):
    assert [(n.value, n.unit) for n in numbers(text)] == found


def test_a_price_and_the_sale_beside_it():
    rule = made("below", "200", "Lamp\n$250\n4.5 stars\nShipping $5")
    assert rule["unit"] == "$" and rule["met"] is False and rules.about(rule) == "goes below $200"
    for text, met in (("$250\nSave $51 today", False), ("$250 or $20.84/mo", False), ("$250\n$51 off", False),
                      ("Was $250 Save 20%", False), ("$200", False), ("4.5 stars", None), ("", None),
                      ("Was $250\n$199\nSave $51 (20%)", True), ("$199.99", True)):
        assert look(rule, text)[0] is met, text
    assert look(rule, "$250 $199 · Save $51")[1] == "Now $199, below $200"
    # What was below it already isn't what you're waiting for
    rule = made("below", "$200", "Lamp $250\nBulb $12")
    assert rule["but"] == [12] and look(rule, "Lamp $250\nBulb $12")[0] is False and look(rule, "Lamp $190\nBulb $12")[0]
    for beside in ("or 4 interest-free payments of %s with Klarna", "Pay %s today", "or 12 x %s"):  # (they move with it)
        rule = made("below", "200", "$250\n" + beside % "$62.50")
        assert look(rule, "$240\n" + beside % "$60.00")[0] is not True, beside
        assert look(rule, "$180\n" + beside % "$45.00") == (True, "Now $180, below $200"), beside
    # Below it as it is: the next time, then
    rule = made("below", "$300", "$250")
    assert rule["met"] is True and not rule["but"] and look(rule, "$310")[0] is False


def test_which_number():
    score = "Reds 2 Blues 1"
    wanted, ones = rules.choices("above", "3", score)
    assert [n.near[0] for n in ones] == ["Reds", "Blues"]
    blues = numbered("above", wanted, ones[1], score)
    assert look(blues, "Reds 5 Blues 1")[0] is False and look(blues, "Half time 45 Reds 1 Blues 4") == (True, "Now 4, above 3")
    assert look(blues, "Reds 9")[0] is None  # (another isn't taken for it)
    bare = made("above", "3", "2\n1", pick=1)  # (no words by them: where it is)
    assert look(bare, "9\n1")[0] is False and look(bare, "0\n4")[0] and look(bare, "9")[0] is None
    left = made("below", "3", "Only 5 left")
    assert look(left, "Only 2 left") == (True, "Now 2, below 3")
    _wanted, ones = rules.choices("below", "200", "4.5 stars $250 1,234 ratings $260")
    assert [n.text for n in ones] == ["$250", "1,234", "4.5"]  # (money's one choice; likeliest first)
    assert rules.choices("below", "cheap", "$250") == (None, []) and not rules.choices("below", "€20", "$250")[1]


def test_words():
    rule = worded("says", " in  stock ", "Sold out")
    assert rule["met"] is False and look(rule, "Now IN\nSTOCK!") == (True, "It says “in stock”")
    assert look(rule, "in stockings")[0] is False and look(rule, " ")[0] is None
    gone = worded("stops", "Sold Out", "Sold out")
    assert gone["met"] is False and look(gone, "Add to cart") == (True, "It no longer says “Sold Out”")
    assert worded("says", "win", "")["met"] is None and worded("says", "  ", "x") is None


def test_as_kept():
    for rule in (made("below", "200", "$250 $5"), made("above", "3", "Reds 2"), worded("stops", "Sold Out", "Sold Out")):
        assert clean(json.loads(json.dumps(rule))) == rule
    for odd in (None, 3, {}, {"when": "says"}, {"when": "says", "words": 4}, {"when": "below", "than": True},
                {"when": "below", "than": float("nan")}, {"when": "soon", "words": "x"}, {"when": ["says"], "words": "x"}):
        assert clean(odd) is None
    assert clean({"when": "below", "than": 5, "unit": 3, "near": ["a"], "nth": -4, "but": [True, "x", 2], "aside": [["of", 3], ["", ""], ["of", "with"]], "met": "yes"}) == {
        "when": "below", "than": 5.0, "unit": "", "near": ["", ""], "nth": 0, "but": [2.0], "aside": [["of", "with"]], "met": None}


def test_a_limit_as_its_written():
    says = lambda than, unit: limit({"than": than, "unit": unit})
    assert [says(*x) for x in ((1200.0, "$"), (19.5, "€"), (45.0, "USD"), (4.125, "%"), (-3.0, "°"), (-5.0, "$"), (2000.0, ""))] == \
        ["$1,200", "€19.50", "USD 45", "4.125%", "-3°", "-$5", "2,000"]


@pytest.mark.parametrize("next_line", ["Shipping calculated at checkout", "Delivery Tuesday", "Coupon applied", "Monthly payments available"])
def test_the_line_under_a_sale_price_isnt_about_it(next_line):
    rule = made("below", "200", f"$250\n{next_line}")
    assert look(rule, f"$250\n$199\n{next_line}")[0] is True and look(rule, "$250\n$9 shipping")[0] is False


def test_scores_are_no_time_of_day():
    from browser.moon_words import differs
    for was, now in (("Lakers 98:95 Celtics", "Lakers 98:97 Celtics"), ("Kiel 25:24", "Kiel 26:24"), ("Kiel 21:20 Berlin", "Kiel 22:20 Berlin")):
        assert differs(was, now), was
    for was, now in (("Updated 14:05 by Ann", "Updated 14:06 by Ann"), ("London 14:05 GMT", "London 14:06 GMT"), ("Sunny 14:05", "Sunny 14:06"),
                     ("Sunny at 9:05 pm", "Sunny at 9:06 pm"), ("Left 99:58:10 only", "Left 99:58:09 only"),
                     ("Ends in 45:12", "Ends in 45:11"), ("London 14:32 Paris 15:32", "London 14:33 Paris 15:33")):
        assert not differs(was, now), was
    assert [n.value for n in numbers("Lakers 98:95 Celtics")] == [98, 95]


def test_a_limit_typed_as_the_page_has_it():
    for text, typed, than in (("1.299 €", "1.199", 1199), ("1 299,00 €", "1 199,00 €", 1199), ("1.299 €", "1199", 1199), ("1 399 €", "1 299", 1299), ("1 399 €", "1\u00a0299", 1299), ("$3.99", "3.499", 3.499)):
        rule = made("below", typed, text)
        assert rule["than"] == than and rule["met"] is False, typed
    assert numbers("1 299,00 €")[0].value == 1299 and [n.value for n in numbers("Room 3 500 people")] == [3, 500]

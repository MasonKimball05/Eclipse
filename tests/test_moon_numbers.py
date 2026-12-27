"""The numbers a Moon remembers: which one it is, what's kept of it, and what's a new lowest."""
from browser import moon_rules as rules
from browser.moon_numbers import MOST_SEEN, add_seen, clean_seen


def follow(text, which=0):
    return rules.tracked(rules.each(text)[which], text)


def test_a_price_is_followed_into_a_sale():
    track = follow("Desk lamp\n$250.00\nAdd a bulb $12.00\nor 4 payments of $62.50")
    now = lambda text: (n := rules.now(track, text)) and n.value
    assert now("Desk lamp\n$250.00\nAdd a bulb $12.00\nor 4 payments of $62.50") == 250
    assert now("Desk lamp\n$250.00 $199.00\nAdd a bulb $12.00\nor 4 payments of $49.75") == 199
    assert now("Sold out") is None
    assert rules.clean_track({**track, "met": "x"}) == {**track, "met": None}
    assert rules.clean_track({"when": "says", "words": "a"}) is None and rules.clean_track(None) is None


def test_which_ones_there_are_to_pick_prices_first():
    text = "3 sizes\nSave $50\n$199 $249\n$199"
    assert [n.text for n in rules.each(text)] == ["$199", "$249", "$50", "3"]
    score = follow("Reds 2\nBlues 5", 1)
    assert rules.now(score, "Reds 3\nBlues 6").value == 6


def test_new_lows_and_highs_but_not_the_first():
    record, new = add_seen(None, 10.0, 100)
    assert new is None and record == {"seen": [[100, 10.0]], "low": [100, 10.0], "high": [100, 10.0]}
    assert add_seen(record, 10.0, 200) == (record, None)
    record, new = add_seen(record, 9.0, 300)
    assert new == "lowest" and record["low"] == [300, 9.0]
    record, new = add_seen(record, 9.5, 400)
    assert new is None
    record, new = add_seen(record, 9.0, 500)
    assert new is None  # (it's been that)
    assert add_seen(record, 11.0, 600)[1] == "highest"
    assert add_seen(record, 9.2, 50)[0]["seen"][-1][0] == 500  # (the clock went back)


def test_a_great_many_are_thinned_and_the_ends_kept():
    record = None
    for i in range(3 * MOST_SEEN):
        record, _ = add_seen(record, 1.0 if i == 7 else 100 + i % 2 + (900 if i == 11 else 0), i)
    assert len(record["seen"]) <= MOST_SEEN and record["seen"][0][0] == 0
    assert record["low"] == [7, 1.0] and record["high"] == [11, 1001]
    times = [at for at, _ in record["seen"]]
    assert times == sorted(times)


def test_a_file_that_makes_no_sense():
    for odd in (None, [], {}, {"seen": 4}, {"seen": [[1], "x", [1, None], [True, 2]]}):
        assert clean_seen(odd) is None
    assert clean_seen({"seen": [[2, 5], [1, 7], ["a", 1]], "low": [0, 3], "high": "no"}) == \
        {"seen": [[1, 7], [2, 5]], "low": [0, 3], "high": [1, 7]}


def test_the_lowest_yet_is_only_for_one_thats_remembered():
    from browser.moons import clean_moon
    from test_moon_records import WHAT
    moon = {"kind": "page", "what": WHAT, "alert": True, "rule": {"when": "lowest"}}
    assert clean_moon(moon)["alert"] is False and clean_moon(moon)["rule"] is None
    kept = clean_moon({**moon, "track": follow("$5")})
    assert kept["alert"] and kept["rule"] == {"when": "lowest", "met": None} and clean_moon(kept) == kept

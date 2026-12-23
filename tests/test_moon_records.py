"""What a Moon's record is allowed to be (the settings can come from a backup, another version or another computer)."""
import json

from PyQt6.QtCore import QRect

from browser.moon_kinds import RELOAD, PagePiece
from browser.moon_pick import held_piece, picked_piece
from browser.moons import NARROWEST, clean_moon

WHAT = {"url": "https://example.com/match", "selector": "#board", "tag": "DIV", "text": "Reds", "size": [300, 120],
        "view": [1200, 800], "label": ["aria-label", "Score"], "profile": "work"}


def test_a_moon_is_kept_as_it_was():
    moon = clean_moon({"kind": "page", "title": "The Match", "what": WHAT, "place": [10, 20], "width": 250})
    assert moon["what"]["profile"] == "work" and moon["what"]["reload"] == RELOAD and moon["what"]["clicks"] is False
    assert clean_moon(json.loads(json.dumps(moon))) == moon


def test_what_isnt_one_is_left_out():
    assert clean_moon(None) is None and clean_moon({"kind": "teapot", "what": WHAT}) is None
    for wrong in ({"url": "file:///etc/passwd"}, {"url": "javascript:alert(1)"}, {"selector": ""}, {"tag": 4}):
        assert clean_moon({"kind": "page", "what": {**WHAT, **wrong}}) is None


def test_odd_values_are_put_right():
    moon = clean_moon({"kind": "page", "what": {**WHAT, "size": ["x", float("nan")], "view": 3, "label": [1, 2],
                                                "reload": True, "clicks": "yes"}, "place": ["a", 1], "width": 1})
    assert moon["width"] == NARROWEST and moon["place"] is None and len(moon["id"]) == 12
    assert moon["what"]["size"] == [200, 100] and moon["what"]["view"] == [1200, 800]
    assert moon["what"]["label"] is None and moon["what"]["reload"] == RELOAD and moon["what"]["clicks"] is False


def test_what_the_page_says_was_picked():
    found = {k: v for k, v in WHAT.items() if k not in ("url", "size", "profile")}
    what, rect = picked_piece(json.dumps({**found, "rect": [10, 20, 300, 120]}), "https://example.com/", "default", 2.0)
    assert what == PagePiece.clean({**WHAT, "url": "https://example.com/", "profile": "default"})
    assert (rect.x(), rect.y(), rect.width(), rect.height()) == (20, 40, 600, 240)
    for message in ("", "[]", "{}", json.dumps({**found, "rect": [1, 2]}), json.dumps({**found, "rect": "abcd"})):
        assert picked_piece(message, "https://example.com/", "default", 1.0)[0] is None


def test_a_held_piece_as_the_page_says_it():
    said = {"rect": [10, 20.4, 300, 0], "bigger": True}
    assert held_piece(json.dumps(said), 2.0) == (QRect(20, 41, 600, 1), True, False)
    for odd in ("{}", "", "[]", "null", '{"rect": [1, 2]}', '{"rect": [1, 2, "x", 4]}', '{"rect": [1, 2, NaN, 4]}'):
        assert held_piece(odd, 1.0) is None


def test_what_counts_as_a_change():
    from browser.moon_words import differs
    assert differs("Reds v Blues\n0", "Reds v Blues\n1") and differs("$299", "$249") and differs("2 stars", "3 stars")
    assert not differs("Fixed it\n3 minutes ago", "Fixed it\n4 minutes ago")
    assert not differs("Reds 1\n12:04", " Reds   1\n12:05")
    assert differs("12:04", "12:05")  # (it's all there is)
    assert clean_moon({"kind": "clock", "what": {"zone": "Asia/Tokyo"}, "alert": 1})["alert"] is False
    assert clean_moon({"kind": "clock", "what": {"zone": "Asia/Tokyo"}, "alert": True})["alert"] is True
    for space, kept in ((None, None), ("abc", "abc"), ("", None), (7, None), (["abc"], None)):
        assert clean_moon({"kind": "clock", "what": {"zone": "Asia/Tokyo"}, "space": space})["space"] == kept
    for pin, kept in ((None, "all"), ("app", "app"), ("off", "off"), ("odd", "all"), (["off"], "all")):
        assert clean_moon({"kind": "clock", "what": {"zone": "Asia/Tokyo"}, "pin": pin})["pin"] == kept


def test_names_arent_repeated_till_all_have_been_given():
    from browser.moon_names import NAMES, SETTING, next_name
    assert len(NAMES) == len(set(NAMES)) >= 200 and {"Luna", "Europa", "Dysnomia", "Dactyl"} <= set(NAMES)
    settings = {}
    first = [next_name(settings, set()) for _ in NAMES]
    assert sorted(first) == sorted(NAMES) and first != NAMES  # (every one, once, in no order)
    again = next_name(settings, set(NAMES) - {"Io", "Titan"})
    assert again in ("Io", "Titan") and settings[SETTING] == [again]  # (round again, not one that's in use)
    settings[SETTING] = "odd"
    assert next_name(settings, set(NAMES) - {"Io"}) == "Io" and next_name(settings, set(NAMES)) in NAMES


def test_see_through_and_its_group():
    clock = lambda **more: clean_moon({"kind": "clock", "what": {"zone": "Asia/Tokyo"}, **more})
    assert clock()["clear"] is False and clock()["group"] is None
    assert clock(clear=True, group="abc")["clear"] is True and clock(clear=True, group="abc")["group"] == "abc"
    for odd in ("", 7, ["abc"], {}):
        assert clock(clear="yes", group=odd)["clear"] is False and clock(group=odd)["group"] is None

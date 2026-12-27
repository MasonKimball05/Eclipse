"""Moons through Sync, as two Macs passing files: what's sent, what isn't, and that nothing goes back and forth."""
import copy
import json

from browser import moon_sync, sync
from browser.moons import clean_moon
from test_moon_records import WHAT
from test_sync import Mac


def moon(**more):
    return clean_moon({"id": "m1", "kind": "page", "title": "Match", "given": "Luna", "what": copy.deepcopy(WHAT),
                       "place": [10, 20], "width": 300, **more})


def items(*moons):
    return moon_sync.snapshot({"moons": list(moons)})


def test_only_what_it_is_goes():
    one = moon(alert=True, rule={"when": "says", "words": "Goal", "met": True})
    sent = items(one)["moon:m1"]
    assert not {"place", "width", "away", "id"} & set(sent) and "met" not in sent["rule"]
    # What its page says of itself, and where you put it, is no change
    one["what"].update(size=[310, 500], moves=True, frames=True)
    one.update(place=[500, 5], away=True)
    one["rule"]["met"] = False
    assert items(one)["moon:m1"] == sent
    assert moon_sync.clean_item("moon:m1", json.loads(json.dumps(sent))) == sent


def test_those_that_stay_on_their_computer_and_ones_that_make_no_sense():
    stay = [{"id": "a", "kind": "downloads", "what": {}}, {"id": "b", "kind": "timer", "what": {"seconds": 60, "left": 60}},
            {"id": "c", "kind": "script", "what": {"name": "R"}}, {"id": "d", "kind": "github", "what": {"repo": "a/b", "pull": 1}}]
    assert items(*stay, "x", None) == {}
    for data in (None, [], {"kind": "nothing", "what": {}}, {"kind": "script", "what": {"name": "R"}},
                 {"kind": "page", "what": {**WHAT, "url": "file:///etc/passwd"}}):
        assert moon_sync.clean_item("moon:x", data) is None
    assert moon_sync.clean_item("moon:", {"kind": "note", "what": {"text": ""}}) is None


def test_two_macs(tmp_path):
    a, b = Mac(tmp_path, items(moon())), Mac(tmp_path, {})
    a.look(100)
    b.look(110)
    assert b.items == a.items
    a.items = items(moon(name="Reds"))
    a.look(200)
    b.look(210)
    assert b.items["moon:m1"]["name"] == "Reds"
    assert a.look(220) == b.look(230) == {"apply": {}, "delete": []}
    b.items.pop("moon:m1")
    b.look(300)
    assert a.look(310)["delete"] == ["moon:m1"] and a.items == {}


def test_off_nothing_goes_or_is_taken_away():
    class Store:
        spaces, favorites, settings = [], [], {"moons": [moon()]}
    assert not any(key.startswith("moon:") for key in sync.snapshot(Store))
    Store.settings["sync_moons"] = True
    assert "moon:m1" in sync.snapshot(Store)


def test_one_brought_back_goes_everywhere_again(tmp_path):
    a, b = Mac(tmp_path, items(moon())), Mac(tmp_path, {})
    a.look(100)
    b.look(110)
    a.items.pop("moon:m1")
    a.look(200)
    b.look(210)
    assert b.items == {}
    a.items = items(moon())
    a.state["claim"] = ["moon:m1"]  # (Moons.bring_back)
    a.look(220)
    b.look(230)
    assert "moon:m1" in b.items and a.look(240) == {"apply": {}, "delete": []} and "moon:m1" in a.items


def test_a_countdown_goes_but_not_what_was_said_of_it():
    one = clean_moon({"id": "c1", "kind": "countdown", "title": "Trip", "given": "Io", "what": {"day": "2027-01-15", "of": "Trip", "told": "2027-01-15 1"}})
    sent = items(one)["moon:c1"]
    assert sent["what"] == {"day": "2027-01-15", "of": "Trip", "paper": ""}
    assert moon_sync.clean_item("moon:c1", json.loads(json.dumps(sent))) == sent

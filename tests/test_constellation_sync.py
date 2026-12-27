"""Constellations through Sync, as Macs passing files: both one's changes stay, deleting is whole, and nothing goes back and forth."""
import copy
import json
import os
import time

import pytest

from browser import constellation_sync as stars, sync
from browser.constellations import _checked, hash_of
from test_sync import Mac as Plain

NOW = time.time()
H = hash_of({"code": "x"})


def one(**more):
    return _checked({"name": "Paper", "style": "apa", "created": 5.5, "sources": [
        {"id": "s1", "title": "One", "url": "https://a.example/1", "added": 1, "offline": True, "hash": H, "held": H, "led": "s2", "leaves": 3,
         "note": "Mine", "short": "J One", "cited": 2},
        {"id": "s2", "title": "Two", "kind": "journal", "url": "https://a.example/2", "added": 2}],
        "quotes": [{"id": "q1", "source": "s1", "text": "Words", "added": 3, "leaf": 2}], "map": {"s1": [0, 0]}, **more}, "c1")


class Mac(Plain):
    """As sync.Sync does it (`tidy`, `forget`, `brought_back`), minus the window."""

    def look(self, now):
        remotes = stars.tidy(sync.read_remotes(self.folder, self.state["device"]), self.state, self.items)
        elsewhere = {k for r in remotes for k in [*r["items"], *r["deleted"]]}
        elsewhere = sync.unclaimed(elsewhere, self.state.pop("claim", []))
        self.note(now, elsewhere)
        stars.keep_changed(self.state, remotes, self.items, now)
        self.write(now)
        plan = sync.merge(self.state, remotes, set(self.items))
        for key in plan["delete"]:
            self.remove(key)
        for key, data in sorted(plan["apply"].items(), key=lambda i: i[0].count("/") + ("/q/" in i[0])):
            whole = stars._whole(key)
            if (not whole or whole in self.items) and ("/q/" not in key or f"{whole}/s/{data['source']}" in self.items):
                self.items[key] = copy.deepcopy(data)
        self.note(now, elsewhere)
        self.write(now)
        return plan

    def note(self, now, elsewhere):
        stars.forget(self.state, self.items)
        sync.note_local(self.state, self.items, now, elsewhere - stars.brought_back(self.state, self.items))

    def write(self, now):
        (self.folder / f"{self.state['device']}.json").write_text(json.dumps(sync.device_file(self.state, self.items, now)))

    def remove(self, key):
        """And what's in it."""
        gone = {k: v for k, v in self.items.items() if k == key or k.startswith(key + "/") or
                "/q/" in k and k.startswith(stars._whole(key) + "/") and key.endswith("/s/" + v["source"])}
        for k in gone:
            del self.items[k]
        return gone


def two(tmp_path):
    a, b = Mac(tmp_path, stars.items_of(one())), Mac(tmp_path, {})
    a.look(NOW - 1000)
    b.look(NOW - 990)
    assert a.items == b.items and len(a.items) == 4
    return a, b


def settled(*macs, at):
    for i in range(3):
        plans = [m.look(at + i * 10 + n) for n, m in enumerate(macs)]
    assert all(p == {"apply": {}, "delete": []} for p in plans) and all(m.items == macs[0].items for m in macs)


def test_only_what_it_is_goes_and_comes_out_the_same():
    mine = one(repo="/Users/me/secret", folders=["/x"], asked=[{"question": "q", "answer": "a"}], kind="paper")
    items = stars.items_of(mine, "space1")
    said = json.dumps(items)
    assert not any(word in said for word in ("secret", "asked", "held", "offline", "used", "view", "map"))
    for key, data in items.items():
        assert stars.clean_item(key, json.loads(json.dumps(data))) == data, key
    assert _checked(json.loads(json.dumps(mine)), "c1") == mine  # (reading it again is no change either)


def test_molecules_go_too():
    water = {"id": "m1", "title": "Water", "mol": "O 0 0 0 - 0|", "note": "", "cid": 962, "added": 5.0}
    mine = one(kind="biochem", molecules=[water])
    items = stars.items_of(mine)
    assert items["star:c1/m/m1"] == {k: v for k, v in water.items() if k != "id"} == stars.clean_item("star:c1/m/m1", dict(items["star:c1/m/m1"]))
    assert stars.clean_item("star:c1/m/m1", {**water, "mol": "nonsense"}) is None
    assert _checked(json.loads(json.dumps(mine)), "c1")["molecules"] == [water]


def test_reactions_go_too():
    water = {"n": 2, "title": "Water", "mol": "O 0 0 0 - 0|", "cid": 962}
    kept = {"id": "r1", "title": "Nothing much", "both": True, "over": "enzyme", "under": "", "note": "", "added": 5.0, "ph": 7.4, "left": [water], "right": [water]}
    mine = one(kind="biochem", reactions=[kept])
    items = stars.items_of(mine)
    assert items["star:c1/r/r1"] == {k: v for k, v in kept.items() if k != "id"} == stars.clean_item("star:c1/r/r1", dict(items["star:c1/r/r1"]))
    assert stars.clean_item("star:c1/r/r1", {**kept, "left": []}) is None
    assert _checked(json.loads(json.dumps(mine)), "c1") == mine


def test_each_kind_is_taken_in_changed_and_removed():
    from types import SimpleNamespace
    mol = {"id": "m1", "title": "Water", "mol": "O 0 0 0 - 0|", "note": "", "cid": 962, "added": 5.0}
    side = [{"n": 1, "title": "Water", "mol": mol["mol"], "cid": 0}]
    sent = one(kind="biochem", molecules=[mol], reactions=[{"id": i, "added": when, "left": side, "right": side} for i, when in (("r1", 5.0), ("r2", 6.0))])
    here = _checked({"name": "Paper", "kind": "biochem", "style": "apa", "created": 5.5}, "c1")
    feature = SimpleNamespace(store=SimpleNamespace(get=lambda i: here if i == "c1" else None, save=lambda *_a, **_k: None, all=lambda: [here],
                                                    source=lambda o, i: next((s for s in o["sources"] if s["id"] == i), None)),
                              window=SimpleNamespace(store=SimpleNamespace(space=lambda _i: None, room=lambda _i: None)))
    items = stars.items_of(sent)
    stars.take_in(feature, {"apply": dict(reversed(items.items())), "delete": []})
    assert stars.items_of(here) == items and [r["id"] for r in here["reactions"]] == ["r2", "r1"]
    kept = here["reactions"][1]
    stars.take_in(feature, {"apply": {"star:c1/r/r1": {**items["star:c1/r/r1"], "over": "an enzyme"}}, "delete": ["star:c1/r/r2", "star:c1/m/m1"]})
    assert here["reactions"] == [kept] and kept["over"] == "an enzyme" and not here["molecules"] and len(here["sources"]) == 2


def test_what_makes_no_sense_or_is_a_later_eclipses():
    whole = stars.items_of(one())["star:c1"]
    for key, data in (("star:c1", {**whole, "kind": "chemistry"}), ("star:c1", None), ("star:../x", whole), ("star:c1/z/1", {}), ("star:c1/q/q1", {"text": ""})):
        assert stars.clean_item(key, data) is None
    # Its parts are left alone then: neither taken, nor said to be gone
    state = sync.new_state()
    parts = {k: {"modified": 5, "data": v} for k, v in stars.items_of(one()).items() if "/" in k}
    assert stars.tidy([{"items": parts, "deleted": {}}], state, {})[0]["items"] == {}


def test_both_ones_changes_stay(tmp_path):
    a, b = two(tmp_path)
    a.items["star:c1/s/s3"] = {**a.items["star:c1/s/s2"], "title": "Three"}
    b.items["star:c1/q/q2"] = {**b.items["star:c1/q/q1"], "text": "More"}
    b.items["star:c1/s/s2"]["title"] = "Two, put right"
    settled(a, b, at=NOW - 900)
    assert {"star:c1/s/s3", "star:c1/q/q2"} <= set(a.items) and a.items["star:c1/s/s2"]["title"] == "Two, put right"


def test_deleted_goes_whole_and_undo_brings_it_back_everywhere(tmp_path):
    a, b = two(tmp_path)
    c = Mac(tmp_path, {})
    c.look(NOW - 950)
    gone = a.remove("star:c1")
    a.look(NOW - 900)
    assert set(a.state["deleted"]) == {"star:c1"}
    settled(a, b, at=NOW - 890)
    assert a.items == {} and len(c.items) == 4  # (off all this time)
    settled(a, b, c, at=NOW - 800)
    assert c.items == {}
    a.items.update(gone)
    settled(a, b, c, at=NOW - 700)
    assert len(b.items) == 4


def test_deleted_on_one_and_changed_later_on_another_comes_back_whole(tmp_path):
    a, b = two(tmp_path)
    a.remove("star:c1")
    a.look(NOW - 900)
    b.items["star:c1"]["name"] = "Renamed"
    settled(b, a, at=NOW - 890)
    assert len(a.items) == 4 and a.items["star:c1"]["name"] == "Renamed"


def test_deleted_on_one_and_added_to_on_another_comes_back_whole(tmp_path):
    a, b = two(tmp_path)
    a.remove("star:c1")
    a.look(NOW - 900)
    b.items["star:c1/s/s9"] = {**b.items["star:c1/s/s2"], "title": "Nine"}
    settled(b, a, at=NOW - 890)
    assert len(a.items) == 5
    b.remove("star:c1/s/s9")  # (and one that only had something taken out of it is still deleted)
    settled(b, a, at=NOW - 800)
    a.remove("star:c1")
    a.look(NOW - 700)
    b.remove("star:c1/s/s2")
    settled(b, a, at=NOW - 690)
    assert not a.items


def test_a_source_changed_after_it_was_removed_keeps_its_quotations(tmp_path):
    a, b = two(tmp_path)
    b.items["star:c1/q/q2"] = {**b.items["star:c1/q/q1"], "text": "Taken out on its own"}
    settled(a, b, at=NOW - 950)
    a.remove("star:c1/q/q2")
    a.look(NOW - 910)
    a.remove("star:c1/s/s1")
    a.look(NOW - 900)
    b.items["star:c1/s/s1"]["note"] = "Mine too"
    settled(b, a, at=NOW - 890)
    assert "star:c1/q/q1" in a.items and "star:c1/q/q2" not in a.items and a.items["star:c1/s/s1"]["note"] == "Mine too"


def test_a_restored_backup_is_what_you_went_back_to(tmp_path):
    a, b = two(tmp_path)
    before = copy.deepcopy(a.items)
    a.items["star:c1/s/s2"]["title"] = "A bad edit"
    settled(a, b, at=NOW - 900)
    a.items, a.state = copy.deepcopy(before), {**a.state, "known": {}, "deleted": {}, "claim": ["star:", "moon:"]}
    settled(a, b, at=NOW - 800)
    assert b.items == before
    b.remove("star:c1")
    settled(b, a, at=NOW - 700)
    a.items, a.state = copy.deepcopy(before), {**a.state, "known": {}, "deleted": {}, "claim": ["star:", "moon:"]}
    settled(a, b, at=NOW - 600)
    assert b.items == before


def test_a_damaged_file_isnt_a_deleted_one(tmp_path, monkeypatch):
    from browser import constellations, storage
    monkeypatch.setattr(storage, "data_dir", lambda: tmp_path)
    folder = tmp_path / "constellations"
    folder.mkdir()
    (folder / "c1.json").write_text("{not json")
    later = json.dumps({"version": 2, "id": "c2", "kind": "paper", "name": "Later"})
    (folder / "c2.json").write_text(later)
    (folder / "c3.json").write_text(json.dumps({"version": 1, "kind": "poem", "name": "A kind to come"}))
    (folder / "c4.json").write_text(json.dumps({**one(), "id": "c4", "new": {"x": 1}, "sources": [{**one()["sources"][0], "color": "red"}]}))
    store = constellations.Constellations()
    assert [c["id"] for c in store.all()] == ["c4"] and store.lost == {"c1"} and store.later == {"c2", "c3"}
    state = {"known": {k: {"hash": "h", "modified": 1} for k in ("star:c1", "star:c1/s/s1", "star:c2", "star:c4", "space:a")}, "deleted": {}}
    stars.not_gone(state, store)
    assert set(state["known"]) == {"star:c4", "space:a"}
    remotes = [{"items": {"star:c2": {}, "star:c2/s/s1": {}, "star:c1": {}}, "deleted": {}}]
    assert set(stars.readable(remotes, store)[0]["items"]) == {"star:c1"}
    kept = store.get("c4")
    store.save(kept)
    saved = json.loads((folder / "c4.json").read_text())
    assert saved["new"] == {"x": 1} and saved["sources"][0]["color"] == "red" and (folder / "c2.json").read_text() == later
    for _ in range(2):  # (deleted, back through Sync, and deleted again)
        undo = store.delete(kept)
        (folder / "c4").mkdir(exist_ok=True)
        (folder / "c4" / "s1.json").write_text("{}")
        store.take(kept)
        store.save(kept)
    store.delete(kept)
    undo()
    again = constellations.Constellations()
    assert store.get("c4") is kept and len(again.all()) == 1 and again.lost == {"c1"}


def test_a_quotation_from_a_source_that_was_removed(tmp_path):
    a, b = two(tmp_path)
    gone = a.remove("star:c1/s/s1")
    assert len(gone) == 2
    settled(a, b, at=NOW - 900)
    assert set(a.items) == set(b.items) == {"star:c1", "star:c1/s/s2"}
    a.items.update(gone)  # (Undo, long after)
    settled(a, b, at=NOW - 800)
    assert "star:c1/q/q1" in b.items and "star:c1/s/s1" in b.items


def test_a_passage_quoted_from_a_source_removed_elsewhere_keeps_it(tmp_path):
    """The quotation was dropped with its source, without a word: what you'd just picked out was gone."""
    a, b = two(tmp_path)
    a.remove("star:c1/s/s1")
    a.look(NOW - 950)
    b.items["star:c1/q/q9"] = {**b.items["star:c1/q/q1"], "text": "Late"}
    settled(a, b, at=NOW - 900)
    assert a.items == b.items
    assert {"star:c1/s/s1", "star:c1/q/q1", "star:c1/q/q9"} <= set(a.items) and a.items["star:c1/q/q9"]["text"] == "Late"


def test_texts_go_and_come_by_their_hash(tmp_path):
    folder, here = tmp_path / "texts", tmp_path / "a.json"
    article = {"html": "<p>é \ud800</p>", "title": "T", "text": 500}
    here.write_text(json.dumps(article, indent=1))
    name = hash_of(article)
    assert stars.carry(folder, [(here, name), (tmp_path / "none.json", "0" * 64), (here, "1" * 64)], set(), {name}, NOW) == {}
    assert [p.name for p in folder.iterdir()] == [f"{name}.json"]
    (folder / f"{'2' * 64}.json").write_text("{}")  # (not what it's called)
    assert stars.carry(folder, [], {name, "2" * 64, "3" * 64}, {name}, NOW) == {name: article}
    # What nobody uses goes, once it's old
    for path in folder.iterdir():
        os.utime(path, (NOW - stars.OLD - 9,) * 2)
    (folder / "mine.json").write_text("not ours")
    stars.carry(folder, [], set(), {name}, NOW)
    assert {p.name for p in folder.iterdir()} == {f"{name}.json", "mine.json"}
    assert stars.clean_text({"code": 1}, "p") is None and stars.clean_text({"html": ""}, "s") is None
    assert stars.clean_text({**article, "x": []}, "s") == article


def test_off_nothing_goes():
    assert stars.without({"star:c1": 1, "star:c1/s/x": 1, "space:w": 1}) == {"space:w": 1}
    with pytest.raises(AttributeError):
        stars.snapshot(None)


def test_a_sources_note_and_number_go_too(tmp_path):
    a, b = two(tmp_path)
    source = next(v for k, v in b.items.items() if k.endswith("/s/s1"))
    assert (source["note"], source["short"], source["cited"]) == ("Mine", "J One", 2)

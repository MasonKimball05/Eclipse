"""Another Mac's Constellations in the window: they come with their texts, change on screen, go, and come back with Undo."""
import json

import pytest

from browser import constellation_sync as stars, constellations, sync
from live_helpers import at_most, wait_until
from test_constellation_live import feature, shown  # noqa: F401

ARTICLE = {"title": "Two", "site": "A", "html": "<p>Kept words. " + "More of them. " * 60 + "</p>", "text": 900, "words": 150}


@pytest.fixture
def macs(window, feature, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ECLIPSE_SYNC_DIR", str(tmp_path / "iCloud"))
    (tmp_path / "iCloud").mkdir()
    settings, engine = window.store.settings, window.feature("sync").sync
    state, engine.state = engine.state, sync.new_state()
    engine._timer.stop()
    settings.update(sync=True, sync_constellations=True)
    engine.run()
    folder, ahead = tmp_path / "iCloud" / sync.FOLDER, [60]
    mine = lambda: json.loads((folder / f"{engine.state['device']}.json").read_text())  # noqa: E731

    def other(items=None, gone=()):
        ahead[0] += 60
        at = mine()["written"] + ahead[0]
        (folder / "mac2.json").write_text(json.dumps({
            "format": sync.FORMAT, "version": 1, "device": "mac2", "name": "Other Mac", "written": at,
            "items": {k: {"modified": at, "data": v} for k, v in (items or {}).items()}, "deleted": {k: at for k in gone}}))
        engine.run()
    yield engine, mine, other, folder
    settings.pop("sync", None)
    settings.pop("sync_constellations", None)
    engine.state = state
    engine.refresh_setting()


def theirs(**more):
    name = constellations.hash_of(ARTICLE)
    return constellations._checked({"name": "Theirs", "created": 5, "sources": [
        {"id": "s1", "title": "Two", "url": "https://a.example/2", "added": 1, "offline": True, "hash": name, "held": name}],
        "quotes": [{"id": "q1", "source": "s1", "text": "Kept words", "added": 2}], **more}, "theirs1")


def test_they_come_with_their_texts_change_and_go(window, feature, macs):  # noqa: F811
    engine, mine, other, folder = macs
    own = feature.store.new("Mine", "mla")
    engine.run()
    assert f"star:{own['id']}" in mine()["items"]
    items = stars.items_of(theirs(), window.store.active_space.id)
    other(items)
    one = feature.store.get("theirs1")
    assert one["name"] == "Theirs" and len(one["quotes"]) == 1 and "came from your other" in feature.said[-1]
    assert feature.store.current() is own and window.store.room("theirs1") is not None
    source, page = one["sources"][0], shown(window, feature, one)
    assert constellations.waiting(source) and not source["offline"]
    # Nothing goes back and forth while its text isn't here yet
    assert sync.merge(engine.state, engine.others()) == {"apply": {}, "delete": []}
    # Its text comes, whenever it does
    (folder / "texts").mkdir(exist_ok=True)
    (folder / "texts" / f"{source['hash']}.json").write_bytes(constellations.canonical(ARTICLE))
    assert wait_until(lambda: not engine.texts.busy, 5)
    before = mine()["items"]["star:theirs1/s/s1"]
    engine.run()
    assert wait_until(lambda: source["offline"], 5) and feature.store.article(one, source) == ARTICLE
    engine.run()
    assert mine()["items"]["star:theirs1/s/s1"] == before
    # Changed there: the same source, on screen
    items["star:theirs1/s/s1"]["title"] = "Two, put right"
    other(items)
    assert one["sources"][0] is source and source["title"] == "Two, put right" and source["offline"]
    assert wait_until(lambda: page.cards and "put right" in page.cards[0].findChildren(type(page.cards[0].quotes[0].said))[1].text(), 5)
    # Removed there, and kept after all here
    undo = []
    toast = feature.window.toast
    feature.window.toast = lambda text, back=None, *a: undo.append((text, back))
    try:
        other({}, gone=["star:theirs1"])
    finally:
        feature.window.toast = toast
    assert feature.store.get("theirs1") is None and window.store.room("theirs1") is None and "on your other computer" in undo[-1][0]
    assert not any("/" in k for k in mine()["deleted"])
    undo[-1][1]()
    engine.run()
    assert "star:theirs1/q/q1" in mine()["items"] and mine()["items"]["star:theirs1"]["modified"] > 0
    assert feature.store.get("theirs1") is one
    feature.store.delete(one)
    engine.run()


def test_a_biochemistry_project_between_two(window, feature, macs):  # noqa: F811
    """Molecules (one with curved arrows) and a reaction at a pH: they come, change on screen, go back changed, and go."""
    engine, mine, other, _folder = macs
    acid = "C 0 0 0 - 0;C 1 0 0 - 0;O 1.5 0.9 0 - 0;O 1.5 -0.9 0 - 0|0 1 single;1 2 double;1 3 single"
    side = [{"n": 1, "title": "Acetic acid", "mol": acid, "cid": 176}]
    sent = constellations._checked({"name": "Biochem", "kind": "biochem", "created": 5, "molecules": [
        {"id": "m1", "title": "Acetic acid", "mol": acid, "cid": 176, "added": 1}, {"id": "m2", "title": "Step 1", "mol": acid + "|b1 a2", "added": 2}],
        "reactions": [{"id": "r1", "title": "Nothing much", "ph": 7.4, "both": True, "added": 3, "left": side, "right": side}]}, "chem1")
    items = stars.items_of(sent, window.store.active_space.id)
    other(items)
    one = feature.store.get("chem1")
    assert [m["title"] for m in one["molecules"]] == ["Step 1", "Acetic acid"] and one["reactions"][0]["ph"] == 7.4
    page = shown(window, feature, one)
    assert wait_until(lambda: page.molecules is not None and len(page.molecules.cards) == 2 and len(page.molecules.reactions) == 1, 5)
    assert page.molecules.cards[0].record["arrows"] == [(("b", 1), ("a", 2))]
    # Nothing's thought to have changed for having been read and kept here
    engine.run()
    assert sync.merge(engine.state, engine.others()) == {"apply": {}, "delete": []}
    assert {k: mine()["items"][k]["data"] for k in items} == items
    # Changed there, and shown; changed here, and sent
    items["star:chem1/r/r1"]["over"] = "an enzyme"
    other(items)
    assert wait_until(lambda: page.molecules.reactions and page.molecules.reactions[0].entry["over"] == "an enzyme" and page.molecules.reactions[0].equation.entry["over"], 5)
    feature.store.change_reaction(one, one["reactions"][0], ph=3.0)
    feature.store.remove_molecule(one, one["molecules"][0])
    engine.run()
    assert mine()["items"]["star:chem1/r/r1"]["data"]["ph"] == 3.0 and "star:chem1/m/m2" in mine()["deleted"]
    # Gone there: only the reaction, not the molecule it's made of
    left = {k: v for k, v in items.items() if k not in ("star:chem1/r/r1", "star:chem1/m/m2")}
    other(left, gone=["star:chem1/r/r1"])
    assert not one["reactions"] and [m["id"] for m in one["molecules"]] == ["m1"]
    feature.store.delete(one)
    engine.run()


def test_a_code_project_without_its_folder(window, feature, macs):  # noqa: F811
    _engine, _mine, other, folder = macs
    name = constellations.hash_of({"code": "x = 1\n"})
    one = constellations._checked({"name": "Code", "kind": "code", "created": 5, "repo": "/Users/other/code", "pieces": [
        {"id": "p1", "title": "a/b", "file": "x.py", "count": 1, "added": 1, "hash": name, "held": name}]}, "code1")
    other(stars.items_of(one))
    here = feature.store.get("code1")
    assert here["repo"] == "" and here["kind"] == "code"
    page = shown(window, feature, here)
    assert wait_until(lambda: page.code is not None and page.code.pieces, 5) and not page.code.pieces[0].put.isEnabled()
    page.set_view("files")
    assert wait_until(lambda: "Choose a folder" in page.code.project.trouble, 5)
    feature.store.delete(here)


def test_turned_off_they_stay_everywhere(window, feature, macs):  # noqa: F811
    engine, mine, other, _folder = macs
    other(stars.items_of(theirs()))
    window.store.settings["sync_constellations"] = False
    engine.run()
    assert feature.store.get("theirs1") is not None
    assert not any(k.startswith("star:") for part in ("items", "deleted") for k in mine()[part])
    other({}, gone=["star:theirs1"])
    assert feature.store.get("theirs1") is not None


def test_on_but_with_no_constellations_here_none_are_said_to_be_gone(window, feature, macs, monkeypatch):  # noqa: F811
    engine, mine, other, _folder = macs
    other(stars.items_of(theirs()))
    assert "star:theirs1" in mine()["items"]
    find = window.feature
    monkeypatch.setattr(window, "feature", lambda name: None if name == "constellations" else find(name))
    engine.run()
    engine.run()
    assert not any(k.startswith("star:") for part in ("items", "deleted") for k in mine()[part])
    assert not any(k.startswith("star:") for k in engine.state["deleted"])


def test_a_lot_of_them_is_quick(window, feature, macs):  # noqa: F811
    import time
    engine, mine, _other, folder = macs
    for n in range(10):
        one = feature.store.take(constellations._checked({"name": f"P{n}", "created": 1, "sources": [
            {"id": f"s{i}", "title": f"Source {i}", "url": f"https://a.example/{n}/{i}", "added": i} for i in range(60)],
            "quotes": [{"id": f"q{i}", "source": f"s{i % 60}", "text": "Words of it " * 20, "added": i} for i in range(200)]}, f"many{n}"))
        feature.store.save(one)
    engine.run()
    (folder / "mac2.json").write_text(json.dumps({**mine(), "device": "mac2"}))
    began = time.perf_counter()
    engine.run()
    took = time.perf_counter() - began
    print(f"\n{len(mine()['items'])} items, {(folder / 'mac2.json').stat().st_size / 1e6:.1f} MB: {took * 1000:.0f} ms a look")
    assert at_most(took, 1.5), took

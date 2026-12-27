"""Another Mac's Moons in the window: they come hidden, change where they are, go; and off means left alone."""
import json

import pytest

from browser import sync
from live_helpers import wait_until
from test_moons import match, moons  # noqa: F401  (fixtures)


@pytest.fixture
def macs(window, moons, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ECLIPSE_SYNC_DIR", str(tmp_path / "iCloud"))
    (tmp_path / "iCloud").mkdir()
    settings, engine = window.store.settings, window.feature("sync").sync
    state, engine.state = engine.state, sync.new_state()
    engine._timer.stop()
    settings.update(sync=True, sync_moons=True)
    engine.run()
    folder = tmp_path / "iCloud" / sync.FOLDER
    mine = lambda: json.loads((folder / f"{engine.state['device']}.json").read_text())
    ahead = [60]

    def other(items=None, gone=()):
        """What the other Mac says, later than anything before."""
        ahead[0] += 60
        at = mine()["written"] + ahead[0]
        (folder / "mac2.json").write_text(json.dumps({
            "format": sync.FORMAT, "version": 1, "device": "mac2", "name": "Other Mac", "written": at,
            "items": {k: {"modified": at, "data": v} for k, v in (items or {}).items()}, "deleted": {k: at for k in gone}}))
        engine.run()
    yield engine, mine, other
    settings.pop("sync", None)
    settings.pop("sync_moons", None)
    engine.state = state
    engine.refresh_setting()


def test_they_come_change_and_go(window, moons, macs, match):  # noqa: F811
    engine, mine, other = macs
    engine.run()
    data = mine()["items"]
    key = f"moon:{match.moon['id']}"
    assert data[key]["data"]["what"]["tag"] == "DIV"
    # A note comes, hidden; and it settles
    note = {"kind": "note", "title": "Note", "name": "List", "given": "Io", "what": {"text": "Milk"}}
    other({"moon:n1": note})
    moon = next(m for m in moons.kept if m["id"] == "n1")
    assert moon["away"] and moon["what"]["text"] == "Milk" and "n1" not in moons.windows
    assert sync.merge(engine.state, engine.others()) == {"apply": {}, "delete": []}
    # Out here, written in there: the same Moon, where you put it
    moons.show_one("n1")
    moon["place"], place = [40, 60], [40, 60]
    other({"moon:n1": {**note, "what": {"text": "Milk, eggs"}}})
    assert moons.windows["n1"].kind.widget.face["text"] == "Milk, eggs"
    assert moon in moons.kept and moon["place"] == place and not moon["away"]
    # Only its name: its page isn't loaded again for that
    kind = match.kind
    named = {**mine()["items"][key]["data"], "name": "The Derby"}
    other({"moon:n1": {**note, "what": {"text": "Milk, eggs"}}, key: named})
    assert moons.windows[match.moon["id"]].kind is kind and match.moon["name"] == "The Derby"
    # Removed there
    other({key: named}, gone=["moon:n1"])
    assert [m["id"] for m in moons.kept] == [match.moon["id"]] and "n1" not in moons.windows


def test_a_profile_this_mac_hasnt(window, moons, macs, match):  # noqa: F811
    from browser import storage
    _engine, mine, other = macs
    _engine.run()
    data = mine()["items"][f"moon:{match.moon['id']}"]["data"]
    other({"moon:p1": {**data, "what": {**data["what"], "profile": "../Elsewhere"}}})
    moons.show_one("p1")
    made = moons.windows["p1"]
    assert wait_until(lambda: made.kind.rect is not None, 10)
    assert wait_until(lambda: made.kind.wide == match.kind.wide and
                      abs(made.height() / made.width() - match.height() / match.width()) < 0.02, 5)
    assert made.kind.view.page().profile() is window.profile_named("default")
    assert not (storage.data_dir() / "Elsewhere").exists()
    assert mine()["items"]["moon:p1"]["data"]["what"]["profile"] == "../Elsewhere"  # (as it was, for the others)


def test_more_than_can_be_made_here_are_all_kept(window, moons, macs, monkeypatch):  # noqa: F811
    from browser import moons as module
    engine, mine, other = macs
    monkeypatch.setattr(module, "MOST_NATIVE", 2)
    other({f"moon:c{i}": {"kind": "clock", "title": "Paris", "given": f"N{i}", "what": {"zone": "Europe/Paris"}} for i in range(5)})
    engine.run()
    assert len(moons.kept) == 5 and not any(k.startswith("moon:") for k in mine()["deleted"])


def test_turned_off_they_stay_everywhere(window, moons, macs):  # noqa: F811
    engine, mine, other = macs
    other({"moon:n1": {"kind": "note", "title": "Note", "given": "Io", "what": {"text": "Milk"}}})
    window.store.settings["sync_moons"] = False
    engine.run()
    assert len(moons.kept) == 1
    assert not any(k.startswith("moon:") for part in ("items", "deleted") for k in mine()[part])
    other({}, gone=["moon:n1"])
    assert len(moons.kept) == 1


def test_only_so_many_pages_out_at_once(window, moons, match, monkeypatch):  # noqa: F811
    from browser import moons as module
    moons.kept.append(module.clean_moon({**match.moon, "id": "far", "away": True}))
    monkeypatch.setattr(module, "MOST", 1)
    moons.show_one("far")
    assert list(moons.windows) == [match.moon["id"]] and moons.kept[1]["away"]
    moons.put_away(match.moon["id"])
    moons.show_one("far")
    assert list(moons.windows) == ["far"]

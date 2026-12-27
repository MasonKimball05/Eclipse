"""Saved data across versions: what a newer Eclipse added comes through an older one whole, files from before still
open, and a copy's put by before a new version first touches anything."""
import json
import stat
import zipfile

import pytest

from browser import backup, saved_data, storage
from browser.models import Folder, Room, Space, Store, Tab

# (as 26.1.5's looked: icons were "emoji", history was in it, no Constellations)
OLD = {"version": 1, "active_space_id": "s1", "favorites": [{"id": "f1", "url": "https://a.example/", "title": "A"}],
       "spaces": [{"id": "s1", "name": "Home", "color": "#8b5cf6", "emoji": "🌙",
                   "pinned": [{"type": "folder", "id": "d1", "name": "Work", "children": [{"id": "t1", "url": "https://b.example/"}]}],
                   "today": [{"id": "t2", "url": "https://c.example/", "title": "C"}]}],
       "history": [{"url": "https://c.example/", "title": "C", "ts": 1}], "settings": {"sidebar_width": 300}}


def _newer():
    """The same from an Eclipse still to come: something it added at every level, and a kind of row there isn't yet."""
    d = json.loads(json.dumps(OLD))
    d["version"], d["windows"] = 7, [{"id": "w1"}]
    space = d["spaces"][0]
    space["schedule"] = {"from": 9}
    space["pinned"][0]["sort"] = "name"
    space["pinned"][0]["children"][0]["pip"] = [1, 2]
    space["today"].append({"type": "canvas", "id": "c1", "shapes": [{"x": 1}], "url": "https://d.example/"})
    d["favorites"][0]["badge"] = "dot"
    d["rooms"] = [{"id": "r1", "name": "Paper", "home": "s1", "front": "x", "pinned": [], "today": [], "goal": 5}]
    return d


def test_a_session_from_before_opens(qapp, tmp_path):
    path = tmp_path / "session.json"
    path.write_text(json.dumps(OLD))
    store = Store(path)
    assert store.spaces[0].icon == "🌙" and store.spaces[0].pinned[0].children[0].url == "https://b.example/"
    assert store.history[0]["title"] == "C" and store.settings["sidebar_width"] == 300
    store.save()
    saved = json.loads(path.read_text())
    assert "emoji" not in saved["spaces"][0] and "history" not in saved  # (moved to where they are now, not kept twice)


def test_what_a_newer_eclipse_added_is_saved_back(qapp, tmp_path):
    path, newer = tmp_path / "session.json", _newer()
    path.write_text(json.dumps(newer))
    for _ in range(2):  # (opened and saved twice: once more changes nothing)
        store = Store(path)
        store.spaces[0].today[0].title = "Renamed"
        store.save()
    saved = json.loads(path.read_text())
    space = saved["spaces"][0]
    assert saved["version"] == 7 and saved["windows"] == [{"id": "w1"}]
    assert space["schedule"] == {"from": 9} and space["pinned"][0]["sort"] == "name"
    assert space["pinned"][0]["children"][0]["pip"] == [1, 2] and saved["favorites"][0]["badge"] == "dot"
    assert saved["rooms"][0]["goal"] == 5 and space["today"][0]["title"] == "Renamed"
    canvas = space["today"][1]
    assert canvas["type"] == "canvas" and canvas["shapes"] == [{"x": 1}] and canvas["url"] == "https://d.example/"


def test_everything_saved_is_known(qapp, tmp_path):
    """A key saved but left out of KNOWN would come back twice: as it was, over what it's been changed to."""
    store = Store(tmp_path / "session.json")
    tab = Tab("https://a.example/", "A", custom_title="B")
    tab.scroll, tab.awake, tab.named = {"y": 1}, True, True
    folder = Folder("F", [tab], live={"kind": "feed"}, color="#fff", icon="ph.star")
    room = Room("r", "R", store, store.spaces[0].id)
    for thing in (tab, folder, Space("S", "#fff"), room):
        assert set(thing.to_dict()) <= thing.KNOWN and not thing.extra
    store.save()
    assert set(json.loads(store.path.read_text())) <= Store.KNOWN


def _session(root, name="One"):
    root.mkdir(parents=True, exist_ok=True)
    (root / "session.json").write_text(json.dumps({"spaces": [{"name": name, "pinned": [], "today": []}]}))


def test_a_copy_is_put_by_before_each_new_version(data_dir):
    assert saved_data.put_by("26.1.9.4") is None  # (a first launch: nothing yet)
    _session(data_dir)
    (data_dir / "extensions" / "x").mkdir(parents=True)
    (data_dir / "extensions" / "x" / "big.js").write_text("x")
    assert saved_data.put_by("26.1.9.4") is None
    made = saved_data.put_by("26.1.9.5")
    assert not [n for n in zipfile.ZipFile(made).namelist() if n.startswith("extensions")]
    assert stat.S_IMODE(made.stat().st_mode) & 0o077 == 0 or storage.os.name == "nt"
    assert saved_data.put_by("26.1.9.5") is None
    assert saved_data.put_by("26.1.9.4") is not None  # (gone back: the newer one's, put by)
    assert saved_data.put_by("26.1.9.5") is None  # (and forward again: it's been here, nothing new)


def test_only_the_last_few_are_kept(data_dir, monkeypatch):
    _session(data_dir)
    stamps = iter(f"2026-12-{n:02}-000000" for n in range(1, 9))
    monkeypatch.setattr(saved_data.time, "strftime", lambda _f: next(stamps))
    for n in range(6):
        saved_data.put_by(f"26.2.{n}.0")
    left = sorted(p.name for p in (data_dir / saved_data.FOLDER).glob("*.zip"))
    assert len(left) == saved_data.KEEP and left[-1].endswith("before 26.2.5.0.zip")


def test_one_restores_and_leaves_the_extensions_you_have(data_dir):
    _session(data_dir, "Before")
    made = saved_data.put_by("26.1.9.5")
    _session(data_dir, "After")
    (data_dir / "extensions" / "x").mkdir(parents=True)
    (data_dir / "extensions" / "x" / "m.json").write_text("{}")
    backup.stage(made)
    backup.apply_pending()
    assert "Before" in (data_dir / "session.json").read_text() and (data_dir / "extensions" / "x" / "m.json").exists()


def test_a_full_disk_never_stops_it_opening(data_dir, monkeypatch):
    _session(data_dir)

    def full(*_a, **_k):
        raise OSError("No space left on device")
    monkeypatch.setattr(backup, "create", full)
    assert saved_data.put_by_or_carry_on() is None
    assert not (data_dir / saved_data.VERSIONS).exists()  # (tried again next time)


def test_the_version_from_source_is_the_one_being_made():
    assert saved_data.number(saved_data.running())[:1] >= (26,)

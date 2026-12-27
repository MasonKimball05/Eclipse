"""A saved session with something damaged in it: Eclipse opens, with all the rest."""
import copy
import json

from browser import sound
from browser.models import Folder, Store, Tab


def saved(path) -> dict:
    store = Store(path)
    space = store.spaces[0]
    space.pinned = [Tab("https://example.com", "A"), Folder(name="F", children=[Tab("https://example.org", "B")], color="#3b82f6")]
    space.today = [Tab("https://example.net", "C"), Tab("https://example.edu", "D")]
    store.splits = [[t.id for t in space.today]]
    store.archive = [{"url": "https://a.example", "title": "x", "archived_at": 1.0}]
    store.history = [{"url": "https://b.example", "title": "x", "ts": 1.0}]
    store.settings["archive_after_hours"] = None  # (Never)
    store.save()
    store.save_history()
    return json.loads(path.read_text())


def places(found, at=()):
    if at:
        yield at
    for key, value in found.items() if isinstance(found, dict) else enumerate(found) if isinstance(found, list) else ():
        yield from places(value, (*at, key))


def test_a_sound_session_is_untouched(tmp_path):
    whole = saved(tmp_path / "session.json")
    assert sound.session(copy.deepcopy(whole)) == (whole, True)


def test_any_one_value_can_be_damaged(tmp_path):
    path = tmp_path / "session.json"
    whole = saved(path)
    for at in places(whole):
        for bad in ("x", None, [1, None], {"a": 1}, -3):
            hurt = copy.deepcopy(whole)
            there = hurt
            for key in at[:-1]:
                there = there[key]
            there[at[-1]] = bad
            for old in tmp_path.glob("session*"):
                old.unlink()
            path.write_text(json.dumps(hurt))
            store = Store(path)
            assert store.spaces and all(t.url + t.label for t in store.all_tabs()), at
            assert all(s.name.lower() and s.color.startswith(("#", "x")) and s.icon is not None for s in store.spaces) or bad == "x", at
            store.stale_today_tabs()
            store.save()


def test_only_the_damaged_tab_goes_and_the_file_is_kept(tmp_path):
    path = tmp_path / "session.json"
    whole = saved(path)
    whole["spaces"][0]["today"][0]["url"] = 5
    whole["settings"].update(sidebar_width="wide", my_own="kept")
    path.write_text(json.dumps(whole))
    store = Store(path)
    assert [t.title for t in store.spaces[0].today] == ["D"] and len(store.spaces[0].pinned) == 2 and len(store.spaces) == 2
    assert store.settings["sidebar_width"] == 250 and store.settings["my_own"] == "kept" and store.settings["archive_after_hours"] is None
    assert json.loads((tmp_path / "session.corrupt.json").read_text()) == whole


def test_lists_of_words_and_settings_with_nothing_in_them():
    given = {"page_index_skip": None, "adblock_allowed_sites": ["a.example", 3], "pinned_extensions": "x", "web_panel": None, "archive_after_hours": None}
    assert sound.settings(given) == {"adblock_allowed_sites": ["a.example"], "archive_after_hours": None}


def test_with_no_space_left_its_the_copy_before(tmp_path):
    from browser import storage
    path = tmp_path / "session.json"
    whole = saved(path)
    storage.previous_copy(path).write_text(json.dumps(whole))
    path.write_text(json.dumps({**whole, "spaces": "gone"}))
    assert len(list(Store(path).all_tabs())) == len(list(Store(storage.previous_copy(path)).all_tabs())) > 4

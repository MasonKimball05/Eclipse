"""Release Notes: one line a note in release_notes.NOTES."""
import re

import pytest

from browser import release_notes as rn


def test_every_note_is_under_a_part_there_is_and_says_something():
    found, known = rn.parse(rn.NOTES), {name for name, _, _ in rn.AREAS}
    assert found and all(re.fullmatch(r"\d+(\.\d+){3}", r["version"]) for r in found)
    numbers = [tuple(map(int, r["version"].split("."))) for r in found]
    assert numbers == sorted(set(numbers), reverse=True)  # (newest first, each once)
    for release in found:
        names = [a["name"] for a in release["areas"]]
        assert set(names) <= known and len(names) == len(set(names)), names
        for area in release["areas"]:
            assert any(area["notes"].values()), area["name"]
            assert all(len(n) > 10 for notes in area["notes"].values() for n in notes)


def test_the_parts_open_pages_settings_has():
    from browser.settings import PAGES
    assert {page for _, _, page in rn.AREAS if page} <= {key for key, *_ in PAGES}


def test_a_note_is_one_line_or_carries_on_and_a_slip_is_pointed_out():
    text = "# 1.0.0.0\n\n## Tabs\n+ One that\n  carries on.\n! Fixed.\n~ Changed.\n"
    notes = rn.parse(text)[0]["areas"][0]["notes"]
    assert notes == {"new": ["One that carries on."], "fixed": ["Fixed."], "changed": ["Changed."]}
    with pytest.raises(ValueError, match="line 4"):
        rn.parse("# 1.0.0.0\n\n## Tabs\n- An old bullet\n")


def test_the_makers_own_stay_on_the_makers_copy(monkeypatch):
    monkeypatch.setattr(rn, "NOTES", "# 1.0.0.0\n## Tabs\n+ [mine] About Homebase.\n## General\n+ For everyone.\n")
    assert [a["name"] for a in rn.releases(False)[0]["areas"]] == ["General"]
    assert rn.releases(True)[0]["areas"][0]["notes"]["new"] == ["About Homebase."]


def test_it_knows_which_version_it_was_updated_from_and_what_you_have_looked_at():
    class Store:
        settings, saves = {}, 0

        def schedule_save(self):
            self.saves += 1
    store = Store()
    rn.note_version(store, "1.0")
    assert rn.BEFORE not in store.settings  # (the first time: no telling)
    rn.note_version(store, "1.1")
    rn.note_version(store, "1.1")
    assert store.settings[rn.BEFORE] == "1.0" and store.saves == 2
    rn.mark_seen(store, "1.1", "Tabs")
    assert rn.seen(store.settings, "1.1") == {"Tabs"} and rn.seen(store.settings, "1.2") == set()

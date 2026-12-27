"""Moons scripts write: by Apple events, as Shortcuts sends them. And Moons left out of what's shared of the screen."""
import os

import pytest
from PyQt6.QtWidgets import QCheckBox

from browser import macos, moon_rules, moon_script
from browser import moons as module
from browser.scripting import SUITE, TO_POSITION
from live_helpers import wait_until
from test_moon_alerts import told  # noqa: F401  (a fixture)
from test_moons import match, moons  # noqa: F401  (fixtures)


@pytest.fixture
def ask(window, moons, monkeypatch):  # noqa: F811
    if not macos._objc:
        pytest.skip("macOS's Apple events")
    monkeypatch.setattr(window, "bring_to_front", lambda: pytest.fail("it came to the front"))
    moons.written.unwanted.clear()
    return lambda command, name=None, to=None: macos.ask_self(
        SUITE, command, {k: v for k, v in (("----", name), (TO_POSITION, to)) if v is not None})


def test_a_script_makes_writes_in_and_removes_its_own(window, moons, ask, told):  # noqa: F811
    note = moons.add("note", "Note", {"text": "Render"}, named_for="Render")  # (yours, called the same)
    ask("UpMn", "Render", "Frame 120 of 300\n40%\nScene 2")
    assert ask("LsMn") == ["Render"] and len(moons.kept) == 2
    moon = moons.kept[-1]
    made = moons.windows[moon["id"]]
    face = made.kind.widget.face
    assert (face["title"], face["big"], face["done"]) == ("Render", "Frame 120 of 300", 0.4)
    if shots := os.environ.get("NATIVE_SHOTS"):
        made.grab().save(f"{shots}/script.png")
    ask("UpMn", "render", "Done")  # (in any case: the same one)
    assert len(moons.kept) == 2 and made.kind.widget.face["big"] == "Done" and "done" not in made.kind.widget.face
    assert note.kind.what["text"] == "Render"
    # Told when it says what you asked to know of, out or hidden
    moons.alerts.turn(moon, True, moon_rules.worded("says", "Failed", "Done"))
    ask("UpMn", "Render", "Failed at 41%")
    assert [line for _, line in told] == ["It says “Failed”"]
    moons.alerts.looked(moon)
    moons.put_away(moon["id"])
    ask("UpMn", "Render", "Again 1%")
    ask("UpMn", "Render", "Failed at 2%")
    assert len(told) == 2 and moon["what"]["text"] == "Failed at 2%" and moon["away"]
    # Its number's remembered like any
    moons.show_one(moon["id"])
    moons.numbers.follow(moon, moon_rules.tracked(moon_rules.each("Failed at 2%")[0], "Failed at 2%"), "Failed at 2%")
    ask("UpMn", "Render", "Failed at 9%")
    assert [v for _, v in moons.numbers.of(moon)["seen"]] == [2, 9]
    ask("RmMn", "Render")
    assert ask("LsMn") in ([], None) and moons.kept == [note.moon]


def test_one_you_remove_stays_gone_while_the_script_goes_on(window, moons, ask, monkeypatch):  # noqa: F811
    ask("UpMn", "Build", "1%")
    moons.take_away(moons.kept[0]["id"])
    ask("UpMn", "Build", "2%")
    assert not moons.kept
    # Eclipse opened again, its script still going (it came back)
    monkeypatch.setattr(moons, "written", moon_script.Written(moons))
    ask("UpMn", "Build", "3%")
    assert not moons.kept
    window.store.settings[moon_script.REMOVED]["build"] -= 2 * moon_script.REMEMBERED_S  # (not days later)
    assert not moon_script.Written(moons).unwanted and not window.store.settings[moon_script.REMOVED]
    monkeypatch.setattr(moon_script, "QUIET_S", 0)  # (another day)
    ask("UpMn", "Build", "1%")
    assert len(moons.kept) == 1
    monkeypatch.undo()


def test_a_script_is_told_why_not(window, moons, ask, monkeypatch):  # noqa: F811
    with pytest.raises(macos.ScriptError, match="takes a name"):
        ask("UpMn", " ", "1%")
    monkeypatch.setattr(module, "MOST_NATIVE", 0)
    with pytest.raises(macos.ScriptError, match="remove one first"):
        ask("UpMn", "Build", "1%")


def test_left_out_when_you_share_your_screen(window, moons, monkeypatch):  # noqa: F811
    from browser.moon_settings import MoonsPage
    if not macos._cocoa():
        pytest.skip("macOS's")
    made = moons.add("clock", "Paris", {"zone": "Europe/Paris"})
    assert macos.in_pictures(made)  # (unless you ask)
    moons.set_unshared(True)
    try:
        assert not macos.in_pictures(made)
        other = moons.add("clock", "Tokyo", {"zone": "Asia/Tokyo"})
        assert wait_until(lambda: not macos.in_pictures(other), 2)
        made.set_pin("off" if made.moon["pin"] != "off" else "all")  # (macOS has a new window for it)
        assert wait_until(lambda: not macos.in_pictures(made), 2)
        moons.set_unshared(False)
        assert macos.in_pictures(made) and macos.in_pictures(other)
    finally:
        window.store.settings.pop(module.UNSHARED_SETTING, None)

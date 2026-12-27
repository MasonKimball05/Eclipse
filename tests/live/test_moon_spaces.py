"""Moons come back gently (a picture at once, their pages one after another), and can be in one Space only."""
import copy

import stat

import pytest
from PyQt6.QtCore import QPoint

from PyQt6.QtWidgets import QMenu

from browser import macos, storage
from browser import moons as module
from live_helpers import pause, wait_until
from test_moons import match, moons  # noqa: F401 (fixtures)


def there(moons, key):  # noqa: F811
    made = moons.windows.get(key)
    return made is not None and made.isVisible() and made.kind.there()


def another(moons, made):  # noqa: F811
    """A second Moon of the same piece."""
    return moons.add("page", "Another", copy.deepcopy(made.moon["what"]), 300, QPoint(200, 200))


def reopened(window, moons):  # noqa: F811
    """As when Eclipse opens again."""
    moons.close_all()
    window.feature("moons")._back()


@pytest.fixture
def two(window):
    """(this Space, another)"""
    here = window.store.active_space
    other = next(s for s in window.store.spaces if s is not here)
    yield here, other
    window.switch_space(here)


def go(window, moons, space):  # noqa: F811
    window.switch_space(space)
    assert wait_until(lambda: window.store.active_space_id == space.id and all(
        made.isVisible() != moons.elsewhere(made.moon) for made in moons.windows.values()), 4)
    pause(0.4)


def test_they_come_back_one_at_a_time_with_their_pictures(window, match, moons, monkeypatch):  # noqa: F811
    second = another(moons, match)
    keys = [m["id"] for m in moons.kept]
    assert wait_until(lambda: there(moons, keys[1]), 10)
    assert wait_until(lambda: all(moons.looks._path(k).exists() for k in keys), 5)  # (kept once it's all there)
    assert stat.S_IMODE(moons.looks._path(keys[0]).stat().st_mode) == 0o600
    size = second.size()
    reopened(window, moons)
    made = [moons.windows[k] for k in keys]
    # All there at once, as they last looked, with no page yet
    assert all(m.isVisible() and m.kind.waiting and m.kind.view is None and m.note.isHidden() for m in made)
    assert all(not m.kind.cover.isHidden() for m in made) and made[1].size() == size
    corner = made[0].body.grab().toImage()
    assert corner.pixelColor(corner.width() // 2, 16).name() == "#ffffff"  # (the board's white)
    ids, blinks = [int(m.winId()) for m in made], []
    monkeypatch.setattr(module.MoonWindow, "hideEvent", lambda self, event: blinks.append(self))
    # Then the first one's page, and the second's only after it
    loading = []
    assert wait_until(lambda: loading.append([m.kind.view is not None and not m.kind.there() for m in made])
                      or all(m.kind.there() for m in made), 15)
    assert [True, True] not in loading and [True, False] in loading and [False, True] in loading
    assert not moons._turns and not blinks and [int(m.winId()) for m in made] == ids  # (the same windows, up all along)
    monkeypatch.undo()
    if macos._cocoa():  # (its page was put in a window that was up)
        assert wait_until(lambda: all(macos.window_rounding(m)[:2] == (12.0, True) for m in made), 1)
        assert all(macos.collection_behavior(m) & 1 and not macos.hides_with_app(m) for m in made)


def test_one_that_doesnt_come_holds_up_no_other(window, match, moons, monkeypatch):  # noqa: F811
    another(moons, match)
    keys = [m["id"] for m in moons.kept]
    moons.kept[0]["what"]["selector"], moons.kept[0]["what"]["tag"] = "#nowhere", "ASIDE"
    moons._late.setInterval(700)
    reopened(window, moons)
    assert wait_until(lambda: there(moons, keys[1]), 10) and not moons.windows[keys[0]].kind.there()
    # One removed while it's its turn doesn't either
    moons._late.setInterval(60_000)
    reopened(window, moons)
    assert wait_until(lambda: moons._turn == keys[0], 3)
    moons.remove(keys[0])
    assert wait_until(lambda: there(moons, keys[1]), 10)


def test_pictures_go_with_their_moon_and_your_history(window, match, moons):  # noqa: F811
    key = match.moon["id"]
    path = moons.looks._path(key)
    assert wait_until(path.exists, 5)
    window.emit("history_cleared")
    assert not path.exists()
    moons.put_away(key)
    assert path.exists() and moons.look(match.moon) is not None
    moons.looks.held.clear()  # (Eclipse opened again: its card has it still)
    kept = moons.look(moons.kept[0])
    assert kept is not None and kept.devicePixelRatio() == window.devicePixelRatio()
    stray = path.with_name("0" * 32 + ".png")
    stray.write_bytes(path.read_bytes())
    window.feature("moons")._back()
    assert path.exists() and not stray.exists()
    moons.remove(key)
    assert not path.exists()
    odd = moons.looks._path("../../../elsewhere")
    assert odd.parent == storage.data_dir() / "moons"


def test_in_one_space_only(window, match, moons, two):  # noqa: F811
    here, other = two
    moon, view = match.moon, match.kind.view
    window.feature("moons").make_eclipse()
    everywhere = moons.kept[1]
    sub = next(a.menu() for a in match.fill_menu(QMenu(window)).actions() if a.text() == "Show In")
    acts = {a.text(): a for a in sub.actions() if a.text()}
    assert acts["Every Space"].isChecked() and f"Only {other.name}" in acts
    acts[f"Only {here.name}"].trigger()
    assert moon["space"] == here.id and match.isVisible()
    go(window, moons, other)
    assert not match.isVisible() and moons.windows[everywhere["id"]].isVisible()
    assert moons.here() == [everywhere] and not moons.hidden
    # Soon back: as it was, its page never let go
    go(window, moons, here)
    assert match.isVisible() and match.kind.view is view and there(moons, moon["id"]) and not moons._left
    if macos._cocoa():
        assert macos.window_rounding(match)[:2] == (12.0, True)
    # Hiding "all" there is only what's there
    go(window, moons, other)
    moons.set_hidden(True)
    assert everywhere["away"] and not moon["away"] and moons.hidden
    moons.set_hidden(False)
    assert not match.isVisible()
    # Sent to another Space, it goes, and you can follow it
    go(window, moons, here)
    moons.set_space(moon, other)
    assert not match.isVisible() and window.toasts[-1] == f"{module.called(moon)} is only in {other.name} now"
    window.toast_action()
    assert wait_until(match.isVisible, 3)


def test_away_from_its_space_a_while_its_page_is_let_go(window, match, moons, two, monkeypatch):  # noqa: F811
    here, other = two
    moon = match.moon
    moons.set_space(moon, here)
    go(window, moons, other)
    moons.let_pages_go()
    assert moon["id"] in moons.windows  # (not yet)
    monkeypatch.setattr(module, "STAYS", 0)
    moon["what"]["clicks"] = True
    moons.let_pages_go()
    assert moon["id"] in moons.windows  # (one you click in: never)
    moon["what"]["clicks"], reload = False, moon["what"]["reload"]
    moon["what"]["reload"] = 0
    moons.let_pages_go()
    assert moon["id"] in moons.windows  # (nor one that never reloads)
    moon["what"]["reload"] = reload
    moons.let_pages_go()
    assert moon["id"] not in moons.windows and not moons._leaving.isActive()
    # It still tells you when it changes
    assert not moons.glances.wanted(moon)
    moon["alert"] = True
    assert moons.glances.wanted(moon)
    moon["alert"] = False
    # Eclipse opened again in the other Space: nothing of it, till you're back; then its picture, then its page
    reopened(window, moons)
    assert not moons.windows
    go(window, moons, here)
    assert moons.windows[moon["id"]].note.isHidden() and wait_until(lambda: there(moons, moon["id"]), 10)


def test_a_timer_in_another_space_still_rings(window, moons, two, monkeypatch):  # noqa: F811
    import time
    from browser import moon_native
    here, other = two
    rung = []
    monkeypatch.setattr(moon_native, "ring", lambda _window, what, more=None: rung.append(what))
    window.feature("moons").make_typed("timer", {"seconds": 2, "until": 0, "left": 2, "label": ""})
    timer = moons.kept[0]
    timer["what"]["until"] = time.time() + 3
    moons.set_space(timer, here)
    go(window, moons, other)
    assert not moons.windows[timer["id"]].isVisible()
    assert wait_until(lambda: rung, 6)


def test_its_space_deleted_its_in_them_all(window, match, moons, two):  # noqa: F811
    here, other = two
    from browser.models import Space
    spare = Space("Spare", "#336699")
    window.store.spaces.append(spare)
    moons.set_space(match.moon, spare)
    assert not match.isVisible()
    window._delete_space_now(spare)
    assert match.moon["space"] is None and wait_until(match.isVisible, 3)


def test_passing_a_space_brings_nothing_out(window, match, moons, two):  # noqa: F811
    here, other = two
    moons.set_space(match.moon, here)
    window._set_active_space(other)
    window._set_active_space(here)
    assert match.isVisible()
    pause(0.5)
    assert match.isVisible() and not moons._left

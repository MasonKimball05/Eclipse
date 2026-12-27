"""The offer to move to Applications, in a real window (nothing's quit, opened or put in the real Applications)."""

import sys

import pytest

from browser import move_to_applications as move
from browser import prompts, release_update
from tests.live.conftest import wait_until
from tests.test_release_update import _app

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="a Mac's Applications folder")


@pytest.fixture
def mover(window, tmp_path, monkeypatch):
    monkeypatch.setattr(move, "folders", lambda: [tmp_path / "Applications"])
    (tmp_path / "Applications").mkdir()
    monkeypatch.setattr(release_update, "work_dir", lambda: tmp_path / "cache" / "update")
    make_copy = move.make_copy
    monkeypatch.setattr(move, "make_copy", lambda bundle: make_copy(bundle, check=lambda *_: None))
    feature = window.feature("move_to_applications")
    assert not feature.needed and not feature.commands()  # (a checkout: nothing to move)
    feature.bundle, feature.needed = _app(tmp_path / "disk", 5), True
    feature.started, feature.quits = [], []
    monkeypatch.setattr(feature, "_start", feature.started.append)
    monkeypatch.setattr(feature, "_quit", lambda: feature.quits.append(True))
    return feature


def _answer(monkeypatch, yes):
    asked = []

    def confirm(parent, title, text, on_yes, *, action="OK", destructive=False):
        asked.append((text, action))
        if yes:
            on_yes()
    monkeypatch.setattr(prompts, "confirm", confirm)
    return asked


def test_moving_puts_it_in_applications_and_opens_it_there(window, mover, monkeypatch, tmp_path):
    window.store.is_new = True
    shown = []
    asked = _answer(monkeypatch, yes=True)
    mover.ready()
    mover.after(lambda: shown.append("welcome"))
    assert wait_until(lambda: mover.quits, 8)
    there = tmp_path / "Applications" / "Eclipse.app"
    assert asked[0][1] == "Move and Reopen" and release_update.build_of(there) == 5
    assert len(mover.started) == 1 and mover.started[0][-3:] == ["/usr/bin/open", "-n", str(there)]
    # The welcome waits for the copy in Applications, which takes the first launch from there
    assert shown == [] and window.store.settings[move.OWED]
    window.store.is_new = False
    move.MoveFeature(window)
    assert window.store.is_new and move.OWED not in window.store.settings
    window.store.is_new = False


def test_an_older_one_is_swapped_and_a_newer_one_just_opened(window, mover, monkeypatch, tmp_path):
    asked = _answer(monkeypatch, yes=True)
    old = _app(tmp_path / "Applications", 4)
    mover.ask()
    assert wait_until(lambda: mover.quits, 8)
    assert "replaces the older" in asked[0][0] and mover.started[0][2] == release_update.SWAP
    assert release_update.build_of(old) == 4  # (only once this one has quit)
    release_update.shutil.rmtree(old)
    _app(tmp_path / "Applications", 6)
    mover.moving, mover.quits[:], mover.started[:] = False, [], []
    mover.ask()
    assert wait_until(lambda: mover.quits, 8)
    assert asked[1][1] == "Open It" and mover.started[0][-1].endswith("Applications/Eclipse.app")


def test_not_now_goes_on_with_the_welcome(window, mover, monkeypatch, tmp_path):
    _answer(monkeypatch, yes=False)
    shown = []
    mover.ready()
    mover.after(lambda: shown.append("welcome"))
    assert shown == []
    assert wait_until(lambda: shown == ["welcome"], 3)
    assert not mover.quits and not (tmp_path / "Applications" / "Eclipse.app").exists()
    assert [name for name, _icon, _do in mover.commands()] == ["Move Eclipse to Applications…"]


def test_a_copy_that_goes_wrong_says_so_and_stays_open(window, mover, monkeypatch):
    _answer(monkeypatch, yes=True)
    told = []
    monkeypatch.setattr(prompts, "tell", lambda parent, title, text, **_: told.append(text))
    monkeypatch.setattr(move, "make_copy", lambda bundle: (None, "Apple hasn't notarized it."))
    mover.ask()
    assert wait_until(lambda: told, 5)
    assert "notarized" in told[0] and not mover.quits and not mover.moving


def test_the_real_question_can_be_answered(window, mover, monkeypatch):
    """The Mac's own alert: its Move button, then its Cancel."""
    from browser import native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built")
    pages = []
    confirm = prompts.confirm
    monkeypatch.setattr(prompts, "confirm", lambda *a, **k: pages.append(confirm(*a, **k)) or pages[-1])
    shown = []
    mover.ask()
    mover.after(lambda: shown.append(True))
    page = pages[0]
    assert page is not None and page.id and mover.asking
    page.action.emit("button", {"index": 1})
    page.close()
    assert wait_until(lambda: shown, 5) and not mover.moving
    mover.ask()
    pages[1].action.emit("button", {"index": 0})
    pages[1].close()
    assert wait_until(lambda: mover.quits, 8)

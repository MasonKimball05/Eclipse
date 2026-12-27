"""Remember Its Number: only when asked, drawn along the Moon's foot, told of when it's the lowest yet, and forgotten."""
import os
import stat
import time

import pytest
from PyQt6.QtCore import QPointF
from PyQt6.QtWidgets import QMenu

from browser import moon_numbers, prompts
from live_helpers import pause, run_js, wait_until
from test_moon_alerts import told  # noqa: F401  (a fixture)
from test_moons import match, moons  # noqa: F401  (fixtures)


def items(menu):
    return {a.text(): a for a in menu.actions() if a.text()}


def its(made, window):
    return items(made.fill_menu(QMenu(window)))


def when(made, window):
    return items(items(made.fill_menu(QMenu(window)))["Tell Me When"].menu())


def score(made, value):
    """…and read, if it's not listened to (it's only read now and then)."""
    run_js(made.kind.view, f"document.querySelector('.score').textContent = {value!r}; 1", 0)
    if not made.kind.telling:
        made.kind.words = run_js(made.kind.view, "document.querySelector('.board').innerText", 0)


@pytest.fixture
def followed(window, moons, match, told):  # noqa: F811
    score(match, "$250")
    assert wait_until(lambda: "$250" in match.kind.words, 5)
    its(match, window)["Remember Its Number…"].trigger()
    assert match.moon["track"] and moons.numbers.of(match.moon)["seen"][0][1] == 250
    yield match


def test_only_when_asked_and_under_the_piece(window, moons, match, told):  # noqa: F811
    folder = moons.numbers._path(match.moon["id"])
    tall = match.height()
    score(match, "$250")
    assert wait_until(lambda: "$250" in match.kind.words, 5)
    assert match.moon["track"] is None and not folder.exists() and match.trail.isHidden()
    assert "Its Number Is the Lowest Yet" not in when(match, window)
    its(match, window)["Remember Its Number…"].trigger()
    assert match.height() == tall + moon_numbers.STRIP and match.body.height() == tall and not match.trail.isHidden()
    assert match.trail.y() == tall
    assert folder.exists() and stat.S_IMODE(os.stat(folder).st_mode) == 0o600
    assert "Reds" not in folder.read_text()  # (numbers, and none of its words)
    items(its(match, window)["Its Number"].menu())["Stop Remembering It"].trigger()
    assert match.height() == tall and match.trail.isHidden() and not folder.exists() and not match.kind.telling


def test_the_lowest_yet(window, moons, followed, told):  # noqa: F811
    made, moon = followed, followed.moon
    when(made, window)["Its Number Is the Lowest Yet"].trigger()
    assert moon["alert"] and moon["rule"]["when"] == "lowest" and "Its Number Is the Lowest Yet" in when(made, window)
    seen = lambda: [v for _, v in moons.numbers.of(moon)["seen"]]
    score(made, "$199")
    assert wait_until(lambda: told, 6) and told == [(f"{moon['given']} changed", "Lowest yet: $199")]
    if shots := os.environ.get("NATIVE_SHOTS"):
        made.grab().save(f"{shots}/numbers_news.png")
    moons.alerts.looked(moon)
    score(made, "$210")
    assert wait_until(lambda: seen() == [250, 199, 210], 6)
    score(made, "$0.00")  # (half put together)
    pause(1.5)
    assert seen() == [250, 199, 210] and len(told) == 1
    left, right = made.trail.words(moons.numbers.of(moon), time.time())
    assert (left, right) == ("Lowest $199", "Highest $250")
    if shots := os.environ.get("NATIVE_SHOTS"):
        now = time.time()
        moons.numbers.held[moon["id"]] = {"seen": [[now - 86400 * d, v] for d, v in ((30, 250), (24, 239), (17, 199), (9, 229), (2, 210))],
                                          "low": [now - 86400 * 17, 199], "high": [now - 86400 * 30, 250]}
        made.grab().save(f"{shots}/numbers.png")
        made._point_trail(QPointF(150, made.trail.y() + 20))
        made.grab().save(f"{shots}/numbers_at.png")


def test_loaded_again_put_away_and_brought_back(window, moons, followed, told):  # noqa: F811
    moon, key = followed.moon, followed.moon["id"]
    score(followed, "$199")
    assert wait_until(lambda: len(moons.numbers.of(moon)["seen"]) == 2, 6)
    assert not told  # (nothing asked to be told)
    moons.numbers.held.clear()  # (as when Eclipse opens)
    assert [v for _, v in moons.numbers.of(moon)["seen"]] == [250, 199]
    # Removed, its file goes; undone, it's as it was
    moons.take_away(key)
    assert not moons.numbers._path(key).exists()
    moons.bring_back()
    assert moons.numbers._path(key).exists() and len(moons.numbers.of(moon)["seen"]) == 2
    assert moons.windows[key].height() > moons.windows[key].body.height()
    # Hidden, it's still looked at now and then
    moons.put_away(key)
    assert moons.glances.wanted(moon)
    # Your history cleared, they go; it carries on from then
    window.feature("moons").history_cleared()
    assert not moons.numbers._path(key).exists() and moons.numbers.of(moon) is None and moon["track"]


def test_stopping_can_be_undone_and_which_is_asked(window, moons, followed, monkeypatch):  # noqa: F811
    moon, undo, asked = followed.moon, [], []
    when(followed, window)["Its Number Is the Highest Yet"].trigger()
    monkeypatch.setattr(window, "toast", lambda text, action=None, *a: undo.append(action))
    moons.numbers.stop(moon)
    assert moon["track"] is None and not moon["alert"] and moon["rule"] is None
    undo[-1]()
    assert moon["track"] and moon["alert"] and moon["rule"]["when"] == "highest" and moons.numbers.of(moon)
    score(followed, "$250 $199")
    assert wait_until(lambda: "$199" in followed.kind.words, 5)
    monkeypatch.setattr(prompts, "choose", lambda _p, _t, _s, buttons, then, **_k: asked.append(buttons) or then(0))
    moons.numbers.ask(moon)
    assert asked == [["$250", "$199"]]

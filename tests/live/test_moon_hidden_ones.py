"""Moons put away: what they still tell you, and what they remember."""
import time

import pytest

from browser import moon_kinds, storage
from live_helpers import pause, wait_until
from test_moon_alerts import told  # noqa: F401
from test_moon_numbers_live import followed  # noqa: F401
from test_moons import match, moons  # noqa: F401


def _made(moons, kind, what):  # noqa: F811
    moons.make_native(kind, what)
    return next(m for m in moons.kept if m["kind"] == kind)


def test_one_with_a_card_already_still_tells_you(window, moons, told):  # noqa: F811
    day = time.strftime("%Y-%m-%d", time.localtime(time.time() + 86400))
    moon = _made(moons, "countdown", {"day": day, "of": "The Trip"})
    moons.set_hidden(True)
    window.show_start_page()
    assert wait_until(lambda: moon["id"] in moons._live, 3) and not moons._live[moon["id"]].telling
    moons.set_hidden(False)
    moons.alerts.turn(moon, True)
    moons.set_hidden(True)
    assert wait_until(lambda: moon["id"] in moons._live and moons._live[moon["id"]].telling, 3)


def test_five_more_minutes_on_its_card(window, moons):  # noqa: F811
    moon = _made(moons, "timer", {"seconds": 60})
    moons.set_hidden(True)
    window.show_start_page()
    assert wait_until(lambda: moon["id"] in moons._live, 3)
    live = moons._live[moon["id"]]
    moon["what"].update(until=time.time() - 1, left=0.0)
    live.start()
    pause(0.2)
    moons._more(moon)
    assert live.left() > 290 and wait_until(lambda: live._timer.isActive(), 2)


def test_undoing_brings_back_numbers_that_werent_read_yet(window, moons, followed):  # noqa: F811
    moon = followed.moon
    path = moons.numbers._path(moon["id"])
    kept = dict(moons.numbers.of(moon))
    assert wait_until(path.exists, 3)
    moons.numbers.held.clear()  # (as Eclipse opens)
    moons.take_away(moon["id"])
    assert not path.exists()
    moons.bring_back()
    assert moons.numbers.of(next(m for m in moons.kept if m["id"] == moon["id"])) == kept and storage.read_json(path) == kept


def test_a_banner_says_what_its_from(moons):  # noqa: F811
    from browser.moon_alerts import Notice
    moon = _made(moons, "countdown", {"day": "2030-01-01", "of": "The Trip"})
    said = {kind: Notice(moons, {**moon, "kind": kind, "what": what}, "") for kind, what in
            (("countdown", moon["what"]), ("github", {"repo": "a/b"}), ("page", {"url": "https://example.com/a"}))}
    assert {k: (n.where, n.origin().host()) for k, n in said.items()} == {"countdown": ("Moons", ""), "github": ("", "github.com"), "page": ("", "example.com")}


def test_its_clock_goes_on_through_sleep(monkeypatch):
    assert moon_kinds.clock() >= time.monotonic() - 1
    first = moon_kinds.clock()
    time.sleep(0.01)
    assert moon_kinds.clock() > first


def test_a_pages_alert_isnt_shown(window, moons, match):  # noqa: F811
    page, said = match.kind.view.page(), []
    page.runJavaScript("alert('hello'); String(confirm('sure?'))", said.append)
    assert wait_until(lambda: said == ["false"], 5)

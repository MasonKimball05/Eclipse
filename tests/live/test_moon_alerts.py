"""Moons that tell you when they change: once, on the Moon and in Eclipse, and not for what isn't a change."""
import copy
import os

import pytest
from PyQt6.QtCore import QCoreApplication, QEvent
from PyQt6.QtWidgets import QApplication, QMenu

from browser import moon_kinds
from browser import moon_native as native
from live_helpers import pause, run_js, wait_until
from test_moons import match, moons  # noqa: F401 (fixtures)
from test_native_moons_live import FORECAST, PULL, RUN, SUMMARY, answers, make  # noqa: F401 (answers: a fixture)


@pytest.fixture
def told(window, moons, monkeypatch):
    """Every banner's (title, line)."""
    monkeypatch.setattr(moon_kinds, "SAID_MS", 300)
    monkeypatch.setattr(moon_kinds, "SETTLED_MS", 1200)
    monkeypatch.setattr(QApplication, "alert", lambda *_args: None)
    said = []
    center = window.notifications
    present = center.present

    def presented(profile, notice):
        said.append((notice.title(), notice.message()))
        present(profile, notice)
    monkeypatch.setattr(center, "present", presented)
    yield said
    for banner in list(center._banners):
        center.dismiss(banner)


def choice(made, window):
    """What turns it on (or, on already, off)."""
    act = next((a for a in made.fill_menu(QMenu(window)).actions() if a.text().startswith("Tell Me")), None)
    if act is not None and act.menu() is not None:  # (a piece of a page: you can say what counts)
        return next(a for a in act.menu().actions() if a.text() == ("Never" if made.moon["alert"] else "It Changes"))
    return act


def test_a_piece_of_a_page(window, moons, match, told):
    moon, page = match.moon, lambda text: run_js(match.kind.view, text + "; 1", 0)
    page("goal()")
    pause(0.8)
    assert not told and not match.mark.isVisible()  # (not asked to)
    choice(match, window).trigger()
    assert moon["alert"] and wait_until(lambda: moon["id"] in moons.alerts.said, 5)
    page("goal()")
    assert wait_until(lambda: told, 4)
    assert told == [(f"{moon['given']} changed", "“1” → “2”")]
    assert match.mark.isVisible() and match.mark.line == "“1” → “2”"
    if shots := os.environ.get("NATIVE_SHOTS"):
        match.grab().save(f"{shots}/moon_alert.png")
    page("goal()")  # (again, before you've looked: only the mark says so)
    assert wait_until(lambda: match.mark.line == "“2” → “3”", 4) and len(told) == 1
    QCoreApplication.sendEvent(match, QEvent(QEvent.Type.Leave))
    assert not match.mark.isVisible() and not moons.alerts.news
    page("goal()")
    assert wait_until(lambda: len(told) == 2, 4)
    # Loaded again, it says 0 again: one change, not one for its being blank meanwhile
    moons.alerts.looked(moon)
    match.kind.reload()
    assert wait_until(lambda: len(told) == 3, 8) and told[-1][1] == "“4” → “0”"
    moons.alerts.looked(moon)
    match.kind.reload()
    pause(2.5)
    assert len(told) == 3  # (and the same as it was is none)
    # Rested, it's loaded again to see
    match.kind.what["moves"] = match.kind.lively = False
    match.kind.rest()
    assert wait_until(lambda: match.kind.resting or match.kind.rest() or match.kind.resting, 5)
    match.kind.reload()
    pause(2.5)
    assert len(told) == 3 and match.kind.view is not None
    moons.put_away(moon["id"])
    assert "seen" not in moon and "4" not in str({k: moon[k] for k in ("title", "alert")})
    moons.show_one(moon["id"])
    choice(moons.windows[moon["id"]], window).trigger()
    assert not moon["alert"]


def test_one_that_never_holds_still(window, moons, match, told, monkeypatch):
    monkeypatch.setattr(moon_kinds, "SAID_MS", 1500)
    monkeypatch.setattr(moon_kinds, "SAID_ANYWAY", 2)
    choice(match, window).trigger()
    assert wait_until(lambda: match.moon["id"] in moons.alerts.said, 6)
    run_js(match.kind.view, "setInterval(goal, 700); 1", 0)
    pause(1.4)
    assert not told
    assert wait_until(lambda: told, 6)


def test_a_short_one_says_it_when_pointed_at(window, moons, match, told):
    match.moon["alert"] = True
    run_js(match.kind.view, "document.querySelector('.board').style.cssText = 'height:16px;overflow:hidden;padding:10px'; 1", 0)
    assert wait_until(lambda: match.height() < 60, 4)
    moons.alerts.news[match.moon["id"]] = "“1” → “2”"
    moons.alerts.show(match.moon)
    assert match.glass.toolTip() == "“1” → “2”" and match.mark.isVisible()
    if shots := os.environ.get("NATIVE_SHOTS"):
        match.grab().save(f"{shots}/moon_alert_short.png")
    moons.alerts.looked(match.moon)
    assert not match.glass.toolTip()


def test_a_picture_has_nothing_to_tell(window, moons, match):
    match.moon["what"]["text"] = ""
    assert not choice(match, window).isEnabled()


def test_a_build(window, moons, answers, told):
    said, _asked = answers
    checks = lambda *states: {**PULL, "statusCheckRollup": [
        {**RUN, "name": f"check{i}", **({"status": "IN_PROGRESS", "conclusion": ""} if state == "running" else
                                        {"conclusion": state})} for i, state in enumerate(states)]}
    said["gh "] = checks("running", "running")
    made = make(moons, "github", {"repo": "a/b", "pull": 3})
    choice(made, window).trigger()

    def now(answer):
        said["gh "] = answer
        made.kind.poll()
        return len(told)
    assert now(checks("SUCCESS", "running")) == 0  # (still going)
    assert now("GitHub didn't answer") == 0
    assert now(checks("SUCCESS", "SUCCESS")) == 1 and told[-1][1] == "Checks passed · Approved"
    moons.alerts.looked(made.moon)
    assert now(checks("running", "running")) == 1
    assert now(checks("FAILURE", "running")) == 2 and told[-1][1] == "check0 failed · Approved"
    moons.alerts.looked(made.moon)
    assert now(checks("FAILURE", "SUCCESS")) == 2  # (that's known)
    assert now({**checks("SUCCESS"), "state": "MERGED"}) == 3 and told[-1][1] == "Merged"


def test_hidden_it_still_tells(window, moons, answers, told):
    said, asked = answers
    said["/api/v2/summary.json"] = SUMMARY
    made = make(moons, "status", {"url": "https://status.example.com"})
    choice(made, window).trigger()
    again = moons.add("status", "Acme", {"url": "https://status.example.com"}, named=made.moon)
    assert again.moon["alert"] and again.moon["given"] == made.moon["given"]  # (as when one takes another's place)
    moons.remove(again.moon["id"])
    made.kind._show("Pages")
    made.kind._show("")
    made.kind.poll()
    assert not told  # (you did that)
    moons.put_away(made.moon["id"])
    kind = moons.kind_of(made.moon["id"])
    moons.stop_live()  # (the start page is gone)
    assert moons.kind_of(made.moon["id"]) is kind and kind.going
    well = copy.deepcopy(SUMMARY)
    well.update(status={"indicator": "none", "description": "All Systems Operational"}, incidents=[],
                components=[{"name": "API", "status": "operational"}])
    said["/api/v2/summary.json"] = well
    kind.poll()
    assert [line for _title, line in told] == ["All Working"]
    if shots := os.environ.get("NATIVE_SHOTS"):
        from browser.moon_cards import MoonCard
        card = MoonCard(moons, made.moon, kind)
        card.grab().save(f"{shots}/card_alert.png")
        assert "All Working" in card.toolTip()
        card.deleteLater()
    moons.show_one(made.moon["id"])
    back = moons.windows[made.moon["id"]]
    assert back.mark.isVisible() and not kind._on and back.kind is not kind  # (only one of them asks)
    moons.remove(made.moon["id"])
    assert not moons.alerts.news and not moons.alerts.said


def test_weather_tells_of_the_sky_and_a_clock_of_nothing(window, moons, answers, told):
    said, _asked = answers
    said["forecast"] = FORECAST
    made = moons.add("weather", "Boston", {"place": "Boston", "lat": 42.36, "lon": -71.06, "unit": "F"})
    choice(made, window).trigger()
    warmer = copy.deepcopy(FORECAST)
    warmer["current"]["temperature_2m"] = 50
    said["forecast"] = warmer
    made.kind.poll()
    assert not told
    warmer["current"]["weather_code"] = 61
    made.kind.poll()
    assert told[-1][1] == "Rain, 50°"
    clock = make(moons, "clock", {"zone": "Asia/Tokyo"})
    assert choice(clock, window) is None


def test_an_eclipse_tells_the_day_before_and_as_it_happens(window, moons, told, monkeypatch):
    from datetime import timedelta
    from browser import eclipse_days
    made = make(moons, "eclipse", {})
    kind, one = made.kind, eclipse_days.next_eclipse(eclipse_days.datetime.now(eclipse_days.timezone.utc))[1]
    look, say, now = kind.look, kind._say, [one.at - timedelta(days=9)]
    kind.look, kind._say = lambda _now=None: look(now[0]), lambda: say(now[0])
    tell = choice(made, window)
    assert tell.text() == "Tell Me the Day Before, and as It Happens"
    tell.trigger()
    kind.start()
    assert not told
    now[0] = one.at - timedelta(hours=24, minutes=1)  # (not at midnight)
    kind.start()
    assert not told
    now[0] = one.at - timedelta(days=1)
    kind.start()
    assert len(told) == 1 and told[0][1].startswith(f"{one.kind.title()} solar eclipse tomorrow at ") and made.mark.isVisible()
    now[0] = one.at - timedelta(minutes=50)
    moons.alerts.said.clear()  # (Eclipse opened again)
    kind.start()
    assert len(told) == 1  # (and the first isn't looked at: the next has its banner all the same)
    now[0] = one.at
    kind.start()
    assert len(told) == 2 and told[1][1] == f"{one.kind.title()} solar eclipse now, {one.where}"
    opened = []
    monkeypatch.setattr(window, "open_url", lambda url, *_a, **_k: opened.append(url))
    monkeypatch.setattr(window, "bring_to_front", lambda: None)
    kind.open()
    assert opened == [one.page] and 0 < kind._timer.interval() <= 60_100
    next(a for a in made.fill_menu(QMenu(window)).actions() if a.text() == "Only Total Eclipses").trigger()
    assert made.moon["what"]["total"]
    # Opened only on the day: that's told then
    made.moon["what"].update(total=False, told="")
    now[0] = one.at - timedelta(minutes=50)
    kind.start()
    assert len(told) == 3 and " solar eclipse to" in told[2][1]

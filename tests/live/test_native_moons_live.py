"""Moons with no page in them, in their windows: what they show, when they can't ask, and where they're offered."""
import os
import time

import pytest
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QMenu

from browser import moon_native as native
from live_helpers import open_page, pause, wait_until
from test_moons import match, moons  # noqa: F401 (fixtures)

SUMMARY = {"page": {"name": "Acme"}, "status": {"indicator": "major", "description": "Partial System Outage"},
           "components": [{"name": "Git Operations", "status": "operational"},
                          {"name": "Pages", "status": "degraded_performance"}, {"name": "API", "status": "major_outage"}],
           "incidents": [{"name": "API requests are failing"}]}
RUN = {"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SUCCESS", "detailsUrl": ""}
PULL = {"title": "A better thing", "state": "OPEN", "isDraft": False, "reviewDecision": "APPROVED", "mergeable": "MERGEABLE",
        "statusCheckRollup": [{**RUN, "name": "macos"}, {**RUN, "name": "windows", "conclusion": "FAILURE"},
                              {**RUN, "name": "lint", "status": "IN_PROGRESS", "conclusion": ""}]}
FORECAST = {"current": {"temperature_2m": 38.6, "weather_code": 2, "is_day": 0},
            "daily": {"temperature_2m_max": [43.1], "temperature_2m_min": [29.6]}}


@pytest.fixture
def answers(monkeypatch):
    """What's asked, answered here: {part of the address, or "gh": the answer, or why there's none}."""
    said, asked = {}, []

    def answer(what, done):
        asked.append(what)
        found = next((a for part, a in said.items() if part in what), "it didn't answer")
        done(None, found) if isinstance(found, str) else done(found, None)
    monkeypatch.setattr(native, "ask_json", lambda browser, url, done: answer(url, done))
    monkeypatch.setattr(native, "ask_gh", lambda parent, args, done: answer("gh " + " ".join(args), done))
    monkeypatch.setattr(native, "find_tool", lambda name: "/usr/bin/true")
    return said, asked


def make(moons, kind, what):
    before = set(moons.windows)
    moons.make_native(kind, what)
    made = [w for key, w in moons.windows.items() if key not in before]
    assert len(made) == 1
    if shots := os.environ.get("NATIVE_SHOTS"):
        pause(0.3)
        made[0].body.grab().save(f"{shots}/native_{kind}.png")
    return made[0]


def items(made, window):
    return [a.text() for a in made.fill_menu(QMenu(window)).actions() if a.text()]


def test_a_status_page(window, moons, answers):
    said, asked = answers
    said["/api/v2/summary.json"] = SUMMARY
    made = make(moons, "status", {"url": "https://status.example.com"})
    face = made.body.face
    assert (face["title"], face["big"], face["tone"], face["small"]) == \
        ("Acme", "Partial System Outage", "bad", "API requests are failing")
    assert face["rows"] == [("bad", "API", "Down"), ("busy", "Pages", "Slow")]  # (the worst first)
    assert "API: Down" in made.body.accessibleName() and made.note.isHidden()
    assert not made.kind.PAGE and not hasattr(made.kind, "view")
    tall = made.height()
    made.kind._show("Git Operations")
    assert made.body.face["big"] == "Working" and made.height() < tall and made.moon["what"]["part"] == "Git Operations"
    assert "Show" in items(made, window)


def test_it_keeps_what_it_knew_when_it_cant_ask(window, moons, answers, monkeypatch):
    said, asked = answers
    said["/api/v2/summary.json"] = SUMMARY
    kind = make(moons, "status", {"url": "https://status.example.com"}).kind
    soon = kind._timer.interval()
    assert soon == kind.EVERY * 1000
    for wrong in ("it didn't answer", {"nothing": "of use"}, [1, 2], {"status": None}):
        said["/api/v2/summary.json"] = wrong
        kind.poll()
        assert kind.widget.face["big"] == "Partial System Outage" and kind.widget.face["small"].startswith("As of ")
    assert kind._timer.interval() == soon * 16  # (asked less and less often)
    said["/api/v2/summary.json"] = SUMMARY
    kind.poll()
    assert kind._timer.interval() == soon and kind.widget.face["small"] == "API requests are failing"
    monkeypatch.setattr(window.feature("power_saver"), "saving", True)
    kind.poll()
    assert kind._timer.interval() == soon * 4


def test_put_away_it_stops_asking(moons, answers):
    said, asked = answers
    said["/api/v2/summary.json"] = SUMMARY
    kind = make(moons, "status", {"url": "https://status.example.com"}).kind
    moons.set_hidden(True)
    assert not kind._timer.isActive()
    many = len(asked)
    moons.set_hidden(False)
    assert len(asked) == many + 1 and len(moons.windows) == 1


def test_a_status_page_that_isnt_one(window, moons, answers):
    moons.make_native("status", {"url": "https://status.example.com"})
    assert not moons.kept


def test_github_checks(moons, answers):
    said, asked = answers
    said["gh pr view 12"] = PULL
    made = make(moons, "github", {"repo": "acme/thing", "pull": 12})
    face = made.body.face
    assert (made.moon["title"], face["title"], face["big"], face["tone"]) == ("acme/thing #12", "thing #12", "1 Failing", "bad")
    assert face["small"] == "Approved · A better thing"
    assert face["rows"] == [("bad", "windows", ""), ("busy", "lint", "")]
    assert "windows: failed" in made.body.accessibleName() and made.kind._timer.interval() == 30_000  # (some running)
    said["gh pr view 12"] = {**PULL, "state": "MERGED"}
    made.kind.poll()
    assert made.body.face["big"] == "Merged" and made.kind._timer.interval() == 30_000


def test_a_repos_latest_commit(moons, answers):
    said, asked = answers
    commit = {"messageHeadline": "Tidy up", "statusCheckRollup": {"contexts": {"nodes": [{**RUN, "name": "macos"}]}}}
    said["owner=acme"] = {"data": {"repository": {"defaultBranchRef": {"name": "main", "target": commit}}}}
    made = make(moons, "github", {"repo": "acme/thing", "pull": 0})
    assert (made.body.face["big"], made.body.face["small"]) == ("Checks Passed", "main · Tidy up")
    commit["statusCheckRollup"] = None
    made.kind.poll()
    assert made.body.face["big"] == "No Checks" and made.kind._timer.interval() == 120_000


def test_not_signed_in_says_so(moons, answers):
    said, asked = answers
    said["gh "] = "sign in first: gh auth login"
    made = make(moons, "github", {"repo": "acme/thing", "pull": 0})
    assert not made.note.isHidden() and "gh auth login" in made.note.text()


def test_weather(window, moons, answers):
    said, asked = answers
    said["/v1/search"] = {"results": [{"name": "Portland", "admin1": "Oregon", "latitude": 45.52, "longitude": -122.67},
                                      {"name": "Portland", "admin1": "Maine", "latitude": 43.65, "longitude": -70.25}]}
    said["/v1/forecast"] = FORECAST
    made = make(moons, "weather", {"place": "Portland, Maine"})
    assert made.moon["what"]["lat"] == 43.65 and made.body.face["big"] == "39° Partly Cloudy"
    assert made.body.face["icon"] == "ph.cloud-moon" and made.body.face["small"] == "High 43° · Low 30°"
    made.kind._unit("C")
    assert "temperature_unit=celsius" in asked[-1] and made.moon["what"]["unit"] == "C"
    made.kind._unit("F")
    assert "temperature_unit=fahrenheit" in asked[-1]
    assert "Weather Data by Open-Meteo" in items(made, window)
    said["/v1/search"] = {}
    moons.make_native("weather", {"place": "Nowhere At All"})
    assert len(moons.kept) == 1


def test_a_timer(window, moons, monkeypatch):
    rung = []
    monkeypatch.setattr(native.Timer, "ring", lambda self: rung.append(1))
    window.feature("moons").make_typed("timer", {"seconds": 2, "left": 2})
    made = next(iter(moons.windows.values()))
    kind = made.kind
    assert made.body.face["big"] == "0:02" and made.moon["title"] == "2 sec timer"
    kind.open()  # (double-clicked: paused)
    left = kind.left()
    pause(0.4)
    assert kind.left() == left and "Paused" in made.body.face["small"] and not kind._timer.isActive()
    kind.open()
    assert wait_until(lambda: made.body.face["big"] == "Time's Up", 4) and rung == [1]
    pause(1.2)
    assert rung == [1] and not kind._timer.isActive()  # (once; and it isn't ticking for nothing)
    moons.set_hidden(True)
    moons.set_hidden(False)
    again = next(iter(moons.windows.values()))
    assert again.body.face["big"] == "Time's Up" and rung == [1]  # (it was up already: not said again)
    again.kind._more()
    assert again.body.face["big"] == "5:00" and again.moon["what"]["seconds"] == 300


def test_a_clock(moons):
    import datetime
    made = make(moons, "clock", {"zone": "Asia/Tokyo", "place": "Tokyo"})
    noon = datetime.datetime(2026, 7, 1, 3, 5, tzinfo=datetime.timezone.utc)
    assert made.kind.face(noon)["big"] == "12:05 PM" and made.kind.face(noon)["small"].startswith("Wednesday · ")
    assert 0 < made.kind._timer.interval() <= 60_100


def test_any_width_and_no_two_on_top_of_each_other(moons):
    made = [make(moons, "clock", {"zone": "Asia/Tokyo"}) for _ in range(8)]
    assert not any(a.geometry().intersects(b.geometry()) for n, a in enumerate(made) for b in made[n + 1:])
    one = made[0]
    tall = one.height()
    one.moon["width"] = 460
    one.fit()
    assert one.width() == 460 and abs(one.height() - 2 * tall) <= 1 and one.body.width() == 460


def test_room_is_left_for_ones_still_asking(moons, monkeypatch):
    waiting = []
    monkeypatch.setattr(native, "ask_json", lambda browser, url, done: waiting.append(done))
    for _ in range(4):
        moons.add("status", "Acme", {"url": "https://status.example.com", "name": "Acme"})
    for done in waiting:
        done({**SUMMARY, "components": [{"name": f"Part {n}", "status": "major_outage"} for n in range(9)]}, None)
    made = list(moons.windows.values())
    assert len(made) == 4 and made[0].height() > 150
    assert not any(a.geometry().intersects(b.geometry()) for n, a in enumerate(made) for b in made[n + 1:])


def test_typed_in_the_command_bar(window, moons, monkeypatch):
    bar = window.command_bar
    window.feature("moons")._type("timer")
    assert bar.input.text() == "timer " and not bar.input.hasSelectedText()
    QTest.keyClicks(bar.input, "10")  # (after it: what was put there isn't replaced)
    assert bar.input.text() == "timer 10"
    pause(0.3)
    rows = window.gather("command_results", bar, "timer 10", set())
    row = next(r for r in rows if r.badge == "Moon")
    assert row.title == "10 min timer"
    bar.close_bar() if hasattr(bar, "close_bar") else bar.hide()
    row.run()
    made = next(iter(moons.windows.values()))
    assert made.body.face["big"] == "10:00" and made.moon["what"]["until"] > time.time() + 598


def test_a_piece_of_a_page_it_knows_is_offered_without_its_page(window, moons, match, answers):  # noqa: F811
    said, asked = answers
    said["/api/v2/summary.json"] = SUMMARY
    assert native.StatusPage.OFFER not in items(match, window)
    match.moon["what"].update(url="https://status.example.com/", text="Git Operations ? Normal")
    offered = next(a for a in match.fill_menu(QMenu(window)).actions() if a.text() == native.StatusPage.OFFER)
    place = [match.x(), match.y()]
    offered.trigger()
    assert [m["kind"] for m in moons.kept] == ["status"]
    made = next(iter(moons.windows.values()))
    assert made.moon["what"]["part"] == "Git Operations" and made.body.face["title"] == "Acme · Git Operations"
    assert made.moon["place"] == place


def test_offered_only_where_it_works(window, site, moons, match, answers, monkeypatch):  # noqa: F811
    said, asked = answers
    feature, toasts = window.feature("moons"), []
    monkeypatch.setattr(window, "toast", lambda text, action=None, label="Undo": toasts.append((label, action)))
    # A site with no status to read: asked once, and nothing offered
    match.moon["what"].update(url="https://status.example.com/", text="Git Operations ? Normal")
    feature._say_made(match.moon)
    assert [label for label, _action in toasts] == ["Undo"] and native.StatusPage.OFFER not in items(match, window)
    assert len(asked) == 1
    # One that has: offered at once, and swapped by the button
    moons._sites.clear()
    said["/api/v2/summary.json"] = SUMMARY
    feature._say_made(match.moon)
    label, action = toasts[-1]
    assert label == native.StatusPage.OFFER
    action()
    assert [(m["kind"], m["what"].get("part")) for m in moons.kept] == [("status", "Git Operations")]


def test_many_parts_picked_together_are_the_whole_page(match):  # noqa: F811
    from browser.moons import native_for
    match.moon["what"].update(url="https://status.example.com/", text="Git Operations ? Normal", size=[800, 1400])
    assert native_for(match.moon)[1]["text"] == ""
    match.moon["what"]["size"] = [374, 155]
    assert native_for(match.moon)[1]["text"] == "Git Operations ? Normal"


def test_on_github_its_in_the_menu_not_pushed(window, moons, match, answers, monkeypatch):  # noqa: F811
    toasts = []
    monkeypatch.setattr(window, "toast", lambda text, action=None, label="Undo": toasts.append(action))
    match.moon["what"]["url"] = "https://github.com/acme/thing"  # (it could be the stars you picked)
    window.feature("moons")._say_made(match.moon)
    assert toasts == [None] and native.GitHubChecks.OFFER in items(match, window)


def test_a_timer_rings_while_moons_are_put_away(window, moons, monkeypatch):
    rung = []
    monkeypatch.setattr(native, "ring", lambda browser, what, more=None: rung.append(what["seconds"]))
    window.feature("moons").make_typed("timer", {"seconds": 1})
    moons.set_hidden(True)
    assert wait_until(lambda: rung == [1], 4) and not moons._alarm.isActive()
    moons.set_hidden(False)
    pause(0.2)
    assert rung == [1]


def test_in_the_command_bar_only_when_asked_for(window, moons):
    bar = window.command_bar
    bar.mode = "new"
    rows = lambda typed: [r.title for r in window.gather("command_results", bar, typed, set()) if r.badge == "Moon"]
    assert rows("moon")[:8] == ["New Moon…", "New Timer Moon", "New Weather Moon", "New Clock Moon", "New Note Moon",
                                "New Countdown Moon", "New Downloads Moon", "New Eclipse Moon"]  # (and the next event: test_moons_of_yours.py)
    assert rows("weat") == ["New Weather Moon"] and rows("weather boston") == ["Weather in Boston"]
    assert rows("countdown Trip Jan 15") == ["Countdown to Trip"] and rows("coun") == ["New Countdown Moon"]
    assert not any(map(rows, ("ne", "new", "on", "er", "clo", "cou", "countdown to extinction")))


def test_really_asked(window, site, moons):
    """Over the network, from the test site: a page that isn't there, and one that isn't JSON."""
    got = []
    native.ask_json(window, f"{site}/nothing.json", lambda data, why: got.append((data, why)))
    native.ask_json(window, f"{site}/moon.html", lambda data, why: got.append((data, why)))
    native.ask_json(window, "http://example.com/x.json", lambda data, why: got.append((data, why)))
    assert wait_until(lambda: len(got) == 3, 10)
    assert got[0] == (None, "it isn't a secure address") and all(data is None and why for data, why in got)

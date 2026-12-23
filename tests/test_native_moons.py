"""The Moons with no page in them: what each makes of what it's told, and what's typed for one. (In their windows:
live/test_native_moons_live.py.)"""
import json
import time

import pytest

from browser import moon_native as native
from browser.moon_native import GitHubChecks, StatusPage, Timer, clock_text, latest_checks, timer_seconds, typed_moon
from browser.moons import MOST, MOST_NATIVE, clean_moon, full, native_at, native_for


@pytest.fixture(autouse=True)
def gh(monkeypatch):
    monkeypatch.setattr(native, "find_tool", lambda name: "/usr/bin/true")


def test_records_are_kept_and_put_right():
    good = {"status": {"url": "https://www.githubstatus.com/history?x=1", "name": "GitHub", "part": "Pages"},
            "github": {"repo": "python/cpython", "pull": 12}, "weather": {"place": "Boston", "lat": 42.358, "lon": -71.06},
            "timer": {"seconds": 600, "left": 30}, "clock": {"zone": "Asia/Tokyo"}, "eclipse": {"total": True}}
    for kind, what in good.items():
        moon = clean_moon({"kind": kind, "title": "x", "what": what})
        assert moon is not None and clean_moon(json.loads(json.dumps(moon))) == moon, kind
    assert clean_moon({"kind": "status", "what": good["status"]})["what"]["url"] == "https://www.githubstatus.com"
    assert clean_moon({"kind": "clock", "what": good["clock"]})["what"]["place"] == "Tokyo"
    assert clean_moon({"kind": "weather", "what": good["weather"]})["what"]["lat"] == 42.36  # (no nearer than that)


@pytest.mark.parametrize("kind, what", [
    ("status", {"url": "http://status.example.com"}), ("status", {"url": "file:///etc/passwd"}), ("status", None),
    ("github", {"repo": "--help/x"}), ("github", {"repo": "a/b/c"}), ("github", {"repo": "a/b; rm"}),
    ("weather", {"place": "X", "lat": 200, "lon": 0}), ("weather", {"place": "X", "lat": True, "lon": 0}),
    ("weather", {"place": "X", "lat": float("nan"), "lon": 0}), ("timer", {"seconds": 0}),
    ("timer", {"seconds": float("inf")}), ("timer", {"seconds": "10"}), ("clock", {"zone": "../../etc/passwd"}),
    ("clock", {"zone": 4}), ("clock", {})])
def test_what_isnt_one_is_left_out(kind, what):
    assert clean_moon({"kind": kind, "what": what}) is None


def test_yours_are_put_right():
    clean = lambda kind, what: (clean_moon({"kind": kind, "what": what}) or {}).get("what")
    assert clean("note", {"text": "a\0b\nc", "x": 1}) == {"text": "ab\nc"} and clean("note", {}) == {"text": ""}
    assert len(clean("note", {"text": "x" * 9000})["text"]) == 4000
    assert clean("downloads", {"file": "secret.pdf"}) == {}
    assert clean("event", {"told": "a" * 99, "title": "Dentist"}) == {"told": "a" * 16}
    assert clean("event", {"told": 5}) == {"told": ""}
    for kind in ("note", "downloads", "event"):
        assert clean(kind, None) is None and clean(kind, "x") is None and clean("note", {"text": 5}) is None


def test_pages_they_know():
    known = lambda url: (native_at(url) or [None])[0]
    for url in ("https://www.githubstatus.com/", "https://status.claude.com/history", "https://www.vercel-status.com",
                "https://acme.statuspage.io"):
        assert known(url) == "status", url
    assert native_at("https://github.com/python/cpython/pull/12/files") == ("github", {"repo": "python/cpython", "pull": 12})
    assert native_at("https://github.com/python/cpython") == ("github", {"repo": "python/cpython", "pull": 0})
    for url in ("https://example.com/status", "https://x.com/a/status/1", "https://github.com/settings/profile", ""):
        assert known(url) is None, url
    assert native_for({"kind": "timer", "what": {"seconds": 5}}) is None


def test_no_gh_no_github_moon(monkeypatch):
    monkeypatch.setattr(native, "find_tool", lambda name: None)
    assert native_at("https://github.com/python/cpython") is None


def test_pages_and_the_rest_are_counted_apart():
    pages, clocks = [{"kind": "page"}] * MOST, [{"kind": "clock"}] * MOST_NATIVE
    assert full(pages, "page") and not full(pages, "clock")
    assert full(clocks, "timer") and not full(clocks, "page")


@pytest.mark.parametrize("text, seconds", [
    ("10", 600), ("10 min", 600), ("1h 30m", 5400), ("1 hour and 5 minutes", 3900), ("90s", 90), ("1:30", 90),
    ("1:00:05", 3605), ("1.5h", 5400), ("0", None), ("ten", None), ("10 bananas", None), ("1:75", None), ("101h", None),
    ("", None), ("5 months", None)])
def test_how_long(text, seconds):
    assert timer_seconds(text) == seconds


def test_whats_typed():
    kind = lambda text: (typed_moon(text) or [None])[0]
    assert [kind(t) for t in ("timer 10", "25 min timer", "weather boston", "clock tokyo", "time in tokyo")] == \
        ["timer", "timer", "weather", "clock", "clock"]
    assert not any(map(kind, ("timer", "timer x", "my timer app", "clock nowhere", "real time clock", "boston", "")))
    assert typed_moon("note Buy milk")[:2] == ("note", {"text": "Buy milk"}) and typed_moon("note: x")[1] == {"text": "x"}
    assert not any(map(kind, ("release notes", "notes", "note", "notebook 5", "sticky note")))
    assert typed_moon("weather in Portland, Maine")[1] == {"place": "Portland, Maine"}


def test_time_left():
    assert [clock_text(s) for s in (0, 0.2, 59.1, 61, 3600)] == ["0:00", "0:01", "1:00", "1:01", "1:00:00"]
    late = clean_moon({"kind": "timer", "what": {"seconds": 60, "until": time.time() - 500}})
    assert late["what"]["until"] < time.time()
    assert Timer.clean({"seconds": 60, "until": time.time() + 1e9})["until"] is None


def test_parts_of_a_status_page_however_its_written():
    found = StatusPage.parts({"components": [{"name": "API", "status": "operational", "group": None},
                                             {"name": "Everything", "status": "operational", "group": True},
                                             {"name": None}, "odd", {"name": "Web", "status": 4}]})
    assert found == [("API", "operational"), ("Web", "4")]
    assert StatusPage.parts({}) == StatusPage.parts({"components": "no"}) == []


def test_a_check_run_again_counts_once():
    run = lambda n, end, name="macos": {"__typename": "CheckRun", "name": name, "status": "COMPLETED", "conclusion": end,
                                        "detailsUrl": f"https://github.com/a/b/actions/runs/{n}/job/1"}
    kept = latest_checks([run(12, "SUCCESS"), run(9, "FAILURE"), run(3, "FAILURE", "windows")])
    assert [(c["name"], c["conclusion"]) for c in kept] == [("macos", "SUCCESS"), ("windows", "FAILURE")]
    assert GitHubChecks.clean({"repo": "a/b", "pull": True})["pull"] == 0

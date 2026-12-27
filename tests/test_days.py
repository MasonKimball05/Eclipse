"""Days as people type them (days.py), and what a Countdown Moon says of one."""
import datetime

from browser import days
from browser.moon_native import Countdown, typed_moon
from browser.moon_panel import understood

TODAY = datetime.date(2026, 12, 23)


def test_a_day_and_what_its_for_either_way_round():
    for typed, name in (("Biology paper Jan 15", "Biology paper"), ("Jan 15, biology paper", "biology paper"), ("trip to Rome on January 15 2027", "trip to Rome"),
                        ("Exam 3 Jan 15", "Exam 3"), ("1/15 for the exam", "the exam"), ("essay due 15 jan", "essay"), ("Jan 15", ""), ("Trip: 2027-01-15", "Trip")):
        assert days.day_and_name(typed, TODAY) == ("2027-01-15", name), typed
    assert days.day_and_name("Trip", TODAY) == ("", "") == days.day_and_name("", TODAY)


def test_typed_for_a_countdown():
    kind, what, title, _icon = typed_moon("countdown to Trip Jan 15")
    assert kind == "countdown" and what["of"] == "Trip" and what["day"].endswith("-01-15") and title == "Countdown to Trip"
    assert typed_moon("days until Jan 15")[0] == "countdown" and typed_moon("countdown to extinction") is None
    assert understood("countdown", "Trip Jan 15")[0]["of"] == "Trip"
    assert "has gone" in understood("countdown", "Trip Jan 15 2020")[1] and "Put the day" in understood("countdown", "Trip")[1]


def test_what_isnt_a_countdown():
    assert Countdown.clean({"day": "2027-01-15"}) == {"day": "2027-01-15", "of": "", "paper": "", "told": ""}
    for what in (None, {}, {"day": 5}, {"day": "2027-02-30"}, {"day": "soon"}):
        assert Countdown.clean(what) is None

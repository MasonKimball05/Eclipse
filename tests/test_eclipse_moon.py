"""The Eclipse Moon: which is next, when, and how it's put."""
from datetime import datetime, timedelta, timezone

import pytest

from browser.eclipse_days import coming, eclipse_on, next_eclipse
from browser.moon_native import Eclipse
from browser.moons import ECLIPSE

at = lambda *when: datetime(*when, tzinfo=timezone.utc)


def test_the_list():
    ones = coming()
    assert len(ones) == 60 and [one.at for one in ones] == sorted(one.at for one in ones)
    # (never less than a lunar month apart, nor more than six and a bit)
    assert all(timedelta(days=29) < b.at - a.at < timedelta(days=180) for a, b in zip(ones, ones[1:]))
    for one in ones:  # (the same as the card in Settings has it)
        same = eclipse_on(one.at.date())
        assert (same.year, same.kind, same.page) == (one.at.year, one.kind, one.page) and same.where.endswith(one.where)


def test_the_next():
    last, one = next_eclipse(at(2026, 12, 22))
    assert last == at(2026, 8, 12, 17, 46) and one == (at(2027, 2, 6, 16, 0), "annular", "in Chile and Argentina",
                                                      "https://en.wikipedia.org/wiki/Solar_eclipse_of_February_6,_2027")
    assert next_eclipse(at(2026, 12, 22), total=True)[1].at == at(2027, 8, 2, 10, 7)
    assert next_eclipse(at(2027, 2, 6, 16, 30))[1] is one or next_eclipse(at(2027, 2, 6, 16, 30))[1] == one
    assert next_eclipse(at(2027, 2, 6, 16, 41))[1].at.month == 8
    assert next_eclipse(at(2060, 1, 1))[1] is None


class Moon(Eclipse):
    def __init__(self, total=False):
        self.what = {"total": total, "told": ""}


def test_how_its_put():
    moon, peak = Moon(), at(2027, 2, 6, 16, 0)
    face = lambda now: moon.look(now)[2]
    far = face(at(2026, 12, 22, 17))
    assert far["title"] == "Annular Eclipse" and far["big"] == f"{(peak.astimezone().date() - at(2026, 12, 22, 17).astimezone().date()).days} Days" and far["where"] == "In Chile and Argentina"
    assert far["small"].startswith(f"Feb {peak.astimezone().day}, 2027 at ") and far["sky"] == ("annular", 0.74)
    assert face(peak - timedelta(hours=2, minutes=5))["big"] in ("2 hr 5 min", "Tomorrow")  # (midnight's between, somewhere)
    assert face(peak - timedelta(minutes=41))["big"] == "41 min"
    assert face(peak)["big"] == "Now" and face(peak)["sky"] == ("annular", 1.0)
    assert face(at(2026, 8, 13))["sky"][1] < 0.02 and face(at(2060, 1, 1))["big"] == "After 2050"
    assert Moon(total=True).look(at(2026, 12, 22, 17))[2]["title"] == "Total Eclipse"


@pytest.mark.parametrize("typed, asks", [
    ("eclipse", True), ("next eclipse", True), ("when is the next eclipse?", True), ("solar eclipse", True),
    ("eclipse moon", True), ("eclipse ide", False), ("eclipse 2017", False), ("mitsubishi eclipse", False)])
def test_whats_typed(typed, asks):
    assert bool(ECLIPSE.fullmatch(typed)) is asks


def test_as_kept():
    assert Eclipse.clean({}) == {"total": False, "told": ""} == Eclipse.clean({"total": 1, "told": 4})
    assert Eclipse.clean(None) is None

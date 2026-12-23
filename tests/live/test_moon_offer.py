"""An Eclipse Moon is offered on the start page: once."""
import os
import time
from types import SimpleNamespace

import pytest

from browser import moon_offer
from live_helpers import open_page, pause, wait_until
from test_moons import moons  # noqa: F401 (a fixture)


@pytest.fixture
def offer(window, moons, monkeypatch):  # noqa: F811
    """The offer on the start page now, or None."""
    settings, content = window.store.settings, window.content
    monkeypatch.setattr(moon_offer, "storage", SimpleNamespace(throwaway=lambda: False))
    monkeypatch.setattr(moon_offer, "SEEN_MS", 200)
    settings.pop(moon_offer.SETTING, None)

    def now():
        content.empty.refresh()
        pause(0.05)
        return next((w for w in content.empty.column.findChildren(moon_offer.EclipseOffer) if not w.isHidden()), None)
    yield now
    settings.pop(moon_offer.SETTING, None)
    monkeypatch.undo()
    content.empty.refresh()


def test_added(window, moons, offer):  # noqa: F811
    if window.current_tab:
        window.show_start_page()
    row = offer()
    assert row is not None and wait_until(lambda: moon_offer.SETTING in window.store.settings, 2)
    assert time.time() - window.store.settings[moon_offer.SETTING] < 5
    if shots := os.environ.get("NATIVE_SHOTS"):
        pause(0.4)
        window.grab().save(f"{shots}/offer.png")
    row.add.click()
    assert [moon["kind"] for moon in moons.kept] == ["eclipse"] and offer() is None
    moons.remove(moons.kept[0]["id"])
    assert offer() is None  # (nor again)


def test_not_wanted(window, moons, offer):  # noqa: F811
    offer().close_btn.click()
    assert offer() is None and not moons.kept and window.store.settings[moon_offer.SETTING] == 1


def test_left_there_a_day(window, moons, offer):  # noqa: F811
    window.store.settings[moon_offer.SETTING] = time.time() - 3600
    assert offer() is not None
    for past in (time.time() - moon_offer.LASTS - 1, "odd", None, True):
        window.store.settings[moon_offer.SETTING] = past
        assert offer() is None


def test_made_another_way(window, moons, offer):  # noqa: F811
    window.feature("moons").make_eclipse()
    moons.remove(moons.kept[0]["id"])
    assert offer() is None


def test_behind_a_page_it_isnt_seen(window, site, offer):
    tab = open_page(window, f"{site}/article.html")
    offer()
    pause(0.6)
    assert moon_offer.SETTING not in window.store.settings
    window.close_tab(tab)

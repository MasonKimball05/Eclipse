"""What Eclipse tells Hop and other apps on Linux (linux_bus.py). The bus itself: tests/live/test_linux_bus_live.py."""

from types import SimpleNamespace

import pytest

from browser import linux_bus
from browser.models import FAVORITES, TODAY, Tab


@pytest.fixture
def feature():
    home, work = SimpleNamespace(id="s1", name="Home"), SimpleNamespace(id="s2", name="Work")
    tabs = [Tab("https://a.example/", "A", tab_id="t1"), Tab("https://b.example/", "B", tab_id="t2")]
    where = {"t1": (FAVORITES, None), "t2": (TODAY, work)}
    did = []
    store = SimpleNamespace(settings={}, spaces=[home, work], outer_space=work, all_tabs=lambda: iter(tabs),
                            locate=lambda t: where[t.id], find_tab=lambda i: next((t for t in tabs if t.id == i), None))
    window = SimpleNamespace(store=store, open_external=lambda u: did.append(("open", u)), did=did,
                             close_tab=lambda t: did.append(("close", t.id)), bring_to_front=lambda: did.append("front"),
                             switch_space=lambda s: did.append(("space", s.id)),
                             feature=lambda name: SimpleNamespace(_show=lambda t: did.append(("show", t.id))))
    return linux_bus.LinuxBusFeature(window)


def test_it_lists_tabs_and_spaces(feature):
    assert feature.tabs() == [{"id": "t1", "title": "A", "url": "https://a.example/", "space": ""},
                              {"id": "t2", "title": "B", "url": "https://b.example/", "space": "Work"}]
    assert [s["active"] for s in feature.spaces()] == [False, True]


def test_it_does_what_its_asked_and_says_when_it_cant(feature):
    assert feature.activate("t2") and feature.close("t1") and feature.switch("s1")
    assert feature.window.did == [("show", "t2"), ("close", "t1"), ("space", "s1"), "front"]
    assert not (feature.activate("gone") or feature.close("gone") or feature.switch("gone"))


@pytest.mark.parametrize("url, opens", [("https://example.com/a", True), ("HTTP://example.com", True), ("https://", False),
                                        ("file:///etc/passwd", False), ("javascript:alert(1)", False),
                                        ("eclipse-browser://space?name=Work", False), ("", False)])
def test_it_opens_web_pages_only(feature, url, opens):
    assert feature.open(url) is opens and bool(feature.window.did) is opens


def test_a_throwaway_profile_never_answers_for_yours(feature, monkeypatch, tmp_path):
    monkeypatch.setenv("ECLIPSE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(feature, "start", lambda: pytest.fail("on your own bus"))
    feature.ready()


def test_turned_off_its_not_there_to_ask(feature, monkeypatch):
    monkeypatch.setattr(linux_bus.storage, "throwaway", lambda: False)
    gone, started = [], []
    monkeypatch.setattr(feature, "start", lambda: started.append(1))
    feature.ready()
    feature.bus = SimpleNamespace(unregisterService=gone.append, unregisterObject=gone.append)
    feature.window.store.settings[linux_bus.SETTING] = False
    feature.setting_changed()
    assert started == [1] and gone == [linux_bus.NAME, linux_bus.PATH] and feature.bus is None

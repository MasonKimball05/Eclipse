"""New Moon…: every sort of Moon in one place, made or asked about there."""
import os

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from browser import moon_native as native
from browser import moon_panel, moons as moons_module
from browser.moon_yours import NextEvent
from live_helpers import open_page, pause, wait_until


def shot(panel, name):
    if folder := os.environ.get("NATIVE_SHOTS"):
        panel.grab().save(f"{folder}/{name}.png")


@pytest.fixture
def feature(window, monkeypatch):
    monkeypatch.setattr(moon_panel, "find_tool", lambda name: "/bin/gh")
    monkeypatch.setattr(native, "find_tool", lambda name: "/bin/gh")
    monkeypatch.setattr(native, "ask_gh", lambda parent, args, done: None)  # (nothing's asked of GitHub)
    monkeypatch.setattr(NextEvent, "can_be", classmethod(lambda cls, browser: False))
    feature = window.feature("moons")
    feature.moons.close_all(now=True)
    feature.moons.kept.clear()
    yield feature
    if feature.panel() is not None:
        feature.panel().close()
    for moon in list(feature.moons.kept):
        feature.moons.remove(moon["id"])
    feature.moons.removed.clear()


def opened(feature):
    feature.open_panel()
    panel = feature.panel()
    assert panel is not None and panel.isVisible()
    pause(0.3)
    return panel


kinds = lambda feature: [m["kind"] for m in feature.moons.kept]


def test_every_kind_is_there_and_the_ones_with_nothing_to_ask_are_made(window, site, feature):
    open_page(window, site + "/article.html")
    panel = opened(feature)
    assert list(panel.sorts) == ["timer", "weather", "clock", "countdown", "note", "downloads", "eclipse", "status", "github"]
    assert set(moons_module.NATIVE) - {"script"} == {kind for kind, _name, _face in moon_panel.SORTS}  # (a new kind has its place here; a script makes its own)
    assert panel.pick.isEnabled() and "127.0.0.1" in panel.page.text()
    shot(panel, "panel_1")
    feature.open_panel()
    assert feature.panel() is panel  # (only the one)
    for kind in ("downloads", "eclipse", "note"):
        opened(feature).sorts[kind].click()
        assert kinds(feature)[-1] == kind and wait_until(lambda: feature.panel() is None, 3)


def test_the_others_ask_and_say_whats_wrong(window, feature):
    panel = opened(feature)
    QTest.keyClick(panel.sorts["timer"], Qt.Key.Key_Return)
    assert panel.question.isVisible() and panel.lengths.isVisible() and panel.sorts["timer"].isChecked()
    panel.box.setText("soon")
    panel.make.click()
    assert "Try 10" in panel.says.text() and not feature.moons.kept
    pause(0.1)
    shot(panel, "panel_2")
    panel.sorts["clock"].click()
    assert not panel.lengths.isVisible() and not panel.sorts["timer"].isChecked() and panel.box.text() == ""
    panel.box.setText("nowhere at all")
    QTest.keyClick(panel.box, Qt.Key.Key_Return)
    assert "Nowhere At All" in panel.says.text() and not feature.moons.kept
    panel.box.setText("tokyo")
    QTest.keyClick(panel.box, Qt.Key.Key_Return)
    assert kinds(feature) == ["clock"] and feature.moons.kept[0]["what"]["zone"] == "Asia/Tokyo"
    panel = opened(feature)
    panel.sorts["timer"].click()
    panel.lengths.findChildren(type(panel.make))[1].click()
    assert kinds(feature) == ["clock", "timer"] and feature.moons.kept[1]["what"]["seconds"] == 600
    assert feature.moons.kept[1]["what"]["until"]  # (going)
    panel = opened(feature)
    panel.sorts["github"].click()
    panel.box.setText("a/b/c")
    panel.make.click()
    assert "owner/repo" in panel.says.text()
    panel.box.setText("octo/app")
    panel.make.click()
    assert feature.moons.kept[2]["what"] == {"repo": "octo/app", "pull": 0}


def test_an_answer_that_takes_a_while(window, feature, monkeypatch):
    waiting, toasts = [], []
    monkeypatch.setattr(native, "ask_json", lambda browser, url, done: waiting.append(done))
    monkeypatch.setattr(window, "toast", lambda text, *_a, **_k: toasts.append(text))
    panel = opened(feature)
    panel.sorts["weather"].click()
    panel.box.setText("atlantis")
    panel.make.click()
    assert not panel.make.isEnabled() and panel.make.text() == "Looking…" and len(waiting) == 1
    panel._answer()
    assert len(waiting) == 1  # (not asked twice)
    waiting.pop()({"results": []}, None)
    assert "Atlantis" in panel.says.text() and panel.make.isEnabled() and not toasts and feature.panel() is panel
    # Gone on to another sort: what comes of the first isn't said over it
    panel.make.click()
    panel.sorts["status"].click()
    waiting.pop()({"results": []}, None)
    assert "Atlantis" not in panel.says.text() and panel.make.isEnabled()
    # Closed meanwhile: said in the window instead
    panel.box.setText("status.example.com")
    panel.make.click()
    panel.close()
    pause(0.2)
    waiting.pop()(None, "it didn't answer")
    assert len(toasts) == 1 and "status" in toasts[0] and not feature.moons.kept


def test_the_page_youre_on(window, site, feature, monkeypatch):
    window.show_start_page() if window.current_tab else None
    panel = opened(feature)
    if window.current_tab is None:
        assert not panel.pick.isEnabled() and "Open a web page first" in panel.page.text()
    open_page(window, site + "/article.html")
    assert panel.pick.isEnabled()  # (it keeps up with the window)
    # As many as there can be: said, not found out after
    monkeypatch.setattr(moons_module, "MOST", 0)
    panel.refresh()
    assert not panel.pick.isEnabled() and "remove one first" in panel.page.text()
    monkeypatch.undo()
    monkeypatch.setattr(moons_module, "MOST_NATIVE", 0)
    panel.sorts["timer"].click()
    panel.refresh()
    assert panel.full.isVisible() and not any(s.isEnabled() for s in panel.sorts.values()) and not panel.question.isVisible()
    monkeypatch.undo()
    panel.refresh()
    picked = []
    monkeypatch.setattr(feature, "pick", lambda: picked.append(True))
    panel.pick.click()
    assert picked and wait_until(lambda: feature.panel() is None, 3)


def test_opened_from_the_menu_the_command_bar_and_the_start_page(window, feature):
    from browser.moon_cards import HiddenMoons
    view = next(a.menu() for a in window.menuBar().actions() if a.text().replace("&", "") == "View")
    names = [a.text() for a in view.actions()]
    assert "New Moon…" in names and "Make a Moon from This Page…" in names and not any("Timer Moon" in n for n in names)
    bar = window.command_bar
    bar.mode = "new"
    for typed in ("moon", "moo", "new moon", "new mo"):
        first = window.gather("command_results", bar, typed, set())[0]
        assert first.title == "New Moon…", typed
    first.run()
    assert wait_until(lambda: feature.panel() is not None, 2)
    feature.panel().close()
    assert wait_until(lambda: feature.panel() is None, 3)
    part = HiddenMoons(feature.moons, [])
    part.new.click()
    assert feature.panel() is not None

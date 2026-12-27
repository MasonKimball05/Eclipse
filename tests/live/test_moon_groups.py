"""See-through Moons, groups of them, and their page in Settings."""
import os

import sys

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel, QMenu, QPushButton

from browser import moons as module
from browser import motion, prompts, screens
from live_helpers import pause, wait_until
from test_moons import match, moons, pointer  # noqa: F401


def clock(moons, zone="Asia/Tokyo", title="Tokyo"):
    return moons.add("clock", title, {"zone": zone, "place": title})


@pytest.fixture
def three(moons):  # noqa: F811
    made = [clock(moons, *of) for of in (("Asia/Tokyo", "Tokyo"), ("Europe/Paris", "Paris"), ("Europe/London", "London"))]
    area = screens.area_at(made[0].pos(), made[0])
    for n, one in enumerate(made):
        one.moon["width"] = 160
        one.fit()
        one.move(area.topLeft() + QPoint(300, 200 + n * 120))
        one.settle()
    return made


def items(menu):
    return {a.text(): a for a in menu.actions() if a.text()}


def group_menu(made, window):
    menu = QMenu(window)
    return items(items(made.fill_menu(menu))["Group With"].menu())


def solid(made):
    return round(made.windowOpacity(), 1)


def drag(made, by):
    """By its middle, as the mouse would."""
    from_ = made.glass.rect().center()
    QTest.mousePress(made.glass, Qt.MouseButton.LeftButton, pos=from_)
    handle = made.glass.mapToGlobal(from_)
    for part in (0.5, 1):
        to = handle + QPoint(round(by.x() * part), round(by.y() * part))
        made.glass.mouseMoveEvent(moved(made.glass, to))
    QTest.mouseRelease(made.glass, Qt.MouseButton.LeftButton, pos=from_)


def moved(widget, to):
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QMouseEvent
    return QMouseEvent(QEvent.Type.MouseMove, QPointF(widget.mapFromGlobal(to)), QPointF(to), Qt.MouseButton.LeftButton,
                       Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)


# --- See-through ---------------------------------------------------------------------------------------------------

def test_see_through_till_its_pointed_at(window, moons):
    made = clock(moons)
    assert solid(made) == 1
    items(made.fill_menu(QMenu(window)))["See-Through Until You Point at It"].trigger()
    assert made.moon["clear"] and wait_until(lambda: solid(made) == module.FADED, 3)
    made._controls(True)
    assert wait_until(lambda: solid(made) == 1, 3)
    made._controls(False)
    assert wait_until(lambda: solid(made) == module.FADED, 3)
    # What it has to tell you is seen
    moons.alerts.news[made.moon["id"]] = "2 to 1"
    moons.alerts.show(made.moon)
    assert wait_until(lambda: solid(made) == 1, 3)
    moons.alerts.looked(made.moon)
    assert wait_until(lambda: solid(made) == module.FADED, 3)
    # Still so when Qt has made its window again, and once it's been hidden
    made.set_pin("app")
    pause(0.1)
    assert solid(made) == module.FADED
    moons.put_away(made.moon["id"])
    moons.show_one(made.moon["id"])
    again = moons.windows[made.moon["id"]]
    assert again.moon["clear"] and wait_until(lambda: solid(again) == module.FADED, 3)
    items(again.fill_menu(QMenu(window)))["See-Through Until You Point at It"].trigger()
    assert wait_until(lambda: solid(again) == 1, 3)


def test_picked_up_half_way_it_still_turns_solid(moons):
    made = clock(moons)
    made.set_clear(True)
    assert wait_until(lambda: solid(made) == module.FADED, 3)
    made._controls(True)
    motion.stop(made)  # (as pressing it does)
    assert wait_until(lambda: solid(made) == 1, 3)


def test_a_new_one_is_seen_before_it_fades(window, moons, pointer):  # noqa: F811
    window.store.settings[module.CLEAR_SETTING] = True
    made = clock(moons)
    assert made.moon["clear"] and wait_until(lambda: solid(made) == 1, 0.5)
    assert wait_until(lambda: solid(made) == module.FADED, 3)


def test_a_page_moon_is_see_through_with_its_page(match, moons):  # noqa: F811
    match.set_clear(True)
    assert wait_until(lambda: solid(match) == module.FADED, 3) and match.kind.there()


def test_pointed_at_while_another_app_is_in_front(window, moons, pointer, monkeypatch):  # noqa: F811
    from PyQt6.QtWidgets import QApplication
    front = [Qt.ApplicationState.ApplicationInactive]  # (Qt's told nothing of the pointer then)
    monkeypatch.setattr(QApplication, "applicationState", staticmethod(lambda: front[0]))
    made = clock(moons)
    made.set_clear(True)
    assert moons._pointing.isActive() and wait_until(lambda: solid(made) == module.FADED, 3)
    moons._pointing.blockSignals(False)
    pointer[0] = made.geometry().center()
    assert wait_until(lambda: made.over and solid(made) == 1, 3)
    pointer[0] = QPoint(-9999, -9999)
    assert wait_until(lambda: not made.over and solid(made) == module.FADED, 3)
    # Eclipse in front again, or none to point at: it isn't looked for
    front[0] = Qt.ApplicationState.ApplicationActive
    moons.app_state(front[0])
    assert not moons._pointing.isActive()
    front[0] = Qt.ApplicationState.ApplicationInactive
    moons.app_state(front[0])
    assert moons._pointing.isActive()
    moons.put_away(made.moon["id"])
    assert not moons._pointing.isActive()


# --- Groups --------------------------------------------------------------------------------------------------------

def test_grouped_from_the_menu_they_move_together(window, moons, three):
    tokyo, paris, london = three
    names = [module.called(m.moon) for m in three]
    group_menu(tokyo, window)[f"{names[1]} · Paris"].trigger()
    assert moons.mates(tokyo.moon) == [tokyo.moon, paris.moon] and moons.mates(london.moon) == [london.moon]
    assert group_menu(paris, window)[f"{names[0]} · Tokyo"].isChecked()
    at = [m.pos() for m in three]
    drag(tokyo, QPoint(60, 45))
    by = tokyo.pos() - at[0]
    assert not by.isNull() and paris.pos() == at[1] + by and london.pos() == at[2]
    assert paris.moon["place"] == [paris.x(), paris.y()] and tokyo.moon["place"] == [tokyo.x(), tokyo.y()]
    # One of a group brings the rest of it into another's
    group_menu(london, window)[f"{names[0]} · Tokyo"].trigger()
    assert len(moons.mates(paris.moon)) == 3
    # Taken out, it's on its own; apart, they all are
    group_menu(paris, window)["Take This Moon Out"].trigger()
    assert moons.mates(paris.moon) == [paris.moon] and len(moons.mates(tokyo.moon)) == 2
    assert "Take This Moon Out" not in group_menu(tokyo, window)
    group_menu(tokyo, window)["Take the Group Apart"].trigger()
    assert all(m["group"] is None for m in moons.kept)


def test_dragged_off_the_screen_they_stay_as_they_are_to_each_other(moons, three):
    tokyo, paris, _london = three
    moons.put_together(tokyo.moon, paris.moon)
    apart, area = paris.pos() - tokyo.pos(), screens.area_at(tokyo.pos(), tokyo)
    drag(tokyo, QPoint(0, area.bottom() - tokyo.y() - tokyo.height()))  # (Paris, below it, past the edge)
    assert paris.pos() - tokyo.pos() == apart and area.contains(paris.geometry()) and area.contains(tokyo.geometry())


def test_hidden_and_back_together(window, moons, three):
    tokyo, paris, london = (m.moon for m in three)
    moons.put_together(tokyo, paris)
    assert "Hide This Group" in items(three[0].fill_menu(QMenu(window)))
    moons.put_away(paris["id"])
    assert [m["away"] for m in (tokyo, paris, london)] == [True, True, False]
    assert window.toasts[-1].startswith(f"{module.called(paris)} and 1 other are hidden · they're on your")
    moons.show_one(tokyo["id"])
    assert not tokyo["away"] and not paris["away"] and len(moons.windows) == 3
    # Joined to one that's out, a hidden one comes out
    moons.put_away(london["id"])
    moons.put_together(tokyo, london)
    assert not london["away"] and london["id"] in moons.windows


def test_a_group_goes_to_a_space_and_one_removed_comes_back_to_it(window, moons, three):
    tokyo, paris, _london = (m.moon for m in three)
    moons.put_together(tokyo, paris)
    moons.take_away(paris["id"])
    assert moons.mates(tokyo) == [tokyo] and "Hide This Moon" in items(three[0].fill_menu(QMenu(window)))
    moons.set_space(tokyo, window.store.active_space)
    moons.put_away(tokyo["id"])
    moons.bring_back()
    assert moons.mates(tokyo) == [tokyo, paris] and paris["space"] == tokyo["space"] and paris["away"]
    moons.set_space(paris, None)
    assert tokyo["space"] is None


# --- Settings ------------------------------------------------------------------------------------------------------

@pytest.fixture
def page(window, moons):
    from browser.settings import SettingsWindow
    settings = SettingsWindow(window)
    yield window.feature("moons")._page
    settings.close()
    settings.deleteLater()


def rows(page):
    """{a row's title: (what's under it, its buttons)}, of the list."""
    card = page.list.itemAt(0).widget()
    found = {}
    for row in card.children():
        if hasattr(row, "setting"):
            title, under, control = row.setting
            buttons = {} if control is None else {b.text(): b for b in [control, *control.findChildren(QPushButton)]
                                                  if isinstance(b, QPushButton)}
            found[title.text()] = (under.text() if under else "", buttons)
    return found


def test_what_a_new_moon_is_like_and_changing_them_all(window, moons, page):
    old = clock(moons)
    page.pin.setCurrentIndex(page.pin.findData("app"))
    page.clear.click()
    assert (old.moon["pin"], old.moon["clear"]) == ("all", False)
    new = clock(moons, "Europe/Paris", "Paris")
    assert (new.moon["pin"], new.moon["clear"]) == ("app", True)
    page.every.click()
    assert (old.moon["pin"], old.moon["clear"]) == ("app", True) and wait_until(lambda: solid(old) == module.FADED, 3)


def test_every_moon_is_listed(window, moons, page, monkeypatch):
    assert list(rows(page)) == ["No Moons yet"]
    tokyo, paris = clock(moons).moon, clock(moons, "Europe/Paris", "Paris").moon
    names = [module.called(m) for m in (tokyo, paris)]
    assert wait_until(lambda: list(rows(page)) == names, 3)
    moons.put_together(tokyo, paris)
    moons.set_space(tokyo, window.store.active_space)
    assert wait_until(lambda: rows(page)[names[0]][0] == f"Tokyo · Only in {window.store.active_space.name} · Grouped with "
                                                         f"{names[1]}", 3)
    rows(page)[names[0]][1]["Hide"].click()
    assert paris["away"] and wait_until(lambda: "Show" in rows(page)[names[1]][1], 3)
    rows(page)[names[1]][1]["Show"].click()
    assert not tokyo["away"]
    asked = []
    monkeypatch.setattr(prompts, "ask_text", lambda parent, _t, _l, done, **_: (asked.append(parent), done("<b>Work</b>")))
    pause(0.1)
    rows(page)[names[0]][1]["Rename…"].click()
    assert asked == [page.settings] and wait_until(lambda: "<b>Work</b>" in rows(page), 3)
    title = next(w for w in page.findChildren(QLabel) if w.text() == "<b>Work</b>")
    assert title.textFormat() == Qt.TextFormat.PlainText
    rows(page)["<b>Work</b>"][1]["Remove"].click()
    assert tokyo not in moons.kept and wait_until(lambda: "<b>Work</b> was removed" in rows(page), 3)
    rows(page)["<b>Work</b> was removed"][1]["Bring Back"].click()
    assert tokyo in moons.kept and wait_until(lambda: "<b>Work</b>" in rows(page), 3)


def test_resting_turned_off_and_on(window, match, moons, page):  # noqa: F811
    match.kind.lively = False
    page.rest.click()
    match.kind.rest()
    assert not match.kind.resting
    page.rest.click()

    def rests():
        match.kind.lively = False
        match.kind.rest()
        return match.kind.resting
    assert wait_until(rests, 5)
    page.rest.click()
    assert wait_until(lambda: not match.kind.resting and match.kind.view is not None, 10)


def test_the_page_is_drawn_natively(window, moons, three):
    from browser.settings_native import NativeSettings
    moons.put_together(three[0].moon, three[1].moon)
    settings = NativeSettings(window)
    try:
        page = next(p for p in settings.describe() if p["key"] == "moons")
        assert page["symbol"] == "moon.stars"
        assert [i["text"] for i in page["items"] if i["kind"] == "heading"] == [
            "New Moons", "Memory", *(["Sharing Your Screen"] if sys.platform == "darwin" else []), "Your Moons"]
        drawn = {r["title"]: r["control"] for c in page["items"] if c["kind"] == "card" for r in c["items"]}
        assert drawn["Keep on top"]["type"] == "menu" and drawn["Let Moons rest"]["checked"]
        name = module.called(three[0].moon)
        assert [b["text"] for b in drawn[name]["items"]] == ["Hide", "Rename…", "Remove"]
        settings._act("press", {"id": drawn[name]["items"][0]["id"]}) if settings.page else \
            settings._do(settings._widgets[drawn[name]["items"][0]["id"]], "press", {})
        assert three[1].moon["away"]
    finally:
        settings.qt.deleteLater()
        settings.deleteLater()


def test_a_group_keeps_its_shape_through_a_long_drag(window, three):
    """At the pace of a real one. (Linux tells a window where it is a moment late, and the group went by that.)"""
    first, second, _ = three
    first.moons.put_together(first.moon, second.moon)
    pause(0.3)
    apart, began = second.pos() - first.pos(), first.pos()
    from_ = first.glass.rect().center()
    handle = first.glass.mapToGlobal(from_)
    QTest.mousePress(first.glass, Qt.MouseButton.LeftButton, pos=from_)
    for step in range(1, 61):
        first.glass.mouseMoveEvent(moved(first.glass, handle + QPoint(step * 7, step * 3)))
        pause(0.008)
    pause(0.2)
    assert second.pos() - first.pos() == apart
    assert (first.pos() - began - QPoint(420, 180)).manhattanLength() <= 2 * module.SNAP  # (or lined up with an edge)
    QTest.mouseRelease(first.glass, Qt.MouseButton.LeftButton, pos=from_)
    pause(0.4)
    assert second.pos() - first.pos() == apart

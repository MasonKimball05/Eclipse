"""A Moon's own button (what it's most used for), its keys, and what a timer and a note can do from their menus."""
import time

from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from browser import moon_yours
from live_helpers import pause, wait_until
from test_moons import moons  # noqa: F401 (a fixture)
from test_moons_of_yours import items, only, picture

K = Qt.Key


def _timer(window, moons, seconds=600):  # noqa: F811
    window.feature("moons").make("timer", {"seconds": seconds, "left": seconds})
    made = only(moons)
    made._controls(True)
    return made


def test_a_timers_button_pauses_it(window, moons):  # noqa: F811
    made = _timer(window, moons)
    button, what = made.main_btn, made.kind.what
    assert button.isVisibleTo(made.bar) and button.toolTip() == "Pause"
    picture(made, "main")
    button.click()
    assert what["until"] is None and button.toolTip() == button.accessibleName() == "Go On"
    button.click()
    assert what["until"] is not None and button.toolTip() == "Pause"
    what["until"] = time.time() - 1
    made.kind._rung = True
    made.kind.show_face()
    assert button.toolTip() == "Start Again"
    made.moon["width"] = 120
    made.fit()
    assert not button.isVisibleTo(made.bar)  # (no room: it's in the menu)


def test_its_keys(window, moons):  # noqa: F811
    made = _timer(window, moons)
    QTest.keyClick(made, K.Key_Space)
    assert made.kind.what["until"] is None
    made.move(300, 300)
    at, wide = made.pos(), made.width()
    QTest.keyClick(made, K.Key_Left)
    QTest.keyClick(made, K.Key_Down, Qt.KeyboardModifier.ShiftModifier)
    assert (made.x(), made.y()) == (at.x() - 1, at.y() + 20) and made.moon["place"] == [at.x() - 1, at.y() + 20]
    QTest.keyClick(made, K.Key_Plus, Qt.KeyboardModifier.ShiftModifier)
    assert made.width() > wide
    QTest.keyClick(made, K.Key_Minus)
    assert abs(made.width() - wide) <= 1
    QTest.keyClick(made, K.Key_W, Qt.KeyboardModifier.ControlModifier)
    assert moons.windows
    QTest.keyClick(made, K.Key_Backspace)
    assert not moons.windows and moons.removed
    moons.bring_back()
    assert only(moons).moon["id"] == made.moon["id"]


def test_a_timer_made_another_length(window, moons):  # noqa: F811
    made = _timer(window, moons)
    assert "Change How Long…" in items(made, window)
    made.kind.set_length("1h 30m")
    assert made.kind.what["seconds"] == 5400 and 5398 < made.kind.left() <= 5400
    assert made.moon["title"] == "1 hr 30 min timer" and made.body.face["title"] == "1 hr 30 min timer"
    made.kind.open()
    made.kind.set_length("20")
    assert made.kind.what["until"] is None and made.kind.left() == 1200  # (paused still)
    made.kind.set_length("soon")
    assert made.kind.what["seconds"] == 1200


def test_a_notes_words_go_on_elsewhere(window, moons, monkeypatch):  # noqa: F811
    copied = []
    monkeypatch.setattr(moon_yours, "put_on_clipboard", copied.append)
    monkeypatch.setattr(moon_yours.Note, "_to_the_front", lambda self, pad: None)
    monkeypatch.setattr(window, "bring_to_front", lambda: None)
    window.feature("moons").make("note", {"text": ""})
    made = only(moons)
    made.kind.finish()
    assert not {"Copy All of It", "Open as a Note"} & set(items(made, window))
    made.kind.what["text"] = "Milk\n# not a heading\nEggs"
    menu = items(made, window)
    menu["Copy All of It"].trigger()
    assert copied == ["Milk\n# not a heading\nEggs"]
    menu["Open as a Note"].trigger()
    tab = window.current_tab
    assert wait_until(lambda: tab.view is not None, 3)
    assert tab.view.toPlainText() == "Milk\n# not a heading\nEggs" and tab.label == "Milk"
    QTest.keyClick(made, K.Key_Space)
    assert made.kind.pad is not None and made.main_btn.toolTip() == "Done Writing"
    QTest.keyClick(made, K.Key_Backspace)  # (writing in it: never the Moon's)
    assert moons.windows
    pause(0.05)

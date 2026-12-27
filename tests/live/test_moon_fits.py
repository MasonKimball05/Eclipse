"""Moons where there's little room: the hidden ones' cards, New Moon…, a long message; and a timer that's up."""
import datetime

from PyQt6.QtCore import QRect

from browser import moon_native as native
from browser import moon_panel, screens
from browser.moon_cards import PICTURE, HiddenMoons
from browser.moon_yours import NextEvent
from live_helpers import pause, wait_until
from test_moons import match, moons  # noqa: F401  (fixtures)


def part(window):
    pause(0.05)
    return next(p for p in window.content.empty.findChildren(HiddenMoons) if not p.isHidden())


def test_only_the_cards_theres_room_for(window, moons):  # noqa: F811
    for zone in ("Asia/Tokyo", "Europe/Paris", "Europe/London", "Asia/Kolkata"):
        moons.make_native("clock", {"zone": zone})
    window.show_start_page()
    moons.set_hidden(True)
    was = window.size()
    try:
        for wide, most in ((1100, 3), (900, 2), (640, 1), (1100, 3)):
            window.resize(wide, 760)
            assert wait_until(lambda: sum(not c.isHidden() for c in part(window).cards) == most, 3), wide
            it = part(window)
            out = [c.geometry() for c in it.cards if not c.isHidden()]
            assert all(it.rect().contains(g) and g.width() == PICTURE.width() for g in out)
            assert not any(a.intersects(b) for n, a in enumerate(out) for b in out[n + 1:])
            buttons = [b for b in (it.rest, it.all, it.new) if not b.isHidden()]
            assert all(b.width() >= b.sizeHint().width() for b in buttons) and (it.all in buttons) == (it.width() >= 330)
            assert it.rest.text() == f"{4 - most} More" and len(it.away_rest) == 4 - most
    finally:
        window.resize(was)


def test_a_card_doesnt_say_to_double_click(window, moons):  # noqa: F811
    moons.add("timer", "", {"seconds": 600, "left": 300.0, "until": None})
    moons.add("note", "", {"text": ""})
    timer, note = (moons.windows[m["id"]] for m in moons.kept)
    assert "double-click" in timer.body.face["small"] and "Double-click" in note.body.face["text"]
    window.show_start_page()
    moons.set_hidden(True)
    faces = [card.live.widget.face for card in part(window).cards]
    assert not any("ouble-click" in str(face) for face in faces)


def test_every_sort_and_what_it_asks_fit_a_small_screen(window, monkeypatch):
    feature = window.feature("moons")
    monkeypatch.setattr(moon_panel, "find_tool", lambda name: "/bin/gh")
    monkeypatch.setattr(NextEvent, "can_be", classmethod(lambda cls, browser: True))
    feature.open_panel()
    panel = feature.panel()
    try:
        assert len(panel.sorts) == len(moon_panel.SORTS)
        area = screens.area_at(panel.pos(), panel)
        panel.move(area.left() + 40, area.bottom() - panel.height() + 1)  # (as low as it goes)
        panel.choose("timer")  # (the one that asks the most)
        assert wait_until(lambda: area.contains(panel.frameGeometry()), 3)
        assert panel.height() <= 710 and panel.width() <= 1000  # (a laptop's 768, without its bars)
    finally:
        panel.close()


def test_a_long_message_in_a_small_one(window, match, moons):  # noqa: F811
    match.moon["width"] = 110
    match.fit()
    said = "Can't show this: it answered with something else"
    match._note(said)
    assert match.note.property("small") and match.glass.toolTip() == said
    match.moon["width"] = 340
    match.fit()
    assert not match.note.property("small") and match.glass.toolTip() == ""
    match._note("")
    assert match.glass.toolTip() == ""


def test_a_see_through_timer_thats_up_is_solid_till_youve_seen_it(window, moons, monkeypatch):  # noqa: F811
    from PyQt6.QtCore import QEvent
    from browser import moons as module
    monkeypatch.setattr(native, "ring", lambda browser, what, more=None: None)
    window.feature("moons").make_typed("timer", {"seconds": 2, "left": 2})
    made = next(iter(moons.windows.values()))
    solid = lambda: round(made.windowOpacity(), 1)
    made.set_clear(True)
    assert wait_until(lambda: solid() == module.FADED, 2)
    assert wait_until(lambda: made.body.face["big"] == "Time's Up" and solid() == 1, 4)
    made.leaveEvent(QEvent(QEvent.Type.Leave))
    made._controls(False)
    assert wait_until(lambda: solid() == module.FADED, 3)
    made.kind.open()  # (started again)
    assert not made.kind.calling


def test_how_far_ahead_a_clock_is(window, moons):  # noqa: F811
    now = datetime.datetime(2026, 7, 1, 12, tzinfo=datetime.timezone.utc)
    here = now.astimezone().utcoffset().total_seconds() / 60
    for zone, off in (("Asia/Kathmandu", 345), ("Asia/Tokyo", 540)):
        moons.add("clock", "", {"zone": zone, "place": "There"})
        said = list(moons.windows.values())[-1].kind.face(now)["small"].split(" · ")[1]
        apart = abs(round(off - here))
        assert "." not in said and said.startswith(f"{apart // 60} hour" if apart % 60 == 0 else f"{apart // 60} hr {apart % 60} min"
                                                   if apart >= 60 else f"{apart} min")


def test_its_bar_hides_the_words_under_it(moons):  # noqa: F811
    moons.add("clock", "", {"zone": "Asia/Tokyo", "place": "Tokyo"})
    made = next(iter(moons.windows.values()))
    made._controls(True)
    pause(0.8)
    assert made.body.bare
    strip = QRect(100, 14, 20, 8)  # (between its name and its buttons, over the end of its own title)
    image = made.grab(strip).toImage()
    assert {image.pixelColor(x, y).name() for x in range(image.width()) for y in range(image.height())} == {"#141418"}
    for wide, bare in ((300, True), (420, True), (800, False)):  # (there, its title's below it)
        made.moon["width"] = wide
        made.fit()
        assert made.body.bare == bare
    made._controls(False)
    assert not made.body.bare

"""Moons of what's yours: a note you write in, your downloads, your next event (moon_yours.py)."""
import datetime
import json
import os

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QMenu

from browser import macos, moon_yours, upnext
from browser.downloads import DownloadItem
from live_helpers import pause, wait_until
from test_moons import moons  # noqa: F401 (a fixture)


def picture(made, name):
    if shots := os.environ.get("NATIVE_SHOTS"):
        pause(0.3)
        made.grab().save(f"{shots}/yours_{name}.png")


def only(moons):  # noqa: F811
    return next(iter(moons.windows.values()))


def items(made, window):
    return {a.text(): a for a in made.fill_menu(QMenu(window)).actions() if a.text()}


# --- A note ---

@pytest.fixture
def quiet(monkeypatch):
    """Writing in one brings no window to the front of what you're doing."""
    monkeypatch.setattr(moon_yours.Note, "_to_the_front", lambda self, pad: None)


def test_a_note_is_written_right_in_it(window, moons, quiet):  # noqa: F811
    window.feature("moons")._ask_for("note")
    made = only(moons)
    pad, small = made.kind.pad, made.height()
    assert pad is not None and pad.isVisible() and made.glass.isHidden()
    QTest.keyClicks(pad, "Milk")
    QTest.keyClick(pad, Qt.Key.Key_Return)
    QTest.keyClicks(pad, "Eggs, and a long line that has to go on to the next one, and the one after that")
    picture(made, "note_writing")
    assert made.moon["what"]["text"].startswith("Milk\nEggs") and made.height() > small  # (it grows as you write)
    assert window.store.settings["moons"][0]["what"]["text"].startswith("Milk")
    assert made.moon["title"] == "Note"
    pad_at = made.kind.pad.geometry()
    assert pad_at.bottom() < made.height() and pad.verticalScrollBar().maximum() == 0  # (all of it in view)
    QTest.keyClick(pad, Qt.Key.Key_Escape)
    assert made.kind.pad is None and made.glass.isVisible() and "Milk\nEggs" in made.body.accessibleName()
    picture(made, "note")
    made.kind.open()
    assert made.kind.pad.toPlainText().startswith("Milk\nEggs")
    moons.put_away(made.moon["id"])  # (in the middle of it: what's there is kept)
    moons.show_one(made.moon["id"])
    again = moons.windows[made.moon["id"]]
    assert again.kind.pad is None and again.body.face["text"].startswith("Milk\nEggs")


def test_a_notes_words_fit_at_any_width(window, moons, quiet):  # noqa: F811
    window.feature("moons").make_typed("note", {"text": "word " * 60})
    made = only(moons)
    assert made.kind.pad is None  # (it says something already)
    for times in (0.6, 1, 2):
        made.scale_by(times * 230 / made.width())
        made.kind.open()
        pad = made.kind.pad
        pause(0.05)
        assert pad.verticalScrollBar().maximum() <= pad.fontMetrics().lineSpacing(), times
        made.kind.finish()


def test_a_note_taller_than_a_moon_gets_says_theres_more(window, moons, quiet):  # noqa: F811
    window.feature("moons").make_typed("note", {"text": "A line that goes on for a while. " * 90 + "THE END"})
    made = only(moons)
    body = made.body
    assert body.tall() > body.height() * 230 / body.width() + 2
    picture(made, "note_long")
    ratio = body.devicePixelRatio()
    foot = body.grab().toImage().copy(0, round((body.height() - 24) * ratio), round(body.width() * ratio), round(20 * ratio))
    colors = {foot.pixelColor(x, y).lightness() for x in range(0, foot.width(), 2) for y in range(0, foot.height(), 2)}
    assert 90 < max(colors) < 215  # (that it goes on, in gray: no line of it cut in half)
    made.kind.open()  # (and the rest can be got to)
    bar = made.kind.pad.verticalScrollBar()
    assert bar.maximum() > 0 and made.kind.pad.toPlainText().endswith("THE END")


def test_a_note_can_be_typed_in_whatever_its_on_top_of(window, moons, quiet):  # noqa: F811
    window.feature("moons").make_typed("note", {"text": "Milk"})
    made = only(moons)
    for pin in ("all", "app", "off"):
        made.set_pin(pin)
        made.kind.open()
        assert not macos._cocoa() or macos.takes_keys(made), pin
        made.kind.pad.setFocus()
        QTest.keyClick(made.windowHandle(), Qt.Key.Key_X)  # (to the window, which finds what's written in)
        assert made.moon["what"]["text"].endswith("x"), pin
        made.kind.finish()


def test_a_note_too_long_is_cut_and_says_so(window, moons, quiet):  # noqa: F811
    window.feature("moons")._ask_for("note")
    pad = only(moons).kind.pad
    pad.insertPlainText("x" * (moon_yours.LONGEST_NOTE + 5))
    assert len(only(moons).moon["what"]["text"]) == moon_yours.LONGEST_NOTE
    assert "4,000" in window.toasts[-1]


# --- Downloads ---

@pytest.fixture
def listed(window, monkeypatch):
    from browser import downloads
    monkeypatch.setattr(downloads.macos, "set_dock_badge", lambda text, source="": None)
    there = window.downloads_window
    monkeypatch.setattr(there, "history", None)  # (none of these are remembered)
    before = list(there.items)
    there.items[:] = []
    yield there
    for row in [r for r in there.findChildren(moon_yours_row()) if r.item not in before]:
        there._remove(row)
    there.items[:] = before
    there._badged = there.active_count


def moon_yours_row():
    from browser.downloads import DownloadRow
    return DownloadRow


def coming(there, title, private=False, **state):
    item = DownloadItem(title, "ph.download-simple")
    item.private = private
    for key, value in state.items():
        setattr(item, key, value)
    there.add(item)
    return item


def test_downloads(window, moons, listed, monkeypatch, tmp_path):  # noqa: F811
    shown, showed = [], []
    monkeypatch.setattr(moon_yours, "reveal_in_finder", shown.append)
    monkeypatch.setattr(window, "show_downloads", lambda url="": showed.append(1))
    monkeypatch.setattr(window, "bring_to_front", lambda: None)
    window.feature("moons").make_downloads()
    made = only(moons)
    face = lambda: made.body.face
    assert face()["big"] == "None Right Now"
    coming(listed, "secret.pdf", private=True)
    assert face()["big"] == "None Right Now"  # (a private window's never shows)
    one = coming(listed, "Report.pdf", status="1.0 MB of 4.0 MB", fraction=0.25)
    assert (face()["title"], face()["big"], face()["done"]) == ("Downloading", "Report.pdf", 0.25)
    two = coming(listed, "Movie.mp4", status="3.0 MB", fraction=None)
    assert face()["title"] == "Downloading 2" and face()["rows"] == [("busy", "Report.pdf", "25%")]
    one.fraction = 0.5
    one.changed.emit()
    assert wait_until(lambda: face()["rows"] == [("busy", "Report.pdf", "50%")], 2)
    two.fraction, two.status = 0.4, "3 MB of 7.5 MB · 2 minutes left"
    two.changed.emit()
    assert wait_until(lambda: face()["done"] == 0.4, 2)
    picture(made, "downloads")
    made.kind.open()
    assert showed and not shown
    file = tmp_path / "Movie.mp4"
    file.write_bytes(b"x")
    two.state, two.path = "done", str(file)
    two.changed.emit()
    assert wait_until(lambda: face()["big"] == "Report.pdf", 2)  # (the one still coming)
    one.state, one.status = "failed", "Interrupted"
    one.changed.emit()
    assert wait_until(lambda: face()["title"] == "Downloaded" and face()["big"] == "Movie.mp4", 2)
    picture(made, "downloaded")
    made.kind.open()
    assert shown == [str(file)] and "Cancel This Download" not in items(made, window)
    # Nothing of it is kept, and once the Moon's gone nothing follows them
    assert made.moon["what"] == {} and made.moon["title"] == "Downloads"
    three = coming(listed, "Song.mp3")
    assert made.kind._followed == [three]
    kind = made.kind
    moons.put_away(made.moon["id"])
    assert kind._followed == []
    three.changed.emit()
    moons.show_one(moons.kept[0]["id"])
    assert only(moons).body.face["big"] == "Song.mp3"


# --- Your next event ---

@pytest.fixture
def day(window, monkeypatch, tmp_path):
    """day(minutes from now, title, place, …) puts events in a Daybook of its own."""
    source = window.feature("up_next").up_next
    path = tmp_path / "hop.json"
    monkeypatch.setattr(source, "path", path)
    opened = []
    monkeypatch.setattr(source, "open_daybook", lambda: opened.append("daybook"))
    monkeypatch.setattr(window, "open_url", lambda url, *a, **k: opened.append(url))
    monkeypatch.setattr(window, "bring_to_front", lambda: None)
    hidden = window.store.settings.pop(upnext.HIDDEN, None)

    def write(*events, updated=None):
        now = datetime.datetime.now().astimezone()
        path.write_text(json.dumps({"updated": (updated or now).isoformat(), "today": [
            {"title": title, "start": (now + datetime.timedelta(minutes=at)).isoformat(), "allDay": False,
             "end": (now + datetime.timedelta(minutes=at + 30)).isoformat(), "place": place}
            for at, title, place in events]}))
    write.opened, write.path = opened, path
    yield write
    window.store.settings.pop(upnext.HIDDEN, None)
    if hidden is not None:
        window.store.settings[upnext.HIDDEN] = hidden


def test_your_next_event(window, moons, day):  # noqa: F811
    day((90, "Dentist", "12 Main St"), (150, "Standup", "https://zoom.us/j/1"))
    window.feature("moons").make_event()
    made = only(moons)
    face = made.body.face
    assert (face["title"], face["big"], face["where"], face["tone"]) == ("Up Next", "Dentist", "12 Main St", "plain")
    assert [row[1] for row in face["rows"]] == ["Standup"]
    picture(made, "event")
    made.kind.open()
    assert day.opened == ["daybook"]
    items(made, window)["Done, Show the Next One"].trigger()  # (as Up Next has it: done there too)
    assert made.body.face["big"] == "Standup" and len(window.store.settings[upnext.HIDDEN]) == 1
    day((-5, "Standup", "https://zoom.us/j/1"))
    made.kind.start()
    assert (made.body.face["title"], made.body.face["where"]) == ("On Now", "Double-click to join")
    picture(made, "event_now")
    made.kind.open()
    assert day.opened[-1] == "https://zoom.us/j/1"
    day()
    made.kind.start()
    assert made.body.face["big"] == "Nothing Else Today"
    day(updated=datetime.datetime.now().astimezone() - datetime.timedelta(days=2))
    made.kind.start()
    assert made.body.face["big"] == "Not Known Yet"  # (Daybook hasn't looked today: not said to be free)
    day.path.write_text("[]")
    made.kind.start()
    assert made.body.face["big"] == "Not Known Yet"
    assert "Standup" not in json.dumps(made.moon) and "Dentist" not in json.dumps(made.moon)


def test_told_ten_minutes_before(window, moons, day, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr(window.notifications, "present", lambda profile, notice: told.append(notice))
    day((-10, "Long one", ""), (25, "Review", ""))
    window.feature("moons").make_event()
    made = only(moons)
    moons.alerts.turn(made.moon, True)
    assert not told
    day((-10, "Long one", ""), (9, "Review", ""))  # (while another's on)
    made.kind.start()
    assert len(told) == 1 and "Review at" in moons.alerts.news[made.moon["id"]]
    made.kind.start()
    assert len(told) == 1  # (once)


def test_offered_where_they_work(window, moons, day):  # noqa: F811
    bar = window.command_bar
    bar.mode = "new"
    rows = lambda typed: [r.title for r in window.gather("command_results", bar, typed, set()) if r.badge == "Moon"]
    assert "New Next Event Moon" not in rows("moon") and rows("next event") == []  # (no Daybook)
    day()
    assert rows("moon")[-3:] == ["New Downloads Moon", "New Eclipse Moon", "New Next Event Moon"]
    assert rows("next event") == ["New Next Event Moon"] and rows("downloads moon") == ["New Downloads Moon"]
    assert rows("note") == ["New Note Moon"] and rows("note buy milk") == ["Note: buy milk"]
    assert not any(map(rows, ("release notes", "notes", "downloads", "event", "notebook")))


def test_a_countdown_and_one_that_follows_a_papers_due_date(window, moons, monkeypatch):  # noqa: F811
    import datetime
    from browser import days
    on = lambda n: (datetime.date.today() + datetime.timedelta(days=n)).isoformat()  # noqa: E731
    window.feature("moons").make("countdown", {"day": on(23), "of": "Trip"})
    made = only(moons)
    assert made.body.face["title"] == "Trip" and made.body.face["big"] == "23 Days" and made.moon["title"] == "Trip"
    picture(made, "countdown")
    said = []
    made.kind.says.connect(lambda how, line: said.append((how, line)))
    made.kind.tell(True)
    assert not said
    made.kind.set_day(days.day_words(on(1)))
    assert made.body.face["big"] == "Tomorrow" and said[-1] == ("soon", "Trip: tomorrow") and len(said) == 2
    made.kind.start()
    assert len(said) == 2  # (once)
    made.kind.set_day("whenever")
    assert made.body.face["big"] == "Tomorrow"
    moons.remove(made.moon["id"])
    # A paper's
    feature = window.feature("constellations")
    one = feature.store.new("Biology paper", "mla", {"due": on(9)})
    window.store.add_room(one["id"], one["name"], window.store.outer_space)
    feature.open(one)
    page, menu = window.current_tab.view, window._menu()
    page.fill_more(menu)
    next(a for a in menu.actions() if a.text() == "Count Down in a Moon").trigger()
    made = only(moons)
    assert made.body.face["title"] == "Biology paper" and made.body.face["big"] == "9 Days" and made.body.face["small"].startswith("Due ")
    one["assignment"]["due"] = on(2)
    made.kind.start()
    assert made.body.face["big"] == "2 Days"
    menu = window._menu()
    page.fill_more(menu)
    assert "Count Down in a Moon" not in [a.text() for a in menu.actions()]  # (there's one)
    opened = []
    monkeypatch.setattr(feature, "open", opened.append)
    made.kind.open()
    assert opened == [one]
    monkeypatch.setattr(feature.store, "get", lambda _id: None)  # (it's deleted: the day it had stays)
    made.kind.start()
    assert made.body.face["big"] == "2 Days" and window.store.settings["moons"][0]["what"]["day"] == on(2)

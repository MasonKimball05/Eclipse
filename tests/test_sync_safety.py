"""Sync and backups when something goes wrong: a session lost, a disk that's full, a crash, a clock that's fast. Two computers, each
with a Store and a Sync of its own, and a folder between them."""
import json
import os
import time
import zipfile
from pathlib import Path

import pytest
from PyQt6.QtCore import QObject

from browser import backup, storage, sync
from browser.constellations import Constellations
from browser.models import Folder, Store, Tab, walk_tabs


class Stars:
    """Just enough of the Constellations feature."""

    def __init__(self, window):
        self.window, self.store = window, Constellations(window)

    def delete(self, one, _where=""):
        self.store.delete(one)
        self.window.store.rooms[:] = [r for r in self.window.store.rooms if r.id != one["id"]]

    def move(self, room, space):
        room.home_id = space.id


class Window(QObject):
    def __init__(self, store):
        super().__init__()
        self.store, self.current_tab, self.closed, self.toasts, self.stars = store, None, [], [], None
        self._remove_view = self.closed.append

    def feature(self, name):
        return self.stars if name == "constellations" else None

    def toast(self, text, *_more):
        self.toasts.append(text)

    def apply_theme(self):
        pass
    _restore_space_tab = _activate_fallback = apply_theme


class Computer:
    def __init__(self, root, name, stars=False):
        self.dir, self.has_stars = root / name, stars
        self.open()
        self.store.settings.update({"sync": True, "sync_constellations": stars})

    def here(self):
        os.environ["ECLIPSE_DATA_DIR"] = str(self.dir)
        storage.data_dir()

    def open(self):
        self.here()
        self.store = Store(storage.session_path())
        self.window = Window(self.store)
        if self.has_stars:
            self.window.stars = Stars(self.window)
        self.sync = sync.Sync(self.window)
        self.sync._timer.stop()

    def look(self, **how):
        self.here()
        self.sync.run(**how)

    def quit(self):
        self.look(send_only=True)
        self.store.save()

    def pin(self, address, where=0, title="T"):
        self.store.spaces[where].pinned.append(Tab(address, title, home_url=address))

    def pinned(self, where=0):
        return [t.url for t in walk_tabs(self.store.spaces[where].pinned)]

    def names(self):
        return [s.name for s in self.store.spaces]

    @property
    def file(self):
        return sync.sync_folder() / f"{self.sync.state['device']}.json"


@pytest.fixture
def make(tmp_path, monkeypatch, qapp):
    monkeypatch.setenv("ECLIPSE_DATA_DIR", str(tmp_path / "none"))  # (put back after)
    monkeypatch.setenv("ECLIPSE_SYNC_DIR", str(tmp_path / "cloud"))
    monkeypatch.setattr(sync, "machine_id", lambda: None)
    (tmp_path / "cloud").mkdir()
    return lambda name, **more: Computer(tmp_path, name, **more)


@pytest.fixture
def two(make):
    return pair(make)


def pair(make, **more):
    a, b = make("a", **more), make("b", **more)
    a.look()
    b.here()
    assert b.sync.first_look() is not None
    b.sync.adopt()
    settle(b, a)
    assert a.names() == b.names()
    return a, b


def settle(*computers):
    for _ in range(2):
        for each in computers:
            each.look()


KEEP = "https://keep.example/"


@pytest.mark.parametrize("damage", ["lost", "broken", "older"])
def test_a_session_thats_lost_or_damaged_deletes_nothing_elsewhere(two, damage):
    a, b = two
    b.store.save()
    old = (b.dir / "session.json").read_text()
    a.pin(KEEP)
    a.pin(KEEP + "2", where=1)
    settle(a, b)
    b.store.save()
    path, before = b.dir / "session.json", b.dir / "session.prev.json"
    if damage == "lost":
        path.write_text("{half")
        before.unlink(missing_ok=True)
    elif damage == "older":
        path.write_text("{half")
        before.write_text(old)
    else:
        data = json.loads(path.read_text())
        data["spaces"][0]["pinned"], data["spaces"][1] = 5, 7
        path.write_text(json.dumps(data))
    ids = [s.id for s in a.store.spaces]
    b.open()
    if damage == "lost":  # (its settings too: turned on again, it's asked)
        assert not b.store.settings.get("sync")
        b.store.settings["sync"] = True
        assert b.sync.first_look() is not None
        b.sync.adopt()
    settle(b, a)
    for each in two:
        assert [s.id for s in each.store.spaces][:2] == ids and KEEP in each.pinned() and KEEP + "2" in each.pinned(1)


def test_what_only_a_lost_session_had_comes_back_from_what_it_sent(make):
    one = make("one")
    one.pin(KEEP)
    one.look()
    one.store.save()
    for name in ("session.json", "session.prev.json"):
        (one.dir / name).write_text("{")
    one.open()
    one.store.settings["sync"] = True
    assert one.sync.first_look() is not None
    one.sync.adopt()
    assert KEEP in one.pinned()


def test_quitting_before_its_put_right_still_puts_it_right(two):
    a, b = two
    a.pin(KEEP)
    settle(a, b)
    b.store.save()
    data = json.loads((b.dir / "session.json").read_text())
    data["spaces"][0]["pinned"] = 5
    (b.dir / "session.json").write_text(json.dumps(data))
    b.open()
    b.quit()
    b.open()
    assert not b.store.mended
    settle(b, a)
    assert KEEP in a.pinned() and KEEP in b.pinned()


def test_a_crash_just_after_a_look_doesnt_send_the_older_copy(two):
    a, b = two
    b.store.save()
    a.pin(KEEP)
    a.look()
    b.look()
    b.store._save_timer.stop()
    b.open()  # (as it was on the disk)
    settle(b, a)
    assert KEEP in a.pinned() and KEEP in b.pinned()


def test_nothing_is_noted_as_synced_that_couldnt_be_saved(two, monkeypatch):
    a, b = two
    a.pin(KEEP)
    a.look()

    def full():
        raise OSError("full")
    monkeypatch.setattr(b.store, "_write", full)
    monkeypatch.setattr(b.sync, "_back_up", lambda: None)
    state = (b.dir / "sync-state.json").read_text()
    b.look()
    assert (b.dir / "sync-state.json").read_text() == state


def test_another_computers_file_that_cant_be_read_yet_is_waited_for(make, monkeypatch):
    a = make("a")
    a.store.favorites = [Tab("https://mine.example/", "Mine", home_url="https://mine.example/")]
    a.look()
    text = a.file.read_text()
    a.file.write_text(text[:len(text) // 2])
    b = make("b")
    b.look()
    assert not b.sync.state["known"]
    a.file.write_text(text)
    settle(b, a)
    assert [t.url for t in a.store.favorites] == [t.url for t in b.store.favorites] == ["https://mine.example/"]
    # (not for ever: it may be a computer that's long gone)
    c = make("c")
    (sync.sync_folder() / "dead.json").write_text("{")
    for _ in range(sync.FIRST_SYNC_WAITS + 1):
        c.look()
    assert c.sync.state["known"]


def test_quitting_before_the_first_look_sends_nothing(make):
    a = make("a")
    a.store.favorites = [Tab("https://mine.example/", "Mine", home_url="https://mine.example/")]
    a.look()
    b = make("b")
    b.quit()
    a.look()
    assert [t.url for t in a.store.favorites] == ["https://mine.example/"] and not b.file.exists()


def test_a_space_made_just_before_quitting_is_sent(two):
    a, b = two
    b.store.add_space("Made last", "#336699")
    b.quit()
    a.look()
    assert "Made last" in a.names()


def test_a_change_that_couldnt_be_written_is_sent_later(two, monkeypatch):
    a, b = two
    a.pin(KEEP)

    def full(*_):
        raise OSError("disk full")
    with monkeypatch.context() as while_full:
        while_full.setattr(a.sync, "_write", full)
        with pytest.raises(OSError):
            a.look()
    settle(a, b)
    assert KEEP in b.pinned()


def test_half_an_emoji_in_a_title_doesnt_stop_it(two):
    a, b = two
    a.pin(KEEP, title="Hi \ud83d")
    a.store.spaces[0].pinned[-1].custom_title = "Mine \ud83d"
    settle(a, b)
    assert b.store.spaces[0].pinned[-1].custom_title == "Mine ?"
    was = a.file.read_text(encoding="utf-8")
    settle(b, a)
    assert a.file.read_text(encoding="utf-8") == was  # (nor does it go back and forth)


def test_a_constellation_that_came_back_after_damage_is_yours_to_change(make):
    a = make("a", stars=True)
    ours = a.window.stars.store
    one = ours.new("Paper")
    ours.add(one, {"title": "S1", "url": "https://s1.example/"})
    a.store.add_room(one["id"], "Paper", a.store.spaces[0])
    a.look()
    b = make("b", stars=True)
    b.sync.adopt()
    settle(a, b)
    b.store.save()
    (b.dir / "constellations" / f"{one['id']}.json").write_text("{half")
    b.open()
    b.look()
    theirs = b.window.stars.store
    back = theirs.get(one["id"])
    assert back is not None and not theirs.lost
    b.here()
    theirs.note(back, back["sources"][0], "a new note")
    settle(b, a)
    assert ours.get(one["id"])["sources"][0]["note"] == "a new note" == back["sources"][0]["note"]
    b.here()
    b.window.stars.delete(back)
    settle(b, a)
    assert ours.get(one["id"]) is None and theirs.get(one["id"]) is None


def test_what_changed_while_constellations_were_off_isnt_undone(make):
    a = make("a", stars=True)
    one = a.window.stars.store.new("Paper")
    a.window.stars.store.add(one, {"title": "S1", "url": "https://s1.example/"})
    a.store.add_room(one["id"], "Paper", a.store.spaces[0])
    a.look()
    b = make("b", stars=True)
    b.sync.adopt()
    settle(a, b)
    b.store.settings["sync_constellations"] = False
    b.look()
    b.here()
    mine = b.window.stars.store.get(one["id"])
    b.window.stars.store.note(mine, mine["sources"][0], "two hours of notes")
    b.look()
    b.quit()
    b.open()  # (kept over a launch)
    b.store.settings["sync_constellations"] = True
    settle(b, a)
    assert [c.window.stars.store.get(one["id"])["sources"][0]["note"] for c in (a, b)] == ["two hours of notes"] * 2
    assert "aside" not in b.sync.state


@pytest.mark.parametrize("ahead", [0, 600])
def test_a_restored_backup_wins_whatever_the_other_clock_says(two, tmp_path, monkeypatch, ahead):
    a, b = two
    b.store.spaces[0].name = "Good"
    settle(b, a)
    b.here()
    b.store.save()
    backup.create(tmp_path / "b.zip")
    real = time.time
    a.store.spaces[0].name = "Bad"
    with monkeypatch.context() as fast:
        fast.setattr(time, "time", lambda: real() + ahead)
        a.look()
    b.look()
    assert b.names()[0] == "Bad"
    b.here()
    b.store.save()
    backup.stage(tmp_path / "b.zip")
    b.quit()
    backup.apply_pending()
    b.open()
    settle(b, a)
    assert a.names()[0] == b.names()[0] == "Good"


def test_a_space_deleted_elsewhere_leaves_this_computers_own_tabs_in_the_archive(two):
    a, b = two
    b.store.spaces[1].today = [Tab("https://today.example/", "Reading")]
    b.pin("note:n", where=1, title="My note")
    settle(b, a)
    a.store.remove_space(a.store.spaces[1])
    settle(a, b)
    assert len(b.names()) == 1 and {e["url"] for e in b.store.archive} == {"https://today.example/", "note:n"}
    assert "2 tabs only this one had are in the archive" in b.window.toasts[-1]


def test_files_notes_and_pages_of_their_own_stay_on_this_computer(two):
    a, b = two
    own = ["file:///Users/me/taxes.pdf", "note:abc", "data:text/html,secret"]
    a.store.spaces[0].pinned.append(Folder("Papers", [Tab(u, "Private title", home_url=u) for u in own]
                                           + [Tab(KEEP, "K", home_url=KEEP)]))
    a.store.favorites.append(Tab(own[0], "Private title", home_url=own[0]))
    settle(a, b)
    sent = a.file.read_text()
    assert not any(u in sent for u in own) and "Private title" not in sent and KEEP in sent
    assert KEEP in b.pinned() and set(own) <= set(a.pinned())
    b.store.spaces[0].name = "Renamed"  # (and they're still here once the other's copy comes)
    settle(b, a)
    assert a.names()[0] == "Renamed" and set(own) <= set(a.pinned())


def test_folders_far_inside_folders_arrive(two):
    a, b = two
    inside = a.store.spaces[0].pinned
    for i in range(20):
        inside.append(Folder(f"L{i}", []))
        inside = inside[-1].children
    inside.append(Tab(KEEP, "K", home_url=KEEP))
    settle(a, b)
    b.store.spaces[0].name = "Renamed"
    settle(b, a)
    assert KEEP in b.pinned() and KEEP in a.pinned()


@pytest.mark.parametrize("kept", ["[1]", "{}", '{"device": "d"}', '{"device": 4, "known": [], "deleted": {"x": "y"}}',
                                  '{"device": "../x", "known": {"order": 3}}'])
def test_a_sync_state_that_makes_no_sense(make, kept):
    one = make("one")
    (one.dir / "sync-state.json").write_text(kept)
    one.open()
    one.store.settings["sync"] = True
    one.look()
    assert one.file.exists() and one.file.parent == sync.sync_folder()


def test_a_backup_isnt_said_to_be_made_of_tabs_that_couldnt_be_saved(make, monkeypatch, tmp_path):
    from browser import window_backup
    one, told = make("one"), []

    def full():
        raise OSError("full")
    monkeypatch.setattr(one.store, "_write", full)
    monkeypatch.setattr(window_backup.QFileDialog, "getSaveFileName", lambda *_: (str(tmp_path / "x.zip"), ""))
    monkeypatch.setattr(window_backup.prompts, "tell", lambda _w, title, *_more, **_k: told.append(title))
    window_backup.Backups.back_up(one.window)
    assert told == ["Backup Failed"] and not (tmp_path / "x.zip").exists()


@pytest.mark.parametrize("stops", ["note", "move", "clearing"])
def test_a_restore_stopped_anywhere_loses_nothing(make, monkeypatch, tmp_path, stops):
    one = make("one")
    one.store.spaces[0].name = "From the backup"
    one.store.save()
    (one.dir / "notes").mkdir(exist_ok=True)
    (one.dir / "notes" / "a.md").write_text("words")
    backup.create(tmp_path / "b.zip")
    one.store.spaces[0].name = "Since"
    one.store.save()
    backup.stage(tmp_path / "b.zip")

    def fails(real, when):
        def do(*a, **k):
            if when(*a):
                raise OSError(28, "No space left on device")
            return real(*a, **k)
        return do
    with monkeypatch.context() as broken:
        if stops == "note":
            broken.setattr(storage, "write_json", fails(storage.write_json, lambda p, *_: p.name == backup.DONE))
        elif stops == "move":
            broken.setattr(backup.shutil, "move", fails(backup.shutil.move, lambda src, _d: Path(src).name == "notes" and Path(src).parent.name.endswith("pending")))
        else:
            broken.setattr(backup, "_forget_what_sync_knew", fails(lambda _r: None, lambda _r: True))
        with pytest.raises(OSError):
            backup.apply_pending()
    backup.apply_pending()
    one.open()
    assert one.names()[0] == "From the backup" and (one.dir / "notes" / "a.md").read_text() == "words"
    assert backup.apply_pending() is None and not list(one.dir.glob("restore-pending*"))


@pytest.mark.parametrize("spaces", [None, {"a": 1}, [1], [{"name": 3, "pinned": 4}]])
def test_a_backup_with_odd_spaces_is_still_described(tmp_path, spaces):
    with zipfile.ZipFile(tmp_path / "o.zip", "w") as made:
        made.writestr("backup.json", json.dumps({"format": backup.FORMAT}))
        made.writestr("session.json", json.dumps({"spaces": spaces}))
    assert backup.describe(tmp_path / "o.zip")["tabs"] == 0


# --- Through a folder you choose ------------------------------------------------------------------------------

@pytest.fixture
def mine(make, tmp_path, monkeypatch):
    """`make`, with a folder of yours instead of iCloud Drive's."""
    monkeypatch.delenv("ECLIPSE_SYNC_DIR")
    monkeypatch.setattr(sync, "icloud", lambda: tmp_path / "cloud")
    monkeypatch.setattr(sync, "_chosen", None)
    (tmp_path / "Shared").mkdir()

    def made(name):
        computer = make(name)
        computer.here()
        computer.sync.move(str(tmp_path / "Shared"))
        return computer
    return made


def test_two_computers_through_a_folder_of_yours(mine, tmp_path):
    a = mine("a")
    assert a.sync.alone()  # (nothing there yet: it's asked whether it's the first)
    a.look()
    assert a.file.parent == tmp_path / "Shared" / sync.FOLDER and not any((tmp_path / "cloud").iterdir())
    b = mine("b")
    assert not b.sync.alone() and b.sync.first_look() is not None
    b.sync.adopt()
    a.pin(KEEP)
    settle(a, b)
    assert KEEP in b.pinned()


def test_a_folder_thats_gone_isnt_made_again_or_replaced_by_iclouds(mine, tmp_path):
    a = mine("a")
    a.look()
    (tmp_path / "Shared").rename(tmp_path / "Unplugged")
    assert sync.sync_folder() is None and not a.sync.on()
    a.sync.run()
    assert not (tmp_path / "Shared").exists() and not any((tmp_path / "cloud").iterdir())


def test_moving_to_another_folder_starts_again_there(mine, tmp_path):
    a = mine("a")
    a.look()
    device = a.sync.state["device"]
    (tmp_path / "Other").mkdir()
    a.sync.move(str(tmp_path / "Other"))
    assert a.sync.state["known"] == {} and a.sync.state["device"] == device and a.sync.alone()
    a.sync.move(None)
    assert sync.sync_folder() == tmp_path / "cloud" / sync.FOLDER and not a.sync.alone()


def test_a_backup_from_another_computer_is_another_device():
    sent = {"device": "theirs", "machine": "A-MAC", "known": {}, "deleted": {}, "claim": ["favorites", "space:x"]}
    here = sync.own_state(dict(sent), "this-one")
    assert here["device"] != "theirs" and sync.own_state(dict(sent), "A-MAC")["device"] == "theirs"


def test_what_was_sent_here_long_ago_doesnt_win_in_a_folder_chosen_now(mine):
    """--send-to puts a backup in, and a backup claims its Spaces as a change made now: not over what's been done since."""
    a = mine("a")
    a.look()
    b = mine("b")
    b.sync.state["claim"] = ["favorites", *(f"space:{s.id}" for s in b.store.spaces)]
    b.here()
    b.sync.move(str(sync.chosen()))
    assert "claim" not in b.sync.state

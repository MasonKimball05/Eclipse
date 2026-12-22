"""Passkeys on two computers through one folder: each with its own data, its own Keychain (a stand-in) and PIN."""

import json
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QObject

from browser import passkey_store as ps
from browser import passkey_sync, recovery

PIN = "correct horse"


class Computer(QObject):
    """One computer: `with computer:` is being at it."""

    def __init__(self, world, name):
        super().__init__()
        self.world, self.name = world, name
        self.folder = world.root / name
        self.folder.mkdir()
        self.keychain = {}
        self.sync_on = True
        self.store = SimpleNamespace(settings={passkey_sync.SETTING: True})
        self.sync = SimpleNamespace(state={"device": name}, on=lambda: self.sync_on)
        self.feature_ = passkey_sync.PasskeySync(self)

    def feature(self, name):
        return SimpleNamespace(sync=self.sync)

    def __enter__(self):
        self.before, self.world.at = self.world.at, self
        recovery.entered[:] = [self.feature_._pin_entered]
        return self.feature_

    def __exit__(self, *exc):
        self.world.at = self.before
        recovery.entered[:] = []


@pytest.fixture
def world(monkeypatch, tmp_path, qapp):
    found = SimpleNamespace(root=tmp_path, at=None)
    monkeypatch.setenv("ECLIPSE_SYNC_DIR", str(tmp_path / "cloud"))
    monkeypatch.setattr(ps.storage, "data_dir", lambda: found.at.folder)
    monkeypatch.setattr(ps.secure_store, "store", lambda a, secret: found.at.keychain.__setitem__(a, secret) or True)
    monkeypatch.setattr(ps.secure_store, "load", lambda a: found.at.keychain.get(a))
    monkeypatch.setattr(ps.secure_store, "delete", lambda a: found.at.keychain.pop(a, None))
    monkeypatch.setattr(recovery, "SCRYPT", {"n": 2 ** 10, "r": 8, "p": 1})
    monkeypatch.setattr(ps, "changed", [])
    monkeypatch.setattr(recovery, "entered", [])
    return found


def _new(name="arkan@example.com", user="dXNlcjE", rp="example.com"):
    return ps.create(rp, "Example", user, name, "Arkan", "Y2g", "https://" + rp, True)["id"]


def _ids():
    return {p["id"] for p in ps.all_passkeys()}


def _files(world):
    return sorted((world.root / "cloud" / "Eclipse Sync" / "Passkeys").glob("*"))


def _pair(world):
    """Two computers with the same PIN, and a passkey made on the first that's on both."""
    one, two = Computer(world, "one"), Computer(world, "two")
    with one as sync:
        recovery.set_pin(PIN)
        made = _new()
        sync.run()
    with two:
        recovery.set_pin(PIN)
    return one, two, made


def test_a_passkey_made_on_one_signs_in_on_the_other(world):
    one, two, made = _pair(world)
    with two:  # (the same PIN, just set here, opened it by itself)
        assert _ids() == {made} and not two.feature_.locked
        got = ps.sign_in(made, "eA", "https://example.com", True, prf_asked={"first": "AQ"})
    with one:
        assert ps.sign_in(made, "eA", "https://example.com", True, prf_asked={"first": "AQ"})["prf"] == got["prf"]
    with two:  # (and it's in this computer's own recovery copy)
        two.keychain.clear()
        assert recovery.unlock(PIN) == 1


def test_the_folder_gives_nothing_away(world):
    one, _two, made = _pair(world)
    text = "".join(p.read_text() for p in _files(world))
    der = ps.b64url(one.keychain[ps.KEY_ACCOUNT.format(made)])
    # (nor the key a PIN makes, even sealed: it opens passwords too)
    held = [json.loads(p.read_text()) for p in _files(world)]
    for file in held:
        for salt, sealed in file["keys"].items():
            for computer in (one, _two):
                key = computer.keychain[recovery.KEY_ACCOUNT]
                try:
                    inside = recovery.unseal(key, sealed, passkey_sync._key_label(file["device"], salt))
                except Exception:
                    continue
                assert inside not in (one.keychain[recovery.KEY_ACCOUNT], _two.keychain[recovery.KEY_ACCOUNT])
    for secret in (made, "example.com", "arkan", der, PIN, one.keychain[recovery.KEY_ACCOUNT].hex()):
        assert secret not in text
    assert [p.name for p in _files(world)] == ["one.json", "two.json"]


def test_another_pin_is_asked_for_once(world):
    one, two = Computer(world, "one"), Computer(world, "two")
    with one as sync:
        recovery.set_pin(PIN)
        made = _new()
        sync.run()
    with two as sync:
        recovery.set_pin("a different pin")
        sync.run()
        assert not _ids() and [f["device"] for f in sync.locked] == ["one"]
        assert sync.unlock("not this one either") is None and not _ids()
        assert sync.unlock(PIN) == 1 and _ids() == {made}
        sync.run()
        assert not sync.locked
    with one as sync:  # (its PIN changed: asked for again, and nothing's lost meanwhile)
        recovery.set_pin("the next pin 1")
        sync.run()
    with two as sync:
        sync.run()
        assert sync.locked and _ids() == {made}


def test_removing_one_removes_it_everywhere_once(world):
    one, two, made = _pair(world)
    with one as sync:
        ps.delete(made)
        sync.run()
    with two as sync:
        sync.run()
        assert not _ids() and ps.KEY_ACCOUNT.format(made) not in two.keychain
    with one as sync:  # (and it doesn't come back from the other)
        sync.run()
        assert not _ids()


def test_a_backup_restored_isnt_undone_by_an_old_removal(world):
    one, two, made = _pair(world)
    with two:
        kept = {p.name: p.read_bytes() for p in (two.folder / "passkeys").iterdir()}
        key = two.keychain[ps.KEY_ACCOUNT.format(made)]
    with one as sync:
        ps.delete(made)
        sync.run()
    with two as sync:
        sync.run()
        assert not _ids()
        (two.folder / "passkeys" / "removed.json").unlink()
        for name, data in kept.items():
            (two.folder / "passkeys" / name).write_bytes(data)
        two.keychain[ps.KEY_ACCOUNT.format(made)] = key
        sync.run()
        assert _ids() == {made}


def test_missing_from_anothers_file_is_never_a_removal(world):
    one, two, made = _pair(world)
    with two as sync:
        here = _new("two@example.com", "b3RoZXI")
        sync.run()
    with one as sync:
        (one.folder / "passkeys" / "passkeys.json").unlink()  # (lost, somehow)
        one.keychain.pop(ps.KEY_ACCOUNT.format(made))
        sync._sent = None
        sync._send()  # (a file with none in it)
    with two as sync:
        sync.run()
        assert _ids() == {made, here}


def test_a_list_that_cant_be_read_is_left_alone_and_sends_nothing(world):
    one, two, made = _pair(world)
    before = _files(world)[1].read_text()
    with two as sync:
        path = two.folder / "passkeys" / "passkeys.json"
        path.write_text("{not json")
        sync._sent = None
        sync.run()
        assert path.read_text() == "{not json" and _files(world)[1].read_text() == before


def test_one_replaced_here_isnt_brought_back(world):
    one, two, old = _pair(world)
    with two as sync:
        new = _new()
        ps.sign_in(new, "eA", "https://example.com", True, allowed=[new])  # (the site has the new one)
        assert _ids() == {new}
        sync.run()
        assert _ids() == {new}
    with one as sync:  # (kept where the site hasn't yet shown it has the new one)
        sync.run()
        assert _ids() == {old, new} and not sync.locked  # (its own PIN's enough: the other knows this one)


@pytest.mark.parametrize("change", [
    {"n": 2 ** 30}, {"n": 1000}, {"n": True}, {"r": 64}, {"p": 9}, {"salt": "zz"}, {"salt": "00"}, {"sealed": 5},
    {"device": "three"}, {"keys": []}, {"keys": {"00": 1}}, {"format": "eclipse-sync"}, {"version": 2}])
def test_a_file_that_isnt_right_is_ignored(world, change):
    one, two, _made = _pair(world)
    path = _files(world)[0]
    path.write_text(json.dumps({**json.loads(path.read_text()), **change}))
    with two as sync:
        assert passkey_sync.read(sync.folder(), "two") == []


def test_one_computers_file_cant_pass_for_anothers(world):
    one, two, made = _pair(world)
    folder = _files(world)[0].parent
    (folder / "three.json").write_text(json.dumps({**json.loads((folder / "one.json").read_text()), "device": "three"}))
    with two as sync:
        sync.run()
        assert [f["device"] for f in sync.locked] == ["three"]


def test_what_comes_is_checked(world):
    _one, two, made = _pair(world)
    with two:
        good = ps.for_others()[0]
        for bad in ({"id": "../../x" * 4}, {"key": "AAAA"}, {"rp_id": ""}, {"user_id": None}):
            assert ps._checked_copy({**good, **bad}) is None
        assert ps._checked_copy("x") is None and ps._checked_copy(good)


def test_turned_off_takes_its_file_away(world):
    one, two, made = _pair(world)
    with one as sync:
        one.store.settings[passkey_sync.SETTING] = False
        sync.setting_changed()
        assert [p.name for p in _files(world)] == ["two.json"] and _ids() == {made}
    with two as sync:
        two.sync_on = False  # (Sync itself)
        sync.setting_changed()
        assert not _files(world) and _ids() == {made}
        _new("later@example.com", "bGF0ZXI")
        sync.run()
        assert not _files(world)


def test_nothings_opened_again_till_theres_news(world, monkeypatch):
    one, two, made = _pair(world)
    opened, real = [], passkey_sync.opened
    monkeypatch.setattr(passkey_sync, "opened", lambda *a: opened.append(1) or real(*a))
    with two as sync:
        for _ in range(3):
            sync.run()
        opened.clear()
        sync.run()
        assert not opened
        (_files(world)[0].parent / ".one.json.icloud").touch()  # (another version still coming down)
        sync.run()
        assert opened
        (_files(world)[0].parent / ".one.json.icloud").unlink()
    with one as sync:
        new = _new("two@example.com", "b3RoZXI")
        sync.run()
    with two as sync:
        sync.run()
        assert _ids() == {made, new}


def test_a_backup_restored_where_it_was_removed_brings_it_back_for_good(world):
    """The other computer had passed the removal on as if it were new: the restored one was taken again, everywhere."""
    one, two, made = _pair(world)
    with one as sync:
        ps.changed[:] = [sync._changed]
        kept = {p.name: p.read_bytes() for p in (one.folder / "passkeys").iterdir()}
        key = one.keychain[ps.KEY_ACCOUNT.format(made)]
        ps.delete(made)
        ps.changed[:] = []
        sync.run()
    with two as sync:
        sync.run()
        assert not _ids()
    with one as sync:
        (one.folder / "passkeys" / "removed.json").unlink(missing_ok=True)
        for name, data in kept.items():
            (one.folder / "passkeys" / name).write_bytes(data)
        one.keychain[ps.KEY_ACCOUNT.format(made)] = key
        for _ in range(2):
            sync._seen = None
            sync.run()
        assert _ids() == {made}


def test_a_passkey_the_site_still_takes_is_kept(world):
    one, _two, old = _pair(world)
    with one:
        new = _new()
        ps.sign_in(new, "eA", "https://example.com", True, allowed=[old, new])
        assert _ids() == {old, new}
        ps.sign_in(new, "eA", "https://example.com", True, allowed=[new])
        assert _ids() == {new}


def test_what_this_one_sends_stays_sealed_for_the_others(world):
    """Eclipse closed before its first look, or with the other's file not down from iCloud: the other was locked out."""
    one, two = Computer(world, "one"), Computer(world, "two")
    with one as sync:
        recovery.set_pin(PIN)
        sync.run()
    with two as sync:
        recovery.set_pin("a different pin")
        sync.run()
        assert sync.unlock(PIN) == 0
        sync.run()
    two.feature_ = passkey_sync.PasskeySync(two)  # (opened again, and quit at once)
    with two as sync:
        made = _new()
        sync.shutdown()
    with one as sync:
        sync.run()
        assert _ids() == {made} and not sync.locked
    held = _files(world)[0].read_bytes()
    _files(world)[0].unlink()
    with two as sync:
        sync.run()
        later = _new("later@example.com", "bGF0ZXI")
        sync.run()
    (_files(world)[0].parent / "one.json").write_bytes(held)
    with one as sync:
        sync.run()
        assert _ids() == {made, later} and not sync.locked


def test_what_the_keychain_wouldnt_take_or_give_is_tried_again(world, monkeypatch):
    one, two, made = _pair(world)
    with one as sync:
        new = _new("two@example.com", "b3RoZXI")
        key = one.keychain.pop(ps.KEY_ACCOUNT.format(new))
        sync.run()
        one.keychain[ps.KEY_ACCOUNT.format(new)] = key
        sync.run()
    with two as sync:
        with monkeypatch.context() as patch:
            patch.setattr(ps.secure_store, "store", lambda account, secret: False)
            sync.run()
            assert _ids() == {made}
        sync.run()
        assert _ids() == {made, new}

"""Passkeys Eclipse keeps: what a site gets back checks out as a server would check it, and the recovery copy
brings them back with the PIN (never your real Keychain: a stand-in)."""

import hashlib
import json
import struct

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from PyQt6.QtCore import QUrl

from browser import passkey_store as ps
from browser import recovery


@pytest.fixture(autouse=True)
def keychain(monkeypatch, data_dir):
    kept = {}
    monkeypatch.setattr(ps.secure_store, "store", lambda account, secret: kept.__setitem__(account, secret) or True)
    monkeypatch.setattr(ps.secure_store, "load", lambda account: kept.get(account))
    monkeypatch.setattr(ps.secure_store, "delete", lambda account: kept.pop(account, None))
    monkeypatch.setattr(recovery, "SCRYPT", {"n": 2 ** 10, "r": 8, "p": 1})  # (quick, for tests)
    return kept


def _new(rp="example.com", user="dXNlcjE", name="arkan@example.com", verified=True):
    return ps.create(rp, "Example", user, name, "Arkan", "Y2hhbGxlbmdl", "https://" + rp, verified)


def test_cbor_matches_the_spec():
    assert ps.cbor({"fmt": "none", "attStmt": {}}) == bytes.fromhex("a263666d74646e6f6e656761747453746d74a0")
    assert ps.cbor(-7) == b"\x26" and ps.cbor(24) == b"\x18\x18" and ps.cbor(b"\x01") == b"\x41\x01"


def test_a_new_passkey_is_what_a_server_expects():
    made = _new()
    auth = ps.unb64url(made["authenticatorData"])
    assert auth[:32] == hashlib.sha256(b"example.com").digest()
    assert auth[32] & (ps.UP | ps.UV | ps.AT | ps.BE) == ps.UP | ps.UV | ps.AT | ps.BE
    assert not auth[32] & ps.BS  # (no recovery PIN yet: not backed up)
    length = struct.unpack(">H", auth[53:55])[0]
    assert auth[55:55 + length] == ps.unb64url(made["id"])
    assert ps.unb64url(made["attestationObject"]).startswith(bytes.fromhex("a363666d74646e6f6e65"))
    client = json.loads(ps.unb64url(made["clientDataJSON"]))
    assert client == {"type": "webauthn.create", "challenge": "Y2hhbGxlbmdl", "origin": "https://example.com",
                      "crossOrigin": False}
    assert [p["user_name"] for p in ps.for_site("example.com")] == ["arkan@example.com"]


def test_signing_in_verifies_with_the_public_key_the_site_got():
    made = _new()
    public = serialization.load_der_public_key(ps.unb64url(made["publicKey"]))
    signed = ps.sign_in(made["id"], "c2lnbiBpbg", "https://example.com", verified=False)
    auth, data = ps.unb64url(signed["authenticatorData"]), ps.unb64url(signed["clientDataJSON"])
    public.verify(ps.unb64url(signed["signature"]), auth + hashlib.sha256(data).digest(), ec.ECDSA(hashes.SHA256()))
    assert auth[32] & ps.UV == 0 and json.loads(data)["type"] == "webauthn.get"
    assert signed["userHandle"] == "dXNlcjE"
    assert ps.for_site("example.com")[0]["last_used"]


def test_a_new_passkey_replaces_the_old_once_the_site_shows_it_has_it_and_deleting_one():
    """Replaced the moment it was saved, a site that then didn't register the new one (an error, the tab closed)
    left the account with an old passkey whose key was gone, and no passkey that worked."""
    first = _new()
    second = _new()  # (the same account again: the first is kept for now)
    _new(user="b3RoZXI", name="other@example.com")
    ids = lambda: {p["id"] for p in ps.all_passkeys()}  # noqa: E731
    mine = [p["id"] for p in ps.for_site("example.com") if p["user_name"] == "arkan@example.com"]
    assert first["id"] in ids() and mine == [second["id"], first["id"]]  # (the newest offered first)
    ps.sign_in(second["id"], "Y2hhbGxlbmdl", "https://example.com", True)  # (the site didn't say it has it)
    assert first["id"] in ids()
    ps.sign_in(first["id"], "Y2hhbGxlbmdl", "https://example.com", True, [first["id"]])  # (it has the old one)
    assert first["id"] in ids() and second["id"] in ids()  # (not proof the new one's unwanted: both kept)
    ps.sign_in(second["id"], "Y2hhbGxlbmdl", "https://example.com", True, [second["id"]])  # (it names the new one)
    assert first["id"] not in ids()
    site = ps.for_site("example.com")
    assert {p["user_name"] for p in site} == {"arkan@example.com", "other@example.com"}
    ps.delete(second["id"])
    assert [p["user_name"] for p in ps.for_site("example.com")] == ["other@example.com"]


def test_which_sites_may_use_which_passkeys():
    assert ps.rp_id_allowed("example.com", "example.com")
    assert ps.rp_id_allowed("example.com", "accounts.example.com")
    assert not ps.rp_id_allowed("example.com", "badexample.com")
    assert not ps.rp_id_allowed("other.com", "example.com")
    assert not ps.rp_id_allowed("co.uk", "shop.co.uk") and not ps.rp_id_allowed("com", "example.com")
    assert not ps.rp_id_allowed("github.io", "someone.github.io")
    assert ps.secure(QUrl("https://a.com")) and ps.secure(QUrl("http://localhost:8000"))
    assert not ps.secure(QUrl("http://a.com"))
    assert ps.origin_of(QUrl("https://a.com:443/x")) == "https://a.com"
    assert ps.origin_of(QUrl("http://localhost:8000/")) == "http://localhost:8000"


def test_the_recovery_pin_brings_passkeys_back(keychain):
    assert recovery.pin_problem("1234567") and not recovery.pin_problem("correct horse")
    before = _new()
    assert recovery.set_pin("correct horse") and recovery.is_set()
    after = _new(user="b3RoZXI", name="other@example.com")  # (joins the copy without asking for the PIN)
    assert ps.unb64url(after["authenticatorData"])[32] & ps.BS
    # Another Mac: the list and the copy came over in a backup, the Keychain didn't
    keychain.clear()
    assert {p["id"] for p in ps.missing()} == {before["id"], after["id"]}
    with pytest.raises(OSError):
        ps.sign_in(before["id"], "eA", "https://example.com", verified=True)
    assert recovery.unlock("wrong horse") is None
    assert recovery.unlock("correct horse") == 2 and not ps.missing()
    assert ps.sign_in(after["id"], "eA", "https://example.com", verified=True)["signature"]


def test_a_new_pin_keeps_every_passkey():
    made = _new()
    recovery.set_pin("first pin 1")
    recovery.set_pin("second pin 2")
    ps.secure_store.delete(ps.KEY_ACCOUNT.format(made["id"]))
    assert recovery.unlock("first pin 1") is None and recovery.unlock("second pin 2") == 1


def test_a_passkey_made_before_the_pin_was_entered_on_a_restored_mac_is_backed_up_once_it_is(keychain):
    """Kept out of the copy while the PIN still needed entering (rightly: not to write over it), it was never added
    once the PIN was entered, though it was said to be backed up: gone on the next Mac."""
    before = _new()
    assert recovery.set_pin("correct horse")
    keychain.clear()  # (a backup restored on a new Mac)
    made_here = _new(user="aGVyZQ", name="here@example.com")
    assert recovery.unlock("correct horse") == 1
    keychain.clear()  # (and on to the next Mac)
    assert recovery.unlock("correct horse") == 2
    assert not ps.missing() and {before["id"], made_here["id"]} <= {p["id"] for p in ps.all_passkeys()}


def test_a_passkeys_list_that_cant_be_read_is_left_alone_not_started_over(keychain):
    """Set aside as other files are: every passkey went at once, the next one made wrote a list of just itself, and a
    PIN change then dropped every other passkey's key from the recovery copy."""
    first, second = _new(), _new(user="dHdv", name="two@example.com")
    assert recovery.set_pin("correct horse")
    path = ps._list_path()
    path.write_text('{"version": 1, "passkeys": [')  # (half written)
    assert ps.all_passkeys() == []
    with pytest.raises(OSError):
        _new(user="dGhyZWU", name="three@example.com")
    assert path.read_text() == '{"version": 1, "passkeys": ['  # (still there, as it was)
    assert recovery.set_pin("another pin 2")  # (and the copy keeps both keys)
    assert set(ps._open_vault(recovery.key())) == {first["id"], second["id"]}

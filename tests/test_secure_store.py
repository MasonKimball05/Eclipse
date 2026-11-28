"""Secrets only Eclipse can read: against a throwaway keychain file, never your login keychain."""

import subprocess

import pytest

from browser import secure_store

pytestmark = pytest.mark.mac  # (macOS's Keychain, on a throwaway keychain file)


@pytest.fixture(autouse=True)
def own_profile(monkeypatch):
    """As your own profile (no throwaway folder): its items are under the usual name. (A keychain file still.)"""
    monkeypatch.delenv("ECLIPSE_DATA_DIR", raising=False)


@pytest.fixture
def keychain(tmp_path):
    path = str(tmp_path / "test.keychain-db")
    subprocess.run(["security", "create-keychain", "-p", "test", path], check=True, capture_output=True)
    subprocess.run(["security", "unlock-keychain", "-p", "test", path], check=True, capture_output=True)
    yield secure_store.open_keychain(path), path
    subprocess.run(["security", "delete-keychain", path], capture_output=True)


def test_store_load_replace_and_delete(keychain):
    ref, _path = keychain
    assert secure_store.load("key", ref) is None
    assert secure_store.store("key", b"\x00first\xff", ref) and secure_store.load("key", ref) == b"\x00first\xff"
    assert secure_store.store("key", b"second", ref) and secure_store.load("key", ref) == b"second"
    assert secure_store.load("other", ref) is None
    assert secure_store.delete("key", ref) and secure_store.load("key", ref) is None
    assert secure_store.delete("key", ref)  # (already gone: fine)
    assert not secure_store.store("key", b"", ref)


def _trusted(dump, service):
    """The apps an item trusts, from `security dump-keychain -a` (one block per item)."""
    block = next(b for b in dump.split("keychain: ") if f'"svce"<blob>="{service}"' in b)
    return [line.split(":", 1)[1].strip() for line in block.splitlines() if line.strip()[:3] in ("0: ", "1: ")]


def test_only_eclipse_is_trusted_with_it_not_the_security_command(keychain):
    ref, path = keychain
    secure_store.store("key", b"secret", ref)
    subprocess.run(["security", "add-generic-password", "-s", "made-by-security", "-a", "x", "-w", "y", path],
                   check=True, capture_output=True)
    dump = subprocess.run(["security", "dump-keychain", "-a", path], capture_output=True, text=True).stdout
    assert any(app.startswith("/usr/bin/security") for app in _trusted(dump, "made-by-security"))
    ours = _trusted(dump, secure_store.SERVICE)
    assert ours and not any("/usr/bin/security" in app for app in ours)  # (anything else gets macOS's prompt)


def test_an_item_under_the_old_name_moves_to_the_new_one(keychain, monkeypatch):
    ref, path = keychain
    monkeypatch.setattr(secure_store, "SERVICE", secure_store.OLD_SERVICE)
    assert secure_store.store("key", b"from before", ref)  # (made as the app did before the rename)
    monkeypatch.undo()
    assert secure_store.load("key", ref) == b"from before"
    dump = subprocess.run(["security", "dump-keychain", path], capture_output=True, text=True).stdout
    assert '"Eclipse Vault"' in dump and "PythonBrowser Vault" not in dump


def test_deleting_one_also_deletes_its_copy_from_before_the_rename(keychain, monkeypatch):
    """Moved over only when read: a passkey deleted without being read since kept its private key under the old
    name."""
    ref, path = keychain
    monkeypatch.setattr(secure_store, "SERVICE", secure_store.OLD_SERVICE)
    assert secure_store.store("passkey:old", b"private key", ref)
    monkeypatch.setattr(secure_store, "SERVICE", "Eclipse Vault")
    assert secure_store.delete("passkey:old", ref)
    dump = subprocess.run(["security", "dump-keychain", path], capture_output=True, text=True).stdout
    assert "PythonBrowser Vault" not in dump


def test_a_throwaway_profiles_secrets_are_kept_apart_from_yours(keychain, monkeypatch, tmp_path):
    """./run.sh --fresh shared your Keychain items: Set PIN… there wrote over your recovery key."""
    ref, _path = keychain
    assert secure_store.store("recovery-key", b"yours", ref)
    monkeypatch.setenv("ECLIPSE_DATA_DIR", str(tmp_path / "fresh"))
    assert secure_store.load("recovery-key", ref) is None
    assert secure_store.store("recovery-key", b"the throwaway's", ref)
    monkeypatch.delenv("ECLIPSE_DATA_DIR")
    assert secure_store.load("recovery-key", ref) == b"yours"

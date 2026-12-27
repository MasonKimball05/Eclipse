"""The desktop's keyring keeping Eclipse's keys (Linux). The real thing only where ECLIPSE_TEST_KEYRING says there's a
keyring that's there for tests: never your own."""

import os

import pytest

from browser import linux_vault, secure_store


@pytest.fixture(autouse=True)
def no_real_keychain():
    """(conftest's stands in for secure_store's own functions, which are what's tested here: every keyring below is a
    stand-in, or one made for tests)"""


@pytest.mark.skipif(not os.environ.get("ECLIPSE_TEST_KEYRING"), reason="needs a keyring made for tests")
def test_a_secret_is_kept_changed_and_removed():
    assert linux_vault.available()
    keep = lambda secret, service="Eclipse Vault (test)": linux_vault.store(service, "key", secret, "Eclipse: test")
    get = lambda service="Eclipse Vault (test)": linux_vault.load(service, "key")
    assert get() is None
    assert keep(bytes(range(256))) and get() == bytes(range(256))  # (any bytes)
    assert keep(b"second") and get() == b"second"
    assert keep(b"other's", "Eclipse Vault (another)") and get() == b"second"  # (a throwaway profile's apart)
    assert linux_vault.delete("Eclipse Vault (test)", "key") and get() is None
    assert linux_vault.delete("Eclipse Vault (test)", "key") and get("Eclipse Vault (another)") == b"other's"
    linux_vault.delete("Eclipse Vault (another)", "key")


def test_without_a_desktop_theres_no_keyring(monkeypatch):
    monkeypatch.setattr(linux_vault, "_secret", object())
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    assert not linux_vault.available() and linux_vault.load("s", "a") is None and not linux_vault.store("s", "a", b"x")


def test_secure_store_uses_it(monkeypatch):
    kept = {}
    monkeypatch.setattr(linux_vault, "available", lambda: True)
    monkeypatch.setattr(secure_store, "_sec", None)
    monkeypatch.setattr(secure_store.windows_vault, "available", lambda: False)
    monkeypatch.setattr(linux_vault, "store", lambda service, account, secret, label="": kept.update({(service, account): secret}) or True)
    monkeypatch.setattr(linux_vault, "load", lambda service, account: kept.get((service, account)))
    monkeypatch.setattr(linux_vault, "delete", lambda service, account: bool(kept.pop((service, account), 1)))
    service = secure_store._service()
    assert secure_store.available() and secure_store.store("k", b"s") and kept == {(service, "k"): b"s"}
    assert secure_store.load("k") == b"s" and secure_store.delete("k") and not kept

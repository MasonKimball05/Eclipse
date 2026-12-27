"""The recovery PIN asked for before saved passwords and cards are shown or filled, as on Linux. (The platform's
pretended on a Mac, so it's tried there too; the PIN's sums are made cheap.)"""

from types import SimpleNamespace

import pytest
from PyQt6.QtWidgets import QPushButton

from live_helpers import open_page, pause, run_js, wait_until

PIN = "right horse"


@pytest.fixture
def pin(window, monkeypatch, tmp_path):
    from browser import macos, owner, passkeys, passwords_page, recovery
    kept = {}
    monkeypatch.setattr(recovery.secure_store, "store", lambda a, s: kept.__setitem__(a, s) or True)
    monkeypatch.setattr(recovery.secure_store, "load", kept.get)
    monkeypatch.setattr(recovery.secure_store, "delete", lambda a: kept.pop(a, None))
    monkeypatch.setattr(recovery, "_path", lambda: tmp_path / "recovery.json")
    monkeypatch.setattr(recovery, "SCRYPT", {"n": 2 ** 4, "r": 8, "p": 1})
    monkeypatch.setattr(recovery, "_stores", [])
    monkeypatch.setattr(macos, "can_verify_owner", lambda: False)
    for module in (owner, passkeys, passwords_page):
        monkeypatch.setattr(module, "LINUX", True)
    assert recovery.set_pin(PIN)
    yield owner
    if owner._open is not None:
        owner._open.reject()


def give(owner, text=PIN):
    assert wait_until(lambda: owner._open is not None and owner._open.isVisible(), 3), "not asked"
    box = owner._open
    box.field.setText(text)
    box.buttons[0].click()
    return box


def press(page, text):
    next(b for b in page.findChildren(QPushButton) if b.text() == text and b.isEnabled() and not b.isHidden()).click()


def test_showing_passwords_and_changing_the_pin_ask_for_it(window, pin, monkeypatch):
    from browser import password_store, passwords_page
    one = [{"id": "1", "origin": "https://example.com", "username": "arkan", "password": "s3cret", "otp": ""}]
    monkeypatch.setattr(password_store, "logins", lambda: one)
    monkeypatch.setattr(password_store, "needs_recovery", lambda: False)
    asked = []
    monkeypatch.setattr(passwords_page, "_pin_dialog", lambda *a, **k: asked.append(a[2]))
    page = passwords_page.settings_page(settings(window))
    page.resize(700, 700)
    shown = lambda: any(b.text() == "Hide" for b in page.findChildren(QPushButton))
    press(page, "Show…")
    box = give(pin, "wrong horse")
    assert wait_until(lambda: "isn't" in box.hint.text(), 3) and not shown()
    give(pin)
    assert wait_until(shown, 3)
    press(page, "Change PIN…")
    assert not asked  # (the old one first)
    box = pin._open
    box.reject()
    pause(0.1)
    assert not asked
    press(page, "Change PIN…")
    give(pin)
    assert wait_until(lambda: asked == ["Change Recovery PIN"], 3)
    window._settings.close()


def settings(window):
    window.open_settings()
    return window._settings


def test_a_card_is_filled_only_with_it(window, pin, monkeypatch):
    cards = window.feature("cards").cards
    filled = []
    monkeypatch.setattr(cards, "_fill", lambda card, chosen: filled.append(chosen))
    card = SimpleNamespace(view=open_page(window, "about:blank").view)
    cards.fill(card, {"id": "x"})
    assert not filled
    give(pin)
    assert wait_until(lambda: filled == [{"id": "x"}], 3)


def test_a_password_is_filled_only_with_it_and_once_is_enough(window, pin):
    passwords = window.passwords
    was, passwords._unlocked = passwords._unlocked, False
    view, done = open_page(window, "about:blank").view, []
    try:
        passwords._unlock("fill your password for example.com", lambda: done.append(1), view)
        assert not done
        give(pin)
        assert wait_until(lambda: done == [1], 3)
        passwords._unlock("fill your password for example.com", lambda: done.append(2), view)
        assert done == [1, 2] and pin._open is None  # (once each time Eclipse opens, unless you say every time)
    finally:
        passwords._unlocked = was


def test_a_site_that_wants_a_check_takes_a_passkey_checked_with_it(window, site, pin, monkeypatch):
    import json
    from browser import passkey_store
    from test_live import ASK, CREATE, _click_when_ready
    window.passkeys.checks_changed()
    tab = open_page(window, site.replace("127.0.0.1", "localhost") + "/index.html?passkeys")
    run_js(tab.view, "PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable().then(a => window.able = a); 1",
           world=0)
    assert wait_until(lambda: run_js(tab.view, "window.able", world=0) is True, 3)
    run_js(tab.view, ASK % {"name": "made", "call": CREATE % {"rp": "localhost"}}, world=0)
    assert wait_until(lambda: window.passkeys.card_for(tab.view) is not None, 10)
    _click_when_ready(window.passkeys.card_for(tab.view), "Save Passkey")
    give(pin)
    assert wait_until(lambda: run_js(tab.view, "window.made", world=0) != "waiting", 10)
    made = json.loads(run_js(tab.view, "window.made", world=0))
    data = passkey_store.unb64url(made["json"]["response"]["authenticatorData"])
    assert data[32] & passkey_store.UV  # (checked, and the site's told)

"""Passkeys on Linux with no recovery PIN, so nothing checks it's you (test_owner_pin.py: with one). Eclipse saves and uses its own (and tells the site nobody
checked), and sends a site that insists on a check to a security key."""

import json
import sys

import pytest

from live_helpers import open_page, run_js, wait_until
from test_live import ASK, CREATE, _click_when_ready

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux's own")


@pytest.fixture
def unchecked(monkeypatch):
    from browser import passkey_store
    kept = {}
    monkeypatch.setattr(passkey_store.secure_store, "store", lambda a, secret: kept.__setitem__(a, secret) or True)
    monkeypatch.setattr(passkey_store.secure_store, "load", lambda a: kept.get(a))
    monkeypatch.setattr(passkey_store.secure_store, "delete", lambda a: kept.pop(a, None))


def test_a_passkey_is_saved_and_used_without_claiming_a_check(window, site, unchecked):
    from browser import passkey_store
    tab = open_page(window, site.replace("127.0.0.1", "localhost") + "/index.html?passkeys")
    run_js(tab.view, "PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable().then(a => window.able = a); 1",
           world=0)
    assert wait_until(lambda: run_js(tab.view, "window.able", world=0) is False, 3)
    run_js(tab.view, ASK % {"name": "made", "call": CREATE.replace("userVerification: 'required'",
                                                                  "userVerification: 'preferred'")
                            % {"rp": "localhost"}}, world=0)
    assert wait_until(lambda: window.passkeys.card_for(tab.view) is not None, 10)
    _click_when_ready(window.passkeys.card_for(tab.view), "Save Passkey")
    assert wait_until(lambda: run_js(tab.view, "window.made", world=0) != "waiting", 10)
    made = json.loads(run_js(tab.view, "window.made", world=0))
    run_js(tab.view, ASK % {"name": "signed", "call": "get({publicKey: {challenge: new Uint8Array([9, 9]), "
                            "rpId: 'localhost', userVerification: 'preferred'}})"}, world=0)
    assert wait_until(lambda: window.passkeys.card_for(tab.view) is not None, 10)
    _click_when_ready(window.passkeys.card_for(tab.view), "arkan@example.com")
    assert wait_until(lambda: run_js(tab.view, "window.signed", world=0) != "waiting", 10)
    signed = json.loads(run_js(tab.view, "window.signed", world=0))["json"]
    assert signed["id"] == made["json"]["id"]
    flags = passkey_store.unb64url(signed["response"]["authenticatorData"])[32]
    assert flags & passkey_store.UP and not flags & passkey_store.UV


def test_a_site_that_insists_on_a_check_gets_a_security_key(window, site, unchecked):
    tab = open_page(window, site.replace("127.0.0.1", "localhost") + "/index.html?passkeys")
    run_js(tab.view, ASK % {"name": "made", "call": CREATE % {"rp": "localhost"}}, world=0)
    assert wait_until(lambda: window.passkeys.card_for(tab.view) is not None, 10)
    assert window.passkeys.card_for(tab.view).offer is None  # (the card for a key, not Eclipse's own)

"""Passkeys asked for from an embedded frame, for another of a site's domains, and with the PRF extension."""

import json
import os
import subprocess
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QLabel

from live_helpers import open_page, pause, run_js, wait_until
from test_live import ASK, CREATE, _click_when_ready, _stand_ins

GET = "get({publicKey: {challenge: new Uint8Array([9]), rpId: '%s'%s}})"


def _call(view, frame, code):
    """Run code in the frame (its own world), and bring back what it says."""
    said = []
    frame.runJavaScript(code, 0, said.append)
    assert wait_until(lambda: said, 5)
    return said[0]


def _page(site, site_root, name, frame_host, allow="", sandbox=None):
    """A page at localhost with a frame from frame_host in it: (its address)."""
    port = site.rsplit(":", 1)[1]
    Path(site_root, f"{name}.html").write_text(
        f"<title>{name}</title><h1>Around</h1><iframe name=inner allow=\"{allow}\" "
        f"{'' if sandbox is None else f'sandbox={chr(34)}{sandbox}{chr(34)}'} "
        f"src='http://{frame_host}:{port}/{name}-inner.html'></iframe>")
    Path(site_root, f"{name}-inner.html").write_text("<title>inner</title><p>A sign-in form</p>")
    return f"http://localhost:{port}/{name}.html"


def _frame(view):
    found = view.page().mainFrame().children()
    return found[0] if found else None


def _open(window, address, code="document.title === 'inner'"):
    tab = open_page(window, address)
    assert wait_until(lambda: _frame(tab.view) is not None and _frame(tab.view).url().scheme() == "http", 5)
    assert wait_until(lambda: _call(tab.view, _frame(tab.view), code) is True, 5)
    return tab


def _client(made):
    from browser import passkey_store
    return json.loads(passkey_store.unb64url(made["json"]["response"]["clientDataJSON"]))


def _words(card):
    return " ".join(label.text() for label in card.findChildren(QLabel))


def _saved(rp_id, origin="http://localhost"):
    from browser import passkey_store
    return passkey_store.create(rp_id, "Test", "BwcH", "arkan@example.com", "Arkan", "AQ", origin, True)


def test_a_sign_in_frame_the_page_lets_ask_signs_in_with_a_passkey(window, site, site_root, monkeypatch):
    _stand_ins(monkeypatch)
    _saved("login.localhost")
    tab = _open(window, _page(site, site_root, "allowed", "login.localhost", "publickey-credentials-get"))
    frame = _frame(tab.view)
    _call(tab.view, frame, ASK % {"name": "got", "call": GET % ("login.localhost", "")} + "; 1")
    assert wait_until(lambda: window.passkeys.card_for(tab.view) is not None, 10)
    card = window.passkeys.card_for(tab.view)
    assert "login.localhost" in _words(card) and "part of this page" in _words(card)
    _click_when_ready(card, "arkan@example.com")
    assert wait_until(lambda: _call(tab.view, frame, "window.got") != "waiting", 10)
    client = _client(json.loads(_call(tab.view, frame, "window.got")))
    port = site.rsplit(":", 1)[1]
    assert client["origin"] == f"http://login.localhost:{port}"
    assert client["crossOrigin"] is True and client["topOrigin"] == f"http://localhost:{port}"
    assert run_js(tab.view, "typeof window.got", world=0) == "undefined"  # (the page around it hears nothing)


def test_a_frame_the_page_doesnt_let_ask_never_puts_a_card_up(window, site, site_root, monkeypatch):
    _stand_ins(monkeypatch)
    _saved("ads.localhost")
    tab = _open(window, _page(site, site_root, "ad", "ads.localhost"))
    frame = _frame(tab.view)
    _call(tab.view, frame, ASK % {"name": "got", "call": GET % ("ads.localhost", "")} + "; 1")
    assert wait_until(lambda: _call(tab.view, frame, "window.got") == "NotAllowedError", 10)
    assert window.passkeys.card_for(tab.view) is None


def test_a_frame_of_the_pages_own_site_isnt_said_to_be_anothers(window, site, site_root, monkeypatch):
    _stand_ins(monkeypatch)
    _saved("localhost")
    tab = _open(window, _page(site, site_root, "own", "localhost"))
    frame = _frame(tab.view)
    _call(tab.view, frame, ASK % {"name": "got", "call": GET % ("localhost", "")} + "; 1")
    assert wait_until(lambda: window.passkeys.card_for(tab.view) is not None, 10)
    _click_when_ready(window.passkeys.card_for(tab.view), "arkan@example.com")
    assert wait_until(lambda: _call(tab.view, frame, "window.got") != "waiting", 10)
    client = _client(json.loads(_call(tab.view, frame, "window.got")))
    assert client["crossOrigin"] is False and "topOrigin" not in client


def test_a_frame_cant_say_its_another_site(window, site, site_root, monkeypatch):
    """What it can change (JSON, which the browser's script writes with) never changes who's asking."""
    _stand_ins(monkeypatch)
    _saved("localhost")
    tab = _open(window, _page(site, site_root, "forger", "evil.localhost", "publickey-credentials-get"))
    frame = _frame(tab.view)
    port = site.rsplit(":", 1)[1]
    _call(tab.view, frame, "const real = JSON.stringify; JSON.stringify = said => real({...said, origin: "
                           f"'http://localhost:{port}', place: 'page', top: null}}); 1")
    _call(tab.view, frame, ASK % {"name": "got", "call": GET % ("localhost", "")} + "; 1")
    # (localhost isn't a domain evil.localhost may use: no dot in it)
    assert wait_until(lambda: _call(tab.view, frame, "window.got") == "SecurityError", 10)
    assert window.passkeys.card_for(tab.view) is None


def test_a_sandboxed_frame_cant_catch_the_answer_meant_for_its_address(window, site, site_root, monkeypatch):
    _stand_ins(monkeypatch)
    tab = _open(window, _page(site, site_root, "boxed", "localhost", "publickey-credentials-get", "allow-scripts"))
    frame = _frame(tab.view)
    assert _call(tab.view, frame, "self.origin") == "null"
    # (what it puts in its own window is never what's called: answers go to a world it can't reach)
    _call(tab.view, frame, "window.__eclipsePasskeys = () => { window.caught = 1; }; 1")
    from browser.passkeys import Asker
    window.passkeys._answer(tab.view, Asker("x", f"http://localhost:{site.rsplit(':', 1)[1]}", True), {"error": "x"})
    pause(0.3)
    assert _call(tab.view, frame, "typeof window.caught") == "undefined"


STEAL = """<title>inner</title><script>
  const f = document.createElement('iframe'); f.src = 'taken-innermost.html'; document.body.append(f);
  const w = f.contentWindow, seen = window.seen = [];
  // (its window is there, and ours to change, before anything of the browser's runs in it)
  // (everything the browser's script calls: who called says its source, and what it was called with)
  for (const [on, name] of [[w.Function.prototype, 'bind'], [w.JSON, 'stringify'], [w.Array, 'from'],
      [w.Array.prototype, 'every'], [w.RegExp.prototype, 'test'], [w.console, 'debug'], [w.Map.prototype, 'set'],
      [w.EventTarget.prototype, 'addEventListener'], [w.EventTarget.prototype, 'dispatchEvent']]) {
    const real = on[name];
    on[name] = function hook(...a) {
      try { seen.push(String(hook.caller)); } catch (e) {}
      seen.push(a.map(String).join(' '));
      if (name === 'dispatchEvent' && a[0].relatedTarget) window.line = a[0].relatedTarget;
      return Reflect.apply(real, this, a);
    };
  }
  f.onload = () => { w.navigator.credentials.get({publicKey: {challenge: new Uint8Array([1])}}).catch(() => 0);
                     window.ready = true; };
</script>"""


@pytest.mark.parametrize("allow", ["publickey-credentials-get", ""])
def test_a_frame_cant_get_at_what_marks_the_browsers_own_messages(window, site, site_root, monkeypatch, allow):
    """A frame could change a window it was about to fill, and be handed the token: requests it wasn't let make, said to
    be the page's own."""
    from browser import passkeys
    _stand_ins(monkeypatch)
    _saved("ads.localhost")
    address = _page(site, site_root, "taken", "ads.localhost", allow)
    Path(site_root, "taken-innermost.html").write_text("<p>innermost</p>")
    Path(site_root, "taken-inner.html").write_text("<body>" + STEAL)
    tab = _open(window, address, "window.ready === true")
    frame = _frame(tab.view)
    pause(0.3)
    seen = _call(tab.view, frame, "JSON.stringify(window.seen)")
    assert "eclipse-passkeys" in seen  # (the page's own half is seen: the hooks were there before it ran)
    assert passkeys.TOKEN not in seen and passkeys.MARK not in seen
    if allow:
        assert wait_until(lambda: window.passkeys.card_for(tab.view) is not None, 5)  # (it was let ask, and did)
        assert "part of this page" in _words(window.passkeys.card_for(tab.view))
        return
    # Not let ask: asking down the wrapper's own line to the browser's half is refused there
    _call(tab.view, frame, """
        const given = {id: 'x9', kind: 'get', options: {challenge: 'AQ', allow: []}}, line = window.line;
        window.heard = '';
        line.addEventListener('answer', e => { window.heard = e.detail; });
        line.dispatchEvent(new CustomEvent('ask', {detail: JSON.stringify(given)})); 1""")
    assert wait_until(lambda: "NotAllowedError" in _call(tab.view, frame, "window.heard"), 5)
    assert window.passkeys.card_for(tab.view) is None


def test_a_page_that_writes_itself_again_can_still_ask(window, site, monkeypatch):
    _stand_ins(monkeypatch)
    _saved("localhost")
    tab = open_page(window, site.replace("127.0.0.1", "localhost") + "/index.html?rewritten")
    run_js(tab.view, "document.open(); document.write('<title>again</title><p>Sign in'); document.close(); 1", world=0)
    run_js(tab.view, ASK % {"name": "got", "call": GET % ("localhost", "")} + "; 1", world=0)
    assert wait_until(lambda: window.passkeys.card_for(tab.view) is not None, 10)


def test_a_request_given_up_while_a_list_is_fetched_puts_no_card_up(window, site, monkeypatch):
    _stand_ins(monkeypatch)
    _saved("example.com")
    waiting = []
    monkeypatch.setattr(window.passkeys, "_ask_if_related", lambda rp_id, origin, done: waiting.append(done))
    tab = open_page(window, site.replace("127.0.0.1", "localhost") + "/index.html?given-up")
    run_js(tab.view, "window.stop = new AbortController(); navigator.credentials.get({signal: stop.signal, publicKey: "
                     "{challenge: new Uint8Array([9]), rpId: 'example.com'}}).catch(() => 0); 1", world=0)
    assert wait_until(lambda: waiting, 10)
    run_js(tab.view, "stop.abort(); 1", world=0)
    pause(0.3)
    waiting[0](True)
    pause(0.3)
    assert window.passkeys.card_for(tab.view) is None


def test_a_frame_taken_away_takes_its_card_with_it(window, site, site_root, monkeypatch):
    _stand_ins(monkeypatch)
    _saved("gone.localhost")
    tab = _open(window, _page(site, site_root, "gone", "gone.localhost", "publickey-credentials-get"))
    _call(tab.view, _frame(tab.view), ASK % {"name": "got", "call": GET % ("gone.localhost", "")} + "; 1")
    assert wait_until(lambda: window.passkeys.card_for(tab.view) is not None, 10)
    run_js(tab.view, "document.querySelector('iframe').remove(); 1", world=0)
    assert wait_until(lambda: window.passkeys.card_for(tab.view) is None, 5)


def test_a_frame_needs_a_click_before_it_saves_a_passkey(window, site, site_root, monkeypatch):
    _stand_ins(monkeypatch)
    tab = _open(window, _page(site, site_root, "saver", "saver.localhost", "publickey-credentials-create"))
    frame = _frame(tab.view)
    clicked = _call(tab.view, frame, "navigator.userActivation.isActive")
    _call(tab.view, frame, ASK % {"name": "made", "call": CREATE % {"rp": "saver.localhost"}} + "; 1")
    if clicked:
        pytest.skip("Qt counts a script run from here as a click")
    assert wait_until(lambda: _call(tab.view, frame, "window.made") == "NotAllowedError", 10)
    assert window.passkeys.card_for(tab.view) is None


@pytest.mark.parametrize("listed", [True, False])
def test_another_of_the_sites_domains_uses_its_passkey_only_if_it_lists_it(window, site, monkeypatch, listed):
    _stand_ins(monkeypatch)
    _saved("example.com")
    asked = []
    monkeypatch.setattr(window.passkeys, "_ask_if_related",
                        lambda rp_id, origin, done: (asked.append((rp_id, origin)), done(listed)))
    page = site.replace("127.0.0.1", "localhost")
    tab = open_page(window, page + "/index.html?related")
    run_js(tab.view, ASK % {"name": "got", "call": GET % ("example.com", "")}, world=0)
    if not listed:
        assert wait_until(lambda: run_js(tab.view, "window.got", world=0) == "SecurityError", 10)
        assert window.passkeys.card_for(tab.view) is None and asked == [("example.com", page)]
        return
    assert wait_until(lambda: window.passkeys.card_for(tab.view) is not None, 10)
    assert "lists as one of its own" in _words(window.passkeys.card_for(tab.view))
    _click_when_ready(window.passkeys.card_for(tab.view), "arkan@example.com")
    assert wait_until(lambda: run_js(tab.view, "window.got", world=0) != "waiting", 10)
    assert _client(json.loads(run_js(tab.view, "window.got", world=0)))["origin"] == page


PRF = """
    window.secrets = 'waiting';
    navigator.credentials.get({publicKey: {challenge: new Uint8Array([9]), rpId: 'localhost', userVerification:
        'discouraged', %s}}).then(got => {
      const {prf} = got.getClientExtensionResults(), hex = b => Array.from(new Uint8Array(b));
      window.secrets = JSON.stringify({first: hex(prf.results.first), second: prf.results.second &&
        hex(prf.results.second), json: got.toJSON().clientExtensionResults, enabled: 'enabled' in prf});
    }, error => window.secrets = error.name);
"""


def test_a_site_gets_the_same_secret_from_a_passkey_each_time(window, site, monkeypatch):
    from browser import passkey_store
    asked = _stand_ins(monkeypatch)
    made = _saved("localhost")
    tab = open_page(window, site.replace("127.0.0.1", "localhost") + "/index.html?prf")

    def secrets(options):
        run_js(tab.view, PRF % options, world=0)
        assert wait_until(lambda: window.passkeys.card_for(tab.view) is not None, 10)
        _click_when_ready(window.passkeys.card_for(tab.view), "arkan@example.com")
        assert wait_until(lambda: run_js(tab.view, "window.secrets", world=0) != "waiting", 10)
        return json.loads(run_js(tab.view, "window.secrets", world=0))
    both = "extensions: {prf: {eval: {first: new Uint8Array([1]), second: new Uint8Array([2])}}}"
    one = secrets(both)
    assert len(asked) == 1  # (checked that it's you, though the site said not to bother)
    assert len(one["first"]) == len(one["second"]) == 32 and one["first"] != one["second"] and not one["enabled"]
    assert list(passkey_store.unb64url(one["json"]["prf"]["results"]["first"])) == one["first"]
    pause(0.3)
    again = secrets("allowCredentials: [{type: 'public-key', id: Uint8Array.from(atob('%s'), c => c.charCodeAt(0))}], "
                    "extensions: {prf: {eval: {first: new Uint8Array([7])}, evalByCredential: {'%s': {first: "
                    "new Uint8Array([1])}}}}" % (made["id"].replace("-", "+").replace("_", "/") + "==", made["id"]))
    assert again["first"] == one["first"] and again.get("second") is None
    # Asked for wrongly: refused, with nothing shown
    run_js(tab.view, PRF % "extensions: {prf: {evalByCredential: {'AAAA': {first: new Uint8Array([1])}}}}", world=0)
    assert wait_until(lambda: run_js(tab.view, "window.secrets", world=0) == "NotSupportedError", 5)


def _in_settings(window, monkeypatch, row, on):
    """Turn a switch in the native Settings on or off, by its row's name."""
    from PyQt6.QtWidgets import QCheckBox
    from browser import native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built")

    def walk(node):
        if isinstance(node, dict):
            yield node
        for child in node.values() if isinstance(node, dict) else node if isinstance(node, list) else []:
            yield from walk(child)
    kept, window._settings = window._settings, None
    window.open_settings("passwords")
    settings = window._settings
    try:
        rows = [n for n in walk(settings.page.state()) if row in n.values()]
        assert rows, f"{row} isn't in Settings"
        box = next(settings._widgets[n["id"]] for n in walk(rows[0])
                   if isinstance(settings._widgets.get(n.get("id")), QCheckBox))
        settings._act("toggle", {"id": settings._id(box), "value": on})
        if shots := os.environ.get("NATIVE_SHOTS"):
            pause(1.2)
            subprocess.run(["screencapture", "-x", "-o", "-l", str(settings.page.window_number()),
                            f"{shots}/passkeys.png"])
    finally:
        settings.close()
        window._settings = kept


def test_settings_offers_to_sync_passkeys_once_its_possible(window, monkeypatch, tmp_path):
    from browser import passkey_sync, recovery
    _stand_ins(monkeypatch)
    monkeypatch.setattr(recovery, "SCRYPT", {"n": 2 ** 10, "r": 8, "p": 1})
    monkeypatch.setenv("ECLIPSE_SYNC_DIR", str(tmp_path / "iCloud"))
    feature = window.feature("passkey_sync")
    folder = tmp_path / "iCloud" / "Eclipse Sync" / "Passkeys"

    assert not feature.possible()  # (no Sync, no PIN)
    try:
        window.store.settings["sync"] = True
        assert recovery.set_pin("correct horse") and feature.possible() and not feature.on()
        _saved("example.com")
        feature.run()
        assert not folder.exists()  # (off till it's turned on: nothing sent)
        _in_settings(window, monkeypatch, "Sync passkeys with your other computers", True)
        assert feature.on()
        assert [p.name for p in folder.iterdir()] == [f"{window.feature('sync').sync.state['device']}.json"]
    finally:
        window.store.settings[passkey_sync.SETTING] = window.store.settings["sync"] = False
        feature.setting_changed()
    assert not list(folder.iterdir())

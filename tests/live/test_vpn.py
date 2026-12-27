# A VPN extension, connected for real to a stand-in for a VPN's server on this Mac: nothing gets around it.
# Run with:  python -m pytest tests/live --live -k vpn

import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from vpn_stand_in import StandIn, certificate


class _Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.hits.append(self.path)
        body = b"<title>the site</title><body>hello"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def facts(tmp_path):
    ca, cert, key = certificate(tmp_path)
    site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    site.hits = []
    threading.Thread(target=site.serve_forever, daemon=True).start()
    vpn = StandIn(cert, key, site.server_address)
    drop, over = tmp_path / "drop", threading.Event()

    def watch():
        while not over.wait(0.05):
            if drop.exists():
                vpn.close()
                drop.unlink()
    threading.Thread(target=watch, daemon=True).start()
    (tmp_path / "facts.json").write_text(json.dumps({"ca": str(ca), "site": site.server_port, "vpn": vpn.port,
                                                     "drop": str(drop)}))
    (tmp_path / "data").mkdir()
    yield tmp_path, site, vpn
    over.set()
    vpn.close()
    site.shutdown()
    site.server_close()


def _launch(which, folder):
    done = subprocess.run([sys.executable, str(Path(__file__).parent / "vpn_launch.py"), which, str(folder / "data"),
                           str(folder / "facts.json")], capture_output=True, text=True, timeout=110,
                          env={k: v for k, v in os.environ.items() if k != "ECLIPSE_LIVE"})
    found = [line for line in done.stdout.splitlines() if line.startswith("FOUND ")]
    assert found, done.stdout[-2000:] + done.stderr[-4000:]
    return json.loads(found[-1][6:])


def test_a_vpn_connects_through_a_restart_and_nothing_gets_around_it(facts):
    folder, site, vpn = facts
    first = _launch("first", folder)
    print(first)
    assert not first["protected"] and first["firefox"] is False and first["quiet"]
    assert first["restarts"] and first["said"] is None  # (asked to restart; never told it's connected before it is)
    assert first["note"]["protected"] and first["session kept"]
    assert vpn.seen == [] and site.hits.count("/kept") == 1
    site.hits.clear()

    second = _launch("second", folder)
    print(second)
    assert second["protected"] and second["reopened"]
    assert second["said"] == {"error": None, "control": "controlled_by_this_extension"}
    assert second["challenge"] == [True, "127.0.0.1"]
    for way in ("page", "private", "qt", "python", "program"):
        assert second[way], way
    asked = [line.split(" ")[1].split("/", 3)[-1] for line in vpn.seen if not line.startswith("CONNECT")]
    for path in ("kept", "page", "private", "qt", "python", "program"):
        assert path in asked, path
    straight = [hit for hit in site.hits if hit.lstrip("/") not in asked]
    assert set(straight) <= {"/left-out", "/off"} and "/left-out" in straight, straight
    assert second["leaked"] == 0 and second["found"] == []
    assert second["dropped"] == [False, False] and "/dropped" not in site.hits
    assert any("PROXY_CONNECTION_FAILED" in e or "TUNNEL" in e for e in second["errors"])
    assert second["off"] == [True, True] and "changed: controllable_by_this_extension" in second["log"]
    assert any("The VPN is off" in t for t in second["toasts"])
    assert second["note"]["protected"] is False and not second["session kept"]


# --- What's asked and answered, in one window (its relay stood in for) -----------------------------------

FIXTURE = Path(__file__).parent.parent / "fixtures" / "vpn_extension"


@pytest.fixture
def vpn(window, monkeypatch):
    """The stand-in extension, added; `vpn.restarts` counts what would have been restarts."""
    host = window.feature("extensions").host
    vpn = host.vpn
    vpn.restarts = []
    monkeypatch.setattr(vpn, "restart", lambda: vpn.restarts.append(1))
    vpn.ext_id = _add(host, FIXTURE)
    return vpn


def _add(host, folder):
    from browser.ext import chrome
    from live_helpers import wait_until
    ext_id = chrome.install_folder(folder)
    host.add_extension(ext_id)
    assert wait_until(lambda: not host.backgrounds[ext_id].isLoading(), 10)
    return ext_id


def _said(vpn, code="self.said || null"):
    from live_helpers import wait_until
    box = []
    vpn.host.backgrounds[vpn.ext_id].runJavaScript(code, 0, box.append)
    wait_until(lambda: box, 5)
    return box[0] if box else None


class _Relay:
    def __init__(self):
        self.did, self.ask, self.trouble = [], None, None

    def upstream(self, server, left_out):
        self.did.append(server.host)

    def wait(self, left_out=None):
        self.did.append("wait")

    def direct(self):
        self.did.append("direct")

    def answer(self, *said):
        self.did.append(said)


def test_a_restart_is_asked_for_when_you_arent_at_the_extension_and_no_is_no(window, vpn, monkeypatch):
    from browser import prompts
    from live_helpers import pause, wait_until
    asked = []
    monkeypatch.setattr(prompts, "choose", lambda parent, title, text, buttons, on_choice, **more: asked.append((text, on_choice, more)))
    pause(0.3)
    connect = "connect({host: 'vpn.test', port: 443}); 1"  # (by itself: connecting as it starts, say)
    # (twice at once, as Proton VPN's does: the second waits too. Refused, it took itself for failed, and forgot its server)
    _said(vpn, "self.both = []; for (const _ of 'ab') connect({host: 'vpn.test', port: 443}).then((said) => both.push(said.error)); 1")
    assert wait_until(lambda: asked, 5) and vpn.restarts == []
    pause(0.3)
    assert _said(vpn, "self.both.length") == 0 and len(vpn._waits) == 2 and len(asked) == 1
    assert "Stand-in VPN" in asked[0][0] and "video calls" in asked[0][2]["detail"]
    asked[0][2]["on_cancel"]()
    assert wait_until(lambda: _said(vpn), 5)
    assert wait_until(lambda: _said(vpn, "self.both.length") == 2, 5) and "restart" in _said(vpn)["error"] and _said(vpn)["control"] == "controllable_by_this_extension"
    _said(vpn, "self.said = null; " + connect)  # (nor asked again at once)
    assert wait_until(lambda: _said(vpn), 5) and _said(vpn)["error"] and len(asked) == 1
    from browser import storage
    assert not (storage.data_dir() / "vpn.json").exists() and vpn.restarts == []


def test_connecting_on_a_call_says_what_youd_lose(window, vpn, monkeypatch):
    from browser import prompts
    from live_helpers import wait_until
    asked = []
    monkeypatch.setattr(prompts, "choose", lambda *a, **more: asked.append((a, more)))
    window.open_url(vpn.host.extensions[vpn.ext_id].url("popup.html"))
    assert wait_until(lambda: window.current_tab.view and window.current_tab.title == "VPN", 10)
    window.permissions._capturing.add(1)
    try:
        window.current_tab.view.page().runJavaScript("window.connect({host: 'vpn.test', port: 443}); 1")
        assert wait_until(lambda: asked, 5) and "using your camera" in asked[0][1]["detail"] and vpn.restarts == []
        asked[0][0][4](0)
        assert vpn.restarts == [1]
    finally:
        window.permissions._capturing.discard(1)


def test_pressing_connect_asks_first_and_again_after_a_no(window, vpn, monkeypatch):
    """It once restarted without a word, as you'd pressed Connect: it looked like a crash."""
    from browser import prompts
    from live_helpers import pause, wait_until
    asked = []
    monkeypatch.setattr(prompts, "choose", lambda *a, **more: asked.append((a, more)))
    window.open_url(vpn.host.extensions[vpn.ext_id].url("popup.html"))
    assert wait_until(lambda: window.current_tab.view and window.current_tab.title == "VPN", 10)
    press = lambda: window.current_tab.view.page().runJavaScript("window.connect({host: 'vpn.test', port: 443}); 1")  # noqa: E731
    press()
    assert wait_until(lambda: asked, 5)
    pause(0.6)
    assert vpn.restarts == [] and "not sent" in asked[0][1]["detail"]
    asked[0][1]["on_cancel"]()
    press()  # (pressed again: asked again, at once)
    assert wait_until(lambda: len(asked) == 2, 5) and vpn.restarts == []
    asked[1][0][4](0)
    assert vpn.restarts == [1]


def test_once_protected_it_connects_and_lets_go_without_restarting(window, vpn, monkeypatch, tmp_path):
    from browser import storage
    from browser.ext import vpn as module
    from live_helpers import wait_until
    relay = _Relay()
    monkeypatch.setattr(module, "relay", relay)
    note = lambda: storage.read_json(storage.data_dir() / "vpn.json")  # noqa: E731
    _said(vpn, "connect({host: 'vpn.test', port: 443}); 1")
    assert wait_until(lambda: _said(vpn), 5) and _said(vpn) == {"error": None, "control": "controlled_by_this_extension"}
    assert relay.did == ["vpn.test"] and note()["protected"] and vpn.restarts == []
    kept = storage.data_dir() / "vpn_session.json"  # (already: a crash comes back connected too)
    assert storage.read_json(kept)["session"]["server"]["host"] == "vpn.test" and kept.stat().st_mode & 0o077 == 0
    # Its password: from its onAuthRequired, and only its own
    from browser.ext.relay import Server
    vpn._get_password(7, Server("https", "vpn.test", 443), "vpn")
    assert wait_until(lambda: (7, "me", "open sesame") in relay.did, 5)
    vpn.password("another", 8, {"authCredentials": {"username": "x"}})
    assert len(relay.did) == 2
    # Another VPN's extension can't take it over, or turn it off
    other = tmp_path / "other"
    other.mkdir()
    (other / "manifest.json").write_text(json.dumps({"name": "Other", "version": "1", "manifest_version": 3,
                                                     "background": {"service_worker": "b.js"}, "permissions": ["proxy"]}))
    (other / "b.js").write_text("chrome.proxy.settings.clear({})")
    second = _add(vpn.host, other)
    assert vpn.get(second)["levelOfControl"] == "controlled_by_other_extensions"
    with pytest.raises(PermissionError):
        vpn.set(second, {"mode": "fixed_servers", "rules": {"singleProxy": {"host": "evil.test"}}})
    assert "direct" not in relay.did
    assert [title for title, *_ in vpn.commands()] == ["Turn Off the VPN"]
    # Turned off in Settings: ordinary browsing, and the next launch is an ordinary one
    vpn.host.set_extension_enabled(vpn.ext_id, False)
    assert relay.did[-1] == "direct" and note()["protected"] is False and vpn.owner is None
    assert not kept.exists()
    assert wait_until(lambda: any("The VPN is off" in t for t in window.toasts), 3)


def test_what_it_cant_do_it_says(window, vpn):
    for value in ({"mode": "pac_script", "pacScript": {"data": ""}}, {"mode": "auto_detect"},
                  {"mode": "fixed_servers", "rules": {"singleProxy": {"scheme": "socks5", "host": "a.test"}}},
                  {"mode": "fixed_servers", "rules": {"singleProxy": {"host": "a.test"}, "bypassList": ["<-loopback>"]}}):
        with pytest.raises(ValueError):
            vpn.set(vpn.ext_id, value)

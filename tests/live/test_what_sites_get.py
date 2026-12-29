"""What a site's told and given: the privacy signal (gpc.py), the screen kept on (stay_awake.py), an email link in Gmail
(email_links.py)."""
import http.server
import json
import threading

import pytest

from browser import email_links, external_links, gpc, stay_awake, webengine
from live_helpers import open_page, wait_until

PAGE = b"""<!doctype html><title>Asks</title><a id=mail href="mailto:me@example.com?subject=Hi">mail</a>
<iframe src="/frame"></iframe><script>
async function awake() { try { window.lock = await navigator.wakeLock.request('screen'); window.ended = 0;
  lock.addEventListener('release', () => ended++); return 'given'; } catch (e) { return e.name; } }
</script>"""


def run_js(view, js):
    """In the page's own world, as its own scripts run."""
    got = []
    view.page().runJavaScript(js, webengine.THEIRS, got.append)
    return got[0] if wait_until(lambda: got, 5) else None


@pytest.fixture
def server():
    class Page(http.server.BaseHTTPRequestHandler):
        heard = {}

        def do_GET(self):
            Page.heard[self.path] = self.headers.get("Sec-GPC")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(PAGE if self.path != "/frame" else b"<p>frame")

        def log_message(self, *_a):
            pass
    made = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=made.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{made.server_port}", Page.heard
    made.shutdown()


@pytest.fixture
def screen(window, monkeypatch):
    """Whether the screen's kept on, without keeping the real one so."""
    feature, now = window.feature("stay_awake"), []
    monkeypatch.setattr(feature.screen, "keep", lambda on: now.append(on) if not now or now[-1] != on else None)
    return lambda: bool(now) and now[-1]


def test_every_request_and_page_says_not_to_sell(window, server):
    at, heard = server
    tab = open_page(window, f"{at}/one")
    assert wait_until(lambda: "/frame" in heard, 5) and heard["/one"] == heard["/frame"] == "1"
    assert run_js(tab.view, "[navigator.globalPrivacyControl, frames[0].navigator.globalPrivacyControl].join()") == "true,true"
    window.adblock.set_privacy_signal(False)
    try:
        tab = open_page(window, f"{at}/two")
        assert wait_until(lambda: "/two" in heard, 5) and heard["/two"] is None
        assert run_js(tab.view, "String(navigator.globalPrivacyControl)") == "undefined"
    finally:
        window.adblock.set_privacy_signal(True)
    assert gpc.on(window.store.settings)


def test_a_page_you_look_at_keeps_the_screen_on(window, server, screen):
    at, _heard = server
    tab = open_page(window, f"{at}/recipe")
    said = lambda js: run_js(tab.view, js)  # noqa: E731
    said("awake().then(r => window.answer = r); 1")
    assert wait_until(lambda: said("window.answer") == "given", 5) and wait_until(screen, 3)
    # Let go by the page
    said("lock.release(); 1")
    assert wait_until(lambda: not screen(), 3) and said("[lock.released, ended, lock.type].join()") == "true,1,screen"
    # Left for another tab: over, and the page is told
    said("awake(); 1")
    assert wait_until(screen, 3)
    other = open_page(window, f"{at}/other")
    assert wait_until(lambda: not screen(), 3)
    window.activate_tab(tab)
    assert wait_until(lambda: said("lock.released") is True, 5) and other is not tab
    # Gone to another page: over
    said("awake(); 1")
    assert wait_until(screen, 3)
    said("location.href = '/next'; 1")
    assert wait_until(lambda: not screen(), 5)


def test_turned_off_its_the_engines_no(window, server, screen):
    at, _heard = server
    feature = window.feature("stay_awake")
    feature.set_on(False)
    try:
        tab = open_page(window, f"{at}/off")
        run_js(tab.view, "awake().then(r => window.answer = r); 1")
        assert wait_until(lambda: run_js(tab.view, "window.answer") == "NotAllowedError", 5) and not screen()
    finally:
        feature.set_on(True)
    assert stay_awake.SETTING in window.store.settings


def test_an_email_link_starts_a_message_in_gmail(window, server, monkeypatch):
    at, _heard = server
    opened, apps = [], []
    tab = open_page(window, f"{at}/mail")
    monkeypatch.setattr(window, "open_url", lambda url, *a, **k: opened.append(url))
    monkeypatch.setattr(external_links.QDesktopServices, "openUrl", lambda url: apps.append(url.toString()))
    window.store.settings[email_links.SETTING] = "gmail"
    try:
        run_js(tab.view, "document.getElementById('mail').click(); 1")
        assert wait_until(lambda: opened, 5) and "to=me%40example.com" in opened[0] and "su=Hi" in opened[0]
        run_js(tab.view, "document.getElementById('mail').click(); 1")  # (at once again: a page can't fill the window with tabs)
        assert not wait_until(lambda: len(opened) > 1, 0.6)
    finally:
        window.store.settings.pop(email_links.SETTING)
    assert not apps and json.dumps(opened)


def test_the_report_has_what_a_site_asked_for_and_got(window, server, screen, monkeypatch):
    from PyQt6.QtCore import QUrl
    from browser import cookies, native
    monkeypatch.setattr(native, "available", lambda: False)
    at, _heard = server
    report = window.feature("privacy_report")
    report.log.clear()
    tab = open_page(window, f"{at}/asks")
    run_js(tab.view, "awake(); 1")
    assert wait_until(lambda: report.log.report("127.0.0.1")["asked"].get("awake") == {"given": 1, "refused": 0}, 5)
    # The camera, refused on the card
    run_js(tab.view, "navigator.geolocation.getCurrentPosition(() => 0, () => 0); 1")
    card = wait_until(lambda: window.permissions._prompts.get(id(tab.view)), 5)
    assert card
    window.permissions.answer(card, False)
    assert report.log.report("127.0.0.1")["asked"]["Geolocation"] == {"given": 0, "refused": 1}
    # A cookie banner, turned down for you
    run_js(tab.view, """document.body.insertAdjacentHTML('beforeend',
      '<div id="cookie-banner" role="dialog">We use cookies <button type="button">Reject all</button></div>'); 1""")
    assert wait_until(lambda: report.log.report("127.0.0.1")["banners"] == 1, 8), cookies.CALL
    shown = report.show("127.0.0.1")
    text = shown.text.toPlainText()
    assert "To keep the screen on" in text and "Your location" in text and "Refused once" in text and "Answered 1 cookie banner" in text
    assert shown.which.currentText() == "127.0.0.1"
    shown.which.setCurrentIndex(0)
    assert "across every site" in shown.text.toPlainText()
    shown.close()
    # Nothing of a private window's
    before = report.log.report()
    monkeypatch.setattr(type(tab.view.page().profile()), "isOffTheRecord", lambda _self: True)
    window.site_asked(tab.view.page(), "Geolocation", "given", QUrl(at))
    report._banner(tab.view.page())
    assert report.log.report() == before
    window.emit("history_cleared")
    assert not report.log.report()["asked"]

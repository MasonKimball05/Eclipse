# Extensions in the real window: content scripts in subframes speak for their own frame.
# Run with:  python -m pytest tests/live --live -k extension

import functools
import http.server
import json
import threading
from pathlib import Path

import pytest

from live_helpers import open_page, pause, wait_until

FIXTURES = Path(__file__).parent.parent / "fixtures"


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture
def other_origin():
    """The test pages from a second port: another origin, as an ad inside a bank's page would be."""
    handler = functools.partial(_Quiet, directory=str(Path(__file__).parent / "site"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def _js(target, source, timeout=10.0):
    """The result of `source` in a page or frame's main world."""
    box = {}
    target.runJavaScript(source, 0, lambda result: box.setdefault("result", result))
    wait_until(lambda: "result" in box, timeout)
    return box.get("result")


def test_extension_messages_say_which_frame_they_come_from(window, site, other_origin):
    from browser.ext import chrome
    host = window.feature("extensions").host
    ext_id = chrome.install_folder(FIXTURES / "frames_extension")
    host.add_extension(ext_id)
    assert wait_until(lambda: ext_id in host.backgrounds and not host.backgrounds[ext_id].isLoading(), 10)
    background = host.backgrounds[ext_id]

    inner = f"{other_origin}/frame.html"
    tab = open_page(window, f"{site}/frames.html?inner={inner}")
    seen = lambda: json.loads(_js(background, "JSON.stringify(self.seen)") or "{}")  # noqa: E731
    assert wait_until(lambda: len(seen()) == 2, 10), seen()
    frames = seen()
    top, sub = frames[f"{site}/frames.html?inner={inner}"], frames[inner]
    assert top["url"] == f"{site}/frames.html?inner={inner}" and top["frameId"] == 0 and top["origin"] == site
    # The subframe is reported as itself: its own address and origin, and a frameId of its own
    assert sub["url"] == inner and sub["origin"] == other_origin and sub["frameId"] > 0
    assert top["tabId"] == sub["tabId"]

    # tabs.sendMessage with a frameId reaches only that frame; without one, every frame (as in Chrome)
    send = "chrome.tabs.sendMessage({tab}, {{ type: 'mark', token: '{token}' }}{options}); true"
    _js(background, send.format(tab=sub["tabId"], token="A", options=f", {{ frameId: {sub['frameId']} }}"))
    _js(background, send.format(tab=sub["tabId"], token="T", options=", { frameId: 0 }"))
    _js(background, send.format(tab=sub["tabId"], token="B", options=""))
    page = tab.view.page()
    subframe = page.mainFrame().children()[0]
    marked = lambda target: _js(target, "document.documentElement.dataset.marked || ''")  # noqa: E731
    assert wait_until(lambda: marked(subframe) == "AB" and marked(page.mainFrame()) == "TB", 10), \
        (marked(subframe), marked(page.mainFrame()))
    pause(0.3)
    assert marked(subframe) == "AB" and marked(page.mainFrame()) == "TB"


def test_add_extension_opens_the_store(window, monkeypatch):
    from browser.ext import ui
    feature = window.feature("extensions")
    opened, said = [], []
    monkeypatch.setattr(window, "open_url", opened.append)  # (the real store's never asked)
    monkeypatch.setattr(window, "toast", lambda text, *a: said.append(text))
    page = ui.ExtensionsPage(window._settings or _settings(window))
    menu = next(b.menu() for b in page.findChildren(ui.QPushButton) if b.text().startswith("Add Extension"))
    first = menu.actions()[0]
    assert first.text() == "Open the Chrome Web Store"
    first.trigger()
    assert opened == [ui.STORE] and "Add to Eclipse" in said[0]
    assert ui.STORE.startswith("https://chromewebstore.google.com/")
    # A link still works, and one with no extension in it says so
    asked = []
    from browser import prompts
    monkeypatch.setattr(feature.installer, "extension_from_store", asked.append)
    monkeypatch.setattr(prompts.QInputDialog, "getText", lambda *a: (" https://chromewebstore.google.com/detail/x/" + "a" * 32, True))
    menu.actions()[1].trigger()
    assert len(asked) == 1 and "a" * 32 in asked[0]
    assert any(name == "Add Extensions from the Chrome Web Store" for name, *_ in feature.commands())


def _settings(window):
    from browser.settings import SettingsWindow
    return SettingsWindow(window)


def test_a_host_permission_for_a_front_page_reaches_the_whole_site(window, site, tmp_path):
    """"http://*/" is the whole of every site, not its front page. (Signing in to Proton VPN's extension failed on it.)"""
    from browser.ext import chrome
    (tmp_path / "vpn").mkdir()
    (tmp_path / "vpn" / "manifest.json").write_text(json.dumps({
        "name": "Reaches", "version": "1", "manifest_version": 3, "background": {"service_worker": "bg.js"},
        "host_permissions": ["http://*/"]}))
    (tmp_path / "vpn" / "bg.js").write_text("""
      fetch(SITE + '/index.html', { method: 'POST', body: '' }).then((r) => { self.reached = r.status; }, (e) => { self.reached = String(e); });
      chrome.proxy.settings.set({ value: { mode: 'system' } }, () => { self.refused = chrome.runtime.lastError?.message || 'no'; });
    """.replace("SITE", json.dumps(site)))
    host = window.feature("extensions").host
    ext_id = chrome.install_folder(tmp_path / "vpn")
    host.add_extension(ext_id)
    said = lambda: json.loads(_js(host.backgrounds[ext_id], "JSON.stringify([self.reached, self.refused])"))  # noqa: E731
    assert wait_until(lambda: ext_id in host.backgrounds and None not in (said() or [None]), 10), said()
    reached, refused = said()
    assert isinstance(reached, int) and reached >= 400, reached  # (an answer: the test site takes no POSTs)
    assert "needs the proxy permission" in refused  # (which it never asked for)

def test_a_file_an_extension_hasnt_got_fails_and_never_hangs(window, tmp_path):
    """Qt answers 404 and never ends it: Proton VPN's popup sat on its loading screen, reading a config.json that isn't
    there."""
    from browser.ext import chrome
    (tmp_path / "e").mkdir()
    (tmp_path / "e" / "manifest.json").write_text(json.dumps({
        "name": "Looks", "version": "1", "manifest_version": 3, "background": {"service_worker": "bg.js"}}))
    (tmp_path / "e" / "bg.js").write_text("""
      const read = async (path) => { try { return (await (await fetch(path)).json()).name; } catch (e) { return e.name; } };
      Promise.all([read('/config.json'), read('/manifest.json')]).then((said) => { self.said = said; });
    """)
    host = window.feature("extensions").host
    ext_id = chrome.install_folder(tmp_path / "e")
    host.add_extension(ext_id)
    assert wait_until(lambda: _js(host.backgrounds[ext_id], "self.said || null") == ["TypeError", "Looks"], 6)


@pytest.fixture
def popping(window, tmp_path):
    """An extension whose popup's words come late, as one that signs in or asks its server does: (its feature, it)"""
    from browser.ext import chrome
    folder = tmp_path / "Late & Large"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps({"manifest_version": 3, "name": "Late & Large", "version": "1.0",
                                                      "action": {"default_popup": "popup.html"}}))
    (folder / "popup.html").write_text("<body style='margin:0'><div style='width:120px;height:40px'>Loading</div>"
                                       "<script src='popup.js'></script></body>")
    (folder / "popup.js").write_text("setTimeout(() => { const d = document.querySelector('div'); d.style.width = '360px';"
                                     " d.style.height = '420px'; }, 900);")
    feature = window.feature("extensions")
    ext_id = chrome.install_folder(folder)
    feature.host.add_extension(ext_id)
    yield feature, feature.host.extensions[ext_id]
    feature.host.remove_extension(ext_id)


def test_a_popup_grows_as_its_words_come(window, popping):
    from PyQt6.QtCore import QPoint, Qt
    from browser.ext.ui import ExtensionPopup
    _feature, ext = popping
    popup = ExtensionPopup(window, ext, QPoint(300, 300))
    popup.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    try:
        assert wait_until(lambda: popup.isVisible() and popup.width() >= 120, 5)
        assert wait_until(lambda: (popup.width(), popup.height()) == (360, 420), 4), (popup.width(), popup.height())
    finally:
        popup.close()


def test_a_pinned_extensions_button_stays_as_its_number_changes(window, popping, monkeypatch):
    feature, ext = popping
    window.store.settings["pinned_extensions"] = [ext.id]
    said = ["1"]
    monkeypatch.setattr(feature.host, "badge_text", lambda e, url: said[0] if e is ext else "")
    feature.update_pill(window.current_tab)
    button = feature.pinned_buttons[0]
    said[0] = "27"
    feature.host.badges_changed.emit()
    assert feature.pinned_buttons == [button] and button.text() == "27"  # (a click half way through is still its)
    window.store.settings["pinned_extensions"] = []
    feature.update_pill(window.current_tab)
    assert feature.pinned_buttons == []


def test_its_button_puts_an_open_popup_away(window, popping, monkeypatch):
    from PyQt6.QtCore import Qt
    from browser.ext import ui
    feature, ext = popping
    made = []

    class Unseen(ui.ExtensionPopup):
        def __init__(self, *args):
            super().__init__(*args)
            self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            made.append(self)
    monkeypatch.setattr(ui, "ExtensionPopup", Unseen)
    window.store.settings["pinned_extensions"] = [ext.id]
    feature.update_pill(window.current_tab)
    button = feature.pinned_buttons[0]
    feature.click_extension(ext, button)
    assert wait_until(made[0].isVisible, 5)
    made[0].close()  # (as pressing anywhere outside it does, its own button too)
    feature.click_extension(ext, button)  # (and the same press, let go of on the button)
    assert len(made) == 1
    pause(0.6)
    feature.click_extension(ext, button)
    assert len(made) == 2
    made[1].close()
    window.store.settings["pinned_extensions"] = []


def test_a_zap_is_undone_and_the_page_itself_isnt_zapped(window, site):
    from live_helpers import run_js
    tab = open_page(window, f"{site}/index.html")
    feature = window.feature("boosts")
    feature.start_zap()
    pause(0.3)
    run_js(tab.view, "document.body.click()")
    pause(0.3)
    assert run_js(tab.view, "getComputedStyle(document.body).display") == "block" and not feature.boosts.boosts
    run_js(tab.view, "document.querySelector('h1').click()")
    assert wait_until(lambda: feature.boosts.boosts and window.toast_action, 3)
    assert run_js(tab.view, "getComputedStyle(document.querySelector('h1')).display") == "none"
    window.toast_action()
    assert wait_until(lambda: run_js(tab.view, "getComputedStyle(document.querySelector('h1')).display") == "block", 3)
    assert not feature.boosts.boosts

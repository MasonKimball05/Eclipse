# Adding an extension: "Add to Eclipse" on its Chrome Web Store page (ext/host.STORE_BUTTON), and the window that asks first
# (ext/install_dialog.py).

import io
import json
import os
import zipfile

from live_helpers import open_page, pause, wait_until

SHOTS = os.environ.get("NATIVE_SHOTS")
PROTON = {"name": "Pass: a Password Manager", "version": "1.46.0", "manifest_version": 3, "icons": {"128": "icon.png"},
          "description": "Free and fully encrypted password manager to keep your logins and passwords safe.",
          "permissions": ["activeTab", "alarms", "scripting", "storage", "webNavigation", "webRequest"],
          "optional_permissions": ["privacy"], "host_permissions": ["https://*/*"]}
# As the store lays an extension's page out, come to from its search: the pages before it still there, hidden; a banner, then its name and the button in one section
PAGE = """<main style="display:none"><h1>Search results</h1></main>
<main style="display:none"><section><h1>Another</h1><div><button disabled>Add to Chrome</button></div></section></main>
<main><div id=c><div><div><div role=img aria-label=Alert></div><div>WORDS</div></div>
<div><button aria-label="WORDS View guide">View guide</button></div></div></div>
<section><div><img><h1>An Extension</h1></div><button aria-label="Ratings"></button>
<div data-is-touch-wrapper=true id=wrap><button disabled><span>Add to Chrome</span></button></div></section></main><div id=ad><iframe name=callout></iframe></div>"""


def _js(tab, code):
    got = []
    tab.view.page().runJavaScript(code, 0, got.append)
    assert wait_until(lambda: got, 5)
    return got[0]


def _store(window, site, body):
    from browser.ext.host import STORE_BUTTON
    tab = open_page(window, f"{site}/index.html")
    _js(tab, f"history.pushState(0, '', '/detail/x/{'a' * 32}'); document.body.innerHTML = {json.dumps(body)}; 1")
    _js(tab, (STORE_BUTTON % "said:").replace("'chromewebstore.google.com'", "location.hostname") + ";1")
    return tab


WHERE = """(() => { const b = document.getElementById('add-to-eclipse');
return b && [b.style.position, b.nextElementSibling && b.nextElementSibling.id]; })()"""


def test_add_to_eclipse_takes_the_place_of_add_to_chrome(window, site):
    tab = _store(window, site, PAGE.replace("WORDS", "Item currently unavailable. Please check."))
    try:
        assert wait_until(lambda: _js(tab, WHERE) == ["", "wrap"], 3)
        shown = "[...document.querySelectorAll('#wrap, #c > div, #ad')].map(e => getComputedStyle(e).display)"
        assert _js(tab, shown) == ["none"] * 3  # (Google's button, the banner that says it's unavailable and its ad)
        _js(tab, "console.log = said => { window.said = said; }; document.getElementById('add-to-eclipse').click(); 1")
        assert _js(tab, "window.said").startswith("said:http") and _js(tab, "window.said").endswith("a" * 32)
        _js(tab, "history.pushState(0, '', '/category/extensions'); 1")  # (off to another page of the store)
        assert wait_until(lambda: _js(tab, WHERE) is None, 3)
        assert "none" not in _js(tab, shown)
    finally:
        window.close_tab(tab)


STATE = "(b => b && [b.textContent, b.disabled])(document.getElementById('add-to-eclipse'))"


def test_the_button_says_how_its_going(window, site, monkeypatch):
    from types import SimpleNamespace
    from PyQt6.QtWidgets import QMessageBox
    feature, ext_id = window.feature("extensions"), "a" * 32
    tab = _store(window, site, PAGE.replace("WORDS", "Fine."))
    # (the page's own world here, and the test site for the store's)
    from browser.ext import host, ui
    monkeypatch.setattr(host, "ISOLATED", 0)
    monkeypatch.setattr(ui, "STORE_HOST", "127.0.0.1")
    say = lambda what: feature.console_message(tab, feature.host.store_prefix + what + tab.view.url().toString())
    try:
        assert wait_until(lambda: _js(tab, STATE) == ["Add to Eclipse", False], 3)
        say("?")
        feature.installer._set_busy(ext_id)
        assert wait_until(lambda: _js(tab, STATE) == ["Downloading…", True], 3)
        feature.installer._set_busy("")  # (canceled, or it failed)
        assert wait_until(lambda: _js(tab, STATE) == ["Add to Eclipse", False], 3)
        ext = SimpleNamespace(id=ext_id, name="An Extension", version="1")
        monkeypatch.setitem(feature.host.extensions, ext_id, ext)
        feature.tell_store()
        assert wait_until(lambda: _js(tab, STATE) == ["Downloaded  ▾", False], 3)
        _js(tab, "console.log = said => { window.said = said; }; document.getElementById('add-to-eclipse').click(); 1")
        assert _js(tab, "window.said").startswith("said:!")  # (its menu, not the download again)
        made, removed, checked = window._menu(), [], []
        monkeypatch.setattr(feature.host, "remove_extension", removed.append)
        monkeypatch.setattr(feature.updates, "check_one", checked.append)
        monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
        feature.fill_store_menu(made, ext)
        actions = {a.text(): a for a in made.actions() if a.text()}
        actions["Check for Updates"].trigger()
        actions["Uninstall…"].trigger()
        assert checked == [ext] and removed == [ext_id]
    finally:
        feature.host.extensions.pop(ext_id, None)
        window.close_tab(tab)


def test_checking_one_extension_says_what_came_of_it(window, monkeypatch):
    from types import SimpleNamespace
    from browser.ext import updates
    feature, ext = window.feature("extensions"), SimpleNamespace(id="a" * 32, name="Pass", version="1.0")
    answer = "<r><updatecheck status='{}' version='{}' codebase='https://x.example/a.crx'/></r>"
    said = []

    def fetch(_network, url, done, failed):
        if not said:
            failed("no internet")
        elif "a.crx" in url:
            assert feature.installer.busy == ext.id  # (its button says Downloading…)
            done(b"the new one", url)
        else:
            done(answer.format(*said[0]).encode(), url)
    monkeypatch.setattr(updates, "fetch", fetch)
    installed = []

    def install(one, data):
        installed.append(data)
        feature.updates._report.append("Pass to 2.0")
        feature.updates._done_one()
    monkeypatch.setattr(feature.updates, "_install_extension", install)
    feature.updates.check_one(ext)
    assert "Couldn't check" in window.toasts[-1]
    said.append(("noupdate", ""))
    feature.updates.check_one(ext)
    assert "is up to date (1.0)" in window.toasts[-1] and not installed
    said[0] = ("ok", "2.0")
    feature.updates.check_one(ext)
    assert installed == [b"the new one"] and window.toasts[-1] == "Updated Pass to 2.0" and not feature.installer.busy


def test_a_warning_about_the_extension_stays(window, site):
    tab = _store(window, site, PAGE.replace("WORDS", "This extension may put your data at risk."))
    try:
        assert wait_until(lambda: _js(tab, WHERE) == ["", "wrap"], 3)
        pause(0.5)
        assert _js(tab, "getComputedStyle(document.querySelector('#c > div')).display") == "block"
    finally:
        window.close_tab(tab)


def test_its_not_put_on_the_search_page_while_the_extensions_is_coming(window, site):
    tab = _store(window, site, "<main><section><h1>Search results</h1><button disabled>Clear all</button></section></main>")
    try:
        pause(0.8)
        assert _js(tab, WHERE) is None and _js(tab, "getComputedStyle(document.querySelector('button')).display") != "none"
    finally:
        window.close_tab(tab)


def test_it_floats_if_the_stores_button_cant_be_found(window, site):
    tab = _store(window, site, "<main><h1>An Extension</h1></main>")
    try:
        assert _js(tab, WHERE) is None  # (not at once: the page may still be coming)
        assert wait_until(lambda: (_js(tab, WHERE) or [""])[0] == "fixed", 5)
    finally:
        window.close_tab(tab)


def _archive(manifest):
    from PyQt6.QtCore import QBuffer, QIODevice
    from PyQt6.QtGui import QColor, QPixmap
    picture, buffer, made = QPixmap(128, 128), QBuffer(), io.BytesIO()
    picture.fill(QColor("#6d4aff"))
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    picture.save(buffer, "PNG")
    with zipfile.ZipFile(made, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest))
        z.writestr("icon.png", bytes(buffer.data()))
    return made.getvalue()


def _dialog(window, manifest, replacing=None):
    from browser.ext import chrome
    from browser.ext.install_dialog import ExtensionDialog
    return ExtensionDialog(chrome.archive_preview(_archive(manifest)), replacing, window.theme, window)


def _said(dialog):
    from PyQt6.QtWidgets import QLabel
    return [w.text() for w in dialog.findChildren(QLabel) if w.text() and not w.isHidden()]


def _shot(dialog, name):
    if SHOTS:
        dialog.grab().save(f"{SHOTS}/{name}.png")


def test_the_window_says_what_it_can_do_in_plain_words(window):
    dialog = _dialog(window, PROTON)
    try:
        said = _said(dialog)
        assert "Read and change your data on all websites" in said
        assert not any("webNavigation" in s or "privacy" in s or "⚠" in s for s in said)  # (nor what it may ask for later)
        assert dialog.icon.pixmap().toImage().pixelColor(20, 20).name() == "#6d4aff"  # (its own icon)
        _shot(dialog, "add_extension")
        short = dialog.height()
        dialog.more.click()
        assert any("webNavigation" in s and "privacy" in s for s in _said(dialog)) and dialog.height() > short
        _shot(dialog, "add_extension_details")
    finally:
        dialog.deleteLater()


def test_the_window_says_what_it_cant_do_here_and_shows_the_extensions_words_as_they_are(window):
    odd = {**PROTON, "name": "<b>Odd</b>", "permissions": ["tabs", "clipboardRead", "history", "proxy"],
           "host_permissions": ["https://a.example/*", "https://*.b.example/*", "https://b.example/x"], "icons": {}}
    dialog = _dialog(window, odd)
    try:
        said = _said(dialog)
        assert "<b>Odd</b>" in said  # (as text: it can't dress itself up)
        assert "See the addresses and titles of your tabs" in said and "Read what you've copied" in said
        assert "Read and change your data on a.example, b.example" in said
        assert any("let extensions use your history." in s for s in said)
        assert "Send everything you open through its own servers, as a VPN does" in said
        assert any("asks to restart when you connect it" in s for s in said)
        _shot(dialog, "add_extension_missing")
    finally:
        dialog.deleteLater()


def test_every_way_of_saying_all_websites_is_said_so():
    from types import SimpleNamespace
    from browser.ext.install_dialog import abilities
    for pattern in ("<all_urls>", "*://*/*", "https://*/*", "https://*/a/page"):
        for key in ("permissions", "host_permissions"):
            assert "all websites" in abilities(SimpleNamespace(manifest={key: [pattern]}))[0][1], (pattern, key)
        scripts = {"content_scripts": [{"matches": [pattern]}]}
        assert "all websites" in abilities(SimpleNamespace(manifest=scripts))[0][1], pattern


def test_every_permission_we_lack_has_words_for_it():
    from browser.ext.chrome import UNSUPPORTED_PERMISSIONS
    from browser.ext.install_dialog import MISSING
    assert set(MISSING) == UNSUPPORTED_PERMISSIONS

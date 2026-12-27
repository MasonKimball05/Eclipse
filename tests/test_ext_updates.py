from browser.ext.updates import is_newer, new_permissions, parse_update_check

ANSWER = b"""<?xml version="1.0" encoding="UTF-8"?>
<gupdate xmlns="http://www.google.com/update2/response" protocol="2.0" server="prod">
  <app appid="eimadpbcbfnmbkopoojfekhnkhdbieeh" status="ok">
    <updatecheck codebase="https://clients2.googleusercontent.com/crx/blobs/x/extension_4_9_133.crx"
                 hash_sha256="00" status="ok" version="4.9.133"/>
  </app>
</gupdate>"""


def test_versions():
    assert is_newer("1.10.0", "1.9.9")
    assert is_newer("2", "1.99")
    assert not is_newer("1.2", "1.2.0")
    assert not is_newer("", "1.0")


def test_update_check_answer():
    assert parse_update_check(ANSWER) == ("4.9.133", "https://clients2.googleusercontent.com/crx/blobs/x/extension_4_9_133.crx")
    assert parse_update_check(ANSWER.replace(b'status="ok" version', b'status="noupdate" version')) is None
    assert parse_update_check(b"not xml") is None


def test_new_permissions():
    old = {"permissions": ["storage"], "content_scripts": [{"matches": ["https://a.com/*"]}]}
    same = {"permissions": ["storage"], "content_scripts": [{"matches": ["https://a.com/*"]}]}
    more = {"permissions": ["storage", "tabs"], "host_permissions": ["<all_urls>"]}
    assert new_permissions(old, same) == set()
    assert new_permissions(old, more) == {"tabs", "<all_urls>"}


def test_words_that_merely_start_like_prereleases():
    assert not is_newer("1.0", "1.0-build5")  # "build" isn't "b"(eta)
    assert is_newer("1.0", "1.0b2")
    assert is_newer("1.0", "1.0-beta.3")


def _script(version, more=""):
    return (f"// ==UserScript==\n// @name S\n// @version {version}\n// @match https://a.example/*\n{more}"
            "// ==/UserScript==\n1")


def _updater(store, monkeypatch, fetched):
    from browser.ext import ui, updates, userscripts
    from test_ext_host import FakeBrowser
    from browser.ext.host import ExtensionHost
    browser = FakeBrowser(store)
    browser.said = []
    browser.toast = lambda text, *a: browser.said.append(text)
    host = ExtensionHost(browser)
    installer = ui.Installer(browser, host)
    installer._error = lambda *a: browser.said.append("an error box")
    updater = updates.Updater(browser, host, installer)
    monkeypatch.setattr(ui, "fetch", fetched)
    script = userscripts.from_source(_script("1"), "https://a.example/s.user.js")
    host.install_userscript(script)
    updater._outstanding, updater._report = 1, []
    return browser, host, updater, script


def test_a_script_removed_while_its_update_downloads_stays_removed(store, qapp, monkeypatch):
    waiting = []
    browser, host, updater, script = _updater(store, monkeypatch, lambda n, url, done, failed: waiting.append(done))
    updater._script_answer(script, _script("2", "// @require https://cdn.example/lib.js\n"))
    host.remove_userscript(script.id)  # (its library is still coming)
    waiting[0](b"lib", None)
    assert not host.scripts and updater._outstanding == 0 and not browser.said
    updater._outstanding = 1
    updater._script_answer(script, _script("2"))
    assert not host.scripts and updater._outstanding == 0


def test_an_update_whose_library_didnt_download_isnt_said_to_be_in(store, qapp, monkeypatch):
    browser, host, updater, script = _updater(store, monkeypatch, lambda n, url, done, failed: failed("no"))
    updater._script_answer(script, _script("2", "// @require https://cdn.example/lib.js\n"))
    assert host.scripts[script.id].version == "1" and not browser.said and updater._outstanding == 0
    updater._outstanding = 1
    updater._script_answer(script, _script("3"))
    assert host.scripts[script.id].version == "3" and browser.said == ["Updated S to 3"]

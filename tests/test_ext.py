import io
import json
import struct
import zipfile
from pathlib import Path

import pytest
from PyQt6.QtWebEngineCore import QWebEngineScript

from browser.ext import chrome, userscripts

FIXTURES = Path(__file__).parent / "fixtures"


def test_userscript_metadata():
    script = userscripts.from_source((FIXTURES / "demo.user.js").read_text(), "https://example.com/demo.user.js")
    assert script.name == "Demo Userscript"
    assert script.version == "1.2"
    assert script.matches == ["*://*/*", "file:///*"]
    assert script.uses_gm and not script.unsupported_grants
    assert script.run_at == "document-end"
    assert script.origin == "https://example.com/demo.user.js"


def test_userscript_unsupported_grant_and_defaults():
    script = userscripts.from_source("// ==UserScript==\n// @name X\n// @grant GM_cookie\n// ==/UserScript==\n")
    assert script.unsupported_grants == ["GM_cookie"]
    plain = userscripts.from_source("// ==UserScript==\n// @name Y\n// ==/UserScript==\n")
    assert plain.grants == ["none"] and not plain.uses_gm
    assert plain.include_regexes == [r"^https?://.*$"]  # (every page, but not your files)


def test_userscript_build_worlds():
    gm = userscripts.from_source((FIXTURES / "demo.user.js").read_text())
    built = userscripts.build_script(gm, "", {"runs": 3})
    assert built.worldId() == QWebEngineScript.ScriptWorldId.ApplicationWorld
    assert '"runs": 3' in built.sourceCode()
    # Qt must not apply the script's own block (its @run-at, @grant…): only one made here, of where it may run
    head = built.sourceCode().split("==/UserScript==")[0]
    assert "@run-at" not in head and "@grant" not in head and "@name" not in head
    assert "// @match *://*/*" in head and "file:" not in head  # (and never your files)
    assert userscripts.build_script(gm, "", {}, 42).worldId() == 42  # its own world, given by the host
    plain = userscripts.from_source("// ==UserScript==\n// @name Y\n// @grant none\n// ==/UserScript==\nx()")
    assert userscripts.build_script(plain, "", {}).worldId() == QWebEngineScript.ScriptWorldId.MainWorld


def _install_demo():
    ext_id = chrome.install_folder(FIXTURES / "demo_extension")
    return chrome.ChromeExtension.load(ext_id, chrome.extensions_dir() / ext_id)


def test_extension_manifest(data_dir):
    ext = _install_demo()
    assert ext.id == "local-demo-extension"  # installed from a folder: a local id from the (localized) name
    assert ext.name == "Demo Extension"
    assert ext.popup == "popup.html" and ext.options_page == "options.html"
    assert ext.unsupported == []
    assert ext.url("/popup.html") == "pbext://local-demo-extension/popup.html"


def test_extension_content_scripts(data_dir):
    ext = _install_demo()
    [script] = ext.content_scripts()
    assert script.worldId() == QWebEngineScript.ScriptWorldId.ApplicationWorld
    assert script.injectionPoint() == QWebEngineScript.InjectionPoint.DocumentReady
    assert "demoExtension" in script.sourceCode() and "outline" in script.sourceCode()
    assert '__pbChrome("local-demo-extension"' in script.sourceCode()


def test_extension_reads_stay_inside_folder(data_dir):
    ext = _install_demo()
    assert ext._read("../../../etc/passwd") == ""


def test_background_page_for_service_worker(data_dir):
    html = _install_demo().background_html()
    assert '<script src="/background.js"></script>' in html
    assert "importScripts" in html


def test_unsupported_permissions_flagged(tmp_path, data_dir):
    folder = tmp_path / "blocker"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps(
        {"name": "Blocker", "version": "1", "manifest_version": 3,
         "permissions": ["storage", "declarativeNetRequest", "webRequest", "nativeMessaging", "debugger"]}))
    ext = chrome.ChromeExtension.load(chrome.install_folder(folder), chrome.extensions_dir() / "local-blocker")
    assert ext.unsupported == ["debugger"]  # blocking rules, (watching) webRequest and native messaging work


def _zip(files: dict, prefix="") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(prefix + name, text)
    return buffer.getvalue()


def test_crx3_install_and_web_store_id(data_dir):
    payload = _zip({"manifest.json": json.dumps({"name": "Packed", "version": "2"}), "a.js": "1"})
    header = b"\x00" * 10
    crx = b"Cr24" + struct.pack("<II", 3, len(header)) + header + payload
    ext_id = "a" * 32
    assert chrome.web_store_id(f"https://chromewebstore.google.com/detail/packed/{ext_id}") == ext_id
    assert chrome.install_archive(crx, ext_id) == ext_id
    assert (chrome.extensions_dir() / ext_id / "a.js").read_text() == "1"


def test_zip_with_folder_and_traversal(data_dir):
    payload = _zip({"manifest.json": json.dumps({"name": "Nested", "version": "1"}), "../../evil.js": "x"},
                   prefix="nested/")
    ext_id = chrome.install_archive(payload)
    assert (chrome.extensions_dir() / ext_id / "manifest.json").exists()
    assert not (chrome.extensions_dir() / "evil.js").exists()
    assert not (data_dir / "evil.js").exists()


def test_a_script_that_closes_its_own_check_early_still_runs_only_where_it_may(data_dir):
    """The check of where it may run was in the same text as the script's own: a content script (or userscript)
    could close it early and run on every page, file: too. Qt is told where it may run, before any of its text."""
    from browser.ext.patterns import NOWHERE
    escape = "}).call(window); } catch (e) {} })(); document.title = 'everywhere'; (() => { try { (function () {"
    ext = _install_demo()
    ext.manifest["content_scripts"] = [{"matches": ["https://example.com/*"], "js": ["escape.js"]},
                                       {"matches": ["not a pattern"], "js": ["escape.js"],
                                        "exclude_globs": ["*checkout*"]}]
    (ext.path / "escape.js").write_text(escape)
    first, second = ext.content_scripts()
    assert first.sourceCode().startswith("// ==UserScript==\n// @match https://example.com/*\n// ==/UserScript==\n")
    assert f"// @match {NOWHERE}" in second.sourceCode().split("==/UserScript==")[0]  # (none valid: nowhere)
    assert '"^.*checkout.*$"' in second.sourceCode()  # (its exclude_globs are checked now)
    script = userscripts.from_source("// ==UserScript==\n// @include http*://www.paypal.tld/*\n// @grant none\n"
                                     "// ==/UserScript==\n" + escape)
    head = userscripts.build_script(script, "", {}).sourceCode().split("==/UserScript==")[0]
    assert "// @include http*://www.paypal.*/*" in head


def test_a_resource_for_named_extensions_only_isnt_given_to_every_site(data_dir):
    """MV3's {"resources", "extension_ids"}, for the extensions it names: with no "matches", every website got it
    (telling them you have the extension, and framing its pages)."""
    ext = _install_demo()
    ext.manifest["web_accessible_resources"] = [{"resources": ["shared.html"], "extension_ids": ["friend"]}]
    assert not ext.web_accessible("shared.html", "https://site.example")
    assert ext.web_accessible("shared.html", "pbext://friend")
    assert not ext.web_accessible("shared.html", "pbext://stranger")


def _named(folder, name, version="1"):
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps({"manifest_version": 3, "name": name, "version": version}))
    return folder


def test_extensions_named_in_other_alphabets_each_have_their_place(data_dir, tmp_path):
    ids = {chrome.install_folder(_named(tmp_path / str(i), name)) for i, name in enumerate(
        ("翻译助手", "密码管理器", "A" * 41 + " one", "A" * 41 + " two"))}
    assert len(ids) == 4 and all((chrome.extensions_dir() / i / "manifest.json").exists() for i in ids)
    assert chrome.local_id("Demo Tool") == "local-demo-tool"


def test_one_added_before_keeps_its_place(data_dir, tmp_path):
    chrome.extensions_dir().mkdir(parents=True, exist_ok=True)
    _named(chrome.extensions_dir() / "local-extension", "翻译助手")
    assert chrome.local_id("翻译助手") == "local-extension" != chrome.local_id("密码管理器")


def test_a_copy_that_fails_leaves_the_one_that_works(data_dir, tmp_path, monkeypatch):
    ext_id = chrome.install_folder(_named(tmp_path / "a", "Demo"))

    def full(*_args, **_more):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(chrome.shutil, "copytree", full)
    with pytest.raises(OSError):
        chrome.install_folder(_named(tmp_path / "b", "Demo", "2"))
    assert chrome.ChromeExtension.load(ext_id, chrome.extensions_dir() / ext_id).version == "1"

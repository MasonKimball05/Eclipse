# What Eclipse runs in pages, in real ones: highlights, Zap, userscripts and an extension's alarms.

import json

import pytest
from PyQt6 import sip
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtWebEngineCore import QWebEnginePage
from PyQt6.QtWebEngineWidgets import QWebEngineView

from live_helpers import pause, wait_until


@pytest.fixture
def page(window):
    from browser import webengine

    class Page(QWebEnginePage):
        said = ()

        def javaScriptConsoleMessage(self, level, message, line, source):
            self.said = (*self.said, message)
    profile = webengine.private_profile()  # (kept: the page crashes without it)
    page = Page(profile, window)
    view = QWebEngineView()  # (a size, or every field's off the page)
    view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    view.setPage(page)
    view.resize(900, 700)
    view.show()
    yield page
    sip.delete(view)
    sip.delete(page)


def _js(page, source, world=0):
    box = []
    page.runJavaScript(source, world, box.append)
    assert wait_until(lambda: box, 10)
    return box[0]


def _show(page, html, address="https://a.example/"):
    loaded = []
    page.loadFinished.connect(loaded.append)
    page.setHtml(html, QUrl(address))
    assert wait_until(lambda: loaded, 10)
    page.loadFinished.disconnect()


def test_a_highlight_across_a_pages_own_styles_is_found_again(page):
    from browser import highlights as h
    html = ("<body><p id=a>First paragraph words.</p><style>.box{color:rgb(1,2,3)}</style><script>var ad = 1;</script>"
            "<p id=b class=box>Second paragraph words.</p>")
    color = "getComputedStyle(document.getElementById('b')).color"
    _show(page, html)
    _js(page, "const r = document.createRange(); r.setStart(document.getElementById('a').firstChild, 6);"
              "r.setEnd(document.getElementById('b').firstChild, 6); getSelection().removeAllRanges();"
              "getSelection().addRange(r); 1", h.WORLD)
    found = _js(page, h._script(h.SELECTION, MAX="2000", CONTEXT="40", ID='"x1"'), h.WORLD)
    assert found == {"text": "paragraph words.Second", "prefix": "First ", "suffix": " paragraph words."}
    assert _js(page, color) == "rgb(1, 2, 3)"  # (the style's rules aren't wrapped in a mark, which undid them)
    assert "255, 214, 10" in _js(page, "document.querySelector('mark').getAttribute('style')")
    _show(page, html)
    item = {"id": "x1", "text": found["text"], "prefix": found["prefix"]}
    assert _js(page, h._script(h.APPLY, HIGHLIGHTS=json.dumps([item])), h.WORLD) == 1
    assert _js(page, "[...document.querySelectorAll('mark')].map((m) => m.textContent).join('|')") == "paragraph words.|Second"
    assert _js(page, color) == "rgb(1, 2, 3)"


def test_zap_picks_something_it_can_keep(page):
    from browser.boosts import ZAP_MESSAGE, safe_selector, zap_script
    _show(page, "<body><div class='w-1/2 md:flex promo'><b id='x@y' class='bg-[#fff] big'>ad</b></div>")
    _js(page, zap_script("T"))
    _js(page, "document.querySelector('b').click(); 1")
    assert wait_until(lambda: any(s.startswith(ZAP_MESSAGE) for s in page.said), 5)
    picked = next(s for s in page.said if s.startswith(ZAP_MESSAGE)).removeprefix(ZAP_MESSAGE + "T")
    assert safe_selector(picked) and "promo" in picked, picked
    assert _js(page, f"document.querySelector({json.dumps(picked)}) === document.querySelector('b')")


@pytest.mark.parametrize("body", ["", "var unsafeWindow = unsafeWindow || window;", "var GM = window.GM || {};",
                                  "const GM = {}; let unsafeWindow = window;", "const GM_info = 1;",
                                  "if (this !== window || !GM_info || GM.info !== GM_info) return;"])
def test_a_userscript_may_have_names_of_its_own(page, body):
    from browser.ext import userscripts
    script = userscripts.from_source("// ==UserScript==\n// @name n\n// @match https://a.example/*\n// @grant none\n"
                                     f"// ==/UserScript==\n{body}\ndocument.title = 'ran'")
    page.scripts().insert(userscripts.build_script(script, "", {}))
    _show(page, "<title>no</title><p>x")
    assert wait_until(lambda: page.title() == "ran", 3), page.said


def test_an_alarm_a_month_away_doesnt_go_off_now(window, tmp_path):
    from browser.ext import chrome
    host = window.feature("extensions").host
    folder = tmp_path / "alarms"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps({"manifest_version": 3, "name": "Alarms", "version": "1",
                                                      "permissions": ["alarms"], "background": {"service_worker": "b.js"}}))
    (folder / "b.js").write_text("""
        self.rang = [];
        chrome.alarms.onAlarm.addListener((a) => self.rang.push(a.name));
        chrome.alarms.create('month', { periodInMinutes: 60 * 24 * 30 });
        chrome.alarms.create('soon', { delayInMinutes: 0.002, periodInMinutes: 0.002 });
        chrome.alarms.create('off', { delayInMinutes: 0.005 });
        chrome.alarms.clear('off');
    """)
    ext_id = chrome.install_folder(folder)
    host.add_extension(ext_id)
    try:
        assert wait_until(lambda: ext_id in host.backgrounds and not host.backgrounds[ext_id].isLoading(), 10)
        background = host.backgrounds[ext_id]
        assert wait_until(lambda: len(json.loads(_js(background, "JSON.stringify(self.rang || [])"))) >= 2, 10)
        pause(0.4)
        assert set(json.loads(_js(background, "JSON.stringify(self.rang)"))) == {"soon"}
        assert _js(background, "chrome.alarms.getAll((all) => { self.all = all.map((a) => a.name).sort().join(); }); 1") == 1
        assert wait_until(lambda: _js(background, "self.all") == "month,soon", 5)
    finally:
        host.remove_extension(ext_id)


# --- Filling forms: the real scripts, with made-up things ------------------------------------------------------

def _with(page, script, html):
    page.scripts().insert(script)
    _show(page, html)


def _values(page):
    return _js(page, "Object.fromEntries([...document.querySelectorAll('input, select')].map((i) => [i.id, i.value]))")


def test_an_address_never_goes_in_a_cards_or_a_codes_fields(page):
    from browser import addresses
    _with(page, addresses.script("T"), """<form><input id=n name=name><input id=e type=email><input id=t type=tel name=phone>
        <input id=l1 autocomplete=address-line1><input id=a type=tel autocomplete=cc-number><input id=b type=tel name=exp-date>
        <input id=c type=tel placeholder="Security code"><input id=d type=tel autocomplete=one-time-code>
        <input id=name name=name></form>""")
    _js(page, "document.getElementById('t').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true})); 1")
    address = {"name": "Pat Example", "email": "pat@x.example", "tel": "5551234567", "line1": "1 Main St"}
    _js(page, f"window.__eclipseAddress('T', {json.dumps(address)})", addresses.WORLD)
    assert _values(page) == {"n": "Pat Example", "e": "pat@x.example", "t": "5551234567", "l1": "1 Main St",
                             "a": "", "b": "", "c": "", "d": "", "name": "Pat Example"}


def test_a_card_goes_in_a_cards_fields_as_they_ask_for_it(page):
    from browser import cards
    _with(page, cards.script("T"), """<form><input id=g name="gift-card-number" placeholder="Gift card number">
        <input id=n autocomplete=cc-number><input id=m name=cardmember-name aria-label="Name on card">
        <input id=e placeholder="MM/YYYY" name=expiry></form><form><input id=n2 autocomplete=cc-number><input id=e2 autocomplete=cc-exp></form>""")
    for box in ("n", "n2"):
        _js(page, f"document.getElementById('{box}').dispatchEvent(new PointerEvent('pointerdown', {{bubbles: true}})); 1")
        card = {"number": "4242424242424242", "name": "Pat Example", "month": 4, "year": 2031}
        _js(page, f"window.__eclipseCards('T', {json.dumps(card)})", cards.WORLD)
    assert _values(page) == {"g": "", "n": "4242424242424242", "m": "Pat Example", "e": "04/2031",
                             "n2": "4242424242424242", "e2": "04/31"}


def test_a_password_goes_in_the_sign_in_not_the_sign_up_above_it(page):
    from browser import passwords
    _with(page, passwords.script("T"), """<form><input id=ue type=email><input id=u1 type=password><input id=u2 type=password></form>
        <form><input id=le type=email><input id=lp type=password></form>""")
    _js(page, "window.__eclipsePasswords('T', 'pat@x.example', 'old-pass')", passwords.WORLD)
    assert _values(page) == {"ue": "", "u1": "", "u2": "", "le": "pat@x.example", "lp": "old-pass"}


def test_changing_a_password_says_the_old_one(page):
    from browser import passwords
    from browser.webview import PASSWORD_CALL
    _with(page, passwords.script("T"), """<form onsubmit="return false"><input id=a type=password value=old-pass>
        <input id=b type=password value=new-pass><input id=c type=password value=new-pass><button>Go</button></form>""")
    _js(page, "document.querySelector('button').click(); 1")
    told = lambda: [d for d in (json.loads(s.removeprefix(PASSWORD_CALL)) for s in page.said if s.startswith(PASSWORD_CALL))  # noqa: E731
                    if d["kind"] == "sent"]
    assert wait_until(lambda: len(told()) >= 3, 5)
    assert {(d["password"], d["was"]) for d in told()} == {("old-pass", ""), ("new-pass", "old-pass")}


def test_a_changed_password_updates_the_login_its_for(window, monkeypatch):
    from browser import password_store, passwords
    kept = [{"id": "1", "origin": "https://x.example", "username": "pat", "password": "old-pass"},
            {"id": "2", "origin": "https://x.example", "username": "sam", "password": "other"}]
    monkeypatch.setattr(password_store, "logins", lambda: kept)
    whose = passwords.Passwords._whose
    assert whose("https://x.example/account", "old-pass") == (kept[0], True)
    assert whose("https://x.example/account", "") == (None, False)  # (either's: not guessed)
    kept.pop()
    assert whose("https://x.example/account", "") == (kept[0], False)  # (asked, by name)
    assert whose("https://y.example/account", "old-pass") == (None, False)


@pytest.mark.parametrize("wrapper, shown", [("no-sidebar", True), ("social-science", True), ("comments", False)])
def test_reader_keeps_an_article_in_an_oddly_named_box(page, wrapper, shown):
    from browser.reader import EXTRACT
    words = "".join(f"<p>Paragraph {i}, long enough to be read as part of the story, with a comma or two.</p>"
                    for i in range(12))
    _show(page, f"<article><h1>Title</h1><p>An opening line that is long enough to count as prose, on its own.</p>"
                f"<div class='{wrapper}'>{words}</div><div class='share'>Share this</div></article>")
    article = _js(page, EXTRACT, 1)
    assert ("Paragraph 5" in article["html"]) is shown and "Share this" not in article["html"]


def test_reader_measures_and_turns_other_writing(page):
    from browser.reader import EXTRACT, reader_document
    chinese = "".join(f"<p>{'这是一个很长的句子，用来测试阅读时间。' * 12}</p>" for _ in range(10))
    _show(page, f"<article>{chinese}</article>")
    article = _js(page, EXTRACT, 1)
    assert 850 <= article["words"] <= 1100 and "4 min read" in reader_document(article, 19, "light")  # (it was 1 min)
    arabic = "".join("<p>" + "هذه جملة طويلة بما يكفي لتكون جزءا من المقال، " * 5 + "</p>" for _ in range(6))
    _show(page, f"<div dir='rtl'><article>{arabic}</article></div>")
    article = _js(page, EXTRACT, 1)
    assert article["dir"] == "rtl" and 'dir="rtl"' in reader_document(article, 19, "light")
    assert 'dir="rtl"' not in reader_document({**article, "dir": '"><script>'}, 19, "light")


def test_an_address_finds_its_state_and_country_in_a_menu(page):
    """Only the very same words did: "TX" left a menu of "Texas" alone, and "Select a state" was taken for an answer."""
    from browser import addresses
    _js(page, "delete window.__eclipseAddress; 1", addresses.WORLD)
    _show(page, """<form><input name=name><input name=email><input name=city>
      <input name=phone maxlength=10>
      <select name=state id=a><option>Select a state<option>Tennessee<option>Texas</select>
      <select name=state id=b><option value=''>--<option value='US-TN'>Tenn.<option value='US-TX'>Tex.</select>
      <select name=state id=c><option value=1>Choose<option value=2>TN - Tennessee<option value=3>TX - Texas</select>
      <select name=state id=d><option>Tennessee<option>Texas</select>
      <input name=state id=e maxlength=2>
      <select name=country id=f><option value=0>Country<option value=7>United States Minor Outlying Islands
        <option value=8>United States of America</select></form>""")
    _js(page, addresses.SOURCE % {"token": "'T'", "mark": "'M'"} + ";1", addresses.WORLD)
    address = addresses.for_page({"name": "Pat Example", "email": "pat@example.com", "tel": "+1 (512) 555-0100",
                                  "city": "Austin", "region": "Texas", "country": "USA"})
    _js(page, "document.querySelector('[name=name]').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true})); 1", 1)
    assert _js(page, f"window.__eclipseAddress('T', {json.dumps(address)})", addresses.WORLD)
    value = lambda pick: _js(page, f"document.querySelector('{pick}').value", 1)
    assert [value(f"#{i}") for i in "abcef"] == ["Texas", "US-TX", "3", "TX", "8"]
    assert value("#d") == "Tennessee"  # (one with an answer already, or that can't be told from one, is left alone)
    assert value("[name=phone]") == "5125550100"

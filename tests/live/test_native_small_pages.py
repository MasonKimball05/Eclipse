"""The small native windows: adding an extension or a userscript, the Privacy Report, and Send Feedback."""
import os
import subprocess
from types import SimpleNamespace

import pytest

from live_helpers import pause, wait_until
from test_adding_extensions import PROTON, _archive

SHOTS = os.environ.get("OUT")


@pytest.fixture(autouse=True)
def natively(monkeypatch):
    from browser import native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("needs the native pages built")


def _shot(page, name):
    if SHOTS:
        pause(0.6)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(page.window_number()), f"{SHOTS}/{name}.png"], check=False)


def _asked(window):
    from browser.ext.install_dialog import NativeAsk
    return next((a for a in window.findChildren(NativeAsk) if a.answered is not None and a.page.is_open()), None)


@pytest.mark.parametrize("press, added", [("add", 1), ("cancel", 0)])
def test_adding_an_extension(window, monkeypatch, press, added):
    from browser.ext import chrome
    installer, made, busy = window.feature("extensions").installer, [], []
    monkeypatch.setattr(chrome, "install_archive", lambda data, ext_id: ext_id)
    monkeypatch.setattr(installer, "_installed", made.append)
    monkeypatch.setattr(installer, "store_changed", lambda: busy.append(installer.busy))
    installer._set_busy("a" * 32)
    installer._install_archive(_archive(PROTON), "a" * 32, done=lambda: installer._set_busy(""))
    asked = wait_until(lambda: _asked(window), 3)
    state = asked.page.state()
    assert state["name"] == PROTON["name"] and state["action"] == "Add Extension"
    assert "Read and change your data on all websites" in [a["text"] for a in state["able"]]
    assert "webNavigation" in state["details"] and installer.busy  # (still "Downloading…" while it asks)
    if added:
        # All of what it can do is in sight: not cut off under the buttons
        short = wait_until(lambda: (h := asked.page.frame().height()) != 360 and h, 3)
        assert 270 <= short <= 320, short
        _shot(asked.page, "extension")
        asked.page.update({"show_details": True})
        assert wait_until(lambda: asked.page.frame().height() > short + 20, 3)
        _shot(asked.page, "extension_details")
    asked.page.press(press)
    assert wait_until(lambda: not installer.busy, 3)
    assert made == ["a" * 32] * added


def test_a_sheet_put_away_another_way_is_a_no(window):
    from browser.ext import install_dialog
    answers = []
    asked = install_dialog.ask(window, window, {"name": "X"}, answers.append)
    asked.page.close()
    assert wait_until(lambda: answers, 3) == [False]
    pause(0.2)
    assert answers == [False]


def test_adding_a_userscript(window, monkeypatch):
    installer, got = window.feature("extensions").installer, []
    monkeypatch.setattr(installer, "fetch_requires_and_install", lambda script: got.append(script.name))
    installer.offer_userscript("// ==UserScript==\n// @name  **Tidy** <b>pages</b>\n// @version 1.2\n// @match https://example.com/*\n"
                               "// @grant GM_setValue\n// @description Takes the clutter out.\n// ==/UserScript==\n", "https://example.com/t.user.js")
    asked = wait_until(lambda: _asked(window), 3)
    state = asked.page.state()
    assert state["name"] == "**Tidy** <b>pages</b>" and "GM_setValue" in state["able"][1]["text"]
    _shot(asked.page, "userscript")
    asked.page.press("add")
    assert wait_until(lambda: got, 3) == ["**Tidy** <b>pages</b>"]


def test_removing_an_extension_asks_natively(window, monkeypatch):
    from browser import native, prompts
    feature, removed = window.feature("extensions"), []
    monkeypatch.setattr(feature.host, "remove_extension", removed.append)
    feature.uninstall(SimpleNamespace(id="abc", name="Pass"))
    alert = wait_until(lambda: next(iter(prompts._open), None), 3)
    assert isinstance(alert, native.NativePage)
    alert.press("button:0")
    assert wait_until(lambda: removed, 3) == ["abc"]


def test_the_privacy_report(window):
    feature = window.feature("privacy_report")
    log = feature.log
    kept, log.days = log.days, {}
    try:
        empty = feature.show("quiet.example")
        assert "Nothing blocked yet" in empty.page.state()["empty"]
        _shot(empty.page, "report_empty")
        empty.page.press("close")
        for name, n in (("doubleclick.net", 41), ("google-analytics.com", 22), ("facebook.net", 18), ("criteo.com", 7), ("x.example", 1)):
            for _ in range(n):
                log.tracker("news.example" if n > 20 else "shop.example", name)
        log.cleaned("news.example")
        for mode in ("light", "dark"):
            space = window.store.active_space
            space.theme = {**(space.theme or {}), "mode": mode}
            window.apply_theme()
            shown = feature.show()
            state = shown.page.state()
            assert state["total"] == "89" and state["companies"][0]["name"] == "Google" and state["companies"][0]["count"] == 63
            assert state["cleaned"] == "1" and [s["name"] for s in state["sites"]] == ["news.example", "shop.example"]
            assert next(c for c in state["companies"] if c["name"] == "x.example")["detail"] == ""  # (not its name twice)
            assert [s["name"] for s in state["list"]] == ["news.example", "shop.example"] and state["chosen"] == ""
            log.asked("news.example", "Geolocation", "refused")
            log.asked("news.example", "awake", "given")
            log.asked("news.example", "password", "given")
            log.banner("news.example")
            _shot(shown.page, f"report_{mode}")
            shown._act("pick", {"site": "news.example"})
            state = shown.page.state()
            assert state["chosen"] == "news.example" and state["total"] == "63" and len(state["asked"]) == 2 and len(state["gave"]) == 1
            assert state["asked"][0]["given"] == "yes" and state["asked"][1]["given"] == "no" and state["sites"] == []
            shown.page.press("close")
            assert wait_until(lambda: not shown.page.is_open(), 3)
            shown = feature.show("news.example")  # (as from the site's own menu)
            assert shown.page.state()["chosen"] == "news.example"
            _shot(shown.page, f"report_site_{mode}")
            shown.page.press("close")
            assert wait_until(lambda: not shown.page.is_open(), 3)
    finally:
        log.days = kept


def test_send_feedback_sends_what_it_showed(window, monkeypatch):
    from browser import feedback
    monkeypatch.setattr(feedback, "details", lambda folder=None: "Eclipse 1\nfirst line")
    sent = []
    monkeypatch.setattr(feedback, "start_issue", lambda _b, title, body: sent.append((title, body)))
    made = feedback.window_for(window)
    assert isinstance(made, feedback.NativeFeedback)
    monkeypatch.setattr(feedback, "details", lambda folder=None: "written after")
    _shot(made.page, "feedback")
    made._act("issue", {"said": "It broke\nbadly", "include": True})
    assert sent == [("Feedback: It broke", "It broke\nbadly\n\n---\nEclipse 1\nfirst line")]
    assert wait_until(lambda: not made.page.is_open(), 3)
    made = feedback.window_for(window, crashed=True)
    made._act("issue", {"said": "", "include": False})
    assert sent[1][0].startswith("Crash: ") and sent[1][1] == "(nothing written)"


def test_asking_twice_opens_one_send_feedback_and_one_privacy_report(window):
    window.send_feedback()
    first = window._feedback
    assert wait_until(first.isVisible, 3)
    window.send_feedback()
    assert window._feedback is first
    first.page.close()
    assert wait_until(lambda: not first.isVisible(), 3)
    window.send_feedback()
    assert window._feedback is not first
    window._feedback.page.close()
    report = window.feature("privacy_report")
    old = report.show().page
    assert wait_until(old.is_open, 3)
    new = report.show("example.com").page
    assert wait_until(lambda: not old.is_open() and new.is_open(), 3)
    new.close()


@pytest.mark.parametrize("over_settings", [False, True])
def test_it_goes_over_the_window_youre_using_and_shows_everything(window, over_settings):
    """For the window you're using (Settings, if that's where you are), and as tall as what it says. (The tests' windows
    are kept behind, on their own: never attached as sheets.)"""
    from browser.ext import chrome, install_dialog
    installer, answers = window.feature("extensions").installer, []
    over = window
    if over_settings:
        window.open_settings("extensions")
        over = wait_until(lambda: (p := window.feature("extensions").page) and p.settings, 3)
        assert wait_until(lambda: over.native_page.is_open(), 3)
        window.isActiveWindow = lambda: False  # (Settings is what you're using)
        assert installer._over() is over
    preview = chrome.archive_preview(_archive(PROTON))
    state = install_dialog.extension_state(preview, None)
    asked = install_dialog.ask(window, over, state, answers.append)
    assert wait_until(lambda: asked.page.is_open(), 3)
    assert wait_until(lambda: asked.page.frame().height() != 360, 3)
    pause(0.4)
    assert bool(asked.page.state().get("sheet_page")) is over_settings
    height = asked.page.frame().height()
    assert 240 <= height <= 320, height
    _shot(asked.page, f"sheet_{'settings' if over_settings else 'window'}")
    asked.page.press("add")
    assert wait_until(lambda: answers, 3) == [True]
    if over_settings:
        del window.isActiveWindow
        over.close()


def test_send_feedback_from_the_menu_and_after_a_crash(window):
    window.send_feedback()
    first = window._feedback
    assert first.page.is_open() and first.page.state()["heading"] == "Send Feedback"
    first.page.close()
    window.send_feedback(crashed=True)
    assert "quit unexpectedly" in window._feedback.page.state()["heading"]
    window._feedback.page.close()

# Eclipse's AppleScript dictionary and its link scheme, as the apps carry them. The commands themselves run in the
# real window: tests/live/test_live_features.py. (The focus ones here too, with a stand-in for the window.)

import plistlib
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace
from xml.etree import ElementTree

import pytest
from PyQt6.QtCore import QObject

from browser import macos
from browser.external_links import OWN_SCHEME, is_external
from browser.focus import DISTRACTIONS, LAST_SITES, SETTING, FocusFeature
from browser.models import Space
from browser.scripting import COMMANDS, IN_SPACE, MEDIA_RECORD, SUITE, TAB_RECORD, TO, TO_POSITION, ScriptingFeature, sdef
from test_brand import _build_app_module


def test_the_dictionary_names_every_command_the_app_answers():
    root = ElementTree.fromstring(sdef().split("\n", 2)[2])  # (after the XML and DOCTYPE lines)
    suite = root.find("suite")
    assert suite.get("code") == SUITE
    codes = {c.get("name"): c.get("code") for c in suite.findall("command")}
    assert codes == {words: SUITE + code for words, code, *_ in COMMANDS}
    assert len({code for _, code, *_ in COMMANDS}) == len(COMMANDS)  # (no two alike)
    records = [{p.get("name"): p.get("code") for p in r.findall("property")} for r in suite.findall("record-type")]
    assert records == [TAB_RECORD, MEDIA_RECORD]
    assert {p.get("name"): p.get("code") for p in suite.iter("parameter")} == {"in space": IN_SPACE, "to": TO_POSITION}


def test_the_dictionary_has_the_focus_commands_hop_looks_for():
    # (Hop's half of it: it searches the installed app's Eclipse.sdef for these exact codes)
    text = sdef()
    assert 'code="EclpStFc"' in text and 'code="EclpEnFc"' in text
    commands = {c.get("name"): c for c in ElementTree.fromstring(text.split("\n", 2)[2]).iter("command")}
    start, end = commands["start focus"], commands["end focus"]
    minutes = start.find("direct-parameter")
    assert minutes.get("type") == "text" and minutes.get("optional") is None
    assert [(p.get("code"), p.get("optional")) for p in start.findall("parameter")] == [("Eisp", "yes")]
    assert end.find("direct-parameter").get("optional") == "yes" and not end.findall("parameter")
    assert start.find("result") is None and end.find("result") is None


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("xmllint"), reason="Apple's sdef rules")
def test_the_dictionary_is_one_macos_accepts(tmp_path):
    path = tmp_path / "Eclipse.sdef"
    path.write_text(sdef())
    subprocess.run(["xmllint", "--noout", "--dtdvalid", "/System/Library/DTDs/sdef.dtd", str(path)], check=True)
    if shutil.which("sdp"):  # (what turns it into AppleScript's words)
        subprocess.run(["sdp", "-fh", "--basename", "Eclipse", "-o", str(tmp_path), str(path)], check=True)


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("osacompile"), reason="macOS's AppleScript")
def test_a_script_can_use_every_word(tmp_path):
    """As Script Editor and Shortcuts read them: from an app with this Info.plist and dictionary."""
    build_app = _build_app_module()
    contents = tmp_path / "Words.app" / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()
    plist = {**build_app.info_plist(dev=True), "CFBundleIdentifier": f"test.words.{time.time_ns()}",
             "CFBundleExecutable": "Words", "CFBundleURLTypes": [], "CFBundleDocumentTypes": []}  # (nobody's to open)
    (contents / "Info.plist").write_bytes(plistlib.dumps(plist))
    shutil.copy("/usr/bin/true", contents / "MacOS" / "Words")
    build_app.write_scripting(contents / "Resources")
    lines = [words + (' "a"' if direct else "") + (' to "b"' if code in TO else "") + (' in space "c"' if in_space else "")
             for words, code, _says, direct, in_space, _kind in COMMANDS]
    script = "\n".join([f'tell application "{contents.parent}"', *lines, "end tell"])
    made = subprocess.run(["osacompile", "-o", str(tmp_path / "words.scpt"), "-e", script], capture_output=True, text=True)
    assert made.returncode == 0, made.stderr


def test_both_apps_carry_the_dictionary_and_the_link_scheme(tmp_path):
    build_app = _build_app_module()
    for dev in (False, True):
        plist = build_app.info_plist(dev=dev)
        assert plist["OSAScriptingDefinition"] == build_app.SDEF == "Eclipse.sdef"
        schemes = [s for t in plist["CFBundleURLTypes"] for s in t["CFBundleURLSchemes"]]
        assert schemes == ["http", "https", OWN_SCHEME]
    build_app.write_scripting(tmp_path)
    assert (tmp_path / "Eclipse.sdef").read_text() == sdef()


def test_eclipses_own_links_count_as_another_apps_to_a_page():
    from PyQt6.QtCore import QUrl
    assert is_external(QUrl(f"{OWN_SCHEME}://open?url=https://example.com/"))  # (webview.py refuses them first)



# --- Focus sessions, started and ended by another app (Hop) ---------------------------------------------------

class FocusWindow(QObject):
    """As much of the window as the scripting and focus features use."""

    def __init__(self, store):
        super().__init__()
        self.store, self.current_tab, self.calls, self.rules = store, None, [], {}
        self.features = {"space_rules": SimpleNamespace(rule=lambda space: self.rules.get(space.id, {}))}

    def feature(self, name):
        return self.features.get(name)

    def toast(self, text, *_):
        self.calls.append(("toast", text))

    def switch_space(self, space):
        self.calls.append(("switch", space.name))
        self.store.active_space_id = space.id

    def bring_to_front(self):
        self.calls.append(("front",))


@pytest.fixture
def focusing(store, monkeypatch):
    """(the window, its focus feature, ask(command, direct parameter, Space)), with two Spaces: Home and Work."""
    monkeypatch.setattr(macos, "listen_for_commands", lambda *_: True)
    monkeypatch.setattr(FocusFeature, "ask", lambda *_: pytest.fail("the form opened"))
    store.spaces[:] = [Space("Home", "#888888"), Space("Work", "#888888")]
    store.active_space_id = store.spaces[0].id
    window = FocusWindow(store)
    focus = window.features["focus"] = FocusFeature(window)
    scripting = ScriptingFeature(window)

    def ask(command, direct=None, space=None):
        return scripting.answer(command, {"----": direct, IN_SPACE: space}.get)
    yield window, focus, ask
    focus.shutdown()


def test_start_focus_uses_the_space_on_screen_and_stays_in_the_background(focusing):
    window, focus, ask = focusing
    assert ask("StFc", "45") is None
    session = focus.session
    assert session["minutes"] == 45 and session["space"] == window.store.spaces[0].id
    assert session["until"] == pytest.approx(time.time() + 45 * 60, abs=5)
    assert session["blocked"] == DISTRACTIONS
    assert [c[0] for c in window.calls] == ["toast"]  # (not brought to the front, no Space switched)


def test_start_focus_in_a_space_keeps_its_sites_away_and_your_own_last_choice(focusing):
    window, focus, ask = focusing
    work = window.store.spaces[1]
    window.rules[work.id] = {"blocked": ["example.com"]}
    window.store.settings[LAST_SITES] = ["mine.com"]
    ask("StFc", "720", "work")  # (any case)
    assert focus.session["space"] == work.id and focus.session["blocked"] == ["example.com"]
    assert window.store.settings[LAST_SITES] == ["mine.com"]
    assert ("switch", "Work") in window.calls and ("front",) not in window.calls
    ask("StFc", "1", "Home")  # (no blocked sites of its own: yours)
    assert focus.session["blocked"] == ["mine.com"] and focus.session["minutes"] == 1
    # Started from the form, they're still remembered
    focus.start(25, ["new.com"], work)
    assert window.store.settings[LAST_SITES] == ["new.com"]


@pytest.mark.parametrize("minutes", [None, "", "0", "-5", "721", "45.5", "4_5", "+45", "٤٥", "²", "soon",
                                     pytest.param("9" * 5000, id="huge")])
def test_start_focus_refuses_minutes_that_arent_a_whole_number_from_1_to_720(focusing, minutes):
    window, focus, ask = focusing
    with pytest.raises(macos.ScriptError, match="from 1 to 720"):
        ask("StFc", minutes)
    assert SETTING not in window.store.settings and not window.calls


def test_start_focus_in_an_unknown_space_changes_nothing(focusing):
    window, focus, ask = focusing
    with pytest.raises(macos.ScriptError, match='no Space called "Nowhere"'):
        ask("StFc", "45", "Nowhere")
    assert SETTING not in window.store.settings and not window.calls and not focus.ticker.isActive()
    ask("StFc", "45")
    before = dict(focus.session)
    with pytest.raises(macos.ScriptError):  # (one that's on goes on)
        ask("StFc", "10", "Nowhere")
    assert focus.session == before


def test_start_focus_says_when_there_are_no_focus_sessions(focusing):
    window, _focus, ask = focusing
    del window.features["focus"]
    with pytest.raises(macos.ScriptError, match="aren't available"):
        ask("StFc", "45")
    assert ask("EnFc", "") is None


def test_end_focus_ends_the_session_early_and_does_nothing_without_one(focusing, monkeypatch):
    window, focus, ask = focusing
    ended, end = [], focus.end
    monkeypatch.setattr(focus, "end", lambda early=False: (ended.append(dict(focus.session)), end(early=early)))
    assert ask("EnFc", "") is None and not window.calls  # (none on: not an error, and nothing said)
    ask("StFc", "45")
    assert ask("EnFc", "") is None  # (Hop sends an empty text)
    assert focus.session is None and SETTING not in window.store.settings and not focus.ticker.isActive()
    assert window.calls[-1] == ("toast", "Focus session ended")
    ask("StFc", "45")
    ask("EnFc")  # (a script can leave it out)
    assert focus.session is None and ("front",) not in window.calls
    assert len(ended) == 2 and all("by" not in s for s in ended)  # (unmarked first, so Hop isn't told of its own end)


def test_a_session_you_started_is_never_replaced_or_ended(focusing):
    window, focus, ask = focusing
    home, work = window.store.spaces
    focus.start(120, ["mine.com"], home)
    before = dict(focus.session)
    assert ask("StFc", "25") is None and focus.session == before
    assert ask("StFc", "25", "Work") is None  # (it still goes to the Space asked for)
    assert focus.session == before and window.store.active_space is work
    assert ask("EnFc", "") is None and focus.session == before


def test_a_session_a_script_started_is_the_scripts_to_change_and_end(focusing):
    window, focus, ask = focusing
    ask("StFc", "45")
    assert window.store.settings[SETTING]["by"] == "script"
    ask("StFc", "10")
    assert focus.session["minutes"] == 10 and focus.session["by"] == "script"
    # After a restart: the same settings, another window
    again = FocusFeature(window)
    window.features["focus"] = again
    ask("EnFc")
    assert again.session is None
    again.shutdown()
    # Once you start your own over it, it's yours
    window.features["focus"] = focus
    ask("StFc", "45")
    focus.start(50, ["mine.com"], window.store.spaces[0])
    ask("EnFc")
    assert focus.session["minutes"] == 50


def test_a_script_replacing_its_own_session_unmarks_it_first(focusing, monkeypatch):
    window, focus, ask = focusing
    replaced, start = [], focus.start
    monkeypatch.setattr(focus, "start", lambda *a, **k: (replaced.append(dict(focus.session or {})), start(*a, **k)))
    ask("StFc", "45")
    ask("StFc", "10")
    assert replaced[1]["minutes"] == 45 and "by" not in replaced[1]  # (so Hop isn't told that you replaced it)
    assert focus.session["minutes"] == 10 and focus.session["by"] == "script"

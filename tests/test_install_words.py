"""What the Add Extension window says, natively and in Qt's."""
from types import SimpleNamespace

from browser.ext import install_dialog


def test_everything_an_extension_can_do_has_a_symbol():
    icons = {icon for icon, _words in install_dialog.CAN.values()} | {"ph.globe"}
    assert icons <= set(install_dialog.SYMBOLS)


def test_a_userscript_says_what_it_can_do():
    script = SimpleNamespace(name="Tidy", version="", description="", matches=[f"https://{n}.example/*" for n in range(10)],
                             grants=["none", "GM_setValue"], unsupported_grants=["GM_x"], requires=["a"], origin="")
    state = install_dialog.script_state(script, None)
    assert "and 2 more" in state["able"][0]["text"] and state["able"][1]["text"] == "Use GM_setValue"
    assert state["able"][2]["text"] == "Load 1 library file from the web"
    assert "GM_x" in state["notes"][0] and state["version"] == "Userscript" and state["details"] == ""

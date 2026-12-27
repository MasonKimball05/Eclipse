"""Only the files that are the engine's own workings use Qt WebEngine's classes; everything else asks webengine.py."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "browser"
# Take a file off when it stops. Don't add one: put what's needed in webengine.py
ALLOWED = {
    "webengine.py",
    "app.py",  # (has to load it before the app's made)
    "webview.py", "reader.py",  # (the page and view classes)
    "adblock.py", "moon_kinds.py", "ext/netrules.py",  # (what each request is: the filters)
    "ext/chrome.py",  # (the extensions' own scheme)
    "permissions.py", "site_settings.py", "passkeys.py", "cert_errors.py",  # (what the engine asks you)
    "page_menu.py", "crash.py", "unreachable.py",  # (its menu, and how a page ended)
}


def _uses():
    return {str(p.relative_to(ROOT)).replace("\\", "/") for p in ROOT.rglob("*.py")
            if re.search(r"^\s*(from|import) PyQt6\.QtWebEngine|from PyQt6 import .*QtWebEngine", p.read_text(encoding="utf-8"), re.M)}


def test_nothing_else_uses_the_engine_directly():
    assert not _uses() - ALLOWED, "Ask webengine.py instead"


def test_the_list_only_gets_shorter():
    assert not ALLOWED - _uses(), "These don't use it any more: take them off the list"


def test_each_one_that_asks_has_it():
    """(a name used but not imported shows only when that line runs)"""
    for path in ROOT.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if path.name != "webengine.py" and re.search(r"^[^#\n]*\bwebengine\.\w", text, re.M):
            assert re.search(r"^ *from \.+ import (\([^)]*|[^\n(]*)\bwebengine\b", text, re.M), path.name


def test_what_they_ask_for_is_there():
    from browser import webengine
    for path in ROOT.rglob("*.py"):
        for name in re.findall(r"(?<![\w.])webengine\.(\w+)", path.read_text(encoding="utf-8")):
            assert hasattr(webengine, name) or name == "py", f"{path.name}: {name}"

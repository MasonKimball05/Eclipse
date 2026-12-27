"""The welcome tour and the import screen, drawn by SwiftUI: the same steps as the Qt ones (test_welcome_tour.py)."""
import os
import subprocess
import threading

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QCoreApplication, QEvent

from live_helpers import pause, wait_until
from test_welcome_tour import FOUND, asked  # noqa: F401  (the fixture: macOS's side, stood in for)

SHOTS = os.environ.get("OUT")
FILE = {"name": "Another Browser", "what": "From a bookmarks file", "kind": "file", "passwords": False, "note": "Choose it."}


@pytest.fixture(autouse=True)
def natively(monkeypatch, window):
    from browser import macos, native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("needs the native pages built")
    monkeypatch.setattr(macos, "default_browser", lambda: "com.example.other")
    monkeypatch.setattr(window, "set_as_default_browser", lambda: None)


def _open(window, tour=True):
    window.feature("welcome").show(tour=tour)
    return window.feature("welcome").welcome


def _shot(page, name):
    if SHOTS:
        pause(0.9)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(page.page.window_number()), f"{SHOTS}/{name}.png"], check=False)


def test_the_tour_goes_through_every_page_and_back(window, asked):  # noqa: F811
    page = _open(window)
    assert page.steps == ["hello", "import", "yours", "permissions", "sidebar", "spaces", "command", "more"]
    state = page.page.state
    assert state()["go_text"] == "Get Started" and not state()["back"]
    sizes = set()
    for step in page.steps[:-1]:
        assert page.step == state()["step"] == step
        pause(0.05)
        _shot(page, step)
        sizes.add((page.page.frame().width(), page.page.frame().height()))
        page.page.press("skip" if step == "import" else "go")
    assert state()["go_text"] == "Start Browsing" and len(sizes) == 1, sizes
    _shot(page, "more")
    page.page.press("back")
    assert page.step == "command" and state()["go_text"] == "Continue"
    page.page.press("go")
    assert not asked[1], "asked macOS something without a click"
    page.page.press("go")
    assert wait_until(lambda: window.feature("welcome").welcome is None, 3)


def test_its_words_are_the_qt_ones(window, asked):  # noqa: F811
    from browser import welcome
    page = _open(window)
    words = page.page.state()["words"]
    for step, each in welcome.tour_words(window, True).items():
        assert words[step]["title"] == each["title"] and [r["text"] for r in words[step]["rows"]] == [r[1] for r in each["rows"]]
    page.close()


def test_importing_goes_to_its_page_when_the_tours_open(window, asked):  # noqa: F811
    page = _open(window)
    window.feature("welcome").show()  # (File → Import from Another Browser…)
    assert window.feature("welcome").welcome is page and page.step == "import"
    page.close()
    assert wait_until(lambda: window.feature("welcome").welcome is None, 3)
    page = _open(window, tour=False)  # (and opened again after)
    assert page.steps == ["import"] and page.page.state()["go_shown"] is False
    page.close()


def test_making_it_yours(window, asked, monkeypatch):  # noqa: F811
    made = []
    monkeypatch.setattr(window, "set_as_default_browser", lambda: made.append(1))
    page = _open(window)
    page.go_to("yours")
    before = page.page.state()["looks"][0]
    page._act("color", {"color": "#14b8a6"})  # (Mint)
    state = page.page.state()
    assert window.store.active_space.color == state["color"] == "#14b8a6" and state["looks"][0] != before
    assert state["accent"] == window.theme.accent.name()
    _shot(page, "mint")
    page._act("color", {"color": "javascript:"})  # (only the palette's own)
    assert window.store.active_space.color == "#14b8a6"
    page.page.press("default")
    assert made == [1] and page.page.state()["default_asked"]
    page.close()


def test_each_permission_is_asked_for_or_sent_to_system_settings(window, asked):  # noqa: F811
    now, calls = asked
    page = _open(window)
    page.go_to("permissions")
    rows = lambda: {r["kind"]: (r["said"], r["button"]) for r in page.page.state()["permissions"]}  # noqa: E731
    assert rows() == {"camera": ("", "Allow…"), "microphone": ("Not allowed", "Open Settings…"),
                      "location": ("Allowed", ""), "screen": ("", "Allow…")}
    for kind in ("camera", "microphone", "screen"):
        page._act("permission", {"kind": kind})
    assert [c[:2] for c in calls] == [("ask", "camera"), ("settings", "microphone"), ("ask", "screen")]
    now["camera"] = "allowed"
    calls[0][2]()
    assert rows()["camera"] == ("Allowed", "")
    page._act("permission", {"kind": "screen"})  # (its answer is given in System Settings)
    assert calls[-1] == ("settings", "screen")
    now["microphone"] = "allowed"  # (changed there, with the welcome still up)
    assert wait_until(lambda: rows()["microphone"] == ("Allowed", ""), 3)
    page.close()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    calls[0][2]()  # (closed with a question still up: its answer comes to nothing, quietly)


def test_a_bookmarks_file_comes_over(window, asked, tmp_path, monkeypatch):  # noqa: F811
    from browser import import_screen, welcome
    exported = tmp_path / "bookmarks.html"
    exported.write_text('<DL><DT><A HREF="https://picked.example/">Picked</A></DL>')
    monkeypatch.setattr(welcome, "sources", lambda window: [dict(FOUND[0]), dict(FILE)])
    chosen = [""]
    monkeypatch.setattr(import_screen.QFileDialog, "getOpenFileName", lambda *a: (chosen[0], ""))
    page = _open(window, tour=False)
    state = page.page.state
    _shot(page, "import_grid")
    page._act("pick", {"index": 0})
    assert state()["things"] and state()["passwords"] and "choose Allow" in state()["import_note"] and state()["go"]
    _shot(page, "import_choose")
    page.page.press("things")
    page.page.press("passwords")
    assert not state()["go"]
    page.page.press("back")
    assert page.stage == "pick"
    page._act("pick", {"index": 1})
    page.page.press("things")  # (the picker, canceled)
    assert not state()["things"] and not state()["go"]
    chosen[0] = str(exported)
    page.page.press("things")
    assert state()["things_text"] == "bookmarks.html" and state()["go"]
    page.page.press("go")
    assert page.stage == "going" and not state()["go"]
    _shot(page, "import_going")
    assert wait_until(lambda: page.stage == "done", 5)
    assert state()["results"] == [{"ok": True, "text": "1 bookmark"}] and state()["import_title"] == "All here"
    _shot(page, "import_done")
    space = window.store.space("import-imported-bookmarks")
    assert space.pinned[0].url == "https://picked.example/" and space.pinned[0].thread() is window.thread()
    page.page.press("another")
    assert page.stage == "pick" and state()["results"] == []
    page.close()


@pytest.mark.parametrize("leave", ["close", "skip"])
def test_leaving_while_macos_asks_for_the_key_still_brings_the_passwords(window, asked, monkeypatch, leave):  # noqa: F811
    from browser import password_store
    allowed, brought, said = threading.Event(), [], []
    monkeypatch.setattr(password_store, "browser_secret", lambda name: allowed.wait(5) and b"key")
    monkeypatch.setattr(password_store, "read_browser", lambda name, key: [("row", name)])
    monkeypatch.setattr(password_store, "import_rows", lambda rows, name: brought.append(name) or (1, 0, 0))
    monkeypatch.setattr(window, "toast", lambda text, *a, **k: said.append(text))
    page = _open(window)
    page.go_to("import")
    page._act("pick", {"index": 0})
    page.page.press("things")
    page.page.press("go")
    if leave == "close":
        page.close()
        assert wait_until(lambda: window.feature("welcome").welcome is None, 3)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        assert sip.isdeleted(page)
    else:
        page.page.press("skip")
    allowed.set()
    assert wait_until(lambda: said == ["Brought over from Chrome: 1 password"], 5), said
    assert brought == ["Chrome"]
    if leave == "skip":
        assert page.step == "yours" and page.stage == "done"
        page.close()

"""⌘T drawn by SwiftUI: the Qt bar still does the work, and what it holds is what's shown."""
import os
import subprocess
import sys
import time

import pytest

from live_helpers import open_page, pause, wait_until

SHOTS = os.environ.get("OUT")


@pytest.fixture
def bar(window, monkeypatch):
    from browser import native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("needs the native pages built")
    # (the sidebar and the rest as they are: only this is asked for natively)
    now = time.time()
    window.store.history = [{"url": f"https://{host}/", "title": title, "ts": now, "visits": n} for host, title, n in (
        ("www.youtube.com", "YouTube", 30), ("news.example", "News of the Day", 12), ("counties.example", "Counties of France", 5))]
    yield window.command_bar
    if window.command_bar.isVisible():
        window.command_bar.close_bar()


def _type(bar, text, selection=None):
    bar.native._act("typed", {"text": text, "selection": selection or [len(text), 0]})


def _key(bar, key, *held):
    state = bar.native.page.state()
    bar.native._act("key", {"key": key, "held": list(held), "text": state["text"], "selection": state["selection"]})


def _titles(state):
    return ["".join(piece for piece, _typed in row["title"]) for row in state["rows"]]


def _shot(bar, name):
    if SHOTS:
        pause(0.7)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(bar.native.page.window_number()), f"{SHOTS}/{name}.png"], check=False)


def test_opening_typing_and_running_a_row(window, bar, monkeypatch):
    went = []
    monkeypatch.setattr(window, "open_url", lambda url, **k: went.append(url))
    window.open_command_bar("new")
    state = bar.native.page.state
    assert bar.isVisible() and state()["shown"] and state()["text"] == ""
    _type(bar, "you")
    now = state()
    assert now["text"] == "youtube.com" and now["selection"] == [3, 8] and now["completing"]  # (filled in, and selected)
    assert _titles(now)[0].startswith("youtube.com") and now["rows"][0]["badge"] == "Open" and now["current"] == 0
    assert now["tab_hint"] == "Tab to search YouTube"
    _shot(bar, "bar_completing")
    _type(bar, "you")  # (Delete takes the rest away, and it isn't filled in again)
    assert state()["text"] == "you" and not state()["completing"]
    _type(bar, "counties")
    assert ["Counties", True] in [piece for row in state()["rows"] for piece in row["title"]]
    _type(bar, "news of")
    _key(bar, "down")
    assert state()["current"] == 1
    _key(bar, "up")
    _key(bar, "up")
    assert state()["current"] == len(state()["rows"]) - 1
    index = _titles(state()).index("News of the Day")
    bar.native._act("run", {"index": index})
    assert went == ["https://news.example/"] and not bar.isVisible() and not state()["shown"]


def test_return_escape_and_tab(window, bar, monkeypatch):
    went = []
    monkeypatch.setattr(window, "open_url", lambda url, **k: went.append(url))
    window.open_command_bar("new")
    state = bar.native.page.state
    _type(bar, "you")
    _key(bar, "escape")  # (the suggestion goes; a second one closes it)
    assert state()["text"] == "you" and bar.isVisible()
    _key(bar, "tab")
    assert state()["site"] == "YouTube" and state()["text"] == "" and state()["placeholder"] == "Search YouTube…"
    _type(bar, "lofi beats")
    _shot(bar, "bar_site")
    _key(bar, "return")
    assert went and "youtube.com/results?search_query=lofi" in went[0] and not bar.isVisible()
    window.open_command_bar("new")
    assert state()["site"] == "" and state()["text"] == ""  # (nothing of last time's left)
    _type(bar, "you")
    _key(bar, "right")
    assert state()["text"] == "youtube.com" and not state()["completing"] and state()["selection"] == [11, 0]
    _key(bar, "escape")
    assert not bar.isVisible()


def test_it_sits_over_the_window_and_follows_it(window, bar):
    window.open_command_bar("new")
    root, page = window.centralWidget(), bar.native.page
    over = lambda: (page.frame().width(), page.frame().height()) == (root.width(), root.height())  # noqa: E731
    assert wait_until(over, 2), (page.frame(), root.size())
    was = window.size()
    window.resize(was.width() - 120, was.height() - 90)
    assert wait_until(over, 2), (page.frame(), root.size())
    left, _top, width = page.state()["panel"]
    assert left >= 0 and left + width <= root.width()
    window.resize(was)


def test_answers_text_put_in_and_the_address(window, bar, site, monkeypatch):
    window.open_command_bar("new")
    state = bar.native.page.state
    bar.input.setText("timer ")  # (put there by something else: Moons, say)
    assert wait_until(lambda: state()["text"] == "timer ", 2)
    bar._show_answer("## Tides\n\n- The **Moon** pulls\n- So does the [Sun](https://sun.example/)")
    assert wait_until(lambda: [s["heading"] for s in state()["sections"]] == ["Tides"], 2)
    _shot(bar, "bar_answer")
    _key(bar, "return")
    assert bar.isVisible()  # (the rows are behind the answer: Return isn't for one of them)
    _type(bar, "timer 5")
    assert state()["answer"] == "" and state()["rows"]
    bar.close_bar()
    open_page(window, site + "/index.html")
    window.open_command_bar("current")
    now = state()
    assert now["text"] == window.current_tab.url and now["selection"] == [0, len(now["text"])]


def test_its_quick(window, bar):
    window.open_command_bar("new")
    bar.close_bar()
    opened, typed = [], []
    for _ in range(8):
        began = time.perf_counter()
        window.open_command_bar("new")
        opened.append((time.perf_counter() - began) * 1000)
        for text in ("n", "ne", "new", "news"):
            began = time.perf_counter()
            _type(bar, text)
            typed.append((time.perf_counter() - began) * 1000)
            pause(0.02)
        bar.close_bar()
        pause(0.15)
    print("opened in", sorted(round(t, 1) for t in opened), "a letter in", sorted(round(t, 1) for t in typed))
    assert sorted(opened)[4] < 40 and sorted(typed)[16] < 25


def test_real_keys_typed_into_it(window, bar, monkeypatch):
    """macOS's own key events, given to the panel itself (it's behind, and never has your keyboard)."""
    import ctypes
    from browser import macos
    went, send = [], macos._send
    monkeypatch.setattr(window, "open_url", lambda url, **k: went.append(url))
    window.open_command_bar("new")
    pause(0.3)
    panel = send(ctypes.c_void_p(bar.native.page.view()), "window")
    assert not send(panel, "isKeyWindow", restype=ctypes.c_bool)
    number = send(panel, "windowNumber", restype=ctypes.c_long)

    def text(words):
        return send(macos._objc.objc_getClass(b"NSString"), "stringWithUTF8String:", words.encode(), argtypes=(ctypes.c_char_p,))

    def key(letter, code, flags=0):
        event = send(macos._objc.objc_getClass(b"NSEvent"), "keyEventWithType:location:modifierFlags:timestamp:windowNumber:context:"
                     "characters:charactersIgnoringModifiers:isARepeat:keyCode:", 10, macos._NSPoint(0, 0), flags, time.monotonic(),
                     number, None, text(letter), text(letter), False, code,
                     argtypes=(ctypes.c_ulong, macos._NSPoint, ctypes.c_ulong, ctypes.c_double, ctypes.c_long, ctypes.c_void_p,
                               ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool, ctypes.c_ushort))
        send(panel, "sendEvent:", event, restype=None, argtypes=(ctypes.c_void_p,))
    state = bar.native.page.state
    began = time.perf_counter()
    key("y", 16), key("o", 31)
    print("a real key, there and back:", round((time.perf_counter() - began) * 500, 1), "ms")
    assert state()["text"].startswith("yo")
    key("u", 32)
    assert state()["text"] == "youtube.com" and state()["selection"] == [3, 8]
    key("\uf703", 124, 0xA00000)  # (→ takes it: what's typed next goes after it, not over it)
    key("/", 44), key("a", 0)
    assert state()["text"] == "youtube.com/a"
    for _ in "youtube.com/a":
        key("\x7f", 51)
    key("y", 16), key("o", 31), key("u", 32)
    key("\x7f", 51)  # (Delete: the suggestion goes, what was typed stays)
    assert state()["text"] == "you" and not state()["completing"]
    key("\uf701", 125, 0xA00000)
    assert state()["current"] == 1
    key("\t", 48)
    assert state()["site"] == "YouTube" and state()["text"] == ""
    key("\x7f", 51)
    assert state()["site"] == ""
    key("n", 45)
    key("\r", 36)
    assert len(went) == 1 and not bar.isVisible()
    window.open_command_bar("new")
    pause(0.2)
    key("\x1b", 53)
    assert not bar.isVisible()


def test_the_window_counts_as_in_use_and_every_shortcut_is_a_menus(window, bar, monkeypatch):
    """The panel has the keyboard then, as far as macOS and Qt know: not another app's window."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QAction
    from PyQt6.QtWidgets import QApplication
    state = [Qt.ApplicationState.ApplicationActive]
    monkeypatch.setattr(QApplication, "applicationState", staticmethod(lambda: state[0]))
    assert not window.isActiveWindow()
    window.open_command_bar("new")
    assert window.isActiveWindow()
    state[0] = Qt.ApplicationState.ApplicationInactive
    assert not window.isActiveWindow()  # (another app's in front)
    state[0] = Qt.ApplicationState.ApplicationActive
    # Every shortcut is a menu's, which macOS looks in whatever has the keyboard (Qt's own go by which window is active)
    listed = set()

    def look(menu):
        for action in menu.actions():
            listed.add(action)
            if action.menu() is not None:
                look(action.menu())
    look(window.menuBar())
    assert [a.text() for a in window.findChildren(QAction) if not a.shortcut().isEmpty() and a not in listed] == []
    bar.close_bar()
    assert not window.isActiveWindow()


def test_light_and_over_the_address(window, bar, site):
    space = window.store.active_space
    space.theme = {"colors": ["#fde68a", "#fca5a5"], "intensity": 0.6, "mode": "light"}
    window.apply_theme()
    window.open_command_bar("new")
    assert not bar.native.page.state()["dark"]
    _type(bar, "news")
    _shot(bar, "bar_light")
    bar.close_bar()
    window.resize(1200, 760)
    window.store.settings["top_bar"] = True
    window.feature("top_bar").setting_changed()
    open_page(window, site + "/index.html")
    assert wait_until(lambda: bar._address() is not None, 3)
    window.open_command_bar("current")
    now = bar.native.page.state()
    assert now["in_place"] and now["list_rows"] == 0 and now["text"] == window.current_tab.url
    assert now["panel"][0] <= bar._address().x() <= now["panel"][0] + now["panel"][2]
    assert abs(now["panel"][1] + now["box"] / 2 - bar._address().center().y()) <= 2  # (its text on the address's own line)
    _shot(bar, "bar_in_place")
    _type(bar, "news")
    assert bar.native.page.state()["list_rows"] > 0
    _shot(bar, "bar_in_place_typed")


def test_voiceover_can_name_and_press_what_is_in_it(window, bar, monkeypatch):
    """The box had no name, and pressing a result as VoiceOver does did nothing."""
    if sys.platform != "darwin":
        pytest.skip("VoiceOver's the Mac's")
    import ax_tree
    ax_tree.wake()
    ran = []
    monkeypatch.setattr(bar, "_run_item", lambda item: ran.append(bar.list.row(item)))
    window.open_command_bar("new")
    _type(bar, "news")
    pause(0.4)
    rows = ax_tree.of_page(bar.native.page)
    assert [r[2] for r in rows if r[1] == "AXTextField"] == ["Search or enter an address"]
    names = [r[2] for r in rows if r[1] == "AXButton"]
    assert len(names) > 1 and ax_tree.press(ax_tree.window_of(bar.native.page), names[1])
    assert wait_until(lambda: ran, 2) == [1]

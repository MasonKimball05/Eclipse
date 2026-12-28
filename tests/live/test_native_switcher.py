"""⌃Tab's cards drawn by SwiftUI, over the browser window."""
import os
import subprocess
import time

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPixmap

from live_helpers import at_most, pause, wait_until

SHOTS = os.environ.get("OUT")


@pytest.fixture
def switcher(window, monkeypatch):
    from browser import native, tab_switcher
    from browser.models import Tab
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("needs the native pages built")
    held = [tab_switcher.CONTROL]
    monkeypatch.setattr(tab_switcher.QGuiApplication, "queryKeyboardModifiers", lambda: held[0])
    monkeypatch.setattr(tab_switcher, "REPEAT_MS", 0)
    tabs = []
    for i, (name, color) in enumerate((("News", "#c2410c"), ("Mail", "#1d4ed8"), ("Recipes", "#15803d"))):
        tab = Tab(url=f"https://{name.lower()}.example/", title=name)
        window.store.add_tab(tab)
        picture = QPixmap(640, 900)
        picture.fill(QColor(color))
        if i:
            window.thumbnails[tab.id] = picture
        tabs.append(tab)
    went = []
    monkeypatch.setattr(window, "activate_tab", lambda tab, *a, **k: went.append(tab))
    made = window.tab_switcher
    made.held, made.went, made.mine = held, went, tabs
    yield made
    made.cancel()
    del made.held, made.went, made.mine


def test_holding_control_shows_the_cards_and_letting_go_switches(switcher, window):
    switcher.step(1)
    assert not switcher.isVisible()  # (a quick ⌃Tab never shows them)
    assert wait_until(lambda: switcher.isVisible(), 2)
    cards = switcher.cards
    state = cards.page.state()
    assert [t["title"] for t in state["tabs"]] == [t.label for t in switcher.tabs] and state["shown"]
    assert len(state["frames"]) == len(switcher.tabs) and {t["pictured"] for t in state["tabs"]} == {True, False}
    # Over the window it belongs to, all of it
    frame, inside = cards.page.frame(), window.centralWidget()
    top = inside.mapToGlobal(inside.rect().topLeft())
    assert abs(frame.x() - top.x()) <= 1 and abs(frame.width() - inside.width()) <= 1 and abs(frame.height() - inside.height()) <= 1
    if SHOTS:
        pause(0.5)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(cards.page.window_number()), f"{SHOTS}/switcher.png"], check=False)
    was = switcher.index
    switcher.step(1)
    assert cards.page.state()["index"] == (was + 1) % len(switcher.tabs)
    chosen = switcher.tabs[switcher.index]
    switcher.held[0] = Qt.KeyboardModifier.NoModifier
    assert wait_until(lambda: switcher.went == [chosen], 2)
    assert not switcher.isVisible() and not cards.page.state()["shown"]


def test_a_card_clicked_and_beside_them(switcher, window):
    switcher.step(1)
    assert wait_until(lambda: switcher.isVisible(), 2)
    switcher.cards._act("choose", {"index": 0})
    assert switcher.went == [switcher.tabs[0]] and not switcher.isVisible()
    switcher.step(1)
    assert wait_until(lambda: switcher.isVisible(), 2)
    switcher.cards.page.press("cancel")
    assert not switcher.active and len(switcher.went) == 1


def test_showing_them_is_quick(switcher, window):
    """The first time makes the panel; after that they're only put on screen."""
    took = []
    for _ in range(6):
        switcher.step(1)
        switcher._reveal.stop()
        began = time.perf_counter()
        switcher._show_cards()
        took.append((time.perf_counter() - began) * 1000)
        pause(0.05)
        switcher.cancel()
    print("shown in", [round(t, 1) for t in took], "ms")
    assert at_most(sorted(took[1:])[2], 40), took

"""Moving the window by the empty parts of a page's own top bar, as Arc does."""

import sys

import pytest
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication

from live_helpers import open_page, pause, run_js, wait_until

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="only where the window has no title bar")
EMPTY = (700, 28)  # (the top bar, past everything in it)


@pytest.fixture
def moves(window, monkeypatch):
    from browser import page_drag
    moved = []
    monkeypatch.setattr(page_drag, "move_window", moved.append)  # (never really: the mouse is yours)
    return moved


def send(view, kind, at, down=True, modifiers=Qt.KeyboardModifier.NoModifier):
    target, at = view.focusProxy(), QPointF(*at)
    button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
    held = Qt.MouseButton.LeftButton if down else Qt.MouseButton.NoButton
    QApplication.sendEvent(target, QMouseEvent(kind, at, target.mapToGlobal(at), button, held, modifiers))


def drag(view, at, by=60, wait=0.25, **keys):
    """Press, wait for the page to say, drag a few steps and let go."""
    send(view, QEvent.Type.MouseButtonPress, at, **keys)
    pause(wait)
    for step in range(1, 7):
        send(view, QEvent.Type.MouseMove, (at[0] + by * step / 6, at[1] + step), **keys)
        pause(0.02)
    send(view, QEvent.Type.MouseButtonRelease, (at[0] + by, at[1] + 6), down=False, **keys)
    pause(0.1)


def test_the_empty_part_of_a_pages_top_bar_moves_the_window(window, site, moves):
    view = open_page(window, f"{site}/topbar.html").view
    pause(0.3)
    run_js(view, "heard.length = 0", world=0)
    drag(view, EMPTY)
    assert moves == [window]
    heard = run_js(view, "heard", world=0)
    assert "click" not in heard and heard.count("mousedown") == 1, heard
    assert run_js(view, "getSelection().toString()", world=0) == ""


@pytest.mark.parametrize("what, at", [("a link", (30, 22)), ("a field", (150, 25)), ("text", (255, 22)),
                                      ("a hand cursor", (480, 25)), ("a press the page took", (540, 25)),
                                      ("something to focus", (600, 25)), ("below the bar", (700, 90))])
def test_whats_in_the_top_bar_still_works(window, site, moves, what, at):
    view = open_page(window, f"{site}/topbar.html").view
    pause(0.3)
    drag(view, at)
    assert not moves, what


def test_a_click_on_the_top_bar_is_still_the_pages(window, site, moves):
    view = open_page(window, f"{site}/topbar.html").view
    pause(0.3)
    run_js(view, "heard.length = 0", world=0)
    send(view, QEvent.Type.MouseButtonPress, EMPTY)
    pause(0.1)
    send(view, QEvent.Type.MouseMove, (EMPTY[0] + 1, EMPTY[1]))  # (a hand's never quite still)
    send(view, QEvent.Type.MouseButtonRelease, (EMPTY[0] + 1, EMPTY[1]), down=False)
    assert wait_until(lambda: "click" in run_js(view, "heard", world=0), 3)
    assert not moves


def test_text_in_the_top_bar_can_be_selected(window, site, moves):
    view = open_page(window, f"{site}/topbar.html").view
    pause(0.3)
    drag(view, (242, 22), by=80)
    assert run_js(view, "getSelection().toString().trim()", world=0) == "Words" and not moves


def test_it_can_be_turned_off_and_waits_for_no_page(window, site, moves):
    view = open_page(window, f"{site}/topbar.html").view
    pause(0.3)
    window.store.settings["page_drag"] = False
    drag(view, EMPTY)
    assert not moves
    window.store.settings["page_drag"] = True
    drag(view, EMPTY, modifiers=Qt.KeyboardModifier.ShiftModifier)
    assert not moves
    # A page that doesn't say (its script stuck, say): the drag is its own
    answer, view.page().drag_answer = view.page().drag_answer, None
    drag(view, EMPTY)
    assert not moves
    view.page().drag_answer = answer
    drag(view, EMPTY)
    assert moves == [window]


def test_a_zoomed_page_too(window, site, moves):
    view = open_page(window, f"{site}/topbar.html").view
    view.setZoomFactor(1.5)
    pause(0.3)
    drag(view, (1000 if view.width() > 1050 else view.width() - 60, 28))
    drag(view, (45, 33))  # (the link, at this zoom)
    assert moves == [window]


def test_a_private_windows_pages_move_it(window, site, moves):
    from browser.webview import WebView
    private = window.private.new_window(f"{site}/topbar.html")
    view = private.findChild(WebView)
    assert wait_until(lambda: view.title() == "Top bar", 10)
    pause(0.3)
    assert view.page().profile().isOffTheRecord()
    at = (view.width() - 60, 28)
    drag(view, at, by=20)
    assert moves == [private]
    private.close()

"""What pointing at something says: the page Back goes to, a name cut short, what a citation stands for."""

import os

from PyQt6.QtCore import QEvent, QPoint
from PyQt6.QtGui import QHelpEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QToolTip

from browser import shortcuts
from live_helpers import open_page, pause, wait_until
from test_constellation_draft import paper, page_of  # noqa: F401
from test_constellation_live import feature  # noqa: F401


def test_back_and_forward_name_the_page(window, site):
    tab = open_page(window, f"{site}/links.html")
    first = tab.view.title()
    back, forward = window.sidebar.back_btn, window.sidebar.forward_btn
    assert "to" not in shortcuts.tip_of(forward)
    tab.view.setUrl(type(tab.view.url())(f"{site}/article.html"))
    assert wait_until(lambda: back.isEnabled() and tab.view.url().toString().endswith("article.html") and first in shortcuts.tip_of(back), 8), shortcuts.tip_of(back)
    window.go_back()
    assert wait_until(lambda: forward.isEnabled() and "Forward to" in shortcuts.tip_of(forward), 8), shortcuts.tip_of(forward)


def test_a_changed_shortcut_is_in_the_tooltip(window):
    settings, button = window.store.settings, window.sidebar.reload_btn
    key = next(k for k, _m, name, _a in shortcuts.menu_items(window.menuBar()) if name.startswith("Reload"))
    settings[shortcuts.SETTING] = {key: "Ctrl+Alt+Shift+R"}
    try:
        window.apply_shortcuts()
        assert shortcuts.native("Ctrl+Alt+Shift+R") in shortcuts.tip_of(button)
    finally:
        settings[shortcuts.SETTING] = {}
        window.apply_shortcuts()
    assert shortcuts.for_here("(⌘R)") in shortcuts.tip_of(button)


def test_a_name_cut_short_is_whole_in_its_tooltip(window, qtbot=None):
    from browser.sidebar_common import ElidedLabel
    label = ElidedLabel("Organic Chemistry Laboratory and Lecture Notes")
    label.resize(120, 20)
    label._refresh()
    assert "…" in label.text() and "Lecture Notes" in label.toolTip()
    label.resize(900, 20)
    label._refresh()
    assert "…" not in label.text() and not label.toolTip()
    label.setToolTip("Its own")
    label.resize(120, 20)
    label._refresh()
    assert label.toolTip() == "Its own"


def test_a_citation_says_what_it_is(window, feature, paper, monkeypatch):  # noqa: F811
    one, burke, _hare, _quote = paper
    one["style"] = "ama"
    page = page_of(window, feature, one, "draft")
    editor = page.writing.editor
    QTest.keyClicks(editor, "So it is.")
    page.writing.put(burke)
    pause(0.3)
    from browser.draft_page import MARK
    at = editor.toPlainText().find(MARK)
    cursor = editor.textCursor()
    cursor.setPosition(at)
    spot = editor.cursorRect(cursor)
    said = []
    monkeypatch.setattr(QToolTip, "showText", lambda _at, text, *rest: said.append(text))
    for where in (QPoint(spot.left() + 3, spot.center().y()), QPoint(spot.left() - 40, spot.center().y())):
        QApplication.sendEvent(editor.viewport(), QHelpEvent(QEvent.Type.ToolTip, where, editor.viewport().mapToGlobal(where)))
    assert "Language as Symbolic Action" in said[0] and "page number" in said[0] and said[1] == ""

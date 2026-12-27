# Tooltips with the shortcuts you've set, and the ones worked out as they're shown (browser/shortcuts.py).

import pytest

from browser import library, shortcuts


@pytest.fixture
def yours():
    shortcuts._yours.clear()
    yield shortcuts._yours
    shortcuts._yours.clear()


def test_a_tooltip_has_the_shortcut_you_gave_it(yours):
    assert shortcuts.with_yours("Reload (⌘R)") == "Reload (⌘R)"
    yours.update({"⌘R": "⌥⌘R", "⌘[": ""})
    assert shortcuts.with_yours("Reload (⌘R)") == "Reload (⌥⌘R)"
    assert shortcuts.with_yours("Back (⌘[)") == "Back"  # (taken away)
    assert shortcuts.with_yours("Forward (⌘])\nMore (or less)") == "Forward (⌘])\nMore (or less)"


def test_the_menus_say_which_are_yours(qapp, yours):
    from PyQt6.QtWidgets import QMainWindow
    from PyQt6.QtGui import QKeySequence
    window = QMainWindow()
    menu = window.menuBar().addMenu("View")
    menu.addAction("Reload").setShortcut(QKeySequence("Ctrl+R"))
    was = shortcuts.native("Ctrl+R")
    shortcuts.apply(window.menuBar(), {"View › Reload": "Ctrl+Alt+R"})
    assert shortcuts.with_yours(f"Reload ({was})") == f"Reload ({shortcuts.native('Ctrl+Alt+R')})"
    shortcuts.apply(window.menuBar(), {})
    assert shortcuts.with_yours(f"Reload ({was})") == f"Reload ({was})"


def test_a_window_with_its_own_keys_keeps_them(qapp, yours):
    from PyQt6.QtWidgets import QPushButton
    yours["⌘R"] = "⌥⌘R"
    if shortcuts.for_here("⌘R") != "⌘R":
        yours[shortcuts.for_here("⌘R")] = "X"
    button = QPushButton()
    button.setToolTip("Reload (⌘R)")
    assert shortcuts.tip_of(button) != shortcuts.for_here("Reload (⌘R)")
    button.own_keys = True
    assert shortcuts.tip_of(button) == shortcuts.for_here("Reload (⌘R)")
    button.tip_now = lambda: "Back to Somewhere"
    assert shortcuts.tip_of(button) == "Back to Somewhere"
    button.tip_now = lambda: ""
    assert shortcuts.tip_of(button) == shortcuts.for_here("Reload (⌘R)")


def test_a_library_rows_tooltip_has_all_of_it():
    import datetime
    at = datetime.datetime(2026, 12, 26, 15, 14).timestamp()
    said = library.about({"title": "A page", "url": "https://example.com/a", "ts": at}).split("\n")
    assert said == ["A page", "https://example.com/a", "Saturday, December 26, 2026 at 3:14 PM"]
    assert library.about({"title": "A note", "url": "note:1", "ts": 0}) == "A note"


def test_a_closed_folder_names_whats_in_it():
    from browser.models import Folder, Tab
    from browser.sidebar_common import folder_tip
    folder = Folder(name="Cooking", children=[Tab(url=f"https://example.com/{n}", title=f"Page {n}") for n in range(8)])
    folder.expanded = False
    said = folder_tip(folder).split("\n")
    assert said[0] == "8 tabs:" and said[1] == "Page 0" and said[-1] == "and 2 more"
    folder.children = folder.children[:1]
    assert folder_tip(folder) == "1 tab:\nPage 0"
    folder.expanded = True
    assert folder_tip(folder) == ""


def test_a_gray_button_says_why(qapp):
    from PyQt6.QtWidgets import QPushButton
    from browser.sidebar_common import allow
    button = QPushButton("Export…")
    allow(button, False, "Nothing to export")
    assert not button.isEnabled() and button.toolTip() == "Nothing to export"
    button.setToolTip("Saves them all to a file")  # (given its own afterward)
    allow(button, False, "Nothing to export")
    assert button.toolTip() == "Nothing to export"
    allow(button, True, "Nothing to export")
    assert button.isEnabled() and button.toolTip() == "Saves them all to a file"

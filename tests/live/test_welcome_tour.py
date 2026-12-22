"""The welcome's tour: the first launch's screens, and what macOS asks before websites can use the camera and such."""

import pytest
from PyQt6.QtCore import QCoreApplication, QEvent, Qt
from PyQt6.QtTest import QTest

from live_helpers import wait_until

FOUND = [{"name": "Chrome", "what": "Bookmarks and history", "kind": "chromium", "passwords": True}]


@pytest.fixture
def asked(monkeypatch):
    """macOS's side, stood in for: nothing here may put up a real question."""
    from browser import mac_permissions, welcome
    now = {"camera": "not asked", "microphone": "denied", "location": "allowed", "screen": "not asked"}
    calls = []
    monkeypatch.setattr(mac_permissions, "available", lambda: True)
    monkeypatch.setattr(mac_permissions, "can_ask", lambda: True)
    monkeypatch.setattr(mac_permissions, "status", now.get)
    monkeypatch.setattr(mac_permissions, "ask", lambda kind, done: calls.append(("ask", kind, done)))
    monkeypatch.setattr(mac_permissions, "open_settings", lambda kind: calls.append(("settings", kind)))
    monkeypatch.setattr(welcome, "sources", lambda window: [dict(s) for s in FOUND])
    return now, calls


def test_the_tour_goes_through_every_page_and_back(window, asked):
    from browser.welcome import Welcome
    page = Welcome(window, tour=True)
    page.show()
    assert page.steps == ["hello", "import", "yours", "permissions", "sidebar", "spaces", "command", "more"]
    assert page.step == "hello" and not page.back.isEnabled() and page.go.text() == "Get Started"
    sizes = set()
    for step in page.steps[:-1]:
        assert page.step == step
        wait_until(lambda: False, 0.05)
        page.grab()
        sizes.add((page.width(), page.height()))
        (page.skip if step == "import" else page.go).click()
    assert page.go.text() == "Start Browsing" and len(sizes) == 1, sizes
    page.back.click()
    assert page.step == "command" and page.go.text() == "Continue"
    QTest.keyClick(page, Qt.Key.Key_Return)
    assert page.step == "more"
    assert not asked[1], "asked macOS something without a click"
    page.go.click()
    assert not page.isVisible()


def test_importing_from_the_menu_isnt_the_whole_tour(window, asked):
    from browser.welcome import Welcome
    page = Welcome(window)
    assert page.steps == ["import"] and page.importing.stage == "pick" and not page.dots
    page.close()


def test_the_tour_is_in_the_help_menu_and_importing_goes_to_its_page(window, asked):
    from browser import shortcuts
    welcome = window.feature("welcome")
    action = next(a for _k, menu, name, a in shortcuts.menu_items(window.menuBar())
                  if (menu, name) == ("Help", "Welcome Tour"))
    action.trigger()
    page = welcome.welcome
    assert page.step == "hello"
    welcome.show()  # (File → Import from Another Browser…, with the tour open)
    assert welcome.welcome is page and page.step == "import"
    page.close()


def test_each_permission_is_asked_for_or_sent_to_system_settings(window, asked):
    from browser.welcome import Welcome
    now, calls = asked
    page = Welcome(window, tour=True)
    page.show()
    page.go_to("permissions")
    said = {kind: (state.text(), "" if button.isHidden() else button.text())
            for kind, (state, button) in page.permission_rows.items()}
    assert said == {"camera": ("", "Allow…"), "microphone": ("Not allowed", "Open Settings…"),
                    "location": ("✓ Allowed", ""), "screen": ("", "Allow…")}
    for kind in ("camera", "microphone", "screen"):
        page.permission_rows[kind][1].click()
    assert [c[:2] for c in calls] == [("ask", "camera"), ("settings", "microphone"), ("ask", "screen")]
    now["camera"] = "allowed"
    calls[0][2]()
    assert page.permission_rows["camera"][0].text() == "✓ Allowed"
    calls[2][2]()  # (the screen's answer is given in System Settings: that's where its button goes now)
    page.permission_rows["screen"][1].click()
    assert calls[-1] == ("settings", "screen")
    now["microphone"] = "allowed"  # (changed there, with the welcome still up)
    assert wait_until(lambda: page.permission_rows["microphone"][1].isHidden(), 3)
    # Closed with a question still up: the answer comes to nothing, quietly
    page.close()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    calls[0][2]()


def test_moving_on_while_a_browsers_key_is_asked_for_leaves_you_where_you_are(window, asked, monkeypatch):
    import threading
    from browser import browser_import, password_store
    from browser.welcome import Welcome
    allowed, said = threading.Event(), []
    monkeypatch.setattr(browser_import, "read_chromium", lambda name: browser_import.BrowserImport(name))
    monkeypatch.setattr(password_store, "browser_secret", lambda name: allowed.wait(5) and None)
    monkeypatch.setattr(window, "toast", lambda text, *a, **k: said.append(text))
    page = Welcome(window, tour=True)
    page.show()
    page.go_to("import")
    page.importing.tiles[0].click()
    page.go.click()
    assert page.step == "import" and not page.go.isEnabled()
    page.skip.click()
    page.go.click()
    assert page.step == "permissions" and page.go.isEnabled()
    allowed.set()
    assert wait_until(lambda: page.importing.stage == "done", 5)
    assert page.step == "permissions" and "Passwords: not brought over" in said[0]
    page.close()


def test_the_tours_shortcuts_are_the_ones_you_set(window):
    from PyQt6.QtGui import QKeySequence
    from browser import shortcuts
    from browser.welcome import keys_of
    action = next(a for _k, menu, name, a in shortcuts.menu_items(window.menuBar())
                  if (menu, name) == ("View", "Reader View"))
    assert keys_of(window, "View", "Reader View") == shortcuts.native("Ctrl+Alt+R")
    action.setShortcut(QKeySequence("Ctrl+Alt+Y"))
    assert keys_of(window, "View", "Reader View") == shortcuts.native("Ctrl+Alt+Y")
    for menu, name in (("Tabs", "Pin / Unpin Tab"), ("Spaces", "Next Space"), ("File", "New Tab"),
                       ("File", "Open Location…"), ("Tabs", "Split View…"), ("File", "New Private Window"),
                       ("File", "Reopen Closed Tab"), ("View", "Keyboard Shortcuts")):
        assert keys_of(window, menu, name), (menu, name)


def test_every_command_in_the_command_bar_can_be_drawn(window):
    """"Reader View" named an icon there isn't: typing it in ⌘T raised, and found nothing."""
    import qtawesome as qta
    for command in window.commands():
        assert not qta.icon(command[1]).isNull(), command[0]


def test_safaris_bookmarks_are_picked_by_choosing_its_file(window, asked, monkeypatch):
    from browser import import_screen, welcome
    monkeypatch.setattr(welcome, "sources", lambda window: [
        {"name": "Safari", "what": "Bookmarks", "kind": "safari-file", "passwords": False}])
    page = welcome.Welcome(window)
    screen = page.importing
    screen.tiles[0].click()
    assert not screen.things.isChecked() and screen.passwords is None and not page.go.isEnabled()
    chosen = [""]
    monkeypatch.setattr(import_screen.QFileDialog, "getOpenFileName", lambda *a: (chosen[0], ""))
    screen.things.click()  # (the file picker, canceled: nothing's picked)
    assert not screen.things.isChecked() and not page.go.isEnabled()
    chosen[0] = "/tmp/Safari Bookmarks.html"
    screen.things.click()
    assert screen.things.isChecked() and screen.things.text() == "Safari Bookmarks.html" and page.go.isEnabled()
    page.close()


def test_many_browsers_scroll_rather_than_squeeze(window, asked, monkeypatch):
    from browser import import_screen, welcome
    monkeypatch.setattr(welcome, "sources", lambda window: [
        {**FOUND[0], "name": name} for name in ("Chrome", "Brave", "Edge", "Vivaldi", "Chromium", "Zen", "Another")])
    page = welcome.Welcome(window, tour=True)
    page.show()
    page.go_to("import")
    wait_until(lambda: False, 0.2)
    assert page.height() == 540 and page.importing.scroll.verticalScrollBar().maximum() > 0
    assert {tile.height() for tile in page.importing.tiles} == {import_screen.TILE}
    page.close()


def test_settings_opens_the_browser_picker_and_another_can_follow(window, asked, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QLabel, QPushButton
    from browser import import_screen, welcome
    exported = tmp_path / "bookmarks.html"
    exported.write_text('<DL><DT><A HREF="https://picked.example/">Picked</A></DL>')
    monkeypatch.setattr(welcome, "sources", lambda window: [
        dict(FOUND[0]), {"name": "Another Browser", "what": "From a bookmarks file", "kind": "file", "passwords": False}])
    monkeypatch.setattr(import_screen.QFileDialog, "getOpenFileName", lambda *a: (str(exported), ""))
    window.open_settings("general")
    next(b for b in window._settings.findChildren(QPushButton) if b.text() == "Import…").click()
    page = window.feature("welcome").welcome
    screen, height = page.importing, page.height()
    assert page.steps == ["import"] and screen.stage == "pick" and page.go.isHidden() and page.back.isHidden()
    QTest.keyClick(screen.tiles[1], Qt.Key.Key_Return)
    assert screen.stage == "choose" and page.back.isVisible()
    page.back.click()
    assert screen.stage == "pick" and screen.pages.currentIndex() == 0
    screen.tiles[1].click()
    screen.things.click()
    page.go.click()
    assert wait_until(lambda: screen.stage == "done", 5)
    assert [l.text() for l in screen.findChildren(QLabel, "ImportResult")] == ["1 bookmark"]
    space = window.store.space("import-imported-bookmarks")
    assert space.pinned[0].url == "https://picked.example/" and space.pinned[0].thread() is window.thread()
    wait_until(lambda: False, 0.1)
    assert page.go.text() == "Done" and page.height() == height
    screen.another.click()
    assert screen.stage == "pick"
    page.close()
    window._settings.close()

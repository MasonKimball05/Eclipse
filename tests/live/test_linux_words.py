# On a real Linux desktop: no page of Settings, menu or window of Eclipse's speaks of a Mac or its keys.

import re
import sys

import pytest
from PyQt6.QtWidgets import QApplication, QComboBox, QWidget

from live_helpers import pause

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux's own words")

MAC = re.compile(r"macOS|\bMacs?\b|Finder|Keychain|Touch ID|System Settings|Spotlight|iCloud|\bDock\b|[⌘⌥⌃⇧]|Handoff|Safari|"
                 r"Launchpad|brew ")


def words(top):
    from browser.shortcuts import for_here
    for w in [top, *top.findChildren(QWidget)]:
        if w is not top and not w.isVisibleTo(top):
            continue
        for name in ("text", "placeholderText", "title", "toPlainText"):
            said = getattr(w, name, None)
            try:
                said = said() if callable(said) else ""
            except TypeError:
                continue
            if isinstance(said, str):
                yield said
        if isinstance(w, QComboBox):
            yield from (w.itemText(i) for i in range(w.count()))
        yield for_here(w.toolTip())  # (as NativeTooltips shows it)


def wrong(top):
    return sorted({said[:160] for said in words(top) if MAC.search(said)})


def test_settings(window):
    window.open_settings()
    settings, found = window._settings, {}
    for key, _icon, _title in settings.page_list:
        settings.open(key)
        pause(0.02)
        if wrong(settings):
            found[key] = wrong(settings)
    settings.close()
    assert not found


def test_menus(window):
    found = []

    def walk(menu, path):
        for action in menu.actions():
            if MAC.search(action.text()):
                found.append(f"{path} › {action.text()}")
            if action.menu() is not None:
                walk(action.menu(), f"{path} › {action.text()}")
    for top in window.menuBar().actions():
        walk(top.menu(), top.text())
    assert not found


def test_commands(window):
    assert not [c[0] for c in window.commands() if re.search(MAC.pattern + r"|AirDrop|Messages|Low Power", c[0])]


def test_an_email_carries_the_link_whole(window, monkeypatch):
    from browser import window_page_actions
    opened = []
    monkeypatch.setattr(window_page_actions.QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    window.share_menu("https://example.com/a?b=1&c=2", "Tea & cake").actions()[1].trigger()
    said = bytes(opened[0].toEncoded()).decode()
    assert said == "mailto:?subject=Tea%20%26%20cake&body=https%3A%2F%2Fexample.com%2Fa%3Fb%3D1%26c%3D2"


@pytest.mark.parametrize("name", ["feedback", "tour", "library", "whats new", "moons"])
def test_windows(window, name):
    before = set(QApplication.topLevelWidgets())
    {"feedback": window.send_feedback, "tour": lambda: window.feature("welcome").show(tour=True),
     "library": window.open_library, "whats new": window.show_whats_new,
     "moons": window.feature("moons").open_panel}[name]()
    pause(0.3)
    new = [w for w in QApplication.topLevelWidgets() if w not in before and w.isVisible() and w.width() > 100]
    assert new
    try:
        if name != "whats new":  # (what's new on every system, a Mac's among it)
            assert not wrong(new[0])
        # (in the middle of the browser window, not the screen's corner)
        assert (new[0].geometry().center() - window.geometry().center()).manhattanLength() < 60
    finally:
        for w in new:
            w.close()


def test_a_file_that_can_run_things_is_asked_about_in_its_own_words(window, monkeypatch):
    from types import SimpleNamespace
    from PyQt6.QtCore import QUrl
    from browser import window_downloads
    asked = []
    monkeypatch.setattr(window_downloads.prompts, "confirm_now", lambda *a, **k: asked.append(a[2]) or False)
    monkeypatch.setattr(window_downloads, "downloads_risky", lambda name: True)
    download = SimpleNamespace(page=lambda: None, downloadFileName=lambda: "setup.sh",
                               url=lambda: QUrl("https://example.com/setup.sh"))
    assert not window._download_allowed(download)
    assert "can run programs on your computer." in asked[0] and not MAC.search(asked[0])

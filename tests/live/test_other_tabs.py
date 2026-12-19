# Tabs from your other computers, in the real window, with a folder standing in for iCloud Drive.

import json
import os
import subprocess
import time

import pytest
from PyQt6.QtWidgets import QCheckBox
from live_helpers import open_page, pause


@pytest.fixture
def cloud(window, tmp_path, monkeypatch):
    monkeypatch.setenv("ECLIPSE_SYNC_DIR", str(tmp_path / "iCloud"))
    from browser import handoff, sync
    monkeypatch.setattr(handoff, "offerable", lambda url: url.startswith("http"))  # (the test site's on localhost)
    folder = tmp_path / "iCloud" / sync.FOLDER / "Today"
    folder.mkdir(parents=True)
    (folder / "mac2.json").write_text(json.dumps({
        "format": "eclipse-today", "version": 1, "device": "mac2", "name": "Studio Mac", "written": time.time(),
        "tabs": [{"url": "https://sourdough.example/starter", "title": "Feeding a starter", "space": "Home",
                  "active": time.time() - 300},
                 {"url": "javascript:alert(1)", "title": "Bad"}]}))
    yield folder
    for name in ("sync", "other_tabs"):
        window.store.settings[name] = False
    window.feature("sync").sync.refresh_setting()
    window.feature("other_tabs").setting_changed()


def _on(window):
    window.store.settings.update(sync=True, other_tabs=True)
    window.feature("other_tabs").setting_changed()
    return window.feature("other_tabs")


def test_sync_alone_never_sends_todays_tabs(window, site, cloud):
    open_page(window, f"{site}/index.html")
    window.store.settings["sync"] = True
    feature = window.feature("other_tabs")
    feature.setting_changed()
    feature.run()
    window.feature("sync").sync.run()
    assert [p.name for p in cloud.iterdir()] == ["mac2.json"] and feature.latest() == []
    assert "index.html" not in "".join(p.read_text() for p in cloud.parent.glob("*.json"))
    window.open_library()
    assert "computers" not in [k for k, _, _ in window._library.sections]


def test_tabs_go_up_and_the_others_are_listed(window, site, cloud):
    tab = open_page(window, f"{site}/index.html")
    feature = _on(window)
    own = cloud / f"{window.feature('sync').sync.state['device']}.json"
    sent = json.loads(own.read_text())
    assert tab.url in [t["url"] for t in sent["tabs"]]
    own.write_text("{}")
    feature.run()
    assert own.read_text() == "{}", "written again with nothing changed"
    open_page(window, f"{site}/article.html")
    feature.run()
    assert any(t["url"].endswith("article.html") for t in json.loads(own.read_text())["tabs"])

    before = [t.url for t in window.store.all_tabs()]
    bar = window.command_bar
    results = feature.command_results(bar, "feeding starter", set())
    assert [(r.title, r.badge) for r in results] == [("Feeding a starter", "On Studio Mac")]
    assert feature.command_results(bar, "feeding", {"https://sourdough.example/starter"}) == []
    window.open_library("computers")
    library = window._library
    assert [e["title"] for e in library.matching("")] == ["Feeding a starter"]
    assert library.grouped() and not library.removable()
    assert [t.url for t in window.store.all_tabs()] == before, "listing them brought them in"
    opened = []
    window.open_url, kept = opened.append, window.open_url
    try:
        library.open_entry(library.matching("")[0])
    finally:
        window.open_url = kept
    assert opened == ["https://sourdough.example/starter"]

    window.store.settings["other_tabs"] = False
    feature.setting_changed()
    assert not own.exists() and (cloud / "mac2.json").exists() and feature.latest() == []


def test_the_native_library_groups_them_by_computer(window, cloud, monkeypatch):
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    from browser import native
    if not native.available():
        pytest.skip("the native pages aren't built")
    _on(window)
    window.open_library("computers")
    library = window._library
    state = library.page.state()
    assert [(e["title"], e["day"], e["fixed"]) for e in state["entries"]] == [("Feeding a starter", "Studio Mac", True)]
    assert state["grouped"] is True
    shots = os.environ.get("NATIVE_SHOTS")
    if shots:
        pause(0.8)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(library.page.window_number()), f"{shots}/others.png"])
    library.close()


def test_native_settings_turns_it_on(window, cloud, monkeypatch):
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    from browser import native
    if not native.available():
        pytest.skip("the native pages aren't built")
    assert not window.store.settings.get("other_tabs")
    window.store.settings["sync"] = True
    kept, window._settings = window._settings, None
    window.open_settings("general")
    settings = window._settings
    try:
        def walk(node):
            if isinstance(node, dict):
                yield node
            for child in node.values() if isinstance(node, dict) else node if isinstance(node, list) else []:
                yield from walk(child)
        state = settings.page.state()
        rows = [n for n in walk(state) if "List your tabs on your other computers" in n.values()]
        assert rows, "the switch isn't in Settings"
        box = next(b for b in settings.qt.findChildren(QCheckBox) if b is settings._widgets.get(
            next((n["id"] for n in walk(rows[0]) if n.get("id") in settings._widgets
                  and isinstance(settings._widgets[n["id"]], QCheckBox)), None)))
        settings._act("toggle", {"id": settings._id(box), "value": True})
        own = cloud / f"{window.feature('sync').sync.state['device']}.json"
        assert window.store.settings["other_tabs"] is True and own.exists()
        settings._act("toggle", {"id": settings._id(box), "value": False})
        assert not own.exists()
    finally:
        settings.close()
        window._settings = kept

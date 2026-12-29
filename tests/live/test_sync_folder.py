"""Sync through a folder of your own: chosen in Settings, and asked whether it's the first there."""
import json
import os
import sys
import time

import pytest

from browser import prompts, sync


@pytest.fixture
def settings(window, tmp_path, monkeypatch):
    from browser.settings import SettingsWindow
    monkeypatch.delenv("ECLIPSE_SYNC_DIR", raising=False)
    monkeypatch.setattr(sync, "icloud", lambda: None)  # (never this computer's own)
    monkeypatch.setattr(sync, "_chosen", None)
    engine, was = window.feature("sync").sync, dict(window.store.settings)
    state = dict(engine.state)
    engine.state = sync.new_state()
    shown = SettingsWindow(window)
    yield shown
    window.store.settings.update(sync=False, sync_dir=was.get("sync_dir"))
    engine.refresh_setting()
    engine.state = state
    shown.deleteLater()


def test_a_folder_is_chosen_and_sync_starts_there(window, settings, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QFileDialog
    asked, told = [], []
    monkeypatch.setattr(prompts, "choose", lambda _p, _t, text, buttons, then, **_: asked.append((text, buttons, then)))
    monkeypatch.setattr(prompts, "tell", lambda _p, _t, text, **_: told.append(text))
    engine = window.feature("sync").sync
    settings.sync_box.setChecked(True)
    assert told and "choose a folder" in told[0].lower() and not settings.sync_box.isChecked()
    # Chosen, by the folder Sync makes in it: the one that's in is meant
    (tmp_path / "Shared" / sync.FOLDER).mkdir(parents=True)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_a: str(tmp_path / "Shared" / sync.FOLDER))
    settings.sync_place.setCurrentIndex(settings.sync_place.findData("choose"))
    assert window.store.settings["sync_dir"] == str(tmp_path / "Shared") and settings.sync_place.currentText() == "Shared"
    # Nothing there yet: nothing's sent till you've said it's the first
    settings.sync_box.setChecked(True)
    assert asked[-1][1] == ["Start Here"] and not engine.on() and not settings.sync_box.isChecked()
    asked[-1][2](0)
    assert engine.on() and settings.sync_box.isChecked()
    engine.run()
    assert (tmp_path / "Shared" / sync.FOLDER / f"{engine.state['device']}.json").exists()
    # Another folder, where another computer already is: asked whose, before anything's sent there
    there = tmp_path / "Other" / sync.FOLDER
    there.mkdir(parents=True)
    (there / "mac2.json").write_text(json.dumps({"format": "eclipse-sync", "device": "mac2", "name": "Studio", "written": time.time(), "deleted": {}, "items": {
        "space:theirs": {"modified": 100, "data": {"name": "Their Work", "color": "#aa3366", "icon": "", "theme": {}, "pinned": []}}}}))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_a: str(tmp_path / "Other"))
    settings.sync_place.setCurrentIndex(settings.sync_place.findData("choose"))
    assert "Studio already syncs" in asked[-1][0] and not engine.on() and len(list(there.iterdir())) == 1
    # Gone from here: it says so, and isn't quietly somewhere else
    window.store.settings["sync"] = True
    (tmp_path / "Other").rename(tmp_path / "Gone")
    assert "isn't here now" in settings._sync_text() and not engine.on()


@pytest.mark.skipif(sys.platform == "win32", reason="no such row on Windows")
def test_carrying_it_to_another_computer_is_tried_before_its_kept(window, settings, tmp_path, monkeypatch):
    from browser import sync_carry
    from browser.refused import Refused
    from live_helpers import wait_until
    told, there, carrier = [], {"up": False}, window.feature("sync").sync.carrier

    def ask(host, *_a):
        if not there["up"]:
            raise Refused(f"Couldn't reach {host}")
        return {"has": {}, "gave": {}}
    monkeypatch.setattr(sync_carry, "ask", ask)
    monkeypatch.setattr(prompts, "ask_text", lambda _p, _t, _l, then, **_: then("ssh box"))
    monkeypatch.setattr(prompts, "tell", lambda _p, _t, text, **_: told.append(text))
    settings.carry_button.click()
    assert wait_until(lambda: told, 5) and told.pop() == "Couldn't reach box." and not carrier.host
    there["up"] = True
    settings.carry_button.click()
    assert wait_until(lambda: told, 5) and "box is ready" in told.pop() and carrier.host == "box"
    assert settings.carry_button.text() == "Stop" and settings.carry_status.text() == "To box, once Sync is on."
    # Sync on: what's here goes, and Settings says when
    carried = []
    monkeypatch.setattr(sync_carry, "carry", lambda host, folder, seen: carried.append((host, folder)) or {"a.json": [1, 2]})
    engine = window.feature("sync").sync
    (tmp_path / "Shared").mkdir()
    engine.move(str(tmp_path / "Shared"))
    assert carrier.host == "box"  # (still, through another folder)
    window.store.settings["sync"] = True
    carrier.run()
    assert wait_until(lambda: carrier.last, 5) and carried == [("box", tmp_path / "Shared" / sync.FOLDER)]
    assert carrier.words().startswith("Carried to box at") and engine.state["carry"]["seen"] == {"a.json": [1, 2]}
    settings.carry_button.click()
    assert not carrier.host and settings.carry_button.text() == "Set Up…" and "carry" not in engine.state


def test_a_folder_chosen_with_sync_off_is_kept_with_nothing_of_the_old_ones(window, settings, tmp_path):
    from browser import storage
    engine = window.feature("sync").sync
    engine.state.update(known={"space:old": "x"}, deleted={"space:gone": 1})
    device, kept = engine.state["device"], storage.read_json(engine._state_path())
    try:
        window.store.schedule_save()  # (something else unsaved, too)
        engine.move(str(tmp_path))
        there = storage.read_json(engine._state_path())
        assert there["device"] == device and not there["known"] and not there["deleted"] and "claims" not in there
        again = sync.Sync(window)
        assert not again.state["known"] and not again.state["deleted"] and again.state["device"] == device
        again.deleteLater()
    finally:
        if kept:
            storage.write_json(engine._state_path(), kept)


@pytest.mark.skipif(sys.platform != "darwin", reason="the Mac's own Settings")
def test_the_macs_own_settings_show_it(window, tmp_path, monkeypatch):
    import ax_tree
    from PyQt6.QtWidgets import QFileDialog
    from browser import native, sync_carry
    from live_helpers import pause, wait_until
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("needs the native pages built")
    ax_tree.wake()
    monkeypatch.setattr(window, "_settings", None)
    monkeypatch.delenv("ECLIPSE_SYNC_DIR", raising=False)
    monkeypatch.setattr(sync, "icloud", lambda: None)
    monkeypatch.setattr(sync, "_chosen", None)
    monkeypatch.setattr(sync_carry, "ask", lambda _host, *_a: {"has": {}, "gave": {}})
    monkeypatch.setattr(prompts, "ask_text", lambda _p, _t, _l, then, **_: then("box"))
    monkeypatch.setattr(prompts, "tell", lambda *_a, **_k: None)
    engine, was = window.feature("sync").sync, window.store.settings.get("sync_dir")
    state = dict(engine.state)
    window.open_settings("general")
    shown = window._settings
    assert wait_until(lambda: shown.page is not None and shown.page.is_open(), 3)

    def said():
        shown.refresh()  # (it looks by itself only while Eclipse is the app in front)
        return " | ".join(str(part) for row in ax_tree.of_page(shown.page) for part in row)
    try:
        assert wait_until(lambda: "Carry it to another computer" in said(), 3)
        (tmp_path / "Shared").mkdir()
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_a: str(tmp_path / "Shared"))
        shown.qt.sync_place.setCurrentIndex(shown.qt.sync_place.findData("choose"))
        assert wait_until(lambda: "Shared" in said(), 3)
        shown.qt.carry_button.click()
        assert wait_until(lambda: "To box, once Sync is on." in said() and "Stop" in said(), 5), said()[-1500:]
        pause(0.2)
        if os.environ.get("OUT"):  # (to look at)
            from test_native_small_pages import _shot
            _shot(shown.page, "carry")
        shown.qt.carry_button.click()
        assert wait_until(lambda: "To box" not in said(), 3)
    finally:
        shown.page.close()
        window.store.settings["sync_dir"] = was
        engine.state = state

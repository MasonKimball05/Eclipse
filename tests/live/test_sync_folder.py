"""Sync through a folder of your own: chosen in Settings, and asked whether it's the first there."""
import json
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

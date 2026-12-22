"""New Space: a sheet with everything a Space can have, its colors tried on the window, nothing kept if canceled."""
import os
import subprocess

import pytest

from live_helpers import pause, wait_until


@pytest.fixture
def sheet(window, monkeypatch):
    from browser import native
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built (python tools/build_native.py)")
    store = window.store
    before, active = list(store.spaces), store.active_space
    window.resize(1200, 900)
    form = window.new_space()
    assert form is not None and wait_until(lambda: form.is_open() and window.theme_preview is not None, 3)
    yield form
    form.close()
    wait_until(lambda: not form.is_open(), 3)
    window.theme_preview = None
    window.switch_space(active)
    wait_until(lambda: store.active_space is active, 2)
    pause(0.6)
    for space in [s for s in store.spaces if s not in before]:
        store.remove_space(space)
    window.apply_theme()


def test_a_new_space_with_everything(window, sheet):
    from browser import space_editor
    store = window.store
    count, old = len(store.spaces), window.theme.accent.name()
    shots = os.environ.get("NATIVE_SHOTS")

    def shot(name):
        if shots:
            pause(0.6)
            subprocess.run(["screencapture", "-x", "-o", "-l", str(sheet.page.window_number()), f"{shots}/{name}.png"])
    shot("new_space")
    sheet.fill({}, press="create")
    assert wait_until(lambda: sheet.page.state().get("error") == "Give the Space a name.", 3)
    sheet.fill({"name": "Trips", "colors": ["#f43f5e", "#eab308"], "intensity": 0.9, "mode": "dark"})
    assert wait_until(lambda: window.theme.accent.name() != old and window.theme.dark, 3)  # (tried on the window)
    assert wait_until(lambda: not sheet.page.state().get("error"), 2)  # (it was told of the name: it has one)
    assert len(store.spaces) == count and store.active_space.name != "Trips"  # (there's no Space yet)
    assert store.active_space.color.lower() != "#f43f5e"
    shot("new_space_colors")
    sheet.fill({"icon": "ph.code"})
    pause(0.2)
    sheet.fill({"emoji": "🏝"})
    pause(0.2)
    sheet.fill({"profile": space_editor.NEW_PROFILE}, press="create")
    assert wait_until(lambda: "Name the new profile" in (sheet.page.state().get("error") or ""), 3)
    sheet.fill({"new_profile": "On Holiday", "start": False}, press="create")
    assert wait_until(lambda: not sheet.is_open() and store.active_space.name == "Trips", 4)
    space = store.active_space
    assert len(store.spaces) == count + 1 and space.icon == "🏝" and space.profile == "on-holiday"
    assert space.color == "#f43f5e" and space.theme["colors"] == ["#f43f5e", "#eab308"] and space.theme["mode"] == "dark"
    assert space.start_view is False and window.theme_preview is None
    assert wait_until(lambda: window.theme_space_id == space.id, 3)


def test_canceled_it_leaves_nothing_behind(window, sheet):
    store = window.store
    names, theme = [s.name for s in store.spaces], dict(store.active_space.theme)
    sheet.fill({"name": "Never", "colors": ["#14b8a6"], "mode": "light"})
    assert wait_until(lambda: not window.theme.dark, 3)
    sheet.fill({}, press="cancel")
    assert wait_until(lambda: not sheet.is_open() and window.theme_preview is None, 3)
    from browser.theme import theme_for_space
    assert [s.name for s in store.spaces] == names and store.active_space.theme == theme
    assert window.theme.accent.name() == theme_for_space(store.active_space).accent.name()


def test_without_the_native_pages_the_editor_opens_on_the_new_one(window, monkeypatch):
    from browser import forms, prompts
    store, active, edited = window.store, window.store.active_space, []
    monkeypatch.setattr(forms, "open_form", lambda *a, **k: None)
    monkeypatch.setattr(prompts, "ask_text", lambda parent, title, label, on_done, **k: on_done("Plain One"))
    monkeypatch.setattr(window, "edit_space", lambda *a: edited.append(store.active_space.name))
    try:
        window.new_space()
        assert wait_until(lambda: edited == ["Plain One"], 3)
    finally:
        made = next(s for s in store.spaces if s.name == "Plain One")
        window.switch_space(active)
        pause(0.6)
        store.remove_space(made)
        window.apply_theme()

"""Settings, your card: the day you started links to the eclipse that fell on it."""
import os
import subprocess

import pytest

import browser.member_card as mc
from browser import native
from live_helpers import pause, wait_until


def test_the_day_you_started_opens_its_eclipse(window, monkeypatch):
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not native.available():
        pytest.skip("the native pages aren't built (python tools/build_native.py)")
    settings = window.store.settings
    was = settings.get(mc.SETTING)
    settings[mc.SETTING] = {**mc.card_for(settings), "since": "2026-10-17"}
    opened = []
    monkeypatch.setattr(window, "open_url", lambda url, *_rest, **_more: opened.append(url))
    monkeypatch.setattr(window, "bring_to_front", lambda: None)
    try:
        window.open_settings("card")
        settings_window = window._settings
        rows = lambda: [r for p in settings_window.page.state()["pages"] if p["key"] == "card" for item in p.get("items", [])
                        for r in (item["items"] if item["kind"] == "card" else [item]) if r.get("kind") == "row"]
        started = lambda: next((r for r in rows() if r["title"].startswith("Started with")), None)
        assert wait_until(started, 5)
        control = started()["control"]
        assert (control["type"], control["style"], control["text"]) == ("button", "link", "October 17, 2026 ↗")
        settings_window._act("press", {"id": control["id"]})
        assert opened == [mc.eclipse_on(mc.date(2026, 10, 17)).page]
        if shots := os.environ.get("NATIVE_SHOTS"):
            pause(1)
            subprocess.run(["screencapture", "-x", "-o", "-l", str(settings_window.page.window_number()), f"{shots}/card_day.png"])
    finally:
        if window._settings is not None:
            window._settings.close()
        settings[mc.SETTING] = was
        if was is None:
            del settings[mc.SETTING]

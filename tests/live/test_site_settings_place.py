"""Where Site Settings opens: under the button that was pressed, which stays while it's open."""
import pytest
from PyQt6.QtCore import QPoint

from browser import forms, native
from live_helpers import open_page, pause, wait_until
from test_little import little  # noqa: F401
from test_top_bar import _set


def under(button):
    return button.mapToGlobal(QPoint(button.width() // 2, button.height()))


@pytest.fixture
def opened(monkeypatch):
    """What each popover was opened with, none really shown."""
    asked = []
    monkeypatch.setattr(native, "available", lambda: True)
    monkeypatch.setattr(forms, "open_form", lambda *_a, **k: asked.append(k) or object())
    return asked


def test_in_the_top_bar_its_under_its_button(window, site, opened):
    tab = open_page(window, f"{site}/index.html")
    sidebar, pill = window.sidebar, window.sidebar.url_pill
    _set(window, "top_bar", True)
    try:
        assert wait_until(lambda: pill.plain and pill.width() > 300, 2)
        pill._point(True)
        for button in (sidebar.site_btn, sidebar.shield_btn):
            button.click()
            assert opened[-1]["popover_at"] == under(button) and opened[-1]["popover_beside"] is None
            pill._point(False)  # (the pointer gone to it)
            assert button.isVisible() and not pill.resting
        opened[0]["on_closed"]()  # (the first's closed after the second's open: still held)
        assert sidebar.shield_btn.isVisible()
        opened[1]["on_closed"]()
        assert pill.resting and not sidebar.site_btn.isVisible()
        # From a menu, with the address at rest: its own button comes out for it
        window.show_site_settings()
        assert sidebar.site_btn.isVisible() and opened[-1]["popover_at"] == under(sidebar.site_btn)
        opened[-1]["on_closed"]()
        _set(window, "top_bar_plain", False)  # (a box all the time: only the shield's there)
        assert wait_until(lambda: not pill.plain, 2)
        window.show_site_settings()
        assert opened[-1]["popover_at"] == under(sidebar.shield_btn)
        opened[-1]["on_closed"]()
    finally:
        _set(window, "top_bar_plain", True)
        _set(window, "top_bar", False)
    window.show_site_settings()  # (in the sidebar: beside the address, as ever)
    assert opened[-1]["popover_at"] is None and opened[-1]["popover_beside"].size() == pill.size()
    assert not pill.held
    window.close_tab(tab)


def test_in_a_little_window_too(window, little, opened):  # noqa: F811
    little.pill._point(True)
    little.site_btn.click()
    assert opened[-1]["popover_at"] == under(little.site_btn) and opened[-1]["window"] is little
    little.pill._point(False)
    assert little.site_btn.isVisible()
    opened[-1]["on_closed"]()
    assert little.site_btn.isHidden()


def test_one_that_cant_open_lets_go(window, site, monkeypatch):
    tab = open_page(window, f"{site}/index.html")
    _set(window, "top_bar", True)
    try:
        monkeypatch.setattr(native, "available", lambda: True)
        monkeypatch.setattr(forms, "open_form", lambda *_a, **_k: None)
        monkeypatch.setattr(window, "show_adblock_menu", lambda _pos: None)
        window.show_site_settings()
        assert window.sidebar.url_pill.resting
    finally:
        _set(window, "top_bar", False)
    pause(0.05)
    window.close_tab(tab)

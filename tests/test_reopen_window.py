"""The window opens as it was, or at a sensible size where Qt won't have the saved one (another computer's)."""
import base64
import struct

import pytest
from PyQt6.QtCore import QRect, QSize
from PyQt6.QtWidgets import QWidget

from browser import screens


def saved(rect, maximized=False, screen=1512):
    x, y, w, h = rect
    ends = (x, y, x + w - 1, y + h - 1)
    return base64.b64encode(struct.pack(">IHH4i4iiBBi4i", 0x1D9D0CB, 3, 0, *ends, *ends, 0, maximized, False, screen, *ends)).decode()


@pytest.fixture
def window(qapp):
    window = QWidget()
    window.setMinimumSize(300, 200)
    yield window
    window.close()


def test_reads_what_qt_writes(window):
    window.setGeometry(QRect(20, 30, 500, 400))
    assert screens.saved_window(bytes(window.saveGeometry())) == (QSize(500, 400), False)
    assert screens.saved_window(b"nonsense") is None


def test_one_from_this_screen_is_kept(window):
    width = window.screen().geometry().width()
    screens.reopen(window, saved((40, 50, 520, 410), screen=width))
    assert window.size() == QSize(520, 410)


def test_one_from_a_very_different_screen_keeps_its_size(window):
    area = window.screen().availableGeometry()
    screens.reopen(window, saved((1, 66, 610, 450), screen=area.width() * 2))
    assert window.size() == QSize(610, 450)
    assert abs(window.geometry().center().x() - area.center().x()) <= 1
    screens.reopen(window, saved((0, 0, 9000, 8000), screen=9000))
    assert window.size() == area.size()  # no bigger than there's room for


def test_it_opens_maximized_if_it_was(window):
    screens.reopen(window, saved((1, 66, 610, 450), maximized=True, screen=window.screen().geometry().width() * 2))
    assert window.isMaximized()


@pytest.mark.parametrize("system, kept", [("linux", False), ("darwin", True)])
def test_as_small_as_it_goes_isnt_kept_on_linux(window, monkeypatch, system, kept):
    monkeypatch.setattr(screens.sys, "platform", system)
    room = window.screen().availableGeometry().size()
    screens.reopen(window, saved((40, 50, 320, 200), screen=window.screen().geometry().width()))
    assert window.size() == (QSize(320, 200) if kept else screens.USUAL.boundedTo(room))


def test_never_saved(window):
    room = window.screen().availableGeometry().size()
    screens.reopen(window, None)
    assert window.size() == screens.USUAL.boundedTo(room)

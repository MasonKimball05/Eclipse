"""Windows' check that it's you: only its yes is a yes. (Windows itself is asked only on Windows.)"""

import sys
import time
import uuid

import pytest

from browser import windows_hello as hello


def wait_until(condition, timeout):
    from PyQt6.QtWidgets import QApplication
    end = time.monotonic() + timeout
    while not condition() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)
    return condition()


class Windows:
    """Stands in for Windows: an operation that's over after a few looks."""

    def __init__(self, result=hello.VERIFIED, status=hello.COMPLETED, looks=2, fails=""):
        self.answer, self.over, self.looks, self.fails = result, status, looks, fails
        self.released = 0
        self.asked = None

    def _maybe(self, step):
        if self.fails == step:
            raise OSError("Windows said no")

    def ask_owner(self, window, reason):
        self._maybe("ask")
        self.asked = (window, reason)
        return "later"

    def ask_available(self):
        self._maybe("ask")
        return "later"

    def status(self, later):
        self._maybe("status")
        self.looks -= 1
        return hello.STARTED if self.looks > 0 else self.over

    def result(self, later):
        self._maybe("result")
        return self.answer

    def cancel(self, later):
        self.over, self.cancelled = 2, True

    def release(self, later):
        self.released += 1


@pytest.fixture(autouse=True)
def quick(monkeypatch, qapp):
    monkeypatch.setattr(hello, "LOOK_MS", 5)
    monkeypatch.setattr(hello, "_ready", False)


def _verify(monkeypatch, windows):
    monkeypatch.setattr(hello, "_windows", windows)
    said = []
    if not hello.verify(7, "use your passkey", said.append):
        return "not asked"
    assert wait_until(lambda: said, 3) and not hello._waiting and windows.released == 1
    return said[0]


def test_only_a_yes_is_a_yes(monkeypatch):
    windows = Windows()
    assert _verify(monkeypatch, windows) is True and windows.asked == (7, "use your passkey")
    for result in range(1, 8):  # (no device, not set up, turned off, busy, too many tries, canceled, anything new)
        assert _verify(monkeypatch, Windows(result)) is False
    for status in (2, 3, 99):  # (canceled, an error)
        assert _verify(monkeypatch, Windows(status=status)) is False


def test_anything_going_wrong_is_a_no(monkeypatch):
    assert _verify(monkeypatch, Windows(fails="ask")) == "not asked"
    assert _verify(monkeypatch, Windows(fails="status")) is False
    assert _verify(monkeypatch, Windows(fails="result")) is False
    monkeypatch.setattr(hello, "MOST_LOOKS", 3)
    forever = Windows(looks=10 ** 6)
    assert _verify(monkeypatch, forever) is False and forever.cancelled


def test_its_offered_only_once_windows_says_its_set_up(monkeypatch):
    for windows, ready in ((Windows(hello.AVAILABLE), True), (Windows(2), False), (Windows(fails="status"), False),
                           (Windows(fails="ask"), False)):
        monkeypatch.setattr(hello, "_windows", windows)
        monkeypatch.setattr(hello, "_ready", not ready)
        hello.look()
        assert wait_until(lambda: not hello._waiting, 3) and hello.available() is ready


def test_the_interface_for_its_answer_is_the_one_windows_makes_from_its_name():
    signature = ("pinterface({9fc2b0bb-e446-44e2-aa61-9cab8f636af2};"
                 "enum(Windows.Security.Credentials.UI.UserConsentVerificationResult;i4))")
    assert str(uuid.uuid5(uuid.UUID("11f47ad5-7b73-42c0-abae-878b1e16adee"), signature)) == hello.RESULT_LATER


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Hello")
def test_windows_itself_answers():
    windows = hello._Windows()
    windows.release(windows._factory(hello.STATICS))
    windows.release(windows._factory(hello.INTEROP))
    said = []
    hello._Wait(windows, windows.ask_available(), said.append)
    assert wait_until(lambda: said, 20) and said[0] is not None

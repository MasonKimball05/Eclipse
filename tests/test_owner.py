"""Checking it's you on Linux, by the recovery PIN. (The platform's pretended, and the PIN's sums made cheap.)"""

import time

import pytest
from PyQt6.QtWidgets import QApplication, QWidget

from browser import macos, owner, recovery


@pytest.fixture
def linux(qapp, monkeypatch, tmp_path):
    kept = {}
    monkeypatch.setattr(recovery.storage, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(recovery.secure_store, "store", lambda a, s: kept.__setitem__(a, s) or True)
    monkeypatch.setattr(recovery.secure_store, "load", kept.get)
    monkeypatch.setattr(recovery, "SCRYPT", {"n": 2 ** 4, "r": 8, "p": 1})
    monkeypatch.setattr(recovery, "_stores", [])
    monkeypatch.setattr(recovery, "entered", [])
    monkeypatch.setattr(macos, "can_verify_owner", lambda: False)
    monkeypatch.setattr(owner, "LINUX", True)
    yield kept
    if owner._open is not None:
        owner._open.reject()


def until(what, seconds=3):
    end = time.time() + seconds
    while not what() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.005)
    return what()


def test_without_a_pin_nothing_is_asked(linux):
    assert not owner.can() and not owner.ask(None, "show it", lambda ok: pytest.fail("asked"))


def test_verify_only_looks(linux):
    assert recovery.set_pin("right horse")
    told = []
    recovery.entered.append(told.append)
    linux.clear()  # (this computer's key gone: the PIN's still checked, and nothing's put back)
    assert recovery.verify("right horse") and not recovery.verify("wrong horse")
    assert not linux and not told
    assert owner.can()  # (and the door isn't opened by taking the key away)
    (recovery._path()).write_text("{}")
    assert owner.can() and not recovery.verify("right horse")  # (nor by damaging the file)


def test_the_wrong_pin_asks_again_and_the_right_one_goes_on(linux):
    recovery.set_pin("right horse")
    answers, window = [], QWidget()
    assert owner.ask(window, "show your saved passwords", answers.append)
    box = owner._open
    box.buttons[0].click()  # (nothing typed: nothing happens)
    assert not answers and box.isVisible()
    box.field.setText("wrong horse")
    box.buttons[0].click()
    assert until(lambda: "isn't" in box.hint.text()) and box.isVisible() and not answers
    box.field.setText("right horse")
    box.buttons[0].click()
    assert until(lambda: answers) and answers == [True] and owner._open is None


def test_cancelling_or_another_question_says_no_once(linux):
    recovery.set_pin("right horse")
    first, second, window = [], [], QWidget()
    owner.ask(window, "one thing", first.append)
    owner.ask(window, "another", second.append)
    assert first == [False] and not second
    box = owner._open
    box.field.setText("right horse")
    box.buttons[0].click()
    box.reject()  # (cancelled while the PIN's being checked)
    until(lambda: False, 0.2)
    assert second == [False]


def test_a_mac_asks_as_it_did(qapp, monkeypatch):
    monkeypatch.setattr(macos, "can_verify_owner", lambda: True)
    monkeypatch.setattr(macos, "verify_owner", lambda reason, done: done(True) or True)
    said = []
    assert owner.can() and owner.ask(None, "x", said.append) and said == [True]
    monkeypatch.setattr(macos, "can_verify_owner", lambda: False)
    monkeypatch.setattr(owner, "LINUX", False)
    monkeypatch.setattr(recovery, "is_set", lambda: True)
    assert not owner.can()  # (Windows: as before)


def test_sites_hear_whether_it_can_be_checked(linux, monkeypatch):
    from browser import passkeys
    monkeypatch.setattr(passkeys, "LINUX", True)
    monkeypatch.setattr(passkeys, "WINDOWS", False)
    said = lambda: "checks = true" in "".join(s.sourceCode() for s in passkeys.scripts())
    assert not said() and passkeys.check_name() == ""
    recovery.set_pin("right horse")
    assert said() and passkeys.check_name() == "your recovery PIN"


def test_nothing_says_its_asked_for_where_it_isnt(linux, monkeypatch):
    """On Windows, Settings said showing passwords asks for Touch ID, and nothing was asked."""
    for platform, theirs in (("darwin", "Touch ID"), ("win32", ""), ("linux", "")):
        monkeypatch.setattr(owner.sys, "platform", platform)
        assert owner.asks_for() == theirs
    recovery.set_pin("right horse")
    assert owner.asks_for() == "your recovery PIN"
    monkeypatch.setattr(owner, "LINUX", False)
    assert owner.asks_for() == ""  # (Windows, with a PIN set)

"""What a thread found is given back on the app's own thread, and to nobody once whoever asked is gone (errand.py)."""
import threading
import time
from pathlib import Path

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QCoreApplication, QObject

from browser import errand
from browser.refused import Refused


@pytest.fixture(autouse=True)
def app():
    return QCoreApplication.instance() or QCoreApplication([])


def _until(what, seconds=5):
    end = time.time() + seconds
    while not what() and time.time() < end:
        QCoreApplication.processEvents()
        time.sleep(0.005)
    return what()


def test_its_answer_comes_on_the_apps_thread():
    owner, got = QObject(), []
    one = errand.Errand(owner)
    one.run(lambda: 7, lambda n: got.append((n, threading.current_thread())), got.append)
    assert _until(lambda: got) and got == [(7, threading.main_thread())]

    def no():
        raise Refused("It's full")
    one.run(no, got.append, got.append)
    assert _until(lambda: len(got) == 2) and got[1] == "It's full"


def test_nothing_comes_once_whoever_asked_is_gone():
    owner, got, go = QObject(), [], threading.Event()
    errand.Errand(owner).run(lambda: go.wait(5), got.append, got.append)
    sip.delete(owner)
    go.set()
    assert not _until(lambda: got, 0.3)


def test_no_thread_signals_by_itself():
    """Signaling through a window's object just as it goes crashes Eclipse, whatever's caught: errand.tell is how."""
    for path in Path(errand.__file__).parent.glob("*.py"):
        for part in path.read_text(encoding="utf-8").split("except RuntimeError")[:-1]:
            assert ".emit(" not in part[-120:], f"{path.name}: use errand.tell"

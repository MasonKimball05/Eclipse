"""An animation still going when Python has no more use for its window: what it calls isn't taken apart under it."""
import subprocess
import sys
from pathlib import Path

import pytest

CODE = """
import gc, time
from PyQt6.QtWidgets import QApplication, QFrame, QWidget
from browser import motion
motion._reduced = False
app, ended = QApplication(["x"]), []

def one(close):
    top = QFrame()
    bar = QWidget(top)
    top.me, top.bar, bar.top = top, bar, top
    top.show()
    if close:
        motion.fade(bar, False, done=lambda: ended.append(top.isVisible()))
        top.close()
        top.deleteLater()
    else:
        motion.animate(top, 0, 1, top.setWindowOpacity, 60, lambda: ended.append(top.isVisible()))

for close in (False, True):
    one(close)
    gc.collect()
    until = time.time() + 0.4
    while time.time() < until:
        app.processEvents()
assert ended, "neither ended"
assert not motion._going, "still held"
print("fine")
"""


@pytest.mark.skipif(sys.platform == "win32", reason="run from a folder, with a program of its own")
def test_a_window_let_go_while_its_fading():
    # (a program of its own: it was a crash)
    import os
    ran = subprocess.run([sys.executable, "-c", CODE], cwd=Path(__file__).resolve().parent.parent, capture_output=True,
                         text=True, timeout=60, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    assert ran.returncode == 0 and "fine" in ran.stdout, ran.stderr[-1500:]

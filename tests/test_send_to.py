"""tools/send_to.py: your Eclipse, to another computer. (`ssh` here is a stand-in that runs what it's given on this one,
with a home folder of its own.)"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="shell commands")


@pytest.fixture
def two(tmp_path):
    here, home, data, bin_ = (tmp_path / n for n in ("here", "home", "data", "bin"))
    for folder in (here / "notes", home / "Eclipse" / ".venv" / "bin", data, bin_, tmp_path / "tmp"):
        folder.mkdir(parents=True)
    space = {"id": "s1", "name": "Biology", "color": "#8f7ff7", "pinned": [], "today": []}
    (here / "session.json").write_text(json.dumps({"version": 1, "spaces": [space], "settings": {"look": "x"}}))
    (here / "notes" / "one.md").write_text("mine")
    (data / "session.json").write_text(json.dumps({"spaces": []}))
    (home / "Eclipse" / "tools").symlink_to(ROOT / "tools")
    (home / "Eclipse" / ".venv" / "bin" / "python").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    ssh = bin_ / "ssh"
    ssh.write_text(f'#!/bin/sh\nfor last; do :; done\necho "$last" >> "{tmp_path}/said"\n'
                   f'HOME="{home}" TMPDIR="{tmp_path}/tmp" ECLIPSE_DATA_DIR="{data}" exec /bin/sh -c "$last"\n')
    for made in (ssh, home / "Eclipse" / ".venv" / "bin" / "python"):
        made.chmod(0o755)

    def send(*args):
        return subprocess.run([sys.executable, str(ROOT / "tools" / "send_to.py"), *args], capture_output=True, text=True,
                              env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "ECLIPSE_DATA_DIR": str(here)})
    return send, here, home, data, tmp_path


def test_it_goes_over_and_waits_for_eclipse_to_open(two, monkeypatch):
    from browser import backup
    send, here, _home, data, tmp = two
    before = (here / "session.json").read_text()
    sent = send("other")
    assert sent.returncode == 0 and "1 Space" in sent.stdout, sent.stderr
    assert json.loads((data / "session.json").read_text()) == {"spaces": []}  # (an Eclipse open there isn't touched)
    assert (data / backup.PENDING / "notes" / "one.md").read_text() == "mine"
    assert not list((tmp / "tmp").iterdir()) and (here / "session.json").read_text() == before  # (nothing left about)
    monkeypatch.setenv("ECLIPSE_DATA_DIR", str(data))
    kept = backup.apply_pending()  # (what opening it does)
    assert json.loads((data / "session.json").read_text())["spaces"][0]["name"] == "Biology"
    assert json.loads((kept / "session.json").read_text()) == {"spaces": []}


def test_a_computer_without_eclipse_is_said_so(two):
    send, _here, home, data, _tmp = two
    (home / "Eclipse" / ".venv" / "bin" / "python").unlink()
    sent = send("other")
    assert sent.returncode == 1 and "no Eclipse ready" in sent.stderr and [p.name for p in data.iterdir()] == ["session.json"]

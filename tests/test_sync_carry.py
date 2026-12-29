"""Sync's folder carried to another computer (sync_carry.py): the other's a folder here, run by its own python3 as ssh would."""
import json
import os
import subprocess
import sys

import pytest

from browser import sync_carry as sc
from browser.refused import Refused


@pytest.fixture
def two(tmp_path, monkeypatch):
    here, home = tmp_path / "here" / sc.FOLDER, tmp_path / "home"
    here.mkdir(parents=True)
    home.mkdir()

    def ask(_host, put=None, gone=None, wanted=()):
        done = subprocess.run([sys.executable, "-c", sc.THERE], input=json.dumps({"put": put or {}, "gone": gone or {}, "take": list(wanted)}),
                              capture_output=True, text=True, env={**os.environ, "HOME": str(home), "USERPROFILE": str(home)}, check=True)
        return json.loads(done.stdout.removeprefix(sc.MARK))
    seen: dict = {}

    def go():
        now = sc.carry("there", here, seen, ask)
        seen.clear()
        seen.update(now)
    return here, home / sc.FOLDER, go


def _write(path, text, when=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if when:
        os.utime(path, (when, when))


def _has(folder):
    return {p.relative_to(folder).as_posix(): p.read_text() for p in folder.rglob("*") if p.is_file()}


def test_each_ones_files_go_to_the_other(two):
    here, there, go = two
    _write(here / "mac.json", "mac 1", 100)
    _write(there / "mini.json", "mini 1", 100)
    _write(here / "texts" / ("a" * 64 + ".json"), "kept")
    go()
    assert _has(here) == _has(there) == {"mac.json": "mac 1", "mini.json": "mini 1", "texts/" + "a" * 64 + ".json": "kept"}
    _write(there / "mini.json", "mini 2", 200)
    _write(here / "mac.json", "mac 2", 200)
    go()
    assert _has(here) == _has(there) and _has(here)["mini.json"] == "mini 2" and _has(there)["mac.json"] == "mac 2"
    if sys.platform != "win32":
        assert (there / "mac.json").stat().st_mode & 0o777 == 0o600


def test_a_list_taken_away_goes_from_both_but_never_a_computers_spaces(two):
    here, there, go = two
    for name in ("mac.json", "Today/mac.json", "Today/mini.json", "Passkeys/mac.json"):
        _write(here / name, name)
    go()
    (here / "Today" / "mac.json").unlink()
    (there / "Today" / "mini.json").unlink()
    (there / "mac.json").unlink()
    go()
    assert set(_has(here)) == set(_has(there)) == {"mac.json", "Passkeys/mac.json"}


@pytest.mark.parametrize("side", ["here", "there"])
def test_a_side_thats_been_emptied_takes_nothing_from_the_other(two, side):
    here, there, go = two
    for name in ("mac.json", "Today/mac.json"):
        _write(here / name, name)
    go()
    for path in ((here if side == "here" else there) / name for name in ("mac.json", "Today/mac.json")):
        path.unlink()
    go()
    assert set(_has(here)) == set(_has(there)) == {"mac.json", "Today/mac.json"}


def test_only_syncs_own_files_are_carried(two, tmp_path):
    here, there, go = two
    _write(here / "mac.json", "{}")
    _write(here / "mac.writing", "half")
    _write(here / "notes.txt", "mine")
    _write(here / "Other" / "x.json", "mine")
    _write(here / ".later.json.icloud", "")
    _write(there / "later.json", "old")  # (iCloud's newer one hasn't come down here: left alone)
    if sys.platform != "win32":
        _write(tmp_path / "secret", "secret")
        (there / "link.json").symlink_to(tmp_path / "secret")
    go()
    assert _has(there).keys() - {"link.json"} == {"mac.json", "later.json"} and "later.json" not in _has(here) and "link.json" not in _has(here)
    # Nor a name that goes elsewhere, whatever the other one says
    sc.take(str(here), {"../out.json": ["e30=", 1, None], "Today/../../out.json": ["e30=", 1, None]}, {"../secret": [6, 1]})
    assert not (here.parent / "out.json").exists() and not (here.parent.parent / "out.json").exists()


def test_one_that_changed_meanwhile_is_left(tmp_path):
    _write(tmp_path / "mini.json", "newer", 300)
    sc.take(str(tmp_path), {"mini.json": ["b2xk", 1000, [3, 1000]]}, {})
    assert (tmp_path / "mini.json").read_text() == "newer"


def test_why_it_didnt_work_is_said(monkeypatch):
    def answers(code, err="", out=""):
        monkeypatch.setattr(sc.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, code, out, err))
    monkeypatch.setattr(sc.shutil, "which", lambda _n: "ssh")
    for code, err, says in ((255, "ssh: connect timed out", "Couldn't reach box"), (255, "Permission denied (publickey).", "key"),
                            (255, "Host key verification failed.", "ssh box"), (127, "", "python3"), (1, "Traceback", "didn't work")):
        answers(code, err)
        with pytest.raises(Refused, match=says):
            sc.ask("box")
    answers(0, out="Welcome!\n" + sc.MARK + '{"has": {"a.json": [1, 2], "../b.json": [1, 2], "c.json": "x"}, "gave": {}}')
    assert sc.ask("box")["has"] == {"a.json": [1, 2]}
    for name in ("-oProxyCommand=x", "a b", "", "a;b"):
        with pytest.raises(Refused, match="name"):
            sc.ask(name)


def test_where_it_carries_to_isnt_another_computers():
    from browser import sync
    kept = {"device": "a", "machine": "MAC", "carry": {"host": "mini", "seen": {}}}
    assert "carry" not in sync.own_state(dict(kept), "OTHER") and sync.own_state(dict(kept), "MAC")["carry"]["host"] == "mini"

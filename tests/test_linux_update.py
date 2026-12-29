"""Eclipse on Linux, updated from GitHub's releases (linux_update.py)."""
import io
import os
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import pytest

from browser import linux_update as lu, release_update, update_key

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="a Unix shell's")
RELEASE = {"tag_name": "release-202701031200", "name": "Eclipse 26.1.11.0", "body": "- Faster\n<!-- needs macOS 14.4 -->"}
OPENS = "import pathlib, time\nhere = pathlib.Path(__file__).parent\n(here / 'ran').write_text(%r)\n"
STAYS = OPENS + "(here / '.update' / 'started').touch()\ntime.sleep(1.5)\n"
QUITS = OPENS + "raise SystemExit(1)\n"


@pytest.fixture(autouse=True)
def unsigned(monkeypatch):
    """What's tested here is getting one and putting it in. Who signed it: test_signed_updates.py."""
    monkeypatch.setattr(update_key, "KEYS", ())


def _copy(folder: Path, version="26.1.10.0", build=None, main="", needs="a\n") -> Path:
    (folder / "browser").mkdir(parents=True)
    (folder / "browser" / "release_notes.py").write_text(f"#     # 1.2.3   an example\nNOTES = '''\n# {version}\n'''")
    for name in ("app.py", "window.py", "linux_update.py", "__init__.py"):
        (folder / "browser" / name).write_text(f"was = {version!r}\n")
    (folder / "requirements.txt").write_text(needs)
    (folder / "main.py").write_text(main)
    (folder / "run-linux.sh").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$(dirname "$0")/main.py"\n')
    (folder / "run-linux.sh").chmod(0o755)
    if build:
        (folder / "BUILD").write_text(f"Eclipse {version} (build {build})\n")
    return folder


def _packed(folder: Path, to: Path, *more) -> Path:
    with tarfile.open(to, "w:gz") as out:
        out.add(folder, "Eclipse-release-202701031200")
        for member in more:
            out.addfile(member, io.BytesIO(b""))
    return to


@pytest.mark.parametrize("version, build, state", [
    ("26.1.10.0", 202612271306, "available"), ("26.1.11.0", 202701031200, "current"),
    ("26.1.10.0", None, "available"),   # (copied here by hand)
    ("26.1.12.0", None, "current")])    # (…from newer code than the release: never put back)
def test_what_is_offered(tmp_path, version, build, state):
    found = lu.inspect(_copy(tmp_path / "Eclipse", version, build), fetch=lambda _url: RELEASE)
    assert found["state"] == state
    if state == "available":
        assert found["url"] == "https://github.com/MasonKimball05/Eclipse/archive/refs/tags/release-202701031200.tar.gz"
        assert found["build"] == 202701031200 and found["subjects"] == ["Faster"] and "macOS" not in found["notes"]


@pytest.mark.parametrize("tag", ["", "v1", "release-../../x", "release-2027010312001"])
def test_a_tag_that_isnt_a_releases_is_nothing(tmp_path, tag):
    assert lu.inspect(_copy(tmp_path / "E"), fetch=lambda _url: {**RELEASE, "tag_name": tag})["state"] == "current"


def test_offline_says_so(tmp_path):
    def fetch(_url):
        raise OSError("no network")
    assert lu.inspect(_copy(tmp_path / "E"), fetch=fetch)["state"] == "unavailable"


def test_unpacking_keeps_everything_inside(tmp_path):
    good = _copy(tmp_path / "good")
    new = lu.unpack(_packed(good, tmp_path / "a.tar.gz"), tmp_path / "a")
    assert new == tmp_path / "a" / "new" and os.access(new / "run-linux.sh", os.X_OK)
    out = tarfile.TarInfo("Eclipse-release-202701031200/../../escaped")
    link = tarfile.TarInfo("Eclipse-release-202701031200/link")
    link.type, link.linkname = tarfile.SYMTYPE, "/etc"
    for n, bad in enumerate((out, link)):
        assert lu.unpack(_packed(good, tmp_path / f"b{n}.tar.gz", bad), tmp_path / f"b{n}") is None
    assert not (tmp_path / "escaped").exists()
    cut = tmp_path / "cut.tar.gz"
    cut.write_bytes((tmp_path / "a.tar.gz").read_bytes()[:200])
    assert lu.unpack(cut, tmp_path / "c") is None
    (good / "main.py").unlink()
    assert lu.unpack(_packed(good, tmp_path / "d.tar.gz"), tmp_path / "d") is None


def test_its_python_is_yours_unless_what_it_needs_changed(tmp_path):
    home, new = _copy(tmp_path / "home"), _copy(tmp_path / "new")
    (home / ".venv").mkdir()
    (home / ".venv" / ".requirements-hash").write_text(lu._requirements_hash(home) + "\n")
    assert lu.get_python(new, home, run=None) == (home / ".venv" / "bin" / "python", "")
    (new / "requirements.txt").write_text("b\n")
    ran = []

    def run(*command):
        ran.append(command)
        (new / ".venv").mkdir(exist_ok=True)
        return 0, ""
    python, why = lu.get_python(new, home, run=run)
    assert python == new / ".venv" / "bin" / "python" and not why and len(ran) == 2
    assert (home / ".venv" / ".requirements-hash").read_text().strip() == lu._requirements_hash(home)  # (untouched)
    assert lu.get_python(new, home, run=lambda *a: (1, "offline"))[0] is None


def _prepare(home, archive, monkeypatch):
    found = lu.inspect(home, fetch=lambda _url: RELEASE)
    download = lu.start(found, None, home)
    download.to.parent.mkdir(exist_ok=True)
    monkeypatch.setattr(download, "fetch", lambda: download.to.write_bytes(archive.read_bytes()))
    monkeypatch.setattr(lu, "get_python", lambda new, home: (Path(sys.executable), ""))
    return lu.prepare(download, home)


def _put_in(home, new, opening=True):
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    command = lu.swap_command(home, new, gone.pid, opening)
    subprocess.run(command, timeout=30, env={**os.environ, "ECLIPSE_QUIT_WAIT": "5"}, check=True)


@pytest.mark.parametrize("name", ["Eclipse", "My Eclipse (1)"])
def test_an_update_goes_in_and_leaves_the_rest_alone(tmp_path, monkeypatch, name):
    home = _copy(tmp_path / name, build=202612271306, main=STAYS % "old")
    (home / "browser" / "gone_since.py").write_text("")
    (home / "mine.txt").write_text("yours")
    (home / ".venv").mkdir()
    (home / ".venv" / "kept").write_text("")
    archive = _packed(_copy(tmp_path / "made", "26.1.11.0", main=STAYS % "new"), tmp_path / "r.tar.gz")
    new, why = _prepare(home, archive, monkeypatch)
    assert new and not why and (home / "browser" / "app.py").read_text() == "was = '26.1.10.0'\n"  # (not yet)
    _put_in(home, new)
    assert (home / "ran").read_text() == "new" and lu.build_of(home) == 202701031200
    assert (home / "mine.txt").read_text() == "yours" and (home / ".venv" / "kept").exists()
    assert not (home / "browser" / "gone_since.py").exists()
    assert lu.inspect(home, fetch=lambda _url: RELEASE)["state"] == "current"
    lu.tidy(home)
    assert not (home / ".update").exists()


def test_one_that_doesnt_start_is_taken_out_again(tmp_path, monkeypatch):
    home = _copy(tmp_path / "Eclipse", build=202612271306, main=STAYS % "old")
    archive = _packed(_copy(tmp_path / "made", "26.1.11.0", main=QUITS % "new"), tmp_path / "r.tar.gz")
    new, _why = _prepare(home, archive, monkeypatch)
    _put_in(home, new)
    end = time.monotonic() + 10
    while (not (home / "ran").exists() or (home / "ran").read_text() != "old") and time.monotonic() < end:
        time.sleep(0.05)
    assert (home / "ran").read_text() == "old" and lu.build_of(home) == 202612271306
    assert (home / "browser" / "app.py").read_text() == "was = '26.1.10.0'\n"


def test_one_whose_code_doesnt_load_is_never_put_in(tmp_path, monkeypatch):
    home, made = _copy(tmp_path / "Eclipse"), _copy(tmp_path / "made", "26.1.11.0")
    (made / "browser" / "window.py").write_text("import not_there\n")
    new, why = _prepare(home, _packed(made, tmp_path / "r.tar.gz"), monkeypatch)
    assert new is None and "doesn't open" in why and not list((home / ".update").iterdir())


def test_going_in_as_you_quit_opens_nothing(tmp_path, monkeypatch):
    home = _copy(tmp_path / "Eclipse", main=STAYS % "old")
    archive = _packed(_copy(tmp_path / "made", "26.1.11.0", main=STAYS % "new"), tmp_path / "r.tar.gz")
    _put_in(home, _prepare(home, archive, monkeypatch)[0], opening=False)
    assert lu.build_of(home) == 202701031200 and not (home / "ran").exists()


def test_another_one_still_open_from_there_is_left_alone(tmp_path, monkeypatch):
    home = _copy(tmp_path / "Eclipse", main="import time\ntime.sleep(20)\n")
    archive = _packed(_copy(tmp_path / "made", "26.1.11.0"), tmp_path / "r.tar.gz")
    new, _why = _prepare(home, archive, monkeypatch)
    other = subprocess.Popen([sys.executable, str(home / "main.py")])
    try:
        _put_in(home, new, opening=False)
        assert lu.build_of(home) == 0 and (new / "main.py").exists()
    finally:
        other.kill()
        other.wait()


def test_installing_is_said_and_cant_be_paused():
    download = release_update.Download("https://example.invalid/x", Path("x"))
    download.phase = "installing"
    assert "Installing" in download.view()["title"] and not download.can_pause

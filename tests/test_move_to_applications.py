"""Opened from its installer, Eclipse offers to move itself to Applications."""

import os
import subprocess
import sys
import time

import pytest

from browser import move_to_applications as move
from browser import release_update
from tests.test_release_update import _app, _release


@pytest.fixture
def places(tmp_path, monkeypatch):
    everyones, yours = tmp_path / "Applications", tmp_path / "home" / "Applications"
    everyones.mkdir()
    yours.parent.mkdir()
    monkeypatch.setattr(move, "folders", lambda: [everyones, yours])
    monkeypatch.setattr(release_update, "work_dir", lambda: tmp_path / "cache" / "update")
    return everyones, yours


def test_where_it_goes(tmp_path, places):
    everyones, yours = places
    here = _app(tmp_path / "disk", 5)
    assert move.plan(here) == ("copy", everyones / "Eclipse.app")
    older = _app(everyones, 4)
    assert move.plan(here) == ("replace", older)
    newer = _app(yours, 5)  # (as new as this one, wherever it is: just opened, never replaced by an older one)
    assert move.plan(here) == ("open", newer)


def test_another_app_by_the_name_is_left_alone(tmp_path, places):
    everyones, yours = places
    _app(everyones, 1, bundle_id="com.example.other")
    assert move.plan(_app(tmp_path / "disk", 5)) == ("copy", yours / "Eclipse.app")
    _app(yours, 1, bundle_id="com.example.other")
    assert move.plan(tmp_path / "disk" / "Eclipse.app") == ("none", None)


def test_a_copy_that_fails_its_check_is_thrown_away(tmp_path, places):
    if sys.platform != "darwin":
        pytest.skip("ditto is the Mac's")
    here = _app(tmp_path / "disk", 5)
    assert move.make_copy(here) == (None, "Its signature isn't Eclipse's maker's "
                                    + move.make_copy(here)[1].split("maker's ", 1)[1])
    assert not move.staging().exists()
    copy, why = move.make_copy(here, check=lambda app, newer_than: None)
    assert not why and release_update.build_of(copy) == 5


def test_only_a_disk_that_cant_be_written_to(tmp_path, monkeypatch):
    assert not release_update.on_installer(_app(tmp_path, 1))
    assert not release_update.on_installer(tmp_path / "gone")
    translocated = _app(tmp_path / "AppTranslocation" / "X", 1)
    assert release_update.on_installer(translocated)


def _attach(image, tries=5):
    """The image just made, mounted. (GitHub's Macs have refused one straight after making it: tried again, and what
    hdiutil says is shown if it never works.)"""
    for left in reversed(range(tries)):
        done = subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", str(image)], capture_output=True, text=True)
        if done.returncode == 0:
            return
        if left:
            time.sleep(2)
    pytest.fail(f"hdiutil attach: {done.returncode}, {done.stderr.strip() or done.stdout.strip()}")


@pytest.mark.mac
@pytest.mark.skipif(sys.platform != "darwin", reason="a disk image is the Mac's")
def test_from_a_real_installer_disk(tmp_path, places):
    """Found to be one, copied out without the "downloaded" mark, told to update from Applications, and ejected."""
    here = _app(tmp_path / "files", 5)
    subprocess.run(["xattr", "-w", "com.apple.quarantine", "0083;0;Safari;", str(here)], check=True)
    image = tmp_path / "Test.dmg"
    name = f"EclipseMoveTest{os.getpid()}"
    subprocess.run(["hdiutil", "create", "-quiet", "-volname", name, "-srcfolder", str(here.parent), str(image)], check=True)
    _attach(image)
    disk = move.Path("/Volumes") / name
    try:
        app = disk / "Eclipse.app"
        assert release_update.on_installer(app) and move.installer_disk(app) == disk
        assert move.installer_disk(here) is None
        found = release_update.inspect(app, fetch=_release())
        assert found["state"] == "blocked" and "Applications" in found["reason"]
        copy, why = move.make_copy(app, check=lambda *_: None)
        assert not why
        assert "com.apple.quarantine" not in subprocess.run(["xattr", str(copy)], capture_output=True, text=True).stdout
        # In use: left alone (never forced), then ejected once it's let go of
        with open(app / "Contents" / "Info.plist"):
            ejecting = subprocess.Popen(["/bin/sh", "-c", move.EJECT, "999999", str(disk)], cwd="/")
            with pytest.raises(subprocess.TimeoutExpired):
                ejecting.wait(2)
            assert app.exists()
        assert ejecting.wait(20) == 0 and not app.exists()
    finally:
        if disk.exists():
            subprocess.run(["hdiutil", "detach", "-quiet", "-force", str(disk)])

import io
import plistlib
import subprocess

import pytest

from browser import macos, release_update, verified


def _app(folder, build, bundle_id=macos.APP_BUNDLE_ID, name="Eclipse.app"):
    app = folder / name
    (app / "Contents").mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": bundle_id,
                                                                  "CFBundleVersion": str(build)}))
    return app


def _release(tag="release-202611011200", assets=("Eclipse.zip",), body="- Better tabs\n- Faster\n"):
    return lambda _url: {"tag_name": tag, "name": "Eclipse 2026.11.1", "body": body,
                         "assets": [{"name": a, "browser_download_url": f"https://example.invalid/{a}",
                                     "size": 215_000_000} for a in assets]}


def test_newer_release_is_offered(tmp_path):
    found = release_update.inspect(_app(tmp_path, 202610271452), fetch=_release())
    assert found["state"] == "available" and found["build"] == 202611011200
    assert found["subjects"] == ["Better tabs", "Faster"] and found["url"].endswith("Eclipse.zip")


@pytest.mark.parametrize("fetch", [
    _release(tag="release-202610271452"),           # the same build
    _release(tag="release-202601010000"),           # older
    _release(tag="v2"),                             # not a release tag
    _release(assets=("Notes.txt",)),                # no app attached
])
def test_nothing_newer(tmp_path, fetch):
    assert release_update.inspect(_app(tmp_path, 202610271452), fetch=fetch)["state"] == "current"


def test_one_this_mac_is_too_old_for_isnt_offered(tmp_path, monkeypatch):
    fetch = _release()
    def needing(url):
        found = fetch(url)
        return {**found, "body": found["body"] + "\n\n<!-- needs macOS 14.4 -->"}
    monkeypatch.setattr(release_update.platform, "mac_ver", lambda: ("13.6.1", ("", "", ""), "arm64"))
    found = release_update.inspect(_app(tmp_path / "a", 202610271452), fetch=needing)
    assert found["state"] == "blocked" and "macOS 14.4" in found["reason"] and "<!--" not in found["notes"]
    monkeypatch.setattr(release_update.platform, "mac_ver", lambda: ("15.0", ("", "", ""), "arm64"))
    assert release_update.inspect(_app(tmp_path / "b", 202610271452), fetch=needing)["state"] == "available"
    assert release_update.runs_on("14.4", "14.4") and release_update.runs_on("14.0", "14") and release_update.runs_on("14.4", "")
    assert not release_update.runs_on("14.4", "14.3.9")


def test_offline_and_translocated(tmp_path):
    def offline(_url):
        raise OSError("no network")
    assert release_update.inspect(_app(tmp_path, 1), fetch=offline)["state"] == "unavailable"
    moved = _app(tmp_path / "AppTranslocation" / "x", 1)
    assert "Applications" in release_update.inspect(moved, fetch=_release())["reason"]


DATA = bytes(range(256)) * 4096 * 3  # (3 MB, each part unlike the next)


class _GitHub:
    """Stands in for GitHub: each connection does the next thing on its list: a number of bytes then a silence,
    an error, or None for the rest of the file."""

    def __init__(self, *turns, ranges=True):
        self.turns, self.ranges, self.asked = list(turns), ranges, []

    def __call__(self, request, timeout):
        start = int((request.get_header("Range") or "bytes=0-")[6:-1]) if self.ranges else 0
        self.asked.append(request.get_header("Range"))
        turn = self.turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        return _Response(DATA[start:], turn, 206 if start else 200)


class _Response(io.BytesIO):
    def __init__(self, data, stops_at, status):
        super().__init__(data)
        self.stops_at, self.status = stops_at, status
        self.headers = {"Content-Length": str(len(data)), "ETag": '"one"'}

    def read1(self, size=-1):
        if self.stops_at is None:
            return super().read1(size)
        if self.tell() >= self.stops_at:
            raise TimeoutError("timed out")
        return super().read1(min(size, self.stops_at - self.tell()))


def _download(tmp_path, github, **settings):
    download = release_update.Download("https://example.invalid/Eclipse.zip", tmp_path / "d" / "Eclipse.zip",
                                       opener=github, **settings)
    download.WAITS = (0, 0, 0)
    return download


def test_a_download_that_goes_quiet_carries_on_where_it_stopped(tmp_path):
    """One silence of 30 seconds ended the whole download, and trying again began from nothing."""
    github = _GitHub(1 << 20, ConnectionResetError(), 1 << 19, None)
    download = _download(tmp_path, github)
    assert download.fetch().read_bytes() == DATA
    assert github.asked == [None, "bytes=1048576-", "bytes=1048576-", "bytes=1572864-"]
    assert download.view()["percent"] == 100


def test_a_server_that_cant_carry_on_sends_it_all_again(tmp_path):
    assert _download(tmp_path, _GitHub(1 << 20, None, ranges=False)).fetch().read_bytes() == DATA


def test_a_download_that_wont_come_says_why_and_the_next_carries_on(tmp_path):
    import errno
    import urllib.error
    offline = urllib.error.URLError(OSError(errno.ENETUNREACH, "Network is unreachable"))
    download = _download(tmp_path, _GitHub(1 << 20, *[offline] * 4))
    with pytest.raises(release_update.Failed, match="You seem to be offline.*1 MB is kept"):
        download.fetch()
    again = release_update.start({"url": download.url, "size": len(DATA)}, download)
    again._open = _GitHub(None)
    assert again.fetch().read_bytes() == DATA and again._open.asked == ["bytes=1048576-"]
    for code, words in ((403, "limiting downloads"), (404, "doesn't have this version")):
        github = _GitHub(urllib.error.HTTPError("x", code, "", {}, None))
        with pytest.raises(release_update.Failed, match=words):  # (not worth trying again)
            _download(tmp_path / str(code), github).fetch()


def test_a_download_says_how_its_going_and_why_its_slow(tmp_path):
    now = [100.0]
    download = _download(tmp_path, None, size=168_000_000, clock=lambda: now[0])
    assert download.view() == {"percent": 0, "title": "Connecting to GitHub…", "detail": ""}
    now[0] += 7
    assert "taking a while to answer" in download.view()["detail"]
    download.phase = "downloading"
    download._start_clock()

    def came(size, seconds):
        now[0] += seconds
        download.done += size
        download._heard = now[0]
        download._seen.append((now[0], download.done))
    came(42_000_000, 5)
    assert download.view() == {"percent": 25, "title": "Downloading… 25%",
                               "detail": "42 of 168 MB · 8.4 MB/s · less than a minute left"}
    now[0] += 12
    assert "Nothing has come from GitHub for 12 seconds" in download.view()["detail"]
    download._start_clock()
    came(1_200_000, 12)
    assert "100 KB/s" in download.view()["detail"] and "slow right now" in download.view()["detail"]
    download.phase, download.why = "waiting", "you seem to be offline"
    assert download.view()["title"] == "Trying again (1 of 3)…"
    assert download.view()["detail"] == "The download stopped: you seem to be offline. It carries on from 43 of 168 MB."


def test_a_paused_download_waits_then_carries_on(tmp_path):
    import threading
    download = _download(tmp_path, None)

    class Pauses(_Response):
        def read1(self, size=-1):
            if self.tell():
                download.pause()
            return super().read1(1 << 20)
    github = _GitHub(None)
    turns = [lambda request, timeout: Pauses(DATA, None, 200), github]
    download._open = lambda request, timeout: turns.pop(0)(request, timeout)
    done = []
    thread = threading.Thread(target=lambda: done.append(download.fetch().read_bytes()), daemon=True)
    thread.start()
    thread.join(0.4)
    assert thread.is_alive() and len(turns) == 1  # (let go of its connection, and hasn't made another)
    assert download.view()["title"] == "Paused" and "1 of 3 MB so far" in download.view()["detail"]
    download.pause(False)
    thread.join(5)
    assert done == [DATA] and github.asked == ["bytes=1048576-"]
    # Canceled while it's paused: it ends, rather than waiting for good
    stuck = _download(tmp_path / "other", _GitHub(None))
    stuck.pause()
    thread = threading.Thread(target=lambda: done.append(release_update.prepare(stuck, tmp_path)), daemon=True)
    thread.start()
    stuck.cancel()
    thread.join(5)
    assert done[-1] == (None, "Canceled")


def test_a_canceled_download_leaves_nothing_behind(tmp_path):
    download = _download(tmp_path, None)

    class Stops(_Response):
        def read1(self, size=-1):
            if self.tell():
                download.cancel()
            return super().read1(1 << 20)
    download._open = lambda request, timeout: Stops(DATA, None, 200)
    assert release_update.prepare(download, tmp_path) == (None, "Canceled")
    assert list((tmp_path / "d").iterdir()) == []


def test_only_a_newer_signed_eclipse_is_accepted(tmp_path):
    ok = lambda *_command: (0, "")  # noqa: E731
    assert release_update.problem(_app(tmp_path / "a", 5), newer_than=4, run=ok) is None
    assert "isn't newer" in release_update.problem(_app(tmp_path / "b", 4), newer_than=4, run=ok)
    assert "isn't Eclipse" in release_update.problem(_app(tmp_path / "c", 5, "com.example.other"), 4, run=ok)
    unsigned = lambda *command: (1, "code object is not signed at all") if "codesign" in command[0] else (0, "")  # noqa: E731
    assert "signature" in release_update.problem(_app(tmp_path / "d", 5), 4, run=unsigned)
    not_notarized = lambda *command: (3, "rejected") if "spctl" in command[0] else (0, "")  # noqa: E731
    assert "notarized" in release_update.problem(_app(tmp_path / "e", 5), 4, run=not_notarized)


def test_requirement_names_the_team(tmp_path):
    commands = []
    release_update.problem(_app(tmp_path, 5), 4, run=lambda *c: commands.append(c) or (0, ""))
    assert any("F4P3T9JYP2" in part for part in commands[0]) and "--strict" in commands[0]


@pytest.mark.mac
def test_an_ad_hoc_signed_app_is_refused(tmp_path):
    app = _app(tmp_path, 5)
    (app / "Contents" / "MacOS").mkdir()
    exe = app / "Contents" / "MacOS" / "Eclipse"
    exe.write_bytes((b"#!/bin/sh\n"))
    exe.chmod(0o755)
    subprocess.run(["codesign", "--sign", "-", str(app)], check=True, capture_output=True)
    assert "signature" in release_update.problem(app, 4)  # signed, but not by Eclipse's maker


def _fake_open(tmp_path, starts: bool):
    """A stand-in for /usr/bin/open: notes what it opened, and (as a copy that starts does) writes the marker."""
    log, script = tmp_path / "opened.txt", tmp_path / "open.sh"
    marker = tmp_path / "work" / release_update.STARTED
    script.write_text("#!/bin/sh\necho \"$2\" >> " + str(log) + ("\ntouch " + str(marker) if starts else "") + "\n")
    script.chmod(0o755)
    return {"ECLIPSE_OPEN": str(script), "ECLIPSE_SWAP_WAIT": "5", "ECLIPSE_CODESIGN": "/usr/bin/true", "PATH": "/usr/bin:/bin"}, log


@pytest.mark.mac  # (the swap is a Mac shell script)
def test_swap_puts_the_new_copy_in_place(tmp_path, monkeypatch):
    monkeypatch.setattr(release_update, "work_dir", lambda: tmp_path / "work")
    (tmp_path / "work").mkdir()
    current, new = _app(tmp_path / "Applications", 1), _app(tmp_path / "work" / "new", 2)
    command = release_update.swap_command(current, new, pid=999_999)  # (no such process: it's already gone)
    env, opened = _fake_open(tmp_path, starts=True)
    subprocess.run(command, check=True, capture_output=True, env=env)
    assert release_update.build_of(current) == 2 and not new.exists()
    assert release_update.build_of(tmp_path / "work" / "old.app") == 1
    assert opened.read_text().split() == [str(current)]
    release_update.tidy()
    assert not (tmp_path / "work").exists() and current.exists()


@pytest.mark.mac  # (the swap is a Mac shell script)
def test_the_icon_you_picked_goes_with_an_update(tmp_path, monkeypatch):
    """The new copy came with the default icon, and showed it in the Dock until Eclipse was open again."""
    monkeypatch.setattr(release_update, "work_dir", lambda: tmp_path / "work")
    (tmp_path / "work").mkdir()
    current, new = _app(tmp_path / "Applications", 1), _app(tmp_path / "work" / "new", 2)
    info = "00 00 00 00 00 00 00 00 04 00" + " 00" * 22  # (the Finder's "has an icon of its own")
    (current / "Icon\r").write_bytes(b"")
    subprocess.run(["xattr", "-wx", "com.apple.ResourceFork", "01 02 03", str(current / "Icon\r")], check=True)
    subprocess.run(["xattr", "-wx", "com.apple.FinderInfo", info, str(current)], check=True)
    env, _opened = _fake_open(tmp_path, starts=True)
    subprocess.run(release_update.swap_command(current, new, pid=999_999), check=True, capture_output=True, env=env)
    assert release_update.build_of(current) == 2

    def read(name, path):
        return subprocess.run(["xattr", "-px", name, str(path)], check=True, capture_output=True, text=True).stdout.split()
    assert read("com.apple.FinderInfo", current) == info.split()
    assert read("com.apple.ResourceFork", current / "Icon\r") == ["01", "02", "03"]


@pytest.mark.mac  # (the swap is a Mac shell script)
def test_a_new_copy_that_never_starts_is_swapped_back(tmp_path, monkeypatch):
    """One that quit as it opened (as 26.1.3.0 did) left nothing to go back to: its first act was deleting the old
    copy. Not started (and not running) in time, the old copy's put back and opened."""
    monkeypatch.setattr(release_update, "work_dir", lambda: tmp_path / "work")
    (tmp_path / "work").mkdir()
    current, new = _app(tmp_path / "Applications", 1), _app(tmp_path / "work" / "new", 2)
    env, opened = _fake_open(tmp_path, starts=False)
    subprocess.run(release_update.swap_command(current, new, pid=999_999), check=True, capture_output=True, env=env)
    assert release_update.build_of(current) == 1  # (the old one, back)
    assert opened.read_text().split() == [str(current), str(current)]  # (the new tried, then the old)


@pytest.mark.mac  # (the swap is a Mac shell script)
@pytest.mark.parametrize("still_good", (True, False))
def test_an_update_goes_in_as_you_quit_and_opens_nothing(tmp_path, monkeypatch, still_good):
    """It can wait for days in a folder macOS clears out: checked again, and left out if it isn't whole."""
    monkeypatch.setattr(release_update, "work_dir", lambda: tmp_path / "work")
    (tmp_path / "work").mkdir()
    current, new = _app(tmp_path / "Applications", 1), _app(tmp_path / "work" / "new", 2)
    env, opened = _fake_open(tmp_path, starts=True)
    checker = tmp_path / "codesign.sh"
    checker.write_text(f"#!/bin/sh\necho \"$@\" > {tmp_path}/checked.txt\nexit {0 if still_good else 1}\n")
    checker.chmod(0o755)
    command = release_update.swap_command(current, new, pid=999_999, opening=False)
    subprocess.run(command, check=True, capture_output=True, env={**env, "ECLIPSE_CODESIGN": str(checker)})
    assert release_update.build_of(current) == (2 if still_good else 1) and not opened.exists()
    asked = (tmp_path / "checked.txt").read_text()
    assert verified.TEAM_ID in asked and str(new) in asked


@pytest.mark.mac  # (the swap is a Mac shell script)
def test_eclipse_opened_again_while_an_update_goes_in_is_left_alone(tmp_path, monkeypatch):
    """The signature check takes seconds: Eclipse opened from the Dock meanwhile was moved out from under itself."""
    monkeypatch.setattr(release_update, "work_dir", lambda: tmp_path / "work")
    (tmp_path / "work").mkdir()
    current, new = _app(tmp_path / "Applications", 1), _app(tmp_path / "work" / "new", 2)
    program = current / "Contents" / "running.sh"
    program.write_text("sleep 6\n")
    env, opened = _fake_open(tmp_path, starts=True)
    checker = tmp_path / "codesign.sh"  # (as slow as the real one, with Eclipse opened while it looks)
    checker.write_text(f"#!/bin/sh\n/bin/sh '{program}' >/dev/null 2>&1 &\nsleep 0.5\n")
    checker.chmod(0o755)
    command = release_update.swap_command(current, new, pid=999_999, opening=False)
    subprocess.run(command, check=True, env={**env, "ECLIPSE_CODESIGN": str(checker)}, stdout=subprocess.DEVNULL)
    assert release_update.build_of(current) == 1 and release_update.build_of(new) == 2 and not opened.exists()
    assert [p.name for p in current.parent.iterdir()] == ["Eclipse.app"]


@pytest.mark.mac  # (the swap is a Mac shell script)
def test_a_new_copy_that_cant_be_brought_over_leaves_the_app_as_it_was(tmp_path, monkeypatch):
    monkeypatch.setattr(release_update, "work_dir", lambda: tmp_path / "work")
    (tmp_path / "work").mkdir()
    current = _app(tmp_path / "Applications", 1)
    env, opened = _fake_open(tmp_path, starts=True)
    command = release_update.swap_command(current, tmp_path / "work" / "gone" / "Eclipse.app", pid=999_999)
    subprocess.run(command, check=True, capture_output=True, env=env)
    assert release_update.build_of(current) == 1 and opened.read_text().split() == [str(current)]
    assert [p.name for p in current.parent.iterdir()] == ["Eclipse.app"]


def test_a_release_copy_asks_github_releases(tmp_path, monkeypatch):
    from browser import self_update
    app = _app(tmp_path, 1)
    code = app / "Contents" / "Resources" / "app"
    code.mkdir(parents=True)
    monkeypatch.setattr(self_update, "REPO", code)
    monkeypatch.setattr(release_update, "inspect", lambda bundle: {"state": "current", "asked": bundle})
    assert self_update.release_bundle() == app and self_update.inspect()["asked"] == app


def test_the_update_window_says_what_you_have_briefly():
    from browser.update_window import notes_markdown, you_have
    assert you_have("Eclipse 2026.10.27 (build 202610271716)") == "You have 2026.10.27."
    assert you_have("From source, commit abc1234 (Oct 27)") == "You're running it from source."
    assert notes_markdown({"notes": "- A\n- B"}) == "- A\n- B"
    assert notes_markdown({"subjects": ["Fix", "Feature"], "behind": 5}) == "- Fix\n- Feature\n- …and 3 more"


def test_the_update_window_wording_is_shared_by_its_qt_and_native_pages():
    from browser.update_window import about_text, notes_markdown, status_view
    found = {"build": 1, "version": "Eclipse 26.1.3.0", "size": 168_000_000}
    assert about_text(found, "From source, commit abc (Oct 27)") == (
        "Eclipse 26.1.3.0 · 168 MB. You're running it from source. Your tabs come back after the restart.")
    assert about_text({"behind": 1}, "From source, commit abc (Oct 27)").startswith("1 new change on GitHub.")
    # (a release's headings as bold lines in Qt's page: full-size ones would outsize "What's new")
    assert notes_markdown({"notes": "### This week\n- A"}) == "**This week**\n- A"
    assert status_view({"state": "downloading", "percent": 40}) == {
        "progress": 40, "busy": True, "can_cancel": True, "can_pause": False, "pause_label": "Pause", "can_wait": False,
        "status": "Downloading… 40%\nEclipse restarts when it's checked and ready."}
    failed = status_view({"state": "failed", "reason": "No room."})
    assert not failed["busy"] and failed["go_label"] == "Try Again" and failed["progress"] is None
    assert status_view({"state": "checking"}) == status_view({"state": "available"}) == {}
    canceled = status_view({"state": "available", "canceled": True})
    assert not canceled["busy"] and not canceled["can_cancel"] and "canceled" in canceled["status"]


@pytest.mark.mac  # (the swap is a Mac shell script)
def test_a_copy_still_running_from_a_path_with_brackets_holds_the_swap_back(tmp_path, monkeypatch):
    """The path was matched as a pattern: "Eclipse (1).app" never matched itself, so a copy still running from there
    (a link clicked in Mail as this one quit) had its folder moved from under it."""
    import time
    monkeypatch.setattr(release_update, "work_dir", lambda: tmp_path / "work")
    (tmp_path / "work").mkdir()
    current = _app(tmp_path / "Applications", 1, name="Eclipse (1).app")
    new = _app(tmp_path / "work" / "new", 2)
    (current / "Contents" / "MacOS").mkdir()
    sleeper = current / "Contents" / "MacOS" / "Eclipse"
    sleeper.write_text("#!/bin/sh\nsleep 30\n")
    sleeper.chmod(0o755)
    running = subprocess.Popen([str(sleeper)])
    time.sleep(0.3)
    try:
        env, opened = _fake_open(tmp_path, starts=True)
        env["ECLIPSE_QUIT_WAIT"] = "2"
        subprocess.run(release_update.swap_command(current, new, pid=999_999), check=True, capture_output=True,
                       env=env, timeout=20)
        assert release_update.build_of(current) == 1 and new.exists()  # (left as it was)
        assert not opened.exists()  # (and nothing opened: the running copy is this account's)
    finally:
        running.kill()

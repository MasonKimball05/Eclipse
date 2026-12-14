"""What a launch does quickly (measured: 26.1.7.1)."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

BROWSER = Path(__file__).resolve().parents[1] / "browser"


def test_every_icon_is_from_a_set_thats_loaded(qapp):
    """Only two of qtawesome's twelve fonts are loaded: an icon from another would raise as it's drawn."""
    import qtawesome as qta
    from browser.icons import ICON_SETS, SYMBOLS
    sets = {"fa5", "fa5s", "fa5b", "fa6", "fa6s", "fa6b", "ei", "mdi", "mdi6", "ph", "ri", "msc"}
    used = set(SYMBOLS)
    for path in BROWSER.rglob("*.py"):
        used |= {m[0] for m in re.findall(r"""["'](((?:%s))\.[a-z][a-z0-9-]+)["']""" % "|".join(sets),
                                          path.read_text(encoding="utf-8"))}
    assert len(used) > 100
    assert {name.split(".")[0] for name in used} <= set(ICON_SETS)
    for name in used:
        assert not qta.icon(name).isNull(), name
    assert set(qta._instance().charmap) == set(ICON_SETS)


def test_block_lists_are_read_back_as_they_were_until_one_changes(tmp_path):
    from browser.adblock import PARSED, read_lists
    one, two = tmp_path / "one.txt", tmp_path / "two.txt"
    assert read_lists([one, two]) == set() and not (tmp_path / PARSED).exists()
    one.write_text("0.0.0.0 ads.example.com\n# a note\n")
    two.write_text("tracker.net\n")
    sites = {"ads.example.com", "tracker.net"}
    assert read_lists([one, two]) == sites
    kept = (tmp_path / PARSED).read_text()
    assert read_lists([one, two]) == sites
    # It's the kept one that's read, not the lists again
    (tmp_path / PARSED).write_text(kept + "\nkept.example")
    assert read_lists([one, two]) == sites | {"kept.example"}
    two.write_text("tracker.net\nanother.net\n")  # (a new list: read afresh)
    assert read_lists([one, two]) == sites | {"another.net"}
    two.unlink()
    assert read_lists([one, two]) == {"ads.example.com"}
    for damage in (b"", b"\xff\xfe\x00", b"read 1 something else\nnot.this"):
        (tmp_path / PARSED).write_bytes(damage)
        assert read_lists([one]) == {"ads.example.com"}


@pytest.mark.mac
@pytest.mark.skipif(sys.platform != "darwin", reason="a Mac's hardware id")
def test_this_macs_id_is_the_one_ioreg_says():
    """Asked of the system, not ioreg: the same id, or sync would take this Mac for another one."""
    from browser.sync import machine_id
    out = subprocess.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], capture_output=True, text=True).stdout
    assert machine_id() == re.search(r'"IOPlatformUUID" = "([^"]+)"', out).group(1)


@pytest.mark.mac
@pytest.mark.skipif(sys.platform != "darwin", reason="a Mac's certificates")
def test_the_certificates_are_read_without_holding_the_app_up():
    """In a process of its own: they're read once each. Through PyQt the main thread waited all the while."""
    script = """
import threading, time
import browser.app as app
from PyQt6.QtNetwork import QSslConfiguration
thread = threading.Thread(target=app._ready_network)
last = time.perf_counter(); worst = 0
thread.start()
while thread.is_alive():
    now = time.perf_counter(); worst = max(worst, now - last); last = now
start = time.perf_counter()
found = len(QSslConfiguration.defaultConfiguration().caCertificates())
print(round(worst * 1000), round((time.perf_counter() - start) * 1000), found)
"""
    runs = []
    for _ in range(3):  # (a busy machine can hold any one run up; held up by this, every one would be)
        out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, cwd=BROWSER.parent)
        assert out.returncode == 0, out.stderr[-500:]
        waited, after, found = map(int, out.stdout.split())
        runs.append((waited, after, found))
        if waited < 60 and after < 40 and found > 10:
            return
    raise AssertionError(runs)


@pytest.mark.mac
@pytest.mark.skipif(sys.platform != "darwin", reason="macOS's permissions")
def test_what_macos_allows_can_be_read_without_asking(qapp):
    from browser import mac_permissions as permissions
    for kind in permissions.KINDS:
        assert permissions.status(kind) in (permissions.ALLOWED, permissions.DENIED, permissions.NOT_ASKED)

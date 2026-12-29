"""Linux updates are signed: made by tools/sign_linux.py, checked by browser/linux_update.py."""
import base64
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sign_linux  # noqa: E402

from browser import linux_update as lu, update_key  # noqa: E402

BUILD = 202701031200


@pytest.fixture
def key(monkeypatch):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    secret = base64.b64encode(Ed25519PrivateKey.generate().private_bytes_raw()).decode()
    monkeypatch.setattr(update_key, "KEYS", (sign_linux._public(secret),))
    monkeypatch.setattr(sign_linux, "_kept", lambda *_a: secret)
    return secret


@pytest.fixture
def released(tmp_path, key):
    """A release as GitHub says it, its files, and a copy of Eclipse to update."""
    archive = tmp_path / lu.ARCHIVE
    archive.write_bytes(b"the source")
    beside = sign_linux.signed(archive, BUILD, "26.1.11.0", key)
    home = tmp_path / "Eclipse"
    home.mkdir()
    release = {"tag_name": f"release-{BUILD}", "name": "Eclipse 26.1.11.0", "body": "", "assets": [
        {"name": name, "browser_download_url": f"https://github.example/{name}"} for name in (lu.ARCHIVE, lu.SIGNED)]}
    return SimpleNamespace(release=release, beside=beside, home=home, look=lambda: lu.inspect(
        home, fetch=lambda url: beside if url.endswith(lu.SIGNED) else release))


def test_a_signed_one_is_offered(released):
    found = released.look()
    assert found["state"] == "available" and found["url"].endswith(lu.ARCHIVE) and found["size"] == 10 and len(found["sha256"]) == 64


@pytest.mark.parametrize("change", ["signature", "words", "another build", "another key", "missing", "nothing"])
def test_any_other_isnt(released, monkeypatch, change):
    if change == "signature":
        released.beside["signature"] = base64.b64encode(b"x" * 64).decode()
    elif change == "words":
        released.beside["signed"] = released.beside["signed"].replace('"size": 10', '"size": 11')
    elif change == "another build":  # (an old release's files, put on a newer one)
        released.release["tag_name"] = f"release-{BUILD + 1}"
    elif change == "another key":
        monkeypatch.setattr(update_key, "KEYS", (base64.b64encode(b"k" * 32).decode(),))
    elif change == "missing":
        released.release["assets"].pop()
    else:
        released.beside.clear()
    found = released.look()
    assert found["state"] == "blocked" and "won't put it in" in found["reason"]


def test_a_source_thats_not_the_one_signed_for_isnt_put_in(released, tmp_path):
    to = tmp_path / "came.tar.gz"
    to.write_bytes(b"something else")
    download = SimpleNamespace(to=to, found=released.look(), fetch=lambda: None, check=lambda: None, phase="")
    assert lu.prepare(download, released.home) == (None, "What came isn't what was signed for, so it wasn't put in. Try again in a while.")
    assert not to.exists()


def test_a_release_without_the_key_stops_before_anythings_published(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(update_key, "KEYS", ())
    assert sign_linux.pack("HEAD", BUILD, "1", tmp_path) == [] and "no signing key yet" in capsys.readouterr().out
    monkeypatch.setattr(update_key, "KEYS", (base64.b64encode(b"k" * 32).decode(),))
    monkeypatch.setattr(sign_linux, "_kept", lambda *_a: "")
    with pytest.raises(SystemExit, match="Nothing was published"):
        sign_linux.pack("HEAD", BUILD, "1", tmp_path)


def test_the_source_as_its_packed_is_one_that_goes_in(tmp_path, key):
    if subprocess.run(["git", "rev-parse", "HEAD"], cwd=sign_linux.ROOT, capture_output=True).returncode:
        pytest.skip("not a git checkout")
    archive, beside = sign_linux.pack("HEAD", BUILD, "26.1.11.0", tmp_path)
    assert lu.checked(json.loads(beside.read_text()), BUILD)["size"] == archive.stat().st_size
    new = lu.unpack(archive, tmp_path / "in")
    assert new is not None and (new / "browser" / "app.py").is_file()


def test_the_key_is_made_once_and_its_public_half_written_down(tmp_path, monkeypatch, capsys):
    kept = []
    monkeypatch.setattr(sign_linux, "_kept", lambda *_a: kept[0] if kept else "")
    monkeypatch.setattr(sign_linux, "_keep", lambda secret, *_a: kept.append(secret))
    file = tmp_path / "update_key.py"
    file.write_text('# notes\nKEYS: tuple[str, ...] = ("b2xk",)\n')
    sign_linux.make_key(file)
    sign_linux.make_key(file)
    made: dict = {}
    exec(file.read_text(), made)
    assert made["KEYS"] == (sign_linux._public(kept[0]), "b2xk") and len(kept) == 1
    assert kept[0] not in file.read_text() + capsys.readouterr().out  # (the private half: nowhere but the Keychain)

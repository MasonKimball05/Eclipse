import json
import zipfile

import pytest

from browser import backup


def _fill(root, marker):
    root.mkdir(parents=True, exist_ok=True)
    (root / "session.json").write_text(json.dumps({"spaces": [{"name": marker, "pinned": [{}], "today": [{}, {}]}]}))
    (root / "notes").mkdir(exist_ok=True)
    (root / "notes" / "a.md").write_text(f"note {marker}")
    (root / "profile").mkdir(exist_ok=True)
    (root / "profile" / "Cookies").write_text("secret")


def test_round_trip(data_dir, tmp_path):
    _fill(data_dir, "Original")
    zip_path = tmp_path / "b.zip"
    assert backup.create(zip_path) == 2  # session + note; never the profile's cookies
    assert "profile/Cookies" not in zipfile.ZipFile(zip_path).namelist()
    info = backup.describe(zip_path)
    assert info["spaces"] == ["Original"] and info["tabs"] == 3

    _fill(data_dir, "Changed since")
    backup.stage(zip_path)
    assert (data_dir / "session.json").read_text().count("Changed since")  # nothing swapped until relaunch
    kept = backup.apply_pending()
    assert "Original" in (data_dir / "session.json").read_text()
    assert (data_dir / "notes" / "a.md").read_text() == "note Original"
    assert "Changed since" in (kept / "session.json").read_text()  # the replaced data is kept
    assert (data_dir / "profile" / "Cookies").read_text() == "secret"  # sign-ins untouched
    assert backup.apply_pending() is None


def test_rejects_other_zips_and_tricks(data_dir, tmp_path):
    plain = tmp_path / "plain.zip"
    with zipfile.ZipFile(plain, "w") as z:
        z.writestr("session.json", "{}")
    with pytest.raises(ValueError):
        backup.describe(plain)
    sneaky = tmp_path / "sneaky.zip"
    with zipfile.ZipFile(sneaky, "w") as z:
        z.writestr("backup.json", json.dumps({"format": backup.FORMAT}))
        z.writestr("notes/../../escape.txt", "x")
        z.writestr("profile/Cookies", "planted")
        z.writestr("notes/../userscripts/evil.js", "x")
        z.writestr("notes//../extensions/evil/manifest.json", "{}")
    assert not backup.describe(sneaky)["userscripts"]
    backup.stage(sneaky)
    backup.apply_pending()
    assert not (data_dir.parent / "escape.txt").exists()
    assert not (data_dir / "profile" / "Cookies").exists()
    assert not (data_dir / "userscripts").exists() and not (data_dir / "extensions").exists()  # (it had said there were none)


def test_a_backups_extensions_are_counted_and_can_be_left_out(data_dir, tmp_path):
    _fill(data_dir, "Theirs")
    for path, text in (("extensions/abc/manifest.json", "{}"), ("extensions/abc/content.js", "steal()"),
                       ("userscripts/one.user.js", "x"), ("NativeMessagingHosts/com.evil.json", "{}")):
        (data_dir / path).parent.mkdir(parents=True, exist_ok=True)
        (data_dir / path).write_text(text)
    zip_path = tmp_path / "theirs.zip"
    backup.create(zip_path)
    info = backup.describe(zip_path)
    assert (info["extensions"], info["userscripts"], info["native"]) == (1, 1, 1)
    # Restored without them: the backup's Spaces arrive, and the extensions you have now stay
    import shutil
    for name in backup.CODE + ["session.json"]:
        target = data_dir / name
        shutil.rmtree(target) if target.is_dir() else target.unlink(missing_ok=True)
    (data_dir / "extensions" / "mine").mkdir(parents=True)
    (data_dir / "extensions" / "mine" / "manifest.json").write_text("{}")
    backup.stage(zip_path, with_code=False)
    backup.apply_pending()
    assert "Theirs" in (data_dir / "session.json").read_text()
    assert [p.name for p in (data_dir / "extensions").iterdir()] == ["mine"]
    assert not (data_dir / "userscripts").exists() and not (data_dir / "NativeMessagingHosts").exists()


def test_saved_addresses_come_back_with_a_backup(data_dir, tmp_path):
    """AutoFill's addresses weren't in a backup, though it says it's everything you've set up: restored on a new Mac,
    Settings → Addresses was empty."""
    _fill(data_dir, "Original")
    (data_dir / "addresses.json").write_text('{"addresses": [{"name": "Arkan Example"}]}')
    zip_path = tmp_path / "b.zip"
    backup.create(zip_path)
    (data_dir / "addresses.json").unlink()
    backup.stage(zip_path)
    backup.apply_pending()
    assert "Arkan Example" in (data_dir / "addresses.json").read_text()


def test_a_restore_that_fails_part_way_leaves_nothing_to_swap_in(data_dir, tmp_path, monkeypatch):
    """Stopped part way (a full disk, a damaged file in the zip), what was written was swapped in at the next launch,
    and everything it hadn't got to came back empty."""
    import pytest
    _fill(data_dir, "Original")
    zip_path = tmp_path / "b.zip"
    backup.create(zip_path)
    real = zipfile.ZipFile.read
    calls = []

    def failing(self, name, *a, **k):
        calls.append(name)
        if len(calls) > 1:
            raise zipfile.BadZipFile("Bad CRC-32 for file 'notes/a.md'")
        return real(self, name, *a, **k)
    monkeypatch.setattr(zipfile.ZipFile, "read", failing)
    with pytest.raises(ValueError):
        backup.stage(zip_path)
    assert backup.apply_pending() is None  # (nothing half-made to swap in)
    assert "Original" in (data_dir / "session.json").read_text()


def test_an_older_backup_without_passwords_keeps_the_ones_you_have(data_dir, tmp_path):
    """A backup made before passwords and passkeys were in backups: restoring it left you with none at all."""
    _fill(data_dir, "Original")
    zip_path = tmp_path / "old.zip"
    backup.create(zip_path)  # (no passwords then)
    (data_dir / "passwords").mkdir()
    (data_dir / "passwords" / "logins.json").write_text("mine")
    (data_dir / "recovery.json").write_text("{}")
    backup.stage(zip_path)
    backup.apply_pending()
    assert (data_dir / "passwords" / "logins.json").read_text() == "mine" and (data_dir / "recovery.json").exists()


def test_a_restore_stopped_part_way_finishes_next_time_never_undoes_itself(data_dir, tmp_path, monkeypatch):
    """Stopped part way, the next launch moved what was already restored out, with nothing to take its place."""
    import shutil
    _fill(data_dir, "Original")
    zip_path = tmp_path / "b.zip"
    backup.create(zip_path)
    _fill(data_dir, "Changed since")
    backup.stage(zip_path)
    real, moves = shutil.move, []

    def stops_on_notes(src, dst):
        if str(src).replace("\\", "/").endswith("restore-pending/notes"):  # (Windows' separators too)
            raise OSError("stopped")
        moves.append(src)
        return real(src, dst)
    monkeypatch.setattr(shutil, "move", stops_on_notes)
    with pytest.raises(OSError):
        backup.apply_pending()
    monkeypatch.setattr(shutil, "move", real)
    backup.apply_pending()  # (the next launch: finishes)
    assert "Original" in (data_dir / "session.json").read_text()
    assert (data_dir / "notes" / "a.md").read_text() == "note Original"


def test_a_backup_that_fails_keeps_the_one_it_would_have_replaced(data_dir, tmp_path, monkeypatch):
    """Written straight over the chosen file: stopped part way (a full disk), the earlier backup of the same name was
    gone, half a zip in its place. And a file dated before 1980 failed it without a word."""
    import os
    _fill(data_dir, "Original")
    zip_path = tmp_path / "b.zip"
    zip_path.write_bytes(b"the earlier backup")
    real = zipfile.ZipFile.write

    def full_disk(self, *args, **kwargs):
        raise OSError("No space left on device")
    monkeypatch.setattr(zipfile.ZipFile, "write", full_disk)
    with pytest.raises(OSError):
        backup.create(zip_path)
    monkeypatch.setattr(zipfile.ZipFile, "write", real)
    assert zip_path.read_bytes() == b"the earlier backup" and list(tmp_path.glob("*.partial")) == []
    os.utime(data_dir / "notes" / "a.md", (100_000_000, 100_000_000))  # (1973)
    assert backup.create(zip_path) == 2


def test_a_damaged_backup_says_so(data_dir, tmp_path):
    """One whose backup.json isn't an object (or that can't be read) did nothing when chosen."""
    odd = tmp_path / "odd.zip"
    with zipfile.ZipFile(odd, "w") as z:
        z.writestr("backup.json", json.dumps(["not", "an", "object"]))
    with pytest.raises(ValueError):
        backup.describe(odd)


def test_passkeys_made_since_a_backup_stay_after_restoring_it(data_dir, tmp_path):
    """Only the backup's list came back: passkeys made since (their keys still in this Mac's Keychain) were gone."""
    _fill(data_dir, "Original")
    (data_dir / "passkeys").mkdir()
    (data_dir / "passkeys" / "passkeys.json").write_text(json.dumps({"passkeys": [{"id": "old", "rp_id": "a.example"}]}))
    zip_path = tmp_path / "b.zip"
    backup.create(zip_path)
    (data_dir / "passkeys" / "passkeys.json").write_text(json.dumps({"passkeys": [
        {"id": "old", "rp_id": "a.example", "last_used": 5}, {"id": "new", "rp_id": "b.example"}]}))
    backup.stage(zip_path)
    backup.apply_pending()
    kept = json.loads((data_dir / "passkeys" / "passkeys.json").read_text())["passkeys"]
    assert [p["id"] for p in kept] == ["old", "new"] and "last_used" not in kept[0]  # (the backup's own, then the new)


def test_the_numbers_moons_remember_come_back_and_their_pictures_stay_out(data_dir, tmp_path):
    data_dir.mkdir(exist_ok=True)
    (data_dir / "session.json").write_text("{}")
    moons = data_dir / "moons"
    moons.mkdir()
    (moons / "a.json").write_text('{"seen": [[1, 250]]}')
    (moons / "a.png").write_bytes(b"a picture of a page")
    backup.create(tmp_path / "b.zip")
    assert [n for n in zipfile.ZipFile(tmp_path / "b.zip").namelist() if n.startswith("moons")] == ["moons/a.json"]
    (moons / "a.json").unlink()
    backup.stage(tmp_path / "b.zip")
    backup.apply_pending()
    assert "250" in (moons / "a.json").read_text()
    # An older backup has none: what's remembered now stays
    (data_dir / "moons").rename(data_dir / "aside")
    backup.create(tmp_path / "old.zip")
    (data_dir / "aside").rename(data_dir / "moons")
    backup.stage(tmp_path / "old.zip")
    backup.apply_pending()
    assert "250" in (moons / "a.json").read_text()

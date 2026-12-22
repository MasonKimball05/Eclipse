# The icon picked in Settings, on the app itself (brand.keep_icon): what the Dock shows while Eclipse is closed.

import plistlib
import subprocess
import sys

import pytest

from browser import brand, macos, storage, verified


@pytest.mark.skipif(sys.platform != "darwin", reason="the Dock's")
def test_the_icon_you_pick_goes_on_the_app(window, tmp_path, monkeypatch):
    app = tmp_path / "Eclipse.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "test.eclipse"}))
    monkeypatch.setattr(verified, "app_bundle", lambda path=None: app)
    monkeypatch.setattr(macos, "is_built_app", lambda: True)
    icon, record, wrote = app / "Icon\r", storage.data_dir() / brand.KEPT_ICON, []
    really = macos.set_file_icon
    monkeypatch.setattr(macos, "set_file_icon", lambda path, png: wrote.append(png is not None) or really(path, png))
    try:
        brand.keep_icon({})
        assert not icon.exists() and not wrote  # (the default: the app has it already)
        brand.keep_icon({brand.SETTING: "violet"}, picked=True)
        assert icon.exists() and wrote == [True]
        assert "com.apple.FinderInfo" in subprocess.run(["xattr", str(app)], capture_output=True, text=True).stdout
        brand.keep_icon({brand.SETTING: "violet"})
        assert wrote == [True]  # (there already: left alone at each start)
        brand.keep_icon({brand.SETTING: "cyan"})
        assert wrote == [True, True]
        icon.unlink()  # (a copy put there from the installer has none)
        brand.keep_icon({brand.SETTING: "cyan"})
        assert icon.exists()
        brand.keep_icon({}, picked=True)
        assert not icon.exists()
        really(app, bytes(_png()))  # (one you've put on it yourself, in Get Info)
        brand.keep_icon({brand.SETTING: "cyan"})
        brand.keep_icon({})
        assert icon.exists() and wrote == [True, True, True, False]
    finally:
        record.unlink(missing_ok=True)


def _png():
    from PyQt6.QtCore import QBuffer
    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    brand.icon_image(64).save(buffer, "PNG")
    return buffer.data()

# How each page Moon last looked, kept so that when Eclipse opens (or you come back to a Space) it's there at once while its
# page loads, and so its card on the start page has a picture. In a folder only your account can open; a Moon's goes when
# the Moon does, and all of them when you clear your history.

import hashlib

from PyQt6.QtGui import QImage, QPixmap

from . import storage

FOLDER, RATIO = "moons", "ratio"


class Looks:
    def __init__(self):
        self.held = {}  # {id: the picture of a hidden one, for its card}

    @staticmethod
    def _path(moon_id):
        # (a name of its own: an id comes from the settings, which could say anything)
        return storage.data_dir() / FOLDER / (hashlib.sha256(moon_id.encode()).hexdigest()[:32] + ".png")

    def save(self, moon_id, picture: QPixmap):
        if picture.isNull():
            return
        image = picture.toImage()
        image.setText(RATIO, str(picture.devicePixelRatio()))
        try:
            folder = storage.private_folder(self._path(moon_id).parent)
            fresh = folder / "new.png"
            fresh.touch(mode=0o600)
            if image.save(str(fresh), "PNG"):
                fresh.replace(self._path(moon_id))
        except OSError:
            pass  # (no room for it, say: it's only a picture)

    def load(self, moon_id) -> QPixmap | None:
        if moon_id in self.held:
            return self.held[moon_id]
        image = QImage(str(self._path(moon_id)))
        if image.isNull():
            return None
        picture = QPixmap.fromImage(image)
        try:
            picture.setDevicePixelRatio(min(max(float(image.text(RATIO)), 1.0), 4.0))
        except ValueError:
            pass
        return picture

    def hold(self, moon_id, picture):
        """(It's hidden: its card is drawn often.)"""
        self.held[moon_id] = picture
        self.save(moon_id, picture)

    def forget(self, moon_id):
        self.held.pop(moon_id, None)
        self._path(moon_id).unlink(missing_ok=True)

    def tidy(self, ids=()):
        """Only those of these Moons."""
        self.held = {key: picture for key, picture in self.held.items() if key in ids}
        folder, keep = storage.data_dir() / FOLDER, {self._path(key).name for key in ids}
        if folder.is_dir():
            for path in folder.glob("*.png"):
                if path.name not in keep:
                    path.unlink(missing_ok=True)

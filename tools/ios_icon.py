# Eclipse's icon for iPhone and iPad, from the same drawing as the Mac's (browser/brand.py): the night sky out to the
# edges, as iOS rounds the corners itself and wants no see-through part.
#   python tools/ios_icon.py        (again only if the icon's drawing changes; its picture is kept in git)

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "native" / "EclipseApp" / "Sources" / "Assets.xcassets" / "AppIcon.appiconset" / "icon.png"


def main():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtCore import QRect
    from PyQt6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter

    from browser.brand import LOOK, LOOKS, icon_image
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 (needed for painting)
    sky = LOOKS[LOOK]["sky"]
    image = QImage(1024, 1024, QImage.Format.Format_RGB32)  # (no see-through: the App Store refuses one)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    shade = QLinearGradient(0, 0, 1024, 1024)
    shade.setColorAt(0, QColor(sky[0]))
    shade.setColorAt(1, QColor(sky[1]))
    painter.fillRect(image.rect(), shade)
    # (the Mac's tile has a margin round it: that much larger here)
    painter.drawImage(QRect(-124, -124, 1272, 1272), icon_image(2048, LOOK, tile=False))
    painter.end()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(str(OUT))


if __name__ == "__main__":
    main()

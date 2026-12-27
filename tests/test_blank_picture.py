"""A page's picture taken before it had drawn isn't kept (tab_preview.blank)."""

from PyQt6.QtGui import QColor, QPainter, QPixmap


def _page(color, words=""):
    picture = QPixmap(520, 325)
    picture.fill(QColor(color))
    if words:
        p = QPainter(picture)
        p.setPen(QColor("#555"))
        p.drawText(12, 24, words)
        p.end()
    return picture


def test_only_a_picture_all_one_color_is_blank():
    from browser.tab_preview import blank
    assert blank(QPixmap())
    assert blank(_page("#1c1c1f")) and blank(_page("white"))
    assert not blank(_page("white", "Hi")) and not blank(_page("#1c1c1f", "Hello"))

"""The buttons on a tab's hover card (pin, Split View, Ask), and a Favorite's own card."""

import os

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF
from PyQt6.QtGui import QEnterEvent

from live_helpers import open_page, pause, wait_until


@pytest.fixture
def pointer(window, monkeypatch):
    from browser.tab_preview import TabPreview
    at = [QPoint(100, 100)]
    monkeypatch.setattr(TabPreview, "_pointer", staticmethod(lambda: at[0]))
    window.tab_preview.dismiss()
    yield at
    window.tab_preview.dismiss()


def rows(window):
    return {id(r.tab): r for r in window.sidebar.today.rows}


def rest_on(window, row):
    window.tab_preview.hover(row)
    assert wait_until(lambda: window.tab_preview.isVisible() and window.tab_preview._tab is row.tab, 2)


def test_it_stays_on_the_way_over_and_changes_at_once_down_the_list(window, site, pointer):
    a, b, _on = (open_page(window, f"{site}/index.html?{i}") for i in range(3))
    preview, row = window.tab_preview, rows(window)
    rest_on(window, row[id(a)])
    if folder := os.environ.get("ECLIPSE_CARD_SHOT"):
        pause(0.6)
        window.grab().save(folder)
    pointer[0] = QPoint(103, 134)  # (down)
    preview.leave(row[id(a)])
    preview.hover(row[id(b)])
    assert preview._tab is b
    pointer[0] = QPoint(160, 120)  # (across, over the one above on the way)
    preview.leave(row[id(b)])
    preview.hover(row[id(a)])
    assert preview._tab is b and preview.isVisible()
    preview.leave(row[id(a)])
    preview.enterEvent(None)
    pause(0.5)
    assert preview._tab is b and preview.isVisible()  # (the pointer's on it)
    preview.leaveEvent(None)
    assert wait_until(lambda: not preview.isVisible(), 2)


def test_leaving_by_the_edge_beside_it(window, site, pointer):
    a, _on = open_page(window, f"{site}/index.html?edge"), open_page(window, f"{site}/links.html")
    preview, row = window.tab_preview, rows(window)[id(a)]
    pause(0.3)  # (the sidebar laid out)
    edge = row.mapToGlobal(QPoint(row.width(), row.height() // 2))
    pointer[0] = edge - QPoint(3, 0)
    rest_on(window, row)
    pointer[0] = edge + QPoint(4, 0)
    preview.leave(row)
    assert preview.isVisible() and preview._grace.isActive()  # (a moment to get there)
    assert wait_until(lambda: not preview.isVisible(), 2)


def test_its_buttons(window, site, pointer, monkeypatch):
    a, on = open_page(window, f"{site}/index.html?a"), open_page(window, f"{site}/links.html")
    preview = window.tab_preview
    menu = window.pin_menu(a)
    says = [x.text() for x in menu.actions()]
    assert says[:3] == ["Pin Tab", "Add to Favorites", "Move to Folder"]
    rest_on(window, rows(window)[id(a)])
    preview.split_btn.click()
    assert wait_until(lambda: window.store.split_of(on) and a in window.store.split_of(on), 2) and not preview.isVisible()
    window.remove_from_split(a)
    window.activate_tab(on)
    pause(0.5)
    chat = window.feature("page_chat")
    opened = []
    monkeypatch.setattr(chat.chat, "toggle", lambda: opened.append(window.current_tab))
    monkeypatch.setattr(chat.chat, "is_open", lambda: False)
    rest_on(window, rows(window)[id(a)])
    preview.ask_btn.click()
    assert opened == [a]


def test_its_pin_menu_opens_and_works(window, site, pointer):
    from PyQt6.QtWidgets import QApplication
    from browser.models import PINNED
    a, _on = open_page(window, f"{site}/index.html?pin"), open_page(window, f"{site}/links.html")
    rest_on(window, rows(window)[id(a)])
    window.tab_preview.pin_btn.click()
    pause(0.3)
    menu = QApplication.activePopupWidget()
    assert menu is not None and menu.isVisible()  # (it stays: nothing else holds it)
    menu.actions()[0].trigger()
    menu.close()
    assert window.store.locate(a)[0] == PINNED


def test_a_hidden_sidebar_stays_while_youre_on_the_card(window, site, pointer, monkeypatch):
    from browser import floating_sidebar
    a, _on = open_page(window, f"{site}/index.html?float"), open_page(window, f"{site}/links.html")
    floating, preview = window.floating_sidebar, window.tab_preview
    window.toggle_sidebar()
    try:
        floating.keep(True)
        assert wait_until(lambda: floating.active and floating.at_rest, 3)
        rest_on(window, rows(window)[id(a)])
        preview.enterEvent(None)

        class Pointer:  # (on the card, well past the sidebar's edge)
            pos = staticmethod(lambda: preview.mapToGlobal(preview.rect().center()))
        monkeypatch.setattr(floating_sidebar, "QCursor", Pointer)
        floating.kept = False
        preview.leave(preview.row)
        pause(floating_sidebar.HIDE_DELAY / 1000 + 0.5)
        assert floating.state == "in" and preview.isVisible()
        preview.leaveEvent(None)
        monkeypatch.setattr(Pointer, "pos", staticmethod(lambda: window.mapToGlobal(QPoint(window.width() - 60, 300))))
        assert wait_until(lambda: floating.state != "in", 3)
    finally:
        monkeypatch.undo()
        floating.finish()
        window.toggle_sidebar()


def test_a_favorite_has_one(window, site, pointer):
    from browser.sidebar_rows import FavoriteTile
    fav, _on = open_page(window, f"{site}/index.html?fav"), open_page(window, f"{site}/links.html")
    window.toggle_favorite(fav)
    try:
        assert wait_until(lambda: any(t.tab is fav for t in window.sidebar.findChildren(FavoriteTile)), 3)
        tile = next(t for t in window.sidebar.findChildren(FavoriteTile) if t.tab is fav)
        tile.enterEvent(QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
        assert wait_until(lambda: window.tab_preview.isVisible() and window.tab_preview._tab is fav, 2)
        assert window.tab_preview.x() > tile.mapTo(window, QPoint(0, 0)).x()
        tile.leaveEvent(QEvent(QEvent.Type.Leave))
        assert wait_until(lambda: not window.tab_preview.isVisible(), 2)
    finally:
        window.toggle_favorite(fav)


def test_a_tab_left_before_its_page_drew_keeps_no_blank_picture(window, site, monkeypatch):
    """⌃Tab and the preview showed a black card for it: they show its icon, or the last picture there was."""
    from PyQt6.QtGui import QColor, QPixmap
    from live_helpers import open_page
    first = open_page(window, f"{site}/article.html")
    second = open_page(window, f"{site}/links.html")
    drawn = QPixmap(1000, 625)
    drawn.fill(QColor("white"))
    monkeypatch.setattr(window, "_left_picture", (second.id, drawn), raising=False)
    window.thumbnails.pop(second.id, None)
    window.activate_tab(first)
    assert second.id not in window.thumbnails
    window.activate_tab(second)
    from PyQt6.QtGui import QPainter
    p = QPainter(drawn)
    p.fillRect(10, 10, 300, 40, QColor("black"))
    p.end()
    window._left_picture = (second.id, drawn)
    window.activate_tab(first)
    assert second.id in window.thumbnails

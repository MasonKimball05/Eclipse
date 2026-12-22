# The card offering your accounts: small, in the page's corner, and there only when there's something to sign in to.
import json

from live_helpers import open_page, pause, run_js, wait_until

PRESS = "document.getElementById('%s').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true})); 1"


def _accounts(site, *names):
    from browser import password_store
    page = site.replace("127.0.0.1", "localhost")
    for at, name in enumerate(names):
        saved = password_store.add(page, name, "not a real one")
        password_store.update(saved["id"], last_used=1000 - at)
    return page


def test_a_front_pages_sign_up_box_gets_no_card(window, site, monkeypatch):
    from test_live import _stand_ins
    _stand_ins(monkeypatch)
    page = _accounts(site, "arkan@example.com")
    tab = open_page(window, page + "/front.html")
    card = lambda: window.passwords.card_for(tab.view)
    pause(0.8)
    assert card() is None
    run_js(tab.view, PRESS % "up-email", world=0)  # (signing up: no account to offer)
    pause(0.5)
    assert card() is None
    window.close_tab(tab)


def test_an_email_box_that_might_be_a_sign_in_offers_once_its_clicked(window, site, site_root, monkeypatch):
    from test_live import _stand_ins
    _stand_ins(monkeypatch)
    page = _accounts(site, "arkan@example.com")
    tab = open_page(window, page + "/front.html")
    card = lambda: window.passwords.card_for(tab.view)
    run_js(tab.view, "document.getElementById('up').remove(); document.body.append('x'); 1", world=0)
    pause(0.8)
    assert card() is None
    run_js(tab.view, PRESS % "plain", world=0)
    assert wait_until(lambda: card() is not None, 3)
    window.close_tab(tab)


def test_the_card_is_small_and_put_away_stays_away_till_you_ask(window, site, monkeypatch):
    from PyQt6.QtWidgets import QPushButton
    from browser.webview import PASSWORD_CALL
    from test_live import _stand_ins
    _stand_ins(monkeypatch)
    page = _accounts(site, "first@example.com", "second@example.com", "third@example.com")
    window.resize(1100, 700)
    tab = open_page(window, page + "/login.html")
    card = lambda: window.passwords.card_for(tab.view)
    assert wait_until(lambda: card() is not None and card().isVisible(), 5)
    shown = card()
    rows = lambda: [b.text() for b in shown.findChildren(QPushButton, "PermissionPick") if not b.isHidden()]
    assert rows() == ["first@example.com"] and shown.more.text() == "2 more"  # (the last one used)
    assert shown.width() <= 290 and shown.height() < 110
    assert shown.x() + shown.width() == shown.host_widget.width() - 12  # (the corner, off the page's middle)
    first = shown.findChildren(QPushButton, "PermissionPick")[0]
    assert first.x() == shown.width() - first.geometry().right() - 1  # (as far from one edge as the other)
    shown.more.click()
    assert rows() == ["first@example.com", "second@example.com", "third@example.com"]
    # Put away: not on this site's next page in this tab either...
    shown.findChild(QPushButton, "PermissionClose").click()
    assert card() is None
    tab.view.reload()
    pause(1.2)
    assert card() is None
    # ...till you click the field, and typing there puts it away again
    run_js(tab.view, PRESS % "user", world=0)
    assert wait_until(lambda: card() is not None, 3)
    window.passwords._said(tab.view, PASSWORD_CALL + json.dumps({"token": window.passwords.token, "kind": "typing"}))
    assert card() is None
    window.close_tab(tab)


def test_the_card_goes_where_you_drag_it_and_the_next_comes_up_there(window, site, monkeypatch):
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QLabel, QPushButton
    from test_live import _stand_ins
    _stand_ins(monkeypatch)
    page = _accounts(site, "first@example.com", "second@example.com", "third@example.com")
    window.resize(1100, 700)
    tab = open_page(window, page + "/login.html")
    card = lambda: window.passwords.card_for(tab.view)
    assert wait_until(lambda: card() is not None and card().isVisible(), 5)
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    settings = window.store.settings

    def drag(widget, by):
        at = QPoint(20, 8)
        QTest.mousePress(widget, left, none, at)
        # (its own position moves along with it: each step is measured from where the card is now)
        goal = widget.mapToGlobal(at) + by
        for part in (0.5, 1.0):
            here = widget.mapToGlobal(at) + (goal - widget.mapToGlobal(at)) * part
            QTest.mouseMove(widget, widget.mapFromGlobal(here))
        QTest.mouseRelease(widget, left, none, widget.mapFromGlobal(goal))
    try:
        shown, home = card(), card().pos()
        drag(shown.findChildren(QLabel)[-1], QPoint(-200, 150))  # (by what it says)
        assert shown.pos() == home + QPoint(-200, 150) and len(settings["offer_card_place"]) == 2
        moved = shown.pos()
        shown.more.click()  # (growing, it stays where it was put)
        assert shown.pos() == moved
        tab.view.reload()
        assert wait_until(lambda: card() is not None and card() is not shown and card().isVisible(), 5)
        shown = card()
        assert (shown.pos() - moved).manhattanLength() <= 2
        drag(shown, QPoint(5000, 5000))  # (never off the page)
        assert shown.geometry().right() < shown.host_widget.width()
        assert shown.geometry().bottom() < shown.host_widget.height()
        QTest.mouseDClick(shown, left, none, QPoint(20, 8))  # (back where it began)
        assert shown.pos() == home and "offer_card_place" not in settings
        row = shown.findChildren(QPushButton, "PermissionPick")[0]
        row.setEnabled(True)
        QTest.mousePress(row, left, none, QPoint(5, 5))  # (a row's for picking, not dragging)
        QTest.mouseMove(row, QPoint(-80, 60))
        assert shown.pos() == home
        QTest.mouseRelease(row, left, none, QPoint(-80, 60))
    finally:
        settings.pop("offer_card_place", None)
        window.close_tab(tab)

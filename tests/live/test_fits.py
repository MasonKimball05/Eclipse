"""What's put over a page fits it, however small the page is: nothing cut off, every button there to press."""
import sys

import pytest
from PyQt6.QtCore import QRect, Qt, QUrl
from PyQt6.QtWebEngineCore import QWebEnginePermission
from PyQt6.QtWidgets import QLabel, QPushButton
from live_helpers import open_page, pause, wait_until

LONG = "https://accounts.a-rather-long-name-for-a-meeting-site.meetings.example.com"
SIZES = [(560, 460), (760, 560), (1100, 760)]
TITLE = "Q&A: How do I keep a very long page title from running into everything beside it? | Example Forum"


def whole(card, page, said):
    """All of the card's in the page, each part in the card with the room it needs, and none over another."""
    assert page.rect().contains(QRect(card.pos(), card.size())), (*said, card.geometry(), page.size())
    parts = [w for w in card.findChildren((QLabel, QPushButton)) if w.isVisibleTo(card)]
    boxes = [(w, QRect(w.mapTo(card, w.rect().topLeft()), w.size())) for w in parts]
    for i, (part, box) in enumerate(boxes):
        assert card.rect().contains(box), (*said, part.text())
        if isinstance(part, QPushButton):
            assert part.width() >= part.sizeHint().width(), (*said, part.text())
        elif part.wordWrap():
            spare = 0 if sys.platform == "darwin" else 1  # (another system's font: its lines' heights are rounded)
            assert part.height() + spare >= part.heightForWidth(part.width()), (*said, part.text(), box)
        for other, its in boxes[i + 1:]:
            assert not box.intersects(its), (*said, part.text(), other.text())


@pytest.mark.parametrize("size", SIZES)
def test_what_a_page_asks_for(window, site, size):
    from browser.external_links import ExternalPrompt
    from browser.permissions import PermissionPrompt
    window.resize(*size)
    pause(0.2)
    view, content = open_page(window, f"{site}/article.html").view, window.content
    kind = QWebEnginePermission.PermissionType
    asks = PermissionPrompt(window.permissions, view, content, QUrl(LONG))
    asks.update_text([kind.MediaAudioVideoCapture, kind.Notifications])
    pause(0.4)
    whole(asks, content, ("permission", size))
    said = asks.text.text().replace("\u200b", "")
    assert QUrl(LONG).host() in said
    asks.deleteLater()
    opens = ExternalPrompt(window.external_links, view, content)
    opens.ask(QUrl("zoommtg://zoom.us/join?confno=123456789012345678901234567890&pwd=abcdefghijk"), LONG, "Zoom", False)
    pause(0.4)
    whole(opens, content, ("app", size))
    window.resize(560, 460)  # (and made smaller while it's up)
    pause(0.3)
    whole(opens, content, ("app, smaller", size))
    opens.closed = True
    opens.deleteLater()


def test_a_page_that_stopped_in_a_narrow_one(window, site, bad_https):
    from browser.cert_errors import CertificateWarning
    from browser.crash import CrashedCard
    window.resize(560, 460)
    pause(0.2)
    view = open_page(window, f"{site}/article.html").view
    card = CrashedCard(view, "killed", window.theme)
    pause(0.1)
    whole(card, view, ("crashed",))
    card.deleteLater()
    view.load(QUrl(f"{bad_https}/links.html"))
    assert wait_until(lambda: view.findChildren(CertificateWarning), 10)
    warning = view.findChildren(CertificateWarning)[0]
    whole(warning.card, warning, ("certificate",))
    warning._show_details()
    pause(0.1)
    whole(warning.card, warning, ("certificate, details",))


@pytest.mark.parametrize("size", SIZES)
def test_a_notice_with_undo(window, size):
    window.resize(*size)
    pause(0.2)
    content, undone = window.content, []
    for words in ("Closed “Links”", f"Closed “{TITLE}”", f"Closed “{TITLE * 4}”", "x" * 400):
        window.real_toast(words, lambda: undone.append(1))
        pause(0.05)
        whole(content.toast, content, (words[:20], size))
        assert content._toast_says == words and content.toast_button.isVisible()
    window.real_toast("Copied link")  # (a short one after: small again)
    pause(0.05)
    assert content.toast.width() < 200 and content.toast.height() < 45
    window.real_toast(f"Closed “{TITLE}”", lambda: undone.append(1))
    window.resize(560, 460)
    pause(0.3)
    whole(content.toast, content, ("made smaller", size))
    content.toast_button.click()
    assert undone == [1]


def test_the_search_panel_is_as_tall_as_what_it_found(window, site):
    for page in ("article", "links", "moon", "long"):
        open_page(window, f"{site}/{page}.html")
    feature = window.feature("search_panel")
    feature.open()
    pause(0.3)
    panel = feature.panel
    tall, foot = panel.height(), panel.geometry().bottom()
    try:
        panel.input.setText("zzzqq")
        pause(0.1)
        assert panel.height() < tall - 100 and abs(panel.geometry().bottom() - foot) <= 1
        assert panel.input.y() < 20 and panel.list.y() - panel.input.geometry().bottom() < 20  # (nothing drifts apart)
        panel.input.setText("")
        pause(0.1)
        assert panel.height() == tall and panel.input.y() < 20
    finally:
        panel.close()


@pytest.mark.parametrize("size", [*SIZES, (1700, 900)])
def test_recent_tabs_and_their_names(window, size):
    from PyQt6.QtCore import QRectF
    from browser.tab_switcher import WORDS_H
    switcher = window.tab_switcher
    switcher.resize(*size)
    for count in (1, 2, 3, 5, 8):
        switcher.tabs = [None] * count
        cards = switcher._layout()
        assert len(cards) == count
        for i, card in enumerate(cards):
            assert QRectF(0, 0, *size).contains(card.adjusted(-18, -18, 18, 18)), (size, count, card)
            assert card.height() - WORDS_H >= 40 and card.width() >= 90, (size, count, card)
            assert not any(card.intersects(other) for other in cards[i + 1:])
    switcher.tabs = []


@pytest.mark.parametrize("dark", [True, False])
def test_the_forms_windows_shows(window, dark):
    """The Qt forms (the Mac draws its own): New Live Folder was wider than most screens, and what you'd chosen in
    Space Rules couldn't be seen."""
    from browser.boosts import Boost, BoostEditor
    from browser.live_folder_dialog import KINDS, LiveFolderDialog
    from browser.space_rules import SpaceRulesDialog
    from browser.theme import make_theme
    was, window.theme = window.theme, make_theme("#7c5cff", dark=dark)
    try:
        form = LiveFolderDialog(window)
        form.show()
        for i, (key, _title, about) in enumerate(KINDS):
            form.kind.setCurrentIndex(i)
            pause(0.05)
            assert form.width() == form.WIDE and form.height() < 560, (key, form.size())
            assert [p.isVisible() for p in form.pages] == [n == i for n in range(len(KINDS))]
            assert form.about.text() == about and form.values()["kind"] == key
            for label in form.findChildren(QLabel):
                if label.isVisible() and label.wordWrap():
                    lines = label.fontMetrics().boundingRect(0, 0, label.width(), 1000, Qt.TextFlag.TextWordWrap,
                                                             label.text()).height()
                    assert 0 <= label.height() - lines < 8, (key, label.text(), label.height(), lines)
        form.kind.setCurrentIndex(form.kind.findData("json"))
        assert not form.json_token.isVisible()
        form.json_auth.setCurrentIndex(form.json_auth.findData("token"))
        assert form.json_token.isVisible() and form.json_header.isVisible()
        form.deleteLater()
        edit = LiveFolderDialog(window, {"kind": "linear", "name": "Mine"}, "Edit “Mine”", "Save")
        assert edit.create.text() == "Save" and edit.windowTitle() == "Edit “Mine”"
        assert edit.kind.currentData() == "linear" and "Kept in" in edit.linear_token.placeholderText()
        edit.deleteLater()

        rule = {"days": [0, 2], "start": "09:00", "end": "17:30", "display": "Studio", "blocked": ["reddit.com"]}
        rules = SpaceRulesDialog(window, window.store.active_space, rule, ["Studio"])
        rules.show()
        pause(0.1)
        assert rules.result_rule() == rule and rules.start.isEnabled() and rules.display.isVisible()
        shot = rules.grab().toImage()
        scale = shot.devicePixelRatio()

        def color(widget):  # (near its edge, clear of its letter)
            at = widget.mapTo(rules, widget.rect().center())
            return shot.pixelColor(round(at.x() * scale), round((at.y() - 11) * scale))
        chosen, other = color(rules.day_buttons[0]), color(rules.day_buttons[1])
        assert chosen != other and other != shot.pixelColor(4, 4)
        for box in (rules.start, rules.end):
            line = box.lineEdit()
            assert line.fontMetrics().horizontalAdvance("12:00 PM") + 4 <= line.width()
        rules.scheduled.setChecked(False)
        assert not rules.start.isEnabled() and "days" not in rules.result_rule()
        rules.deleteLater()
        rules = SpaceRulesDialog(window, window.store.active_space, {}, [])
        rules.show()
        assert not rules.display.isVisible() and not rules.on_display.isVisible()  # (no display to name)
        rules.deleteLater()

        manager = window.feature("boosts").boosts
        boost = BoostEditor(manager, Boost("example.com", zapped=["div.ad"]), window.theme, window)
        boost.show()
        pause(0.1)
        assert boost.zapped.isVisible() and not boost.none.isVisible() and not boost.unzap.isEnabled()
        shot, at = boost.grab().toImage(), boost.zapped.mapTo(boost, boost.zapped.rect().bottomRight())
        inside = shot.pixelColor(round((at.x() - 12) * scale), round((at.y() - 12) * scale))
        assert (inside.lightnessF() < 0.5) == dark, inside.name()  # (it was black in both)
        boost.zapped.setCurrentRow(0)
        assert boost.unzap.isEnabled()
        boost.unzap.click()
        assert boost.none.isVisible() and not boost.zapped.isVisible() and not boost.unzap.isVisible()
        boost.deleteLater()
    finally:
        window.theme = was


def test_find_says_when_there_are_no_matches(window, site):
    open_page(window, f"{site}/article.html")
    window.open_find()
    bar = window.content.find_bar
    bar.input.setText("zzqqx")
    assert wait_until(lambda: bar.count.text() == "No matches", 3)
    pause(0.1)
    assert bar.count.width() >= bar.count.sizeHint().width() and bar.input.width() > 80
    bar.input.setText("ciudad")
    assert wait_until(lambda: "/" in bar.count.text(), 3)
    bar.input.setText("")
    assert wait_until(lambda: bar.count.text() == "", 3)
    bar.open(asking=True)  # (asking Claude: nothing's being looked for)
    bar.input.setText("zzqqx")
    pause(0.4)
    assert bar.count.text() == ""
    bar.dismiss()


def test_a_new_private_window_says_what_private_means(window, site):
    private = window.private.new_window()
    try:
        start = private.start
        for size in ((640, 420), (1100, 760)):
            private.resize(*size)
            pause(0.3)
            assert start.isVisible() and start.size() == private.card.size()
            whole(start, private.card, ("private", size))
        assert not private.hint.isVisible()  # (said once)
        first = private.current
        private.url.setText(f"{site}/links.html")
        private._go()
        assert wait_until(lambda: not start.isVisible(), 3) and private.hint.isVisible()
        assert wait_until(lambda: "links.html" in first.url().toString(), 5)
        assert not first.history().canGoBack()  # (it's no page of the tab's)
        private.new_tab()
        assert start.isVisible()
        private.select(first)
        assert not start.isVisible()
        made = private.new_tab(load=False)  # (a link's page, on its way: never over that)
        assert private.current is made and not start.isVisible()
        private.close_tab(made)
        private.select(private.views[-1])
        assert start.isVisible()
        private.close_tab(private.current)
        assert private.current is first and not start.isVisible()
    finally:
        private.close()

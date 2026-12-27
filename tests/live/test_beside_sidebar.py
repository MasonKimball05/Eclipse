"""What's shown over a page keeps clear of the sidebar out over it, and the window has one set of buttons."""

import ctypes
import sys

import pytest
from PyQt6.QtCore import QPoint, QUrl

from live_helpers import open_page, pause, wait_until


@pytest.fixture
def floating(window, site):
    """The sidebar hidden, and out over a page."""
    window.resize(1100, 720)
    open_page(window, f"{site}/index.html")
    out = window.floating_sidebar
    hidden = window.sidebar.isHidden()
    if not hidden:
        window.toggle_sidebar()
        assert wait_until(lambda: window.sidebar.isHidden(), 3)
    out.edge_touched()
    out.keep(True)
    assert wait_until(lambda: out.at_rest, 3)
    yield out
    window.peek.close_peek(animate=False)
    out.kept = False
    if out.active:
        out.slide_away()
        assert wait_until(lambda: not out.active, 3)
    if not hidden:
        window.toggle_sidebar()
        assert wait_until(lambda: not window.sidebar.isHidden(), 3)
        pause(0.4)


@pytest.fixture
def top_bar(window):
    settings, bar = window.store.settings, window.feature("top_bar")
    before = settings.get("top_bar", False)
    settings["top_bar"] = True
    bar.setting_changed()
    pause(0.4)
    yield bar
    settings["top_bar"] = before
    bar.setting_changed()
    pause(0.3)


def across(window, widget):
    left = widget.mapTo(window.centralWidget(), QPoint(0, 0)).x()
    return left, left + widget.width()


def test_a_links_address_its_preview_and_a_notice_show_beside_it(window, floating):
    content, edge = window.content, window.sidebar.geometry().right()
    content.show_link("https://example.com/a/long/address")
    assert across(window, content.link_label)[0] > edge
    content.show_toast("Closed 3 tabs", lambda: None)
    left, right = across(window, content.toast)
    end = across(window, content)[1]
    assert left > edge and abs((left - edge) - (end - right)) < 24  # (in the middle of what shows)
    content.preview_card.show_for("https://example.com/x")
    content.preview_card.set_content("A linked page", "What it says.")
    content.toast.isVisible() or content.show_toast("Closed 3 tabs", lambda: None)
    assert across(window, content.preview_card)[0] > edge
    # Still up as the sidebar goes, and as it comes back: they move with it
    floating.kept = False
    floating.slide_away()
    middle = lambda: sum(across(window, content.toast)) / 2 - sum(across(window, content)) / 2
    assert abs(middle()) <= 1 and content.link_label.x() == 8 and content.preview_card.x() == 12
    assert wait_until(lambda: not floating.active, 3) and content.covered() == (0, 0)
    floating.keep(True)
    assert content.toast.isVisible() and across(window, content.toast)[0] > edge and content.link_label.x() > 100
    content.preview_card.dismiss()
    content.toast.hide()
    content.show_link("")


@pytest.fixture
def native(window):
    before = window.sidebar.native is not None
    if not before:
        window.sidebar.use_native(True)
    if window.sidebar.native is None:
        pytest.skip("only macOS draws the sidebar over the rest")
    pause(0.4)
    yield window.sidebar.native
    window.peek.close_peek(animate=False)
    if not before:
        window.sidebar.use_native(False)


def test_a_peek_is_beside_the_native_sidebar_and_fits_again_as_it_goes(window, site, native, floating):
    peek = window.peek
    peek.open(window.profile, url=QUrl(f"{site}/article.html"))
    assert wait_until(lambda: peek.card.isVisible() and peek.dim == 1.0, 3)
    wide = peek.card.width()
    assert across(window, peek.card)[0] > window.sidebar.geometry().right()
    floating.kept = False
    floating.slide_away()
    assert wait_until(lambda: not floating.active and peek.card.width() > wide, 3)
    floating.edge_touched()
    assert not floating.active  # (not out over the card)


@pytest.mark.parametrize("side", ["left", "right"])
def test_a_peek_is_beside_the_native_sidebar_on_either_side(window, site, native, side):
    before = "right" if window.sidebar_on_right else "left"
    open_page(window, f"{site}/index.html")
    window.set_sidebar_side(side)
    pause(0.5)
    try:
        peek = window.peek
        peek.open(window.profile, url=QUrl(f"{site}/article.html"))
        assert wait_until(lambda: peek.card.isVisible() and peek.dim == 1.0, 3)
        left, right = across(window, peek.card)
        bar = across(window, window.sidebar)
        assert left > bar[1] if side == "left" else right < bar[0]
    finally:
        window.peek.close_peek(animate=False)
        window.set_sidebar_side(before)
        pause(0.4)


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS's own window buttons")
def test_opening_ask_doesnt_bring_back_macoss_own_buttons(window, site, native, top_bar):
    """macOS lays its title bar out again as the window's smallest size changes, and its own buttons came back, a little
    off Eclipse's: two sets."""
    from browser import macos
    window.resize(1100, 720)
    open_page(window, f"{site}/index.html")
    pause(0.4)
    chat = window.feature("page_chat")
    ns = macos._send(ctypes.c_void_p(int(window.winId())), "window")
    hidden = lambda: all(macos._send(macos._send(ns, "standardWindowButton:", i, argtypes=(ctypes.c_long,)), "isHidden",
                                     restype=ctypes.c_bool) for i in range(3))
    before = macos.traffic_light_frames(window)
    assert hidden()
    chat.toggle()
    pause(1)
    try:
        assert hidden() and macos.traffic_light_frames(window) == before
    finally:
        chat.toggle()
        pause(0.5)
    assert hidden()


@pytest.mark.parametrize("side", ["left", "right"])
def test_the_top_bars_shade_ends_above_ask(window, site, top_bar, side):
    before = "right" if window.sidebar_on_right else "left"
    window.resize(1100, 720)
    open_page(window, f"{site}/index.html")
    window.set_sidebar_side(side)
    chat, root = window.feature("page_chat"), window.centralWidget()
    chat.toggle()
    pause(0.9)
    try:
        page = window.content.mapTo(root, QPoint(0, 0))
        beside = page.x() + window.content.width() + 60 if side == "left" else page.x() - 60
        picture = root.grab()
        ratio = picture.devicePixelRatio()
        picture = picture.toImage()
        def light(y):  # (what most of the line is: some of it could be in Ask's words, which are elsewhere in each font)
            line = [picture.pixelColor(round((beside + x) * ratio), round(y * ratio)).lightness() for x in range(-40, 41)]
            return max(line, key=line.count)
        above, below, further = light(page.y() - 4), light(page.y() + 3), light(page.y() + 160)
        theme = window.theme
        assert below - above > 8 if theme.dark else above - below > 2  # (shaded up to there, on either side)
        assert abs(below - further) <= 4  # (and not past it)
    finally:
        chat.toggle()
        window.set_sidebar_side(before)
        pause(0.4)


def test_the_top_buttons_fade_in_as_the_sidebar_comes_out(window, top_bar, floating, monkeypatch):
    from browser import motion
    buttons, faded = window.feature("space_name").bar_buttons, []
    real = motion.fade
    monkeypatch.setattr(motion, "fade", lambda widget, show, *a, **k: faded.append(widget) or real(widget, show, *a, **k))
    monkeypatch.setattr(motion, "reduced", lambda: False)
    floating.kept = False
    floating.slide_away()
    assert wait_until(lambda: not floating.active, 3) and buttons.house.isHidden()
    floating.keep(True)
    assert wait_until(lambda: floating.at_rest and buttons.house.isVisible(), 3)
    pause(0.3)
    assert buttons.house in faded and buttons.house.graphicsEffect().opacity() == 1.0


def test_a_toast_shows_over_a_peek_and_comes_back_from_it(window, site):
    content, peek = window.content, window.peek
    open_page(window, f"{site}/index.html")
    content.show_toast("Closed 3 tabs", lambda: None)
    peek.open(window.profile, url=QUrl(f"{site}/article.html"))
    assert content.toast.parentWidget() is peek and content.toast.isVisible()
    assert wait_until(lambda: peek.card.isVisible() and peek.dim == 1.0, 3)
    middle = content.toast.geometry().center()
    assert peek.childAt(middle) in (content.toast, *content.toast.findChildren(type(content.toast_text)))
    assert not content.toast.grab().isNull()
    content.show_toast("Copied link")
    assert content.toast.parentWidget() is peek and content.toast_text.text() == "Copied link"
    peek.close_peek(animate=False)
    assert content.toast.parentWidget() is content and content.toast.isVisible()
    assert content.rect().contains(content.toast.geometry())


def test_a_toast_isnt_covered_by_the_page_held_as_you_change_space(window, site, monkeypatch):
    from PyQt6.QtGui import QColor, QPixmap
    from browser import motion
    held, content = [], window.content
    open_page(window, f"{site}/index.html")
    monkeypatch.setattr(motion, "reduced", lambda: False)
    monkeypatch.setattr(motion, "hold_picture", lambda w, rect, picture, *a, **k: held.append(picture) or 7)
    monkeypatch.setattr(motion, "fade_held", lambda *a: None)
    page = QPixmap(content.stack.size())
    page.fill(QColor(255, 0, 255))
    content.toast.hide()
    content.veil(page, None)
    content.show_toast("Moved to Work")
    content.veil(page, None)
    at = content.toast.geometry().center() - content.stack.pos()
    before, after = (picture.toImage().pixelColor(at) for picture in held)
    assert before.alpha() == 255 and after.alpha() == 0
    content.unveil()


def test_a_peeks_page_shows_as_it_changes(window, site):
    """Its card's shadow was a graphics effect: Qt went on showing the page as it first drew."""
    peek = window.peek
    open_page(window, f"{site}/index.html")
    peek.open(window.profile, url=QUrl(f"{site}/article.html"))
    try:
        assert wait_until(lambda: peek.card.isVisible() and peek.dim == 1.0, 3)
        pause(0.8)
        at = peek.view.mapTo(window, QPoint(peek.view.width() - 30, 60))

        def color():
            shot = window.grab()
            return shot.toImage().pixelColor(at * shot.devicePixelRatio()).name()
        assert color() == "#ffffff"
        peek.view.page().runJavaScript("document.body.style.background = '#ffff00'")
        assert wait_until(lambda: color() == "#ffff00", 3)
        inside = [peek.card, *peek.card.findChildren(type(peek.view))]
        while inside[-1] is not window:
            inside.append(inside[-1].parentWidget())
        assert not any(w.graphicsEffect() for w in inside)
    finally:
        peek.close_peek(animate=False)


def test_cards_that_ask_something_keep_clear_of_the_sidebar_and_move_back(window, floating):
    """A site's question was centered on the whole page: its first words were under the sidebar."""
    from PyQt6.QtWebEngineCore import QWebEnginePermission
    from browser.external_links import ExternalPrompt
    from browser.passkeys import PageCard
    from browser.permissions import PermissionPrompt
    content, view = window.content, window.current_tab.view
    window.resize(900, 640)
    asks = PermissionPrompt(window.permissions, view, content, "https://example.com")
    asks.update_text({QWebEnginePermission.PermissionType.Geolocation})
    opens = ExternalPrompt(window.external_links, view, content)
    opens.ask(QUrl("zoommtg://zoom.us/join"), "https://zoom.us", "zoom.us", False)
    says = PageCard(window.passkeys, view, content)
    says._text("Sign in with a passkey?")
    says.place()
    cards = [asks, opens, says]
    try:
        edge = content.covered()[0]
        assert edge > 200
        for card in cards:
            card.place()
            assert card.isVisible() and card.x() >= edge and card.geometry().right() <= content.width(), card
        floating.kept = False
        floating.slide_away()
        assert wait_until(lambda: not floating.active, 3)
        for card in cards:
            assert wait_until(lambda: abs(card.geometry().center().x() - content.width() / 2) <= 2, 1), card
        floating.edge_touched()
        floating.keep(True)
        assert wait_until(lambda: floating.at_rest, 3)
        assert all(card.x() >= edge for card in cards)
    finally:
        for card in cards:
            card.hide()
            card.setParent(None)
            card.deleteLater()


def test_find_keeps_clear_of_a_sidebar_out_on_the_right(window, floating, monkeypatch):
    content = window.content
    window.open_find()
    try:
        assert wait_until(lambda: content.find_bar.y() == content.find_bar.TOP, 2)
        was = content.find_bar.geometry().right()
        monkeypatch.setattr(content, "covered", lambda: (0, 250))
        content.keep_beside_sidebar()
        assert content.find_bar.geometry().right() == was - 250
        monkeypatch.undo()
        content.keep_beside_sidebar()
        assert content.find_bar.geometry().right() == was
    finally:
        content.find_bar.dismiss()

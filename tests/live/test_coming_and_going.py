"""Pages that can't be loaded, and things over a page coming, going and keeping out of each other's way."""
import http.server
import threading

from PyQt6 import sip
from PyQt6.QtCore import QObject, QRect, Qt
from PyQt6.QtTest import QTest

from browser import motion, unreachable
from live_helpers import loaded, open_page, pause, run_js, steady, wait_until


def _card(window, tab):
    return window.unreachable.card(tab.view)


def _closed_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_a_page_that_cant_be_reached_can_be_tried_again(window, site):
    port = _closed_port()
    tab = open_page(window, f"http://127.0.0.1:{port}/", wait=False)
    assert wait_until(lambda: _card(window, tab), 5)
    card = _card(window, tab)
    assert card.title.text().replace("\u200b", "") == f"Nothing's running at 127.0.0.1:{port}"
    assert card.small.text() == "ERR_CONNECTION_REFUSED" and card.search.isHidden()
    assert card.geometry() == tab.view.rect()
    card.again.click()
    assert card.again.text() == "Trying…"
    assert wait_until(lambda: card.again.text() == "Try Again", 5) and _card(window, tab) is card  # (still not there)

    class Hello(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"<h1>here</h1>")  # noqa: E702

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Hello)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        QTest.keyClick(card, Qt.Key.Key_Return)
        assert wait_until(lambda: _card(window, tab) is None, 5)
        assert run_js(tab.view, "document.body.innerText") == "here"
    finally:
        server.shutdown()


def test_the_card_stays_however_late_it_hears_it_failed_again(window, site, monkeypatch):
    """On a busy computer the card went, Chromium's own page flashed up, and a new card came."""
    from PyQt6.QtCore import QUrl
    tab = open_page(window, f"http://127.0.0.1:{_closed_port()}/", wait=False)
    assert wait_until(lambda: _card(window, tab), 5)
    card = _card(window, tab)
    window.unreachable._coming(tab.view)  # (coming in, and nothing said of it yet)
    assert card.going.isActive()
    pause(0.8)
    assert not card.going.isActive() and _card(window, tab) is card and card.isVisible()
    tab.view.load(QUrl(f"{site}/index.html"))  # (a page: it goes)
    assert wait_until(lambda: _card(window, tab) is None, 5)


def test_going_somewhere_else_takes_the_card_away(window, site):
    from PyQt6.QtCore import QUrl
    tab = open_page(window, f"http://127.0.0.1:{_closed_port()}/", wait=False)
    assert wait_until(lambda: _card(window, tab), 5)
    tab.view.load(QUrl(f"{site}/index.html"))
    assert wait_until(lambda: _card(window, tab) is None, 5)


def test_a_page_of_the_sites_own_saying_not_found_is_left_alone(window, site):
    tab = open_page(window, f"{site}/index.html")
    from PyQt6.QtCore import QUrl
    tab.view.load(QUrl(f"{site}/no-such-page.html"))
    pause(0.8)
    assert _card(window, tab) is None


def test_back_online_the_offline_ones_load_again(window, site):
    tab = open_page(window, f"{site}/index.html")
    manager = window.unreachable
    card = manager.cards[id(tab.view)] = unreachable.Unreachable(tab.view, manager)
    card.say(unreachable.OFFLINE, tab.url, "net::ERR_INTERNET_DISCONNECTED")
    assert card.title.text() == "You're offline"
    manager.online()
    assert wait_until(lambda: _card(window, tab) is None, 5) and loaded(tab.view)


def test_find_doesnt_cover_what_a_site_asks(window, site):
    window.resize(1100, 760)
    tab = open_page(window, f"{site}/index.html")
    run_js(tab.view, "navigator.geolocation.getCurrentPosition(() => 1, () => 1); 1", 0)
    prompts = window.permissions._prompts
    assert wait_until(lambda: prompts, 5)
    prompt, bar = next(iter(prompts.values())), window.content.find_bar
    assert steady(prompt.y) == 12
    window.open_find()
    steady(lambda: (prompt.y(), bar.y()))
    assert bar.isVisible() and not bar.geometry().intersects(prompt.geometry())
    bar.close_bar()
    assert steady(prompt.y) == 12
    window.permissions.dismiss(prompt)
    assert not prompt.isVisible()


def _banner(window, name):
    from browser.notify import Banner

    class Said(QObject):
        def title(self): return name
        def message(self): return "Hello"
        def icon(self):
            from PyQt6.QtGui import QImage
            return QImage()
        def origin(self):
            from PyQt6.QtCore import QUrl
            return QUrl("https://example.com")
        def close(self): pass
        def click(self): pass
    said = Said(window)
    banner = Banner(window.notifications, said, None, window.content)
    window.notifications._add(banner)
    return banner


def test_banners_glide_up_as_one_goes_and_keep_clear_of_find(window, site):
    open_page(window, f"{site}/index.html")
    low, top = _banner(window, "one"), _banner(window, "two")
    first, second = steady(top.y), steady(low.y)
    assert first == 12 and second > first
    window.notifications.dismiss(top)
    assert not (not sip.isdeleted(top) and top.isVisible())
    places = {low.y()}
    wait_until(lambda: places.add(low.y()) or low.y() == first, 2)
    assert low.y() == first and (motion.reduced() or len(places) > 3)  # (moved there, not jumped)
    window.open_find()
    steady(lambda: (low.y(), window.content.find_bar.y()))
    assert not window.content.find_bar.geometry().intersects(low.geometry())
    window.notifications.dismiss(low)


def test_things_that_go_leave_nothing_behind(window, site):
    open_page(window, f"{site}/article.html")
    pause(1)  # (on Linux the page's own parts, one for each thing in it, come a moment after it's loaded)
    before = len(window.findChildren(QObject))
    for _ in range(3):
        window.open_command_bar("new")
        pause(0.05)
        window.command_bar.close_bar()
        assert not window.command_bar.isVisible()  # (at once: only its picture fades)
        window.toggle_reader()
        assert wait_until(window.reader.isVisible, 3)
        window.toggle_reader()
        assert not window.reader.isVisible()
    pause(0.6)
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    names = [type(o).__name__ for o in window.findChildren(QObject)]
    assert "Leaving" not in names and "Cover" not in names
    assert len(names) < before + 40


def test_the_focus_card_eases_in(window):
    card = window.feature("focus").card
    assert isinstance(card.geometry(), QRect)
    feature = window.feature("focus")
    feature._in_or_out(True, card.show)
    assert not card.isHidden()
    feature._in_or_out(False, card.hide)
    assert card.isHidden()


def test_a_sites_question_goes_with_its_page_when_no_tab_is_open(window, site):
    """It stayed over the start page, and over a Space with no tab open, about a page that wasn't there."""
    from browser.models import Space
    from live_helpers import open_page, pause, run_js, wait_until
    manager, store = window.permissions, window.store
    tab = open_page(window, f"{site}/index.html?asks")
    run_js(tab.view, "navigator.geolocation.getCurrentPosition(() => 1, () => 1); 1", 0)
    assert wait_until(lambda: id(tab.view) in manager._prompts and manager._prompts[id(tab.view)].isVisible(), 5)
    card, home, empty = manager._prompts[id(tab.view)], store.active_space, Space(name="Empty", color="#5588cc")
    store.spaces.append(empty)
    try:
        window.show_start_page()
        pause(0.3)
        assert window.current_tab is None and not card.isVisible()
        window.show_start_page()  # (back to it: still there to answer)
        assert wait_until(lambda: window.current_tab is tab and card.isVisible(), 3)
        window.switch_space(empty)
        pause(0.6)
        assert window.current_tab is None and not card.isVisible()
        window.switch_space(home)
        window.activate_tab(tab)
        assert wait_until(card.isVisible, 3)
        window.close_tab(tab)  # (gone with its page, and nothing trips over it)
        window.show_start_page() if window.current_tab is not None else None
        window.permissions.flush(None)
    finally:
        if store.active_space is empty:
            window.switch_space(home)
        store.spaces.remove(empty)
        window.sidebar._rebuild_switcher()

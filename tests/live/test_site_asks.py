"""What a site asks of the browser itself: a name and password (HTTP authentication), and to save to a file you opened."""
import base64
import http.server
import os
import threading

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt, QUrl
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QPushButton

from live_helpers import open_page, pause, run_js, wait_until

SHOTS = os.environ.get("OUT")
RIGHT = "Basic " + base64.b64encode(b"me:open sesame").decode()


@pytest.fixture
def locked():
    """A site its server wants a name and password for: its address, and what was sent each time."""
    sent = []

    class Locked(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            given = self.headers.get("Authorization")
            if self.path.startswith("/on"):
                self.send_response(302)
                self.send_header("Location", f"http://localhost:{self.server.server_port}/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if self.path.startswith("/open"):
                body, status = b"<title>open</title>open <script>fetch('/data').then(r => document.title = r.status)</script>", 200
            else:
                sent.append(given)
                body, status = (b"<title>in</title>let in", 200) if given == RIGHT else (b"", 401)
            self.send_response(status)
            if status == 401:
                self.send_header("WWW-Authenticate", 'Basic realm="Router"')
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Locked)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/", sent
    server.shutdown()


def _button(card, text):
    return next(b for b in card.findChildren(QPushButton) if b.text() == text)


def _shot(window, name):
    if SHOTS:
        pause(0.5)
        card = window.site_asks.card_for(window.current_tab.view)
        card.setGraphicsEffect(None)  # (Qt's pictures leave out what's faded in)
        card.grab().save(f"{SHOTS}/{name}.png")


def test_a_site_with_a_sign_in_of_its_own(window, locked):
    """It was asked with an empty name 31 times, then "can't be reached"."""
    site, sent = locked
    asks, tab = window.site_asks, open_page(window, site, wait=False)
    card = wait_until(lambda: asks.card_for(tab.view), 5)
    pause(0.5)
    assert sent == [None] and card.isVisible() and not card.saved  # (asked once)
    behind = window.unreachable.card(tab.view)
    assert behind.title.text().replace("\u200b", "") == "127.0.0.1 needs a name and password"  # (what's there if you cancel)
    _shot(window, "sign_in")
    card.name.setText("me")
    card.password.setText("wrong")
    QTest.keyClick(card.password, Qt.Key.Key_Return)
    again = wait_until(lambda: (c := asks.card_for(tab.view)) is not card and c, 5)
    assert again.name.text() == "me" and not again.password.text()
    _shot(window, "sign_in_again")
    again.password.setText("open sesame")
    _button(again, "Sign In").click()
    assert wait_until(lambda: run_js(tab.view, "document.body && document.body.innerText") == "let in", 5)
    assert wait_until(lambda: window.unreachable.card(tab.view) is None, 3)
    assert asks.card_for(tab.view) is None and not asks._given and not asks._trying  # (nor is it kept here)
    tab.view.load(tab.view.url())
    pause(0.6)
    assert asks.card_for(tab.view) is None  # (remembered till Eclipse quits)


def test_canceling_it_and_loading_again(window, locked):
    site, sent = locked
    asks, tab = window.site_asks, open_page(window, site, wait=False)
    QTest.keyClick(wait_until(lambda: asks.card_for(tab.view), 5), Qt.Key.Key_Escape)
    pause(0.5)
    assert asks.card_for(tab.view) is None and sent == [None]
    tab.view.reload()
    card = wait_until(lambda: asks.card_for(tab.view), 5)
    assert card
    tab.view.load(QUrl(f"{site}open"))
    assert wait_until(lambda: asks.card_for(tab.view) is not card, 5)  # (gone with the page it was about)


def test_another_sites_asking_over_this_ones_page_is_not_put_to_you(window, site, locked):
    tab = open_page(window, f"{site}/article.html")
    run_js(tab.view, f"document.body.append(Object.assign(new Image(), {{src: '{locked[0]}'}})); 1")
    assert wait_until(lambda: locked[1], 5)
    pause(0.5)
    assert window.site_asks.card_for(tab.view) is None and locked[1] == [None]


def test_a_page_nobody_sees_is_not_tried_with_an_empty_name(window, locked):
    from browser import webengine
    page = webengine.new_page(window.profile, window)
    page.load(QUrl(locked[0]))
    assert wait_until(lambda: locked[1], 5)
    pause(0.8)
    assert locked[1] == [None]
    page.deleteLater()


def _click(view, x=60, y=60):
    target = view.focusProxy() or view
    at = QPointF(target.mapFromGlobal(view.mapToGlobal(QPoint(x, y))))
    for kind, held in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton), (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
        QApplication.sendEvent(target, QMouseEvent(kind, at, QPointF(target.mapToGlobal(at.toPoint())), Qt.MouseButton.LeftButton, held,
                                                   Qt.KeyboardModifier.NoModifier))


@pytest.mark.parametrize("allow", [True, False])
def test_saving_to_a_file_you_opened_with_a_site(window, site, tmp_path, monkeypatch, allow):
    file = tmp_path / "drawing.txt"
    file.write_text("as it was")
    tab = open_page(window, f"{site}/article.html")
    monkeypatch.setattr(type(tab.view.page()), "chooseFiles", lambda self, *a: [str(file)])
    run_js(tab.view, """document.body.innerHTML = '<button id=b style="position:fixed;inset:0">Open</button>'; window.out = '';
        b.onclick = async () => { try { const [h] = await showOpenFilePicker(); out = await (await h.getFile()).text();
          const w = await h.createWritable(); await w.write('changed'); await w.close(); out = 'saved'
        } catch (e) { out = e.name } }; 1""")
    pause(0.4)
    _click(tab.view)
    card = wait_until(lambda: window.site_asks.card_for(tab.view), 5)
    assert card and run_js(tab.view, "out") == "as it was"  # (what you picked it can read; to change it, it asks)
    _shot(window, "save_to")
    button = _button(card, "Allow" if allow else "Don't Allow")
    assert wait_until(button.isEnabled, 3)
    button.click()
    assert wait_until(lambda: run_js(tab.view, "out") == ("saved" if allow else "NotAllowedError"), 5)
    assert file.read_text() == ("changed" if allow else "as it was")


def test_a_site_you_were_sent_on_to(window, locked):
    """http://router that goes to https://router is another site, by its address: it was turned down without a word."""
    site, sent = locked
    asks, tab = window.site_asks, open_page(window, site + "on", wait=False)
    card = wait_until(lambda: asks.card_for(tab.view), 5)
    assert card.url.host() == "localhost"
    card.name.setText("me")
    card.password.setText("open sesame")
    QTest.keyClick(card.password, Qt.Key.Key_Return)
    wait_until(lambda: tab.view.title() == "in", 5)
    assert sent[-1] == RIGHT


@pytest.mark.parametrize("how", ["closed", "asleep"])
def test_a_page_thats_gone_takes_its_card_with_it(window, site, how):
    """It's drawn for a moment out of sight as it goes (letting_go.py), and its card came back over the next page."""
    from PyQt6.QtCore import QUrl as Url
    from browser import external_links
    other = open_page(window, f"{site}/index.html")
    tab = open_page(window, f"{site}/index.html")
    view, links = tab.view, window.external_links
    card = external_links.ExternalPrompt(links, view, links._host_for(view))
    links._prompts[id(view)] = card
    card.ask(Url("zoommtg://x"), site, "Zoom", False)
    wait_until(card.isVisible, 3)
    view.drawn = True
    if how == "closed":
        window.close_tab(tab)
    else:
        window.activate_tab(other)
        assert window.letting_go.sleep(view, lambda: None)
    drawn = []
    for _ in range(40):
        pause(0.05)
        if sip.isdeleted(view):
            break
        try:
            drawn.append(view.isVisible())
            assert not card.isVisible()
        except RuntimeError:
            break  # (deleted, and its card)
    assert any(drawn)  # (it was drawn meanwhile, so there was something to come back for)

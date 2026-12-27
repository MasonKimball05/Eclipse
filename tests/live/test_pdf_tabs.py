"""PDFs shown in a tab, and what's in one read there (pdf_tabs.py)."""
import glob
import http.server
import tempfile
import threading
from pathlib import Path

import pytest
from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QFont, QPainter, QPdfWriter
from PyQt6.QtWebEngineCore import QWebEnginePage

from live_helpers import open_page, pause, run_js, wait_until


@pytest.fixture
def papers(tmp_path):
    """A site of one PDF, whatever's asked for: its address, and what was."""
    file, asked = tmp_path / "paper.pdf", []
    writer = QPdfWriter(str(file))
    writer.setTitle("On Penguins")
    painter = QPainter(writer)
    painter.setFont(QFont("Times", 20))
    for n, words in enumerate(("On Penguins", "Penguins huddle to keep warm.")):
        n and writer.newPage()
        painter.drawText(600, 800, words)
        for line in range(n * 12):
            painter.drawText(600, 1400 + 500 * line, "They stand close together, and take turns at the edge.")
    painter.end()
    data = file.read_bytes()

    class Papers(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Length", str(len(data)))
            if "attached" in self.path:
                self.send_header("Content-Disposition", "attachment; filename=attached.pdf")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Papers)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/", asked
    server.shutdown()


def _left_over():
    return set(glob.glob(str(Path(tempfile.gettempdir()) / "eclipse-pdf-*")))


def test_a_pdf_opens_in_the_tab(window, papers):
    site, _asked = papers
    downloads = window.downloads_window.items
    tab = open_page(window, f"{site}penguins.pdf")
    assert wait_until(lambda: tab.label == "On Penguins", 15) and not downloads  # (the first PDF of a run: its viewer's started for it)
    assert run_js(tab.view, "navigator.pdfViewerEnabled") is True  # (a site that asks shows its own, rather than sending it)
    found = []
    for _ in range(5):  # (looked for again while it's still being laid out; each look puts an end to the one before)
        tab.view.page().findText("huddle", QWebEnginePage.FindFlag(0), lambda f: found.append(f.numberOfMatches()))
        if wait_until(lambda: 1 in found, 2):
            break
    assert 1 in found
    tab.view.load(QUrl(f"{site}attached.pdf"))
    assert wait_until(lambda: downloads, 5) and downloads[0].title == "attached.pdf"  # (one that's sent to be saved is)


def test_or_downloads_as_it_did(window, papers):
    from browser.pdf_tabs import SETTING
    window.store.settings[SETTING] = False
    window.apply_pdfs()
    try:
        open_page(window, f"{papers[0]}penguins.pdf", wait=False)
        assert wait_until(lambda: window.downloads_window.items, 5)
    finally:
        window.store.settings.pop(SETTING)
        window.apply_pdfs()


def test_closing_a_tab_before_its_file_is_in(window, papers, monkeypatch):
    """Claude's name for the file asked its page's title: with the tab gone, Eclipse crashed."""
    from browser import tidy_downloads
    asked = []
    claude = window.feature("claude")
    monkeypatch.setattr(type(claude.claude), "available", property(lambda self: True))
    monkeypatch.setattr(claude.claude, "ask", lambda prompt: asked.append(prompt) or tidy_downloads_reply)
    tidy_downloads_reply = type("Reply", (), {"finished": type("S", (), {"connect": lambda self, then: None})()})()
    tab = open_page(window, f"{papers[0]}penguins.pdf")
    wait_until(lambda: tab.label == "On Penguins", 5)
    tab.view.load(QUrl(f"{papers[0]}attached.pdf"))
    assert wait_until(lambda: window.downloads_window.items, 5)
    window.close_tab(tab)
    assert wait_until(lambda: window.downloads_window.items[0].state == "done", 5) and wait_until(lambda: asked, 3)
    assert "On Penguins" in asked[0]


def test_its_words_are_read_and_nothing_is_left(window, papers):
    before, words = _left_over(), []
    tab = open_page(window, f"{papers[0]}penguins.pdf#page=2")
    wait_until(lambda: tab.label == "On Penguins", 5)
    window.pdf_tabs.words(tab.view, words.append)
    assert wait_until(lambda: words, 8) and "Penguins huddle to keep warm." in words[0]
    assert not window.downloads_window.items and wait_until(lambda: _left_over() == before, 3)
    page = open_page(window, "data:text/html,<p>Only a page")
    window.pdf_tabs.words(page.view, words.append)
    assert wait_until(lambda: len(words) == 2, 5) and words[1].strip() == "Only a page"


def test_one_in_a_tab_goes_in_a_constellation(window, papers):
    feature, before = window.feature("constellations"), _left_over()
    one = feature.store.new("Birds")
    tab = open_page(window, f"{papers[0]}penguins.pdf")
    wait_until(lambda: tab.label == "On Penguins", 5)
    done = []
    feature.add_view(tab.view, one, lambda *said: done.append(said), quote="Penguins huddle to keep warm.")
    assert wait_until(lambda: done, 8)
    source, quote = done[0][1:]
    assert source["leaves"] == 2 and source["file"] == "penguins" and source["url"] == f"{papers[0]}penguins.pdf"
    assert quote["leaf"] == 2 and _left_over() == before and not window.downloads_window.items
    pause(0.1)

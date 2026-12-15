# Downloads, organized (browser/download_library.py), with real downloads from a local server: a rule puts a page's
# file in its folder, the download's remembered and found (the Downloads window, ⌘T), a file you already have is
# offered instead of a second copy, and one that turns out the same as another is pointed out. Every folder is under
# tmp_path; nothing is opened, shown in Finder or moved to the Trash for real.

import http.server
import threading

import pytest
from PyQt6.QtCore import Qt, QUrl

from live_helpers import open_page, wait_until

FILES = {"/report.pdf": b"%PDF-1.4 the report", "/mirror/report.pdf": b"%PDF-1.4 the report",
         "/photo.png": b"\x89PNG not really"}


class _Files(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = FILES.get(self.path.split("?")[0])
        if body is None:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<title>Files</title><a href='/report.pdf'>report</a>")
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", f'attachment; filename="{self.path.rsplit("/", 1)[-1]}"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def files():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Files)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def _wait_new(window, before):
    downloads = window.downloads_window
    assert wait_until(lambda: len(downloads.items) > before and downloads.items[0].state == "done", 10)
    return downloads.items[0]


def _download(window, url, name):
    """`url` downloaded by the page you're on; its item once done."""
    downloads = window.downloads_window
    before = set(map(id, downloads.items))
    window._current_view().page().download(QUrl(url))
    assert wait_until(lambda: any(id(i) not in before and i.state == "done" for i in downloads.items), 10), name
    return next(i for i in downloads.items if id(i) not in before)


def test_downloads_are_sorted_remembered_found_and_not_doubled(window, files, tmp_path, monkeypatch):
    from browser import download_library, downloads as downloads_module, prompts
    from browser.download_library import BY_KIND_SETTING, RULES_SETTING
    from browser.downloads import DownloadRow, PastDownload
    store = window.store
    base, papers = tmp_path / "Downloads", tmp_path / "Papers"
    store.settings["ytdlp"] = {"folder": str(base)}  # (not ~/Downloads)
    store.settings[RULES_SETTING] = [{"when": "type", "value": "pdf", "folder": str(papers)}]
    store.settings[BY_KIND_SETTING] = True
    monkeypatch.setattr(window, "_download_finished", lambda item, download: None)  # (no Claude renaming it)
    shown = []
    monkeypatch.setattr(downloads_module, "reveal_in_finder", lambda path: shown.append(path))
    asked = []

    def answer(parent, title, text, action="OK", cancel="Cancel"):
        if title == "Download Files":  # (several from one site in a few seconds: allowed, here)
            return True
        asked.append((title, action, cancel))
        return answers.pop(0)
    answers = []
    monkeypatch.setattr(prompts, "confirm_now", answer)
    open_page(window, files + "/")

    # A rule's folder, and sorting by kind for the rest; the toast says where
    report = _download(window, files + "/report.pdf", "report")
    assert report.path == str(papers / "report.pdf") and (papers / "report.pdf").is_file()
    assert any("into “Papers”" in t for t in window.toasts)
    photo = _download(window, files + "/photo.png", "photo")
    assert photo.path == str(base / "Images" / "photo.png")

    # Remembered: what it was, where from
    history = window.download_history
    assert wait_until(lambda: len(history.entries) == 2 and all(e.get("sha256") for e in history.entries), 5)
    entry = history.search("report")[0]
    assert entry["url"] == files + "/report.pdf" and entry["page"] == files + "/" and entry["host"] == "127.0.0.1"

    # Again from the same address: the copy you have is offered first. Show My Copy shows it, and downloads nothing
    count = len(window.downloads_window.items)
    answers[:] = [True]
    window._current_view().page().download(QUrl(files + "/report.pdf"))
    assert wait_until(lambda: shown == [str(papers / "report.pdf")], 5)
    assert asked == [("Already Downloaded", "Show My Copy", "Download Again")]
    assert len(window.downloads_window.items) == count
    # Download Again: a second copy, asked for, so not then offered to the Trash
    answers[:] = [False]
    window.toasts.clear()
    again = _download(window, files + "/report.pdf", "again")
    assert again.path == str(papers / "report (1).pdf")
    assert wait_until(lambda: history.find(again.entry["id"]).get("sha256"), 5)
    assert not any("same file" in t for t in window.toasts)

    # The same contents from somewhere else: pointed out, with the new copy offered to the Trash
    window.toasts.clear()
    window.toast_action = None
    mirror = _download(window, files + "/mirror/report.pdf", "mirror")
    assert mirror.path == str(papers / "report (2).pdf")
    assert wait_until(lambda: any("is the same file as" in t for t in window.toasts), 5), window.toasts
    assert callable(window.toast_action)  # (Move New Copy to Trash: not pressed here)

    # Found in the Downloads window (this session's rows filtered; earlier ones looked up) and in ⌘T
    downloads = window.downloads_window
    downloads.search.setText("photo")
    downloads.show_past()
    rows = [r for r in downloads.findChildren(DownloadRow) if not isinstance(r.item, PastDownload)]
    assert [r.item.title for r in rows if not r.isHidden()] == ["photo.png"]
    downloads.search.setText("")
    bar = window.command_bar
    window.open_command_bar()
    try:
        bar.input.setText("photo")
        assert wait_until(lambda: any(bar.list.item(i).data(Qt.ItemDataRole.UserRole).title == "photo.png"
                                      for i in range(bar.list.count())), 3)
        found = next(bar.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(bar.list.count())
                     if bar.list.item(i).data(Qt.ItemDataRole.UserRole).title == "photo.png")
        assert found.badge == "Open File" and "Downloaded today" in found.subtitle
    finally:
        bar.hide()

    # Next time Eclipse opens (a new window, the same data): under Earlier, with the menu's extra items
    history.flush()
    later = download_library.DownloadHistory(history.path)
    assert [e["name"] for e in later.entries] == ["report (2).pdf", "report (1).pdf", "photo.png", "report.pdf"]
    past = PastDownload(later.entries[2])
    assert past.path == str(base / "Images" / "photo.png") and past.status.startswith("Today · 127.0.0.1")
    (base / "Images" / "photo.png").unlink()
    assert PastDownload(later.entries[2]).status.startswith("Moved or deleted")

    # Download Again (from the Downloads window): sorted by the page it first came from, not the tab downloading it
    code = tmp_path / "Code"
    questions = len(asked)
    store.settings[RULES_SETTING].insert(0, {"when": "site", "value": "github.com", "folder": str(code)})
    downloads.download_again(PastDownload({"name": "photo.png", "path": str(tmp_path / "gone.png"),
                                           "url": files + "/photo.png", "page": "https://github.com/me/repo"}))
    downloaded = _wait_new(window, count := len(downloads.items))
    assert downloaded.path == str(code / "photo.png") and downloaded.page_url == "https://github.com/me/repo"
    assert len(asked) == questions  # (asked for: not asked whether you meant to)
    # A video's goes back to yt-dlp, in the Downloads window, rather than saving its page
    shown_links = []
    monkeypatch.setattr(window, "show_downloads", lambda url="": shown_links.append(url))
    downloads.download_again(PastDownload({"name": "talk.mp4", "path": str(tmp_path / "talk.mp4"), "video": True,
                                           "url": "https://video.example/watch?v=1", "page": "https://video.example/"}))
    assert shown_links == ["https://video.example/watch?v=1"] and len(downloads.items) == count + 1
    assert window._downloading_again == {}

    # Clearing history clears the list too (the files stay)
    history.clear()
    assert history.entries == [] and (papers / "report.pdf").is_file()


def test_the_organize_rules_in_settings(window, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QFileDialog
    from browser.download_library import RULES_SETTING
    from browser.settings import SettingsWindow
    store = window.store
    store.settings[RULES_SETTING] = [{"when": "site", "value": "github.com", "folder": str(tmp_path / "Code")},
                                     {"when": "space", "value": "deleted-space", "folder": str(tmp_path / "Old")}]
    settings = SettingsWindow(window)  # (never shown)
    try:
        settings._refresh()
        rows = [settings.download_rows.itemAt(i).widget() for i in range(settings.download_rows.count())]
        assert len(rows) == 2 and not settings.download_rules_empty.isVisible()
        when, text, space, folder = rows[0].download_rule
        assert when.currentData() == "site" and text.text() == "github.com" and folder.text() == "Code"
        assert rows[1].download_rule[2].currentText() == "A deleted Space"  # (kept, not moved to the first Space)
        # Changing one saves them all, the deleted Space's as it was
        text.setText("gitlab.com")
        assert store.settings[RULES_SETTING] == [
            {"when": "site", "value": "gitlab.com", "folder": str(tmp_path / "Code")},
            {"when": "space", "value": "deleted-space", "folder": str(tmp_path / "Old")}]
        # A new one: a type, with its folder chosen
        settings._add_download_rule({"when": "type", "value": "", "folder": ""}, focus=True)
        new = settings.download_rows.itemAt(2).widget().download_rule
        assert new[3].text() == "Choose Folder…" and new[1].placeholderText() == "pdf, docx"
        new[1].setText("pdf")
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(tmp_path / "Papers"))
        new[3].click()
        assert store.settings[RULES_SETTING][2] == {"when": "type", "value": "pdf", "folder": str(tmp_path / "Papers")}
        # Removed
        rows[0].findChildren(type(new[3]))[-1].click()  # (its Remove button)
        assert [r["value"] for r in store.settings[RULES_SETTING]] == ["deleted-space", "pdf"]
    finally:
        settings.deleteLater()

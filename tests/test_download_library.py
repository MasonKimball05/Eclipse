"""Downloads, organized (browser/download_library.py): where a page's file goes, what's remembered, and spotting a
file you already have. The folders are all under tmp_path: never ~/Downloads."""
import json
import os
import sys
import time

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication

from browser import download_library as library


def wait_until(condition, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QApplication.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def test_sites_match_on_a_domain_boundary():
    assert library.site_matches("github.com", "https://github.com/a/b")
    assert library.site_matches("github.com", "https://objects.githubusercontent.com/x", "https://www.github.com/")
    assert library.site_matches("www.GitHub.com", "https://gist.github.com/x")
    assert not library.site_matches("github.com", "https://notgithub.com/x", "https://github.com.evil.example/")
    assert not library.site_matches("", "https://github.com/")
    assert not library.site_matches("github.com", "data:text/plain,hi", "")


def test_types_and_kinds():
    assert library.type_matches("pdf, .DOCX  xlsx", "Report.PDF") and library.type_matches("pdf docx", "a.docx")
    assert not library.type_matches("pdf", "a.pdf.zip")
    assert library.kind_of("photo.HEIC") == "Images" and library.kind_of("setup.dmg") == "Installers"
    assert library.kind_of("x.tar.gz") == "Archives" and library.kind_of("notes") is None


def test_where_a_pages_file_goes(tmp_path):
    base = tmp_path / "Downloads"
    code, bank, papers, work = (tmp_path / n for n in ("Code", "Bank", "Papers", "Work"))
    settings = {library.RULES_SETTING: [
        {"when": "site", "value": "github.com", "folder": str(code)},
        {"when": "type", "value": "pdf", "folder": str(papers)},
        {"when": "site", "value": "mybank.example", "folder": str(bank)},  # (after the pdf rule: never reached for pdfs)
        {"when": "space", "value": "work-space", "folder": str(work)},
    ]}

    def where(name, url="", page="", space=None):
        folder, why = library.folder_for(settings, str(base), name, url, page, space)
        return folder, why
    assert where("tool.zip", "https://codeload.github.com/x.zip") == (code, "from github.com")
    assert where("tool.zip", "https://cdn.example/x.zip", "https://github.com/me/tool") == (code, "from github.com")
    assert where("statement.pdf", "https://mybank.example/s.pdf") == (papers, ".pdf files")  # (first match wins)
    assert where("statement.csv", "https://mybank.example/s.csv") == (bank, "from mybank.example")
    # A Space's folder comes after your site and type rules, before sorting by kind
    assert where("a.png", "https://example.com/a.png", space="work-space") == (work, "this Space's folder")
    assert where("a.pdf", "https://example.com/a.pdf", space="work-space") == (papers, ".pdf files")
    assert where("a.png", "https://example.com/a.png") == (base, "")
    settings[library.BY_KIND_SETTING] = True
    assert where("a.png", "https://example.com/a.png") == (base / "Images", "Images")
    assert where("notes", "https://example.com/notes") == (base, "")  # (no kind: the Save-to folder itself)
    assert all(f.is_dir() for f in (code, bank, papers, work, base / "Images"))  # (made when first used)


def test_a_folder_that_cant_be_used_falls_back_to_the_save_to_folder(tmp_path):
    blocked = tmp_path / "file-not-folder"
    blocked.write_text("")
    locked = tmp_path / "locked"
    locked.mkdir()
    os.chmod(locked, 0o500)  # (read-only: on a Mac; Windows' folders don't take it, so not tried there)
    try:
        for folder in (blocked / "inside", *([locked] if sys.platform != "win32" else [])):
            settings = {library.RULES_SETTING: [{"when": "type", "value": "pdf", "folder": str(folder)}]}
            assert library.folder_for(settings, str(tmp_path / "D"), "a.pdf") == (tmp_path / "D", "")
    finally:
        os.chmod(locked, 0o700)
    # Rules with no folder (one just added in Settings) or of no known kind are passed over
    settings = {library.RULES_SETTING: [{"when": "type", "value": "pdf", "folder": ""}, "junk",
                                        {"when": "sometimes", "value": "x", "folder": str(tmp_path / "X")}]}
    assert library.folder_for(settings, str(tmp_path / "D"), "a.pdf") == (tmp_path / "D", "")


def test_downloads_are_remembered_searched_and_saved(tmp_path):
    history = library.DownloadHistory(tmp_path / "downloads.json")
    first = tmp_path / "Quarterly Report.pdf"
    first.write_bytes(b"%PDF report")
    second = tmp_path / "cat.png"
    second.write_bytes(b"png")
    a = history.record(str(first), "https://files.example.com/r.pdf", "https://www.example.com/reports", "Reports")
    b = history.record(str(second), "data:image/png;base64,AAAA", "https://pics.example/cats")
    assert history.entries == [b, a]  # (newest first)
    assert a["host"] == "example.com" and a["size"] == len(b"%PDF report") and a["kind"] == "Documents"
    assert b["url"] == "" and b["host"] == "pics.example"  # (a data: address isn't kept: it's the whole file)
    assert history.search("quarterly") == [a] and history.search("REPORT example") == [a]
    assert history.search("cats") == [b] and history.search("") == [b, a] and history.search("nothing") == []
    assert wait_until(lambda: a.get("sha256") and b.get("sha256"))  # (read through: Windows can't rename it till then)
    # Renamed (Tidy Downloads): found by its new name
    renamed = tmp_path / "Acme Report.pdf"
    first.rename(renamed)
    history.moved(a, str(renamed))
    assert history.search("acme") == [a] and history.search("quarterly") == []
    # Kept on disk, and read back
    history.flush()
    again = library.DownloadHistory(tmp_path / "downloads.json")
    assert [e["name"] for e in again.entries] == ["cat.png", "Acme Report.pdf"]
    assert json.loads((tmp_path / "downloads.json").read_text())["version"] == 1
    again.forget(b["id"])
    assert [e["name"] for e in again.entries] == ["Acme Report.pdf"]
    again.clear()
    again.flush()
    assert library.DownloadHistory(tmp_path / "downloads.json").entries == []


def test_the_threads_never_hold_the_history(tmp_path):
    """The hashing and saving threads hold plain data only: one holding the last reference destroyed the QObject on
    that thread, and Qt crashed (CI's unit tests, a few tests later)."""
    import gc
    import weakref
    (tmp_path / "a.txt").write_text("x")
    history = library.DownloadHistory(tmp_path / "downloads.json")
    history.record(str(tmp_path / "a.txt"))
    history.save()
    gone = weakref.ref(history)
    del history
    gc.collect()
    assert gone() is None  # (nothing else, a thread included, kept it)


def test_only_the_newest_are_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "KEPT", 3)
    monkeypatch.setattr(library.DownloadHistory, "_hash_later", lambda self, entry: None)
    history = library.DownloadHistory(tmp_path / "downloads.json")
    for i in range(5):
        history.record(str(tmp_path / f"{i}.txt"))
    assert [e["name"] for e in history.entries] == ["4.txt", "3.txt", "2.txt"]


def test_an_earlier_copy_and_a_twin_are_found(tmp_path):
    history = library.DownloadHistory(tmp_path / "downloads.json")
    url = "https://example.com/invoice.pdf"
    old = tmp_path / "invoice.pdf"
    old.write_bytes(b"same bytes")
    earlier = history.record(str(old), url)
    assert history.earlier_copy(url) is earlier and history.earlier_copy("https://example.com/other.pdf") is None
    assert history.earlier_copy("data:application/pdf,x") is None
    hashed = []
    history.hashed.connect(hashed.append)
    new = tmp_path / "invoice (1).pdf"
    new.write_bytes(b"same bytes")
    other = tmp_path / "different.pdf"
    other.write_bytes(b"other byte")  # (the same size: told apart by its contents)
    copy = history.record(str(new), "https://mirror.example/invoice.pdf")
    unlike = history.record(str(other))
    assert wait_until(lambda: len(hashed) == 3)
    assert history.twin(copy) is earlier and history.twin(unlike) is None
    # Gone from where it was: neither offered again nor a twin
    old.unlink()
    assert history.earlier_copy(url) is None and history.twin(copy) is None


class FakeItem(QObject):
    changed = pyqtSignal()

    def __init__(self, title, url="", page_url="", each=False):
        super().__init__()
        self.title, self.url, self.page_url = title, url, page_url
        self.state, self.path, self.entry, self.private = "running", None, None, False
        if each:
            self.records_each_file = True


def test_a_download_is_remembered_once_done_and_followed_when_renamed(tmp_path):
    history = library.DownloadHistory(tmp_path / "downloads.json")
    item = FakeItem("scan.pdf", "https://example.com/scan.pdf", "https://example.com/")
    library.watch(history, item)
    path = tmp_path / "scan.pdf"
    path.write_bytes(b"x")
    item.path = str(path)
    item.changed.emit()
    assert history.entries == []  # (still coming)
    item.state = "done"
    item.changed.emit()
    item.changed.emit()
    assert len(history.entries) == 1 and item.entry["name"] == "scan.pdf"
    item.path = str(tmp_path / "Lease Agreement.pdf")  # (Tidy Downloads)
    item.changed.emit()
    assert len(history.entries) == 1 and history.entries[0]["name"] == "Lease Agreement.pdf"
    # A private window's never are
    hidden = FakeItem("secret.pdf")
    hidden.private = True
    library.watch(history, hidden)
    hidden.state, hidden.path = "done", str(path)
    hidden.changed.emit()
    assert len(history.entries) == 1


def test_a_playlists_files_are_each_remembered(tmp_path):
    history = library.DownloadHistory(tmp_path / "downloads.json")
    item = FakeItem("A playlist", "https://video.example/list", "https://video.example/list", each=True)
    library.watch(history, item)
    for name in ("one.mp4", "two.mp4"):
        (tmp_path / name).write_bytes(b"v")
        item.path = str(tmp_path / name)
        item.changed.emit()
        item.changed.emit()
    item.state = "done"
    item.changed.emit()
    assert [e["name"] for e in history.entries] == ["two.mp4", "one.mp4"]


def test_always_here_replaces_a_sites_rule_and_goes_first(store, tmp_path):
    store.settings[library.RULES_SETTING] = [{"when": "type", "value": "pdf", "folder": str(tmp_path / "P")},
                                             {"when": "site", "value": "www.github.com", "folder": str(tmp_path / "Old")}]
    said = library.always_here(store, "github.com", str(tmp_path / "Code"))
    assert "github.com" in said and "Code" in said
    assert store.settings[library.RULES_SETTING] == [
        {"when": "site", "value": "github.com", "folder": str(tmp_path / "Code")},
        {"when": "type", "value": "pdf", "folder": str(tmp_path / "P")}]


def test_when_and_size_said():
    now = time.mktime((2026, 3, 10, 15, 0, 0, 0, 0, -1))
    assert library.when_said(now - 60, now) == "Today"
    assert library.when_said(now - 86400, now) == "Yesterday"
    assert library.when_said(time.mktime((2026, 3, 4, 9, 0, 0, 0, 0, -1)), now) == "Mar 4"
    assert library.when_said(time.mktime((2025, 3, 4, 9, 0, 0, 0, 0, -1)), now) == "Mar 4, 2025"
    assert library.size_said(None) == "" and library.size_said(512) == "512 bytes"
    assert library.size_said(2_000_000) == "2 MB" and library.size_said(1_536_000) == "1.5 MB"


def test_downloads_are_backed_up():
    from browser import backup
    assert "downloads.json" in backup.INCLUDED


def test_a_file_youve_since_changed_is_no_twin(tmp_path):
    history = library.DownloadHistory(tmp_path / "downloads.json")
    hashed = []
    history.hashed.connect(hashed.append)
    old, new = tmp_path / "form.pdf", tmp_path / "form (1).pdf"
    old.write_bytes(b"blank form")
    history.record(str(old), "https://example.com/form.pdf")
    assert wait_until(lambda: len(hashed) == 1)
    old.write_bytes(b"filled in!")  # (the same size)
    new.write_bytes(b"blank form")
    copy = history.record(str(new), "https://example.com/form.pdf")
    assert wait_until(lambda: len(hashed) == 2)
    assert history.twin(copy) is None
    old.write_bytes(b"filled in, and longer")
    new.unlink()
    assert history.earlier_copy("https://example.com/form.pdf") is None


def test_a_cancelled_video_leaves_no_picture_or_half_merged_file(tmp_path):
    from browser.downloads import THUMBNAIL, leftovers
    for name in ("Film [x].f137.mp4", "Film [x].temp.mp4", "Film [x].webp", "Film [x].jpg", "Film [y].mp4", "mine.jpg"):
        (tmp_path / name).write_text("x")
    line = f"[info] Writing video thumbnail 41 to: {tmp_path / 'Film [x].webp'}"
    gone = leftovers([str(tmp_path / "Film [x].f137.mp4")], [THUMBNAIL.match(line)[1]])
    assert sorted(p.name for p in gone) == ["Film [x].f137.mp4", "Film [x].jpg", "Film [x].temp.mp4", "Film [x].webp"]


def test_an_odd_answer_about_a_link_is_an_error_not_a_crash():
    from browser.downloads import InfoFetch
    said = InfoFetch._summarize({"_type": "playlist", "entries": [None, {"id": "a"}]})
    assert said["count"] == 1

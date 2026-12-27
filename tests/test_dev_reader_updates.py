import os
from pathlib import Path

import pytest

from browser import crash, storage
from browser.devmode import dev_label, is_dev_url, origin_of, project_files
from browser.reader import reader_document


# --- Developer Mode ---------------------------------------------------------------------------

def test_dev_urls():
    for url in ("http://localhost:5173/", "http://127.0.0.1:8000/admin", "https://myapp.test/", "http://api.localhost/",
                "file:///Users/me/site/index.html", "http://0.0.0.0:3000"):
        assert is_dev_url(url), url
    for url in ("https://github.com", "https://localhost.example.com", "about:blank", "note:abc", ""):
        assert not is_dev_url(url), url


def test_dev_label_shows_port_and_path():
    assert dev_label("http://localhost:5173/settings?tab=2") == "localhost:5173/settings?tab=2"
    assert dev_label("http://localhost:3000/") == "localhost:3000"
    assert dev_label("file:///Users/me/site/index.html") == "index.html"
    assert origin_of("http://localhost:5173/a") == origin_of("http://localhost:5173/b") != origin_of("http://localhost:3000/")


def test_project_files_skip_dependencies(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.js").write_text("x")
    (tmp_path / "node_modules" / "lib").mkdir(parents=True)
    (tmp_path / "node_modules" / "lib" / "index.js").write_text("x")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("x")
    (tmp_path / "index.html.swp").write_text("x")
    assert [Path(os.path.relpath(p, tmp_path)).as_posix() for p in project_files(str(tmp_path))] == ["src/app.js"]


# --- Translate ----------------------------------------------------------------------------------


# --- Reader -------------------------------------------------------------------------------------

def test_reader_document_escapes_what_it_adds():
    page = reader_document({"title": "<script>alert(1)</script>", "site": "a&b", "byline": "<b>x</b>",
                            "html": "<p>ok</p>", "words": 460, "lang": '"><script>'}, 17, "sepia")
    assert "<script>alert" not in page and "&lt;script&gt;" in page
    assert '"><script>' not in page
    assert "2 min read" in page and "<p>ok</p>" in page
    assert "default-src 'none'" in page  # no scripts, frames or connections, even if something slipped through


# --- Now Playing ----------------------------------------------------------------------------------


# --- Crash recovery -------------------------------------------------------------------------------

@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("ECLIPSE_DATA_DIR", str(tmp_path))
    return tmp_path


def test_a_run_that_didnt_quit_is_noticed(data):
    assert crash.start() is None  # first launch
    crash.clean_exit()
    assert crash.start() is None  # quit properly last time
    crash.clean_exit()
    (data / crash.MARKER).write_text("999999 2026-10-23 21:15")  # a run whose process is gone
    found = crash.start()
    crash.clean_exit()
    assert found and found["when"] == "2026-10-23 21:15"


def test_errors_are_logged(data):
    try:
        raise ValueError("boom")
    except ValueError as error:
        crash.log_exception(type(error), error, error.__traceback__)
    assert "ValueError: boom" in (data / "logs" / "errors.log").read_text()


def test_session_falls_back_to_the_copy_before(data):
    path = data / "session.json"
    storage.write_json(path, {"n": 1}, keep_previous=True)
    storage.write_json(path, {"n": 2}, keep_previous=True)
    assert storage.read_json(storage.previous_copy(path)) == {"n": 1}
    path.write_text("{ truncated")
    assert storage.read_json(path) is None
    assert storage.read_json(storage.previous_copy(path)) == {"n": 1}


def test_eclipses_own_answer_pages_arent_taken_for_pages_youre_building(data_dir, tmp_path):
    """Browse for Me's answers are files too: taken for yours, each answer tab watched their folder, and the next
    answer written reloaded every one, back to the top."""
    from PyQt6.QtCore import QUrl
    from browser import devmode
    answer = data_dir / "browse" / "run.html"
    answer.parent.mkdir(parents=True, exist_ok=True)
    answer.write_text("<p>an answer</p>")
    yours = tmp_path / "site" / "index.html"
    yours.parent.mkdir()
    yours.write_text("<p>yours</p>")
    assert not devmode.is_dev_url(QUrl.fromLocalFile(str(answer)).toString())
    assert devmode.is_dev_url(QUrl.fromLocalFile(str(yours)).toString())
    assert devmode.is_dev_url("http://localhost:5173/")


def test_reader_leaves_no_article_on_the_disk_and_takes_any_theme(qapp, monkeypatch):
    """A long article went to one shared temporary file, never deleted (a private window's too); and an unknown
    reader_theme setting raised."""
    from types import SimpleNamespace
    from browser import reader
    me = SimpleNamespace(article={"title": "Long"}, settings={"reader_theme": "nonsense"}, tab=None,
                         theme_btn=SimpleNamespace(setText=lambda t: None), _file=None,
                         view=SimpleNamespace(load=lambda url: None, setHtml=lambda *a: None),
                         isVisible=lambda: False, page_url=reader.QUrl("https://example.com/long"))
    me.file_path = lambda: reader.ReaderView.file_path(me)
    me._look = lambda: reader.ReaderView._look(me)
    monkeypatch.setattr(reader, "reader_document", lambda article, size, theme: "x" * (reader.SETHTML_LIMIT + 10))
    reader.ReaderView.render(me)
    written = me._file
    assert written is not None and written.exists() and str(id(me)) in written.name  # (this window's own)
    reader.ReaderView.close_reader(me)
    assert not written.exists()


def test_quitting_leaves_another_runs_crash_marker_alone():
    """The door for links closes first, and quitting can take a few seconds: one started meanwhile wrote its own
    marker, which this one's clean exit then took away, so that run's crash was never told."""
    from browser import crash, storage
    marker = storage.data_dir() / crash.MARKER
    marker.write_text("999999 2026-11-19 10:00 1795000000")  # (another run's, started as this one quit)
    crash.clean_exit()
    assert marker.exists()
    marker.unlink()


def test_a_link_with_capitals_in_its_scheme_still_opens():
    from browser.app import _links
    assert _links(["HTTPS://example.com/", "Eclipse-Browser://open?x", "not-a-link"]) == [
        "HTTPS://example.com/", "Eclipse-Browser://open?x"]

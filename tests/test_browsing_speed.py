# Everyday browsing kept quick (tests/live/test_browsing_benchmark.py times it): what's remembered gives the same
# answers it worked out, history saves on a thread never put an older history over a newer, and a block list
# downloaded is read away from the window.

import json
import time

from PyQt6.QtCore import QCoreApplication


def test_what_is_remembered_about_an_address_is_what_was_worked_out():
    from browser import storage, tab_titles
    from browser.command_bar import url_key
    from browser.models import display_host
    for url in ("https://www.Example.com/a?b", "https://mail.google.com/mail/u/0/#inbox", "http://[::1]:8000/x", ""):
        assert storage._host_key(url) == storage._host_key.__wrapped__(url)
        assert storage._section_key(url) == storage._section_key.__wrapped__(url)
        assert display_host(url) == display_host.__wrapped__(url)
        assert url_key(url) == url_key.__wrapped__(url)
    title, url = "Pull requests · anthropics/claude-code · GitHub", "https://github.com/anthropics/claude-code/pulls"
    assert tab_titles._tidied(title, url) == tab_titles.tidy(title, url) == "Pull requests · anthropics/claude-code"


def test_a_long_address_is_worked_out_each_time_never_kept():
    # (a data: address can be a whole picture: kept, thousands of them would stay in memory)
    from browser import storage
    picture = "data:image/png;base64," + "A" * 50_000
    before = storage._host_key.kept.cache_info().currsize
    assert storage._host_key(picture) == ""
    assert storage._host_key.kept.cache_info().currsize == before


def _wait_for_writes(store):
    with store._history_writing:  # (a write on its way holds it)
        pass


def test_history_saved_on_a_thread_lands_and_the_newest_wins(store):
    store.record_history("https://a.example/", "A")
    store.save_history(background=True)
    _wait_for_writes(store)
    assert [h["url"] for h in json.loads(store.history_path.read_text())["history"]] == ["https://a.example/"]
    store.record_history("https://b.example/", "B")
    store.save_history()  # (quitting: now, before it goes on)
    newest = store.history_path.read_text()
    store._write_history('{"version": 1, "history": []}', 1)  # (a slower, older save arriving last)
    assert store.history_path.read_text() == newest


def test_history_that_could_not_be_saved_is_saved_with_the_next_change(store, monkeypatch):
    from browser import storage

    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")
    store.record_history("https://a.example/", "A")
    monkeypatch.setattr(storage, "write_encoded", full)
    store.save_history(background=True)
    _wait_for_writes(store)
    assert store._history_dirty  # (still to be written)


def test_a_downloaded_block_list_is_read_off_the_window_and_an_error_page_isnt_kept(qapp, data_dir):
    from PyQt6.QtNetwork import QNetworkReply
    from browser import adblock
    from browser.models import Store
    from browser import storage
    blocker = adblock.AdBlocker(Store(storage.session_path()), None)
    path = blocker._list_paths()[0]

    class Reply:
        def __init__(self, text):
            self.text = text
        deleteLater = staticmethod(lambda: None)
        error = staticmethod(lambda: QNetworkReply.NetworkError.NoError)

        def readAll(self):
            return self.text.encode()

    def settle(condition):
        end = time.monotonic() + 5
        while not condition() and time.monotonic() < end:
            QCoreApplication.processEvents()
            time.sleep(0.01)
        return condition()
    blocker._list_downloaded(Reply("<html>Rate limited</html>"), path)
    time.sleep(0.3)
    QCoreApplication.processEvents()
    assert not path.exists() and "ads0.example.org" not in blocker.domains
    blocker._list_downloaded(Reply("\n".join(f"0.0.0.0 ads{i}.example.org" for i in range(800))), path)
    assert settle(lambda: "ads799.example.org" in blocker.domains)
    assert "doubleclick.net" in blocker.domains  # (the built-in ones stay)
    assert path.exists() and (path.parent / adblock.PARSED).exists()  # (read back, quickly, next launch)

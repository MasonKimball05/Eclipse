# The Library's search, by every word and in what notes and answers say, and Stop Watching's Undo.

from browser import storage


def test_the_library_finds_every_word_and_whats_in_a_note(window):
    window.store.history = [{"url": "https://docs.example/3/", "title": "Docs · Python 3", "ts": 2},
                            {"url": "https://other.example/", "title": "Python the snake", "ts": 1}]
    notes, answers = storage.data_dir() / "notes", storage.data_dir() / "browse"
    for folder in (notes, answers):
        folder.mkdir(exist_ok=True)
    (notes / "words1.md").write_text("# Groceries\n\neggs\n- oat milk, the one in the blue carton\n", encoding="utf-8")
    (answers / "words1.html").write_text("<title>Best kettles</title><style>.zebra{}</style><p>The Fellow &amp; co</p>",
                                         encoding="utf-8")
    window.open_library("history")
    library = window._library
    titles = lambda words: [e["title"] for e in library.matching(words)]  # noqa: E731
    assert titles("python docs") == ["Docs · Python 3"] and len(titles("PYTHON")) == 2 and titles("python cat") == []
    library.show_section("notes")
    assert titles("groceries") == ["Groceries"] and titles("groceries carton") == ["Groceries"]
    assert "blue carton" in library.matching("carton")[0]["subtitle"] and titles("carton zebra") == []
    assert library.matching("groceries")[0]["subtitle"].endswith("words")
    library.show_section("answers")
    assert titles("fellow & co") == ["Best kettles"] and titles("zebra") == []


def test_stop_watching_has_an_undo(window):
    feature = window.feature("page_watch")
    watch = feature.watcher.add("https://shop.example/kettle", "Kettle")
    watch.update(summary="Price dropped", paused=True)
    feature.stop_watching(watch["id"])
    assert feature.watcher.find("https://shop.example/kettle") is None
    assert window.toasts[-1] == "Stopped watching shop.example"
    window.toast_action()
    assert feature.watcher.find("https://shop.example/kettle")["summary"] == "Price dropped"
    window.toast_action()  # (twice: there's one of it)
    assert len([w for w in feature.watcher.watches if w["url"].endswith("/kettle")]) == 1
    feature.watcher.remove(watch["id"])


def test_a_site_let_through_a_focus_session_is_let_through_whole(window):
    from PyQt6.QtCore import QUrl
    focus = window.feature("focus")
    focus.start(25, ["video.example"])
    page = type("Page", (), {"load": lambda _self, _url: None})()
    assert focus._keeps_away(QUrl("https://m.video.example/a")) and focus._keeps_away(QUrl("https://www.video.example/"))
    focus.open_anyway(page, QUrl("https://www.video.example/a"))
    assert not focus._keeps_away(QUrl("https://m.video.example/a"))
    focus.end(early=True)

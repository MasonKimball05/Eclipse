# Read Later and Listen to This Page, in the real window (the voice is Qt's silent one: conftest.py).

import os
import subprocess

import pytest
from live_helpers import loaded, open_page, pause, run_js, wait_until


def text_of(view):
    return run_js(view, "document.body.innerText") or ""


def test_a_page_kept_for_later_opens_without_its_site(window, site, site_root):
    from pathlib import Path
    later = window.feature("read_later")
    page = Path(site_root) / "gone.html"
    page.write_bytes((Path(site_root) / "article.html").read_bytes())
    tab = open_page(window, f"{site}/gone.html")
    later.save_tab()
    assert wait_until(lambda: later.list.items, 5) and window.toasts[-1] == "Saved to Read Later"
    item = later.list.items[0]
    window.close_tab(tab)
    page.unlink()  # (the site's gone: what's kept is all there is)
    window.open_library("later")
    library = window._library
    entries = library.matching("")
    assert [e["title"] for e in entries] == ["El nuevo café de la ciudad"]
    library.open_entry(entries[0])
    view = window.current_tab.view
    assert window.current_tab.url == f"article:{item['id']}" and window.current_tab.label == item["title"]
    assert loaded(view.view) and "tostadores independientes" in text_of(view.view)
    assert run_js(view.view, "1 + 1", 0) is None  # (JavaScript's off in it)
    assert item["read"] is True and view.original_url == f"{site}/gone.html"
    library.open_entry(entries[0])  # (the tab it's open in, not a second)
    assert len([t for t in window.store.all_tabs() if t.url.startswith("article:")]) == 1
    library.show_section("later")
    library._remove(library.matching("")[0])
    assert not later.list.items and not any(t.url.startswith("article:") for t in window.store.all_tabs())


def test_a_link_is_read_unseen_and_one_with_no_article_is_its_link(window, site):
    later = window.feature("read_later")
    tabs = len(list(window.store.all_tabs()))
    later.save_link(f"{site}/article.html", "A link")
    assert wait_until(lambda: later.list.items, 15)
    assert later.list.items[0]["offline"] and later.list.items[0]["title"] == "El nuevo café de la ciudad"
    later.save_link(f"{site}/img.html", "Only a picture")
    assert wait_until(lambda: len(later.list.items) == 2, 15)
    assert not later.list.items[0]["offline"]
    assert len(list(window.store.all_tabs())) == tabs
    later.open(later.list.items[0])
    assert window.current_tab.url == f"{site}/img.html"


def test_a_web_page_cant_open_kept_articles(window, site):
    open_page(window, f"{site}/index.html")
    tabs = len(list(window.store.all_tabs()))
    window.current_tab.view.page().runJavaScript("window.open('article:abc')")
    pause(0.6)
    assert len(list(window.store.all_tabs())) == tabs


def listening(window, site):
    feature = window.feature("listen")
    open_page(window, f"{site}/article.html")
    feature.listen()
    assert wait_until(lambda: feature.listener.active, 8)
    return feature.listener


def test_listening_marks_the_sentence_and_goes_on_in_another_tab(window, site):
    listener = listening(window, site)
    reader, card = window.reader, listener.card
    assert [s["text"] for s in listener.sentences][:2] == \
        ["El nuevo café de la ciudad",
         "El café de especialidad ha cambiado la forma en que muchas ciudades entienden la mañana."]
    assert not any("Deportes" in s["text"] or "min read" in s["text"] for s in listener.sentences)
    marked = "[...(CSS.highlights.get('eclipse-listen') || [])].map(String).join('')"
    listener.toggle()
    assert listener.paused and wait_until(lambda: run_js(reader.view, marked) == listener.sentences[listener.at]["text"], 3)
    shots = os.environ.get("NATIVE_SHOTS")
    if shots:
        pause(0.5)
        window.grab().save(f"{shots}/listen.png")
    assert card.isVisible() and reader.listen_btn.text() == "Resume"
    labels = [a.text() for a in listener.build_menu().actions() if a.text()]
    assert labels[:2] == ["Go to Article", "Play"] and "Speed" in labels and labels[-1] == "Stop"
    listener.choose_rate(0.25)
    assert listener.paused and listener.speech.rate() == 0.25  # (chosen while paused: it doesn't start talking)
    reader.render()  # (drawn again: marked again)
    assert wait_until(lambda: run_js(reader.view, marked) == listener.sentences[listener.at]["text"], 5)
    article = window.current_tab
    open_page(window, f"{site}/index.html")
    assert not reader.isVisible() and card.isVisible()
    listener.toggle()
    at = listener.at
    assert wait_until(lambda: listener.at > at, 15), "it doesn't go on to the next sentence"
    listener.go_to_tab()
    assert window.current_tab is article and wait_until(reader.isVisible, 5)
    window.close_tab(article)
    assert not listener.active and not card.isVisible()


def test_skipping_paragraphs_to_the_end_stops(window, site):
    listener = listening(window, site)
    listener.toggle()
    blocks = []
    while listener.active and len(blocks) < 50:
        blocks.append(listener.sentences[listener.at]["block"])
        listener.next_track()
    assert blocks == sorted(set(blocks)) and len(blocks) == 6
    assert not listener.card.isVisible() and window.reader.listen_btn.text() == "Listen"


def test_the_cards_own_buttons_and_closing_the_window(window, site):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    listener = listening(window, site)
    card, article = listener.card, window.current_tab
    card.play_btn.click()
    assert listener.paused and window.reader.listen_btn.text() == "Resume"
    block = listener.sentences[listener.at]["block"]
    card.next_btn.click()
    assert listener.sentences[listener.at]["block"] > block and listener.paused
    card.play_btn.click()
    assert not listener.paused
    open_page(window, f"{site}/index.html")
    QTest.mouseClick(card, Qt.MouseButton.LeftButton)  # (its body: back to the article)
    assert window.current_tab is article
    window.emit("put_away")  # (the window closed, Eclipse still running)
    assert listener.paused and listener.active
    card.close_btn.click()
    assert not listener.active and not card.isVisible()


def test_the_voices_late_news_of_a_stop_loses_no_sentence(window, site):
    """The Mac's voice says it stopped (and even started) after the next sentence is asked for: taken for that one's
    end, skipping ahead quickly lost a sentence."""
    from PyQt6.QtTextToSpeech import QTextToSpeech
    ready, speaking = QTextToSpeech.State.Ready, QTextToSpeech.State.Speaking
    listener = listening(window, site)
    listener.next_track()
    listener.next_track()
    at = listener.at
    listener._settle.stop()  # (what it'd say next waits: a slow machine was past its 150 ms already)
    for state in (speaking, ready, speaking, ready):  # (the two it was told to stop)
        listener._state(state)
    pause(0.1)
    assert listener.at == at and not listener._saying
    listener._settle.start()
    assert wait_until(lambda: listener._saying, 2) and listener.at == at
    listener.stop()


def test_a_kept_article_can_be_listened_to(window, site):
    later, feature = window.feature("read_later"), window.feature("listen")
    open_page(window, f"{site}/article.html")
    later.save_tab()
    assert wait_until(lambda: later.list.items, 5)
    later.open(later.list.items[0])
    view = window.current_tab.view
    assert loaded(view.view)
    feature.listen()
    assert wait_until(lambda: feature.listener.active, 5) and view.listen_btn.text() == "Pause"
    window.close_tab()
    assert not feature.listener.active


def test_the_native_library_lists_read_later(window, site, monkeypatch):
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    from browser import native
    if not native.available():
        pytest.skip("the native pages aren't built")
    later = window.feature("read_later")
    later.list.add("https://example.com/a", "Something to read")
    window.open_library("later")
    library = window._library
    state = library.page.state()
    assert [s["key"] for s in state["sections"]] == ["history", "later", "constellations", "archive", "notes", "answers"]
    assert [(e["title"], e["subtitle"]) for e in state["entries"]] == [("Something to read", "example.com · Link only")]
    shots = os.environ.get("NATIVE_SHOTS")
    if shots:
        pause(0.8)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(library.page.window_number()), f"{shots}/later.png"])
    library._act("remove", {"id": state["entries"][0]["id"]})
    assert not later.list.items and library.page.state()["entries"] == []
    library.close()


def test_an_empty_librarys_title_stays_at_the_top(window):
    from browser.library import LibraryWindow
    library = LibraryWindow(window)
    library.resize(900, 680)
    for section in ("notes", "answers", "archive", "history"):
        library.open(section)
        pause(0.1)
        inside = library.search.mapTo(library, library.search.rect().topLeft()).y()
        assert inside < 110, section
        assert library.clear_btn.isHidden() or library.clear_btn.width() < 200, section
    library.close()


def test_the_librarys_search_box_stays_put_and_its_chosen_row_can_be_read(window):
    from PyQt6.QtGui import QColor
    from browser.library import ENTRY, LibraryWindow
    from browser.theme import contrast
    window.feature("constellations").store.new("Biology paper", "mla", {"sources": 4})
    library = LibraryWindow(window)
    library.resize(900, 680)
    library.show()
    places = set()
    for section in ("notes", "answers", "archive", "history", "constellations"):
        library.open(section)
        pause(0.1)
        places.add(library.search.y())
    assert len(places) == 1  # (Empty Archive… beside the title pushed it down)
    row = next(i for i in range(library.list.count()) if library.list.item(i).data(ENTRY))
    library.list.setCurrentRow(row)
    pause(0.1)
    at = library.list.visualItemRect(library.list.item(row))
    shown = library.list.viewport().grab().toImage()
    scale, accent = shown.devicePixelRatio(), QColor(window.theme.accent)
    icon = [shown.pixelColor(round((at.left() + 12 + x) * scale), round((at.center().y() - 8 + y) * scale))
            for x in range(16) for y in range(16)]
    assert max(contrast(c, accent) for c in icon) > 0.6 * contrast(QColor(window.theme.on_accent), accent)
    library.close()
    for one in list(window.feature("constellations").store.all()):
        window.feature("constellations").delete(one)

"""Writing a paper in its Constellation, checking one, flashcards, books, reminders, and highlights kept as quotations."""
import datetime
import json

import pytest
from PyQt6.QtCore import QMimeData, QPoint, Qt
from PyQt6.QtGui import QTextCursor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QMenu

from browser import constellation_page as cp
from browser import draft_page, flashcards, open_library
from live_helpers import open_page, run_js, wait_until
from test_constellation_live import feature  # noqa: F401


def page_of(window, feature, one, view):  # noqa: F811
    one["view"] = view
    feature.store.save(one)
    feature.enter(one["id"])
    page = window.store.active_space.front.view
    page.refresh()
    return page


def book(feature, one, family, title, year):  # noqa: F811
    return feature.store.add(one, {"kind": "book", "title": title, "authors": [{"family": family, "given": "Ann"}], "publisher": "Knopf", "date": [year]})[0]


@pytest.fixture
def paper(window, feature):  # noqa: F811
    one = feature.store.new("Symbols", "mla")
    burke, hare = book(feature, one, "Burke", "Language as Symbolic Action", 1966), book(feature, one, "Hare", "Another Book", 2011)
    quote = feature.store.quote(one, burke, "Man is the symbol-using animal.", "16")
    return one, burke, hare, quote


def said(feature, one):  # noqa: F811
    from browser import draft_text
    return draft_text.page(feature.draft(one["id"]).data(), one["sources"], one["style"])[0]


def test_a_paper_is_written_with_its_sources_beside_it(window, feature, paper, monkeypatch):  # noqa: F811
    one, burke, hare, quote = paper
    page = page_of(window, feature, one, "draft")
    view = page.writing
    editor = view.editor
    editor.setFocus()
    QTest.keyClicks(editor, "Symbols are everywhere.")
    view.put(burke)
    assert "Symbols are everywhere (Burke)." in said(feature, one)  # (before the full stop)
    QTest.keyClicks(editor, " So Burke says: ")
    view.put(burke, quote)
    assert "So Burke says: “Man is the symbol-using animal” (Burke 16)." in said(feature, one)
    assert wait_until(lambda: "Language as Symbolic Action" in view.entries.text() and "Another Book" not in view.entries.text(), 3)
    assert "Another Book" in view.spare.text() and view.count.text() == "11 words"
    # A new style: every citation and the list, with nothing typed again; and what you wrote and your place in it are still there
    page.set_style("apa")
    assert wait_until(lambda: page.writing is not None and page.writing is not view, 3)
    assert "everywhere (Burke, 1966)." in said(feature, one) and "(Burke, 1966, p. 16)." in said(feature, one)
    view, editor = page.writing, page.writing.editor
    assert editor.textCursor().position() > 40
    editor.undo()
    assert "symbol-using" not in said(feature, one) and "everywhere (Burke, 1966)." in said(feature, one)
    # Kept, and read back as it was
    draft = feature.draft(one["id"])
    draft.save()
    assert feature.store.draft_file(one).exists() and feature.store.draft(one) == draft.data()
    feature.drafts.pop(one["id"])
    assert feature.draft(one["id"]).data() == draft.data()
    assert feature.draft(one["id"]).raised is False
    # Copied, it's words
    copied = []
    monkeypatch.setattr(cp.constellations, "put_on_clipboard", lambda *what: copied.append(what))
    page.refresh()
    page.writing.copy()
    assert "(Burke, 1966)" in copied[0][0] and "References" in copied[0][0] and draft_page.MARK not in copied[0][0] + copied[0][1]


def test_raised_numbers_go_after_the_full_stop_and_back(window, feature, paper):  # noqa: F811
    one, burke, hare, quote = paper
    one["style"] = "apa"
    page = page_of(window, feature, one, "draft")
    QTest.keyClicks(page.writing.editor, "Symbols are everywhere.")
    page.writing.put(burke)
    page.writing.put(hare)
    QTest.keyClicks(page.writing.editor, " So he says: ")
    page.writing.put(burke, quote)
    before = said(feature, one)
    assert "everywhere (Burke, 1966; Hare, 2011). So he says: “Man is the symbol-using animal” (Burke, 1966, p. 16)." in before
    page.set_style("ama")
    assert wait_until(lambda: "everywhere.¹,² So he says: “Man is the symbol-using animal.”¹⁽ᵖ¹⁶⁾" in said(feature, one), 3), said(feature, one)
    page.set_style("apa")
    assert wait_until(lambda: said(feature, one) == before, 3), said(feature, one)


def test_a_citation_is_clicked_for_its_page(window, feature, paper, monkeypatch):  # noqa: F811
    one, burke, hare, _quote = paper
    view = page_of(window, feature, one, "draft").writing
    view.put(hare)
    editor = view.editor
    QTest.qWait(50)
    at = said(feature, one) and editor.document().toRawText().index(draft_page.MARK) if hasattr(editor.document(), "toRawText") else 0
    cursor = QTextCursor(editor.document())
    cursor.setPosition(at)
    spot = editor.cursorRect(cursor).center()
    assert editor.cite_at(QPoint(spot.x() + 12, spot.y())) == at and editor.cite_at(QPoint(spot.x() + 400, spot.y())) == -1
    menu = QMenu()
    monkeypatch.setattr("browser.prompts.ask_text", lambda _w, _t, _m, then, **_k: then("44"))
    view.fill_cite_menu(menu, at)
    next(a for a in menu.actions() if a.text().startswith("Add a Page")).trigger()
    assert "(Hare 44)" in said(feature, one)
    # Its source removed: it says so rather than going without a word
    feature.store.remove_source(one, hare)
    assert "[source removed]" in said(feature, one)
    # What's typed after a citation is words
    page = window.store.active_space.front.view
    assert wait_until(lambda: page.writing is not None and page.writing is not view, 3)
    editor = page.writing.editor
    editor.moveCursor(QTextCursor.MoveOperation.End)
    QTest.keyClicks(editor, " and more")
    assert said(feature, one).endswith("[source removed] and more")


def test_pasting_keeps_the_words_and_leaves_the_looks(window, feature, paper):  # noqa: F811
    one, burke, _hare, _quote = paper
    editor = page_of(window, feature, one, "draft").writing.editor
    data = QMimeData()
    data.setHtml("<h1>My Title</h1><p style='color:red;font-size:40px'>Some <b>bold</b> and <i>slanted</i> words.</p><ul><li>One</li></ul><img src='https://example.com/x.png'>")
    editor.insertFromMimeData(data)
    kept = feature.draft(one["id"]).data()["paragraphs"]
    assert [p["kind"] for p in kept][:2] == ["h1", ""] and {"text": "bold", "b": True} in kept[1]["runs"] and {"text": "slanted", "i": True} in kept[1]["runs"]
    # A citation cut and put back is still one
    editor.selectAll()
    editor.textCursor().removeSelectedText()
    feature.draft(one["id"]).at = 0
    editor.view.put(burke)
    editor.selectAll()
    data = editor.createMimeDataFromSelection()
    assert "(Burke)" in data.text() and "(Burke)" in data.html()
    editor.insertFromMimeData(data)
    assert [r["cite"] for p in feature.draft(one["id"]).data()["paragraphs"] for r in p["runs"] if "cite" in r] == [burke["id"]]


def test_a_paper_from_somewhere_else_is_checked(window, feature, paper):  # noqa: F811
    one, *_ = paper
    page_of(window, feature, one, "draft").writing.check()
    form = feature.dialog
    form.save()
    assert "Paste your paper" in form.wrong.text()
    form.paper.setPlainText("Symbols matter (Burke 3). Others disagree (Smith 12).")
    form.save()
    assert [some for _t, some in form.found] == [["Another Book"], ["Smith 12"]]
    one["style"] = "ama"
    form.paper.setHtml("<p>Symbols matter.<sup>1</sup> Others disagree.<sup>4</sup></p>")
    form.save()
    assert [some for _t, some in form.found] == [["Another Book"], ["4"]]
    form.paper.setPlainText("Symbols matter.1")
    form.save()
    assert "No raised numbers" in form.found[0][0]
    form.close()


def test_going_over_cards(window, feature):  # noqa: F811
    one = feature.store.new("Midterm", kind="study")
    page = page_of(window, feature, one, "cards")
    assert "draft" not in page.views and list(page.views)[0] == "cards" and page.guide is not None
    feature.store.add_cards(one, [{"front": "What do enzymes lower?", "back": "The activation energy"}, {"front": "Are they used up?", "back": "No"}])
    page.refresh()
    cards = lambda: page.findChild(cp.CardsView)  # noqa: E731
    cards().go.click()
    study = cards().study
    assert study.card["front"] == "What do enzymes lower?" and not page.going["shown"]
    QTest.keyClick(study, Qt.Key.Key_Space)
    assert wait_until(lambda: page.going["shown"] and cards().study is not study, 3)
    QTest.keyClick(cards().study, Qt.Key.Key_1)  # (not yet: round again, at the end)
    assert wait_until(lambda: cards().study is not None and cards().study.card["front"] == "Are they used up?", 3)
    for _ in range(2):
        cards().show_answer()
        page.refresh()
        cards().knew(True)
        page.refresh()
    assert page.going is None and flashcards.to_study(one["cards"]) == [] and [c["box"] for c in one["cards"]] == [1, 1]
    assert "tomorrow" in " ".join(w.text() for w in cards().findChildren(cp.QLabel)).lower() or "That's all for today" in " ".join(w.text() for w in cards().findChildren(cp.QLabel))
    # Any paper can have them
    paper = feature.store.new("Paper")
    page = page_of(window, feature, paper, "list")
    assert "cards" not in page.views
    menu = QMenu()
    page.fill_more(menu)
    next(a for a in menu.actions() if a.text() == "Flashcards").trigger()
    assert wait_until(lambda: "cards" in page.views, 3)


def test_the_wrong_button_on_a_card_is_taken_back(window, feature):  # noqa: F811
    one = feature.store.new("Midterm", kind="study")
    page = page_of(window, feature, one, "cards")
    feature.store.add_cards(one, [{"front": "First?", "back": "1"}, {"front": "Second?", "back": "2"}])
    first = one["cards"][0]
    first["box"], first["due"] = 0, ""
    page.refresh()
    cards = lambda: page.findChild(cp.CardsView)  # noqa: E731
    cards().start()
    assert not cards().study.back.isVisible() and cards().study.card is first
    cards().show_answer()
    page.refresh()
    QTest.keyClick(cards().study, Qt.Key.Key_2)
    assert first["box"] == 1 and wait_until(lambda: cards().study is not None and cards().study.card["front"] == "Second?", 3)
    assert cards().study.back.isVisible()
    QTest.keyClick(cards().study, Qt.Key.Key_Left)
    assert (first["box"], first["due"]) == (0, "") and wait_until(lambda: cards().study is not None and cards().study.card is first, 3)
    assert page.going["shown"] and len(page.going["left"]) == 2 and not cards().study.back.isVisible()
    for _ in range(2):
        cards().show_answer()
        page.refresh()
        cards().knew(True)
        page.refresh()
    # The last of all: from the message that says so
    assert page.going is None and [c["box"] for c in one["cards"]] == [1, 1]
    window.toast_action()
    assert wait_until(lambda: cards().study is not None and cards().study.card["front"] == "Second?", 3) and one["cards"][1]["box"] == 0


def test_a_card_is_found_among_many(window, feature):  # noqa: F811
    one = feature.store.new("Finals", kind="study")
    page = page_of(window, feature, one, "cards")
    feature.store.add_cards(one, [{"front": f"Question {n}?", "back": "Osmosis" if n == 3 else f"Answer {n}"} for n in range(200)])
    page.refresh()
    cards = lambda: page.findChild(cp.CardsView).cards  # noqa: E731
    assert len(cards()) == 40 and page.finder is not None
    page.finder.setFocus()
    QTest.keyClicks(page.finder, "osmosis")
    assert wait_until(lambda: [c.card["front"] for c in cards()] == ["Question 3?"], 3) and page.found.text() == "1 of 200"
    assert window.focusWidget() is page.finder and page.finder.text() == "osmosis"
    page.finder.clear()
    assert wait_until(lambda: len(cards()) == 40, 3)


def test_claudes_cards_have_words_that_are_there(window, feature, monkeypatch):  # noqa: F811
    from test_constellation_ask import FakeAI
    one = feature.store.new("Midterm", kind="study")
    article = {"title": "Enzymes", "byline": "", "site": "", "html": "<p>" + "Enzymes lower the activation energy of a reaction. " * 30 + "</p>", "words": 240, "text": 1500}
    feature.store.add(one, {"kind": "web", "title": "Enzymes", "url": "https://example.com/e"}, article)
    fake = FakeAI()
    monkeypatch.setattr(window, "assistant", lambda: fake)
    page = page_of(window, feature, one, "cards")
    page.findChild(cp.CardsView).make.click()
    assert "activation energy" in fake.asked[-1] and "Q: the question" in fake.asked[-1]
    fake.requests[-1].finished.emit('Q: What do enzymes lower?\nA: The activation energy\nFrom: "Enzymes lower the activation energy" [@1]\n\n'
                                    'Q: Who found them?\nA: Someone\nFrom: "They were found by someone" [@1]\n')
    assert [c["front"] for c in one["cards"]] == ["What do enzymes lower?"] and one["cards"][0]["source"] == one["sources"][0]["id"]


def test_a_book_by_its_isbn_or_its_title(window, feature, monkeypatch):  # noqa: F811
    one = feature.store.new("Novels")
    asked = []

    def ask(_self, path, given, then):
        asked.append((path, given))
        body = {"ISBN:9780312429980": {"title": "Wolf Hall", "authors": [{"name": "Hilary Mantel"}], "publishers": [{"name": "Picador"}], "publish_date": "2010"}} \
            if path == "/api/books" else {"docs": [{"title": "Bees", "author_name": ["Ann Lee"], "editions": {"docs": [{"title": "Bees", "publisher": ["Knopf"], "publish_date": ["2001"]}]}}]}
        then(json.dumps(body).encode(), "")
    monkeypatch.setattr(open_library.Books, "_ask", ask)
    page = page_of(window, feature, one, "list")
    page.add_box.setText("978-0-312-42998-0")
    assert page.add_button.text() == "Add" and "only this ISBN" in page.add_says.text() and not asked  # (nothing till it's pressed)
    page.add_typed()
    assert [s["title"] for s in one["sources"]] == ["Wolf Hall"] and one["sources"][0]["publisher"] == "Picador"
    menu = QMenu()
    page.fill_others(menu)
    next(a for a in menu.actions() if a.text() == "Find a Book…").trigger()
    form = feature.dialog
    form.typed.setText("bees lee")
    form.save()
    form.findChildren(cp.Choice)[0].click()
    assert [s["title"] for s in one["sources"]] == ["Wolf Hall", "Bees"] and one["sources"][1]["date"] == [2001]
    assert len(asked) == 2


def test_whats_left_is_said_and_when_its_due(window, feature, monkeypatch):  # noqa: F811
    due = datetime.date.today() + datetime.timedelta(days=2)
    one = feature.store.new("Bees", assignment={"sources": 3, "journal": 1, "due": due.isoformat()})
    book(feature, one, "Lee", "Bees", 2001)
    page = page_of(window, feature, one, "list")
    assert page.left_says.text() == "2 more sources to find, 1 from a journal"
    opened, toasts = [], []
    monkeypatch.setattr(window, "open_url", lambda url, **_k: opened.append(url))
    page.scholar.click()
    assert opened == ["https://scholar.google.com/scholar?q=Bees"]
    monkeypatch.setattr(window, "toast", lambda text, *_a: toasts.append(text))
    monkeypatch.setattr(window, "isActiveWindow", lambda: False)
    feature.remind()
    assert not toasts  # (you're not there to see it)
    monkeypatch.setattr(window, "isActiveWindow", lambda: True)
    feature.remind()
    feature.remind()
    assert toasts == ["“Bees” is due in 2 days"]


def test_a_highlight_in_here_is_a_quotation_too(window, site, feature, monkeypatch):  # noqa: F811
    one = feature.store.new("Sharing")
    feature.enter(one["id"])
    tab = open_page(window, site + "/journal.html")
    toasts = []
    monkeypatch.setattr(window, "toast", lambda *a: toasts.append(a))
    run_js(tab.view, "getSelection().selectAllChildren(document.querySelector('p')); 1")
    highlights = window.feature("highlights")
    highlights.highlight_selection(tab.view)
    assert wait_until(lambda: toasts, 6)
    assert toasts[-1][0] == "Highlighted, and quoted in “Sharing”" and len(one["quotes"]) == len(one["sources"]) == 1
    toasts[-1][1]()
    assert not one["quotes"] and not one["sources"] and not highlights.store.for_page(tab.view.url().toString())
    feature.leave()  # (outside one, a highlight is only that)
    tab = open_page(window, site + "/journal.html")
    run_js(tab.view, "getSelection().selectAllChildren(document.querySelector('p')); 1")
    highlights.highlight_selection(tab.view)
    assert wait_until(lambda: len(toasts) == 2, 6) and "quoted" not in toasts[-1][0] and not one["quotes"]


def test_the_more_menu_speaks_of_an_exam_or_of_when_its_due(window, feature):  # noqa: F811
    for kind, words in (("study", "Don't Remind Me of the Exam"), ("paper", "Don't Remind Me It's Due")):
        one = feature.store.new("Midterm", assignment={"due": "2030-01-15"}, kind=kind)
        page = page_of(window, feature, one, "list")
        page.fill_more(menu := window._menu())
        assert words in [a.text() for a in menu.actions()]

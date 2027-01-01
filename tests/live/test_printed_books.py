"""Books on paper: which edition, quotations typed in or read from a photo, one chapter; and a paper's heading and page numbers."""
import io
import json
import zipfile

import pytest
from PyQt6.QtGui import QColor, QFont, QImage, QPainter
from PyQt6.QtWidgets import QFileDialog, QMenu, QPushButton

from browser import constellation_page as cp
from browser import draft_page, draft_text, open_library, page_photo
from live_helpers import pause, wait_until
from test_constellation_draft import page_of, paper  # noqa: F401
from test_constellation_live import feature, shot  # noqa: F401

FOUND = {"docs": [{"key": "/works/OL1W", "edition_count": 9, "title": "Bees", "author_name": ["Ann Lee"], "editions": {"docs": [{"title": "Bees", "publisher": ["Knopf"], "publish_date": ["2001"]}]}}]}
EDITIONS = {"entries": [{"title": "Bees", "publishers": [who], "publish_date": str(year), "edition_name": f"{n}th ed."}
                        for n, (who, year) in enumerate([("Knopf", 2001), ("Knopf", 2004), ("Vintage", 2006), ("Vintage", 2008), ("Norton", 2010), ("Norton", 2012), ("Norton", 2015), ("Penguin", 2020)], 4)]}


def act(card_or_page, called, fill="fill_more"):
    menu = QMenu()
    getattr(card_or_page, fill)(menu)
    next(a for a in menu.actions() if a.text().startswith(called)).trigger()


def test_the_edition_you_have(window, feature, monkeypatch):  # noqa: F811
    one, asked = feature.store.new("Bees"), []

    def ask(_self, path, given, then):
        asked.append(path)
        then(json.dumps(EDITIONS if "editions" in path else FOUND).encode(), "")
    monkeypatch.setattr(open_library.Books, "_ask", ask)
    page = page_of(window, feature, one, "list")
    shot(window, "books_empty")
    page.book.click()
    form = feature.dialog
    form.typed.setText("bees")
    form.save()
    assert "9 editions" in form.findChildren(cp.Choice)[0].accessibleName() and not one["sources"]
    form.findChildren(cp.Choice)[0].click()
    choices = lambda: [c for c in form.findChildren(cp.Choice) if not c.isHidden()]  # noqa: E731
    assert asked == ["/search.json", "/works/OL1W/editions.json"] and wait_until(lambda: len(choices()) == cp.SHOWN, 3) and "2020" in choices()[0].accessibleName()
    shot(form, "books_editions")
    form.which.setText("knopf 2004")
    assert wait_until(lambda: len(choices()) == 1, 3) and "5th edition" in choices()[0].accessibleName()
    form.which.setFocus()
    form.save()  # (Return: it's the only one)
    (book,) = one["sources"]
    assert (book["publisher"], book["date"], book["edition"], book["authors"]) == ("Knopf", [2004], "5", [{"family": "Lee", "given": "Ann"}]) and "work" not in book


@pytest.fixture
def printed(window, feature):  # noqa: F811
    one = feature.store.new("Bees")
    source, _fresh = feature.store.add(one, {"kind": "book", "title": "Bees", "authors": [{"family": "Lee", "given": "Ann"}], "publisher": "Knopf", "date": [2001], "edition": "2"})
    return one, source, page_of(window, feature, one, "list")


def test_a_quotation_typed_from_a_page(window, feature, printed):  # noqa: F811
    one, source, page = printed
    card = page.findChild(cp.SourceCard)
    next(b for b in card.findChildren(QPushButton) if b.text() == "Add a Quotation…").click()
    form = feature.dialog
    assert not form.another.isEnabled()
    form.save()
    assert "Type the words" in form.wrong.text()
    form.words.setPlainText("“Bees dance to say where the flowers are.”")
    form.where.setText("12")
    assert "(Lee 12)" in form.preview.text()
    shot(form, "books_quote")
    form.another.click()
    assert form.isVisible() and form.words.toPlainText() == "" and form.where.text() == "12"
    form.words.setPlainText("They sleep, too.")
    form.where.setText("14-15")
    form.save()
    assert [(q["text"], q["where"], q["source"]) for q in one["quotes"]] == [("Bees dance to say where the flowers are.", "12", source["id"]), ("They sleep, too.", "14-15", source["id"])]
    assert wait_until(lambda: len(page.findChildren(cp.QuoteRow)) == 2, 5)
    shot(window, "books_card")
    window.resize(760, 800)
    assert wait_until(lambda: page.scroll.widget().width() <= page.scroll.viewport().width() and page.add_box.width() > 120, 5), page.add_box.width()
    shot(window, "books_narrow")


def test_one_chapter_and_a_library(window, feature, printed, monkeypatch):  # noqa: F811
    one, _source, page = printed
    opened = []
    monkeypatch.setattr(window, "open_url", lambda url, **_k: opened.append(url))
    act(page.findChild(cp.SourceCard), "Find It in a Library")
    assert opened == ["https://search.worldcat.org/search?q=Bees%20Lee"]
    act(page.findChild(cp.SourceCard), "Cite a Chapter")
    form = feature.dialog
    form.authors.setPlainText("Bo, Carl")
    form.title.setText("How They Dance")
    form.boxes["pages"].setText("90-94")
    form.save()
    chapter = one["sources"][-1]
    assert (chapter["kind"], chapter["container"], chapter["publisher"], chapter["date"], chapter["edition"]) == ("chapter", "Bees", "Knopf", [2001], "2") and len(one["sources"]) == 2
    assert chapter["editors"] == [{"family": "Lee", "given": "Ann"}] and chapter["authors"] == [{"family": "Bo", "given": "Carl"}]


def test_a_chapter_of_a_book_thats_online_too(window, feature):  # noqa: F811
    one = feature.store.new("Bees")
    book, _fresh = feature.store.add(one, {"kind": "book", "title": "Bees", "authors": [{"family": "Lee", "given": "Ann"}], "url": "https://example.com/bees"})
    was = dict(book)
    page = page_of(window, feature, one, "list")
    act(page.findChild(cp.SourceCard), "Cite a Chapter")
    feature.dialog.title.setText("How They Dance")
    feature.dialog.save()
    assert [s["kind"] for s in one["sources"]] == ["book", "chapter"] and book == was


def photo(path):
    image = QImage(1600, 700, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    p = QPainter(image)
    font = QFont("Georgia")
    font.setPixelSize(54)
    p.setFont(font)
    for n, said in enumerate(("Bees dance to tell the others where the", "flowers are, and how far away. Nobody", "taught them how to do that.")):
        p.drawText(80, 140 + 110 * n, said)
    # (978-0-312-42998-0, as its bars)
    left, odd = "0001101 0011001 0010011 0111101 0100011 0110001 0101111 0111011 0110111 0001011".split(), "978031242998 0".replace(" ", "")
    even = [one[::-1].translate(str.maketrans("01", "10")) for one in left]
    right = [one.translate(str.maketrans("01", "10")) for one in left]
    first = "LGGLGL"  # (for a 9)
    bars = "101" + "".join((left if kind == "L" else even)[int(d)] for kind, d in zip(first, odd[1:7])) + "01010" + "".join(right[int(d)] for d in odd[7:]) + "101"
    for n, bar in enumerate(bars):
        if bar == "1":
            p.fillRect(100 + n * 5, 470, 5, 180, QColor("black"))
    p.end()
    assert image.save(str(path))
    return str(path)


def test_a_photo_of_the_page(window, feature, printed, tmp_path, monkeypatch):  # noqa: F811
    if not page_photo.available():
        pytest.skip("only with the native pages")
    one, source, _page = printed
    path = photo(tmp_path / "é page.png")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_a: (path, ""))
    form = cp.QuoteForm(feature, one, source)
    feature._show(form)
    form.from_photo()
    assert wait_until(lambda: "flowers" in form.words.toPlainText(), 40), form.wrong.text()
    assert sum(w in form.words.toPlainText() for w in ("Bees", "dance", "others", "Nobody", "taught")) >= 4 and "\n" not in form.words.toPlainText() and "check them" in form.wrong.text() and not one["quotes"]
    asked = []
    monkeypatch.setattr(open_library.Books, "isbn", lambda _self, isbn, _done: asked.append(isbn))
    book = cp.BookForm(feature, one)
    feature._show(book)
    book.from_photo()
    assert wait_until(lambda: asked == ["9780312429980"], 40), book.wrong.text()
    # Closed while one's being read
    for form in (cp.QuoteForm(feature, one, source), cp.BookForm(feature, one)):
        feature._show(form)
        form.from_photo()
        form.close()
        pause(2.5)
    assert len(asked) == 1 and not one["quotes"] and len(one["sources"]) == 1
    book = cp.BookForm(feature, one)
    feature._show(book)
    (tmp_path / "not.png").write_text("no")
    path = str(tmp_path / "not.png")
    book.from_photo()
    assert wait_until(lambda: "couldn't be opened" in book.wrong.text(), 20)


def test_a_papers_heading(window, feature, paper, tmp_path, monkeypatch):  # noqa: F811
    one = paper[0]
    monkeypatch.setitem(window.store.settings, draft_page.NAME, "")
    monkeypatch.setitem(window.store.settings, draft_page.SCHOOL, "")
    page = page_of(window, feature, one, "draft")
    view, draft = page.writing, feature.draft(one["id"])
    view.editor.insertPlainText("Symbols are everywhere.")
    assert view.top_says.isHidden()
    view.top.click()
    form = feature.dialog
    form.save()
    assert "your name" in form.wrong.text().lower() and "school" not in form.boxes
    form.boxes["name"].setText("Jane Doe")
    assert form.boxes["last"].placeholderText() == "Doe"
    form.boxes["teacher"].setText("Professor Lee")
    form.boxes["date"].setText("Jan 15, 2027")
    shot(form, "head_form")
    form.save()
    assert feature.store.draft(one)["head"] == {"name": "Jane Doe", "teacher": "Professor Lee", "date": "2027-01-15"}
    assert wait_until(lambda: view.top_says.text() == "At the top: Jane Doe · Professor Lee · 15 January 2027", 3) and window.store.settings[draft_page.NAME] == "Jane Doe"
    shot(window, "head_draft")
    copied = []
    monkeypatch.setattr("browser.constellations.put_on_clipboard", lambda *a: copied.append(a))
    view.copy()
    assert copied[0][0].startswith("Jane Doe\nProfessor Lee\n15 January 2027\n\nSymbols are")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a: (str(tmp_path / "Paper.docx"), ""))
    view.save()
    archive = zipfile.ZipFile(io.BytesIO((tmp_path / "Paper.docx").read_bytes()))
    assert ">Doe </w:t>" in archive.read("word/header1.xml").decode() and "Professor Lee" in archive.read("word/document.xml").decode()
    # Some of it copied has none of it, the paper's look can still change, and off again
    assert "head" not in draft.data(0, 5) and draft_text.corner(draft.data(), "mla") == "Doe "
    window.resize(760, 800)
    assert wait_until(lambda: page.scroll.widget().width() <= page.scroll.viewport().width(), 5)
    shot(window, "head_narrow")
    view.top.click()
    next(b for b in feature.dialog.findChildren(QPushButton) if b.text().startswith("Take It Off")).click()
    assert "head" not in feature.store.draft(one) and wait_until(view.top_says.isHidden, 3)

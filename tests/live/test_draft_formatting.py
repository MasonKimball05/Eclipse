"""How a paper looks: fonts, sizes, spacing, indents and lists, on the page, copied, and saved as Word."""
import io
import time
import zipfile

import pytest
from PyQt6.QtCore import QMimeData, Qt
from PyQt6.QtGui import QTextCursor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QFileDialog, QMenu

from browser import constellation_page as cp
from browser import draft_text
from live_helpers import wait_until
from test_constellation_draft import page_of, paper  # noqa: F401
from test_constellation_live import feature, shot  # noqa: F401


@pytest.fixture
def written(window, feature, paper):  # noqa: F811
    one, burke, _hare, _quote = paper
    view = page_of(window, feature, one, "draft").writing
    draft = feature.draft(one["id"])
    cursor = QTextCursor(draft.doc)
    draft.put(cursor, draft_text.clean({"paragraphs": [
        {"kind": "h1", "runs": [{"text": "Symbols and Us"}]}, {"kind": "", "runs": [{"text": "Symbols are everywhere "}, {"cite": burke["id"], "where": "3"}, {"text": "."}]},
        {"kind": "", "runs": [{"text": "First thing"}]}, {"kind": "", "runs": [{"text": "Second thing"}]}, {"kind": "", "runs": [{"text": "The end."}]}]})["paragraphs"])
    return one, view, draft


def select(editor, first, last=None):
    """These lines, whole."""
    cursor = QTextCursor(editor.document().findBlockByNumber(first))
    end = editor.document().findBlockByNumber(first if last is None else last)
    cursor.setPosition(end.position() + end.length() - 1, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)


def press(fill, called):
    menu = QMenu()
    fill(menu)
    next(a for a in menu.actions() if a.text().startswith(called)).trigger()


def lines(draft):
    return draft.data()["paragraphs"]


def test_the_whole_paper_or_only_whats_selected(window, feature, written):  # noqa: F811
    _one, view, draft = written
    editor = view.editor
    editor.moveCursor(QTextCursor.MoveOperation.End)
    assert view.font.text() == "Times New Roman ▾" and view.size.text() == "12 ▾" and view.align.text() == "Left ▾"
    press(view.fill_fonts, "Georgia")
    press(view.fill_sizes, "11")
    press(view.fill_spacing, "1.5")
    data = draft.data()
    assert data["look"] == {"font": "Georgia", "size": 11, "spacing": 1.5} and not any("font" in r for p in data["paragraphs"] for r in p["runs"])
    assert view.font.text() == "Georgia ▾" and editor.document().findBlockByNumber(1).blockFormat().lineHeight() == 150
    # Some words of their own; the citation among them too
    select(editor, 1)
    press(view.fill_fonts, "Arial")
    press(view.fill_sizes, "14")
    assert all(r["font"] == "Arial" and r["size"] == 14 for r in lines(draft)[1]["runs"]) and "font" not in lines(draft)[2]["runs"][0] and "look" in draft.data()
    assert view.font.text() == "Arial ▾"
    select(editor, 0, 2)
    assert view.font.text() == "Fonts ▾"  # (some of each)
    # What's changed is taken back a step at a time, the whole paper's too
    editor.undo()
    editor.undo()
    assert not any("font" in r for p in lines(draft) for r in p["runs"])
    editor.undo()
    assert "spacing" not in draft.data()["look"] and editor.document().findBlockByNumber(1).blockFormat().lineHeight() == 200
    editor.redo()
    assert draft.data()["look"]["spacing"] == 1.5
    # Set for all of it, nothing's left behind
    select(editor, 1)
    press(view.fill_fonts, "Arial")
    editor.moveCursor(QTextCursor.MoveOperation.End)
    press(view.fill_fonts, "Verdana")
    assert not any("font" in r for p in lines(draft) for r in p["runs"]) and draft.data()["look"]["font"] == "Verdana"
    press(view.fill_more, "Put the Paper Back")
    assert "look" not in draft.data()


def test_all_of_it_selected_is_the_whole_paper(window, feature, written):  # noqa: F811
    one, view, draft = written
    burke = one["sources"][0]
    view.editor.selectAll()
    press(view.fill_fonts, "Arial")
    view.editor.selectAll()
    press(view.fill_spacing, "Single")
    assert draft.data()["look"] == {"font": "Arial", "spacing": 1.0}
    view.editor.moveCursor(QTextCursor.MoveOperation.End)
    view.put(burke)
    markup = draft_text.page(draft.data(), one["sources"], one["style"])[1]
    assert "Works Cited" in markup and markup.count("font-family: 'Arial'") == markup.count("font-family")
    # And one put among words of another font is in theirs
    select(view.editor, 2)
    press(view.fill_fonts, "Georgia")
    cursor = view.editor.textCursor()
    cursor.setPosition(cursor.selectionEnd())
    view.editor.setTextCursor(cursor)
    view.put(burke)
    assert all(r["font"] == "Georgia" for r in lines(draft)[2]["runs"]) and "cite" in lines(draft)[2]["runs"][-1]
    # Narrow, and with nothing in it
    window.resize(760, 800)
    page = window.store.active_space.front.view
    assert wait_until(lambda: page.scroll.widget().width() <= page.scroll.viewport().width(), 5)
    view.editor.selectAll()
    view.editor.textCursor().removeSelectedText()
    shot(window, "draft_narrow")


def test_lines_marks_and_lists(window, feature, written):  # noqa: F811
    _one, view, draft = written
    editor = view.editor
    select(editor, 2, 3)
    press(view.fill_lists, "Numbered")
    assert [p.get("list") for p in lines(draft)] == [None, None, "number", "number", None]
    assert editor.document().findBlockByNumber(3).textList().itemText(editor.document().findBlockByNumber(3)) == "2."
    select(editor, 3)
    press(view.fill_indents, "Move In")
    assert [p.get("level") for p in lines(draft)][2:4] == [0, 1]
    press(view.fill_indents, "Move Out")
    assert editor.document().findBlockByNumber(3).textList().count() == 2
    # Return goes on with it, and on an empty line, ends it
    editor.moveCursor(QTextCursor.MoveOperation.EndOfBlock)
    editor.setFocus()
    QTest.keyClick(editor, Qt.Key.Key_Return)
    QTest.keyClicks(editor, "Third")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    QTest.keyClick(editor, Qt.Key.Key_Return)
    QTest.keyClicks(editor, "After")
    assert [(p.get("list"), "".join(r.get("text", "") for r in p["runs"])) for p in lines(draft)][2:6] == [
        ("number", "First thing"), ("number", "Second thing"), ("number", "Third"), (None, "After")]
    # Backspace at the start of one takes it out, and no further in than any other line
    editor.setTextCursor(QTextCursor(editor.document().findBlockByNumber(4)))
    QTest.keyClick(editor, Qt.Key.Key_Backspace)
    block = editor.document().findBlockByNumber(4)
    assert block.textList() is None and block.blockFormat().indent() == 0 and block.blockFormat().textIndent() == 48
    # Where it is across, how far in, and marks
    press(view.fill_aligns, "Right")
    press(view.fill_indents, "Move In")
    assert lines(draft)[4]["as"] == {"align": "right", "left": 0.5} and view.align.text() == "Right ▾"
    select(editor, 1)
    view.marks["b"].click()
    view.marks["u"].click()
    press(view.fill_more, "Struck")
    assert view.marks["b"].isChecked() and {"text": "Symbols are everywhere ", "b": True, "u": True, "s": True} in lines(draft)[1]["runs"]
    view.marks["b"].click()
    assert "b" not in lines(draft)[1]["runs"][0] or lines(draft)[1]["runs"][0]["b"] is False
    press(view.fill_spacing, "Single")
    assert lines(draft)[1]["as"] == {"spacing": 1.0} and "look" not in draft.data()
    press(view.fill_more, "Clear Formatting")
    assert "as" not in lines(draft)[1] and lines(draft)[1]["runs"][0]["u"]
    shot(window, "draft_format")
    # Kept, and the same when it's opened again
    before = draft.data()
    draft.save()
    feature.drafts.pop(_one["id"])
    assert feature.draft(_one["id"]).data() == before


def test_a_new_style_moves_the_title(window, feature, written):  # noqa: F811
    one, view, draft = written
    block = lambda: draft.doc.findBlockByNumber(0)  # noqa: E731
    assert block().blockFormat().alignment() & Qt.AlignmentFlag.AlignHCenter and block().begin().fragment().charFormat().fontWeight() < 600
    page = window.store.active_space.front.view
    page.set_style("cse")
    assert wait_until(lambda: page.writing is not None and page.writing is not view, 3)
    assert block().blockFormat().alignment() & Qt.AlignmentFlag.AlignLeft and block().begin().fragment().charFormat().fontWeight() >= 700


def test_copied_and_saved_as_word(window, feature, written, tmp_path, monkeypatch):  # noqa: F811
    one, view, draft = written
    press(view.fill_fonts, "Georgia")
    select(view.editor, 2, 3)
    press(view.fill_lists, "Bulleted")
    copied, opened = [], []
    monkeypatch.setattr(cp.constellations, "put_on_clipboard", lambda *what: copied.append(what))
    view.copy()
    assert "font-family: 'Georgia'; font-size: 12pt" in copied[0][1] and "<ul" in copied[0][1] and "• First thing\n• Second thing" in copied[0][0]
    # Part of it, put back, is as it was
    data = view.editor.createMimeDataFromSelection()
    assert isinstance(data, QMimeData) and "<li" in data.html() and "Georgia" in data.html()
    view.editor.moveCursor(QTextCursor.MoveOperation.End)
    QTest.keyClick(view.editor, Qt.Key.Key_Return)
    view.editor.insertFromMimeData(data)
    assert [p.get("list") for p in lines(draft)][-2:] == ["bullet", "bullet"]
    path = tmp_path / "Symbols"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a: (str(path), ""))
    monkeypatch.setattr(window, "open_url", lambda url, **_k: opened.append(url))
    press(view.fill_saves, "Save as Word")
    text = zipfile.ZipFile(io.BytesIO((tmp_path / "Symbols.docx").read_bytes())).read("word/document.xml").decode()
    assert "Georgia" in text and "(Burke 3)" in text.replace("</w:t>", "") and "Works Cited" in text and "<w:numPr>" in text and not opened
    press(view.fill_saves, "Save for Google Docs")
    assert opened == ["https://docs.google.com/document/u/0/"]


def test_a_long_paper_is_quick(window, feature, written):  # noqa: F811
    _one, view, draft = written
    draft.put(draft.cursor(), [{"kind": "", "runs": [{"text": "word " * 120}]}] * 200)
    start = time.monotonic()
    press(view.fill_fonts, "Georgia")
    assert time.monotonic() - start < 2
    start = time.monotonic()
    QTest.keyClicks(view.editor, "ten letter")
    assert time.monotonic() - start < 2

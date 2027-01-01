"""Documents on a Constellation's page: attached, dropped, opened, found, taken out, and read as the assignment."""
import pytest
from PyQt6.QtCore import QMimeData, QPointF, Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QDropEvent
from PyQt6.QtWidgets import QFileDialog, QMenu, QPushButton

from browser import constellation_page, documents
from live_helpers import open_page, pause, wait_until
from test_constellation_live import feature, shot  # noqa: F401


@pytest.fixture
def opened(monkeypatch):
    some = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: some.append(url.toLocalFile()) or True)
    return some


def files(tmp_path, *names):
    out = []
    for name in names:
        (tmp_path / name).write_text(f"What {name} says. ")
        out.append(str(tmp_path / name))
    return out


def inside(window, feature, kind="paper", view="documents"):  # noqa: F811
    one = feature.store.new("Biology paper", kind=kind)
    feature.enter(one["id"])
    page = window.current_tab.view
    page.set_view(view)
    assert wait_until(lambda: page.isVisible() and (page.documents is not None or view != "documents"), 5)
    return one, page


def press(widget, words):
    next(b for b in widget.findChildren(QPushButton) if b.text() == words).click()


def drop(page, paths):
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(p) for p in paths])
    page.dropEvent(QDropEvent(QPointF(50, 50), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))


@pytest.mark.parametrize("kind", ["paper", "talk", "biochem", "study", "code"])
def test_attached_in_every_kind(window, feature, tmp_path, monkeypatch, opened, kind):  # noqa: F811
    one, page = inside(window, feature, kind)
    assert page.views["documents"].isChecked() and not page.documents.cards
    shot(window, f"documents_{kind}_empty")
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *_a: (files(tmp_path, "Rubric.docx", "Notes.txt"), ""))
    page.documents.attach.click()
    assert wait_until(lambda: page.documents is not None and len(page.documents.cards) == 2, 5)
    assert feature.said[-1] == "2 documents attached to “Biology paper”"
    press(page.documents.cards[0], "Open")
    assert len(opened) == 1 and opened[0].startswith(str(feature.store.folder)) and opened[0].endswith("Notes.txt")  # (its own copy)
    page.documents.attach.click()  # (the same again: not twice)
    assert wait_until(lambda: "attached already" in feature.said[-1], 5) and len(one["documents"]) == 2


def test_dropped_on_the_page(window, feature, tmp_path):  # noqa: F811
    one, page = inside(window, feature, view="draft")
    drop(page, files(tmp_path, "Slides.pptx"))
    assert wait_until(lambda: len(one["documents"]) == 1, 5) and feature.said[-1].startswith("“Slides.pptx” attached")
    # On the list of sources a PDF is one of those, and the rest are attached
    kept = []
    feature_add = feature.add_pdf
    feature.add_pdf = lambda path, one: kept.append(path)
    try:
        page.set_view("list")
        some = files(tmp_path, "Article.pdf", "Data.xlsx")
        drop(page, some)
        assert wait_until(lambda: len(one["documents"]) == 2, 5) and kept == some[:1]
    finally:
        feature.add_pdf = feature_add


def test_found_removed_and_brought_back(window, feature, tmp_path):  # noqa: F811
    one, page = inside(window, feature)
    feature.attach(files(tmp_path, "Rubric.docx", "Lab data.xlsx", "run.command", "Reading.pdf"), one)
    assert wait_until(lambda: page.documents is not None and len(page.documents.cards) == 4, 5)
    shot(window, "documents_some")
    page.find_here()
    page.finder.setText("lab")
    assert [c.isVisible() for c in page.documents.cards].count(True) == 1 and page.found.text() == "1 of 4"
    page.finder.clear()
    card = next(c for c in page.documents.cards if c.entry["name"] == "run.command")
    assert "Open" not in [b.text() for b in card.findChildren(QPushButton)]  # (it'd run)
    said = [b.text() for b in next(c for c in page.documents.cards if c.entry["name"] == "Reading.pdf").findChildren(QPushButton)]
    assert said == ["Open", "Add as a Source", "•••"]
    toast = []
    window.toast = lambda text, *rest: toast.append((text, *rest))
    try:
        card.remove()
    finally:
        del window.toast
    assert wait_until(lambda: len(page.documents.cards) == 3, 5)
    toast[0][1]()
    assert wait_until(lambda: len(page.documents.cards) == 4, 5)


def test_a_file_that_would_run_is_never_opened(window, feature, tmp_path, opened):  # noqa: F811
    one, _page = inside(window, feature)
    feature.attach(files(tmp_path, "run.command"), one)
    assert wait_until(lambda: one["documents"], 5)
    feature.open_document(one, one["documents"][0])
    assert not opened and "can't be opened from here" in feature.said[-1]


def test_a_sheet_fills_in_the_assignment(window, feature, tmp_path):  # noqa: F811
    one, page = inside(window, feature)
    (tmp_path / "Assignment.txt").write_text("Write five pages in APA, with at least 8 sources, 3 of them from peer-reviewed journals. Due January 15, 2099.")
    feature.attach([tmp_path / "Assignment.txt"], one)
    assert wait_until(lambda: page.documents is not None and page.documents.cards, 5)
    menu = QMenu()
    page.documents.cards[0].fill_more(menu)
    next(a for a in menu.actions() if a.text() == "Use as the Assignment…").trigger()
    assert wait_until(lambda: isinstance(feature.dialog, constellation_page.AssignmentForm) and feature.dialog.notes.toPlainText().startswith("Write five"), 5)
    form = feature.dialog
    assert form.cite.currentData() == "apa" and form.counts["sources"].value() == 8 and form.counts["journal"].value() == 3
    assert one["style"] == "mla"  # (till you press Save)
    form.save()
    assert one["style"] == "apa" and one["assignment"]["due"] == "2099-01-15"


def test_deleted_while_its_copied(window, feature, tmp_path, monkeypatch):  # noqa: F811
    one, _page = inside(window, feature)
    copy, folders = documents.copy_in, []

    def slowly(path, folder):
        import time
        time.sleep(0.4)
        folders.append(folder)
        copy(path, folder)
    monkeypatch.setattr(documents, "copy_in", slowly)
    feature.attach(files(tmp_path, "Notes.txt"), one)
    feature.delete(one)
    assert wait_until(lambda: folders, 5)
    pause(0.4)
    assert not folders[0].exists()


def test_it_fits_a_narrow_window(window, feature, tmp_path):  # noqa: F811
    one, page = inside(window, feature, "biochem")
    feature.attach(files(tmp_path, "A very long name for a rubric that goes on and on, final version 3.docx", "Reading.pdf"), one)
    assert wait_until(lambda: page.documents is not None and len(page.documents.cards) == 2, 5)
    before = window.size()
    window.resize(620, 700)
    pause(0.4)
    shot(window, "documents_narrow")
    assert page.scroll.horizontalScrollBar().maximum() == 0
    window.resize(before)


DOC = "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz01234/edit?tab=t.0"


def test_a_google_doc_open_in_it_is_attached(window, site, feature, monkeypatch):  # noqa: F811
    """Its address is made up on a page of ours: nothing's asked of Google."""
    one, page = inside(window, feature, view="list")
    tab = open_page(window, f"{site}/index.html")
    monkeypatch.setattr(type(tab), "url", property(lambda t: DOC if t is tab else t.__dict__.get("url", ""), lambda t, v: t.__dict__.__setitem__("url", v)), raising=False)
    monkeypatch.setattr(type(tab), "title", property(lambda t: "Pitch outline - Google Docs" if t is tab else t.__dict__.get("title", ""),
                                                     lambda t, v: t.__dict__.__setitem__("title", v)), raising=False)
    assert feature.offer()["says"] == "Attach This Doc"
    feature.open(one)
    page = window.current_tab.view
    page.look_at_open()
    assert page.open_says.text().startswith("“Pitch outline” is open in here") and page.open_add.text() == "Attach" and not feature.open_pages(one)
    shot(window, "documents_google_offered")
    page.open_add.click()
    assert [x["name"] for x in one["documents"]] == ["Pitch outline"] and not one["sources"]
    assert wait_until(lambda: page.open_here.isHidden(), 3)
    page.set_view("documents")
    assert wait_until(lambda: page.documents is not None and len(page.documents.cards) == 1, 3) and page.open_here.isHidden()
    shot(window, "documents_google")
    press(page.documents.cards[0], "Open")
    assert window.current_tab is tab and feature.offer()["says"] == "Attached"  # (its tab, not another)
    feature.take_offer()
    assert window.current_tab.view is page and one["view"] == "documents"


def test_the_draft_lines_up_with_the_other_pages(window, feature):  # noqa: F811
    one, page = inside(window, feature, view="draft")
    size = window.size()
    window.resize(1500, 860)
    try:
        left = lambda w: w.mapTo(page, w.rect().topLeft()).x()  # noqa: E731
        right = lambda w: w.mapTo(page, w.rect().topRight()).x()  # noqa: E731
        assert wait_until(lambda: page.writing.editor.width() > 700, 5)
        writing = page.writing
        assert left(writing.editor) == left(writing.copy_all) and not writing.beside.isVisible()
        edges = left(writing.editor), right(writing.editor)
        shot(window, "draft_empty")
        feature.store.add(one, {"title": "Language as Symbolic Action", "url": "https://example.com/a", "authors": [{"family": "Burke", "given": "Kenneth"}]})
        page.refresh()
        assert wait_until(lambda: page.writing is not None and page.writing.beside.isVisible() and left(page.writing.beside) > left(page.writing.editor), 5)
        writing = page.writing
        assert (left(writing.editor), right(writing.beside)) == edges
        shot(window, "draft_with_sources")
        page.set_view("list")
        assert wait_until(lambda: page.cards, 5) and (left(page.cards[0]), right(page.cards[0])) == edges
    finally:
        window.resize(size)

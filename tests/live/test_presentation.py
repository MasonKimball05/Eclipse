"""A presentation in a Constellation: slides made, typed in, moved, shown and saved."""
import zipfile

import pytest
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent
from PyQt6.QtWidgets import QApplication, QFileDialog, QMenu, QPushButton

from browser import constellation_page, constellations, slides, slides_page, slides_show
from live_helpers import pause, wait_until
from test_constellation_documents import drop
from test_constellation_live import feature, shot  # noqa: F401

OUTLINE = """Slide 1: An AI lab for every student
Spring 2027

Slide 2: Students already use it. We don't teach it.
- Most use it every week for class
  - and few were shown how
- Employers ask for it by name
Notes: Start with the survey. Then ask who has used it today.

Slide 3: What it would look like
- Ten seats
- One shared server
- Open evenings

Slide 4: One room, for one year"""


@pytest.fixture(autouse=True)
def never_full(monkeypatch):
    monkeypatch.setattr(slides_show, "FULL", False)


@pytest.fixture
def talk(window, feature):  # noqa: F811
    one = feature.store.new("Lab pitch", kind="talk")
    feature.enter(one["id"])
    page = window.current_tab.view
    assert wait_until(lambda: page.isVisible() and page.slides is not None, 5)
    return one, page


def filled(feature, one, page):  # noqa: F811
    feature.add_slides(one, slides.read(OUTLINE)[0])
    assert wait_until(lambda: page.slides is not None and page.slides.strip is not None and page.slides.deck.own == 4, 5)


def titles(one):
    return [s["title"] for s in slides.in_order(one["slides"])]


def key(widget, which, mods=Qt.KeyboardModifier.NoModifier):
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, which, mods))


def mouse(widget, kind, x, y, button=Qt.MouseButton.LeftButton):
    spot = QPointF(x, y)
    QApplication.sendEvent(widget, QMouseEvent(kind, spot, QPointF(widget.mapToGlobal(spot.toPoint())), button, button, Qt.KeyboardModifier.NoModifier))


def test_from_an_outline(window, feature, talk):  # noqa: F811
    one, page = talk
    assert list(page.views) == ["slides", "list", "map", "ask", "documents"]
    shot(window, "talk_empty")
    page.slides.start.click()
    form = feature.dialog
    assert not form.save_btn.isEnabled()
    form.box.setPlainText("Budget first\n" + OUTLINE)
    assert "That makes 4 slides" in form.says.text() and "Budget first" in form.says.text()
    shot(form, "talk_outline")
    form.save_btn.click()
    assert wait_until(lambda: page.slides.strip is not None, 5) and len(one["slides"]) == 4
    assert feature.said[-1] == "4 slides made" and page.progress.text().startswith("4 slides")
    shot(window, "talk_slides")
    page.slides.strip.choose(1)
    pause(0.3)
    big = page.slides.big
    assert abs(big.width() * 9 / 16 - big.height()) <= 1
    low = lambda: page.slides.notes.mapTo(page, page.slides.notes.rect().bottomLeft()).y()  # noqa: E731
    if window.height() >= 850:  # (a small screen, like GitHub's, makes the window shorter than asked)
        assert low() < page.height()  # (all of it at once)
    shot(window, "talk_second")
    window.resize(1024, 740)
    pause(0.3)
    bar = page.scroll.verticalScrollBar()
    title = page.slides.title
    assert title.fontMetrics().horizontalAdvance(title.text()) > title.width() - 30 and title.cursorPosition() == 0  # (too long for its box: from its start)
    shot(window, "talk_short")
    bar.setValue(bar.maximum())
    assert low() < page.height()  # (in a short window, by scrolling)
    shot(window, "talk_short_end")
    bar.setValue(0)
    window.resize(760, 800)
    assert wait_until(lambda: page.scroll.widget().width() <= page.scroll.viewport().width() and abs(big.width() * 9 / 16 - big.height()) <= 1, 5)
    shot(window, "talk_narrow")
    window.resize(1280, 850)


def test_typing_keeps_your_place(window, feature, talk):  # noqa: F811
    one, page = talk
    page.slides.add.click()
    assert wait_until(lambda: page.slides.title is not None and page._typing_in(page.slides.title), 5) and one["slides"][0]["layout"] == "title"
    view = page.slides
    view.title.setText("Pitch")
    view.title.textEdited.emit("Pitch")
    view.body.setFocus()
    view.body.insertPlainText("by me")
    pause(0.8)
    assert page.slides is view and page._typing_in(view.body)  # (kept, without the page being made again)
    assert '"by me"' in (feature.store.folder / f"{one['id']}.json").read_text()
    # A change from elsewhere, in the middle of a word
    view.body.insertPlainText(", an")
    one["name"] = "Renamed"
    feature.store.save(one)
    assert wait_until(lambda: page.slides is not view and page.slides is not None and page._typing_in(page.slides.body), 5)
    assert page.slides.body.toPlainText() == "by me, an" and page.slides.body.textCursor().position() == 9
    # Eclipse quit before it's kept
    page.slides.body.insertPlainText("d you")
    feature.shutdown()
    assert '"by me, and you"' in (feature.store.folder / f"{one['id']}.json").read_text()


def test_going_moving_and_removing(window, feature, talk):  # noqa: F811
    one, page = talk
    filled(feature, one, page)
    strip = page.slides.strip
    x = lambda i: strip.room(i).center().x()  # noqa: E731
    mouse(strip, QEvent.Type.MouseButtonPress, x(2), 30)
    mouse(strip, QEvent.Type.MouseButtonRelease, x(2), 30)
    assert page.slides.title.text() == "What it would look like"
    mouse(strip, QEvent.Type.MouseButtonPress, x(2), 30)
    mouse(strip, QEvent.Type.MouseMove, x(1), 30)
    mouse(strip, QEvent.Type.MouseMove, 5, 30)
    mouse(strip, QEvent.Type.MouseButtonRelease, 5, 30)
    assert titles(one)[0] == "What it would look like"
    assert wait_until(lambda: page.slides.strip is not strip and page.slides.at == 0 and page._typing_in(page.slides.strip), 5)
    key(page.slides.strip, Qt.Key.Key_Right, Qt.KeyboardModifier.AltModifier)
    assert titles(one)[1] == "What it would look like"
    assert wait_until(lambda: page.slides.at == 1, 5)
    page.slides.set_layout("line")
    assert wait_until(lambda: page.slides.kinds["line"].isChecked(), 5)
    menu = QMenu()
    page.slides.fill_more(menu)
    assert [a.text() for a in menu.actions() if a.text()] == ["Duplicate", "Move Earlier", "Move Later", "Remove"]
    page.slides.remove()
    assert len(one["slides"]) == 3 and wait_until(lambda: page.slides.deck.own == 3, 5)
    page.slides._again()
    assert len(one["slides"]) == 4 and wait_until(lambda: page.slides.at == 2, 5)


def test_shown(window, feature, talk):  # noqa: F811
    one, page = talk
    filled(feature, one, page)
    page.slides.strip.choose(1)
    page.slides.present.click()
    show = feature.showing
    assert show.stage is not None and show.at == 1 and show.awake is not None
    shot(show.stage, "talk_shown")
    key(show.stage, Qt.Key.Key_Space)
    mouse(show.stage, QEvent.Type.MouseButtonPress, 50, 50)
    assert show.at == 3
    key(show.stage, Qt.Key.Key_B)
    assert show.dark and show.stage.grab().toImage().pixelColor(100, 100) == QColor("#000000")
    key(show.stage, Qt.Key.Key_Right)
    assert not show.dark and show.at == 4 and show.stage.accessibleName() == "The end"
    key(show.stage, Qt.Key.Key_Left)
    awake = show.awake
    key(show.stage, Qt.Key.Key_Escape)
    assert feature.showing is None and awake.held is None
    assert wait_until(lambda: page.slides.at == 3, 5)


def test_rehearsed(window, feature, talk):  # noqa: F811
    one, page = talk
    filled(feature, one, page)
    page.slides.rehearse.click()
    speaker = feature.showing.speaker
    feature.showing.go(1)
    assert "Start with the survey" in speaker.notes.toPlainText() and speaker.where.text() == "Slide 2 of 4"
    shot(speaker, "talk_rehearse")
    speaker.close()
    assert feature.showing is None


def test_a_picture(window, feature, talk, tmp_path, monkeypatch):  # noqa: F811
    one, page = talk
    filled(feature, one, page)
    image = QImage(900, 600, QImage.Format.Format_RGB32)
    image.fill(QColor("#cc9966"))
    image.save(str(tmp_path / "Room.png"))
    page.slides.strip.choose(2)
    drop(page, [str(tmp_path / "Room.png")])
    assert wait_until(lambda: len(one["documents"]) == 1 and page.slides is not None and page.slides.deck.picture(page.slides.slide) is not None, 5)
    pause(0.3)
    shot(window, "talk_picture")
    # The same one on another: it isn't attached twice
    page.slides.strip.choose(3)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_a: (str(tmp_path / "Room.png"), ""))
    feature.choose_picture(one, page.slides.slide)
    assert wait_until(lambda: slides.in_order(one["slides"])[3]["picture"], 5) and len(one["documents"]) == 1


def test_cited_saved_and_looks(window, feature, talk, tmp_path, monkeypatch):  # noqa: F811
    one, page = talk
    source, _ = feature.store.add(one, {"title": "Symbolic Action", "kind": "book", "authors": [{"family": "Burke", "given": "Kenneth"}], "date": [1966]})
    filled(feature, one, page)
    page.slides.strip.choose(1)
    page.slides._cite(source["id"])
    assert wait_until(lambda: len(page.slides.deck) == 5 and page.slides.cite.text() == "Cite (1) ▾", 5)
    page.slides._look("paper")
    assert wait_until(lambda: page.slides.looks.text() == "Look: Paper ▾", 5)
    shot(window, "talk_paper")
    page.slides.strip.choose(4)
    assert page.slides.slide is None and page.slides.edits.isHidden() and page.slides.sources_say.isVisible()
    shot(window, "talk_sources")
    page.slides.add.click()  # (after your last, not after those)
    assert len(one["slides"]) == 5 and wait_until(lambda: page.slides.slide is not None and page.slides.at == 4, 5)
    for end in (".pptx", ".pdf"):
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, end=end: (str(tmp_path / "Pitch") + ("" if end == ".pdf" else end), ""))
        slides_page.save(feature, one, end)
        assert (tmp_path / f"Pitch{end}").exists() and feature.said[-1] == f"Saved as Pitch{end}"
    assert "ppt/slides/slide6.xml" in zipfile.ZipFile(tmp_path / "Pitch.pptx").namelist()


def test_a_paper_made_one_and_back(window, feature):  # noqa: F811
    one = feature.store.new("Pitch")
    feature.enter(one["id"])
    page = window.current_tab.view
    feature.store.write_draft(one, {"text": "What I wrote"})
    menu = QMenu()
    page.fill_more(menu)
    next(a for a in menu.actions() if a.text() == "Make It a Presentation").trigger()
    assert constellations.is_talk(one) and wait_until(lambda: page.slides is not None, 5)
    assert "draft" in page.views  # (what was written is still there)
    filled(feature, one, page)
    feature.set_kind(one, "paper")
    assert wait_until(lambda: "slides" not in page.views and page.slides is None, 5) and len(one["slides"]) == 4


class Answer:
    def __init__(self):
        from PyQt6.QtCore import QObject, pyqtSignal

        class Request(QObject):
            finished, failed = pyqtSignal(str), pyqtSignal(str)
            cancel = lambda self: None  # noqa: E731
        self.request, self.asked = Request(), ""

    def ask(self, text, *_rest, **_more):
        self.asked = text
        return self.request


def test_claude_writes_them(window, feature, talk, monkeypatch):  # noqa: F811
    one, page = talk
    ai = Answer()
    monkeypatch.setattr(window, "assistant", lambda: ai)
    feature.outline(one, "We need a room")
    form = feature.dialog
    assert form.claude.isVisible() and form.sent.isVisible()
    form.claude.click()
    assert "We need a room" in ai.asked and "Follow their outline" in ai.asked
    assert wait_until(lambda: any(b.text() == "Stop" for b in page.findChildren(QPushButton)), 5)
    ai.request.finished.emit(OUTLINE)
    assert len(one["slides"]) == 4 and "Claude can be wrong" in feature.said[-1]
    assert wait_until(lambda: page.slides.strip is not None and not any(b.text() == "Stop" for b in page.slides.findChildren(QPushButton)), 5)


def test_from_a_document(window, feature, talk, tmp_path):  # noqa: F811
    one, page = talk
    (tmp_path / "Outline.txt").write_text(OUTLINE)
    feature.attach([str(tmp_path / "Outline.txt")], one)
    assert wait_until(lambda: one["documents"], 5)
    feature.dialog = None
    feature.outline_from(one, one["documents"][0])
    assert wait_until(lambda: feature.dialog is not None, 5)
    assert len(feature.dialog.found) == 4 and feature.dialog.save_btn.isEnabled()
    feature.dialog.close()


def test_the_new_one_form(window, feature):  # noqa: F811
    feature.new()
    form = feature.dialog
    assert isinstance(form, constellation_page.AssignmentForm) and set(form.choices) == set(constellations.KINDS)
    form.pick_kind("talk")
    pause(0.3)
    assert form.form.labelForField(form.due).text() == "Presenting" and form.due.isVisible()
    shot(form, "talk_new")
    form.close()


def test_found_in_the_slides(window, feature, talk):  # noqa: F811
    one, page = talk
    filled(feature, one, page)
    page.find_here()
    assert wait_until(lambda: page.finder is not None, 5) and one["view"] == "slides"
    page.finder.setText("shared server")
    assert page.found.text() == "1 of 4" and page.slides.title.text() == "What it would look like"
    page.finder.setText("")
    assert page.slides.strip.fits is None


def test_how_a_slide_looks(window, feature, talk, tmp_path, monkeypatch):  # noqa: F811
    one, page = talk
    filled(feature, one, page)

    def press(fill, called):
        menu = QMenu()
        fill(menu)
        before = page.slides
        next(a for a in menu.actions() if a.text().startswith(called)).trigger()
        assert wait_until(lambda: page.slides is not None and page.slides is not before and page.slides.slide is not None, 5)
    page.slides.strip.choose(1)
    assert page.slides.title_size.text().startswith("Title ") and page.slides.text_size.text().startswith("Text ") and page.slides.every.isHidden()
    pause(0.7)
    assert one["id"] not in feature.typed_slides  # (only looked at: nothing to save)
    press(lambda menu: page.slides.fill_sizes(menu, "text"), "24")
    assert page.slides.text_size.text() == "Text 24 ▾" and page.slides.at == 1
    press(page.slides.fill_bullets, "Numbers")
    press(page.slides.fill_spacing, "Roomy")
    press(page.slides.fill_faces, "Georgia")
    assert page.slides.slide["as"] == {"text": 24, "bullets": "number", "spacing": 1.25} and page.slides.face.text() == "Georgia ▾"
    # Bold: the words selected, and again, not
    view = page.slides
    first = view.body.toPlainText().split("\n")[0]
    cursor = view.body.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(4, cursor.MoveMode.KeepAnchor)
    view.body.setTextCursor(cursor)
    view.marks[0].click()
    assert view.slide["body"].startswith(f"**{first[:4]}**{first[4:]}") and page.slides is view
    view.marks[0].click()
    assert view.slide["body"].startswith(first)
    view.marks[1].click()
    shot(window, "talk_format")
    # On every slide, and a new one after it has it too
    view.every.click()
    others = [s for s in one["slides"] if s["layout"] == "points"]
    assert len(others) > 1 and all(s["as"] == view.slide["as"] for s in others)
    assert wait_until(lambda: page.slides is not view and page.slides.slide is not None, 5)
    page.slides.add.click()
    assert wait_until(lambda: len(one["slides"]) == 5 and page.slides.at == 2 and page.slides.slide["as"]["text"] == 24, 5)
    opened = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a: (str(tmp_path / "Pitch"), ""))
    monkeypatch.setattr(window, "open_url", lambda url, **_k: opened.append(url))
    slides_page.save(feature, one, ".pptx", google=True)
    assert opened == ["https://docs.google.com/presentation/u/0/"] and (tmp_path / "Pitch.pptx").exists()

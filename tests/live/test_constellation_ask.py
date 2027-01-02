"""Ask, on a Constellation's page: what's sent, the answer as it comes, and what you can do with it."""
import pytest
from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtTest import QTest

from browser import constellation_helper as helper
from browser.constellations import Constellations
from live_helpers import pause, wait_until
from test_constellation_live import added, feature, shot  # noqa: F401


class FakeRequest(QObject):
    partial, finished, failed = pyqtSignal(str), pyqtSignal(str), pyqtSignal(str)

    def cancel(self):
        self.cancelled = True


class FakeAI:
    def __init__(self):
        self.asked, self.requests = [], []

    def ask(self, prompt):
        self.asked.append(prompt)
        self.requests.append(FakeRequest())
        return self.requests[-1]


@pytest.fixture
def ai(window, monkeypatch):
    ai = FakeAI()
    monkeypatch.setattr(window, "assistant", lambda other=False: ai)
    return ai


def asking(window, feature, one):  # noqa: F811
    feature.enter(one["id"])
    feature.open_view("ask")
    page = window.current_tab.view
    assert wait_until(lambda: page.isVisible() and page.ask is not None, 5)
    pause(0.1)
    return page


def test_a_question_its_answer_and_a_quotation_kept(window, site, feature, ai):  # noqa: F811
    one = feature.store.new("Biology paper", "mla", {"sources": 4, "notes": "Five pages on open data."})
    _, source, _ = added(window, feature, site + "/journal.html", one)
    page = asking(window, feature, one)
    assert not ai.asked  # (opening it asks nothing)
    text = " ".join(helper.words_of(
        feature.store.article(one, source)).split())
    words = " ".join(text.split(" ")[3:12])
    box = page.ask.box
    QTest.keyClicks(box, "What does it say?")
    QTest.keyClick(box, Qt.Key.Key_Return)
    assert len(ai.asked) == 1 and "Question: What does it say?" in ai.asked[0]
    assert "Five pages on open data." in ai.asked[0] and words in " ".join(ai.asked[0].split()) and box.toPlainText() == ""
    # Asked again while it's at it: nothing more
    page.ask.helper.ask("And this?")
    assert len(ai.asked) == 1
    # As it comes, and through the page being made again (something else in it changed)
    ai.requests[0].partial.emit("It says that " + "and so on " * 5)
    assert wait_until(lambda: page.ask.live is not None and "It says that" in page.ask.live.answer.text(), 2)
    QTest.keyClicks(page.ask.box, "next one")
    before = page.ask
    feature.store.edit(one, source, {"title": "Another Title"})
    assert wait_until(lambda: page.ask is not before, 2)
    assert "It says that" in page.ask.live.answer.text() and page.ask.box.toPlainText() == "next one"
    ai.requests[0].finished.emit(f'It says **that** "{words}" [@1], and "nobody ever said these words" [@1]. And @1 says "nor these four words".\n\nSee [this](https://bad.example/) '
                                 '![x](https://bad.example/p.png) <a href="keep:0">y</a> [@7].\n\nSEARCH: open data policy')
    assert wait_until(lambda: page.ask.turns, 2) and page.ask.live is None
    turn = page.ask.turns[0]
    said = turn.answer.text()
    assert said.count(">Keep</a>") == 1 and said.count("not found word for word") == 2 and "SRC" not in said and "bad.example" not in said and said.count('href="keep:') == 1
    assert "SEARCH" not in said and turn.searches == ["open data policy"] and not one["quotes"]
    shot(page, "ask_answer")
    # Kept: the source's own words
    turn.answer.linkActivated.emit("keep:0")
    assert [q["text"] for q in one["quotes"]] == [words.strip(" .,;:!?'\"")] and one["quotes"][0]["source"] == source["id"]
    assert wait_until(lambda: page.ask.turns and ">Kept<" in page.ask.turns[0].answer.text(), 2)
    # It's with the project when Eclipse is next opened
    assert Constellations().get(one["id"])["asked"] == one["asked"] and len(one["asked"]) == 1
    # The next question has this one with it; what it cites opens in the list
    page.ask.helper.ask("And then?")
    assert "Question: What does it say?" in ai.asked[1]
    page.ask.helper.stop()
    page.ask.turns[0].answer.linkActivated.emit("source:" + source["id"])
    assert wait_until(lambda: one["view"] == "list" and page.cards, 2)


def test_it_may_ask_for_more_but_not_for_ever(window, site, feature, ai):  # noqa: F811
    one = feature.store.new("Biology paper")
    text = "".join(f"<p>Paragraph {i} is about open data and the like, at some length, for the sake of it.</p>" for i in range(900))
    feature.store.add(one, {"title": "A long one", "url": "https://a.example/"}, {"title": "A long one", "html": text, "text": len(text)})
    page = asking(window, feature, one)
    page.ask.helper.ask("What now?")
    assert len(ai.asked[0]) < 20_000 and "READ @3" in ai.asked[0]  # (this one isn't Claude: a model at home gets less)
    ai.requests[0].partial.emit("FIND open")
    ai.requests[0].finished.emit("FIND open data")
    assert len(ai.asked) == 2 and wait_until(lambda: page.ask.live is not None and "for “open data”" in page.ask.live.doing.text(), 2)
    ai.requests[1].finished.emit("Let me look closer.\n\nREAD @1")
    assert len(ai.asked) == 3 and "Answer now" in ai.asked[2]
    ai.requests[2].finished.emit("FIND still more")
    assert len(ai.asked) == 3 and not one["asked"]
    assert wait_until(lambda: page.ask.wrong.isVisible() and page.ask.box.toPlainText() == "What now?", 2)
    # Asking for the same again: straight to answering
    page.ask.helper.ask("Again?")
    ai.requests[3].finished.emit("FIND open data")
    ai.requests[4].finished.emit("FIND open data")
    assert len(ai.asked) == 6 and "Answer now" in ai.asked[5]
    ai.requests[5].finished.emit("It's about open data.")
    assert one["asked"][-1]["answer"] == "It's about open data."


def test_failed_stopped_and_deleted(window, site, feature, ai):  # noqa: F811
    one = feature.store.new("Biology paper")
    page = asking(window, feature, one)
    assert [b.text() for b in page.ask.starters][0] == "Where should I start?"
    page.ask.starters[0].click()
    ai.requests[0].failed.emit("It's signed out")
    assert wait_until(lambda: page.ask.wrong.text() == "It's signed out" and page.ask.box.toPlainText(), 2)
    page.ask.ask()
    assert wait_until(lambda: page.ask.live is not None, 2)
    page.ask.live.stop.click()
    assert ai.requests[1].cancelled and wait_until(lambda: page.ask.live is None, 2)
    ai.requests[1].finished.emit("Too late")
    assert not one["asked"]
    page.ask.helper.ask("Once more")
    feature.delete(one)
    assert ai.requests[2].cancelled
    ai.requests[2].finished.emit("Too late")
    assert feature.store.get(one["id"]) is None


def test_an_excluded_site_isnt_sent_and_off_is_off(window, site, feature, ai, monkeypatch):  # noqa: F811
    from browser import constellation_ask
    one = feature.store.new("Biology paper")
    _, source, _ = added(window, feature, site + "/journal.html", one)
    page = asking(window, feature, one)
    monkeypatch.setattr(constellation_ask, "skipped_sites", lambda settings: ["127.0.0.1"])
    page.ask.helper.ask("What does it say?")
    assert source["title"] not in ai.asked[0] and "None yet." in ai.asked[0]
    page.ask.helper.stop()
    # Nor what was said while it still was; and with nothing more to give, asking for more isn't an answer
    feature.store.asked(one, {"question": "Before?", "answer": "It said so.", "tags": {"@1": source["id"]}, "quotes": {}, "at": 1})
    page.ask.helper.ask("Now?")
    assert "Before?" not in ai.asked[1]
    ai.requests[1].finished.emit("FIND it again")
    assert len(ai.asked) == 2 and len(one["asked"]) == 1 and page.ask.helper.wrong
    monkeypatch.setattr(window, "assistant", lambda other=False: None)
    page.refresh()
    assert not page.ask.box.isEnabled() and "Claude Features" in page.ask.about.text()
    page.ask.helper.ask("Anything?")
    assert len(ai.asked) == 2


def test_a_question_removed_and_back(window, feature, ai):  # noqa: F811
    one = feature.store.new("Biology paper")
    page = asking(window, feature, one)
    for q in ("One?", "Two?"):
        feature.store.asked(one, {"question": q, "answer": "Yes.", "tags": {}, "quotes": {}, "at": 1})
    assert wait_until(lambda: len(page.ask.turns) == 2, 2)
    undo = feature.store.remove_asked(one, one["asked"][0])
    assert [t["question"] for t in one["asked"]] == ["Two?"]
    undo()
    assert [t["question"] for t in one["asked"]] == ["One?", "Two?"]
    # A long conversation: the latest, and the rest when asked for
    for i in range(6):
        feature.store.asked(one, {"question": f"{i}?", "answer": "Yes.", "tags": {}, "quotes": {}, "at": 1})
    page.refresh()
    assert [t.turn["question"] for t in page.ask.turns] == ["5?", "4?", "3?", "2?", "1?"] and page.ask.earlier.text() == "Show Earlier (3)"
    page.ask.earlier.click()
    assert len(page.ask.turns) == 8 and page.ask.earlier is None


def test_how_an_answer_reads(window):
    import re

    from browser.constellation_ask import shown
    from browser.constellations import _checked
    one = _checked({"sources": [{"id": "a", "title": "Doe on cells", "authors": [{"family": "Doe", "given": "J"}]}]}, "x")
    reads = lambda answer, quotes: " ".join(re.sub("<[^>]*>", "", shown(answer, {"@1": "a"}, quotes, one, window.theme)[0]).split())  # noqa: E731
    quotes = {"It works very well.": ["a", "It works very well"]}
    assert reads('He says "It works very well." [@1] @1 is old.', quotes) == "He says “It works very well” (Doe). Keep Doe is old."
    assert reads('He says "It works very well." [@1].', quotes) == "He says “It works very well” (Doe). Keep"
    one["sources"].append({**one["sources"][0], "id": "b", "title": "Roe", "authors": [{"family": "Roe", "given": "R"}]})
    both = lambda answer: " ".join(re.sub("<[^>]*>", "", shown(answer, {"@1": "a", "@2": "b"}, quotes, one, window.theme)[0]).split())  # noqa: E731
    assert both('So "It works very well." [@2]') == "So “It works very well” (Doe). Keep"  # (Doe's words, whatever it said)
    assert both('"It works very well." [@2] says more.') == "“It works very well” Keep Roe says more."
    assert reads('"It works very well." It does.', quotes) == "“It works very well” Keep It does."


def attached(feature, one, tmp_path, **files):  # noqa: F811
    from browser import documents
    for its_id, (name, words) in files.items():
        (tmp_path / name).write_text(words)
        documents.copy_in(tmp_path / name, feature.store.document_folder(one, its_id))
        feature.store.add_document(one, its_id, name, len(words))


def switch(page, name):
    return next(s for s in page.ask.switches if s.text() == name)


def turned(page, name, on=True):
    before = page.ask
    switch(page, name).click()
    assert wait_until(lambda: page.ask is not None and page.ask is not before and switch(page, name).isChecked() is on, 5)


def draft(*paragraphs):
    return {"paragraphs": [{"kind": "", "runs": [{"text": p}]} for p in paragraphs]}


def test_documents_and_the_draft_only_when_switched_on(window, feature, ai, tmp_path):  # noqa: F811
    one = feature.store.new("Biology paper")
    attached(feature, one, tmp_path, d1=("Rubric.txt", "Uses at least five sources"), d2=("Diary.txt", "Nobody else's business"), d3=("Photo.png", "x"))
    feature.store.add_document(one, "d4", "Budget", 0, "https://docs.google.com/document/d/aaaaaaaaaaaaaaaaaaaaaaaa/edit")
    feature.store.write_draft(one, draft("My own unfinished words"))
    page = asking(window, feature, one)
    assert sorted(s.text() for s in page.ask.switches) == ["Diary.txt", "Rubric.txt", "Your draft"] and not any(s.isChecked() for s in page.ask.switches)
    shot(window, "ask_switches")
    # Off: nothing of them's sent, not even what they're called
    page.ask.helper.ask("What now?")
    assert len(ai.asked) == 1 and not any(w in ai.asked[0] for w in ("Rubric.txt", "five sources", "Diary", "business", "unfinished", "Budget", "Their document"))
    ai.requests[0].finished.emit("Begin.")
    # One on: that one, and nothing of the others
    turned(page, "Rubric.txt")
    assert "switched on above" in page.ask.about.text() and not ai.asked[1:]
    page.ask.helper.ask("What's asked?")
    assert wait_until(lambda: len(ai.asked) == 2, 5)
    assert "Uses at least five sources" in ai.asked[1] and not any(w in ai.asked[1] for w in ("Diary", "business", "unfinished"))
    ai.requests[1].finished.emit('Rubric.txt wants "at least five sources".')
    assert one["asked"][-1]["gave"] == ["d1"] and wait_until(lambda: "not found" not in page.ask.turns[0].answer.text(), 2)
    # Checking the draft switches that on, where you can see it
    assert wait_until(lambda: page.ask.starters[0].text() == "Check my draft", 2)
    page.ask.starters[0].click()
    assert wait_until(lambda: len(ai.asked) == 3, 5) and "My own unfinished words" in ai.asked[2] and "Uses at least five sources" in ai.asked[2]
    assert wait_until(lambda: switch(page, "Your draft").isChecked(), 2)
    ai.requests[2].finished.emit("It has none of the five.")
    shot(window, "ask_switched_on")
    # Off again: nor what was answered from it
    turned(page, "Rubric.txt", False)
    turned(page, "Your draft", False)
    page.ask.helper.ask("And now?")
    assert wait_until(lambda: len(ai.asked) == 4, 5) and "Begin." in ai.asked[3]
    assert not any(w in ai.asked[3] for w in ("five sources", "none of the five", "unfinished"))
    page.ask.helper.stop()
    # Kept for next time, as it's been left
    turned(page, "Diary.txt")
    back = Constellations().get(one["id"])
    assert {d["name"]: d.get("asks") for d in back["documents"]} == {"Budget": None, "Photo.png": False, "Diary.txt": True, "Rubric.txt": False} and not back["draft_asks"]


def test_a_document_that_cant_be_read_says_so(window, feature, ai, tmp_path):  # noqa: F811
    one = feature.store.new("Biology paper")
    attached(feature, one, tmp_path, d1=("Broken.docx", "not a Word file at all"), d2=("Notes.txt", "Some notes"))
    page = asking(window, feature, one)
    switch(page, "Broken.docx").click()
    assert wait_until(lambda: any("Broken.docx" in said and "can't be read" in said for said in feature.said), 5)
    assert wait_until(lambda: not switch(page, "Broken.docx").isChecked(), 5) and not one["documents"][1]["asks"]
    # One that was fine, and isn't by the time you ask: nothing's sent, and what you asked comes back
    turned(page, "Notes.txt")
    feature.store.document(one, one["documents"][0]).write_text("")
    page.ask.helper.ask("What do they say?")
    assert wait_until(lambda: "Notes.txt" in page.ask.helper.wrong, 5) and not ai.asked
    assert page.ask.helper.draft == "What do they say?"
    # Stopped, or deleted, while they're being read
    feature.store.document(one, one["documents"][0]).write_text("Some notes")
    page.ask.helper.ask("Again?")
    page.ask.helper.stop()
    pause(0.4)
    assert not ai.asked
    page.ask.helper.ask("Again?")
    feature.delete(one)
    pause(0.4)
    assert not ai.asked


def test_a_presentation_keeps_its_slides_and_gets_its_rubric(window, feature, ai, tmp_path):  # noqa: F811
    one = feature.store.new("Bees", kind="talk")
    feature.store.add_slides(one, [{"title": "Why bees matter", "lines": []}])
    attached(feature, one, tmp_path, d1=("Rubric.txt", "Ten slides at most"))
    page = asking(window, feature, one)
    turned(page, "Rubric.txt")
    assert wait_until(lambda: page.ask.starters[0].text() == "Check my slides", 2)
    page.ask.starters[0].click()
    assert wait_until(lambda: len(ai.asked) == 1, 5) and "Ten slides at most" in ai.asked[0] and "Why bees matter" in ai.asked[0] and "Does my slides" not in ai.asked[0]


def test_code_gets_its_spec(window, feature, ai, tmp_path):  # noqa: F811
    one = feature.store.new("Parser", kind="code")
    attached(feature, one, tmp_path, d1=("Spec.md", "It must be quick"))
    page = asking(window, feature, one)
    turned(page, "Spec.md")
    page.ask.helper.ask("What's it to do?")
    assert wait_until(lambda: len(ai.asked) == 1, 5) and "It must be quick" in ai.asked[0]


def test_many_documents_and_none(window, feature, ai, tmp_path):  # noqa: F811
    one = feature.store.new("Biology paper")
    page = asking(window, feature, one)
    assert not page.ask.switches
    shot(window, "ask_no_documents")
    attached(feature, one, tmp_path, **{f"d{i}": (f"Notes {i} & more.txt", "Words") for i in range(11)})
    assert wait_until(lambda: len(page.ask.switches) == 8, 5)
    page.ask._show_documents()
    assert wait_until(lambda: len(page.ask.switches) == 11, 5)
    shot(window, "ask_many_documents")


def test_an_excluded_site_isnt_in_the_draft_thats_sent(window, site, feature, ai, monkeypatch):  # noqa: F811
    from browser import constellation_ask
    one = feature.store.new("Biology paper")
    _, source, _ = added(window, feature, site + "/journal.html", one)
    data = draft("My own words ")
    data["paragraphs"][0]["runs"].append({"cite": source["id"], "where": ""})
    feature.store.write_draft(one, data)
    page = asking(window, feature, one)
    turned(page, "Your draft")
    page.ask.helper.ask("Well?")
    assert source["title"] in ai.asked[0].split("Their document")[1]
    page.ask.helper.stop()
    monkeypatch.setattr(constellation_ask, "skipped_sites", lambda settings: ["127.0.0.1"])
    page.ask.helper.ask("Well?")
    assert "My own words" in ai.asked[1] and source["title"] not in ai.asked[1] and "127.0.0.1" not in ai.asked[1]

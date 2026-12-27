"""Ask About This Page with other tabs added: read whether or not they're awake, and answers kept to their own rows."""

import pytest
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWebEngineCore import QWebEnginePage

from live_helpers import open_page, pause, wait_until


class _Request(QObject):
    partial = pyqtSignal(str)
    finished = pyqtSignal(str)
    failed = pyqtSignal(str)

    def cancel(self):
        pass


class _AI:
    available = True

    def __init__(self):
        self.prompts, self.requests = [], []

    def ask(self, prompt):
        self.prompts.append(prompt)
        self.requests.append(_Request())
        return self.requests[-1]


@pytest.fixture
def asking(window, site, monkeypatch):
    """(the panel, its stand-in assistant, the tab it's open on, another tab)"""
    ai = _AI()
    monkeypatch.setattr(window, "assistant", lambda other=False: ai)
    monkeypatch.setattr(window, "assistant_name", lambda ai: "Claude")
    other = open_page(window, f"{site}/index.html?other")
    tab = open_page(window, f"{site}/index.html?asked")
    window.feature("page_chat").toggle()
    chat = window.feature("page_chat").chat
    assert chat.tab is tab
    yield chat, ai, tab, other
    chat.clear()
    window.feature("page_chat").toggle()
    for opened in (tab, other):
        window.close_tab(opened)


def test_an_added_tab_put_to_sleep_since_is_woken_and_read(window, asking):
    chat, ai, _tab, other = asking
    chat.add_tab(other)
    window.put_to_sleep(other)
    assert wait_until(lambda: other.view.page().lifecycleState() == QWebEnginePage.LifecycleState.Discarded, 4)
    other.last_active = 0
    chat.ask("What are these?")
    assert wait_until(lambda: ai.prompts, 15)
    assert ai.prompts[0].count("<page>") == 2 and "couldn't be read" not in ai.prompts[0]
    second = ai.prompts[0].split("<page>")[2].split("</page>")[0]
    assert len(second.split("\n\n", 1)[1].strip()) > 0
    assert other.last_active > 0  # (counted as used: the idle timer won't put it straight back)


def test_a_page_that_never_answers_doesnt_hold_the_question_up(asking, monkeypatch):
    from browser import page_chat
    chat, ai, _tab, other = asking
    chat.add_tab(other)
    monkeypatch.setattr(page_chat, "READ_MS", 600)
    monkeypatch.setattr(other.view.page(), "toPlainText", lambda done: None)
    chat.ask("What are these?")
    assert wait_until(lambda: ai.prompts, 5) and "couldn't be read" in ai.prompts[0]


def test_a_scheduled_answer_shown_meanwhile_keeps_out_of_the_one_being_written(asking):
    chat, ai, tab, _other = asking
    chat.ask("What is this?")
    assert wait_until(lambda: ai.requests, 5)
    ai.requests[0].partial.emit("It's")
    chat.show_answer(tab, "The daily question", "The daily answer")
    chat.show_answer(tab, "The daily question", "The daily answer")  # (its notice clicked again)
    ai.requests[0].finished.emit("It's a test page.")
    assert [row[:2] for row in chat.chats[tab.id]] == [["What is this?", "It's a test page."],
                                                       ["The daily question", "The daily answer"]]
    # Stopped before it's answered: that question goes, not the row under it
    chat.ask("And this?")
    chat.show_answer(tab, "Another", "One")
    chat.cancel()
    assert [row[0] for row in chat.chats[tab.id]] == ["What is this?", "The daily question", "Another"]


def test_the_chips_stay_put_while_an_answer_comes(asking):
    chat, ai, _tab, other = asking
    chat.add_tab(other)
    chip = chat.added_row.itemAt(0).widget()
    chat.ask("What is this?")
    assert wait_until(lambda: ai.requests, 15)
    ai.requests[0].partial.emit("It's")
    ai.requests[0].partial.emit("It's a")
    assert chat.added_row.itemAt(0).widget() is chip
    chip.click()
    assert chat.added_row.count() == 0


def test_a_follow_up_waits_for_the_answer_and_knows_it(asking):
    chat, ai, tab, _other = asking
    chat.ask("What is this?")
    chat.ask("Why?")
    chat.ask("Who made it?")
    chat.ask("Never mind")
    assert wait_until(lambda: ai.requests, 5) and len(ai.requests) == 1
    assert chat.stop_btn.isVisible() and chat.queue_row.count() == 3
    assert [row[0] for row in chat.chats[tab.id]] == ["What is this?"]
    chat.queue_row.itemAt(2).widget().click()  # (taken back)
    assert chat.queue_row.count() == 2
    ai.requests[0].finished.emit("A test page.")
    assert wait_until(lambda: len(ai.requests) == 2, 5)
    assert "Question: What is this?\nAnswer: A test page." in ai.prompts[1] and ai.prompts[1].endswith("Question: Why?")
    ai.requests[1].partial.emit("Because")
    chat.stop_btn.click()  # (enough of that one: on to the next)
    assert wait_until(lambda: len(ai.requests) == 3, 5)
    ai.requests[1].finished.emit("Because of late words.")  # (nowhere)
    ai.requests[2].failed.emit("offline")
    assert wait_until(lambda: not chat.stop_btn.isVisible(), 3) and not chat.queue
    rows = [row[:2] for row in chat.chats[tab.id]]
    assert rows[1] == ["Why?", "Because\n\n*(Stopped)*"] and "offline" in rows[2][1]


def test_a_question_waiting_is_asked_about_its_own_tab(window, asking):
    chat, ai, tab, other = asking
    chat.ask("First")
    chat.ask("Second")
    assert wait_until(lambda: ai.requests, 5)
    window.activate_tab(other)
    assert chat.tab is other and chat.queue_row.count() == 0 and not chat.stop_btn.isVisible()
    chat.ask("About the other")
    window.put_to_sleep(tab)
    ai.requests[0].finished.emit("One")
    assert wait_until(lambda: len(ai.requests) == 2, 15)
    assert "?asked" in ai.prompts[1] and "couldn't be read" not in ai.prompts[1]
    ai.requests[1].finished.emit("Two")
    assert wait_until(lambda: len(ai.requests) == 3, 5) and "?other" in ai.prompts[2]
    assert [row[:2] for row in chat.chats[tab.id]] == [["First", "One"], ["Second", "Two"]]
    window.activate_tab(tab)


def test_nothing_waiting_is_asked_once_the_panels_put_away(window, asking):
    chat, ai, _tab, _other = asking
    chat.ask("First")
    chat.ask("Second")
    assert wait_until(lambda: ai.requests, 5)
    window.feature("page_chat").toggle()
    ai.requests[0].finished.emit("One")
    pause(0.4)
    assert len(ai.requests) == 1 and not chat.queue
    window.feature("page_chat").toggle()


def test_a_page_that_never_answers_doesnt_keep_the_next_question_waiting(asking, monkeypatch):
    from browser import page_chat
    chat, ai, tab, _other = asking
    monkeypatch.setattr(page_chat, "READ_MS", 500)
    with monkeypatch.context() as patch:
        patch.setattr(tab.view.page(), "toPlainText", lambda done: None)
        chat.ask("First")
        assert wait_until(lambda: ai.requests, 3) and "couldn't be read" in ai.prompts[0]


def test_reading_up_the_conversation_isnt_pulled_back_down(asking):
    chat, _ai, tab, _other = asking
    row = ["One?", "\n\n".join(f"Part {n}" for n in range(80)), "One?"]
    chat.chats[tab.id] = [row]
    chat.refresh()
    bar = chat.view.verticalScrollBar()
    assert wait_until(lambda: bar.maximum() > 200, 3)
    chat._showing = None
    chat.refresh()
    assert bar.value() == bar.maximum()
    bar.setValue(40)
    tab.changed.emit()  # (its title changed, say)
    assert bar.value() == 40
    row[1] += "\n\nMore of the answer"
    chat.refresh()
    assert bar.value() == 40 and "More of the answer" in chat.view.toPlainText()
    bar.setValue(bar.maximum())
    row[1] += "\n\nAnd the end"
    chat.refresh()
    assert bar.value() == bar.maximum()  # (at the end: it follows)
    bar.setValue(0)
    chat.chats[tab.id].append(["Two?", "", "Two?"])
    chat.refresh()
    assert bar.value() == bar.maximum()  # (a new question: there)


def test_a_new_conversation_can_be_undone(window, asking):
    """One press of its button, and every answer was gone."""
    chat, ai, tab, other = asking
    chat.add_tab(other)
    chat.ask("First?")
    assert wait_until(lambda: ai.requests, 10)
    ai.requests[0].finished.emit("An answer")
    assert wait_until(lambda: chat._asking_tab is None, 3)
    chat.clear()
    assert tab.id not in chat.chats and not chat._added()
    undo = window.toast_action
    chat.ask("Second?")
    assert wait_until(lambda: len(ai.requests) == 2, 10) and "An answer" not in ai.prompts[1]
    undo()
    assert [t[0] for t in chat.chats[tab.id]] == ["First?", "Second?"] and chat._added()[0]["tab"] is other
    ai.requests[1].finished.emit("Another")  # (still answered into its own row)
    assert wait_until(lambda: chat.chats[tab.id][1][1] == "Another", 3)

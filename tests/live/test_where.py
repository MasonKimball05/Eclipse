"""Where was I?: back in a Space after a while, its start page has what you were in the middle of."""
import os
import time

import pytest
from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtWidgets import QPushButton

from browser import start_view, where
from live_helpers import open_page, pause, wait_until

DAY = 86_400


@pytest.fixture
def feature(window, site):
    found = window.feature("where")
    found.history_cleared()
    yield found
    found.history_cleared()
    window.store.settings.pop(start_view.HIDDEN, None)
    window.content.empty.refresh()


@pytest.fixture
def been(window, site, feature):
    """Two pages you spent time on, `DAY`s ago, their tabs closed since."""
    for page in ("article.html", "links.html"):
        tab = open_page(window, f"{site}/{page}")
        feature.note()
        assert wait_until(lambda: any(h["url"] == tab.url for h in window.store.history), 3)
        window.close_tab(tab)
    ago(window, feature)
    return feature


def ago(window, feature, days=3):
    for page in feature.spaces[window.store.active_space.id]["pages"]:
        page["ts"] -= days * DAY


def rows(window):
    window.content.empty.refresh()
    pause(0.05)
    part = window.feature("where")
    column = window.content.empty.column
    names = [b for b in column.findChildren(QPushButton) if b.objectName() == "StartClosed" and b.isVisibleTo(column)]
    asked = {p["url"] for p in part._pages(window.store.active_space)}
    return [b.toolTip().rsplit("/", 1)[-1] for b in names if b.toolTip() in asked and b not in (window.content.empty.closed or [[]])[-1]]


def test_back_after_days_theyre_on_the_start_page(window, site, been):
    assert rows(window) == ["links.html", "article.html"]
    if shots := os.environ.get("NATIVE_SHOTS"):
        window.show_start_page() if window.current_tab else None
        pause(0.4)
        window.grab().save(f"{shots}/where.png")
    tab = open_page(window, f"{site}/index.html")
    been.note()  # (what you do now doesn't take their place)
    window.close_tab(tab)
    assert rows(window) == ["links.html", "article.html"]
    kept = been.spaces[window.store.active_space.id]
    kept["back"] -= where.SHOWN_FOR + 1  # (a working day later)
    assert rows(window) == []


def test_only_after_a_while_and_only_there(window, site, feature):
    tab = open_page(window, f"{site}/article.html")
    feature.note()
    window.close_tab(tab)
    assert rows(window) == []  # (you were here a moment ago)
    ago(window, feature)
    other = window.store.add_space("Elsewhere", "#3366cc")
    assert feature._pages(other) == [] and rows(window) == ["article.html"]
    window.store.spaces.remove(other)
    feature.save()
    assert other.id not in feature.spaces


def test_taken_out_of_history_theyre_gone(window, been):
    window.store.history = [h for h in window.store.history if not h["url"].endswith("links.html")]
    assert rows(window) == ["article.html"]
    been.history_cleared()
    assert rows(window) == [] and not where.clean(where.storage.read_json(been.path))


def test_a_row_opens_its_page_and_done_puts_them_away(window, site, been):
    been.open(f"{site}/article.html")
    assert window.current_tab.url == f"{site}/article.html"
    tab = window.current_tab
    been.open(f"{site}/article.html")
    assert window.current_tab is tab  # (still open: no second one)
    window.close_tab(tab)
    been.done(window.store.active_space)
    assert rows(window) == []


def test_with_a_tab_open_its_offered(window, site, been, monkeypatch):
    said = []
    monkeypatch.setattr(window, "toast", lambda text, action=None, label="": said.append((text, action, label)))
    tab = open_page(window, f"{site}/index.html")
    offered = [s for s in said if s[2] == "Where Was I?"]
    assert len(offered) == 1 and offered[0][0] == f"Back in {window.store.active_space.name}"
    window.content.empty.set_part("where", False)
    offered[0][1]()
    assert window.current_tab is None and rows(window) == ["links.html", "article.html"]  # (the part's back, too)
    window.close_tab(tab)


def test_turned_off_it_isnt_offered(window, site, been, monkeypatch):
    said = []
    window.store.settings[start_view.HIDDEN] = ["where"]
    monkeypatch.setattr(window, "toast", lambda text, action=None, label="": said.append(label))
    tab = open_page(window, f"{site}/index.html")
    assert "Where Was I?" not in said
    window.close_tab(tab)
    assert rows(window) == []


def test_asked_for_any_time(window, site, feature, monkeypatch):
    said = []
    monkeypatch.setattr(window, "toast", lambda text, *a: said.append(text))
    ask = next(run for name, _, run in feature.commands() if name == "Where Was I?")
    ask()
    assert said and "Nothing yet" in said[0]
    tab = open_page(window, f"{site}/article.html")
    feature.note()
    ask()
    assert window.current_tab is None and rows(window) == ["article.html"]
    window.close_tab(tab)


def test_sum_it_up_only_when_clicked(window, site, been, monkeypatch):
    asked = []

    class Answer(QObject):
        partial, finished, failed = pyqtSignal(str), pyqtSignal(str), pyqtSignal(str)

        def cancel(self):
            pass

    class FakeAI:
        name = "Claude"

        def ask(self, prompt):
            asked.append(prompt)
            answer = Answer(window)
            QTimer.singleShot(20, lambda: answer.finished.emit("You were comparing two pages."))
            return answer
    claude = window.feature("claude")
    monkeypatch.setattr(claude, "assistant", lambda other=False: FakeAI())
    monkeypatch.setattr(claude, "assistant_name", lambda ai: "Claude")
    assert rows(window) and not asked and been.button.text() == "Sum It Up" and not been.button.isHidden()
    monkeypatch.setattr(where, "skipped_sites", lambda settings: [])
    been.button.click()
    assert wait_until(lambda: been.said.text() == "You were comparing two pages.", 3)
    assert len(asked) == 1 and "links.html" in asked[0] and been.button.isHidden()
    rows(window)  # (drawn again: kept, not asked again)
    assert been.said.text() == "You were comparing two pages." and len(asked) == 1
    if shots := os.environ.get("NATIVE_SHOTS"):
        pause(0.4)
        window.grab().save(f"{shots}/where2.png")
    monkeypatch.setattr(where, "skipped_sites", lambda settings: ["127.0.0.1"])
    been.sum_up(window.store.active_space, been._pages(window.store.active_space))
    assert len(asked) == 1  # (an excluded site's pages are never sent)

"""A code project: finding code, keeping it, and putting it in a repo of its own. GitHub's never asked: `gh` is made up."""
import json
import re

import pytest
from PyQt6.QtGui import QTextDocument
from PyQt6.QtTest import QTest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QPushButton

from browser import code_find, code_repo
from browser.constellation_page import AssignmentForm
from live_helpers import open_page, pause, run_js, wait_until
from test_constellation_ask import ai  # noqa: F401
from test_constellation_live import feature, shot  # noqa: F401

SHA = "c" * 40
FILE = "import time\n\n\ndef debounce(wait):\n    def wrap(f):\n        return f\n    return wrap\n\n\nLAST = 1\n"
PAGE = f"https://github.com/someone/tools/blob/{SHA}/lib/timing.py"

pytestmark = pytest.mark.skipif(code_repo.find_git() is None, reason="needs git")


@pytest.fixture
def github(monkeypatch, tmp_path):
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n\tname = Test\n\temail = test@example.com\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    asked = []

    def gh(*args):
        asked.append(args)
        if args[0] == "search":
            if "nothing" in args:
                raise code_repo.Refused("GitHub allows ten searches a minute. Wait a moment, then try again")
            return json.dumps([{"path": "lib/timing.py", "repository": {"nameWithOwner": "someone/tools", "isPrivate": False}, "url": PAGE,
                                "textMatches": [{"property": "content", "fragment": "def debounce(wait):\n    def wrap(f):"}]}]).encode()
        if args[-1] == ".private":
            return b"false\n"
        return b"MIT\n" if args[1].endswith("/license") else f"{SHA}\n".encode() if "/commits/" in args[1] else FILE.encode()
    monkeypatch.setattr(code_find, "_gh", gh)
    return asked


@pytest.fixture
def one(window, feature, github, tmp_path):  # noqa: F811
    return feature.store.new("Search box", kind="code", repo=str(code_repo.make(tmp_path / "search-box")))


def page_of(window, feature, one, view="list"):  # noqa: F811
    feature.open_in(one["id"], view)
    page = window.current_tab.view
    assert wait_until(lambda: page.isVisible() and page.code is not None and page.one["view"] == view and feature.project(one["id"]).files is not None, 5)
    pause(0.15)
    return page


def test_found_on_github_kept_and_put_in_the_repo(window, feature, one, github):  # noqa: F811
    page = page_of(window, feature, one, "find")
    assert not github  # (opening it asks nothing)
    QTest.keyClicks(page.code.box, "def debounce")
    assert not github
    QTest.keyClick(page.code.box, Qt.Key.Key_Return)
    assert wait_until(lambda: page.code.hits, 5) and page.code.box.text() == "def debounce" and page.code.said.text() == "1 file"
    shot(window, "code_find")
    page.code._go()
    assert wait_until(lambda: page.code.hits, 5) and len(github) == 1  # (just asked: shown again)
    page.code.hits[0].keep.click()
    assert wait_until(lambda: one["pieces"], 5)
    piece, = one["pieces"]
    assert piece["url"] == PAGE and piece["license"] == "MIT" and feature.store.code(one, piece) == FILE
    page = page_of(window, feature, one)
    card, = page.code.pieces
    assert card.code.toPlainText() == FILE.rstrip("\n") and not card.trim.isVisible()
    assert wait_until(lambda: card.code.document().findBlockByNumber(3).layout().formats(), 3)  # (in color)
    # Only some of it
    cursor = card.code.textCursor()
    cursor.setPosition(FILE.index("debounce"))
    cursor.setPosition(FILE.index("return wrap") + 3, cursor.MoveMode.KeepAnchor)
    card.code.setTextCursor(cursor)
    assert card.trim.isVisible()
    card.trim.click()
    assert piece["lines"] == "4-7" and piece["url"].endswith("timing.py#L4-L7") and feature.store.code(one, piece).startswith("def debounce")
    assert wait_until(lambda: page.code.pieces and page.code.pieces[0] is not card, 3)
    page.code.pieces[0].put.click()
    form = feature.dialog
    assert form.name.text() == "timing.py"
    form.name.setText("../timing.py")
    form.save()
    assert wait_until(lambda: "inside" in form.wrong.text(), 5) and form.save_btn.isEnabled()
    form.name.setText("lib/timing.py")
    form.note.setText("For the search box")
    form.save()
    assert wait_until(lambda: piece["placed"], 10)
    repo = code_repo.Path(one["repo"])
    assert (repo / "lib/timing.py").read_text().startswith("def debounce") and "someone/tools" in (repo / "SOURCES.md").read_text()
    pause(0.3)
    shot(window, "code_kept")
    page = page_of(window, feature, one, "files")
    assert wait_until(lambda: "lib" in getattr(page.code, "folders", {}), 5) and set(page.code.names) == {"SOURCES.md"}
    page.code.folders["lib"].click()
    assert set(page.code.names) == {"lib/timing.py"} and wait_until(page.code.up.isVisible, 3)
    assert [b.text() for b in page.code.listed.findChildren(QPushButton) if b.isVisible()] == ["Back to the top", "timing.py"]
    shot(window, "code_folder")
    page.code.names["lib/timing.py"].click()
    assert wait_until(lambda: hasattr(page.code, "opened"), 5) and "def debounce" in page.code.opened.toPlainText()
    shot(window, "code_files")
    page = page_of(window, feature, one, "history")
    assert wait_until(lambda: getattr(page.code, "commits", None), 5)
    next(iter(page.code.commits.values())).click()
    assert wait_until(lambda: hasattr(page.code, "opened"), 5) and "+def debounce" in page.code.opened.toPlainText()
    document = page.code.opened.document()
    added = next(b for b in (document.findBlockByNumber(i) for i in range(document.blockCount())) if b.text().startswith("+def"))
    assert wait_until(lambda: added.layout().formats(), 3)  # (in color)
    shot(window, "code_history")


def test_asking_about_the_code(window, feature, one, ai, github):  # noqa: F811
    repo, got = code_repo.Path(one["repo"]), []
    (repo / "mine.py").write_text("def mine():\n    return [1](2)\n")
    (repo / "secrets.py").write_text("KEY = 'do not send'\n")
    feature.project(one["id"]).keep_page(PAGE, lambda *a: got.append(a))
    assert wait_until(lambda: got, 5)
    page_of(window, feature, one, "files")
    feature.open_view("ask")
    page = window.current_tab.view
    assert wait_until(lambda: page.ask is not None, 5) and not ai.asked
    page.ask.helper.ask("Which should I use?")
    assert wait_until(lambda: ai.asked, 5)
    sent = ai.asked[0]
    assert "    def wrap(f):\n        return f" in sent and "return [1](2)" in sent and "license: MIT" in sent and "do not send" not in sent
    assert "secrets.py" not in sent
    said = "Use [@1], not [@2].\n\n```python\nx = [1](2)  # [@1] \"quoted words in here\"\nif x < 3:\n    pass\n```\n\nSEARCH: def throttle"
    ai.requests[0].finished.emit(said)
    assert wait_until(lambda: page.ask is not None and page.ask.turns, 5)
    turn = page.ask.turns[0]
    text = QTextDocument()
    text.setHtml(turn.answer.text())
    plain = text.toPlainText()
    assert "Use (timing.py), not (mine.py)." in plain and 'x = [1](2)  # [@1] "quoted words in here"' in plain and "    pass" in plain
    pause(0.2)
    shot(window, "code_ask")
    turn._link("code:0")
    assert one["pieces"][-1]["file"] == "snippet.py" and feature.store.code(one, one["pieces"][-1]).endswith("    pass\n")
    assert wait_until(lambda: page.ask is not None and page.ask.turns and page.ask.turns[0] is not turn, 5)
    page.ask.turns[0]._link(f"source:{one['pieces'][0]['id']}")
    assert wait_until(lambda: page.code is not None and len(page.code.pieces) == 2, 5)
    page.show_source("file:mine.py")
    assert wait_until(lambda: page.code is not None and hasattr(page.code, "opened") and "def mine" in page.code.opened.toPlainText(), 5)


def test_asking_first_thing_knows_whats_in_the_repo(window, feature, one, ai):  # noqa: F811
    one["view"] = "ask"
    feature.open(one)
    page = window.current_tab.view
    assert wait_until(lambda: page.ask is not None, 5)
    (code_repo.Path(one["repo"]) / "just now.py").write_text("just = 'written'\n")
    page.ask.helper.ask("What do I have?")
    assert wait_until(lambda: ai.asked, 5) and "just = 'written'" in ai.asked[0]
    tag = re.search(r"(@\d+): just now\.py", ai.asked[0])[1]
    ai.requests[0].finished.emit(f"One file [{tag}].")
    assert wait_until(lambda: page.ask is not None and page.ask.turns and "just now.py" in page.ask.turns[0].answer.text(), 5)


def test_committing_your_own_changes(window, feature, one):  # noqa: F811
    repo = code_repo.Path(one["repo"])
    (repo / "mine.py").write_text("def mine():\n    return 1\n")
    (repo / ".env").write_text("KEY=1")
    page = page_of(window, feature, one, "files")
    assert wait_until(lambda: hasattr(page.code, "commit"), 5)
    page.code.commit.click()
    form = feature.dialog
    assert form.boxes["mine.py"].isChecked() and not form.boxes[".env"].isChecked()
    form.show_change("mine.py")
    assert wait_until(lambda: hasattr(form, "shown"), 5) and "+def mine" in form.shown.toPlainText()
    shot(form, "code_commit")
    form.save()
    assert "Say what" in form.wrong.text()
    form.message.setText("Add mine")
    form.save()
    assert wait_until(lambda: "Committed 1 file" in feature.said, 10)
    assert wait_until(lambda: feature.project(one["id"]).dirty == [".env"], 5) and code_repo.history(repo)[0]["title"] == "Add mine"


def test_code_from_a_page_as_it_was_written(window, site, feature, one):  # noqa: F811
    tab = open_page(window, site + "/code.html")
    run_js(tab.view, "getSelection().selectAllChildren(document.querySelector('#code')); true")
    got = []
    feature.add_view(tab.view, one, lambda *a: got.append(a), quote=tab.view.selectedText())
    assert wait_until(lambda: got, 5)
    piece, = one["pieces"]
    assert feature.store.code(one, piece) == "def debounce(wait):\n    def wrap(f):\n        return f  # <T>\n    return wrap\n"
    assert piece["title"] == "Debouncing in Python" and piece["url"].endswith("/code.html") and not piece["license"]
    # A page with nothing selected is kept as a page, with no citations asked for
    feature.add_view(tab.view, one, lambda *a: got.append(a))
    assert wait_until(lambda: one["sources"], 5) and feature.said[-1] == "Added to “Search box”"
    page = page_of(window, feature, one)
    assert len(page.code.pages) == 1 and page.progress.text() == "1 piece of code · 1 page"
    assert not hasattr(page, "copy_all") and set(page.views) == {"list", "find", "files", "ask", "documents"}
    assert "Star Map" not in [c[0] for c in feature.commands()]


def test_a_files_page_on_github(window, feature, one, github):  # noqa: F811
    project, got = feature.project(one["id"]), []
    project.keep_page(PAGE.replace(SHA, "main") + "#L4-L7", lambda *a: got.append(a))
    assert wait_until(lambda: got, 5) and one["pieces"][0]["url"] == PAGE + "#L4-L7" and one["pieces"][0]["lines"] == "4-7"
    project.keep_words("def wrap(f):\n        return f", PAGE, "x", lambda *a: got.append(a))
    assert wait_until(lambda: len(got) == 2, 5) and one["pieces"][1]["lines"] == "5-6"
    assert feature.store.code(one, one["pieces"][1]) == "    def wrap(f):\n        return f\n"
    # Words of it that aren't found there (its page folds some away): kept, but no line's made up for them, then or when cut down
    project.keep_words("not in\nthe file", PAGE, "x", lambda *a: got.append(a))
    assert wait_until(lambda: len(got) == 3, 5)
    page, part = page_of(window, feature, one), one["pieces"][2]
    card = page.code.pieces[0]
    card.code.selectAll()
    cursor = card.code.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(3, cursor.MoveMode.KeepAnchor)
    card.code.setTextCursor(cursor)
    card.trim.click()
    assert feature.store.code(one, part) == "not in\n" and part["lines"] == "" and "#" not in part["url"]
    feature.store.remove_piece(one, part)
    undo = feature.store.remove_piece(one, one["pieces"][0])
    undo()
    assert [p["lines"] for p in one["pieces"]] == ["4-7", "5-6"] and feature.store.code(one, one["pieces"][0]).startswith("def debounce")


def test_your_folders_and_what_goes_wrong(window, feature, one, github, tmp_path):  # noqa: F811
    (tmp_path / "old").mkdir()
    (tmp_path / "old/a.py").write_text("x = 1\ndef debounce(): pass\n")
    page = page_of(window, feature, one, "find")
    page.code.places["here"].click()
    assert wait_until(lambda: feature.project(one["id"]).place == "here", 3)
    page.code.box.setText("debounce")
    feature.project(one["id"]).query = "debounce"
    page.code._go()
    assert wait_until(lambda: "Add a folder" in page.code.said.text(), 3)
    page.code.add_folder(str(tmp_path / "old"))
    assert wait_until(lambda: not page.code.said.isVisible(), 3)
    page.code._go()
    assert wait_until(lambda: page.code.hits, 10) and page.code.hits[0].hit["file"] == "a.py"
    shot(window, "code_here")
    page.code.hits[0].keep.click()
    assert wait_until(lambda: one["pieces"], 5) and one["pieces"][0]["url"] == ""
    page.code.places["github"].click()
    feature.project(one["id"]).query = "nothing"
    page.code._go()
    assert wait_until(lambda: "ten searches" in page.code.said.text(), 5) and page.code.go.isEnabled()
    # The folder's gone: said so, and nothing's made in its place
    code_repo.Path(one["repo"]).rename(tmp_path / "moved")
    page = page_of(window, feature, one, "files")
    feature.project(one["id"]).look()
    assert wait_until(lambda: "no repo" in feature.project(one["id"]).trouble, 5)
    feature.delete(one)
    assert "still there" in feature.said[-1] and (tmp_path / "moved/.git").exists()


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Someone's home folder, with a project in ~/projects/GitHub."""
    monkeypatch.setattr(code_repo.Path, "home", classmethod(lambda _cls: tmp_path))
    real = code_repo.make(tmp_path / "projects/GitHub/hop")
    for n in range(14):
        (real / f"part_{n}.py").write_text("x = 1\n")
    (real / "lib").mkdir()
    (real / "lib/deep.py").write_text("y = 2\n")
    return real


def test_the_project_you_have_already(window, feature, github, home, tmp_path):  # noqa: F811
    feature.new()
    form = feature.dialog
    form.kind.setCurrentIndex(form.kind.findData("code"))
    QTest.keyClicks(form.name, "Hop")
    assert form.folder.text() == str(home) and "have already" in form.about.text() and not form.use.isVisible()
    form.folder.setText(str(tmp_path / "projects/hop"))  # (nothing there: said so, and yours is offered)
    assert "nothing here yet" in form.about.text() and form.use.isVisible() and "GitHub/hop" in form.use.text()
    pause(0.2)
    shot(form, "code_form_new")
    form.save()
    one, = feature.store.all()
    page = page_of(window, feature, one)
    assert set(page.code.steps) == {"find", "files", "ask"} and wait_until(lambda: hasattr(page.code, "use"), 5)
    shot(window, "code_wrong_folder")
    page.code.use.click()
    assert one["repo"] == str(home) and wait_until(lambda: len(feature.project(one["id"]).files or []) == 15, 5)
    assert wait_until(lambda: not hasattr(page.code, "use"), 3)
    pause(0.2)
    shot(window, "code_overview")
    page.code.steps["files"].click()
    assert wait_until(lambda: "lib" in getattr(page.code, "folders", {}), 5)
    shot(window, "code_files_top")
    page.code.box.setText("deep")
    assert set(page.code.names) == {"lib/deep.py"}
    assert "Hop" in window.sidebar.url_pill.text()
    page.code.kinds["history"].click()
    assert wait_until(lambda: one["view"] == "history" and page.views["files"].isChecked(), 3)
    page.set_view("find")
    assert wait_until(lambda: getattr(page.code, "tries", None), 3)
    pause(0.2)
    shot(window, "code_find_empty")


def test_the_forms_are_tall_enough(window, feature, one, home):  # noqa: F811
    feature.edit(one)
    form = feature.dialog
    pause(0.3)

    def whole():
        across = form.about.width()
        assert form.about.height() >= form.about.heightForWidth(across), "its words are cut off"
        bottom = form.notes.mapTo(form, form.notes.rect().bottomLeft()).y()
        assert form.save_btn.mapTo(form, form.save_btn.rect().topLeft()).y() > bottom, "the buttons are over the notes"
    whole()
    shot(form, "code_form_edit")
    assert form.yours is not None
    assert form.start_folder() == one["repo"]
    form.folder.setText(one["repo"] + "/not/there")
    assert form.start_folder() == one["repo"]
    form.say("Something's wrong, and it takes a good many words to say what, so that they go on to another line of the window")
    whole()


def test_a_change_shown_in_the_commit_window(window, feature, one):  # noqa: F811
    (code_repo.Path(one["repo"]) / "a.py").write_text("x = 1\n" * 30)
    page = page_of(window, feature, one)
    assert wait_until(lambda: hasattr(page.code, "commit"), 5)
    page.code.commit.click()
    form = feature.dialog
    pause(0.2)
    form.show_change("a.py")
    assert wait_until(lambda: hasattr(form, "shown"), 5)
    pause(0.3)
    shot(form, "code_commit_change")
    assert form.shown.height() >= form.shown.minimumHeight() > 0
    assert form.save_btn.mapTo(form, form.save_btn.rect().topLeft()).y() > form.shown.mapTo(form, form.shown.rect().bottomLeft()).y()


def test_the_menu_beside_share_and_a_hidden_sidebar(window, feature, one, monkeypatch):  # noqa: F811
    from browser import code_page
    page = page_of(window, feature, one)
    menu = window._menu()
    page.fill_more(menu)
    acts = {a.text(): a for a in menu.actions() if a.text()}
    assert len(acts) == 4 and "Delete" in acts and any("Finder" in t or "Explorer" in t for t in acts)
    opened = []
    monkeypatch.setattr(code_page, "open_folder", opened.append)
    next(b for b in page.code.findChildren(QPushButton) if b.text() == "Show in Finder").click()
    assert opened == [one["repo"]]
    acts["Name and Folder…"].trigger()
    assert isinstance(feature.dialog, AssignmentForm)
    feature.dialog.close()
    size = window.size()
    window.resize(760, 700)
    pause(0.4)
    shot(window, "code_narrow")
    assert page.scroll.horizontalScrollBar().maximum() == 0
    page.set_view("find")
    pause(0.4)
    shot(window, "code_narrow_find")
    assert page.scroll.horizontalScrollBar().maximum() == 0
    window.resize(size)
    window.toggle_sidebar()
    pause(0.8)
    shot(window, "code_top_bar")
    window.toggle_sidebar()


def test_the_form(window, feature, github, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(code_repo, "suggested", lambda name: tmp_path / "projects" / code_repo.folder_name(name))
    feature.new()
    form = feature.dialog
    assert isinstance(form, AssignmentForm) and not form.folder.isVisible() and form.notes.isVisible()
    form.kind.setCurrentIndex(form.kind.findData("code"))
    assert form.folder.isVisible() and not form.cite.isVisible() and not form.counts["journal"].isVisible()
    QTest.keyClicks(form.name, "Search box")
    assert form.folder.text() == str(tmp_path / "projects/search-box")
    shot(form, "code_form")
    form.folder.setText("nowhere")
    form.save()
    assert "whole address" in form.wrong.text() and not feature.store.all()
    form.folder.setText(str(tmp_path / "projects/search-box"))
    form.save()
    one, = feature.store.all()
    assert one["kind"] == "code" and code_repo.is_repo(one["repo"])
    feature.store._all = None  # (from its file again)
    again, = feature.store.all()
    piece, _ = feature.store.add_piece(again, {"text": "x = 1\n", "title": "me"})
    feature.store._all = None
    again, = feature.store.all()
    assert feature.store.code(again, again["pieces"][0]) == "x = 1\n"  # (not tidied away)
    assert again["kind"] == "code" and again["repo"] == one["repo"] and again["view"] == "list"


def test_its_repo_opens_in_umbra_where_thats_installed(window, feature, one, monkeypatch):  # noqa: F811
    from browser import code_page
    opened = []
    monkeypatch.setattr(code_page, "open_in_umbra", opened.append)
    named = lambda page: [b for b in page.code.findChildren(QPushButton) if b.text() == "Open in Umbra"]  # noqa: E731
    here = [False]
    monkeypatch.setattr(code_page, "umbra_opens", lambda: here[0])
    page = page_of(window, feature, one)
    assert page.code.findChildren(QPushButton) and not named(page)
    here[0] = True
    page.code._kept()
    assert wait_until(lambda: named(page), 5)
    named(page)[0].click()
    assert opened == [one["repo"]]

# Little windows (little.py): the header, where they open and go, and that what they share with the main window
# (Find, Site Settings, downloads' messages) is about their own page, not the tab behind them.

import os
import time

import pytest
from PyQt6.QtCore import QRect, Qt, QUrl
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QMenu

from browser import little_sites, macos
from browser.little import PLACE_SETTING, REUSE_SETTING, LittleWindow
from browser.little_address import URL
from browser.models import TODAY
from live_helpers import needs_a_camera, open_page, pause, run_js, wait_until


@pytest.fixture
def little(window, site):
    def forget():
        for setting in (PLACE_SETTING, REUSE_SETTING, little_sites.SETTING):
            window.store.settings.pop(setting, None)
    forget()
    behind = open_page(window, f"{site}/links.html")
    made = window.new_little_window(f"{site}/index.html")
    assert wait_until(lambda: made.view.title() == "Test Page" and made._placed is not None
                      and not made.view.page().isLoading(), 5)  # (its title comes before its words)
    yield made
    if made in window._extra_windows:
        made._placed = None  # (nothing kept for the next test)
        made.close()
        wait_until(lambda: made not in window._extra_windows, 2)
    forget()
    if window.store.locate(behind):
        window.close_tab(behind)


def test_the_address_shows_the_page_and_pointed_at_the_whole_address(window, site, little):
    pill, host = little.pill, site.split("//")[1]
    assert wait_until(lambda: pill.text() == f"{host} / Test Page", 2) and pill.site_ends == len(host)
    assert little.copy_btn.isHidden() and little.site_btn.isHidden()
    pill._point(True)
    assert pill.text() == f"{host}/index.html" and not little.copy_btn.isHidden()
    pill._point(False)
    assert pill.text() == f"{host} / Test Page" and little.copy_btn.isHidden()
    little.resize(little.minimumWidth(), 500)
    pause(0.1)
    assert little.width() == little.minimumWidth()  # (its buttons fit)
    assert little.where_btn.geometry().right() < little.header.width() and pill.width() >= 60
    assert little.back_btn.isHidden() and little.forward_btn.isHidden()  # (nowhere to go: the address has the room)
    little.resize(800, 500)
    assert not little.back_btn.isHidden() and not little.back_btn.isEnabled() and not little.forward_btn.isEnabled()
    little.view.load(little.view.url().resolved(little.view.url().__class__("article.html")))
    assert wait_until(little.back_btn.isEnabled, 5)
    little.back_btn.click()
    assert wait_until(little.forward_btn.isEnabled, 5)
    assert [a.text() for a in little._history_menu(forward=True).actions()] != ["Nothing further forward"]


def test_find_looks_in_the_little_window_not_the_tab_behind(window, site, little):
    little.menu_action("Find…")
    assert little.find_bar.isVisible() and not window.content.find_bar.isVisible()
    little.find_bar.input.setText("hello")
    assert wait_until(lambda: little.find_bar.count.text() not in ("", "0/0"), 3)
    assert window.content.find_bar.count.text() == ""
    little.find_bar.close_bar()
    assert wait_until(lambda: not little.find_bar.isVisible(), 2)


def test_site_settings_opens_on_the_little_window_for_its_page(window, site, little, monkeypatch):
    from browser import forms, prompts, site_settings
    opened, asked = [], []
    monkeypatch.setattr(forms, "open_form", lambda browser, title, *a, **k: opened.append((title, k)))
    monkeypatch.setattr(prompts, "confirm", lambda parent, *a, **k: asked.append(parent))
    little.site_settings()
    title, options = opened[0]
    assert title.startswith("Site Settings for") and options["window"] is little
    site_settings.confirm_clear(window, little_page(little), "127.0.0.1", little.view.page().profile(), little)
    assert asked == [little]
    options["on_field"](type("Form", (), {"close": lambda self: None})(), "reset", {})
    assert little.toast.text().startswith("Permissions reset") and not window.toasts


def little_page(little):
    from types import SimpleNamespace
    return SimpleNamespace(url=little.view.url().toString(), view=little.view)


def test_a_little_window_opens_where_you_left_the_last(window, site, little):
    first = little.geometry()
    little.close()
    assert wait_until(lambda: little not in window._extra_windows, 2)
    assert PLACE_SETTING not in window.store.settings  # (never moved: nothing to remember)
    little = window.new_little_window(f"{site}/index.html")
    assert wait_until(lambda: little._placed is not None, 2) and little.geometry() == first
    little.setGeometry(QRect(first.x() + 20, first.y() + 10, 640, 480))
    pause(0.1)
    left = little.geometry()
    little.close()
    assert window.store.settings[PLACE_SETTING] == [left.x(), left.y(), left.width(), left.height()]
    assert wait_until(lambda: little not in window._extra_windows, 2)
    again = window.new_little_window(f"{site}/index.html")
    assert wait_until(lambda: again._placed is not None, 2) and again.geometry() == left
    second = window.new_little_window(f"{site}/index.html")
    assert wait_until(lambda: second._placed is not None, 2) and second.pos() != again.pos()  # (neither hides the other)
    second.close()
    assert window.store.settings[PLACE_SETTING] == [left.x(), left.y(), left.width(), left.height()]
    # A display that's gone: back in the middle of the one the main window's on
    window.store.settings[PLACE_SETTING] = [90000, 90000, 640, 480]
    far = LittleWindow(window)
    assert far.screen().availableGeometry().contains(far.geometry())
    for w in (again, far):
        w._placed = None
        w.close()


def test_a_popup_gets_the_size_it_asked_for(window, little):
    class Asks:
        def requestedGeometry(self):
            return QRect(0, 0, 500, 600)
    window.store.settings[PLACE_SETTING] = [100, 100, 900, 700]
    little._place(Asks())
    assert (little.width(), little.height()) == (508, 644)
    little._placed = QRect()
    little._remember_place()
    assert window.store.settings[PLACE_SETTING] == [100, 100, 900, 700]  # (and isn't remembered)


def test_open_can_put_it_in_another_space(window, site, little):
    store, here = window.store, window.store.active_space
    other = store.add_space("Elsewhere", "#22aa66")
    window.switch_space(here)
    try:
        view = little.view
        menu = little.fill_where_menu(QMenu())
        names = [a.text() for a in menu.actions() if a.text()]
        assert names[-1] == "Open in Split View" and f"Open in {here.name}  (this Space)" in names
        next(a for a in menu.actions() if a.text() == "Open in Elsewhere").trigger()
        assert window.current_tab.view is view and store.locate(window.current_tab) == (TODAY, other)
        assert wait_until(lambda: store.active_space is other, 2)
    finally:
        window.close_tab(window.current_tab)
        window.switch_space(here)
        wait_until(lambda: store.active_space is here, 2)
        store.remove_space(other)


def test_open_can_put_it_in_split_view(window, site, little):
    behind, view = window.current_tab, little.view
    little.promote(split=True)
    assert wait_until(lambda: window.current_tab.view is view, 2)
    assert window.store.split_of(behind) == [behind, window.current_tab]
    window.close_tab(window.current_tab)


def test_a_download_from_a_little_window_is_said_there(window, little):
    assert window._window_showing(little.view.page()) is little
    assert window._window_showing(window.current_tab.view.page()) is None and window._window_showing(None) is None
    little._say("Downloading " + "a-very-long-name" * 20 + ".zip…", 4000)
    assert little.toast.width() <= little.card.width()


def test_a_little_window_follows_the_spaces_colors(window, little):
    space = window.store.active_space
    was = dict(space.theme)
    try:
        space.theme = {**was, "mode": "light"}
        window.apply_theme()
        light = little.styleSheet()
        space.theme = {**was, "mode": "dark"}
        window.apply_theme()
        assert little.styleSheet() != light
    finally:
        space.theme = was
        window.apply_theme()


def test_sign_in_and_permission_cards_come_up_on_the_little_window(window, site, monkeypatch):
    from browser import password_store, passwords
    from test_live import _stand_ins
    _stand_ins(monkeypatch)
    login = site.replace("127.0.0.1", "localhost") + "/login.html"  # (as test_live.py: a name, not a bare address)
    password_store.add(login, "arkan@example.com", "a made-up horse")
    made = window.new_little_window(login)
    try:
        assert wait_until(lambda: made.view.url().path() == "/login.html" and made._placed is not None, 5)
        assert window.permissions._host_for(made.view) is made.card
        run_js(made.view, "document.querySelector('input').focus(); 1")
        assert wait_until(lambda: window.passwords._cards.get(id(made.view)) is not None, 5)
        card = window.passwords._cards[id(made.view)]
        assert isinstance(card, passwords.FillCard) and made.card.isAncestorOf(card) and card.isVisible()
        window.passwords.close(card)
        needs_a_camera(made.view)
        run_js(made.view, "navigator.mediaDevices.getUserMedia({video: true}).catch(() => {}); 1", 0)
        assert wait_until(lambda: (p := window.permissions._prompts.get(id(made.view))) is not None and p.isVisible(), 5)
        assert made.card.isAncestorOf(window.permissions._prompts[id(made.view)])
    finally:
        made._placed = None
        made.close()
        wait_until(lambda: made not in window._extra_windows, 2)


def littles(window):
    return [w for w in window._extra_windows if isinstance(w, LittleWindow)]


def shut(window, *made):
    for w in made:
        w._placed = None
        w.close()
    assert wait_until(lambda: not any(w in window._extra_windows for w in made), 3)


def test_the_pin_keeps_it_on_top(window, little, monkeypatch):
    levels, at = [], little.geometry()
    monkeypatch.setattr(macos, "keep_on_top", lambda w, on: levels.append(on) or True)  # (not over your windows)
    little.pin_btn.click()
    assert little.on_top and little.pin_btn.toolTip() == "Stop Keeping on Top"
    assert little.toast.text() == "Kept on top" and not little.can_take_a_link()
    little.pin_btn.click()
    assert not little.on_top and levels == [True, False] and little.geometry() == at


@pytest.mark.skipif(not macos._cocoa(), reason="macOS's window levels")
def test_the_windows_level(window):
    unseen = LittleWindow(window)  # (never shown)
    assert macos.keep_on_top(unseen, True) and macos.window_level(unseen) == 8  # (3, Qt drops as you switch apps)
    assert macos.keep_on_top(unseen, False) and macos.window_level(unseen) == 0
    unseen.close()


def test_links_from_other_apps_can_share_one_window(window, site, little):
    window.store.settings["external_links"] = "little"
    window.open_external(f"{site}/article.html")  # (off, as it starts: one of its own)
    assert len(littles(window)) == 2
    shut(window, littles(window)[-1])
    window.store.settings[REUSE_SETTING] = True
    window.open_external(f"{site}/article.html")
    assert wait_until(lambda: little.view.url().path() == "/article.html" and little.back_btn.isEnabled(), 5)
    assert littles(window) == [little] and little.tab.url.endswith("/article.html")
    # Something typed in it: left alone
    little.view.load(little.view.url().resolved(little.view.url().__class__("login.html")))
    assert wait_until(lambda: run_js(little.view, "!!document.querySelector('input')"), 5)
    run_js(little.view, "document.querySelector('input').value = 'half a thought'; 1")
    window.open_external(f"{site}/index.html")
    assert wait_until(lambda: len(littles(window)) == 2, 3)
    assert little.view.url().path() == "/login.html"
    # The one you used last, and never a popup or one that's kept on top
    other = littles(window)[-1]
    other.used = little.used + 100
    assert wait_until(lambda: other.view.url().path() == "/index.html", 5)
    window.open_external(f"{site}/article.html")
    assert wait_until(lambda: other.view.url().path() == "/article.html", 5) and len(littles(window)) == 2
    other.is_popup = True
    assert not other.can_take_a_link()
    shut(window, other)


def test_each_site_keeps_its_own_size(window, site, little):
    elsewhere = site.replace("127.0.0.1", "localhost")
    little.resize(700, 520)
    pause(0.1)
    little.close()
    assert wait_until(lambda: little not in window._extra_windows, 2)
    settings = window.store.settings
    assert little_sites.size_for(settings, site) == (700, 520) and settings[PLACE_SETTING][2:] == [700, 520]
    there = window.new_little_window(f"{elsewhere}/index.html")
    assert wait_until(lambda: there._placed is not None and there.view.title() == "Test Page", 5)
    there.resize(900, 600)
    pause(0.1)
    there.close()
    assert wait_until(lambda: there not in window._extra_windows, 2)
    first, second = LittleWindow(window, f"{site}/index.html"), LittleWindow(window, f"{elsewhere}/index.html")
    assert (first.width(), first.height()) == (700, 520) and (second.width(), second.height()) == (900, 600)
    # A site with a size of its own, moved: the size others open at stays as it was
    first._settled()
    first.move(first.x() + 30, first.y())
    first._remember_place()
    assert settings[PLACE_SETTING][2:] == [900, 600] and little_sites.size_for(settings, site) == (700, 520)
    first._placed = second._placed = None
    first.close()
    second.close()


def test_a_sites_links_can_always_open_as_tabs(window, site, little):
    menu = little.fill_more_menu(QMenu())
    always = menu.actions()[-1]
    assert always.text().startswith("Always Open 127.0.0.1") and not always.isChecked()
    always.trigger()
    assert "open as tabs" in little.toast.text()
    count = len(littles(window))
    window.store.settings["external_links"] = "little"
    window.open_external(f"{site}/article.html")
    assert len(littles(window)) == count and window.current_tab.url == f"{site}/article.html"
    # Site Settings on that tab turns it off again
    from browser import site_settings
    tab = window.current_tab
    sections, values = site_settings.describe(window, tab)
    assert values["as_tab"] is True
    site_settings.apply_changes(window, tab, *site_settings.site_of(tab), window.profile, dict(values),
                                {**values, "as_tab": False})
    assert not little_sites.opens_as_tab(window.store.settings, site)
    window.close_tab(tab)


def test_reader_opens_over_its_own_page(window, site, little):
    assert little.reader is None  # (made when it's asked for)
    little.menu_action("Reader View")
    assert wait_until(lambda: "no article" in little.toast.text(), 5)
    assert not little.reader.isVisible() and not window.toasts
    little.view.load(little.view.url().resolved(little.view.url().__class__("article.html")))
    assert wait_until(lambda: little.view.url().path() == "/article.html" and run_js(little.view, "document.readyState") == "complete", 10)  # (its title comes before its article)
    little.menu_action("Reader View")
    assert wait_until(little.reader.isVisible, 5) and not window.reader.isVisible()
    assert little.reader.geometry() == little.card.rect()
    little.resize(760, 560)
    assert little.reader.geometry() == little.card.rect()
    little.view.back()
    assert wait_until(lambda: not little.reader.isVisible(), 5)  # (its page went elsewhere)


def test_listening_to_its_page(window, site, little):
    feature = window.feature("listen")
    listener = feature.listener
    little.menu_action("Listen to This Page")
    assert wait_until(lambda: "no article" in little.toast.text(), 5) and feature._wanted is None
    little.view.load(little.view.url().resolved(little.view.url().__class__("article.html")))
    assert wait_until(lambda: little.view.url().path() == "/article.html" and run_js(little.view, "document.readyState") == "complete", 10)  # (its title comes before its article)
    little.menu_action("Listen to This Page")
    assert wait_until(lambda: listener.active, 8) and listener.tab_id == little.tab.id
    assert little.reader.listen_btn.text() == "Pause" and not little.can_take_a_link()
    behind = window.current_tab
    listener.toggle()
    little.reader.close_reader()
    listener.go_to_tab()
    assert wait_until(little.reader.isVisible, 5) and window.current_tab is behind
    # Opened as a tab: still read, and Go to Article finds it there
    little.promote()
    assert listener.active and listener.tab_id == window.current_tab.id
    window.close_tab(window.current_tab)
    assert not listener.active


def test_closing_it_stops_the_reading(window, site, little):
    listener = window.feature("listen").listener
    little.view.load(little.view.url().resolved(little.view.url().__class__("article.html")))
    assert wait_until(lambda: little.view.url().path() == "/article.html" and run_js(little.view, "document.readyState") == "complete", 10)  # (its title comes before its article)
    little.listen()
    assert wait_until(lambda: listener.active, 8)
    shut(window, little)
    assert not listener.active


def fake_claude(window, monkeypatch, says="It says hello"):
    """Claude, answering `says` (or failing, if it's None): (what it was asked, its answers)."""
    from PyQt6.QtCore import QObject, QTimer, pyqtSignal

    class Answer(QObject):
        partial, finished, failed = pyqtSignal(str), pyqtSignal(str), pyqtSignal(str)
        cancelled = False

        def cancel(self):
            self.cancelled = True
    asked, answers = [], []

    class FakeAI:
        def ask(self, prompt):
            asked.append(prompt)
            answers.append(Answer())
            QTimer.singleShot(20, lambda a=answers[-1]: a.partial.emit(says) if says else a.failed.emit("no luck"))
            return answers[-1]
    claude = window.feature("claude")
    monkeypatch.setattr(claude, "assistant", lambda other=False: None if other else FakeAI())
    return asked, answers


def test_asking_is_about_its_own_page(window, site, little, monkeypatch):
    asked, answers = fake_claude(window, monkeypatch)
    menu = little.fill_more_menu(QMenu())
    assert "Ask About This Page…" in [a.text() for a in menu.actions()]
    little.menu_action("Ask About This Page")
    bar = little.find_bar
    assert bar.isVisible() and bar.asking and bar.prev_btn.isHidden()
    bar.input.setText("the gist")  # (no question mark: it's asked all the same)
    assert not bar.ask_hint.isHidden()
    bar.input.returnPressed.emit()
    assert wait_until(lambda: "It says hello" in bar.answer.toPlainText(), 5)
    assert little.view.url().toString() in asked[0] and "links.html" not in asked[0] and "the gist" in asked[0]
    little.open_find()  # (⌘F: finding again)
    assert not bar.asking and not bar.prev_btn.isHidden() and answers[0].cancelled
    little.ask()
    bar.input.setText("again")
    bar.input.returnPressed.emit()
    assert wait_until(lambda: len(answers) == 2 and bar.request is not None, 5)
    shut(window, little)
    assert answers[1].cancelled


def ask(bar, question):
    bar.input.setText(question)
    bar.input.returnPressed.emit()


def test_a_follow_up_goes_on_from_the_last_answer(window, site, little, monkeypatch):
    asked, answers = fake_claude(window, monkeypatch)
    little.ask()
    bar = little.find_bar
    assert bar.input.placeholderText() == bar.ASK_HINT
    ask(bar, "the gist")
    assert wait_until(lambda: "It says hello" in bar.answer.toPlainText(), 5)
    assert bar.input.text() == "" and bar.input.placeholderText() == bar.MORE_HINT
    ask(bar, "say more")
    assert wait_until(lambda: len(asked) == 2 and bar.turns[-1][1], 5)
    assert "Question: the gist\nAnswer: It says hello" in asked[1] and asked[1].endswith("Question: say more")
    shown = bar.answer.toPlainText()
    assert shown.index("the gist") < shown.index("say more") and shown.count("It says hello") == 2
    assert bar.answer.horizontalScrollBar().maximum() == 0
    answers[0].partial.emit("too late")  # (one that was stopped has no more to say)
    assert "too late" not in bar.answer.toPlainText()
    if shots := os.environ.get("NATIVE_SHOTS"):
        pause(0.5)
        little.grab().save(f"{shots}/little_ask.png")
    bar.close_bar()
    assert wait_until(lambda: not bar.isVisible(), 2)
    little.ask()  # (back to it)
    assert not bar.answer.isHidden() and "say more" in bar.answer.toPlainText()
    little.view.load(QUrl(f"{site}/article.html"))  # another page: a new conversation
    assert wait_until(lambda: not bar.turns, 5)
    assert bar.answer.isHidden() and bar.input.placeholderText() == bar.ASK_HINT


def test_a_question_that_failed_isnt_part_of_it(window, site, little, monkeypatch):
    asked, answers = fake_claude(window, monkeypatch, says=None)
    little.ask()
    bar = little.find_bar
    ask(bar, "the gist")
    assert wait_until(lambda: "no luck" in bar.answer.toPlainText(), 5)
    ask(bar, "say more")
    assert wait_until(lambda: len(asked) == 2, 5)
    assert "no luck" not in asked[1] and "the gist" not in asked[1] and "the gist" not in bar.answer.toPlainText()


@pytest.fixture
def been(window, little):
    """A few pages in the history."""
    kept = window.store.history
    now = time.time()
    window.store.history = [
        {"url": f"https://{url}", "title": title, "ts": now - n, "visits": 9 - n} for n, (url, title) in enumerate([
            ("github.com/", "GitHub"), ("github.com/pyqt/docs", "PyQt Docs"), ("www.example.com/", "Example")])]
    yield little
    window.store.history = kept


def test_the_address_suggests_as_you_type(window, been, monkeypatch):
    little, went = been, []
    monkeypatch.setattr(little.view, "load", lambda url: went.append(url.toString()))
    edit, found = little.url_edit, little.suggestions
    rows = lambda: [found.item(n).data(URL) for n in range(found.count())]
    little.edit_url()
    QTest.keyClicks(edit, "gi")
    assert edit.text() == "github.com" and edit.selectedText() == "thub.com"  # (the rest filled in, to type over)
    assert not found.isHidden() and rows() == ["https://github.com/", "https://github.com/pyqt/docs"]
    assert little.rect().contains(found.geometry())
    if shots := os.environ.get("NATIVE_SHOTS"):
        found.setCurrentRow(1)
        little.grab().save(f"{shots}/little_suggest.png")
        found.setCurrentRow(-1)
    QTest.keyClick(edit, Qt.Key.Key_Backspace)
    assert edit.text() == "gi" and not found.isHidden()  # (taken out, it isn't put back)
    QTest.keyClick(edit, Qt.Key.Key_Down)
    QTest.keyClick(edit, Qt.Key.Key_Down)
    QTest.keyClick(edit, Qt.Key.Key_Return)
    assert went == ["https://github.com/pyqt/docs"] and found.isHidden() and edit.isHidden()
    little.edit_url()
    QTest.keyClicks(edit, "exa")
    QTest.keyClick(edit, Qt.Key.Key_Return)
    assert went[-1] == "https://www.example.com/"  # (what was filled in, at the address you use)
    little.edit_url()
    QTest.keyClicks(edit, "docs")
    assert rows() == ["https://github.com/pyqt/docs"] and edit.text() == "docs"
    QTest.keyClick(edit, Qt.Key.Key_Escape)
    assert found.isHidden() and not edit.isHidden()
    QTest.keyClick(edit, Qt.Key.Key_Escape)
    assert edit.isHidden()
    little.edit_url()
    QTest.keyClicks(edit, "docs")
    QTest.mouseClick(found.viewport(), Qt.MouseButton.LeftButton, pos=found.visualItemRect(found.item(0)).center())
    assert went[-1] == "https://github.com/pyqt/docs" and found.isHidden()


def test_a_private_one_suggests_nothing(window, been, monkeypatch):
    monkeypatch.setattr(been, "_private", lambda: True)
    been.edit_url()
    QTest.keyClicks(been.url_edit, "gi")
    assert been.url_edit.text() == "gi" and been.suggestions.isHidden()

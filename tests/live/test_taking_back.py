"""What you take away by hand, and Undo puts it back as it was."""
from PyQt6.QtTest import QTest

from live_helpers import open_page, pause, wait_until
from test_constellation_draft import page_of, paper  # noqa: F401
from test_constellation_live import feature  # noqa: F401


def undo(window):
    assert window.toast_action is not None, window.toasts[-1:]
    window.toast_action()


def test_a_highlight_taken_off_comes_back(window, site):
    marks = window.feature("highlights")
    tab = open_page(window, f"{site}/article.html")
    url = tab.view.url().toString()
    words = "document.querySelector('p').textContent.trim().split(/\\s+/).slice(0, 6).join(' ')"
    got = []
    tab.view.page().runJavaScript(words, got.append)
    assert wait_until(lambda: got, 5)
    item = marks.store.add(url, "Article", {"text": got[0]})
    marks.add_to_note(item)
    marks.show_on(tab.view)

    def marked():
        found = []
        tab.view.page().runJavaScript("document.documentElement.outerHTML.includes(" + repr(item["id"]) + ")", found.append)
        wait_until(lambda: found, 3)
        return found[0]
    assert wait_until(marked, 5)
    marks.take_off(item, tab.view)
    assert not marks.store.for_page(url) and wait_until(lambda: not marked(), 5)
    undo(window)
    assert [h["id"] for h in marks.store.for_page(url)] == [item["id"]] and wait_until(marked, 5)
    undo(window)  # (pressed twice: still one)
    assert len(marks.store.for_page(url)) == 1
    marks.remove(item)


def test_a_saved_prompt_comes_back_where_it_was(window):
    from browser.page_chat import PROMPTS_SETTING, saved_prompts
    store, chat = window.store, window.feature("page_chat").chat
    store.settings[PROMPTS_SETTING] = [{"name": n, "text": f"{n}?"} for n in ("One", "Two", "Three")]
    chat.remove_prompt(saved_prompts(store)[1])
    assert [p["name"] for p in saved_prompts(store)] == ["One", "Three"]
    undo(window)
    assert [p["name"] for p in saved_prompts(store)] == ["One", "Two", "Three"]
    store.settings.pop(PROMPTS_SETTING)


def test_a_web_panel_site_comes_back(window, site):
    panel = window.feature("web_panel").panel
    panel.open(f"{site}/article.html")
    panel.take_off(panel.current)
    assert wait_until(lambda: not panel.sites, 3)
    assert window.toasts[-1].endswith("removed from the web panel")
    undo(window)
    assert [s.where for s in panel.sites] == [f"{site}/article.html"] and panel.isVisible()
    panel.remove(panel.current)
    assert wait_until(lambda: not panel.sites, 3)


def test_your_paper_keeps_the_keyboard_while_eclipse_is_behind(window, feature, paper):  # noqa: F811
    """Its sources change (a sync from another computer) as another app's in front: back in Eclipse, you go on typing."""
    one, _burke, hare, _quote = paper
    page = page_of(window, feature, one, "draft")
    page.writing.editor.setFocus()
    QTest.keyClicks(page.writing.editor, "One two.")
    before = page.writing.editor
    feature.store.remove_source(one, hare)
    assert wait_until(lambda: page.writing.editor is not before, 3)
    pause(0.1)
    assert window.focusWidget() is page.writing.editor and page.writing.editor.textCursor().position() == 8

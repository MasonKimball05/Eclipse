# Highlights on pages whose words come after they've loaded, or that go from page to page without loading one.
from live_helpers import open_page, pause, run_js, wait_until

MARKS = "[...document.querySelectorAll('mark[data-eclipse-highlight]')].map(m => m.textContent).join('|')"
LATE = """(() => { document.body.innerHTML = '<div style="height:3000px"></div>';
  setTimeout(() => document.body.insertAdjacentHTML('beforeend', '<p id="late">Words that came late to it.</p><div style="height:3000px"></div>'), 700);
  return 1; })()"""


def test_words_that_come_late_are_marked_and_gone_to(window, site):
    feature = window.feature("highlights")
    tab = open_page(window, f"{site}/highlight.html")
    kept = feature.store.add(tab.url, "Late", {"text": "came late", "prefix": "Words that ", "suffix": " to it."})
    try:
        run_js(tab.view, LATE)
        feature.go_to(kept, lambda: feature.show_on(tab.view))  # (as its row in ⌘T does, its page just loaded)
        pause(0.3)
        assert run_js(tab.view, MARKS) == ""
        assert wait_until(lambda: run_js(tab.view, MARKS) == "came late", 6)
        assert wait_until(lambda: run_js(tab.view, "scrollY") > 1500, 3) and feature._going_to is None
        # On to another of the site's pages without loading it, and back: marked there
        run_js(tab.view, "history.pushState({}, '', '/other'); document.body.innerHTML = '<p>Another page</p>'; 1")
        pause(0.2)
        run_js(tab.view, "history.pushState({}, '', '/highlight.html'); document.body.innerHTML = '<p>Words that came late to it.</p>'; 1")
        assert wait_until(lambda: run_js(tab.view, MARKS) == "came late", 5)
    finally:
        feature.store.remove(kept)
        window.close_tab(tab)

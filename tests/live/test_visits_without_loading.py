"""Pages a site shows without loading one (YouTube's videos, GitHub's files): in history, and in the pages you've read."""

import pytest

from browser import window_views
from live_helpers import open_page, pause, run_js, wait_until

GO = """history.%s({}, '', '%s'); document.title = '%s';
  document.querySelector('article, main, body').innerHTML = '<p>' + 'All about %s and their moorings. '.repeat(30) + '</p>'; 1"""


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(window_views, "STAYED_MS", 500)


def _urls(window):
    return [h["url"].split("/", 3)[3] for h in window.store.history]


def test_a_page_gone_to_without_loading_is_a_visit(window, site, quick):
    window.store.history = []
    tab = open_page(window, f"{site}/article.html")
    assert wait_until(lambda: _urls(window) == ["article.html"], 5)
    run_js(tab.view, GO % ("pushState", "/second", "Second", "zeppelins"), 0)
    assert wait_until(lambda: _urls(window) == ["second", "article.html"], 5)
    assert window.store.history[0]["title"] == "Second" and window.store.history[0]["visits"] == 1
    assert wait_until(lambda: window.page_index.search("zeppelins"), 5)
    # Only its address rewritten where it stands (a map being moved), or another part of the same page: no visit
    run_js(tab.view, "history.replaceState({}, '', '/second?at=1,2'); 1", 0)
    pause(0.9)
    run_js(tab.view, "history.pushState({}, '', '#part'); 1", 0)
    pause(0.9)
    assert tab.url.endswith("/second?at=1,2#part") and _urls(window) == ["second", "article.html"]
    # Passed through on the way to another: only the one you stayed on
    run_js(tab.view, GO % ("pushState", "/passing", "Passing", "balloons"), 0)
    run_js(tab.view, GO % ("pushState", "/third", "Third", "kites"), 0)
    assert wait_until(lambda: _urls(window)[0] == "third", 5)
    assert "passing" not in _urls(window)
    run_js(tab.view, "history.go(-1); 1", 0)  # (and back, as a visit again)
    assert wait_until(lambda: _urls(window)[0] == "passing", 5)


def test_history_cleared_meanwhile_stays_clear(window, site, quick):
    tab = open_page(window, f"{site}/article.html")
    pause(0.5)
    run_js(tab.view, GO % ("pushState", "/gone", "Gone", "secrets"), 0)
    assert wait_until(lambda: tab.url.endswith("/gone"), 3)
    window.store.history = []
    window.page_index.clear()
    pause(1.0)
    assert not window.store.history and not window.page_index.search("secrets")


def test_whats_read_in_a_little_window_or_a_peek_is_in_history(window, site, quick):
    window.store.history = []
    little = window.new_little_window(f"{site}/article.html")
    assert wait_until(lambda: _urls(window) == ["article.html"], 8)
    assert window.store.history[0]["title"] and window.store.history[0]["title"] != "New Tab"
    run_js(little.view, GO % ("pushState", "/inside", "Inside", "lanterns"), 0)
    assert wait_until(lambda: _urls(window)[0] == "inside", 5)
    little.close()
    assert wait_until(lambda: little not in window._extra_windows, 3)
    window.peek.open(window.profile, url=f"{site}/index.html")
    assert wait_until(lambda: _urls(window)[0] == "index.html", 8)
    window.peek.promote()  # (in a tab now: the same visit)
    pause(0.9)
    assert _urls(window) == ["index.html", "inside", "article.html"] and window.store.history[0]["visits"] == 1
    window.close_tab(window.current_tab)

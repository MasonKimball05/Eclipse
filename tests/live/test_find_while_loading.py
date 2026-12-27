"""⌘F on a page that isn't all there yet, and on the page after it."""

from live_helpers import open_page, pause, run_js, wait_until


def test_a_word_that_came_after_you_looked_is_found_once_its_loaded(window, site):
    tab = open_page(window, f"{site}/index.html")
    bar = window.content.find_bar
    window.open_find()
    bar.input.setText("zeppelin")
    assert wait_until(lambda: bar.count.text() == "No matches", 5)
    run_js(tab.view, "document.body.insertAdjacentHTML('beforeend', '<p>zeppelin, zeppelin</p>'); 1", 0)
    window._on_load_finished(tab, True)
    assert wait_until(lambda: bar.count.text() == "1/2", 5), bar.count.text()
    window._on_load_finished(tab, True)  # (found: left on the one it's at)
    pause(0.4)
    assert bar.count.text() == "1/2"
    tab.view.setUrl(tab.view.url().resolved(type(tab.view.url())("article.html")))
    assert wait_until(lambda: tab.url.endswith("article.html") and tab.view.title() != "Test Page", 5)
    assert bar.isVisible() and "/2" not in bar.count.text()  # (the last page's count)
    bar.dismiss()

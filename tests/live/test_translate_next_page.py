"""Translate on a site that goes from page to page without loading one."""

import json

from PyQt6.QtCore import QObject, pyqtSignal

from live_helpers import open_page, pause, run_js, wait_until


class Request(QObject):
    finished, failed, partial = pyqtSignal(str), pyqtSignal(str), pyqtSignal(str)

    def cancel(self):
        pass


def test_the_next_page_is_translated_and_keeps_its_own_words(window, site, monkeypatch):
    from browser import translate
    asked = []

    class Claude:
        available = True

        def ask(self, _prompt):
            asked.append(Request())
            return asked[-1]
    feature = window.feature("claude")
    monkeypatch.setattr(feature, "claude", Claude())
    monkeypatch.setattr(translate, "build_prompt", lambda items, _language: "")
    tab = open_page(window, f"{site}/index.html")
    run_js(tab.view, "document.body.innerHTML = '<nav>Menu</nav><p>Hello there</p>'; 1", 0)
    words = lambda: run_js(tab.view, "document.body.innerText") or ""  # noqa: E731

    def translated(into):
        before = len(asked)
        feature.translator.toggle(tab.view, tab)
        assert wait_until(lambda: len(asked) > before, 5)
        asked[-1].finished.emit(json.dumps(into))
        assert wait_until(lambda: into[1] in words(), 5), words()
    translated(["Menú", "Hola"])
    run_js(tab.view, "history.replaceState({}, '', '?at=2'); 1", 0)  # (as some do while you scroll)
    pause(0.3)
    assert feature.translator.state(tab.view) == "translated"
    # Its next page, in the very same places
    run_js(tab.view, "history.pushState({}, '', '/next'); document.querySelector('p').firstChild.nodeValue = 'Goodbye now'; 1", 0)
    assert wait_until(lambda: feature.translator.state(tab.view) == "idle", 3)
    assert "Goodbye now" in words()
    translated(["Menú", "Adiós"])
    feature.translator.toggle(tab.view, tab)
    assert wait_until(lambda: "Goodbye now" in words() and "Menu" in words(), 3), words()
    assert "Hola" not in words() and "Hello" not in words()

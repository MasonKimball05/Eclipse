"""Are other people's websites still as Eclipse knows them? Opens the real pages in browser/sites.py's CHECKS and looks for
what Eclipse leans on there.

    python tools/site_check.py             says so here
    python tools/site_check.py --issue     and opens an issue on GitHub for what's gone, or updates the one that's open
                                           (.github/workflows/sites.yml, once a day)

Nothing shows on the screen, and it's a clean browser each time: signed in to nothing, its cookies gone when it's done.
Something has to be missing twice, on two loads, to count. A page that asks for consent or whether you're a robot says
nothing either way ("couldn't tell"), and is never an issue."""

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
TITLE = "Websites changed: "
WAIT_S, POLL_S = 15, 0.5
THERE, GONE, UNKNOWN = "there", "gone", "couldn't tell"


def verdicts(checks, found: list | None, wall: bool) -> list[tuple[str, str]]:
    """[(what, THERE / GONE / UNKNOWN)] from what one load of a page answered (None: it never loaded)."""
    if found is None:
        return [(what, UNKNOWN) for what, _ in checks]
    return [(what, THERE if there else UNKNOWN if wall else GONE) for (what, _), there in zip(checks, found)]


def both(first, second) -> list[tuple[str, str]]:
    """Two loads as one: there if it ever was, gone only if both times it was."""
    said = []
    for (what, a), (_, b) in zip(first, second):
        said.append((what, THERE if THERE in (a, b) else GONE if a == b == GONE else UNKNOWN))
    return said


def report(results: dict) -> str:
    marks = {THERE: "✓", GONE: "✗ **gone**", UNKNOWN: "– couldn't tell"}
    lines = ["Eclipse leans on a few parts of other people's websites, all in `browser/sites.py`. Today's look at the real "
             "pages, twice each, signed out:\n"]
    for page, said in results.items():
        lines += [f"**{page}**", *(f"- {marks[verdict]}: {what}" for what, verdict in said), ""]
    lines += ["A site can show some people a new page before others, so open it yourself before changing anything.",
              "To look again: `python tools/site_check.py`"]
    return "\n".join(lines) + "\n"


class Look:
    """One page, in a view that's laid out but never drawn on the screen."""

    def __init__(self, url, checks):
        from PyQt6.QtCore import Qt, QUrl
        from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
        from PyQt6.QtWebEngineWidgets import QWebEngineView

        from browser import webview
        self.checks, self.found = checks, None
        self.profile = QWebEngineProfile()  # (no name: kept in memory only)
        webview.look_like_chrome(self.profile)
        self.view = QWebEngineView()
        self.view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.view.resize(1400, 1000)
        self.page = QWebEnginePage(self.profile, self.view)
        self.page.setAudioMuted(True)
        self.view.setPage(self.page)
        self.view.show()
        self.page.load(QUrl(url))

    def ask(self, script, got):
        self.page.runJavaScript(script, 0, got)  # (0: the page's own world: some of it's in its variables)

    def look(self):
        """Ask again for what hasn't been found yet."""
        if self.page.url().host() and not self.done():
            self.ask("[" + ", ".join(f"(() => {{ try {{ return !!({asked}); }} catch (e) {{ return false; }} }})()"
                                     for _, asked in self.checks) + "]", self._found)

    def _found(self, found):
        if isinstance(found, list):  # (what was there a moment ago counts: a page puts its parts up in turn)
            self.found = [a or b for a, b in zip(found, self.found or found)]

    def done(self):
        return bool(self.found) and all(self.found)


def _wait(seconds, until=lambda: False):
    from PyQt6.QtWidgets import QApplication
    end = time.monotonic() + seconds
    while time.monotonic() < end and not until():
        QApplication.processEvents()
        time.sleep(0.01)


def look_at(pages: dict) -> dict:
    """{page: its verdicts}, all of them opened side by side."""
    from browser.sites import WALLS
    looks = {page: Look(page, checks) for page, checks in pages.items()}
    end = time.monotonic() + WAIT_S
    while time.monotonic() < end and not all(look.done() for look in looks.values()):
        for look in looks.values():
            look.look()
        _wait(POLL_S)
    last = {}
    for page, look in looks.items():
        for name, script in (("words", "!!document.body && document.body.innerText.trim().length > 200"), ("wall", WALLS)):
            look.ask(script, lambda answer, key=(page, name): last.__setitem__(key, answer))
    _wait(5, lambda: len(last) == 2 * len(looks))
    said = {page: verdicts(look.checks, look.found if last.get((page, "words")) else None, bool(last.get((page, "wall"), True)))
            for page, look in looks.items()}
    _KEPT.extend(looks.values())  # (taken down in any order, a web engine can crash)
    return said


_KEPT = []


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--issue", action="store_true", help="say what's gone in a GitHub issue")
    asked = parser.parse_args()
    from PyQt6.QtCore import QCoreApplication, Qt
    from PyQt6.QtWidgets import QApplication
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    import PyQt6.QtWebEngineWidgets  # noqa: F401 (before the app's made)
    app = QApplication(sys.argv[:1])
    from browser.sites import CHECKS
    results = look_at(CHECKS)
    if again := {page: CHECKS[page] for page, said in results.items() if any(verdict != THERE for _, verdict in said)}:
        for page, said in look_at(again).items():
            results[page] = both(results[page], said)
    for page, said in results.items():
        for what, verdict in said:
            print(f"{verdict:>14}  {what}  ({page.split('/')[2]})", flush=True)
    gone = [what for said in results.values() for what, verdict in said if verdict == GONE]
    if gone and asked.issue:
        from engine_check import tell_github
        tell_github(TITLE + "; ".join(gone)[:180], report(results), start=TITLE)
    app.processEvents()
    sys.stdout.flush()
    os._exit(0)  # (a finding isn't a failure; and a web engine taken down in any order can crash on the way out)


if __name__ == "__main__":
    main()

"""The last picture of a page that's gone is given back (last_picture.py; issue 343)."""
import os
import sys

import pytest
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QEvent, QUrl

from browser import last_picture
from footprint import footprint_gb, kinds
from live_helpers import loaded, open_page, pause, run_js, wait_until

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="the pictures are only left behind on a Mac")


def given_back(before):
    def look():
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        return last_picture.emptied() > before
    return look


def go(tab, address):
    tab.view.load(QUrl(address))
    assert wait_until(lambda: tab.view.url().toString() == address and loaded(tab.view), 8)


def test_going_to_another_site_and_back_gives_back_each_picture(window, site):
    other = site.replace("127.0.0.1", "localhost")
    tab = open_page(window, f"{site}/index.html")
    pause(0.4)
    for address in (f"{other}/links.html", f"{site}/index.html"):
        before = last_picture.emptied()
        go(tab, address)
        assert wait_until(given_back(before), 6)
    before = last_picture.emptied()
    tab.view.back()
    assert wait_until(lambda: tab.view.url().host() == "localhost", 6)
    assert wait_until(given_back(before), 6)
    pause(0.3)
    # The page you're on is still drawn: its own picture isn't one of those emptied
    picture = tab.view.grab().toImage()
    colors = {picture.pixelColor(x, y).name() for x in range(5, picture.width(), 23) for y in range(5, picture.height(), 11)}
    assert run_js(tab.view, "document.body.innerText.trim().length", 0) > 0 and len(colors) > 1


def test_a_page_on_one_site_keeps_its_surface(window, site):
    tab = open_page(window, f"{site}/index.html")
    pause(1.5)
    before = last_picture.emptied()
    go(tab, f"{site}/links.html")
    pause(1.5)
    assert last_picture.emptied() == before


# (GitHub's Macs are virtual: their graphics never let go of a picture that's been drawn, so macOS says it's emptied and
# keeps it. Seen without Eclipse there on macOS 15, 26 and 27 alike; on a real Mac on 27, they're gone in two seconds)
@pytest.mark.skipif(os.environ.get("GITHUB_ACTIONS") == "true", reason="a virtual Mac keeps pictures it's emptied")
def test_memory_stays_level_moving_between_sites(window, site):
    tab = open_page(window, f"{site}/index.html")
    hosts = [site, site.replace("127.0.0.1", "localhost")]

    def round_trips(n):
        for i in range(n):
            go(tab, f"{hosts[i % 2]}/{('index', 'links')[i % 2]}.html")
            pause(0.12)
        pause(1.6)
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        return footprint_gb(os.getpid()) * 1024
    first, emptied = round_trips(12), last_picture.emptied()
    grew = round_trips(24) - first
    if grew >= 24 * 3:  # (the window's picture is several times that, left behind each time: say what it is)
        gave, before = (last_picture.emptied() - emptied) / 2 ** 20, kinds(os.getpid())
        more = round_trips(24) - first - grew
        by = {kind: round(now - before.get(kind, 0)) for kind, now in kinds(os.getpid()).items()}
        pytest.fail(f"{grew:.0f} MB more in 24 trips, with {gave:.0f} MB of pictures given back; {more:.0f} MB more in the "
                    f"next 24: {dict(sorted(((k, v) for k, v in by.items() if v), key=lambda one: -one[1])[:6])}")


def test_a_page_moved_to_another_window_still_gives_its_picture_back(window, site):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QVBoxLayout, QWidget
    from browser import webengine
    homes = []
    for _ in range(2):
        home = QWidget()
        home.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        QVBoxLayout(home)
        home.resize(400, 300)
        home.show()
        home.lower()
        homes.append(home)
    view = webengine.new_view()
    try:
        homes[0].layout().addWidget(view)
        view.load(QUrl(f"{site}/index.html"))
        assert wait_until(lambda: loaded(view), 8)
        pause(0.4)
        homes[1].layout().addWidget(view)
        pause(0.6)
        before = last_picture.emptied()
        view.close()
        view.deleteLater()
        assert wait_until(given_back(before), 6)
    finally:
        for home in homes:
            home.deleteLater()

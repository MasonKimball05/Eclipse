"""The hidden sidebar coming back: all of it in one piece, its native tabs too, the page pushed along with it."""
import ctypes

import pytest

from browser import macos, motion, sidebar_native
from live_helpers import open_page, out_of_sight, pause, wait_until
from test_top_bar import _set


def alpha(window):
    return macos._send(ctypes.c_void_p(window.sidebar.native.page.view()), "alphaValue", restype=ctypes.c_double)


@pytest.fixture
def hidden(window, site, monkeypatch):
    """With the native sidebar and the top bar on, and the sidebar hidden; the pictures that slide in, kept."""
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    if not sidebar_native.available():
        pytest.skip("the native sidebar needs the native pages built, on macOS 14 or later")
    window.sidebar.use_native(True)
    _set(window, "top_bar", True)
    open_page(window, site + "/article.html")
    if window.sidebar.isVisible():
        window.toggle_sidebar()
    pause(0.6)
    pictures, go = [], motion.SidebarArrival.go
    monkeypatch.setattr(motion.SidebarArrival, "go",
                        lambda self, picture, along, done: (pictures.append(picture), go(self, picture, along, done)))
    yield pictures
    _set(window, "top_bar", False)
    window.sidebar.use_native(False)


def settled(window):
    return window._arriving is None and window.feature("top_bar")._sliding is None and alpha(window) == 1


def test_it_comes_in_one_piece(window, hidden):
    bar, body = window.feature("top_bar"), window.sidebar.native
    window.toggle_sidebar()
    # Its tabs, over all that Qt draws, aren't there before the rest of it, and the top bar waits for it
    assert window.sidebar.isVisible() and alpha(window) == 0 and bar.reach() == 0
    seen = []
    assert wait_until(lambda: seen.append((window._arriving and window._arriving.there, bar.reach(), alpha(window)))
                      or settled(window), 3)
    assert all(there == reach and not see for there, reach, see in seen if there is not None)
    assert bar.reach() == 1 and len(hidden) == 1
    # They're in the picture that slid in
    image, ratio = hidden[0].toImage(), hidden[0].devicePixelRatio()
    at = body.container.mapTo(window.sidebar, body.container.rect().topLeft())
    rows = image.copy(round(at.x() * ratio), round(at.y() * ratio), round(body.container.width() * ratio),
                      round(body.container.height() * ratio))
    light = {rows.pixelColor(x, y).lightness() // 16 for x in range(0, rows.width(), 3) for y in range(0, rows.height(), 3)}
    assert len(light) > 5  # (words, not only the background)


def test_clicked_again_on_its_way(window, hidden):
    for wait in (0, 0.08, 0.15):
        window.toggle_sidebar()
        pause(wait) if wait else None
        window.toggle_sidebar()
        assert window.sidebar.isHidden()
        assert wait_until(lambda: settled(window), 3) and window.feature("top_bar").reach() == 0
        pause(0.3)
    window.toggle_sidebar()
    assert wait_until(lambda: settled(window), 3) and window.sidebar.isVisible()
    window.toggle_sidebar()  # (out, and back before it's gone)
    pause(0.05)
    window.toggle_sidebar()
    assert wait_until(lambda: settled(window), 3) and window.sidebar.isVisible()
    pause(0.4)
    assert window.feature("top_bar").reach() == 1 and alpha(window) == 1


def test_with_reduce_motion_its_just_there(window, hidden, monkeypatch):
    monkeypatch.setattr(motion, "reduced", lambda: True)
    window.toggle_sidebar()
    assert window.sidebar.isVisible() and settled(window) and not hidden


@pytest.mark.parametrize("right", (False, True))
@pytest.mark.parametrize("by_qt", (False, True))
def test_with_qts_sidebar_and_no_top_bar(window, site, monkeypatch, by_qt, right):
    """Moved by Core Animation, or drawn by Qt where that can't be had: the same either way."""
    if by_qt:
        monkeypatch.setattr(motion, "_native", lambda name: None)
    open_page(window, site + "/article.html")
    window.set_sidebar_side("right" if right else "left")
    if window.sidebar.isVisible():
        window.toggle_sidebar()
    pause(0.6)
    window.toggle_sidebar()
    arriving = window._arriving
    assert arriving is not None and window.sidebar.isVisible()
    if by_qt:
        assert arriving.cover is not None and arriving.cover.isVisible()
    assert wait_until(lambda: window._arriving is None, 3) and arriving.over and arriving.there == 1
    if by_qt:
        assert out_of_sight(arriving.cover)
    window.set_sidebar_side("left")

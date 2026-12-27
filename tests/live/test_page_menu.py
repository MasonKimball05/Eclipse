# A page's right-click menu (page_menu.py): in Eclipse's own order, words and icons, and Open Link in New Tab opening a
# tab wherever it's chosen.

import os
import sys

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QEvent, QPointF, Qt, QUrl
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMenu

from browser import page_menu
from browser.little import LittleWindow
from browser.models import FAVORITES, PINNED, TODAY
from browser.notify import TabBanner
from browser.theme import make_theme
from live_helpers import open_page, pause, run_js, swipe, wait_until

PICTURES = os.environ.get("ECLIPSE_MENU_PICTURES")  # (a folder, to look at them)
MIDDLE = """(() => { const el = document.querySelector(%r), r = document.createRange(); r.selectNodeContents(el);
  if (%s) { getSelection().removeAllRanges(); getSelection().addRange(r); }
  const box = r.getBoundingClientRect(); return [box.x + 6, box.y + box.height / 2]; })()"""


def right_click(view, x, y):
    """The menu a right click there brings up."""
    target, at = view.focusProxy(), QPointF(x, y)

    def up():
        for kind, held in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.RightButton),
                           (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
            QApplication.sendEvent(target, QMouseEvent(kind, at, QPointF(target.mapToGlobal(at)),
                                                       Qt.MouseButton.RightButton, held, Qt.KeyboardModifier.NoModifier))
        return wait_until(lambda: isinstance(QApplication.activePopupWidget(), QMenu), 1)
    assert wait_until(up, 8)  # (a page just loaded may not be taking clicks yet)
    return QApplication.activePopupWidget()


def words(menu):
    return ["—" if a.isSeparator() else a.text() for a in menu.actions()]


def banners(window):
    return [b for b in window.notifications._banners if isinstance(b, TabBanner)]


def choose(menu, text):
    action = next(a for a in menu.actions() if a.text() == text)
    menu.close()
    action.trigger()


@pytest.fixture
def links(window, site):
    before = set(window.store.all_tabs())
    tab = open_page(window, f"{site}/links.html")
    yield tab
    if (menu := QApplication.activePopupWidget()) is not None:
        menu.close()
    window.peek.close_peek(animate=False)
    for made in [w for w in window._extra_windows if isinstance(w, LittleWindow)]:
        made._placed = None
        made.close()
    wait_until(lambda: not any(isinstance(w, LittleWindow) for w in window._extra_windows), 3)
    for made in set(window.store.all_tabs()) - before:
        window.close_tab(made)
        if window.store.locate(made):
            window.store.remove_tab(made)


def test_whats_in_it_and_in_what_order(window, links):
    for name, where in (("page", None), ("word", ("h1", "false")), ("link", ("a", "false")), ("text", ("h1", "true"))):
        at = run_js(links.view, MIDDLE % where) if where else [500, 400]  # (as it's its turn: a click elsewhere deselects)
        menu = right_click(links.view, *at)
        said = words(menu)
        if PICTURES:
            pause(0.3)
            menu.grab().save(f"{PICTURES}/{name}.png")
        assert said[0] != "—" and said[-1] != "—" and "——" not in "".join(said), said
        for action in menu.actions():
            assert action.isSeparator() or (action.isEnabled() and not action.icon().isNull()), action.text()
        assert menu.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        if name == "page":
            assert said[:2] == ["Reload", "—"] and {"Save Page As…", "Make a Moon…"} <= set(said)  # (nowhere to go back)
            assert said[-1] in ("View Page Source", "Inspect")
        elif name == "word":  # (a Mac selects the word you click: the page's own are still there)
            assert {"Reload", "Save Page As…", "Make a Moon…"} <= set(said)
            assert sys.platform != "darwin" or said[0] == "Copy" and "Highlight" in said
        elif name == "link":
            assert said[:4] == ["Open Link in New Tab", "Open Link in Little Window", "Open Link in Private Window", "—"]
            assert {"Copy Link", "Save Link As…", "Read Link Later"} <= set(said[4:])
        else:
            assert "Copy" in said and said.index("Copy") < said.index("—") < said.index("Highlight")
        assert name != "link" or not {"Reload", "Save Page As…", "Make a Moon…"} & set(said)  # (the page's own)
        menu.close()
        pause(0.1)


@pytest.mark.parametrize("section", [TODAY, PINNED, FAVORITES])
def test_new_tab_is_a_tab_whatever_its_from(window, site, links, section):
    """From a pinned tab or a Favorite it came up in Peek, as a link you click there does."""
    space = window.store.active_space
    if section != TODAY:
        window.store.move_tab(links, section, None if section == FAVORITES else space, 0)
    choose(right_click(links.view, *run_js(links.view, MIDDLE % ("a", "false"))), "Open Link in New Tab")
    made = lambda: [t for t in space.today if getattr(t, "url", "").endswith("img.html")]
    assert wait_until(made, 5)
    assert window.peek.view is None and not any(isinstance(w, LittleWindow) for w in window._extra_windows)
    assert window.current_tab is links and len(banners(window)) == 1  # (you stay where you are, and are told)
    assert page_menu.asked_for(links.view.page()) == ""  # (once: a link clicked next goes as ever)


def test_new_tab_from_a_little_window_and_a_little_one_from_a_tab(window, site, links):
    choose(right_click(links.view, *run_js(links.view, MIDDLE % ("a", "false"))), "Open Link in Little Window")
    little = lambda: [w for w in window._extra_windows if isinstance(w, LittleWindow)]
    assert wait_until(lambda: little() and little()[0].view.url().toString().endswith("img.html"), 5)
    assert not [t for t in window.store.active_space.today if getattr(t, "url", "").endswith("img.html")]
    made = little()[0]
    made.view.load(links.view.url())
    assert wait_until(lambda: made.view.title() == "Links" and not made.view.page().isLoading(), 5)
    choose(right_click(made.view, *run_js(made.view, MIDDLE % ("a", "false"))), "Open Link in New Tab")
    assert wait_until(lambda: [t for t in window.store.active_space.today if t.url.endswith("img.html")], 5)
    assert little() == [made]
    [told] = banners(window)
    assert told.parentWidget() is made.card and told.geometry().right() < made.card.width()  # (said where you clicked)


def in_new_tab(window, tab):
    """The tab its link opens in, from the menu."""
    before = set(window.store.all_tabs())
    choose(right_click(tab.view, *run_js(tab.view, MIDDLE % ("a", "false"))), "Open Link in New Tab")
    assert wait_until(lambda: set(window.store.all_tabs()) - before, 5)
    [made] = set(window.store.all_tabs()) - before
    assert wait_until(lambda: made.view.url().toString().endswith("img.html") and not made.view.page().isLoading(), 8)
    return made


def test_the_notice_goes_to_it(window, links):
    made = in_new_tab(window, links)
    [told] = banners(window)
    content = window.content
    assert told.geometry().right() == content.width() - 13 and told.y() == 12
    assert wait_until(lambda: told.body.text() == made.label, 3)
    if PICTURES:
        pause(0.5)
        window.grab().save(f"{PICTURES}/notice.png")
    QTest.mouseClick(told, Qt.MouseButton.LeftButton)
    assert window.current_tab is made and not banners(window)
    # Gone to some other way, or closed: the notice goes too
    window.activate_tab(links)
    another = in_new_tab(window, links)
    window.activate_tab(another)
    assert not banners(window)
    window.activate_tab(links)
    third = in_new_tab(window, links)
    window.close_tab(third)
    assert not banners(window) and window.current_tab is links


@pytest.mark.parametrize("how", ["button", "swipe", "menu"])
def test_back_returns_to_the_tab_it_came_from(window, site, links, how):
    made = in_new_tab(window, links)
    assert not window.sidebar.back_btn.isEnabled()
    window.activate_tab(made)
    assert window.sidebar.back_btn.isEnabled()
    # Further on in it, Back is its own first
    made.view.load(made.view.url().resolved(made.view.url().__class__("article.html")))
    assert wait_until(lambda: made.view.history().canGoBack() and not made.view.page().isLoading(), 8)
    window.go_back()
    assert wait_until(lambda: made.view.url().toString().endswith("img.html") and not made.view.page().isLoading(), 8)
    assert window.current_tab is made
    pause(0.3)
    if how == "button":
        window.sidebar.back_btn.click()
    elif how == "swipe":
        swipe(made.view, 400)
    else:
        menu = QMenu()
        window.fill_history_menu(menu)
        assert words(menu) == ["Close and Go Back to Links"]
        menu.actions()[0].trigger()
    assert wait_until(lambda: window.current_tab is links, 3)
    assert window.store.locate(made) is None and window.store.locate(links)


def test_back_stays_put_when_theres_no_tab_to_return_to(window, links):
    made = in_new_tab(window, links)
    window.activate_tab(made)
    space = window.store.active_space
    window.store.move_tab(made, PINNED, space, 0)  # (one you're keeping)
    assert not window.back_leaves(made.view)
    window.store.move_tab(made, TODAY, space, 0)
    assert window.back_leaves(made.view)
    window.close_tab(links)
    assert not window.back_leaves(made.view)
    window.go_back()
    assert window.current_tab is made


def test_back_never_closes_a_tab_youve_gone_on_in(window, site, links):
    """Not once it's slept, which keeps where it's been; nor once its page is made again, which doesn't."""
    made = in_new_tab(window, links)
    window.activate_tab(made)
    made.view.load(QUrl(f"{site}/article.html"))
    assert wait_until(lambda: made.view.history().canGoBack() and not made.view.page().isLoading(), 8)
    window.activate_tab(links)
    pause(0.2)
    window.put_to_sleep(made)
    assert wait_until(lambda: window.is_sleeping(made), 3)
    window.activate_tab(made)
    assert wait_until(lambda: not window.is_sleeping(made) and not made.view.page().isLoading(), 8)
    assert made.view.history().canGoBack() and not window.back_leaves(made.view)
    window._destroy_view(made)  # (as moving it to a Space with another profile does)
    window.activate_tab(made)
    assert wait_until(lambda: made.view is not None and not made.view.page().isLoading(), 8)
    assert not made.view.history().canGoBack() and not window.back_leaves(made.view)
    window.go_back()
    assert window.store.locate(made) and window.current_tab is made


def test_new_tab_from_peek(window, site, links):
    """The notice comes up over Peek, and Back goes to the tab under it."""
    window.peek.open(window.profile, url=f"{site}/links.html")
    view = window.peek.view
    assert wait_until(lambda: view.title() == "Links" and window.peek.card.isVisible() and window.peek.dim == 1, 8)
    before = set(window.store.all_tabs())
    choose(right_click(view, *run_js(view, MIDDLE % ("a", "false"))), "Open Link in New Tab")
    assert wait_until(lambda: banners(window), 5)
    [told], [made] = banners(window), set(window.store.all_tabs()) - before
    assert window.peek.isVisible() and window.current_tab is links
    children = window.centralWidget().children()
    assert children.index(told) > children.index(window.peek)  # (in front of it)
    assert wait_until(lambda: not made.view.page().isLoading() and made.view.url().toString().endswith("img.html"), 8)
    QTest.mouseClick(told, Qt.MouseButton.LeftButton)
    assert window.current_tab is made and window.back_leaves(made.view)
    window.go_back()
    assert window.current_tab is links and window.store.locate(made) is None


@pytest.fixture
def private(window, site):
    made = window.private.new_window(f"{site}/links.html")
    assert wait_until(lambda: made.current.title() == "Links" and not made.current.page().isLoading(), 8)
    yield made
    if (menu := QApplication.activePopupWidget()) is not None:
        menu.close()
    if not sip.isdeleted(made):
        made.close()
    pause(0.1)


def test_a_private_pages_menu_keeps_to_private_windows(window, private, monkeypatch):
    monkeypatch.setattr(window, "theme", make_theme("#c0392b", dark=False))
    menu = right_click(private.current, *run_js(private.current, MIDDLE % ("a", "false")))
    said = words(menu)
    icon = menu.actions()[0].icon().pixmap(32, 32).toImage()
    seen = [icon.pixelColor(x, y) for x in range(icon.width()) for y in range(icon.height())]
    assert max(c.lightness() for c in seen if c.alpha() > 200) > 200  # (light, on its dark menu, whatever the Space's)
    menu.close()
    assert "Open Link in New Tab" in said and "Open Link in Little Window" not in said and "Read Link Later" not in said


@pytest.mark.parametrize("how", ["menu bar", "swipe"])
def test_a_private_window_does_the_same(window, private, how):
    tabs, first = set(window.store.all_tabs()), private.current

    def opened():
        choose(right_click(first, *run_js(first, MIDDLE % ("a", "false"))), "Open Link in New Tab")
        assert wait_until(lambda: len(private.views) == 2, 5)
        made = private.views[1]
        assert wait_until(lambda: made.url().toString().endswith("img.html") and not made.page().isLoading(), 8)
        return made
    made = opened()
    assert private.current is first
    [told] = banners(window)
    assert told.parentWidget() is private.card and told.geometry().right() == private.card.width() - 13
    assert wait_until(lambda: told.body.text() == made.title(), 3)
    if PICTURES:
        pause(0.5)
        private.grab().save(f"{PICTURES}/private.png")
    QTest.mouseClick(told, Qt.MouseButton.LeftButton)
    assert private.current is made and not banners(window)
    pause(0.3)
    private.menu_action("Back") if how == "menu bar" else swipe(made, 400)
    assert wait_until(lambda: private.views == [first] and private.current is first, 3)
    # Closed unseen, or the window with its notice up: nothing's left of it
    private.close_tab(opened())
    assert not banners(window) and private.current is first
    opened()
    private.close()
    pause(0.2)
    window.notifications.relayout()
    assert not banners(window) and set(window.store.all_tabs()) == tabs  # (none of it in the main window)

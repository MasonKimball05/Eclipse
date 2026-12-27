"""Renaming a tab by double-clicking it, in a Space and in a Constellation, in both sidebars."""
import sys

import pytest
from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, Qt
from PyQt6.QtGui import QKeyEvent, QMouseEvent, QWindow
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMenu

from browser.models import PINNED, TODAY
from browser.tab_titles import shown_title
from live_helpers import open_page, pause, wait_until
from test_constellation_live import feature  # noqa: F401
from test_constellation_rooms import native, native_shot  # noqa: F401


def row_of(window, tab):
    from browser.sidebar_rows import TabRow
    found = lambda: [r for r in window.sidebar.findChildren(TabRow) if r.tab is tab and r.isVisible()]  # noqa: E731
    assert wait_until(found, 3)
    return found()[0]


def double_click(row, at=None):
    at = QPointF(at if at is not None else row.parts["title"].center())
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseButtonRelease):
        down = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease else Qt.MouseButton.LeftButton
        to = QApplication.activePopupWidget() or row  # (the last let-go is the new box's)
        QApplication.sendEvent(to, QMouseEvent(kind, QPointF(to.mapFromGlobal(row.mapToGlobal(at))), row.mapToGlobal(at), Qt.MouseButton.LeftButton, down,
                                                Qt.KeyboardModifier.NoModifier))


def box(window):
    found = QApplication.activePopupWidget()
    assert found is not None and found is window.name_box
    return found


def press(widget, key):
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))


@pytest.fixture(autouse=True)
def no_box_left(window):
    yield
    if (left := QApplication.activePopupWidget()) is not None:
        left.close()
    pause(0.05)


def test_double_click_to_rename(window, site):
    open_page(window, site + "/index.html")
    tab = window.current_tab
    own = shown_title(tab, window.store.settings)
    row = row_of(window, tab)
    double_click(row)
    name = box(window)
    assert name.text() == own and name.selectedText() == own
    # Right over the name in its row
    title = row.parts["title"].translated(row.mapToGlobal(row.rect().topLeft()))
    assert abs(name.geometry().center().y() - title.center().y()) <= 2 and abs(name.x() - title.x()) <= 8
    QTest.keyClicks(name, "My  page")
    press(name, Qt.Key.Key_Return)
    assert tab.custom_title == "My page" and wait_until(lambda: row_of(window, tab)._title == "My page", 2)
    # Esc: as it was
    double_click(row_of(window, tab))
    QTest.keyClicks(box(window), "Not this")
    press(box(window), Qt.Key.Key_Escape)
    assert tab.custom_title == "My page"
    # A click elsewhere keeps it
    double_click(row_of(window, tab))
    box(window).setText("Another")
    box(window).close()
    assert tab.custom_title == "Another"
    # Nothing: the page's own again
    double_click(row_of(window, tab))
    box(window).clear()
    press(box(window), Qt.Key.Key_Return)
    assert tab.custom_title is None and shown_title(tab, window.store.settings) == own
    # Left as it was: not a name you gave
    double_click(row_of(window, tab))
    press(box(window), Qt.Key.Key_Return)
    assert tab.custom_title is None


def test_a_name_stays_wherever_the_tab_goes(window, site):
    open_page(window, site + "/index.html")
    tab = window.current_tab
    window.name_tab(tab, "Mine")
    for kind in (PINNED, TODAY):
        window.move_tab(tab, kind, 0)
        assert tab.custom_title == "Mine"
    window.store.move_tab(tab, TODAY, 0)
    assert tab.custom_title == "Mine"
    open_page(window, site + "/article.html")
    assert tab.label == "Mine"
    menu = QMenu()
    acts = []
    window._act, real = lambda m, icon, text, *rest: (acts.append(text), real(m, icon, text, *rest))[1], window._act
    exec_, QMenu.exec = QMenu.exec, lambda *a: None
    try:
        window.show_tab_menu(tab, window.mapToGlobal(window.rect().center()))
    finally:
        window._act = real
        QMenu.exec = exec_
        menu.deleteLater()
    assert "Rename…" in acts


def test_in_a_constellation(window, site, feature):  # noqa: F811
    one = feature.store.new("Biology paper")
    feature.enter(one["id"])
    window.open_url(site + "/index.html")
    tab = window.current_tab
    assert window.store.locate(tab)[1] is window.store.room(one["id"])
    double_click(row_of(window, tab))
    QTest.keyClicks(box(window), "Main source")
    press(box(window), Qt.Key.Key_Return)
    assert tab.custom_title == "Main source" and one["name"] == "Biology paper"
    feature.leave()
    feature.enter(one["id"])
    assert window.current_tab is tab and tab.label == "Main source"


def test_two_clicks_on_its_button_dont_rename(window, site):
    open_page(window, site + "/index.html")
    tab = window.current_tab
    window.move_tab(tab, PINNED, 0)
    tab.home_url = "https://a.example/"  # (away from its pinned page: its icon goes back there)
    row, went = row_of(window, tab), []
    row.refresh()
    assert row.shows_away
    window.go_home, home = lambda _tab: went.append(1), window.go_home
    try:
        double_click(row, row.parts["icon"].center())
    finally:
        window.go_home = home
    assert QApplication.activePopupWidget() is None


def test_the_native_sidebars_too(window, site, native):  # noqa: F811
    open_page(window, site + "/index.html")
    first = window.current_tab
    window.open_url(site + "/article.html")
    second = window.current_tab
    where = {"x": 8, "y": 90, "width": 220, "height": 34, "depth": 0}
    # Two clicks on two tabs are two clicks; two on one rename it
    native._act("activate", {"id": first.id, "clicks": 1, **where})
    native._act("activate", {"id": second.id, "clicks": 2, **where})
    assert QApplication.activePopupWidget() is None and window.current_tab is second
    native._act("activate", {"id": second.id, "clicks": 1, **where})
    native._act("activate", {"id": second.id, "clicks": 2, **where})
    name = box(window)
    assert native.container.mapFromGlobal(name.geometry().center()).y() == pytest.approx(107, abs=2)
    QTest.keyClicks(name, "Second")
    press(name, Qt.Key.Key_Return)
    assert second.custom_title == "Second"
    assert wait_until(lambda: "Second" in str(native.page.state()), 3)
    native_shot(native, "renamed_native")


class _HeldOpen(QObject):
    """Qt closes every popup when another app comes to the front, or is clicked in while Eclipse isn't in front: rightly,
    but your own work, or another test's window starting, can shut the name box here while it's being typed in. Neither
    comes as a click, so the close itself is what's stopped."""
    holding, stopped = True, 0

    def eventFilter(self, obj, event):
        if self.holding and event.type() == QEvent.Type.Close and isinstance(obj, QWindow) and obj.type() == Qt.WindowType.Popup:
            self.stopped += 1
            event.ignore()
            return True
        return False


@pytest.fixture
def held_open():
    holder = _HeldOpen()
    QApplication.instance().installEventFilter(holder)
    yield holder
    QApplication.instance().removeEventFilter(holder)


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS says which app came forward")
def test_another_app_coming_forward_closes_the_box_unless_its_held(window, site, held_open):  # noqa: F811
    import ctypes
    from PyQt6.QtCore import QRect
    from browser import macos
    from browser.tab_rename import rename_at
    send = macos._send
    open_page(window, site + "/index.html")
    rename_at(window, window.current_tab, QRect(window.x() + 20, window.y() + 200, 220, 30))
    pause(0.1)

    def another_app():  # (macOS's own word for it, said only inside this process)
        name = send(macos._objc.objc_getClass(b"NSString"), "stringWithUTF8String:", b"NSWorkspaceDidActivateApplicationNotification",
                    argtypes=(ctypes.c_char_p,))
        center = send(send(macos._objc.objc_getClass(b"NSWorkspace"), "sharedWorkspace"), "notificationCenter")
        send(center, "postNotificationName:object:", name, None, restype=None, argtypes=(ctypes.c_void_p, ctypes.c_void_p))
        pause(0.1)
    before = held_open.stopped
    another_app()
    assert QApplication.activePopupWidget() is window.name_box and held_open.stopped > before
    held_open.holding = False
    window.name_box.close()
    rename_at(window, window.current_tab, QRect(window.x() + 20, window.y() + 200, 220, 30))  # (Qt listens once a popup)
    pause(0.1)
    assert QApplication.activePopupWidget() is window.name_box
    another_app()
    assert QApplication.activePopupWidget() is None


def test_two_real_clicks_on_a_native_row(window, site, native, held_open):  # noqa: F811
    """Mouse events put in the app's own queue for the test's window (your pointer isn't in it): macOS's count of the
    clicks is what tells two from one."""
    import ctypes
    import time

    from browser import macos
    open_page(window, site + "/index.html")
    tab = window.current_tab
    places, others = [], []
    native.page.action.connect(lambda name, event: places.append(event) if name == "activate" else others.append(name))
    pause(0.5)
    kind, send = macos._objc.objc_getClass(b"NSEvent"), macos._send
    app = send(macos._objc.objc_getClass(b"NSApplication"), "sharedApplication")
    view = ctypes.c_void_p(int(window.winId()))
    number = send(send(view, "window"), "windowNumber", restype=ctypes.c_long)

    def click(x, y, count):
        for which in (1, 2):  # (down, up)
            event = send(kind, "mouseEventWithType:location:modifierFlags:timestamp:windowNumber:"
                         "context:eventNumber:clickCount:pressure:", which, macos._NSPoint(x, y), 0, time.monotonic(), number, None, 0,
                         count, 1.0, argtypes=(ctypes.c_ulong, macos._NSPoint, ctypes.c_ulong, ctypes.c_double, ctypes.c_long,
                                               ctypes.c_void_p, ctypes.c_long, ctypes.c_long, ctypes.c_float))
            send(app, "postEvent:atStart:", event, False, restype=None, argtypes=(ctypes.c_void_p, ctypes.c_bool))
            pause(0.03)
    # Down the sidebar till a row's clicked (where they are is the native side's to say)
    left = native.container.mapTo(window, native.container.rect().topLeft())
    for y in reversed(range(20, 200, 8)):  # (up from the empty part, to the row under New Tab)
        click(left.x() + 100, window.height() - (left.y() + y), 1)
        if places:
            break
    assert not {"new_tab", "clear", "space_title"} & set(others), others
    assert places and places[-1]["clicks"] == 1 and QApplication.activePopupWidget() is None
    row = places[-1]
    assert row["width"] > 150 and row["y"] <= y <= row["y"] + row["height"]
    pause(0.6)
    inside = ctypes.c_void_p(int(native._window.winId()))
    send(send(view, "window"), "makeFirstResponder:", inside, restype=ctypes.c_bool, argtypes=(ctypes.c_void_p,))
    made = getattr(window, "name_box", None)
    click(left.x() + 100, window.height() - (left.y() + y), 1)
    click(left.x() + 100, window.height() - (left.y() + y), 2)
    shown = wait_until(lambda: QApplication.activePopupWidget() is not None, 2)
    assert shown, ([(p["clicks"], p["id"]) for p in places], "never made" if made is getattr(window, "name_box", None) else
                   "made, and closed again", QApplication.applicationState())
    assert box(window).tab is tab and [p["clicks"] for p in places[-2:]] == [1, 2]
    # Over the row's name, as the row itself says where it is
    assert abs(box(window).mapToGlobal(box(window).rect().center()).y() - native.container.mapToGlobal(QPoint(0, 0)).y()
               - row["y"] - row["height"] / 2) <= 2
    # And what's typed gets to it, from macOS's own key events, whatever had the keyboard
    name = box(window)
    under = send(view, "window")  # (a popup's never given any: they go to the window under it)
    text = lambda s: send(macos._objc.objc_getClass(b"NSString"), "stringWithUTF8String:", s, argtypes=(ctypes.c_char_p,))  # noqa: E731
    for letter, code in ((b"h", 4), (b"i", 34)):
        key = send(kind, "keyEventWithType:location:modifierFlags:timestamp:windowNumber:context:characters:"
                   "charactersIgnoringModifiers:isARepeat:keyCode:", 10, macos._NSPoint(0, 0), 0, time.monotonic(),
                   send(under, "windowNumber", restype=ctypes.c_long), None, text(letter), text(letter), False, code,
                   argtypes=(ctypes.c_ulong, macos._NSPoint, ctypes.c_ulong, ctypes.c_double, ctypes.c_long, ctypes.c_void_p,
                             ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool, ctypes.c_ushort))
        send(under, "sendEvent:", key, restype=None, argtypes=(ctypes.c_void_p,))
    pause(0.1)
    assert name.text() == "hi"
    print("held open against", held_open.stopped, "closes from outside")
    held_open.holding = False
    press(box(window), Qt.Key.Key_Escape)

# The window's own top on Linux (linux_frame.py): its buttons, its menus behind one, its edges, and moving it.

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from browser import linux_frame
from live_helpers import pause, wait_until

pytestmark = pytest.mark.skipif(not linux_frame.HERE, reason="Linux's")


class Desk:
    """What the desktop is asked to do."""

    def __init__(self):
        self.asked = []

    def startSystemMove(self):
        self.asked.append("move")

    def startSystemResize(self, edges):
        self.asked.append(edges)


@pytest.fixture
def desk(window, monkeypatch):
    desk = Desk()
    monkeypatch.setattr(window, "windowHandle", lambda: desk)
    return desk


def send(widget, kind, at, buttons=Qt.MouseButton.LeftButton):
    at = QPointF(at)
    button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
    QApplication.sendEvent(widget, QMouseEvent(kind, at, QPointF(widget.mapToGlobal(at)), button, buttons,
                                               Qt.KeyboardModifier.NoModifier))


def test_no_title_bar_and_no_row_of_menus(window):
    assert window.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert window.menuBar().height() == 0 and window.menuBar().isVisible()  # (hidden, its shortcuts would stop)
    assert window.centralWidget().y() == 0
    lights = linux_frame.frames(window)
    assert len(lights) == 3 and window.traffic_lights.overlay.isVisible()
    row = window.sidebar.toggle_btn if window.sidebar.toggle_btn.isVisible() else window.feature("space_name").in_sidebar
    assert row.mapTo(window, QPoint(0, 0)).x() >= lights[-1][0] + lights[-1][2]  # (nothing's under them)


def test_the_menus_are_behind_a_button(window):
    menu = linux_frame.open_menus(window, window.sidebar.menu_btn)
    names = [action.text().replace("&", "") for action in menu.actions()]
    assert {"File", "Edit", "View", "History", "Help"} <= set(names)
    assert all(action.menu().actions() for action in menu.actions())
    for one in (menu, *(a.menu() for a in menu.actions())):  # (a square one had white corners behind its round edge)
        assert one.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    menu.close()
    pause(0.1)
    assert [a.text() for a in window.menuBar().actions()][:2] == names[:2]  # (they're still the menu bar's)


def test_dragged_by_its_background_it_moves(window, desk):
    send(window, QEvent.Type.MouseButtonPress, QPoint(100, 500))
    send(window, QEvent.Type.MouseMove, QPoint(101, 501))
    assert desk.asked == []  # (not from the press: a double-click would never come)
    send(window, QEvent.Type.MouseMove, QPoint(110, 510))
    send(window, QEvent.Type.MouseMove, QPoint(130, 530))
    assert desk.asked == ["move"]


def test_its_edges_resize_it(window, desk):
    left, top, right, bottom = window._edges
    w, h, side = window.width(), window.height(), Qt.Edge
    assert all(edge.isVisible() for edge in window._edges)
    for edge, at in ((left, (2, h // 2)), (right, (2, h // 2)), (right, (2, h - 3)), (top, (3, 2)), (bottom, (w // 2, 2))):
        send(edge, QEvent.Type.MouseButtonPress, QPoint(*at))
    assert desk.asked == [side.LeftEdge, side.RightEdge, side.RightEdge | side.BottomEdge,
                          side.TopEdge | side.LeftEdge, side.BottomEdge]


def test_its_buttons(window, monkeypatch):
    asked = []
    for name in ("close", "showMinimized", "showMaximized"):
        monkeypatch.setattr(window, name, lambda name=name: asked.append(name))
    lights = window.traffic_lights.overlay
    for i in range(3):
        QTest.mouseClick(lights, Qt.MouseButton.LeftButton, pos=QPoint(6 + 20 * i, 6))
    assert asked == ["close", "showMinimized", "showMaximized"]


def test_little_and_private_windows_have_them_too(window):
    window.new_little_window("about:blank")
    assert wait_until(lambda: window._extra_windows, 5)
    little = window._extra_windows[-1]
    pause(0.3)
    assert little._own_lights.isVisible() and little.windowFlags() & Qt.WindowType.FramelessWindowHint
    little.close()


def test_dragged_out_of_maximized_it_has_its_edges_back(window):
    """Its size changes before it says it isn't maximized."""
    window.showMaximized()
    assert wait_until(lambda: window.isMaximized() and not any(e.isVisible() for e in window._edges), 5)
    window.showNormal()
    assert wait_until(lambda: not window.isMaximized() and all(e.isVisible() for e in window._edges), 5)


def test_a_little_window_is_dragged_by_its_address_too(window, monkeypatch):
    window.new_little_window("data:text/html,hello")
    assert wait_until(lambda: window._extra_windows, 5)
    little, desk, edited = window._extra_windows[-1], Desk(), []
    pause(0.3)
    monkeypatch.setattr(little, "windowHandle", lambda: desk)
    little.pill.clicked.disconnect()
    little.pill.clicked.connect(lambda: edited.append(1))
    at = QPoint(30, 10)
    for kind, by in ((QEvent.Type.MouseButtonPress, 0), (QEvent.Type.MouseMove, 20), (QEvent.Type.MouseMove, 25),
                     (QEvent.Type.MouseButtonRelease, 25)):
        send(little.pill, kind, at + QPoint(by, 0))
    assert desk.asked == ["move"] and not edited
    send(little.pill, QEvent.Type.MouseButtonPress, at)
    send(little.pill, QEvent.Type.MouseButtonRelease, at)
    assert edited == [1]  # (clicked, it's still for editing the address)
    little.close()


def test_f10_opens_the_menus(window, monkeypatch):
    opened = []
    monkeypatch.setattr(linux_frame, "open_menus", lambda *given: opened.append(given))
    QTest.keyClick(window, Qt.Key.Key_F10)
    assert opened == [(window, window.sidebar.menu_btn)]


def test_a_moon_has_round_corners_at_any_size(window):
    moons = window.feature("moons").moons
    moons.make_native("clock", {"zone": "Asia/Tokyo"})
    moon = next(w for w in QApplication.topLevelWidgets() if type(w).__name__ == "MoonWindow" and w.isVisible())
    try:
        for size in ((moon.width(), moon.height()), (330, 140)):
            moon.resize(*size)
            pause(0.1)
            shape = moon.mask()
            w, h = moon.width(), moon.height()
            assert not any(shape.contains(QPoint(x, y)) for x in (0, w - 1) for y in (0, h - 1))
            assert shape.contains(QPoint(w // 2, 0)) and shape.contains(QPoint(0, h // 2))
            assert moon._rim.size() == moon.size()
    finally:
        moons.take_away(moon.moon["id"])

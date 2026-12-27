# linux_frame.py away from a real desktop: which edge is which, and that a window that isn't Linux's is left alone.

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtWidgets import QWidget

from browser import linux_frame


def test_corners_are_both_sides(qapp):
    window = QWidget()
    window.resize(400, 300)
    side = Qt.Edge
    right, top = linux_frame.Edge(window, side.RightEdge), linux_frame.Edge(window, side.TopEdge)
    right.setGeometry(395, 0, 5, 300)
    top.setGeometry(0, 0, 400, 5)
    assert right.edges(QPointF(2, 150)) == side.RightEdge
    assert right.edges(QPointF(2, 5)) == side.RightEdge | side.TopEdge == top.edges(QPointF(395, 2))
    assert top.edges(QPointF(5, 2)) == side.TopEdge | side.LeftEdge
    cursor = Qt.CursorShape
    assert right.cursor_for(side.RightEdge | side.TopEdge) == cursor.SizeBDiagCursor
    assert right.cursor_for(side.RightEdge | side.BottomEdge) == cursor.SizeFDiagCursor
    assert right.cursor_for(side.RightEdge) == cursor.SizeHorCursor and top.cursor_for(side.TopEdge) == cursor.SizeVerCursor


def test_a_window_with_the_systems_own_frame_is_left_alone(qapp, monkeypatch):
    monkeypatch.setattr(linux_frame, "HERE", False)
    window = QWidget()
    flags = window.windowFlags()
    linux_frame.dress(window, lights=True)
    linux_frame.lay_out(window)
    assert window.windowFlags() == flags and not window.findChildren(QWidget)
    assert linux_frame.frames(window) == [] and linux_frame.lights(window) is None and not linux_frame.rounded(window)
    assert linux_frame.shift(window, 1, 1) is False

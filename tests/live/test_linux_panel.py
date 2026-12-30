# The top Eclipse gives its other windows on Linux (linux_panel.py): Settings, the Library, forms and questions.

import gc
import time

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication, QDialog, QLabel, QVBoxLayout

from browser import linux_box, linux_frame, linux_panel
from live_helpers import pause, wait_until

pytestmark = pytest.mark.skipif(not linux_frame.HERE, reason="Linux's")


def send(widget, kind, at, buttons=Qt.MouseButton.LeftButton):
    button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
    QApplication.sendEvent(widget, QMouseEvent(kind, QPointF(at), QPointF(widget.mapToGlobal(at)), button, buttons,
                                               Qt.KeyboardModifier.NoModifier))


@pytest.fixture
def settings(window):
    window.open_settings("general")
    settings = window._settings
    assert wait_until(lambda: settings.windowOpacity() == 1.0, 5)
    yield settings
    settings.showNormal()
    settings.close()


def test_its_the_size_it_was_made_to_be_with_the_top_added(settings):
    assert settings.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert (settings.width(), settings.height()) == (860, 640 + linux_panel.HEIGHT)
    side = settings.nav.parentWidget()
    assert side.mapTo(settings, QPoint(0, 0)).y() == linux_panel.HEIGHT  # (all it holds is below it)
    settings.close()
    settings.open("general")
    assert settings.height() == 640 + linux_panel.HEIGHT  # (once, not each time it opens)


def test_its_corners_are_round_until_it_fills_the_screen(settings):
    def corner():
        return settings.grab().toImage().pixelColor(0, 0).alpha()
    assert corner() == 0 and settings._ring.isVisible()
    settings.showMaximized()
    assert wait_until(lambda: not settings._ring.isVisible() and settings.width() > 1000, 3)
    assert corner() == 255 and not any(edge.isVisible() for edge in settings._edges)
    settings.showNormal()
    assert wait_until(settings._ring.isVisible, 3)


def test_its_moved_by_its_top_only_and_closed_by_its_button(settings, monkeypatch):
    moved = []

    class Desk:
        def startSystemMove(self):
            moved.append(True)
    top = settings._top
    monkeypatch.setattr(settings, "windowHandle", lambda: Desk())
    for start in (QPoint(400, 300), QPoint(400, 15)):
        send(top, QEvent.Type.MouseButtonPress, start)
        send(top, QEvent.Type.MouseMove, start + QPoint(20, 0))
        send(top, QEvent.Type.MouseButtonRelease, start, Qt.MouseButton.NoButton)
    assert moved == [True]
    monkeypatch.undo()
    lights = settings._own_lights
    at = lights.centers[0].toPoint()
    assert lights.isVisible() and lights.y() + lights.height() < linux_panel.HEIGHT
    send(lights, QEvent.Type.MouseButtonPress, at)
    send(lights, QEvent.Type.MouseButtonRelease, at, Qt.MouseButton.NoButton)
    assert not settings.isVisible()


def test_a_form_has_a_title_and_no_buttons_of_the_windows(window):
    dressed = linux_box.Dressed(window)
    QApplication.instance().installEventFilter(dressed)
    try:
        form = QDialog(window)
        form.setWindowTitle("New Thing")
        QVBoxLayout(form).addWidget(QLabel("What's it called?"))
        form.resize(300, 120)
        form.show()
        assert wait_until(form.isVisible, 2)
        assert form._own_lights is None and form._top.isVisible() and form.height() == 120 + linux_panel.HEIGHT
        form.close()
    finally:
        QApplication.instance().removeEventFilter(dressed)


def test_one_destroyed_while_its_showing_takes_nothing_down_with_it(window):
    from browser.privacy_report import ReportWindow
    made = window.feature("privacy_report")
    made.show()
    pause(0.4)
    reports = [w for w in QApplication.topLevelWidgets() if isinstance(w, ReportWindow) and w.isVisible()]
    assert reports
    from PyQt6 import sip
    one = QDialog()
    one.setWindowTitle("Going")
    linux_panel.dress(one)
    one.show()
    pause(0.2)
    sip.delete(one)
    for report in reports:
        report.close()
    gc.collect()
    pause(0.2)


def test_the_top_costs_next_to_nothing(window):
    from browser.settings import SettingsWindow
    took = []
    real = linux_panel.dress

    def timed(one):
        start = time.monotonic()
        real(one)
        took.append(time.monotonic() - start)
    linux_panel.dress = timed
    try:
        SettingsWindow(window).deleteLater()
    finally:
        linux_panel.dress = real
    assert took and took[0] < 0.1


def test_a_question_qt_makes_itself_has_its_top_too(window):
    # Focus, Watch for Changes: made in C++, their top was gone at once, and words and buttons floated over the page
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QInputDialog
    seen = []
    dressed = linux_box.Dressed(window)
    QApplication.instance().installEventFilter(dressed)

    def look():
        gc.collect()
        box = QApplication.activeModalWidget()
        shown = box.grab().toImage()
        seen.append((box._top.size() == box.size(), shown.pixelColor(box.width() // 2, box.height() - 4).alpha()))
        box.reject()
    try:
        QTimer.singleShot(600, look)
        QInputDialog.getItem(window, "Focus", "Focus for:", ["25 minutes", "50 minutes"], 1, False)
    finally:
        QApplication.instance().removeEventFilter(dressed)
    assert seen == [(True, 255)]


def test_the_sandbox_question_has_its_top_too(window):
    """The first thing a new copy can say. Titled as it was made, its top was given to a stand-in for it, gone at the next
    collection: from then on every drawing of it failed."""
    from PyQt6.QtCore import QTimer
    from browser import linux_system
    seen = []
    dressed = linux_box.Dressed(window)
    QApplication.instance().installEventFilter(dressed)

    def look():
        gc.collect()
        box = QApplication.activeModalWidget()
        seen.append(getattr(box, "_top", None) is not None and box._top.size() == box.size())
        box.done(0)
    try:
        QTimer.singleShot(600, look)
        linux_system.explain()
    finally:
        QApplication.instance().removeEventFilter(dressed)
    assert seen == [True]

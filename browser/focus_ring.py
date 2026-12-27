# A ring round what the keyboard is on, in every window of Eclipse's drawn by Qt: buttons, menus, switches, sliders and
# lists had nothing to say Tab had reached them. As browsers do it for pages, only the keyboard brings it: a click, or a
# form opening with its first button ready, doesn't.
#
# One for the whole app, put beside whatever has the focus (so it scrolls, and is cut off, as that is). Boxes you type in
# have a colored edge of their own (theme.py), and what draws its own focus says so with the property "own_focus".

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractScrollArea, QAbstractSpinBox, QComboBox, QLineEdit,
                             QScrollArea, QSlider, QSplitter, QStackedWidget, QTimeEdit, QWidget)

KEYS = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
BACK = (Qt.FocusReason.ActiveWindowFocusReason, Qt.FocusReason.PopupFocusReason)  # (to where it was, after a menu)
OUT = 3  # how far past the control's edges


def wants(widget) -> bool:
    if widget.property("own_focus") or isinstance(widget, (QLineEdit, QTimeEdit)) or widget.isWindow():
        return False
    if isinstance(widget.parentWidget(), (QSplitter, QStackedWidget)):
        return False  # (all of a page; and what's put in a splitter becomes one of its panes)
    if isinstance(widget, (QAbstractButton, QAbstractItemView, QComboBox, QSlider, QAbstractSpinBox)):
        return True
    # (a page of text, an easel, a web page: all of it is what has the keys. The rest are controls of Eclipse's own: a
    # favorite, the address)
    return not isinstance(widget, QAbstractScrollArea) and type(widget).__module__.startswith("browser.") \
        and not widget.inherits("QWebEngineView")


class FocusRing(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.on, self.ring, self.was = None, None, None

    def focused(self, widget, reason):
        """The focus came to `widget` (from the app's one filter: theme.DropdownLists)."""
        if not isinstance(widget, QWidget):
            return
        again = reason in BACK and self.was is not None and self.was is widget
        if (reason in KEYS or again) and wants(widget):
            self._show(widget)
        elif reason not in BACK:
            self.was = None

    def _show(self, widget):
        self.clear()
        self.on = self.was = widget
        widget.installEventFilter(self)
        self.ring = _Ring(widget)
        self.place()
        self.ring.show()
        up = widget.parentWidget()
        while up is not None and not up.isWindow():
            if isinstance(up, QScrollArea):  # (Qt scrolls to it only from another in the same one, not from outside)
                up.ensureWidgetVisible(widget, 24, 24)
            up = up.parentWidget()

    def clear(self):
        if self.on is not None and not sip.isdeleted(self.on):
            self.on.removeEventFilter(self)
        if self.ring is not None and not sip.isdeleted(self.ring):
            self.ring.hide()
            self.ring.deleteLater()
        self.on = self.ring = None

    def place(self):
        if self.ring is None or sip.isdeleted(self.ring) or self.on is None or sip.isdeleted(self.on):
            return
        if self.ring.parentWidget() is not self.on.parentWidget():
            self.ring.setParent(self.on.parentWidget())
            self.ring.show()
        self.ring.setGeometry(self.on.geometry().adjusted(-OUT, -OUT, OUT, OUT).intersected(self.on.parentWidget().rect()))
        self.ring.raise_()

    def eventFilter(self, widget, event):
        kind = event.type()
        if widget is self.on:
            if kind in (QEvent.Type.FocusOut, QEvent.Type.Hide, QEvent.Type.MouseButtonPress):
                self.clear()
            elif kind in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.ParentChange, QEvent.Type.ZOrderChange):
                self.place()
        return False


class _Ring(QWidget):
    def __init__(self, widget):
        super().__init__(widget.parentWidget())
        self.setObjectName("FocusRing")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        from .linux_box import _theme
        theme = _theme(widget)
        side = widget
        while side is not None and side.objectName() != "Sidebar":
            side = side.parentWidget()
        # (on the sidebar, which is the Space's color, a ring of that color couldn't be seen)
        self.color = QColor(theme.text if side is not None else theme.accent_text)
        self.behind = QColor(theme.accent if side is not None else theme.panel)
        self.behind.setAlphaF(0.7)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(Qt.BrushStyle.NoBrush)
        round_ = min(9, self.height() / 2)
        p.setPen(QPen(self.behind, 1))  # (between it and a button that's the same color)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(2.5, 2.5, -2.5, -2.5), round_ - 2, round_ - 2)
        p.setPen(QPen(self.color, 2))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), round_, round_)

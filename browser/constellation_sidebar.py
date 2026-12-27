# Constellations in the Qt sidebar (sidebar_native.py draws the same with SwiftUI): a Space's, each a row under its name with
# its own star sign; and inside one, the way back out and what it's called, in place of the Space's name.

import qtawesome as qta
from PyQt6.QtCore import QEasingCurve, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from . import motion, star_signs
from .models import PINNED, TODAY, Room
from .sidebar_common import TAB_MIME, row_font_size, row_height, row_icon_size
from .sidebar_rows import dragged_tabs
from .shortcuts import with_yours
from .theme import hover_color, ink, rgba

ICON = "ph.star-four"  # (as constellations.py's)
CARD_SIGN = 46  # (how big the sign is inside)
TRACE_MS, FADE_MS = 1100, 260  # (pointed at: the line drawn through its stars, and that going again)


class Sign(QWidget):
    """A star sign, at the size it's given. Pointed at, a line's drawn through its stars; `pointed` says so, with which
    constellation it really is (its tooltip says too). Clicks are for what it's in."""
    pointed = pyqtSignal(str)  # (its name; "" once it isn't)

    def __init__(self, key, color, size, star=1.0, parent=None):
        super().__init__(parent)
        self.key, self.color, self.star = key, QColor(color), star
        self.setFixedSize(size, size)
        self.name = star_signs.SIGNS[key][0]
        self.setAccessibleName(self.name)
        self.setToolTip(self.name)
        self.trace = self.shine = 0.0

    def _set(self, trace, shine):
        self.trace, self.shine = trace, shine
        self.update()

    def enterEvent(self, _event):
        motion.animate(self, 0, 1, lambda v: self._set(v, 1.0), TRACE_MS, easing=QEasingCurve.Type.InOutSine)
        self.pointed.emit(self.name)

    def leaveEvent(self, _event):
        motion.animate(self, 1, 0, lambda v: self._set(self.trace, v), FADE_MS)
        self.pointed.emit("")

    def paintEvent(self, _event):
        p = QPainter(self)
        star_signs.paint(p, QRectF(self.rect()), self.key, self.color, self.star, self.trace, self.shine)
        p.end()


OFFERS = {"add": "ph.plus-circle", "quote": "ph.quotes", "show": "ph.check-circle"}


class _Row(QFrame):
    """Something in the sidebar to click, lit while it's pointed at."""

    def __init__(self, theme, action, menu=None, name="", tip=""):
        super().__init__()
        self.action, self.on_menu, self.theme, self.lit = action, menu, theme, False
        self.asks = False  # (drawn as a button, not a row)
        self.on_drop, self.over = None, False  # (what a tab dropped on it does, and whether one's held over it)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAccessibleName(name)
        self.setToolTip(tip)

    def take(self, browser, drop):
        """Tabs can be dropped on it: drop(tabs)."""
        self.browser, self.on_drop = browser, drop
        self.setAcceptDrops(True)

    def _tabs(self, event) -> list:
        """The tabs being dragged (not Favorites, which are in every Space; nor a folder)."""
        if self.on_drop is None or not event.mimeData().hasFormat(TAB_MIME):
            return []
        store = self.browser.store
        tabs = dragged_tabs(self.browser, event) or [store.find_tab(bytes(event.mimeData().data(TAB_MIME)).decode())]
        return [t for t in tabs if t is not None and (store.locate(t) or (None,))[0] in (TODAY, PINNED)]

    def _hold(self, over):
        self.over = over
        self.update()

    def dragEnterEvent(self, event):
        self._hold(bool(self._tabs(event)))
        event.acceptProposedAction() if self.over else event.ignore()

    def dragMoveEvent(self, event):
        event.acceptProposedAction() if self.over else event.ignore()

    def dragLeaveEvent(self, _event):
        self._hold(False)

    def dropEvent(self, event):
        self._hold(False)
        if tabs := self._tabs(event):
            event.acceptProposedAction()
            QTimer.singleShot(0, lambda drop=self.on_drop: drop(tabs))  # (once the drag's over: it changes the list it came from)
        else:
            event.ignore()

    def paintEvent(self, _event):
        if not (self.lit or self.over or self.asks or self.underMouse()):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.over:
            line = QColor(self.theme.text)
            line.setAlphaF(0.7)
            p.setPen(QPen(line, 1.5))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 2.25, -1, -2.25), 9, 9)
            p.end()
            return
        color = QColor("white") if self.lit else hover_color(self.theme)
        if self.lit:
            color.setAlphaF(0.14 if self.theme.dark else 0.82)
        elif self.asks:  # (a button, to be seen as one)
            color = QColor(self.theme.text)
            color.setAlphaF(0.2 if self.underMouse() else 0.12)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0, 1.5, 0, -1.5), 9, 9)
        p.end()

    def mousePressEvent(self, event):
        event.accept()  # (or it's the window's, to drag it by)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.action()

    def contextMenuEvent(self, event):
        if self.on_menu is not None:
            self.on_menu(event.globalPos())


def _label(text, color, size, weight=500) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setStyleSheet(f"color: {rgba(color)}; font-size: {size}px; font-weight: {weight}; background: transparent;")
    label.setMinimumWidth(10)  # (a long name's cut off, never the sidebar made wider)
    return label


class ConstellationPart(QWidget):
    """The Space's Constellations; or, inside one, its card."""

    def __init__(self, browser):
        super().__init__()
        self.browser = browser
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(2)
        self._built = None
        self.rows, self.card, self.back, self.new, self.offer = [], None, None, None, None
        self.hide()

    def update_for(self, space):
        feature = self.browser.feature("constellations")
        inside = isinstance(space, Room)
        compact = self.browser.sidebar.compact
        shown = [feature.sign_of(room) for room in ([space] if inside else feature.rooms_in(space))] if feature else []
        button = feature is not None and not inside and feature.has_button()
        theme = self.browser.theme
        offer = feature.offer() if feature is not None and inside else {}
        built = (inside, compact, shown, tuple(offer.items()), button, space.home.name if inside else "", theme.text.name(), theme.accent_text.name(), row_height())
        if built != self._built:
            self._built = built
            while self.box.count():
                widget = self.box.takeAt(0).widget()
                widget.hide()
                widget.deleteLater()
            self.rows, self.card, self.back, self.new, self.offer = [], None, None, None, None
            if inside and shown:
                self._fill_inside(space, shown[0], feature, compact)
                if offer:
                    self.offer = self._offer_row(offer, feature, compact)
                    self.box.addWidget(self.offer)
            else:
                for one in shown:
                    self.rows.append(self._row(one, feature, compact))
                    self.box.addWidget(self.rows[-1])
                if button:
                    self.new = self._new_row(feature, compact)
                    self.box.addWidget(self.new)
            self.setVisible(bool(shown) or button)
        self.update_selection()

    def update_selection(self):
        if self.card is not None:
            current = self.browser.current_tab
            lit = current is not None and self.browser.store.is_front(current)
            if lit != self.card.lit:
                self.card.lit = lit
                self.card.update()

    def _row(self, one, feature, compact):
        theme = self.browser.theme
        row = _Row(theme, lambda: feature.enter(one["id"]), lambda pos: feature.sign_menu(one["id"], pos), one["name"],
                   f"{one['name']}\n{one['progress']}")
        row.take(self.browser, lambda tabs: feature.drop(tabs, one["id"]))
        row.setFixedHeight(row_height())
        line = QHBoxLayout(row)
        line.setContentsMargins(0 if compact else 6, 0, 0 if compact else 10, 0)
        line.setSpacing(6)
        sign = Sign(one["sign"], theme.text, 24, 1.35)
        line.addWidget(sign)
        if not compact:
            line.addWidget(_label(one["name"], theme.text, row_font_size(13)), 1)
            faint = QColor(theme.text)
            faint.setAlphaF(ink(faint, 0.55))
            count = _label(one["count"], faint, 11)
            count.setMinimumWidth(0)
            count.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)  # (the name gives way to it)
            line.addWidget(count)
            sign.pointed.connect(lambda name: count.setText(name or one["count"]))
        return row

    def _new_row(self, feature, compact):
        """New Constellation, as New Tab is under it."""
        theme = self.browser.theme
        row = _Row(theme, feature.new, feature.button_menu, "New Constellation", "New Constellation" if compact else
                   "A paper or a project kept whole: its sources, notes and tabs in a place of their own")
        row.setFixedHeight(row_height())
        line = QHBoxLayout(row)
        line.setContentsMargins(0 if compact else 10, 0, 0 if compact else 10, 0)
        line.setSpacing(9)
        faint, size, picture = QColor(theme.text), row_icon_size(), QLabel()
        faint.setAlphaF(ink(faint, 0.6))
        picture.setPixmap(qta.icon(ICON, color=faint).pixmap(size, size))
        picture.setFixedSize(size, size)
        line.addWidget(picture)
        if not compact:
            line.addWidget(_label("New Constellation", faint, row_font_size(13)), 1)
        return row

    def _offer_row(self, offer, feature, compact):
        """Add This Page, or Quote Selected Words: what the page on screen can give it (Constellations.offer)."""
        theme = self.browser.theme
        added = offer["does"] == "show"
        row = _Row(theme, feature.take_offer, None, offer["says"], offer["about"])
        row.asks = not added
        row.setFixedHeight(row_height())
        line = QHBoxLayout(row)
        line.setContentsMargins(0 if compact else 10, 0, 0 if compact else 10, 0)
        line.setSpacing(9)
        ink_of, size, picture = QColor(theme.text), row_icon_size(), QLabel()
        if added:
            ink_of.setAlphaF(ink(ink_of, 0.6))
        picture.setPixmap(qta.icon(OFFERS[offer["does"]], color=ink_of).pixmap(size, size))
        picture.setFixedSize(size, size)
        line.addWidget(picture)
        if not compact:
            line.addWidget(_label(offer["says"], ink_of, row_font_size(13), 500 if added else 600), 1)
        return row

    def _fill_inside(self, room, one, feature, compact):
        theme = self.browser.theme
        faint = QColor(theme.text)
        faint.setAlphaF(ink(faint, 0.65))
        self.back = _Row(theme, feature.leave, None, f"Back to {room.home.name}", with_yours(f"Back to {room.home.name}  ({feature.leave_keys()})"))
        self.back.take(self.browser, feature.drop)
        self.back.setFixedHeight(28)
        line = QHBoxLayout(self.back)
        line.setContentsMargins(0 if compact else 10, 0, 8, 0)
        line.addWidget(_label("‹" if compact else f"‹  {room.home.name}", faint, 12, 600), 1,
                       Qt.AlignmentFlag.AlignHCenter if compact else Qt.AlignmentFlag(0))
        self.box.addWidget(self.back)
        self.card = _Row(theme, lambda: feature.enter(one["id"]), lambda pos: feature.sign_menu(one["id"], pos), one["name"],
                         f"{one['name']}: its sources and citations")
        line = QHBoxLayout(self.card)
        line.setContentsMargins(0 if compact else 8, 8, 0 if compact else 8, 8)
        line.setSpacing(10)
        sign = Sign(one["sign"], theme.text, 30 if compact else CARD_SIGN)
        line.addWidget(sign)
        if not compact:
            words = QVBoxLayout()
            words.setSpacing(1)
            words.addStretch(1)
            words.addWidget(_label(one["name"], theme.text, 14, 650))
            short = _label(one["short"], faint, 11)
            words.addWidget(short)
            sign.pointed.connect(lambda name: short.setText(name or one["short"]))
            words.addStretch(1)
            line.addLayout(words, 1)
        self.box.addWidget(self.card)

# The address: the sidebar's search pill, which goes up into the top bar while that's on (top_bar.py).
#
# In the top bar it can be plain text, as Dia has it: just the site (and the page's title), with no box round it and
# no lock. Pointed at, it's a box again, with the whole address, the shield and Site Settings. What warns you stays either way:
# only the lock that says all's well is left out.

from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QFontMetrics, QIcon
from PyQt6.QtWidgets import QPushButton, QStyle, QStyleOptionButton, QStylePainter

from .sidebar_common import PILL_PADDING, _with_alpha, repolish

PLAIN_SETTING = "top_bar_plain"  # (on unless turned off: Settings → General → Top bar)
ICON_GAP = 6
DIM = 0.5  # what comes after the site


class AddressPill(QPushButton):
    def __init__(self, sidebar):
        super().__init__()
        self.sidebar = sidebar
        self.plain = self.pointed = False
        self.held = 0  # (how many menus of its buttons' are open: one can open as the last is still closing)
        self.site_ends = 0  # (what's after this much of the text is dimmer)
        self._icon, self._calm = QIcon(), False

    @property
    def resting(self) -> bool:
        return self.plain and not self.pointed

    def set_plain(self, on: bool):
        if on == self.plain:
            return
        self.plain = on
        self.pointed = self.underMouse() or self.held > 0
        repolish(self, plain=on)
        self._apply_icon()

    def setIcon(self, icon, calm=False):
        """calm: it says nothing's wrong (the lock), so plain text goes without it."""
        self._icon, self._calm = icon, calm
        self._apply_icon()

    def _apply_icon(self):
        super().setIcon(QIcon() if self.plain and self._calm else self._icon)

    def text_left(self) -> int:
        return PILL_PADDING + (0 if self.icon().isNull() else self.iconSize().width() + ICON_GAP)

    def set_shown(self, text: str, site_ends: int):
        self.site_ends = site_ends
        self.setText(text)
        self.update()

    def enterEvent(self, event):
        super().enterEvent(event)
        self._point(True)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._point(False)

    def hold(self, on: bool):
        """Kept as it is pointed at, its buttons showing, while one's menu is open: the pointer's gone to that."""
        self.held += 1 if on else -1
        self._point(self.underMouse())

    def _point(self, on: bool):
        self.pointed = on or self.held > 0
        if self.plain:
            self.sidebar.update_shield()
            self.sidebar.fit_pill()

    def paintEvent(self, event):
        if not self.plain:
            super().paintEvent(event)
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        text, option.text = option.text, ""
        # (a copy: option.icon is the option's own, emptied with it, and no icon was ever drawn, a warning's either)
        icon = QIcon(option.icon)
        option.icon = QIcon()
        if self.pointed:  # (the box goes with the text: both, or neither)
            option.state |= QStyle.StateFlag.State_MouseOver
        else:
            option.state &= ~QStyle.StateFlag.State_MouseOver
        p = QStylePainter(self)
        p.drawControl(QStyle.ControlElement.CE_PushButton, option)
        if not icon.isNull():
            size = self.iconSize()
            icon.paint(p, QRect(PILL_PADDING, (self.height() - size.height()) // 2, size.width(), size.height()))
        p.setFont(self.font())
        metrics, x = QFontMetrics(self.font()), self.text_left()
        color = self.sidebar.browser.theme.text
        ends = self.site_ends or len(text)
        for part, shade in ((text[:ends], color), (text[ends:], _with_alpha(color, DIM))):
            p.setPen(shade)
            p.drawText(QRect(x, 0, max(self.width() - x, 0), self.height()),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine, part)
            x += metrics.horizontalAdvance(part)
        p.end()

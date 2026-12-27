# ⌃Tab, Arc style: hold Control and tap Tab to go back through the tabs you used most recently,
# shown as cards with a thumbnail of each page; let go of Control to switch. A quick ⌃Tab just
# flips to the tab you were on before, without the cards ever appearing.
#
# It stays within the current Space (plus Favorites), like the sidebar does.

import sys
import time

from PyQt6.QtCore import QEvent, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath
from PyQt6.QtWidgets import QApplication, QWidget

from . import macos, native
from .models import display_host
from .sidebar import tab_icon

CARD_W, CARD_H, THUMB_H = 200, 156, 118
WORDS_H = CARD_H - THUMB_H  # (the title and site under each: the same however small the cards are)
LEAST = 0.7  # (smaller than this, they go onto another row)
GAP = 14
REVEAL_MS = 150     # cards appear only if Control is still held after this long
POLL_MS = 30
REPEAT_MS = 90      # a held Tab key steps at most this often
CONTROL = Qt.KeyboardModifier.MetaModifier if sys.platform == "darwin" else Qt.KeyboardModifier.ControlModifier


def recent_tabs(visible, mru_ids, limit=8):
    """The tabs to offer, most recently used first: those in the MRU list, then the rest by when
    they were last active. Only tabs in `visible` (the current Space and Favorites)."""
    by_id = {t.id: t for t in visible}
    ordered = [by_id[i] for i in mru_ids if i in by_id]
    seen = {id(t) for t in ordered}
    ordered += sorted((t for t in visible if id(t) not in seen), key=lambda t: t.last_active, reverse=True)
    return ordered[:limit]


class TabSwitcher(QWidget):
    def __init__(self, browser, parent):
        super().__init__(parent)
        self.browser = browser
        self.tabs = []
        self.index = 0
        self.active = False
        self._last_step = 0.0
        self.cards = None  # (drawn by SwiftUI, where that's built: switcher_native.py)
        self.hide()
        self._reveal = QTimer(self, singleShot=True, interval=REVEAL_MS, timeout=self._show_cards)
        self._poll = QTimer(self, interval=POLL_MS, timeout=self._check_keys)

    def step(self, direction):
        now = time.monotonic()
        if self.active and now - self._last_step < REPEAT_MS / 1000:
            return
        self._last_step = now
        if not self.active:
            store = self.browser.store
            self.tabs = recent_tabs([t for t in store.visible_tabs() if t.url], self.browser._mru)
            # The first is the tab you're on, the place it starts from; with none on (the start view showing), the
            # first is the last one you used, and the one to go to (taken for the current one, it was skipped)
            here = bool(self.tabs) and self.tabs[0] is self.browser.current_tab
            if len(self.tabs) < (2 if here else 1):
                return
            self.active = True
            self.index = 0 if here or direction < 0 else -1
            self._reveal.start()
            self._poll.start()
            # The page keeps keyboard focus, so watch the whole app for Esc (and for switching away)
            QApplication.instance().installEventFilter(self)
        self.index = (self.index + direction) % len(self.tabs)
        self.update()
        if self.cards is not None:
            self.cards.move()
        macos.announce(self.said_text())  # (VoiceOver: the page keeps the keyboard, so it heard nothing)

    def said_text(self) -> str:
        tab = self.tabs[self.index]
        return f"{tab.label}, {self.index % len(self.tabs) + 1} of {len(self.tabs)}"

    def _check_keys(self):
        if not QGuiApplication.queryKeyboardModifiers() & CONTROL:
            self.commit()

    def _show_cards(self):
        if not self.active:
            return
        self.setGeometry(self.parentWidget().rect())
        if native.available():
            if self.cards is None:
                from .switcher_native import NativeCards
                self.cards = NativeCards(self)
            if self.cards.ok:
                self.cards.show()
                return
        self.show()
        self.raise_()
        self.update()

    def commit(self):
        if not self.active:
            return
        tab = self.tabs[self.index]
        self._finish()
        if self.browser.store.locate(tab) is not None:
            self.browser.activate_tab(tab)

    def cancel(self):
        self._finish()

    def _finish(self):
        self.active = False
        QApplication.instance().removeEventFilter(self)
        for timer in (self._reveal, self._poll):
            timer.stop()
        if self.cards is not None:
            self.cards.hide()
        self.hide()

    def isVisible(self) -> bool:
        return super().isVisible() or (self.cards is not None and self.cards.shown)

    def eventFilter(self, obj, event):
        if self.active:
            if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
                self.cancel()
                return True
            if event.type() == QEvent.Type.ApplicationDeactivate:  # ⌘Tab'd away with Control held
                self.cancel()
        return False

    def mousePressEvent(self, event):
        hit = self._card_at(event.position())
        if hit is None:
            self.cancel()
        else:
            self.index = hit
            self.commit()

    def _layout(self):
        count = len(self.tabs)
        if not count:
            return []

        def scale(across):
            rows = -(-count // across)
            wide = (self.width() - 80) / (across * CARD_W + (across - 1) * GAP)
            tall = ((self.height() - 80 - (rows - 1) * GAP) / rows - WORDS_H) / THUMB_H
            return max(min(1.0, wide, tall), 0.1)
        across = count
        if scale(count) < LEAST:  # (as few rows as keep them a good size, or else whatever makes them biggest)
            choices = range(count, 0, -1)
            across = next((n for n in choices if scale(n) >= LEAST), max(choices, key=scale))
            across = -(-count // -(-count // across))  # (the rows evened out: 4 and 4, not 6 and 2)
        size = scale(across)
        w, h = CARD_W * size, THUMB_H * size + WORDS_H
        rows = -(-count // across)
        x0 = (self.width() - (across * w + (across - 1) * GAP)) / 2
        y0 = (self.height() - (rows * h + (rows - 1) * GAP)) / 2
        return [QRectF(x0 + i % across * (w + GAP), y0 + i // across * (h + GAP), w, h) for i in range(count)]

    @staticmethod
    def around(rects) -> QRectF:
        """What they sit on."""
        return QRectF(rects[0].left(), rects[0].top(), max(r.right() for r in rects) - rects[0].left(),
                      rects[-1].bottom() - rects[0].top()).adjusted(-18, -18, 18, 18)

    def _card_at(self, pos):
        return next((i for i, r in enumerate(self._layout()) if r.contains(pos)), None)

    def paintEvent(self, event):
        if not self.tabs:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        theme = self.browser.theme
        p.fillRect(self.rect(), QColor(0, 0, 0, 70))
        rects = self._layout()
        panel = self.around(rects)
        path = QPainterPath()
        path.addRoundedRect(panel, 18, 18)
        p.fillPath(path, theme.panel)
        for i, (tab, rect) in enumerate(zip(self.tabs, rects)):
            card = QPainterPath()
            card.addRoundedRect(rect, 10, 10)
            p.fillPath(card, QColor(theme.panel).lighter(115) if theme.dark else QColor(theme.panel).darker(103))
            thumb_rect = QRectF(rect.left() + 6, rect.top() + 6, rect.width() - 12, rect.height() - WORDS_H - 6)
            thumb = self.browser.thumbnails.get(tab.id)
            p.save()
            clip = QPainterPath()
            clip.addRoundedRect(thumb_rect, 6, 6)
            p.setClipPath(clip)
            if thumb is not None:
                # Fill the card's width with the top of the page, at the screen's pixel density
                ratio = self.devicePixelRatioF()
                scaled = thumb.scaledToWidth(int(thumb_rect.width() * ratio), Qt.TransformationMode.SmoothTransformation)
                scaled.setDevicePixelRatio(ratio)
                p.drawPixmap(thumb_rect.topLeft(), scaled,
                             QRectF(0, 0, scaled.width(), min(scaled.height(), thumb_rect.height() * ratio)))
            else:
                tint = QColor(theme.accent)  # (as native/'s: made lighter instead, most accents came out white)
                tint.setAlphaF(0.30)
                p.fillRect(thumb_rect, tint)
                icon = tab_icon(tab, theme).pixmap(64, 64)
                p.drawPixmap(QRectF(thumb_rect.center().x() - 16, thumb_rect.center().y() - 16, 32, 32), icon,
                             QRectF(icon.rect()))
            p.restore()
            p.setPen(theme.panel_text)
            font = QFont(p.font())
            font.setPixelSize(12)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            text_rect = QRectF(rect.left() + 10, thumb_rect.bottom() + 4, rect.width() - 20, 18)
            p.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(tab.label, Qt.TextElideMode.ElideRight, int(text_rect.width())))
            font.setWeight(QFont.Weight.Normal)
            font.setPixelSize(10)
            p.setFont(font)
            host_rect = QRectF(text_rect.left(), text_rect.bottom(), text_rect.width(), 14)
            p.drawText(host_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(display_host(tab.url), Qt.TextElideMode.ElideRight, int(host_rect.width())))
            if i == self.index:
                p.setPen(QColor(theme.accent))
                pen = p.pen()
                pen.setWidthF(2.5)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(rect.adjusted(-2, -2, 2, 2), 12, 12)
        p.end()

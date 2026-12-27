# Arc's Peek: links opened from a pinned tab or a favorite (Slack, Gmail, Notion…)
# float over the page in a card instead of piling up as new tabs. Read it, then
# close it (Esc or click outside) or keep it with "Open as Tab".
#
# The card grows out of the link you clicked and shrinks back into it as it closes (as Zen's Glance does): a
# picture of the card does the growing, the real one appearing as it's done, so the page is never resized
# frame by frame. Opened some other way (no click to grow from), it rises into place instead.

import qtawesome as qta
from PyQt6 import sip
from PyQt6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import QColor, QCursor, QPainter, QPainterPath, QRegion
from PyQt6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QToolButton, QVBoxLayout,
                             QWidget)

from . import motion
from .floating_sidebar import Shadow
from .models import Tab, display_host
from .sidebar_common import ElidedLabel
from .webview import open_in

RISE = 24  # points the card rises as it opens (and sinks as it closes)
GROW_MS = 220  # growing out of the link (and back into it)
FIND_TOP = 46  # (the find bar's place in the card: under its buttons)
SEED = QSize(48, 32)  # the size it grows from, round the link


def grown(seed: QRect, card: QRect, t: float) -> QRect:
    """The card's place t (0 to 1) of the way from the little rectangle at the link to its own."""
    lerp = lambda a, b: round(a + (b - a) * t)
    return QRect(lerp(seed.x(), card.x()), lerp(seed.y(), card.y()), lerp(seed.width(), card.width()),
                 lerp(seed.height(), card.height()))


class PeekOverlay(QWidget):
    def __init__(self, browser, parent):
        super().__init__(parent)
        self.browser = browser
        self.view = None
        self.setObjectName("PeekBackdrop")
        self.dim = 0.0  # the backdrop, fading in as the card rises
        self.rise = 0.0  # how far below its place the card is (0 → 1: RISE points)
        self.closing = False
        self.origin = None  # (where the link was clicked: it grows from there)
        self.ghost = None   # (the picture of the card while it grows or shrinks)
        self.grow = 1.0
        self.hide()
        # The sidebar shown, hidden or resized with it up: fitted again once that's done, not on every frame of it
        self._fit = QTimer(self, singleShot=True, interval=80, timeout=self._size_card)
        browser.sidebar.installEventFilter(self)

        self.card = QFrame(self)
        self.card.setObjectName("PeekCard")
        # Its shadow's painted behind it, never a graphics effect on it: Qt kept the effect's picture of the page as it
        # first drew, and nothing after showed (scrolling, a video, images still loading)
        self.shadow = Shadow(self)
        self.shadow.hide()  # (just for its picture)
        self.card_layout = QVBoxLayout(self.card)
        self.card_layout.setContentsMargins(6, 0, 6, 6)
        self.card_layout.setSpacing(0)

        header = QHBoxLayout()
        header.setContentsMargins(8, 6, 2, 6)
        self.host = ElidedLabel(mode=Qt.TextElideMode.ElideMiddle)  # (its end, whose site it is, always shows)
        self.host.setObjectName("PeekHost")
        self.open_btn = self._button("ph.arrows-out", "Open as Tab", self.promote)
        self.close_btn = self._button("ph.x", "Close (Esc)", lambda: self.close_peek())
        header.addWidget(self.host, 1)
        header.addWidget(self.open_btn)
        header.addWidget(self.close_btn)
        self.card_layout.addLayout(header)
        self.tab = None        # (its page, for what's asked about a tab: in no Space, and never saved)
        self._find_bar = None  # (made the first time you look for something in one)

    def _button(self, icon, tip, slot):
        btn = QToolButton()
        btn.setObjectName("IconButton")
        btn.setProperty("icon_name", icon)
        btn.setToolTip(tip)
        btn.setAccessibleName(tip)  # (an icon alone says nothing to VoiceOver)
        btn.setIconSize(QSize(15, 15))
        btn.setFixedSize(26, 26)
        btn.clicked.connect(slot)
        return btn

    def open(self, profile, request=None, url=None):
        self.close_peek(animate=False)
        for btn in (self.open_btn, self.close_btn):
            btn.setIcon(qta.icon(btn.property("icon_name"), color=self.browser.theme.panel_text))
        view = self.view = self.browser.create_view(profile)
        self._links = [  # cut when the page is promoted to a tab (see promote)
            view.urlChanged.connect(lambda u: self.host.set_full_text("Peek  ·  " + (display_host(u.toString())
                                                                                or u.toString()))),
            view.page().windowCloseRequested.connect(self.close_peek),
            # A video's full screen button: it goes to a tab of its own, and fills the screen from there
            view.page().fullScreenRequested.connect(self._full_screen),
            view.page().newWindowRequested.connect(lambda req: self.browser.handle_new_window(None, req, profile, view.page())),
        ]
        self.tab = Tab(url or "")
        self.tab.view = view
        self._links += [view.loadFinished.connect(lambda _ok: self._find_bar is not None and self._find_bar.page_loaded()),
                        view.urlChanged.connect(self._at), view.titleChanged.connect(self._named),
                        view.page().findTextFinished.connect(self._found), *self.browser.follow_visits(self.tab)]
        self.card_layout.addWidget(view, 1)
        if request is not None:
            open_in(request, view.page())
            self.host.set_full_text("Peek  ·  " + display_host(request.requestedUrl().toString()))
        else:
            view.load(QUrl(url))
        self.setGeometry(self.parentWidget().rect())
        self.closing = False
        here = self.mapFromGlobal(QCursor.pos())
        self.origin = here if self.rect().contains(here) and not motion.reduced() else None
        if self.origin is not None:
            self.rise = 0.0
            self._size_card()  # (now: hidden, it isn't told its size until it's shown)
            self._grow(0.0, 1.0)
        else:
            self._ease(0.0, 1.0)
        self.show()
        self.raise_()
        self.browser.content.peek_shown(self, True)
        view.setFocus()

    def _seed(self) -> QRect:
        rect = QRect(QPoint(0, 0), SEED)
        rect.moveCenter(self.origin)
        return rect

    def _grow(self, start, end, done=None):
        """Grow out of the link (0 → 1) or back into it (1 → 0): a picture of the card does it, then the card."""
        self.ghost = self.card.grab()
        self.card.hide()

        def step(t):
            self.grow = self.dim = t
            self.update()

        def finished():
            self.ghost = None
            if end:
                self.card.show()
                if self.view is not None:
                    self.view.setFocus()
            self.update()
            if done:
                done()
        motion.animate(self, start, end, step, GROW_MS + (60 if end else 0), finished,
                       motion.spring() if end else QEasingCurve.Type.OutCubic)

    def _ease(self, start, end, done=None):
        """0: closed (no backdrop, card down), 1: open. Only the card's position changes, never its
        size: resizing a web page every frame would make it re-lay itself out (and stutter)."""
        def step(t):
            self.dim, self.rise = t, 1 - t
            self._place_card()
            self.update()
        motion.animate(self, start, end, step, motion.NORMAL if end else motion.FAST, done)

    def close_peek(self, animate=True):
        self._put_find_away()
        if not self.isVisible() or self.view is None:
            self._closed()
            return
        if not animate or self.closing:
            self._closed()
            return
        self.closing = True
        if self.origin is not None and not motion.reduced():
            self._grow(self.dim, 0.0, self._closed)
        else:
            self._ease(self.dim, 0.0, self._closed)

    def _closed(self):
        animation = getattr(self, "_pb_animation", None)
        if animation is not None:
            animation.stop()
        self.closing = False
        self.ghost = None
        self.card.show()
        self.hide()
        if self.view is not None:
            view, self.view = self.view, None
            self.browser.letting_go.close(view)
            self.browser.focus_current()

    def _full_screen(self, request):
        view = self.view
        if not request.toggleOn() or view is None:
            request.accept()
            return
        self.promote()
        if sip.isdeleted(view) or view.parentWidget() is None:
            request.reject()  # (it opened again in another profile's tab: that one can go full screen)
            return
        QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        self.browser._on_fullscreen(request, view)

    def promote(self):
        self._put_find_away()
        view, self.view = self.view, None
        if self.tab is not None:
            self.tab.view = None  # (a tab's now)
        animation = getattr(self, "_pb_animation", None)
        if animation is not None:
            animation.stop()
        self.closing = False
        self.ghost = None
        self.card.show()
        self.hide()
        if view is not None:
            for link in self._links:
                QObject.disconnect(link)
            self.card_layout.removeWidget(view)
            self.browser.adopt_view(view)

    # --- Find ------------------------------------------------------------------------------------

    def _at(self, url):
        self.tab.url = url.toString()
        if self._find_bar is not None:
            self._find_bar.forget()  # (another page: what was asked was about the last one)

    def _named(self, title):
        self.tab.title = title

    def _found(self, found):
        if self._find_bar is not None:
            self._find_bar.show_result(found.activeMatch(), found.numberOfMatches())

    def finding(self) -> bool:
        bar = self._find_bar
        return bar is not None and bar.isVisible() and not getattr(bar, "_closing", False)

    def open_find(self):
        """⌘F, for the page in the card."""
        if self.view is None or self.closing:
            return
        if self._find_bar is None:
            from .content import FindBar
            from .little import _ThisPage
            self._find_bar = FindBar(_ThisPage(self), self.card)
            self._find_bar.TOP = FIND_TOP
        self._place_find()
        self._find_bar.open()

    def find_next(self, backward=False):
        self._find_bar.find(backward) if self.finding() else self.open_find()

    def _place_find(self):
        bar = self._find_bar
        if bar is not None:
            bar.move(self.card.width() - bar.width() - 16, bar.y() if bar.isVisible() else FIND_TOP)

    def _put_find_away(self):
        if self._find_bar is not None:
            self._find_bar.dismiss()  # (its highlights with it: a page opened as a tab kept them)

    def escape(self):
        """Esc: what you're looking for in it first, then the card."""
        if self.finding():
            self._find_bar.close_bar()
        else:
            self.close_peek()

    def menu_action(self, text):
        """A main menu item (by its keys, most likely) chosen with this card up: its page's, where it has one (True).
        The card is part of the main window, so these went to the tab under it: ⌘W closed that tab (a pinned Gmail,
        reset to its home), ⌘R reloaded it, ⇧⌘C copied its address."""
        view = self.view
        if view is None:
            return False
        actions = {"Close Tab": self.close_peek, "Reload": view.reload, "Back": view.back, "Forward": view.forward,
                   "Copy URL": self._copy_url, "Zoom In": lambda: self.browser.zoom(1, view),
                   "Zoom Out": lambda: self.browser.zoom(-1, view), "Actual Size": lambda: self.browser.zoom(0, view),
                   "Print…": lambda: self.browser.print_page(view), "Find…": self.open_find,
                   "Find Next": self.find_next, "Find Previous": lambda: self.find_next(backward=True)}
        action = actions.get(text)
        if action is None:
            return False
        action()
        return True

    def _copy_url(self):
        from PyQt6.QtGui import QGuiApplication
        from . import clean_links
        if self.view is not None and not self.view.url().isEmpty():
            QGuiApplication.clipboard().setText(clean_links.for_copy(self.view.url().toString(),
                                                                    self.browser.store.settings))
            self.browser.toast("Copied link")

    def resizeEvent(self, event):
        self._size_card()

    def eventFilter(self, obj, event):
        if self.isVisible() and event.type() in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.Move,
                                                 QEvent.Type.Resize):
            self.update()
            self._fit.start()
        return False

    def hideEvent(self, event):
        super().hideEvent(event)
        if not self.isVisible():  # (its toast, back over the page)
            self.browser.content.peek_shown(self, False)

    def _beside(self) -> QRect | None:
        """The native sidebar's column, where there is one: macOS draws it over all Qt does, so its tabs showed through
        a card over it. The card's in the rest of the window, and only that is dimmed."""
        sidebar = self.browser.sidebar
        native = sidebar.native
        if native is None or not native.container.isVisible():
            return None
        rect = QRect(sidebar.mapTo(self.browser, QPoint(0, 0)) - self.mapTo(self.browser, QPoint(0, 0)), sidebar.size())
        return QRect(rect.left(), 0, rect.width(), self.height())

    def _room(self) -> QRect:
        room, taken = self.rect(), self._beside()
        if taken is not None:
            if taken.center().x() < self.width() / 2:
                room.setLeft(taken.right() + 1)
            else:
                room.setRight(taken.left() - 1)
        return room

    def _margins(self, room):
        return max(int(room.width() * 0.08), 40), max(int(room.height() * 0.06), 30)

    def _size_card(self):
        room = self._room()
        mx, my = self._margins(room)
        self.card.resize(room.width() - 2 * mx, room.height() - 2 * my)
        self._place_find()
        self._place_card()

    def _place_card(self):
        room = self._room()
        mx, my = self._margins(room)
        self.card.move(room.x() + mx, my + round(RISE * self.rise))

    def paintEvent(self, event):
        dark = self.browser.theme.dark
        p = QPainter(self)
        taken = self._beside()
        if taken is not None:
            p.setClipRegion(QRegion(self.rect()) - QRegion(taken))
        p.fillRect(self.rect(), QColor(0, 0, 0, round((70 if dark else 40) * self.dim)))
        if self.card.isVisible():
            self.shadow.follow(self.card.geometry())
            p.setOpacity(self.dim)
            p.drawPixmap(self.shadow.pos(), self.shadow.picture())
            p.setOpacity(1.0)
        if self.ghost is not None and self.origin is not None:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            rect = grown(self._seed(), self.card.geometry(), self.grow)
            path = QPainterPath()
            path.addRoundedRect(QRectF(rect), 12, 12)
            p.setClipPath(path)
            p.setOpacity(0.35 + 0.65 * self.grow)
            p.drawPixmap(rect, self.ghost)
        p.end()

    def mousePressEvent(self, event):
        if not self.card.geometry().contains(event.position().toPoint()):
            self.close_peek()

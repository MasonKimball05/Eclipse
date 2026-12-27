# Tab previews: rest the pointer on a tab in the sidebar and a card beside it shows the page as it
# looked when you last left it, with its title and address. Once one is showing, moving to the next
# tab shows its preview straight away, the way tooltips do. The pictures are the small ones the
# window keeps for the ⌃Tab switcher, so previews cost nothing until you look at one. Under the title: the
# site, whether the tab's asleep or kept awake, and how much memory its page is using. A tab that's playing something, or
# has it paused, gets a Play/Pause button too. Along the foot are Pin (a menu: pin, Favorites, folders), Split View and Ask
# About This Page, as in Dia: the card stays while the pointer's on its way over to them (_heading_over), and still changes
# at once as it runs down the tabs. Favorites have one too.

import html

from PyQt6 import sip
from PyQt6.QtCore import QPoint, QRectF, QSize, Qt, QTimer, QUrl, QUrlQuery
from PyQt6.QtGui import QCursor, QFontMetrics, QImage, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout

import qtawesome as qta

from . import memory, motion
from .models import FAVORITES, PINNED, display_host
from .sites import LIVE

SETTING = "tab_previews"
DELAY_MS = 550  # the pointer resting on a tab before its preview shows
WARM_MS = 400   # after one goes, how long the next tab's still shows at once
GRACE_MS = 350  # off the tab, the time to get across to its card's buttons
WIDTH = 260
GAP = 16        # between the sidebar and the card (clear of the page's own edge, too)
ASPECT = 0.625  # the picture: the top of the page, 16:10


def blank(picture) -> bool:
    """Whether a page's picture is all one color: it hadn't drawn yet. (Told from a small copy, its pixels each a mix of
    those they stand for: a few words on a page still show.)"""
    image = picture.toImage().scaled(96, 60, Qt.AspectRatioMode.IgnoreAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_RGB32)
    if image.isNull():
        return True
    bits = image.constBits().asstring(image.sizeInBytes())
    return bits == bits[:4] * (len(bits) // 4)


def rounded(picture: QPixmap, width: int, ratio: float, radius=7, shape=ASPECT) -> QPixmap:
    """The top of the picture, `width` points wide (at the screen's `ratio`) and no taller than `shape`
    allows, with rounded corners."""
    scaled = picture.scaledToWidth(round(width * ratio), Qt.TransformationMode.SmoothTransformation)
    scaled = scaled.copy(0, 0, scaled.width(), min(scaled.height(), round(scaled.width() * shape)))
    scaled.setDevicePixelRatio(ratio)
    out = QPixmap(scaled.size())
    out.setDevicePixelRatio(ratio)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, scaled.width() / ratio, scaled.height() / ratio), radius, radius)
    p.setClipPath(path)
    p.drawPixmap(0, 0, scaled)
    p.end()
    return out


# Live previews, as Arc's: resting on a mail or calendar tab shows what's in it (your newest unread mail, what's
# coming up), read from the page that's open, instead of its picture. Read in the page's isolated world; nothing
# found (the site changed, signed out), and it's the picture as ever.
LIVE_ITEMS = 4


def live_kind(url: str) -> str | None:
    """Which live preview a page has ("mail", "calendar", "github", "slack", "youtube"), else None."""
    address = QUrl(url)
    host, path = display_host(url), address.path()
    if host == "github.com" and path.startswith("/notifications"):
        return "github"
    if host == "youtube.com" and path == "/playlist" and QUrlQuery(address).queryItemValue("list") == "WL":
        return "youtube"
    return {"mail.google.com": "mail", "calendar.google.com": "calendar", "app.slack.com": "slack"}.get(host)


def memory_text(browser, tab) -> str:
    """How much memory a tab's page is using ("180 MB"), as Chrome's previews say, so Memory Saver isn't a mystery;
    "" when it isn't open (or that can't be told). Pages of one site can share a process: then it says so."""
    view = tab.view
    page = view.page() if hasattr(view, "page") else None
    pid = page.renderProcessPid() if page is not None else 0
    used = memory.process_mb(pid)
    if not used:
        return ""
    sharing = sum(1 for other in browser.store.all_tabs() if other is not tab and hasattr(other.view, "page")
                  and other.view.page().renderProcessPid() == pid)
    amount = f"{used / 1024:.1f} GB" if used >= 1024 else f"{used:.0f} MB"
    return f"{amount}, shared with {sharing} other tab{'s' if sharing != 1 else ''}" if sharing else amount


class TabPreview(QFrame):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.setObjectName("TabPreview")
        self.setFixedWidth(WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 10)
        layout.setSpacing(3)
        self.picture = QLabel()
        self.title = QLabel()
        self.title.setObjectName("TabPreviewTitle")
        self.title.setWordWrap(True)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.host = QLabel()
        self.host.setObjectName("TabPreviewHost")
        self.live = QLabel()  # (a mail or calendar tab's newest: in the picture's place)
        self.live.setObjectName("TabPreviewLive")
        self.live.setTextFormat(Qt.TextFormat.RichText)  # (its heading small and dim, as the app's section labels)
        self.live.setContentsMargins(8, 6, 8, 7)
        self.live.hide()
        layout.addWidget(self.picture)
        layout.addWidget(self.live)
        layout.addSpacing(3)
        words, under = QVBoxLayout(), QHBoxLayout()
        words.setSpacing(3)
        for label in (self.title, self.host):
            label.setContentsMargins(4, 0, 4, 0)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, label.sizePolicy().verticalPolicy())  # (never the button's room)
            words.addWidget(label)
        self.play_btn = QToolButton()
        self.play_btn.setObjectName("TabPreviewPlay")
        self.play_btn.setFixedSize(30, 30)
        self.play_btn.setIconSize(QSize(15, 15))
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.clicked.connect(self._play_or_pause)
        self.play_btn.hide()
        under.addLayout(words, 1)
        under.addWidget(self.play_btn)
        layout.addLayout(under)
        layout.addSpacing(5)
        self.pin_btn, self.split_btn, self.ask_btn = (self._button(act) for act in (self._pin, self._split, self._ask))
        self.actions_row = QHBoxLayout()
        self.actions_row.setSpacing(6)
        for button in (self.pin_btn, self.split_btn, self.ask_btn):
            self.actions_row.addWidget(button)
        layout.addLayout(self.actions_row)
        self.row = None
        self._came_at = QPoint()  # (where the pointer came onto that row)
        self._tab = None  # (the one the card's about: its row is gone once the pointer's off it)
        self._media: tuple = (None, None)  # (the row it was read for, its media paused or not, None: none)
        self._inside = False  # the pointer's on the card itself
        self._grace = QTimer(self, singleShot=True, interval=GRACE_MS, timeout=self._go)
        self._warm = False
        self._live: dict[str, list] = {}  # tab id → what was read from it (newest mail, what's coming up)
        self._live_for = None  # (the row those were read for)
        self._timer = QTimer(self, singleShot=True, interval=DELAY_MS, timeout=self._show)
        self._swap = QTimer(self, singleShot=True, interval=GRACE_MS, timeout=self._show)
        self._cool = QTimer(self, singleShot=True, interval=WARM_MS, timeout=self._cool_down)
        self.hide()

    @property
    def enabled(self) -> bool:
        return self.browser.store.settings.get(SETTING, True)

    def hover(self, row):
        if not self.enabled:
            return
        over = self._heading_over()
        self.row = row
        self._came_at = self._pointer()
        self._cool.stop()
        self._grace.stop()
        self._swap.stop()
        self._read_media(row)
        if self.isVisible() and (over or not self.play_btn.isHidden()) and self._tab is not row.tab:
            # The way to the card's buttons goes over other tabs: theirs come once the pointer rests on one
            self._swap.start()
        elif self.isVisible() or self._warm:
            self._show()
        else:
            self._read_live(row)  # (while it waits: ready by the time it shows, so it doesn't change size then)
            self._timer.start()

    def leave(self, row):
        if row is not self.row:
            return
        # (or a tab crossed on the way to another's card; or on the card already, the native sidebar saying so late)
        over = self._heading_over() or self._out_beside(row) or self._inside or self._tab is not row.tab
        self.row = None
        self._timer.stop()
        self._swap.stop()
        if self.isVisible() and self.play_btn.isHidden() and not over:
            self._go()
        elif self.isVisible() and not self._inside:
            self._grace.start()  # (on its way to the buttons, maybe)

    @staticmethod
    def _pointer() -> QPoint:
        return QCursor.pos()

    def _heading_over(self) -> bool:
        """Whether the pointer's crossed its row toward the card, more than up or down past it."""
        gone = self._pointer() - self._came_at
        toward = -gone.x() if getattr(self.browser, "sidebar_on_right", False) else gone.x()
        return toward > 10 and toward > abs(gone.y()) / 2

    def _out_beside(self, row) -> bool:
        """Whether it left the row by its end at the card, however near that it came onto it."""
        window, sidebar = self.browser, self.browser.sidebar
        at = window.mapFromGlobal(self._pointer())
        top = row.mapTo(window, QPoint(0, 0)).y()
        edge = sidebar.mapTo(window, QPoint(0, 0)).x()
        past = at.x() <= edge + 14 if getattr(window, "sidebar_on_right", False) else at.x() >= edge + sidebar.width() - 14
        return past and top <= at.y() <= top + row.height()

    def _go(self):
        self._warm = True
        self._cool.start()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # (going: a click's for the page again)
        motion.fade(self, False, 90)

    def pointed_at(self) -> bool:
        """The pointer's on the card, or on its way over to it: the sidebar out over the page stays for it."""
        return self.isVisible() and (self._inside or self._grace.isActive())

    def enterEvent(self, event):
        self._inside = True
        self._grace.stop()
        self._swap.stop()

    def leaveEvent(self, event):
        self._inside = False
        if self.row is None and self.isVisible():
            self._grace.start()

    def mousePressEvent(self, event):
        event.accept()  # (on the card, not through it to the window)

    def dismiss(self):
        """A click, a drag, a Space switch: gone now, and the next one waits again."""
        self.row = None
        self._warm = False
        self._timer.stop()
        self._cool.stop()
        self._grace.stop()
        self._swap.stop()
        self._inside = False
        self.hide()

    def _cool_down(self):
        self._warm = False

    def _show(self):
        row = self.row
        if row is None or sip.isdeleted(row) or not row.isVisible():
            return
        tab = row.tab
        if tab is self.browser.current_tab:  # (it's right there on screen)
            self.hide()
            return
        self._tab = tab
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self._set_media(self._media[1] if self._media[0] is row else None)
        self._set_actions(tab)
        thumbnail = self.browser.thumbnails.get(tab.id)
        inner = WIDTH - 16
        if thumbnail is not None and not thumbnail.isNull():
            self.picture.setPixmap(rounded(thumbnail, inner, self.devicePixelRatioF()))
            self.picture.show()
        else:
            self.picture.hide()
        if live_kind(tab.url) is None:
            self._live.pop(tab.id, None)  # (gone on from the inbox, say, to one mail: its picture again)
        items = self._live.get(tab.id) if self._live_for is row else None
        self._set_live(row, items)
        if items is None:
            self._read_live(row)  # (not read yet: shown when it comes)
        room = inner - 8 - (0 if self.play_btn.isHidden() else 40)
        metrics = QFontMetrics(self.title.font())
        self.title.setText(metrics.elidedText(tab.label, Qt.TextElideMode.ElideRight, room * 2 - 24))
        sleeping = self.browser.is_sleeping(tab)
        unread = tab.unread or tab.app_unread
        state = [f"{unread} unread" if unread else "", "Sleeping" if sleeping else "Kept awake" if tab.awake else ""]
        if not sleeping:
            state.append(memory_text(self.browser, tab))
        host = display_host(tab.url) or tab.url
        self.host.setText(QFontMetrics(self.host.font()).elidedText(
            "  ·  ".join([host] + [s for s in state if s]), Qt.TextElideMode.ElideRight, room))
        self.layout().activate()
        self.setFixedHeight(self.layout().sizeHint().height())
        self._place(row)
        self.raise_()
        if not self.isVisible() or getattr(self, "_pb_fade_target", True) is False:
            motion.fade(self, True, 120)

    # --- Its buttons -----------------------------------------------------------------------------------------

    def _button(self, act):
        button = QToolButton()
        button.setObjectName("TabPreviewAction")
        button.setFixedHeight(30)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        button.setIconSize(QSize(16, 16))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(act)
        return button

    def _set_actions(self, tab):
        b = self.browser
        color = b.theme.panel_text
        kind = (b.store.locate(tab) or (None,))[0]
        for button, icon, says in ((self.pin_btn, "ph.star-fill" if kind == FAVORITES else "ph.push-pin-fill"
                                    if kind == PINNED else "ph.push-pin", "Pin, Favorites and Folders"),
                                   (self.split_btn, "ph.columns", "Open in Split View"),
                                   (self.ask_btn, "ph.chat-circle", "Ask About This Page")):
            button.setIcon(qta.icon(icon, color=color))
            button.setToolTip(says)
            button.setAccessibleName(says)
        self.pin_btn.setVisible(kind is not None)
        self.split_btn.setVisible(b.current_tab is not None and not b.store.split_here(tab))
        self.ask_btn.setVisible(b.feature("page_chat") is not None and tab.url.startswith(("http://", "https://")))

    def _pin(self):
        tab, at = self._tab, self.pin_btn.mapToGlobal(QPoint(0, self.pin_btn.height() + 4))
        self.dismiss()
        if self.browser.store.locate(tab):  # (it may have been closed meanwhile)
            self.browser.pin_menu(tab).popup(at)

    def _split(self):
        tab = self._tab
        self.dismiss()
        if self.browser.store.locate(tab):
            self.browser.add_to_split(tab)

    def _ask(self):
        tab = self._tab
        self.dismiss()
        if self.browser.store.locate(tab):
            self.browser.activate_tab(tab)
            self.browser.feature("page_chat").open()

    # --- Its Play button -------------------------------------------------------------------------------------

    def _awake(self, tab) -> bool:
        """(Asked anything, a page that's asleep never answers)"""
        return tab is not None and hasattr(tab.view, "page") and not self.browser.is_sleeping(tab)

    def _read_media(self, row):
        def got(paused):
            if self.row is not row or sip.isdeleted(row):
                return
            self._media = (row, paused)
            if self.isVisible() and self._tab is row.tab:  # (shown before it came)
                self._show() if (paused is None) != self.play_btn.isHidden() else self._set_media(paused)
        player = self.browser.feature("now_playing")
        if player is not None and self._awake(row.tab):
            player.read_media(row.tab, got)

    def _set_media(self, paused):
        """Its button (paused: True or False), or none (None)."""
        self.play_btn.setVisible(paused is not None)
        if paused is not None:
            self.play_btn.setIcon(qta.icon("ph.play-fill" if paused else "ph.pause-fill",
                                           color=self.browser.theme.panel_text))
            self.play_btn.setToolTip("Play" if paused else "Pause")

    def _play_or_pause(self):
        tab = self._tab
        if not self._awake(tab):
            self.dismiss()
            return
        player = self.browser.feature("now_playing")

        def got(paused):
            if self._tab is tab and paused is not None and not self.play_btn.isHidden():
                self._set_media(paused)
        player.play_or_pause(tab, lambda: self._awake(tab) and player.read_media(tab, got))

    def _read_live(self, row):
        """A mail or calendar tab: its newest, read from its page, shown in the picture's place when they come."""
        tab = row.tab
        kind = live_kind(tab.url)
        page = tab.view.page() if kind and hasattr(tab.view, "page") and not self.browser.is_sleeping(tab) else None
        if page is None:
            return
        heading, script = LIVE[kind]

        def got(items):
            if self.row is not row or sip.isdeleted(row):
                return  # (gone on to another tab)
            self._live_for = row
            self._live[tab.id] = [str(i) for i in items[:LIVE_ITEMS]] if isinstance(items, list) and items else []
            if self.isVisible():  # (shown before it came: in now, with a quick fade so it doesn't jump)
                self._set_live(row, self._live[tab.id], fade=True)
        page.runJavaScript(script % LIVE_ITEMS, 1, got)  # (1: the isolated world, apart from the page's own)

    def _set_live(self, row, items, fade=False):
        """The newest from a mail or calendar tab in the picture's place; none (or nothing found): the picture."""
        kind = live_kind(row.tab.url)
        if not items or kind is None:  # (None: the page went on elsewhere while it was being read)
            self.live.hide()
            return
        heading = LIVE[kind][0]
        metrics = QFontMetrics(self.live.font())
        dim = self.browser.theme.panel_text
        lines = "".join(f"<div style='margin-top: 3px'>{html.escape(metrics.elidedText(item, Qt.TextElideMode.ElideRight, WIDTH - 40))}</div>"
                        for item in items)
        self.live.setText(f"<div style='font-size: 10px; font-weight: 600; color: rgba({dim.red()},{dim.green()},"
                          f"{dim.blue()},140)'>{html.escape(heading.upper())}</div>{lines}")
        if fade:
            motion.crossfade(self, self, lambda: self._swap_in_live(row), ms=120)
        else:
            self.picture.hide()
            self.live.show()

    def _swap_in_live(self, row):
        self.picture.hide()
        self.live.show()
        self.layout().activate()
        self.setFixedHeight(self.layout().sizeHint().height())
        self._place(row)

    def _place(self, row):
        window = self.browser
        sidebar = window.sidebar
        edge = sidebar.mapTo(window, QPoint(0, 0)).x()
        on_right = getattr(window, "sidebar_on_right", False)
        x = edge - GAP - self.width() if on_right else edge + sidebar.width() + GAP
        middle = row.mapTo(window, QPoint(0, row.height() // 2)).y()
        y = max(8, min(middle - self.height() // 2, window.height() - self.height() - 8))
        self.move(x, y)

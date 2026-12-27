# "Little Arc": a small, quick window for a one-off page: links from other apps, a page's
# popup, or ⌥⌘N. A slim header tinted with your Space theme: back, forward and reload; the address, plain text
# as in the top bar (address_pill.py: pointed at, a box with the whole address, Site Settings and Copy Link); and
# Open (⌘O), which moves the page, still loaded, into the main window as a Today tab: in the Space you're in, or
# from the arrow beside it, another Space or Split View.
#
# The pin keeps it above other apps' windows. The dots beside it have Reader View, Listen, Ask About This Page, and
# opening the site's links as tabs from now on (little_sites.py, which keeps each site's size too).
#
# What it shares with the main window (Find, Site Settings, the address, Reader, Listen, Ask) is about the main window's
# current tab there: here it's always given this window's own page, as `tab`, a Tab that's in no Space.

import sys
import time
from types import SimpleNamespace

import qtawesome as qta
from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import QColor, QFontMetrics, QGuiApplication, QKeySequence, QShortcut
from PyQt6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy,
                             QVBoxLayout, QWidget)

from . import clean_links, linux_frame, little_sites, macos, motion, native, screens, storage
from .address_pill import AddressPill
from .command_bar import go_to
from .content import LOADING_INSET, RADIUS, Corner, FindBar
from .devmode import dev_label, is_dev_url
from .little_address import Suggestions
from .models import Tab, display_host
from .reader import WORLD, ReaderView
from .webview import open_in
from .sidebar import IconButton, _after_site, _with_alpha
from .sidebar_common import PILL_PADDING, allow, site_labels, unsafe
from .theme import LOADING_HEIGHT, ThemedBackground, letter_icon, on_control, plain_tip, stylesheet

MAC = sys.platform == "darwin"
PLACE_SETTING = "little_window"  # [x, y, width, height], as you last left one you'd moved or sized
REUSE_SETTING = "little_reuse"  # (a link from another app opens in the one already open, if there's one it can)
WIDTH, HEIGHT = 1000, 820  # (until then: room for a site's full page, not its phone one)
CONTROL, NARROW = 26, 480
READER_KEYS, LISTEN_KEYS, ASK_KEYS = "Ctrl+Alt+R", "Ctrl+Alt+Shift+L", "Ctrl+Shift+A"
ANSWER_MS = 400  # (how long a page has to say whether anything's typed in it)
# Anything typed in the page and not sent: a field that isn't as the page made it (a search box aside), or an editor
# you're in
TYPED = """(() => {
  const plain = ['hidden', 'submit', 'button', 'reset', 'image', 'checkbox', 'radio', 'range', 'color', 'search'];
  const at = document.activeElement;
  if (at && at.isContentEditable && at.textContent.trim()) return true;
  return [...document.querySelectorAll('input, textarea')].some(f => !plain.includes(f.type)
    && !f.closest('[role="search"]') && f.value.trim() && f.value !== f.defaultValue);
})()"""


def in_one_already_open(browser, url, otherwise):
    """A link from another app, in the Little window you used last, if Settings says to and there's one that can take
    it; `otherwise` (a new one)."""
    if browser.store.settings.get(REUSE_SETTING, False):
        free = [w for w in browser._extra_windows if isinstance(w, LittleWindow) and w.can_take_a_link()]
        if free:
            max(free, key=lambda w: w.used).take_link(url, otherwise)
            return
    otherwise()


class DragArea(QWidget):
    """Empty header space moves the window, since there's no title bar."""

    def mousePressEvent(self, event):
        if linux_frame.HERE:
            linux_frame.press(self.window(), event)
        elif event.button() == Qt.MouseButton.LeftButton and self.window().windowHandle():
            self.window().windowHandle().startSystemMove()

    def mouseMoveEvent(self, event):
        if linux_frame.HERE:
            linux_frame.drag(self.window(), event)


class _ThisPage:
    """What the find bar asks of the browser, answered for a Little window's page."""

    def __init__(self, little):
        self.little = little

    @property
    def theme(self):
        return self.little.browser.theme

    def feature(self, name):
        claude = self.little.browser.feature("claude") if name == "claude" else None
        if claude is None:
            return None
        return SimpleNamespace(is_question=claude.is_question, conversation=claude.conversation,
                               ask_page=lambda question, then, turns=None:
                               claude.ask_page(question, then, tab=self.little.tab, turns=turns))

    def open_url(self, url):
        self.little.browser.open_url(url)

    def find_in_page(self, text, backward=False):
        view = self.little.view
        if view is not None:
            page = view.page()
            page.findText(text, page.FindFlag.FindBackward if backward else page.FindFlag(0))

    def focus_current(self):
        if self.little.view is not None:
            self.little.view.setFocus()


class LittleReader(ReaderView):
    """Reader over a Little window's page."""

    def __init__(self, little):
        self.little = little
        super().__init__(little.browser, little.card)
        self.translate_btn.hide()  # (what Translate has to say, it says in the main window)

    def _under(self):
        return self.little.card

    def _room(self):
        return self.little.card.rect()

    def _bring_up(self):
        self.raise_()

    def _chrome(self):
        pass  # (a Little window's page is never split)

    def _still_on(self, tab):
        return self.little.view is not None and not self.little._closing

    def _say(self, text):
        self.little._say(text, 4000)

    def _focus_page(self):
        if self.little.view is not None:
            self.little.view.setFocus()

    def back_to_article(self):
        """Go to Article, from what's being read out (listen.py)."""
        self.little.come_forward()
        if not self.isVisible():
            self.little.toggle_reader()

    def _extracted(self, tab, view, article):
        if sip.isdeleted(self) or sip.isdeleted(self.little):
            return  # (closed meanwhile)
        super()._extracted(tab, view, article)
        self.little._place_corners()  # (the page's round corners, over it)


class _Quitting(QObject):
    """Notes that Eclipse is quitting: the app's told so (⌘Q, the Dock's Quit, quit() after restoring a backup) just
    before every window's asked to close, and any window that won't closes nothing, the quit given up."""
    now = False

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Quit and obj is QApplication.instance():
            _Quitting.now = True
            QTimer.singleShot(0, lambda: setattr(_Quitting, "now", False))  # (and if it's given up, not any more)
        return False


def _watch_for_quitting():
    app = QApplication.instance()
    if app is not None and not getattr(app, "_eclipse_quit_watch", None):
        app._eclipse_quit_watch = _Quitting(app)
        app.installEventFilter(app._eclipse_quit_watch)


class LittleWindow(QWidget):
    own_keys = True  # (its tooltips': Settings changes the main window's)

    def __init__(self, browser, url=None, request=None, profile=None):
        super().__init__(None, Qt.WindowType.Window)
        _watch_for_quitting()
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        if MAC:
            self.setWindowFlag(Qt.WindowType.ExpandedClientAreaHint, True)
            self.setWindowFlag(Qt.WindowType.NoTitleBarBackgroundHint, True)
        linux_frame.dress(self, lights=True)
        self.setAttribute(Qt.WidgetAttribute.WA_ContentsMarginsRespectsSafeArea, False)
        self.browser = browser
        self._appeared = self._closing = False
        self._placed = None  # (where it was put: anywhere else as it closes, you moved it)
        self._own_size = False  # (a popup that asked for a size of its own)
        self.is_popup = request is not None  # (a page's own: a sign-in, mostly)
        self.on_top = False
        self.used = time.monotonic()  # (when you were last in it)
        self.reader = None  # (made the first time you ask for it)
        if not motion.reduced():
            self.setWindowOpacity(0.0)  # (it fades in as it opens: see showEvent)
        self.setWindowTitle("Little Window")
        self.setMinimumSize(380, 320)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        root = ThemedBackground(browser)
        root.setAttribute(Qt.WidgetAttribute.WA_ContentsMarginsRespectsSafeArea, False)
        outer.addWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(4, 0, 4, 4)
        layout.setSpacing(0)

        # Header: [traffic lights] [←][→][⟳] [favicon] site / title ……… [Open][⌄]
        header = self.header = DragArea()
        header.setFixedHeight(40)
        row = QHBoxLayout(header)
        row.setContentsMargins(76 if linux_frame.IN_SIDEBAR else 8, 0, 4, 0)
        row.setSpacing(2)
        self.back_btn = IconButton("ph.arrow-left", "Back (⌘[)", size=CONTROL, icon_size=15)
        self.forward_btn = IconButton("ph.arrow-right", "Forward (⌘])", size=CONTROL, icon_size=15)
        self.reload_btn = IconButton("ph.arrow-clockwise", "Reload (⌘R)", size=CONTROL, icon_size=15)
        for btn, forward in ((self.back_btn, False), (self.forward_btn, True)):
            btn.tip_now = lambda f=forward: self.browser.history_tip(f, self.view) if self.view is not None else ""
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda _pos, b=btn, f=forward: self._history_menu(f).popup(b.mapToGlobal(QPoint(0, b.height() + 4))))
        self.pill = AddressPill(self)
        self.pill.setObjectName("UrlPill")
        self.pill.setProperty("little", True)
        self.pill.setFixedHeight(28)
        self.pill.setMinimumWidth(60)
        self.pill.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.pill.setIconSize(QSize(16, 16))
        self.pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pill.clicked.connect(self.edit_url)
        linux_frame.Held(self.pill)
        inside = QHBoxLayout(self.pill)
        inside.setContentsMargins(0, 0, 4, 0)
        inside.setSpacing(0)
        inside.addStretch(1)
        self.site_btn = IconButton("ph.sliders-horizontal", "Site Settings", size=22, icon_size=14)
        self.copy_btn = IconButton("ph.link", "Copy Link (⇧⌘C)", size=22, icon_size=14)
        for btn in (self.site_btn, self.copy_btn):
            inside.addWidget(btn)
            btn.hide()
        self.url_edit = QLineEdit()
        self.url_edit.setObjectName("LittleUrl")
        self.url_edit.setPlaceholderText("Search or Enter URL…")
        self.url_edit.setFixedHeight(28)
        self.url_edit.returnPressed.connect(self._go)
        self.url_edit.installEventFilter(self)
        self.url_edit.hide()
        self.suggestions = Suggestions(self)
        self.pin_btn = IconButton("ph.push-pin", "Keep on Top of Other Apps", size=CONTROL, icon_size=15)
        self.pin_btn.clicked.connect(self.toggle_on_top)
        self.more_btn = IconButton("ph.dots-three-bold", "Reader, Listen, Ask and More", size=CONTROL, icon_size=17)
        self.more_btn.clicked.connect(self._show_more)
        self.open_btn = QPushButton("Open")
        self.open_btn.setObjectName("LittleOpen")
        self.open_btn.setFixedHeight(CONTROL)
        self.open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_btn.setToolTip("Open in Main Window (⌘O)")
        self.open_btn.clicked.connect(lambda: self.promote())
        self.where_btn = QPushButton()
        self.where_btn.setObjectName("LittleWhere")
        self.where_btn.setFixedSize(22, CONTROL)
        self.where_btn.setIconSize(QSize(10, 10))
        self.where_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.where_btn.setToolTip("Open in Another Space, or in Split View")
        self.where_btn.setAccessibleName("Open in Another Space, or in Split View")
        self.where_btn.clicked.connect(self._choose_where)
        for btn in (self.back_btn, self.forward_btn, self.reload_btn):
            row.addWidget(btn)
        row.addSpacing(4)
        row.addWidget(self.pill, 1)
        row.addWidget(self.url_edit, 1)
        row.addSpacing(4)
        row.addWidget(self.pin_btn)
        row.addWidget(self.more_btn)
        row.addSpacing(4)
        together = QHBoxLayout()
        together.setSpacing(1)
        together.addWidget(self.open_btn)
        together.addWidget(self.where_btn)
        row.addLayout(together)
        layout.addWidget(header)

        # The page, as a rounded card (same look as the main window)
        self.card = QFrame()
        self.card.setObjectName("LittleCard")
        self.card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        self.view = browser.create_view(profile)  # a popup must share its opener's profile
        card_layout.addWidget(self.view)
        self.corners = [Corner(browser, w, self.card) for w in ("tl", "tr", "bl", "br")]
        self.progress = QFrame(self.pill)  # (along the foot of the address, as in the top bar)
        self.progress.setObjectName("ProgressBar")
        self.progress.hide()
        self.toast = QLabel(self.card)
        self.toast.setObjectName("Toast")
        self.toast.hide()
        self._toast_over = QTimer(self, singleShot=True, timeout=self.toast.hide)
        self.find_bar = FindBar(_ThisPage(self), self.card)
        layout.addWidget(self.card, 1)

        view = self.view
        page = view.page()
        self.tab = Tab(url or "")  # (this page, for what's asked about a tab: in no Space, and never saved)
        self.tab.view = view
        # Kept so promote() can disconnect them: once the page moves to the main window, this
        # window is gone and nothing of it may run (lambdas aren't disconnected automatically)
        self._links = [
            view.titleChanged.connect(self._on_title),
            view.urlChanged.connect(self._on_url),
            view.iconChanged.connect(self._on_icon),
            view.loadProgress.connect(self._on_progress),
            view.loadFinished.connect(lambda _ok: (self._on_progress(100), self.find_bar.page_loaded())),
            page.findTextFinished.connect(
                lambda found: self.find_bar.show_result(found.activeMatch(), found.numberOfMatches())),
            page.windowCloseRequested.connect(self.close),
            # A video's full screen button: it goes to a tab of its own, and fills the screen from there
            page.fullScreenRequested.connect(self._full_screen),
            page.newWindowRequested.connect(lambda req: browser.handle_new_window(None, req, page.profile(), page)),
        ]
        if not self.is_popup:  # (a sign-in's pages aren't ones to go back to)
            self._links += browser.follow_visits(self.tab)
        self.back_btn.clicked.connect(lambda: self.view and self.view.back())
        self.forward_btn.clicked.connect(lambda: self.view and self.view.forward())
        self.reload_btn.clicked.connect(lambda: self.view and self.view.reload())
        self.copy_btn.clicked.connect(self.copy_link)
        self.site_btn.clicked.connect(self.site_settings)

        for keys, slot in (("Ctrl+O", self.promote), ("Ctrl+L", self.edit_url), ("Ctrl+W", self.close),
                           ("Ctrl+Shift+C", self.copy_link), ("Ctrl+R", view.reload), ("Ctrl+[", view.back),
                           ("Ctrl+]", view.forward), ("Ctrl+F", self.open_find), ("Ctrl+G", self.find_next),
                           ("Ctrl+Shift+G", lambda: self.find_next(backward=True)),
                           ("Ctrl+=", lambda: self._zoom(1)), ("Ctrl+-", lambda: self._zoom(-1)),
                           ("Ctrl+0", lambda: self._zoom(0)), (READER_KEYS, self.toggle_reader),
                           (LISTEN_KEYS, self.listen), (ASK_KEYS, self.ask)):
            QShortcut(QKeySequence(keys), self).activated.connect(slot)

        self._place(request, url)
        self.theme_changed()
        if request is not None:
            open_in(request, view.page())
        elif url:
            view.load(QUrl(url))
        else:
            QTimer.singleShot(0, self.edit_url)

    # --- Placement & chrome -------------------------------------------------------------------

    def theme_changed(self):
        """The Space's colors, or light and dark."""
        theme = self.browser.theme
        self.setStyleSheet(stylesheet(theme))
        for btn in (self.back_btn, self.forward_btn, self.reload_btn, self.site_btn, self.copy_btn, self.more_btn):
            btn.set_color(theme.text)
        if self.reader is not None:
            self.reader.theme_changed()
        self._show_pin()
        self.where_btn.setIcon(qta.icon("ph.caret-down-bold", color=on_control(theme)))
        for corner in self.corners:
            corner.update()
        self.pill.set_plain(True)
        self._update_header()

    def _place(self, request=None, url=None):
        # Where you last left one, else centered on the main window's screen, like Arc; extra ones cascade so none
        # hides another. A popup that asked for a size (a sign-in, mostly) gets about that, and isn't remembered
        screen = (self.browser.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        width, height = min(WIDTH, int(screen.width() * 0.7)), min(HEIGHT, int(screen.height() * 0.85))
        kept = self.browser.store.settings.get(PLACE_SETTING)
        asked = request.requestedGeometry() if request is not None else QRect()
        corner = None
        if asked.width() >= 100 and asked.height() >= 100:
            self._own_size = True
            width, height = asked.width() + 8, asked.height() + 44
        elif isinstance(kept, list) and len(kept) == 4 and all(isinstance(n, int) for n in kept):
            width, height = kept[2:]
            middle = QPoint(kept[0] + width // 2, kept[1] + height // 2)
            if (there := QGuiApplication.screenAt(middle)) is not None:  # (a display that's still there)
                screen, corner = there.availableGeometry(), QPoint(kept[0], kept[1])
        if not self._own_size and (sized := little_sites.size_for(self.browser.store.settings, url or "")) is not None:
            middle = QRect(corner, QSize(width, height)).center() if corner is not None else None
            width, height = min(sized[0], screen.width()), min(sized[1], screen.height())  # (its site's own size)
            if middle is not None:  # (about where the last one was, though it may be another size)
                corner = QPoint(middle.x() - (width - 1) // 2, middle.y() - (height - 1) // 2)
        width, height = max(width, self.minimumWidth()), max(height, self.minimumHeight())
        if corner is None:
            corner = QPoint(screen.center().x() - width // 2, screen.center().y() - height // 2)
        others = sum(1 for w in self.browser._extra_windows if isinstance(w, LittleWindow))
        offset = 28 * (others % 6)
        self.setGeometry(screens.fit(QRect(corner.x() + offset, corner.y() + offset, width, height),
                                     screen))  # (the cascade kept on screen)

    def _settled(self):
        self._placed = self.geometry()

    def _remember_place(self):
        """Moved or sized since it opened: the next one opens there."""
        at = self.geometry()
        if self._placed is None or at == self._placed or self._own_size or self.isMaximized() or self.isFullScreen():
            return
        settings, width, height = self.browser.store.settings, at.width(), at.height()
        resized, url = at.size() != self._placed.size(), self.tab.url
        if little_sites.size_for(settings, url) is not None:
            # (this size is the site's: other sites' windows stay the size they were)
            kept = settings.get(PLACE_SETTING)
            if isinstance(kept, list) and len(kept) == 4:
                width, height = kept[2:]
            else:
                width, height = WIDTH, HEIGHT
        settings[PLACE_SETTING] = [at.center().x() - (width - 1) // 2, at.center().y() - (height - 1) // 2,
                                   width, height] if (width, height) != (at.width(), at.height()) else \
            [at.x(), at.y(), width, height]
        if resized and not self.is_popup and not self._private():
            little_sites.remember_size(settings, url, at.width(), at.height())
        self.browser.store.schedule_save()

    def _private(self):
        view = self.tab.view
        return view is not None and not sip.isdeleted(view) and view.page().profile().isOffTheRecord()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._appeared:  # Arc's little window: a quick fade in, rising a touch into place
            self._appeared = True
            home = self.pos()

            def step(t):
                self.setWindowOpacity(min(t, 1.0))
                self.move(home.x(), round(home.y() + 14 * (1 - t)))
            motion.animate(self, 0.0, 1.0, step, motion.NORMAL, self._settled, easing=motion.spring())
        linux_frame.lay_out(self)
        if linux_frame.IN_SIDEBAR:
            macos.hide_title_text(self)
            lights = macos.traffic_lights(self)
            if lights:  # center the header on the traffic lights, just to their right
                right, center = lights
                self.header.setFixedHeight(max(round(center * 2), 32))
                self.header.layout().setContentsMargins(round(right + 8), 0, 4, 0)

    def closeEvent(self, event):
        if not self._closing:
            self._remember_place()
            self._put_away_tools()
        # (quitting, it closes at once: kept open to fade, it called the quit off, and Eclipse stayed open)
        if self._closing or motion.reduced() or not self.isVisible() or _Quitting.now:
            view, self.view = self.view, None
            if view is not None and not _Quitting.now:
                self.browser.letting_go.close(view)
            super().closeEvent(event)
            return
        event.ignore()  # a quick fade out first, then closed for real
        self._closing = True
        motion.animate(self, self.windowOpacity(), 0.0, self.setWindowOpacity, motion.FAST, self.close)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        linux_frame.lay_out(self)
        QTimer.singleShot(0, self._place_corners)  # once the card has its new size
        self.suggestions.place()
        self.browser.notifications.relayout()  # (one over this page)
        self._fit_buttons()
        QTimer.singleShot(0, self.fit_pill)

    def _place_corners(self):
        w, h = self.card.width(), self.card.height()
        spots = {"tl": (0, 0), "tr": (w - RADIUS, 0), "bl": (0, h - RADIUS), "br": (w - RADIUS, h - RADIUS)}
        for corner in self.corners:
            corner.move(*spots[corner.which])
            corner.raise_()
        self.find_bar.move(w - self.find_bar.width() - 12, self.find_bar.y() if self.find_bar.isVisible() else FindBar.TOP)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.ActivationChange and self.isActiveWindow():
            self.used = time.monotonic()

    def come_forward(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        macos.activate_app()
        self.activateWindow()

    # --- Kept on top ----------------------------------------------------------------------------

    def toggle_on_top(self):
        """Above every app's windows, or an ordinary window again. This one's only: the next opens as ever."""
        self.on_top = not self.on_top
        if not macos.keep_on_top(self, self.on_top):
            at, there = self.geometry(), self.isVisible()
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, self.on_top)
            self.setGeometry(at)
            if there:
                self.show()  # (a window shows again after its flags change)
        self._show_pin()
        self._say("Kept on top" if self.on_top else "Not kept on top")

    def _show_pin(self):
        theme = self.browser.theme
        self.pin_btn.icon_name = "ph.push-pin-fill" if self.on_top else "ph.push-pin"
        self.pin_btn.set_color(theme.accent_text if self.on_top else theme.text)
        tip = "Stop Keeping on Top" if self.on_top else "Keep on Top of Other Apps"
        self.pin_btn.setToolTip(tip)
        self.pin_btn.setAccessibleName(tip)

    # --- A link from another app, in this one ---------------------------------------------------

    def can_take_a_link(self) -> bool:
        """Not a page's own popup, one you're keeping (on top, playing, being read out), or one whose address you're
        typing."""
        view = self.view
        if view is None or self._closing or self.is_popup or self.on_top or not self.url_edit.isHidden():
            return False
        listen = self.browser.feature("listen")
        reading = listen is not None and listen.listener.active and listen.listener.tab_id == self.tab.id
        return view.page().profile() is self.browser.profile and not view.page().recentlyAudible() and not reading

    def take_link(self, url, otherwise):
        """`url` here, Back going to the page before; unless something's typed in that page (`otherwise`)."""
        answered = []

        def answer(typed):
            if answered:
                return
            answered.append(True)
            if typed or sip.isdeleted(self) or not self.can_take_a_link():
                otherwise()
                return
            self.view.load(QUrl(url))
            self.come_forward()
        if self.view.url().isEmpty():
            answer(False)
            return
        self.view.page().runJavaScript(TYPED, WORLD, answer)
        QTimer.singleShot(ANSWER_MS, lambda: answer(True))  # (a page that's stuck: left as it is)

    # --- Reader, Listen, Ask -------------------------------------------------------------------

    def _its_reader(self):
        if self.reader is None:
            self.reader = LittleReader(self)
            self.browser.emit("reader_made", self.reader)
        return self.reader

    def toggle_reader(self):
        if self.view is None:
            return
        reader = self._its_reader()
        if reader.isVisible():
            reader.close_reader()
        else:
            reader.open_for(self.tab, self.view)

    def listen(self):
        listen = self.browser.feature("listen")
        if self.view is not None and listen is not None:
            listen.listen_in(self._its_reader(), self.toggle_reader)

    def can_ask(self) -> bool:
        claude = self.browser.feature("claude")
        return claude is not None and claude.assistant() is not None

    def ask(self):
        """A question about this page, in the find bar's place."""
        if self.view is None:
            return
        if not self.can_ask():
            self._say("Turn on Claude features (View → Claude Features) to ask about pages", 4000)
            return
        self.find_bar.open(asking=True)

    def fill_more_menu(self, menu):
        act, site = self.browser._act, display_host(self.tab.url)
        page = self.tab.url.startswith(("http://", "https://", "file:"))
        reading = self.reader is not None and self.reader.isVisible()
        act(menu, "ph.book-open", "Close Reader" if reading else "Reader View", self.toggle_reader).setEnabled(page)
        if self.browser.feature("listen") is not None:
            act(menu, "ph.headphones", "Listen to This Page", self.listen).setEnabled(page)
        if self.can_ask():
            act(menu, "ph.chats-circle", "Ask About This Page…", self.ask).setEnabled(page)
        if little_sites.site_key(self.tab.url) and not self.is_popup and not self._private():
            menu.addSeparator()
            always = menu.addAction(f"Always Open {site} as a Tab")
            always.setCheckable(True)
            always.setChecked(little_sites.opens_as_tab(self.browser.store.settings, self.tab.url))
            always.triggered.connect(self.open_as_tabs)
        return menu

    def open_as_tabs(self, on):
        little_sites.set_opens_as_tab(self.browser.store.settings, self.tab.url, on)
        self.browser.store.schedule_save()
        site = display_host(self.tab.url)
        self._say(f"Links to {site} from other apps open as tabs now" if on else
                  f"Links to {site} from other apps open in a Little window again", 4000)

    def _show_more(self):
        self.fill_more_menu(self.browser._menu(self)).popup(
            self.more_btn.mapToGlobal(QPoint(0, self.more_btn.height() + 4)))

    def _put_away_tools(self, moved_to=None):
        """It's closing, or its page is a tab now (`moved_to`)."""
        self.find_bar._cancel()  # (an answer still being written)
        listen = self.browser.feature("listen")
        if listen is not None and moved_to is not None:
            listen.page_moved(self.tab, moved_to)
        elif listen is not None:
            listen.tab_closed(self.tab)  # (nothing goes on talking for a page that's gone)
        if self.reader is not None:
            self.reader.close_reader()

    # --- Header -------------------------------------------------------------------------------

    def _update_header(self):
        view = self.view
        if view is None:
            return
        url = view.url().toString()
        theme = self.browser.theme
        host = display_host(url)
        if url.startswith("https:") and self.browser.certificates.overridden(url):  # (you chose Visit Anyway)
            icon = qta.icon("ph.warning", color=QColor("#ef4444"))
        else:
            icon = storage.favicon(url) or (letter_icon(host, theme.accent) if host else
                                            qta.icon("ph.magnifying-glass", color=_with_alpha(theme.text, 0.55)))
        self.pill.setIcon(icon)
        self.pill.setToolTip((url + unsafe(self.browser, url) + "\n" if url else "") + "Click to edit (⌘L)")
        history = view.history()
        self.back_btn.setEnabled(history.canGoBack())
        self.forward_btn.setEnabled(history.canGoForward())
        self._fit_buttons()
        for btn in (self.open_btn, self.where_btn):
            allow(btn, host, "Open a page first")
        self.fit_pill()

    def _fit_buttons(self):
        """Narrow, Back and Forward are there only with somewhere to go: the address needs the room."""
        for btn in (self.back_btn, self.forward_btn):
            btn.setVisible(self.width() >= NARROW or btn.isEnabled())

    def update_shield(self):
        """(The address is pointed at, or isn't any more: AddressPill.) Its buttons are there while it is."""
        there = self.pill.pointed and self.view is not None and not self.view.url().isEmpty()
        self.copy_btn.setVisible(there)
        self.site_btn.setVisible(there and self.view.url().scheme() in ("http", "https") and native.available())

    def fit_pill(self):
        """The address as there's room for it: the site and the page's title, or pointed at, the whole address. Whose
        site it is always shows: a long one's cut from the left, never the end that says so."""
        view = self.view
        if view is None or sip.isdeleted(self):
            return
        self.pill.ensurePolished()
        url, title = view.url().toString(), (view.title() or "").strip()
        site = dev_label(url).split("/")[0] if is_dev_url(url) else display_host(url)
        if not site:
            self.pill.set_shown(title if url else "Search or Enter URL…", 0)
            return
        rest = _after_site(url) if self.pill.pointed else f" / {title}" if title and title != site else ""
        buttons = [b for b in (self.site_btn, self.copy_btn) if not b.isHidden()]
        room = self.pill.width() - self.pill.text_left() - PILL_PADDING - sum(b.width() for b in buttons)
        metrics = QFontMetrics(self.pill.font())
        labels = site.split(".")
        while len(labels) > site_labels(site) and metrics.horizontalAdvance(".".join(labels)) > room:
            labels.pop(0)  # (whole parts first, as in the top bar: "dash.cloudflare.com" → "cloudflare.com")
        site = ".".join(labels)
        if metrics.horizontalAdvance(site) > room:
            site, rest = metrics.elidedText(site, Qt.TextElideMode.ElideLeft, max(room, 0)), ""
        self.pill.set_shown(metrics.elidedText(site + rest, Qt.TextElideMode.ElideRight, max(room, 0)) if rest else site,
                            len(site))

    def _on_url(self, url):
        if url.adjusted(QUrl.UrlFormattingOption.RemoveFragment) != \
                QUrl(self.tab.url).adjusted(QUrl.UrlFormattingOption.RemoveFragment):
            self.find_bar.forget()
        self.tab.url = url.toString()
        self.tab.changed.emit()
        if self.reader is not None and self.reader.isVisible() and \
                url.adjusted(QUrl.UrlFormattingOption.RemoveFragment) != self.reader.page_url:
            self.reader.close_reader()  # (the page under it went somewhere else)
        self._update_header()

    def _on_title(self, title):
        self.tab.title = title
        self.tab.changed.emit()
        self.setWindowTitle(title or "Little Window")
        self._update_header()

    def _on_icon(self, icon):
        if self.view is not None:
            storage.save_favicon(self.view.url().toString(), icon)
        self._update_header()

    def _on_progress(self, value):
        if value >= 100:
            self.progress.hide()
            self._update_header()
            return
        across = max(self.pill.width() - 2 * LOADING_INSET, 1)
        self.progress.setGeometry(LOADING_INSET, self.pill.height() - LOADING_HEIGHT,
                                  max(int(across * value / 100), 8), LOADING_HEIGHT)
        self.progress.show()
        self.progress.raise_()

    def edit_url(self):
        self.pill.hide()
        self.url_edit.setText(self.view.url().toString() if self.view else "")
        self.url_edit.show()
        self.url_edit.setFocus()
        self.url_edit.selectAll()

    def _end_edit(self):
        self.suggestions.put_away()
        self.url_edit.hide()
        self.pill.show()
        QTimer.singleShot(0, self.fit_pill)

    def eventFilter(self, obj, event):
        if obj is self.url_edit and getattr(self, "view", None) is not None:  # events arrive during setup too
            if event.type() == event.Type.KeyPress and self.suggestions.key(event.key()):
                return True
            if event.type() == event.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
                self._end_edit()
                self.view.setFocus()
                return True
            if event.type() == event.Type.FocusOut:
                self.suggestions.put_away()
                if not self.view.url().isEmpty():
                    self._end_edit()
        return super().eventFilter(obj, event)

    def _go(self):
        text = self.url_edit.text().strip()
        if text and self.view is not None:
            engine = self.browser.store.settings.get("search_engine", "google")
            self.view.load(QUrl(self.suggestions.chosen(text) or go_to(text, engine)))
            self._end_edit()
            self.view.setFocus()

    def _history_menu(self, forward=False):
        menu = self.browser._menu(self)
        self.browser.fill_history_menu(menu, forward, self.view)
        return menu

    def open_find(self):
        if self.view is not None:
            self.find_bar.open()

    def find_next(self, backward=False):
        self.find_bar.find(backward) if self.find_bar.isVisible() else self.open_find()

    def site_settings(self):
        from . import site_settings
        view = self.view
        if view is None:
            return None
        return site_settings.open_for(self.browser, self.tab, QRect(self.pill.mapToGlobal(QPoint(0, 0)), self.pill.size()),
                                      window=self)

    def menu_action(self, text):
        """The main menu's item `text`, chosen (by its keys, most likely) with this window in front: this window's,
        where it has one (True). (Else the main window decides: _menu_for_front.)"""
        view = self.view
        actions = {"Close Tab": self.close, "Open Location…": self.edit_url, "Copy URL": self.copy_link,
                   "Reload": lambda: view.reload(), "Back": lambda: view.back(), "Forward": lambda: view.forward(),
                   "Find…": self.open_find, "Find Next": self.find_next,
                   "Find Previous": lambda: self.find_next(backward=True),
                   "Zoom In": lambda: self._zoom(1), "Zoom Out": lambda: self._zoom(-1),
                   "Actual Size": lambda: self._zoom(0), "Print…": lambda: self.browser.print_page(view),
                   "Reader View": self.toggle_reader, "Listen to This Page": self.listen,
                   "Ask About This Page": self.ask}
        action = actions.get(text)
        if action is None:
            return False
        if view is not None or text == "Close Tab":
            action()
        return True

    def copy_link(self):
        if self.view is not None and not self.view.url().isEmpty():
            QGuiApplication.clipboard().setText(clean_links.for_copy(self.view.url().toString(),
                                                                    self.browser.store.settings))
            self._say("Copied link")

    def _zoom(self, direction):
        if self.view is None:
            return
        self.browser.zoom(direction, self.view)  # (remembered for the site, as in the main window)
        self._say(f"Zoom {round(self.view.zoomFactor() * 100)}%")  # (said here: the main window said it, behind)

    def _say(self, text, ms=1400):
        room = max(self.card.width() - 80, 100)
        shown = self.toast.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, room)
        self.toast.setText(shown)
        self.toast.setToolTip(plain_tip(text) if shown != text else "")
        self.toast.adjustSize()
        self.toast.move((self.card.width() - self.toast.width()) // 2, self.card.height() - self.toast.height() - 16)
        self.toast.show()
        self.toast.raise_()
        self._toast_over.start(ms)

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

    def fill_where_menu(self, menu):
        """Where Open can put it: a Space, or beside the tab you're on."""
        store = self.browser.store
        inside = [store.active_space] if store.active_space is not store.outer_space else []  # (the Constellation you're in)
        for space in [*inside, *store.spaces]:
            name = space.name + ("  (this Space)" if space is store.outer_space and len(store.spaces) > 1 else "")
            menu.addAction(f"Open in {name}").triggered.connect(lambda _=False, s=space: self.promote(space=s))
        menu.addSeparator()
        split = menu.addAction("Open in Split View")
        split.setEnabled(self.browser.room_in_split())
        split.triggered.connect(lambda: self.promote(split=True))
        return menu

    def _choose_where(self):
        self.fill_where_menu(self.browser._menu(self)).popup(
            self.open_btn.mapToGlobal(QPoint(0, self.open_btn.height() + 4)))

    def promote(self, space=None, split=False):
        from .window import page_address
        self.find_bar.dismiss()  # (its highlights don't go with the page)
        view, self.view = self.view, None
        if view is not None and page_address(view):  # (where it's going, if it hasn't got there yet)
            for link in self._links:
                QObject.disconnect(link)
            self._put_away_tools(moved_to=self.browser.adopt_view(view, space, split))
        self.close()

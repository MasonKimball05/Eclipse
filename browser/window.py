# The main window doubles as the controller: it owns the Store (data), the
# web views, and every user action. Sidebar/command bar widgets call into it.

import sys
import time
from collections import OrderedDict

from PyQt6 import sip
from PyQt6.QtCore import QByteArray, QEvent, QRect, Qt, QTimer, QUrl
from PyQt6.QtGui import QAction, QCursor, QDesktopServices, QGuiApplication, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QSplitter, QWidget


from . import brand, clean_links, linux_frame, linux_system, macos, motion, prompts, screens, shortcuts, sidebar_native, storage, webengine
from .adblock import AdBlocker
from .command_bar import CUSTOM_SETTING, CommandBar, use_custom_sites
from .content import ContentFrame
from .downloads import DownloadsWindow
from .letting_go import LettingGo
from .library import LibraryWindow
from .air_traffic import route
from . import little_sites
from .little import LittleWindow, in_one_already_open
from .mini_player import SKIP, MiniPlayer
from .notify import NotificationCenter
from .devmode import DevMode
from .cert_errors import CertificateGuard
from .crash import CrashWatcher, log_exception, logs_dir as crash_logs_dir
from .page_index import PageIndex
from .private import PrivateSession
from .reader import ReaderView
from .external_links import ExternalLinks
from . import features as feature_loader
from .sidebar_edge import SidebarEdge
from .favicons import Favicons
from .floating_sidebar import EDGE as FLOAT_EDGE, SPREAD_SETTING, FloatingSidebar, SpreadSidebar
from .traffic_lights import TrafficLights
from .tab_preview import ASPECT, TabPreview, blank
from .tab_switcher import TabSwitcher
from . import download_library, page_keys, page_menu
# (MainWindow, in parts: each a file of its own)
from .window_backup import Backups
from .window_current_page import CurrentPage
from .window_fullscreen import FullScreen
from .window_layout import COMPACT_SETTING, MIN_SIZE, Layout
from .window_menus import Menus
from .window_organize import TabOrganizing
from .window_page_actions import PageActions
from .window_site import SiteControls
from .window_sleep import TabSleep
from .window_spaces import SpaceEditing
from .passkeys import Passkeys
from .passwords import Passwords
from .permissions import PermissionManager
from .pdf_tabs import PdfTabs
from .peek import PeekOverlay
from .models import display_host, FAVORITES, node_path, ONE_EDITOR, PINNED, Room, Tab, TODAY, walk_tabs
from .settings import SettingsWindow
from .sidebar import COMPACT_WIDTH, Sidebar
from .site_asks import SiteAsks
from .unreachable import UnreachablePages
from .theme import theme_for_space, ThemedBackground
from .webview import DEFAULT_PROFILE, open_in, WebPage
from .window_views import _save_editor, AUTOPLAY_SETTING, DARK_PAGE_BLANK, page_address, WebViews
from .window_audio import Audio
from .window_downloads import PageDownloads
from .window_split import SplitTabs
from .window_switching import SpaceSwitching, SWIPE_SETTLE_MS, UNLOADED_TAB_WAIT_MS

MAC = sys.platform == "darwin"
# Qt maps "Ctrl" to ⌘ on macOS; the physical Control key is "Meta" there
CONTROL = "Meta" if MAC else "Ctrl"
# Whether a page has a field with text typed into it that hasn't been sent (what it showed when it loaded, changed)
TYPED_IN = r"""(() => [...document.querySelectorAll(
  'textarea, input:not([type=hidden]):not([type=password]):not([type=checkbox]):not([type=radio])' +
  ':not([type=submit]):not([type=button])')].some((e) => e.value && e.value !== e.defaultValue) ||
  [...document.querySelectorAll('[contenteditable=""], [contenteditable=true]')].some((e) => e === document.activeElement
    && e.textContent.trim()))()"""
# The menu items about the page or tab you're on: with a Private or Little window in front, they're its own or nothing
PAGE_ITEMS = {"Print…", "Save as PDF…", "Save Page As…", "Share…", "Copy Screenshot", "Save Screenshot of Whole Page",
              "Download Video…", "Copy URL", "Copy as Markdown Link", "Find…", "Find Next", "Find Previous",
              "Toggle Sidebar", "Collapse Sidebar to Icons", "Reload", "Hard Reload", "Zoom In", "Zoom Out",
              "Actual Size", "Reader View", "Developer Tools", "Developer Console", "Back", "Forward",
              "Pin / Unpin Tab", "Add / Remove Favorite", "Add to Constellation", "Clear Today's Tabs", "Put Other Tabs to Sleep",
              "Separate Split View", "Next Tab", "Previous Tab", "Last Tab", "Close Tab", "Open Location…",
              "Next Space", "Previous Space", "Block Ads & Trackers"}
MINI_PLAYER_ITEMS = ("Play / Pause", f"Skip Back {SKIP} Seconds", f"Skip Ahead {SKIP} Seconds", "Next Video",
                     "Back to Video's Tab", "Close Mini Player")
RECENT_PAGES = 12  # (at the bottom of the History menu)
KEEP_RUNNING = "keep_running"  # (closing the window leaves Eclipse open, on a Mac)
PAGE_MIN = 320  # the page's narrowest
SIDEBAR_GAP = 12     # between the sidebar's contents and the page: all of it is the resize edge


def _delete(obj):
    """Free a Qt object now, unless Qt already has (deleteLater may have beaten us to it)."""
    if obj is not None and not sip.isdeleted(obj):
        sip.delete(obj)


MRU_KEPT = 300  # (tabs remembered in the order you last used them, for ⌃Tab)


SAVE_FAILED_GAP_S = 60  # (a save failing every few seconds says so once a minute)


class MainWindow(SpaceSwitching, SplitTabs, PageDownloads, Audio, WebViews, TabOrganizing, Layout, CurrentPage,
                 FullScreen, SiteControls, PageActions, TabSleep, Backups, SpaceEditing, Menus, QMainWindow):
    PAGE_MIN = PAGE_MIN  # (for features laying things out beside the page: the web panel)

    def __init__(self, store, profile):
        super().__init__()
        macos.only_drag_while_held()  # (a page's link flicked and let go: no drag starting after that, stuck)
        self.store = store
        self.profile = profile
        self.theme = theme_for_space(store.active_space)
        self.current_tab: Tab | None = None
        self._left_for_start = None                 # the tab you were on when you went to the start page
        self._mru: list[str] = []                   # tab ids, most recently used first
        self._closed: list[tuple[dict, str]] = []   # (tab data, space id) for ⇧⌘T
        self._extra_windows: list[QWidget] = []     # Little windows and DevTools
        self._recent_downloads: dict[int, list[float]] = {}  # id(page) → when it last started downloads
        self._fullscreen = False  # (a page's video filling the screen: _set_fullscreen)
        self._fullscreen_view = None
        self._state_before_fullscreen = Qt.WindowState.WindowNoState
        self._geometry_before_fullscreen = QByteArray()
        self._rebuild_pending = False
        # Claude, Live Folders, extensions, Easels…: whichever features are here (features.py), each hooked in
        self._hovered_link = ""
        self._shift_alone = False

        self.adblock = AdBlocker(store, self)
        self._shield_timer = QTimer(self, singleShot=True, interval=300, timeout=self._update_shield)
        self.adblock.blocked.connect(lambda _site: self._shield_timer.start())  # coalesce bursts
        self.mini_player = MiniPlayer(self)  # floats a playing video when you switch away from its tab
        self.permissions = PermissionManager(self)  # camera, microphone, screen sharing, location…
        self.passkeys = Passkeys(self)  # signing in with a security key: its PIN, "touch your key"
        self.passwords = Passwords(self)  # saved passwords: filling sign-in forms, offering to save
        self.external_links = ExternalLinks(self)  # links that open other apps: asked about first
        WebPage.external_link = lambda *asked: self.external_links.requested(*asked)
        self.notifications = NotificationCenter(self)  # site notifications and unread badges
        self.devmode = DevMode(self)  # localhost and file pages: console drawer, reload on save
        self.crashes = CrashWatcher(self)  # pages whose renderer crashed get a Reload card
        self.certificates = CertificateGuard(self)  # "This connection isn't private"
        self.pdf_tabs = PdfTabs(self)  # PDFs shown in a tab, and read there
        self.site_asks = SiteAsks(self)  # a site's own sign-in box, and saving to a file you opened with it
        self.unreachable = UnreachablePages(self)  # "Can't find example.com", with Try Again
        self.private = PrivateSession(self)  # ⇧⌘P: windows that remember nothing
        self.page_index = PageIndex(self)  # the text of pages you've read, searchable from ⌘T
        use_custom_sites(store.settings.get(CUSTOM_SETTING, []))  # your own search shortcuts
        self._downloads: DownloadsWindow | None = None
        # What you've downloaded, remembered and searchable, and where it goes (download_library.py)
        self.download_history = download_library.DownloadHistory(parent=self)
        self.download_history.hashed.connect(lambda entry_id: download_library.offer_twin(self, entry_id))
        self._downloading_again: dict[str, str] = {}  # (address → the page it first came from: Download Again)
        self._native_downloads = None  # (the same list, drawn natively: downloads_native.py)
        self._settings: SettingsWindow | None = None
        self._library: LibraryWindow | None = None
        self._page_shot = None   # a whole-page screenshot being taken
        self._keep_closed = 30   # how many closed tabs ⇧⌘T can bring back
        self._printing = None  # (view, printer) while a page prints
        self.traffic_lights = TrafficLights(self)  # with the sidebar, dim until pointed at
        self.floating_sidebar = FloatingSidebar(self)  # the hidden sidebar, out over the page on hover
        self.spread_sidebar = SpreadSidebar(self)  # the one collapsed to icons, spread out on hover

        # The features (after the core's services, which they may use; before the first profile, which they hook)
        self.features = feature_loader.load(self)

        # One browser profile per name; Spaces can pick their own (separate logins)
        self._profiles = {}
        self._register_profile(DEFAULT_PROFILE, profile)

        if MAC:
            # Arc-style chrome: no title bar, the traffic lights sit inside the sidebar
            self.setWindowFlag(Qt.WindowType.ExpandedClientAreaHint, True)
            self.setWindowFlag(Qt.WindowType.NoTitleBarBackgroundHint, True)
        if linux_frame.HERE:
            linux_frame.dress(self)
            self.setMenuBar(linux_frame.NoBar(self))
            QShortcut(QKeySequence("F10"), self, lambda: linux_frame.open_menus(self, self.sidebar.menu_btn))
        self.setAttribute(Qt.WidgetAttribute.WA_ContentsMarginsRespectsSafeArea, False)
        self.setMinimumSize(*MIN_SIZE)

        root = ThemedBackground(self)
        root.setObjectName("Root")
        root.setAttribute(Qt.WidgetAttribute.WA_ContentsMarginsRespectsSafeArea, False)
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)

        self.sidebar = Sidebar(self)
        if sidebar_native.wanted(store):  # (once the window's made: its rebuild needs the features)
            QTimer.singleShot(0, lambda: self.sidebar.use_native(True))
        self.content = ContentFrame(self)
        self.content.setMinimumWidth(PAGE_MIN)  # (the page, however much opens beside it: see _fit_minimum)
        self.reader = ReaderView(self, self.content)  # ⌥⌘R, over the page
        content_wrap = self.content_wrap = QWidget()  # (the page, and anything beside it: Ask About This Page)
        self.content_layout = QHBoxLayout(content_wrap)
        self.content_layout.setSpacing(SIDEBAR_GAP)
        self.content_layout.addWidget(self.content, 1)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("SidebarSplitter")
        # The sidebar's edge: drag to resize, double-click to reset. It's the whole gap between the sidebar's
        # contents and the page (the sidebar has no margin on that side), so wherever the sidebar looks like it
        # ends, that's where it takes hold.
        self.splitter.setHandleWidth(SIDEBAR_GAP)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.sidebar)
        self.splitter.addWidget(content_wrap)
        if self.sidebar_on_right:
            self.splitter.insertWidget(1, self.sidebar)
        self.splitter.setStretchFactor(self._content_index, 1)
        if store.settings.get(COMPACT_SETTING):
            self.sidebar.set_compact(True)  # (collapsed to its icons, as you left it)
        self._set_sidebar_size(COMPACT_WIDTH if self.sidebar.compact else store.settings["sidebar_width"])
        self.splitter.splitterMoved.connect(self._on_splitter_moved)
        self._dress_handle()
        root_layout.addWidget(self.splitter)
        self.setCentralWidget(root)
        self.letting_go = LettingGo(self)

        self.content.find_bar.room_changed.connect(lambda: self.notifications.relayout(glide=True))
        self.peek = PeekOverlay(self, root)
        self.command_bar = CommandBar(self, root)
        self.tab_switcher = TabSwitcher(self, root)
        self.sidebar_edge = SidebarEdge(self)  # (the resize edge, on the page's edge)
        self.tab_preview = TabPreview(self)
        self.thumbnails: OrderedDict[str, object] = OrderedDict()  # tab id → a small picture of its page
        self._places: dict[str, tuple] = {}  # tab id → (how far along its Back and Forward, address): its last visit kept

        self.sidebar.setVisible(store.settings.get("sidebar_visible", True))
        self._update_content_margins()
        # A page is drawn by the GPU, and the first one in a window has Qt remake the window's surface for it (from
        # plain pixels to Metal): every widget in it hid and showed again, and the window jumped, on the first tab
        # you opened after a launch (which opens on no tab). A tiny Qt Quick view, there from the start, has the
        # window made that way before it's ever shown. Without Qt Quick (a build that left it out), only the jump's
        # back: 26.1.3.0 and 26.1.3.1 shipped without it and wouldn't open at all.
        try:
            from PyQt6.QtQuickWidgets import QQuickWidget
        except ImportError:
            self._gpu_surface = None
        else:
            self._gpu_surface = QQuickWidget(root)
            self._gpu_surface.hide()  # (never seen: being in the window is enough)
        self.emit("ready")  # (the features: the window's there now)

        store.structure_changed.connect(self._schedule_rebuild)
        store.save_failed.connect(self._save_failed)
        # Icons for tabs that haven't loaded yet (pinned tabs, Favorites…), looked for a moment after start
        self.favicons = Favicons(self, profile.httpUserAgent())
        self.favicons.fetched.connect(self._icon_fetched)
        self._icons_wanted = QTimer(self, singleShot=True, interval=1500, timeout=self._want_icons)
        store.structure_changed.connect(self._icons_wanted.start)
        self._icons_wanted.start()
        QApplication.instance().focusChanged.connect(self._on_focus_changed)
        # macOS switching between light and dark: the window crossfades into its new colors
        QGuiApplication.styleHints().colorSchemeChanged.connect(
            lambda _: motion.crossfade(self.centralWidget(), self.centralWidget(), self.apply_theme, ms=280))
        # …and asked for more contrast, or for less motion
        asked = QGuiApplication.styleHints().accessibility()
        asked.contrastPreferenceChanged.connect(self.apply_theme)
        asked.motionPreferenceChanged.connect(motion.forget)
        self.apply_theme()
        # The native macOS menu bar is slow to build (~150 ms), so draw the window first
        QTimer.singleShot(0, self._build_menus)
        self.page_keys = page_keys.install(self)  # (a page has most shortcuts' keys first, as in Chrome)
        self.apply_keep_running()
        QApplication.instance().applicationStateChanged.connect(self._app_state_changed)

        screens.reopen(self, store.window_geometry)

        self._archive_timer = QTimer(self, interval=15 * 60 * 1000, timeout=self.archive_stale_tabs)
        self._archive_timer.start()
        self.saving_minutes = None  # (Low Power Mode's shorter wait before idle tabs sleep: power_saver.py)
        self._sleep_timer = QTimer(self, interval=60 * 1000, timeout=self.sleep_idle_tabs)
        self._sleep_timer.start()
        # Like Arc, a launch opens on your Space's colors, not on whatever you had open last: every tab's in
        # the sidebar, asleep, for when you want it. (Switching Spaces still brings back each one's tab.)
        last = self.store.find_tab(self.store.active_space.active_tab_id)
        # It (and any Split View it's in) isn't archived for being idle while nothing's open: it's still
        # "the tab you were on", until you open something
        self._kept_from_launch = (self.store.split_of(last) or [last]) if last is not None else []
        self._show_nothing()
        self.archive_stale_tabs()

        # Watch for Shift anywhere (including inside web pages) for link previews
        QApplication.instance().installEventFilter(self)

    # --- Features (features.py) -------------------------------------------------------------

    def feature(self, name):
        """A feature by name, or None if it isn't here."""
        return self.features.get(name)

    def emit(self, hook, *args):
        """Tell every feature something (a Feature hook)."""
        for feature in list(self.features.values()):
            try:
                getattr(feature, hook)(*args)
            except Exception as error:
                if hook != "shutdown":
                    raise
                log_exception(type(error), error, error.__traceback__)  # (the others still get to finish up)

    def site_asked(self, page, what, answer, origin=None):
        """A page (or a frame in it, of `origin`) asked for something, or was given it: for the privacy report."""
        url = origin or page.url()
        if url.scheme() in ("http", "https") and not page.profile().isOffTheRecord():
            self.emit("site_asked", url.host(), what, answer)

    def gather(self, hook, *args) -> list:
        """What every feature has to add (a Feature hook that returns a list)."""
        found = []
        for feature in list(self.features.values()):
            found += getattr(feature, hook)(*args) or []
        return found

    def first(self, hook, *args):
        """The first feature's answer that isn't None."""
        for feature in list(self.features.values()):
            answer = getattr(feature, hook)(*args)
            if answer is not None:
                return answer
        return None

    # --- The window's own events (its theme and layout: window_layout.py) ------------------------------

    def _save_failed(self, error):
        now = time.monotonic()
        if now - getattr(self, "_said_save_failed", -SAVE_FAILED_GAP_S) >= SAVE_FAILED_GAP_S:  # (once in a while)
            self._said_save_failed = now
            self.toast(f"Couldn't save your tabs: {error}")

    def _update_shield(self):
        self.sidebar.update_shield()  # (a method, not a lambda holding the window: see permissions.PermissionPrompt)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.command_bar.setGeometry(self.centralWidget().rect())
        if self.command_bar.native is not None and self.command_bar.native.shown:
            self.command_bar._place_panel()  # (Qt's own isn't shown, so it isn't told it's another size)
        if self.peek.isVisible():
            self.peek.setGeometry(self.centralWidget().rect())
        if self.floating_sidebar.active:
            self._place_floating_sidebar()
        elif self.spread_sidebar.active:
            self.spread_sidebar.place()
        elif self.sidebar_on_right:
            self.place_traffic_lights()  # (the sidebar's edge, where they are, moved with the window's)
        self.notifications.relayout()
        linux_frame.lay_out(self)

    def setWindowTitle(self, title):
        super().setWindowTitle(title)
        if getattr(self, "traffic_lights", None) is not None:
            self.traffic_lights.keep()  # (a new title has macOS lay the lights out again)

    def isActiveWindow(self) -> bool:
        """The one you're using: with ⌘T's own panel up over it, too, which has the keyboard then (command_native.py)."""
        if super().isActiveWindow():
            return True
        bar = getattr(self, "command_bar", None)
        return bar is not None and bar.native is not None and bar.native.shown and \
            QApplication.applicationState() == Qt.ApplicationState.ApplicationActive

    def changeEvent(self, event):
        super().changeEvent(event)
        kind = event.type()
        if kind == QEvent.Type.ActivationChange:
            self.traffic_lights.activity()
        elif kind == QEvent.Type.WindowStateChange:  # (out of full screen: macOS lays the lights out anew)
            if self._fullscreen and event.oldState() & Qt.WindowState.WindowFullScreen and not self.isFullScreen():
                # (the green button, under a video that filled the screen: the video's page comes out of it too)
                self._state_before_fullscreen &= ~Qt.WindowState.WindowFullScreen
                self._leave_page_fullscreen()
            QTimer.singleShot(0, self.place_traffic_lights)
            QTimer.singleShot(800, self.place_traffic_lights)  # (and again once its animation's over)
            for ms in (0, 800):  # (the top row back beside the lights, or up top in full screen)
                QTimer.singleShot(ms, self._align_sidebar_row)
            QTimer.singleShot(800, lambda: not sip.isdeleted(self) and self._float_if_empty())  # (out of full screen)

    def showEvent(self, event):
        super().showEvent(event)
        if MAC:
            macos.hide_title_text(self)  # otherwise the page title is drawn over the sidebar
            QTimer.singleShot(0, self.place_traffic_lights)  # (now that there are native buttons to place)
            self.sidebar.align_with_traffic_lights()
        elif linux_frame.HERE:
            linux_frame.lay_out(self)
            QTimer.singleShot(0, self.place_traffic_lights)
            self.sidebar.align_with_traffic_lights()
        if getattr(self, "floating_sidebar", None) is not None:
            self.floating_sidebar.resume()

    # Empty areas of the chrome drag the window, since there is no title bar
    def mousePressEvent(self, event):
        if linux_frame.HERE:
            linux_frame.press(self, event)
        elif event.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()

    def mouseMoveEvent(self, event):
        if linux_frame.HERE:
            linux_frame.drag(self, event)

    def mouseDoubleClickEvent(self, event):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    # --- Web views -----------------------------------------------------------------------

    def _extend_context_menu(self, view, menu, request):
        tab = next((t for t in self.store.all_tabs() if t.view is view), None)
        selected = " ".join(request.selectedText().split())
        if selected and not request.misspelledWord():  # (a typo's corrections stay first, as in any Mac app)
            self._selection_actions(view, menu, selected)
        self.emit("page_menu", menu, request, view, tab)
        link = request.linkUrl()
        copy_link = webengine.copy_link_action(view.page())
        if link.isValid() and copy_link in menu.actions():  # copied without its tracking tags
            clean_copy = page_menu.menu_item(QAction("Copy Link", menu), "link more", "ph.link")
            clean_copy.triggered.connect(lambda _=False, u=bytes(link.toEncoded()).decode(): QGuiApplication.clipboard()
                                         .setText(clean_links.for_copy(u, self.store.settings)))
            menu.insertAction(copy_link, clean_copy)
            menu.removeAction(copy_link)
        if link.isValid() and link.scheme() in ("http", "https"):
            private = page_menu.menu_item(QAction("Open Link in Private Window", menu), "link", "ph.ghost")
            private.triggered.connect(lambda _=False, u=link.toString(): self.private.new_window(u))
            menu.addAction(private)
        page_menu.arrange(menu, view.page(), getattr(view.window(), "notice_theme", None) or self.theme,
                          misspelled=bool(request.misspelledWord()), field=request.isContentEditable())

    def _selection_actions(self, view, menu, selected):
        """Right-clicking selected text: the features' (ask about it, translate it), then look it up, at the top
        of the menu."""
        short = selected if len(selected) <= 28 else selected[:26].rstrip() + "…"
        first = menu.actions()[0] if menu.actions() else None
        added = self.gather("selection_menu", menu, view, selected)
        if sys.platform == "darwin" and len(selected.split()) <= 3 and len(selected) <= 40:  # a word or a term: the Mac's own Dictionary
            action = page_menu.menu_item(QAction(f"Look Up “{short}” in Dictionary", menu), "selection", "ph.book-open")
            action.triggered.connect(lambda: QDesktopServices.openUrl(
                QUrl("dict://" + QUrl.toPercentEncoding(selected).data().decode())))
            added.append(action)
        for action in added:
            action.setText(action.text().replace("&", "&&"))
            if not action.property("part"):
                page_menu.menu_item(action, "selection")
            menu.insertAction(first, action) if first else menu.addAction(action)
        if added and first:
            menu.insertSeparator(first)

    # --- Audio ---------------------------------------------------------------------------------

    def _ctrl_tab(self, direction):
        """⌃Tab: recent tabs (Arc's way, with the switcher) or plain sidebar order, per Settings."""
        if self.store.settings.get("ctrl_tab", "recent") == "recent":
            self.tab_switcher.step(direction)
        else:
            self.visible_tab_step(direction)

    def reload_tabs(self, tabs):
        """Reload the open ones (a folder's): tabs that aren't loaded load fresh when you go to them anyway."""
        reloaded = 0
        for tab in tabs:
            if webengine.is_page(tab.view) and not self.is_sleeping(tab):
                tab.view.reload()
                reloaded += 1
        self.toast(f"Reloaded {reloaded} tab{'s' if reloaded != 1 else ''}" if reloaded
                   else "None of these tabs are open")

    def handle_new_window(self, source_tab, request, profile=None, page=None):
        if request.requestedUrl().scheme() in ("note", "easel", "article"):
            return  # (a web page doesn't get to open your notes, easels or kept articles)
        opener = source_tab.view.url().scheme() if source_tab is not None and webengine.is_page(source_tab.view) else ""
        if request.requestedUrl().scheme() in ("pbext", "file") and opener not in ("pbext", "file"):
            return  # (nor an extension's own pages or your files: kept as a tab, it'd load later as if you'd opened it)
        # The new page must share the opener's profile (and so its logins)
        if source_tab is not None and webengine.is_page(source_tab.view):
            page = source_tab.view.page()
            profile = page.profile()
        profile = profile or self.profile
        if webengine.opens_dialog(request):
            # window.open() popups (sign-in flows etc.) go to a Little window
            self._track(LittleWindow(self, request=request, profile=profile)).show()
            return
        chosen = page_menu.asked_for(page) if page is not None else ""  # (from its right-click menu)
        if chosen == "little":
            self._track(LittleWindow(self, request=request, profile=profile)).show()
            return
        loc = source_tab is not None and self.store.locate(source_tab)
        if (chosen != "tab" and loc and loc[0] in (PINNED, FAVORITES) and webengine.opens_in_front(request)
                and self.store.settings.get("peek_enabled", True)):
            # Arc's Peek: links out of pinned tabs and favorites float over the page
            self.peek.open(profile, request=request)
            return
        tab = Tab(request.requestedUrl().toString())
        tab.came_from = page.url().toString() if page is not None else source_tab.url if source_tab is not None else ""
        # In the opener's Space (it may be a page in another Space, loading in the background)
        located = self.store.locate(source_tab) if source_tab is not None else None
        space = located[1] if located and located[1] is not None else self.store.active_space
        self.store.add_tab(tab, TODAY, space, 0)
        # (only for a page with an address of its own: window.open() with none, or about:blank, is filled in by its
        # opener, which needs it in its own profile, as a sign-in pop-up does)
        own = self.profile_for_tab(tab) if request.requestedUrl().scheme() in ("http", "https") else profile
        # The Space it's in signs in with another profile than the page it came from (the web panel's, a Peek over a
        # Favorite, a Little window): opened there afresh, not in the opener's (its sign-ins in the wrong Space, then
        # another account, or none, once it slept or Eclipse restarted)
        tab.view = self.create_view(profile if own is profile else own)
        self._wire(tab, tab.view)
        self.content.stack.addWidget(tab.view)
        if own is profile:
            open_in(request, tab.view.page())
        else:
            tab.view.load(request.requestedUrl())
        if chosen == "tab":  # (you stay where you are, told where it went; Back from it comes back here)
            in_peek = self.peek.view is not None and self.peek.view.page() is page
            tab.opened_from = self.current_tab if in_peek else source_tab
            self.notifications.tab_opened(tab, webengine.view_of(page))
        elif not webengine.opens_behind(request):
            self.activate_tab(tab)

    def _track(self, window):
        self._extra_windows.append(window)
        window.destroyed.connect(lambda: self._extra_windows.remove(window) if window in self._extra_windows else None)
        return window

    # --- Downloads & yt-dlp --------------------------------------------------------------------

    def assistant(self, other=False):
        """Who answers questions (features.py: Claude's), or None."""
        claude = self.feature("claude")
        return claude.assistant(other) if claude is not None else None

    def assistant_name(self, ai) -> str:
        claude = self.feature("claude")
        return claude.assistant_name(ai) if claude is not None else ""

    # --- Toasts ----------------------------------------------------------------------------------

    def toast(self, text, action=None, label="Undo"):
        self.content.show_toast(text, action, label)

    # --- Tabs ------------------------------------------------------------------------------

    def activate_tab(self, tab):
        loc = self.store.locate(tab)
        if loc is None:
            return
        self._kept_from_launch = []
        self.notifications.tab_seen(tab)
        if self._fullscreen and (tab.view is None or tab.view is not getattr(self, "_fullscreen_view", None)):
            # (another tab: the video filling the screen gives way, or that tab filled it with no sidebar or way out
            # but Esc)
            self._leave_page_fullscreen()
        _, space = loc
        if space is not None and space.id != self.store.active_space_id:
            self._set_active_space(space)
        previous = self.current_tab
        if previous is not tab:
            self.content.find_bar.dismiss()  # (while the page you're leaving is still the current one)
            if self.peek.isVisible():
                self.peek.close_peek(animate=False)  # (another tab: the old one's Peek doesn't stay over it)
        if previous is not tab and previous is not None:
            self._note_scroll(previous)  # (to put it back if it sleeps, or after a restart)
        wanted = self.store.settings.get("tab_previews", True) or self.store.settings.get("ctrl_tab", "recent") == "recent"
        if (previous is not tab and webengine.is_page(previous and previous.view) and previous.view.isVisible()
                and wanted):
            # A thumbnail of the page you're leaving, for the ⌃Tab switcher and tab previews
            left = getattr(self, "_left_picture", None)
            if left is not None and left[0] == previous.id:
                whole = left[1]
            else:
                # (only the top, 16:10, is ever shown, in previews and ⌃Tab: grabbing just that takes a quarter less)
                width = previous.view.width()
                whole = previous.view.grab(QRect(0, 0, width, min(previous.view.height(), round(width * ASPECT))))
            small = whole.scaledToWidth(520, Qt.TransformationMode.SmoothTransformation)  # (260 points: sharp in a preview)
            if not blank(small):  # (left before it had drawn: its icon, or its last picture, says more than a black card)
                self.thumbnails[previous.id] = small
                self.thumbnails.move_to_end(previous.id)
                self._trim_thumbnails()
        if tab.notified:
            tab.notified = False
            tab.changed.emit()
        self.mini_player.release(tab)  # coming back to the tab the mini player was showing
        if self.floating_sidebar.kept:
            self.floating_sidebar.kept = False  # (a tab's open: the hidden sidebar goes when the pointer does)
        view = self._ensure_view(tab)
        self._stamp_on_screen()  # (the tab you're leaving was in use until now, not since you opened it)
        self.current_tab = tab
        tab.last_active = time.time()
        self.store.active_space.active_tab_id = tab.id
        if tab.id in self._mru:
            self._mru.remove(tab.id)
        self._mru.insert(0, tab.id)
        del self._mru[MRU_KEPT:]  # (every tab ever looked at, closed or not, otherwise)

        # (not a Favorite's made in another Space: shown here, that Space's tab came along beside it, and clicking into
        # it took the window back there. Here, the Favorite alone)
        split = self.store.split_here(tab)
        for shown in split or [tab]:
            self.mini_player.release(shown)  # a split partner floating in the mini player comes back too
            self._wake(shown)
            self.crashes.tab_shown(shown)  # its page crashed while you were away
        if split:
            for other in split:
                self._ensure_view(other)
            self.content.show_split(split, tab)
        else:
            self.content.show_view(view)
        for shown in split or [tab]:
            self.permissions.flush(shown.view)  # anything it asked for while you weren't looking
        self.external_links.view_shown()  # (a card asking to open an app shows only over its own page)
        self.passkeys.view_shown()  # (and a security key's card)
        self.passwords.view_shown()
        if not self.command_bar.isVisible() and not view.hasFocus():
            view.setFocus()
        self.setWindowTitle(tab.label)
        self.sidebar.update_selection()
        self.sidebar.update_nav()
        self.store.schedule_save()
        self.devmode.update_for_current()
        self.emit("tab_shown", tab)
        if not self.reader.is_open_for(tab):
            self.reader.close_reader()
        if previous is not tab:
            self.mini_player.left_tab(previous)
            self.emit("tab_left", previous)
        self._prepare_soon()

    def _show_nothing(self):
        if isinstance(self.store.active_space, Room):  # (inside a Constellation there's always its own page)
            self.activate_tab(self.store.active_space.front)
            return
        if self.peek.isVisible():
            self.peek.close_peek(animate=False)
        # The tab you're leaving, as activate_tab sees to it: in use until now, and where you'd scrolled to. Not, a
        # tab read for an hour before a new (empty) Space went to sleep a minute later, and back at its top
        previous = self.current_tab
        if previous is not None:
            self._note_scroll(previous)
            self._stamp_on_screen()
        self.current_tab = None
        self.content.show_view(None)
        self.permissions.flush(None)
        for cards in (self.external_links, self.passkeys, self.passwords):
            cards.view_shown()  # (a card over the page left goes with it, and is back when it is)
        self.reader.close_reader()
        self.devmode.update_for_current()
        self.emit("tab_shown", None)
        self.setWindowTitle(brand.NAME)
        self.sidebar.update_selection()
        self.sidebar.update_nav()
        if previous is not None:
            self.mini_player.left_tab(previous)  # (a video playing in it goes to the mini player, as for any tab)
            self.emit("tab_left", previous)
        self._float_if_empty()

    def show_start_page(self):
        """The start page (⇧⌘H) with your tabs left open. Again, back to the tab you were on."""
        if self.current_tab is None:
            tab = self._left_for_start
            if tab is not None and any(t is tab for t in self.store.visible_tabs()):
                self.activate_tab(tab)
            return
        if isinstance(self.store.active_space, Room):
            self.activate_tab(self.store.active_space.front)
            return
        self._left_for_start = self.current_tab
        if self._fullscreen:
            self._leave_page_fullscreen()
        self.content.find_bar.dismiss()  # (while its page is still the current one)
        self._show_nothing()
        self.store.active_space.active_tab_id = None  # (coming back to this Space, it's where you left it: here)
        self.store.schedule_save()

    def _float_if_empty(self, tries=3):
        """No tab open and the sidebar hidden: it comes out over the page, as if pointed at, and stays (there's
        nothing to hide it for). Not in full screen, where a hidden sidebar is meant to keep out of the way."""
        if self.current_tab is not None or self._fullscreen or self.isFullScreen():
            return
        if self.floating_sidebar.active:  # (still out from picking the tab that just closed: it stays now)
            self.floating_sidebar.keep(True)
            return
        if not self.sidebar.isHidden():
            return
        if not self.isVisible():  # (still starting up: once the window's there)
            if tries:
                QTimer.singleShot(300, lambda: self._float_if_empty(tries - 1))
            return
        self.floating_sidebar.keep(True)

    def _activate_fallback(self, beside=()):
        """After the tab you were on goes: one that was `beside` it in Split View, or the last you were on."""
        visible = self.store.visible_tabs()
        left = [t for t in beside if any(t is v for v in visible)]
        if left:  # (on screen already. The one you were on last, if you'd clicked into any)
            self.activate_tab(min(left, key=lambda t: self._mru.index(t.id) if t.id in self._mru else len(self._mru)))
            return
        for tab_id in self._mru:
            tab = self.store.find_tab(tab_id)
            if tab in visible and tab.view is not None:
                self.activate_tab(tab)
                return
        self._show_nothing()

    def open_url(self, url, background=False):
        room, feature = self.store.room(url.removeprefix("constellation:")), self.feature("constellations")
        if room is not None and feature is not None:
            feature.enter_front(room)  # (never a tab: it's where that Constellation is)
            return room.front
        tab = Tab(url)
        self.store.add_tab(tab, TODAY, self.store.active_space, 0)
        if background:
            self._ensure_view(tab)
        else:
            self.activate_tab(tab)
        return tab

    def navigate_current(self, url):
        if self._current_view() is None:  # nothing open, or a note (which can't load pages)
            self.open_url(url)
            return
        self._ensure_view(self.current_tab, load=False).load(QUrl(url))

    def ask_close_tab(self, tab=None):
        """You closed a tab yourself (⌘W, its ×, a middle click): closed, unless a feature asks first."""
        tab = tab or self.current_tab
        if tab is not None and not self.first("hold_close", tab, lambda: self.close_tab(tab)):
            self.close_tab(tab)

    def close_tab(self, tab=None):
        tab = tab or self.current_tab
        loc = tab and self.store.locate(tab)
        if not loc:
            return
        kind, space = loc
        was_current = tab is self.current_tab
        beside = [t for t in self.store.split_here(tab) or () if t is not tab]
        self.tab_preview.dismiss()
        self.store.remove_from_split(tab)
        if kind == TODAY:
            self._note_scroll(tab)  # (⇧⌘T brings it back where you'd got to, not where you were the time before)
        self._destroy_view(tab)
        self.emit("tab_closed", tab)
        if kind == TODAY:
            # (and where it was: ⇧⌘T puts it back in its folder, in its place, the folder too if it went with it)
            self._closed.append((tab.to_dict(), space.id, node_path(space.today, tab, leaving=(tab,))))
            del self._closed[:-self._keep_closed]
            self.store.remove_tab(tab)
        else:
            # Arc: closing a pinned tab or favorite just unloads it and resets it to its home URL
            if tab.home_url and tab.url != tab.home_url:
                tab.url, tab.title = tab.home_url, ""
            tab.unread = None  # (its page is gone: nothing tells its count any more, so it stayed, Dock's too)
            tab.changed.emit()
            self.notifications.update_dock()
            self.store.schedule_save()
        if was_current:
            self._activate_fallback(beside)
        elif self.content.splitting and self.current_tab is not None:
            self.activate_tab(self.current_tab)  # lay the remaining panes out again
        else:
            self.sidebar.update_selection()

    def _remove_view(self, tab):
        """A tab that's going for good (not just unloaded): its page, and the features hear it's gone."""
        self._destroy_view(tab)
        self.emit("tab_closed", tab)

    def delete_tab(self, tab):
        was_current = tab is self.current_tab
        beside = [t for t in self.store.split_here(tab) or () if t is not tab]
        self.store.remove_from_split(tab)
        self._remove_view(tab)
        self.store.remove_tab(tab)
        if was_current:
            self._activate_fallback(beside)
        else:
            self._relayout_split()

    def open_editor(self, url):
        """The tab a note, board or Constellation is open in (from the Library, say), or None: go to that one, never a
        second editor on the same file, where the one saved last wrote over the other's changes."""
        return next((t for t in self.store.all_tabs() if t.url == url), None) if url.startswith(ONE_EDITOR) else None

    def reopen_closed_tab(self, index=-1, activate=True):
        """Bring back the last tab you closed (or the one at `index` in the closed list)."""
        if not self._closed:
            return
        data, space_id, *where = self._closed.pop(index)
        url = data.get("url") or ""
        if (already := self.open_editor(url)) is not None:
            if activate:
                self.activate_tab(already)
            return
        tab = Tab.from_dict(data)
        space = self.store.space(space_id)
        if space is not None and where and where[0]:
            self.store.put_back(space, where[0], tab)  # (where it was, in its folder)
        else:  # (the Space has gone since: on top of the one you're in)
            self.store.add_tab(tab, TODAY, space or self.store.active_space, 0)
        if activate:
            self.activate_tab(tab)

    def _fill_recently_closed(self, menu):
        menu.clear()
        if not self._closed:
            menu.addAction("Nothing closed yet").setEnabled(False)
            return
        for i in range(len(self._closed) - 1, max(len(self._closed) - 16, -1), -1):
            data = self._closed[i][0]
            url = QUrl(data.get("url", ""))
            where = display_host(url.toString()) + url.path().rstrip("/")  # never loaded: no title, so where it was
            title = (data.get("title") or where or "Untitled").replace("&", "&&")
            icon = storage.favicon(data.get("url", "")) or QIcon()
            entry = self._closed[i]  # by identity: the list may change before the click
            menu.addAction(icon, title[:70], lambda e=entry: e in self._closed and
                           self.reopen_closed_tab(self._closed.index(e)))
        menu.addSeparator()
        menu.addAction("Clear This List", self._closed.clear)

    def _fill_recent_pages(self, menu):
        """The bottom of the History menu, as Safari's: the pages you've been to lately, newest first (a click
        opens one in a new tab). Not in a private window's: those were never kept."""
        for action in menu.actions():
            if action.property(shortcuts.DYNAMIC):
                menu.removeAction(action)
                action.deleteLater()
        pages = self.store.history[:RECENT_PAGES]
        if not pages:
            return
        line = menu.addSeparator()
        line.setProperty(shortcuts.DYNAMIC, True)
        heading = menu.addAction("Recently Visited")
        heading.setEnabled(False)
        heading.setProperty(shortcuts.DYNAMIC, True)
        for entry in pages:
            title = (entry.get("title") or display_host(entry["url"]) or entry["url"]).replace("&", "&&")
            item = menu.addAction(storage.favicon(entry["url"]) or QIcon(), title[:70],
                                  lambda url=entry["url"]: self.open_url(url))
            item.setToolTip(entry["url"])
            item.setProperty(shortcuts.DYNAMIC, True)

    def move_tab(self, node, kind, index=None, folder=None):
        loc = self.store.locate(node)
        self.store.move_tab(node, kind, None if kind == FAVORITES else self.store.active_space, index, folder)
        if isinstance(node, Tab) and loc and loc[0] == TODAY and kind == PINNED:
            self.emit("tab_pinned", node)
        for tab in [node] if isinstance(node, Tab) else list(walk_tabs(node.children)):
            self._profile_follows(tab)

    def move_tabs(self, tabs, kind, index=None, folder=None):
        """Several picked tabs dropped together: in their order, where the drop line was."""
        self.sidebar.clear_marks()
        space = None if kind == FAVORITES else self.store.active_space
        dest = folder.children if folder is not None and kind != FAVORITES else self.store.tab_list(kind, space)
        moving = {id(t) for t in tabs}
        # They go in before whatever was under the drop line (that isn't one of them), or at the end
        anchor = next((n for n in dest[index:] if id(n) not in moving), None) if index is not None else None
        last = None
        for tab in tabs:
            if self.store.locate(tab):
                at = next((i for i, n in enumerate(dest) if n is anchor), None) if anchor is not None else None
                if anchor is not None and at is None:
                    # (the anchor was a Today folder of only these tabs, gone once they'd left it: the rest go after
                    # the ones moved so far. Looked for regardless, it stopped there, the rest left where they were)
                    at = next((i + 1 for i, n in enumerate(dest) if n is last), None)
                self.move_tab(tab, kind, at, folder)
                last = tab

    # --- Tabs by position (folders, pins and the tab menus: window_organize.py) --------------------------

    def visible_tab_step(self, step):
        tabs = self.store.visible_tabs()
        if not tabs:
            return
        i = tabs.index(self.current_tab) if self.current_tab in tabs else -1
        self.activate_tab(tabs[(i + step) % len(tabs)])

    def select_tab_number(self, n):
        tabs = self.store.visible_tabs()
        if tabs:
            self.activate_tab(tabs[-1] if n == 9 else tabs[min(n, len(tabs)) - 1])

    def go_home(self, tab):
        """Back to the page a pinned tab or favorite was pinned at."""
        self.activate_tab(tab)
        if tab.view is not None and hasattr(tab.view, "load"):
            tab.view.load(QUrl(tab.home_url))

    # --- Windows and panels (the page you're on: window_current_page.py) -------------------------------

    def show_whats_new(self):
        from .whats_new import window_for
        self._whats_new = self._show_once(getattr(self, "_whats_new", None), window_for)

    def show_release_notes(self):
        from .release_notes import window_for
        self._release_notes = self._show_once(getattr(self, "_release_notes", None), window_for)

    def _show_once(self, shown, window_for):
        """`shown` to the front if it's open (from the menu, or after an update); else a new one, opened."""
        if shown is not None and isinstance(shown, sip.simplewrapper) and sip.isdeleted(shown):
            shown = None  # (Qt's window deletes itself when closed: asked, the gone one raised, and none opened again)
        if shown is not None and shown.isVisible():
            shown.raise_()
            return shown
        shown = window_for(self)
        shown.show()
        return shown

    def show_crash_logs(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(crash_logs_dir())))

    def send_feedback(self, crashed=False):
        from . import feedback
        # (the one that's open, with what's typed in it, rather than a second: but about a crash, one that says so)
        shown = getattr(self, "_feedback", None)
        self._feedback = self._show_once(shown if shown is not None and shown.crashed == crashed else None,
                                         lambda w: feedback.window_for(w, crashed))

    def open_command_bar(self, mode="new"):
        text = self.current_tab.url if mode == "current" and self.current_tab else ""
        self.command_bar.open(mode, text)

    def new_little_window(self, url=None):
        window = self._track(LittleWindow(self, url=url))
        window.show()
        window.raise_()
        window.activateWindow()
        return window

    # --- Links from other apps -------------------------------------------------------------------

    def open_external(self, url):
        """A link clicked in another app (or passed on the command line). Like Arc, it opens in a
        Little window by default; promote it with ⌘O if you want to keep it."""
        if url and QUrl(url).isLocalFile() and self.first("open_file", QUrl(url).toLocalFile()):
            return  # (a PDF: its own window)
        space = self.store.space(route(self.store.settings.get("air_traffic", []), url,
                                       {s.id for s in self.store.spaces})) if url else None
        if not url:
            self.bring_to_front()
        elif space is not None:  # Air Traffic Control sends it to a particular Space
            tab = Tab(url)
            self.store.add_tab(tab, TODAY, space, 0)
            self.activate_tab(tab)
            self.bring_to_front()
            self.toast(f"Opened in {space.name}")
        elif (self.store.settings.get("external_links", "little") == "little"
              and not little_sites.opens_as_tab(self.store.settings, url)):
            in_one_already_open(self, url, otherwise=lambda: self.new_little_window(url))
        else:
            self.open_url(url)
            self.bring_to_front()

    def bring_to_front(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        macos.activate_app()  # (Qt's own way doesn't make the app active on macOS 14+)
        self.activateWindow()
        linux_system.come_forward(self)

    def _set_external_links(self, mode):
        self.store.settings["external_links"] = mode
        self.store.schedule_save()

    def set_as_default_browser(self):
        if sys.platform == "linux":
            done = linux_system.set_default_browser()
            self.toast(f"Links from other apps open in {brand.NAME} now" if done else
                       "Your desktop didn't accept the change. You can choose it in its own settings, under Default Apps")
            if self._settings is not None:
                self._settings._refresh()
            return
        if not macos.is_built_app():
            prompts.tell(
                self, "Set as Default Browser",
                "macOS only lets an installed app be the default browser.\n\n"
                "Build it once with:   ./run.sh --build-app\n\n"
                f"then open {brand.NAME} from your Applications folder and choose this again.")
            return
        if macos.set_default_browser(macos.bundle_identifier()):  # (Eclipse, or Eclipse Dev: whichever this is)
            self.toast("macOS will ask you to confirm the change")
        else:
            self.toast("macOS didn't accept the change")

    # --- Claude features (Arc Max) -----------------------------------------------------------

    def open_library(self, section="history"):
        if self._library is None:
            from .library_native import window_for
            self._library = window_for(self)  # (drawn natively on a Mac where that's built: library_native.py)
        self._library.open(section)

    def open_settings(self, page="general"):
        if self._settings is None:
            from .settings_native import window_for
            self._settings = window_for(self)  # (drawn natively on a Mac where that's built: settings_native.py)
        self._settings.open(page)

    def _on_link_hovered(self, url):
        self.content.show_link(url)
        self._hovered_link = url
        card = self.content.preview_card
        if url and url == card.url:
            card.keep()
        else:
            card.schedule_hide()

    def eventFilter(self, obj, event):
        kind = event.type()
        if (kind == QEvent.Type.LayoutRequest and obj is self.content_wrap) or (
                kind in (QEvent.Type.Show, QEvent.Type.Hide) and isinstance(obj, QWidget)
                and obj.parentWidget() is self.content_wrap):
            QTimer.singleShot(0, self._fit_minimum)  # (something opened or closed beside the page)
        if kind == QEvent.Type.MouseButtonPress:
            self.spread_sidebar.pressed()  # (a click on the collapsed strip: it's being used as it is)
        if kind == QEvent.Type.KeyPress and not event.isAutoRepeat():
            # A preview needs Shift tapped on its own, so typing a capital letter while
            # the mouse happens to rest on a link doesn't trigger one
            self._shift_alone = event.key() == Qt.Key.Key_Shift
            zapping = getattr(self.feature("boosts"), "zap_tab", None) is not None  # (Esc is Zap's then)
            if event.key() == Qt.Key.Key_Escape and any(w.isActiveWindow() and w.leave_fullscreen() for w in self.private.windows):
                return True  # (a private window's video)
            if event.key() == Qt.Key.Key_Escape and self._fullscreen:
                self._leave_page_fullscreen()  # (always, as the notice says: a page can't keep you in)
                return True
            if event.key() == Qt.Key.Key_Escape and self.peek.isVisible() and not zapping:
                self.peek.escape()
                return True
            if (event.key() == Qt.Key.Key_Escape and self.sidebar.marked and QApplication.activePopupWidget() is None
                    and QApplication.activeModalWidget() is None):
                # Esc stops picking tabs; it's only kept from going further when it was meant for the
                # sidebar (in a page, the command bar or the find bar it still does its own job too)
                self.sidebar.clear_marks()
                if isinstance(obj, QWidget) and (obj is self.sidebar or self.sidebar.isAncestorOf(obj)):
                    return True
        elif kind == QEvent.Type.KeyRelease and event.key() == Qt.Key.Key_Shift and not event.isAutoRepeat():
            if self._shift_alone and self._hovered_link:
                self.emit("preview_link", self._hovered_link)  # (a summary of where it goes)
            self._shift_alone = False
        elif kind == QEvent.Type.MouseButtonDblClick and obj is self.splitter.handle(1):
            self.reset_sidebar_width()
            return True
        elif kind == QEvent.Type.MouseButtonPress and self.content.splitting and isinstance(obj, QWidget):
            # A click anywhere in a Split View pane makes that tab current (focus alone isn't
            # reliable: it doesn't move when the window isn't the active one)
            pane = self.content.split_view.pane_containing(obj)
            closing = pane is not None and obj is getattr(pane, "close_btn", None)  # (its ×: taking it out, not to it)
            if pane is not None and pane.tab is not self.current_tab and not closing:
                QTimer.singleShot(0, lambda: self.activate_tab(pane.tab))
        elif kind == QEvent.Type.MouseMove and not self.sidebar.isVisible() and not self._fullscreen:
            # Arc: with the sidebar hidden, touching its edge of the window slides it out
            pos = self.mapFromGlobal(QCursor.pos())
            from_edge = self.width() - pos.x() if self.sidebar_on_right else pos.x()
            if 0 <= from_edge <= FLOAT_EDGE and 0 <= pos.y() <= self.height() and self.isActiveWindow():
                self._reveal_sidebar()
        return False

    # --- Split View ------------------------------------------------------------------------------

    def _on_focus_changed(self, old, new):
        # Clicking into another pane of a Split View makes that tab the current one
        if new is None or not self.content.splitting:
            return
        pane = self.content.split_view.pane_containing(new)
        if pane is not None and pane.tab is not self.current_tab:
            self.activate_tab(pane.tab)

    # --- Browse for Me -----------------------------------------------------------------------------

    def toggle_peek(self):
        enabled = not self.store.settings.get("peek_enabled", True)
        self.store.settings["peek_enabled"] = enabled
        self.store.schedule_save()
        self.toast("Peek on: links from pinned tabs open in a preview" if enabled else "Peek off")

    def toggle_spread_sidebar(self):
        enabled = not self.store.settings.get(SPREAD_SETTING, True)
        self.store.settings[SPREAD_SETTING] = enabled
        self.store.schedule_save()
        if not enabled:
            self.spread_sidebar.fold()
        self.toast("The collapsed sidebar spreads out when you rest on it" if enabled
                   else "The collapsed sidebar stays as icons")

    # --- Shutdown --------------------------------------------------------------------------

    def _stamp_on_screen(self):
        """The tabs on screen now (the current one, and its Split View panes) are in use as of now:
        sleeping and archiving go by when a tab was last used, which is when you left it."""
        current = self.current_tab
        if current is None:
            return
        now = time.time()
        for tab in self.store.split_here(current) or [current]:
            tab.last_active = now

    def closeEvent(self, event):
        self._stamp_on_screen()
        for tab in self.store.all_tabs():
            self._note_scroll(tab)
        self.store.window_geometry = bytes(self.geometry_to_save().toBase64()).decode()
        self.store.save()
        self.store.save_history_too()
        # The red button (a close from the window system, not from quitting): on a Mac, Eclipse stays open, in
        # the Dock and the menu bar, and the window comes back from the Dock as you left it
        if event.spontaneous() and self.keeps_running():
            event.ignore()
            self._put_away()
            return
        super().closeEvent(event)

    def keeps_running(self) -> bool:
        return MAC and self.store.settings.get(KEEP_RUNNING, True)

    def apply_keep_running(self):
        QApplication.instance().setQuitOnLastWindowClosed(not self.keeps_running())  # (⌘Q still quits)

    def _put_away(self):
        """The window closed while Eclipse keeps running: hidden, its tabs kept, but nothing goes on playing in
        a window you've closed."""
        for tab in self.store.all_tabs():
            if webengine.is_page(tab.view):
                tab.view.page().runJavaScript("document.querySelectorAll('video, audio').forEach(m => m.pause())")
        self.mini_player.close()  # (nor floats over everything, paused, after its window's gone)
        if self._fullscreen:
            self._leave_page_fullscreen()  # (its page told too: it went on filling the window when it came back)
            if self._fullscreen:
                self._set_fullscreen(False)  # (at once: the page answers in a moment)
        elif self.isFullScreen():
            self.showNormal()
        self.peek.close_peek() if self.peek.isVisible() else None
        self.hide()
        self.emit("put_away")

    def _app_state_changed(self, state):
        """Clicking the Dock icon (Qt says the app is active then, every click) brings a closed window back,
        unless another of Eclipse's windows is open, as with any Mac app."""
        if state != Qt.ApplicationState.ApplicationActive or not self.isHidden() or not self.keeps_running():
            return
        if any(w.isVisible() for w in QApplication.topLevelWidgets() if w is not self and w.isWindow()
               and w.testAttribute(Qt.WidgetAttribute.WA_QuitOnClose)  # (not a Moon)
               and not w.windowFlags() & (Qt.WindowType.Popup | Qt.WindowType.ToolTip)
               and w.windowType() in (Qt.WindowType.Window, Qt.WindowType.Dialog)):
            return
        self.bring_to_front()

    def shutdown(self):
        self.download_history.flush()
        if self._native_downloads is not None:
            self._native_downloads.close()
        if self._downloads is not None:
            self._downloads.shutdown()
            sip.delete(self._downloads)
        for panel in (self._settings, self._library):
            if panel is not None:
                if isinstance(getattr(panel, "qt", None), QWidget):  # (native Settings: its window, and its Qt pages)
                    panel.close()
                    sip.delete(panel.qt)
                sip.delete(panel)
        self.adblock.detach_all()
        self.mini_player.shutdown()
        self.private.shutdown()
        self.page_index.shutdown()
        self.devmode.shutdown()
        self.emit("shutdown")
        # Pages must be destroyed before their profile, or Qt warns and may leak the profile
        self.letting_go.shutdown()
        if self.peek.view is not None:
            _delete(self.peek.view)
        for window in list(self._extra_windows):
            _delete(window)
        # (none of them on screen as they're freed: Qt went on to the next page from inside the first one's end, and
        # crashed there on Linux)
        self.content.put_away()
        for tab in self.store.all_tabs():
            _save_editor(tab.view)
            if tab.view is not None:
                _delete(tab.view)
                tab.view = None

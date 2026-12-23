# The main window doubles as the controller: it owns the Store (data), the
# web views, and every user action. Sidebar/command bar widgets call into it.

import re
import sys
import time
from collections import OrderedDict

from PyQt6 import sip
from PyQt6.QtCore import QByteArray, QEvent, QRect, Qt, QTimer, QUrl
from PyQt6.QtGui import QAction, QColor, QCursor, QDesktopServices, QGuiApplication, QIcon
from PyQt6.QtWebEngineCore import (QWebEngineDownloadRequest, QWebEngineNewWindowRequest, QWebEnginePage,
                                   QWebEngineSettings)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QInputDialog, QMainWindow, QSplitter, QWidget


from . import (brand, clean_links, dark_pages, macos, memory, motion, prompts, shortcuts, native, sidebar_native,
               spelling, storage)
from .adblock import AdBlocker
from .command_bar import CUSTOM_SETTING, CommandBar, use_custom_sites
from .content import ContentFrame
from .downloads import (BrowserDownload, DownloadsWindow, edit_settings as edit_download_settings, mark_downloaded,
                        risky as downloads_risky)
from .library import LibraryWindow
from .air_traffic import route
from . import little_sites
from .little import LittleWindow, in_one_already_open
from .mini_player import SKIP, MiniPlayer
from .notify import NotificationCenter
from .devmode import DevMode, is_dev_url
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
from .space_slide import slide_region
from .tab_preview import ASPECT, TabPreview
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
from .peek import PeekOverlay
from .split import MAX_PANES
from .models import FAVORITES, PINNED, TODAY, Folder, Tab, display_host, node_path, walk_tabs
from .settings import SettingsWindow
from .sidebar import COMPACT_WIDTH, Sidebar
from .theme import PlainMenu, ThemedBackground, theme_for_space
from .webview import DEFAULT_PROFILE, WebPage, WebView, build_profile, open_in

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
              "Pin / Unpin Tab", "Add / Remove Favorite", "Clear Today's Tabs", "Put Other Tabs to Sleep",
              "Separate Split View", "Next Tab", "Previous Tab", "Last Tab", "Close Tab", "Open Location…",
              "Next Space", "Previous Space", "Block Ads & Trackers"}
MINI_PLAYER_ITEMS = ("Play / Pause", f"Skip Back {SKIP} Seconds", f"Skip Ahead {SKIP} Seconds", "Next Video",
                     "Back to Video's Tab", "Close Mini Player")
RECENT_PAGES = 12  # (at the bottom of the History menu)
THUMBNAILS = memory.kept(40, 20)  # (small pictures of pages, for previews and ⌃Tab)
DARK_PAGE_BLANK = "#1b1b1e"  # (theme.py's page-area color on a dark Space)
KEEP_RUNNING = "keep_running"  # (closing the window leaves Eclipse open, on a Mac)
AUTOPLAY_SETTING = "media_waits_for_click"  # (Settings → Privacy: videos don't play until you click)
PAGE_MIN = 320  # the page's narrowest
SIDEBAR_GAP = 12     # between the sidebar's contents and the page: all of it is the resize edge


def _save_editor(view):
    """A tab that isn't a web page (a note, an easel) keeps its work: saved before it goes. One that can't be saved
    never stops the rest being (quitting saved each in turn, and stopped at the first that failed)."""
    if view is not None and not isinstance(view, QWebEngineView) and hasattr(view, "save"):
        try:
            view.save()
        except Exception:
            import traceback
            traceback.print_exc()


def _delete(obj):
    """Free a Qt object now, unless Qt already has (deleteLater may have beaten us to it)."""
    if obj is not None and not sip.isdeleted(obj):
        sip.delete(obj)


MRU_KEPT = 300  # (tabs remembered in the order you last used them, for ⌃Tab)


SAVE_FAILED_GAP_S = 60  # (a save failing every few seconds says so once a minute)
# After a swipe's let go, before the window lands on its Space (its text colors, its tab): some 60 ms of work. Swiping on
# through several, the next one starts about 80 ms after, and that work, for a Space only passed, held it up under your
# fingers. The Space's own colors show behind meanwhile, and it's still gliding in when this is up
SWIPE_SETTLE_MS = 150
UNLOADED_TAB_WAIT_MS = 350  # (after a swipe lands, before a Space's tab whose page was never made is opened)


def page_address(view) -> str:
    """Where a view's page is, or is going: until it commits (a Peek or Little window opened as a tab at once), its
    address is empty, and a tab made from that was blank (opened again in another Space's profile, from nothing)."""
    url = view.url()
    if url.isEmpty():
        url = view.page().requestedUrl()
    return url.toString()

class MainWindow(TabOrganizing, Layout, CurrentPage, FullScreen, SiteControls, PageActions, TabSleep, Backups,
                 SpaceEditing, Menus, QMainWindow):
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

        self.peek = PeekOverlay(self, root)
        self.command_bar = CommandBar(self, root)
        self.tab_switcher = TabSwitcher(self, root)
        self.sidebar_edge = SidebarEdge(self)  # (the resize edge, on the page's edge)
        self.tab_preview = TabPreview(self)
        self.thumbnails: OrderedDict[str, object] = OrderedDict()  # tab id → a small picture of its page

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
        self.apply_theme()
        # The native macOS menu bar is slow to build (~150 ms), so draw the window first
        QTimer.singleShot(0, self._build_menus)
        self.page_keys = page_keys.install(self)  # (a page has most shortcuts' keys first, as in Chrome)
        self.apply_keep_running()
        QApplication.instance().applicationStateChanged.connect(self._app_state_changed)

        if store.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(store.window_geometry.encode()))
        else:
            self.resize(1280, 820)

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
        if self.peek.isVisible():
            self.peek.setGeometry(self.centralWidget().rect())
        if self.floating_sidebar.active:
            self._place_floating_sidebar()
        elif self.spread_sidebar.active:
            self.spread_sidebar.place()
        elif self.sidebar_on_right:
            self.place_traffic_lights()  # (the sidebar's edge, where they are, moved with the window's)
        self.notifications.relayout()

    def setWindowTitle(self, title):
        super().setWindowTitle(title)
        if getattr(self, "traffic_lights", None) is not None:
            self.traffic_lights.keep()  # (a new title has macOS lay the lights out again)

    def changeEvent(self, event):
        super().changeEvent(event)
        kind = event.type()
        if kind == QEvent.Type.ActivationChange:
            self.traffic_lights.activity()
        elif kind == QEvent.Type.WindowStateChange:  # (out of full screen: macOS lays the lights out anew)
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
        if getattr(self, "floating_sidebar", None) is not None:
            self.floating_sidebar.resume()

    # Empty areas of the chrome drag the window, since there is no title bar
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, event):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    # --- Web views -----------------------------------------------------------------------

    # --- Profiles -------------------------------------------------------------------------

    def _register_profile(self, name, profile):
        self._profiles[name] = profile
        profile.downloadRequested.connect(self._on_download)
        self.adblock.attach(profile)
        self.permissions.attach_profile(profile)
        self.passkeys.attach_profile(profile)
        self.passwords.attach_profile(profile)
        self.notifications.attach_profile(profile)
        self.emit("profile_ready", profile)
        spelling.apply([profile], self.store.settings)
        self.apply_autoplay([profile])

    def apply_autoplay(self, profiles=None):
        """Videos and sound wait for a click (Settings → Privacy), or play when a page starts them."""
        wait = self.store.settings.get(AUTOPLAY_SETTING, False)
        if profiles is None:
            profiles = list(self._profiles.values()) + ([self.private.profile] if self.private.profile else [])
        for profile in profiles:
            profile.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, wait)

    def apply_spelling(self) -> bool:
        profiles = list(self._profiles.values()) + ([self.private.profile] if self.private.profile else [])
        return spelling.apply(profiles, self.store.settings)

    def profile_named(self, name):
        if name not in self._profiles:
            self._register_profile(name, build_profile(QApplication.instance(), name))
        return self._profiles[name]

    def profile_for_tab(self, tab):
        loc = self.store.locate(tab)
        space = loc[1] if loc else None  # favorites use the default profile
        return self.profile_named(space.profile if space else DEFAULT_PROFILE)

    def profile_names(self) -> list[str]:
        return sorted({DEFAULT_PROFILE, *(s.profile for s in self.store.spaces), *self._profiles},
                      key=lambda n: (n != DEFAULT_PROFILE, n.lower()))

    def set_space_profile(self, space, name):
        if name is None:
            def named(typed):
                if cleaned := re.sub(r"[^a-z0-9_-]+", "-", typed.strip().lower()).strip("-"):
                    self.set_space_profile(space, cleaned)
            prompts.ask_text(self, "New Profile", "Profile name (e.g. Work, School):", named, action="Create")
            return
        if space.profile == name:
            return
        space.profile = name
        for tab in list(walk_tabs(space.pinned + space.today)):
            self._destroy_view(tab)  # pages reload with the new profile's cookies
        self.store._changed()
        if space is self.store.active_space:
            self._restore_space_tab()
        self.toast(f"{space.name} now uses the “{name}” profile")

    # --- Web views -----------------------------------------------------------------------

    def create_view(self, profile=None) -> WebView:
        view = WebView(profile or self.profile)
        view.page().dark_rule = lambda url: dark_pages.wanted(self.store.settings, url)
        self.permissions.attach(view)
        self.passkeys.attach(view)
        self.passwords.attach(view)
        self.devmode.attach(view)
        self.crashes.attach(view)
        self.certificates.attach(view)
        view.urlChanged.connect(lambda _url, v=view: self._apply_site_zoom(v))
        view.loadFinished.connect(lambda _ok, v=view: self._apply_site_zoom(v))  # pages can reset it
        self.emit("view_created", view, None)
        # A site's own Print button: only the main frame's (Qt says a main frame's on both signals: taken from both,
        # the dialog came twice; and a frame's, an ad's, printed the whole page), and only the page you're looking at
        view.printRequested.connect(lambda v=view: self._page_asks_to_print(v))
        view.context_menu_hook = self._extend_context_menu
        self._count_loading(view)
        self._dark_until_painted(view)
        return view

    def _dark_until_painted(self, view):
        """A new page is blank until its first frame (half a second or more: longer for a big site), and Qt
        paints that blank white: on a dark Space, a white flash each time a Space's tab (or a sleeping one) opens.
        So until it's about to draw its first frame, the blank is the page area's own dark color; from then it's
        the web's white again (the color of pages that leave their background to the browser)."""
        if not self.theme.dark:
            return
        page = view.page()
        page.setBackgroundColor(QColor(DARK_PAGE_BLANK))

        def white():
            page.first_paint = None
            if not sip.isdeleted(page):
                page.setBackgroundColor(QColor(Qt.GlobalColor.white))
        page.first_paint = white

        def loaded(_ok):  # (a page in the background doesn't draw: white once it's loaded, whatever)
            view.loadFinished.disconnect(loaded)
            QTimer.singleShot(600, lambda: page.first_paint is not None and white())
        view.loadFinished.connect(loaded)

    @staticmethod
    def _count_loading(view):
        # While a page loads, macOS mustn't nap the app (see macos.busy); once per load, however it ends
        state = {"loading": False}

        def started():
            if not state["loading"]:
                state["loading"] = True
                macos.busy(True)

        def stopped(*_):
            if state["loading"]:
                state["loading"] = False
                macos.busy(False)
        view.loadStarted.connect(started)
        view.loadFinished.connect(stopped)
        view.destroyed.connect(stopped)

    def _extend_context_menu(self, view, menu, request):
        tab = next((t for t in self.store.all_tabs() if t.view is view), None)
        selected = " ".join(request.selectedText().split())
        if selected and not request.misspelledWord():  # (a typo's corrections stay first, as in any Mac app)
            self._selection_actions(view, menu, selected)
        self.emit("page_menu", menu, request, view, tab)
        link = request.linkUrl()
        copy_link = view.page().action(QWebEnginePage.WebAction.CopyLinkToClipboard)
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
        if len(selected.split()) <= 3 and len(selected) <= 40:  # a word or a term: the Mac's own Dictionary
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

    def _ensure_view(self, tab, load=True):
        if tab.view is None and not tab.url.startswith(("http://", "https://", "file:", "about:", "data:")):
            view = self.first("view_for", tab)  # (a feature's own kind of tab: a note, an easel)
            if view is not None:
                tab.view = view
                if hasattr(view, "title_changed"):
                    view.title_changed.connect(lambda title: self._on_title(tab, title))
                tab.title = getattr(view, "title", tab.title)
                self.content.stack.addWidget(view)
                tab.changed.emit()
        if tab.view is None:
            tab.view = self.create_view(self.profile_for_tab(tab))
            self._wire(tab, tab.view)
            self.content.stack.addWidget(tab.view)
            if load and tab.url:
                tab.view.load(QUrl(tab.url))
            tab.changed.emit()
        return tab.view

    def _wire(self, tab, view):
        page = view.page()
        view.urlChanged.connect(lambda url: self._on_url(tab, url))
        view.titleChanged.connect(lambda title: self._on_title(tab, title))
        view.iconChanged.connect(lambda icon: self._on_icon(tab, icon))
        view.loadStarted.connect(lambda: self._on_load_started(tab))
        view.loadProgress.connect(lambda p: tab is self.current_tab and self.content.set_progress(p))
        view.loadFinished.connect(lambda ok: self._on_load_finished(tab, ok))
        page.linkHovered.connect(lambda url: tab is self.current_tab and self._on_link_hovered(url))
        page.newWindowRequested.connect(lambda req: self.handle_new_window(tab, req))
        page.windowCloseRequested.connect(lambda: self.close_tab(tab))
        page.fullScreenRequested.connect(lambda request, v=view: self._on_fullscreen(request, v))
        page.console_message.connect(lambda message: self._on_console(tab, message))
        page.lifecycleStateChanged.connect(lambda _state: tab.changed.emit())  # dim/undim in the sidebar
        page.recentlyAudibleChanged.connect(lambda _audible: self._on_audible(tab))  # the speaker icon
        page.audioMutedChanged.connect(lambda _muted: tab.changed.emit())
        page.findTextFinished.connect(
            lambda r: tab is self.current_tab and self.content.find_bar.show_result(r.activeMatch(),
                                                                                   r.numberOfMatches()))

    def _destroy_view(self, tab):
        if self._fullscreen and tab.view is not None and tab.view is getattr(self, "_fullscreen_view", None):
            self._set_fullscreen(False)  # its page was the one filling the screen (current or not)
        self.thumbnails.pop(tab.id, None)
        self.mini_player.release(tab)
        self.emit("view_destroyed", tab)
        view, tab.view = tab.view, None
        tab.opened_from = None  # (its way back went with its page: Back would close it from wherever you'd got to)
        _save_editor(view)
        if view is not None:
            self.content.remove_view(view)
            view.deleteLater()
            tab.changed.emit()  # (its row: unloaded, nothing playing, nothing to close)

    # --- Audio ---------------------------------------------------------------------------------

    def tab_audio(self, tab) -> tuple[bool, bool]:
        """(playing sound, muted) for a tab with a loaded page."""
        if not isinstance(tab.view, QWebEngineView):
            return False, False
        page = tab.view.page()
        return page.recentlyAudible(), page.isAudioMuted()

    def _ctrl_tab(self, direction):
        """⌃Tab: recent tabs (Arc's way, with the switcher) or plain sidebar order, per Settings."""
        if self.store.settings.get("ctrl_tab", "recent") == "recent":
            self.tab_switcher.step(direction)
        else:
            self.visible_tab_step(direction)

    def toggle_dnd(self):
        on = not self.store.settings.get("notifications_dnd", False)
        self.store.settings["notifications_dnd"] = on
        self.store.schedule_save()
        self.toast("Do Not Disturb is on: no notification banners" if on else "Notification banners are back on")

    def toggle_mute(self, tab=None):
        tab = tab or self.current_tab
        if tab is not None and isinstance(tab.view, QWebEngineView):
            page = tab.view.page()
            page.setAudioMuted(not page.isAudioMuted())

    def mute_other_tabs(self, tab=None):
        """Quiet everything else that's playing; Undo turns them back up."""
        tab = tab or self.current_tab
        muted = []
        for other in self.store.all_tabs():
            if other is not tab and isinstance(other.view, QWebEngineView):
                page = other.view.page()
                if page.recentlyAudible() and not page.isAudioMuted():
                    page.setAudioMuted(True)
                    muted.append(other)
        if not muted:
            self.toast("No other tabs are playing sound")
            return
        self.toast(f"Muted {len(muted)} tab{'s' if len(muted) != 1 else ''}", lambda: self._unmute(muted))

    def _unmute(self, tabs):
        for tab in tabs:
            if isinstance(tab.view, QWebEngineView):
                tab.view.page().setAudioMuted(False)

    def others_audible(self, tab) -> bool:
        return any(t is not tab and self.tab_audio(t) == (True, False) for t in self.store.all_tabs())

    def toggle_awake(self, tab=None):
        tab = tab or self.current_tab
        if tab is None:
            return
        tab.awake = not tab.awake
        self._wake(tab)
        tab.changed.emit()
        self.store.schedule_save()
        self.toast("This tab will stay awake" if tab.awake else "This tab can sleep again when it's idle")

    def reload_tabs(self, tabs):
        """Reload the open ones (a folder's): tabs that aren't loaded load fresh when you go to them anyway."""
        reloaded = 0
        for tab in tabs:
            if isinstance(tab.view, QWebEngineView) and not self.is_sleeping(tab):
                tab.view.reload()
                reloaded += 1
        self.toast(f"Reloaded {reloaded} tab{'s' if reloaded != 1 else ''}" if reloaded
                   else "None of these tabs are open")

    def _on_audible(self, tab):
        if sip.isdeleted(tab):
            return  # (its page went quiet after the tab itself was gone: closing, or the window shutting)
        tab.changed.emit()
        self.mini_player.audible_changed(tab)
        self.emit("audible_changed", tab)

    def _on_url(self, tab, url):
        if self.reader.is_open_for(tab) and \
                url.adjusted(QUrl.UrlFormattingOption.RemoveFragment) != getattr(self.reader, "page_url", None):
            # The page under it went somewhere else (back, a redirect, a link in it): left up, Reader went on showing
            # the article from before over it. (Not a #section of the same page)
            self.reader.close_reader()
        blocked = getattr(tab.view.page(), "eclipse_blocked", None) if isinstance(tab.view, QWebEngineView) else None
        if blocked and url.scheme() in ("data", "about", ""):
            # Space Rules' blocked page, drawn in its place: the tab keeps where it was going (saved as the page's own
            # address, it was lost, Open Anyway the only thing that still had it)
            url = QUrl(blocked)
        elif blocked:
            tab.view.page().eclipse_blocked = None
        tab.url = url.toString()
        tab.changed.emit()
        if tab is self.current_tab:
            self.sidebar.update_nav()
        self.store.schedule_save()
        self.emit("url_changed", tab, url)

    def _on_title(self, tab, title):
        tab.title = title
        self.notifications.title_changed(tab)  # "(3) Inbox" → a badge on the tab, and on the Dock
        tab.changed.emit()
        if tab is self.current_tab:
            self.setWindowTitle(tab.label)
            if self.store.settings.get("address_shows_title"):
                self.sidebar.update_nav()  # (the address shows the page's title: a new one, as it comes)
        self.store.schedule_save()

    def _want_icons(self):
        """Icons for your own tabs' sites: not for a Live Folder's items (a feed's links are sites you
        haven't chosen to visit), nor for pages you're building (localhost: one icon for every port)."""
        store = self.store

        def own(nodes):
            for node in nodes:
                if isinstance(node, Folder):
                    if not node.live:
                        yield from own(node.children)
                else:
                    yield node
        tabs = [*store.favorites, *(t for space in store.spaces for t in own(space.pinned)),
                *(t for space in store.spaces for t in own(space.today))]
        self.favicons.want([u for u in (t.home_url or t.url for t in tabs) if not is_dev_url(u)])

    def _icon_fetched(self, home):
        host = QUrl(home).host().lower().removeprefix("www.")
        for tab in self.store.all_tabs():
            if QUrl(tab.url).host().lower().removeprefix("www.") == host:
                tab.changed.emit()

    def _on_icon(self, tab, icon):
        storage.save_favicon(tab.url, icon)
        tab.changed.emit()

    def _on_load_started(self, tab):
        tab.loading = True
        if tab is self.current_tab:
            self.content.set_progress(5)

    def _note_scroll(self, tab):
        """Where its page is scrolled to, kept with the tab: a page that sleeps, or comes back after a
        restart, reloads at the top otherwise."""
        view = tab.view
        if not isinstance(view, QWebEngineView) or not tab.url:
            return
        if view.page().lifecycleState() != QWebEnginePage.LifecycleState.Active:
            return  # (asleep: what it noted before it slept still stands)
        at = view.page().scrollPosition()
        tab.scroll = {"url": view.url().toString(), "x": round(at.x()), "y": round(at.y())} if at.y() > 40 or at.x() > 40 else None

    def _put_scroll_back(self, tab):
        scroll, view = tab.scroll, tab.view
        if not scroll or not isinstance(view, QWebEngineView):
            return
        tab.scroll = None  # (once, on the first load: after that it's wherever you scroll it)
        if view.url().toString() != scroll.get("url"):
            return  # it ended up somewhere else
        x, y = int(scroll.get("x", 0)), int(scroll.get("y", 0))
        page = view.page()
        if page.scrollPosition().y() > 40:
            return  # it scrolled itself (an anchor, the site's own restore): leave it
        script = f"window.scrollTo({x}, {y})"
        page.runJavaScript(script)
        # A page that grows as it loads (images, feeds) may not be tall enough yet: once more, shortly
        QTimer.singleShot(450, lambda v=view: not sip.isdeleted(v) and v.page().scrollPosition().y() < y - 40
                          and v.page().runJavaScript(script))

    def _on_load_finished(self, tab, ok):
        tab.loading = False
        if ok and tab.scroll:
            self._put_scroll_back(tab)
        if ok:
            self.store.record_history(tab.url, tab.title)
        self.page_index.page_loaded(tab, ok)
        if tab is self.current_tab:
            self.content.set_progress(100)
            self.sidebar.update_nav()
        self.mini_player.page_loaded(tab)  # (a floated tab that went to a new page: its video again, or back)
        self.emit("load_finished", tab, ok)

    def handle_new_window(self, source_tab, request, profile=None, page=None):
        Dest = QWebEngineNewWindowRequest.DestinationType
        dest = request.destination()
        if request.requestedUrl().scheme() in ("note", "easel", "article"):
            return  # (a web page doesn't get to open your notes, easels or kept articles)
        opener = source_tab.view.url().scheme() if source_tab is not None and isinstance(source_tab.view, QWebEngineView) else ""
        if request.requestedUrl().scheme() in ("pbext", "file") and opener not in ("pbext", "file"):
            return  # (nor an extension's own pages or your files: kept as a tab, it'd load later as if you'd opened it)
        # The new page must share the opener's profile (and so its logins)
        if source_tab is not None and isinstance(source_tab.view, QWebEngineView):
            page = source_tab.view.page()
            profile = page.profile()
        profile = profile or self.profile
        if dest == Dest.InNewDialog:
            # window.open() popups (sign-in flows etc.) go to a Little window
            self._track(LittleWindow(self, request=request, profile=profile)).show()
            return
        chosen = page_menu.asked_for(page) if page is not None else ""  # (from its right-click menu)
        if chosen == "little":
            self._track(LittleWindow(self, request=request, profile=profile)).show()
            return
        loc = source_tab is not None and self.store.locate(source_tab)
        if (chosen != "tab" and loc and loc[0] in (PINNED, FAVORITES) and dest in (Dest.InNewTab, Dest.InNewWindow)
                and self.store.settings.get("peek_enabled", True)):
            # Arc's Peek: links out of pinned tabs and favorites float over the page
            self.peek.open(profile, request=request)
            return
        tab = Tab(request.requestedUrl().toString())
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
            self.notifications.tab_opened(tab, QWebEngineView.forPage(page))
        elif dest != Dest.InNewBackgroundTab:
            self.activate_tab(tab)

    def room_in_split(self) -> bool:
        base = self.current_tab
        return base is not None and len(self.store.split_of(base) or [base]) < MAX_PANES

    def adopt_view(self, view, space=None, split=False):
        """Take a live view from a Little window and make it a Today tab: in `space` (this one, unless given), or
        beside the tab you're on (`split`). Returns the tab."""
        beside = self.current_tab if split and self.room_in_split() else None
        space = space if space in self.store.spaces and beside is None else self.store.active_space
        tab = Tab(page_address(view), view.title())
        self.store.add_tab(tab, TODAY, space, 0)
        show = self.activate_tab if beside is None else lambda new: self.add_to_split(new, beside)
        if view.page().profile() is not self.profile_for_tab(tab):
            # This Space signs in with another profile: the page opens again there, rather than its
            # sign-ins landing in the wrong one
            view.setParent(None)
            view.deleteLater()
            show(tab)
        else:
            tab.view = view
            self._wire(tab, view)
            self.content.stack.addWidget(view)
            show(tab)
        # (shown too: put away with the red button, or minimized, it stayed so, and the page seemed to vanish)
        self.bring_to_front()
        return tab

    def _track(self, window):
        self._extra_windows.append(window)
        window.destroyed.connect(lambda: self._extra_windows.remove(window) if window in self._extra_windows else None)
        return window

    def _on_download(self, download):
        if download.isSavePageDownload():  # Save Page As: you already chose where it goes
            download.accept()
            download.isFinishedChanged.connect(lambda: self.toast(
                f"Saved {download.downloadFileName()}"
                if download.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted
                else "Couldn't save the page"))
            return
        if not self._download_allowed(download):
            download.cancel()
            return
        private = self.private.is_private_download(download)  # noted now: the session forgets it when done
        # (Download Again: the page it first came from, not the tab that's downloading it now)
        again_from = self._downloading_again.pop(download.url().toString(), None)
        if not download_library.go_ahead(self, download, private, again=again_from is not None):
            download.cancel()  # (a copy you already have: shown instead)
            return
        # The Save-to folder (Download Settings, ~/Downloads at first), or one your rules pick
        folder = download_library.place(self, download, private, page_url=again_from)
        download.accept()
        item = BrowserDownload(download)
        item.private = private
        if again_from is not None:
            item.page_url, item.page_title = again_from, ""
        self.downloads_window.add(item)
        download.isFinishedChanged.connect(lambda: self._download_finished(item, download))
        self.emit("download_started", item, download)  # (its icon flies to the search button: download_arc.py)
        text = f"Downloading {download.downloadFileName()}" + (f" into “{folder}”" if folder else "") + "…"
        if (little := self._little_showing(download.page())) is not None:
            little._say(text, 4000)  # (said in the main window, it was said behind it)
        else:
            self.toast(text + "  (⌥⌘L shows downloads)")

    def _little_showing(self, page):
        """The Little window `page` is in, or None."""
        return next((w for w in self._extra_windows if isinstance(w, LittleWindow) and w.view is not None
                     and page is not None and w.view.page() is page), None)

    def download_again(self, url, page_url="", video=False):
        """A file downloaded before, downloaded again (from the Downloads window): by the page you're on, or in a
        new tab if there isn't one. Not asked whether you meant to; still checked as any download is, and sorted by
        the page it first came from. A video goes back to yt-dlp, in the Downloads window."""
        if video:
            self.show_downloads(url)
            return
        self._downloading_again[url] = page_url
        view = self._current_view()
        if view is not None:
            view.page().download(QUrl(url))
        else:
            self.open_url(url)

    def _download_allowed(self, download) -> bool:
        """Whether a page's download goes ahead. Not from a page that isn't in a tab or window (Browse for Me's and
        Live Folders' readers); a file that can run things on your Mac (an app, a script, an installer) asks first; and so
        does a page's second file within a few seconds, so a page can't fill your Downloads folder."""
        page = download.page()
        view = QWebEngineView.forPage(page) if page is not None else None
        if page is not None and view is None:  # (a tab in the background is still yours: ⌘-clicking a file's link)
            print(f"Refused a download from a page with no window: {download.url().toString()[:120]}")
            return False
        name = download.downloadFileName()
        host = display_host(download.url().toString()) or "A page"
        over = self._little_showing(page) or self  # (asked on the window it's from)
        if downloads_risky(name):
            return prompts.confirm_now(over, "Download File", f"“{name}” can run programs on your Mac. Download it "
                                       f"from {host} anyway?\n\nOnly download it if you trust where it came from.",
                                       action="Download")
        now, key = time.monotonic(), id(page)
        # (the pages done with let go: kept, the table grew with every page that downloaded, and a new page given
        # an old one's number was taken for it)
        self._recent_downloads = {k: v for k, v in self._recent_downloads.items() if v and now - v[-1] < 8}
        recent = [t for t in self._recent_downloads.get(key, []) if now - t < 8]
        self._recent_downloads[key] = recent + [now]
        if recent:
            return prompts.confirm_now(over, "Download Files", f"{host} wants to download several files. Allow "
                                       f"“{name}”?", action="Allow")
        return True

    def _download_finished(self, item, download):
        # Tidy Downloads: Claude gives the file a readable name (not for a private window's: that would
        # send where it came from to Claude)
        private = getattr(item, "private", False)
        if download.state() == download.DownloadState.DownloadCompleted:
            mark_downloaded(item.path)  # (from the internet: checked before it opens; Qt doesn't mark it)
        if download.state() == download.DownloadState.DownloadCompleted:
            self.emit("download_done", item, download)  # (Claude's readable names, say)

    # --- Downloads & yt-dlp --------------------------------------------------------------------

    @property
    def downloads_window(self) -> DownloadsWindow:
        if self._downloads is None:
            self._downloads = DownloadsWindow(self)
        return self._downloads

    def assistant(self, other=False):
        """Who answers questions (features.py: Claude's), or None."""
        claude = self.feature("claude")
        return claude.assistant(other) if claude is not None else None

    def assistant_name(self, ai) -> str:
        claude = self.feature("claude")
        return claude.assistant_name(ai) if claude is not None else ""

    def show_downloads(self, url=""):
        if self._native_downloads is None:
            from .downloads_native import chooser
            self._native_downloads = chooser(self)
        (self._native_downloads or self.downloads_window).open(url)

    def download_video(self, tab=None):
        tab = tab or self.current_tab
        self.show_downloads(tab.url if tab else "")

    def download_settings(self):
        edit_download_settings(self, self)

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
        if (previous is not tab and isinstance(previous and previous.view, QWebEngineView) and previous.view.isVisible()
                and wanted):
            # A thumbnail of the page you're leaving, for the ⌃Tab switcher and tab previews
            left = getattr(self, "_left_picture", None)
            if left is not None and left[0] == previous.id:
                whole = left[1]
            else:
                # (only the top, 16:10, is ever shown, in previews and ⌃Tab: grabbing just that takes a quarter less)
                width = previous.view.width()
                whole = previous.view.grab(QRect(0, 0, width, min(previous.view.height(), round(width * ASPECT))))
            self.thumbnails[previous.id] = whole.scaledToWidth(
                520, Qt.TransformationMode.SmoothTransformation)  # (260 points: sharp in a preview)
            self.thumbnails.move_to_end(previous.id)
            while len(self.thumbnails) > THUMBNAILS:
                self.thumbnails.popitem(last=False)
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

        split = self.store.split_of(tab)
        if split and not all(any(t is v for v in self.store.visible_tabs()) for t in split):
            # A Favorite's split made in another Space: shown here, that Space's tab came along beside it, and
            # clicking into it took the window back there. Here, the Favorite alone
            split = None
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
        self._left_for_start = self.current_tab
        if self._fullscreen:
            self._leave_page_fullscreen()
        self.content.find_bar.dismiss()  # (while its page is still the current one)
        self._show_nothing()
        self.store.active_space.active_tab_id = None  # (coming back to this Space, it's where you left it: here)
        self.store.schedule_save()
        for cards in (self.external_links, self.passkeys, self.passwords):
            cards.view_shown()  # (a card over the page left goes with it)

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

    def _activate_fallback(self):
        visible = self.store.visible_tabs()
        for tab_id in self._mru:
            tab = self.store.find_tab(tab_id)
            if tab in visible and tab.view is not None:
                self.activate_tab(tab)
                return
        self._show_nothing()

    def open_url(self, url, background=False):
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
        self.tab_preview.dismiss()
        self.store.remove_from_split(tab)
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
            self._activate_fallback()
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
        self.store.remove_from_split(tab)
        self._remove_view(tab)
        self.store.remove_tab(tab)
        if was_current:
            self._activate_fallback()
        else:
            self._relayout_split()

    def _relayout_split(self):
        # A tab in the visible Split View went away: lay the remaining panes out again
        if self.content.splitting and self.current_tab is not None and self.store.locate(self.current_tab):
            self.activate_tab(self.current_tab)

    def reopen_closed_tab(self, index=-1, activate=True):
        """Bring back the last tab you closed (or the one at `index` in the closed list)."""
        if not self._closed:
            return
        data, space_id, *where = self._closed.pop(index)
        url = data.get("url") or ""
        if url.startswith(("note:", "easel:")):
            # Open in a tab already (from the Library, since): that one, never a second editor on the same file,
            # where the one saved last wrote over the other's changes
            already = next((t for t in self.store.all_tabs() if t.url == url), None)
            if already is not None:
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
        from .feedback import FeedbackWindow
        self._feedback = FeedbackWindow(self, crashed)
        self._feedback.show()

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

    def _set_external_links(self, mode):
        self.store.settings["external_links"] = mode
        self.store.schedule_save()

    def set_as_default_browser(self):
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
            if event.key() == Qt.Key.Key_Escape and self._fullscreen:
                self._leave_page_fullscreen()  # (always, as the notice says: a page can't keep you in)
                return True
            if event.key() == Qt.Key.Key_Escape and self.peek.isVisible() and not zapping:
                self.peek.close_peek()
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

    # --- Tidy Tabs (Arc Max) ----------------------------------------------------------------------

    # --- Split View ------------------------------------------------------------------------------

    def add_to_split(self, tab, base=None):
        base = base or self.current_tab
        if base is None or tab is base:
            self.activate_tab(tab)
            return
        def change():
            if not self.store.add_to_split(base, tab, MAX_PANES):
                self.toast(f"Split View holds up to {MAX_PANES} tabs")
                return
            self.activate_tab(tab)
        motion.crossfade(self.centralWidget(), self.content, change)  # (the panes settle in, not jump)

    def open_in_split(self, url):
        base = self.current_tab
        if base is not None and len(self.store.split_of(base) or []) >= MAX_PANES:
            # (full: told so, before a tab's made for it, which was left behind, never opened, at the top of Today)
            self.toast(f"Split View holds up to {MAX_PANES} tabs")
            return
        tab = Tab(url)
        self.store.add_tab(tab, TODAY, self.store.active_space, 0)
        self.add_to_split(tab, base)

    def remove_from_split(self, tab):
        rest = [t for t in (self.store.split_of(tab) or []) if t is not tab]

        def change():
            self.store.remove_from_split(tab)
            current = self.current_tab
            if current is not None:
                # (the tab taken out was the current one, as a click on its pane's × makes it: the panes left, not
                # it alone, the rest gone from the screen)
                self.activate_tab(rest[0] if current is tab and rest else current)
        motion.crossfade(self.centralWidget(), self.content, change)

    def separate_split(self):
        if self.current_tab is not None and self.store.split_of(self.current_tab):
            def change():
                self.store.separate_split(self.current_tab)
                self.activate_tab(self.current_tab)
            motion.crossfade(self.centralWidget(), self.content, change)

    def _on_focus_changed(self, old, new):
        # Clicking into another pane of a Split View makes that tab the current one
        if new is None or not self.content.splitting:
            return
        pane = self.content.split_view.pane_containing(new)
        if pane is not None and pane.tab is not self.current_tab:
            self.activate_tab(pane.tab)

    # --- Browse for Me -----------------------------------------------------------------------------

    def _stop_watching(self, slot):
        try:
            self.store.structure_changed.disconnect(slot)
        except TypeError:
            pass  # (already done)

    def _on_console(self, tab, message):
        """A page said something on the console that might be for us (Zap's picks, the store's Add button)."""
        for feature in list(self.features.values()):
            if feature.console_message(tab, message):
                return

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

    # --- Import ------------------------------------------------------------------------------

    # --- Spaces --------------------------------------------------------------------------------

    def _set_active_space(self, space):
        self.store.active_space_id = space.id
        self.store.schedule_save()
        self.apply_theme()

    def _restore_space_tab(self):
        # The page being left, pictured once: held over the page area till the new Space's page has drawn (PageVeil),
        # and the tab's thumbnail for its preview too
        leaving = self.current_tab
        picture = None
        if isinstance(leaving and leaving.view, QWebEngineView) and leaving.view.isVisible():
            picture = leaving.view.grab()
            self._left_picture = (leaving.id, picture)
        space = self.store.active_space
        tab = self.store.find_tab(space.active_tab_id)
        if space.active_tab_id and tab not in self.store.visible_tabs():
            # Its tab's gone from it (moved to another Space, say): the one used last that's still here, if it's open
            # (awake, its page there). Not one that isn't: opened then, its page loading as the Space came in, a swipe
            # there slowed and stuck, for a tab you hadn't asked for. The empty Space instead, as with none remembered
            own = {t.id: t for t in list(walk_tabs(space.pinned)) + list(walk_tabs(space.today))}
            tab = next((own[i] for i in self._mru if i in own and own[i].view is not None
                        and not self.is_sleeping(own[i])), None)
        if tab in self.store.visible_tabs():
            self.activate_tab(tab)
            if picture is not None and tab is not leaving:
                self.content.veil(picture, tab.view)
        else:
            self._show_nothing()
            if picture is not None:
                self.content.veil(picture, None)  # (the page left fades into the start view: no cut)
        self._left_picture = None

    def switch_space(self, space, direction=None, swiped=False):
        """`swiped`: the native sidebar's own scroll has already moved to it (sidebar_native.py)."""
        if space.id == self.store.active_space_id:
            return
        self.tab_preview.dismiss()
        if self._fullscreen:
            self._leave_page_fullscreen()  # (another Space: the video filling the screen gives way)
        spaces = self.store.spaces

        def change():
            self._set_active_space(space)
            self._restore_space_tab()
        gestures = self.feature("gestures")
        if gestures is not None:
            gestures.space_swipe.abandon()  # (a swipe under way gives way to this switch)
        native = self.sidebar.native
        if native is not None and native.container.isVisible() and self.isVisible():
            # The native sidebar scrolls over to it on its own (the system animates it); the window takes the
            # Space's colors and page as it goes
            if not swiped:
                native.go(space)
            self.store.active_space_id = space.id
            # (a swipe's scroll has landed; a newer switch meanwhile has the last word)
            # The rest of the window fades over to the Space's colors, once nothing's moving
            # (not over the sidebar, a native view Qt's painting can't show over, nor the page, which fades over by
            # itself: only the window's own colors round them)
            central = self.centralWidget()

            def land():
                # The colors, then the Space's tab on the next pass (its page has a fade of its own): together, 35 ms
                # in one go, two or three frames that never came as the Spaces came to rest
                # (its fade drawn by Core Animation: Qt's repaints the whole window every frame of it)
                # The picture, the colors and the tab each on a frame of its own, and only for a Space you're still in
                here = lambda: self.store.active_space_id == space.id  # noqa: E731
                wait = motion.FRAME_MS if motion.fade_away(
                    self, central, lambda: self._set_active_space(space) if here() else None, ms=220,
                    later=motion.FRAME_MS) else 0
                # A tab whose page was never made (the first visit since launch): making it holds everything up a
                # third of a second, so not as the Spaces land, or the swipe after it stalls; not at all when that swipe
                # has already gone on past this Space
                remembered = self.store.find_tab(space.active_tab_id)
                if not (swiped and remembered is not None and remembered.view is None):
                    QTimer.singleShot(wait * 2, lambda: self._restore_space_tab() if here() else None)
                    return

                def restore():
                    if self.store.active_space_id != space.id:
                        return  # (swiped on past it)
                    if getattr(native, "_moving", False):  # (a swipe under way: wait for where it stops)
                        QTimer.singleShot(UNLOADED_TAB_WAIT_MS, restore)
                        return
                    self._restore_space_tab()
                QTimer.singleShot(UNLOADED_TAB_WAIT_MS, restore)
            self._landing = landing = getattr(self, "_landing", 0) + 1
            swipes = native._swipes

            def settled():
                if self._landing != landing or self.store.active_space_id != space.id:
                    return  # (on to another since: that one's landing has the last word)
                wait = native.swiping_since(swipes) if swiped else 0
                if wait:  # (swiping on already: if that goes to another Space, this one was only passed)
                    QTimer.singleShot(wait, settled)
                    return
                land()
            QTimer.singleShot(SWIPE_SETTLE_MS if swiped else native.CHANGE_AFTER_MS, settled)
            return
        if self.sidebar.isVisible() and self.isVisible() and self.store.active_space in spaces:
            # The sidebar slides over to the new Space, like Arc's
            direction = direction or (1 if spaces.index(space) > spaces.index(self.store.active_space) else -1)
            chosen = lambda: setattr(self.store, "active_space_id", space.id)  # noqa: E731 (at once, if it waits)
            slide_region(self, self.sidebar, change, direction, space, chosen)
        else:
            change()

    def cycle_space(self, step):
        spaces = self.store.spaces
        i = spaces.index(self.store.active_space)
        self.switch_space(spaces[(i + step) % len(spaces)], direction=1 if step > 0 else -1)

    def switch_to_space_number(self, n):
        if n <= len(self.store.spaces):
            self.switch_space(self.store.spaces[n - 1])

    def new_space(self):
        from .new_space import new_space
        return new_space(self)

    def _new_space_named(self, name):
        if not name.strip():
            return
        from .new_space import next_color
        self.switch_space(self.store.add_space(name.strip(), next_color(self.store)))

    # --- Shutdown --------------------------------------------------------------------------

    def _stamp_on_screen(self):
        """The tabs on screen now (the current one, and its Split View panes) are in use as of now:
        sleeping and archiving go by when a tab was last used, which is when you left it."""
        current = self.current_tab
        if current is None:
            return
        now = time.time()
        for tab in self.store.split_of(current) or [current]:
            tab.last_active = now

    def closeEvent(self, event):
        self._stamp_on_screen()
        for tab in self.store.all_tabs():
            self._note_scroll(tab)
        self.store.window_geometry = bytes(self.geometry_to_save().toBase64()).decode()
        self.store.save()
        self.store.save_history()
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
            if isinstance(tab.view, QWebEngineView):
                tab.view.page().runJavaScript("document.querySelectorAll('video, audio').forEach(m => m.pause())")
        self.mini_player.close()  # (nor floats over everything, paused, after its window's gone)
        if self._fullscreen:
            self._set_fullscreen(False)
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
        if self.peek.view is not None:
            _delete(self.peek.view)
        for window in list(self._extra_windows):
            _delete(window)
        for tab in self.store.all_tabs():
            _save_editor(tab.view)
            if tab.view is not None:
                _delete(tab.view)
                tab.view = None

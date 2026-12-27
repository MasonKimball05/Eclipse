# The welcome, on a first launch: bring your things over from the browser you used before (bookmarks, history,
# passwords; Arc's Spaces and tabs), make Eclipse your own (default browser, your Space's color), answer what macOS
# asks before websites can use the camera and the like, and see how it's laid out: the sidebar, Spaces, the command
# bar. Again any time: Help → Welcome Tour. Only the importing (import_screen.py): Settings → General → Import…, ⌘T,
# or File → Import from Another Browser…
#
# Nothing is brought over unless you tick it, and passwords only after macOS asks you about that browser's key.
# Nothing is asked of macOS unless you click for it.

from PyQt6 import sip
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QPushButton, QStackedWidget, QToolButton, QVBoxLayout,
                             QWidget)
import qtawesome as qta

from . import brand, mac_permissions, macos, native, shortcuts, storage
from .features import Feature
from .import_screen import ImportScreen, sources
from .motion import FadesIn
from .theme import PALETTE, rgba, stylesheet
from .welcome_scenes import Scene


def keys_of(window, menu, name) -> str:
    """A menu item's shortcut as it is now (yours, if you've changed it), or ""."""
    return next((shortcuts.native(action.shortcut().toString()) for _key, group, text, action
                 in shortcuts.menu_items(window.menuBar()) if (group, text) == (menu, name)), "")


def tour_steps(found_one) -> list[str]:
    """(no browser here to come from: straight on)"""
    return ["hello", *(["import"] if found_one else []), "yours",
            *(["permissions"] if mac_permissions.available() else []), "sidebar", "spaces", "command", "more"]


def tour_words(window, found_one) -> dict:
    """What the tour's own pages say: {step: {picture (said aloud), title, about, rows: [(icon, text, keys)]}}."""
    from .settings import ARCHIVE_CHOICES
    keys = lambda menu, name: keys_of(window, menu, name)  # noqa: E731
    hours = window.store.settings.get("archive_after_hours", 12)
    away = (f"After {dict(ARCHIVE_CHOICES).get(hours, f'{hours} hours')} unused, today's tabs move to History → Archived Tabs"
            if hours else "Today's tabs stay until you close them")
    pages = {
        "hello": (f"{brand.NAME}'s icon", f"Welcome to {brand.NAME}",
                  "A calmer browser: your tabs down the side, the page with the window to itself.",
                  [("ph.arrow-square-in", "Bring over what you had", "") if found_one else
                   ("ph.palette", "Make it yours", ""),
                   ("ph.compass", "See how it's laid out", ""),
                   ("ph.lock-simple", f"No account to make, and {brand.NAME} doesn't track you", "")]),
        "sidebar": ("A window with its sidebar: Favorites at the top, then pinned tabs, then today's",
                    "Your tabs, down the side", "What you always use stays at the top. The rest clears itself.",
                    [("ph.star", "Favorites are there in every Space", ""),
                     ("ph.push-pin", "Pin a tab to keep it, with its own name", keys("Tabs", "Pin / Unpin Tab")),
                     ("ph.archive", away, "")]),
        "spaces": ("A window whose sidebar slides from one Space to the next, changing color",
                   "A Space for each part of life", "Work, home, a trip: each has its own tabs, name and color.",
                   [("ph.arrows-left-right", "Swipe the sidebar sideways with two fingers to change Space",
                     keys("Spaces", "Next Space")),
                    ("ph.plus", "Make one with + at the foot of the sidebar", ""),
                    ("ph.user-circle", "Give one its own profile to stay signed in to a second account", "")]),
        "command": ("The command bar over a window, with “weather” typed and what it found",
                    "One place to type", "Sites, searches, open tabs, your history, and everything Eclipse can do.",
                    [("ph.magnifying-glass", "Open it for a new tab", keys("File", "New Tab")),
                     ("ph.pencil-simple", "Change the address of the page you're on", keys("File", "Open Location…")),
                     ("ph.lightning", "Try typing “reader view”, “settings” or a sum", "")]),
        "more": ("", "Good to know", "A few things to find when you want them. This tour is in the Help menu.",
                 [("ph.columns", "Two pages side by side: Split View", keys("Tabs", "Split View…")),
                  ("ph.app-window", "Links from other apps open in a Little Window: glance, then close it or keep it", ""),
                  ("ph.book-open", "Reader View: only the words of an article", keys("View", "Reader View")),
                  ("ph.ghost", "A private window remembers nothing", keys("File", "New Private Window")),
                  ("ph.shield-check", "Ads and trackers are blocked from the start. Turn it off under View", ""),
                  ("ph.arrow-counter-clockwise", "Closed a tab too soon? Bring it back", keys("File", "Reopen Closed Tab")),
                  ("ph.keyboard", "Every shortcut, and changing them", keys("View", "Keyboard Shortcuts"))])}
    return {step: {"picture": picture, "title": title, "about": about, "rows": rows}
            for step, (picture, title, about, rows) in pages.items()}


def permissions_words() -> tuple[str, str]:
    return ("Ready for calls and maps",
            f"macOS asks once before {brand.NAME} can use each of these. Answer now, or leave them until a website needs "
            "one. Every website still has to ask you first.")


class Welcome(FadesIn, QWidget):
    """tour=True: all of it (a first launch, Help → Welcome Tour). Else only the importing."""
    esc_closes = False  # (partway through an import, or on a first launch, by accident)

    def __init__(self, window, tour=False):
        super().__init__(None, Qt.WindowType.Window)
        self.window_ = window
        self.setWindowTitle(f"Welcome to {brand.NAME}" if tour else "Import from Another Browser")
        self.setProperty("panel", True)
        self.setStyleSheet(stylesheet(window.theme))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFixedWidth(580 if tour else 540)
        self.tour = tour
        self.found = sources(window)
        self.importing = None  # (the import step: import_screen.py)
        self.permission_rows = {}  # kind: (its status, its button)
        self.found_one = any(source["kind"] != "file" for source in self.found)
        self.steps = steps = tour_steps(self.found_one) if tour else ["import"]
        self.pages = QStackedWidget()
        self.scenes = []
        self.space_label = None
        self.words = tour_words(window, self.found_one) if tour else {}
        for step in steps:
            self.pages.addWidget(self._tour_page(step) if step in self.words else getattr(self, f"_{step}_page")())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 20)
        layout.setSpacing(14)
        layout.addWidget(self.pages, 1)
        foot = QWidget()
        foot.setFixedHeight(34)  # (as tall with no buttons, on the grid of browsers)
        foot.setLayout(self._footer(tour))
        layout.addWidget(foot)
        if tour:
            self.setMinimumHeight(540)  # (the same for each page, so the buttons stay where they are)
        # (macOS's answer is given in its own window, or in System Settings: looked at again while that page shows)
        self._watch = QTimer(self, interval=1000, timeout=self._show_permissions)
        self.pages.currentChanged.connect(self._stepped)
        self._stepped()

    # --- Going through it ---------------------------------------------------------------------------------

    @property
    def step(self) -> str:
        return self.steps[self.pages.currentIndex()]

    def go_to(self, step):
        if step in self.steps:
            self.pages.setCurrentIndex(self.steps.index(step))

    def _footer(self, tour):
        row = QHBoxLayout()
        self.back = QPushButton("Back")
        self.back.clicked.connect(self._back)
        self.dots = []
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.back)
        row.addStretch(1)
        if tour:
            for _step in self.steps:
                dot = QLabel()
                dot.setFixedSize(7, 7)
                row.addWidget(dot)
                self.dots.append(dot)
            row.addStretch(1)
        self.skip = QPushButton("Skip")
        self.skip.clicked.connect(self._next)
        self.go = QPushButton()
        self.go.setObjectName("PermissionAllow")
        self.go.clicked.connect(self._go_on)
        for button in (self.skip, self.go):
            row.addWidget(button)
        for button in (self.back, self.skip, self.go):
            button.setMinimumHeight(32)
        return row

    def _back(self):
        if self.step == "import" and self.importing.stage != "pick":
            self.importing.start_over()
        else:
            self.pages.setCurrentIndex(self.pages.currentIndex() - 1)

    def _go_on(self):
        self.importing.bring_over() if self.step == "import" and self.importing.stage == "choose" else self._next()

    def _next(self):
        if self.pages.currentIndex() + 1 < len(self.steps):
            self.pages.setCurrentIndex(self.pages.currentIndex() + 1)
        else:
            self.close()

    def _stepped(self, *_):
        step, last = self.step, self.pages.currentIndex() == len(self.steps) - 1
        stage = self.importing.stage if step == "import" else None
        self.back.setVisible(bool(self.dots) or stage == "choose")
        self.back.setEnabled(stage != "going" and (self.pages.currentIndex() > 0 or stage == "choose"))
        self.skip.setVisible(bool(self.dots) and stage in ("pick", "choose", "going"))
        self.go.setVisible(stage != "pick")
        self.go.setText({"choose": "Import", "going": "Importing…"}.get(stage) or
                        ("Get Started" if step == "hello" else "Done" if last and not self.dots else
                         "Start Browsing" if last else "Continue"))
        self.go.setEnabled(stage != "going" and (stage != "choose" or self.importing.can_import))
        if step == "yours":  # (the Space an import has made yours: the starter one may have made way)
            space = self.window_.store.active_space
            self.space_label.setText(f"Your Space's color ({space.name}):")
            for swatch, (_name, color) in zip(self.swatches, PALETTE):
                swatch.setChecked(color == space.color)
        self._color_dots()
        if step == "permissions":
            self._show_permissions()
            self._watch.start()
        else:
            self._watch.stop()
        QTimer.singleShot(0, self._fit)

    def _color_dots(self):
        theme = self.window_.theme
        for index, dot in enumerate(self.dots):
            here = index == self.pages.currentIndex()
            dot.setStyleSheet(f"border-radius: 3px; background: "
                              f"{rgba(theme.accent_text) if here else rgba(theme.panel_text, 0.2)};")

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.go.isVisible():
            self.go.click()
        else:
            super().keyPressEvent(event)

    def _fit(self):
        """As tall as the page showing needs (the summary can add lines)."""
        current = self.pages.currentWidget()
        for index in range(self.pages.count()):
            page = self.pages.widget(index)
            page.setSizePolicy(page.sizePolicy().horizontalPolicy(),
                               page.sizePolicy().Policy.Preferred if page is current else page.sizePolicy().Policy.Ignored)
        self.adjustSize()

    # --- Bring your things over -------------------------------------------------------------------------

    def _heading(self, text, detail):
        title = QLabel(text)
        title.setObjectName("WelcomeTitle")
        title.setStyleSheet("font-size: 22px; font-weight: 600;")
        about = QLabel(detail)
        about.setObjectName("Hint")
        about.setWordWrap(True)
        return title, about

    def _import_page(self):
        self.importing = ImportScreen(self.window_, self.found)
        self.importing.changed.connect(self._stepped)
        return self.importing

    # --- Make it yours ------------------------------------------------------------------------------------

    def _yours_page(self):
        window = self.window_
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        if self.tour:
            scene = Scene("yours", window.theme, "A window in your Space's color")
            self.scenes.append(scene)
            v.addWidget(scene)
            v.addSpacing(6)
        for widget in self._heading("Make it yours", "Two quick things. Both are in Settings later, too."):
            v.addWidget(widget)
        v.addSpacing(8)
        default = QHBoxLayout()
        already = macos.is_ours(macos.default_browser())
        label = QLabel(f"{brand.NAME} is your default browser." if already else
                       f"Open links from other apps in {brand.NAME}.")
        label.setWordWrap(True)
        default.addWidget(label, 1)
        if not already:
            make = QPushButton("Make Default")
            make.clicked.connect(lambda: (window.set_as_default_browser(), make.setEnabled(False)))
            default.addWidget(make)
        v.addLayout(default)
        v.addSpacing(8)
        self.space_label = QLabel(f"Your Space's color ({window.store.active_space.name}):")
        v.addWidget(self.space_label)
        swatches = QHBoxLayout()
        swatches.setSpacing(8)
        self.swatches = []
        for name, color in PALETTE:
            swatch = QToolButton()
            swatch.setToolTip(name)
            swatch.setAccessibleName(f"{name} color")
            swatch.setFixedSize(30, 30)
            swatch.setCursor(Qt.CursorShape.PointingHandCursor)
            swatch.setCheckable(True)
            swatch.setChecked(color == window.store.active_space.color)
            swatch.setStyleSheet(f"QToolButton {{ background: {color}; border-radius: 15px; border: none; }}"
                                 f"QToolButton:hover, QToolButton:checked {{ "
                                 f"border: 3px solid {rgba(window.theme.panel_text)}; }}")
            swatch.clicked.connect(lambda _=False, c=color: self._color(c))
            swatches.addWidget(swatch)
            self.swatches.append(swatch)
        swatches.addStretch(1)
        v.addLayout(swatches)
        v.addStretch(1)
        return page

    # --- What macOS asks first ------------------------------------------------------------------------------

    def _permissions_page(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        for widget in self._heading(*permissions_words()):
            v.addWidget(widget)
        v.addSpacing(10)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(16)
        grid.setColumnStretch(1, 1)
        for row, (kind, (icon, name, use, _pane)) in enumerate(mac_permissions.KINDS.items()):
            picture = QLabel()
            picture.setPixmap(qta.icon(icon, color=self.window_.theme.accent_text).pixmap(24, 24))
            text = QLabel(f"<b>{name}</b><br>{use}")
            state = QLabel()
            state.setObjectName("Hint")
            button = QPushButton()
            button.setMinimumHeight(28)
            button.clicked.connect(lambda _=False, k=kind: self._permission(k))
            grid.addWidget(picture, row, 0)
            grid.addWidget(text, row, 1)
            right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            answer = QHBoxLayout()  # (one or the other, or a no and its button: at the right edge either way)
            answer.setSpacing(10)
            answer.addWidget(state)
            answer.addWidget(button)
            grid.addLayout(answer, row, 2, right)
            grid.setRowMinimumHeight(row, 34)
            self.permission_rows[kind] = (state, button)
        v.addLayout(grid)
        note = QLabel("" if mac_permissions.can_ask() else
                      f"{brand.NAME} is running from a terminal here: macOS only asks for the built app.")
        note.setObjectName("Hint")
        note.setWordWrap(True)
        note.setVisible(bool(note.text()))
        v.addSpacing(6)
        v.addWidget(note)
        v.addStretch(1)
        self._asked = set()
        return page

    def _show_permissions(self):
        for kind, (state, button) in self.permission_rows.items():
            now = mac_permissions.status(kind)
            name = mac_permissions.KINDS[kind][1]
            # (macOS asks only once: after a no, or once the screen's been asked about, it's for System Settings)
            settings = now == mac_permissions.DENIED or kind in self._asked
            state.setText("✓ Allowed" if now == mac_permissions.ALLOWED else
                          "Not allowed" if now == mac_permissions.DENIED else "")
            button.setVisible(now != mac_permissions.ALLOWED)
            button.setText("Open Settings…" if settings else "Allow…")
            button.setAccessibleName(f"{button.text().rstrip('…')}: {name}")
            button.setEnabled(mac_permissions.can_ask())

    def _permission(self, kind):
        if mac_permissions.status(kind) == mac_permissions.DENIED or kind in self._asked:
            mac_permissions.open_settings(kind)
            return
        if kind == "screen":
            self._asked.add(kind)
        mac_permissions.ask(kind, lambda: None if sip.isdeleted(self) else self._show_permissions())

    # --- Getting around ---------------------------------------------------------------------------------------

    def _scene_page(self, kind, picture, title, about, rows=()):
        """A picture, a heading, and up to three things to know: (icon, text, keys)."""
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        if picture:
            scene = Scene(kind, self.window_.theme, picture)
            self.scenes.append(scene)
            v.addWidget(scene)
            v.addSpacing(8)
        for widget in self._heading(title, about):
            v.addWidget(widget)
        v.addSpacing(8)
        for icon, text, keys in rows:
            row = QHBoxLayout()
            row.setSpacing(12)
            sign = QLabel()
            sign.setPixmap(qta.icon(icon, color=self.window_.theme.accent_text).pixmap(20, 20))
            row.addWidget(sign)
            words = QLabel(shortcuts.for_here(text))
            words.setWordWrap(True)
            row.addWidget(words, 1)
            if keys:
                chip = QLabel(keys)
                chip.setStyleSheet(f"background: {rgba(self.window_.theme.panel_text, 0.1)}; border-radius: 6px; "
                                   "padding: 3px 8px; font-weight: 600;")
                row.addWidget(chip)
            v.addLayout(row)
            v.addSpacing(4)
        v.addStretch(1)
        return page

    def _tour_page(self, step):
        words = self.words[step]
        return self._scene_page(step, words["picture"], words["title"], words["about"], words["rows"])

    def _color(self, color):
        window = self.window_
        window.set_space_color(window.store.active_space, color)
        self.setStyleSheet(stylesheet(window.theme))
        for swatch, (_name, each) in zip(self.swatches, PALETTE):
            swatch.setChecked(each == color)
        for scene in self.scenes:
            scene.set_theme(window.theme)
        self._color_dots()


class WelcomeFeature(Feature):
    """The first launch's welcome, and importing from another browser any time."""
    name = "welcome"

    def __init__(self, window):
        super().__init__(window)
        self.welcome = None

    def ready(self):
        if self.window.store.is_new and not storage.throwaway():  # (not tests, not --fresh)
            QTimer.singleShot(800, self._first)

    def _first(self):
        """The tour, once Eclipse has been told whether to move out of its installer (moving, the copy in
        Applications shows it)."""
        mover = self.window.feature("move_to_applications")
        show = lambda: self.show(tour=True)
        mover.after(show) if mover is not None else show()

    def show(self, tour=False):
        if self.welcome is not None:
            try:
                if not tour:
                    self.welcome.go_to("import")
                self.welcome.raise_()
                self.welcome.activateWindow()
                return
            except RuntimeError:  # (closed: deleted)
                pass
        if native.available():
            from .welcome_native import NativeWelcome
            self.welcome = NativeWelcome(self.window, tour)
            self.welcome.closed.connect(lambda: setattr(self, "welcome", None))
            return
        self.welcome = Welcome(self.window, tour)
        self.welcome.destroyed.connect(lambda: setattr(self, "welcome", None))
        self.welcome.show()

    def commands(self):
        return [("Import from Another Browser…", "ph.arrow-square-in", self.show),
                ("Welcome Tour", "ph.compass", lambda: self.show(tour=True))]

    def menus(self, add, menus, bar):
        add(menus["File"], "Import from Another Browser…", "", self.show)
        add(menus["Help"], "Welcome Tour", "", lambda: self.show(tour=True))


FEATURE = WelcomeFeature

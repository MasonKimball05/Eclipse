# The welcome, on a first launch: bring your things over from the browser you used before (bookmarks, history,
# passwords; Arc's Spaces and tabs), make Eclipse your own (default browser, your Space's color), answer what macOS
# asks before websites can use the camera and the like, and see how it's laid out: the sidebar, Spaces, the command
# bar. Again any time: Help → Welcome Tour. Only the importing: ⌘T or File → Import from Another Browser…
#
# Nothing is brought over unless you tick it, and passwords only after macOS asks you about that browser's key.
# Nothing is asked of macOS unless you click for it.

import os
import threading
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QFileInfo, QObject, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QApplication, QFileDialog, QFileIconProvider, QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QPushButton, QScrollArea, QStackedWidget, QToolButton, QVBoxLayout, QWidget)
import qtawesome as qta

from . import brand, browser_import, mac_permissions, macos, password_store, shortcuts, storage
from .browser_import import SAFARI
from .features import Feature
from .motion import FadesIn
from .theme import PALETTE, rgba, stylesheet
from .welcome_scenes import Scene


def _count(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


class _Secret(QObject):
    got = pyqtSignal(object)


def sources(window) -> list[dict]:
    """What could come over from this Mac: {name, what, passwords, kind, file}."""
    with_passwords = set(password_store.browsers_installed())
    found = []
    arc = window.feature("arc_import")
    if arc is not None:
        from .arc_import import arc_installed
        if arc_installed():
            found.append({"name": "Arc", "what": "Spaces, tabs, Favorites and history", "kind": "arc",
                          "passwords": "Arc" in with_passwords})
    for name in browser_import.chromium_installed():
        found.append({"name": name, "what": "Bookmarks and history", "kind": "chromium",
                      "passwords": name in with_passwords})
    if browser_import.safari_installed():
        readable = os.access(SAFARI / "Bookmarks.plist", os.R_OK)
        try:
            readable = readable and bool((SAFARI / "Bookmarks.plist").read_bytes()[:1])
        except OSError:
            readable = False  # (macOS's Full Disk Access: Safari's own files aren't Eclipse's to read)
        found.append({"name": "Safari", "kind": "safari" if readable else "safari-file", "passwords": False,
                      "what": "Bookmarks and history" if readable else
                      "Bookmarks, from the file Safari makes: File → Export → Bookmarks…"})
    return found


def keys_of(window, menu, name) -> str:
    """A menu item's shortcut as it is now (yours, if you've changed it), or ""."""
    return next((shortcuts.native(action.shortcut().toString()) for _key, group, text, action
                 in shortcuts.menu_items(window.menuBar()) if (group, text) == (menu, name)), "")


CARDS_HEIGHT = 290  # (the most the import page's browsers take before they scroll)
# A Mac app's name, where it isn't the browser's
APP_NAMES = {"Chrome": "Google Chrome", "Brave": "Brave Browser", "Edge": "Microsoft Edge"}


def browser_icon(name, theme):
    """A browser's own icon, from its app; a globe if the app isn't here (its files can outlive it)."""
    for folder in (Path("/Applications"), Path.home() / "Applications", Path("/System/Cryptexes/App/System/Applications")):
        app = folder / f"{APP_NAMES.get(name, name)}.app"
        if app.exists():
            return QFileIconProvider().icon(QFileInfo(str(app)))
    return qta.icon("ph.globe", color=theme.accent_text)


class Chip(QPushButton):
    """Something to pick: filled in with a check while it is, an outline with a plus while it isn't."""

    def __init__(self, text, theme):
        super().__init__(text)
        self.theme = theme
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(13, 13))
        self.setFixedHeight(27)
        self.toggled.connect(lambda _: self._look())
        self._look()

    def _look(self):
        theme, on = self.theme, self.isChecked()
        self.setIcon(qta.icon("ph.check-bold" if on else "ph.plus", color=theme.accent_text if on else theme.panel_text))
        fill = rgba(theme.accent, 0.24) if on else "transparent"
        self.setStyleSheet(
            f"QPushButton {{ background: {fill}; color: {rgba(theme.panel_text)}; border-radius: 13px; "
            f"padding: 4px 12px 4px 9px; border: 1px solid {'transparent' if on else rgba(theme.panel_text, 0.22)}; }}"
            f"QPushButton:hover, QPushButton:focus {{ border: 1px solid {rgba(theme.accent_text)}; }}")


class Welcome(FadesIn, QWidget):
    """tour=True: all of it (a first launch, Help → Welcome Tour). Else only the importing, and making it yours."""

    def __init__(self, window, tour=False):
        super().__init__(None, Qt.WindowType.Window)
        self.window_ = window
        self.setWindowTitle(f"Welcome to {brand.NAME}")
        self.setProperty("panel", True)
        self.setStyleSheet(stylesheet(window.theme))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFixedWidth(580 if tour else 540)
        self.tour = tour
        self.found = sources(window)
        self.picks = []  # (source, its checkbox, its passwords' checkbox or None)
        self.summary = []
        self._queue = []
        self._importing = False
        self.permission_rows = {}  # kind: (its status, its button)
        steps = ["import", "yours"]
        if tour:
            steps = ["hello", *steps, *(["permissions"] if mac_permissions.available() else []),
                     "sidebar", "spaces", "command", "more"]
        if not self.found:
            steps.remove("import")
        self.steps = steps
        self.pages = QStackedWidget()
        self.scenes = []
        self.result = self.space_label = None
        for step in steps:
            self.pages.addWidget(getattr(self, f"_{step}_page")())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 20)
        layout.setSpacing(14)
        layout.addWidget(self.pages, 1)
        layout.addLayout(self._footer(tour))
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
        self.back.clicked.connect(lambda: self.pages.setCurrentIndex(self.pages.currentIndex() - 1))
        self.dots = []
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
        self.go.clicked.connect(lambda: self.bring_over() if self.step == "import" else self._next())
        for button in (self.skip, self.go):
            row.addWidget(button)
        for button in (self.back, self.skip, self.go):
            button.setMinimumHeight(32)
        return row

    def _next(self):
        if self.pages.currentIndex() + 1 < len(self.steps):
            self.pages.setCurrentIndex(self.pages.currentIndex() + 1)
        else:
            self.close()

    def _stepped(self, *_):
        step, last = self.step, self.pages.currentIndex() == len(self.steps) - 1
        self.back.setVisible(bool(self.dots))
        self.back.setEnabled(self.pages.currentIndex() > 0)
        self.skip.setVisible(step == "import")
        self.go.setText(("Importing…" if self._importing else "Import") if step == "import" else "Get Started" if step == "hello" else
                        "Start Browsing" if last else "Continue")
        self.go.setEnabled(not (step == "import" and self._importing))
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
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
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
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        for widget in self._heading("Bring your things over",
                                    f"Pick what comes with you. {brand.NAME} only copies: your old browser stays as "
                                    "it is. You can do this again any time from the File menu."):
            v.addWidget(widget)
        v.addSpacing(6)
        cards = QWidget()
        cards.setObjectName("BrowserCards")
        cards.setStyleSheet("#BrowserCards { background: transparent; }")
        column = QVBoxLayout(cards)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        for source in self.found:
            column.addWidget(self._browser_card(source))
        column.addStretch(1)
        # (with more browsers than fit, the list scrolls: the window squeezed them to fit the screen)
        self.cards = QScrollArea()
        self.cards.setFrameShape(QFrame.Shape.NoFrame)
        self.cards.setStyleSheet("QScrollArea { background: transparent; }")
        self.cards.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cards.setWidgetResizable(True)
        self.cards.setWidget(cards)
        self.cards.viewport().setAutoFillBackground(False)
        self.cards.setFixedHeight(min(cards.sizeHint().height(), CARDS_HEIGHT))
        v.addWidget(self.cards)
        notes = []
        if any(passwords is not None for _source, _box, passwords in self.picks):
            notes.append("For passwords, macOS asks about each browser's key: choose Allow.")
        if any(source["kind"] == "safari-file" for source in self.found):
            notes.append("Safari's passwords: in the Passwords app, File → Export All Passwords, then Settings → "
                         "Passwords & Passkeys → Import.")
        note = QLabel(shortcuts.for_here("\n".join(notes)))
        note.setObjectName("Hint")
        note.setWordWrap(True)
        note.setVisible(bool(notes))
        v.addSpacing(2)
        v.addWidget(note)
        v.addStretch(1)
        return page

    def _browser_card(self, source):
        """A browser's card: its own icon, its name, and a chip to pick for each thing that could come over."""
        name, from_file = source["name"], source["kind"] == "safari-file"
        card = QFrame()
        card.setObjectName("BrowserCard")
        row = QHBoxLayout(card)
        row.setContentsMargins(14, 11, 14, 12)
        row.setSpacing(14)
        picture = QLabel()
        picture.setPixmap(browser_icon(name, self.window_.theme).pixmap(44, 44))
        row.addWidget(picture)
        column = QVBoxLayout()
        column.setSpacing(7)
        title = QLabel(name)
        title.setStyleSheet("font-size: 14px; font-weight: 600;")
        column.addWidget(title)
        chips = QHBoxLayout()
        chips.setSpacing(8)
        box = Chip("Choose its exported bookmarks…" if from_file else
                   "Spaces, tabs and history" if source["kind"] == "arc" else "Bookmarks and history",
                   self.window_.theme)
        box.setAccessibleName(f"{name}: {source['what']}")
        chips.addWidget(box)
        passwords = None
        if source["passwords"]:
            passwords = Chip("Passwords", self.window_.theme)
            passwords.setAccessibleName(f"{name}'s saved passwords")
            chips.addWidget(passwords)
        chips.addStretch(1)
        column.addLayout(chips)
        if from_file:
            box.setToolTip("In Safari: File → Export → Bookmarks…")
            hint = QLabel("First, in Safari: File → Export → Bookmarks…")
            hint.setObjectName("Hint")
            column.addWidget(hint)
            box.clicked.connect(lambda on: self._choose_file(source, box) if on else None)
        row.addLayout(column, 1)
        self.picks.append((source, box, passwords))

        def picked(_=None):
            theme = self.window_.theme
            on = box.isChecked() or (passwords is not None and passwords.isChecked())
            card.setStyleSheet(f"#BrowserCard {{ background: {rgba(theme.panel_text, 0.05)}; border-radius: 12px; "
                               f"border: 1px solid {rgba(theme.accent_text, 0.55) if on else 'transparent'}; }}")
        for chip in (box, passwords):
            if chip is not None:
                chip.toggled.connect(picked)
                chip.setChecked(not from_file)
        picked()
        return card

    def _choose_file(self, source, box):
        path, _ = QFileDialog.getOpenFileName(self, "Safari's Bookmarks", os.path.expanduser("~/Downloads"),
                                              "Exported bookmarks (*.html *.htm)")
        if path:
            source["file"] = path
            box.setText(Path(path).name)
        box.setChecked(bool(source.get("file")))

    def bring_over(self):
        """Everything ticked: bookmarks, history and Arc's setup straight away, then each browser's passwords in
        turn (each asks macOS for that browser's key first)."""
        if self._importing:
            return
        window = self.window_
        self._importing, self.summary = True, []
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for source, box, passwords in self.picks:
                if box.isChecked():
                    try:
                        self._bring(source)
                    except Exception as error:  # (Arc's import, say: the rest still come)
                        self.summary.append(f"{source['name']}: couldn't be brought over ({error})")
                if passwords is not None and passwords.isChecked():
                    self._queue.append(source["name"])
        finally:
            QApplication.restoreOverrideCursor()
        window.apply_theme()
        window._restore_space_tab()
        self._stepped()
        self._next_passwords()

    def _bring(self, source):
        window = self.window_
        try:
            if source["kind"] == "arc":
                from .arc_import import read_arc
                arc = read_arc()
                window.feature("arc_import").bring_in(arc)
                self.summary.append(f"Arc: {_count(len(arc.spaces), 'Space')} and {_count(arc.tab_count, 'tab')}")
                return
            if source["kind"] == "chromium":
                found = browser_import.read_chromium(source["name"])
            elif source["kind"] == "safari":
                found = browser_import.read_safari()
            elif source.get("file"):
                found = browser_import.read_bookmarks_file(Path(source["file"]))
            else:
                return  # (Safari, without its file chosen)
        except Exception as error:  # (a damaged file must not stop the rest coming over)
            self.summary.append(f"{source['name']}: couldn't be read ({error})")
            return
        before = list(window.store.all_tabs())
        browser_import.apply(window.store, found)
        remaining = set(map(id, window.store.all_tabs()))
        for tab in before:  # (bookmarks imported again: the old ones' pages go)
            if id(tab) not in remaining:
                window._remove_view(tab)
        if window.current_tab is not None and id(window.current_tab) not in remaining:
            window.current_tab = None
        parts = [_count(found.bookmark_count, "bookmark") if found.bookmark_count else "",
                 _count(len(found.history), "page") + " of history" if found.history else ""]
        self.summary.append(f"{source['name']}: " + (" and ".join(p for p in parts if p) or "nothing to bring"))

    def _next_passwords(self):
        if not self._queue:
            self._finished()
            return
        name = self._queue.pop(0)
        # (not the window's: closed while macOS asked for the browser's key, it went with the window, and the answer,
        # Allow, came to nothing: no passwords brought over, the browsers after it skipped, and nothing said)
        secret = self._secret = _Secret(QApplication.instance())
        secret.got.connect(lambda key, n=name: self._passwords(n, key))
        threading.Thread(target=lambda: secret.got.emit(password_store.browser_secret(name)), daemon=True).start()

    def _passwords(self, name, key):
        try:
            if key is None:
                self.summary.append(f"{name}'s passwords: not brought over (macOS wasn't allowed to share its key)")
            else:
                added, changed, _same = password_store.import_rows(password_store.read_browser(name, key), name)
                self.summary.append(f"{name}'s passwords: {added + changed} saved")
        except Exception as error:  # (locked, a damaged database: say so, and go on to the next)
            self.summary.append(f"{name}'s passwords: couldn't be brought over ({error or 'locked'})")
        finally:
            self._secret.deleteLater()
            self._next_passwords()

    def _finished(self):
        if sip.isdeleted(self):
            return  # (closed meanwhile: what came over came, with no window to say so)
        self._importing = False
        # (the Space an import has made yours: the starter one it was built for may have made way)
        space = self.window_.store.active_space
        self.space_label.setText(f"Your Space's color ({space.name}):")
        for swatch, (_name, color) in zip(self.swatches, PALETTE):
            swatch.setChecked(color == space.color)
        self.result.setText("Brought over: " + "; ".join(self.summary) + "." if self.summary else "")
        self.result.setVisible(bool(self.summary))
        if self.step == "import":  # (skipped ahead while macOS asked for a browser's key: left where you are)
            self.go_to("yours")
        self._stepped()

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
        self.result = QLabel()
        self.result.setObjectName("Hint")
        self.result.setWordWrap(True)
        self.result.hide()
        v.addWidget(self.result)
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
        for widget in self._heading("Ready for calls and maps",
                                    f"macOS asks once before {brand.NAME} can use each of these. Answer now, or leave "
                                    "them until a website needs one. Every website still has to ask you first."):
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

    def _hello_page(self):
        return self._scene_page(
            "hello", f"{brand.NAME}'s icon", f"Welcome to {brand.NAME}",
            "A calmer browser: your tabs down the side, the page with the window to itself.",
            [("ph.arrow-square-in", "Bring over what you had", "") if self.found else
             ("ph.palette", "Make it yours", ""),
             ("ph.compass", "See how it's laid out", ""),
             ("ph.lock-simple", f"No account to make, and {brand.NAME} doesn't track you", "")])

    def _sidebar_page(self):
        from .settings import ARCHIVE_CHOICES
        hours = self.window_.store.settings.get("archive_after_hours", 12)
        away = (f"After {dict(ARCHIVE_CHOICES).get(hours, f'{hours} hours')} unused, today's tabs move to History → Archived Tabs" if hours else
                "Today's tabs stay until you close them")
        return self._scene_page(
            "sidebar", "A window with its sidebar: Favorites at the top, then pinned tabs, then today's",
            "Your tabs, down the side", "What you always use stays at the top. The rest clears itself.",
            [("ph.star", "Favorites are there in every Space", ""),
             ("ph.push-pin", "Pin a tab to keep it, with its own name", keys_of(self.window_, "Tabs", "Pin / Unpin Tab")),
             ("ph.archive", away, "")])

    def _spaces_page(self):
        return self._scene_page(
            "spaces", "A window whose sidebar slides from one Space to the next, changing color",
            "A Space for each part of life", "Work, home, a trip: each has its own tabs, name and color.",
            [("ph.arrows-left-right", "Swipe the sidebar sideways with two fingers to change Space",
              keys_of(self.window_, "Spaces", "Next Space")),
             ("ph.plus", "Make one with + at the foot of the sidebar", ""),
             ("ph.user-circle", "Give one its own profile to stay signed in to a second account", "")])

    def _command_page(self):
        return self._scene_page(
            "command", "The command bar over a window, with “weather” typed and what it found",
            "One place to type", "Sites, searches, open tabs, your history, and everything Eclipse can do.",
            [("ph.magnifying-glass", "Open it for a new tab", keys_of(self.window_, "File", "New Tab")),
             ("ph.pencil-simple", "Change the address of the page you're on",
              keys_of(self.window_, "File", "Open Location…")),
             ("ph.lightning", "Try typing “reader view”, “settings” or a sum", "")])

    def _more_page(self):
        window = self.window_
        return self._scene_page(
            "more", "", "Good to know", "A few things to find when you want them. This tour is in the Help menu.",
            [("ph.columns", "Two pages side by side: Split View", keys_of(window, "Tabs", "Split View…")),
             ("ph.app-window", "Links from other apps open in a Little Window: glance, then close it or keep it", ""),
             ("ph.book-open", "Reader View: only the words of an article", keys_of(window, "View", "Reader View")),
             ("ph.ghost", "A private window remembers nothing", keys_of(window, "File", "New Private Window")),
             ("ph.shield-check", "Ads and trackers are blocked from the start. Turn it off under View", ""),
             ("ph.arrow-counter-clockwise", "Closed a tab too soon? Bring it back",
              keys_of(window, "File", "Reopen Closed Tab")),
             ("ph.keyboard", "Every shortcut, and changing them", keys_of(window, "View", "Keyboard Shortcuts"))])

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

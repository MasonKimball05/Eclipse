# Settings (⌘,): every preference in one window, plus the keyboard shortcut cheat sheet (⌘/).
#
# Most settings live in Store.settings and take effect immediately; the window calls back into
# MainWindow for anything that has to change live (ad blocking, Claude, default browser, …).

import sys
import time
from pathlib import Path

import qtawesome as qta
from PyQt6.QtCore import QRect, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                             QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                             QMessageBox, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QStackedWidget, QToolButton,
                             QVBoxLayout, QWidget)

from . import (brand, clean_links, dark_pages, macos, passwords, prompts, shortcuts, sidebar_native, spelling,
               storage, tab_titles, verified)
from .command_bar import CUSTOM_SETTING, SEARCH_ENGINES, use_custom_sites
from .download_library import BY_KIND_SETTING, REPEATS_SETTING, RULES_SETTING
from .downloads import DownloadSettingsForm, find_tool, install_hint
from .external_links import all_rules as external_rules, set_allowed as set_external
from .little import REUSE_SETTING
from .motion import FadesIn
from .permissions import set_capture_rule
from .sidebar_common import MAX_TAB_SIZE, MIN_TAB_SIZE, TAB_SIZE
from .theme import FittedLabel, quiet_scrollbars, stylesheet
from .timefmt import portable
from .webview import DEFAULT_PROFILE

ARCHIVE_CHOICES = [(12, "12 hours"), (24, "1 day"), (24 * 7, "7 days"), (24 * 30, "30 days"), (0, "Never")]
SLEEP_CHOICES = [(15, "15 minutes"), (30, "30 minutes"), (60, "1 hour"), (240, "4 hours"), (0, "Never")]
DEFAULT_SLEEP_MINUTES = 60

PAGES = [
    ("general", "ph.gear-six", "General"),
    ("tabs", "ph.squares-four", "Tabs"),
    ("privacy", "ph.shield-check", "Privacy & Ad Blocking"),
    ("passwords", "ph.key", "Passwords & Passkeys"),
    ("downloads", "ph.download-simple", "Downloads"),
    ("profiles", "ph.user-circle", "Profiles"),
    ("air", "ph.airplane-tilt", "Air Traffic Control"),
    ("shortcuts", "ph.keyboard", "Keyboard Shortcuts"),
]

# Shortcuts that aren't menu items (the menu-bar ones are read straight from the menus)
EXTRA_SHORTCUTS = [
    ("Command Bar", "⌘↩", "Browse for Me with what you've typed"),
    ("Command Bar", "⇧↩", "Go straight to the best page for it (Instant Links)"),
    ("Command Bar", "↑ ↓  ↩", "Pick a result"),
    ("Pages", "Tap ⇧ on a link", "Preview where the link goes (Claude)"),
    ("Pages", "⌘F, a question, ↩", "Ask Claude about the page"),
    ("Pages", "⇧⌘A", "Ask About This Page (a conversation beside it)"),
    ("Pages", "Esc", "Close Peek, or finish zapping"),
    ("Tabs", "Hold ⌃, tap Tab", "Go back through recent tabs (let go to switch)"),
    ("Sidebar", "Two-finger swipe", "Switch Space"),
    ("Sidebar", "Drag a tab onto the page", "Open it in Split View"),
    ("Sidebar", "Middle-click a tab", "Close it"),
    ("Little Window", "⌘O", "Open in the main window"),
    ("Little Window", "⌘L", "Edit the address"),
    ("Little Window", "⇧⌘C", "Copy the link"),
    ("Notes", "⌘B  ⌘I  ⌘U", "Bold, italic, underline"),
]


COMBO_WIDTH = 160


def _combo(options, current):
    box = QComboBox()
    for value, label in options:
        box.addItem(label, value)
    box.setCurrentIndex(max(0, box.findData(current)))
    return box


class SettingsWindow(FadesIn, QWidget):
    def __init__(self, browser):
        super().__init__(None, Qt.WindowType.Window)
        self.browser = browser
        self.store = browser.store
        self.setObjectName("SettingsWindow")
        self.setProperty("panel", True)
        self.setWindowTitle("Settings")
        self.resize(860, 640)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        side = QFrame()
        side.setObjectName("SettingsSide")
        side.setFixedWidth(220)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(10, 40, 0, 0)
        sv.setSpacing(6)
        # Search every page's settings: the pages without a match step aside, the matches light up
        self.search = QLineEdit()
        self.search.setObjectName("SettingsSearch")
        self.search.setPlaceholderText("Search settings")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._search)
        self.search.returnPressed.connect(self._jump_to_match)
        sv.addWidget(self.search)
        self.nav = QListWidget()
        self.nav.setObjectName("SettingsNav")
        self.nav.setIconSize(QSize(16, 16))
        self.nav.currentRowChanged.connect(self._show_page)
        sv.addWidget(self.nav, 1)
        layout.addWidget(side)
        self._matches: dict[int, list[QWidget]] = {}

        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.page_index = {}
        builders = {"general": self._general, "tabs": self._tabs, "privacy": self._privacy,
                    "passwords": lambda: passwords.settings_page(self),
                    "downloads": self._downloads, "profiles": self._profiles, "air": self._air_traffic,
                    "shortcuts": self._shortcuts}
        # The core's pages, and the features' (each where it asks to be: before one of the core's)
        self.page_list = [(key, icon, title) for key, icon, title in PAGES]
        for key, icon, title, build, before in self.browser.gather("settings_pages"):
            keys = [k for k, _, _ in self.page_list]
            self.page_list.insert(keys.index(before) if before in keys else len(self.page_list), (key, icon, title))
            builders[key] = lambda b=build: b(self)
        for key, icon, title in self.page_list:
            self.nav.addItem(QListWidgetItem(title))
            self.page_index[key] = self.pages.count()
            self.pages.addWidget(self._page(title, builders[key]()))
        self.apply_theme()
        self.nav.setCurrentRow(self.page_index["general"])

    def apply_theme(self):
        theme = self.browser.theme
        self.setStyleSheet(stylesheet(theme))
        for i, (_, icon, _) in enumerate(self.page_list):
            self.nav.item(i).setIcon(qta.icon(icon, color=theme.panel_text, color_active=theme.on_accent))

    def open(self, page="general"):
        self.nav.setCurrentRow(self.page_index.get(page, 0))
        self._refresh()
        self.show()
        self.raise_()
        self.activateWindow()

    def _show_page(self, row):
        if row < 0:
            return
        self.pages.setCurrentIndex(row)
        self._refresh()

    # --- Search -------------------------------------------------------------------------------

    def _search(self, text):
        query = text.strip().lower()
        for widgets in self._matches.values():
            for widget in widgets:
                widget.setProperty("match", False)
                widget.style().unpolish(widget)
                widget.style().polish(widget)
        self._matches = {}
        for i in range(self.pages.count()):
            page = self.pages.widget(i)
            hits = []
            if query:
                title = self.page_list[i][2].lower()
                for label in page.findChildren(QLabel):
                    if label.objectName() in ("SettingTitle", "") and query in label.text().lower():
                        hits.append(label.parentWidget() if label.objectName() == "SettingTitle" else label)
                for label in page.findChildren(QLabel, "Hint"):  # a word only the description has
                    row = label.parentWidget()
                    if query in label.text().lower() and row not in hits:
                        hits.append(row)
                for box in page.findChildren(QCheckBox) + page.findChildren(QPushButton):
                    if box.text() and query in box.text().lower():
                        hits.append(box)
                for combo in page.findChildren(QComboBox):  # what a choice is set to ("qwen", "google")
                    if any(query in combo.itemText(n).lower() for n in range(combo.count())):
                        hits.append(combo)
                if not hits and query in title:
                    hits = [page]  # the page itself is what you meant ("privacy")
            self._matches[i] = [h for h in hits if h is not page]
            for widget in self._matches[i]:
                widget.setProperty("match", True)
                widget.style().unpolish(widget)
                widget.style().polish(widget)
            self.nav.setRowHidden(i, bool(query) and not hits)
        if query and self.nav.isRowHidden(self.nav.currentRow()):
            first = next((i for i in range(self.nav.count()) if not self.nav.isRowHidden(i)), None)
            if first is not None:
                self.nav.setCurrentRow(first)

    def _jump_to_match(self):
        row = self.nav.currentRow()
        widgets = self._matches.get(row) or []
        if widgets:
            scroll = self.pages.widget(row)
            if isinstance(scroll, QScrollArea):
                scroll.ensureWidgetVisible(widgets[0], 40, 80)

    # --- Building blocks -----------------------------------------------------------------

    def _page(self, title, content) -> QWidget:
        body = QWidget()
        body.setObjectName("SettingsBody")
        v = QVBoxLayout(body)
        v.setContentsMargins(28, 24, 28, 24)
        v.setSpacing(14)
        heading = QLabel(title)
        heading.setObjectName("PanelTitle")
        v.addWidget(heading)
        v.addWidget(content)
        v.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidget(body)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        return quiet_scrollbars(scroll)

    def _card(self, rows) -> QFrame:
        card = QFrame()
        card.setObjectName("OptionsCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 6, 16, 6)
        v.setSpacing(0)
        for i, row in enumerate(rows):
            if i:
                line = QFrame()
                line.setObjectName("SettingsLine")
                line.setFixedHeight(1)
                v.addWidget(line)
            v.addWidget(row)  # (first: until it's in the layout, a row counts as hidden)
            if i:
                row.separator = line  # (hidden with the row: a hidden row leaves no stray line)
                line.setVisible(not row.isHidden())
        return card

    def _row(self, title, description, control=None, plain=False) -> QWidget:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 10, 0, 10)
        h.setSpacing(16)
        text = QVBoxLayout()
        text.setSpacing(2)
        title, description = shortcuts.for_here(title), shortcuts.for_here(description)  # (Windows' keys, off a Mac)
        label = QLabel(title)
        if plain:  # (words from a web page, never HTML)
            label.setTextFormat(Qt.TextFormat.PlainText)
        label.setObjectName("SettingTitle")
        text.addWidget(label)
        desc = None
        if description:
            desc = QLabel(description)
            if plain:
                desc.setTextFormat(Qt.TextFormat.PlainText)
            desc.setObjectName("Hint")
            desc.setWordWrap(True)
            text.addWidget(desc)
        h.addLayout(text, 1)
        row.setting = (label, desc, control)  # (what native Settings reads it by: settings_native.py)
        if control is not None:
            if isinstance(control, QComboBox):
                control.setMinimumWidth(COMBO_WIDTH)  # (a page's menus line up, whatever their choice says)
            h.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def _stack(self, *widgets) -> QWidget:
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)
        for w in widgets:
            v.addWidget(w)
        return box

    def _setting(self, key, value):
        self.store.settings[key] = value
        self.store.schedule_save()

    def _mirror(self, widget, read):
        """`widget` shows what `read()` says each time this window shows: its setting's also changed from menus and
        the command bar (Do Not Disturb, say), and a control built once went stale, its next click undoing it."""
        self.__dict__.setdefault("_mirrors", []).append((widget, read))
        return widget

    def _sync_mirrors(self):
        for widget, read in self.__dict__.get("_mirrors", []):
            widget.blockSignals(True)  # (showing it isn't a change)
            try:
                if isinstance(widget, QComboBox):
                    widget.setCurrentIndex(max(0, widget.findData(read())))
                else:
                    widget.setChecked(bool(read()))
            finally:
                widget.blockSignals(False)

    def _space_name_switch(self):
        from .space_name import SETTING
        box = QCheckBox()
        box.setChecked(bool(self.store.settings.get(SETTING, True)))
        box.toggled.connect(lambda on: (self._setting(SETTING, on), self.browser.feature("space_name").update()))
        return box

    def _native_sidebar_switch(self):
        box = QCheckBox()
        box.setChecked(bool(self.store.settings.get(sidebar_native.SETTING, True)))

        def toggled(on):
            self._setting(sidebar_native.SETTING, on)
            self.browser.sidebar.use_native(on)
        box.toggled.connect(toggled)
        return box

    def _side_combo(self):
        box = _combo([("left", "On the left"), ("right", "On the right")],
                     "right" if self.browser.sidebar_on_right else "left")
        box.currentIndexChanged.connect(lambda: self.browser.set_sidebar_side(box.currentData()))
        self.side_box = box
        # (each of these also changed from menus: shown as it was, a click on what it already was did nothing)
        return self._mirror(box, lambda: "right" if self.browser.sidebar_on_right else "left")

    def _tab_size_field(self):
        from .sidebar_common import TAB_SIZE_SETTING, tab_size
        box = QSpinBox()
        box.setRange(MIN_TAB_SIZE, MAX_TAB_SIZE)
        box.setSuffix(" px")
        box.setKeyboardTracking(False)  # (typed: used once it's all there, not at the 1 of 16)
        box.setValue(tab_size(self.store.settings.get(TAB_SIZE_SETTING)))
        reset = QPushButton("Reset")
        reset.setVisible(box.value() != TAB_SIZE)
        reset.clicked.connect(lambda: box.setValue(TAB_SIZE))

        def changed(size):
            self._setting(TAB_SIZE_SETTING, size)
            self.browser.sidebar.tab_size_changed()
            reset.setVisible(size != TAB_SIZE)
        box.valueChanged.connect(changed)
        self.tab_size_box = box
        both = QWidget()
        row = QHBoxLayout(both)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(reset)
        row.addWidget(box)
        return both

    def _dark_switch(self):
        box = QCheckBox()
        box.setChecked(self.store.settings.get(dark_pages.SETTING, False))
        box.toggled.connect(lambda on: (self._setting(dark_pages.SETTING, on), self.browser.apply_dark_pages()))
        self.dark_box = box
        return box

    def _icon_choices(self):
        """Every look of the eclipse, to pick the app's icon from."""
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 0, 0, 10)
        grid.setSpacing(6)
        self.icon_group = QButtonGroup(box)
        self.icon_group.setExclusive(True)
        current = brand.chosen_look(self.store.settings)
        for i, look in enumerate(brand.LOOKS):
            button = QToolButton()
            button.setObjectName("IconChoice")
            button.setCheckable(True)
            button.setChecked(look == current)
            button.setIcon(QIcon(QPixmap.fromImage(brand.icon_image(96, look))))
            button.setIconSize(QSize(48, 48))
            button.setToolTip(brand.LABELS[look])
            button.setAccessibleName(f"{brand.LABELS[look]} icon")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, chosen=look: self._choose_icon(chosen))
            self.icon_group.addButton(button)
            grid.addWidget(button, i // 6, i % 6)
        grid.setColumnStretch(6, 1)
        return box

    def _choose_icon(self, look):
        from PyQt6.QtWidgets import QApplication
        self._setting(brand.SETTING, look)
        brand.apply_icon(QApplication.instance(), self.store.settings)
        brand.keep_icon(self.store.settings, picked=True)

    def _toggle_spelling(self, on):
        lang = spelling.language(self.store.settings.get("spell_check_language"))
        if on and lang is None:
            self.spell_box.setChecked(False)  # (first: turned off, it said nothing, the note cleared again)
            self._spell_note("There's no dictionary for your Mac's language yet.")
            return
        self._setting(spelling.SETTING, on)
        if not on or spelling.installed(lang):
            self._spell_note("")
            self.browser.apply_spelling()
            return
        if self._spell_download is not None:
            return
        self._spell_note("Downloading the dictionary (once, a few hundred KB)…")
        self._spell_download = download = spelling.DictionaryDownload(lang, self)

        def done(ok, message):
            self._spell_download = None
            download.deleteLater()
            if ok and self.store.settings.get(spelling.SETTING):
                self.browser.apply_spelling()
            if not ok:
                self.spell_box.setChecked(False)  # (first: the note it then said was cleared by turning it off)
            self._spell_note(message if not ok else "")
        download.finished.connect(done)

    # --- Pages ---------------------------------------------------------------------------

    def _updates_row(self, feature):
        """Updates: the version that's running, what the last look found, and (while it comes) the download."""
        from PyQt6 import sip
        from PyQt6.QtWidgets import QProgressBar
        from .self_update import this_version
        updater = feature.updater
        control = QWidget()
        h = QHBoxLayout(control)
        h.setContentsMargins(0, 0, 0, 0)
        auto = QCheckBox("Automatically")
        auto.setChecked(self.store.settings.get("app_updates", True))
        auto.toggled.connect(lambda on: self._setting("app_updates", on))
        check = QPushButton("Check Now")
        check.clicked.connect(feature.check)
        h.addWidget(auto)
        h.addWidget(check)
        row = self._row("Updates", " ", control)
        line = row.findChildren(QLabel, "Hint")[0]
        # (under the words, while there's an update: its button, then the download's progress)
        bar = QProgressBar()
        bar.setFixedSize(220, 6)
        bar.setTextVisible(False)
        install = QPushButton("Update && Restart")
        install.setObjectName("PermissionAllow")
        install.clicked.connect(lambda: updater.update_and_restart())
        cancel = QPushButton("Cancel Download")
        cancel.clicked.connect(lambda: updater.cancel())
        pause = QPushButton("Pause")
        pause.clicked.connect(lambda: updater.pause())
        wait = QPushButton("Install When I Quit")
        wait.clicked.connect(lambda: updater.fetch_for_quit())
        below = QWidget()
        b = QHBoxLayout(below)
        b.setContentsMargins(0, 6, 0, 0)
        b.setSpacing(12)
        for widget in (install, wait, bar, pause, cancel):
            b.addWidget(widget)
        b.addStretch(1)
        row.layout().itemAt(0).layout().addWidget(below)
        version = this_version()

        def show():
            if sip.isdeleted(line):
                return
            status = updater.status
            state = status.get("state")
            found = (f"{status.get('version') or 'A new version'} is ready" if "build" in status else
                     f"{status.get('behind', 0)} new change{'s' if status.get('behind') != 1 else ''} on GitHub")
            words = {
                "idle": f"Once a day, {brand.NAME} looks for a newer version and offers it.",
                "checking": "Checking…",
                "current": "Up to date.",
                "available": found + (": " + "; ".join(status["subjects"][:3]) if status.get("subjects") else "") + ".",
                "blocked": f"{found}, but it can't update itself: {status.get('reason', '')}",
                "unavailable": status.get("reason", "Couldn't check."),
                "downloading": f"Downloading {status.get('version', 'the update')}… {status.get('percent', 0)}%",
                "failed": status.get("reason", "The update didn't work."),
                "ready": f"{status.get('version') or 'A new version'} is ready, and goes in when you quit {brand.NAME}.",
            }
            if status.get("canceled"):
                words["available"] = f"Download canceled. {found}."
            if status.get("detail"):  # (how fast, how long, and why it's slow or stopped)
                started = status["title"].startswith("Downloading")
                words["downloading"] = f"{words['downloading'] if started else status['title']}\n{status['detail']}"
            elif status.get("title"):
                words["downloading"] = status["title"]
            retry = state == "failed" and "build" in updater._found
            install.setText("Try Again" if retry else "Restart Now" if state == "ready" else "Update && Restart")
            pause.setText("Resume" if status.get("paused") else "Pause")
            pause.setVisible(state == "downloading" and bool(status.get("can_pause")))
            wait.setVisible(state == "available" and "build" in status)
            line.setText(f"{version}\n{words.get(state, '')}")
            bar.setVisible(state == "downloading")
            bar.setValue(status.get("percent", 0))
            install.setVisible(state in ("available", "ready") or retry)
            cancel.setVisible(state == "downloading")
            below.setVisible(state in ("available", "downloading", "ready") or retry)
            check.setEnabled(state not in ("checking", "downloading"))
        updater.status_changed.connect(show)
        show()
        return row

    def _updates_on_quit_row(self):
        from .self_update import ON_QUIT
        box = QCheckBox()
        box.setChecked(bool(self.store.settings.get(ON_QUIT, False)))
        box.toggled.connect(lambda on: self._setting(ON_QUIT, on))
        return self._row("Install updates when you quit", "New versions download by themselves while you browse, and go "
                         f"in when you quit {brand.NAME}, so nothing restarts while you're using it.", box)

    def _verified_row(self):
        """This copy of Eclipse: Verified (a signed release, unchanged), or why not."""
        seal = QLabel()
        word = QLabel()
        word.setObjectName("SettingTitle")
        control = QWidget()
        h = QHBoxLayout(control)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        h.addWidget(seal)
        h.addWidget(word)
        row = self._row(f"This copy of {brand.NAME}", " ", control)
        line = row.findChildren(QLabel, "Hint")[0]
        check = verified.this_copy()

        def show():
            from PyQt6 import sip
            if sip.isdeleted(word):
                return
            state = check.state
            heading, about = verified.WORDS[state]
            icon, color = {verified.VERIFIED: ("ph.shield-check-fill", "#30d158"),
                           verified.CHANGED: ("ph.shield-warning-fill", "#ff9f0a"),
                           verified.CHECKING: ("ph.hourglass", "#8e8e93")}.get(state, ("ph.shield",
                                                                                          "#8e8e93"))
            seal.setPixmap(qta.icon(icon, color=color).pixmap(QSize(20, 20)))
            word.setText(heading)
            line.setText(about)
        check.changed.connect(show)
        show()
        return row

    def _general(self):
        self.default_status = QLabel()
        self.default_status.setObjectName("Hint")
        self.default_btn = QPushButton("Make Default")
        self.default_btn.clicked.connect(self.browser.set_as_default_browser)
        default_row = self._row("Default browser", "", self.default_btn)
        default_row.layout().itemAt(0).layout().addWidget(self.default_status)

        links = _combo([("little", "Little Window"), ("tab", "New Tab")],
                       self.store.settings.get("external_links", "little"))
        links.currentIndexChanged.connect(lambda: self._setting("external_links", links.currentData()))
        self._mirror(links, lambda: self.store.settings.get("external_links", "little"))
        reuse = QCheckBox()
        reuse.setChecked(bool(self.store.settings.get(REUSE_SETTING, False)))
        reuse.toggled.connect(lambda on: self._setting(REUSE_SETTING, on))
        self._mirror(reuse, lambda: bool(self.store.settings.get(REUSE_SETTING, False)))
        engine = _combo([(k, name) for k, (name, _) in SEARCH_ENGINES.items()],
                        self.store.settings.get("search_engine", "google"))
        engine.currentIndexChanged.connect(lambda: self._setting("search_engine", engine.currentData()))

        space_btn = QPushButton("Edit Space…")
        space_btn.clicked.connect(lambda: (self.browser.bring_to_front(), self.browser.edit_space()))
        theme_btn = QPushButton("Edit Theme…")
        theme_btn.clicked.connect(lambda: (self.browser.bring_to_front(), self.browser.edit_space_theme()))
        appearance = QWidget()
        h = QHBoxLayout(appearance)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(space_btn)
        h.addWidget(theme_btn)
        backup_box = QWidget()
        b = QHBoxLayout(backup_box)
        b.setContentsMargins(0, 0, 0, 0)
        for label, slot in (("Back Up…", self.browser.back_up), ("Restore…", self.browser.restore_backup)):
            button = QPushButton(label)
            button.clicked.connect(slot)
            b.addWidget(button)

        updater = self.browser.feature("self_update")

        self.spell_box = QCheckBox()
        self.spell_box.setChecked(self.store.settings.get(spelling.SETTING, False))
        self.spell_box.toggled.connect(self._toggle_spelling)
        self.spell_status = QLabel()
        self.spell_status.setObjectName("Hint")
        self.spell_status.hide()  # (only while there's something to say: an empty line left a gap)
        spell_row = self._row("Check spelling while typing", "Underlines misspelled words in text fields; "
                                                             "right-click one for corrections. Checked on this Mac.",
                              self.spell_box)
        spell_row.layout().itemAt(0).layout().addWidget(self.spell_status)
        self._spell_download = None
        self.keep_running_box = QCheckBox()
        self.keep_running_box.setChecked(self.browser.keeps_running())
        self.keep_running_box.toggled.connect(self._toggle_keep_running)
        keep_row = self._row("Keep running when the window closes", "Like other Mac apps: closing the window "
                             "leaves Eclipse in the Dock, and clicking it brings your tabs back. ⌘Q quits.",
                             self.keep_running_box)
        self.handoff_box = QCheckBox()
        self.handoff_box.setChecked(self.store.settings.get("handoff", True))
        self.handoff_box.toggled.connect(self._toggle_handoff)
        handoff_row = self._row("Offer pages to your iPhone and iPad (Handoff)", "The page you're on shows in "
                                "their app switcher, to carry on reading there. Not private windows.",
                                self.handoff_box)
        spotlight_row = self._feature_box("spotlight", "Show Spaces and pinned tabs in Spotlight",
                                          "Find them with ⌘Space, like apps and documents. Not Today's tabs, "
                                          "nor private windows.")
        battery = "Battery saver" if sys.platform == "win32" else "Low Power Mode"
        saver_row = self._feature_box("power_saver", f"Save energy in {battery}",
                                      f"While your {'PC' if sys.platform == 'win32' else 'Mac'} saves its battery: "
                                      "background tabs pause, idle ones sleep sooner, and things appear instead of "
                                      "moving.", ("darwin", "win32"))
        # (hidden, never setVisible(True): with no parent yet, that would make a row a window of its own)
        if sys.platform != "darwin":
            keep_row.hide()
        if sys.platform != "darwin" or self.browser.feature("handoff") is None:
            handoff_row.hide()
        self.sync_box = QCheckBox()
        self.sync_box.setChecked(bool(self.store.settings.get("sync")))
        self.sync_box.toggled.connect(self._toggle_sync)
        self.sync_status = QLabel()
        self.sync_status.setObjectName("Hint")
        self.sync_status.setWordWrap(True)
        sync_row = self._row("Sync with your other Macs and PCs", "Spaces, their pinned tabs and folders, and "
                             "Favorites, through iCloud Drive. Today's tabs aren't synced.", self.sync_box)
        sync_row.layout().itemAt(0).layout().addWidget(self.sync_status)
        tabs_row = self._feature_box("other_tabs", "List your tabs on your other computers", "Each computer's Today "
                                     "tabs, in ⌘T and the Library on the others, to open there. Goes through Sync; "
                                     "turn it on on each one.", platforms=("darwin", "win32"), default=False)
        sync_card = self._card([sync_row, tabs_row])
        if self.browser.feature("sync") is None:
            sync_card.hide()

        self.shortcut_list = QListWidget(self)  # (a parent from the start: shown, it's never a window of its own)
        self.shortcut_list.setObjectName("SettingsList")
        add_shortcut = QPushButton("Add…")
        add_shortcut.clicked.connect(self._add_search_shortcut)
        self.remove_shortcut = QPushButton("Remove")
        self.remove_shortcut.clicked.connect(self._remove_search_shortcut)
        shortcut_buttons = QWidget()
        sb = QHBoxLayout(shortcut_buttons)
        sb.setContentsMargins(0, 0, 0, 0)
        sb.addWidget(add_shortcut)
        sb.addWidget(self.remove_shortcut)
        self._fill_search_shortcuts()

        return self._stack(
            self._card([self._verified_row()]),
            self._card([default_row,
                        self._row("Open links from other apps in",
                                  "Like Arc, a Little window is quick to glance at and close. ⌘O keeps it.", links),
                        self._row("Use the Little window already open",
                                  "The next link from another app opens in it, and Back goes to the page before. One "
                                  "that's kept on top, playing sound, or has something typed in it is left alone.",
                                  reuse),
                        self._row("Search engine", "Used by the command bar and Little windows.", engine),
                        spell_row, keep_row, handoff_row, spotlight_row, saver_row]),
            sync_card,
            self._card([self._row("Search shortcuts", "Your own sites to search from ⌘T: type the keyword and a "
                                                      "space (\u201cparl budget\u201d), or the keyword and Tab. "
                                                      "Built-in ones: yt, gh, w, r, x, az, so, npm, pypi…",
                                  shortcut_buttons),
                        self.shortcut_list]),
            self._card([self._row("Look", "Each Space has its own name, icon, color and theme. "
                                          "Right-click a Space to change it.", appearance),
                        self._row("Sidebar", "Which side of the window the sidebar is on.", self._side_combo()),
                        *([self._row("Space's name at the top", "Beside the window's buttons, rather than over its "
                                     "tabs. Click it to edit the Space, or go to another profile.", self._space_name_switch())]
                          if self.browser.feature("space_name") is not None else []),
                        self._row("Tab size", f"How big the sidebar's tab titles are, in pixels. Rows and icons follow. "
                                              f"From {MIN_TAB_SIZE} to {MAX_TAB_SIZE}; the default is {TAB_SIZE}.",
                                  self._tab_size_field()),
                        *([self._row("Native sidebar", "Your Spaces' tabs drawn by macOS itself: smoother "
                                     "switching (a swipe follows your fingers, at your display's own rate). Turn it "
                                     "off for the classic sidebar.", self._native_sidebar_switch())]
                          if sidebar_native.available() else []),
                        self._row("Dark websites", "Pages that only come in light are darkened (images stay as "
                                                   "they are). Leave a site light from the shield in the address "
                                                   "bar.", self._dark_switch()),
                        self._row("App icon", "Changes in the Dock right away; Finder and Launchpad show it "
                                              "after the next app build." if sys.platform == "darwin" else
                                              "Changes in the taskbar and the window right away.", None),
                        self._icon_choices()]),
            self._top_bar_card(),
            self._card([self._row("Backup", "Spaces, tabs, settings, notes, Boosts, userscripts, extensions, "
                                            "passwords and passkeys (locked with your recovery PIN) in one file. "
                                            "Cookies aren't included.", backup_box),
                        *([self._import_row()] if self.browser.feature("welcome") is not None else []),
                        *([self._updates_row(updater)] if updater is not None else [])]),
        )

    def _top_bar_card(self):
        """Dia's touches, each off until it's turned on."""
        bar = self.browser.feature("top_bar")

        def switch(key, title, hint, needs_bar=False, usual=False):
            box = QCheckBox()
            box.setChecked(bool(self.store.settings.get(key, usual)))
            self._mirror(box, lambda: bool(self.store.settings.get(key, usual)))

            def changed(on):
                self._setting(key, on)
                if bar is not None:
                    bar.setting_changed()
                self.browser.sidebar.update_nav()  # (the address, as it's now to be shown)
                ext = self.browser.feature("extensions")
                if ext is not None:
                    ext.update_pill(self.browser.current_tab)
            box.toggled.connect(changed)
            row = self._row(title, hint, box)
            if needs_bar and bar is None:
                row.hide()
            return row

        def show_add():
            """The top bar's own options: there only while the bar's on."""
            on = bar is not None and bool(self.store.settings.get("top_bar", False))
            for row in (plain, add):
                row.setVisible(on)
                if getattr(row, "separator", None) is not None:
                    row.separator.setVisible(on)
            return on
        plain = switch("top_bar_plain", "Plain address", "Just the site, as text. Point at it for the whole address "
                       "and the shield.", usual=True)
        add = switch("top_bar_add", "“Add” button", "A + Add button at the end of the top bar, for a new tab (⌘T).")
        for row in (plain, add):
            row.sub_option = True  # (indented under the row above: here, and by native Settings)
            row.layout().setContentsMargins(24, 10, 0, 10)
        top = switch("top_bar", "Top bar", "The window's buttons, back, forward, reload and the address in one slim "
                     "bar across the top of the window, as Dia has it. The sidebar keeps your tabs.", needs_bar=True)
        box = top.setting[2]
        box.toggled.connect(lambda _on: show_add())
        self._mirror(box, show_add)  # (and each time this window shows, with the switch itself)
        card = self._card([
            top,
            plain,
            add,
            switch("address_shows_title", "Show the page's title in the address", "“github.com / Pull requests” "
                   "rather than the site alone: the site first, so whose page it is always shows."),
            switch("extension_icons_shown", "Show every extension's icon", "Each extension gets its own button "
                   "beside the address, as if pinned, rather than waiting in the puzzle piece's menu."),
        ])
        show_add()
        return card

    def _import_row(self):
        """Bring things over again from Arc, Chrome, Safari… (import_screen.py, in a window of its own)."""
        button = QPushButton("Import…")
        button.clicked.connect(lambda: self.browser.feature("welcome").show())
        return self._row("Import from another browser", "Pick from the browsers on this computer: Arc's Spaces and "
                         "tabs, or another's bookmarks, history and passwords. Importing again replaces the pinned "
                         "tabs that came from that browser with what it has now.", button)

    def _start_parts(self) -> list:
        """A switch for each part of the start view, under its own."""
        from .start_view import PARTS, hidden_parts
        rows = []
        for part, label in PARTS:
            box = QCheckBox()
            box.setChecked(part not in hidden_parts(self.store))
            box.toggled.connect(lambda on, p=part: self.browser.content.empty.set_part(p, on))
            self._mirror(box, lambda p=part: p not in hidden_parts(self.store))  # (also from its right-click menu)
            row = self._row(label, "", box)
            row.sub_option = True
            row.layout().setContentsMargins(24, 10, 0, 10)
            rows.append(row)
        return rows

    def _tabs(self):
        archive = _combo(ARCHIVE_CHOICES, self.store.settings.get("archive_after_hours", 12))
        archive.currentIndexChanged.connect(lambda: self._setting("archive_after_hours", archive.currentData()))
        self._mirror(archive, lambda: self.store.settings.get("archive_after_hours", 12))
        sleep = _combo(SLEEP_CHOICES, self.store.settings.get("sleep_after_minutes", DEFAULT_SLEEP_MINUTES))
        sleep.currentIndexChanged.connect(lambda: self._setting("sleep_after_minutes", sleep.currentData()))
        peek = QCheckBox()
        peek.setChecked(self.store.settings.get("peek_enabled", True))
        peek.toggled.connect(lambda on: self._setting("peek_enabled", on))
        self._mirror(peek, lambda: self.store.settings.get("peek_enabled", True))
        tidy = QCheckBox()
        tidy.setChecked(self.store.settings.get(tab_titles.SETTING, True))
        tidy.toggled.connect(lambda on: (self._setting(tab_titles.SETTING, on), self.browser.sidebar.rebuild()))
        previews = QCheckBox()
        previews.setChecked(self.store.settings.get("tab_previews", True))
        previews.toggled.connect(lambda on: (self._setting("tab_previews", on), self.browser.sidebar.rebuild()))
        mini = QCheckBox()
        mini.setChecked(self.store.settings.get("mini_player_enabled", True))
        mini.toggled.connect(lambda on: self._setting("mini_player_enabled", on))
        ctrl_tab = _combo([("recent", "Recent tabs (like Arc)"), ("sidebar", "Sidebar order")],
                          self.store.settings.get("ctrl_tab", "recent"))
        ctrl_tab.currentIndexChanged.connect(lambda: self._setting("ctrl_tab", ctrl_tab.currentData()))
        page_drag = QCheckBox()
        page_drag.setChecked(self.store.settings.get("page_drag", True))
        page_drag.toggled.connect(lambda on: self._setting("page_drag", on))
        swipes = QCheckBox()
        swipes.setChecked(self.store.settings.get("swipe_navigation", True))
        swipes.toggled.connect(lambda on: self._setting("swipe_navigation", on))
        from .start_view import shown_in
        start = QCheckBox()
        start.setChecked(all(map(shown_in, self.store.spaces)))
        start.toggled.connect(lambda on: (self.browser.content.empty.set_everywhere(on), show_parts()))
        parts = self._start_parts()

        def show_parts():  # (there only while a Space has one)
            on = any(map(shown_in, self.store.spaces))
            for row in parts:
                row.setVisible(on)
                if getattr(row, "separator", None) is not None:
                    row.separator.setVisible(on)
            return all(map(shown_in, self.store.spaces))
        memory_row = self._feature_box("memory_saver", "Sleep tabs when memory runs low",
                                       "When your " + ("PC" if sys.platform == "win32" else "Mac") + " is short "
                                       "of memory, the tabs you've gone longest without using sleep first, so "
                                       "everything else stays quick.", ("darwin", "win32"))
        banners = QCheckBox()
        banners.setChecked(not self.store.settings.get("notifications_dnd", False))
        banners.toggled.connect(lambda on: self._setting("notifications_dnd", not on))
        self._mirror(banners, lambda: not self.store.settings.get("notifications_dnd", False))
        card = self._card([
            self._row("Archive Today tabs after", "Unpinned tabs you haven't used for this long move to the "
                                                  "archive (in the search button at the bottom of the sidebar).", archive),
            self._row("Put idle tabs to sleep after", "Sleeping tabs free their memory and reload, where you'd "
                                                      "scrolled to, when you click them. Tabs playing audio never "
                                                      "sleep.", sleep),
            memory_row,
            self._row("Peek", "Links opened from pinned tabs and favorites float over the page instead of "
                              "opening a new tab.", peek),
            self._row("Start page with no tab open", "The Space's name, a search bar, your most-visited sites "
                                                     "and recently closed tabs. Off, it's just the Space's "
                                                     "background, like Arc's. This sets every Space; to choose for "
                                                     "one, right-click its name in the sidebar.",
                      start),
            *parts,
            self._row("Tidy tab titles", "Like Arc Max: the sidebar leaves the site's name out of a tab's title "
                                         "(its icon says it), so “Q3 plan - Google Docs” shows as “Q3 plan”.",
                      tidy),
            self._row("Tab previews", "Rest the pointer on a tab in the sidebar to see a picture of its page, "
                                      "as it was when you last left it.", previews),
            self._row("Mini player", "Switch away from a tab that's playing a video and it keeps playing in a "
                                     "small floating window.", mini),
            self._row("⌃Tab switches between", "Recent tabs: hold ⌃ and tap Tab to go back through the tabs you "
                                               "used last, then let go.", ctrl_tab),
            *([self._row("Swipe to go back", "Swipe right with two fingers on a page to go back, left to go "
                                          "forward. Pages that scroll sideways keep the swipe.", swipes)] if self.browser.feature("gestures") else []),
            *([self._row("Move the window by a page's top bar", "Drag an empty part of the top of a page, YouTube's bar "
                                                              "say. Links, buttons and text there work as ever.",
                         page_drag)] if self.browser.feature("page_drag") and sys.platform == "darwin" else []),
            self._row("Notification banners", "Sites you've allowed to notify you show a banner in the corner "
                                              "of the window. Off is Do Not Disturb: unread badges still update.",
                      banners),
        ])
        show_parts()
        self._mirror(start, show_parts)
        return self._stack(card)

    def _autoplay_box(self):
        from .window import AUTOPLAY_SETTING
        box = QCheckBox()
        box.setChecked(self.store.settings.get(AUTOPLAY_SETTING, False))
        box.toggled.connect(lambda on: (self._setting(AUTOPLAY_SETTING, on), self.browser.apply_autoplay()))
        return box

    def _privacy(self):
        blocker = self.browser.adblock
        index_box = QCheckBox()
        index_box.setChecked(self.browser.page_index.enabled)
        index_box.toggled.connect(lambda on: self._setting("page_index", on))
        clear_index = QPushButton("Clear")
        clear_index.clicked.connect(lambda: (self.browser.page_index.clear(),
                                             self.browser.toast("Cleared the text of pages you've read")))
        index_row = QWidget()
        ir = QHBoxLayout(index_row)
        ir.setContentsMargins(0, 0, 0, 0)
        ir.addWidget(index_box)
        ir.addWidget(clear_index)
        from .page_index import excluded_sites_form  # (banks, health and mail are on it from the start)
        excluded_sites = QPushButton("Excluded Sites…")
        excluded_sites.clicked.connect(lambda: excluded_sites_form(self, self.browser))
        ir.addWidget(excluded_sites)
        since_box = QCheckBox()  # (since.py)
        since_box.setChecked(self.store.settings.get("new_since", True))
        since_box.toggled.connect(lambda on: self._setting("new_since", on))
        cookie_box = QCheckBox()
        cookie_box.setChecked(blocker.reject_cookies)
        cookie_box.toggled.connect(blocker.set_reject_cookies)
        self._mirror(cookie_box, lambda: blocker.reject_cookies)  # (also from the shield's menu, Site Settings)
        clean_box = QCheckBox()
        clean_box.setChecked(self.browser.store.settings.get(clean_links.SETTING, True))
        clean_box.toggled.connect(lambda on: (self.browser.store.settings.__setitem__(clean_links.SETTING, on),
                                              self.browser.store.schedule_save()))
        self.block_box = QCheckBox()
        self.block_box.setChecked(blocker.enabled)
        self.block_box.toggled.connect(lambda on: on != blocker.enabled and self.browser.toggle_adblock())
        self._mirror(self.block_box, lambda: blocker.enabled)
        self.block_info = QLabel()
        self.block_info.setObjectName("Hint")
        update = QPushButton("Update Now")
        update.clicked.connect(lambda: (blocker.update_lists(force=True), self.block_info.setText("Updating…")))
        lists_row = self._row("Block lists", "Peter Lowe's list and the StevenBlack hosts list, refreshed weekly.",
                              update)
        lists_row.layout().itemAt(0).layout().addWidget(self.block_info)

        self.allowed = QListWidget()
        self.allowed.setObjectName("SettingsList")
        self.allowed_empty = QLabel("None — ads are blocked everywhere.")
        self.allowed_empty.setObjectName("Hint")
        self.unallow_btn = QPushButton("Block Again")
        self.unallow_btn.clicked.connect(self._unallow_site)
        allowed_box = QWidget()
        v = QVBoxLayout(allowed_box)
        v.setContentsMargins(0, 0, 0, 10)
        v.addWidget(self.allowed_empty)
        v.addWidget(self.allowed)
        v.addWidget(self.unallow_btn, 0, Qt.AlignmentFlag.AlignRight)

        clear_history = QPushButton("Clear History…")
        clear_history.clicked.connect(self._clear_history)

        # Site permissions: everything allowed or blocked, from any profile
        self.perm_list = QListWidget()
        self.perm_list.setObjectName("SettingsList")
        self.perm_empty = QLabel("No site has asked for anything yet.")
        self.perm_empty.setObjectName("Hint")
        self.perm_remove = QPushButton("Remove")
        self.perm_remove.clicked.connect(self._remove_permission)
        perm_box = QWidget()
        pv = QVBoxLayout(perm_box)
        pv.setContentsMargins(0, 0, 0, 10)
        pv.addWidget(self.perm_empty)
        pv.addWidget(self.perm_list)
        pv.addWidget(self.perm_remove, 0, Qt.AlignmentFlag.AlignRight)
        report_button = QPushButton("Show Report…")
        report_button.clicked.connect(lambda: self.browser.feature("privacy_report").show())
        report_row = self._row("Privacy Report", "The trackers blocked over the last 30 days, by the company behind "
                                                 "them, and the sites that tried hardest. Each site's is in the "
                                                 "shield's menu too.", report_button)
        if self.browser.feature("privacy_report") is None:
            report_row.hide()
        return self._stack(
            self._card([self._row("Site permissions", "Camera, microphone, location, notifications and links that "
                                                      "open other apps you've allowed or blocked. Removing one "
                                                      "means the site asks again. "
                                                      "Also in Site Controls (the shield in the URL pill).", None),
                        perm_box]),
            self._card([self._row("Block ads & trackers", "Requests to known ad and tracking domains from other "
                                                          "sites are cancelled. YouTube ads are skipped.",
                                  self.block_box), lists_row,
                        self._row("Sites where ads are allowed", "Added from the shield in the address bar.", None),
                        allowed_box,
                        self._row("Reject cookie banners", "Answers “Reject all” (or “Only necessary”) on cookie "
                                                           "pop-ups for you. Never clicks Accept. Sites where ads "
                                                           "are allowed are left alone.", cookie_box),
                        self._row("Clean links", "Takes tracking tags (utm_source, fbclid, gclid…) off links "
                                                 "before they open, and off links you copy.", clean_box),
                        self._row("Videos wait for a click", "Video and sound don't start by themselves: nothing "
                                  "plays until you click it (muted background videos wait too).", self._autoplay_box()),
                        report_row]),
            self._card([self._row("Browsing history", "Used for command bar suggestions. Also browsable in the "
                                                      "Library (⌘Y).", clear_history),
                        self._row("Search what you've read", "Keeps the text of pages you visit on this Mac so ⌘T "
                                                             "can find them by what they said. Never private "
                                                             "windows or sign-in pages.", index_row),
                        self._row("Show what's new since your last visit", "Tints what was added to a page while you "
                                  "were away. Keeps no text for it. Works while the setting above is on, and never on "
                                  "excluded sites.", since_box),
                        self._row("Cookies and logins", "Each profile keeps its own. Clear them on the Profiles "
                                                        "page.", None)]),
        )

    def _downloads(self):
        # The Download Video window's form, its controls laid out as this window's rows (they save as they change)
        form = self._download_form = DownloadSettingsForm(self.store, autosave=True)
        form.hide()

        def control(widget, width=240):
            widget.setParent(None)
            widget.show()  # (out of the hidden form, it would stay hidden)
            if isinstance(widget, (QLineEdit, QComboBox, QPushButton)):
                widget.setFixedWidth(width)
                # (the folder button ignores its size, to stretch in a form: in a row that put it past the edge)
                widget.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            return widget
        form.subs.setPlaceholderText("en, es")
        form.rate.setPlaceholderText("5M")

        def switch(box):
            title = box.text()
            box.setText("")
            return title, control(box)
        ytdlp = find_tool("yt-dlp")
        tools = (f"yt-dlp: {ytdlp}" if ytdlp else f"yt-dlp isn't installed: {install_hint('yt-dlp')}") + "  ·  ffmpeg: " + (
            "found" if find_tool("ffmpeg") else f"missing ({install_hint('ffmpeg')})")
        where = self._card([self._row("Save to", "Where downloads go: files from pages, and videos from "
                                                 "File → Download Video (⇧⌘D).", control(form.folder))])
        rows = [self._row("Download", "What File → Download Video saves by default. " + tools, control(form.kind)),
                self._row("Video format", None, control(form.video_format)),
                self._row("Video quality", None, control(form.max_height)),
                self._row("Audio format", None, control(form.audio_format)),
                self._row("File names", "yt-dlp's output template: %(uploader)s/%(title)s.%(ext)s makes a folder "
                                        "per channel.", control(form.template)),
                self._row("Subtitles", "Language codes, like en, es (blank for none).", control(form.subs))]
        rows += [self._row(title, None, box) for title, box in (switch(form.embed_subs), switch(form.embed_metadata),
                                                                switch(form.embed_thumbnail))]
        rows += [self._row("Cookies from", "Lets yt-dlp use that browser's logins for age-restricted or members-only "
                                           "videos. Safari needs Full Disk Access for this.", control(form.cookies)),
                 self._row("Speed limit", "Like 5M (blank for no limit).", control(form.rate))]
        card = self._stack(where, self._organize(), self._card(rows))
        tidy = QCheckBox()
        tidy.setChecked(self.store.settings.get("tidy_downloads", True))
        tidy.toggled.connect(lambda on: self._setting("tidy_downloads", on))
        tidy_card = self._card([self._row("Tidy Downloads", "When a file finishes downloading, Claude renames it to "
                                          "something readable (\"IMG_3847.pdf\" → \"Acme Invoice March 2026.pdf\"). "
                                          "Needs Claude features on.", tidy)])
        if self.browser.feature("claude") is None:
            return card  # (Tidy Downloads is Claude's)
        return self._stack(card, tidy_card)

    # Downloads organized (download_library.py): rules for where a page's files go, sorting by kind, repeats
    def _organize(self):
        self.download_rows = QVBoxLayout()
        self.download_rows.setContentsMargins(0, 0, 0, 0)
        self.download_rows.setSpacing(8)
        add = QPushButton("Add Rule")
        add.clicked.connect(lambda: self._add_download_rule({"when": "site", "value": "", "folder": ""}, focus=True))
        heading = self._row("Organize", "Where a page's files go, first match first: files from a site (and its "
                                        "subdomains), of a type (pdf, docx…), or downloaded in a Space. Anything "
                                        "else goes to the Save-to folder above. Videos (⇧⌘D) aren't sorted.", add)
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 8, 0, 8)
        self.download_rules_empty = QLabel("No rules yet. Right-click a finished download for “Always Save "
                                           "Files from This Site Here”.")
        self.download_rules_empty.setObjectName("Hint")
        self.download_rules_empty.setWordWrap(True)
        v.addWidget(self.download_rules_empty)
        v.addLayout(self.download_rows)
        by_kind = QCheckBox()
        by_kind.setChecked(bool(self.store.settings.get(BY_KIND_SETTING, False)))
        by_kind.toggled.connect(lambda on: self._setting(BY_KIND_SETTING, on))
        repeats = QCheckBox()
        repeats.setChecked(self.store.settings.get(REPEATS_SETTING, True))
        repeats.toggled.connect(lambda on: self._setting(REPEATS_SETTING, on))
        return self._card([heading, box,
                           self._row("Sort by kind", "Files no rule sorts go into Images, Documents, Installers, "
                                                     "Archives, Video and Audio folders inside the Save-to folder.",
                                     by_kind),
                           self._row("Offer copies you have", "Before downloading a file again from the same "
                                     "address, ask whether to show the copy you have. After a download, say if "
                                     "it's the same as a file you already downloaded.", repeats)])

    def _fill_download_rules(self):
        # Rebuilt each time Settings opens, so new Spaces show up in the lists
        while self.download_rows.count():
            widget = self.download_rows.takeAt(0).widget()
            if widget is not None:
                widget.deleteLater()
        for rule in self.store.settings.get(RULES_SETTING, []):
            self._add_download_rule(rule)
        self.download_rules_empty.setVisible(not self.store.settings.get(RULES_SETTING))

    def _add_download_rule(self, rule, focus=False):
        self.download_rules_empty.hide()
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        when = _combo([("site", "Files from"), ("type", "Files of type"), ("space", "Files from the Space")],
                      rule.get("when", "site"))
        h.addWidget(when)
        text = QLineEdit(rule.get("value", "") if rule.get("when") != "space" else "")
        options = [(s.id, s.name) for s in self.store.spaces]
        if rule.get("when") == "space" and rule.get("value") and not any(v == rule["value"] for v, _ in options):
            options.append((rule["value"], "A deleted Space"))  # (kept, as Air Traffic's are)
        space = _combo(options, rule.get("value") if rule.get("when") == "space" else None)
        h.addWidget(text, 1)
        h.addWidget(space, 1)
        h.addWidget(QLabel("go to"))
        folder = QPushButton()
        folder.setProperty("folder", rule.get("folder", ""))

        def show_folder():
            path = folder.property("folder") or ""
            folder.setText(Path(path).name if path else "Choose Folder…")
            folder.setToolTip(path)
        show_folder()

        def choose():
            start = folder.property("folder") or str(Path.home() / "Downloads")
            picked = QFileDialog.getExistingDirectory(self, "Save These Files In", start)
            if picked:
                folder.setProperty("folder", picked)
                show_folder()
                self._save_download_rules()
        folder.clicked.connect(choose)
        h.addWidget(folder)
        remove = QPushButton("Remove")
        h.addWidget(remove)

        def kind_changed():
            on_space = when.currentData() == "space"
            text.setVisible(not on_space)
            space.setVisible(on_space)
            text.setPlaceholderText("pdf, docx" if when.currentData() == "type" else "github.com")
        kind_changed()
        row.download_rule = (when, text, space, folder)
        self.download_rows.addWidget(row)
        when.currentIndexChanged.connect(lambda _: (kind_changed(), self._save_download_rules()))
        text.textChanged.connect(self._save_download_rules)
        space.currentIndexChanged.connect(self._save_download_rules)
        remove.clicked.connect(lambda: (row.setParent(None), row.deleteLater(), self._save_download_rules()))
        if focus:
            text.setFocus()
            self._save_download_rules()

    def _save_download_rules(self):
        rules = []
        for i in range(self.download_rows.count()):
            row = self.download_rows.itemAt(i).widget()
            if row is not None and row.parent() is not None and hasattr(row, "download_rule"):
                when, text, space, folder = row.download_rule
                kind = when.currentData()
                value = space.currentData() if kind == "space" else text.text().strip()
                rules.append({"when": kind, "value": value, "folder": folder.property("folder") or ""})
        self._setting(RULES_SETTING, rules)
        self.download_rules_empty.setVisible(not rules)

    def _profiles(self):
        self.profile_list = QListWidget()
        self.profile_list.setObjectName("SettingsList")
        self.profile_list.setWordWrap(True)
        self.profile_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.profile_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # (sized to fit: below)
        self.profile_list.installEventFilter(self)  # (as wide as the window lets it be: its rows' heights follow)
        clear = QPushButton("Clear Cookies && Site Data…")  # && shows a literal "&" on a button
        clear.clicked.connect(self._clear_profile)
        heading = self._row("Profiles", "A profile is a separate set of cookies, logins and site data. Give Work and "
                                        "Personal their own to be signed in to different accounts; pick a Space's "
                                        "by right-clicking the Space. Clearing works on the one picked below.", clear)
        return self._card([heading, self.profile_list])

    def _air_traffic(self):
        self.air_rows = QVBoxLayout()
        self.air_rows.setContentsMargins(0, 0, 0, 0)
        self.air_rows.setSpacing(8)
        add = QPushButton("Add Rule")
        add.clicked.connect(lambda: self._add_air_rule({"match": "", "space": self.store.active_space.id}, focus=True))
        heading = self._row("Rules", "Links you click in other apps (Slack, Mail, Messages…) normally open in a Little "
                                     "window. A rule sends matching links straight to a Space instead: a domain "
                                     "(\"zoom.us\" covers its subdomains too) or any text the link contains. The "
                                     "first that matches wins.", add)
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 8, 0, 8)
        self.air_empty = QLabel("No rules yet: links from other apps all open in a Little window.")
        self.air_empty.setObjectName("Hint")
        v.addWidget(self.air_empty)
        v.addLayout(self.air_rows)
        return self._card([heading, box])

    def _fill_air_rules(self):
        # Rebuilt each time Settings opens, so new Spaces show up in the lists
        while self.air_rows.count():
            widget = self.air_rows.takeAt(0).widget()
            if widget is not None:
                widget.deleteLater()
        for rule in self.store.settings.get("air_traffic", []):
            self._add_air_rule(rule)
        self.air_empty.setVisible(not self.store.settings.get("air_traffic"))

    def _add_air_rule(self, rule, focus=False):
        self.air_empty.hide()
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        match = QLineEdit(rule.get("match", ""))
        match.setPlaceholderText("zoom.us, figma.com/file, …")
        h.addWidget(QLabel("Links matching"))
        h.addWidget(match, 1)
        h.addWidget(QLabel("open in"))
        options = [(s.id, s.name) for s in self.store.spaces]
        if rule.get("space") and not any(value == rule["space"] for value, _ in options):
            # (a Space deleted since: shown as such, and kept. Shown as the first Space, saving any rule pointed this
            # one there, where it had been passed over)
            options.append((rule["space"], "A deleted Space"))
        space = _combo(options, rule.get("space"))
        h.addWidget(space)
        remove = QPushButton("Remove")
        h.addWidget(remove)
        row.air = (match, space)
        self.air_rows.addWidget(row)
        match.textChanged.connect(self._save_air_rules)
        space.currentIndexChanged.connect(self._save_air_rules)
        remove.clicked.connect(lambda: (row.setParent(None), row.deleteLater(), self._save_air_rules()))
        if focus:
            match.setFocus()
            self._save_air_rules()

    def _save_air_rules(self):
        rules = []
        for i in range(self.air_rows.count()):
            row = self.air_rows.itemAt(i).widget()
            if row is not None and row.parent() is not None and hasattr(row, "air"):
                match, space = row.air
                rules.append({"match": match.text().strip(), "space": space.currentData()})
        self._setting("air_traffic", rules)
        self.air_empty.setVisible(not rules)

    def _shortcuts(self):
        self.shortcut_filter = QLineEdit()
        self.shortcut_filter.setPlaceholderText("Search shortcuts…")
        self.shortcut_filter.textChanged.connect(self._fill_shortcuts)
        hint = QLabel("Click a shortcut and type a new one (Delete removes it, Esc leaves it). Search to give any "
                      "menu item one.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self.shortcut_reset = QPushButton("Restore Defaults")
        self.shortcut_reset.clicked.connect(self._reset_shortcuts)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(hint, 1)
        top.addWidget(self.shortcut_reset, 0, Qt.AlignmentFlag.AlignTop)
        header = QWidget()
        header.setLayout(top)
        self.shortcut_box = QWidget()
        self.shortcut_layout = QVBoxLayout(self.shortcut_box)
        self.shortcut_layout.setContentsMargins(0, 0, 0, 0)
        self.shortcut_layout.setSpacing(14)
        return self._stack(self.shortcut_filter, header, self.shortcut_box)

    # --- Live state ------------------------------------------------------------------------

    def _refresh(self):
        current = macos.default_browser()
        if macos.is_ours(current):
            self.default_status.setText(f"{brand.NAME} is your default browser.")
            self.default_btn.hide()
        else:
            name = {"company.thebrowser.browser": "Arc", "com.apple.safari": "Safari",
                    "com.google.chrome": "Chrome"}.get((current or "").lower(), current or "another browser")
            self.default_status.setText(f"{name} is your default browser right now.")
            self.default_btn.show()

        self.block_info.setText(f"{len(self.browser.adblock.domains):,} domains blocked")
        sites = self.browser.adblock.allowed_sites
        self.allowed.clear()
        self.allowed.addItems(sites)
        self.allowed.setFixedHeight(min(len(sites), 5) * 28 + 10)
        for widget in (self.allowed, self.unallow_btn):
            widget.setVisible(bool(sites))
        self.allowed_empty.setVisible(not sites)

        self._sync_mirrors()
        if getattr(self, "_download_form", None) is not None:
            self._download_form.load()  # (changed in the Download Video window since)
        self.browser.emit("settings_shown", self)  # (the features' pages: Claude's status…)

        picked = self.profile_list.currentItem()
        picked = picked.data(Qt.ItemDataRole.UserRole) if picked is not None else None
        self.profile_list.clear()
        for name in self.browser.profile_names():
            spaces = [s.name for s in self.store.spaces if s.profile == name]
            label = "Default" if name == DEFAULT_PROFILE else name
            used = ", ".join(spaces) if spaces else "no Spaces"
            if name == DEFAULT_PROFILE:
                used += " · also Favorites and Little windows"
            item = QListWidgetItem(f"{label} · used by {used}")
            item.setData(Qt.ItemDataRole.UserRole, name)
            self.profile_list.addItem(item)
        # (the one you'd picked, still: native Settings comes here each time its window's in front, and after a
        # question's sheet closed, the profile you'd picked was quietly Default again)
        names = [self.profile_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.profile_list.count())]
        self.profile_list.setCurrentRow(names.index(picked) if picked in names else 0)
        self._fit_profile_list()
        self._fill_search_shortcuts()  # (added from My Apps since)
        self._fill_air_rules()
        self._fill_download_rules()
        self._fill_permissions()
        self._fill_shortcuts()
        self.sync_status.setText(self._sync_text())
        self.sync_status.setVisible(bool(self.sync_status.text()))

    def _fit_profile_list(self):
        """Each profile's line as tall as its text wrapped at the list's width (a long list of Spaces takes two
        lines), and the list as tall as all of them (up to four): nothing cut off, no scrollbar."""
        box = self.profile_list
        width = box.viewport().width() - 12 - 4  # (the item's padding each side, and a little room)
        if width <= 40:
            return
        metrics = box.fontMetrics()
        total = 0
        for i in range(box.count()):
            item = box.item(i)
            text = metrics.boundingRect(QRect(0, 0, width, 10_000), Qt.TextFlag.TextWordWrap, item.text())
            item.setSizeHint(QSize(width, text.height() + 12))  # (and the item's padding above and below)
            if i < 4:
                total += text.height() + 12
        box.setFixedHeight(total + 2 * box.frameWidth() + 2)

    def eventFilter(self, obj, event):
        if obj is getattr(self, "profile_list", None) and event.type() == event.Type.Resize:
            QTimer.singleShot(0, self._fit_profile_list)
        return super().eventFilter(obj, event)

    def _fill_permissions(self):
        self.perm_list.clear()
        for origin, label, kind, value, profile in self.browser.permissions.all_rules():
            item = QListWidgetItem(f"{origin.split('://', 1)[-1]}  ·  {label}  ·  "
                                   f"{'Allowed' if value == 'allow' else 'Blocked'}")
            item.setData(Qt.ItemDataRole.UserRole, (origin, kind, profile))
            self.perm_list.addItem(item)
        for origin, scheme in external_rules(self.store.settings):  # links it may open in other apps
            item = QListWidgetItem(f"{origin.split('://', 1)[-1]}  ·  open {scheme}: links  ·  Allowed")
            item.setData(Qt.ItemDataRole.UserRole, (origin, scheme, "external"))
            self.perm_list.addItem(item)
        has = self.perm_list.count() > 0
        self.perm_list.setVisible(has)
        self.perm_remove.setVisible(has)
        self.perm_empty.setVisible(not has)
        self.perm_list.setFixedHeight(min(self.perm_list.count(), 6) * 28 + 10)

    def _remove_permission(self):
        for item in self.perm_list.selectedItems():
            origin, kind, profile = item.data(Qt.ItemDataRole.UserRole)
            if profile == "external":
                set_external(self.store.settings, origin, kind, False)
                self.store.schedule_save()
            elif profile is None:
                set_capture_rule(self.store.settings, origin, kind.name, None)
                self.store.schedule_save()
            else:
                profile.queryPermission(QUrl(origin), kind).reset()
        self._fill_permissions()

    def _unallow_site(self):
        for item in self.allowed.selectedItems():
            self.browser.adblock.set_allowed(item.text(), False)
        self._refresh()

    def _spell_note(self, text):
        self.spell_status.setText(text)
        self.spell_status.setVisible(bool(text))

    def _fill_search_shortcuts(self):
        self.shortcut_list.clear()
        entries = self.store.settings.get(CUSTOM_SETTING, [])
        for entry in entries:
            item = QListWidgetItem(f"{entry['keyword']}  ·  {entry.get('name') or entry['keyword']}  ·  {entry['url']}")
            self.shortcut_list.addItem(item)
        self.shortcut_list.setVisible(bool(entries))
        if getattr(self.shortcut_list, "separator", None) is not None:
            self.shortcut_list.separator.setVisible(bool(entries))
        self.shortcut_list.setFixedHeight(min(len(entries), 6) * 28 + 10)
        self.remove_shortcut.setVisible(bool(entries))

    def _add_search_shortcut(self):
        from . import forms

        def saved(_, values):
            entry = {"name": str(values.get("name", "")).strip(),
                     "keyword": str(values.get("keyword", "")).strip().lower().split(" ")[0],
                     "url": str(values.get("url", "")).strip()}
            if not entry["keyword"] or "%s" not in entry["url"] or not entry["url"].startswith(("http://", "https://")):
                return "It needs a keyword and a web address with %s in it."
            self._keep_search_shortcut(entry)
            return None
        form = forms.open_form(
            self.browser, "Add Search Shortcut",
            [forms.section({"id": "name", "kind": "text", "label": "Name", "placeholder": "Wikipedia"},
                           {"id": "keyword", "kind": "text", "label": "Keyword", "placeholder": "wiki"},
                           {"id": "url", "kind": "text", "label": "Address",
                            "placeholder": "https://example.com/search?q=%s"},
                           footer="Search the site once, copy the address, and put %s where your search words were.")],
            forms.save_buttons(), saved, width=480, height=330, on_page=forms.native_page_of(self))
        if form is not None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Add Search Shortcut")
        dialog.setStyleSheet(stylesheet(self.browser.theme))
        dialog.setProperty("panel", True)
        form = QFormLayout(dialog)
        name, keyword, url = QLineEdit(), QLineEdit(), QLineEdit()
        name.setPlaceholderText("Wikipedia")
        keyword.setPlaceholderText("wiki")
        url.setPlaceholderText("https://example.com/search?q=%s")
        hint = FittedLabel("Search the site once, copy the address, and put %s where your search words were.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        form.addRow("Name", name)
        form.addRow("Keyword", keyword)
        form.addRow("Address", url)
        form.addRow("", hint)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        dialog.resize(460, 0)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        entry = {"name": name.text().strip(), "keyword": keyword.text().strip().lower().split(" ")[0],
                 "url": url.text().strip()}
        if not entry["keyword"] or "%s" not in entry["url"] or not entry["url"].startswith(("http://", "https://")):
            prompts.tell(self, "Search Shortcut", "It needs a keyword and a web address with %s in it.")
            return
        self._keep_search_shortcut(entry)

    def _keep_search_shortcut(self, entry):
        entries = [e for e in self.store.settings.get(CUSTOM_SETTING, []) if e["keyword"] != entry["keyword"]]
        self.store.settings[CUSTOM_SETTING] = entries + [entry]
        self.store.schedule_save()
        use_custom_sites(self.store.settings[CUSTOM_SETTING])
        self._fill_search_shortcuts()

    def _remove_search_shortcut(self):
        row = self.shortcut_list.currentRow()
        entries = self.store.settings.get(CUSTOM_SETTING, [])
        if 0 <= row < len(entries):
            del entries[row]
            self.store.schedule_save()
            use_custom_sites(entries)
            self._fill_search_shortcuts()

    def _clear_history(self):
        def clear():
            self.store.history = []
            self.store.schedule_save()
            self.browser.page_index.clear()  # what you read goes with where you went
            self.browser.download_history.clear()  # (and what you downloaded: the files stay)
            self.browser.emit("history_cleared")
        prompts.confirm(self, "Clear History", f"Delete all {len(self.store.history):,} history entries and the "
                        "list of what you've downloaded? Tabs, Spaces, the archive and the downloaded files are "
                        "kept.", clear, action="Clear History", destructive=True)

    def _clear_profile(self):
        item = self.profile_list.currentItem()
        if item is None:
            return
        name = item.data(Qt.ItemDataRole.UserRole)
        def clear():
            profile = self.browser.profile_named(name)
            profile.cookieStore().deleteAllCookies()
            profile.clearHttpCache()
            profile.clearAllVisitedLinks()
            for permission in profile.listAllPermissions():  # (camera, location, notifications you'd allowed)
                permission.reset()
            # Camera and microphone answers, and apps sites may open without asking, are kept by Eclipse, not the
            # profile (for every profile at once): they go too, or a site you'd let use the camera still could
            from . import external_links, permissions
            self.store.settings.pop(permissions.SETTING, None)
            self.store.settings.pop(external_links.SETTING, None)
            self.store.schedule_save()
            # Pages' own storage (a login kept there, offline copies) is open while Chromium runs: it goes the next
            # time the profile opens. Only cookies went before, so some sites stayed signed in
            storage.ask_to_clear_site_data(Path(profile.persistentStoragePath()))
            self.browser.toast(f"Cleared the “{name}” profile · the rest of its site data goes when you next "
                               "open " + brand.NAME)
        prompts.confirm(self, "Clear Cookies & Site Data", f"Sign out of every site in the “{name}” profile and "
                        "delete its cookies, cache and site data?", clear, action="Clear", destructive=True)

    def _fill_shortcuts(self, *_):
        while self.shortcut_layout.count():
            item = self.shortcut_layout.takeAt(0)
            if item.widget():
                item.widget().hide()  # gone at once: deleteLater alone leaves it drawn under the new rows
                item.widget().deleteLater()
        query = self.shortcut_filter.text().strip().lower()
        mine = self.store.settings.get(shortcuts.SETTING, {})
        self.shortcut_reset.setEnabled(bool(mine))
        groups: dict[str, dict[str, list]] = {}
        for key, group, name, action in shortcuts.menu_items(self.browser.menuBar()):
            keys = shortcuts.portable(action.shortcut())
            if not keys and key not in mine and not query:
                continue  # (searching shows the items without one, to give them one)
            if not query or query in name.lower() or query in group.lower() or \
                    (keys and query in shortcuts.native(keys).lower()):
                groups.setdefault(group, {}).setdefault(name, []).append((key, keys, action))
        for group, keys, description in EXTRA_SHORTCUTS:
            if not query or query in description.lower() or query in group.lower() or query in keys.lower():
                groups.setdefault(group, {})[description] = shortcuts.for_here(keys)
        for group, rows in groups.items():
            title = QLabel(group.upper())
            title.setObjectName("EditorSection")
            self.shortcut_layout.addWidget(title)
            self.shortcut_layout.addWidget(self._card([self._shortcut_row(n, k) for n, k in rows.items()]))
        if not groups:
            empty = QLabel("No shortcuts match.")
            empty.setObjectName("Hint")
            self.shortcut_layout.addWidget(empty)

    def _shortcut_row(self, name, keys) -> QWidget:
        """A menu item's row (its shortcuts can be changed), or one of the fixed ones (`keys` is their text)."""
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 4, 0, 4)
        label = QLabel(name)
        h.addWidget(label, 1)
        if isinstance(keys, str):
            for part in keys.split(" / "):
                cap = QLabel(part)
                cap.setObjectName("KeyCap")
                h.addWidget(cap)
            return row
        mine = self.store.settings.get(shortcuts.SETTING, {})
        if any(key in mine for key, _keys, _action in keys):
            reset = QPushButton("Reset")
            reset.setObjectName("Link")
            reset.setFlat(True)
            reset.setCursor(Qt.CursorShape.PointingHandCursor)
            reset.setToolTip("Back to " + " / ".join(shortcuts.native(shortcuts.default_of(a)) or "none"
                                                     for _key, _keys, a in keys))
            reset.clicked.connect(lambda _=False, k=[key for key, _keys, _a in keys]: self._reset_shortcuts(k))
            h.addWidget(reset)
        for key, current, action in keys:
            recorder = shortcuts.KeyRecorder(current)
            recorder.setToolTip("Click, then type a new shortcut")
            recorder.chosen.connect(lambda new, key=key, action=action: self._set_shortcut(key, action, new))
            h.addWidget(recorder)
        return row

    def _set_shortcut(self, key, action, keys):
        name = action.text().replace("&", "")
        why = shortcuts.problem(keys)
        if why:
            prompts.tell(self, "Keyboard Shortcut", f"{why} Pick another one for {name}.")
            return
        taken = shortcuts.user_of(self.browser.menuBar(), keys, skip=key)
        if taken is None:
            self._use_shortcut(key, action, keys)
            return
        other_key, other = taken
        prompts.confirm(self, "Keyboard Shortcut", f"{shortcuts.native(keys)} is the shortcut for {other}. Use it "
                        f"for {name} instead? ({other} will have none.)",
                        lambda: self._use_shortcut(key, action, keys, other_key), action="Use It")

    def _use_shortcut(self, key, action, keys, other_key=None):
        name = action.text().replace("&", "")
        mine = self.store.settings.get(shortcuts.SETTING, {})
        if other_key is not None:
            other_action = next(a for k, _g, _n, a in shortcuts.menu_items(self.browser.menuBar()) if k == other_key)
            mine = shortcuts.changed(mine, other_key, "", shortcuts.default_of(other_action))
        mine = shortcuts.changed(mine, key, keys, shortcuts.default_of(action))
        self._save_shortcuts(mine)
        self.browser.toast(f"{name}: {shortcuts.native(keys) or 'no shortcut'}")

    def _reset_shortcuts(self, keys=None):
        mine = self.store.settings.get(shortcuts.SETTING, {})
        if keys is None:
            prompts.confirm(self, "Restore Defaults", f"Put back {brand.NAME}'s own shortcuts for the {len(mine)} "
                            "you've changed?", lambda: self._save_shortcuts({}), action="Restore Defaults")
            return
        else:
            # (an item that has taken one of theirs goes back to its own too, or they'd get nothing back)
            theirs = {shortcuts.default_of(action) for key, _g, _n, action
                      in shortcuts.menu_items(self.browser.menuBar()) if key in keys} - {""}
            mine = {k: v for k, v in mine.items() if k not in keys and v not in theirs}
        self._save_shortcuts(mine)

    def _sync_text(self):
        feature = self.browser.feature("sync")
        if feature is None:
            return ""
        from . import sync as module  # (a feature's: only once it's known to be here)
        if module.sync_folder() is None:
            return "Turn on iCloud Drive (System Settings → your name → iCloud) to sync."
        if not self.store.settings.get("sync"):
            return ""
        engine = feature.sync
        if engine.last is None:
            return "Syncing…"
        others = ", ".join(engine.devices[:3]) or "no other computers yet"
        return f"Synced {time.strftime(portable('%-I:%M %p'), time.localtime(engine.last))} · with {others}"

    def _toggle_sync(self, on):
        feature = self.browser.feature("sync")
        if feature is None:
            return
        from . import sync as module
        if on and module.sync_folder() is None:
            prompts.tell(self, "Sync", "Sync goes through iCloud Drive, which isn't on. Turn it on in "
                         "System Settings → your name → iCloud → iCloud Drive, then try again.")
            self.sync_box.setChecked(False)
            return
        if on:
            first = feature.sync.first_look()
            if first is not None:
                self.sync_box.blockSignals(True)
                self.sync_box.setChecked(False)  # (until it's answered)
                self.sync_box.blockSignals(False)

                def chosen(index):
                    if index == 1:
                        feature.sync.adopt()
                    else:
                        feature.sync.combine()  # (their Favorites and order with these, not replaced by them)
                    self.sync_box.blockSignals(True)
                    self.sync_box.setChecked(True)
                    self.sync_box.blockSignals(False)
                    self._sync_on(feature, True)
                prompts.choose(self, "Sync", f"{first['name']} already syncs its Spaces: "
                               f"{', '.join(first['spaces'][:6])}.", ["Keep Both", f"Use {first['name']}'s"], chosen,
                               detail="Use its Spaces here (yours are kept in a backup), or keep both sets?")
                return
        self._sync_on(feature, on)

    def _sync_on(self, feature, on):
        self._setting("sync", on)
        feature.sync.refresh_setting()
        others = self.browser.feature("other_tabs")
        if others is not None:
            others.setting_changed()  # (it goes through Sync: on and off with it)
        passkeys = self.browser.feature("passkey_sync")
        if passkeys is not None:
            passkeys.setting_changed()
        if on:
            feature.sync.run()
        self.sync_status.setText(self._sync_text())

    def _feature_box(self, name, title, hint, platforms=("darwin",), default=True):
        """A row with a switch for a feature that has a setting by its own name (on unless turned off, or `default`),
        on the systems it works on."""
        box = QCheckBox()
        box.setChecked(self.store.settings.get(name, default))
        box.toggled.connect(lambda on: self._toggle_feature(name, on))
        self._mirror(box, lambda: self.store.settings.get(name, default))
        row = self._row(title, hint, box)
        if sys.platform not in platforms or self.browser.feature(name) is None:
            row.hide()
        return row

    def _toggle_feature(self, name, on):
        self._setting(name, on)
        feature = self.browser.feature(name)
        if feature is not None:
            feature.setting_changed()

    def _toggle_handoff(self, on):
        self._setting("handoff", on)
        feature = self.browser.feature("handoff")
        if feature is not None:
            feature.offer()

    def _toggle_keep_running(self, on):
        self._setting("keep_running", on)
        self.browser.apply_keep_running()

    def _save_shortcuts(self, mine):
        self._setting(shortcuts.SETTING, mine)
        self.browser.apply_shortcuts()
        self._fill_shortcuts()

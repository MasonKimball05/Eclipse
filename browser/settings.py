# Settings (⌘,): every preference in one window, plus the keyboard shortcut cheat sheet (⌘/).
#
# Most settings live in Store.settings and take effect immediately; the window calls back into
# MainWindow for anything that has to change live (ad blocking, Claude, default browser, …).

import sys
import time
from pathlib import Path

import qtawesome as qta
from PyQt6.QtCore import QRect, QSize, Qt, QTimer
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QPushButton, QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from . import brand, macos, passwords_page, prompts, shortcuts, storage, tab_titles
from .motion import FadesIn
from .theme import quiet_scrollbars, stylesheet
from .timefmt import portable
from .webview import DEFAULT_PROFILE
from .settings_parts import _combo, COMBO_WIDTH
from .settings_general import GeneralPage
from .settings_privacy import PrivacyPage
from .settings_organize import OrganizePages
from .settings_shortcuts import ShortcutsPage

NO_ICLOUD = "Choose a folder for it below first."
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


class SettingsWindow(ShortcutsPage, OrganizePages, PrivacyPage, GeneralPage, FadesIn, QWidget):
    def __init__(self, browser):
        super().__init__(None, Qt.WindowType.Window)
        self.browser = browser
        self.store = browser.store
        self.setObjectName("SettingsWindow")
        self.setProperty("panel", True)
        self.setWindowTitle("Settings")
        self.resize(860, 640)
        self.setMinimumSize(780, 460)  # (the widest page's: narrower, its switches were past the edge)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        side = QFrame()
        side.setObjectName("SettingsSide")
        side.setFixedWidth(220)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(10, 40 if sys.platform == "darwin" else 16, 0, 0)  # (clear of a Mac's traffic lights)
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
        quiet_scrollbars(self.nav)
        sv.addWidget(self.nav, 1)
        layout.addWidget(side)
        self._matches: dict[int, list[QWidget]] = {}

        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.page_index = {}
        builders = {"general": self._general, "tabs": self._tabs, "privacy": self._privacy,
                    "passwords": lambda: passwords_page.settings_page(self),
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
        row = self.page_index.get(page, 0)
        if self.nav.currentRow() == row:
            self._refresh()
        self.nav.setCurrentRow(row)  # (another page: refreshed as it's shown, once)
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
        scroll.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # (Tab goes on to what's in it, not to a stop with nothing there)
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
            for part in (control, *control.findChildren((QCheckBox, QComboBox, QLineEdit, QSpinBox))):
                # (a switch or a menu has no words of its own for a screen reader; nor has one with a button beside it)
                if isinstance(part, (QCheckBox, QComboBox, QLineEdit, QSpinBox)) and not part.accessibleName() and \
                        not (isinstance(part, QCheckBox) and part.text()):
                    part.setAccessibleName(title)
                    part.setAccessibleDescription(description or "")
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

    # --- Pages ---------------------------------------------------------------------------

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
                                       "everything else stays quick.", ("darwin", "win32", "linux"))
        light_row = self._feature_box("low_memory", "Low Memory Mode",
                                      "Keeps memory down all the time: tabs sleep after 5 minutes, whatever's chosen "
                                      "above, and only a few stay awake behind the one you're on. Going back to an "
                                      "older tab takes a moment longer.", ("darwin", "win32", "linux"), default=False)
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
            light_row,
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

    # --- Live state ------------------------------------------------------------------------

    def _refresh(self):
        current = macos.default_browser()
        if macos.is_ours(current):
            self.default_status.setText(f"{brand.NAME} is your default browser.")
            self.default_btn.hide()
        else:
            name = {"company.thebrowser.browser": "Arc", "com.apple.safari": "Safari",
                    "com.google.chrome": "Chrome", "firefox_firefox.desktop": "Firefox", "firefox.desktop": "Firefox",
                    "google-chrome.desktop": "Chrome"}.get((current or "").lower(), current or "Another browser")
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
        # (and any whose last Space was deleted: its sign-ins are still here, and there was no way to clear them)
        names = self.browser.profile_names()
        for name in names + [n for n in storage.profiles_kept() if n not in names]:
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
        self._show_carry()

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

    def _spell_note(self, text):
        self.spell_status.setText(text)
        self.spell_status.setVisible(bool(text))

    def _sync_text(self):
        feature = self.browser.feature("sync")
        if feature is None:
            return ""
        from . import sync as module  # (a feature's: only once it's known to be here)
        if module.sync_folder() is None:
            if module.chosen() is not None:
                return f"{module.chosen()} isn't here now, so nothing's synced."
            return NO_ICLOUD if sys.platform == "linux" else "Turn on iCloud Drive (System Settings → your name → iCloud) to sync."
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
            prompts.tell(self, "Sync", f"{module.chosen()} isn't here now. Choose another folder, or try again once it is."
                         if module.chosen() is not None else NO_ICLOUD if sys.platform == "linux" else
                         "Sync goes through iCloud Drive, which isn't on. Turn it on in System Settings → your name → iCloud → "
                         "iCloud Drive, or choose a folder of your own for it here, then try again.")
            self.sync_box.setChecked(False)
            return
        if on:
            if feature.sync.alone():
                self._show_sync(False)  # (until it's answered)

                def first_here(index):
                    if index == 0:
                        self._show_sync(True)
                        self._sync_on(feature, True)
                prompts.choose(self, "Sync", "Is this the first computer to sync here?", ["Start Here"], first_here,
                               detail="There's nothing from another computer in that folder yet. If one already syncs there, "
                               "cancel and wait for its files to come: started before they do, this computer's Favorites "
                               "would take the place of that one's.")
                return
            first = feature.sync.first_look()
            if first is not None:
                self._show_sync(False)  # (until it's answered)

                def chosen(index):
                    if index == 1:
                        feature.sync.adopt()
                    else:
                        feature.sync.combine()  # (their Favorites and order with these, not replaced by them)
                    self._show_sync(True)
                    self._sync_on(feature, True)
                prompts.choose(self, "Sync", f"{first['name']} already syncs its Spaces: "
                               f"{', '.join(first['spaces'][:6])}.", ["Keep Both", f"Use {first['name']}'s"], chosen,
                               detail="Use its Spaces here (yours are kept in a backup), or keep both sets?")
                return
        self._sync_on(feature, on)

    def _show_sync(self, on):
        self.sync_box.blockSignals(True)
        self.sync_box.setChecked(on)
        self.sync_box.blockSignals(False)

    def _sync_places(self) -> list:
        if self.browser.feature("sync") is None:
            return []
        from . import sync as module
        mine = module.chosen()
        none = [("", "iCloud Drive")] if sys.platform != "linux" else [] if mine else [("", "Not Chosen Yet")]
        # (your home folder's: where another computer of yours puts it, sync_carry.py)
        carried = [(str(Path.home()), "Carried Here by Another Computer")] if sys.platform == "linux" else []
        own = [(str(mine), mine.name or str(mine))] if mine and str(mine) not in dict(carried) else []
        return [*none, *carried, *own, ("choose", "Choose a Folder…")]

    def _carry_text(self):
        feature = self.browser.feature("sync")
        return feature.sync.carrier.words() if feature is not None else ""

    def _show_carry(self):
        feature = self.browser.feature("sync")
        self.carry_button.setText("Stop" if feature is not None and feature.sync.carrier.host else "Set Up…")
        self.carry_status.setText(self._carry_text())
        self.carry_status.setVisible(bool(self.carry_status.text()))

    def _set_up_carrying(self):
        """Another computer the folder's carried to, over ssh: asked for, tried, and only then kept."""
        from .errand import Errand
        from .sync_carry import ask
        carrier = self.browser.feature("sync").sync.carrier
        if carrier.host:
            carrier.set_host("")
            self._show_carry()
            return

        def typed(host):
            host = host.strip().removeprefix("ssh ").strip()
            if not host:
                return
            self.carry_button.setEnabled(False)
            self.carry_status.setText(f"Trying {host}…")
            self.carry_status.setVisible(True)

            def works(_answer):
                self.carry_button.setEnabled(True)
                carrier.set_host(host)
                self._show_carry()
                prompts.tell(self, "Sync", f"{host} is ready. In a minute or two, in Eclipse there: Settings → General → Sync through → "
                             "Carried Here by Another Computer. Then turn on Sync there."
                             + ("" if carrier.engine.on() else " Turn it on here first."))

            def failed(why):
                self.carry_button.setEnabled(True)
                self._show_carry()
                prompts.tell(self, "Sync", f"{why}.", warning=True)
            self._carry_errand = Errand(self)
            self._carry_errand.run(lambda: ask(host), works, failed)
        prompts.ask_text(self, "Carry to Another Computer", "Its name, as you'd type it after “ssh” in a terminal. It has to let you in with a key, "
                         "not a password.", typed, placeholder="name or you@address", action="Try It")

    def _choose_sync_place(self):
        """The folder Sync goes through: iCloud Drive's, or one of yours."""
        from . import sync as module
        feature, asked = self.browser.feature("sync"), self.sync_place.currentData()
        now = str(module.chosen() or "")
        if asked == "choose":
            asked = QFileDialog.getExistingDirectory(self, "Sync Through", now or str(Path.home())) or now
            if asked != now and Path(asked).name == module.FOLDER:
                asked = str(Path(asked).parent)  # (the one it makes there, picked itself)
        if asked != now:
            was_on = self.sync_box.isChecked()
            if was_on:
                self._show_sync(False)
                self._sync_on(feature, False)  # (your tabs' list and passkeys go from the old one, as when it's turned off)
            feature.sync.move(asked or None)
            if was_on:
                self._toggle_sync(True)  # (asked again whose Spaces to use, if there are others' there)
        self.sync_place.blockSignals(True)
        self.sync_place.clear()
        for data, label in self._sync_places():
            self.sync_place.addItem(label, data)
        self.sync_place.setCurrentIndex(max(0, self.sync_place.findData(asked)))
        self.sync_place.blockSignals(False)
        self.sync_status.setText(self._sync_text())
        self.sync_status.setVisible(bool(self.sync_status.text()))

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

    def _toggle_sync_stars(self, on):
        self._toggle_sync_moons(on, "sync_constellations")

    def _toggle_sync_moons(self, on, setting="sync_moons"):
        self._setting(setting, on)
        feature = self.browser.feature("sync")
        if feature is not None:
            feature.sync.run()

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


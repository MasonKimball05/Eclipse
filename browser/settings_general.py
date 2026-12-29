# Settings' General page. (A part of SettingsWindow, kept in a file of its own: settings.py's SettingsWindow takes it
# in. Its methods use SettingsWindow's own attributes as if they were written there.)

import sys

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QGridLayout, QHBoxLayout, QLabel, QListWidget, QPushButton,
                             QSpinBox, QToolButton, QWidget)

import qtawesome as qta

from . import brand, dark_pages, email_links, sidebar_native, spelling, verified
from .command_bar import SEARCH_ENGINES
from .little import REUSE_SETTING
from .settings_parts import _combo
from .sidebar_common import MAX_TAB_SIZE, MIN_TAB_SIZE, TAB_SIZE


class GeneralPage:
    def _constellation_switch(self):
        feature = self.browser.feature("constellations")
        box = QCheckBox()
        box.setChecked(feature.has_button())
        box.toggled.connect(feature.set_button)
        return self._mirror(box, feature.has_button)

    def _sidebar_button_switch(self, setting):
        names = self.browser.feature("space_name")
        box = QCheckBox()
        box.setChecked(names.has(setting))
        box.toggled.connect(lambda on: names.set_button(setting, on))
        return self._mirror(box, lambda: names.has(setting))

    def _downloads_button_switch(self):
        from .downloads_button import SETTING
        feature = self.browser.feature("downloads_button")
        box = QCheckBox()
        box.setChecked(feature.has(SETTING))
        box.toggled.connect(lambda on: feature.set_button(SETTING, on))
        return self._mirror(box, lambda: feature.has(SETTING))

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
        mail = _combo([("app", "Your Email App"), ("gmail", "Gmail")], email_links.where(self.store.settings))
        mail.currentIndexChanged.connect(lambda: self._setting(email_links.SETTING, mail.currentData()))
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
        saver = self.browser.feature("power_saver")
        battery = saver.system_name if saver is not None else ""
        saver_row = self._feature_box("power_saver", f"Save energy in {battery}",
                                      f"While your {'PC' if sys.platform == 'win32' else 'Mac'} saves its battery: "
                                      "background tabs pause, idle ones sleep sooner, and things appear instead of "
                                      "moving.", ("darwin", "win32", *(["linux"] if saver is not None and saver.known() else [])))
        frames_row = self._feature_box("limit_frames", "Limit animations to 60 frames a second",
                                       "For a screen that shows more, such as ProMotion: the glide after you swipe "
                                       "between Spaces is drawn less often. Pages scroll as smoothly as ever.",
                                       default=False)
        bus_row = self._feature_box("linux_bus", "Let your other apps list and open tabs",
                                    "Hop can find an open tab and bring it up, open links here, close tabs and switch "
                                    "Spaces. Any app you run can ask. Never private windows.", ("linux",))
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
        sync_row = self._row("Sync with your other computers", "Spaces, their pinned tabs and folders, and "
                             "Favorites. Today's tabs aren't synced.", self.sync_box)
        sync_row.layout().itemAt(0).layout().addWidget(self.sync_status)
        self.sync_place = _combo(self._sync_places(), self.store.settings.get("sync_dir") or "")
        self.sync_place.currentIndexChanged.connect(self._choose_sync_place)
        place_row = self._row("Sync through", ("A folder" if sys.platform == "linux" else "iCloud Drive, or a folder you choose") +
                              " that something keeps the same on your other computers: another cloud drive's, or "
                              "Syncthing's. Choose it on each one.", self.sync_place)
        self.carry_button = QPushButton("Set Up…")
        self.carry_button.clicked.connect(self._set_up_carrying)
        self.carry_status = QLabel()
        self.carry_status.setObjectName("Hint")
        self.carry_status.setWordWrap(True)
        carry_row = self._row("Carry it to another computer", "For one with no iCloud Drive, that you can ssh to. This computer takes the "
                              "changes there and back, about once a minute while Eclipse is open here.", self.carry_button)
        carry_row.layout().itemAt(0).layout().addWidget(self.carry_status)
        if sys.platform == "win32":
            carry_row.hide()
        tabs_row = self._feature_box("other_tabs", "List your tabs on your other computers", "Each computer's Today "
                                     "tabs, in ⌘T and the Library on the others, to open there. Goes through Sync; "
                                     "turn it on on each one.", platforms=("darwin", "win32", "linux"), default=False)
        self.sync_moons = QCheckBox()
        self.sync_moons.setChecked(self.store.settings.get("sync_moons") is True)
        self.sync_moons.toggled.connect(self._toggle_sync_moons)
        self._mirror(self.sync_moons, lambda: self.store.settings.get("sync_moons") is True)
        moons_row = self._row("Sync your Moons too", "Pieces of pages, notes, clocks, weather, status pages and eclipses. A new "
                              "one is on the other's start page. Turn it on on each one. A piece of a site you're signed "
                              "in to needs you to be signed in there too.", self.sync_moons)
        self.sync_stars = QCheckBox()
        self.sync_stars.setChecked(self.store.settings.get("sync_constellations") is True)
        self.sync_stars.toggled.connect(self._toggle_sync_stars)
        self._mirror(self.sync_stars, lambda: self.store.settings.get("sync_constellations") is True)
        stars_row = self._row("Sync your Constellations too", "Their sources, quotations, kept texts and pieces of code. Not a code project's "
                              "folder, which Git is for, or what you've asked Claude. Turn it on on each one.", self.sync_stars)
        sync_card = self._card([sync_row, place_row, carry_row, moons_row, stars_row, tabs_row])
        sync = self.browser.feature("sync")
        if sync is None:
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
                        self._row("Email links open in", "Where a new message starts when you click an address on a page.", mail),
                        self._row("Search engine", "Used by the command bar and Little windows.", engine),
                        spell_row, keep_row, handoff_row, spotlight_row, bus_row, saver_row, frames_row]),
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
                                     "tabs. Click it for your other Spaces, or right-click to edit this one.", self._space_name_switch())]
                          if self.browser.feature("space_name") is not None else []),
                        *([self._row("Extensions button in the sidebar", "At the top: the extensions you have, and "
                                     "a way to browse for more.", self._sidebar_button_switch("sidebar_extensions")),
                           self._row("Start page button in the sidebar", "A house at the top. ⇧⌘H, or clicking the icon "
                                     "of the Space you're in, opens it either way.", self._sidebar_button_switch("sidebar_house"))]
                          if self.browser.feature("space_name") is not None else []),
                        *([self._row("Downloads button in the sidebar", "At the bottom, with a ring that fills as a file "
                                     "comes in. With the sidebar hidden, the ring is in the top bar. ⌥⌘L opens Downloads "
                                     "either way.", self._downloads_button_switch())]
                          if self.browser.feature("downloads_button") is not None else []),
                        *([self._row("New Constellation in the sidebar", "A button under the Space's name. File → New Constellation… is there "
                                     "either way.", self._constellation_switch())]
                          if self.browser.feature("constellations") is not None else []),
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

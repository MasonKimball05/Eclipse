# Settings' Privacy page, and what sites may do. (A part of SettingsWindow, kept in a file of its own: settings.py's
# SettingsWindow takes it in. Its methods use SettingsWindow's own attributes as if they were written there.)

from pathlib import Path

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
                             QWidget)

from . import brand, clean_links, gpc, prompts, storage
from .external_links import all_rules as external_rules, set_allowed as set_external
from .permissions import set_capture_rule


class PrivacyPage:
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
        signal_box = QCheckBox()  # (gpc.py)
        signal_box.setChecked(gpc.on(self.store.settings))
        signal_box.toggled.connect(blocker.set_privacy_signal)
        awake, awake_box = self.browser.feature("stay_awake"), QCheckBox()
        awake_box.setChecked(awake is not None and awake.on())
        if awake is not None:
            awake_box.toggled.connect(awake.set_on)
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
                        perm_box,
                        self._row("Let pages keep the screen on", "A recipe or a slideshow that asks can, while you're "
                                  "looking at it. It ends as you leave the page.", awake_box)]),
            self._card([self._row("Block ads & trackers", "Requests to known ad and tracking domains from other "
                                                          "sites are canceled. YouTube ads are skipped.",
                                  self.block_box), lists_row,
                        self._row("Sites where ads are allowed", "Added from the shield in the address bar.", None),
                        allowed_box,
                        self._row("Reject cookie banners", "Answers “Reject all” (or “Only necessary”) on cookie "
                                                           "pop-ups for you. Never clicks Accept. Sites where ads "
                                                           "are allowed are left alone.", cookie_box),
                        self._row("Clean links", "Takes tracking tags (utm_source, fbclid, gclid…) off links "
                                                 "before they open, and off links you copy.", clean_box),
                        self._row("Ask sites not to sell or share your data", "Tells every site so as you visit (Global "
                                  "Privacy Control). Some states' laws have sites honor it. Applies to pages you open "
                                  "from now on.", signal_box),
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

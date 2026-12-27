# Settings' Downloads, Organize and Profiles pages: where files, links and Spaces go. (A part of SettingsWindow, kept in
# a file of its own: settings.py's SettingsWindow takes it in. Its methods use SettingsWindow's own attributes as if
# they were written there.)

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from .download_library import BY_KIND_SETTING, REPEATS_SETTING, RULES_SETTING
from .downloads import COOKIES_HELP, DownloadSettingsForm, find_tool, install_hint
from .settings_parts import _combo


class OrganizePages:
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
        from .pdf_tabs import SETTING as PDFS
        pdfs = QCheckBox()
        pdfs.setChecked(self.store.settings.get(PDFS, True))
        pdfs.toggled.connect(lambda on: (self._setting(PDFS, on), self.browser.apply_pdfs()))
        where = self._card([self._row("Save to", "Where downloads go: files from pages, and videos from "
                                                 "File → Download Video (⇧⌘D).", control(form.folder)),
                            self._row("Open PDFs in a tab", "To read there, and save if you want it. Off, clicking one "
                                      "downloads it.", pdfs)])
        rows = [self._row("Download", "What File → Download Video saves by default. " + tools, control(form.kind)),
                self._row("Video format", None, control(form.video_format)),
                self._row("Video quality", None, control(form.max_height)),
                self._row("Audio format", None, control(form.audio_format)),
                self._row("File names", "yt-dlp's output template: %(uploader)s/%(title)s.%(ext)s makes a folder "
                                        "per channel.", control(form.template)),
                self._row("Subtitles", "Language codes, like en, es (blank for none).", control(form.subs))]
        rows += [self._row(title, None, box) for title, box in (switch(form.embed_subs), switch(form.embed_metadata),
                                                                switch(form.embed_thumbnail))]
        rows += [self._row("Cookies from", COOKIES_HELP, control(form.cookies)),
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
        add.clicked.connect(lambda: self._add_air_rule({"match": "", "space": self.store.outer_space.id}, focus=True))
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

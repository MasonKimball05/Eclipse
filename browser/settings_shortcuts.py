# Settings' Shortcuts page: keyboard shortcuts, and search ones. (A part of SettingsWindow, kept in a file of its own:
# settings.py's SettingsWindow takes it in. Its methods use SettingsWindow's own attributes as if they were written
# there.)

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidgetItem,
                             QPushButton, QVBoxLayout, QWidget)

from . import brand, prompts, shortcuts
from .command_bar import CUSTOM_SETTING, use_custom_sites
from .theme import FittedLabel, stylesheet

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


class ShortcutsPage:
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
        name = shortcuts.plain(action.text())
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
        name = shortcuts.plain(action.text())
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

    def _save_shortcuts(self, mine):
        self._setting(shortcuts.SETTING, mine)
        self.browser.apply_shortcuts()
        self._fill_shortcuts()

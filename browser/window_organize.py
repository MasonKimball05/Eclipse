# What you do to tabs in the sidebar: folders (new, renamed, styled, ungrouped, deleted), pinning and Favorites,
# moving tabs between Spaces, clearing Today, and the menus of a tab and of several marked ones.
# (A part of MainWindow, kept in a file of its own: window.py's MainWindow takes it in. Its methods use the
# window's own attributes as if they were written there.)

from PyQt6 import sip
from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QColor

import qtawesome as qta

from . import motion, prompts, webengine
from .icons import space_icon
from .models import FAVORITES, ONE_EDITOR, PINNED, TODAY, Tab, node_path, walk_folders, walk_tabs
from .sidebar import FOLDER_COLORS, FOLDER_ICONS
from .split import MAX_PANES

ANSWER_MS = 1500  # (for a page to say whether something's typed in it)


class TabOrganizing:
    def toggle_folder(self, folder):
        """Open or close a folder: only its own list is redone (the whole sidebar, Favorites and Space buttons and
        all, took long enough to cost the animation its first frames)."""
        found = self.store.locate(folder)
        if not found or found[1] is not self.store.active_space or self._rebuild_pending \
                or getattr(self.sidebar, "drag_active", False):
            self.store.set_folder_expanded(folder, not folder.expanded)
            return
        kind, space = found
        folder.expanded = not folder.expanded
        self.store.schedule_save()
        self.sidebar.qt_rows()  # (made now, if a Space switch left them for later)
        section = self.sidebar.pinned if kind == PINNED else self.sidebar.today
        section.animate_changes = True
        section.set_tabs(space.pinned if kind == PINNED else space.today, refresh=False)
        self.sidebar.update_selection()

    def new_folder(self, tab=None, space=None):
        """A new folder in Pinned: of `space` (the one whose menu it was asked from), or the one you're in."""
        def named(name):
            if not name.strip():
                return
            folder = self.store.add_folder(space or self.store.active_space, name.strip())
            if tab is not None and self.store.locate(tab):
                self.move_tab(tab, PINNED, None, folder)
        prompts.ask_text(self, "New Folder", "Folder name:", named, action="Create")

    def rename_folder(self, folder):
        prompts.ask_text(self, "Rename Folder", "Folder name:", lambda name: self._renamed_folder(folder, name),
                         text=folder.name, action="Rename")

    def _renamed_folder(self, folder, name):
        if name.strip():
            folder.name = name.strip()
            if folder.live:
                folder.live["named"] = True  # (a feed's own title mustn't put the old name back)
            self.store._changed()

    def ungroup_folder(self, folder):
        """Its tabs kept, the folder itself gone: a Live Folder's setup (a token in the Keychain) with it."""
        self.store.ungroup_folder(folder)
        if folder.live:
            self.emit("folder_deleted", folder)

    def delete_folder(self, folder, asked=False):
        tabs = list(walk_tabs(folder.children))
        if tabs and not asked:
            prompts.confirm(self, "Delete Folder", f"Delete “{folder.name}” and the {len(tabs)} tabs in it?",
                            lambda: self.delete_folder(folder, asked=True) if self.store.locate(folder) else None,
                            action="Delete", destructive=True)
            return
        for gone in [folder, *walk_folders(folder.children)]:  # (a Live Folder inside it goes too: its token with it)
            self.emit("folder_deleted", gone)
        current_inside = self.current_tab in tabs
        for tab in tabs:
            self.store.remove_from_split(tab)  # (else a split kept them, unseen, counted against its four)
            self._remove_view(tab)
        self.store.remove_tab(folder)
        if current_inside:
            self._activate_fallback()
        else:
            self._relayout_split()

    def show_folder_menu(self, folder, pos):
        if self.first("own_folder_menu", folder, pos):
            return  # (a feature's folder, with a menu of its own: a Live Folder's sub-folder)
        menu = self._menu()
        self._act(menu, "ph.pencil-simple", "Rename…", lambda: self.rename_folder(folder))
        self._act(menu, "ph.folder" if folder.expanded else "ph.folder-open",
                  "Collapse" if folder.expanded else "Expand", lambda: self.toggle_folder(folder))
        self._act(menu, "ph.folder-plus", "New Folder…", self.new_folder)
        self._act(menu, "ph.list-bullets", "Copy Links", lambda: self.copy_links(walk_tabs(folder.children)))
        if not folder.live:
            self._act(menu, "ph.arrows-clockwise", "Reload Tabs", lambda: self.reload_tabs(walk_tabs(folder.children)))
            # Its own color and symbol, to tell it apart at a glance (Zen's tab groups)
            colors = self._submenu(menu, "ph.palette", "Color")
            for name, hex_ in FOLDER_COLORS:
                act = colors.addAction(qta.icon("ph.circle-fill", color=hex_), name,
                                        lambda h=hex_: self.style_folder(folder, color=h))
                act.setCheckable(True)
                act.setChecked(folder.color == hex_)
            colors.addSeparator()
            colors.addAction("No Color", lambda: self.style_folder(folder, color=None))
            icons = self._submenu(menu, "ph.smiley", "Icon")
            tint = QColor(folder.color) if folder.color else self.theme.panel_text
            for name, icon in FOLDER_ICONS:
                act = icons.addAction(qta.icon(icon, color=tint), name, lambda i=icon: self.style_folder(folder, icon=i))
                act.setCheckable(True)
                act.setChecked(folder.icon == icon)
            icons.addSeparator()
            icons.addAction(qta.icon("ph.folder", color=tint), "Folder", lambda: self.style_folder(folder, icon=None))
        self.emit("folder_menu", menu, folder)  # (a Live Folder's Refresh Now, Mark All as Seen…)
        menu.addSeparator()
        self._act(menu, "ph.folder-minus", "Ungroup (Keep Tabs)", lambda: self.ungroup_folder(folder))
        self._act(menu, "ph.trash", "Delete Folder…", lambda: self.delete_folder(folder))
        menu.exec(pos)

    _UNSET = object()

    def style_folder(self, folder, color=_UNSET, icon=_UNSET):
        """A folder's own color (its icon's) and symbol; None for the usual."""
        if color is not self._UNSET:
            folder.color = color
        if icon is not self._UNSET:
            folder.icon = icon
        self.store.schedule_save()
        self.sidebar.refresh_folder(folder)

    def toggle_pin(self, tab=None):
        tab = tab or self.current_tab
        loc = tab and self.store.locate(tab)
        if not loc:
            return
        space = self.store.active_space
        if loc[0] == FAVORITES:
            # (not a pinned tab: taken for one, ⌃D put it in Today, its name and home page gone, archived in a day)
            self.toast("Favorites stay put: remove it from Favorites to move it")
            return
        if self.store.is_front(tab):
            self.toast("A Constellation's own page stays where it is")
            return
        if loc[0] == TODAY:
            self.store.move_tab(tab, PINNED, loc[1], len(loc[1].pinned))
            self.toast("Pinned")
            self.emit("tab_pinned", tab)
        else:
            self.store.move_tab(tab, TODAY, loc[1] or space, 0)
            self.toast("Unpinned")

    def toggle_favorite(self, tab=None):
        tab = tab or self.current_tab
        loc = tab and self.store.locate(tab)
        if not loc:
            return
        if self.store.is_front(tab):
            self.toast("A Constellation's own page stays where it is")
            return
        if loc[0] == FAVORITES:
            self.store.move_tab(tab, PINNED, self.store.active_space)
        else:
            self.store.move_tab(tab, FAVORITES)
        self._profile_follows(tab)

    def _profile_follows(self, tab):
        """A tab moved somewhere with another profile (into Favorites, which use the default one, or out of them
        into a Space with its own): its page made again there. Kept, it went on with the other profile's logins,
        a work account showing in every Space, until it happened to reload."""
        view = tab.view
        if not webengine.is_page(view) or view.page().profile() is self.profile_for_tab(tab):
            return
        if view.page().profile().isOffTheRecord():
            return  # (a private window's: never moved by these)
        current = tab is self.current_tab
        self._note_scroll(tab)
        self._destroy_view(tab)
        if current:
            self.activate_tab(tab)
        else:
            self._relayout_split()  # (a pane of the Split View on screen: its page made again, not left blank)

    def move_to_space(self, tab, space):
        located = self.store.locate(tab)
        if not located:
            return  # (closed while its menu was open)
        kind, _ = located
        was_current = tab is self.current_tab
        in_split = bool(self.store.split_of(tab))
        self.store.remove_from_split(tab)  # (a Split View doesn't span two Spaces)
        if webengine.is_page(tab.view) and tab.view.page().profile() is not self.profile_named(space.profile):
            self._destroy_view(tab)  # reopen it with the other Space's profile
        self.store.move_tab(tab, PINNED if kind == PINNED else TODAY, space, 0 if kind == TODAY else None)
        if was_current:
            self.switch_space(space)
            self.activate_tab(tab)
        elif in_split:
            self._relayout_split()  # (the panes left behind)

    def rename_tab(self, tab):
        prompts.ask_text(self, "Rename Tab", "Name (leave blank to use the page title):", lambda name: self.name_tab(tab, name),
                         text=tab.custom_title or "", placeholder=tab.title, action="Rename")

    def name_tab(self, tab, name):
        """What you call a tab; nothing for its page's own title."""
        if self.store.locate(tab) is None:
            return  # (closed as it was being typed)
        tab.custom_title = name.strip() or None
        tab.named = tab.custom_title is not None
        tab.changed.emit()
        self.store.schedule_save()

    def clear_today(self):
        space = self.store.active_space
        tabs = list(walk_tabs(space.today))
        count = len(tabs)
        current_cleared = self.current_tab in tabs
        shape = self.store.today_shape(space)  # (to put it all back, folders and all, if you Undo)
        current = self.current_tab
        beside = [t for t in self.store.split_here(current) or () if t not in tabs]
        splits = self.store.splits_with(tabs)
        archived = []
        for tab in tabs:
            self.store.remove_from_split(tab)  # (left in it, a gone tab took one of its four places)
            self._note_scroll(tab)
            self._remove_view(tab)
            entry = self.store.archive_tab(tab, space)
            if entry is not None:  # (exactly these: an empty tab adds none, so a count would take older ones)
                archived.append(entry)
        if current_cleared:
            self._activate_fallback(beside)
        else:
            self._relayout_split()
        if count:
            self.toast(f"Archived {count} tab{'s' if count != 1 else ''}",
                       lambda: self._undo_clear(space, shape, archived, current if current_cleared else None, splits))

    def _undo_clear(self, space, shape, archived, current, splits=()):
        """Clear, taken back: Today as it was (anything opened since stays on top), out of the archive."""
        if space not in self.store.everywhere:  # (put back into a Space that's gone, they'd be nowhere you could see)
            self.toast(f"“{space.name}” was deleted, so its tabs stay in the archive")
            return
        instead = self.store.restore_today(space, shape, archived)
        self.store.put_splits_back([[instead[i].id if i in instead else i for i in group] for group in splits])
        current = current and instead.get(current.id, current)
        if space is self.store.active_space:
            if current is not None and self.store.locate(current):
                self.activate_tab(current)
            elif self.store.split_here(self.current_tab):
                self.activate_tab(self.current_tab)  # (its other panes are back)
        self.toast("Brought your tabs back")

    def archive_stale_tabs(self, fine=None):
        on_screen = self.store.split_here(self.current_tab) or [self.current_tab] if self.current_tab else []
        on_screen = [*on_screen, *getattr(self, "_kept_from_launch", [])]  # (what you were on before a launch)
        # Nor anything playing sound, or kept awake (a dashboard, a chat): they're in use without being looked at
        busy = [t for t in self.store.all_tabs() if t.awake or (webengine.is_page(t.view)
                                                                and t.view.page().recentlyAudible())]
        stale = self.store.stale_today_tabs(exclude=[*on_screen, *busy])
        # Not one with something typed in it and not sent, as it isn't put to sleep either (window_sleep.py): its page is
        # asked first, and the ones that say no go once it's answered
        ready, ask = [], []
        for tab, space in stale:
            page = tab.view.page() if webengine.is_page(tab.view) else None
            if page is None or webengine.is_asleep(page) or tab in (fine or ()):
                ready.append((tab, space))
            elif not webengine.is_frozen(page):
                ask.append(page)
            elif not getattr(tab, "typed_when_frozen", False):  # (it can't answer: what it said before it was)
                ready.append((tab, space))
        self._archive_now(ready)
        if not ask or fine is not None:
            return
        from .window import TYPED_IN  # (window imports this module)
        said = []
        for tab, _space in stale:
            if webengine.is_page(tab.view) and tab.view.page() in ask:
                tab.view.page().runJavaScript(TYPED_IN, webengine.OURS, lambda typed, t=tab: typed is not True and said.append(t))
        # (looked at afresh then: you may have gone to one of them)
        QTimer.singleShot(ANSWER_MS, lambda: said and not sip.isdeleted(self) and self.archive_stale_tabs(fine=said))

    def _archive_now(self, stale):
        for tab, space in stale:
            self.store.remove_from_split(tab)  # (left in it, a gone tab took one of its four places)
            self._remove_view(tab)
            self.store.archive_tab(tab, space)
        if stale:
            self._relayout_split()
            self.toast(f"Archived {len(stale)} inactive tab{'s' if len(stale) != 1 else ''}")

    def pin_menu(self, tab):
        """Where a tab's kept (a tab's preview has it: tab_preview.py): pinned, a Favorite, in a folder."""
        kind, _space = self.store.locate(tab)
        menu = self._menu()
        self._pin_acts(menu, tab, kind)
        self._folder_acts(menu, tab, kind)
        return menu

    def _pin_acts(self, menu, tab, kind):
        if kind == TODAY:
            self._act(menu, "ph.push-pin", "Pin Tab", lambda: self.toggle_pin(tab))
        if kind == PINNED:
            self._act(menu, "ph.push-pin-slash", "Unpin Tab", lambda: self.toggle_pin(tab))
        self._act(menu, "ph.star", "Remove from Favorites" if kind == FAVORITES else "Add to Favorites",
                  lambda: self.toggle_favorite(tab))

    def _folder_acts(self, menu, tab, kind):
        if kind != FAVORITES:
            folders = [f for f in walk_folders(self.store.active_space.pinned) if not f.live and not self.store.live_folder_of(f)]  # feeds fill those
            into = self._submenu(menu, "ph.folder", "Move to Folder")
            for folder in folders:
                if folder is not self.store.folder_of(tab):
                    into.addAction(folder.name, lambda f=folder: self.move_tab(tab, PINNED, None, f))
            if folders:
                into.addSeparator()
            self._act(into, "ph.folder-plus", "New Folder…", lambda: self.new_folder(tab))

    def show_tab_menu(self, tab, pos):
        kind, space = self.store.locate(tab)
        menu = self._menu()
        self._act(menu, "ph.link", "Copy Link", lambda: self.copy_url(tab))
        self._act(menu, "ph.link-simple", "Copy as Markdown Link", lambda: self.copy_markdown_link(tab))
        if tab.url.startswith(("http://", "https://")):
            self._act(menu, "ph.share", "Share…", lambda: self.share_page(tab))
            self._act(menu, "ph.sliders-horizontal", "Site Settings…", lambda: self.show_site_settings(tab=tab))
        if not tab.url.startswith(ONE_EDITOR):  # two editors on one file would fight over it
            self._act(menu, "ph.copy", "Duplicate", lambda: self.open_url(tab.url))
        self._act(menu, "ph.download-simple", "Download Video…", lambda: self.download_video(tab))
        split = self.store.split_here(tab)
        if split:
            self._act(menu, "ph.square-half", "Remove from Split View", lambda: self.remove_from_split(tab))
        elif self.current_tab is not None and tab is not self.current_tab:
            self._act(menu, "ph.columns", "Open in Split View", lambda: self.add_to_split(tab))
        audible, muted = self.tab_audio(tab)
        if audible or muted:
            self._act(menu, "ph.speaker-slash" if not muted else "ph.speaker-high",
                      "Unmute Tab" if muted else "Mute Tab", lambda: self.toggle_mute(tab))
        sites = self.feature("site_mute")
        if sites is not None and (audible or muted or sites.is_muted(tab.url)) and sites.can(tab):
            quiet = sites.is_muted(tab.url)
            self._act(menu, "ph.speaker-high" if quiet else "ph.speaker-slash",
                      "Unmute This Site" if quiet else "Mute This Site", lambda: sites.toggle(tab))
        if self.others_audible(tab):
            self._act(menu, "ph.speaker-x", "Mute Other Tabs", lambda: self.mute_other_tabs(tab))
        self._act(menu, "ph.moon-stars" if tab.awake else "ph.sun", "Let Tab Sleep" if tab.awake else "Keep Tab Awake",
                  lambda: self.toggle_awake(tab))
        menu.addSeparator()
        self._pin_acts(menu, tab, kind)
        self.emit("tab_menu", menu, tab, kind)
        self._act(menu, "ph.pencil-simple", "Rename…", lambda: self.rename_tab(tab))
        if kind != TODAY and tab.home_url and tab.url != tab.home_url:
            self._act(menu, "ph.arrow-u-up-left", "Go Back to Pinned URL", lambda: self.go_home(tab))
        self._folder_acts(menu, tab, kind)
        others = [s for s in self.store.spaces if s is not space]
        if kind != FAVORITES and others:
            move = self._submenu(menu, "ph.arrows-left-right", "Move to Space")
            for other in others:
                move.addAction(space_icon(other, self.theme.panel_text, 16), other.name,
                               lambda s=other: self.move_to_space(tab, s))
        menu.addSeparator()
        if kind == TODAY:
            self._act(menu, "ph.x-circle", "Close Tab", lambda: self.ask_close_tab(tab))
            below = self._tabs_below(tab, space)
            if below:
                self._act(menu, "ph.arrow-line-down", "Close Tabs Below", lambda: self.close_tabs(below))
        else:
            if tab.view is not None:
                self._act(menu, "ph.minus-circle", "Unload Tab", lambda: self.close_tab(tab))
            self._act(menu, "ph.trash", "Delete", lambda: self.delete_tab(tab))
        menu.exec(pos)

    def _tabs_below(self, tab, space):
        today = list(walk_tabs(space.today))
        index = next((i for i, t in enumerate(today) if t is tab), None)
        return today[index + 1:] if index is not None else []

    def show_tabs_menu(self, tabs, pos):
        """Right-click on several tabs picked with ⌘-click or ⇧-click."""
        tabs = [t for t in tabs if self.store.locate(t)]
        menu = self._menu()
        header = menu.addAction(f"{len(tabs)} Tabs")
        header.setEnabled(False)
        if len(tabs) <= MAX_PANES:
            self._act(menu, "ph.columns", "Open in Split View", lambda: self.split_tabs(tabs))
        self._act(menu, "ph.list-bullets", "Copy Links", lambda: self.copy_links(tabs))
        if self._located(tabs, TODAY):
            self._act(menu, "ph.push-pin", "Pin Tabs", lambda: self._for_marked(
                lambda: [self.move_tab(t, PINNED) for t in self._located(tabs, TODAY)]))
        self._act(menu, "ph.folder-plus", "New Folder with These Tabs…", lambda: self.folder_from(tabs))
        others = [s for s in self.store.spaces if s is not self.store.active_space]
        if others:
            move = self._submenu(menu, "ph.arrows-left-right", "Move to Space")
            for other in others:
                move.addAction(space_icon(other, self.theme.panel_text, 16), other.name,
                               lambda s=other: self._for_marked(lambda: self.move_tabs_to_space(tabs, s)))
        menu.addSeparator()
        self._act(menu, "ph.x-circle", f"Close {len(tabs)} Tabs", lambda: self.close_tabs(tabs))
        menu.exec(pos)

    def _located(self, tabs, kind=None):
        """The tabs that are still there (a menu runs its own event loop: one may close meanwhile)."""
        return [t for t in tabs if (loc := self.store.locate(t)) and (kind is None or loc[0] == kind)]

    def move_tabs_to_space(self, tabs, space):
        # Today tabs each go on top, so the last first; pinned ones go on the end, so in order
        for tab in [*reversed(self._located(tabs, TODAY)), *self._located(tabs, PINNED)]:
            self.move_to_space(tab, space)

    def _for_marked(self, action):
        self.sidebar.clear_marks()
        action()

    def close_tabs(self, tabs):
        """Close (or, for pinned tabs, unload) several tabs; Today's come back with Undo, in their folders."""
        self.sidebar.clear_marks()
        tabs = [t for t in tabs if self.store.locate(t)]
        space = self.store.active_space
        place = {id(t): i for i, t in enumerate(walk_tabs(space.today))}
        paths = {id(t): node_path(space.today, t, leaving=tabs) for t in tabs}
        closed, splits = [], self.store.splits_with(tabs)
        self._keep_closed = max(30, len(tabs))  # (Undo brings back all of them, however many)
        for tab in sorted(tabs, key=lambda t: t is self.current_tab):  # yours last: one move to the next
            today = self.store.locate(tab)[0] == TODAY
            self.close_tab(tab)
            if today and paths[id(tab)]:
                closed.append((place.get(id(tab), 0), self._closed[-1], paths[id(tab)]))
        closed = [(entry, path) for _, entry, path in sorted(closed, key=lambda c: c[0])]  # (in sidebar order)
        if closed:
            self.toast(f"Closed {len(closed)} tab{'s' if len(closed) != 1 else ''}",
                       lambda: self._reopen_entries(space.id, closed, splits))

    def _reopen_entries(self, space_id, entries, splits=()):
        """Undo for close_tabs: each tab back where it was, folders and all."""
        space = self.store.space(space_id)
        for entry, path in entries:  # (top down, so each lands where it was)
            if entry not in self._closed:
                continue  # (brought back already, with ⇧⌘T)
            if space is None:  # the Space has gone since: back like ⇧⌘T, on top of the one you're in
                self.reopen_closed_tab(self._closed.index(entry), activate=False)
                continue
            self._closed.remove(entry)
            if self.open_editor(entry[0].get("url") or "") is not None:
                continue  # (open in a tab since)
            self.store.put_back(space, path, Tab.from_dict(entry[0]))
        self._keep_closed = 30
        self.store.put_splits_back(splits)
        if self.store.split_here(self.current_tab):
            self.activate_tab(self.current_tab)
        today = (space or self.store.active_space).today
        if self.current_tab is None and entries:  # (you'd closed everything)
            first = next(iter(walk_tabs(today)), None)
            if first is not None:
                self.activate_tab(first)

    def split_tabs(self, tabs):
        self.sidebar.clear_marks()
        tabs = self._located(tabs)
        if not tabs:
            return
        base, rest = tabs[0], tabs[1:]

        def change():
            if not all([self.store.add_to_split(base, tab, MAX_PANES) for tab in rest]):
                self.toast(f"Split View holds up to {MAX_PANES} tabs")
            self.activate_tab(base)
        motion.crossfade(self.centralWidget(), self.content, change)

    def folder_from(self, tabs):
        self.sidebar.clear_marks()

        def named(name):
            if not name.strip():
                return
            folder = self.store.add_folder(self.store.active_space, name.strip())
            for tab in tabs:
                if self.store.locate(tab):
                    self.move_tab(tab, PINNED, None, folder)
        prompts.ask_text(self, "New Folder", f"Name for a folder of {len(tabs)} tabs:", named, action="Create")

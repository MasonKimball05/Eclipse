# The top of the sidebar, a blend of Arc's and Dia's: the Space's name beside the traffic lights (as Dia has the
# profile's), then back, forward and, when it's narrow, a ⋯ with what there's no room for (as Arc's). The wider the
# sidebar, the more comes out of the ⋯: forward, reload, then the start page's and extensions' (sidebar_buttons.py) and
# the sidebar's own button, and then there's no ⋯.
# In the top bar (top_bar.py) the name's beside the bar's toggle while the sidebar's there, and the bar's buttons are
# all there.
#
# With the name up here, the row that said it over the tabs goes. Click it (either one) for a list of your Spaces, to go to
# another; right-click to edit this one. With more than one profile, the list says whose each is, and has them too: a profile
# belongs to a Space here, so picking one goes to the Space you last used it in, or makes one for it.

from PyQt6.QtCore import QEvent, QObject, QPoint, Qt
from PyQt6.QtWidgets import QSizePolicy, QToolButton

from .features import Feature
from .icons import space_icon
from .sidebar_buttons import EXTENSIONS, SidebarButtons
from .sidebar_common import IconButton, LIGHTS_ROW_SPACING
from .theme import rgba

SETTING = "space_name_top"
WIDEST, NARROWEST = 160, 40  # (shortened to fit; with less room than the second, it's over the tabs as before)
PADDING = 6
CLOSER = 4  # (the name starts this much nearer the traffic lights than a button does: a button has room round its icon)
KEPT = 90  # (this much of a long name is kept before the start page's and extensions' buttons are)
GAP = 2  # (at least this much between it and the arrows)


def shown_name(profile: str) -> str:
    return profile[:1].upper() + profile[1:]  # ("default", "work", as they're kept: Default, Work)


class SpaceName(QToolButton):
    def __init__(self, feature):
        super().__init__()
        self.setObjectName("SpaceNameTop")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(26)
        self.clicked.connect(lambda: feature.open_menu())
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)  # (as the name over the tabs: to edit it)
        self.customContextMenuRequested.connect(lambda _pos: feature.window.edit_space())
        self.hide()

    def natural(self, name) -> int:
        """How wide it is with all of its name (up to WIDEST)."""
        font = self.font()
        font.setPixelSize(13)
        font.setWeight(font.Weight.DemiBold)
        self.setFont(font)
        return min(self.fontMetrics().horizontalAdvance(name) + PADDING, WIDEST)

    def show_name(self, space, color, room, tip, now=True) -> bool:
        """`room`: how wide it may be. True if it fits, and then it's there (unless it isn't to be `now`)."""
        wanted = self.natural(space.name)
        self.setStyleSheet(f"QToolButton#SpaceNameTop {{ background: transparent; border: none; border-radius: 6px; "
                           f"padding: 0; font-size: 13px; font-weight: 600; color: {rgba(color)}; }}"
                           f"QToolButton#SpaceNameTop:hover {{ background: {rgba(color, 0.10)}; }}")
        width = min(wanted, room)
        fits = width >= min(wanted, NARROWEST)
        # ("&" alone would underline the letter after it)
        self.setText(self.fontMetrics().elidedText(space.name, Qt.TextElideMode.ElideRight,
                                                   width - PADDING + 1).replace("&", "&&"))
        self.setFixedWidth(max(width, 1))
        self.setToolTip(tip)
        self.setAccessibleName(f"Space: {space.name}")
        self.setVisible(fits and now)  # (never shown and then hidden: showing it lays the bar out with it in)
        return fits


class SpaceNameFeature(Feature, QObject):
    name = "space_name"

    def __init__(self, window):
        QObject.__init__(self, window)
        Feature.__init__(self, window)
        self.in_sidebar = self.in_bar = None
        self.buttons = self.bar_buttons = None  # (the start page's and extensions': the sidebar's row's, the top bar's)
        self.buttons_room = True  # (in the top bar, as `room`)
        self.room = True  # (in the top bar: not while the sidebar's hidden, make_room)
        self.there = False  # (at the top: not over the tabs too)
        self._used = {}  # profile: the Space it was last used in (its id)

    def ready(self):
        sidebar = self.window.sidebar
        self.in_sidebar = SpaceName(self)
        self.more = IconButton("ph.dots-three-outline-fill", "More", icon_size=18)  # (the plain one's dots are specks)
        self.more.clicked.connect(self.open_more)
        self.more.hide()
        row = sidebar.top_row
        row.insertWidget(row.indexOf(sidebar.toggle_btn) + 1, self.in_sidebar)
        self.buttons = SidebarButtons(self)
        at = row.indexOf(sidebar.back_btn)
        row.insertWidget(at, self.buttons.house)
        row.insertWidget(at + 1, self.buttons.puzzle)
        row.addWidget(self.more)
        sidebar.installEventFilter(self)
        bar = getattr(self.window.feature("top_bar"), "bar", None)
        if bar is not None:
            self.in_bar = SpaceName(self)
            bar.row.insertWidget(bar.row.indexOf(bar.toggle_btn) + 1, self.in_bar)
            self.bar_buttons = SidebarButtons(self)
            at = bar.row.indexOf(bar.back_btn)  # (after the room that's before the page's part: at the sidebar's edge)
            bar.row.insertWidget(at, self.bar_buttons.house)
            bar.row.insertWidget(at + 1, self.bar_buttons.puzzle)
            bar.row.insertItem(at + 2, bar.after)
            bar.address_at += 4
        self.update()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize:
            self.update()
        return False

    def theme_changed(self):  # (another Space, too)
        self.update()

    def tab_shown(self, tab):  # (the house is filled in on the start page)
        for buttons in (self.buttons, self.bar_buttons):
            if buttons is not None:
                buttons.set_color(self.window.theme.text)

    # --- The start page's and extensions' buttons (sidebar_buttons.py) ---------------------------------------

    def has(self, setting) -> bool:
        if setting == EXTENSIONS and self.window.feature("extensions") is None:
            return False
        return bool(self.window.store.settings.get(setting, True))

    def set_button(self, setting, on):
        self.window.store.settings[setting] = on
        self.window.store.schedule_save()
        self.update()
        self.window.feature("top_bar").place_panel()

    def extensions_button(self):
        """The sidebar's puzzle piece, if it's out now, or None (the address has its own)."""
        for buttons in (self.buttons, self.bar_buttons):
            if buttons is not None and not buttons.puzzle.isHidden() and not self.window.sidebar.isHidden():
                return buttons.puzzle
        return None

    def buttons_width(self) -> int:
        """How much of the top bar's sidebar part those that fit take."""
        fitted = self.bar_buttons.fitted if self.bar_buttons is not None else []
        return sum(b.width() + self.bar_spacing() for b in fitted)

    def bar_spacing(self) -> int:
        return self.window.feature("top_bar").bar.row.spacing()

    def _fit_bar_buttons(self, name) -> int:
        """As many as there's room for in the top bar beside a name this wide. How wide the name may be."""
        from .top_bar import AFTER, PANEL_PAD
        bar, buttons, sidebar = self.window.feature("top_bar").bar, self.bar_buttons, self.window.sidebar
        room = sidebar.width() + PANEL_PAD - bar.names_end(False) - AFTER - (bar.row.spacing() if name else 0)
        each, count = buttons.house.width() + bar.row.spacing(), len(buttons.wanted())
        while count and room - count * each < min(name, KEPT):
            count -= 1
        buttons.fit(0 if sidebar.compact else count, self.buttons_room)
        return min(room - count * each, WIDEST) if buttons.fitted else WIDEST

    def shown(self):
        """The name at the top that's there now (the sidebar's or the top bar's), or None."""
        if not self.there:
            return None
        return self.in_bar if self.window.sidebar.in_top_bar else self.in_sidebar

    def make_room(self, room, buttons=True):
        """Whether it shows in the top bar, and the `buttons` after it: they go with the sidebar's part of that
        (top_bar.py)."""
        if buttons != self.buttons_room:
            self.buttons_room = buttons
            if self.bar_buttons is not None and self.window.sidebar.in_top_bar:
                self.bar_buttons.show(buttons)
        if room != self.room:
            self.room = room
            if self.in_bar is not None and self.window.sidebar.in_top_bar:
                self.in_bar.setVisible(room and self.there)

    def update(self):
        if self.in_sidebar is None:
            return
        window, sidebar = self.window, self.window.sidebar
        space = window.store.outer_space
        inside = space is not window.store.active_space  # (a Constellation: its Space's name is the way out of it)
        self._used[space.profile] = space.id
        wanted, color, there = window.store.settings.get(SETTING, True), window.theme.text, False
        tip = "Your Spaces (right-click to edit this one)"
        if len(window.profile_names()) > 1:
            tip += f"\n{space.name} uses the “{shown_name(space.profile)}” profile (its own logins and cookies)"
        self.more.set_color(color)
        self.buttons.set_color(color)
        if self.in_bar is not None:
            self.bar_buttons.set_color(color)
            if sidebar.in_top_bar:
                bar_room = self._fit_bar_buttons(self.in_bar.natural(space.name) if wanted else 0)
            else:
                self.bar_buttons.fit(0)
            if wanted and sidebar.in_top_bar:
                there = self.in_bar.show_name(space, color, bar_room, tip, self.room)
            else:
                self.in_bar.hide()
        if sidebar.in_top_bar or sidebar.compact:
            self.in_sidebar.hide()
            self.more.hide()
            self.buttons.fit(0)
        else:
            room = self._fit_buttons(self.in_sidebar.natural(space.name) if wanted else 0)
            there = bool(wanted) and self.in_sidebar.show_name(space, color, room, tip)
            if not there:
                self.in_sidebar.hide()
        sidebar.space_title.setVisible(not there and not inside)
        sidebar.profile_badge.setVisible(space.profile != "default" and not sidebar.compact and not there and not inside)
        if there != self.there:
            self.there = there
            if sidebar.native is not None:
                sidebar.native.push()

    def _fit_buttons(self, name) -> int:
        """As many of the row's buttons as there's room for beside a name this wide, the rest in the ⋯. The room that
        leaves for the name."""
        sidebar = self.window.sidebar
        margins = sidebar.layout().contentsMargins()
        room = sidebar.width() - margins.left() - margins.right() - sidebar.lights_room() - GAP
        size = self.more.width()
        name_first = room + CLOSER if name else room  # (with the sidebar's button in the ⋯)
        # In the order they come out: forward, reload, the extensions', then the last two at once, and there's no ⋯
        extras = len(self.buttons.wanted())
        everything = room >= name + (4 + extras) * size + 2 * LIGHTS_ROW_SPACING
        spare = name_first - name - 3 * size  # (beside back, forward and the ⋯)
        forward = everything or spare >= 0
        reload = everything or spare >= size + 2 * LIGHTS_ROW_SPACING
        extra = extras if everything else min(max((spare - 2 * LIGHTS_ROW_SPACING) // size - 1, 0), extras)
        sidebar.toggle_btn.setVisible(everything)
        sidebar.reload_btn.setVisible(reload)
        sidebar.forward_btn.setVisible(forward)
        self.more.setVisible(not everything)
        self.buttons.fit(extra)
        sidebar.set_lights_closer(CLOSER if name and not everything else 0)
        # (back, then the sidebar's button or the ⋯)
        return (room if everything else name_first) - (2 + forward + reload + extra) * size

    # --- The ⋯ ---------------------------------------------------------------------------------

    def fill_more(self, menu):
        """What there's no room for in the row."""
        window, sidebar = self.window, self.window.sidebar
        if sidebar.forward_btn.isHidden():
            menu.addAction("Forward\t⌘]", window.go_forward).setEnabled(sidebar.forward_btn.isEnabled())
        if sidebar.reload_btn.isHidden():
            menu.addAction("Reload\t⌘R", window.reload).setEnabled(sidebar.reload_btn.isEnabled())
        menu.addAction(("Keep Sidebar Open" if window.floating_sidebar.active else "Hide Sidebar") + "\t⌘S",
                       window.toggle_sidebar)
        left = [b for b in self.buttons.wanted() if b not in self.buttons.fitted]
        if left:
            menu.addSeparator()
        if self.buttons.house in left:
            menu.addAction("Start Page\t⇧⌘H", window.show_start_page)
        if self.buttons.puzzle in left:
            from .ext.ui import extensions_menu
            extensions_menu(window, window._submenu(menu, "ph.puzzle-piece", "Extensions"), self.more)

    def open_more(self):
        menu = self.window._menu(self.more)
        self.fill_more(menu)
        menu.exec(self.more.mapToGlobal(QPoint(0, self.more.height() + 4)))

    # --- Its menu ----------------------------------------------------------------------------

    def fill(self, menu):
        """Your Spaces (inside a Constellation too: picking the one it's in goes back out to it)."""
        window, space = self.window, self.window.store.outer_space
        several = len(window.profile_names()) > 1
        for i, one in enumerate(window.store.spaces):
            words = one.name + (f"  ·  {shown_name(one.profile)}" if several else "") + ("  ✓" if one is space else "") + (f"\t⌃{i + 1}" if i < 9 else "")
            act = menu.addAction(space_icon(one, window.theme.panel_text, 32), words, lambda s=one: window.switch_space(s))
            act.setCheckable(True)
            act.setChecked(one is space)  # (for VoiceOver: Qt draws no check beside an icon, so it's in the words)
        menu.addSeparator()
        if several:
            self._fill_profiles(window._submenu(menu, "ph.user-circle", "Profiles"))
        window._act(menu, "ph.plus", "New Space…", window.new_space)
        window._act(menu, "ph.pencil-simple", f"Edit {space.name}…", lambda: window.edit_space())

    def _fill_profiles(self, menu):
        window, space = self.window, self.window.store.outer_space
        for name in window.profile_names():
            spaces = [s.name for s in window.store.spaces if s.profile == name]
            act = menu.addAction(shown_name(name) + (f"  ·  {', '.join(spaces)}" if spaces else ""),
                                 lambda n=name: self.go_to(n))
            act.setCheckable(True)
            act.setChecked(name == space.profile)
        menu.addSeparator()
        menu.addAction(f"New Profile for {space.name}…", lambda: window.set_space_profile(space, None))

    def open_menu(self):
        """Under the name, wherever it is now."""
        menu = self.window._menu()
        self.fill(menu)
        menu.exec(self.window.sidebar.space_title_anchor())

    def go_to(self, profile):
        """The Space you last used this profile in (the first that has it, if you haven't yet); a new Space for one
        that none has."""
        window = self.window
        if profile == window.store.active_space.profile:
            return
        spaces = [s for s in window.store.spaces if s.profile == profile]
        if not spaces:
            window._new_space_named(shown_name(profile))
            window.set_space_profile(window.store.active_space, profile)
            return
        window.switch_space(next((s for s in spaces if s.id == self._used.get(profile)), spaces[0]))


FEATURE = SpaceNameFeature

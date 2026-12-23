# The top of the sidebar, a blend of Arc's and Dia's: the Space's name beside the traffic lights (as Dia has the
# profile's), then back, forward and, when it's narrow, a ⋯ with what there's no room for (as Arc's). The wider the
# sidebar, the more comes out of the ⋯: forward, then reload and the sidebar's own button, and then there's no ⋯.
# In the top bar (top_bar.py) the name's beside the bar's toggle while the sidebar's there, and the bar's buttons are
# all there.
#
# With the name up here, the row that said it over the tabs goes. Click it to edit the Space or, with more than one
# profile, for those too: a profile belongs to a Space here, so picking one goes to the Space you last used it in, or
# makes one for it.

from PyQt6.QtCore import QEvent, QObject, QPoint, Qt
from PyQt6.QtWidgets import QSizePolicy, QToolButton

from .features import Feature
from .sidebar_common import IconButton, LIGHTS_ROW_SPACING
from .theme import rgba

SETTING = "space_name_top"
WIDEST, NARROWEST = 160, 40  # (shortened to fit; with less room than the second, it's over the tabs as before)
PADDING = 6
CLOSER = 4  # (the name starts this much nearer the traffic lights than a button does: a button has room round its icon)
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
        self.clicked.connect(lambda: feature.clicked(self))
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
        row.addWidget(self.more)
        sidebar.installEventFilter(self)
        bar = getattr(self.window.feature("top_bar"), "bar", None)
        if bar is not None:
            self.in_bar = SpaceName(self)
            bar.row.insertWidget(bar.row.indexOf(bar.toggle_btn) + 1, self.in_bar)
            bar.address_at += 1
        self.update()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize:
            self.update()
        return False

    def theme_changed(self):  # (another Space, too)
        self.update()

    def shown(self):
        """The name at the top that's there now (the sidebar's or the top bar's), or None."""
        if not self.there:
            return None
        return self.in_bar if self.window.sidebar.in_top_bar else self.in_sidebar

    def make_room(self, room):
        """Whether it shows in the top bar: it goes with the sidebar's part of that (top_bar.py)."""
        if room != self.room:
            self.room = room
            if self.in_bar is not None and self.window.sidebar.in_top_bar:
                self.in_bar.setVisible(room and self.there)

    def update(self):
        if self.in_sidebar is None:
            return
        window, sidebar = self.window, self.window.sidebar
        space = window.store.active_space
        self._used[space.profile] = space.id
        wanted, color, there = window.store.settings.get(SETTING, True), window.theme.text, False
        tip = "Edit Space: name, icon, color, profile"
        if len(window.profile_names()) > 1:
            tip = f"{space.name} uses the “{shown_name(space.profile)}” profile (its own logins and cookies)"
        self.more.set_color(color)
        if self.in_bar is not None:
            if wanted and sidebar.in_top_bar:
                there = self.in_bar.show_name(space, color, WIDEST, tip, self.room)
            else:
                self.in_bar.hide()
        if sidebar.in_top_bar or sidebar.compact:
            self.in_sidebar.hide()
            self.more.hide()
        else:
            room = self._fit_buttons(self.in_sidebar.natural(space.name) if wanted else 0)
            there = bool(wanted) and self.in_sidebar.show_name(space, color, room, tip)
            if not there:
                self.in_sidebar.hide()
        sidebar.space_title.setVisible(not there)
        sidebar.profile_badge.setVisible(space.profile != "default" and not sidebar.compact and not there)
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
        out = 4 if room >= name + 4 * size + 2 * LIGHTS_ROW_SPACING else 2 if name_first >= name + 3 * size else 1
        sidebar.toggle_btn.setVisible(out == 4)
        sidebar.reload_btn.setVisible(out == 4)
        sidebar.forward_btn.setVisible(out >= 2)
        self.more.setVisible(out < 4)
        sidebar.set_lights_closer(CLOSER if out < 4 and name else 0)
        if out < 4:
            room = name_first
        return room - (4 if out == 4 else out + 1) * size

    # --- The ⋯ ---------------------------------------------------------------------------------

    def fill_more(self, menu):
        """What there's no room for in the row."""
        window, sidebar = self.window, self.window.sidebar
        if sidebar.forward_btn.isHidden():
            menu.addAction("Forward\t⌘]", window.go_forward).setEnabled(sidebar.forward_btn.isEnabled())
        menu.addAction("Reload\t⌘R", window.reload).setEnabled(sidebar.reload_btn.isEnabled())
        menu.addAction(("Keep Sidebar Open" if window.floating_sidebar.active else "Hide Sidebar") + "\t⌘S",
                       window.toggle_sidebar)

    def open_more(self):
        menu = self.window._menu(self.more)
        self.fill_more(menu)
        menu.exec(self.more.mapToGlobal(QPoint(0, self.more.height() + 4)))

    def clicked(self, button):
        if len(self.window.profile_names()) > 1:
            self.open_menu(button)
        else:  # (nothing to choose)
            self.window.edit_space()

    # --- Its menu ----------------------------------------------------------------------------

    def fill(self, menu):
        window, space = self.window, self.window.store.active_space
        for name in window.profile_names():
            spaces = [s.name for s in window.store.spaces if s.profile == name]
            act = menu.addAction(shown_name(name) + (f"  ·  {', '.join(spaces)}" if spaces else ""),
                                 lambda n=name: self.go_to(n))
            act.setCheckable(True)
            act.setChecked(name == space.profile)
        menu.addSeparator()
        menu.addAction(f"New Profile for {space.name}…", lambda: window.set_space_profile(space, None))
        menu.addAction("Edit Space…", lambda: window.edit_space())

    def open_menu(self, button):
        menu = self.window._menu(button)
        self.fill(menu)
        menu.exec(button.mapToGlobal(QPoint(0, button.height() + 4)))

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

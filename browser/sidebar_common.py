# The sidebar's shared pieces: its sizes and colors, tab and site icons, hover fades, icon buttons, labels.
# (sidebar.py re-exports all of it, for whatever imports it from there.)

import re

import qtawesome as qta
from PyQt6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, QSize, QUrl, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QLabel, QPushButton, QSizePolicy, QToolButton

from .icons import icon, symbol
from .models import display_host, walk_tabs
from .storage import remembered
from .theme import ink, legible, letter_icon, set_plain_tip


TAB_MIME = "application/x-eclipse-tab"


TABS_MIME = "application/x-eclipse-tabs"  # several picked tabs dragged together: their ids, in order


PILL_ICON = 13


PILL_PADDING = 10       # the URL pill's padding (theme.py: QPushButton#UrlPill)


PILL_FONT_PX = 13       # its text's size there, and the smallest a long address is made before it's cut


PILL_MIN_FONT_PX = 11


PILL_ICON_DROP = 1.5  # the URL pill's icon sits this much lower than center, level with the lowercase text


def site_labels(host: str) -> int:
    """How many of a host's last labels name the site itself: cloudflare.com's 2, bbc.co.uk's 3 (a country's
    second level), an IP address's all."""
    labels = host.split(".")
    if all(part.isdigit() for part in labels) or ":" in host:
        return len(labels)
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in ("co", "com", "org", "net", "ac", "gov", "edu", "ne", "or"):
        return 3
    return min(2, len(labels))


def pill_icon(name, color) -> QIcon:
    """An icon for the URL pill, drawn PILL_ICON_DROP lower than centered: text's box has room above for
    capitals, so lowercase sits low in it, and a centered icon looked as if it floated above the address."""
    ratio = 3  # (sharp on any screen)
    pm = QPixmap(round(PILL_ICON * ratio), round((PILL_ICON + 2 * PILL_ICON_DROP) * ratio))
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    qta.icon(name, color=color).paint(p, QRect(0, round(2 * PILL_ICON_DROP), PILL_ICON, PILL_ICON))
    p.end()
    return QIcon(pm)


# The GitHub Live Folder's sections (live_folders.SECTIONS); its other sub-folders are your repos
GITHUB_SECTION_ICONS = {"Review Requested": "ph.eye", "My Pull Requests": "ph.git-pull-request",
                        "Assigned to Me": "ph.user-circle", "Notifications": "ph.bell"}


FAVORITE_COLUMNS = 3  # (as Dia: bigger tiles, easier to hit and tell apart)
FAVORITE_WIDE = 84  # (in a wide sidebar, another column for each this much: five at its widest)
SIDEBAR_MIN, SIDEBAR_MAX = 190, 500


INDENT = 16  # per folder level


@remembered
def _place(url: str) -> tuple[str, str]:
    """The site and path only: pages that add ?query or #fragment as they load haven't gone anywhere."""
    q = QUrl(url)
    return q.host().lower().removeprefix("www."), q.path().rstrip("/")


def is_away(tab) -> bool:
    """A pinned tab or favorite showing something other than the page it was pinned at."""
    if not tab.home_url or not tab.url:
        return False
    return _place(tab.url) != _place(tab.home_url)


def is_answer_page(url: str) -> bool:
    """A Browse for Me answer (a page it wrote in the data folder's browse/): it gets a compass."""
    return url.startswith("file:") and "/browse/" in url and url.endswith(".html")


def tab_icon(tab, theme):
    if tab.url.startswith("note:"):
        return symbol("ph.note-pencil", theme.accent_text)
    if tab.url.startswith("easel:"):
        return symbol("ph.chalkboard-simple", theme.accent_text)
    if tab.url.startswith("article:"):
        return symbol("ph.bookmark-simple", theme.accent_text)
    if tab.url.startswith(("constellation:", "source:")):
        return symbol("ph.star-four", theme.accent_text)
    if is_answer_page(tab.url):
        return symbol("ph.compass", theme.accent_text)
    if tab.icon:
        return legible(tab.icon, theme)
    host = display_host(tab.url)
    # A page on an address (127.0.0.1, 192.168…) or localhost: its title's first letter says more than "1"
    if not host or host[0].isdigit() or host.startswith("localhost") or host.startswith("["):
        host = tab.label
    return letter_icon(host, theme.accent)


def left_its_site(tab) -> bool:
    """A favorite (or pinned tab) whose page is on another site now, not just another page of its own."""
    return is_away(tab) and display_host(tab.url).lower() != display_host(tab.home_url).lower()


def home_icon(tab, theme):
    """The icon of the site a favorite was made for: its tile keeps it while its tab's elsewhere (YouTube's tile
    stays YouTube's after you've gone on to google.com in it), and is the page's own while it's on that site."""
    if not left_its_site(tab):
        return tab_icon(tab, theme)
    from . import storage
    icon = storage.favicon(tab.home_url)
    return legible(icon, theme) if icon is not None else letter_icon(display_host(tab.home_url), theme.accent)


def faded(icon, opacity, size=32):
    """A see-through copy of an icon (for inactive emoji, which can't be tinted)."""
    source = icon.pixmap(size, size)
    out = QPixmap(source.size())
    out.setDevicePixelRatio(source.devicePixelRatio())
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setOpacity(opacity)
    p.drawPixmap(0, 0, source)
    p.end()
    return QIcon(out)


def repolish(widget, **props):
    # Qt only re-evaluates [prop="..."] stylesheet selectors after an unpolish/polish (and that's
    # costly: skipped when nothing's changed, as on most sidebar refreshes)
    if all(widget.property(name) == value for name, value in props.items()):
        return
    for name, value in props.items():
        widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def set_shown(widget, shown):
    """setVisible, skipped when it's already so (each call can restyle the widget)."""
    if widget.isHidden() == bool(shown):
        widget.setVisible(bool(shown))


def spoken(text: str) -> str:
    """A tooltip as VoiceOver should say it: without the keyboard shortcut in brackets."""
    return re.sub(r"\s*\((?:[⌘⌥⇧⌃]+.*?|.*?⌘.*?)\)\s*$", "", text).strip()


FOLDER_NAMED = 6  # (tabs a closed folder's tooltip names)
PILL_PLACEHOLDER = "Search or Enter URL…"


def folder_tip(folder) -> str:
    """What's in a closed folder: how many tabs, and the first few by name ("" for an open one: they're under it)."""
    if folder.expanded:
        return ""
    tabs = list(walk_tabs(folder.children))
    some = [name if len(name) <= 60 else name[:59] + "…" for name in (tab.label for tab in tabs[:FOLDER_NAMED])]
    more = [f"and {len(tabs) - len(some)} more"] if len(tabs) > len(some) else []
    return "\n".join([f"{len(tabs)} tab{'' if len(tabs) == 1 else 's'}{':' if tabs else ''}", *some, *more])


def unsafe(browser, url: str) -> str:
    """What an address's icon means when it isn't the padlock, as another line of its tooltip ("" when it is)."""
    if url.startswith("https:"):
        return "\nIts certificate has a problem: you chose to visit it anyway" if browser.certificates.overridden(url) else ""
    from .devmode import is_dev_url
    if url.startswith("http:") and not is_dev_url(url):  # (your own computer's go nowhere)
        return "\nNot encrypted: what you send and see here can be read on the way"
    return ""


SPACE_BUTTON = 26  # (a Space's button in the bottom bar, when there's room)


SPACE_BUTTON_SMALLEST = 18  # (with many Spaces in a narrow sidebar: fewer show, rather than smaller)


SPACE_MORE = 10  # (the arrows beside them that say some are hidden, and where)


FOLDER_COLORS = [("Red", "#ef4444"), ("Orange", "#f97316"), ("Yellow", "#eab308"), ("Green", "#22c55e"),
                 ("Teal", "#14b8a6"), ("Blue", "#3b82f6"), ("Purple", "#8b5cf6"), ("Pink", "#ec4899")]


FOLDER_ICONS = [("Star", "ph.star"), ("Briefcase", "ph.briefcase"), ("Book", "ph.book-open"), ("Code", "ph.code"),
                ("Heart", "ph.heart"), ("Music", "ph.music-notes"), ("House", "ph.house"),
                ("Graduation", "ph.graduation-cap"), ("Flask", "ph.flask"), ("Game", "ph.game-controller"),
                ("Airplane", "ph.airplane"), ("Shopping", "ph.shopping-bag")]


COMPACT_WIDTH = 76  # the collapsed sidebar: just its tabs' icons (room for the traffic lights above them)


SPACE_SHOWN = 3  # (at least this many at once, smaller if they must be; more as there's room at full size)


class SpokenTooltips(QObject):
    """Keeps an icon-only button's name for VoiceOver in step with its tooltip."""

    def watch(self, button):
        button.installEventFilter(self)
        self._sync(button)

    def _sync(self, button):
        if not button.text():
            button.setAccessibleName(spoken(button.toolTip()))

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.ToolTipChange and isinstance(obj, QToolButton):
            self._sync(obj)
        return False


class HoverFade:
    """Mixin: the hover highlight fades in quickly and out a touch slower, as in Arc, instead of snapping
    on and off (a stylesheet :hover can only snap). Rows paint it over themselves (they're see-through);
    buttons (_hover_under) paint it under their icon, so the icon stays crisp."""

    _hover = 0.0
    _hover_radius = 9
    _hover_under = False

    def _fade_hover(self, target, ms):
        from . import motion

        def step(value):
            self._hover = value
            self.update()
        motion.animate(self, self._hover, target, step, ms)

    def enterEvent(self, event):
        self._fade_hover(1.0, 90)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._fade_hover(0.0, 160)
        super().leaveEvent(event)

    def paintEvent(self, event):
        if self._hover_under:
            self.paint_hover()
            super().paintEvent(event)
        else:
            super().paintEvent(event)  # (its stylesheet: the selected highlight, if it's selected)
            self.paint_hover()

    def paint_hover(self, painter=None):
        if self._hover <= 0.001 or self.property("selected") is True or not self.isEnabled():
            return
        from .theme import hover_color
        theme = getattr(getattr(self, "browser", None), "theme", None) or getattr(self.window(), "theme", None)
        if theme is None:
            return
        color = hover_color(theme)
        color.setAlphaF(color.alphaF() * self._hover)
        p = painter or QPainter(self)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(self.rect()), self._hover_radius, self._hover_radius)
        p.restore()
        if painter is None:
            p.end()


LIGHTS_GAP = 16          # after the traffic lights, before the first button


LIGHTS_ROW_SPACING = 8   # between the top row's buttons


SIDEBAR_ICON = "sidebar"  # (ours, below: the icon fonts' are square)


def _sidebar_picture(color, side, ratio):
    picture = QPixmap(round(side * ratio), round(side * ratio))
    picture.setDevicePixelRatio(ratio)
    picture.fill(Qt.GlobalColor.transparent)
    p = QPainter(picture)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(side / 16, side / 16)
    pen = QPen(QColor(color), 1.3)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.drawRoundedRect(QRectF(0.9, 2.15, 14.2, 11.7), 3, 3)
    p.drawLine(QPointF(6.25, 2.15), QPointF(6.25, 13.85))
    pen.setWidthF(1.0)
    p.setPen(pen)
    for y in (4.9, 6.9, 8.9):
        p.drawLine(QPointF(2.95, y), QPointF(4.2, y))
    p.end()
    return picture


def sidebar_toggle_icon(color, side=16) -> QIcon:
    """The sidebar's button, as macOS, Arc and Dia draw it: a rounded window, its sidebar with a few lines in it."""
    icon = QIcon()
    for ratio in (1, 2, 3):
        icon.addPixmap(_sidebar_picture(color, side, ratio))
        icon.addPixmap(_sidebar_picture(_with_alpha(color, 0.3), side, ratio), QIcon.Mode.Disabled)
    return icon


class Tipped:
    """Mixin: a button whose tooltip has the shortcut you've given it, or is worked out as it's shown (shortcuts.py)."""

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            from . import shortcuts
            if shortcuts.show_tip(self, event):
                return True
        return super().event(event)


def allow(button, can, why):
    """setEnabled(), with why not as its tooltip while it's gray (its own comes back with it)."""
    if button.property("own_tip") is None or button.toolTip() != button.property("why_not"):
        button.setProperty("own_tip", button.toolTip())
    button.setEnabled(bool(can))
    button.setProperty("why_not", "" if can else why)
    button.setToolTip(button.property("own_tip") if can else why)


class TipButton(Tipped, QPushButton):
    pass


class TipToolButton(Tipped, QToolButton):
    pass


class IconButton(Tipped, HoverFade, QToolButton):
    _hover_radius, _hover_under = 6, True

    def __init__(self, icon_name, tooltip="", size=26, icon_size=16, parent=None):
        super().__init__(parent)
        self.setObjectName("IconButton")
        self.icon_name = icon_name
        self.setToolTip(tooltip)
        self.setAccessibleName(spoken(tooltip))  # (an icon alone says nothing to VoiceOver)
        self.setFixedSize(size, size)
        self.setIconSize(QSize(icon_size, icon_size))
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_color(self, color):
        key = (self.icon_name, QColor(color).rgba())
        if getattr(self, "_icon_key", None) != key:  # unchanged color: keep the icon we have
            self._icon_key = key
            if self.icon_name == SIDEBAR_ICON:
                self.setIcon(sidebar_toggle_icon(color, self.iconSize().width()))
                return
            self.setIcon(icon(self.icon_name, color, color_disabled=_with_alpha(color, 0.3)))


def _with_alpha(color, alpha):
    c = color.__class__(color)
    c.setAlphaF(ink(color, alpha))
    return c


class ElidedLabel(QLabel):
    # A QLabel that shrinks with "…" instead of forcing the sidebar wider. Cut short, its tooltip has all of it
    tells = True  # (False: what it's in has a tooltip that says it all)

    def __init__(self, text="", parent=None, mode=Qt.TextElideMode.ElideRight):
        super().__init__(parent)
        self._full, self._tipped = text, ""
        self._mode = mode  # (a site's name gives way at its start: its end says whose it is)
        # Page and feed titles are text: "<img>: The Image Embed element" mustn't be drawn as HTML
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._refresh()

    def set_full_text(self, text):
        self._full = text
        self._refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._refresh()

    def _refresh(self):
        shown = self.fontMetrics().elidedText(self._full, self._mode, max(self.width(), 10))
        self.setText(shown)
        if shown != self._full and self.tells:
            if self._tipped != self._full and (self._tipped or not self.toolTip()):  # (not over one of its own)
                self._tipped = self._full
                set_plain_tip(self, self._full)
        elif self._tipped:
            self._tipped = ""
            self.setToolTip("")
            self.setAccessibleDescription("")


ROW_HEIGHT = 34  # (at the Default tab size: row_height() is what's drawn)

# Settings → Appearance → Tab size: how tall a tab's title is, in pixels; every tab and folder row's height and icon go
# with it (13 is the size they always were; Arc's are a little bigger, near 15)
TAB_SIZE_SETTING = "tab_size"
MIN_TAB_SIZE, TAB_SIZE, MAX_TAB_SIZE = 10, 13, 20
_NAMED_SIZES = {"small": 11, "large": 15, "larger": 16}  # (what it was at first: a choice of four)
_tab_scale = 1.0


def tab_size(value) -> int:
    """The setting as a size there is (anything odd: the default)."""
    value = _NAMED_SIZES.get(value, value) if isinstance(value, str) else value
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return TAB_SIZE
    return round(min(max(value, MIN_TAB_SIZE), MAX_TAB_SIZE))


def set_tab_size(value) -> float:
    """The tab size by its setting; its scale."""
    global _tab_scale
    _tab_scale = tab_size(value) / TAB_SIZE
    return _tab_scale


def tab_scale() -> float:
    return _tab_scale


def row_height() -> int:
    return round(ROW_HEIGHT * _tab_scale)


def row_icon_size() -> int:
    return round(16 * _tab_scale)


def row_font_size(pixels) -> int:
    return round(pixels * _tab_scale)
ROW_BUTTON, ROW_BUTTON_ICON = 22, 13  # (its close and mute buttons)


ROW_SPACING = 9


WAKE_AHEAD_MS = 300  # the pointer resting on a sleeping tab this long, and it starts waking


_row_icons = {}


def _row_icon(name, color) -> QIcon:
    """A row button's icon, made once per name and color (every row shares them)."""
    key = (name, QColor(color).rgba())
    if key not in _row_icons:
        _row_icons[key] = qta.icon(name, color=color)
    return _row_icons[key]


def compact(browser) -> bool:
    """Whether the sidebar's collapsed to its tabs' icons (Sidebar.set_compact)."""
    sidebar = getattr(browser, "sidebar", None)
    return bool(getattr(sidebar, "compact", False))

# The start view: what the page area shows with no tab open. Arc shows nothing there, and this keeps its
# feel (the Space's own background, nothing boxed in), with a little to start from: the Space's name, a
# search pill that opens ⌘T, the sites you visit most, and the tabs you closed last.
#
# It's on, and each Space can turn it off for itself: right-clicking it → Show Just the Background, for the plain
# emptiness (and, off, right-clicking the background brings it back), or the switch in the Space editor (right-click a
# Space) and in New Space. Settings → Tabs has a switch that sets them all at once. (There was a default of its own there
# for Spaces that hadn't chosen: off, no Space had one, and nothing on the page or in the Space editor said why.)

import re
import sys

from PyQt6.QtCore import QMargins, QPoint, QSize, Qt
from PyQt6.QtGui import QColor, QIcon
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from . import brand, storage
from .adblock import _site
from .floating_sidebar import MARGIN as OUT_MARGIN
from .shortcuts import for_here
from .icons import space_icon
from .models import display_host, frecency
from .theme import letter_icon
from .theme import ink as as_ink

def shown_in(space) -> bool:
    """Whether the start page shows in `space`: unless it's turned off there."""
    return space is None or space.start_view is not False


PARTS = [("title", "Space's name"), ("search", "Search box"), ("moons", "Hidden Moons"),
         ("where", "Where you were"),
         ("visited", "Most visited"),
         ("closed", "Recently closed")]
HIDDEN = "start_view_hidden"  # (the parts you've hidden, in every Space: a list of the names above)


def hidden_parts(store) -> set:
    kept = store.settings.get(HIDDEN)
    return {p for p in kept if isinstance(p, str)} if isinstance(kept, list) else set()


NOT_SHOWN = "start_sites_hidden"  # (the sites taken off Most Visited, by host)


def sites_not_shown(store) -> list:
    kept = store.settings.get(NOT_SHOWN)
    return [h for h in kept if isinstance(h, str)] if isinstance(kept, list) else []


EDGES = 40  # (the room around it)
TIGHT_EDGES, TIGHT = 20, 420  # (and in a page narrower than this)
TILE, NARROWEST_TILE, TILE_HIGH, BETWEEN, ACROSS = 128, 84, 82, 6, 4
FEWEST_CLOSED = 2  # (in a short window, before the rest of it goes)
MOST_VISITED = 8
BANNER_DISMISSED = "default_banner_dismissed"
RECENTLY_CLOSED = 5


def most_visited(history: list[dict], limit=MOST_VISITED, without=()) -> list[dict]:
    """The sites you visit most (by ⌘T's measure: visits, weighted to recent ones), one per site:
    [{"url", "title", "host"}], the site's home page if you've been there, else the page you visit most."""
    sites = {}
    for entry in history:
        host = display_host(entry.get("url", ""))
        if not host or host in without or not entry["url"].startswith(("https://", "http://")):
            continue
        site = sites.setdefault(host, {"score": 0.0, "best": None, "home": None})
        site["score"] += frecency(entry)
        if site["best"] is None or frecency(entry) > frecency(site["best"]):
            site["best"] = entry
        path = entry["url"].split(host, 1)[-1]
        if path in ("", "/") and site["home"] is None:
            site["home"] = entry
    ranked = sorted(sites.items(), key=lambda item: item[1]["score"], reverse=True)[:limit]
    return [{"url": (site["home"] or site["best"])["url"], "host": host,
             "title": _site_name((site["home"] or site["best"]).get("title", ""), host, site["home"] is not None)}
            for host, site in ranked]


_BETWEEN_PARTS = re.compile(r"\s+[·|—–-]\s+")
_SAYS_LITTLE = {"home", "homepage", "welcome", "login", "sign in", "log in", "dashboard"}


def _site_name(title: str, host: str, home=False) -> str:
    """A tile's label: the site's name from its page title (the part that's its address's name, "BBC" from "BBC -
    Homepage"; else usually the last: "Gmail" from "Inbox (3) - Gmail"; `home`: its front page, where it's usually the
    first: "The New York Times" from "The New York Times - Breaking News"), or from its address when the title doesn't
    give one ("Python" for docs.python.org)."""
    if "xn--" in host:
        try:
            host = host.encode("ascii").decode("idna")  # (bücher.example)
        except UnicodeError:
            pass
    site = _site(host)
    if not site.isascii() or "xn--" in site:
        site = ".".join(host.split(".")[-site.count(".") - 1:])  # (as it's read, not as it's sent)
    own = site if site.replace(".", "").isdigit() or ":" in site else site.split(".")[0]  # (127.0.0.1 is all its name)
    squashed = lambda words: "".join(c for c in words.lower() if c.isalnum())  # noqa: E731
    # (a count, a version, a long headline: the site's own name reads better)
    parts = [p for p in (p.strip() for p in _BETWEEN_PARTS.split(title))
             if p and len(p) <= 18 and not any(c.isdigit() for c in p) and "(" not in p]
    for part in parts:
        if squashed(part) == squashed(own):
            return part
    last = _BETWEEN_PARTS.split(title)[-1].strip()
    if home:
        said = [p for p in parts if p.lower() not in _SAYS_LITTLE]
        if said:
            return said[0]
    elif last in parts:
        return last
    return own.capitalize()


class ElidedButton(QPushButton):
    """A button that says as much as there's room for, and … (Qt's cut its words off anywhere)."""

    def __init__(self, words: str, before=""):
        super().__init__()
        self.words, self.before = " ".join(words.split()), before
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(self.words)
        self._say()

    def _say(self):
        self.ensurePolished()
        room = self.width() - self.iconSize().width() - 28  # (its icon, and the room at its sides)
        shown = self.fontMetrics().elidedText(self.before + self.words, Qt.TextElideMode.ElideRight, max(room, 40))
        if (shown := shown.replace("&", "&&")) != self.text():
            self.setText(shown)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._say()


class SiteTile(QToolButton):
    def __init__(self, view, site):
        super().__init__()
        self.view, self.site = view, site
        self.setObjectName("StartTile")
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.setIcon(storage.favicon(site["url"]) or letter_icon(site["title"], view.browser.theme.accent, 64))
        self.setIconSize(QSize(32, 32))
        self.setToolTip(site["url"])
        self.setAccessibleName(site["title"])
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda: self.go())

    def go(self, behind=False):
        self.view.browser.open_url(self.site["url"], background=behind)

    def fit(self, width):
        self.setFixedSize(QSize(width, TILE_HIGH))
        self.ensurePolished()
        self.setText(self.fontMetrics().elidedText(self.site["title"], Qt.TextElideMode.ElideRight, width - 8)
                     .replace("&", "&&"))

    def mouseReleaseEvent(self, event):
        # (the middle button, or ⌘-click: behind this, as a link's)
        if event.button() == Qt.MouseButton.MiddleButton or event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.setDown(False)
            if self.rect().contains(event.position().toPoint()):
                self.go(behind=True)
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event):
        menu = self.view.browser._menu(self)
        menu.addAction("Open", self.go)
        menu.addAction("Open in Background", lambda: self.go(behind=True))
        menu.addSeparator()
        menu.addAction("Don't Show This Site", lambda: self.view.hide_site(self.site))
        menu.exec(event.globalPos())


class SiteTiles(QWidget):
    """Most Visited's tiles: four to a row, narrower or fewer where there's less room."""

    def __init__(self, view, sites):
        super().__init__()
        self.tiles = [SiteTile(view, site) for site in sites]
        self.most_rows = MOST_VISITED  # (fewer in a short window: StartView.fit)
        self.rows = 1
        for tile in self.tiles:
            tile.setParent(self)
        self.place()

    def place(self):
        across = min(ACROSS, max((self.width() + BETWEEN) // (NARROWEST_TILE + BETWEEN), 1))
        wide = min(TILE, max((self.width() - BETWEEN * (across - 1)) // across, 40))
        gap = (self.width() - wide * across) // max(across - 1, 1) if across > 1 else 0
        shown = self.tiles[:across * self.most_rows]
        for i, tile in enumerate(self.tiles):
            tile.setVisible(tile in shown)
            tile.fit(wide)
            tile.move(i % across * (wide + gap), i // across * (TILE_HIGH + BETWEEN))
        self.rows = max(-(-len(shown) // across), 1)
        self.setFixedHeight(self.rows * (TILE_HIGH + BETWEEN) - BETWEEN)

    def set_rows(self, most):
        if most != self.most_rows:
            self.most_rows = most
            self.place()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.place()


class StartView(QWidget):
    def __init__(self, browser):
        super().__init__()
        self.browser = browser
        self.visited = self.tiles = self.closed = None  # (what fit() can do without: refresh fills them in)
        self.setObjectName("EmptyState")  # (the page frame goes see-through over it: ContentFrame.blank)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(EDGES, EDGES, EDGES, EDGES)
        outer.addStretch(2)
        self.column = QWidget()
        self.column.setMaximumWidth(560)
        self.body = QVBoxLayout(self.column)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(14)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.column, 10)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(3)
        self.banner = self._default_banner()
        outer.addWidget(self.banner, 0, Qt.AlignmentFlag.AlignHCenter)

    def make_room(self):
        """In the middle of what shows: the hidden sidebar stays out over the page with no tab open, and this, in the
        middle of the whole window, was up against it (and under it, in a narrow one)."""
        out, sides = getattr(self.browser, "floating_sidebar", None), [EDGES, EDGES]
        high = EDGES if self.height() >= TIGHT else TIGHT_EDGES
        if out is not None and out.kept and out.active:
            root = self.browser.centralWidget()
            at, wide = self.mapTo(root, QPoint(0, 0)).x(), out.sidebar.width() + OUT_MARGIN
            if self.browser.sidebar_on_right:
                sides[1] += max(at + self.width() - (root.width() - wide), 0)
            else:
                sides[0] += max(wide - at, 0)
        if self.width() - sum(sides) < TIGHT - 2 * EDGES:
            sides = [side - EDGES + TIGHT_EDGES for side in sides]
        if self.layout().contentsMargins() != (wanted := QMargins(sides[0], high, sides[1], high)):
            self.layout().setContentsMargins(wanted)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.make_room()
        self.fit()

    # --- "Make Eclipse your default browser", along the bottom (as Dia asks), until it is or you close it ---------

    def _default_banner(self):
        banner = QWidget()
        banner.setObjectName("StartBanner")
        row = QHBoxLayout(banner)
        row.setContentsMargins(16, 6, 6, 6)
        row.setSpacing(10)
        self.banner_text = QLabel(f"{brand.NAME} works best as your default browser")
        self.banner_text.setObjectName("StartBannerText")
        make = QPushButton("Make Default")
        make.setObjectName("StartBannerButton")
        make.setCursor(Qt.CursorShape.PointingHandCursor)
        make.clicked.connect(self._make_default)
        close = QToolButton()
        close.setObjectName("StartBannerClose")
        close.setText("✕")
        close.setToolTip("Don't ask again (Settings → General can still make it the default)")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self._dismiss_banner)
        row.addWidget(self.banner_text)
        row.addWidget(make)
        row.addWidget(close)
        banner.hide()
        return banner

    def _banner_wanted(self) -> bool:
        if self.browser.store.settings.get(BANNER_DISMISSED) or storage.throwaway():
            return False  # (closed for good; nor in tests, nor --fresh)
        from . import macos
        if sys.platform != "darwin" or not macos.is_built_app():
            return False  # (macOS only lets an installed app be the default)
        return not macos.is_ours(macos.default_browser())

    def _make_default(self):
        self.browser.set_as_default_browser()
        self.banner.hide()  # (macOS asks to confirm; the next time this shows, it looks again)

    def _dismiss_banner(self):
        self.browser.store.settings[BANNER_DISMISSED] = True
        self.browser.store.schedule_save()
        self.banner.hide()

    def refresh(self):
        """Fill it in again (it's shown: what you visit and close changes)."""
        self.visited = self.tiles = self.closed = None
        while self.body.count():
            item = self.body.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
            elif item.layout() is not None:
                QWidget().setLayout(item.layout())
        if not shown_in(self.browser.store.active_space):
            self.banner.hide()
            return  # (off: nothing, like Arc)
        self.banner.setVisible(self._banner_wanted())
        theme, space = self.browser.theme, self.browser.store.active_space
        text = theme.text
        faint = QColor(text)
        faint.setAlphaF(as_ink(faint, 0.55))
        self.setStyleSheet(f"""
            #StartTitle {{ color: {text.name()}; font-size: 26px; font-weight: 600; }}
            #StartHeading {{ color: {faint.name(QColor.NameFormat.HexArgb)}; font-size: 11px; font-weight: 600;
                            letter-spacing: 0.6px; margin-top: 10px; }}
            #StartHint {{ color: {faint.name(QColor.NameFormat.HexArgb)}; font-size: 13px; padding: 6px 4px; }}
            #StartSearch {{ background: rgba({text.red()}, {text.green()}, {text.blue()}, 0.09); border: none;
                           border-radius: 12px; padding: 12px 16px; text-align: left; font-size: 14px;
                           color: {faint.name(QColor.NameFormat.HexArgb)}; }}
            #StartSearchText {{ color: {faint.name(QColor.NameFormat.HexArgb)}; font-size: 14px; background: transparent; }}
            #StartSearch:hover {{ background: rgba({text.red()}, {text.green()}, {text.blue()}, 0.14); }}
            #StartTile {{ background: transparent; border: none; border-radius: 12px; padding: 8px 2px;
                         color: {text.name()}; font-size: 12px; }}
            #StartTile:hover {{ background: rgba({text.red()}, {text.green()}, {text.blue()}, 0.10); }}
            #StartClosed {{ background: transparent; border: none; border-radius: 8px; padding: 6px 8px;
                           text-align: left; color: {text.name()}; font-size: 13px; }}
            #StartClosed:hover {{ background: rgba({text.red()}, {text.green()}, {text.blue()}, 0.10); }}
            #StartSaid {{ color: {text.name()}; font-size: 14px; padding: 2px 8px 6px 8px; }}
            #StartLink {{ background: rgba({text.red()}, {text.green()}, {text.blue()}, 0.10); border: none;
                         border-radius: 8px; padding: 4px 10px; color: {text.name()}; font-size: 12px; font-weight: 600; }}
            #StartLink:hover {{ background: rgba({text.red()}, {text.green()}, {text.blue()}, 0.18); }}
            #StartBanner {{ background: rgba({text.red()}, {text.green()}, {text.blue()}, 0.07); border-radius: 12px; }}
            #StartBannerText {{ color: {faint.name(QColor.NameFormat.HexArgb)}; font-size: 13px; background: transparent; }}
            #StartOfferTitle {{ color: {text.name()}; font-size: 13px; font-weight: 600; background: transparent; }}
            #StartBannerButton {{ background: rgba({text.red()}, {text.green()}, {text.blue()}, 0.14); border: none;
                                 border-radius: 8px; padding: 6px 12px; color: {text.name()}; font-size: 13px;
                                 font-weight: 600; }}
            #StartBannerButton:hover {{ background: rgba({text.red()}, {text.green()}, {text.blue()}, 0.22); }}
            #StartBannerClose {{ background: transparent; border: none; border-radius: 8px; padding: 4px 8px;
                                color: {faint.name(QColor.NameFormat.HexArgb)}; }}
            #StartBannerClose:hover {{ background: rgba({text.red()}, {text.green()}, {text.blue()}, 0.10); }}
        """)
        hidden = hidden_parts(self.browser.store)
        title = ElidedButton(space.name, "  ")
        title.setObjectName("StartTitle")
        title.setFlat(True)
        title.setIcon(space_icon(space, text, 64))
        title.setIconSize(QSize(28, 28))
        title.setStyleSheet("text-align: left; background: transparent; border: none;")
        title.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.body.addWidget(title)
        title.setVisible("title" not in hidden)
        search = QPushButton()
        search.setObjectName("StartSearch")
        search.setAccessibleName("Search or enter an address")
        search.setCursor(Qt.CursorShape.PointingHandCursor)
        search.setMinimumHeight(44)
        search.clicked.connect(lambda: self.browser.open_command_bar("new"))
        inside = QHBoxLayout(search)
        inside.setContentsMargins(16, 0, 16, 0)
        for words, align in (("Search or enter an address", Qt.AlignmentFlag.AlignLeft),
                             ("⌘T", Qt.AlignmentFlag.AlignRight)):
            label = QLabel(for_here(words))  # (Ctrl+T on Windows)
            label.setObjectName("StartSearchText")
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            inside.addWidget(label, 1 if align == Qt.AlignmentFlag.AlignLeft else 0, align)
        self.body.addWidget(search)
        search.setVisible("search" not in hidden)
        for part, widget in self.browser.gather("start_page_parts", space):
            if part in hidden:
                widget.deleteLater()
            else:
                self.body.addWidget(widget)
                widget.show()  # (now: shown by the layout a moment later, it had no height yet in fit())
        sites = most_visited(self.browser.store.history, without=sites_not_shown(self.browser.store)) if "visited" not in hidden else []
        if sites:
            self.visited = self._heading("MOST VISITED")
            self.body.addWidget(self.visited)
            self.tiles = SiteTiles(self, sites)
            self.body.addWidget(self.tiles)
        closed = getattr(self.browser, "_closed", []) if "closed" not in hidden else []
        if closed:
            heading = self._heading("RECENTLY CLOSED")
            self.body.addWidget(heading)
            rows = QWidget()  # (closer together than the parts are)
            column = QVBoxLayout(rows)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(2)
            self.closed = [heading, rows, []]
            for index in range(len(closed) - 1, max(len(closed) - 1 - RECENTLY_CLOSED, -1), -1):
                data = closed[index][0]
                url = data.get("url", "")
                row = ElidedButton(data.get("title") or display_host(url) or "Untitled", "  ")
                row.setObjectName("StartClosed")
                row.setIcon(storage.favicon(url) or QIcon(letter_icon(display_host(url) or "?", theme.accent, 32)))
                row.setIconSize(QSize(16, 16))
                row.setToolTip(url)
                row.setCursor(Qt.CursorShape.PointingHandCursor)
                # (by which one it is, not where it was: a tab closed since moved them all along one, and the row
                # beside it was what came back)
                row.clicked.connect(lambda _=False, entry=closed[index]: entry in self.browser._closed and
                                    self.browser.reopen_closed_tab(self.browser._closed.index(entry)))
                column.addWidget(row)
                self.closed[2].append(row)
            self.body.addWidget(rows)
        if not sites and not closed and "visited" not in hidden:
            hint = QLabel("The sites you visit most will be here.")
            hint.setObjectName("StartHint")
            self.body.addWidget(hint)
        self.fit()

    def fit(self):
        """In a short window, less of it, rather than all of it on top of itself: fewer of the tabs you closed, fewer
        rows of sites, then neither."""
        room = self.height() - self.layout().contentsMargins().top() * 2
        if self.banner.isVisibleTo(self):
            room -= self.banner.sizeHint().height()
        if self.tiles is not None:  # (just made, they've no width yet: how many rows they take depends on it)
            self.layout().activate()
            self.tiles.resize(self.column.width(), self.tiles.height())
        heading, rows, closed = self.closed or (None, None, [])
        steps = [lambda row=row: row.hide() for row in reversed(closed[FEWEST_CLOSED:])]
        if self.tiles is not None:
            self.tiles.set_rows(MOST_VISITED)
            steps += [lambda most=most: self.tiles.set_rows(most) for most in range(self.tiles.rows - 1, 0, -1)]
        if closed:
            steps.append(lambda: (heading.hide(), rows.hide()))
        if self.tiles is not None:
            steps.append(lambda: (self.visited.hide(), self.tiles.hide()))
        for widget in (heading, rows, *closed, self.visited, self.tiles):
            if widget is not None:
                widget.show()

        def fits():
            self.body.invalidate()
            width = self.column.width()
            return room >= (self.body.totalHeightForWidth(width) if self.body.hasHeightForWidth() else
                            self.body.totalSizeHint().height())
        for step in steps:
            if fits():
                break
            step()
        for row in closed if rows is not None and not rows.isHidden() else []:
            if row.isHidden():  # (a row of sites less may have left room for them)
                row.show()
                if not fits():
                    row.hide()
                    break
        # (laid out now, not a moment later: for a frame the tabs you closed were drawn over the sites)
        self.body.activate()
        self.layout().invalidate()
        self.layout().activate()

    def hide_site(self, site):
        store = self.browser.store
        store.settings[NOT_SHOWN] = [*sites_not_shown(store), site["host"]][-200:]
        store.schedule_save()
        self.refresh()
        self.browser.toast(f"{site['title']} won't be in Most Visited", lambda: self.show_site(site["host"]), "Undo")

    def show_site(self, host=None):
        """One you'd taken off Most Visited can be there again (every one, if it isn't said which)."""
        store = self.browser.store
        store.settings[NOT_SHOWN] = [h for h in sites_not_shown(store) if host is not None and h != host]
        store.schedule_save()
        self.refresh()

    def contextMenuEvent(self, event):
        shown = shown_in(self.browser.store.active_space)
        menu = self.browser._menu(self)
        menu.addAction("Show Just the Background" if shown else "Show Search and Your Sites") \
            .triggered.connect(lambda: self.set_shown(not shown))
        if shown:
            menu.addSeparator()
            hidden = hidden_parts(self.browser.store)
            for part, label in PARTS:
                act = menu.addAction(label)
                act.setCheckable(True)
                act.setChecked(part not in hidden)
                act.toggled.connect(lambda on, p=part: self.set_part(p, on))
            if left := len(sites_not_shown(self.browser.store)):
                menu.addSeparator()
                menu.addAction("Show the Site You Removed" if left == 1 else f"Show the {left} Sites You Removed",
                               lambda: self.show_site())
        menu.exec(event.globalPos())

    def set_part(self, part: str, on: bool):
        """Show one part of it, or not, in every Space."""
        store = self.browser.store
        hidden = hidden_parts(store) - {part} | (set() if on else {part})
        store.settings[HIDDEN] = [p for p, _ in PARTS if p in hidden]
        store.schedule_save()
        self.refresh()

    def bring_back(self, part: str):
        """You asked for this part: it's shown, here, whatever was turned off."""
        space = self.browser.store.active_space
        if not shown_in(space):
            space.start_view = None
        if part in hidden_parts(self.browser.store):
            self.set_part(part, True)

    def set_shown(self, on: bool, space=None):
        """Show it, or not, in `space` (the one you're in, if not given)."""
        store = self.browser.store
        space = space or store.active_space
        space.start_view = on
        store.schedule_save()
        if space is store.active_space:
            self.refresh()
        if not on:
            self.browser.toast(f"Just the background in {space.name} now · right-click it, or edit the Space, "
                               "to bring it back")

    def set_everywhere(self, on: bool):
        """Every Space at once (Settings)."""
        for space in self.browser.store.spaces:
            space.start_view = None if on else False
        self.browser.store.schedule_save()
        self.refresh()

    def _heading(self, text):
        label = QLabel(text)
        label.setObjectName("StartHeading")
        return label

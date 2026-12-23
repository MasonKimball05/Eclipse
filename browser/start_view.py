# The start view: what the page area shows with no tab open. Arc shows nothing there, and this keeps its
# feel (the Space's own background, nothing boxed in), with a little to start from: the Space's name, a
# search pill that opens ⌘T, the sites you visit most, and the tabs you closed last.
#
# It's on, and each Space can turn it off for itself: right-clicking it → Show Just the Background, for the plain
# emptiness (and, off, right-clicking the background brings it back), or the switch in the Space editor (right-click a
# Space) and in New Space. Settings → Tabs has a switch that sets them all at once. (There was a default of its own there
# for Spaces that hadn't chosen: off, no Space had one, and nothing on the page or in the Space editor said why.)

import sys

from PyQt6.QtCore import QMargins, QPoint, QSize, Qt
from PyQt6.QtGui import QColor, QIcon
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget

from . import brand, storage
from .floating_sidebar import MARGIN as OUT_MARGIN
from .shortcuts import for_here
from .icons import space_icon
from .models import display_host, frecency
from .theme import letter_icon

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


EDGES = 40  # (the room around it)
MOST_VISITED = 8
BANNER_DISMISSED = "default_banner_dismissed"
RECENTLY_CLOSED = 5


def most_visited(history: list[dict], limit=MOST_VISITED) -> list[dict]:
    """The sites you visit most (by ⌘T's measure: visits, weighted to recent ones), one per site:
    [{"url", "title", "host"}], the site's home page if you've been there, else the page you visit most."""
    sites = {}
    for entry in history:
        host = display_host(entry.get("url", ""))
        if not host or not entry["url"].startswith(("https://", "http://")):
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
             "title": _site_name((site["home"] or site["best"]).get("title", ""), host)} for host, site in ranked]


def _site_name(title: str, host: str) -> str:
    """A tile's label: the site's name from its page title (usually the last part: "Gmail" from "Inbox (3) - Gmail",
    "Wikipedia" from "Eclipse - Wikipedia"), or from its address when the title doesn't give one ("Python" for
    docs.python.org)."""
    from_host = host.split(".")[-2].capitalize() if host.count(".") else host
    for separator in (" · ", " | ", " - ", " — ", " – "):
        if separator in title:
            title = title.split(separator)[-1]
    title = title.strip()
    if not title or len(title) > 18 or any(c.isdigit() for c in title) or "(" in title:
        return from_host  # (a count, a version, a long headline: the site's own name reads better)
    return title


class StartView(QWidget):
    def __init__(self, browser):
        super().__init__()
        self.browser = browser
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
        if out is not None and out.kept and out.active:
            root = self.browser.centralWidget()
            at, wide = self.mapTo(root, QPoint(0, 0)).x(), out.sidebar.width() + OUT_MARGIN
            if self.browser.sidebar_on_right:
                sides[1] += max(at + self.width() - (root.width() - wide), 0)
            else:
                sides[0] += max(wide - at, 0)
        if self.layout().contentsMargins() != (wanted := QMargins(sides[0], EDGES, sides[1], EDGES)):
            self.layout().setContentsMargins(wanted)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.make_room()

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
        faint.setAlphaF(0.55)
        self.setStyleSheet(f"""
            #StartTitle {{ color: {text.name()}; font-size: 26px; font-weight: 600; }}
            #StartHeading {{ color: {faint.name(QColor.NameFormat.HexArgb)}; font-size: 11px; font-weight: 600;
                            letter-spacing: 0.6px; margin-top: 10px; }}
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
        title = QPushButton(f"  {space.name}")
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
        sites = most_visited(self.browser.store.history) if "visited" not in hidden else []
        if sites:
            self.body.addWidget(self._heading("MOST VISITED"))
            grid = QGridLayout()
            grid.setSpacing(6)
            for i, site in enumerate(sites):
                tile = QToolButton()
                tile.setObjectName("StartTile")
                tile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
                tile.setIcon(storage.favicon(site["url"]) or letter_icon(site["title"], theme.accent, 64))
                tile.setIconSize(QSize(32, 32))
                tile.setText(site["title"])
                tile.setToolTip(site["url"])
                tile.setFixedSize(QSize(128, 82))
                tile.setCursor(Qt.CursorShape.PointingHandCursor)
                tile.clicked.connect(lambda _=False, url=site["url"]: self.browser.open_url(url))
                grid.addWidget(tile, i // 4, i % 4)
            self.body.addLayout(grid)
        closed = getattr(self.browser, "_closed", []) if "closed" not in hidden else []
        if closed:
            self.body.addWidget(self._heading("RECENTLY CLOSED"))
            for index in range(len(closed) - 1, max(len(closed) - 1 - RECENTLY_CLOSED, -1), -1):
                data = closed[index][0]
                url = data.get("url", "")
                row = QPushButton("  " + (data.get("title") or display_host(url) or "Untitled"))
                row.setObjectName("StartClosed")
                row.setIcon(storage.favicon(url) or QIcon(letter_icon(display_host(url) or "?", theme.accent, 32)))
                row.setIconSize(QSize(16, 16))
                row.setToolTip(url)
                row.setCursor(Qt.CursorShape.PointingHandCursor)
                # (by which one it is, not where it was: a tab closed since moved them all along one, and the row
                # beside it was what came back)
                row.clicked.connect(lambda _=False, entry=closed[index]: entry in self.browser._closed and
                                    self.browser.reopen_closed_tab(self.browser._closed.index(entry)))
                self.body.addWidget(row)
        if not sites and not closed and "visited" not in hidden:
            hint = QLabel("The sites you visit most will be here.")
            hint.setObjectName("StartHeading")
            self.body.addWidget(hint)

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

# Arc's Command Bar (⌘T / ⌘L): one floating box for URLs, searches, open tabs,
# history, archived tabs and app commands. There is no "new tab page" — a tab
# only exists once you pick something here.

import os
import re
import sys
import time
from dataclasses import dataclass
from typing import Callable

import qtawesome as qta
from PyQt6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                             QPushButton, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

from . import icons, macos, motion, native
from .answers import answer

COPIED_FRESH_SECONDS = 5 * 60


def _path_hint(url: str) -> str:
    """"/r/python/comments/…" after the host, so two links on one site look different."""
    path = QUrl(url).path().rstrip("/")
    return "" if not path else path if len(path) <= 40 else path[:38] + "…"
from .content import answer_browser, fit_answer
from .models import display_host, frecency
from .page_index import read_on
from .shortcuts import for_here
from .storage import remembered
from .storage import favicon
from .sidebar import tab_icon
from .sidebar_common import PILL_PADDING, repolish
from .theme import legible, letter_icon, plain_tip, quiet_scrollbars, right_to_left
from .theme import ink as as_ink

SEARCH_ENGINES = {
    "google": ("Google", "https://www.google.com/search?q={}"),
    "duckduckgo": ("DuckDuckGo", "https://duckduckgo.com/?q={}"),
    "bing": ("Bing", "https://www.bing.com/search?q={}"),
    "brave": ("Brave Search", "https://search.brave.com/search?q={}"),
    "kagi": ("Kagi", "https://kagi.com/search?q={}"),
    "ecosia": ("Ecosia", "https://www.ecosia.org/search?q={}"),
}
# Site search, like Arc: type a site's name or keyword and press Tab to search just that site, or
# start with a keyword ("yt lofi beats"). One-letter keywords only work with Tab, so ordinary
# searches like "x factor" aren't taken over.
SITE_SEARCHES = {
    "youtube": ("YouTube", "https://www.youtube.com/results?search_query={}", ("yt", "youtube")),
    "github": ("GitHub", "https://github.com/search?q={}", ("gh", "github")),
    "wikipedia": ("Wikipedia", "https://en.wikipedia.org/wiki/Special:Search?search={}", ("w", "wiki", "wikipedia")),
    "maps": ("Google Maps", "https://www.google.com/maps/search/{}", ("maps", "gmaps")),
    "images": ("Google Images", "https://www.google.com/search?tbm=isch&q={}", ("img", "images")),
    "amazon": ("Amazon", "https://www.amazon.com/s?k={}", ("az", "amazon")),
    "reddit": ("Reddit", "https://www.reddit.com/search/?q={}", ("r", "reddit")),
    "x": ("X", "https://x.com/search?q={}", ("x", "twitter")),
    "stackoverflow": ("Stack Overflow", "https://stackoverflow.com/search?q={}", ("so", "stackoverflow")),
    "mdn": ("MDN", "https://developer.mozilla.org/en-US/search?q={}", ("mdn",)),
    "pypi": ("PyPI", "https://pypi.org/search/?q={}", ("pypi",)),
    "npm": ("npm", "https://www.npmjs.com/search?q={}", ("npm",)),
    "gmail": ("Gmail", "https://mail.google.com/mail/u/0/#search/{}", ("gmail", "mail")),
    "drive": ("Google Drive", "https://drive.google.com/drive/search?q={}", ("drive",)),
    "spotify": ("Spotify", "https://open.spotify.com/search/{}", ("spotify",)),
    "claude": ("Claude", "https://claude.ai/new?q={}", ("claude",)),
}
# Keywords that also start everyday searches ("so what", "mail order") need Tab, like one-letter ones
_TAB_ONLY = {"so", "mail", "drive", "claude", "images", "maps"}


BUILTIN_SITES = dict(SITE_SEARCHES)
CUSTOM_SETTING = "search_shortcuts"


def use_custom_sites(entries: list[dict]):
    """Add your own search shortcuts (Settings → General) to the built-in ones. Each is
    {"name", "keyword", "url"} with %s where the search terms go."""
    SITE_SEARCHES.clear()
    SITE_SEARCHES.update(BUILTIN_SITES)
    for i, entry in enumerate(entries or []):
        url, keyword = (entry.get("url") or "").strip(), (entry.get("keyword") or "").strip().lower()
        if "%s" not in url or not keyword or not url.startswith(("http://", "https://")):
            continue
        name = (entry.get("name") or "").strip() or keyword
        # Yours win over a built-in that uses the same keyword
        for site, (_n, _u, words) in list(SITE_SEARCHES.items()):
            if keyword in words:
                SITE_SEARCHES[site] = (_n, _u, tuple(w for w in words if w != keyword))
        SITE_SEARCHES[f"custom:{i}"] = (name, url.replace("{", "{{").replace("}", "}}").replace("%s", "{}"), (keyword,))


def site_url(site: str, terms: str) -> str:
    # (every {}: a shortcut of yours with the words in it twice raised on each key typed with one)
    return SITE_SEARCHES[site][1].replace("{}", "\0").format().replace(
        "\0", QUrl.toPercentEncoding(terms.strip()).data().decode())


def site_for_tab(text: str) -> str | None:
    """The site Tab would switch to for what's typed: a keyword, or the start of a site's name."""
    t = text.strip().lower()
    if not t:
        return None
    for site, (name, _url, keywords) in SITE_SEARCHES.items():
        if t in keywords:
            return site
    if len(t) >= 2:
        for site, (name, _url, keywords) in SITE_SEARCHES.items():
            if name.lower().startswith(t):
                return site
    return None


def parse_site_search(query: str) -> tuple[str, str] | None:
    """("youtube", "lofi beats") for "yt lofi beats"; None if it doesn't start with a keyword."""
    keyword, _, terms = query.strip().partition(" ")
    keyword = keyword.lower()
    if not terms.strip() or len(keyword) < 2 or keyword in _TAB_ONLY:
        return None
    for site, (_name, _url, keywords) in SITE_SEARCHES.items():
        if keyword in keywords:
            return site, terms.strip()
    return None


@remembered
def url_key(url: str) -> str:
    """"https://www.github.com/x" → "github.com/x": what you'd type to mean it."""
    return re.sub(r"^[a-z][a-z0-9+.-]*://(www\.)?", "", url, flags=re.IGNORECASE)


def inline_completion(typed: str, candidates) -> tuple[str, str, str] | None:
    """Arc/Chrome-style autocomplete: (text to show, URL to open, title) for what's typed so far.

    candidates: (url, title, score) for history, tabs and favorites. Plain words complete to a site
    ("git" → "github.com", the site you use most that starts with it); once there's a "/", whole
    addresses ("github.com/pyqt" → "github.com/pyqt/pyqt6"). What you typed keeps its case."""
    t = typed.lower()
    if not t or " " in t or t.startswith(("http:", "https:")):
        return None
    if "/" in t:
        best = max((c for c in candidates if url_key(c[0]).lower().startswith(t)), key=lambda c: c[2], default=None)
        if best is None:
            return None
        key = url_key(best[0])
        return typed + key[len(typed):], best[0], best[1]
    sites: dict[str, list] = {}  # host → [total score, best (url, title, score)]
    for url, title, score in candidates:
        host = url_key(url).split("/", 1)[0].lower()
        if not host.startswith(t) or host == t:
            continue
        site = sites.setdefault(host, [0.0, (url, title, score)])
        site[0] += score
        # The site's front page names it best; otherwise its most-used page
        if url_key(url).rstrip("/").lower() == host or score > site[1][2]:
            site[1] = (url, title, score)
    if not sites:
        return None
    host, (_total, (url, title, _score)) = max(sites.items(), key=lambda kv: kv[1][0])
    scheme, _, rest = url.partition("://")
    front = f"{scheme or 'https'}://{rest.split('/', 1)[0]}/"  # the address you actually use (with its "www.")
    return typed + host[len(typed):], front, title if url_key(url).rstrip("/").lower() == host else host


def haystack(title: str, url: str) -> str:
    """What a query's words are looked for in (made once for each page of history: see _rank_history)."""
    return f"{title} {url}".lower()


def matches_query(words: list[str], within: str) -> bool:
    """Every word of the query (in lower case) appears in the title or address ("pyqt docs" finds "Qt for Python ·
    docs")."""
    return all(word in within for word in words)


ROW_HEIGHT = 44
PANEL_RADIUS, LIST_PAD = 20, 8  # (as theme.py's #CommandPanel and #CommandList)
ROW_RADIUS = PANEL_RADIUS - LIST_PAD  # (the rows' corners follow the panel's)
GLYPH, GLYPH_LEFT, TEXT_LEFT = 20, 21, 54  # the box's magnifying glass, and where its text starts (#CommandInput)
MAX_ROWS = 8
MIN_ROWS = 3  # (however short the window)
IN_PLACE_OVER, IN_PLACE_LEAST = 4, 300  # opened over the address: smaller (_place_panel)
BOTTOM_ROOM = 16  # (kept clear below the panel)

# (endings in other alphabets by name: "你好.世界" is far more often a search)
_ENDINGS = ("[a-z]{2,}|xn--[a-z0-9-]+|рф|рус|укр|бел|бг|срб|мкд|қаз|мон|онлайн|сайт|москва|ελ|ευ|հայ|გე|ישראל|امارات|السعودية|مصر|"
            "قطر|المغرب|ایران|भारत|ভারত|இந்தியா|ไทย|한국|닷컴|닷넷|中国|中國|香港|台湾|台灣|新加坡|公司|网络|网址|网站|在线|商城|中文网|みんな|コム")
_DOMAIN = re.compile(rf"^([\w-]+\.)+({_ENDINGS})(:\d+)?([/?#].*)?$", re.IGNORECASE)
# This Mac's own servers, as dev tools name them (app.localhost:5173, myapp.test), an IPv6 address, or a machine's
# bare name with a port (myserver:8080, but not 16:9): http, as they rarely have certificates
_LOCAL = re.compile(r"^(([\w-]+\.)*localhost|127\.0\.0\.1|\[[0-9a-f:.]+\]|([\w-]+\.)+test|[\w-]*[^\W\d_][\w-]*:\d+)(:\d+)?([/?#].*)?$",
                    re.IGNORECASE)
# A router or a machine on your network: 192.168.1.1, 10.0.0.5:8080/admin (http: they rarely have https)
_IPV4 = re.compile(r"^((25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(25[0-5]|2[0-4]\d|1?\d?\d)(:\d+)?([/?#].*)?$")
_LAN = re.compile(r"^[\w-]+(\.[\w-]+)*\.(local|lan|home\.arpa|internal)(:\d+)?([/?#].*)?$", re.IGNORECASE)
# File names that look like addresses ("node.js", "index.html"): they open, but search comes first
_FILE_LIKE = re.compile(r"^[\w-]+\.(js|ts|jsx|tsx|mjs|html?|css|json|ya?ml|toml|txt|pdf|png|jpe?g|gif|svg|csv|xml|"
                        r"py|rb|rs|go|java|kt|swift|cpp|c|h|sh|zsh|lock|log|zip|md)$", re.IGNORECASE)
_SCHEME = re.compile(r"^(https?|file|about|chrome|view-source|data):", re.IGNORECASE)


# A paper's own number (10.1038/s41586-020-2649-2, or doi:10…): doi.org has its page
_DOI = re.compile(r"^(?:doi:\s*)?(10\.\d{4,9}/[^\s\"<>]+)$", re.IGNORECASE)
_WRAPPED = re.compile(r"^[<\"'“(\[](https?://[^\s<>\"”]+)[>\"'”)\]]$", re.IGNORECASE)  # (a link as mail and papers write one)
_NOT_A_NAME = re.compile(r"^(tel|sms|fax|callto|sip):", re.IGNORECASE)  # (a phone number, not a machine and its port)


def to_url(text: str) -> str | None:
    """Return a URL if the text looks like one, otherwise None (meaning: search for it)."""
    text = text.strip()
    if doi := _DOI.match(text):
        return "https://doi.org/" + QUrl.toPercentEncoding(doi.group(1), b"/:;()").data().decode()
    if wrapped := _WRAPPED.match(text):
        text = wrapped.group(1)
    path = os.path.expanduser(text)
    if text and (text.startswith("~") or os.path.isabs(path)) and os.path.exists(path):
        # A file on this computer: opened, not sent to a search engine (its folders and your name with it). Any
        # absolute path, so C:\Users\… and \\server\share on Windows too, not only a Mac's /…
        return QUrl.fromLocalFile(path).toString()
    if not text or " " in text:
        return None
    if _SCHEME.match(text):
        return re.sub(r"^(https?):/{0,3}(?=[^/])", r"\1://", text, flags=re.IGNORECASE)  # (http:/example.com)
    port = re.search(r":(\d+)(?:[/?#]|$)", text)
    if _NOT_A_NAME.match(text) or port and int(port.group(1)) > 65535:
        return None
    if _LOCAL.match(text) or _IPV4.match(text) or _LAN.match(text):
        return "http://" + text
    if _DOMAIN.match(text):
        return "https://" + text
    return None


def looks_like_a_file(text: str) -> bool:
    """"node.js", "config.yaml": more likely something to search for than a site to open."""
    return bool(_FILE_LIKE.match(text.strip()))


def go_to(text: str, engine: str) -> str:
    """Where Return goes, typed where there's no list to pick from (a Little or private window's address)."""
    url = None if looks_like_a_file(text) else to_url(text)
    return url or search_url(text, engine)


# Instant Links (like Arc Max's): ⇧↩ goes straight to the best page for what you typed, not a page of results.
# DuckDuckGo's "\" does it (it sends you on to its top result), whichever search engine you use otherwise.
INSTANT = "https://duckduckgo.com/?q=%5C{}"


def instant_url(text: str) -> str:
    """Where ⇧↩ goes: the address itself if it is one, else the top result for it."""
    return (None if looks_like_a_file(text) else to_url(text)) or INSTANT.format(QUrl.toPercentEncoding(text.strip()).data().decode())


def search_url(text: str, engine: str = "google") -> str:
    template = SEARCH_ENGINES.get(engine, SEARCH_ENGINES["google"])[1]
    return template.format(QUrl.toPercentEncoding(text.strip()).data().decode())


@dataclass
class Result:
    title: str
    subtitle: str
    badge: str
    icon: object
    run: Callable[[], None]
    keep_open: bool = False  # e.g. "Ask Claude": the answer appears inside the bar


SAY_MS = 250  # (the highlighted row, said once the typing or arrowing settles)
GLIDE_MS = 150  # the highlight moving to the next row (shorter, most of it went by in a frame or two: a jump)


def runs(title: str, words: list[str]) -> list[tuple[str, bool]]:
    """`title` in pieces, each with whether it's what you typed (drawn bolder): "Counties of France", ["cou"] →
    [("Cou", True), ("nties of France", False)]. A single letter is in everything, so it marks nothing."""
    words = [w for w in words if len(w) > 1]
    if not words:
        return [(title, False)]
    found = re.split("(" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + ")", title,
                     flags=re.IGNORECASE)
    return [(part, i % 2 == 1) for i, part in enumerate(found) if part]


HINT = 22  # (the Return key at the end of the chosen row: every row keeps its room, so labels don't shift)


def long_ones(result) -> str:
    """The whole of a result that's likely cut short in its row, for its tooltip."""
    return f"{result.title}\n{result.subtitle}".strip() if len(result.title) + len(result.subtitle) > 64 else ""


class ResultDelegate(QStyledItemDelegate):
    def __init__(self, bar):
        super().__init__(bar)
        self.bar = bar

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), ROW_HEIGHT)

    def paint(self, painter: QPainter, option, index):
        result: Result = index.data(Qt.ItemDataRole.UserRole)
        theme = self.bar.browser.theme
        text = theme.panel_text
        rect = QRectF(option.rect).adjusted(0, 1, 0, -1)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        glide = self.bar.highlight_y
        if glide is not None:
            # The highlight on its way from one row to the next: each row paints its own slice of it
            moving = QRectF(rect.left(), glide + 1, rect.width(), rect.height())
            if moving.intersects(QRectF(option.rect)):
                painter.setClipRect(option.rect)
                self._highlight(painter, moving, theme)
                painter.setClipping(False)
        elif option.state & QStyle.StateFlag.State_Selected:
            self._highlight(painter, rect, theme)

        # The icon on a soft tile, the text after it
        tile = QRectF(rect.left() + 8, rect.center().y() - 14, 28, 28)
        self._soft(painter, tile, 8, text, 0.07)
        icon_rect = QRectF(tile.center().x() - 9, tile.center().y() - 9, 18, 18)
        result.icon.paint(painter, icon_rect.toRect())

        left = tile.right() + 12
        right = rect.right() - 10
        if option.state & QStyle.StateFlag.State_Selected:  # what Return does: this
            hint = QColor(text)
            hint.setAlphaF(as_ink(hint, 0.6))
            qta.icon("ph.arrow-elbow-down-left", color=hint).paint(
                painter, QRectF(right - 16, rect.center().y() - 8, 16, 16).toRect())
        right -= HINT
        font = QFont(painter.font())
        font.setPixelSize(11)
        painter.setFont(font)
        badge_w = painter.fontMetrics().horizontalAdvance(result.badge) + 16 if result.badge else 0
        if result.badge:
            dim = QColor(text)
            dim.setAlphaF(as_ink(dim, 0.65))
            pill = QRectF(right - badge_w, rect.center().y() - 10, badge_w, 20)
            if result.badge == "Tab":  # (a key to press, not a label: drawn as one)
                self._soft(painter, pill, 5, text, 0.10)
                edge = QColor(text)
                edge.setAlphaF(0.30)
                painter.setPen(QPen(edge, 1))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(pill.adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)
            else:
                self._soft(painter, pill, 10, text, 0.07)
            painter.setPen(dim)
            painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, result.badge)
            right -= badge_w + 14

        font.setPixelSize(14)
        font.setWeight(QFont.Weight.Medium)  # (SF Pro Medium, like the sidebar and Arc)
        painter.setFont(font)
        fm = painter.fontMetrics()
        title = fm.elidedText(result.title, Qt.TextElideMode.ElideRight, int((right - left) * 0.7))
        painter.setPen(text)
        x = left
        whole = result.title.lower() == " ".join(self.bar.words)  # (a search for what you typed: all of it is)
        # (a right-to-left title is drawn whole: in pieces, they'd come out in the wrong order)
        pieces = [(title, False)] if right_to_left(title) or whole else runs(title, self.bar.words)
        for piece, typed in pieces:
            font.setWeight(QFont.Weight.Bold if typed else QFont.Weight.Medium)
            painter.setFont(font)
            painter.drawText(QRectF(x, rect.top(), max(right - x, 0), rect.height()),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, piece)
            x += painter.fontMetrics().horizontalAdvance(piece)

        if result.subtitle:
            sub_left = x + 10
            font.setPixelSize(12)
            font.setWeight(QFont.Weight.Normal)
            painter.setFont(font)
            dim = QColor(text)
            dim.setAlphaF(as_ink(dim, 0.5))
            painter.setPen(dim)
            sub = painter.fontMetrics().elidedText(result.subtitle, Qt.TextElideMode.ElideRight,
                                                   int(max(right - sub_left, 0)))
            painter.drawText(QRectF(sub_left, rect.top(), right - sub_left, rect.height()),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, sub)
        painter.restore()

    @staticmethod
    def _soft(painter, rect, radius, color, alpha):
        painter.setPen(Qt.PenStyle.NoPen)
        fill = QColor(color)
        fill.setAlphaF(alpha)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, radius, radius)

    def _highlight(self, painter, rect, theme):
        """The chosen row: the Space's color, see-through (so the text on it stays as it is), with a fine edge."""
        self._soft(painter, rect, ROW_RADIUS, theme.accent, 0.30 if theme.dark else 0.16)
        edge = QColor(theme.accent)
        edge.setAlphaF(0.55 if theme.dark else 0.40)
        painter.setPen(QPen(edge, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), ROW_RADIUS - 0.5, ROW_RADIUS - 0.5)


SHADOW_BLUR, SHADOW_DROP, SHADOW_ALPHA = 48, 12, 90  # the panel's shadow: how soft, how far down, how dark
# Blurred small and scaled up, half a pixel a point: it's all soft, so it looks the same (4 in 255 apart at most), and
# blurring it at full size held up every letter that changed how many results there were by 13 to 18 ms
SHADOW_RATIO = 0.5
RANKS_KEPT_S = 600  # (how long history's order by use is good for, when no page has been visited since)


class CommandBar(QWidget):
    """Full-window overlay: a dimmed backdrop with the command panel floating on top."""

    def __init__(self, browser, parent):
        super().__init__(parent)
        self.browser = browser
        self.mode = "new"
        self.request = None
        self.words: list[str] = []  # (what's typed, to mark in the results)
        self._completion = None  # (the address finished for you as you type: _autocomplete)
        self._ranked_from, self._ranked_at = None, 0.0  # (the history _ranked was made from, and when)
        self._ranked, self._from_history, self._haystacks = [], [], []
        self.native = None  # (drawn by SwiftUI, where that's built: command_native.py)
        self.answer_text = ""  # (Claude's, as Markdown, while it's shown)
        self.panel_top = 0
        self._copied_at = 0.0  # when the clipboard last changed (macOS tells us as the app comes forward)
        QApplication.clipboard().dataChanged.connect(lambda: setattr(self, "_copied_at", time.time()))
        self.setObjectName("CommandBackdrop")
        self._intro = 1.0  # 0 → 1 as the bar appears: the backdrop darkens and the panel settles into place
        self.hide()

        self.panel = QFrame(self)
        self.panel.setObjectName("CommandPanel")
        # Its shadow is a picture the backdrop draws behind it, made once for its size: as a graphics effect,
        # anything changing inside the panel (the highlight gliding, a letter typed) drew the whole panel again
        # and blurred its shadow again, about 17 ms a frame, and the glide juddered
        self._shadow = None  # (its size, the picture)

        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.input = QLineEdit()
        self.input.setObjectName("CommandInput")
        self.input.setPlaceholderText("Search or Enter URL…")
        self.input.textChanged.connect(self.update_results)
        self.input.installEventFilter(self)
        self.glyph = QLabel(self.input)  # (a magnifying glass, in the theme's color: _draw_glyph)
        self.glyph.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.glyph.setFixedSize(GLYPH, GLYPH)
        # Tab-to-search: a pill naming the site sits at the start of the box
        self.site = None
        self.site_pill = QLabel(self.input)
        self.site_pill.setObjectName("SitePill")
        self.site_pill.hide()
        self.tab_hint = QLabel(self.input)  # ("Tab to search YouTube", at the end of the box, when Tab would)
        self.tab_hint.setObjectName("TabHint")
        self.tab_hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.tab_hint.hide()
        self.divider = QFrame()
        self.divider.setObjectName("CommandDivider")
        self.divider.setFixedHeight(1)
        self.list = QListWidget()
        self.list.setObjectName("CommandList")
        quiet_scrollbars(self.list)
        self.list.setItemDelegate(ResultDelegate(self))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.itemClicked.connect(self._run_item)
        # VoiceOver says the highlighted row: the keyboard stays in the box above, so it never heard the list
        self._say = QTimer(self, singleShot=True, interval=SAY_MS, timeout=self._say_current)
        self.list.currentRowChanged.connect(lambda _row: (self._say.start(), self._changed()))
        self.highlight_y = None  # where the highlight is while it glides between rows (None: on its row)
        layout.addWidget(self.input)
        layout.addWidget(self.divider)
        layout.addWidget(self.list)
        self.answer = answer_browser(browser, margin=16)
        layout.addWidget(self.answer)
        self.foot = self._make_foot()
        layout.addWidget(self.foot)

    # --- In the address's own place (Dia's) ---------------------------------------------------------------
    # With the top bar on, clicking the address opens the bar right there, over it, its text where the address's was,
    # rather than in the middle of the window. It says only the address till you type (or press ↓).

    in_place = False
    text_left = TEXT_LEFT
    resting = False  # (just opened in place: nothing typed yet, so no results)

    def _make_foot(self) -> QWidget:
        """Its last row, in place: tabs or files to ask about, asking out loud, and Go."""
        foot = QWidget()
        row = QHBoxLayout(foot)
        row.setContentsMargins(10, 2, 10, 10)
        row.setSpacing(6)
        self.add_btn = QPushButton("Add tabs or files")
        self.add_btn.setObjectName("CommandAdd")
        self.add_btn.setToolTip("Ask About This Page, with other tabs or files")
        self.add_btn.clicked.connect(self._add_to_question)
        self.mic_btn = QPushButton()
        self.mic_btn.setObjectName("CommandMic")
        self.mic_btn.setToolTip("Say it (macOS Dictation)")
        self.mic_btn.setAccessibleName("Say it")
        self.mic_btn.clicked.connect(self._dictate)
        self.go_btn = QPushButton("Go  ↩")
        self.go_btn.setObjectName("CommandGo")
        self.go_btn.clicked.connect(self._go)
        for button in (self.add_btn, self.mic_btn, self.go_btn):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # (the keyboard stays in the box)
        row.addWidget(self.add_btn)
        row.addStretch(1)
        row.addWidget(self.mic_btn)
        row.addWidget(self.go_btn)
        foot.hide()
        return foot

    def _address(self) -> QRect | None:
        """Where the address is, in the top bar (None: not there, so the bar opens in the middle)."""
        if not getattr(self.browser, "top_bar_on", False):
            return None
        pill = self.browser.sidebar.url_pill
        if not pill.isVisible() or pill.width() < IN_PLACE_LEAST:
            return None
        return QRect(self.mapFromGlobal(pill.mapToGlobal(QPoint(0, 0))), pill.size())

    def _set_in_place(self, on):
        self.in_place = self.resting = on
        self.foot.setVisible(on)
        repolish(self.input, inplace=on)
        self.text_left = PILL_PADDING + IN_PLACE_OVER if on else TEXT_LEFT
        self.input.setStyleSheet("")
        self.glyph.setVisible(not on)  # (it'd push the text off the address's place)
        if on:
            chat = self.browser.feature("page_chat")
            self.add_btn.setVisible(chat is not None and chat.chat is not None)
            self.mic_btn.setVisible(sys.platform == "darwin")
            color = self.browser.theme.panel_text
            self.add_btn.setIcon(qta.icon("ph.plus", color=color))
            self.mic_btn.setIcon(qta.icon("ph.microphone", color=color))

    def _go(self):
        item = self.list.currentItem()
        if item:
            self._run_item(item)

    def _dictate(self):
        from . import macos
        self.input.setFocus()
        if not macos.start_dictation():
            self.browser.toast("Turn on Dictation in System Settings → Keyboard first")

    def _add_to_question(self):
        """On to Ask About This Page, with what's typed (not the address it opened with), to add them there."""
        chat = self.browser.feature("page_chat").chat
        typed = "" if self.resting else self._typed().strip()
        self.close_bar()
        if not chat.is_open():
            chat.toggle()
        if typed:
            chat.input.setText(typed)
        QTimer.singleShot(250, lambda: chat.is_open() and chat.show_add_menu())  # (once it's in its place)

    # --- Showing / hiding --------------------------------------------------------

    def open(self, mode="new", text=""):
        """mode "new" opens results in a new tab; "current" navigates the current tab."""
        self.mode = mode
        self._completion = None  # (text shown, url, title) while an autocompletion is in the box
        self._prev_typed = ""
        self._quiet = True  # the text we start with (the current address, say) isn't typing
        store = self.browser.store
        self._rank_history()
        # What autocomplete can suggest: history by frecency, plus open tabs and favorites (strongly)
        self._candidates = self._from_history + [(t.home_url or t.url, t.label, 400) for t in store.all_tabs()
                             if (t.home_url or t.url).startswith(("http://", "https://"))]
        self.browser.emit("command_bar_opened")  # (your GitHub repos, say, refreshed for next time)
        self.setGeometry(self.parentWidget().rect())
        self._set_in_place(mode == "current" and self._address() is not None)
        self._set_site(None)
        self.input.setPlaceholderText("Open a page next to this one…" if mode == "split" else "Search or Enter URL…")
        self._draw_glyph()
        natively = self._natively()
        if not natively:
            self._intro = 0.0
            self.show()
            self.raise_()
            motion.animate(self, 0.0, 1.0, self._set_intro, motion.NORMAL, easing=motion.spring())
        self.input.setText(text)
        self.input.selectAll()
        self.input.setFocus()
        self.update_results()
        self._quiet = False
        self._prev_typed = ""  # the starting text is selected, so the first key typed replaces it
        if natively:
            self.native.show()

    def _natively(self) -> bool:
        if not native.available():
            return False
        if self.native is None:
            from .command_native import NativeBar
            self.native = NativeBar(self)
        return self.native.ok

    def isVisible(self) -> bool:
        return super().isVisible() or (self.native is not None and self.native.shown)

    def _changed(self):
        if self.native is not None:
            self.native.changed()

    def completing(self) -> bool:
        """Whether the end of what's in the box is a suggestion, selected, rather than typed."""
        return self._completion is not None and self.input.hasSelectedText() and \
            self.input.selectionStart() + len(self.input.selectedText()) == len(self.input.text())

    def _draw_glyph(self):
        color = QColor(self.browser.theme.accent_text)
        self.glyph.setPixmap(qta.icon("ph.magnifying-glass", color=color).pixmap(QSize(GLYPH, GLYPH),
                                                                              self.devicePixelRatioF()))

    def _rank_history(self):
        """History, most used first, and each entry's words to look through: kept from one opening to the next while
        history's the same list (a visit makes a new one: Store.record_history)."""
        history, now = self.browser.store.history, time.time()
        if self._ranked_from is history and now - self._ranked_at < RANKS_KEPT_S:
            return
        self._ranked_from, self._ranked_at = history, now
        scored = sorted(((frecency(e, now), e) for e in history), key=lambda pair: pair[0], reverse=True)[:2000]
        self._ranked = [e for _, e in scored]
        self._from_history = [(e["url"], e.get("title", ""), score) for score, e in scored]
        self._haystacks = [haystack(e["title"], e["url"]) for e in self._ranked]

    def suggest(self, typed: str, most: int) -> tuple[tuple[str, str, str] | None, list[dict]]:
        """For another address field (a Little window's): what `typed` completes to (inline_completion), and the pages
        of your history it could mean, most used first."""
        self._rank_history()
        words = typed.lower().split()
        found = []
        for entry, within in zip(self._ranked, self._haystacks):
            if len(found) >= most or not words:
                break
            if matches_query(words, within):
                found.append(entry)
        return inline_completion(typed, self._from_history), found

    def close_bar(self):
        self._cancel_answer()
        if self.native is not None and self.native.shown:
            self.native.hide()
        else:
            motion.leave(self)
        self.input.blockSignals(True)  # (emptied, not typed in: it looked up results for nothing, unseen)
        self.input.clear()
        self.input.blockSignals(False)
        if self.browser.current_tab and self.browser.current_tab.view:
            self.browser.current_tab.view.setFocus()

    def resizeEvent(self, event):
        self._place_panel()

    def mousePressEvent(self, event):
        # Clicking the backdrop dismisses, like Arc
        if not self.panel.geometry().contains(event.position().toPoint()):
            self.close_bar()

    def _clear_of_sidebar(self) -> tuple[int, int]:
        """From where to where the panel can go. macOS draws the native sidebar over everything Qt draws, so in a
        smaller window, where the panel reached it, the tabs' names showed through: there it keeps to the page."""
        body = getattr(getattr(self.browser, "sidebar", None), "native", None)
        if body is None or not body.container.isVisible():
            return 0, self.width()
        left = self.mapFromGlobal(body.container.mapToGlobal(QPoint(0, 0))).x()
        right = left + body.container.width()
        start, end = (right + 16, self.width() - 16) if left + right < self.width() else (16, left - 16)
        return (start, end) if end - start >= 300 else (0, self.width())  # (no room at all: over it, then)

    def _place_panel(self):
        start, end = self._clear_of_sidebar()
        width = min(680, self.width() - 80, end - start)
        answering = not self.answer.isHidden()
        top = int(self.height() * 0.17)
        box_h = self.input.sizeHint().height()
        foot_h = self.foot.sizeHint().height() if self.in_place else 0
        address = self._address() if self.in_place else None
        if address is not None:  # (its text on the address's, and clear of a sidebar macOS would draw over it)
            left = address.x() - IN_PLACE_OVER
            left = max(left, start - 12) if start < address.right() - IN_PLACE_LEAST else left
            inset = max(address.x() + PILL_PADDING - left, PILL_PADDING)
            if inset != self.text_left or not self.input.styleSheet():
                self.text_left = inset  # (3: a text box's own margin, and its cursor's)
                self.input.setStyleSheet(f"#CommandInput {{ padding-left: {inset - 3}px; }}")
            width = min(address.right() + 1 + IN_PLACE_OVER, self.width() - 8) - left
            top = max(address.center().y() - box_h // 2, 2)
        # As many rows as fit above the window's bottom edge (a short window: fewer, the rest scrolled to)
        room = (self.height() - top - BOTTOM_ROOM - box_h - foot_h - 2 * LIST_PAD - 1) // ROW_HEIGHT
        rows = 0 if answering or self.resting else min(self.list.count(), MAX_ROWS, max(MIN_ROWS, room))
        list_h = rows * ROW_HEIGHT + 2 * LIST_PAD if rows else 0
        self.list.setFixedHeight(list_h)
        self.list.setVisible(bool(rows))
        self.divider.setVisible(bool(rows) or answering)
        body_h = self.answer.height() if answering else list_h
        height = box_h + (body_h + 1 if body_h else 0) + foot_h
        drop = round((1 - self._intro) * 12)  # arriving, it drifts down the last few points
        if address is None:
            left = min(max((self.width() - width) // 2, start), end - width)  # (centered, where that's clear)
        else:
            drop = 0  # (it's the address itself, opening: it doesn't drift)
        self.panel_top = top
        self.panel.setGeometry(left, top - drop, width, height)
        self.glyph.move(GLYPH_LEFT, (box_h - GLYPH) // 2)
        self._show_tab_hint(width)
        self._changed()
        self.update()  # (its shadow, drawn here, goes where it goes)

    def _show_tab_hint(self, width):
        """At the end of the box, what Tab would do, if what's typed is a site it can search (and there's room)."""
        typed = self._typed().strip()
        site = site_for_tab(typed) if self.site is None and " " not in typed else None
        if site is not None:
            self.tab_hint.setText(f"Tab to search {SITE_SEARCHES[site][0]}")
            self.tab_hint.adjustSize()
            used = self.text_left + self.input.fontMetrics().horizontalAdvance(self.input.text())
            left = width - self.tab_hint.width() - 18
            self.tab_hint.move(left, (self.input.sizeHint().height() - self.tab_hint.height()) // 2)
            if used + 16 > left:
                site = None
        self.tab_hint.setVisible(site is not None)

    def paintEvent(self, event):
        # The dimmed page behind the bar, fading in with it, and the panel's shadow
        dark = self.browser.theme.dark
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, round((60 if dark else 28) * self._intro * (0.5 if self.in_place else 1))))
        if self.panel.isVisible() and self.panel.width() > 0:
            picture = self._shadow_picture()
            panel = self.panel.geometry()
            p.drawPixmap(panel.left() - SHADOW_BLUR, panel.top() - SHADOW_BLUR + SHADOW_DROP, picture)
        p.end()

    def _shadow_picture(self) -> QPixmap:
        """The panel's soft shadow, blurred once for its size (and kept until that changes)."""
        size = self.panel.size()
        if self._shadow is not None and self._shadow[0] == size:
            return self._shadow[1]
        from PyQt6.QtWidgets import QGraphicsBlurEffect, QGraphicsPathItem, QGraphicsScene
        ratio = SHADOW_RATIO
        picture = QPixmap(QSize(size.width() + 2 * SHADOW_BLUR, size.height() + 2 * SHADOW_BLUR) * ratio)
        picture.setDevicePixelRatio(ratio)
        picture.fill(Qt.GlobalColor.transparent)
        scene = QGraphicsScene(0, 0, picture.width() / ratio, picture.height() / ratio)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(SHADOW_BLUR, SHADOW_BLUR, size.width(), size.height()),
                             PANEL_RADIUS, PANEL_RADIUS)
        item = QGraphicsPathItem(shape)
        item.setPen(QPen(Qt.PenStyle.NoPen))
        item.setBrush(QColor(0, 0, 0, SHADOW_ALPHA))
        blur = QGraphicsBlurEffect()
        blur.setBlurRadius(SHADOW_BLUR * ratio / 2)  # (counted in the small picture's pixels)
        blur.setBlurHints(QGraphicsBlurEffect.BlurHint.QualityHint)
        item.setGraphicsEffect(blur)
        scene.addItem(item)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scene.render(painter, scene.sceneRect(), scene.sceneRect())  # (in points, whatever the picture's pixels)
        painter.end()
        # Full size from here, so each frame of the bar arriving only copies it
        whole = picture.scaled(QSize(size.width() + 2 * SHADOW_BLUR, size.height() + 2 * SHADOW_BLUR)
                               * self.devicePixelRatioF(), transformMode=Qt.TransformationMode.SmoothTransformation)
        whole.setDevicePixelRatio(self.devicePixelRatioF())
        self._shadow = (QSize(size), whole)
        return whole

    def _set_intro(self, value):
        self._intro = value
        self._place_panel()
        self.update()

    # --- Keyboard ----------------------------------------------------------------------

    def eventFilter(self, obj, event):
        if obj is self.input and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            completing = self.completing()
            if key in (Qt.Key.Key_Right, Qt.Key.Key_End) and completing:
                self.input.deselect()  # take the completion
                self.input.setCursorPosition(len(self.input.text()))
                self._completion = None
                self._prev_typed = self.input.text()  # so deleting from here doesn't complete it again
                return True
            if key == Qt.Key.Key_Escape and completing:
                typed = self.input.text()[:self.input.selectionStart()]
                self._completion = None
                self.input.blockSignals(True)  # drop the suggestion; a second Esc closes the bar
                self.input.setText(typed)
                self.input.blockSignals(False)
                self._prev_typed = typed
                self.update_results()
                return True
            if key == Qt.Key.Key_Escape:
                if self.site is not None:
                    self._set_site(None)
                else:
                    self.close_bar()
                return True
            # (what was typed, not the autocompleted address: "you" + "tube.com" is still YouTube's Tab)
            if key == Qt.Key.Key_Tab and self.site is None and site_for_tab(self._typed()):
                self._set_site(site_for_tab(self._typed()))
                return True
            if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                # Otherwise it takes the completion, as in Chrome, or does nothing: let through, Tab moved the focus
                # out of the bar, and Return and Esc did nothing after
                if key == Qt.Key.Key_Tab and completing:
                    self.input.deselect()
                return True
            if key == Qt.Key.Key_Backspace and self.site is not None and not self.input.text():
                self._set_site(None)
                return True
            if not self.answer.isHidden() and key in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_Return, Qt.Key.Key_Enter):
                # The results are hidden behind an answer: the keys aren't for a row you can't see (Return ran Ask
                # Claude again, a second paid request; ↓ then Return ran whatever was under it)
                return True
            if self.resting and key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                self.resting = False  # (in the address's place: the results, now you've asked)
                self._place_panel()
                return True
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                step = 1 if key == Qt.Key.Key_Down else -1
                if self.list.count():
                    self._glide_to((self.list.currentRow() + step) % self.list.count())
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                # ⌘↩: Browse for Me with whatever is typed (not the address it's autocompleted to)
                query = self._typed().strip()
                claude = self.browser.feature("claude")
                if query and claude is not None and claude.available():
                    self.close_bar()
                    claude.browse_for_me(query)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and event.modifiers() & Qt.KeyboardModifier.ShiftModifier \
                    and self.site is None and self._typed().strip():
                # ⇧↩: Instant Links, straight to the best page for it (for what was typed)
                go = self._open(instant_url(self._typed()))
                self.close_bar()
                go()
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                item = self.list.currentItem()
                if item:
                    self._run_item(item)
                return True
        return super().eventFilter(obj, event)

    def _set_site(self, site):
        self.site = site
        if site is None:
            self.site_pill.hide()
            self.input.setTextMargins(0, 0, 0, 0)
            self.input.setPlaceholderText("Search or Enter URL…")
        else:
            name = SITE_SEARCHES[site][0]
            self.site_pill.setText(name)
            self.site_pill.adjustSize()
            self.site_pill.move(self.text_left - 4, (self.input.height() - self.site_pill.height()) // 2)
            self.site_pill.show()
            self.input.setTextMargins(self.site_pill.width() + 8, 0, 0, 0)
            self.input.clear()
            self.input.setPlaceholderText(f"Search {name}…")
        self.update_results()

    def _glide_to(self, row):
        """Arrow keys: the highlight slides to the next row instead of jumping (wrapping round from
        the last to the first, it just jumps)."""
        if self.native is not None and self.native.shown:
            self.list.setCurrentRow(row)  # (SwiftUI glides its own)
            return
        old = self.list.currentItem()
        start = self.highlight_y if self.highlight_y is not None else (
            self.list.visualItemRect(old).top() if old is not None else None)
        was = self.list.visualItemRect(old).top() if old is not None else None
        target = self.list.item(row)
        if start is not None and target is not None and \
                abs(self.list.visualItemRect(target).top() - start) <= ROW_HEIGHT * 1.5:
            # Held where it is first: chosen with nothing gliding, the new row was drawn highlighted straight away,
            # a frame before the glide began, and the highlight flashed there and back on every arrow press
            self.highlight_y = start
        self.list.setCurrentRow(row)
        end = self.list.visualItemRect(self.list.currentItem()).top()
        if start is not None and was is not None:  # (the list scrolled to show the row: where it starts moved too)
            start += self.list.visualItemRect(old).top() - was
            if self.highlight_y is not None:
                self.highlight_y = start
        if start is None or abs(end - start) > ROW_HEIGHT * 1.5:
            self._settle_highlight()
            return

        def step(y):
            self.highlight_y = y
            self.list.viewport().update()

        def go():
            if self.list.currentItem() is target:  # (not overtaken by another press meanwhile)
                motion.animate(self.list, self.highlight_y if self.highlight_y is not None else start, end, step,
                               GLIDE_MS, self._settle_highlight)
        animation = getattr(self.list, "_pb_animation", None)
        if animation is not None:
            animation.stop()  # (it's held where it got to, and carries on from there)
        # The clock starts once this pass is over and the frame drawn: started at once, the time choosing the row
        # took was already spent, and the first frame drawn was a third of the way there, a leap
        QTimer.singleShot(0, go)

    def _settle_highlight(self):
        animation = getattr(self.list, "_pb_animation", None)
        if animation is not None:
            animation.stop()
        self.highlight_y = None
        self.list.viewport().update()

    def _run_item(self, item: QListWidgetItem):
        result: Result = item.data(Qt.ItemDataRole.UserRole)
        if result.keep_open:
            result.run()
            return
        self.close_bar()
        result.run()

    # --- Building results ---------------------------------------------------------------

    def _icon(self, name):
        return icons.icon(name, self.browser.theme.panel_text)

    def _open(self, url):
        if self.mode == "split":
            return lambda: self.browser.open_in_split(url)
        if self.mode == "current" and self.browser.current_tab:
            return lambda: self.browser.navigate_current(url)
        return lambda: self.browser.open_url(url)

    # --- Ask Claude --------------------------------------------------------------------

    def ask(self, question, ai=None, prompt=None, shape=None):
        """Ask, and show the answer as it comes. shape: the answer → what's shown (citations made links, say)."""
        self._cancel_answer()
        claude = self.browser.feature("claude")
        ai = ai or self.browser.assistant() or (claude.claude if claude is not None else None)
        if ai is None:
            return
        self._show_answer("*Thinking…*")
        self.request = ai.ask(prompt or (
            "Answer this question from someone using their web browser. Be direct and concise "
            "(under 200 words unless they ask for more); use Markdown where it helps.\n\n" + question))
        show = (lambda text: self._show_answer(shape(text))) if shape is not None else self._show_answer
        self.request.partial.connect(show)
        self.request.finished.connect(show)
        name = self.browser.assistant_name(ai)
        self.request.failed.connect(lambda msg: self._show_answer(f"**Couldn't ask {name}:** {msg}"))

    def ask_about(self, shown, prompt, ai=None):
        """Open the bar with `shown` in the box and the answer to `prompt` under it (right-clicking a
        selection: explain it, translate it)."""
        self.open("new")
        self._quiet = True
        self.input.blockSignals(True)
        self.input.setText(shown)
        self.input.blockSignals(False)
        self._quiet = False
        self._settle_highlight()  # (new results: the highlight starts on its row)
        self.list.clear()
        self.ask(shown, ai, prompt)

    def _show_answer(self, text):
        self.answer_text = text
        fit_answer(self.answer, self.panel.width(), text, max_height=int(self.height() * 0.6))
        self._place_panel()

    def _cancel_answer(self):
        if self.request is not None:
            self.request.cancel()
            self.request = None
        self.answer_text = ""
        self.answer.hide()

    def _typed(self) -> str:
        """What you've actually typed: the box's text minus an autocompletion selected after it."""
        text = self.input.text()
        if (self._completion is not None and text == self._completion[0] and self.input.hasSelectedText()
                and self.input.selectionStart() + len(self.input.selectedText()) == len(text)):
            return text[:self.input.selectionStart()]
        return text

    def _autocomplete(self, typed) -> Result | None:
        """Fill in the rest of a site you use as you type (only while typing forwards, not deleting)."""
        grew = len(typed) > len(self._prev_typed) and typed.startswith(self._prev_typed)
        self._prev_typed = typed
        self._completion = None
        if self._quiet or not grew or self.site is not None or self.mode == "split" and not typed:
            return None
        found = inline_completion(typed, self._candidates)
        if found is None:
            return None
        text, url, title = found
        self._completion = found
        self.input.blockSignals(True)
        self.input.setText(text)
        self.input.setSelection(len(typed), len(text) - len(typed))
        self.input.blockSignals(False)
        icon = legible(favicon(url), self.browser.theme) or letter_icon(display_host(url), self.browser.theme.accent)
        return Result(url_key(url).rstrip("/"), title if title != url_key(url).rstrip("/") else "", "Open", icon,
                      self._open(url))

    def update_results(self):
        self._cancel_answer()
        if not getattr(self, "_quiet", True):
            self.resting = False
        typed = self._typed()
        completed = self._autocomplete(typed) if self.input.hasFocus() or not self._quiet else None
        query = typed.strip()
        q = query.lower()
        self.words = q.split()
        results: list[Result] = []
        store = self.browser.store
        theme = self.browser.theme

        if self.site is not None:
            name = SITE_SEARCHES[self.site][0]
            if query:
                results.append(Result(query, f"Search {name}", "", self._site_icon(self.site),
                                      self._open(site_url(self.site, query))))
            self._show(results)
            return

        tab_site = site_for_tab(query) if " " not in query else None
        prefixed = parse_site_search(query)
        if prefixed:
            site, terms = prefixed
            results.append(Result(terms, f"Search {SITE_SEARCHES[site][0]}", SITE_SEARCHES[site][0],
                                  self._site_icon(site), self._open(site_url(site, terms))))

        if query:
            url = to_url(query)
            if url:
                results.append(Result(url, "", "Open", self._icon("ph.globe-simple"), self._open(url)))
            engine = self.browser.store.settings.get("search_engine", "google")
            search = Result(query, f"Search {SEARCH_ENGINES.get(engine, SEARCH_ENGINES['google'])[0]}",
                            "Search" if url else "", self._icon("ph.magnifying-glass"),
                            self._open(search_url(query, engine)))
            if url and looks_like_a_file(query):  # (Return searches; the address is a row below)
                results.insert(len(results) - 1, search)
            else:
                results.append(search)
            self.browser.emit("query_rows", self, query, results, url)  # (Ask Claude, Browse for Me…)

        if tab_site:  # a hint that Tab searches this site (after the search, so Return still searches)
            results.insert(min(len(results), 2), Result(f"Search {SITE_SEARCHES[tab_site][0]}", "", "Tab",
                                                        self._site_icon(tab_site), lambda s=tab_site: self._set_site(s),
                                                        keep_open=True))

        # Commands are only offered once the query clearly names one
        if len(q) >= 2:
            # (the one it names first, then those starting with it: Settings came after Site Settings)
            fit = lambda command: (command[0].lower() != q, not command[0].lower().startswith(q))  # noqa: E731
            for name, icon, run in sorted(self.browser.commands(), key=fit):
                if q in name.lower():
                    results.append(Result(name, "", "Command", self._icon(icon), run))

        seen, words = set(), q.split()
        current = self.browser.current_tab
        copied = None if q or self.mode == "current" else self._copied_link()
        if copied:  # Arc's "paste and go": a link you just copied is the first thing offered
            seen.add(copied)
            results.insert(0, Result(display_host(copied) + _path_hint(copied), "Copied link", "Open",
                                     self._icon("ph.clipboard-text"), self._open(copied)))
        for tab in store.all_tabs():
            if tab is current or not tab.url:
                continue
            # (its words in any order, as history's are, or only history's copy of it was offered; and by the page's
            # own title, in a tab you've renamed)
            if matches_query(words, haystack(f"{tab.label} {tab.title}", tab.url)):
                # (beside this one, only a tab of this Space: another's took you there, and split nothing)
                if (not q or self.mode == "split") and tab not in store.visible_tabs():
                    continue
                seen.add(tab.url)
                if self.mode == "split":
                    badge, run = "Split With", (lambda t=tab: self.browser.add_to_split(t))
                else:
                    badge, run = "Switch to Tab", (lambda t=tab: self.browser.activate_tab(t))
                results.append(Result(tab.label, display_host(tab.url), badge, tab_icon(tab, theme), run))
            if len(results) >= MAX_ROWS:
                break

        results += self.browser.gather("command_results", self, query, seen)  # (your GitHub repos, by name…)

        limit = MAX_ROWS + 4
        for entry, within in zip(self._ranked, self._haystacks):  # most-used first, not just most recent
            if len(results) >= limit:
                break
            if entry["url"] not in seen and matches_query(words, within):
                seen.add(entry["url"])
                results.append(self._url_result(entry, ""))
        if completed is not None:  # the autocompleted site goes first, so Return opens it
            results = [completed] + [r for r in results if not (r.badge == "Open" and r.title == completed.title)]

        if len(q) >= 3 and self.site is None and self.mode != "split":
            # Pages whose text matches, even when their title doesn't
            for hit in self.browser.page_index.search(query, limit=3):
                if hit["url"] in seen or len(results) >= limit:
                    continue
                seen.add(hit["url"])
                icon = legible(favicon(hit["url"]), theme) or letter_icon(hit["host"], theme.accent)
                when = read_on(hit.get("visited"))
                results.append(Result(hit["title"] or hit["host"],
                                      " · ".join(p for p in (when, hit["snippet"] or hit["host"]) if p), "Read",
                                      icon, self._open(hit["url"])))

        if len(q) >= 2 and self.site is None and self.mode != "split":
            results += self._downloaded(query, limit - len(results))

        if q:
            for entry in store.archive:
                if len(results) >= limit:
                    break
                if entry["url"] not in seen and matches_query(words, haystack(entry["title"], entry["url"])):
                    seen.add(entry["url"])
                    results.append(self._url_result(entry, "Archived"))

        instant = answer(query) if self.mode != "split" else None
        if instant is not None:  # a sum, a conversion, a time or a color: the answer goes first
            results.insert(0, Result(instant.text, instant.detail, "Copy", self._answer_icon(instant),
                                     lambda a=instant: self._copy_answer(a)))
        self._show(results[:limit])

    def _downloaded(self, query, room) -> list:
        """Files you've downloaded whose name (or site, or page) matches, still where they were: Return opens one,
        or shows it in Finder if it's one that can run things (download_library.py)."""
        history = getattr(self.browser, "download_history", None)
        if history is None or room <= 0:
            return []
        from .download_library import SYMBOLS, when_said
        from .downloads import reveal_in_finder, risky
        found = []
        for entry in history.search(query, limit=12):
            if len(found) >= min(3, room) or not os.path.isfile(entry["path"]):
                continue
            path = entry["path"]
            if risky(entry["name"]):
                badge, run = "Show File", (lambda p=path: reveal_in_finder(p))
            else:
                badge, run = "Open File", (lambda p=path: QDesktopServices.openUrl(QUrl.fromLocalFile(p)))
            when = when_said(entry.get("time", 0))
            when = when.lower() if when in ("Today", "Yesterday") else f"on {when}"
            said = " · ".join(p for p in (f"Downloaded {when}", entry.get("host", "")) if p)
            found.append(Result(entry["name"], said, badge,
                                self._icon(SYMBOLS.get(entry.get("kind"), "ph.download-simple")), run))
        return found

    def _answer_icon(self, instant):
        if instant.kind == "color":  # the color, ringed so it shows on a selected row of the same color
            pm = QPixmap(40, 40)
            pm.setDevicePixelRatio(2)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(255, 255, 255, 200), 1.5))
            p.setBrush(QColor(instant.color))
            p.drawEllipse(QRectF(1.5, 1.5, 17, 17))
            p.end()
            return QIcon(pm)
        return self._icon({"math": "ph.calculator", "unit": "ph.ruler", "time": "ph.clock"}[instant.kind])

    def _copy_answer(self, instant):
        QApplication.clipboard().setText(instant.text)
        self.browser.toast(f"Copied {instant.text}")

    def said_text(self) -> str:
        item = self.list.currentItem()
        if item is None:
            return ""
        extra = item.data(Qt.ItemDataRole.AccessibleDescriptionRole)
        return f"{item.text()}, {extra}" if extra else item.text()

    def _say_current(self):
        if self.isVisible() and (text := self.said_text()):
            macos.announce(text)

    def _show(self, results):
        self._settle_highlight()  # (new results: the highlight starts on its row)
        self.list.clear()
        for result in results:
            result.subtitle, result.badge = for_here(result.subtitle), for_here(result.badge)  # ("⌘↩": Ctrl+Enter)
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, result)
            # (the row is painted by hand: these are what VoiceOver reads for it)
            item.setText(result.title)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, result.title)
            extra = ", ".join(part for part in (result.subtitle, result.badge) if part)
            if extra:
                item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, extra)
            if tip := long_ones(result):
                item.setToolTip(plain_tip(tip))
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
        self._place_panel()

    def _copied_link(self) -> str | None:
        """The link on the clipboard, if it was copied in the last few minutes and isn't open already."""
        if time.time() - self._copied_at > COPIED_FRESH_SECONDS:
            return None
        text = QApplication.clipboard().text().strip()
        if not text or len(text) > 2000 or any(c.isspace() for c in text):
            return None
        if not re.match(r"^(https?://|www\.)", text, re.IGNORECASE) and not re.match(r"^[\w-]+(\.[\w-]+)+/", text):
            return None
        url = to_url(text)
        if not url or not url.startswith(("http://", "https://")):
            return None
        if any(t.url.rstrip("/") == url.rstrip("/") for t in self.browser.store.all_tabs()):
            return None
        return url

    def _site_icon(self, site):
        url = SITE_SEARCHES[site][1]
        theme = self.browser.theme
        return legible(favicon(url), theme) or letter_icon(SITE_SEARCHES[site][0], theme.accent)

    def _url_result(self, entry, badge):
        url = entry["url"]
        icon = legible(favicon(url), self.browser.theme) or letter_icon(display_host(url), self.browser.theme.accent)
        return Result(entry.get("title") or url, display_host(url), badge, icon, self._open(url))

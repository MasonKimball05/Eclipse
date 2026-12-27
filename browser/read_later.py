# Read Later: keep a page for when you have time (⇧⌘E, a tab's or a link's right-click menu, or ⌘T). The article's
# text is kept with it, so it opens without the internet, in Reader's clean column, as a tab of its own
# ("article:<id>"). The list is in the Library, and ⌘T finds what's in it by title.
#
# Kept in the data folder: read_later.json (the list) and "read later"/<id>.json (each article as Reader read it:
# reader.py's EXTRACT, a short list of safe tags, shown with JavaScript off). Its pictures aren't kept, only where
# they are. A page with no article in it is kept as its link. Never from a private window.
#
# The page you're on is read as you see it. A link you haven't opened is read unseen with none of your sign-ins
# (browse.reader_profile), so one behind a sign-in may be kept only as its link.

import re
import time

from PyQt6 import sip
from PyQt6.QtCore import QObject, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtWidgets import QPushButton

from . import storage, webengine
from .features import Feature, LibrarySection
from .highlights import page_key
from .models import display_host, new_id
from .page_menu import menu_item
from .reader import EXTRACT, MIN_TEXT, WORLD, ReaderView

SCHEME = "article:"
FILE = "read_later.json"
FOLDER = "read later"
MAX_HTML = 3_000_000  # (an article's text and tags; a bigger one is kept as its link)
FETCH_MS = 20_000  # (a link read unseen: how long it has)
KEYS = "Ctrl+Shift+E"
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")  # (what new_id() makes: never a path)


def is_article(url: str) -> bool:
    return url.startswith(SCHEME) and bool(_ID.fullmatch(url[len(SCHEME):]))


def saveable(url: str) -> bool:
    return QUrl(url).scheme() in ("http", "https")


def usable(article) -> bool:
    """Whether what EXTRACT found is an article worth keeping the text of."""
    return isinstance(article, dict) and (article.get("text") or 0) >= MIN_TEXT \
        and 0 < len(article.get("html") or "") <= MAX_HTML


class ReadingList:
    """What's kept, newest first: [{"id", "url", "title", "site", "words", "added", "read", "offline"}]."""

    def __init__(self):
        self.path = storage.data_dir() / FILE
        self.folder = storage.data_dir() / FOLDER
        data = storage.read_json(self.path)
        found = data.get("pages", []) if isinstance(data, dict) else []
        self.items: list[dict] = [i for i in found if isinstance(i, dict) and saveable(str(i.get("url", "")))
                                  and _ID.fullmatch(str(i.get("id", "")))]

    def save(self):
        storage.write_json(self.path, {"version": 1, "pages": self.items})

    def _file(self, item_id: str):
        if not _ID.fullmatch(item_id):
            raise ValueError(f"not a saved article: {item_id[:80]}")
        return self.folder / f"{item_id}.json"

    def find(self, url: str) -> dict | None:
        key = page_key(url)
        return next((i for i in self.items if i["url"] == key), None)

    def get(self, item_id: str) -> dict | None:
        return next((i for i in self.items if i["id"] == item_id), None)

    def add(self, url: str, title: str, article=None) -> dict:
        """Kept, at the top. Kept already: to the top again, unread, with its text as it is now (or as it was, if it
        can't be read this time)."""
        old = self.find(url)
        article = article if usable(article) else None
        item = {"id": old["id"] if old else new_id(), "url": page_key(url),
                "title": " ".join(str((article or {}).get("title") or title or (old or {}).get("title")
                                      or display_host(url)).split())[:300],
                "site": str((article or {}).get("site") or (old or {}).get("site") or display_host(url))[:100],
                "words": int((article or old or {}).get("words") or 0), "added": time.time(), "read": False,
                "offline": bool(article) or bool(old and old.get("offline"))}
        if article:
            self.folder.mkdir(exist_ok=True)
            storage.write_json(self._file(item["id"]), article)
        self.items = [item] + [i for i in self.items if i is not old]
        self.save()
        return item

    def article(self, item: dict) -> dict | None:
        found = storage.read_json(self._file(item["id"])) if item.get("offline") else None
        return found if isinstance(found, dict) and found.get("html") else None

    def mark_read(self, item: dict, read=True):
        if item.get("read") != read:
            item["read"] = read
            self.save()

    def remove(self, item: dict):
        self.items = [i for i in self.items if i["id"] != item["id"]]
        self._file(item["id"]).unlink(missing_ok=True)
        self.save()

    def as_kept(self, item: dict):
        """What put_back() needs to have it again as it is now."""
        return dict(item), self.article(item), self.items.index(item)

    def put_back(self, kept):
        item, article, at = kept
        if article is not None:
            self.folder.mkdir(exist_ok=True)
            storage.write_json(self._file(item["id"]), article)
        self.items = [i for i in self.items if i["id"] != item["id"]]
        self.items.insert(at, item)
        self.save()

    def matching(self, query: str) -> list[dict]:
        words = query.lower().split()
        return [i for i in self.items if words and all(w in f"{i['title']} {i['site']}".lower() for w in words)]


def about(item: dict) -> str:
    """"example.com · 6 min read · Read": what an entry says under its title."""
    minutes = f"{max(1, round(item['words'] / 220))} min read" if item.get("offline") and item.get("words") else ""
    return " · ".join(filter(None, [item["site"], minutes or "Link only", "Read" if item.get("read") else ""]))


class ArticleFetch(QObject):
    """A link's article, read off-screen: done(title, article or None)."""
    done = pyqtSignal(str, object)

    def __init__(self, profile, url, parent):
        super().__init__(parent)
        self._size, self._loaded, self._over = -1, False, False
        self.page = webengine.new_page(profile, self)
        self.page.setAudioMuted(True)
        self.page.loadFinished.connect(self._finished_loading)
        self._poll = QTimer(self, interval=1000, timeout=self._look)
        self._poll.start()
        QTimer.singleShot(FETCH_MS, self._give_up)
        self.page.load(QUrl(url))

    def _finished_loading(self, _ok):
        self._loaded = True
        self._look()

    def _look(self):
        if not self._over:
            self.page.runJavaScript(EXTRACT, WORLD, self._got)

    def _got(self, article):
        if self._over:
            return
        size = article.get("text") or 0 if isinstance(article, dict) else 0
        # (there, and no longer growing: a page's ads can go on loading for half a minute after)
        if size >= MIN_TEXT and (self._loaded or size == self._size):
            self._end(article)
        elif self._loaded and size == self._size:
            self._end(None)  # (loaded, and nothing more to come a second later)
        self._size = size

    def _give_up(self):
        self._end(None)

    def _end(self, article):
        if self._over:
            return
        self._over = True
        self._poll.stop()
        title = self.page.title()
        webengine.stop(self.page)
        self.done.emit(title, article)
        self.deleteLater()


class SavedArticle(ReaderView):
    """A kept article in a tab: Reader, reading what was kept instead of the page."""

    def __init__(self, browser, item, article):
        super().__init__(browser, browser.content)
        self.item = item
        self.title = item["title"]
        self.original_url = item["url"]  # (what Copy URL copies)
        self.close_btn.hide()  # (it's the tab: closed as any tab is)
        self.translate_btn.hide()
        original = QPushButton("Open Original")
        original.setObjectName("ReaderButton")
        original.setVisible(bool(item["url"]))
        original.clicked.connect(lambda: browser.open_url(item["url"]))
        self.bar_row.insertWidget(self.bar_row.count() - 1, original)
        self.setFocusProxy(self.view)
        file = self.file_path()
        self.destroyed.connect(lambda: file.unlink(missing_ok=True))
        self.show_article(article, item["url"], browser.profile)

    def _under(self):
        return None  # (it's the tab itself, laid out as any page is: over nothing)

    def open_link(self, url):
        if url.scheme() in ("http", "https"):
            self.browser.open_url(url.toString())

    def close_reader(self):
        pass  # (Esc: there's no page under it to go back to)


class ReadLaterSection(LibrarySection):
    key, icon, symbol, title = "later", "ph.bookmark-simple", "bookmark", "Read Later"

    def __init__(self, feature):
        self.feature = feature

    def entries(self):
        return [{"url": i["url"], "title": i["title"], "ts": i["added"], "subtitle": about(i), "source": i}
                for i in self.feature.list.items]

    def empty(self):
        return "Nothing to read yet. ⇧⌘E keeps the page you're on, with its text, for later."

    def open(self, entry):
        self.feature.open(entry["source"])

    def remove(self, entry):
        self.feature.take_off(entry["source"])


class ReadLaterFeature(Feature):
    name = "read_later"

    def __init__(self, window):
        super().__init__(window)
        self.list = ReadingList()
        self._fetching: set[str] = set()

    # --- Keeping -------------------------------------------------------------------------------------------

    def save_tab(self, tab=None, done=None):
        """The page in a tab, as it is now; one that isn't open (asleep since launch) is read as a link is."""
        tab = tab or self.window.current_tab
        if tab is None or not saveable(tab.url):
            self.window.toast("Only web pages can be kept for later")
            return
        view = tab.view
        if view is None or not hasattr(view, "page") or \
                webengine.is_asleep(view.page()):
            self.save_link(tab.url, tab.title, done)
            return
        url, title = tab.url, tab.title  # (it may go elsewhere before it answers)
        view.page().runJavaScript(EXTRACT, WORLD, lambda article: self._keep(url, title, article, done))

    def save_link(self, url, title="", done=None):
        if not saveable(url) or url in self._fetching:
            return
        from .browse import reader_profile
        self._fetching.add(url)
        self.window.toast("Saving to Read Later…")
        fetch = ArticleFetch(reader_profile(self.window), url, self.window)

        def got(found_title, article):
            self._fetching.discard(url)
            self._keep(url, found_title or title, article, done)
        fetch.done.connect(got)

    def _keep(self, url, title, article, done=None):
        old = self.list.find(url)
        before = self.list.as_kept(old) if old is not None else None
        item = self.list.add(url, title, article)
        # (kept already: undone, it's as it was. It went altogether, the text kept the first time with it)
        self.window.toast("Saved to Read Later" if item["offline"] else
                          "Saved to Read Later (the link only: no article was found on the page)",
                          lambda: self.remove(item) if before is None else self.list.put_back(before))
        if done is not None:
            done(item)

    def remove(self, item):
        for tab in [t for t in self.window.store.all_tabs() if t.url == SCHEME + item["id"]]:
            self.window.delete_tab(tab)
        self.list.remove(item)

    def take_off(self, item):
        """Taken off the list by you: with an Undo, as its text is gone from here too."""
        if item not in self.list.items:
            return
        kept = self.list.as_kept(item)
        self.remove(item)

        def undo():
            self.list.put_back(kept)
            library = getattr(self.window, "_library", None)
            if library is not None and not sip.isdeleted(library):
                library.refresh()
        self.window.toast("Removed from Read Later", undo)

    def toggle(self, tab):
        item = self.list.find(tab.url)
        if item is not None:
            self.take_off(item)
        else:
            self.save_tab(tab)

    # --- Reading -------------------------------------------------------------------------------------------

    def open(self, item):
        """Its text as it was kept (in the tab it's open in already, if it is), or its page."""
        window = self.window
        self.list.mark_read(item)
        if self.list.article(item) is None:
            window.open_url(item["url"])
            return
        url = SCHEME + item["id"]
        existing = next((t for t in window.store.all_tabs() if t.url == url), None)
        if existing is not None:
            window.activate_tab(existing)
        else:
            window.open_url(url)

    def view_for(self, tab):
        if not is_article(tab.url):
            return None
        item = self.list.get(tab.url[len(SCHEME):])
        article = self.list.article(item) if item else None
        if article is None:  # (taken off the list, and the tab brought back since)
            item = item or {"id": "", "url": "", "title": tab.title or "Read Later", "site": "Read Later"}
            article = {"title": item["title"], "site": "Read Later", "html": "<p>This article is no longer kept.</p>"}
        view = SavedArticle(self.window, item, article)
        self.window.emit("reader_made", view)
        return view

    # --- Where it's offered --------------------------------------------------------------------------------

    def library_sections(self):
        return [ReadLaterSection(self)]

    def tab_menu(self, menu, tab, kind):
        if saveable(tab.url):
            kept = self.list.find(tab.url) is not None
            self.window._act(menu, "ph.bookmark-simple", "Remove from Read Later" if kept else "Read Later",
                             lambda: self.toggle(tab))

    def page_menu(self, menu, request, view, tab):
        if view.page().profile().isOffTheRecord():
            return
        link = request.linkUrl()
        if link.isValid() and link.scheme() in ("http", "https"):
            address, text = bytes(link.toEncoded()).decode(), request.linkText()
            menu_item(menu.addAction("Read Link Later", lambda: self.save_link(address, text)), "link more", "ph.bookmark-simple")

    def commands(self):
        return [("Read Later: Save This Page", "ph.bookmark-simple", self.save_tab),
                ("Show Read Later", "ph.bookmarks-simple", lambda: self.window.open_library("later"))]

    def menus(self, add, menus, bar):
        add(menus["File"], "Read Later", KEYS, self.save_tab)
        add(menus["History"], "Show Read Later", "", lambda: self.window.open_library("later"))

    def command_results(self, bar, query, seen):
        from .command_bar import Result
        if getattr(bar, "mode", "") == "split" or len(query.strip()) < 2:
            return []
        found = []
        for item in self.list.matching(query)[:3]:
            key = SCHEME + item["id"]
            if key not in seen:
                seen.add(key)
                found.append(Result(item["title"], about(item), "Read Later", bar._icon("ph.bookmark-simple"),
                                    lambda item=item: self.open(item)))
        return found


FEATURE = ReadLaterFeature

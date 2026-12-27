# Arc's Live Folders: a pinned folder that fills itself, and keeps itself up to date.
#
#   Feed     any RSS or Atom feed (or a site's address: its feed is found for you). A GitHub repo's
#            address follows its releases (its tags or a branch's commits from those pages), a
#            person's or organization's their public activity: GitHub has feeds for these it doesn't link to
#   GitHub   pull requests waiting for your review, your open pull requests, or issues assigned
#            to you, read with the GitHub CLI (`gh`), so it uses the account you're signed in to
#   JSON     any JSON API (your own apps): where the list is, and which fields are the title and link.
#            Signed in with the browser's own logins, or with a token kept in the Keychain
#   Page     the links on a page that match a CSS selector, read with the browser's logins, for
#            sites without a feed or an API (a dashboard's "recent" list, say)
#   Calendar the upcoming events in an .ics calendar feed (deadlines, chapter events)
#   Repos    your local git repos with uncommitted or unpushed work, like Repo Radar
#
# Folders refresh when created, every half hour, and from their right-click menu. Items that
# appeared since the last look get a dot until opened. Tabs you already have open stay open.
#
# Two kinds reach further than the web, so they only do it as set up on this computer: a Repos folder runs git
# in its folder (and a repo's own settings can make git run any program), and a JSON folder with a token sends
# it from the Keychain. A folder that arrives through Sync (or changes there) doesn't, until you say so from its
# menu: another device's file could otherwise point git at a folder someone planted, or send your token to
# their site. What this computer allowed is kept in live_folders_here.json, outside the synced and backed-up data.

import calendar
import datetime
import html
import json
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ElementTree
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from html.parser import HTMLParser
from urllib.parse import urljoin

from PyQt6 import sip
from PyQt6.QtCore import QObject, QThread, QTimer, QUrl, QUrlQuery, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest


from . import keychain, macos, storage, webengine
from .downloads import find_tool, install_hint
from .models import TODAY, Folder, Tab, walk_folders, walk_tabs
from .shortcuts import for_here
from .timefmt import portable

DEFAULT_ROOT = "~/projects/GitHub"
NOT_HERE = "it was set up on another computer: choose “Use on This Computer…” from its menu first"
MAX_FEED_BYTES = 8_000_000
REFRESH_MS = 30 * 60 * 1000  # (unless the folder says otherwise: its "refresh", in minutes)
REFRESH_CHOICES = (5, 15, 30, 60, 240)  # minutes
TICK_MS = 60 * 1000  # (how often to look for folders that are due)
GH_TIMEOUT_MS = 30_000  # gh stuck on the network that long is given up on
MAX_ITEMS = 25  # (unless the folder says otherwise: its "limit")
LIMIT_CHOICES = (10, 25, 50, 100)
MAX_FETCH = max(LIMIT_CHOICES)  # (read this many: each folder shows its own limit of them)
GITHUB = {
    "overview": ("GitHub", None),  # all of the below and your repos' open issues, in sub-folders
    "review": ("PRs to Review", ["search", "prs", "--review-requested=@me", "--state=open"]),
    "mine": ("My Open PRs", ["search", "prs", "--author=@me", "--state=open"]),
    "assigned": ("My Issues", ["search", "issues", "--assignee=@me", "--state=open"]),
}
_FIELDS = ["--json", "title,url,repository,number,isPullRequest"]
OVERVIEW = {
    "review": GITHUB["review"][1] + _FIELDS + ["--limit", str(MAX_ITEMS)],
    "mine": GITHUB["mine"][1] + _FIELDS + ["--limit", str(MAX_ITEMS)],
    "assigned": GITHUB["assigned"][1] + _FIELDS + ["--limit", str(MAX_ITEMS)],
    "yours": ["search", "issues", "--owner=@me", "--state=open", "--include-prs", "--sort", "updated"] + _FIELDS
             + ["--limit", "100"],
    "notifications": ["api", "notifications?per_page=50"],  # (unread ones)
}
SECTIONS = [("review", "Review Requested"), ("mine", "My Pull Requests"), ("assigned", "Assigned to Me"),
            ("notifications", "Notifications")]
OPTIONAL = {"notifications"}  # (a sign-in that can't read them still gets the rest)


# --- JSON APIs -------------------------------------------------------------------------------

def dig(value, path: str):
    """value["a"]["b"][0] for "a.b.0"; None if it isn't there. An empty path is the value itself."""
    for part in [p for p in (path or "").split(".") if p]:
        if isinstance(value, dict):
            value = value.get(part)
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            return None
    return value


def parse_json_items(data, items_path: str, title_field: str, link: str, base_url: str = "") -> list[tuple[str, str]]:
    """[(title, url)] from a JSON answer. `link` is a field name ("url", "links.html") or a template
    with fields in braces ("https://app.example/jobs/{id}"); relative links resolve against base_url."""
    if isinstance(data, (bytes, str)):
        try:
            data = json.loads(data)
        except ValueError as error:
            raise ValueError("not JSON") from error
    rows = dig(data, items_path)
    if isinstance(rows, dict):  # {"id": {...}, ...}
        rows = list(rows.values())
    if not isinstance(rows, list):
        raise ValueError(f"no list at “{items_path or '(top level)'}”")
    items = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if "{" in link:
            url = re.sub(r"\{([\w.]+)\}", lambda m: QUrl.toPercentEncoding(str(dig(row, m.group(1)) or ""), b"/").data()
                         .decode(), link)
        else:
            url = str(dig(row, link) or "")
        url = _joined(base_url, url) if url else url
        if not url.lower().startswith(("http://", "https://")):
            continue
        if "{" in title_field:  # "{title} · {company}"
            title = re.sub(r"\{([\w.]+)\}", lambda m: str(dig(row, m.group(1)) or ""), title_field)
        else:
            title = str(dig(row, title_field) or "")
        title = " ".join(title.split()).strip(" ·—-") or url
        items.append((title[:200], url))
    return items[:MAX_FETCH]


# Runs in a page you're signed in to: the links that match the folder's selector
PAGE_LINKS = r"""
((selector) => {
  let found = [];
  try { found = [...document.querySelectorAll(selector)]; } catch (e) { return {error: 'Not a valid CSS selector'}; }
  return {items: found.map((el) => {
    const a = el.closest('a[href]') || el.querySelector('a[href]');
    return a ? [(el.innerText || a.innerText || a.title || '').trim().split('\n')[0], a.href] : null;
  }).filter(Boolean), title: document.title};
})(%s)
"""


# --- Feeds -----------------------------------------------------------------------------------

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_feed(data: bytes, base_url: str = "") -> tuple[str, list[tuple[str, str]]]:
    """(feed title, [(item title, link), …]) from RSS 2.0, RSS 1.0 or Atom; raises ValueError.
    Relative links are resolved against base_url (the feed's own address)."""
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError as error:
        raise ValueError("not a feed") from error
    if _local(root.tag) not in ("rss", "RDF", "feed"):
        raise ValueError("not a feed")
    title, items = "", []
    for element in root.iter():
        tag = _local(element.tag)
        if tag == "title" and not title:
            title = _feed_title(element)
        if tag not in ("item", "entry"):
            continue
        item_title, link, guid = "", "", ""
        for child in element:
            ctag = _local(child.tag)
            if ctag == "title":
                item_title = item_title or _feed_title(child)  # (its own first: a picture in it can have one too)
            elif ctag == "guid" and child.get("isPermaLink", "true").strip().lower() == "true":
                guid = (child.text or "").strip()
            elif ctag == "link":
                href = child.get("href")
                if href and child.get("rel", "alternate") == "alternate":
                    link = link or href
                elif child.text and not href:
                    link = child.text.strip()
        link = link or guid  # (its address, in feeds that give no other)
        if link:
            link = _joined(base_url, link)
            if link.lower().startswith(("http://", "https://")):  # not javascript:, file:, note:…
                items.append((item_title or link, link))
    return title, items[:MAX_FETCH]


def _joined(base: str, link: str) -> str:
    try:
        return urljoin(base, link) if base else link
    except ValueError:  # (one address that can't be one: that item's left out, not the whole feed)
        return ""


def _feed_title(element) -> str:
    """An item's title as it reads: feeds write "Don&#8217;t" in it for a web page to show, and Atom's can be HTML."""
    text = "".join(element.itertext())
    if element.get("type") == "html":
        text = re.sub(r"</?[A-Za-z][^<>]*>", "", text)
    return " ".join(html.unescape(text).split())


class _FeedLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "link" and "alternate" in (a.get("rel") or "").lower() and \
                (a.get("type") or "").lower() in ("application/rss+xml", "application/atom+xml") and a.get("href"):
            self.found.append(a["href"])


def find_feed_link(page: str, base: str) -> str | None:
    """A page's advertised feed (<link rel="alternate" type="application/rss+xml">), as an absolute URL."""
    parser = _FeedLinks()
    parser.feed(page)
    return urljoin(base, parser.found[0]) if parser.found else None


# --- Updating a folder ---------------------------------------------------------------------------

# --- GitHub's own feeds -----------------------------------------------------------------------------

# github.com/<name> paths that aren't a person or an organization
_GITHUB_PAGES = {"about", "account", "apps", "codespaces", "collections", "contact", "copilot", "customer-stories",
                 "dashboard", "enterprise", "enterprises", "events", "explore", "features", "github-copilot",
                 "home", "issues", "join", "login", "logout", "marketplace", "new", "notifications",
                 "organizations", "orgs", "pricing", "pulls", "readme", "resources", "search", "security",
                 "sessions", "settings", "site", "solutions", "sponsors", "stars", "team", "topics", "trending",
                 "users", "watching"}


def _github_parts(url: str) -> list[str] | None:
    q = QUrl(url if "://" in url else "https://" + url)
    if q.host().lower() not in ("github.com", "www.github.com"):
        return None
    return [p for p in q.path().split("/") if p]


def github_repo(url: str) -> tuple[str, str] | None:
    """(owner, repo) for any page of a GitHub repo."""
    parts = _github_parts(url)
    if not parts or len(parts) < 2 or parts[0].lower() in _GITHUB_PAGES:
        return None
    return parts[0], parts[1].removesuffix(".git")


def github_feed(url: str) -> str | None:
    """The Atom feed GitHub keeps for a page it doesn't link one from: a repo's releases (or, from its
    tags or commits pages, those), or a person's public activity. None for anything else."""
    parts = _github_parts(url)
    if not parts or parts[0].lower() in _GITHUB_PAGES or parts[-1].endswith(".atom"):
        return None
    if len(parts) == 1:
        return f"https://github.com/{parts[0]}.atom"
    owner, repo = parts[0], parts[1].removesuffix(".git")
    page = parts[2] if len(parts) > 2 else ""
    if page == "tags":
        return f"https://github.com/{owner}/{repo}/tags.atom"
    if page == "commits":  # (a branch's: the history of one file in it has no feed)
        branch = parts[3] if len(parts) > 3 else ""
        return f"https://github.com/{owner}/{repo}/commits{'/' + branch if branch else ''}.atom"
    return f"https://github.com/{owner}/{repo}/releases.atom"


def known_feed(url: str) -> str | None:
    """The feed a well-known site keeps for a page, often without linking it from the page: GitHub's (above), a
    Bluesky or Mastodon account, a subreddit or Reddit user, a YouTube channel or playlist, a GitLab project's
    releases, a PyPI package's releases, a Stack Overflow (or Stack Exchange) tag, Hacker News. None otherwise."""
    if found := github_feed(url):
        return found
    q = QUrl(url if "://" in url else "https://" + url)
    host = q.host().lower().removeprefix("www.").removeprefix("old.")
    parts = [p for p in q.path().split("/") if p]
    query = QUrlQuery(q)
    if host == "bsky.app" and len(parts) >= 2 and parts[0] == "profile":
        return f"https://bsky.app/profile/{parts[1]}/rss"
    if host == "medium.com" and parts[:1] and parts[0].startswith("@"):
        return f"https://medium.com/feed/{parts[0]}"
    if len(parts) == 1 and parts[0].startswith("@") and len(parts[0]) > 1 and host not in (
            "youtube.com", "m.youtube.com", "tiktok.com", "threads.net", "x.com", "twitter.com"):
        return f"https://{q.host()}/{parts[0]}.rss"  # (Mastodon, and the fediverse servers that work like it)
    if host == "reddit.com" and len(parts) >= 2 and parts[0] in ("r", "user", "u"):
        return f"https://www.reddit.com/{'r' if parts[0] == 'r' else 'user'}/{parts[1]}/.rss"
    if host in ("youtube.com", "m.youtube.com"):
        if len(parts) >= 2 and parts[0] == "channel":
            return f"https://www.youtube.com/feeds/videos.xml?channel_id={parts[1]}"
        if parts[:1] == ["playlist"] and query.queryItemValue("list"):
            return f"https://www.youtube.com/feeds/videos.xml?playlist_id={query.queryItemValue('list')}"
        return None  # (a @handle's page links its feed: found by looking)
    if host == "gitlab.com" and len(parts) >= 2 and parts[0] not in ("explore", "dashboard", "users", "help"):
        project = parts[:parts.index("-")] if "-" in parts else parts
        if len(project) >= 2:
            return f"https://gitlab.com/{'/'.join(project)}/-/releases.atom"
    if host == "pypi.org" and len(parts) >= 2 and parts[0] == "project":
        return f"https://pypi.org/rss/project/{parts[1].lower()}/releases.xml"
    if (host == "stackoverflow.com" or host.endswith(".stackexchange.com")) and parts[:2] == ["questions", "tagged"] \
            and len(parts) >= 3:
        return f"https://{host}/feeds/tag/{parts[2]}"
    if host == "news.ycombinator.com" and q.path() in ("", "/", "/news"):
        return "https://news.ycombinator.com/rss"
    return None


def item_key(tab: Tab) -> str:
    """A Live Folder tab is its feed item's address, even after you've clicked around in it."""
    return tab.home_url or tab.url


def apply_items(folder: Folder, items: list) -> list[Tab]:
    """Make the folder's tabs match the items, newest first; returns the tabs that were dropped.

    An item is (title, url), or (name, [items…]) for a sub-folder of its own (the GitHub folder's
    sections, and a folder per repo). Existing tabs (and their open pages) are kept, wherever they move
    to, and sub-folders keep whether they're open. New ones are marked fresh. Anything else in a folder
    of plain items (it shouldn't be, but a folder from an older version might hold some) stays, after
    them; with sub-folders, the items are the whole of it."""
    live = folder.live
    first_look = "refreshed" not in live
    seen = set(live.get("seen", []))
    # (the GitHub folder always is: with nothing to show at all, its old sub-folders must still go)
    nested = folder.live.get("query") == "overview" or any(isinstance(entry[1], list) for entry in items)
    existing, dropped = {}, []
    for t in walk_tabs(folder.children) if nested else [n for n in folder.children if isinstance(n, Tab)]:
        if item_key(t) in existing:
            dropped.append(t)  # the same item twice: keep one
        else:
            existing[item_key(t)] = t
    listed = set()

    def build(entries, old_children):
        old_folders = {f.name: f for f in old_children if isinstance(f, Folder)}
        children = []
        for title, target in entries:
            if isinstance(target, list):
                sub = old_folders.pop(title, None) or Folder(title, expanded=False)
                sub.live = None
                sub.children = build(target, sub.children)
                if sub.children:  # (an empty section isn't shown)
                    children.append(sub)
                continue
            if target in listed:
                continue  # listed twice (a feed that repeats itself, an issue in two sections): the first
            listed.add(target)
            tab = existing.pop(target, None) or Tab(target, title, home_url=target)
            tab.title, tab.home_url = title, target
            if first_look:
                seen.add(target)
            tab.fresh = target not in seen
            children.append(tab)
        return children

    children = build(items, folder.children)
    others = [] if nested else [n for n in folder.children if not isinstance(n, Tab)]
    folder.children = children + others
    if children:  # forget what's gone (but not everything at once: an empty answer, or inbox zero, is passing)
        live["seen"] = [u for u in seen if any(item_key(t) == u for t in walk_tabs(children))]
    else:
        live["seen"] = sorted(seen)
    live["refreshed"] = time.time()
    return dropped + list(existing.values())


def refresh_minutes(live: dict) -> int:
    value = live.get("refresh")
    return value if value in REFRESH_CHOICES else REFRESH_MS // 60000


def item_limit(live: dict) -> int:
    value = live.get("limit")
    return value if value in LIMIT_CHOICES else MAX_ITEMS


def capped(items: list, limit: int) -> list:
    """The first `limit` items; for a folder of sub-folders, the first `limit` in each."""
    out = []
    for title, target in items:
        if isinstance(target, list):
            out.append((title, capped(target, limit)))
        elif sum(1 for _t, x in out if not isinstance(x, list)) < limit:
            out.append((title, target))
    return out


def mark_seen(folder: Folder, tab: Tab):
    tab.fresh = False
    seen = folder.live.setdefault("seen", [])
    if item_key(tab) not in seen:
        seen.append(item_key(tab))


class LiveFolders(QObject):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.network = QNetworkAccessManager(self)
        self._busy: set[str] = set()
        self._tried: dict[str, float] = {}
        self._asked: dict[str, int] = {}  # (bumped when a folder's settings change: a refresh asked before is ignored)  # (when each folder last asked, whether or not it got an answer)
        self._timer = QTimer(self, interval=TICK_MS, timeout=self.refresh_due)
        self._timer.start()
        QTimer.singleShot(5000, self.refresh_all)  # catch up after launch, once the window is up
        trust_existing(browser.store)

    def folders(self) -> list[Folder]:
        out = []
        for space in self.browser.store.everywhere:
            out += [f for f in walk_folders(space.pinned) if f.live]
        return out

    def refresh_all(self):
        for folder in self.folders():
            self.refresh(folder)

    def refresh_due(self):
        """Each folder whose own refresh interval has passed since it last asked."""
        now = time.time()
        for folder in self.folders():
            last = max(folder.live.get("refreshed", 0), self._tried.get(folder.id, 0))
            if now - last >= refresh_minutes(folder.live) * 60 - 5:
                self.refresh(folder)

    def refresh(self, folder: Folder, on_done=None):
        if folder.id in self._busy:
            return
        self._busy.add(folder.id)
        self._tried[folder.id] = time.time()
        asked = self._asked.get(folder.id, 0)

        def done(items, title=None, error=None):
            if self._asked.get(folder.id, 0) != asked:
                return  # (its settings changed since it asked: what came back is for the old ones)
            self._finish(folder, items, title, error, on_done)
        if not allowed_here(folder):
            done([], error=NOT_HERE)
            return
        kind = folder.live.get("kind")
        if kind == "github":
            self._github(folder.live.get("query", "review"), done, folder)
        elif kind == "json":
            self._json(folder, done)
        elif kind == "page":
            self._page_links(folder, done)
        elif kind == "calendar":
            self._get(folder.live.get("url", ""), lambda data, final: self._calendar(data, final, done),
                      lambda message: done([], error="that calendar address isn't there (does the app serve it "
                                                       "yet?)" if "Not Found" in message else message))
        elif kind == "repos":
            self._repos(folder.live.get("root", ""), done)
        elif kind == "linear":
            self._linear(folder, done)
        elif kind == "jira":
            self._jira(folder, done)
        else:
            self._feed(folder.live.get("url", ""), done)

    def changed(self, folder: Folder):
        """`folder`'s settings changed: a refresh still out answers for the old ones, so it's let go, and the folder
        can be refreshed again now."""
        self._asked[folder.id] = self._asked.get(folder.id, 0) + 1
        self._busy.discard(folder.id)

    def _finish(self, folder, items, title, error, on_done):
        self._busy.discard(folder.id)
        if self.browser.store.locate(folder) is None:
            # Ungrouped (or deleted) while it was refreshing: its tabs, if kept, are ordinary ones now. Applied to
            # it anyway, the refresh closed the pages of the ones gone from its feed, out of your sidebar. (Nor a
            # toast about a folder that isn't there)
            return
        if error is None:
            if title and not folder.live.get("named"):
                folder.name = title[:40]
            browser = self.browser
            current = browser.current_tab
            on_screen = [current, *(browser.store.split_here(current) or [])] if current is not None else []
            located = browser.store.locate(folder)
            dropped = apply_items(folder, capped(items, item_limit(folder.live)))
            for tab in dropped:
                if located and any(tab is t for t in on_screen):
                    # Gone from the source while you're reading it (a notification you've just read, say):
                    # it stays, as a Today tab of its own
                    tab.fresh = False
                    browser.store.add_tab(tab, TODAY, located[1], 0)
                    tab.home_url = None
                    continue
                browser.store.remove_from_split(tab)  # gone from the source: close its page too
                browser._remove_view(tab)
            browser.store._changed()
            if current is not None and not browser.store.locate(current):
                browser._activate_fallback()  # (it went, with no Space to keep it in)
            elif dropped:
                browser._relayout_split()
        if on_done is not None:
            on_done(error)

    # Feeds -------------------------------------------------------------------------------------

    def _get(self, url, done, fail, headers=None, secret=False):
        request = QNetworkRequest(QUrl(url))
        for name, value in (headers or {}).items():
            request.setRawHeader(name.encode(), value.encode())
        # Qt copies headers onto a redirect: with a token in them, only follow redirects on the same site
        policy = (QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy if secret
                  else QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute, policy)
        request.setTransferTimeout(20_000)
        reply = self.network.get(request)
        # (a feed is a few hundred KB at most: one that goes on and on is stopped rather than kept in memory)
        size = [0]

        def came(received, _total):
            size[0] = received
            if received > MAX_FEED_BYTES:
                reply.abort()
        reply.downloadProgress.connect(came)

        def finished():
            if reply.error() != QNetworkReply.NetworkError.NoError:
                # (Qt says "canceled" of one that took too long as well)
                fail("it's too big to be a feed" if size[0] > MAX_FEED_BYTES else "it took too long to answer" if
                     reply.error() == QNetworkReply.NetworkError.OperationCanceledError else reply.errorString())
            else:
                done(bytes(reply.readAll()), reply.url().toString())
            reply.deleteLater()
        reply.finished.connect(finished)

    def _post(self, url, body: bytes, done, fail, headers=None):
        """As _get, but POSTing `body` (an API that's asked with one: Linear's), redirects only on the same site."""
        request = QNetworkRequest(QUrl(url))
        for name, value in (headers or {}).items():
            request.setRawHeader(name.encode(), value.encode())
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy)
        request.setTransferTimeout(20_000)
        reply = self.network.post(request, body)
        reply.downloadProgress.connect(lambda received, _total: received > MAX_FEED_BYTES and reply.abort())

        def finished():
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            data = bytes(reply.readAll())
            if reply.error() != QNetworkReply.NetworkError.NoError and not data:
                fail(reply.errorString())
            else:
                done(data, status or 0)
            reply.deleteLater()
        reply.finished.connect(finished)

    def _token(self, folder, done) -> str | None:
        token = keychain.load(token_account(folder))
        if not token:
            done([], error=for_here("Its token isn't in the Keychain any more: set it again from the folder's menu."))
        return token or None

    def _linear(self, folder, done):
        """Linear: the issues assigned to you that aren't done or canceled, with your personal API key."""
        key = self._token(folder, done)
        if key is None:
            return
        body = json.dumps({"query": LINEAR_QUERY % {"first": MAX_FETCH}}).encode()

        def got(data, status):
            try:
                done(parse_linear(data))
            except (ValueError, AttributeError, KeyError, TypeError) as error:
                done([], error="Linear didn't take the API key: make a new one (Linear → Settings → Security & "
                               "access → Personal API keys) and set it from the folder's menu" if status in (400, 401)
                     and "auth" in str(error).lower() else str(error))
        self._post(LINEAR_API, body, got, lambda message: done([], error=message),
                   {"Authorization": key, "Content-Type": "application/json"})

    def _jira(self, folder, done):
        """Jira: a JQL search's issues (unresolved ones assigned to you, unless it says otherwise), with your
        Atlassian email and an API token."""
        import base64
        live = folder.live
        token = self._token(folder, done)
        if token is None:
            return
        site = jira_site(live.get("site", ""))
        if not site:
            done([], error="Its Jira site isn't an https address (https://your-team.atlassian.net)")
            return
        query = QUrlQuery()
        query.addQueryItem("jql", live.get("jql") or JIRA_DEFAULT_JQL)
        query.addQueryItem("fields", "summary")
        query.addQueryItem("maxResults", str(MAX_FETCH))
        url = QUrl(site + JIRA_SEARCH)
        url.setQuery(query)
        auth = base64.b64encode(f"{live.get('email', '')}:{token}".encode()).decode()

        def got(data, _final):
            try:
                done(parse_jira(data, site))
            except Exception as error:  # (any answer shaped otherwise: said, never the folder stuck refreshing)
                done([], error=str(error) or "Jira's answer wasn't what was expected")
        self._get(url.toString(QUrl.ComponentFormattingOption.FullyEncoded), got,
                  lambda message: done([], error="Jira didn't take the email and token: check them, then set the "
                                                 "token again from the folder's menu" if "authentication" in
                                       message.lower() or "401" in message else message),
                  {"Authorization": f"Basic {auth}", "Accept": "application/json"}, secret=True)

    def _feed(self, url, done, discovered=False, guessed=False):
        known = None if discovered or guessed else known_feed(url)

        def not_there(message):
            if known:  # (the site's usual feed wasn't one this time: look at the page itself)
                self._feed(url, done, guessed=True)
            else:
                done([], error=message)

        def got(data, final_url):
            try:
                title, items = parse_feed(data, final_url)
                if title.startswith("Release notes from "):  # (GitHub's name for a releases feed)
                    title = title.removeprefix("Release notes from ") + " Releases"
                done(items, title)
            except ValueError:
                feed = None if discovered or known else find_feed_link(data.decode("utf-8", errors="replace"),
                                                                        final_url)
                if feed:
                    self._feed(feed, done, discovered=True)
                else:
                    not_there("No feed found at that address.")
            except Exception:  # (an encoding there's no such thing as, say)
                not_there("That feed couldn't be read.")
        self._get(known or url, got, not_there)

    # Your own apps --------------------------------------------------------------------------------

    def _profile_for(self, folder):
        for space in self.browser.store.everywhere:
            if folder in walk_folders(space.pinned):
                return self.browser.profile_named(space.profile)
        return self.browser.profile

    def _json(self, folder, done):
        live = folder.live
        url = live.get("url", "")

        def got(data, final_url):
            try:
                done(parse_json_items(data, live.get("items", ""), live.get("title", "title"),
                                      live.get("link", "url"), final_url))
            except ValueError as error:
                text = data.decode("utf-8", errors="replace").lstrip()[:2000].lower() if isinstance(data, bytes) else ""
                if str(error) == "not JSON" and (text.startswith("<") or "sign in" in text or "log in" in text
                                                 or "password" in text):
                    host = QUrl(url).host()
                    done([], error=f"{host} answered with a page, not data: sign in to it in this browser first")
                else:
                    done([], error=str(error))
        if live.get("auth") == "none":  # a public API (GitHub's, say)
            self._get(url, got, lambda message: done([], error=message), {"Accept": "application/json"})
        elif live.get("auth") == "token":
            # A token from the Keychain, sent as e.g. "Authorization: Bearer …" or "X-API-Key: …"
            token = keychain.load(token_account(folder))
            if not token:
                done([], error=for_here("Its token isn't in the Keychain any more: set it again from the folder's menu."))
                return
            header = live.get("header") or "Authorization"
            value = (live.get("prefix", "Bearer ") if header.lower() == "authorization" else "") + token
            self._get(url, got, lambda message: done([], error=message), {header: value}, secret=True)
        else:
            # The browser's own login for that site (its cookies), so nothing to set up
            self.read_in_page(self._profile_for(folder), url, "document.body ? document.body.innerText : ''",
                          lambda text, final: got(text.encode() if isinstance(text, str) else b"", final),
                          lambda message: done([], error=message), settle_ms=200)

    def _page_links(self, folder, done):
        def got(result, final_url):
            if not isinstance(result, dict) or result.get("error"):
                done([], error=(result or {}).get("error") if isinstance(result, dict) else "The page didn't answer")
                return
            items, seen = [], set()
            for title, url in result.get("items") or []:
                if url.startswith(("http://", "https://")) and url not in seen:
                    seen.add(url)
                    items.append((" ".join(title.split())[:200] or url, url))
            done(items[:MAX_FETCH], result.get("title"))
        self.read_in_page(self._profile_for(folder), folder.live.get("url", ""),
                          PAGE_LINKS % json.dumps(folder.live.get("selector", "a")),
                      got, lambda message: done([], error=message))

    def read_in_page(self, profile, url, script, done, fail, settle_ms=1500):
        """Load `url` in an unseen page with `profile` (so its logins), wait for it to settle (apps
        render after loading), run `script` in its isolated world, then throw the page away."""
        page = webengine.new_page(profile, self)
        state = {"over": False}
        macos.busy(True)  # loading in the background: no App Nap until it's read

        def finish(result=None, error=None):
            if state["over"]:
                return
            state["over"] = True
            macos.busy(False)
            final = page.url().toString()
            page.deleteLater()
            if error:
                fail(error)
            else:
                done(result, final)

        def loaded(ok):
            if ok:
                state["ok"] = True
                QTimer.singleShot(settle_ms, lambda: state["over"] or page.runJavaScript(
                    script, webengine.OURS, lambda result: finish(result)))
                return
            # A sign-in redirect or an app's router often abandons the first load on its way to the real
            # one: only give up if nothing else starts loading soon after
            state["restarted"] = False
            QTimer.singleShot(4000, lambda: state["over"] or state.get("ok") or state["restarted"] or finish(
                error="Couldn't load it (are you signed in, and is it running?)"))
        page.loadStarted.connect(lambda: state.update(restarted=True))
        page.loadFinished.connect(loaded)
        QTimer.singleShot(30_000, lambda: finish(error="It took too long to answer"))
        page.load(QUrl(url))

    def _calendar(self, data, final_url, done):
        try:
            done(upcoming_events(data.decode("utf-8", errors="replace"), final_url))
        except ValueError as error:
            done([], error=str(error))
        except Exception:  # (never left waiting: this folder wasn't asked for again till Eclipse opened anew)
            done([], error="That calendar couldn't be read.")

    def _repos(self, root, done):
        # git, once per repo: in a thread, then back on the main thread through a queued signal
        root = os.path.expanduser(root or DEFAULT_ROOT)
        job = _RepoScan(root, self)  # owned by this object until it's done, then deletes itself
        job.scanned.connect(lambda items, error: done(items, None, error) if error else done(items))
        job.start()

    def shutdown(self):
        """Quitting: let a repo scan that's running finish (git, a few seconds at most), or Qt aborts
        the app as a running thread is destroyed."""
        for job in self.findChildren(_RepoScan):
            job.scanned.disconnect()
            job.wait(20_000)
        for job in self.findChildren(_GhRun):
            job.over.disconnect()
            job.stop()
            job.wait(5_000)

    # GitHub ------------------------------------------------------------------------------------

    def _github(self, query, done, folder=None):
        if find_tool("gh") is None:
            done([], error=f"The GitHub CLI isn't installed ({install_hint('gh')}, then gh auth login).")
            return
        if query == "overview":
            self._github_overview(done, folder)
            return
        limit = item_limit(folder.live) if folder is not None and folder.live else MAX_ITEMS
        args = GITHUB.get(query, GITHUB["review"])[1] + ["--json", "title,url,repository", "--limit", str(limit)]
        self._gh(args, lambda rows: done([(_titled(r), r["url"]) for r in rows if r.get("url")]),
                 lambda error: done([], error=error))

    def _github_overview(self, done, folder=None):
        """The GitHub folder: every search at once, then sorted into its sub-folders. A section that
        couldn't be read this time (notifications) keeps what it had, rather than everything in it
        going, and coming back as new next time."""
        results, failed = {}, []
        names = dict(SECTIONS)

        def kept(key):
            previous = next((f for f in (folder.children if folder else []) if isinstance(f, Folder)
                             and f.name == names.get(key)), None)
            return [{"title": t.title, "url": item_key(t)} for t in walk_tabs(previous.children)] if previous else []

        def got(key, rows):
            results[key] = rows
            if len(results) == len(OVERVIEW):
                done(github_sections(results))

        def fail(error):
            if not failed:  # (one message, however many of them fail)
                failed.append(error)
                done([], error=error)
        limit = str(item_limit(folder.live)) if folder is not None and folder.live else str(MAX_ITEMS)
        for key, args in OVERVIEW.items():
            if key in ("review", "mine", "assigned"):  # (the folder's own limit, for each of those searches)
                args = args[:-1] + [limit]
            self._gh(args, lambda rows, k=key: not failed and got(k, rows),
                     (lambda _error, k=key: not failed and got(k, kept(k))) if key in OPTIONAL else fail)

    def _gh(self, args, done, fail):
        """Run `gh` with `args`, which asks for JSON: done(the rows) or fail(what went wrong)."""
        job = _GhRun([find_tool("gh"), *args], self)

        def finished(code, output, error_text):
            if sip.isdeleted(self):
                return  # (the app's closing)
            if code is None:
                fail("Couldn't run gh.")
                return
            if code != 0:
                fail(error_text.strip() or "gh failed")
                return
            try:
                rows = json.loads(output or "[]")
            except ValueError:
                fail("Couldn't read gh's answer.")
                return
            done(rows if isinstance(rows, list) else [])
        job.over.connect(finished)
        job.start()


def _titled(row) -> str:
    """"Title · repo" for an item from a search across repos."""
    return f"{row.get('title', '')} · {(row.get('repository') or {}).get('name', '')}".rstrip(" ·")


def notification_rows(rows) -> list[dict]:
    """GitHub's notifications as search rows: the web page of what each is about (the API gives its API
    address), or the repo's page for things without one (a release, a discussion)."""
    out = []
    for n in rows:
        if "url" in n and "subject" not in n:  # (kept from last time: already a web page)
            out.append(n)
            continue
        subject, repo = n.get("subject") or {}, n.get("repository") or {}
        api = subject.get("url") or ""
        match = re.match(r"https://api\.github\.com/repos/([^/]+/[^/]+)/(issues|pulls|commits)/(\w+)$", api)
        if match:
            kind = {"pulls": "pull", "issues": "issues", "commits": "commit"}[match.group(2)]
            url = f"https://github.com/{match.group(1)}/{kind}/{match.group(3)}"
        else:  # (each its own item, though they open the same page)
            url = f"{repo['html_url']}#notification-{n.get('id', '')}" if repo.get("html_url") else ""
        if url and subject.get("title"):
            out.append({"title": subject["title"], "url": url, "repository": {"name": repo.get("name", "")}})
    return out


def github_sections(results: dict) -> list:
    """The GitHub folder's contents from OVERVIEW's searches: a sub-folder each for reviews asked of you,
    your open pull requests, issues assigned to you and unread notifications, then one for each of your repos with open
    issues or pull requests (most recently active first), its pull requests on top. Something already
    in a section above isn't repeated in its repo's folder."""
    results = {**results, "notifications": notification_rows(results.get("notifications") or [])}
    rows = lambda key: [r for r in results.get(key) or [] if r.get("url")]
    sections, shown = [], set()
    for key, name in SECTIONS:  # (something in two of them shows in the first)
        items = [(_titled(r), r["url"]) for r in rows(key) if r["url"] not in shown]
        shown.update(url for _title, url in items)
        sections.append((name, items))
    repos: dict[str, list] = {}
    full_names = {}
    for r in rows("yours"):  # (newest activity first, so the repos come in that order too)
        if r["url"] in shown:
            continue
        repo = (r.get("repository") or {}).get("name") or "Other"
        full_names[repo] = (r.get("repository") or {}).get("nameWithOwner") or repo
        number = f"#{r['number']} " if r.get("number") else ""
        repos.setdefault(repo, []).append((r.get("isPullRequest", False), f"{'PR ' if r.get('isPullRequest') else ''}"
                                           f"{number}{r.get('title', '')}", r["url"]))
    taken = {name for _key, name in SECTIONS}
    for repo, entries in repos.items():
        entries.sort(key=lambda e: not e[0])  # pull requests first (sorted() keeps the order otherwise)
        # (a repo called "Notifications", say, goes by its full name: sub-folders are kept by name)
        name = full_names.get(repo, f"me/{repo}") if repo in taken else repo
        sections.append((name, [(title, url) for _pr, title, url in entries]))
    return [(name, items) for name, items in sections if items]


# --- Calendars --------------------------------------------------------------------------------

def _ics_lines(text: str) -> list[str]:
    lines = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw.startswith((" ", "\t")) and lines:
            lines[-1] += raw[1:]  # a folded line continues the one before
        else:
            lines.append(raw)
    return lines


def _ics_moment(value: str, tzid: str = ""):
    """An .ics date or time as (the clock time it says, its zone): the zone UTC ("Z"), its TZID's, or None (a date,
    or a "floating" time: this Mac's). (None, None) when it isn't one."""
    value = value.strip()
    try:
        if len(value) == 8:
            return datetime.datetime.strptime(value, "%Y%m%d"), None
        moment = datetime.datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
    except ValueError:
        return None, None
    if value.endswith("Z"):
        return moment, datetime.timezone.utc
    if tzid:
        name = tzid.strip('"')
        try:
            # (Outlook's published calendars name Windows' zones, "Pacific Standard Time": taken as this Mac's own
            # time, every event was off by the difference wherever the two weren't the same)
            return moment, ZoneInfo(WINDOWS_ZONES.get(name, name))
        except (ValueError, KeyError, ZoneInfoNotFoundError):
            pass  # (one not known: taken as local time)
    return moment, None


# Windows' names for the zones (as Outlook writes them in a calendar) → the usual ones: the common ones
WINDOWS_ZONES = {
    "UTC": "UTC", "GMT Standard Time": "Europe/London", "Greenwich Standard Time": "Atlantic/Reykjavik",
    "W. Europe Standard Time": "Europe/Berlin", "Central Europe Standard Time": "Europe/Budapest",
    "Central European Standard Time": "Europe/Warsaw", "Romance Standard Time": "Europe/Paris",
    "E. Europe Standard Time": "Europe/Chisinau", "GTB Standard Time": "Europe/Bucharest",
    "FLE Standard Time": "Europe/Kiev", "Russian Standard Time": "Europe/Moscow", "Turkey Standard Time": "Europe/Istanbul",
    "Israel Standard Time": "Asia/Jerusalem", "South Africa Standard Time": "Africa/Johannesburg",
    "Egypt Standard Time": "Africa/Cairo", "Arabian Standard Time": "Asia/Dubai", "Arab Standard Time": "Asia/Riyadh",
    "India Standard Time": "Asia/Kolkata", "SE Asia Standard Time": "Asia/Bangkok",
    "Singapore Standard Time": "Asia/Singapore", "China Standard Time": "Asia/Shanghai",
    "Taipei Standard Time": "Asia/Taipei", "Tokyo Standard Time": "Asia/Tokyo", "Korea Standard Time": "Asia/Seoul",
    "AUS Eastern Standard Time": "Australia/Sydney", "E. Australia Standard Time": "Australia/Brisbane",
    "AUS Central Standard Time": "Australia/Darwin", "Cen. Australia Standard Time": "Australia/Adelaide",
    "W. Australia Standard Time": "Australia/Perth", "New Zealand Standard Time": "Pacific/Auckland",
    "Hawaiian Standard Time": "Pacific/Honolulu", "Alaskan Standard Time": "America/Anchorage",
    "Pacific Standard Time": "America/Los_Angeles", "Mountain Standard Time": "America/Denver",
    "US Mountain Standard Time": "America/Phoenix", "Central Standard Time": "America/Chicago",
    "Central America Standard Time": "America/Guatemala", "Central Standard Time (Mexico)": "America/Mexico_City",
    "Eastern Standard Time": "America/New_York", "Canada Central Standard Time": "America/Regina",
    "Atlantic Standard Time": "America/Halifax", "Newfoundland Standard Time": "America/St_Johns",
    "E. South America Standard Time": "America/Sao_Paulo", "Argentina Standard Time": "America/Buenos_Aires",
    "SA Pacific Standard Time": "America/Bogota", "Pacific SA Standard Time": "America/Santiago",
}


def _in_local_time(moment, zone):
    """A clock time in `zone` as this Mac's (naive) local time."""
    return moment if zone is None else moment.replace(tzinfo=zone).astimezone().replace(tzinfo=None)


def _ics_date(value: str, tzid: str = ""):
    """An .ics date or time as a naive local time: in UTC ("Z") or in its TZID's zone, converted."""
    moment, zone = _ics_moment(value, tzid)
    return None if moment is None else _in_local_time(moment, zone)


_WEEKDAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def _rule_days(year: int, month: int, start, parts: dict) -> list[int]:
    """The days of a month a monthly (or yearly) event is on: "the 2nd Tuesday", "the last Friday", "the 15th"."""
    length = calendar.monthrange(year, month)[1]
    days = set()
    for said in parts.get("BYMONTHDAY", "").split(","):
        if re.fullmatch(r"[+-]?\d+", said):
            days.add(int(said) if int(said) > 0 else length + 1 + int(said))
    if named := re.findall(r"([+-]?\d*)(MO|TU|WE|TH|FR|SA|SU)", parts.get("BYDAY", "")):
        on = set()
        for nth, name in named:
            all_of = [d for d in range(1, length + 1) if datetime.date(year, month, d).weekday() == _WEEKDAYS[name]]
            n = int(nth) if nth.strip("+-") else 0
            on.update(all_of if not n else all_of[n - 1:n] if n > 0 else all_of[n:][:1] if -n <= len(all_of) else [])
        days = days & on if parts.get("BYMONTHDAY") else on  # ("Friday the 13th")
    elif not days:
        days = {start.day}
    found = sorted(d for d in days if 1 <= d <= length)
    places = [int(p) for p in parts.get("BYSETPOS", "").split(",") if re.fullmatch(r"[+-]?\d+", p) and int(p)]
    if places:
        found = sorted({found[p - 1 if p > 0 else p] for p in places if abs(p) <= len(found)})
    return found


def _repeats(start, parts: dict, after, interval: int, end):
    """Each time a repeating event happens up to `end`, from its first (or, with no count to keep, from just before `after`)."""
    freq, skip = parts["FREQ"], "COUNT" not in parts
    months = {int(m) for m in parts.get("BYMONTH", "").split(",") if m.isdigit()}
    names = {_WEEKDAYS[d[-2:]] for d in parts.get("BYDAY", "").split(",") if d[-2:] in _WEEKDAYS}
    if freq == "DAILY":
        n = max(0, (after - start).days // interval) if skip else 0
        while (moment := start + datetime.timedelta(days=n * interval)) <= end:
            if (not names or moment.weekday() in names) and (not months or moment.month in months):
                yield moment
            n += 1
    elif freq == "WEEKLY":
        monday = start - datetime.timedelta(days=start.weekday())
        n = max(0, (after - monday).days // (7 * interval)) if skip else 0
        while (week := monday + datetime.timedelta(weeks=n * interval)) <= end:
            for day in sorted(names or {start.weekday()}):
                moment = week + datetime.timedelta(days=day)
                if moment >= start and (not months or moment.month in months):
                    yield moment
            n += 1
    else:  # by the month, which a year is twelve of
        by = interval * (12 if freq == "YEARLY" else 1)
        first = start.year * 12 + start.month - 1
        n = max(0, (after.year * 12 + after.month - 1 - first) // by) if skip else 0
        while (at := first + n * by) <= end.year * 12 + 11:
            these = [at] if freq == "MONTHLY" else [at - at % 12 + m - 1 for m in sorted(months or {start.month})]
            for month in these:
                if freq == "MONTHLY" and months and month % 12 + 1 not in months:
                    continue
                for day in _rule_days(month // 12, month % 12 + 1, start, parts):
                    moment = start.replace(year=month // 12, month=month % 12 + 1, day=day)
                    if moment >= start:
                        yield moment
            n += 1


def next_occurrence(start, rule: str, after, zone=None):
    """The first time a repeating event (its RRULE: daily, weekly, monthly or yearly) happens at or after `after`, or
    None once it's over. Anything fancier (by the hour, a year's 100th day) is taken from its first date.

    `start` and `after` are clock times in the event's own `zone` (None: local), and so is the answer: a 9:00
    meeting in New York stays at 9:00 there through daylight saving, however that falls where you are."""
    if start >= after:
        return start
    parts = dict(p.strip().split("=", 1) for p in rule.upper().split(";") if "=" in p)
    freq, interval = parts.get("FREQ"), max(int(parts.get("INTERVAL", "1") or 1), 1)
    if freq not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY") or "BYYEARDAY" in parts or "BYWEEKNO" in parts or \
            (freq == "YEARLY" and "BYDAY" in parts and "BYMONTH" not in parts):  # (the year's 20th Monday)
        return None
    until = _ics_date(parts["UNTIL"]) if "UNTIL" in parts else None
    if until is not None and len(parts["UNTIL"].strip()) == 8:
        until += datetime.timedelta(days=1, seconds=-1)  # (a day: all of it)
    elif until is not None and zone is not None:
        until = until.astimezone(zone).replace(tzinfo=None)  # (local, as the event's clock has it)
    count = int(parts["COUNT"]) if parts.get("COUNT", "").isdigit() else None
    if count is None:
        parts.pop("COUNT", None)
    # (it ends: at the count, the end date, or a hundred years on, for "February 30th")
    end = min(until or datetime.datetime.max, after + datetime.timedelta(days=36525))
    seen = 0
    for moment in _repeats(start, parts, after, interval, end):
        seen += 1
        if moment > end or (count is not None and seen > count):
            return None
        if moment >= after:
            return moment
    return None


def _clock_in(value: str, tzid: str, zone):
    """An EXDATE or RECURRENCE-ID as a clock time in the event's own zone (None: local), to match its repeats."""
    moment, own = _ics_moment(value, tzid)
    if moment is None or own is None or own == zone:
        return moment
    if zone is None:
        return _in_local_time(moment, own)
    return moment.replace(tzinfo=own).astimezone(zone).replace(tzinfo=None)


def _event_length(event) -> datetime.timedelta:
    """How long it lasts, by its end or its DURATION (P3D, PT1H30M); a day's event that says neither, the day."""
    start = _ics_date(event.get("DTSTART", ""), event.get("DTSTART;TZID", ""))
    end = _ics_date(event.get("DTEND", ""), event.get("DTEND;TZID", ""))
    least = datetime.timedelta(days=1 if len(event.get("DTSTART", "").strip()) == 8 else 0)
    if start is not None and end is not None:
        return max(end - start, least)
    said = re.fullmatch(r"\+?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?",
                        event.get("DURATION", "").strip().upper())
    if not said:
        return least
    weeks, days, hours, minutes, seconds = (int(n or 0) for n in said.groups())
    return max(datetime.timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes, seconds=seconds), least)


def _event_start(event, moved, now, lasts=datetime.timedelta()):
    """(when it starts, or next does, one still on counting: this Mac's time, or None; whether it's all day)."""
    all_day = len(event.get("DTSTART", "").strip()) == 8
    start, zone = _ics_moment(event.get("DTSTART", ""), event.get("DTSTART;TZID", ""))
    if start is not None and event.get("RRULE") and not event.get("RECURRENCE-ID"):
        # (a weekly meeting that began months ago is still on.) Repeated by its own clock (daylight saving
        # where it is, not where you are), then made local; not the ones cancelled or moved
        after = now - max(datetime.timedelta(hours=12), lasts)
        if all_day:
            after = now.replace(hour=0, minute=0, second=0, microsecond=0) - datetime.timedelta(days=max(lasts.days - 1, 0))
        if zone is not None:
            after = after.astimezone(zone).replace(tzinfo=None)
        skipped = {_clock_in(value, tzid, zone) for value, tzid in
                   event.get("EXDATES", []) + moved.get(event.get("UID", ""), [])}
        first, start = start, next_occurrence(start, event["RRULE"], after, zone)
        for _ in range(200):
            if start is None or start not in skipped:
                break
            start = next_occurrence(first, event["RRULE"], start + datetime.timedelta(seconds=1), zone)
    start = None if start is None else _in_local_time(start, zone)
    return start, all_day


def upcoming_events(text: str, base_url: str = "", now=None, days=60) -> list[tuple[str, str]]:
    """[("Mar 3 · Thesis draft due", link)] for the events in the next `days`, soonest first. An event
    with no URL of its own links to the calendar's address, told apart by its UID."""
    if "BEGIN:VCALENDAR" not in text:
        raise ValueError("not a calendar (.ics)")
    now = now or datetime.datetime.now()
    events, current, inside = [], None, 0
    for line in _ics_lines(text):
        if line == "BEGIN:VEVENT":
            current, inside = {}, 0
        elif current is not None and line.startswith("BEGIN:"):
            inside += 1  # (its reminder, which has a summary of its own: "Alarm notification", listed as the event's)
        elif inside and line.startswith("END:"):
            inside -= 1
        elif inside:
            continue
        elif line == "END:VEVENT" and current is not None:
            events.append(current)
            current = None
        elif current is not None and (parted := re.match(r'((?:[^":]|"[^"]*")*):(.*)', line, re.S)):
            key, value = parted.groups()  # (not at a colon in quotes: TZID="(UTC-05:00) Eastern Time")
            name, _, params = key.partition(";")
            if name.upper() == "EXDATE":
                # (a repeat that's been cancelled: one line each, or several in one; kept with its zone)
                zone = re.search(r"(?:^|;)TZID=([^;]+)", params, re.IGNORECASE)
                current.setdefault("EXDATES", []).extend((v, zone.group(1) if zone else "") for v in value.split(","))
                continue
            current[name.upper()] = value
            tzid = re.search(r"(?:^|;)TZID=([^;]+)", params, re.IGNORECASE)
            if tzid:
                current[name.upper() + ";TZID"] = tzid.group(1)
    # One repeat moved (another VEVENT, of the same UID, with a RECURRENCE-ID): that repeat isn't where the rule puts
    # it any more. Kept, both were listed under one link, and the old time won (sooner), the moved one dropped
    moved = {}
    for event in events:
        if event.get("RECURRENCE-ID") and event.get("UID"):
            moved.setdefault(event["UID"], []).append((event["RECURRENCE-ID"], event.get("RECURRENCE-ID;TZID", "")))
    items, links = [], set()
    for event in events:
        if event.get("STATUS", "").strip().upper() == "CANCELLED":
            continue  # (called off. A repeat that is still says which one it was, above)
        try:
            lasts = _event_length(event)
            found = _event_start(event, moved, now, lasts)
        except (ValueError, OverflowError, OSError):
            continue  # (a date that can't be one, year 1 for "none": that event's left out, not the calendar)
        start, all_day = found
        # (a day's event, a deadline say, is on all that day: by the hour, it went from the folder at noon)
        # (and one of several days, till it's over: "Finals week" went after its first)
        if start is None:
            continue
        last = (start + max(lasts - datetime.timedelta(seconds=1), datetime.timedelta())).date()
        on = (last >= now.date() and start.date() <= (now + datetime.timedelta(days=days)).date() if all_day
              else now - max(datetime.timedelta(hours=12), lasts) <= start <= now + datetime.timedelta(days=days))
        if not on:
            continue
        summary = event.get("SUMMARY", "Event").replace("\\,", ",").replace("\\;", ";").replace("\\n", " ") \
            .replace("\\N", " ").replace("\\\\", "\\")
        when = start.strftime(portable("%b %-d")) + ("" if (start.hour, start.minute) == (0, 0) else
                                                start.strftime(portable(" %-I:%M %p")))
        if all_day and last > start.date():  # ("Dec 24–28", "Dec 30 – Jan 2")
            when += f"–{last.day}" if (last.year, last.month) == (start.year, start.month) else \
                " – " + last.strftime(portable("%b %-d"))
        link = event.get("URL", "").strip()
        uid = QUrl.toPercentEncoding(event.get("UID", summary)).data().decode() + start.strftime("-%Y%m%d%H%M")
        if not link.lower().startswith(("http://", "https://")):
            # The calendar's site, not the calendar itself: that was its secret address, and opened, the whole .ics
            # downloaded into your Downloads folder
            site = QUrl(base_url)
            home = f"{site.scheme()}://{site.authority()}/" if site.scheme() in ("http", "https") and site.host() \
                else "https://calendar.invalid/"
            link = home + "#event-" + uid
        elif link in links and "#" not in link:
            link += "#event-" + uid  # (events sharing one page, a club's: each its own item, not only the first)
        links.add(link)
        items.append((start, f"{when} · {summary}", link))
    items.sort(key=lambda i: i[0])
    return [(title, link) for _start, title, link in items][:MAX_FETCH]


# --- Repos (Repo Radar, built in) -------------------------------------------------------------------

def _git(repo, *args) -> str:
    try:
        done = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, timeout=15,
                              env={**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout if done.returncode == 0 else ""


def web_url(remote: str) -> str | None:
    """https://github.com/me/repo for git@github.com:me/repo.git (or an https remote)."""
    remote = remote.strip()
    m = re.match(r"git@([^:]+):(.+?)(?:\.git)?$", remote)
    if m:
        return f"https://{m.group(1)}/{m.group(2)}"
    m = re.match(r"ssh://(?:[^@/]+@)?([^:/]+)(?::\d+)?/(.+?)(?:\.git)?/?$", remote)
    if m:  # (its port is ssh's, not the site's)
        return f"https://{m.group(1)}/{m.group(2)}"
    m = re.match(r"(https?)://(?:[^@/]+@)?(.+?)(?:\.git)?/?$", remote)
    return f"https://{m.group(2)}" if m else None


def repo_state(repo: str) -> tuple[int, int] | None:
    """(changed files, commits not pushed) for a repo, or None if it isn't one."""
    status = _git(repo, "status", "--porcelain=v1", "--branch", "--untracked-files=normal")
    if not status:
        return None
    lines = status.splitlines()
    head = lines[0] if lines and lines[0].startswith("##") else ""
    ahead = int(m.group(1)) if (m := re.search(r"ahead (\d+)", head)) else 0
    return len([l for l in lines[1:] if l.strip()]), ahead


def scan_repos(root: str) -> list[tuple[str, str]]:
    items = []
    try:
        names = sorted(os.listdir(root), key=str.lower)
    except OSError as error:
        raise ValueError(f"Can't read {root}") from error
    for name in names:
        repo = os.path.join(root, name)
        if not os.path.isdir(os.path.join(repo, ".git")):
            continue
        state = repo_state(repo)
        if state is None or state == (0, 0):
            continue
        changed, ahead = state
        parts = ([f"{changed} changed"] if changed else []) + ([f"{ahead} unpushed"] if ahead else [])
        url = web_url(_git(repo, "remote", "get-url", "origin")) or f"file://{repo}"
        items.append((f"{name} · {', '.join(parts)}", url))
    return items[:MAX_FETCH]


class _RepoScan(QThread):
    scanned = pyqtSignal(list, object)  # (items, error)

    def __init__(self, root, parent):
        super().__init__(parent)
        self.root = root
        self.finished.connect(self.deleteLater)  # QThread's own finished: gone once run() has returned

    def run(self):
        try:
            self.scanned.emit(scan_repos(self.root), None)
        except ValueError as error:
            self.scanned.emit([], str(error))


class _GhRun(QThread):
    """One run of `gh`, off the main thread. Started by Qt from there, the five a GitHub folder asks at once held the
    whole app up for 85 to 150 ms, a few seconds after launch: each copies the app's memory map to start."""
    over = pyqtSignal(object, str, str)  # (its exit code, None if it couldn't start; what it printed, and its errors)

    def __init__(self, command, parent):
        super().__init__(parent)
        self.command, self.process, self.stopped = command, None, False
        self.finished.connect(self.deleteLater)

    def run(self):
        try:
            # (close_fds off: Python then has the system start it without copying the app first)
            self.process = process = subprocess.Popen(
                self.command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, close_fds=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            self.over.emit(None, "", "")
            return
        if self.stopped:
            process.kill()
        try:
            output, errors = process.communicate(timeout=GH_TIMEOUT_MS / 1000)
        except subprocess.TimeoutExpired:  # (stuck: it fails)
            process.kill()
            # (not read to the end: something it started can hold its output open long after)
            process.wait()
            process.stdout.close()
            process.stderr.close()
            self.over.emit(-1, "", "")
            return
        self.over.emit(process.returncode, output.decode(errors="replace"), errors.decode(errors="replace"))

    def stop(self):
        self.stopped = True
        if self.process is not None:
            self.process.kill()


# --- Linear and Jira ------------------------------------------------------------------------------------------

LINEAR_API = "https://api.linear.app/graphql"
LINEAR_QUERY = ("{ viewer { assignedIssues(first: %(first)d, orderBy: updatedAt, "
                "filter: {state: {type: {nin: [\"completed\", \"canceled\"]}}}) { nodes { identifier title url } } } }")
JIRA_SEARCH = "/rest/api/3/search/jql"
JIRA_DEFAULT_JQL = "assignee = currentUser() AND resolution = Unresolved ORDER BY updated DESC"


def parse_linear(data: bytes) -> list[tuple[str, str]]:
    try:
        answer = json.loads(data)
    except ValueError:
        raise ValueError("Linear's answer wasn't data")
    if not isinstance(answer, dict):
        raise ValueError("Linear's answer wasn't data")
    if answer.get("errors"):
        first = answer["errors"][0] if isinstance(answer["errors"], list) and answer["errors"] else {}
        raise ValueError(str(first.get("message") if isinstance(first, dict) else first) or "Linear said no")
    nodes = dig(answer, "data.viewer.assignedIssues.nodes")
    if not isinstance(nodes, list):
        raise ValueError("Linear's answer had no issues in it")
    return [(f"{n.get('identifier', '')} · {n.get('title', '')}".strip(" ·"), n["url"]) for n in nodes
            if isinstance(n, dict) and str(n.get("url", "")).startswith("https://")]


def jira_site(text: str) -> str:
    """"your-team.atlassian.net", or its https address, as "https://your-team.atlassian.net" ("" if it isn't one)."""
    text = text.strip().rstrip("/")
    url = QUrl(text if "://" in text else "https://" + text)
    return f"https://{url.host().lower()}" + (f":{url.port()}" if url.port() != -1 else "") \
        if url.scheme() == "https" and "." in url.host() else ""


def parse_jira(data: bytes, site: str) -> list[tuple[str, str]]:
    try:
        answer = json.loads(data)
    except ValueError:
        raise ValueError("Jira's answer wasn't data: is the site right?")
    if isinstance(answer, dict) and answer.get("errorMessages"):
        raise ValueError("Jira: " + "; ".join(str(m) for m in answer["errorMessages"])[:300])
    issues = answer.get("issues") if isinstance(answer, dict) else None
    if not isinstance(issues, list):
        raise ValueError("Jira's answer had no issues in it")
    found = []
    for issue in issues:
        key = str(issue.get("key", "")) if isinstance(issue, dict) else ""
        if re.fullmatch(r"[A-Z][A-Z0-9_]+-\d+", key):  # (a key, never a path a page could make up)
            fields = issue.get("fields")
            summary = str(fields.get("summary", "")) if isinstance(fields, dict) else ""
            found.append((f"{key} · {summary}".strip(" ·"), f"{site}/browse/{key}"))
    return found


def token_account(folder) -> str:
    return f"live-folder:{folder.id}"


# --- What this computer allowed (see the top) ----------------------------------------------------------------

def reaches(live: dict) -> str | None:
    """What a Live Folder reaches beyond reading the web: the folder git runs in, or the site its Keychain token
    goes to (the site, not the page: the same API's other addresses are fine). None for the rest."""
    if live.get("kind") == "repos":
        return "repos:" + os.path.abspath(os.path.expanduser(live.get("root") or DEFAULT_ROOT))
    if live.get("kind") == "json" and live.get("auth") == "token":
        url = QUrl(live.get("url", ""))
        return f"token:{url.scheme()}://{url.host().lower()}:{url.port()}"
    if live.get("kind") == "linear":
        return "token:" + LINEAR_API
    if live.get("kind") == "jira":
        return "token:" + jira_site(live.get("site", ""))
    return None


def token_goes_to(live: dict) -> str:
    """Where a folder's token is sent, said as reaches() checks it (the prompts asking whether to send it named the
    folder's page address: a synced Jira folder whose site was changed asked about your team's site, and sent the
    token to the other one; and a JSON one's http: address read the same as https:)."""
    reach = reaches(live) or ""
    if not reach.startswith("token:"):
        return QUrl(live.get("url", "")).host() or "its site"
    where = QUrl(reach.removeprefix("token:"))
    port = f":{where.port()}" if where.port() not in (-1, 443 if where.scheme() == "https" else 80) else ""
    return (where.host() + port if where.scheme() == "https" else f"{where.host()}{port} (not encrypted: http)") \
        or "its site"


def _here_path():
    return storage.data_dir() / "live_folders_here.json"


def _here() -> dict:
    return (storage.read_json(_here_path()) or {}).get("allowed", {})


def allowed_here(folder) -> bool:
    reach = reaches(folder.live or {})
    return reach is None or _here().get(folder.id) == reach


def allow_here(folder):
    """You set it up here (or said to use it here): what it reaches now is what it may reach."""
    reach = reaches(folder.live or {})
    if reach is not None:
        storage.write_json(_here_path(), {"allowed": {**_here(), folder.id: reach}})


def trust_existing(store):
    """The first launch with the check: the folders already here were set up before it, so they carry on."""
    if _here_path().exists():
        return
    allowed = {f.id: reaches(f.live) for space in store.everywhere for f in walk_folders(space.pinned) if f.live}
    storage.write_json(_here_path(), {"allowed": {k: v for k, v in allowed.items() if v}})


def feed_name(url: str) -> str:
    """A placeholder name until the feed's own title arrives."""
    repo = github_repo(url)
    if repo:
        return repo[1]
    host = QUrl(url if "://" in url else "https://" + url).host().removeprefix("www.")
    return re.sub(r"\.(com|org|net|io|dev|co)$", "", host).capitalize() or "Feed"

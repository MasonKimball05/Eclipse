# The New Live Folder dialog: what a folder follows, from a feed or GitHub to your own apps'
# APIs and pages.

import re

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QVBoxLayout,
                             QWidget)

from . import forms, keychain, prompts
from .features import Feature
from .live_folders import (DEFAULT_ROOT, token_goes_to, GITHUB, JIRA_DEFAULT_JQL, LIMIT_CHOICES, MAX_ITEMS, REFRESH_CHOICES,
                           LiveFolders, item_limit, jira_site, reaches, refresh_minutes, allow_here, allowed_here, feed_name,
                           github_repo, mark_seen, token_account)
from .models import walk_tabs
from .shortcuts import for_here
from .theme import FittedLabel, stylesheet

KINDS = [
    ("feed", "A feed", "RSS or Atom, or any site that has one. Or a page from a site that keeps one: a GitHub or "
                       "GitLab repo (its releases), a subreddit, a YouTube channel, a Bluesky, Mastodon or Medium "
                       "account, a PyPI package, a Stack Overflow tag."),
    ("github", "GitHub", "Pull requests and issues, with the GitHub CLI you're signed in to."),
    ("json", "An app's API", "Any JSON list: your own apps, a dashboard's API."),
    ("page", "Links on a page", "The links on a page that match a CSS selector, read with your logins."),
    ("calendar", "A calendar", "Upcoming events from an .ics feed: deadlines, chapter events."),
    ("repos", "Repo Radar", "Your local git repos with uncommitted or unpushed work."),
    ("linear", "Linear", "Issues assigned to you that aren't done, with a personal API key."),
    ("jira", "Jira", "Issues from a Jira search (yours, unresolved, unless you say otherwise), with an API token."),
]


# Settings → Live Folders: every kind, what it's for and how to set one up, each with a button that starts one
# (the New Live Folder dialog, that kind chosen). (kind, how to set it up, examples)
GUIDE = {
    "feed": ("Paste a feed's address, or just a site's: Eclipse finds its feed for you.",
             "github.com/MasonKimball05/Eclipse · reddit.com/r/macapps · youtube.com/@verge · "
             "bsky.app/profile/someone.bsky.social · pypi.org/project/requests · stackoverflow.com/questions/tagged/pyqt"),
    "github": ("Needs the GitHub CLI, signed in once: install it ({install}), run “gh auth login”, then pick what "
               "to follow.", "PRs waiting for your review · your open PRs · issues assigned to you · all of them, "
                             "with each repo's open issues, in sub-folders"),
    "json": ("The address of an API that answers with a list, where the list is in its answer (blank if it's the "
             "answer itself), and which fields are each item's title and link (a link can be a pattern: "
             "https://app.example/items/{{id}}/). It signs in with your logins in Eclipse, or a token kept {vault}.",
             "your own app's /api/announcements/ · a dashboard's recent items"),
    "page": ("A page's address and a CSS selector that picks out its links (“.recent a”, say), for sites with no "
             "feed or API. It reads the page with your logins. To find a selector, right-click a link on the page "
             "and choose Inspect (Developer Mode).", "a team dashboard's “Recently updated” list · a forum's "
                                                      "newest threads"),
    "calendar": ("The calendar's .ics address. Google Calendar: Settings → your calendar → “Secret address in iCal "
                 "format”. Outlook: Settings → Calendar → Shared calendars → Publish a calendar.",
                 "deadlines · a club's or chapter's events · a class schedule"),
    "repos": ("The folder your git repos are in (~/projects/GitHub, unless you choose another). It lists the ones "
              "with changes you haven't committed or commits you haven't pushed. It only runs on this computer.",
              "the side project you forgot to push"),
    "linear": ("A personal API key: in Linear, Settings → Security & access → Personal API keys → New key. It's kept "
               "{vault}.", "the issues assigned to you, newest changes first"),
    "jira": ("Your Atlassian site (your-team.atlassian.net), the email you sign in with, and an API token from "
             "id.atlassian.com → Security → API tokens, kept {vault}. A JQL search picks the issues.",
             "yours, unresolved · a sprint's (sprint in openSprints()) · a project's bugs"),
}


def _hint(text):
    label = FittedLabel(text)
    label.setObjectName("Hint")
    label.setWordWrap(True)
    return label


class LiveFolderDialog(QDialog):
    """As the Mac's own form has it (live_sections): what it follows chosen from a menu, and only that kind's fields.
    (The kinds were eight lines of buttons, as wide as the longest: wider than most screens.)"""
    WIDE, LABELS = 540, 104

    def __init__(self, browser, preset=None, title="New Live Folder", done="Create"):
        super().__init__(browser)
        self.setWindowTitle(title)
        self.setStyleSheet(stylesheet(browser.theme))
        self.setProperty("panel", True)
        self.setFixedWidth(self.WIDE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        choose = QFormLayout()
        self.kind = QComboBox()
        for key, title, _detail in KINDS:
            self.kind.addItem(title, key)
        self.about = _hint("")
        choose.addRow("Follow", self.kind)
        choose.addRow("", self.about)
        layout.addLayout(choose)
        self.pages = []  # (a kind's fields each, one showing)
        editing = bool(preset) and done != "Create"

        # Feed
        feed = QWidget()
        f = QFormLayout(feed)
        self.feed_url = QLineEdit()
        self.feed_url.setPlaceholderText("https://example.com/feed.xml, example.com, or a GitHub repo")
        f.addRow("Address", self.feed_url)
        self.pages.append(feed)

        # GitHub
        github = QWidget()
        g = QFormLayout(github)
        self.github_query = QComboBox()
        for key, (name, _args) in GITHUB.items():
            self.github_query.addItem("Everything, in sub-folders" if key == "overview" else name, key)
        g.addRow("Show", self.github_query)
        self.pages.append(github)

        # JSON
        api = QWidget()
        a = QFormLayout(api)
        self.json_url = QLineEdit()
        self.json_url.setPlaceholderText("http://localhost:8000/api/announcements/")
        self.json_items = QLineEdit()
        self.json_items.setPlaceholderText("results   (blank if the answer is the list itself)")
        self.json_title = QLineEdit("title")
        self.json_link = QLineEdit("url")
        self.json_auth = QComboBox()
        self.json_auth.addItem("My login in this browser (cookies)", "browser")
        self.json_auth.addItem(for_here("A token (kept in the Keychain)"), "token")
        self.json_auth.addItem("Nothing (a public address)", "none")
        self.json_header = QLineEdit("Authorization")
        self.json_token = QLineEdit()
        self.json_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.json_token.setPlaceholderText(for_here("Paste it here: it goes straight to the Keychain"))
        a.addRow("API address", self.json_url)
        a.addRow("List is at", self.json_items)
        a.addRow("Title field", self.json_title)
        a.addRow("Link", self.json_link)
        a.addRow("", _hint("A field name (url, links.html), or an address with fields in braces: "
                           "https://app.example/items/{id}/"))
        a.addRow("Sign in with", self.json_auth)
        a.addRow("Header", self.json_header)
        a.addRow("Token", self.json_token)
        self.json_auth.currentIndexChanged.connect(self._auth_changed)
        self.pages.append(api)

        # Page links
        page = QWidget()
        pl = QFormLayout(page)
        self.page_url = QLineEdit()
        self.page_url.setPlaceholderText("https://app.example/dashboard")
        self.page_selector = QLineEdit()
        self.page_selector.setPlaceholderText("main a.item-title   (right-click → Inspect to find one)")
        pl.addRow("Page", self.page_url)
        pl.addRow("Links matching", self.page_selector)
        pl.addRow("", _hint("Read with the logins of the Space it's in, a few seconds after the page loads."))
        self.pages.append(page)

        # Calendar
        calendar = QWidget()
        c = QFormLayout(calendar)
        self.calendar_url = QLineEdit()
        self.calendar_url.setPlaceholderText("https://app.example/calendar.ics")
        c.addRow("Calendar feed", self.calendar_url)
        c.addRow("", _hint("The next 60 days, soonest first."))
        self.pages.append(calendar)

        # Repos
        repos = QWidget()
        r = QFormLayout(repos)
        self.repos_root = QLineEdit("~/projects/GitHub")
        r.addRow("Repos folder", self.repos_root)
        r.addRow("", _hint("Each item opens the repo on GitHub."))
        self.pages.append(repos)

        # Linear
        linear = QWidget()
        li = QFormLayout(linear)
        self.linear_token = QLineEdit()
        self.linear_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.linear_token.setPlaceholderText(for_here("lin_api_…   (it goes straight to the Keychain)"))
        li.addRow("API key", self.linear_token)
        li.addRow("", _hint("Linear → Settings → Security & access → Personal API keys."))
        self.pages.append(linear)

        # Jira
        jira = QWidget()
        j = QFormLayout(jira)
        self.jira_site = QLineEdit()
        self.jira_site.setPlaceholderText("your-team.atlassian.net")
        self.jira_email = QLineEdit()
        self.jira_token = QLineEdit()
        self.jira_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.jira_token.setPlaceholderText("From id.atlassian.com → Security → API tokens")
        self.jira_jql = QLineEdit(JIRA_DEFAULT_JQL)
        self.jira_jql.setCursorPosition(0)  # (longer than its box: its start, not its end)
        for label, widget in (("Site", self.jira_site), ("Email", self.jira_email), ("API token", self.jira_token),
                              ("Search (JQL)", self.jira_jql)):
            j.addRow(label, widget)
        self.pages.append(jira)
        if editing:  # (left blank, the one it has stays)
            {"json": self.json_token, "linear": self.linear_token, "jira": self.jira_token}.get(
                preset.get("kind"), QLineEdit(self)).setPlaceholderText(for_here("Kept in the Keychain"))

        settings = QFormLayout()
        self.refresh = QComboBox()
        for minutes in REFRESH_CHOICES:
            self.refresh.addItem(every(minutes), minutes)
        self.refresh.setCurrentIndex(self.refresh.findData(refresh_minutes({})))
        self.limit = QComboBox()
        for n in LIMIT_CHOICES:
            self.limit.addItem(f"{n} items", n)
        self.limit.setCurrentIndex(self.limit.findData(MAX_ITEMS))
        settings.addRow("Refresh", self.refresh)
        settings.addRow("Show at most", self.limit)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Optional")
        settings.addRow("Folder name", self.name)
        layout.addLayout(settings)
        self.api = a
        for form in (choose, f, g, a, pl, c, r, li, j, settings):
            form.setContentsMargins(0, 0, 0, 0)
            form.setHorizontalSpacing(10)  # (or Qt gives each its own, and they don't)
            form.setVerticalSpacing(10)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
            for row in range(form.rowCount()):  # (every form's labels as wide, so their fields line up)
                if (label := form.itemAt(row, QFormLayout.ItemRole.LabelRole)) is not None:
                    label.widget().setFixedWidth(self.LABELS)
        for page in self.pages:
            layout.insertWidget(layout.count() - 1, page)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.create = buttons.addButton(done, QDialogButtonBox.ButtonRole.AcceptRole)
        self.create.setObjectName("Primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.kind.currentIndexChanged.connect(self._kind_changed)
        self._auth_changed()
        self._kind_changed()
        if preset:
            self.apply(preset)

    def _kind_changed(self):
        for i, page in enumerate(self.pages):
            page.setVisible(i == self.kind.currentIndex())
        self.about.setText(KINDS[self.kind.currentIndex()][2])
        self._fit()

    def _auth_changed(self):
        token = self.json_auth.currentData() == "token"
        for widget in (self.json_header, self.json_token):
            self.api.setRowVisible(widget, token)
        self._fit()

    def _fit(self):
        """As tall as what's showing, each note as tall as its words (a form's layout left room for a line more)."""
        sides = self.layout().contentsMargins()
        room = self.WIDE - sides.left() - sides.right() - self.LABELS - 10
        for note in self.findChildren(FittedLabel):
            note.ensurePolished()
            note.setMinimumHeight(0)  # (or it's never less than it was for the last kind's)
            note.setFixedSize(room, note.heightForWidth(room))
        for part in (*self.pages, self):
            part.layout().invalidate()
            part.layout().activate()
        self.adjustSize()

    def showEvent(self, event):
        super().showEvent(event)
        self._fit()

    def apply(self, preset: dict):
        """Fill the form in (from an app's suggested folders)."""
        kind = preset.get("kind", "feed")
        index = next((i for i, k in enumerate(KINDS) if k[0] == kind), 0)
        self.kind.setCurrentIndex(index)
        self.name.setText(preset.get("name", ""))
        self.refresh.setCurrentIndex(self.refresh.findData(refresh_minutes(preset)))
        self.limit.setCurrentIndex(self.limit.findData(item_limit(preset)))
        if kind == "github" and preset.get("query") in GITHUB:
            self.github_query.setCurrentIndex(max(0, self.github_query.findData(preset["query"])))
        if kind == "feed":
            self.feed_url.setText(preset.get("url", ""))
        elif kind == "json":
            self.json_url.setText(preset.get("url", ""))
            self.json_items.setText(preset.get("items", ""))
            self.json_title.setText(preset.get("title", "title"))
            self.json_link.setText(preset.get("link", "url"))
            self.json_auth.setCurrentIndex(max(0, self.json_auth.findData(preset.get("auth", "browser"))))
            self.json_header.setText(preset.get("header", "Authorization"))
        elif kind == "page":
            self.page_url.setText(preset.get("url", ""))
            self.page_selector.setText(preset.get("selector", ""))
        elif kind == "calendar":
            self.calendar_url.setText(preset.get("url", ""))
        elif kind == "repos":
            self.repos_root.setText(preset.get("root", "") or "~/projects/GitHub")
        elif kind == "jira":
            self.jira_site.setText(preset.get("site", ""))
            self.jira_email.setText(preset.get("email", ""))
            self.jira_jql.setText(preset.get("jql") or JIRA_DEFAULT_JQL)
            self.jira_jql.setCursorPosition(0)

    def values(self) -> dict:
        """What's filled in, as the native form sends it (live_from reads either)."""
        return {"kind": self.kind.currentData(), "name": self.name.text(),
                "feed_url": self.feed_url.text(), "github_query": self.github_query.currentData(),
                "json_url": self.json_url.text(), "json_items": self.json_items.text(),
                "json_title": self.json_title.text(), "json_link": self.json_link.text(),
                "json_auth": self.json_auth.currentData(), "json_header": self.json_header.text(),
                "json_token": self.json_token.text(), "page_url": self.page_url.text(),
                "page_selector": self.page_selector.text(), "calendar_url": self.calendar_url.text(),
                "repos_root": self.repos_root.text(), "linear_token": self.linear_token.text(),
                "jira_site": self.jira_site.text(), "jira_email": self.jira_email.text(),
                "jira_token": self.jira_token.text(), "jira_jql": self.jira_jql.text(),
                "refresh": self.refresh.currentData(),
                "limit": self.limit.currentData()}

    def result_live(self) -> tuple[dict, str, str | None] | None:
        return live_from(self.values())


# What a source's settings are when they're not set (a folder from an older version, or an app's suggestion, can
# leave them out): comparing with these, an edit that leaves them as they were doesn't count as a new source
SOURCE_DEFAULTS = {"items": "", "title": "title", "link": "url", "auth": "browser", "selector": "", "root": "",
                   "header": "Authorization"}


def source_value(live: dict, key: str):
    value = live.get(key)
    if key == "header" and live.get("auth") != "token":
        return None  # (a header's only used with a token)
    return SOURCE_DEFAULTS.get(key) if value in (None, "") and key in SOURCE_DEFAULTS else value


def every(minutes: int) -> str:
    return f"Every {minutes} minutes" if minutes < 60 else "Every hour" if minutes == 60 else \
        f"Every {minutes // 60} hours"


def _choice(value, choices, default) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        return default
    return value if value in choices else default


def live_from(v: dict) -> tuple[dict, str, str | None] | None:
    """(live settings, folder name, token to keep in the Keychain) from the form's values, or None if something's
    missing."""
    result = _source_from(v)
    if result is None:
        return None
    live, name, token = result
    refresh = _choice(v.get("refresh"), REFRESH_CHOICES, refresh_minutes({}))
    limit = _choice(v.get("limit"), LIMIT_CHOICES, MAX_ITEMS)
    if refresh != refresh_minutes({}):  # (kept only when it isn't the default)
        live["refresh"] = refresh
    if limit != MAX_ITEMS:
        live["limit"] = limit
    return live, name, token


def web_address(text: str) -> str:
    """An address as it's typed or copied, as one that can be fetched: "example.com/feed", "feed:https://…",
    "webcal://…", "HTTPS://…", "localhost:8000/x" ("" if it isn't a web address)."""
    text = re.sub(r"^(feed|webcals?):(//)?(?=https?://)", "", text.strip(), flags=re.IGNORECASE)
    text = re.sub(r"^(feed|webcals?):(//)?", "https://", text, flags=re.IGNORECASE)
    if found := re.match(r"(https?)://", text, re.IGNORECASE):
        text = found[0].lower() + text[found.end():]
    elif re.match(r"[a-z][a-z0-9+.-]*://", text, re.IGNORECASE):
        return ""
    else:
        here = re.match(r"(localhost|127\.0\.0\.1|\[::1\])(:\d+)?([/?#]|$)", text, re.IGNORECASE)
        text = ("http://" if here else "https://") + text
        if not here and "." not in QUrl(text).host():
            return ""
    return text if QUrl(text).host() and not re.search(r"\s", text) else ""


def _source_from(v: dict) -> tuple[dict, str, str | None] | None:
    text = lambda key: str(v.get(key) or "").strip()  # noqa: E731
    kind = v.get("kind") if v.get("kind") in [k for k, _t, _d in KINDS] else "feed"
    name = text("name")
    if kind == "feed":
        url = text("feed_url")
        url = web_address(url) or (url if "://" in url else "")  # (another kind of address: as it is)
        return ({"kind": "feed", "url": url}, name, None) if url else None
    if kind == "github":
        query = v.get("github_query") if v.get("github_query") in GITHUB else next(iter(GITHUB))
        return {"kind": "github", "query": query, "named": True}, name or GITHUB[query][0], None
    if kind == "json":
        url = web_address(text("json_url"))
        if not url:
            return None
        live = {"kind": "json", "url": url, "items": text("json_items"), "title": text("json_title") or "title",
                "link": text("json_link") or "url",
                "auth": v.get("json_auth") if v.get("json_auth") in ("token", "none") else "browser"}
        token = None
        if live["auth"] == "token":
            live["header"] = text("json_header") or "Authorization"
            token = text("json_token") or None
            if token is None:
                return None
        return live, name, token
    if kind == "calendar":
        url = web_address(text("calendar_url"))
        return ({"kind": "calendar", "url": url}, name, None) if url else None
    if kind == "repos":
        return {"kind": "repos", "root": text("repos_root")}, name or "Repo Radar", None
    if kind == "linear":
        # (auth "token": the folder's menu has Set Token…, and deleting it takes the key out of the Keychain)
        return {"kind": "linear", "url": "https://linear.app", "auth": "token"}, name or "Linear", \
            text("linear_token") or None
    if kind == "jira":
        site, email = jira_site(text("jira_site")), text("jira_email")
        if not site or "@" not in email:
            return None
        live = {"kind": "jira", "url": site, "site": site, "email": email, "auth": "token"}
        if text("jira_jql") and text("jira_jql") != JIRA_DEFAULT_JQL:
            live["jql"] = text("jira_jql")
        return live, name or "Jira", text("jira_token") or None
    url, selector = web_address(text("page_url")), text("page_selector")
    if not url or not selector:
        return None
    return {"kind": "page", "url": url, "selector": selector}, name, None


def live_sections(preset: dict | None = None) -> list[dict]:
    """The New Live Folder form (forms.py): as LiveFolderDialog has it, natively. Each kind's fields show while
    it's chosen."""
    p = preset or {}
    kind = p.get("kind") if p.get("kind") in [k for k, _t, _d in KINDS] else "feed"
    when = lambda *kinds: {"id": "kind", "is": list(kinds)}  # noqa: E731
    given = lambda k, key, default="": p.get(key, default) if kind == k else default  # noqa: E731
    auth = given("json", "auth") if given("json", "auth") in ("token", "none") else "browser"
    return [
        forms.section(
            {"id": "kind", "kind": "menu", "label": "Follow", "value": kind,
             "options": [{"value": k, "label": t} for k, t, _d in KINDS]},
            *[{"kind": "hint", "text": d, "shown_when": when(k)} for k, _t, d in KINDS]),
        forms.section(
            {"id": "feed_url", "kind": "text", "label": "Address", "value": given("feed", "url"),
             "placeholder": "https://example.com/feed.xml, example.com, or a GitHub repo", "shown_when": when("feed")},
            {"id": "github_query", "kind": "menu", "label": "Show", "shown_when": when("github"),
             "value": given("github", "query") if given("github", "query") in GITHUB else next(iter(GITHUB)),
             "options": [{"value": key, "label": "Everything, in sub-folders" if key == "overview" else name}
                         for key, (name, _args) in GITHUB.items()]},
            {"id": "json_url", "kind": "text", "label": "API address", "value": given("json", "url"),
             "placeholder": "http://localhost:8000/api/announcements/", "shown_when": when("json")},
            {"id": "json_items", "kind": "text", "label": "List is at", "value": given("json", "items"),
             "placeholder": "results (blank if the answer is the list)", "shown_when": when("json")},
            {"id": "json_title", "kind": "text", "label": "Title field", "value": given("json", "title", "title"),
             "shown_when": when("json")},
            {"id": "json_link", "kind": "text", "label": "Link", "value": given("json", "link", "url"),
             "shown_when": when("json")},
            {"kind": "hint", "shown_when": when("json"), "text": "A field name (url, links.html), or an address with "
             "fields in braces: https://app.example/items/{id}/"},
            {"id": "json_auth", "kind": "menu", "label": "Sign in with", "value": auth, "shown_when": when("json"),
             "options": [{"value": "browser", "label": "My login in this browser (cookies)"},
                         {"value": "token", "label": "A token (kept in the Keychain)"},
                         {"value": "none", "label": "Nothing (a public address)"}]},
            {"id": "json_header", "kind": "text", "label": "Header", "value": given("json", "header", "Authorization"),
             "shown_when": when("json"), "enabled_when": {"id": "json_auth", "is": ["token"]}},
            {"id": "json_token", "kind": "secret", "label": "Token", "shown_when": when("json"),
             "placeholder": "Goes straight to the Keychain", "enabled_when": {"id": "json_auth", "is": ["token"]}},
            {"id": "page_url", "kind": "text", "label": "Page", "value": given("page", "url"),
             "placeholder": "https://app.example/dashboard", "shown_when": when("page")},
            {"id": "page_selector", "kind": "text", "label": "Links matching", "value": given("page", "selector"),
             "placeholder": "main a.item-title", "shown_when": when("page")},
            {"kind": "hint", "shown_when": when("page"),
             "text": "Read with the logins of the Space it's in, a few seconds after the page loads. To find a "
                     "selector, right-click a link and choose Inspect."},
            {"id": "calendar_url", "kind": "text", "label": "Calendar feed", "value": given("calendar", "url"),
             "placeholder": "https://app.example/calendar.ics", "shown_when": when("calendar")},
            {"kind": "hint", "text": "The next 60 days, soonest first.", "shown_when": when("calendar")},
            {"id": "repos_root", "kind": "text", "label": "Repos folder",
             "value": given("repos", "root") or "~/projects/GitHub", "shown_when": when("repos")},
            {"kind": "hint", "text": "Each item opens the repo on GitHub.", "shown_when": when("repos")},
            {"id": "linear_token", "kind": "secret", "label": "API key", "shown_when": when("linear"),
             "placeholder": "Kept in the Keychain" if kind == "linear" and p else "lin_api_…"},
            {"kind": "hint", "shown_when": when("linear"),
             "text": "Linear → Settings → Security & access → Personal API keys. Kept in the Keychain."},
            {"id": "jira_site", "kind": "text", "label": "Site", "value": given("jira", "site"),
             "placeholder": "your-team.atlassian.net", "shown_when": when("jira")},
            {"id": "jira_email", "kind": "text", "label": "Email", "value": given("jira", "email"),
             "shown_when": when("jira")},
            {"id": "jira_token", "kind": "secret", "label": "API token", "shown_when": when("jira"),
             "placeholder": "Kept in the Keychain" if kind == "jira" and p else "From id.atlassian.com"},
            {"id": "jira_jql", "kind": "text", "label": "Search (JQL)", "value": given("jira", "jql", JIRA_DEFAULT_JQL),
             "shown_when": when("jira")},
            {"kind": "hint", "shown_when": when("jira"),
             "text": "The token's from id.atlassian.com → Security → API tokens, kept in the Keychain."}),
        forms.section(
            {"id": "refresh", "kind": "menu", "label": "Refresh", "value": str(refresh_minutes(p)),
             "options": [{"value": str(m), "label": every(m)} for m in REFRESH_CHOICES]},
            {"id": "limit", "kind": "menu", "label": "Show at most", "value": str(item_limit(p)),
             "options": [{"value": str(n), "label": f"{n} items"} for n in LIMIT_CHOICES]},
            footer="For a folder of sub-folders, at most that many in each."),
        forms.section({"id": "name", "kind": "text", "label": "Folder name", "value": p.get("name", ""),
                       "placeholder": "Optional"}),
    ]


class LiveFoldersFeature(Feature):
    """Live Folders: pinned folders that fill themselves from a feed or GitHub, refreshed every half hour (or as often as each is set to), new
    items bold with a count on the folder until you open them."""
    name = "live_folders"

    def __init__(self, window):
        super().__init__(window)
        self.folders = LiveFolders(window)

    def shutdown(self):
        self.folders.shutdown()

    def _refresh(self, folder):
        window = self.window
        self.folders.refresh(folder, lambda error: window.toast(
            f"Couldn't update “{folder.name}”: {error}" if error else f"“{folder.name}” is up to date"))

    # --- Making them -------------------------------------------------------------------------------------

    def new_live_folder(self, preset=None):
        window = self.window
        form = forms.open_form(window, "New Live Folder", live_sections(preset),
                               [{"id": "cancel", "label": "Cancel", "role": "cancel"},
                                {"id": "create", "label": "Create", "role": "default"}],
                               lambda _, values: self._made(live_from(values)), width=540, height=620)
        if form is not None:
            return form
        dialog = LiveFolderDialog(window, preset)
        while True:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            result = dialog.result_live()
            if result is not None:
                break
            window.toast("Fill in the address (and a token, if you chose one)")
        self._made(result)

    def _made(self, result):
        if result is None:
            return "Fill in the address (and a token, if you chose one)."  # (the form says so, and stays open)
        live, name, token = result
        if live.get("kind") in ("linear", "jira") and not token:
            return "Paste its API key or token: it's how it signs in."
        if name:
            live["named"] = True
        name = name or (feed_name(live["url"]) if live.get("url") else "Live Folder")
        self.create_live_folder(live, name[:40], token)  # (as long as Edit keeps it: else cut there, later)
        return None

    # What a Live Folder follows: changed, its items are some other feed's, and go (the rest it keeps: what you've
    # seen, when it last looked)
    SOURCE_KEYS = ("kind", "url", "query", "items", "title", "link", "selector", "root", "auth", "header", "site",
                   "email", "jql")

    def edit_live_folder(self, folder):
        """The folder's settings, in the New Live Folder form, filled in as they are; saved, it follows what's
        there now. (A token folder's token is kept unless a new one's typed.)"""
        window = self.window
        preset = {**folder.live, "name": folder.name if folder.live.get("named") else ""}
        had_token = folder.live.get("auth") == "token"
        form = forms.open_form(window, f"Edit “{folder.name}”", live_sections(preset),
                               [{"id": "cancel", "label": "Cancel", "role": "cancel"},
                                {"id": "save", "label": "Save", "role": "default"}],
                               lambda _, values: self._edited(folder, values, had_token), width=540, height=620)
        if form is not None:
            return form
        dialog = LiveFolderDialog(window, preset, f"Edit “{folder.name}”", "Save")
        while True:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            problem = self._edited(folder, dialog.values(), had_token)
            if problem is None:
                return None
            window.toast(problem)

    def _edited(self, folder, values, had_token=False):
        """The edit form's values put into `folder`: None, or what's missing (the form says so, and stays open)."""
        window = self.window
        if window.store.locate(folder) is None:
            return None  # (deleted while the form was open)
        values = dict(values)
        keep_token = had_token and values.get("json_auth") == "token" and not str(values.get("json_token") or "").strip()
        # (Linear's and Jira's: left blank, the one in the Keychain stays, unless it now goes somewhere else: below)
        if keep_token:
            values["json_token"] = "kept"  # (the one in the Keychain stays: live_from only wants to see there's one)
        result = live_from(values)
        if result is None:
            return "Fill in the address (and a token, if you chose one)."
        live, name, token = result
        if keep_token:
            token = None
        old = folder.live
        if had_token and live.get("auth") == "token" and not token and reaches(old) != reaches(live):
            # (another site, or another kind: the token kept was for where it went before, and was sent here)
            return "It reaches another site now: paste its token for there too."
        same_source = all(source_value(old, k) == source_value(live, k) for k in self.SOURCE_KEYS)
        kept = {k: v for k, v in old.items() if k not in self.SOURCE_KEYS and k not in ("named", "refresh", "limit")} if same_source else {}
        folder.live = {**kept, **live}
        if name:
            folder.name = name[:40]
            folder.live["named"] = True
        if not same_source:
            # (another feed's items, not this one's: the old ones go, and the refresh fills it again)
            current = window.current_tab
            on_screen = [current, *(window.store.split_here(current) or [])] if current is not None else []
            gone = list(walk_tabs(folder.children))
            for tab in gone:
                window.store.remove_from_split(tab)
                window._remove_view(tab)
            folder.children = []
            if current is not None and any(current is t for t in gone):
                window._activate_fallback()  # (you were reading one of them: not a blank page on a tab that's gone)
            elif any(t is s for t in gone for s in on_screen):
                window._relayout_split()
        self.folders.changed(folder)  # (a refresh still out answers for the old settings)
        if old.get("auth") == "token" and live.get("auth") != "token":
            keychain.delete(token_account(folder))  # (signing in with cookies now: the token goes from the Keychain)
        if token and not self.set_token(folder, token):
            window.toast("Couldn't keep the token in the Keychain: set it from the folder's menu")
        allow_here(folder)  # (set up here, now)
        window.store._changed()
        self._refresh(folder)
        return None

    def create_live_folder(self, live, name, token=None):
        window = self.window
        folder = window.store.add_folder(window.store.active_space, name)
        folder.live = live
        allow_here(folder)  # (set up here: it may run git in its folder, or send its token to its site)
        if token and not self.set_token(folder, token):  # into the Keychain, never the session file
            window.toast("Couldn't keep the token in the Keychain: set it from the folder's menu")
        window.store._changed()
        window.toast(f"Filling “{name}”…")
        self._refresh(folder)

    def add_github_folder(self):
        """One Live Folder for all your GitHub: reviews asked of you, your PRs, your issues, and a sub-folder
        for each of your repos with open issues or pull requests (read with the gh CLI)."""
        existing = next((f for f in self.folders.folders() if f.live.get("kind") == "github"
                         and f.live.get("query") == "overview"), None)
        if existing is not None:
            self.window.toast(f"You have one already: “{existing.name}”")
            return
        self.create_live_folder({"kind": "github", "query": "overview", "named": True}, "GitHub")

    def follow_releases(self, owner, repo):
        """A Live Folder of a GitHub repo's releases (from ⌘T on any page of the repo)."""
        self.create_live_folder({"kind": "feed", "url": f"https://github.com/{owner}/{repo}", "named": True},
                                f"{repo} Releases")

    def settings_pages(self):
        return [("live", "ph.lightning", "Live Folders", self.guide_page, "air")]

    def guide_page(self, settings):
        """Settings → Live Folders: what each kind follows and how to set one up."""
        from PyQt6.QtWidgets import QPushButton
        intro = settings._row(
            "Folders that fill themselves", "A Live Folder sits with your pinned tabs and keeps itself up to date: it "
            "refreshes when it's made and every half hour (right-click it → Refresh to do it now), new items get a "
            "dot until you open them, and tabs you've opened from it stay open. It's made in the Space you're in.",
            None)
        rows = [intro]
        from .downloads import install_hint
        filled = {"install": install_hint("gh"), "vault": for_here("in the Keychain")}
        for kind, title, says in KINDS:
            how, examples = GUIDE[kind]
            button = QPushButton("New…")
            # (on the browser window, in front: the new folder shows in its sidebar)
            button.clicked.connect(lambda _=False, k=kind: (self.window.bring_to_front(),
                                                            self.new_live_folder({"kind": k})))
            rows.append(settings._row(title, f"{says}\n\nHow: {how.format(**filled)}\n\nFor example: {examples}",
                                      button))
        note = settings._row(
            "From another computer", "Live Folders come along with Sync. Repo Radar folders, and ones that sign in "
            "with a token, wait until you choose “Use on This Computer…” from their menu, so another computer's "
            "settings can't run git in a folder here or send your token somewhere new.", None)
        return settings._stack(settings._card(rows), settings._card([note]))

    def commands(self):
        cmds = [("New Live Folder (Feed or GitHub)", "ph.rss", self.new_live_folder),
                ("Add GitHub Folder (PRs, Issues, Repos)", "ph.github-logo", self.add_github_folder)]
        tab = self.window.current_tab
        repo = github_repo(tab.url) if tab is not None else None
        if repo:
            cmds.append((f"Follow Releases of {repo[0]}/{repo[1]}", "ph.rss", lambda: self.follow_releases(*repo)))
        return cmds

    # --- Tokens (kept in the Keychain, never the session file) ---------------------------------------------

    def set_token(self, folder, token) -> bool:
        return bool(token) and keychain.store(token_account(folder), token)

    def _ask_token(self, folder):
        window = self.window
        site = token_goes_to(folder.live)
        def given(token):
            if not token.strip():
                return
            if self.set_token(folder, token.strip()):
                allow_here(folder)
                self._refresh(folder)
            else:
                window.toast("Couldn't keep the token in the Keychain")
        prompts.ask_text(window, "Set Token", f"Token for “{folder.name}”, sent to {site} ({for_here('kept in the Keychain')}):",
                         given, action="Save", secret=True)

    def folder_deleted(self, folder):
        if folder.live and folder.live.get("auth") == "token":
            keychain.delete(token_account(folder))  # nothing left behind in the Keychain

    # --- Seen and unseen ---------------------------------------------------------------------------------

    def tab_shown(self, tab):
        if tab is None or not tab.fresh:
            return
        window = self.window
        folder = window.store.live_folder_of(tab)  # opening a new item clears its dot
        if folder is not None:
            mark_seen(folder, tab)
            tab.changed.emit()
            window.sidebar.refresh_folder(folder)
            holder = window.store.folder_of(tab)
            if holder is not folder:  # (and the count on the sub-folder it's in)
                window.sidebar.refresh_folder(holder)
            window.store.schedule_save()

    def _mark_seen(self, live, folder):
        for tab in walk_tabs(folder.children):
            if tab.fresh:
                mark_seen(live, tab)
                tab.changed.emit()
        self.window.store._changed()

    # --- Their menus -------------------------------------------------------------------------------------

    def own_folder_menu(self, folder, pos):
        """One of a Live Folder's sub-folders: it's the Live Folder's to change."""
        window = self.window
        parent = window.store.live_folder_of(folder)
        if parent is None:
            return None
        menu = window._menu()
        window._act(menu, "ph.folder" if folder.expanded else "ph.folder-open",
                    "Collapse" if folder.expanded else "Expand", lambda: window.toggle_folder(folder))
        window._act(menu, "ph.list-bullets", "Copy Links", lambda: window.copy_links(walk_tabs(folder.children)))
        window._act(menu, "ph.checks", "Mark All as Seen", lambda: self._mark_seen(parent, folder))
        window._act(menu, "ph.arrows-clockwise", f"Refresh “{parent.name}”", lambda: self._refresh(parent))
        menu.exec(pos)
        return True

    def folder_menu(self, menu, folder):
        if not folder.live:
            return
        window = self.window
        window._act(menu, "ph.pencil-simple", "Edit Live Folder…", lambda: self.edit_live_folder(folder))
        window._act(menu, "ph.arrows-clockwise", "Refresh Now", lambda: self._refresh(folder))
        window._act(menu, "ph.checks", "Mark All as Seen", lambda: self._mark_seen(folder, folder))
        if folder.live.get("auth") == "token":
            window._act(menu, "ph.key", "Set Token…", lambda: self._ask_token(folder))
        if not allowed_here(folder):
            window._act(menu, "ph.check-circle", "Use on This Computer…", lambda: self._use_here(folder))

    def _use_here(self, folder):
        """A folder set up on another computer (through Sync) that runs git or sends a token: only once you say."""
        live = folder.live
        if live.get("kind") == "repos":
            question = (f"Look for changes in the git repos in {live.get('root') or DEFAULT_ROOT}?\n\nA repo's own "
                        "settings can make git run programs on this computer, so only say yes to a folder you trust.")
        else:
            question = (f"Send this folder's token from the Keychain to {token_goes_to(live)}?\n\n"
                        "It was set up, or changed, on another computer.")
        def yes():
            allow_here(folder)
            self._refresh(folder)
        prompts.confirm(self.window, f"Use “{folder.name}” on This Computer", question, yes, action="Use Here")


FEATURE = LiveFoldersFeature

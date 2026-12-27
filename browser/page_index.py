# "Pages you've read": search the text of pages you've visited, not just their titles.
#
# A few seconds after a page finishes loading in a tab, its readable text (up to 30,000 characters)
# goes into a SQLite full-text index in your data folder. Type in ⌘T and matching pages show up
# with the words around your match, even when the title doesn't mention them ("that article about
# sourdough hydration"). Everything stays on this Mac.
#
# Not indexed: private windows, pages with a password field, non-web pages, and sites you've told it
# to skip. Banks, health records and mail are skipped too, from the start (DEFAULT_SKIP: Settings →
# Privacy → Excluded Sites lists them, and any can be let back in). Clearing history clears the index;
# Settings → Privacy can turn it off. It keeps the 5,000 most recently read pages, each with when you
# last read it.
#
# With Claude, ⌘T can also answer a question from them: "Ask Claude About Pages You've Read" finds the
# best few, gives Claude the parts around your words, and links its [1], [2] citations to the pages.
# Only those pages are linked: a link the answer makes up itself (the pages' text could ask for one)
# keeps its words, not its address.

import queue
import re
import sqlite3
import threading
import time
import unicodedata
from contextlib import closing
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, QUrl

from . import storage, webengine
from .models import display_host
from .timefmt import portable

WORLD = webengine.OURS
SETTING = "page_index"
SKIP_SETTING = "page_index_skip"
UNSKIP_SETTING = "page_index_unskipped"  # (defaults you've let back in)
PASSAGE_CHARS = 2_500  # of each page, around your words, for Claude
ASK_PAGES = 5
# Kept out from the start: what a bank, a health record or your mail says is nobody's search result. A site and its
# subdomains; "mail.*" is any site's mail. (Hand-kept, so not every bank: Settings → Privacy adds more.)
DEFAULT_SKIP = [
    # Mail
    "mail.*", "webmail.*", "outlook.live.com", "outlook.office.com", "outlook.office365.com", "proton.me",
    "fastmail.com", "mail.yahoo.com", "icloud.com", "hey.com",
    # Banks, cards, payments and investing
    "onlinebanking.*", "netbanking.*", "chase.com", "bankofamerica.com", "wellsfargo.com", "citi.com",
    "capitalone.com", "usbank.com", "pnc.com", "truist.com", "ally.com", "sofi.com", "discover.com",
    "americanexpress.com", "schwab.com", "fidelity.com", "vanguard.com", "robinhood.com", "etrade.com",
    "paypal.com", "venmo.com", "wise.com", "revolut.com", "monzo.com", "chime.com", "mint.intuit.com",
    "barclays.co.uk", "hsbc.com", "hsbc.co.uk", "lloydsbank.co.uk", "natwest.com", "santander.co.uk", "td.com",
    "rbcroyalbank.com", "scotiabank.com", "commbank.com.au",
    # Health
    "mychart.*", "kp.org", "myhealth.va.gov", "healthcare.gov", "zocdoc.com", "onemedical.com", "teladoc.com",
    "followmyhealth.com", "cvs.com", "walgreens.com", "goodrx.com", "23andme.com", "ancestry.com", "nhs.uk",
]
MAX_CHARS = 30_000
MAX_PAGES = 5_000
SETTLE_MS = 3_000

READ = r"""
(() => {
  if (document.querySelector('input[type=password]')) return null;  // a sign-in page: keep it out
  const clean = (root) => {
    if (!root) return '';
    const copy = root.cloneNode(true);
    copy.querySelectorAll('script, style, noscript, svg, nav, footer, iframe, form, [aria-hidden=true]').forEach((e) => e.remove());
    // textContent runs paragraphs together ("end.Next"): mark where each block ends
    copy.querySelectorAll('p, div, li, h1, h2, h3, h4, h5, h6, br, tr, td, th, dt, dd, blockquote, pre, section, article')
      .forEach((e) => e.append('\n'));
    return copy.textContent.replace(/[ \t]+/g, ' ').replace(/\s*\n\s*/g, '\n').trim();
  };
  const main = clean(document.querySelector('article, main, [role=main]'));
  return (main.length > 500 ? main : clean(document.body)).slice(0, %d);
})()
""" % MAX_CHARS

SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS pages USING fts5(url UNINDEXED, title, body, visited UNINDEXED,
                                                    tokenize = 'porter unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS seen (url TEXT PRIMARY KEY, before BLOB, before_at REAL, now BLOB, now_at REAL);
"""


def fts_query(text: str) -> str | None:
    """A safe FTS5 query from what you typed: every word must appear; the last one can be a prefix."""
    words = re.findall(r"[\w']+", text.lower())
    words = [w.strip("'") for w in words if w.strip("'")]
    if not words:
        return None
    parts = [f'"{w}"' for w in words[:-1]] + [f'"{words[-1]}"*' if len(words[-1]) >= 2 else f'"{words[-1]}"']
    return " ".join(parts)


def matches_site(host: str, entry: str) -> bool:
    """A host is one of the list's: the site or one of its subdomains, or for "mail.*", any site's mail."""
    host = host.lower().removeprefix("www.")
    if entry.endswith(".*"):
        return host.startswith(entry[:-1])
    return host == entry or host.endswith("." + entry)


def indexable(url: str, skip: list[str]) -> bool:
    q = QUrl(url)
    if q.scheme() not in ("http", "https"):
        return False
    return not any(matches_site(q.host(), s) for s in skip)


def skipped_sites(settings) -> list[str]:
    """Every site kept out: the defaults you haven't let back in, then your own."""
    back = set(settings.get(UNSKIP_SETTING, []))
    return [s for s in DEFAULT_SKIP if s not in back] + [s for s in settings.get(SKIP_SETTING, []) if s not in back]


def excluded(settings) -> list[tuple[str, bool]]:
    """For Settings: (site, whether it's one of the defaults), yours first."""
    back = set(settings.get(UNSKIP_SETTING, []))
    return ([(s, False) for s in settings.get(SKIP_SETTING, []) if s not in DEFAULT_SKIP]
            + [(s, True) for s in DEFAULT_SKIP if s not in back])


def unskip(settings, entry: str):
    """Let a site's pages back in (yours comes off your list; a default is remembered as let back in)."""
    if entry in settings.get(SKIP_SETTING, []):
        settings[SKIP_SETTING].remove(entry)
    if entry in DEFAULT_SKIP and entry not in settings.setdefault(UNSKIP_SETTING, []):
        settings[UNSKIP_SETTING].append(entry)


def read_on(visited, now=None) -> str:
    """"Read today", "Read yesterday", "Read Oct 3" (with the year when it isn't this one); "" if unknown."""
    if not isinstance(visited, (int, float)):
        return ""
    now = time.time() if now is None else now
    day, today = time.localtime(visited), time.localtime(now)
    if day[:3] == today[:3]:
        return "Read today"
    if day[:3] == time.localtime(now - 86_400)[:3]:
        return "Read yesterday"
    return "Read " + time.strftime(portable("%b %-d" if day.tm_year == today.tm_year else "%b %-d, %Y"), day)


# --- Asking about them -----------------------------------------------------------------------------------

LITTLE_WORDS = {"a", "an", "the", "and", "or", "but", "of", "to", "in", "on", "at", "for", "with", "from", "by",
                "about", "as", "is", "are", "was", "were", "be", "been", "it", "its", "that", "this", "these", "those",
                "what", "which", "who", "whom", "why", "how", "when", "where", "did", "do", "does", "i", "me", "my",
                "you", "your", "we", "our", "they", "their", "he", "she", "his", "her", "read", "say", "said", "says",
                "tell", "can", "could", "should", "would", "will", "any", "some", "there", "page", "pages", "article"}


def question_words(text: str) -> list[str]:
    """The words worth looking for in a question (not "what did I read about")."""
    words = [w.strip("'") for w in re.findall(r"[\w']+", text.lower())]
    return list(dict.fromkeys(w for w in words if w and w not in LITTLE_WORDS and len(w) > 1))


def _folded(text: str) -> str:
    """Without capitals or accents, as the index has its words, each letter still in its place."""
    return text.lower() if text.isascii() else "".join((unicodedata.normalize("NFD", c)[0].lower() or c)[0] for c in text)


def _stem(word: str) -> str:
    if len(word) <= 4:
        return word
    stem = re.sub(r"(ies|ied|ing|ed|es|e|s|y|i)$", "", word)
    return re.sub(r"([bdgmnprt])\1$", r"\1", stem) if stem != word else word  # ("running", "runs")


def _first_at(text: str, word: str) -> int:
    """Where a word is, or another form of it: "studies" was found by "study", and the wrong part of the page sent."""
    word = _folded(word)
    if (at := text.find(word)) >= 0:
        return at
    found = re.search(rf"\b{re.escape(_stem(word))}\w{{0,4}}\b", text)
    return found.start() if found else -1


def excerpt(body: str, words: list[str], size: int = PASSAGE_CHARS) -> str:
    """Up to `size` characters of a page: the parts around the first place each word appears (the start, if
    none do)."""
    body = " ".join(body.split())
    lower = _folded(body)
    hits = sorted(p for p in (_first_at(lower, w) for w in words) if p >= 0)
    if not hits:
        return body[:size]
    share = size // len(hits)
    spans = []
    for at in hits:
        start = max(0, at - share // 3)
        end = min(len(body), start + share)
        if spans and start <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(spans[-1][1], end))
        else:
            spans.append((start, end))
    text = " … ".join(body[a:b] for a, b in spans)
    return text[:size]


def _as_text(text: str) -> str:
    """Page text inside a <page> block: it can't end the block and start talking as us."""
    return re.sub(r"</?\s*page\s*>", "[page]", text, flags=re.IGNORECASE)


def ask_prompt(question: str, passages: list[dict]) -> str:
    blocks = []
    for n, p in enumerate(passages, 1):
        when = read_on(p.get("visited"))
        blocks.append(f"<page>\n[{n}] Title: {_as_text(p['title'] or '')}\nURL: {p['url']}\n"
                      f"{when}\n\n{_as_text(p['text'])}\n</page>")
    return ("\n\n".join(blocks) + "\n\nThose are parts of pages I've read in my browser, numbered. Answer the "
            "question below from them, in under 200 words, using Markdown where it helps. After each thing you "
            "take from a page, cite it by its number in square brackets, like [2]. Don't write links or "
            "addresses yourself. If the pages don't answer it, say so in a sentence.\n\nQuestion: " + question)


def _md_url(url: str) -> str:
    return url.replace(" ", "%20").replace("(", "%28").replace(")", "%29")


def cite(answer: str, passages: list[dict]) -> str:
    """The answer with its [n] citations linked to those pages, any other link reduced to its words, and the
    pages listed under it."""
    sources = [p["url"] for p in passages]
    answer = re.sub(r"\[([^\]]*)\]\(([^)]*)\)",
                    lambda m: m.group(0) if m.group(2) in sources else m.group(1), answer)
    # Nor any other way a link gets into Markdown: a definition for a reference-style one ("[x]: https://…"), an
    # address in <…>, a bare address (turned into links by themselves), raw HTML. A page asking Claude to write one
    # (with what else it was told in it) had a link for you to click
    answer = re.sub(r"(?m)^\s{0,3}\[[^\]]+\]:\s*\S+.*$", "", answer)
    answer = answer.replace("<", "&lt;")
    answer = re.sub(r"(?<![(\w])(https?|www)(:/|\.)", lambda m: m.group(1) + "\u2060" + m.group(2), answer)

    def link(m):
        n = int(m.group(1))
        return f"[{n}]({_md_url(sources[n - 1])})" if 1 <= n <= len(sources) else m.group(0)
    answer = re.sub(r"\[(\d{1,2})\](?!\()", link, answer)
    listed = []
    for n, p in enumerate(passages, 1):
        title = " ".join(re.sub(r"[\[\]]", "", p["title"] or display_host(p["url"])).split()).replace("<", "&lt;")
        when = read_on(p.get("visited"))
        listed.append(f"{n}. [{title}]({_md_url(p['url'])})" + (f" · {when}" if when else ""))
    return answer + "\n\n**Sources**\n\n" + "\n".join(listed)


class PageIndex(QObject):
    def __init__(self, browser, path=None, parent=None):
        super().__init__(parent if parent is not None else browser)
        self.browser = browser
        self.path = path or storage.data_dir() / "pages.db"
        self._read = None  # the main thread's connection, for searching
        for _ in range(2):
            try:
                self._set_up()
                break
            except sqlite3.OperationalError:
                break  # (locked, or a full disk)
            except sqlite3.DatabaseError:  # (damaged past reading: it only ever held what can be read again)
                for end in ("", "-wal", "-shm"):
                    Path(f"{self.path}{end}").unlink(missing_ok=True)
            except OSError:
                break
        self._writes = queue.Queue()
        self._writer = threading.Thread(target=self._write_loop, daemon=True)
        self._writer.start()
        # Pages kept from sites that are skipped now (the defaults, new to an index from before them): gone
        self._writes.put(("forget_sites", skipped_sites(self.settings)))

    def _set_up(self):
        # Once, here, before the writer starts: two connections switching the journal mode at the same moment would make
        # one of them fail
        with closing(sqlite3.connect(str(self.path), timeout=5)) as setup:
            setup.execute("PRAGMA journal_mode=WAL")
            setup.executescript(SCHEMA)
            # (what's deleted goes from the word index too, not only the text: SQLite 3.42 and later)
            if sqlite3.sqlite_version_info >= (3, 42):
                setup.execute("INSERT INTO pages(pages, rank) VALUES('secure-delete', 1)")
                setup.commit()

    @property
    def settings(self):
        return self.browser.store.settings

    @property
    def enabled(self) -> bool:
        return self.settings.get(SETTING, True)

    def _connect(self):
        connection = sqlite3.connect(str(self.path), timeout=5)
        # (a page taken out, or a site kept out, is overwritten on the disk, not just let go of: its text stayed in the
        # file's free space, readable, till it happened to be used again)
        connection.execute("PRAGMA secure_delete=ON")
        return connection

    # --- Reading pages ----------------------------------------------------------------------------

    def page_loaded(self, tab, ok):
        """A tab finished loading: read it once it has settled."""
        if not ok or not self.enabled or not indexable(tab.url, skipped_sites(self.settings)):
            return
        url = tab.url
        when = self._generation
        QTimer.singleShot(SETTLE_MS, lambda: self._read_page(tab, url, when))

    def page_changed(self, tab):
        """A page went to another without loading one, and has had its moment to settle (window._changed_itself)."""
        self._read_page(tab, tab.url)

    def _still_wanted(self, url, when) -> bool:
        """Asked again as it's read and as it's kept: in the seconds since the page loaded, its site may have been
        kept out, history cleared, or page search turned off (and the page was kept anyway, after them)."""
        return when == self._generation and self.enabled and indexable(url, skipped_sites(self.settings))

    def _read_page(self, tab, url, when=None):
        view = tab.view
        if not hasattr(view, "page") or view.url().toString() != url or view.page().profile().isOffTheRecord():
            return
        if not self._still_wanted(url, self._generation if when is None else when):
            return
        when = self._generation if when is None else when
        view.page().runJavaScript(READ, WORLD, lambda text, t=tab, u=url, w=when: self._got(t, u, text, w))

    def _got(self, tab, url, text, when=None):
        if isinstance(text, str) and len(text) > 200 and self._still_wanted(url, self._generation if when is None
                                                                                    else when):
            self._writes.put(("add", url, tab.title or url, text))

    # --- Writing (on its own thread, so a big page never stalls the window) -------------------------

    def _write_loop(self):
        connection = None
        while True:
            job = self._writes.get()
            if job is None:
                break
            try:
                if connection is None:
                    connection = self._connect()
                    self._once_rebuilt(connection)
                if job[0] == "add":
                    _kind, url, title, text = job
                    with connection:
                        connection.execute("DELETE FROM pages WHERE url = ?", (url,))
                        connection.execute("INSERT INTO pages (url, title, body, visited) VALUES (?, ?, ?, ?)",
                                           (url, title, text, time.time()))
                        # Over the limit: drop the oldest (FTS5 tables don't do "NOT IN (… LIMIT n)" reliably)
                        if connection.execute("SELECT count(*) FROM pages").fetchone()[0] > MAX_PAGES:
                            cutoff = connection.execute("SELECT visited FROM pages ORDER BY visited DESC "
                                                        "LIMIT 1 OFFSET ?", (MAX_PAGES,)).fetchone()[0]
                            connection.execute("DELETE FROM pages WHERE visited <= ?", (cutoff,))
                elif job[0] == "forget_sites":
                    sites = job[1]
                    with connection:
                        rows = connection.execute("SELECT rowid, url FROM pages").fetchall()
                        gone = [r for r, u in rows if any(matches_site(QUrl(u).host(), s) for s in sites)]
                        connection.executemany("DELETE FROM pages WHERE rowid = ?", [(r,) for r in gone])
                        urls = connection.execute("SELECT url FROM seen").fetchall()
                        connection.executemany("DELETE FROM seen WHERE url = ?", [
                            u for u in urls if any(matches_site(QUrl(u[0]).host(), s) for s in sites)])
                elif job[0] == "seen":
                    if job[-1] != self._generation:
                        continue  # (history cleared since)
                    with connection:
                        connection.execute("INSERT OR REPLACE INTO seen VALUES (?, ?, ?, ?, ?)", job[1:-1])
                        connection.execute("DELETE FROM seen WHERE url IN (SELECT url FROM seen ORDER BY now_at DESC "
                                           "LIMIT -1 OFFSET ?)", (MAX_PAGES,))
                elif job[0] == "still_seen":
                    with connection:
                        connection.execute("UPDATE seen SET now_at = ? WHERE url = ?", (job[2], job[1]))
                elif job[0] == "forget_url":
                    with connection:
                        connection.execute("DELETE FROM pages WHERE url = ?", (job[1],))
                        connection.execute("DELETE FROM seen WHERE url = ?", (QUrl(job[1]).adjusted(
                            QUrl.UrlFormattingOption.RemoveFragment).toString(),))
                elif job[0] == "clear":
                    with connection:
                        connection.execute("DELETE FROM pages")
                        connection.execute("DELETE FROM seen")
                    connection.execute("VACUUM")
                if job[0] in ("forget_sites", "forget_url", "clear"):
                    # (nor left in the log beside it, where every page passes through)
                    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            except sqlite3.Error:
                pass  # a locked or damaged index loses a page, never the browser
        if connection is not None:
            connection.close()

    @staticmethod
    def _once_rebuilt(connection):
        """An index from before "secure-delete": the words of pages deleted then are still in it. Made again, once."""
        try:
            if connection.execute("PRAGMA user_version").fetchone()[0] < 1:
                with connection:
                    connection.execute("INSERT INTO pages(pages) VALUES('rebuild')")
                    connection.execute("PRAGMA user_version = 1")
                connection.execute("VACUUM")
        except sqlite3.Error:
            pass  # (tried again the next time Eclipse opens; what was asked for now still goes ahead)

    _generation = 0  # (one more each time what may be kept changes: pages read before that aren't)

    def clear(self):
        self._generation += 1
        self._writes.put(("clear",))

    def forget_url(self, url):
        self._writes.put(("forget_url", url))

    def skip_site(self, host):
        self._generation += 1
        host = host.lower().removeprefix("www.")
        skip = self.settings.setdefault(SKIP_SETTING, [])
        back = self.settings.get(UNSKIP_SETTING, [])
        if host in back:  # (one kept out from the start, let back in, and now out again: its pages went on being kept)
            back.remove(host)
            self.browser.store.schedule_save()
        if host and host not in skip:
            skip.append(host)
            self.browser.store.schedule_save()
        self._writes.put(("forget_sites", [host]))

    # --- What was on a page the last time (since.py): marks for its paragraphs, not their words ----------------------

    def seen(self, url) -> tuple:
        """(the visit before last's marks, when that was, the last's, when), or (None, 0, None, 0)."""
        try:
            if self._read is None:
                self._read = self._connect()
            return self._read.execute("SELECT before, before_at, now, now_at FROM seen WHERE url = ?",
                                      (url,)).fetchone() or (None, 0, None, 0)
        except sqlite3.Error:
            return None, 0, None, 0

    def keep_seen(self, url, before: bytes, before_at: float, now: bytes):
        self._writes.put(("seen", url, before, before_at, now, time.time(), self._generation))

    def still_seen(self, url):
        self._writes.put(("still_seen", url, time.time()))

    def texts(self, urls) -> dict[str, str]:
        """What's kept of these pages: {url: text}."""
        if not self.enabled or not urls:
            return {}
        try:
            if self._read is None:
                self._read = self._connect()
            return dict(self._read.execute(f"SELECT url, body FROM pages WHERE url IN ({', '.join('?' * len(urls))})",
                                           list(urls)).fetchall())
        except sqlite3.Error:
            return {}

    def shutdown(self):
        self._writes.put(None)
        self._writer.join(timeout=2)
        if self._read is not None:
            self._read.close()
            self._read = None

    # --- Searching ----------------------------------------------------------------------------------

    def search(self, text, limit=4) -> list[dict]:
        """[{url, title, snippet, host}] best matches first; [] when off or nothing matches."""
        query = fts_query(text)
        if not query or not self.enabled or len(text.strip()) < 3:
            return []
        try:
            if self._read is None:
                self._read = self._connect()
            rows = self._read.execute(
                "SELECT url, title, snippet(pages, 2, '', '', '…', 14), visited FROM pages WHERE pages MATCH ? "
                "ORDER BY bm25(pages, 0, 4.0, 1.0) LIMIT ?", (query, limit)).fetchall()
        except sqlite3.Error:
            return []
        return [{"url": u, "title": t, "snippet": " ".join(s.split()), "host": display_host(u),
                 "visited": v if isinstance(v, (int, float)) else None} for u, t, s, v in rows]

    def passages(self, question, limit=ASK_PAGES) -> list[dict]:
        """The pages that best answer a question, [{url, title, visited, text}], `text` being the parts around its
        words. Any of the words will do (a question's every word is on no page), the pages with more of them, and
        rarer ones, first."""
        words = question_words(question)
        if not words or not self.enabled:
            return []
        try:
            if self._read is None:
                self._read = self._connect()
            rows = self._read.execute(
                "SELECT url, title, body, visited FROM pages WHERE pages MATCH ? ORDER BY bm25(pages, 0, 4.0, 1.0) "
                "LIMIT ?", (" OR ".join(f'"{w}"' for w in words[:12]), limit)).fetchall()
        except sqlite3.Error:
            return []
        return [{"url": u, "title": t, "visited": v if isinstance(v, (int, float)) else None,
                 "text": excerpt(b or "", words)} for u, t, b, v in rows]

    def count(self) -> int:
        try:
            if self._read is None:
                self._read = self._connect()
            return self._read.execute("SELECT count(*) FROM pages").fetchone()[0]
        except sqlite3.Error:
            return 0


# --- Settings → Privacy → Excluded Sites… -------------------------------------------------------------------

def excluded_sites_form(parent, browser):
    """Excluded Sites as a native sheet (forms.py): the list, each removable, and a site to add; done on Done. Qt's
    dialog where it can't be."""
    from . import forms
    index, settings = browser.page_index, browser.store.settings

    def labeled():
        return {("Any site's " + site[:-2] + "." if site.endswith(".*") else site)
                + ("  (built in)" if built_in else ""): site for site, built_in in excluded(settings)}
    shown = labeled()

    def sections():
        return [forms.section({"kind": "hint", "text": "Pages on these sites are never kept for searching or asking "
                               "about. Banks, health records and mail are on the list from the start; remove one to "
                               "let its pages in."},
                              {"id": "sites", "kind": "list", "label": "", "value": list(shown),
                               "placeholder": "None", "remove_help": "Let its pages in"}),
                forms.section({"id": "new", "kind": "text", "label": "Exclude", "placeholder": "example.com"},
                              {"id": "add", "kind": "action", "label": "", "title": "Add Site"})]

    def added(form, _id, values):
        host = QUrl.fromUserInput(str(values.get("new", "")).strip()).host().lower().removeprefix("www.")
        if host:
            back = settings.get(UNSKIP_SETTING, [])
            if host in back:
                back.remove(host)  # (a default you'd let back in, kept out again)
            index.skip_site(host)
            kept = set(values.get("sites", []))  # (any taken out meanwhile stay out, till Done)
            shown.clear()
            shown.update(labeled())
            form.set({"new": "", "sites": [label for label, site in shown.items() if label in kept or site == host]})

    def done(_, values):
        kept = set(values.get("sites", []))
        for label, site in shown.items():
            if label not in kept:
                unskip(settings, site)
        browser.store.schedule_save()
    form = forms.open_form(browser, "Excluded Sites", sections(), [{"id": "cancel", "label": "Cancel", "role": "cancel"},
                                                                   {"id": "done", "label": "Done", "role": "default"}],
                           done, width=480, height=560, on_page=forms.native_page_of(parent), on_field=added)
    if form is None:
        excluded_sites_dialog(parent, browser)
    return form


def excluded_sites_dialog(parent, browser):
    """The sites whose pages are never kept: yours (from the shield menu, or added here) and the built-in banks,
    health and mail, each removable (Qt's dialog)."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                                 QListWidgetItem, QPushButton, QVBoxLayout)
    index, settings = browser.page_index, browser.store.settings
    dialog = QDialog(parent)
    dialog.setWindowTitle("Excluded Sites")
    v = QVBoxLayout(dialog)
    v.setContentsMargins(20, 18, 20, 16)
    about = QLabel("Pages on these sites are never kept for searching or asking about. Banks, health records and "
                   "mail are on the list from the start; remove one to let its pages in.")
    about.setWordWrap(True)
    about.setObjectName("Hint")
    about.setFixedWidth(420)
    v.addWidget(about)
    sites = QListWidget()
    sites.setMinimumHeight(280)
    v.addWidget(sites)

    def fill():
        sites.clear()
        for site, built_in in excluded(settings):
            label = "Any site's " + site[:-2] + "." if site.endswith(".*") else site
            item = QListWidgetItem(label + ("    (built in)" if built_in else ""))
            item.setData(Qt.ItemDataRole.UserRole, site)
            sites.addItem(item)

    def remove():
        for item in sites.selectedItems():
            unskip(settings, item.data(Qt.ItemDataRole.UserRole))
        browser.store.schedule_save()
        fill()

    def add():
        host, ok = QInputDialog.getText(dialog, "Exclude a Site", "Site (example.com; its subdomains too):")
        host = QUrl.fromUserInput(host.strip()).host().lower().removeprefix("www.") if ok and host.strip() else ""
        if host:
            back = settings.get(UNSKIP_SETTING, [])
            if host in back:
                back.remove(host)  # (a default you'd let back in, kept out again)
            index.skip_site(host)
            fill()

    row = QHBoxLayout()
    add_button, remove_button = QPushButton("Add…"), QPushButton("Remove")
    add_button.clicked.connect(add)
    remove_button.clicked.connect(remove)
    row.addWidget(add_button)
    row.addWidget(remove_button)
    row.addStretch(1)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    row.addWidget(buttons)
    v.addLayout(row)
    fill()
    dialog.exec()

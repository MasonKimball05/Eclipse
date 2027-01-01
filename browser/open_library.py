# Finding a book's details in Open Library, the Internet Archive's open catalog: by its ISBN, which is one edition exactly, or by
# its title, which gives a few to choose from, and then which of its editions you have. Only when you press Find or Add, and only what you typed is sent, with no cookies.

import json
import re

from PyQt6.QtCore import QUrl, QUrlQuery
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from .source_details import clean, line, person

HOST = "https://openlibrary.org"
LARGEST, MOST, EDITIONS = 3_000_000, 8, 200
_NTH = ("", "", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh", "twelfth")


def isbn_in(typed) -> str:
    """The ISBN that's typed, 10 or 13 digits and right by its own check digit, or ""."""
    found = re.sub(r"(?i)^\s*isbn(?:-1[03])?\s*:?\s*|[\s‐-―-]", "", typed).upper()
    if re.fullmatch(r"97[89]\d{10}", found):
        return found if sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(found)) % 10 == 0 else ""
    if re.fullmatch(r"\d{9}[\dX]", found):
        return found if sum((10 if d == "X" else int(d)) * (10 - i) for i, d in enumerate(found)) % 11 == 0 else ""
    return ""


def _book(title, subtitle, names, publisher, published) -> dict:
    year = re.search(r"\b(1[4-9]\d\d|20\d\d)\b", published if isinstance(published, str) else "")
    title, subtitle = line(title, 300), line(subtitle, 300)
    return clean({"kind": "book", "title": f"{title}: {subtitle}" if title and subtitle and subtitle.casefold() not in title.casefold() else title,
                  "authors": [who for name in names if isinstance(name, str) and (who := person(name))],
                  "publisher": publisher, "date": [int(year[1])] if year else []})


def _first(some):
    return some[0] if isinstance(some, list) and some and isinstance(some[0], str) else ""


def read_isbn(body) -> dict | None:
    """The one edition."""
    try:
        said = next(iter(json.loads(body).values()))
        names = [a.get("name") for a in said.get("authors", []) if isinstance(a, dict)]
        publishers = [p.get("name") for p in said.get("publishers", []) if isinstance(p, dict)]
        found = _book(said.get("title"), said.get("subtitle"), names, _first(publishers), said.get("publish_date"))
    except (ValueError, AttributeError, StopIteration, TypeError, RecursionError):
        return None
    return found if found["title"] else None


def edition_in(said) -> str:
    """Which it is, in "2nd ed." or "Third edition": "2". (Not the first: no style says so.)"""
    found = re.search(r"(?i)\b(\d{1,2})(?:st|nd|rd|th)?\.?\s+(?:\w+\.?\s+)?ed|\b([a-z]+)\s+(?:\w+\.?\s+)?ed", said if isinstance(said, str) else "")
    n = 0 if found is None else int(found[1]) if found[1] else _NTH.index(found[2].lower()) if found[2].lower() in _NTH[2:] else 0
    return str(n) if n > 1 else ""


def read_editions(body, book) -> list[dict]:
    """Every edition of a `book` the search gave, the newest first: as the book, with its own title, publisher, year and number."""
    out, seen = [], set()
    try:
        for one in json.loads(body)["entries"][:EDITIONS]:
            found = _book(one.get("title") or book["title"], one.get("subtitle"), [], _first(one.get("publishers")), one.get("publish_date"))
            key = (found["title"].casefold(), found["publisher"].casefold(), tuple(found["date"]), edition_in(one.get("edition_name")))
            if (found["publisher"] or found["date"]) and key not in seen:
                seen.add(key)
                out.append({**found, "authors": book["authors"], "edition": key[3]})
    except (ValueError, AttributeError, KeyError, TypeError, RecursionError):
        pass
    return sorted(out, key=lambda b: b["date"] or [0], reverse=True)


def read_search(body) -> list[dict]:
    """Books by that title, each as one of its editions has it. ("work" and "count": where its others are, and how many there are.)"""
    out, seen = [], []
    try:
        for work in json.loads(body)["docs"][:MOST]:
            some = (work.get("editions") or {}).get("docs") or [{}]
            names = work.get("author_name") if isinstance(work.get("author_name"), list) else []
            found = _book(some[0].get("title") or work.get("title"), some[0].get("subtitle"), names, _first(some[0].get("publisher")),
                          _first(some[0].get("publish_date")))
            if found["title"] and found not in seen:
                seen.append(found)
                work_id, count = work.get("key"), work.get("edition_count")
                there = isinstance(work_id, str) and re.fullmatch(r"/works/OL\d+W", work_id) and type(count) is int
                out.append({**found, "work": work_id if there else "", "count": count if there else 0})
    except (ValueError, AttributeError, KeyError, IndexError, TypeError, RecursionError):
        return out
    return out


class Books:
    """One at a time: another stops the one before."""

    def __init__(self, parent):
        self.net, self.reply = QNetworkAccessManager(parent), None

    def isbn(self, isbn, done):
        """done(the book, or None, what's wrong)"""
        self._ask("/api/books", {"bibkeys": f"ISBN:{isbn}", "format": "json", "jscmd": "data"}, lambda body, wrong: done(
            found := read_isbn(body) if body else None, "" if found else wrong or "Open Library doesn't have that ISBN. Search for its title, or type it in"))

    def search(self, words, done):
        """done([books], what's wrong)"""
        # (with no "key" asked for, it leaves out every edition)
        fields = "key,title,author_name,edition_count,editions,editions.title,editions.subtitle,editions.publisher,editions.publish_date"
        self._ask("/search.json", {"q": words[:300], "limit": str(MOST), "fields": fields}, lambda body, wrong: done(
            found := read_search(body) if body else [], "" if found else wrong or "No books found. Try fewer words, or type it in"))

    def editions(self, book, done):
        """done([the editions of one the search gave], what's wrong)"""
        self._ask(f"{book['work']}/editions.json", {"limit": str(EDITIONS)}, lambda body, wrong: done(read_editions(body, book) if body else [], wrong))

    def stop(self):
        reply, self.reply = self.reply, None
        if reply is not None:
            reply.abort()

    def _ask(self, path, asked, then):
        self.stop()
        url, query = QUrl(HOST + path), QUrlQuery()
        for key, value in asked.items():
            query.addQueryItem(key, bytes(QUrl.toPercentEncoding(value)).decode())
        url.setQuery(query)
        request = QNetworkRequest(url)
        request.setTransferTimeout(20_000)
        for control in (QNetworkRequest.Attribute.CookieLoadControlAttribute, QNetworkRequest.Attribute.CookieSaveControlAttribute):
            request.setAttribute(control, QNetworkRequest.LoadControl.Manual)
        reply = self.reply = self.net.get(request)
        reply.downloadProgress.connect(lambda n, _all: n > LARGEST and reply.abort())

        def finished():
            reply.deleteLater()
            if self.reply is not reply:
                return  # (stopped, or another was asked for)
            self.reply = None
            good = reply.error() == QNetworkReply.NetworkError.NoError
            then(bytes(reply.readAll()) if good else None, "" if good else "Open Library didn't answer. Try again in a moment, or type it in")
        reply.finished.connect(finished)

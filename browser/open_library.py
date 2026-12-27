# Finding a book's details in Open Library, the Internet Archive's open catalog: by its ISBN, which is one edition exactly, or by
# its title, which gives a few to choose from. Only when you press Find or Add, and only what you typed is sent, with no cookies.

import json
import re

from PyQt6.QtCore import QUrl, QUrlQuery
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from .source_details import clean, line, person

HOST = "https://openlibrary.org"
LARGEST, MOST = 3_000_000, 8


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


def read_search(body) -> list[dict]:
    """Books by that title, each as one of its editions has it."""
    out = []
    try:
        for work in json.loads(body)["docs"][:MOST]:
            some = (work.get("editions") or {}).get("docs") or [{}]
            names = work.get("author_name") if isinstance(work.get("author_name"), list) else []
            found = _book(some[0].get("title") or work.get("title"), some[0].get("subtitle"), names, _first(some[0].get("publisher")),
                          _first(some[0].get("publish_date")))
            if found["title"] and found not in out:
                out.append(found)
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
        fields = "key,title,author_name,editions,editions.title,editions.subtitle,editions.publisher,editions.publish_date"
        self._ask("/search.json", {"q": words[:300], "limit": str(MOST), "fields": fields}, lambda body, wrong: done(
            found := read_search(body) if body else [], "" if found else wrong or "No books found. Try fewer words, or type it in"))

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

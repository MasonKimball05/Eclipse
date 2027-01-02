# Constellations: something you're working on, kept whole. This is the first part, for a paper: its sources, the quotations
# you took from them, and the citations to paste (citations.py), with what the assignment asks for and how far
# along you are.
#
# Add to Constellation (⌥⌘K, a tab's or page's right-click menu, ⌘T) keeps the page you're on: what it says about itself
# (source_details.py) and its text, as Read Later keeps an article's. Selected text goes in as a quotation of its page. What
# you add goes in the Constellation you're in, or the one in this Space you used last. They're all in the Library.
#
# Each is a place inside a Space: a row there with a star sign of its own (star_signs.py, constellation_sidebar.py), and,
# opened, the window's still the one window but with the project's own tabs, Split Views and pinned pages in the sidebar
# (models.Room), under the way back out. Its own page ("constellation:<id>", constellation_page.py) is always there, as the
# room's front.
#
# One can be for code instead ("kind": "code"): it keeps pieces of code with where each is from, and puts them in a repo of yours
# (code_project.py, code_page.py). It keeps web pages too, without the citations.
#
# Or for biochemistry ("biochem"): a paper, with molecules too, looked up or drawn (chem_page.py; molecule.py, shape.py).
#
# A PDF goes in too (pdf_source.py): one open in a tab, one in Downloads, or a file you choose. And any document can be attached,
# which isn't a source (documents.py, documents_page.py).
#
# In the data folder: constellations/<id>.json (one each: write it down in one place, and one file is all there is to share or
# lose) and constellations/<id>/<source>.json (the texts, and the code). They're yours, as notes are: clearing history leaves them. Never
# from a private window or an Excluded Site: `refusal` is asked whichever way a page comes.
#
# Nothing goes online but when you press Look Up beside a DOI, which asks doi.org about that one, or beside a compound's name, which
# asks PubChem (pubchem.py), or ask Claude something on its
# page (constellation_ask.py), which sends it what it needs of that Constellation.

import datetime
import hashlib
import json
import os
import re
import shutil
import time
import urllib.parse

from PyQt6 import sip
from PyQt6.QtCore import QMimeData, QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import QApplication, QPushButton

from . import citations, documents, draft_text, flashcards, slides, star_map, star_signs, storage, webengine
from .days import DAYS, date_of, day_words
from .errand import Errand
from .features import Feature, LibrarySection
from .highlights import page_key
from .open_library import Books, isbn_in
from .models import FAVORITES, PINNED, TODAY, Room, display_host, new_id, walk_tabs
from .page_index import matches_site, skipped_sites
from .page_menu import menu_item
from .pdf_tabs import SETTING as PDFS
from .pubchem import Lookup
from .read_later import MAX_HTML, SavedArticle, usable
from .reader import EXTRACT, WORLD
from .shortcuts import for_here
from .source_details import READ, clean, details, doi_in, from_csl, line

SCHEME = "constellation:"
INSIDE_KEYS = "Ctrl+Meta+K"  # (⌃⌘K: into the one you used last, and out again)
KEPT = "source:"  # (a source's text as it was kept: "source:<constellation>.<source>")
FOLDER = "constellations"
ICON = "ph.star-four"
BUTTON = "new_constellation_button"  # (the setting: False hides the sidebar's New Constellation)
KEYS = "Ctrl+Alt+K"
MAX_QUOTE = 20_000  # (a longer one isn't cut, but said to be too long)
MAX_NOTE = 5000  # (letters, in a note of yours)
MOST_ASKED = 999
KINDS = {"paper": "A paper", "talk": "A presentation", "code": "Code", "biochem": "Biochemistry", "study": "Studying"}  # (biochem: a paper, with molecules (chem_page.py); study: flashcards first; talk: slides (slides_page.py))
MOST_TURNS, LONGEST_ANSWER = 100, 40_000  # (questions asked of Claude that are kept)
VERSION = 1
GONE = ".removed"  # (deleted, till Eclipse is next opened: Undo)
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def id_in(url: str, scheme=SCHEME) -> str:
    """The constellation a tab's address is for ("" if it isn't one): never a path."""
    found = url[len(scheme):] if url.startswith(scheme) else ""
    return found if _ID.fullmatch(found) else ""


def _assignment(given) -> dict:
    given = given if isinstance(given, dict) else {}
    count = lambda k: min(given[k], MOST_ASKED) if type(given.get(k)) is int and given[k] > 0 else 0  # noqa: E731
    return {**{k: count(k) for k in ("sources", "journal", "book")}, "access": given.get("access") is True,
            "quiet": given.get("quiet") is True,  # (not reminded of it)
            "due": given["due"] if isinstance(given.get("due"), str) and date_of(given["due"]) else "",
            "notes": str(given.get("notes") or "")[:20_000]}


def at_words(url, words) -> str:
    """The page at `url`, opened where it says that, with it marked. (A long one by how it starts and ends: a page may have
    a footnote's number, or a line of its own, in the middle.)"""
    words = words.split()
    ends = [words] if len(words) <= 8 else [words[:5], words[-5:]]
    said = ",".join(quote_plain(" ".join(part)) for part in ends)
    return f"{url}{'' if '#' in url else '#'}:~:text={said}"


def quote_plain(text) -> str:
    return urllib.parse.quote(text, safe="").replace("-", "%2D")  # (a "-" there means something of its own)


def due_words(one, today=None, long=False) -> str:
    """"Due Jan 15"; `long`: "Due Friday, Jan 15 · 23 days left"."""
    when, today = date_of(one["assignment"]["due"]), today or datetime.date.today()
    if when is None or one.get("finished"):
        return ""
    what = {"study": "Exam", "talk": "Presenting"}.get(one.get("kind"), "Due")
    if not long:
        return f"{what} {day_words(when.isoformat(), today)}"
    left = (when - today).days
    said = {0: "today", 1: "tomorrow", -1: "yesterday"}.get(left) or (f"{left} days left" if left > 0 else f"{-left} days ago")
    return f"{what} {DAYS[when.weekday()]}, {day_words(when.isoformat(), today)} · {said}"


def _turn(given) -> dict | None:
    """A question asked of Claude, and its answer, from the file (constellation_ask.py)."""
    if not isinstance(given, dict) or not all(isinstance(given.get(k), str) and given[k].strip() for k in ("question", "answer")):
        return None
    tags = given.get("tags") if isinstance(given.get("tags"), dict) else {}
    quotes = given.get("quotes") if isinstance(given.get("quotes"), dict) else {}
    return {"question": given["question"][:LONGEST_ANSWER], "answer": given["answer"][:LONGEST_ANSWER],
            "at": float(given["at"]) if type(given.get("at")) in (int, float) else 0.0,
            "tags": {k: v for k, v in tags.items() if isinstance(v, str)},
            "quotes": {k: list(v) for k, v in quotes.items() if isinstance(v, (list, tuple)) and len(v) == 2
                       and all(isinstance(i, str) for i in v)},
            "gave": _fields(given.get("gave"))}  # (which documents it was given the words of, and "draft")


_number = lambda v: float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e300 else 0.0  # noqa: E731
_fields = lambda v: [f for f in v if isinstance(f, str)] if isinstance(v, list) else []  # noqa: E731
_hash = lambda v: v if isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) else ""  # noqa: E731


def canonical(content) -> bytes:
    """A text that's kept (an article, a piece's code), as it goes to your other computers; its hash is what it's known by."""
    return json.dumps(content, sort_keys=True, separators=(",", ":")).encode()


def hash_of(content) -> str:
    return hashlib.sha256(canonical(content)).hexdigest()


def waiting(entry) -> bool:
    """Whether its text is still on its way from another computer (constellation_sync.py)."""
    return bool(entry["hash"]) and entry["held"] != entry["hash"]


def _source(s) -> dict:
    """A source, from the file. ("hash": the text it should have; "held": the one that's here.)"""
    led = str(s.get("led") or "")
    return {"id": str(s["id"]), **clean(s), "added": _number(s.get("added")), "offline": s.get("offline") is True,
            "file": line(s.get("file"), 200), "settled": _fields(s.get("settled")), "edited": _fields(s.get("edited")),
            "capitals_fine": s.get("capitals_fine") if s.get("capitals_fine") in citations.STYLES else "",
            "cited": s["cited"] if type(s.get("cited")) is int and 0 < s["cited"] < 10_000 else 0,  # (its place in a numbered list)
            "note": str(s.get("note") or "")[:MAX_NOTE], "page": clean({"url": s.get("page")})["url"], "leaves": s["leaves"] if type(s.get("leaves")) is int else 0,  # (a PDF's pages)
            "led": led if _ID.fullmatch(led) and led != str(s["id"]) else "", "hash": _hash(s.get("hash")), "held": _hash(s.get("held"))}


def _quote(q) -> dict | None:
    if not (isinstance(q.get("source"), str) and isinstance(q.get("text"), str) and q["text"].strip()):
        return None
    return {"id": str(q["id"]), "source": q["source"], "text": q["text"], "where": line(q.get("where"), 40),
            "leaf": q["leaf"] if type(q.get("leaf")) is int else 0,  # (which page of a PDF it's on)
            "added": _number(q.get("added"))}


def _piece(given) -> dict:
    """A piece of code, from the file: what it is and where it's from (its text is in a file of its own)."""
    text = lambda k, most=300: line(given.get(k), most)  # noqa: E731
    placed = given.get("placed") if isinstance(given.get("placed"), dict) else {}
    return {"id": str(given["id"]), "title": text("title"), "file": text("file"), "url": clean({"url": given.get("url")})["url"],
            "lines": text("lines", 40), "license": text("license", 60), "note": text("note", 1000), "private": given.get("private") is True,
            "hash": _hash(given.get("hash")), "held": _hash(given.get("held")),
            "part": given.get("part") is True,  # (some of a file, and which lines isn't known)
            "count": given["count"] if type(given.get("count")) is int else 0,
            "added": _number(given.get("added")),
            "placed": {k: line(placed.get(k), 300) for k in ("file", "commit")} if placed.get("file") else {}}


def _molecule(given) -> dict | None:
    """A molecule, from the file."""
    from .molecule import unpack
    if unpack(given.get("mol")) is None:
        return None
    return {"id": str(given["id"]), "title": line(given.get("title"), 120), "mol": given["mol"], "note": str(given.get("note") or "")[:5000],
            "cid": given["cid"] if type(given.get("cid")) is int and given["cid"] > 0 else 0, "added": _number(given.get("added"))}  # (its number in PubChem)


def _reaction(given) -> dict | None:
    """A reaction, from the file: its molecules are copies of its own."""
    from .molecule import unpack
    from .reaction import MOST, MOST_N
    out = {"id": str(given["id"]), "title": line(given.get("title"), 120), "both": given.get("both") is True, "over": line(given.get("over"), 200),
           "under": line(given.get("under"), 200), "note": str(given.get("note") or "")[:5000], "added": _number(given.get("added"))}
    ph = given.get("ph")
    out["ph"] = round(float(ph), 1) if type(ph) in (int, float) and 0 <= ph <= 14 else None  # (its molecules in the form they have at it)
    for side in ("left", "right"):
        some = given.get(side)
        if not isinstance(some, list) or not 0 < len(some) <= MOST:
            return None
        if not all(isinstance(s, dict) and type(s.get("n")) is int and 0 < s["n"] <= MOST_N and unpack(s.get("mol")) is not None for s in some):
            return None
        out[side] = [{"n": s["n"], "title": line(s.get("title"), 120) or "Untitled", "mol": s["mol"],
                      "cid": s["cid"] if type(s.get("cid")) is int and s["cid"] > 0 else 0} for s in some]
    return out


def _card(given) -> dict | None:
    """A flashcard, from the file (flashcards.py). "words": what its source says, if Claude wrote it."""
    if not all(isinstance(given.get(k), str) and given[k].strip() for k in ("front", "back")):
        return None
    text = lambda k: str(given.get(k) or "").strip()[:flashcards.LONGEST]  # noqa: E731
    return {"id": str(given["id"]), "front": text("front"), "back": text("back"), "words": text("words"),
            "source": given["source"] if isinstance(given.get("source"), str) and _ID.fullmatch(given["source"]) else "",
            "box": given["box"] if type(given.get("box")) is int and 0 <= given["box"] < len(flashcards.WAITS) else 0,
            "due": given["due"] if isinstance(given.get("due"), str) and date_of(given["due"]) else "", "added": _number(given.get("added"))}


def is_study(one) -> bool:
    return one is not None and one["kind"] == "study"


def is_biochem(one) -> bool:
    return one is not None and one["kind"] == "biochem"


def is_talk(one) -> bool:
    return one is not None and one["kind"] == "talk"


def is_code(one) -> bool:
    return one is not None and one["kind"] == "code"


def _checked(data, its_id) -> dict:
    """A constellation from its file, with nothing in it that isn't what it should be."""
    number, fields = _number, _fields
    dicts = lambda v: [i for i in v if isinstance(i, dict) and _ID.fullmatch(str(i.get("id")))] if isinstance(v, list) else []  # noqa: E731
    sources = [_source(s) for s in dicts(data.get("sources"))]
    known = {s["id"] for s in sources}
    spot = lambda p: isinstance(p, list) and len(p) == 2 and all(type(v) in (int, float) and abs(v) < 100 for v in p)  # noqa: E731
    places = data.get("map") if isinstance(data.get("map"), dict) else {}
    kind = data["kind"] if data.get("kind") in KINDS else "paper"
    views = (*{"paper": ("list", "draft", "map", "ask", "cards"), "biochem": ("molecules", "list", "draft", "map", "ask", "cards"),
               "talk": ("slides", "list", "draft", "map", "ask", "cards"), "study": ("cards", "list", "map", "ask")}.get(kind, ("list", "find", "files", "history", "ask")), "documents")
    return {"version": VERSION, "id": its_id, "kind": kind,
            "repo": str(data.get("repo") or "")[:2000], "folders": fields(data.get("folders"))[:20],  # (its own, and those looked in)
            "pieces": [_piece(p) for p in dicts(data.get("pieces"))], "name": line(data.get("name"), 120) or "Constellation",
            "style": data.get("style") if data.get("style") in citations.STYLES else "mla",
            "sign": data["sign"] if data.get("sign") in star_signs.SIGNS else star_signs.for_id(its_id),
            "created": number(data.get("created")), "used": number(data.get("used")),
            "assignment": _assignment(data.get("assignment")), "sources": sources, "finished": data.get("finished") is True,
            "view": data["view"] if data.get("view") in views else views[0],  # (what its page shows)
            "molecules": [m for m in map(_molecule, dicts(data.get("molecules"))) if m is not None],
            "reactions": [r for r in map(_reaction, dicts(data.get("reactions"))) if r is not None],
            "cards": [c for c in map(_card, dicts(data.get("cards"))) if c is not None][:flashcards.MOST],
            "slides": [slides.checked(s) for s in dicts(data.get("slides"))][:slides.MOST],
            "look": data["look"] if data.get("look") in slides.LOOKS else slides.FIRST,  # (of its slides)
            "face": data["face"] if data.get("face") in slides.FONTS else slides.FONT,  # (their font)
            "documents": [d for d in map(documents.checked, dicts(data.get("documents"))) if d is not None][:documents.MOST],
            "draft_asks": data.get("draft_asks") is True,  # (Claude may read your draft: off till you switch it on, as each document's "asks" is)
            "told": data["told"] if isinstance(data.get("told"), str) else "",  # (the last day you were reminded it's due)
            "asked": [t for t in map(_turn, data["asked"][-MOST_TURNS:]) if t] if isinstance(data.get("asked"), list) else [],
            "map": {k: p for k, p in places.items() if k in known and spot(p)},  # (where each star was last)
            "quotes": [q for q in map(_quote, dicts(data.get("quotes"))) if q is not None and q["source"] in known]}


def _from_later(data) -> bool:
    """Written by a later Eclipse, in a way this one can't read: left as it is. (A change this one couldn't make sense of has to
    raise its version. A field that's only new needn't: `_with_the_rest`.)"""
    version, kind = data.get("version"), data.get("kind")
    return type(version) is int and version > VERSION or isinstance(kind, str) and kind not in KINDS


def _with_the_rest(one, data) -> dict:
    """What a later Eclipse has added stays in it, though this one doesn't know what it is."""
    rest = lambda now, was: {**{k: v for k, v in was.items() if k not in now}, **now}  # noqa: E731
    for name in ("sources", "quotes", "pieces", "molecules", "reactions", "cards", "slides", "documents"):
        was = {e["id"]: e for e in data[name] if isinstance(e, dict) and isinstance(e.get("id"), str)} if isinstance(data.get(name), list) else {}
        one[name] = [rest(e, was.get(e["id"], {})) for e in one[name]]
    return rest(one, data)


class Constellations(QObject):
    """All of them, in the data folder. `changed` says which one did."""
    changed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.folder = storage.data_dir() / FOLDER
        self._all: dict[str, dict] | None = None  # (read when first asked for)
        self.lost, self.later = set(), set()  # (ids: files that were damaged, and ones only a later Eclipse can read)
        self._words = {}  # {a source: (its text as it was then, star_map.Words)}

    def all(self) -> list[dict]:
        """Every one, the last used first."""
        if self._all is None:
            self._all = {}
            for path in self.folder.glob("*.json") if self.folder.exists() else []:
                if not _ID.fullmatch(path.stem) or not isinstance(data := storage.read_json(path), dict):
                    continue
                if _from_later(data):
                    self.later.add(path.stem)
                else:
                    self._all[path.stem] = _with_the_rest(_checked(data, path.stem), data)
            self.lost = {path.name.split(".")[0] for path in self.folder.glob("*.corrupt*.json")} - {*self._all} - self.later
            self._tidy()
        return sorted(self._all.values(), key=lambda c: c["used"], reverse=True)

    def _tidy(self):
        """What was removed the last time Eclipse was open goes now (there's no Undo any more)."""
        for path in self.folder.glob(f"*{GONE}") if self.folder.exists() else []:
            shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink(missing_ok=True)
        for one in self._all.values():
            kept = {s["id"] for s in one["sources"] + one["pieces"]}
            for path in (self.folder / one["id"]).glob("*.json"):
                if path.stem not in kept:
                    path.unlink(missing_ok=True)
            attached = {d["id"] for d in one["documents"]}
            for path in (self.folder / one["id"] / documents.FOLDER).glob("*"):
                if path.name not in attached and path.is_dir():
                    shutil.rmtree(path, ignore_errors=True)

    def get(self, its_id) -> dict | None:
        self.all()
        return self._all.get(its_id)

    def current(self) -> dict | None:
        """The one you used last: where what you add goes."""
        return next(iter(self.all()), None)

    def save(self, one, used=True):
        if used:
            one["used"] = time.time()
        self.folder.mkdir(exist_ok=True)
        storage.write_json(self.folder / f"{one['id']}.json", one)
        self.changed.emit(one["id"])

    def use(self, one):
        """You went to it: it's the one things are added to."""
        if self.current() is not one:
            self.save(one)

    def new(self, name, style="mla", assignment=None, kind="paper", repo="") -> dict:
        self.all()
        its_id = new_id()
        one = self._all[its_id] = _checked({"name": name, "style": style, "assignment": assignment, "kind": kind, "repo": repo, "created": time.time(),
                                             "sign": star_signs.pick([c["sign"] for c in self._all.values()])}, its_id)
        self.save(one)
        return one

    def take(self, one) -> dict:
        """One from another computer (constellation_sync.py): saved by whoever fills it."""
        self.all()
        self._all[one["id"]] = one
        self.lost.discard(one["id"])  # (its file here was damaged: it's back. Still counted as lost, what you changed in it wasn't sent)
        return one

    def delete(self, one):
        """Gone, and what brings it back (till Eclipse is next opened)."""
        # (a name of its own each time: one that came back through Sync, removed again, found the first still there)
        aside = f".{new_id()}{GONE}"
        there = [f"{one['id']}.json", one["id"], *(p.name for p in self.folder.glob(f"{one['id']}.corrupt*.json"))]
        moved = [(self.folder / name, self.folder / (name + aside)) for name in there if (self.folder / name).exists()]
        for path, aside in moved:
            path.rename(aside)
        self._all.pop(one["id"], None)
        self.changed.emit(one["id"])

        def undo():
            for path, aside in moved:
                if aside.exists() and not path.exists():
                    aside.rename(path)
            self._all[one["id"]] = one
            self.changed.emit(one["id"])
        return undo

    # --- Sources -------------------------------------------------------------------------------------------

    def source(self, one, source_id) -> dict | None:
        return next((s for s in one["sources"] if s["id"] == source_id), None)

    def find(self, one, url="", doi="") -> dict | None:
        """The source that's this page (or has this DOI)."""
        key = page_key(url) if url else ""
        return next((s for s in one["sources"] if key and key in (page_key(s["url"]) if s["url"] else "", s.get("page"))
                     or doi and s["doi"].lower() == doi.lower()), None)

    def add(self, one, found, article=None, page="", led="", leaves=0, file="") -> tuple[dict, bool]:
        """(the source, whether it's new). `page`: where it was read, if it gives another address as its own. `led`: the
        source whose page it was opened from. One that's
        there already gets what it was missing, and never loses what you typed or what was kept."""
        found = clean(found)
        source = self.find(one, page, found["doi"]) or self.find(one, found["url"])
        fresh = source is None
        if fresh:
            now = time.localtime()
            source = {"id": new_id(), **found, "added": time.time(), "offline": False, "file": "", "settled": [], "edited": [],
                      "capitals_fine": "", "cited": 0, "note": "", "page": "", "led": led, "leaves": 0, "hash": "", "held": ""}
            if source["url"]:
                source["accessed"] = [now.tm_year, now.tm_mon, now.tm_mday]
            one["sources"].append(source)
        else:
            for field, value in found.items():
                if field == "check_day" and source["date"]:
                    continue  # (about the date it came with)
                if value and not source.get(field) and field not in source["edited"]:
                    source[field] = value
        if page and page_key(page) != (page_key(source["url"]) if source["url"] else ""):
            source["page"] = page_key(page)
        source["file"] = line(file, 200) or source["file"]
        if usable(article):
            self.write_text(one, source, article)
            source["offline"] = True
            source["leaves"] = leaves
        self.save(one)
        return source, fresh

    def edit(self, one, source, values):
        """What you typed, which reading the page again leaves alone."""
        new = clean({**source, **values})
        for field in values:
            if new[field] != source.get(field):
                source[field] = new[field]
                if field not in source["edited"]:
                    source["edited"].append(field)
                if field == "date":
                    source["check_day"] = False
        self.save(one)

    def note(self, one, source, text):
        source["note"] = text.strip()[:MAX_NOTE]
        self.save(one)

    def number(self, one, source, place):
        """Its number, in a style that has them: the others move up or down for it."""
        order = [s for s in citations.in_order(one["sources"], citations.NUMBERED[0]) if s is not source]
        order.insert(max(0, place - 1), source)
        for n, each in enumerate(order, 1):
            each["cited"] = n
        self.save(one)

    def settle(self, one, source, field):
        """There isn't one (an author, a date): the style's way of leaving it out is right."""
        if field not in source["settled"]:
            source["settled"].append(field)
            self.save(one)

    def remove_source(self, one, source):
        """Gone, with its quotations. Its text stays till Eclipse is next opened, for Undo."""
        before = one["sources"], one["quotes"]
        one["sources"] = [s for s in one["sources"] if s is not source]
        one["quotes"] = [q for q in one["quotes"] if q["source"] != source["id"]]
        gone = [q for q in before[1] if q["source"] == source["id"]]
        self.save(one)

        def undo():
            if self.get(one["id"]) is one and source not in one["sources"]:
                one["sources"].append(source)
                one["quotes"] += gone
                self.save(one)
        return undo

    def article(self, one, source) -> dict | None:
        found = storage.read_json(self.folder / one["id"] / f"{source['id']}.json") if source.get("offline") else None
        good = isinstance(found, dict) and isinstance(found.get("html"), str) and 0 < len(found["html"]) <= MAX_HTML
        return found if good else None

    # --- The star map --------------------------------------------------------------------------------------

    def sky(self, one, keep=True) -> dict:
        """For its star map: its sources, how alike they are ("near"), where each goes, and which have no text ("bare")."""
        sources, texts, bare = list(one["sources"]), [], set()
        for source in sources:
            words = self._words_of(one, source)
            if words is None:
                bare.add(source["id"])
            texts.append((source["title"], "\n".join(q["text"] for q in self.quotes(one, source)), words))
        near = star_map.Nearness(texts)
        places = star_map.places(near.like, [one["map"].get(s["id"]) for s in sources])
        kept = {s["id"]: [round(x, 4), round(y, 4)] for s, (x, y) in zip(sources, places)}
        was = one["map"]
        if kept.keys() == was.keys() and all(abs(a - b) < 0.01 for k in kept for a, b in zip(kept[k], was[k])):
            kept = was  # (nothing's moved that you'd see: not written again)
        else:
            if not keep:  # (only some of it's being drawn: constellation_pdf.py)
                return {"sources": sources, "near": near, "places": [tuple(kept[s["id"]]) for s in sources], "bare": bare}
            one["map"] = kept
            storage.write_json(self.folder / f"{one['id']}.json", one)  # (nothing else changed: nobody's told)
        return {"sources": sources, "near": near, "places": [tuple(kept[s["id"]]) for s in sources], "bare": bare}

    def _words_of(self, one, source):
        """What its text says, read again only when it's been kept again."""
        try:
            stamp = (self.folder / one["id"] / f"{source['id']}.json").stat().st_mtime_ns if source["offline"] else 0
        except OSError:
            stamp = 0
        if not stamp:
            return None
        if self._words.get(source["id"], (0,))[0] != stamp:
            article = self.article(one, source)
            self._words[source["id"]] = stamp, star_map.Words(star_map.plain(article["html"])) if article else None
        return self._words[source["id"]][1]

    # --- Quotations ----------------------------------------------------------------------------------------

    def quotes(self, one, source) -> list[dict]:
        return [q for q in one["quotes"] if q["source"] == source["id"]]

    def quote(self, one, source, text, where="") -> dict:
        same = next((q for q in self.quotes(one, source) if q["text"].split() == text.split()), None)
        if same is None:
            from . import pdf_source
            leaf = pdf_source.page_of((self.article(one, source) or {}).get("html", ""), text) if source["leaves"] else 0
            same = {"id": new_id(), "source": source["id"], "text": text.strip(), "where": line(where, 40),
                    "leaf": leaf, "added": time.time()}
            one["quotes"].append(same)
        self.save(one)
        return same

    def remove_quote(self, one, quote):
        one["quotes"] = [q for q in one["quotes"] if q is not quote]
        self.save(one)

        def undo():
            if self.source(one, quote["source"]) is not None and quote not in one["quotes"]:
                one["quotes"].append(quote)
                self.save(one)
        return undo


    # --- Flashcards ------------------------------------------------------------------------------------------

    def add_cards(self, one, some) -> list[dict]:
        """Those that weren't here already."""
        have = {" ".join(c["front"].casefold().split()) for c in one["cards"]}
        added = []
        for given in some:
            card = _card({**given, "id": new_id(), "added": time.time() + len(added) / 1000, "box": 0, "due": ""})
            if card is not None and (key := " ".join(card["front"].casefold().split())) not in have and len(one["cards"]) < flashcards.MOST:
                have.add(key)
                one["cards"].append(card)
                added.append(card)
        self.save(one)
        return added

    def change_card(self, one, card, front, back):
        card.update({k: v for k, v in _card({**card, "front": front, "back": back}).items() if k in ("front", "back")})
        self.save(one)

    def remove_cards(self, one, some):
        gone = {c["id"] for c in some}
        one["cards"] = [c for c in one["cards"] if c["id"] not in gone]
        self.save(one)

        def undo():
            if self.get(one["id"]) is one:
                have = {c["id"] for c in one["cards"]}
                one["cards"] = sorted([*one["cards"], *(c for c in some if c["id"] not in have)], key=lambda c: c["added"])
                self.save(one)
        return undo

    # --- Slides (slides.py) -----------------------------------------------------------------------------------

    def add_slides(self, one, some, after=None) -> list[dict]:
        """In the order given, after the `after`th (-1: first of all), or at the end."""
        there = slides.in_order(one["slides"])
        slides.spread(there)
        some = some[:max(0, slides.MOST - len(there))]
        i = len(there) if after is None else after + 1
        first, last = there[i - 1]["at"] if i else None, there[i]["at"] if i < len(there) else None
        first = first if first is not None else (last - len(some) - 1 if last is not None else 0.0)
        step = 1.0 if last is None else (last - first) / (len(some) + 1)
        now = time.time()
        added = [slides.checked({**given, "id": new_id(), "at": first + step * (n + 1), "added": now + n / 1000}) for n, given in enumerate(some)]
        one["slides"] += added
        self.save(one)
        return added

    def move_slide(self, one, slide, to):
        """To before the one that's `to`th now."""
        there = slides.in_order(one["slides"])
        slides.spread(there)
        to -= to > there.index(slide)
        slide["at"] = slides.between([s for s in there if s is not slide], to)
        self.save(one)

    def remove_slides(self, one, some):
        gone = {s["id"] for s in some}
        one["slides"] = [s for s in one["slides"] if s["id"] not in gone]
        self.save(one)

        def undo():
            if self.get(one["id"]) is one:
                have = {s["id"] for s in one["slides"]}
                one["slides"] += [s for s in some if s["id"] not in have]
                self.save(one)
        return undo

    # --- What you're writing (draft_page.py) -------------------------------------------------------------------

    def draft_file(self, one):
        return self.folder / one["id"] / "draft.txt"  # (JSON; the .json files in there are the sources' texts)

    def draft(self, one) -> dict:
        return draft_text.clean(storage.read_json(self.draft_file(one)))

    def write_draft(self, one, data):
        path = self.draft_file(one)
        path.parent.mkdir(parents=True, exist_ok=True)
        storage.write_json(path, data)

    # --- Documents attached to it (documents.py) ---------------------------------------------------------------

    def document_folder(self, one, its_id):
        return self.folder / one["id"] / documents.FOLDER / its_id

    def document(self, one, entry):
        """Its file here, or None (as for one online)."""
        if entry.get("url"):
            return None
        return documents.found(self.document_folder(one, entry["id"]), entry["name"])

    def add_document(self, one, its_id, name, size, url=None) -> dict:
        """One that's been copied in (documents.copy_in), or one online, at `url`."""
        entry = documents.checked({"id": its_id, "name": name, "size": size, "added": time.time(), "url": url})
        one["documents"].insert(0, entry)
        self.save(one)
        return entry

    def remove_document(self, one, entry):
        """Gone from here. Its file stays till Eclipse is next opened, for Undo."""
        return self._remove(one, "documents", entry)

    def let_read(self, one, entry, on):
        """Whether Claude's given a document's words with what you ask, or your draft's (`entry` None)."""
        if entry is None:
            one["draft_asks"] = on
        else:
            entry["asks"] = on
        self.save(one)

    # --- Pieces of code ------------------------------------------------------------------------------------

    def piece(self, one, piece_id) -> dict | None:
        return next((p for p in one["pieces"] if p["id"] == piece_id), None)

    def text_file(self, one, entry):
        return self.folder / one["id"] / f"{entry['id']}.json"

    def write_text(self, one, entry, content):
        """A source's article or a piece's code, in its file."""
        path = self.text_file(one, entry)
        path.parent.mkdir(parents=True, exist_ok=True)
        storage.write_json(path, content)
        entry["hash"] = entry["held"] = hash_of(content)

    def code(self, one, piece) -> str:
        found = storage.read_json(self.text_file(one, piece))
        return found["code"] if isinstance(found, dict) and isinstance(found.get("code"), str) else ""

    def add_piece(self, one, found) -> tuple[dict, bool]:
        """(the piece, whether it's new). `found`: {"text", "title", "file", "url", "lines", "license"}. The text's kept exactly."""
        same = next((p for p in one["pieces"] if (p["url"], p["title"]) == (found.get("url", ""), line(found.get("title"), 300))
                     and self.code(one, p) == found["text"]), None)
        if same is not None:
            self.save(one)
            return same, False
        piece = _piece({**found, "id": new_id(), "added": time.time(), "count": len(found["text"].rstrip("\n").split("\n"))})
        self._write_code(one, piece, found["text"])
        one["pieces"].append(piece)
        self.save(one)
        return piece, True

    def _write_code(self, one, piece, text):
        self.write_text(one, piece, {"code": text})

    def trim(self, one, piece, text, lines, url):
        """Only some of its lines from now on; and what has them all back."""
        before, was = self.code(one, piece), {k: piece[k] for k in ("lines", "count", "url")}

        def put(text, values):
            if self.get(one["id"]) is one and self.piece(one, piece["id"]) is piece:
                self._write_code(one, piece, text)
                piece.update(values)
                self.save(one)
        put(text, {"lines": lines, "count": len(text.rstrip("\n").split("\n")), "url": url})
        return lambda: put(before, was)

    def remove_piece(self, one, piece):
        """Gone from here (one that's in the repo stays there). Its text stays till Eclipse is next opened, for Undo."""
        at = next((i for i, p in enumerate(one["pieces"]) if p is piece), 0)
        one["pieces"] = [p for p in one["pieces"] if p is not piece]
        self.save(one)

        def undo():
            if self.get(one["id"]) is one and piece not in one["pieces"]:
                one["pieces"].insert(at, piece)
                self.save(one)
        return undo

    # --- Molecules -------------------------------------------------------------------------------------------

    def add_molecule(self, one, title, mol, cid=0) -> dict | None:
        """The one added, or None if it's here already."""
        if any(m["mol"] == mol or cid and m["cid"] == cid for m in one["molecules"]):
            return None
        entry = _molecule({"id": new_id(), "title": title, "mol": mol, "cid": cid, "added": time.time()})
        if entry is not None:
            one["molecules"].insert(0, entry)
            self.save(one)
        return entry

    def change_molecule(self, one, entry, **values):
        fresh = _molecule({**entry, **values})
        if fresh is not None and any(m is entry for m in one["molecules"]):
            entry.update(fresh)
            self.save(one)

    def remove_molecule(self, one, entry):
        return self._remove(one, "molecules", entry)

    def _remove(self, one, kind, entry):
        at = next((i for i, m in enumerate(one[kind]) if m is entry), 0)
        one[kind] = [m for m in one[kind] if m is not entry]
        self.save(one)

        def undo():
            if self.get(one["id"]) is one and not any(m["id"] == entry["id"] for m in one[kind]):
                one[kind].insert(at, entry)
                self.save(one)
        return undo

    def add_reaction(self, one, **values) -> dict | None:
        entry = _reaction({**values, "id": new_id(), "added": time.time()})
        if entry is not None:
            one["reactions"].insert(0, entry)
            self.save(one)
        return entry

    def change_reaction(self, one, entry, **values):
        fresh = _reaction({**entry, **values})
        if fresh is not None and any(r is entry for r in one["reactions"]):
            entry.update(fresh)
            self.save(one)

    def remove_reaction(self, one, entry):
        return self._remove(one, "reactions", entry)

    # --- What you asked Claude -----------------------------------------------------------------------------

    def asked(self, one, turn):
        if self.get(one["id"]) is one and (turn := _turn(turn)) is not None:
            one["asked"] = [*one["asked"], turn][-MOST_TURNS:]
            self.save(one)

    def remove_asked(self, one, turn):
        at = next((i for i, t in enumerate(one["asked"]) if t is turn), len(one["asked"]))
        one["asked"] = [t for t in one["asked"] if t is not turn]
        self.save(one)

        def undo():
            if self.get(one["id"]) is one and not any(t is turn for t in one["asked"]):
                one["asked"].insert(at, turn)
                self.save(one)
        return undo


def progress(one) -> str:
    """How far along it is, or that it's finished."""
    return f"Finished · {_progress(one)}" if one.get("finished") else _progress(one)


def _progress(one) -> str:
    """"5 of 8 sources · 1 of 3 from journals · 2 with something missing". For code, "4 pieces · 2 in the repo"."""
    if is_code(one):
        have, there, pages = len(one["pieces"]), sum(bool(p["placed"]) for p in one["pieces"]), len(one["sources"])
        return " · ".join(filter(None, [f"{have} piece{'' if have == 1 else 's'} of code" if have else "No code kept yet",
                                        f"{there} in the repo" if there else "", f"{pages} page{'' if pages == 1 else 's'}" if pages else ""]))
    asked, sources = one["assignment"], one["sources"]
    total = len(sources)
    if is_talk(one):
        some = len(one["slides"])
        return " · ".join(filter(None, [f"{some} slide{'' if some == 1 else 's'}" if some else "No slides yet", slides.minutes_words(one["slides"]),
                                        f"{total} of {asked['sources']} sources" if asked["sources"] else f"{total} source{'' if total == 1 else 's'}" if total else ""]))
    if is_study(one):
        some, now = len(one["cards"]), len(flashcards.to_study(one["cards"]))
        return " · ".join(filter(None, [f"{some} card{'' if some == 1 else 's'}" if some else "No cards yet", f"{now} to go over" if now else "",
                                        f"{total} source{'' if total == 1 else 's'}" if total else ""]))
    parts = [f"{total} of {asked['sources']} sources" if asked["sources"] else
             f"{total} source{'' if total == 1 else 's'}" if total else "" if is_biochem(one) and (one["molecules"] or one["reactions"]) else
             "Nothing in it yet" if is_biochem(one) else "No sources yet"]
    for kind, words in (("journal", "from journals"), ("book", "books")):
        if asked[kind]:
            parts.append(f"{sum(s['kind'] == kind for s in sources)} of {asked[kind]} {words}")
    if reactions := len(one["reactions"]):
        parts.insert(0, f"{reactions} reaction{'' if reactions == 1 else 's'}")
    if molecules := len(one["molecules"]):
        parts.insert(0, f"{molecules} molecule{'' if molecules == 1 else 's'}")
    if quotes := len(one["quotes"]):
        parts.append(f"{quotes} quotation{'' if quotes == 1 else 's'}")
    if lacking := sum(bool(citations.missing(s, one["style"])) for s in sources):
        parts.append(f"{lacking} with something missing")
    return " · ".join(filter(None, parts))


def left(one) -> str:
    """What the assignment still wants found: "3 more sources to find, 2 of them from journals". """
    if is_code(one) or is_study(one) or one.get("finished"):
        return ""
    asked, sources = one["assignment"], one["sources"]
    lacks = {k: max(0, asked[k] - sum(s["kind"] == k for s in sources)) for k in ("journal", "book")}
    more = max(asked["sources"] - len(sources), sum(lacks.values()))
    if more <= 0 or not (sources or asked["sources"] or asked["journal"] or asked["book"]):
        return ""
    kinds = [f"{lacks[k]} {words}" for k, words in (("journal", "from journals" if lacks["journal"] > 1 else "from a journal"),
                                                    ("book", "books" if lacks["book"] > 1 else "book")) if lacks[k]]
    if len(kinds) == 1 and sum(lacks.values()) == more:
        which = "journal" if lacks["journal"] else "book"
        return f"{more} more {which}{'' if which == 'book' else ' article'}{'' if more == 1 else 's'} to find"
    kinds = " and ".join(kinds)
    return f"{more} more source{'' if more == 1 else 's'} to find{f', {kinds}' if kinds else ''}"


REMIND = (3, 1, 0)  # (days before it's due)


def reminder(one, today=None) -> str:
    """What to say today of when it's due ("" if nothing). Said once on each of those days; Eclipse opened on a day between, as soon as it is."""
    when, today = date_of(one["assignment"]["due"]), today or datetime.date.today()
    if when is None or one.get("finished") or one["assignment"]["quiet"]:
        return ""
    days = (when - today).days
    if not 0 <= days <= REMIND[0]:
        return ""
    step = min(d for d in REMIND if days <= d)
    told = date_of(one["told"])
    if told is not None and told >= when - datetime.timedelta(days=step) and told <= today:
        return ""
    said = {0: "today", 1: "tomorrow"}.get(days, f"in {days} days")
    return f"“{one['name']}” is {'' if is_study(one) or is_talk(one) else 'due '}{said}"


def matching(one, words) -> dict:
    """{"sources", "molecules", "reactions", "pieces", "cards", "slides", "documents": the ids of those that say every one of the `words`}, in what they're
    called, who by, your notes and the quotations. (Not the whole text that's kept of a page.)"""
    wanted = citations._plain(words).split()
    quotes = {}
    for quote in one["quotes"]:
        quotes.setdefault(quote["source"], []).append(quote["text"])
    names = lambda s: [f"{a.get('given', '')} {citations.family(a)}" for a in s["authors"]]  # noqa: E731
    said = {"sources": lambda s: [s["title"], *names(s), s["container"], s["short"], s["publisher"], s["file"], s["doi"], s["url"],
                                  *(str(p) for p in s["date"][:1]), s["note"], *quotes.get(s["id"], [])],
            "molecules": lambda m: [m["title"], m["note"]],
            "reactions": lambda r: [r["title"], r["over"], r["under"], r["note"], *(s["title"] for s in r["left"] + r["right"])],
            "pieces": lambda p: [p["file"], p["title"], p["url"], p["license"], p["note"]],
            "cards": lambda c: [c["front"], c["back"], c["words"]],
            "slides": lambda s: [s["title"], s["body"], s["notes"]],
            "documents": lambda d: [d["name"]]}

    def fits(parts):
        text = citations._plain("\n".join(parts)).replace("’", "'")
        return all(word.replace("’", "'") in text for word in wanted)
    return {name: {e["id"] for e in one[name] if fits(says(e))} for name, says in said.items()}


def put_on_clipboard(text: str, markup: str):
    data = QMimeData()
    data.setText(text)
    data.setHtml(markup)
    QApplication.clipboard().setMimeData(data)


class ConstellationSection(LibrarySection):
    key, icon, symbol, title = "constellations", ICON, "star", "Constellations"

    def __init__(self, feature):
        self.feature = feature

    def entries(self):
        return [{"url": SCHEME + c["id"], "title": c["name"], "ts": c["used"], "subtitle": progress(c), "source": c}
                for c in self.feature.store.all()]

    def empty(self):
        return "No Constellations yet. File → New Constellation… keeps a paper's sources and quotations together, or the code you find for a project."

    def open(self, entry):
        self.feature.open(entry["source"])

    def remove(self, entry):
        self.feature.delete(entry["source"])


class KeptSource(SavedArticle):
    """A source's text as it was kept, in a tab. Words selected in it can be quoted (the only way for a PDF's)."""

    def __init__(self, feature, one, source, item, article):
        super().__init__(feature.window, item, article)
        if source is None or is_code(one):
            return
        self.quote = QPushButton("Quote Selection")
        self.quote.setObjectName("ReaderButton")
        self.quote.clicked.connect(lambda: feature.quote_kept(one, source, self.view.selectedText()))
        self.bar_row.insertWidget(self.bar_row.count() - 1, self.quote)


class ConstellationsFeature(Feature):
    name = "constellations"

    def __init__(self, window):
        super().__init__(window)
        self.store = Constellations(window)
        self.net = None
        self.dialog = None  # (the one form that's open)
        self.passed = set()  # {(id, page_key)}: open pages that aren't offered as sources any more
        self.unfolded = set()  # {id}: whose whole assignment is shown
        self.typed = {}  # {id: what's typed to look up in PubChem}
        self.looks = {}  # {a molecule, by id: what else its card shows ("pairs", "names", "ph")}
        self.solid = {}  # {a molecule shown in 3D, by id: how it's turned}
        self.lookup = Lookup(window)
        self.books = Books(window)
        self.makers = {}  # {id: cards_page.Maker}: Claude, writing flashcards
        self.slide_makers = {}  # {id: slides_page.Maker}: and slides
        self.typed_slides = {}  # {id: a presentation with something typed in its slides that isn't kept yet}
        self.showing = None  # (slides_show.Show: the presentation that's on)
        self._due = QTimer(window, interval=600_000, timeout=self.remind)
        self._first = QTimer(window, singleShot=True, interval=20_000, timeout=self.remind)  # (once Eclipse has settled)
        self.helpers = {}  # {id: constellation_ask.Helper}: what's being asked of Claude
        self.drafts = {}  # {id: draft_page.Draft}: what's being written
        self.errand = Errand(window)
        self.offered = {}  # (what the sidebar's button offers, in one: see `offer`)
        self._look = QTimer(window, singleShot=True, interval=120, timeout=self.look_at_page)
        self.projects = {}  # {id: code_project.Project}: a code one's searches, and its repo
        self.store.changed.connect(self._changed)

    def ready(self):
        self.settle()
        self._due.start()
        self._first.start()

    def remind(self):
        """What's due soon, said when you're there to see it: three days before, the day before, and on the day."""
        if not self.window.isActiveWindow():
            return
        for one in self.store.all():
            if said := reminder(one):
                one["told"] = datetime.date.today().isoformat()
                self.store.save(one, used=False)
                self.window.toast(said, lambda o=one: self.open(o), "Open")
                return  # (one at a time: the next in ten minutes)

    def shutdown(self):
        for draft in self.drafts.values():
            draft.save()
        for its_id, one in [*self.typed_slides.items()]:
            if self.store.get(its_id) is one:
                self.store.save(one, used=False)
        self.typed_slides.clear()
        if self.showing is not None:
            self.showing.end()

    def put_away(self):
        self.shutdown()

    def theme_changed(self):
        for room in self.window.store.rooms:
            if room.front.view is not None:
                room.front.view.refresh()

    # --- Where each one is: a room in a Space --------------------------------------------------------------

    def settle(self):
        """Every Constellation has its room (in the Space you're in, if it had none), and every room its Constellation."""
        tabs = self.window.store
        there = {one["id"]: one for one in self.store.all()}
        for its_id, one in there.items():
            room = tabs.room(its_id)
            if room is None:
                room = tabs.add_room(its_id, one["name"], tabs.outer_space)
            room.name = room.front.title = one["name"]
        for room in [r for r in tabs.rooms if r.id not in there and r.id not in self.store.later]:  # (its file's gone: the tabs in it aren't)
            if tabs.active_space is room:
                self.leave()
            room.home.today[:0] = [*room.pinned, *room.today]
            self._remove_room(room, keep_tabs=True)
        for tab in [t for t in tabs.all_tabs() if t.url.startswith(SCHEME) and not tabs.is_front(t)]:
            if id_in(tab.url) in there:  # (its page as a tab, from before they had rooms)
                self.window.delete_tab(tab)

    def _changed(self, its_id):
        one, room = self.store.get(its_id), self.window.store.room(its_id)
        if one is None:
            return
        if room is None:
            self.settle()
        elif room.name != one["name"]:
            room.name = room.front.title = one["name"]
            self.window.store.schedule_save()
            self.window.sidebar.update_nav()  # (the address says its name)
        self.window.sidebar.constellations_changed()

    def sign_of(self, room) -> dict:
        """What the sidebar shows for one."""
        one = self.store.get(room.id)
        if one is None:
            return {"id": room.id, "name": room.name, "sign": star_signs.for_id(room.id), "progress": "", "short": "", "count": ""}
        have, asked = (len(one["pieces"]), 0) if is_code(one) else (len(one["sources"]), one["assignment"]["sources"])
        said = progress(one)
        return {"id": room.id, "name": one["name"], "sign": one["sign"], "progress": said, "short": " · ".join(filter(None, [said.split(" · ")[0], due_words(one).replace("Due", "due").replace("Exam", "exam")])),
                "count": f"{have}/{asked}" if asked else str(have or "")}

    def rooms_in(self, space) -> list:
        """A Space's, as the sidebar lists them: not those you've finished."""
        return [r for r in self.window.store.rooms_in(space) if not (self.store.get(r.id) or {}).get("finished")]

    def set_finished(self, one, on=True):
        """Finished: out of the sidebar, and nothing's added to it from outside. All of it's kept, in the Library and ⌘T."""
        if on and self.window.store.active_space is self.window.store.room(one["id"]):
            self.leave()
        one["finished"] = on
        self.store.save(one, used=not on)
        if on:
            self.window.toast(f"“{one['name']}” is finished. It's in the Library", lambda: self.set_finished(one, False), "Undo")

    def here(self) -> dict | None:
        """The one you're in; or the last used of this Space's; or of all of them. (Not one that's finished, unless you're in it.)"""
        tabs = self.window.store
        if isinstance(tabs.active_space, Room):
            return self.store.get(tabs.active_space.id)
        mine = {r.id for r in tabs.rooms_in(tabs.active_space)}
        going = [c for c in self.store.all() if not c["finished"]]
        return next((c for c in going if c["id"] in mine), None) or next(iter(going), None)

    def enter(self, its_id):
        """Into it, on the page you were last on there. In it already: its own page."""
        room, one = self.window.store.room(its_id), self.store.get(its_id)
        if room is None or one is None:
            return
        self.store.use(one)
        if room is self.window.store.active_space:
            self.window.activate_tab(room.front)
        else:
            self.window.switch_space(room)

    def leave(self):
        if isinstance(self.window.store.active_space, Room):
            self.window.switch_space(self.window.store.outer_space)

    def in_or_out(self):
        if isinstance(self.window.store.active_space, Room):
            self.leave()
        elif (one := self.here()) is not None:
            self.enter(one["id"])
        else:
            self.new()

    def leave_keys(self) -> str:
        return for_here("⌃⌘K")

    def _remove_room(self, room, keep_tabs=False):
        tabs = self.window.store
        for tab in [room.front, *([] if keep_tabs else walk_tabs(room.pinned + room.today))]:
            tabs.remove_from_split(tab)
            self.window._remove_view(tab)
        tabs.rooms[:] = [r for r in tabs.rooms if r is not room]
        tabs._changed()

    def move_in(self, tab, its_id):
        room = self.window.store.room(its_id)
        if room is not None:
            here = tab is self.window.current_tab
            self.window.move_to_space(tab, room)
            if not here:
                self.window.toast(f"Moved into “{room.name}”", lambda: self.enter(its_id), "Go There")

    def drop(self, tabs, its_id=""):
        """Tabs dragged onto a Constellation go into it; onto the way out of the one you're in (no `its_id`), out to its Space."""
        window, inside = self.window, self.window.store.active_space
        to = window.store.room(its_id) if its_id else inside.home if isinstance(inside, Room) else None
        tabs = [t for t in tabs if t is not None and (window.store.locate(t) or (None,))[0] in (PINNED, TODAY)]
        if to is None or to is inside or not tabs:
            return
        following = window.current_tab in tabs
        window.move_tabs_to_space(tabs, to)
        what = "It’s" if len(tabs) == 1 else f"{len(tabs)} tabs are"
        there = (lambda: self.enter(its_id), "Go There") if its_id else (self.leave, "Go There")
        window.toast(f"{what} in “{to.name}” now", *(() if following else there))

    def set_sign(self, one, key):
        one["sign"] = key
        self.store.save(one, used=False)

    def sign_menu(self, its_id, pos):
        menu = self.window._menu()
        self.fill_sign_menu(menu, its_id)
        menu.exec(pos)

    def fill_sign_menu(self, menu, its_id):
        one, room = self.store.get(its_id), self.window.store.room(its_id)
        if one is None or room is None:
            return
        from . import constellation_share
        act, window = self.window._act, self.window
        tab = window.current_tab
        inside = room is window.store.active_space
        act(menu, "ph.sign-out" if inside else "ph.sign-in", f"Back to {room.home.name}".replace("&", "&&") if inside else "Open",
            self.leave if inside else lambda: self.enter(its_id))
        if tab is not None and not self.refusal(tab.url):
            act(menu, ICON, "Add This Page to It", lambda: self.add_tab(tab, one))
        constellation_share.fill_menu(self, window._submenu(menu, "ph.share-network", "Share"), one)
        act(menu, "ph.pencil-simple", "Name and Folder…" if is_code(one) else "Name and Assignment…", lambda: self.edit(one))
        signs = window._submenu(menu, "ph.sparkle", "Star Sign")
        for key, (name, _stars, _lines) in star_signs.SIGNS.items():
            choice = signs.addAction(star_signs.icon(key, window.theme.panel_text), name, lambda k=key: self.set_sign(one, k))
            choice.setCheckable(True)
            choice.setChecked(key == one["sign"])
        others = [s for s in window.store.spaces if s is not room.home]
        if others:
            into = window._submenu(menu, "ph.arrows-left-right", "Move to Space")
            for space in others:
                into.addAction(space.name.replace("&", "&&"), lambda s=space: self.move(room, s))
        menu.addSeparator()
        self.finish_item(menu, one)
        act(menu, "ph.trash", "Delete", lambda: self.delete(one))

    def finish_item(self, menu, one):
        act = self.window._act
        if one["finished"]:
            act(menu, "ph.arrow-counter-clockwise", "Not Finished", lambda: self.set_finished(one, False))
        else:
            act(menu, "ph.check-circle", "Finished", lambda: self.set_finished(one))

    def move(self, room, space):
        """Into another Space. (A page signed in with another profile opens again there.)"""
        window, inside = self.window, room is self.window.store.active_space
        if room.home.profile != space.profile:
            for tab in walk_tabs(room.pinned + room.today):
                window._destroy_view(tab)
        room.home_id = space.id
        window.store._changed()
        if inside:
            window.apply_theme()
            window._restore_space_tab()

    def edit(self, one):
        from .constellation_page import AssignmentForm

        def saved(values):
            one.update(name=values["name"], style=values["style"], assignment=values["assignment"], repo=values["repo"])
            self.store.save(one)
            if is_code(one):
                self.project(one["id"]).look()
        self._show(AssignmentForm(self, one, saved))

    # --- Adding a page -----------------------------------------------------------------------------------

    def refusal(self, url, page=None) -> str:
        """Why this page can't go in one ("" if it can)."""
        if page is not None and page.profile().isOffTheRecord():
            return "Nothing's kept from a private window"
        address = QUrl(url)
        if address.scheme() not in ("http", "https"):
            return "Only web pages can go in a Constellation"
        if any(matches_site(address.host(), site) for site in skipped_sites(self.window.store.settings)):
            return f"{display_host(url)} is one of your Excluded Sites (Settings → Privacy), so nothing's kept from it"
        return ""

    def _with_one(self, one, then):
        """`then(constellation)`, with the one given or the last used, or a new one if there are none."""
        one = one or self.here()
        if one is not None:
            then(one)
        else:
            self.new(then)

    def offer(self) -> dict:
        """What the button under its name does for the page on screen, while you're in one: {"says", "does", "about"}, or {}."""
        room, tab = self.window.store.active_space, self.window.current_tab
        one = self.store.get(room.id) if isinstance(room, Room) else None
        view = getattr(tab, "view", None)
        if one is None or tab is room.front or not hasattr(view, "page") or webengine.is_asleep(view.page()) or self.refusal(tab.url, view.page()):
            return {}
        if view.hasSelection() and view.selectedText().strip():
            return {"does": "quote", "says": "Keep Selected Code" if is_code(one) else "Quote Selected Words", "about": f"Keep what you've selected in “{one['name']}”"}
        if documents.attached(one["documents"], tab.url) is not None:
            return {"does": "show", "says": "Attached", "about": f"This is in the Documents of “{one['name']}”. Click to see it there"}
        if self.store.find(one, tab.url) is None and (which := documents.online(tab.url)):  # (yours to write in, as a rule: not a source)
            return {"does": "add", "says": f"Attach This {documents.ONLINE[which[0]].removeprefix('Google ')}", "about": f"Keep it with “{one['name']}”, under Documents. To cite it, add it as a source instead  ({for_here('⌥⌘K')})"}
        if self.store.find(one, tab.url) is not None:
            return {"does": "show", "says": "Added", "about": f"This page is in “{one['name']}”. Click to see it there"}
        if QUrl(tab.url).path().strip("/") in ("", "search"):  # (a site's front page, or a search)
            return {}
        return {"does": "add", "says": "Add This Page", "about": f"Keep this page in “{one['name']}”, with who wrote it and when  ({for_here('⌥⌘K')})"}

    def take_offer(self):
        does, tab = self.offer().get("does"), self.window.current_tab
        one = self.here()
        there = documents.online(tab.url) and self.store.find(one, tab.url) is None
        if does == "add" and there:
            self.attach_open(one, [tab])
        elif does == "show" and there:
            self.open_documents(one)
        elif does == "add":
            self.add_tab(tab, one)
        elif does == "quote":
            self.add_view(tab.view, one, quote=tab.view.selectedText())
        elif does == "show":
            source = self.store.find(one, tab.url)
            self.open(one)
            page = getattr(self.window.current_tab, "view", None)
            if hasattr(page, "show_source") and not is_code(one):
                page.show_source(source["id"])

    def look_at_page(self):
        """The page on screen, or what's selected in it, changed: its button says so."""
        if (offer := self.offer()) != self.offered:
            self.offered = offer
            self.window.sidebar.constellations_changed()
        if offer:
            self._look.start(500 if self.window.isActiveWindow() else 2000)  # (Qt doesn't always say that what's selected changed)

    def _look_soon(self):
        self._look.start(120)

    def tab_shown(self, _tab):
        self._look_soon()

    def url_changed(self, _tab, _url):
        self._look_soon()

    def load_finished(self, _tab, _ok):
        self._look_soon()

    def view_created(self, view, _tab):
        if hasattr(view, "selectionChanged"):
            view.selectionChanged.connect(self._look_soon)

    def add_typed(self, one, typed, done):
        """What's typed or pasted on its page: a DOI, looked up; a link, opened and read; anything else is searched for.
        done(what's wrong, or "")."""
        from .command_bar import to_url
        typed = " ".join(typed.split())
        if isbn := isbn_in(typed):
            def found_it(book, wrong):
                if self.store.get(one["id"]) is one:
                    if book is not None:
                        self.add_found(one, book)
                    done(wrong)
            self.books.isbn(isbn, found_it)
        elif doi := doi_in(typed):
            def got(found, wrong):
                if self.store.get(one["id"]) is not one:
                    return
                if found is None:
                    done(wrong)
                    return
                source, fresh = self.store.add(one, found)
                self._say_added(one, source, fresh, None)
                done("")
            self.look_up(doi, got)
        elif url := to_url(typed):
            self._add_link(one, url, done)
        else:
            from .command_bar import search_url
            self.window.open_url(search_url(typed, self.window.store.settings.get("search_engine", "google")))
            done("")

    def add_found(self, one, book):
        """A book from Open Library. (The same one again is the one that's here.)"""
        if self.store.get(one["id"]) is not one:
            return
        key = lambda s: (s["title"].casefold(), [citations.family(a).casefold() for a in s["authors"]], s["date"][:1], s["publisher"].casefold())  # noqa: E731
        same = next((s for s in one["sources"] if s["kind"] == "book" and key(s) == key(book)), None)
        source, fresh = (same, False) if same is not None else self.store.add(one, book)
        self._say_added(one, source, fresh, None)

    def _add_link(self, one, url, done):
        """The page at `url`, opened behind this one in here, and added once it's there."""
        if wrong := self.refusal(url):
            done(wrong)
            return
        if (source := self.store.find(one, url)) is not None:
            self._say_added(one, source, False, None)
            done("")
            return
        tab = self.window.open_url(url, background=True)
        view = getattr(tab, "view", None)
        if not hasattr(view, "loadFinished"):
            done("That page couldn't be opened")
            return
        waiting = [True]

        def loaded(ok):
            if not waiting or sip.isdeleted(view):
                return
            waiting.clear()
            if ok and self.store.get(one["id"]) is one:
                self.add_view(view, one)
                done("")
            else:
                done("That page didn't open. It's in a tab here, to see why")
        view.loadFinished.connect(loaded)
        QTimer.singleShot(30_000, lambda: loaded(False))

    def add_tab(self, tab=None, one=None, done=None):
        tab = tab or self.window.current_tab
        view = getattr(tab, "view", None)
        if tab is None or (wrong := self.refusal(tab.url, view.page() if hasattr(view, "page") else None)):
            self.window.toast("Open a web page first" if tab is None else wrong)
        elif not hasattr(view, "page") or webengine.is_asleep(view.page()):
            self.window.toast("Open that tab first, so its details can be read")
        else:
            self.add_view(view, one, done)

    def open_pages(self, one) -> list:
        """The tabs open in it (loaded, and ones that can be kept) that aren't its sources yet."""
        return [] if one is None or is_code(one) else [t for t in self._open_in(one) if not documents.online(t.url)]

    def open_online(self, one) -> list:
        """The Google Docs, Sheets and Slides open in it that aren't attached yet."""
        some = {documents.online(t.url): t for t in self._open_in(one) if documents.online(t.url)} if one is not None else {}
        return [t for t in some.values() if documents.attached(one["documents"], t.url) is None]

    def attach_open(self, one, tabs):
        for tab in tabs[:max(0, documents.MOST - len(one["documents"]))]:
            self.store.add_document(one, new_id(), documents.online_name(tab.title, tab.url), 0, tab.url)
        self._look_soon()
        name = documents.online_name(tabs[0].title, tabs[0].url)[:60] if len(tabs) == 1 else ""
        seen = getattr(getattr(self.window.current_tab, "view", None), "id", "") == one["id"] and one["view"] == "documents"
        self.window.toast(f"“{name}” attached to “{one['name'][:40]}”" if name else f"{len(tabs)} documents attached to “{one['name'][:40]}”",
                          *(() if seen else (lambda: self.open_documents(one), "Show")))

    def _open_in(self, one) -> list:
        room = self.window.store.room(one["id"])
        found = []
        for tab in walk_tabs(room.pinned + room.today) if room is not None else ():
            view = getattr(tab, "view", None)
            if (hasattr(view, "page") and not webengine.is_asleep(view.page())
                    and QUrl(tab.url).path().strip("/") not in ("", "search")  # (a site's front page, or a search)
                    and (one["id"], page_key(tab.url)) not in self.passed
                    and not self.refusal(tab.url, view.page()) and self.store.find(one, tab.url) is None):
                found.append(tab)
        return found

    def not_offered(self, one, tabs):
        """These aren't offered again, till Eclipse is next opened."""
        self.passed |= {(one["id"], page_key(tab.url)) for tab in tabs}

    def add_open(self, one, tabs):
        """Each of them, one after another."""
        left, before = list(tabs), len(one["sources"])
        self.not_offered(one, tabs)  # (one that turns out to be a source that's here already isn't offered again)

        def on(*_said):
            if self.store.get(one["id"]) is not one:
                return
            while left:
                tab = left.pop(0)
                view = getattr(tab, "view", None)
                if hasattr(view, "page") and not sip.isdeleted(view):
                    self.add_view(view, one, on)
                    return
            if (count := len(one["sources"]) - before) > 1:
                self.window.toast(f"Added {count} pages to “{one['name']}”")
        on()

    def highlighted(self, view, item, done):
        """Words you highlighted on a page in here, kept as a quotation too. done(the name of where, what takes it back), or
        done("", None) where they aren't."""
        room = self.window.store.active_space
        one = self.store.get(room.id) if isinstance(room, Room) else None
        if one is None or is_code(one) or self.refusal(view.url().toString(), view.page()):
            done("", None)
            return
        before = {e["id"] for e in one["sources"] + one["quotes"]}

        def kept(_one, source, added):
            def undo():
                if source["id"] not in before and len(self.store.quotes(one, source)) <= 1:
                    self.store.remove_source(one, source)
                elif added is not None and added["id"] not in before:
                    self.store.remove_quote(one, added)
            done(one["name"], undo)
        self.add_view(view, one, kept, item["text"], say=False)

    def add_view(self, view, one=None, done=None, quote="", say=True):
        """The page in `view`, as it is now, and (`quote`) the words of it that are selected. `say`: with a message of its own."""
        url, title = view.url().toString(), view.title()
        if wrong := self.refusal(url, view.page()):
            self.window.toast(wrong)
            return
        if is_code(one or self.here()) and self._keep_code(view, one or self.here(), quote, done):
            return
        if len(quote) > MAX_QUOTE:
            self.window.toast("That's too long for a quotation. Select less of it")
            return

        def read(raw, article):
            before = self._came_from(view, url, raw)

            def keep(one):
                if is_code(one) and not sip.isdeleted(view) and self._keep_code(view, one, quote, done):  # (one just made)
                    return
                source, fresh = self.store.add(one, details(raw, url, title), article, page=url, led=self._led(one, url, before))
                added = self.store.quote(one, source, quote) if quote.strip() else None
                if say:
                    self._say_added(one, source, fresh, added)
                if done is not None:
                    done(one, source, added)
            self._with_one(one, keep)

        def then(raw):
            if sip.isdeleted(view):
                return
            view.page().runJavaScript(EXTRACT, WORLD, lambda article: read(raw, article))

        def look(pdf):
            if sip.isdeleted(view):
                return
            if pdf:  # (its words are in its file, not its page)
                name = QUrl(url).fileName().removesuffix(".pdf") or title
                self.window.pdf_tabs.file(view, lambda path, over: self.add_pdf(path, one, done, url, name, quote, over),
                                          lambda: self.window.toast("That PDF couldn't be fetched. Save it, then add it from Downloads"))
            else:
                view.page().runJavaScript(READ, WORLD, then)
        self.window.pdf_tabs.ask(view, look)

    def _keep_code(self, view, one, quote, done=None) -> bool:
        """In a code project: the selected code, or the file whose page on GitHub this is. False if it's neither: a page like any."""
        from . import code_find
        url, title, project = view.url().toString(), view.title(), self.project(one["id"])

        def kept(piece, fresh):
            self.window.toast(f"{'Added to' if fresh else 'Already in'} “{one['name']}”", lambda: self.open(one), "Show")
            if done is not None:
                done(one, piece, None)
        if quote.strip():
            # (what the page says is selected has its lines and spaces as they are; a menu's may not)
            view.page().runJavaScript("String(getSelection())", WORLD, lambda said: project.keep_words(
                said if isinstance(said, str) and said.split() == quote.split() else quote, url, title, kept))
        elif code_find.blob(url) is not None:
            project.keep_page(url, kept)
        else:
            return False
        return True

    def quote_kept(self, one, source, words):
        from . import pdf_source
        if not words.strip():
            self.window.toast("Select the words first")
        elif len(words) > MAX_QUOTE:
            self.window.toast("That's too long for a quotation. Select less of it")
        elif self.store.get(one["id"]) is one and self.store.source(one, source["id"]) is source:
            quote = self.store.quote(one, source, " ".join(re.sub(r"(?m)^Page \d+$", "", words).split()) if source["leaves"] else words)
            where = quote["where"] or pdf_source.printed(source, quote["leaf"])
            at = f", p. {where}" if where else f", page {quote['leaf']} of the PDF" if quote["leaf"] else ""
            self.window.toast(f"Quotation added to “{one['name']}”{at}", lambda: self.open(one), "Show")

    # --- PDFs --------------------------------------------------------------------------------------------------

    def choose_pdfs(self, one=None):
        from PyQt6.QtWidgets import QFileDialog
        from .downloads import ytdlp_settings
        for path in QFileDialog.getOpenFileNames(self.window, "Add PDFs", ytdlp_settings(self.window.store)["folder"], "PDF (*.pdf)")[0][:30]:
            self.add_pdf(path, one)

    def add_pdf(self, path, one=None, done=None, url="", name="", quote="", over=None):
        """A PDF on this computer, read and kept. (Where it was downloaded from is its address, if Eclipse did that.)
        `url`, `name`, `over`: one open in a tab: where, what it's called, and what to call once it's read."""
        from . import pdf_source
        history = getattr(self.window, "download_history", None)
        url = url or (next((e.get("url") or "" for e in history.entries if e.get("path") == str(path)), "") if history is not None else "")
        name = name or pdf_source.Path(path).stem
        over = over or (lambda: None)
        if url and (wrong := self.refusal(url)):
            over()
            self.window.toast(wrong)
            return

        def read(got):
            over()
            article = pdf_source.article(got, name)

            def keep(one):
                found = got["found"]
                same = next((s for s in one["sources"] if s["file"] == line(name, 200) and s["leaves"] == got["count"]), None)
                if same is not None and not (found["doi"] or url):  # (nothing else to know it by)
                    self._say_added(one, same, False, None)
                    return
                source, fresh = self.store.add(one, found, article, page=url, leaves=got["count"], file=name)
                added = self.store.quote(one, source, quote) if quote.strip() else None
                if article is None or not source["offline"]:
                    self.window.toast(f"“{name}” is kept, without its text: " + ("it's a scan, with no words in it to read" if article is None else
                                                                               "it's too long, or too short"), lambda: self.open(one), "Show")
                elif source["doi"] and citations.missing(source, one["style"]) and not is_code(one):
                    self.window.toast(f"“{name}” added. Its DOI can fill in the rest", lambda: self.fill_in(one, source), "Look Up")
                else:
                    self._say_added(one, source, fresh, added)
                if done is not None:
                    done(one, source, added)
            self._with_one(one, keep)
        self.window.toast("Reading the PDF…")
        self.errand.run(lambda: pdf_source.read(path, url), read, lambda why: (over(), self.window.toast(why)))

    # --- Documents attached to one ------------------------------------------------------------------------------

    def choose_documents(self, one=None):
        from PyQt6.QtWidgets import QFileDialog
        from .downloads import ytdlp_settings
        self.attach(QFileDialog.getOpenFileNames(self.window, "Attach Documents", ytdlp_settings(self.window.store)["folder"])[0], one)

    def attach(self, paths, one=None, then=None):
        """Copies of these files, kept in it. (One downloaded from an Excluded Site isn't, as for a page there.) `then`: told the ids of
        them, those that were attached already too."""
        paths = [str(p) for p in paths]
        if paths:
            self._with_one(one, lambda one: self._attach(paths, one, then))

    def _attach(self, paths, one, then=None):
        from pathlib import Path
        history, sites = getattr(self.window, "download_history", None), skipped_sites(self.window.store.settings)
        came = {e.get("path"): e.get("url") or "" for e in history.entries} if history is not None else {}
        barred = {p for p in paths if came.get(p) and any(matches_site(QUrl(came[p]).host(), site) for site in sites)}
        wrong = [f"“{Path(p).name}” is from a site on your Excluded Sites" for p in paths if p in barred]
        paths = [p for p in paths if p not in barred]
        if len(paths) > (room := documents.MOST - len(one["documents"])):
            paths, wrong = paths[:max(0, room)], [*wrong, f"{documents.MOST} documents is the most one can have"]
        here = [(self.store.document(one, d), d["id"]) for d in one["documents"]]
        going = [(p, self.store.document_folder(one, its_id), its_id) for p in paths for its_id in [new_id()]]

        def work():
            done, there, wrong, twins = [], [*here], [], []
            for path, folder, its_id in going:
                if twin := next((its for other, its in there if documents.same(path, other)), ""):
                    twins.append(twin)
                    if then is not None:
                        continue
                    wrong.append(f"“{Path(path).name}” is attached already")
                    continue
                try:
                    documents.copy_in(path, folder)
                except documents.Refused as why:
                    wrong.append(str(why))
                    continue
                there.append((folder / Path(path).name, its_id))
                done.append((its_id, Path(path).name, there[-1][0].stat().st_size))
            return done, wrong, twins

        def copied(got):
            done, refused, twins = got
            if self.store.get(one["id"]) is not one:  # (deleted meanwhile, or come again from another computer)
                for _path, folder, _id in going:
                    shutil.rmtree(folder, ignore_errors=True)
                return
            for each in done:
                self.store.add_document(one, *each)
            if then is not None and (done or twins):
                then([each[0] for each in done] + twins)
            said = [] if then is not None else [f"“{done[0][1][:60]}” attached to “{one['name'][:40]}”" if len(done) == 1 else f"{len(done)} documents attached to “{one['name'][:40]}”"] if done else []
            not_in = [*wrong, *refused]
            said += not_in[:1] + ([f"{len(not_in) - 1} more couldn't be attached"] if len(not_in) > 1 else [])
            view = getattr(self.window.current_tab, "view", None)
            seen = getattr(view, "id", "") == one["id"] and one["view"] == "documents"
            show = () if seen or not done else (lambda: self.open_documents(one), "Show")
            if said:
                self.window.toast(". ".join(said), *show)
        if going:
            self.errand.run(work, copied, self.window.toast)
        elif wrong:
            self.window.toast(". ".join(wrong[:2]))

    # --- Slides (slides_page.py) ------------------------------------------------------------------------------

    def slide_maker(self, its_id):
        from .slides_page import Maker
        if its_id not in self.slide_makers:
            self.slide_makers[its_id] = Maker(self, its_id)
        return self.slide_makers[its_id]

    def outline(self, one, given=""):
        from .slides_page import OutlineForm
        self._show(OutlineForm(self, one, given))

    def outline_from(self, one, entry):
        """Slides from a document that's attached: its words are looked over first."""
        path = self.store.document(one, entry)
        if path is None:
            self.window.toast("Its file isn't here any more")
            return
        self.errand.run(lambda: documents.words(path), lambda said: self.outline(one, said) if self.store.get(one["id"]) is one else None, self.window.toast)

    def add_slides(self, one, some, also=""):
        """After those that are there, and shown."""
        some = [{k: v for k, v in s.items() if k != "id"} for s in some]
        first = not one["slides"]
        one["view"] = "slides"
        added = self.store.add_slides(one, some)
        if not added:
            self.window.toast(f"{slides.MOST} slides is the most one can have")
            return
        count = f"{len(added)} slide{'' if len(added) == 1 else 's'}"
        less = f". {slides.MOST} is the most one can have" if len(added) < len(some) else ""
        page = getattr(self.window.current_tab, "view", None)
        if getattr(page, "id", "") == one["id"]:
            page.slide = added[0]["id"]
        self.window.toast(f"{count} {'made' if first else 'added at the end'}{less}{'. ' + also if also else ''}", lambda: self.store.remove_slides(one, added), "Undo")

    def present(self, one=None, at=0, rehearse=False):
        """Full screen, from the `at`th."""
        from .slides_show import Show
        one = one or self.here()
        if not is_talk(one) or not one["slides"]:
            self.window.toast("There are no slides to show yet")
            return
        if self.showing is not None:
            self.showing.end()
        show = self.showing = Show(self.window, self.store, one, at, rehearse)

        def ended(i):
            self.showing = None
            page = getattr(self.window.current_tab, "view", None)
            if getattr(page, "id", "") == one["id"]:
                page.show_slide(show.deck.slides[i]["id"])
        show.ended.connect(ended)

    def choose_picture(self, one, slide):
        from PyQt6.QtWidgets import QFileDialog
        from .downloads import ytdlp_settings
        from .slide_view import PICTURES
        path = QFileDialog.getOpenFileName(self.window, "Choose a Picture", ytdlp_settings(self.window.store)["folder"], f"Pictures ({' '.join(f'*.{end}' for end in PICTURES)})")[0]
        if path:
            self.picture_on(one, slide, path)

    def picture_on(self, one, slide, path):
        """Attached, as a document is, and put on that slide."""
        def put(ids):
            if slide in one["slides"]:
                slide.update(picture=ids[0], layout=slide["layout"] if slide["layout"] in ("points", "picture") else "points")
                self.store.save(one)
        self.attach([path], one, put)

    def set_kind(self, one, kind):
        """A paper made a presentation, or back: nothing in it goes."""
        was = one["kind"], one["view"]

        def make(kind, view):
            if self.store.get(one["id"]) is one:
                one.update(kind=kind, view=view)
                self.store.save(one)
                self.window.sidebar.constellations_changed()
        make(kind, "slides" if kind == "talk" else "list")
        self.window.toast(f"“{one['name'][:40]}” is {'a presentation' if kind == 'talk' else 'a paper'} now. Everything in it is still there", lambda: make(*was), "Undo")

    def open_documents(self, one):
        one["view"] = "documents"
        self.store.save(one)
        self.open(one)

    def open_document(self, one, entry):
        """Its copy here: a PDF in a tab, as any is, and the rest in its own app. One online, in its tab if it's open."""
        if entry.get("url"):
            there = documents.online(entry["url"])
            room = self.window.store.room(one["id"])
            tab = next((t for t in walk_tabs(room.pinned + room.today) if documents.online(t.url) == there), None) if room is not None else None
            self.window.activate_tab(tab) if tab is not None else self.window.open_url(entry["url"])
            return
        path = self.store.document(one, entry)
        if path is None or not documents.opens(path.name):  # (never one that would run)
            self.window.toast("Its file isn't here any more" if path is None else f"{path.name} can't be opened from here", *(() if path is None else (
                lambda: self.show_document(one, entry), for_here("Show in Finder"))))
        elif documents.ending(path.name) == "pdf" and self.window.store.settings.get(PDFS, True):
            self.window.open_url(QUrl.fromLocalFile(str(path)).toString())
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self.window.toast(f"No app on this computer opens {path.name}", lambda: self.show_document(one, entry), for_here("Show in Finder"))

    def show_document(self, one, entry):
        from .downloads import reveal_in_finder
        path = self.store.document(one, entry)
        reveal_in_finder(str(path)) if path else self.window.toast("Its file isn't here any more")

    def read_assignment(self, one, entry):
        """Its words put in the assignment, and what they ask for filled in: nothing's kept till you've looked it over and pressed Save."""
        path = self.store.document(one, entry)
        if path is None:
            self.window.toast("Its file isn't here any more")
            return

        def read(said):
            if self.store.get(one["id"]) is one:
                self.edit(one)
                self.dialog.take_assignment(said)
        self.errand.run(lambda: documents.words(path), read, self.window.toast)

    # --- Where a source's opened ----------------------------------------------------------------------------------

    def show_quote(self, source, quote):
        """Where it's from: its page with the words marked, or the PDF at its page."""
        if source["leaves"]:
            self.open_source(source, quote["leaf"])
        else:
            self.window.open_url(at_words(source["url"], quote["text"]))

    def open_source(self, source, leaf=0):
        """Its page; or a PDF you still have (its address may not have it any more), at page `leaf`."""
        history = getattr(self.window, "download_history", None)
        found = next((e["path"] for e in history.entries if e.get("url") == source["url"] and os.path.exists(e["path"])), "") \
            if source["leaves"] and history is not None else ""
        url = QUrl.fromLocalFile(found) if found else QUrl(source["url"])
        if found and not self.window.store.settings.get(PDFS, True):
            QDesktopServices.openUrl(url)
            return
        if leaf:
            url.setFragment(f"page={leaf}")
        self.window.open_url(url.toString() if leaf or found else source["url"])

    def fill_in(self, one, source):
        """Its form, with its DOI looked up: nothing's kept till you've looked it over and pressed Save."""
        from .constellation_page import SourceForm
        form = SourceForm(self, one, source)
        self._show(form)
        form.look_up()

    def file_actions(self, path):
        from . import constellation_share
        from .pdf_source import is_pdf
        if str(path).lower().endswith(constellation_share.SUFFIX):
            return [("Open Constellation", lambda: self.open_file(path))]
        out = [(f"Add to {self._to()}", lambda: self.add_pdf(path))] if is_pdf(path) else []
        if isinstance(self.window.store.active_space, Room) and (one := self.here()) is not None:  # (only inside one: it'd be on every download)
            out.append((f"Attach to “{one['name'][:40]}”", lambda: self.attach([path], one)))
        return out

    def open_file(self, path):
        """One someone sent (constellation_share.py), opened from the Finder, the Dock or your downloads."""
        from . import constellation_share
        if not str(path).lower().endswith(constellation_share.SUFFIX):
            return None
        constellation_share.open_file(self, path)
        return True

    def choose_file(self):
        from .constellation_share import choose_file
        choose_file(self)

    def share(self, one=None):
        from .constellation_share import send
        if (one := one or self.here()) is not None:
            send(self, one)
        else:
            self.window.toast("There's no Constellation to share yet")

    def _came_from(self, view, url, raw) -> str:
        """The page a link to this one was followed on ("" if it wasn't one, or it can't be told)."""
        if sip.isdeleted(view):
            return ""
        behind = [i.url().toString() for i in reversed(view.history().backItems(10))]
        before = next((a for a in behind if page_key(a) != page_key(url)), "")
        if not before:  # (the first in its tab: opened from another's)
            return next((t.came_from for t in self.window.store.all_tabs() if t.view is view), "")
        said = QUrl(str((raw if isinstance(raw, dict) else {}).get("referrer") or "")).host()
        return before if said and said == QUrl(before).host() else ""  # (typed in, or from a bookmark, there's none)

    def _led(self, one, url, before) -> str:
        found = self.store.find(one, before) if before else None
        return found["id"] if found is not None and found is not self.store.find(one, url) else ""

    def _say_added(self, one, source, fresh, quote):
        lacking = [] if is_code(one) or is_study(one) else [citations.words_for(f, source) for f in citations.missing(source, one["style"])]
        what = "Quotation added to" if quote else "Added to" if fresh else "Already in"
        text = f"{what} “{one['name']}”"
        if lacking:
            text += f" · no {lacking[0]} found" if len(lacking) == 1 else f" · no {', '.join(lacking[:-1])} or {lacking[-1]} found"
        self.window.toast(text, lambda: self.open(one), "Show")

    # --- Making and opening --------------------------------------------------------------------------------

    def new(self, then=None):
        from .constellation_page import AssignmentForm

        def made(values):
            one = self.store.new(values["name"], values["style"], values["assignment"], values["kind"], values["repo"])
            (then or self.open)(one)
        self._show(AssignmentForm(self, None, made))

    def has_button(self) -> bool:
        return self.window.store.settings.get(BUTTON) is not False

    def set_button(self, on):
        """The sidebar's New Constellation, there or not."""
        self.window.store.settings[BUTTON] = on
        self.window.store.schedule_save()
        self.window.sidebar.constellations_changed()

    def hide_button(self):
        self.set_button(False)
        self.window.toast("Hidden. File → New Constellation… is still there, and Settings brings the button back", lambda: self.set_button(True))

    def button_menu(self, pos):
        menu = self.window._menu()
        act = self.window._act
        act(menu, "ph.plus", "New Constellation…", self.new)
        act(menu, "ph.folder-open", "Open Constellation File…", self.choose_file)
        if done := [c for c in self.store.all() if c["finished"]]:
            finished = self.window._submenu(menu, "ph.check-circle", "Finished Ones")
            for one in done[:20]:
                finished.addAction(line(one["name"], 60).replace("&", "&&"), lambda one=one: self.open(one))
        menu.addSeparator()
        act(menu, "ph.eye-slash", "Hide This Button", self.hide_button)
        menu.exec(pos)

    def _show(self, form):
        if self.dialog is not None and not sip.isdeleted(self.dialog):
            self.dialog.close()
        self.dialog = form
        form.show()

    def open(self, one):
        """Its own page, inside it."""
        room = self.window.store.room(one["id"])
        if room is not None:
            self.store.use(one)
            self.enter_front(room)

    def helper(self, its_id):
        from .constellation_ask import Helper
        if its_id not in self.helpers:
            self.helpers[its_id] = Helper(self, its_id)
        return self.helpers[its_id]

    def maker(self, its_id):
        from .cards_page import Maker
        if its_id not in self.makers:
            self.makers[its_id] = Maker(self, its_id)
        return self.makers[its_id]

    def draft(self, its_id):
        from .draft_page import Draft
        if its_id not in self.drafts:
            self.drafts[its_id] = Draft(self, its_id)
        return self.drafts[its_id]

    def project(self, its_id):
        from .code_project import Project
        if its_id not in self.projects:
            self.projects[its_id] = Project(self, its_id)
        return self.projects[its_id]

    def open_view(self, view):
        """Its page, showing its star map, or what you ask Claude."""
        one = self.here()
        if one is not None:
            if view == "ask":
                self.helper(one["id"]).focused = True
            one["view"] = view
            self.store.save(one)
            self.open(one)

    def open_in(self, its_id, view, file=""):
        """A code project's page, showing one of its files."""
        one = self.store.get(its_id)
        if is_code(one):
            one["view"] = view
            self.store.save(one)
            self.open(one)
            if file:
                self.project(its_id).open_file(file)

    def enter_front(self, room):
        if room is not None:
            room.active_tab_id = room.front.id
            self.window.activate_tab(room.front) if room is self.window.store.active_space else self.window.switch_space(room)

    def open_kept(self, one, source):
        url, window = f"{KEPT}{one['id']}.{source['id']}", self.window
        tab = next((t for t in window.store.all_tabs() if t.url == url), None)
        if tab is None:
            self.open(one)  # (it opens in there)
        window.activate_tab(tab) if tab is not None else window.open_url(url)

    def delete(self, one, how=""):
        """Gone, with the tabs in it. Undo has them back."""
        if one["id"] in self.helpers:
            self.helpers[one["id"]].stop()
        if one["id"] in self.drafts:
            self.drafts[one["id"]].save()
        for makers in (self.makers, self.slide_makers):
            if one["id"] in makers:
                makers[one["id"]].stop()
        window, room = self.window, self.window.store.room(one["id"])
        count = 0
        if room is not None:
            count = len(list(walk_tabs(room.pinned + room.today)))
            if room is window.store.active_space:
                self.leave()
            self._remove_room(room)
        undone = self.store.delete(one)

        def undo():
            if room is not None and window.store.room(room.id) is None:
                window.store.rooms.append(room)  # (first: it'd be given a new, empty one)
            undone()
            window.store._changed()
        window.sidebar.constellations_changed()
        with_tabs = f" with its {count} tab{'s' if count != 1 else ''}" if count else ""
        window.toast(f"“{one['name']}” deleted{how}{with_tabs}{'. Its folder of code is still there' if one['repo'] else ''}", undo)

    def view_for(self, tab):
        if tab.url.startswith(KEPT):
            return self._kept_view(tab)
        if not tab.url.startswith(SCHEME):
            return None
        from .constellation_page import ConstellationPage
        return ConstellationPage(self, id_in(tab.url))

    def _kept_view(self, tab):
        first, _, second = tab.url[len(KEPT):].partition(".")
        one = self.store.get(first) if _ID.fullmatch(first) else None
        source = self.store.source(one, second) if one is not None else None
        article = self.store.article(one, source) if source is not None else None
        item = {"id": second, "url": (source or {}).get("url", ""), "title": (source or {}).get("title") or tab.title or "Source"}
        view = KeptSource(self, one, source, item, article or {"title": item["title"], "site": "Constellation",
                                                         "html": "<p>This page's text is no longer kept.</p>"})
        self.window.emit("reader_made", view)
        return view

    # --- Looking up a DOI ------------------------------------------------------------------------------------

    def look_up(self, doi, done) -> QNetworkReply | None:
        """done(a source, "") with what doi.org says about it, or done(None, why not)."""
        if self.net is None:
            self.net = QNetworkAccessManager(self.window)
        request = QNetworkRequest(QUrl("https://doi.org/" + bytes(QUrl.toPercentEncoding(doi, b"/")).decode()))
        request.setRawHeader(b"Accept", b"application/vnd.citationstyles.csl+json")
        request.setTransferTimeout(15_000)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        for control in (QNetworkRequest.Attribute.CookieLoadControlAttribute, QNetworkRequest.Attribute.CookieSaveControlAttribute):
            request.setAttribute(control, QNetworkRequest.LoadControl.Manual)
        reply = self.net.get(request)
        reply.downloadProgress.connect(lambda got, _all: got > 5_000_000 and reply.abort())

        def finished():
            fine = reply.error() == QNetworkReply.NetworkError.NoError
            missing = reply.error() == QNetworkReply.NetworkError.ContentNotFoundError
            body = bytes(reply.readAll()) if fine else b""
            reply.deleteLater()
            try:
                found = from_csl(json.loads(body)) if fine else None
            except (ValueError, RecursionError):
                found = None
            if found and found["title"]:
                done({**found, "doi": found["doi"] or doi}, "")
            else:
                done(None, "doi.org doesn't know that DOI" if missing else "doi.org didn't answer. Try again in a moment" if not fine
                     else "doi.org had no details for that DOI")
        reply.finished.connect(finished)
        return reply

    # --- Where it's offered --------------------------------------------------------------------------------

    def _to(self) -> str:
        one = self.here()
        return "a Constellation…" if one is None else f"“{one['name'][:40]}”"

    def library_sections(self):
        return [ConstellationSection(self)]

    def tab_menu(self, menu, tab, kind):
        where = self.window.store.locate(tab)
        rooms = [r for r in self.window.store.rooms if where is not None and r is not where[1] and not (self.store.get(r.id) or {}).get("finished")]
        if rooms and kind != FAVORITES:
            into = self.window._submenu(menu, ICON, "Move into Constellation")
            for room in rooms[:12]:
                into.addAction(star_signs.icon(self.sign_of(room)["sign"], self.window.theme.panel_text),
                               room.name[:60].replace("&", "&&"), lambda r=room: self.move_in(tab, r.id))
        if QUrl(tab.url).scheme() not in ("http", "https"):
            return
        act, kept = self.window._act, [c for c in self.store.all() if not c["finished"]]
        if len(kept) < 2:
            act(menu, ICON, f"Add to {self._to()}".replace("&", "&&"), lambda: self.add_tab(tab))
            return
        sub = self.window._submenu(menu, ICON, "Add to Constellation")
        for one in kept[:12]:
            act(sub, ICON, one["name"][:60].replace("&", "&&"), lambda one=one: self.add_tab(tab, one))
        sub.addSeparator()
        act(sub, "ph.plus", "New Constellation…", lambda: self.new(lambda one: self.add_tab(tab, one)))

    def page_menu(self, menu, request, view, tab):
        if not self.refusal(view.url().toString(), view.page()):
            menu_item(menu.addAction(f"Add Page to {self._to()}".replace("&", "&&"), lambda: self.add_view(view)), "page", ICON)

    def selection_menu(self, menu, view, text):
        from PyQt6.QtGui import QAction
        if not text.strip() or self.refusal(view.url().toString(), view.page()):
            return []
        code = is_code(self.here())
        action = menu_item(QAction(f"{'Keep Code' if code else 'Quote'} in {self._to()}".replace("&", "&&"), menu), "selection",
                           "ph.code" if code else "ph.quotes")
        action.triggered.connect(lambda: self.add_view(view, quote=text))
        return [action]

    def commands(self):
        inside, here = isinstance(self.window.store.active_space, Room), self.here()
        code = is_code(here)
        return [("Add This Page to a Constellation", ICON, self.add_tab), ("New Constellation", ICON, self.new),
                *([("Write a Draft", "ph.pencil-line", lambda: self.open_view("draft"))] if here and not code and not is_study(here) and not is_talk(here) else []),
                *([("Slides", "ph.presentation", lambda: self.open_view("slides")), ("Present These Slides", "ph.presentation-chart", self.present)] if is_talk(here) else []),
                *([("Flashcards", "ph.cards", lambda: self.open_view("cards"))] if here and not code else []),
                *([("Star Map", ICON, lambda: self.open_view("map"))] if here and not code else []),
                *([("Ask About This Constellation", "ph.sparkle", lambda: self.open_view("ask"))] if here else []),
                *([("Molecules", "ph.flask", lambda: self.open_view("molecules"))] if is_biochem(here) else []),
                *([("Find Code", "ph.code", lambda: self.open_view("find"))] if code else []),
                ("Add a PDF to a Constellation", "ph.file-pdf", self.choose_pdfs),
                *([("Attach a Document", "ph.paperclip", lambda: self.choose_documents(here)),
                   ("Documents in This Constellation", "ph.files", lambda: self.open_view("documents"))] if here else []),
                *([("Share This Constellation", "ph.share-network", self.share)] if here else []),
                ("Open a Constellation File", ICON, self.choose_file),
                *([("Leave Constellation", "ph.sign-out", self.leave)] if inside else []),
                ("Show Constellations", ICON, lambda: self.window.open_library("constellations"))]

    def menus(self, add, menus, bar):
        add(menus["File"], "New Constellation…", "", self.new)
        add(menus["File"], "Open Constellation File…", "", self.choose_file)
        add(menus["File"], "Add to Constellation", KEYS, self.add_tab)
        add(menus["File"], "Share Constellation…", "", self.share)
        add(menus["File"], "Enter / Leave Constellation", INSIDE_KEYS, self.in_or_out)

    def command_results(self, bar, query, seen):
        from .command_bar import Result
        words = query.lower().split()
        if getattr(bar, "mode", "") == "split" or len(query.strip()) < 2:
            return []
        found = []
        for one in self.store.all():
            key = SCHEME + one["id"]
            if key not in seen and all(w in one["name"].lower() for w in words) and len(found) < 3:
                seen.add(key)
                found.append(Result(one["name"], progress(one), "Constellation", bar._icon(ICON), lambda one=one: self.open(one)))
        return found


FEATURE = ConstellationsFeature

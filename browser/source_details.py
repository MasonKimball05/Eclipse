# What a page says about itself, for citing it: who wrote it, when, in what. READ gathers what's there, as it is (the tags
# journals put in for this, the data news sites put in for search engines, the page's own title); `details` makes a source
# of it (citations.py says what's in one).
#
# A page can say anything, so all of it is taken as plain words, cut to length, and nothing is made up to fill a gap: an
# author that's an address or the site itself isn't one, 03/04/2020 is only 2020 (March or April?), and the day a page was
# last changed isn't the day it came out.

import datetime
import json
import html
import re

from PyQt6.QtCore import QUrl

from .models import display_host

_INITIALS = re.compile(r"[A-Z]{1,2}|[B-DF-HJ-NP-TV-Z]{3}")  # (Watson JD, as PubMed has them; three with a vowel are likelier a name)
LONG = {"title": 500, "container": 200, "short": 120, "publisher": 200, "volume": 30, "issue": 30, "pages": 40, "edition": 40, "doi": 200,
        "url": 2000}
MOST_AUTHORS = 100
DOI = re.compile(r"10\.\d{4,9}/[^\s\"'<>?#]+")
NEWS_SITES = {"bbc.com", "bbc.co.uk", "bet.com", "bloomberg.com", "cnn.com", "huffpost.com", "msnbc.com", "reuters.com",
              "salon.com", "vox.com"}  # (news with no newspaper: APA cites its articles as web pages)

READ = r"""
(() => {
  const cut = (text, n) => String(text == null ? "" : text).slice(0, n);
  const tags = {};
  let count = 0;
  for (const tag of document.querySelectorAll("meta[name], meta[property]")) {
    const name = (tag.getAttribute("name") || tag.getAttribute("property")).toLowerCase();
    if (!/^(citation_|dc\.|dcterms\.|og:|article:|author$|date$|book:)/.test(name) || ++count > 400) continue;
    (tags[name] = tags[name] || []).push(cut(tag.content, 1000));
  }
  const data = [];
  for (const script of [...document.querySelectorAll('script[type="application/ld+json"]')].slice(0, 12)) {
    if (script.textContent.length < 400000) data.push(script.textContent);
  }
  const canonical = document.querySelector('link[rel="canonical"]');
  const heading = document.querySelector("h1");
  return {tags, data, title: cut(document.title, 1000), heading: cut(heading ? heading.innerText : "", 1000),
          canonical: canonical ? cut(canonical.href, 2000) : "", referrer: cut(document.referrer, 2000),
          // (a wiki's page as it is now, whatever's done to it later)
          version: cut((document.querySelector("#t-permalink a") || {}).href, 2000)};
})()
"""

MONTHS = {name: i + 1 for i, name in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_PARTICLES = {"van", "von", "de", "der", "den", "del", "della", "di", "da", "dos", "du", "la", "le", "ten", "ter", "bin", "al"}
_SUFFIX = re.compile(r"^(jr\.?|sr\.?|ii|iii|iv)$", re.I)
_GROUP = re.compile(r"\b(staff|editors?|editorial|team|desk|news|press|university|college|institutes?|association|society|agency|"
                    r"department|ministry|organi[sz]ation|foundation|committee|council|group|inc|ltd|llc|centers?|centres?|"
                    r"bureau|office|contributors|reuters|board|museum|library|company)\b", re.I)
_NOBODY = {"admin", "administrator", "author", "unknown", "none", "null", "undefined", "user", "guest", "anonymous", "by"}
_ARTICLES = {"newsarticle", "article", "blogposting", "scholarlyarticle", "reportagenewsarticle", "analysisnewsarticle",
             "opinionnewsarticle", "technicalarticle", "techarticle", "report", "medicalscholarlyarticle", "webpage", "book"}


def line(value, longest=300) -> str:
    """Whatever it is, as one line of plain words."""
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return ""
    text = "".join(c if c.isprintable() else " " for c in str(value))
    return " ".join(text.split())[:longest]


# --- Names ----------------------------------------------------------------------------------------------------------

def _dotted(given: str) -> str:
    """"JA" → "J. A."."""
    return " ".join(f"{c}." for c in given) if len(given) > 1 and _INITIALS.fullmatch(given) else given


_AFTER_A_NAME = r"(?:M\.?D|D\.?O|Ph\.?D|R\.?N|R\.?D|M\.?P\.?H|J\.?D|D\.?D\.?S|D\.?V\.?M|PharmD|Psy\.?D|Ed\.?D|M\.?Sc|B\.?Sc|M\.?B\.?A|FACP|FACS|MBBS|LCSW)\.?"
_DEGREES = re.compile(rf"(?P<name>[^,;]*[^\s,;]\s+[^\s,;]+?)(?:,?\s+{_AFTER_A_NAME}|,\s*(?:M\.?A|M\.?S|B\.?S|B\.?A|{_AFTER_A_NAME})\.?)+(?=\s*(?:[,;]|$|and\b|&))")


def _no_degrees(text: str) -> str:
    """"Jane Doe, MD, PhD" → "Jane Doe". ("Watson MD" is by initials: only after a whole name; and so is "van Dyke MD".)"""
    return _DEGREES.sub(lambda m: m[0] if m["name"].split()[-2].casefold() in _PARTICLES else m["name"], text)


def person(name: str) -> dict | None:
    """"Heather A. Piwowar" or "Piwowar, Heather A." → who that is; an organization stays whole."""
    name = re.sub(r"^\s*by\s+", "", line(name, 200), flags=re.I).strip(" ,;")
    if not name or "://" in name or name.startswith(("@", "www.")) or "@" in name or name.casefold() in _NOBODY \
            or not re.search(r"[^\W\d_]", name):
        return None
    if _GROUP.search(name) or re.search(r"\d|&", name):
        return {"literal": name}
    name = _no_degrees(name)
    if "," in name:
        parts = [p.strip() for p in name.split(",") if p.strip()]
        while len(parts) > 2 and re.fullmatch(rf"M\.?A\.?|M\.?S\.?|{_AFTER_A_NAME}", parts[-1]):
            parts.pop()  # (Doe, Jane, MPH)
        found = {"family": parts[0]}
        rest = [p for p in parts[1:] if not _SUFFIX.match(p)]
        if len(rest) > 1:
            return {"literal": name}
        if rest:
            found["given"] = _dotted(rest[0])
        if suffix := next((p for p in parts[1:] if _SUFFIX.match(p)), ""):
            found["suffix"] = suffix
        return found if rest else person(f"{parts[0]} {suffix}") if suffix and " " in parts[0] else found
    words = name.split()
    suffix = words.pop() if len(words) > 2 and _SUFFIX.match(words[-1]) else ""
    if len(words) == 1 or len(words) > 5:
        return {"literal": name}
    if (_INITIALS.fullmatch(words[-1]) and words[-1] != "X" or re.fullmatch(r"(?:[A-Z]\.-?){1,3}", words[-1])) and \
            any(c.islower() for w in words[:-1] for c in w) and "." not in "".join(words[:-1]):
        return {"family": " ".join(words[:-1]), "given": _dotted(words[-1]), **({"suffix": suffix} if suffix else {})}
    at = len(words) - 1
    while at > 1 and words[at - 1].lower() in _PARTICLES:
        at -= 1
    return {"family": " ".join(words[at:]), "given": " ".join(words[:at]), **({"suffix": suffix} if suffix else {})}


def people(text: str) -> list[dict]:
    """A line with everybody in it: "Jane Doe and John Smith", "Doe, Jane; Smith, John", "Jane Doe, John Smith"."""
    text = re.sub(r"^\s*by\s+", "", line(text, 2000), flags=re.I)
    parts = re.split(r"\s*;\s*", _no_degrees(text))
    if len(parts) == 1 and not _GROUP.search(text):
        parts = re.split(r",?\s+(?:and|&)\s+", text)
        # (commas between whole names, not between a family name and the rest of it)
        parts = [name for part in parts for name in
                 (part.split(",") if "," in part and all(len(n.split()) > 1 for n in part.split(",")) else [part])]
    return [p for p in map(person, parts) if p]


def _unique(found) -> list[dict]:
    out = []
    for one in found:
        if one and one not in out:
            out.append(one)
    return out[:MOST_AUTHORS]


# --- Dates ----------------------------------------------------------------------------------------------------------

def _made(year, month=None, day=None) -> list[int]:
    year, month, day = int(year), int(month or 0), int(day or 0)
    if not 1000 <= year <= 2100:
        return []
    if not 1 <= month <= 12:
        return [year]
    if not 1 <= day <= (29 if month == 2 else 30 if month in (4, 6, 9, 11) else 31):
        return [year, month]
    return [year, month, day]


def _in_utc(text) -> bool:
    """A time given in UTC. (Midnight is a day with no time given.)"""
    return bool(re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d.*(Z|[+-]00:?00)$", text)) and "T00:00" not in text


def day_unsure(text) -> bool:
    """Whether the day depends on where you are: that evening in America is already the next day in UTC. The page's own
    is one of the two, and which can't be told from here."""
    text = line(text, 80)
    return _in_utc(text) and date(text) != _made(text[:4], text[5:7], text[8:10])


def date(text) -> list[int]:
    """"2007/03/21", "2020-01-08T09:00Z", "21 March 2007", "Mar. 2007", "2007" → [2007, 3, 21]…; [] if it isn't clear."""
    text = line(text, 80)
    if _in_utc(text):  # (the day it was here, as pages mostly show it: day_unsure says when to look)
        try:
            here = datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone()
            return _made(here.year, here.month, here.day)
        except (ValueError, OverflowError, OSError):
            pass
    if found := re.match(r"(\d{4})\s+([A-Za-z]{3,9})\.?(?:\s+(\d{1,2}))?\b", text):  # ("2008 Apr 29")
        return _made(found[1], MONTHS.get(found[2][:3].lower()), found[3])
    if found := re.match(r"(\d{4})(?:[-/.](\d{1,2})(?:[-/.](\d{1,2}))?)?(?!\d)", text):
        return _made(*found.groups())
    if found := re.match(r"(\d{4})(\d\d)(\d\d)(?!\d)", text):
        return _made(*found.groups())
    if found := re.search(r"\b([A-Za-z]{3,9})\.?\s+(?:(\d{1,2})(?:st|nd|rd|th)?,?\s+)?(\d{4})\b", text):
        month = MONTHS.get(found[1][:3].lower())
        before = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?$", text[:found.start()])
        return _made(found[3], month, found[2] or (before[1] if before else None))
    if found := re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})$", text):
        a, b = int(found[1]), int(found[2])
        if a > 12:
            return _made(found[3], b, a)
        return _made(found[3], a, b) if b > 12 or a == b else _made(found[3])
    return []


def date_words(value) -> str:
    """For a box to type in: [2007, 3, 21] → "2007-03-21"."""
    return "-".join(f"{part:02d}" for part in value or [])


# --- The page --------------------------------------------------------------------------------------------------------

def _things(data) -> list[dict]:
    """What's described in the page's JSON-LD, the article before the page it's on."""
    found = []

    def walk(value, depth=0):
        if depth > 5 or len(found) > 200:
            return
        if isinstance(value, list):
            for one in value[:200]:
                walk(one, depth + 1)
        elif isinstance(value, dict):
            kinds = value.get("@type")
            kinds = {str(k).lower() for k in (kinds if isinstance(kinds, list) else [kinds])}
            if kinds & _ARTICLES:
                found.append((kinds, value))
            walk(value.get("@graph"), depth + 1)
            walk(value.get("mainEntity"), depth + 1)
    for text in data if isinstance(data, list) else []:
        try:
            walk(json.loads(text))
        except (ValueError, TypeError, RecursionError):
            continue
    return sorted(found, key=lambda f: f[0] <= {"webpage"})


def _ld_names(value) -> list[dict]:
    out = []
    for one in value if isinstance(value, list) else [value]:
        if isinstance(one, dict):
            name = one.get("name")
            name = line(name[0] if isinstance(name, list) and name else name, 200)
            if "organization" in str(one.get("@type", "")).lower():
                out.append({"literal": name} if name and "://" not in name else None)
            else:
                out += people(name)
        elif isinstance(one, str):
            out += people(one)
    return [p for p in out if p]


def _ld_name(value) -> str:
    value = value[0] if isinstance(value, list) and value else value
    return line(value.get("name") if isinstance(value, dict) else value)


def doi_in(text) -> str:
    found = DOI.search(QUrl.fromPercentEncoding(line(text, 2000).encode()))
    return found[0].rstrip(".,;)") if found else ""


def _page_title(raw, site) -> str:
    """The page's title without the site's name on the end of it ("A Page | The Site")."""
    title = line(raw.get("title"), LONG["title"])
    heading = line(raw.get("heading"), LONG["title"])
    if heading and heading.casefold() in title.casefold():
        return heading
    for between in (" | ", " - ", " – ", " — ", " · "):
        head, _, tail = title.rpartition(between)
        if head and site and tail.strip().casefold() == site.casefold():
            return head.strip()
    return title or heading


def details(raw, url: str, tab_title: str = "") -> dict:
    """A source, from what READ found on the page at `url`."""
    raw = raw if isinstance(raw, dict) else {}
    tags = raw.get("tags") if isinstance(raw.get("tags"), dict) else {}

    def every(*names):
        return next((found for name in names if (found := [v for v in map(line, tags.get(name) or []) if v])), [])

    def one(*names):
        return (every(*names) or [""])[0]
    things = _things(raw.get("data"))
    kinds, thing = things[0] if things else (set(), {})
    host = display_host(url).lower()
    site = one("og:site_name") or _ld_name(thing.get("isPartOf")) or _ld_name(thing.get("publisher"))
    journal, book = one("citation_journal_title"), one("citation_inbook_title", "citation_book_title")
    # Which sort of thing it is
    if journal or "scholarlyarticle" in kinds or "medicalscholarlyarticle" in kinds:
        kind = "journal"
    elif book:
        kind = "chapter"
    elif one("citation_isbn", "book:isbn") or "book" in kinds:
        kind = "book"
    elif any("newsarticle" in k for k in kinds) and not any(host == s or host.endswith("." + s) for s in NEWS_SITES):
        kind = "news"
    else:
        kind = "web"
    # Who (each has a tag of its own where they're for citing; elsewhere one may have everybody)
    cited = tags.get("citation_author") or []
    authors = [p for v in cited for p in ([person(v)] if len(cited) > 1 or ";" not in line(v) else people(v))]
    authors = authors or [p for v in tags.get("citation_authors") or [] for p in people(v)]
    authors = authors or _ld_names(thing.get("author"))
    authors = authors or [p for v in every("dc.creator", "dcterms.creator") for p in people(v)]
    authors = authors or [p for v in every("author", "article:author") for p in people(v)]
    container = journal or book or one("citation_conference_title") or site
    if len(authors) == 1 and "literal" in authors[0] and kind != "web" and \
            authors[0]["literal"].casefold() == container.casefold():
        authors = []  # (the paper's own name where a writer's should be)
    pages = "-".join(filter(None, [one("citation_firstpage"), one("citation_lastpage")]))
    first, _, last = pages.partition("-")
    dated = next((v for v in (one("citation_publication_date"), one("citation_date"), one("citation_online_date"),
                             thing.get("datePublished"), one("article:published_time"),
                             one("dc.date.issued", "dcterms.issued", "dc.date", "dcterms.date"), one("date"))
                  if date(v)), "")
    address = url
    canonical = line(raw.get("canonical"), LONG["url"])
    if canonical and display_host(canonical).lower() == host and QUrl(canonical).path().strip("/"):
        address = canonical
    found = {"kind": kind, "authors": _unique(authors),
             "title": one("citation_title") or line(thing.get("headline"), LONG["title"]) or one("og:title", "dc.title")
             or _page_title(raw, site) or line(tab_title),
             "container": container, "short": one("citation_journal_abbrev"), "publisher": one("citation_publisher", "dc.publisher") or _ld_name(thing.get("publisher")),
             "volume": one("citation_volume"), "issue": one("citation_issue"), "pages": first if first == last else pages,
             "date": date(dated), "check_day": day_unsure(dated), "editors": [p for v in every("citation_editor") if (p := person(v))] if kind in ("chapter", "book") else [], "doi": doi_in(one("citation_doi")) or doi_in(one("dc.identifier")) or doi_in(url),
             "url": QUrl(address).toString(QUrl.UrlFormattingOption.RemoveFragment)}
    if host.endswith("wikipedia.org"):
        # Nobody's named, its date is when it was last changed, and what's cited is that version (as both styles ask)
        version = line(raw.get("version"), LONG["url"])
        found.update(kind="entry", authors=[], title=line(raw.get("heading")) or found["title"], container="Wikipedia",
                     publisher="Wikimedia Foundation", date=date(thing.get("dateModified")),
                     check_day=day_unsure(thing.get("dateModified")))
        if display_host(version).lower() == host and "oldid=" in version:
            found["url"] = version
    return clean(found)


# --- Looked up, and kept --------------------------------------------------------------------------------------------

_CSL_KINDS = {"article-journal": "journal", "journal-article": "journal", "book": "book", "monograph": "book",
              "edited-book": "book", "reference-book": "book", "article-newspaper": "news", "article-magazine": "news",
              "chapter": "chapter", "book-chapter": "chapter", "book-section": "chapter", "book-part": "chapter",
              "entry-encyclopedia": "entry", "entry-dictionary": "entry", "reference-entry": "entry"}


def from_csl(data) -> dict:
    """What doi.org answers about a DOI (CSL-JSON), as a source."""
    data = data if isinstance(data, dict) else {}
    first = lambda v: line(v[0] if isinstance(v, list) and v else v, 500)  # noqa: E731
    parts = (data.get("issued") or {}).get("date-parts") if isinstance(data.get("issued"), dict) else None
    parts = parts[0] if isinstance(parts, list) and parts and isinstance(parts[0], list) else []
    try:
        when = _made(*parts[:3]) if parts else []
    except (TypeError, ValueError):
        when = []

    def people_in(which):
        some = data.get(which) if isinstance(data.get(which), list) else []
        named = lambda a, k: html.unescape(line(a.get(k)))  # noqa: E731
        return [{"family": named(a, "family"), "given": _dotted(named(a, "given")), "suffix": named(a, "suffix")} if a.get("family") else
                {"literal": named(a, "literal") or named(a, "name")} for a in some if isinstance(a, dict)]
    plain = lambda text: html.unescape(re.sub(r"</?[a-z]+[^<>]*>", "", text))  # noqa: E731  (<i>E. coli</i>)
    return clean({"kind": _CSL_KINDS.get(str(data.get("type")), "journal" if data.get("container-title") else "web"),
                  "authors": people_in("author"), "editors": people_in("editor"),
                  "title": plain(first(data.get("title"))), "container": plain(first(data.get("container-title"))),
                  "short": plain(first(data.get("container-title-short"))), "publisher": plain(first(data.get("publisher"))), "volume": data.get("volume"), "issue": data.get("issue"),
                  "pages": data.get("page") or data.get("article-number"), "edition": data.get("edition-number"),
                  "date": when, "doi": data.get("DOI"), "url": ""})


def clean(source) -> dict:
    """A source with only what one has, each of it plain and not too long (from a page, a file, or a lookup)."""
    from .citations import KINDS
    source = source if isinstance(source, dict) else {}
    out = {"kind": source.get("kind") if source.get("kind") in KINDS else "web", "authors": [], "editors": []}
    for which in ("authors", "editors"):
        for author in source.get(which) if isinstance(source.get(which), list) else []:
            if isinstance(author, dict):
                named = {k: v for k in ("family", "given", "suffix", "literal") if (v := line(author.get(k), 200))}
                if named.get("literal"):
                    out[which].append({"literal": named["literal"]})
                elif named.get("family"):
                    out[which].append(named)
        out[which] = out[which][:MOST_AUTHORS]
    for key, longest in LONG.items():
        out[key] = line(source.get(key), longest)
    out["doi"] = doi_in(out["doi"])
    out["check_day"] = source.get("check_day") is True
    if QUrl(out["url"]).scheme() not in ("http", "https"):
        out["url"] = ""
    for key in ("date", "accessed"):
        value = source.get(key)
        whole = isinstance(value, list) and 0 < len(value) < 4 and all(type(v) is int for v in value)
        out[key] = _made(*value) if whole else []
    return out

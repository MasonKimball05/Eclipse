# Citations: a source (what source_details.py found, or what you typed) written the way a style wants it: its entry in the
# list at the end, what goes after a quotation, and the quotation itself. MLA (9th edition) and APA (7th); and for the
# sciences ACS (its guide's 2026 text), AMA (11th) and CSE (9th, its name–year system).
#
# ACS and AMA number their sources in the order the paper first cites them, which only the paper knows: here it's the order
# they were added, till you say otherwise ("cited", Number… on its card).
#
# Nothing here is guessed. What a source hasn't got is left out in the way the style says to (a title first when there's
# no author, "n.d." for no date), and `missing` says what that was, for you to fill in or say there isn't one. Titles keep
# the capitals the page gave them: which words are names can't be told for sure, so `checks` says when to look.
#
# A source: {"kind": one of KINDS, "authors": [{"family", "given", "suffix"} or {"literal": an organization}], "title",
#  "container" (the site, newspaper or journal), "editors" (a book's, or a chapter's book's), "publisher", "volume", "issue", "pages", "edition", "date" and "accessed"
#  ([year], [year, month] or [year, month, day]), "doi", "url", "short" (a journal's short name: N Engl J Med), "cited" (its
#  place in a numbered list, 0 for none said), "settled": what you've said it hasn't got}
#
# Text comes as runs, [(text, how)]: how is "" (plain), "i" (italics), "b" (bold), "sup" (raised) or "url". as_html and
# as_text make them something to paste. The tests are the styles' own examples (tests/test_citations.py says where from).

import html
import re
import unicodedata

STYLES = {"mla": "MLA", "apa": "APA", "acs": "ACS", "ama": "AMA", "cse": "CSE"}
WHICH = {"mla": "9th edition", "apa": "7th edition", "acs": "chemistry, 2026", "ama": "medicine, 11th edition", "cse": "biology, 9th edition, name–year"}
LIST_NAME = {"mla": "Works Cited", "apa": "References", "acs": "References", "ama": "References", "cse": "References"}
NUMBERED = ("acs", "ama")
MIDDLE = ("mla", "apa")  # (whose lists have their heading in the middle; the others' is at the left)
FLUSH = ("acs",)  # (and whose entries' later lines aren't further in)
SHORTENED = ("ama", "cse")  # (that want a journal's short name)
KINDS = {"web": "Web page", "news": "Newspaper or magazine article", "journal": "Journal article", "book": "Book",
         "chapter": "Chapter in a book", "entry": "Encyclopedia or dictionary entry"}
MLA_MONTHS = ["Jan.", "Feb.", "Mar.", "Apr.", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
          "December"]
BLOCK_WORDS = 40  # (APA and AMA: a quotation this long is a block of its own)
_RAISED = str.maketrans("0123456789()-–p", "⁰¹²³⁴⁵⁶⁷⁸⁹⁽⁾⁻⁻ᵖ")
SMALL = set("a an and as at but by for from in into nor of off on or over per so the to up via vs with yet".split())
_ARTICLE = re.compile(r"^(a|an|the)\s+", re.I)


# --- Runs ---------------------------------------------------------------------------------------------------------

def as_text(runs) -> str:
    return "".join(text.translate(_RAISED) if how == "sup" else text for text, how in runs)


def as_html(runs) -> str:
    """Every piece is escaped: a title comes from a page, and could say anything. (An address is only words: as a link, Word
    makes it blue, whatever color it's given.)"""
    out = []
    for text, how in runs:
        safe = html.escape(text)
        if how in ("i", "b", "sup"):
            safe = f"<{how}>{safe}</{how}>"
        out.append(safe)
    return "".join(out)


def _stop(runs, end="."):
    """The runs, with a full stop, unless what they say has its own."""
    said = as_text(runs).rstrip("”’")
    return runs if not said or said[-1] in ".?!" else [*runs, (end, "")]


def _joined(parts, between):
    out = []
    for part in parts:
        if part:
            out += ([(between, "")] if out else []) + part
    return out


def _curly(text: str) -> str:
    """Straight quotation marks turned the way they face."""
    text = re.sub(r'(^|[\s(\[{—–‘“])"', r"\1“", text).replace('"', "”")
    # (what's left out of a word has an apostrophe, never an opening mark: the ’90s, Rock ’n’ Roll)
    text = re.sub(r"(?<!\w)'(?=\d\ds?\b(?!'))|(?<!\w)'(?=n'(?!\w))", "’", text)
    text = re.sub(r"(^|[\s(\[{—–“])'", r"\1‘", text)
    return text.replace("'", "’")


def _inside(text: str) -> str:
    """For inside “ ”: its own double marks become single ones."""
    return _curly(text).replace("“", "‘").replace("”", "’")


def _quoted(title: str, end="") -> list:
    """“Title.” with the stop inside the marks, unless it ends in its own; and inside a title's own: “The Meaning of ‘Truth.’”"""
    own = "’" if title.rstrip()[-1:] in ('"', "”") else ""
    title = _inside(title.rstrip()).removesuffix(own)
    return [(f"“{title}{'' if not end or title[-1:] in '.?!' and end == '.' else end}{own}”", "")]


# --- What a source says -------------------------------------------------------------------------------------------

def _same(a, b) -> bool:
    bare = lambda text: re.sub(r"[^\w]+", "", _plain(_ARTICLE.sub("", str(text or "").strip())))  # noqa: E731
    return bool(bare(a)) and bare(a) == bare(b)


def _plain(text: str) -> str:
    """For putting in order: no accents, no capitals."""
    return "".join(c for c in unicodedata.normalize("NFKD", str(text)) if not unicodedata.combining(c)).casefold()


_LETTERS = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "æ": "ae", "œ": "oe", "ı": "i"})


def _in_line(text: str) -> str:
    """The same letter by letter, as the lists go: no spaces, hyphens or apostrophes (De Vries after Deaver, O'Brien after Oakes)."""
    return re.sub(r"[\W_]+", "", _plain(text).translate(_LETTERS))


def _authors(source, style) -> list[dict]:
    """The authors as the style lists them. An organization that's the publisher too isn't named twice (but by APA and CSE,
    who have it as the author)."""
    authors = [a for a in source.get("authors") or [] if a.get("family") or a.get("literal")]
    if style in ("mla", "acs", "ama") and len(authors) == 1 and authors[0].get("literal"):
        name = authors[0]["literal"]
        if _same(name, source.get("container")) or _same(name, source.get("publisher")):
            return []
    if not authors and style != "acs":  # (which goes by the title, its editors after)
        return _edited_by(source)
    return authors


def _edited_by(source) -> list[dict]:
    """The editors of a book that has no author: they stand where its authors would."""
    named = lambda who: [a for a in source.get(who) or [] if a.get("family") or a.get("literal")]  # noqa: E731
    return named("editors") if source["kind"] == "book" and not named("authors") else []


def _as_editors(source, one, several) -> str:
    """What says that the names an entry begins with are editors."""
    editors = _edited_by(source)
    return (several if len(editors) > 1 else one) if editors else ""


def family(author) -> str:
    return author.get("literal") or author.get("family", "")


def initials(given: str) -> str:
    """"Heather Anne" and "H.A." are both "H. A."; "Jean-Paul" is "J.-P."."""
    if re.fullmatch(r"[A-Z]{2}", given):
        given = " ".join(given)  # (Smith, JA)
    names = [n for n in re.split(r"\s+|(?<=\.)(?=\w)", re.sub(r"[^\w\s.-]", "", given)) if n.strip(".-")]
    return " ".join("-".join(f"{part[0].upper()}." for part in name.split("-") if part) for name in names)


def _url(source, style) -> list:
    """The DOI if it has one (it never moves), else its address. MLA leaves off the https:// of an address."""
    if source.get("doi"):
        return [(f"https://doi.org/{source['doi']}", "url")]
    url = source.get("url") or ""
    return [(re.sub(r"^https?://", "", url) if style == "mla" else url, "url")] if url else []


def _ordinal(edition: str) -> str:
    if not edition.isdigit():
        return re.sub(r"\s*\b(edition|ed\.?)$", "", edition.strip(), flags=re.I)
    n = int(edition)
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _numbered(pages: str) -> bool:
    return bool(re.match(r"[A-Za-z]{0,2}\d", pages))


def _mla_pages(pages: str) -> str:
    """"1287-1290" → "1287-90": the last two figures of the second, or as many as differ."""
    def short(m):
        first, last = m[1], m[2]
        if len(first) != len(last) or len(last) < 3 or int(last) <= int(first):
            return m[0]
        same = next((i for i, (a, b) in enumerate(zip(first, last)) if a != b), 0)
        return f"{first}-{last[min(same, len(last) - 2):]}"
    return re.sub(r"(?<![\w.])(\d+)\s*[-–—]\s*(\d+)(?![\w.])", short, pages).replace("–", "-").replace("—", "-")


def _several(pages: str) -> bool:
    return bool(re.search(r"\d\s*[-–—,]\s*[A-Za-z]?\d", pages))


def _own_italics(source, style) -> bool:
    """Whether the title's the whole work, in italics: a book, and to APA a web page."""
    return style != "cse" and (source["kind"] == "book" or style in ("apa", "acs") and source["kind"] == "web")


# --- MLA ----------------------------------------------------------------------------------------------------------

def _mla_date(date) -> str:
    if not date:
        return ""
    year, month, day = (list(date) + [None, None])[:3]
    return " ".join(str(part) for part in (day, MLA_MONTHS[month - 1] if month else None, year) if part)


def _mla_names(authors) -> str:
    def last_first(a):
        return a.get("literal") or ", ".join(filter(None, [a["family"], a.get("given"), a.get("suffix")]))

    def first_last(a):
        name = a.get("literal") or " ".join(filter(None, [a.get("given"), a["family"]]))
        return f"{name}, {a['suffix']}" if a.get("suffix") else name
    if not authors:
        return ""
    if len(authors) == 1:
        return last_first(authors[0])
    return f"{last_first(authors[0])}, " + ("et al." if len(authors) > 2 else f"and {first_last(authors[1])}")


def _editors(source) -> list[dict]:
    return [a for a in source.get("editors") or [] if a.get("family") or a.get("literal")] if source["kind"] == "chapter" else []


def _forward(a, given=str) -> str:
    """A name the way it's said: "Jane Doe"."""
    return a.get("literal") or " ".join(filter(None, [given(a.get("given") or ""), a["family"], a.get("suffix")]))


def _mla(source, *, again=False, access=False) -> list:
    authors, title = _authors(source, "mla"), source.get("title") or ""
    out = []
    if authors:
        out += _stop([("---" if again else _curly(_mla_names(authors)), ""), (_as_editors(source, ", editor", ", editors"), "")])
    if title:
        out += [(" ", "")] if out else []
        out += _stop([(_curly(title), "i")]) if _own_italics(source, "mla") else _quoted(title, ".")
    container, publisher = source.get("container") or "", source.get("publisher") or ""
    if source["kind"] == "journal" or _same(container, publisher):
        publisher = ""
    pages = _mla_pages(source.get("pages") or "")
    if pages and _numbered(pages) and (pages[0].isdigit() or _several(pages)):
        pages = ("pp. " if _several(pages) else "p. ") + pages
    edition = _ordinal(source.get("edition") or "")
    parts = [[(_curly(container), "i")] if container and source["kind"] != "book" else [],
             [(_curly(f"edited by {_forward(editors[0])}" + (" et al." if len(editors) > 2 else f" and {_forward(editors[1])}" if len(editors) > 1 else "")), "")]
             if (editors := _editors(source)) else [],
             [(f"{edition} ed.", "")] if edition else [], [(_curly(publisher), "")] if publisher else [],
             [(f"vol. {source['volume']}", "")] if source.get("volume") else [],
             [(f"no. {source['issue']}", "")] if source.get("issue") else [],
             [(_mla_date(source.get("date")), "")] if source.get("date") else [],
             [(pages, "")] if pages else [], _url(source, "mla")]
    where = _joined(parts, ", ")
    if where:
        # (a stop of its own even after "...383497/", as MLA prints it; an address ending in one doesn't get another)
        out += ([(" ", "")] if out else []) + _stop(where)
    if source.get("accessed") and source.get("url") and (access or not source.get("date")):
        out += [(f" Accessed {_mla_date(source['accessed'])}.", "")]
    return out


# --- APA ----------------------------------------------------------------------------------------------------------

def _apa_names(authors) -> str:
    def name(a):
        return a.get("literal") or ", ".join(filter(None, [a["family"], initials(a.get("given") or ""), a.get("suffix")]))
    names = [name(a) for a in authors]
    if len(names) > 20:
        return ", ".join(names[:19]) + f", . . . {names[-1]}"
    if len(names) == 2 and all(a.get("literal") for a in authors):
        return " & ".join(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f", & {names[-1]}" if names else ""


def _year(source, letter="") -> str:
    if source.get("date"):
        return f"{source['date'][0]}{letter}"
    return f"n.d.-{letter}" if letter else "n.d."


YEAR_ONLY = ("journal", "book", "chapter")  # (whose dates are only a year, in APA's list)


def _apa_date(source, letter) -> str:
    date = source.get("date") or []
    if len(date) < 2 or source["kind"] in YEAR_ONLY:
        return _year(source, letter)
    return f"{_year(source, letter)}, {MONTHS[date[1] - 1]}" + (f" {date[2]}" if len(date) > 2 else "")


def _apa(source, *, letter="") -> list:
    authors, kind = _authors(source, "apa"), source["kind"]
    title = [(_curly(source["title"]), "i" if _own_italics(source, "apa") else "")] if source.get("title") else []
    edition = _ordinal(source.get("edition") or "")
    if title and kind == "book" and edition:
        title += [(f" ({edition} ed.)", "")]
    title = _stop(title)
    date = [(f"({_apa_date(source, letter)}).", "")]
    names = _stop([(_curly(_apa_names(authors)) + _as_editors(source, " (Ed.)", " (Eds.)"), "")]) if authors else []
    out = _joined([names, date, title] if authors else [title, date], " ")
    named = authors[0].get("literal", "") if len(authors) == 1 else ""  # (an organization, whose own site it may be)
    if kind == "book":
        # (published by its own author: not said twice)
        whose = source.get("publisher") or ""
        where = [(_curly(whose), "")] if whose and not _same(whose, named) else []
    elif kind == "chapter":
        editors = [_forward(a, initials) for a in _editors(source)]
        whose = (editors[0] if len(editors) == 1 else " & ".join(editors) if len(editors) == 2 else f"{', '.join(editors[:-1])}, & {editors[-1]}") if editors else ""
        pages = re.sub(r"\s*[-–—]\s*", "–", source.get("pages") or "")
        inside = ", ".join(filter(None, [edition and f"{edition} ed.", pages and f"{'pp.' if _several(pages) else 'p.'} {pages}"]))
        book = [(_curly(source["container"]), "i")] if source.get("container") else []
        if book and whose:
            book = [(f"{_curly(whose)} (Ed{'s' if len(editors) > 1 else ''}.), ", ""), *book]
        where = [("In ", ""), *book] if book else []
        where += [(f"{' ' if book else ''}({inside})", "")] if inside else []
        if source.get("publisher"):
            where = _joined([where, [(_curly(source["publisher"]), "")]], ". ")
    else:
        name = source.get("container") or (source.get("publisher") if kind == "web" else "") or ""
        where = [(_curly(name), "" if kind == "web" else "i")] if name and not (kind == "web" and _same(name, named)) else []
        if kind == "entry":
            whose = source.get("publisher") or ""
            where = [("In ", ""), *where] if where else []
            if whose and not _same(name, "Wikipedia") and not _same(whose, name):
                where = _joined([where, [(_curly(whose), "")]], ". ")
        elif kind != "web":
            volume, issue = source.get("volume") or "", source.get("issue") or ""
            pages = re.sub(r"\s*[-–—]\s*", "–", source.get("pages") or "")
            if pages and not pages[0].isdigit() and not _several(pages):
                pages = f"Article {pages}"
            number = ([(volume, "i")] if volume else []) + ([(f"({issue})", "")] if issue else [])
            where = _joined([where, number, [(pages, "")] if pages else []], ", ")
    return _joined([out, _stop(where), _url(source, "apa")], " ")  # (no stop after an address)


# --- ACS, AMA and CSE ---------------------------------------------------------------------------------------------------

def _bare_initials(a) -> str:
    """"Smith JA", "Doe JF III": as AMA and CSE have a name."""
    if a.get("literal"):
        return a["literal"]
    return " ".join(filter(None, [a["family"], re.sub(r"[\s.-]", "", initials(a.get("given") or "")), (a.get("suffix") or "").rstrip(".")]))


def _long_date(date) -> str:
    """December 23, 2026 (or December 2026, or 2026)."""
    if len(date) < 2:
        return str(date[0]) if date else ""
    return f"{MONTHS[date[1] - 1]} {date[2]}, {date[0]}" if len(date) > 2 else f"{MONTHS[date[1] - 1]} {date[0]}"


def _said(text, how="") -> list:
    return [(_curly(text), how)] if text else []


def _sentences(*parts) -> list:
    """Each with its full stop, one after another."""
    return _joined([_stop(part) for part in parts if part], " ")


def _where_published(source) -> tuple[str, str]:
    """(where it was found, who published it): nobody said twice."""
    container, publisher = source.get("container") or "", source.get("publisher") or ""
    if source["kind"] == "web":
        return container or publisher, ""
    return container, "" if _same(container, publisher) or _same(container, "Wikipedia") else publisher


def _pages(source, dash) -> str:
    return re.sub(r"\s*[-–—]\s*", dash, source.get("pages") or "")


def journal_name(source, style) -> str:
    """A journal's name as the style has it: its short one, without stops, if that's known."""
    short = re.sub(r"\.", "", source.get("short") or "") if style in SHORTENED and source["kind"] == "journal" else ""
    return short or source.get("container") or ""


def _acs(source) -> list:
    authors, kind, date = _authors(source, "acs"), source["kind"], source.get("date") or []
    names = [a.get("literal") or ", ".join(filter(None, [a["family"], initials(a.get("given") or ""), a.get("suffix")])) for a in authors]
    who = _said("; ".join([*names[:10], "et al."] if len(names) > 10 else names))
    container, publisher = _where_published(source)
    title, year = _said(source.get("title"), "i" if _own_italics(source, "acs") else ""), str(date[0]) if date else ""
    linked = False
    if kind == "journal":
        volume, issue = source.get("volume") or "", source.get("issue") or ""
        number = _said(volume, "i") + ([(f"{' ' if volume else ''}({issue})", "")] if issue else [])
        placed = _joined([_said(year, "b"), number, _said(_pages(source, "-"))], ", ")
        what = _sentences(title, _joined([_said(container, "i"), placed], " "))
    elif kind == "news":
        pages = _pages(source, "-")
        what = _sentences(title, _joined([_said(container, "i"), _said(_long_date(date) or "n.d."),
                                          _said(pages and f"{'pp' if _several(pages) else 'p'} {pages}")], ", "))
    elif kind == "web":
        what = _sentences(title, _joined([_said(container), _said(_long_date(date) or "n.d.")], ", "))
    else:
        edition = _ordinal(source.get("edition") or "")
        printed = _joined([_said(publisher), _said(year or "n.d.")], ", ")
        if kind == "book":
            edited = ", ".join(a.get("literal") or f"{a['family']}, {initials(a.get('given') or '')}".rstrip(", ") for a in _edited_by(source))
            edited += edited and _as_editors(source, ", Ed.", ", Eds.")
            what = _sentences(_joined([title + ([(f", {edition} ed.", "")] if edition and title else []), _said(edited), printed], "; "))
        elif kind == "chapter":
            book = [("In ", ""), *_said(container, "i"), *([(f", {edition} ed.", "")] if edition else [])] if container else []
            edited = ", ".join(a.get("literal") or f"{a['family']}, {initials(a.get('given') or '')}".rstrip(", ") for a in _editors(source))
            edited = edited and container and f"{edited}, Ed{'s' if len(_editors(source)) > 1 else ''}."
            pages = _pages(source, "-")
            what = _sentences(title, _joined([book, _said(edited), printed, _said(pages and f"{'pp' if _several(pages) else 'p'} {pages}")], "; "))
        elif publisher:
            what = _sentences(title, _joined([[("In ", ""), *_said(container, "i")] if container else [], printed], "; "))
        else:  # (one that's only on the web, and changes: by when it was read)
            what = _sentences(title, _joined([_said(container, "i"), _said("" if _same(container, "Wikipedia") else _long_date(date))], ", "))
    if source.get("doi"):
        linked = [(f"DOI: {source['doi']}", "")]
    elif source.get("url"):
        accessed = "-".join(f"{part:02}" for part in source.get("accessed") or [])
        linked = [(source["url"], "url"), *([(f" (accessed {accessed})", "")] if accessed else [])]
    return _joined([_stop(who), what, linked or []], " ")  # (no stop after an address)


def _ama(source) -> list:
    authors, kind, date = _authors(source, "ama"), source["kind"], source.get("date") or []
    names = [_bare_initials(a) for a in authors]
    who = _said(", ".join([*names[:3], "et al"] if len(names) > 6 else names) + _as_editors(source, ", ed", ", eds"))
    container, publisher = _where_published(source)
    title, pages = _said(source.get("title"), "i" if _own_italics(source, "ama") else ""), _pages(source, "-")
    printed = "; ".join(filter(None, [publisher, str(date[0]) if date else "date unknown"]))
    printed = printed[0].upper() + printed[1:]
    if kind == "journal":
        volume, issue = source.get("volume") or "", source.get("issue") or ""
        number = f"{volume}{f'({issue})' if issue else ''}"
        if number or pages:
            when = ":".join(filter(None, [";".join(filter(None, [str(date[0]) if date else "", number])), pages]))
        else:
            when = (f"Published online {_long_date(date)}" if len(date) > 2 else _long_date(date)) if date else ""
        parts = [_said(journal_name(source, "ama"), "i"), _said(when)]
    elif kind == "news":
        parts = [_said(container, "i"), _said((_long_date(date) or "Date unknown") + (f":{pages}" if pages else ""))]
    elif kind == "web":
        parts = [_said(container), _said(_long_date(date) or "Date unknown")]
    elif kind == "book":
        edition = _ordinal(source.get("edition") or "")
        parts = [_said(edition and f"{edition} ed."), _said(printed)]
    elif kind == "chapter":
        editors, edition = [_bare_initials(a) for a in _editors(source)], _ordinal(source.get("edition") or "")
        edited = f"{', '.join([*editors[:3], 'et al'] if len(editors) > 6 else editors)}, ed{'s' if len(editors) > 1 else ''}" if editors else ""
        whose = [(f"In: {_curly(edited)}{'. ' if edited else ''}", "")]
        parts = [[*whose, *_said(container, "i")] if container else [], _said(edition and f"{edition} ed."), _said(printed + (f":{pages}" if pages else ""))]
    else:
        parts = [[("In: ", ""), *_said(container, "i")] if container else [], _said(printed if publisher else _long_date(date) or "Date unknown")]
    linked = []
    if source.get("doi"):
        linked = [(f"doi:{source['doi']}", "")]
    elif source.get("url"):
        if source.get("accessed"):
            parts.append(_said(f"Accessed {_long_date(source['accessed'])}"))
        linked = [(source["url"], "url")]
    return _joined([_sentences(who, title, *parts), linked], " ")  # (no stop after an address)


def _cse_date(date) -> str:
    return " ".join(str(part) for part in (date[0], MONTHS[date[1] - 1][:3] if len(date) > 1 else "", date[2] if len(date) > 2 else "") if part)


def _cse_names(authors) -> str:
    names = [_bare_initials(a) for a in authors]
    return f"{names[0]} et al" if len(names) > 5 else ", ".join(names)


def _cse(source, *, letter="", access=False) -> list:
    authors, kind, date = _authors(source, "cse"), source["kind"], source.get("date") or []
    who, title = _said(_cse_names(authors) + _as_editors(source, ", editor", ", editors") if authors else ""), _said(source.get("title"))
    when = "[date unknown]"
    if date:
        when = f"{date[0]}{letter}" + (_cse_date(date)[4:] if kind in ("web", "news") else "")
    container, publisher = _where_published(source)
    volume, issue, pages = source.get("volume") or "", source.get("issue") or "", _pages(source, "–")
    if kind == "journal":
        number = f"{volume}{f'({issue})' if issue else ''}"
        parts = [_said(journal_name(source, "cse")), _said(":".join(filter(None, [number, pages])))]
    elif kind == "news":
        parts = [_said(container), _said(pages)]
    elif kind == "book":
        edition = _ordinal(source.get("edition") or "")
        parts = [_said(edition and f"{edition} ed."), _said(publisher)]
    elif kind == "chapter":
        editors, edition = _editors(source), _ordinal(source.get("edition") or "")
        edited = f"{_cse_names(editors)}, editor{'s' if len(editors) > 1 else ''}" if editors else ""
        parts = [_said(container and "In: " + (edited or container)), _said(container if edited else ""), _said(edition and f"{edition} ed."),
                 _said(publisher), _said(pages and f"p. {pages}")]
    elif kind == "entry":
        parts = [_said(container and f"In: {container}"), _said(publisher)]
    else:
        parts = [_said(container)]
    if source.get("url") and not source.get("doi") and source.get("accessed") and (access or not date):
        read = _said(f"[accessed {_cse_date(source['accessed'])}]")
        parts = [_joined([parts[0], read], "; ")] if kind == "web" else [*parts, read]
    head = [who, _said(when), title] if who else [title, _said(when)]
    return _joined([_sentences(*head, *parts), _url(source, "cse")], " ")  # (no stop after an address)


# --- A whole list ---------------------------------------------------------------------------------------------------

def _people(source, style) -> tuple:
    given = lambda a: a.get("given") or "" if style == "mla" else initials(a.get("given") or "")  # noqa: E731  (as the list has it)
    people = tuple((_in_line(family(a)), _in_line(given(a))) for a in _authors(source, style))
    return (people[0], ("et al", "")) if style == "cse" and len(people) > 5 else people  # (all it says of them)


def _alike(a, b) -> bool:
    """Whether two given names could be one person's: "D." and "Daniel"."""
    a, b = ([n for n in re.split(r"[\s.-]+", _plain(x)) if n] for x in (a, b))
    return all(x == y or 1 in (len(x), len(y)) and x[:1] == y[:1] for x, y in zip(a, b))


def _one_of(source, other) -> bool:
    """Whether two are by the same people, as far as their names say (MLA, whose names are whole)."""
    mine, theirs = _authors(source, "mla"), _authors(other, "mla")
    return len(mine) == len(theirs) and all(_in_line(family(a)) == _in_line(family(b)) and _alike(a.get("given") or "", b.get("given") or "")
                                            for a, b in zip(mine, theirs))


def _order(source, style):
    """Where it goes: by author, or its title when there's none (past "A", "An" or "The"); then MLA by title, APA and CSE
    by date, with no date first. Numbered: the place you gave it, then as they were added."""
    if style in NUMBERED:
        return source.get("cited") or float("inf")
    title = _in_line(_ARTICLE.sub("", (source.get("title") or "").lstrip("“\"'‘ ")))
    people = _people(source, style) or ((title, ""),)
    when = source.get("date") or ()
    if source["kind"] in YEAR_ONLY or style == "cse" and source["kind"] == "entry":
        when = when[:1]  # (that's all the list says: then by title)
    return (people, title) if style == "mla" else (people, tuple(when), title)


def in_order(sources, style) -> list[dict]:
    return sorted(sources, key=lambda s: _order(s, style))


def numbers(sources, style) -> dict:
    """{a source's id: its number}, for a style that has them."""
    return {s.get("id"): n for n, s in enumerate(in_order(sources, style), 1)} if style in NUMBERED else {}


def letters(sources, style="apa") -> dict:
    """{a source's id: "a", "b"…} for APA and CSE: the same authors in the same year are told apart by one."""
    groups = {}
    for source in in_order(sources, style):
        if style == "cse" and not source.get("date"):
            continue
        if people := _people(source, style):
            groups.setdefault((people, (source.get("date") or [None])[0]), []).append(source.get("id"))
    return {i: _letter(n) for ids in groups.values() if len(ids) > 1 for n, i in enumerate(ids)}


def _letter(n: int) -> str:
    return (_letter(n // 26 - 1) if n > 25 else "") + chr(97 + n % 26)


def entry(source, style, sources=(), access=False) -> list:
    """One source's entry, by itself (`sources`: the others it's listed with)."""
    if style in NUMBERED:
        return [(f"{numbers(sources or [source], style).get(source.get('id'), 1)}. ", ""), *(_acs if style == "acs" else _ama)(source)]
    if style == "cse":
        return _cse(source, letter=letters(sources or [source], "cse").get(source.get("id"), ""), access=access)
    if style == "apa":
        return _apa(source, letter=letters(sources or [source]).get(source.get("id"), ""))
    return _mla(source, access=access)


def entries(sources, style, access=False) -> list[list]:
    """The list at the end, in order. MLA puts "---." for the same author again."""
    out, before, marks = [], None, letters(sources, style) if style in ("apa", "cse") else {}
    for n, source in enumerate(in_order(sources, style), 1):
        if style in NUMBERED:
            out.append([(f"{n}. ", ""), *(_acs if style == "acs" else _ama)(source)])
            continue
        if style == "cse":
            out.append(_cse(source, letter=marks.get(source["id"], ""), access=access))
            continue
        if style == "apa":
            out.append(_apa(source, letter=marks.get(source["id"], "")))
            continue
        people = _mla_names(_authors(source, "mla"))
        out.append(_mla(source, again=bool(people) and people == before and len(_authors(source, "mla")) < 3, access=access))
        before = people
    return out


# --- In the text ----------------------------------------------------------------------------------------------------

def _short_title(title: str, style) -> str:
    """"The Impact of Global Warming in North America" → "Impact of Global Warming"."""
    words = re.split(r":\s| [-–—] ", _curly(title))[0].split()
    if style == "mla" and len(words) > 1 and words[0].lower() in ("a", "an", "the"):
        words = words[1:]
    if len(words) > 5:
        words = words[:4]
        while len(words) > 1 and words[-1].lower() in SMALL:
            words.pop()
    text = " ".join(words).rstrip(".,;:")
    if style == "apa":  # (titles in the text have their capitals, whatever the list's do)
        text = " ".join(w if i and w.lower() in SMALL or not w[:1].islower() or not w[1:].islower() and len(w) > 1
                        else w[0].upper() + w[1:] for i, w in enumerate(text.split(" ")))
    return text


def _named(source, sources, style) -> str:
    """The authors as the brackets have them: "Best and Marcus", "Franck et al.", "R. Miller"."""
    et_al = "et al" if style in ("ama", "cse") else "et al."
    authors, others = _authors(source, style), [s for s in sources if s.get("id") != source.get("id")]
    first = authors[0]
    name = lambda a: _curly(family(a))  # noqa: E731
    rivals = [r[0] for s in others if (r := _authors(s, style)) and _plain(family(r[0])) == _plain(family(first))
              and (not _alike(r[0].get("given") or "", first.get("given") or "") if style == "mla" else
                   initials(r[0].get("given") or "") != initials(first.get("given") or ""))]
    lead = name(first)
    if rivals and first.get("given"):  # (MLA has all of it where the initials are the same)
        whole = style == "mla" and any(initials(r.get("given") or "") == initials(first["given"]) for r in rivals)
        lead = f"{first['given'] if whole else initials(first['given'])} {lead}"
    if len(authors) == 1:
        return lead
    joint = "&" if style == "apa" else "and"
    if len(authors) == 2:
        return f"{lead} {joint} {name(authors[1])}"
    count = 1
    if style in ("apa", "cse"):  # (another that shortens to the same words, that year: as many names as tell them apart)
        mine = [_plain(family(a)) for a in authors]
        for other in others:
            theirs = [_plain(family(a)) for a in _authors(other, style)]
            if len(theirs) > 2 and _people(other, style) != _people(source, style) and _year(other) == _year(source):
                alike = next((i for i, (a, b) in enumerate(zip(mine, theirs)) if a != b), min(len(mine), len(theirs)))
                count = max(count, min(alike + 1, len(mine)) if alike else 1)
    if count == 1:
        return f"{lead} {et_al}"
    if count >= len(authors) - 1:  # ("et al." is never for only one more)
        return ", ".join([lead, *(name(a) for a in authors[1:-1])]) + f", {joint} {name(authors[-1])}"
    return ", ".join([lead, *(name(a) for a in authors[1:count])]) + f", {et_al}"


def named(source, style, sources=()) -> list:
    """What to call it in a sentence: its authors, or its title."""
    if _authors(source, style):
        return [(_named(source, sources, style), "")]
    title = _short_title(source.get("title") or "", style) or "Untitled"
    return [(title, "i")] if _own_italics(source, style) else [(f"“{_inside(title)}”", "")]


def mention(source, style, sources=()) -> list:
    """What to call it where a number alone would say nothing to you: its brackets, or its name with the number raised."""
    cited = in_text(source, style, sources)
    return [*named(source, style, sources), *cited] if style in NUMBERED else cited


def _first_words(source, sources) -> str:
    """CSE, with no author: "Health equity . . .", as many of its title's words as tell it from the others'."""
    words = _curly(source.get("title") or "").split()
    others = [_curly(s.get("title") or "").split() for s in sources if s.get("id") != source.get("id") and not _authors(s, "cse")]
    count = 2
    while count < len(words) and (words[count - 1].lower() in SMALL or any(_plain(" ".join(o[:count])) == _plain(" ".join(words[:count])) for o in others)):
        count += 1
    if count >= len(words):
        return " ".join(words).rstrip(".")
    return " ".join(words[:count]).rstrip(".,;:") + " . . ."


def _place(where: str, style) -> str:
    """"12" → "12" (MLA), "p. 12" (APA). A paragraph is said to be one."""
    where = re.sub(r"^\s*(pages?|pp?\.?)\s*(?=\w?\d)", "", str(where or ""), flags=re.I).strip()
    if not where:
        return ""
    if not re.match(r"[A-Za-z]?\d|[ivxlc]+$", where):
        if (found := re.match(r"par(?:a|as|s|agraphs?)?\.?\s*(\d.*)", where, re.I)):
            many = _several(found[1])
            words = ("paras." if many else "para.") if style == "apa" else "pars." if many else "par."
            return f"{words} {found[1].replace('-', '–') if style == 'apa' else found[1]}"
        return where
    if style == "mla":
        return where.replace("–", "-")
    pages = re.sub(r"\s*[-–—]\s*", "–", where)
    return f"{'pp.' if _several(where) else 'p.'} {pages}"


def in_text(source, style, sources=(), where="") -> list:
    """What goes after a quotation or a fact: (Burke 3), (Burke, 1966, p. 3), (Burke 1966), or a raised 3. The page is left out
    where the style's guide doesn't say how it goes (`placeless`)."""
    if style in NUMBERED:
        page = re.sub(r"\s*[-–—]\s*", "-", _place(where, "mla")) if style == "ama" else ""
        if re.match(r"[A-Za-z]?\d|[ivxlc]+$", page):
            page = f"{'pp' if _several(page) else 'p'}{page}"
        return [(f"{numbers(sources or [source], style).get(source.get('id'), 1)}{f'({page})' if page else ''}", "sup")]
    if style == "cse":
        lead = _named(source, sources, "cse") if _authors(source, "cse") else _first_words(source, sources)
        year = _year(source, letters(sources or [source], "cse").get(source.get("id"), "")) if source.get("date") else "[date unknown]"
        return [(f"({' '.join(filter(None, [lead, year]))})", "")]
    place, title = _place(where, style), _short_title(source.get("title") or "", style)
    authors = _authors(source, style)
    apa = style == "apa"

    def titled(end=""):
        return [(title, "i"), (end, "")] if _own_italics(source, style) else _quoted(title, end)
    if apa:
        year = _year(source, letters(sources or [source]).get(source.get("id"), ""))
        lead = [(f"{_named(source, sources, style)},", "")] if authors else titled(",") if title else []
        return [("(", ""), *lead, (f"{' ' if lead else ''}{year}{', ' + place if place else ''})", "")]
    lead = [(_named(source, sources, style), "")] if authors else titled() if title else []
    if authors and title and any(_one_of(source, s) for s in sources if s.get("id") != source.get("id")):
        lead += [(", ", ""), *titled()]
    if place:
        lead += [((" " if place[0].isdigit() or re.fullmatch(r"[A-Za-z]?\d.*|[ivxlc]+", place) else ", ")
                  if lead else "", ""), (place, "")]
    return [("(", ""), *lead, (")", "")]


def together(cites, style, sources) -> list:
    """Several, one after another, as one: (Abel, 1960; Burke, 1966, 1970), or a raised 1-3. `cites`: [(source, where)]."""
    cites = list(dict.fromkeys((s["id"], "" if placeless(style) else w) for s, w in cites))
    by_id = {s["id"]: s for s in sources}
    if style in NUMBERED:
        place = numbers(sources, style)
        said = sorted((place[i], w if style == "ama" else "", i) for i, w in cites)
        out, n = [], 0
        while n < len(said):
            last = n
            while not said[last][1] and last + 1 < len(said) and said[last + 1][:2] == (said[last][0] + 1, ""):
                last += 1
            if last > n + 1:  # (three or more in a row)
                out.append(f"{said[n][0]}{'–' if style == 'acs' else '-'}{said[last][0]}")
            else:
                last = n
                out.append(in_text(by_id[said[n][2]], style, sources, said[n][1])[0][0])
            n = last + 1
        return [(",".join(out), "sup")]
    if style in ("apa", "cse"):  # (APA's go as its list does, CSE's oldest first)
        cites.sort(key=lambda c: (() if style == "apa" else (by_id[c[0]].get("date") or [9999])[:1], _order(by_id[c[0]], style)))
    out, before = [], None
    for i, where in cites:
        source, runs = by_id[i], in_text(by_id[i], style, sources, where)
        runs = [(runs[0][0][1:], runs[0][1]), *runs[1:]]
        runs = [r for r in [*runs[:-1], (runs[-1][0][:-1], runs[-1][1])] if r[0]]
        who = _people(source, style) if style in ("apa", "cse") and _authors(source, style) and not (where and style == "apa") else None
        if who is not None and who == before:
            out.append((f", {_said_year(source, style, sources)}", ""))
        else:
            out += ([("; ", "")] if out else []) + runs
        before = who
    return [("(", ""), *out, (")", "")]


def _said_year(source, style, sources) -> str:
    return "[date unknown]" if style == "cse" and not source.get("date") else _year(source, letters(sources, style).get(source.get("id"), ""))


def quotation(source, quote, style, sources=(), cited=None) -> tuple[list[list], bool]:
    """(its paragraphs as runs, whether it's a block of its own). The words are never changed, only the marks round
    them: a stop at the end moves past the brackets. `cited`: what stands for its citation (a draft's is an object)."""
    paragraphs = [" ".join(p.split()) for p in re.split(r"\n+", quote["text"].strip()) if p.strip()]
    cited = cited or in_text(source, style, sources, quote.get("where", ""))
    words = sum(len(p.split()) for p in paragraphs)
    raised = style in NUMBERED  # (a number goes after the stop and the marks, with no space)
    if len(paragraphs) > 1 or style in ("apa", "ama") and words >= BLOCK_WORDS:
        return [[(p, "")] for p in paragraphs[:-1]] + [[(paragraphs[-1] + ("" if raised else " "), ""), *cited]], True
    text = paragraphs[0] if paragraphs else ""
    if raised:
        return [[(f"“{_inside(text)}”", ""), *cited]], False
    stop = "." if text.endswith(".") and not text.endswith("..") else ""
    return [[(f"“{_inside(text.removesuffix(stop) if stop else text)}” ", ""), *cited, (stop, "")]], False


# --- What to look at ------------------------------------------------------------------------------------------------

NEEDS = {"web": ("author", "title", "date", "container"), "news": ("author", "title", "date", "container"),
         "journal": ("author", "title", "date", "container", "volume", "pages"),
         "book": ("author", "title", "date", "publisher"),
         "chapter": ("author", "title", "date", "container", "publisher", "pages"), "entry": ("title", "date", "container")}
FIELD_WORDS = {"author": "author", "title": "title", "date": "date", "publisher": "publisher", "volume": "volume",
               "pages": "pages", "short": "short name for the journal"}
CONTAINER_WORDS = {"web": "site name", "news": "newspaper or magazine name", "journal": "journal name", "chapter": "book's title",
                   "entry": "encyclopedia or dictionary name"}


def missing(source, style="") -> list[str]:
    """What it hasn't got that it should have, and you haven't said there isn't: "author", "date"… (and, for a `style` that
    wants it, its journal's short name; one word's never shortened)."""
    has = lambda field: source.get("authors") or _edited_by(source) if field == "author" else source.get(field)  # noqa: E731
    short = ["short"] if style in SHORTENED and source["kind"] == "journal" and len((source.get("container") or "").split()) > 1 else []
    return [f for f in [*NEEDS[source["kind"]], *short] if not has(f) and f not in (source.get("settled") or [])]


def placeless(style) -> bool:
    """Whether a quotation's page is left out: its guide doesn't say how it's given."""
    return style in ("acs", "cse")


def words_for(field, source) -> str:
    return CONTAINER_WORDS.get(source["kind"], "name") if field == "container" else FIELD_WORDS[field]


def people(source) -> list[dict]:
    """Who it's by: its authors, or its editors where they stand in for them."""
    return source.get("authors") or _edited_by(source)


def shouted(source) -> bool:
    """Names given in capitals, as old journals' are (which letters are really capitals, only you can tell: McDonald)."""
    return any(len(a.get("family", "")) > 2 and a["family"].isupper() for a in source.get("authors") or [])


def checks(source, style) -> list[str]:
    """What only you can tell about its title."""
    words = [w for w in re.findall(r"[^\W\d_][\w’'-]*", source.get("title") or "")[1:] if len(w) > 3 and w.lower() not in SMALL]
    if len(words) < 3 or source.get("capitals_fine") == style:
        return []
    capital = sum(w[0].isupper() for w in words) / len(words)
    if style == "apa" and capital > 0.7:
        return ["APA titles only capitalize the first word and names"]
    if style == "mla" and capital < 0.4:
        return ["MLA titles capitalize every main word"]
    if style == "ama" and source["kind"] == "book" and capital < 0.4:
        return ["AMA capitalizes every main word of a book's title"]
    if (style == "cse" or style == "ama" and source["kind"] != "book") and capital > 0.7:
        return [f"{STYLES[style]} titles only capitalize the first word and names"]
    return []  # (ACS takes either, as long as they're all the same)


# --- To paste -------------------------------------------------------------------------------------------------------

_P = "margin-top: 0; margin-bottom: 0; line-height: 200%;"


def page(paragraphs, *, style="mla", hanging=False, block=False, heading="") -> tuple[str, str]:
    """(as plain text, as HTML) for pasting into Word or Docs: double-spaced, `hanging` with every line after the first
    half an inch in, as a list has them (but ACS's), `block` all of it half an inch in."""
    hanging, cited_in = hanging and style not in FLUSH, style
    style = _P + (" margin-left: 0.5in; text-indent: -0.5in;" if hanging else " margin-left: 0.5in;" if block else "")
    body = "".join(f'<p style="{style}">{as_html(runs)}</p>' for runs in paragraphs)
    if heading:
        bold = html.escape(heading) if cited_in == "mla" else f"<b>{html.escape(heading)}</b>"
        body = f'<p style="{_P}{" text-align: center;" if cited_in in MIDDLE else ""}">{bold}</p>' + body
    lines = ([heading] if heading else []) + [as_text(runs) for runs in paragraphs]
    return "\n".join(lines), f'<html><head><meta charset="utf-8"></head><body>{body}</body></html>'

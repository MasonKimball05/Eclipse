# A PDF as a Constellation's source: its words, page by page, and what it says of itself. Read with Qt's own PDF reader, on this
# computer.
#
# Few PDFs say much, and what they say is often wrong (a title of "Microsoft Word - final_v3.docx"). So a title or an author is
# taken only if it's also there to read on the first pages, and the rest is left to be filled in: a DOI on the first page can do
# that (Look Up). A scan has pictures of words, not words: it's kept as a source, without a text.

import html
import re
from pathlib import Path

from .refused import Refused
from .source_details import DOI, clean, people

LARGEST = 200_000_000
MOST_PAGES = 2000
_BROKEN = "\ufffe"  # (Qt's, for a word's hyphen at the end of a line)
_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
_ARXIV = re.compile(r"\barXiv:\s?(\d{4}\.\d{4,5})(?:v\d+)?", re.IGNORECASE)
_ARXIV_AT = re.compile(r"^https?://(?:www\.)?arxiv\.org/(?:pdf|abs)/(\d{4}\.\d{4,5})", re.IGNORECASE)
_LIGATURES = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"})


def is_pdf(path) -> bool:
    return Path(path).suffix.lower() == ".pdf"


# (what words are built with, and words younger than the system's list of them)
_BEFORE = set("anti auto bio cardio co counter cyber de dis electro geo hetero homo hydro hyper hypo immuno in inter intra macro mega meta micro mono multi nano neuro "
              "non over para photo physio poly pre pro pseudo psycho radio re semi socio sub super tele therm thermo trans ultra un under uni".split())
_YOUNG = set("barcode baseline biomarker blockchain broadband checklist chatbot crowdsource database dataset desktop download email endpoint feedback firewall framework "
             "genome guideline hardware healthcare homepage hotspot internet keyboard keyword laptop lifespan lifestyle login lookup malware metadata mindset nationwide "
             "network offline online outlier password pathway payload pipeline playlist podcast roadmap runtime scalable screenshot smartphone software spreadsheet "
             "standalone startup takeaway teamwork testbed timeframe timeline timestamp touchscreen trackpad tradeoff upload username voicemail webpage website "
             "whiteboard wildlife workflow workforce workload workplace workspace worldwide".split())


def _is_word(word, known) -> bool:
    """In the dictionary, or made of one that is: releasing, studies, stopped."""
    stems = [word]
    for end in ("s", "es", "ed", "ing", "er", "ers", "ly", "al", "ally"):
        if word.endswith(end) and len(stem := word[:-len(end)]) > 2:
            stems += [stem, stem + "e", stem[:-1] + "y" if stem[-1] == "i" else stem, stem[:-1] if stem[-1] == stem[-2] else stem]
    return any(s in known or s in _YOUNG for s in stems)


def _dictionary() -> set:
    try:
        return set(Path("/usr/share/dict/words").read_text(encoding="utf-8").lower().split())
    except OSError:
        return set()


def mended(pages: list[str]) -> list[str]:
    """Each page's words with the lines of a paragraph made one, and a word cut in two at a line's end whole again: with its
    hyphen, if that's how it's written elsewhere in there, or if it's no word without it."""
    pages = [p.translate(_LIGATURES).replace("\r\n", "\n").replace("\r", "\n").replace("\u00ad\n", _BROKEN).replace("\u00ad", "") for p in pages]
    pages = [re.sub(r"(?<=[^\W\d_])[-‐]\n(?=[^\W\d_])", _BROKEN, re.sub(_BROKEN + r"\n?", _BROKEN, p)) for p in pages]
    if any(_BROKEN in p for p in pages):
        whole = {w.lower() for p in pages for w in _WORD.findall(p.replace(_BROKEN, " \n "))}
        known = _dictionary()

        def join(found):
            first, second = found[1], found[2]
            one, both = (first + second).lower(), f"{first}-{second}".lower()
            if both in whole:
                return f"{first}-{second}"
            if one in whole or first.lower() in _BEFORE or _is_word(one, known) or not {first.lower(), second.lower()} <= known:
                return first + second
            return f"{first}-{second}"
        pages = [re.sub(rf"([^\W\d_]+){_BROKEN}([^\W\d_]+)", join, p).replace(_BROKEN, "-") for p in pages]
    return [_paragraphs(p) for p in pages]


def _paragraphs(page: str) -> str:
    out, longest = [], max((len(line) for line in page.split("\n")), default=0)
    ended = True
    for line in (" ".join(raw.split()) for raw in page.split("\n")):
        if not line:
            ended = True
            continue
        if ended or not out:
            out.append(line)
        else:
            out[-1] += " " + line
        # (a paragraph's last line: it stops short, at the end of a sentence; or it's a heading's, much shorter than the rest)
        ended = len(line) < longest * 0.85 and line[-1] in ".?!:”\"" or len(line) < longest * 0.6
    return "\n".join(out)


def read(path, url="") -> dict:
    """{"found": a source's details, "pages": [the words of each], "count": how many pages it has}."""
    from PyQt6.QtPdf import QPdfDocument
    path = Path(path)
    try:
        if path.stat().st_size > LARGEST:
            raise Refused("That PDF is too big to read (200 MB at most)")
        with open(path, "rb") as file:
            if b"%PDF-" not in file.read(1024):
                raise Refused("That isn't a PDF")
    except OSError:
        raise Refused("That file isn't there any more") from None
    document = QPdfDocument(None)
    try:
        error = document.load(str(path))
        if error == QPdfDocument.Error.IncorrectPassword:
            raise Refused("That PDF is locked with a password. Save a copy without one, and add that")
        if error != QPdfDocument.Error.None_ or document.pageCount() <= 0:
            raise Refused("That PDF couldn't be read: it may be damaged")
        count = document.pageCount()
        pages = mended([document.getAllText(n).text() for n in range(min(count, MOST_PAGES))])
        said = {k: str(document.metaData(field) or "") for k, field in (("title", QPdfDocument.MetaDataField.Title), ("author", QPdfDocument.MetaDataField.Author))}
    finally:
        document.close()
    return {"found": details(said, pages, url), "pages": pages, "count": count}


def _there(words: str, text: str) -> bool:
    flat = lambda t: " ".join(re.findall(r"\w+", t.lower()))  # noqa: E731
    return bool(flat(words)) and f" {flat(words)} " in f" {flat(text)} "


def details(said, pages, url="") -> dict:
    """What it says of itself that can be read on its first pages too."""
    front = "\n".join(pages[:2])
    title = " ".join(said["title"].split())
    named = people(said["author"]) if said["author"].strip() else []
    authors = [a for a in named if _there(a.get("family") or a.get("literal") or "", front)]
    preprint = _ARXIV_AT.match(url) or _ARXIV.search(pages[0] if pages else "")
    doi = DOI.search(pages[0]) if pages else None
    doi = doi[0].rstrip(".,;)") if doi else f"10.48550/arXiv.{preprint[1]}" if preprint else ""
    return clean({"kind": "web" if not doi or doi.lower().startswith("10.48550/") else "journal", "title": title if len(title) > 5 and _there(title, front) else "",
                  "authors": authors if len(authors) == len(named) else [], "doi": doi, "url": url})


def article(got, name) -> dict | None:
    """Its text to keep, as an article's is, each page by itself. None if it has none (a scan)."""
    made = "".join(f'<section data-page="{n}"><h6>Page {n}</h6>' + "".join(f"<p>{html.escape(p)}</p>" for p in page.split("\n") if p) + "</section>"
                   for n, page in enumerate(got["pages"], 1) if page.strip())
    text = sum(len(p.strip()) for p in got["pages"])
    return {"title": got["found"]["title"] or name, "site": "PDF", "html": made, "text": text,
            "words": sum(len(p.split()) for p in got["pages"])} if text else None


_PAGE = re.compile(r'<section data-page="(\d+)"><h6>Page \d+</h6>(.*?)</section>', re.DOTALL)


def page_of(markup: str, words: str) -> int:
    """Which page of a PDF's kept text some words are on (where they start, if they go over to the next); 0 if they aren't, or
    are on more than one."""
    from .constellation_helper import Text
    from .star_map import plain
    pages = [(int(n), plain(body)) for n, body in _PAGE.findall(markup)]
    found = [n for n, text in pages if Text(text).find(words)]
    if not found:
        found = [pages[i][0] for i in range(len(pages) - 1) if Text(f"{pages[i][1]}\n{pages[i + 1][1]}").find(words)]
    return found[0] if len(found) == 1 else 0


def printed(source, leaf) -> str:
    """The number printed on that page, when it can be told: the article's own pages are known, and there are as many."""
    span = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", source["pages"])
    if span and leaf and int(span[2]) - int(span[1]) + 1 == source.get("leaves"):
        return str(int(span[1]) + leaf - 1)
    return ""

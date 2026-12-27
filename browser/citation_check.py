# Going over a paper that's written: which of its citations go with no source in the Constellation, and which sources it never
# cites. Worked out here, nothing sent. What a citation looks like is what citations.py writes, so there's one idea of that; and
# it only ever says what it couldn't find: people write citations in ways no program knows all of.
#
# Numbered styles (ACS, AMA) are told by raised numbers, between RAISED[0] and RAISED[1] here: pasted as plain text, they'd
# only be digits.

import re

from . import citations

RAISED = "\x02", "\x03"
MOST_UNKNOWN = 40
_LIST = re.compile(r"(?im)^\s*(?:works cited|references|reference list|bibliography|cited references|works consulted)\s*:?\s*$")
_BRACKET = re.compile(r"\(([^()]{1,300})\)|\[([^\[\]]{1,300})\]")
_YEAR = r"(?:(?:1[4-9]|20)\d\d[a-z]?|n\.d\.(?:-[a-z])?|in press|date unknown)"
_MONTHS = ("january february march april may june july august september october november december jan feb mar apr jun jul aug sept sep oct "
           "nov dec spring summer fall autumn winter").split()
_THINGS = {"table", "figure", "fig", "chapter", "ch", "section", "part", "page", "pages", "p", "pp", "appendix", "step", "line", "act", "scene", "vol",
           "volume", "no", "number", "equation", "eq", "item", "question", "week", "day", "grade", "level", "phase", "type", "group", "version",
           "see", "about", "around", "circa", "ca", "since", "until", "from", "in", "by", "aged", "age", "over", "under", "nearly", "born", "died", *_MONTHS}
_BEFORE = re.compile(r"(?i)^(?:see(?: also)?|e\.g\.|i\.e\.|cf\.|as cited in|cited in|qtd\. in|quoted in),? +")
_NAME = r"[^\W\d_][\w’'\-]*"


def _flat(text) -> str:
    """Letters and digits only, in small, with one space between: “Burke & Hare,” and "burke and hare" are the same."""
    return " ".join(re.sub(r"[^\w]+", " ", citations._plain(text.replace("&", " and ")).replace("’", "").replace("'", "")).split())


def _in(words, text) -> bool:
    return bool(words) and f" {words} " in f" {text} "


def body(text) -> str:
    """The paper without its own list at the end (the last heading that says so, past its first third)."""
    ends = [m.start() for m in _LIST.finditer(text) if m.start() > len(text) / 3]
    return text[:ends[-1]] if ends else text


def _ways(source, sources, style) -> dict:
    """How it can be named: as the style has it, its people, its title, and its year (with its letter, if it has one)."""
    whole = _flat(citations.as_text(citations.in_text(source, style, sources)))
    names = [n for a in citations.people(source) if (n := _flat(citations.family(a)))]
    year = str((source.get("date") or [""])[0])
    lettered = re.search(rf"\b{year}[a-z]?$", whole) if year and style != "mla" else None
    return {"whole": whole, "names": names, "year": year, "lettered": lettered[0] if lettered else year, "title": _flat(source.get("title") or "")}


def _fits(words, way, style) -> int:
    """How surely what's in brackets is this source: 3 as the style writes it, 2 its author and title, 1 its author; 0 it isn't."""
    if _in(way["whole"], words) and (style != "mla" or not way["names"]):
        return 3
    if style != "mla":
        years = re.findall(r"\b((?:1[4-9]|20)\d\d)([a-z]?)\b", words)
        if way["year"] and not any(y == way["year"] and (not letter or y + letter == way["lettered"]) for y, letter in years) or not way["year"] and years:
            return 0
        words = re.sub(rf"\b(?:(?:1[4-9]|20)\d\d[a-z]?|n d|p{{1,2}})\b.*", "", words).strip()
    else:
        words = re.sub(r"(?:\bp{1,2} )?(?:\b\d+[a-z]?\b ?)+$", "", words).strip()
    lead = way["names"][0] if way["names"] else ""
    if lead and (words == lead or words.startswith(lead + " ")):
        rest = words[len(lead):].strip()
        for other in way["names"][1:]:
            rest = re.sub(rf"^(?:and )?{re.escape(other)}\b ?", "", rest)
        rest = re.sub(r"^(?:and )?(?:et al|others)\b ?", "", rest)
        return 1 if not rest else 2 if _in(rest, way["title"]) else 0
    return 2 if not lead and len(words) > 3 and f"{way['title']} ".startswith(words + " ") else 0


def _numbered(text, sources, style) -> dict:
    said, unknown, count = set(), [], 0
    numbers = citations.numbers(sources, style)
    for found in re.finditer(f"{RAISED[0]}([^{RAISED[0]}{RAISED[1]}]{{1,60}}){RAISED[1]}", text):
        inside = re.sub(r"\([^)]*\)", "", found[1]).strip()  # (AMA's page: 3(p12))
        before = text[:found.start()][-6:]
        if not re.fullmatch(r"\d{1,3}(?:\s*[,–—-]\s*\d{1,3})*", inside) or re.search(r"\d$|(?:^|[\s\d·/])[munkcdμ]?[mgLlsNJ]$", before):
            continue  # (a power: 10³, cm²)
        count += 1
        for part in re.split(r"\s*,\s*", inside):
            ends = [int(n) for n in re.findall(r"\d+", part)]
            for n in range(ends[0], min(ends[-1], ends[0] + 99) + 1):
                if n > len(sources) or n < 1:
                    unknown.append(str(n))
                else:
                    said.add(n)
    return {"count": count, "unknown": list(dict.fromkeys(unknown))[:MOST_UNKNOWN], "unclear": [],
            "uncited": [s for s in sources if numbers.get(s.get("id")) not in said] if count else []}


def _looks(part, style) -> bool:
    """Whether what's in brackets is a citation at all: "(Smith 23)", "(Smith, 2019, p. 4)"; not "(Table 3)" or "(June 2019)"."""
    first = re.match(rf"[“\"‘']?({_NAME})", part)
    if first is None or first[1].casefold().rstrip(".") in _THINGS or not first[1][0].isupper():
        return False
    if style == "mla":
        return bool(re.fullmatch(rf"{_NAME}\.?(?:(?:,? (?:and|&) |, | ){_NAME}\.?){{0,4}},? (?:p{{1,2}}\. ?)?\d{{1,4}}(?:[-–]\d{{1,4}})?", part))
    between = ", " if style == "apa" else ",? "
    return bool(re.search(rf"\w\.?{between}{_YEAR}\b", part)) and len(part.split()) < 25


def _each_year(part) -> list[str]:
    """"Burke, 1966, 1970" is two: "Burke, 1966" and "Burke, 1970"."""
    several = re.fullmatch(rf"(.*?[^\W\d_].*?,? )({_YEAR}(?:, {_YEAR})+)\s*", part)
    return [several[1] + year for year in several[2].split(", ")] if several else [part]


def check(text, sources, style) -> dict:
    """{"count": citations it saw, "uncited": sources it couldn't find cited, "unknown": citations that go with none of them,
    "unclear": those that could be more than one}."""
    text = body(text)
    if style in citations.NUMBERED:
        return _numbered(text, sources, style)
    text = re.sub(f"{RAISED[0]}[^{RAISED[1]}]*{RAISED[1]}", "", text)
    ways = {s["id"]: _ways(s, sources, style) for s in sources}
    cited, unknown, unclear, count = set(), [], [], 0
    for found in _BRACKET.finditer(text):
        for part in (one for some in (found[1] or found[2]).split(";") for one in _each_year(some)):
            part = _BEFORE.sub("", part.strip())
            fits = {i: _fits(_flat(part), w, style) for i, w in ways.items()} if part else {}
            if best := max(fits.values(), default=0):
                those = [i for i, how in fits.items() if how == best]
                count += 1
                cited |= set(those)
                if len(those) > 1:
                    unclear.append(part)
            elif part and _looks(part, style):
                count += 1
                unknown.append(part)
    # What's named in the sentence. In brackets there, only a year is left of it: Burke (1966) argues
    flat = _flat(_BRACKET.sub(lambda m: m[0] if re.match(rf"\({_YEAR}", m[0]) else " ", text))
    for its_id, w in ways.items():
        lead = w["names"][0] if w["names"] else w["title"]
        if style == "mla":  # (and (3) after it is enough, or nothing for a page on the web)
            if _in(lead, flat):
                cited.add(its_id)
        elif lead and w["year"]:
            for year in re.findall(rf"\b{re.escape(lead)}\b(?: \w+){{0,8}}? ({w['year']}[a-z]?)\b", flat):
                if year in (w["year"], w["lettered"]):
                    cited.add(its_id)
    if style != "mla":
        for found in re.finditer(rf"({_NAME}(?:(?: et al\.?)|(?:,? (?:and|&) {_NAME}))?) \(({_YEAR})(?:, [^()]{{1,40}})?\)", text):
            who, year = _flat(found[1]), found[2]
            if who.split()[0] in _THINGS or not found[1][0].isupper():
                continue
            count += 1
            if not any((any(_in(n, who) for n in w["names"]) or _in(who, w["title"])) and w["year"] and year.startswith(w["year"]) for w in ways.values()):
                unknown.append(f"{found[1]} ({year})")
    once = lambda some: list(dict.fromkeys(some))[:MOST_UNKNOWN]  # noqa: E731
    return {"count": count, "uncited": [s for s in sources if s["id"] not in cited], "unknown": once(unknown), "unclear": once(unclear)}

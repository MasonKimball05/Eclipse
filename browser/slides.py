# The slides of a presentation (a Constellation of the "talk" kind): what one is, making them from an outline, and how long they take
# to say. No Qt. slide_view.py draws them, slides_page.py is where they're written, slides_show.py shows them, pptx.py saves them.
#
# Each knows where it goes ("at", a number between its neighbors'), not its place in a list: two computers that each move one
# don't undo each other.

import re

LAYOUTS = {"points": "Points", "title": "Title", "line": "One Line", "quote": "Quotation", "picture": "Full Picture"}
MOST, LONG_TITLE, LONG_BODY, LONG_NOTES = 300, 300, 4000, 10_000
MANY_POINTS = 8  # (more than this from an outline go on another slide)
A_MINUTE = 130  # (words said in one, going at a pace people can follow)
# What a presentation looks like: {"bg", "ink", "dim", "accent"}
LOOKS = {"night": ("Night", "#12141f", "#f5f6fa", "#a9afc4", "#8f9bff"), "paper": ("Paper", "#ffffff", "#17181c", "#5c606b", "#2f5bd8"),
         "ocean": ("Ocean", "#0b2b3c", "#f1fbff", "#a5c6d3", "#4fd1c5"), "sand": ("Sand", "#f6efe3", "#2d251b", "#6f604c", "#b0461f"),
         "ember": ("Ember", "#241013", "#fff3ef", "#d3aea6", "#ff8a65"), "forest": ("Forest", "#10261c", "#f0faf3", "#a8c7b4", "#8fd694")}
FIRST = "night"
# (those PowerPoint, Google Slides and most computers have: what's laid out here is laid out the same there)
FONTS = ("Arial", "Georgia", "Verdana", "Trebuchet MS", "Times New Roman", "Courier New", "Comic Sans MS", "Impact")
FONT = FONTS[0]
SIZES = {"title": (24, 28, 32, 36, 40, 44, 48, 54, 60, 72), "text": (16, 18, 20, 24, 28, 32, 36, 40, 48)}  # (points)
ALIGNS = {"left": "Left", "center": "Center", "right": "Right"}
SPACINGS = {0.9: "Tight", 1.0: "Standard", 1.25: "Roomy", 1.5: "Wide"}
BULLETS = {"dot": "Dots", "dash": "Dashes", "number": "Numbers", "none": "No Bullets"}
AS_IT_COMES = {"title": 0, "text": 0, "align": "left", "spacing": 1.0, "bullets": "dot"}  # (0: the size its layout has)
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def look(one) -> dict:
    _name, bg, ink, dim, accent = LOOKS[one["look"] if one.get("look") in LOOKS else FIRST]
    return {"bg": bg, "ink": ink, "dim": dim, "accent": accent}


def looks(given) -> dict:
    """How one slide looks, where it isn't as it comes."""
    given = given if isinstance(given, dict) else {}
    number = lambda v, least, most: isinstance(v, (int, float)) and not isinstance(v, bool) and least <= v <= most  # noqa: E731
    right = {"title": lambda v: number(v, 8, 120), "text": lambda v: number(v, 8, 120), "align": lambda v: v in tuple(ALIGNS), "spacing": lambda v: number(v, 0.7, 3),
             "bullets": lambda v: v in tuple(BULLETS)}
    return {k: given[k] for k, fine in right.items() if k in given and fine(given[k]) and given[k] != AS_IT_COMES[k]}


def checked(given) -> dict | None:
    """One, from the file."""
    text = lambda k, most: given[k].replace("\r\n", "\n").replace("\0", "")[:most] if isinstance(given.get(k), str) else ""  # noqa: E731
    number = lambda k: float(given[k]) if isinstance(given.get(k), (int, float)) and not isinstance(given[k], bool) and abs(given[k]) < 1e15 else 0.0  # noqa: E731
    cites = given["cites"] if isinstance(given.get("cites"), list) else []
    picture = given.get("picture")
    return {"id": str(given["id"]), "at": number("at"), "layout": given["layout"] if given.get("layout") in LAYOUTS else "points",
            "title": " ".join(text("title", LONG_TITLE).split("\n")), "body": text("body", LONG_BODY), "notes": text("notes", LONG_NOTES),
            "cites": list(dict.fromkeys(c for c in cites if isinstance(c, str) and _ID.fullmatch(c)))[:20],
            "picture": picture if isinstance(picture, str) and _ID.fullmatch(picture) else "", "as": looks(given.get("as")), "added": number("added")}


def in_order(some) -> list[dict]:
    return sorted(some, key=lambda s: (s["at"], s["added"], s["id"]))


def between(some, i) -> float:
    """Where one put `i`th among these (in order) goes."""
    if not some:
        return 1.0
    if i <= 0:
        return some[0]["at"] - 1
    if i >= len(some):
        return some[-1]["at"] + 1
    return (some[i - 1]["at"] + some[i]["at"]) / 2


def spread(some):
    """Numbered afresh, when two have come too near to put one between."""
    if any(b["at"] - a["at"] < 1e-6 for a, b in zip(some, some[1:])):
        for n, slide in enumerate(some, 1):
            slide["at"] = float(n)


_BULLET = re.compile(r"^(?P<in>[ \t]*)(?:(?P<mark>[-*•◦▪‣–○●■□➤>])\s+|(?P<number>\d{1,2}[.)]|[a-z][.)])\s+)?(?P<said>.*)$")


def points(body) -> list[tuple[int, str]]:
    """[(how far in: 0 or 1, what it says)]."""
    out = []
    for text in body.split("\n"):
        found = _BULLET.match(text)
        if said := found["said"].strip():
            out.append((1 if out and len(found["in"].expandtabs(4)) >= 2 or found["mark"] in ("◦", "○") else 0, said))
    return out


_MARKED = re.compile(r"(?<![\w*])(\*{1,3})(?=[^\s*])(.+?)(?<=[^\s*])\1(?![\w*])")


def marks(text) -> list[tuple[str, bool, bool]]:
    """**Bold** and *italic* words in a point: [(words, bold, italic)]."""
    out, at = [], 0
    for found in _MARKED.finditer(text):
        if found.start() > at:
            out.append((text[at:found.start()], False, False))
        out.append((found[2], len(found[1]) > 1, len(found[1]) != 2))
        at = found.end()
    if at < len(text) or not out:
        out.append((text[at:], False, False))
    return out


def minutes(some) -> float:
    """About how long what's in the notes takes to say."""
    return sum(len(s["notes"].split()) for s in some) / A_MINUTE


def minutes_words(some) -> str:
    found = minutes(some)
    return "" if not found else "under a minute" if found < 0.75 else f"about {max(1, round(found))} min"


# --- From an outline ------------------------------------------------------------------------------------------------

_SLIDE = re.compile(r"(?i)^\s*(?:#{1,6}\s*)?[*_]{0,2}slide\s+#?\d{1,3}\b\s*(?:\([^)]{0,60}\)|\[[^\]]{0,60}\])?\s*[*_]{0,2}\s*[:.\-–—|]?\s*[*_]{0,2}\s*(?P<title>.*?)[*_\s]*$")
_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(?P<title>.+?)\s*#*\s*$")
_RULE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_NOTES = re.compile(r"(?i)^\s*[-*•]?\s*[*_]{0,2}(?:speaker(?:['’]s)?\s+notes?|notes?|say|script|talking points)\s*[*_]{0,2}\s*:\s*[*_]{0,2}\s*(?P<said>.*)$")
_FROM = re.compile(r"(?i)^\s*[-*•]?\s*[*_]{0,2}(?:from|sources?)\s*[*_]{0,2}\s*:.*?(?P<tags>@\d+.*)$")
_TAGS = re.compile(r"\s*\[(@\d+(?:\s*,\s*@\d+)*)\]")  # (in the middle of what it says, as Claude cites everywhere else)
_LABEL = re.compile(r"(?i)^\s*[-*•]?\s*[*_]{0,2}(?P<which>title|headline|content|bullets?|points|body|subtitle)\s*[*_]{0,2}\s*:\s*[*_]{0,2}\s*(?P<said>.*)$")


def _bare(text) -> str:
    """With no links' addresses, and only the bold and italics a slide has. All of it bold is only how it was written."""
    text = re.sub(r"\[([^\]]+)\]\((?:https?|mailto)[^)]*\)", r"\1", text)
    text = re.sub(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)", r"**\1**", text)
    said = _BULLET.match(text)["said"].strip()
    return text.replace(said, some[0][0]) if said and len(some := marks(said)) == 1 and some[0][1] else text


def _plain(text) -> str:
    """With no Markdown about it."""
    text = re.sub(r"\[([^\]]+)\]\((?:https?|mailto)[^)]*\)", r"\1", text)
    text = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", text)
    return re.sub(r"(?<![\w*])\*(?=\S)([^*]+?)(?<=\S)\*(?![\w*])", r"\1", text)


def read(outline, tags=None) -> tuple[list[dict], str]:
    """(the slides an outline says, what came before the first of them). "Slide 3: Costs", Markdown's headings, "---" between them, or
    else a gap between them. `tags` {"@1": a source's id}, for what Claude wrote."""
    text = outline.replace("\r\n", "\n").replace("\r", "\n").replace("\u2028", "\n").replace("\xa0", " ")
    text = re.sub(r"(?m)^\s*```\w*\s*$", "", text)
    lines = text.split("\n")
    if any(_SLIDE.match(t) for t in lines):
        blocks, before = _split(lines, lambda t: (m["title"],) if (m := _SLIDE.match(t)) else None)
    elif any(_HEADING.match(t) for t in lines):
        blocks, before = _split(lines, lambda t: (m["title"],) if (m := _HEADING.match(t)) else None)
    else:
        if any(_RULE.match(t) for t in lines):
            text = "\n\0\n".join("\n".join(part) for part in _rules(lines))
            chunks = text.split("\0")
        else:
            chunks = re.split(r"\n[ \t]*\n+", text)
        blocks = [("", part) for chunk in chunks if (part := [t for t in chunk.split("\n") if t.strip()])]
        before = []
    out = []
    for title, body in blocks:
        out += _slides(title, body, tags or {})
    for n, slide in enumerate(out):
        if slide["layout"] == "points" and not points(slide["body"]):
            slide["layout"] = "title" if n == 0 else "line"
    if out and out[0]["layout"] == "points" and len(points(out[0]["body"])) <= 2 and len(out) > 1 and len(out[0]["body"]) < 160:
        out[0]["layout"] = "title"  # (what it's called, and who's giving it)
    return out[:MOST], "\n".join(before).strip()


def _split(lines, starts):
    blocks, before = [], []
    for text in lines:
        if (found := starts(text)) is not None:
            blocks.append((found[0], []))
        elif blocks:
            blocks[-1][1].append(text)
        else:
            before.append(text)
    return blocks, before


def _rules(lines):
    part = []
    for text in lines:
        if _RULE.match(text):
            yield part
            part = []
        else:
            part.append(text)
    yield part


def _slides(title, body, tags) -> list[dict]:
    """One, or more if it has too many points for one."""
    title, said, notes, cites, noting = _plain(title).strip(), [], [], [], False
    if tags:
        cites = [tags[t] for found in _TAGS.findall("\n".join([title, *body])) for t in re.findall(r"@\d+", found) if t in tags]
        body = [text if _FROM.match(text) else _TAGS.sub("", text) for text in body]
        title = _TAGS.sub("", title).strip()
    for text in body:
        if _RULE.match(text):
            continue
        if found := _FROM.match(text):
            if tags:
                cites += [tags[t] for t in re.findall(r"@\d+", found["tags"]) if t in tags]
                continue
        if found := _NOTES.match(text):
            noting = True
            notes.append(_plain(found["said"]))
            continue
        if found := _LABEL.match(text):
            noting = False
            which, rest = found["which"].lower(), _bare(found["said"]).strip()
            if which in ("title", "headline") and rest:
                title = _plain(rest)
            elif rest:
                said.append(rest)
            continue
        if noting:
            notes.append(_plain(text.strip()))
        elif text.strip():
            said.append(_bare(text.rstrip()))
    if not title and said:
        title = _plain(_BULLET.match(said.pop(0))["said"]).strip()
    title = re.sub(r"(?i)^(?:#+\s*|title(?: slide)?\s*[-:–—]\s*)", "", title)
    if not title and not said and not any(notes):
        return []
    least = min((len(t) - len(t.lstrip()) for t in said), default=0)
    lines = [("  " if level else "") + text for level, text in points("\n".join(t[least:] for t in said))]
    if len(title) > LONG_TITLE:
        lines.insert(0, title[LONG_TITLE:].strip())
    parts, tops = [[]], 0
    for text in lines:
        if len(parts[-1]) >= MANY_POINTS and not text.startswith("  "):
            parts.append([])
        parts[-1].append(text)
    out = []
    for n, part in enumerate(parts):
        out.append({"layout": "points", "title": title[:LONG_TITLE] + (" (continued)" if n and title else ""), "body": "\n".join(part)[:LONG_BODY],
                    "notes": "\n".join(notes).strip()[:LONG_NOTES] if not n else "", "cites": list(dict.fromkeys(cites))})
    return out


def outline(some) -> str:
    """All of it as words, that `read` makes the same slides of."""
    out = []
    for n, slide in enumerate(some, 1):
        out.append("\n".join(filter(None, [f"Slide {n}: {slide['title']}", *(f"{'    ' if level else ''}- {text}" for level, text in points(slide["body"])),
                                           f"Notes: {slide['notes'].strip()}" if slide["notes"].strip() else ""])))
    return "\n\n".join(out)


ASK = ("Write the slides of a presentation. {how}\n\n"
       "Each slide makes one point, in as few words as people can read while someone's talking: a title that says the point, and at most 5 short "
       "points under it. What the speaker says goes in the notes, in full sentences to be said aloud, not a repeat of the slide. Start with a title "
       "slide, and end on what you want the audience to do or remember. Use only facts from what you're given here: where a number or a name is "
       "needed and isn't there, write [in brackets] what to fill in.\n\n"
       "Give nothing but the slides, each like this, with a blank line after it:\n"
       "Slide 1: the title\n- a point\n- another\nNotes: what to say\nFrom: [@1] (only if it uses that source. The tags go there, not in the points or the notes)")

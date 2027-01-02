# A draft written in a Constellation, as it's kept and as it's copied. No Qt.
#
# It's paragraphs of runs, and a citation in it isn't words but which source it is, and where: what it says is worked out by
# citations.py each time, over the sources that are cited. So a new style, a name put right or a second paper by the same author
# changes every citation in it, and the list at its end.
#
#   {"paragraphs": [{"kind": "" | "h1" | "h2" | "quote", "runs": [{"text", "b", "i", "u"} | {"cite": source id, "where": "12"}]}]}
#
# How it looks is kept only where it isn't as it comes: "look" is the paper's (LOOK), a paragraph's "as" what's its own, and a run
# can have a "font" and "size" of its own, "s" (struck out) and "raise". `worked_out` puts all that together, and is what the page,
# what's copied and the Word file (docx.py) are all made from, so they're alike. "head" is who wrote it, for whom and when: it goes
# before the paper as its style has it, and isn't in what you write in.

import html
import re

from . import citations, days

KINDS = ("", "h1", "h2", "quote")
LONGEST, MOST = 200_000, 5000  # (letters in a paragraph; paragraphs)
GONE = "[source removed]"
# (those Word and Google Docs both have)
FONTS = ("Times New Roman", "Arial", "Calibri", "Cambria", "Garamond", "Georgia", "Verdana", "Trebuchet MS", "Courier New", "Comic Sans MS")
SIZES = (8, 9, 10, 11, 12, 13, 14, 16, 18, 20, 24, 28, 36)
SPACINGS = {1.0: "Single", 1.15: "1.15", 1.5: "1.5", 2.0: "Double"}
ALIGNS = {"left": "Left", "center": "Center", "right": "Right", "justify": "Justified"}
LISTS = {"bullet": "Bulleted", "number": "Numbered"}
LOOK = {"font": "Times New Roman", "size": 12, "spacing": 2.0, "after": 0, "first": 0.5}  # (points, and inches)
STEP, DEEPEST = 0.5, 8  # (inches an indent goes in; how many of them, or lists in lists)
_BETWEEN = {"size": (6, 96), "spacing": (0.8, 4), "after": (0, 72), "first": (-2, 3), "left": (0, STEP * DEEPEST)}


HEAD = ("name", "last", "school", "course", "teacher", "date")  # ("last": as the corner of each page has it, if it isn't the name's last word)
_AFTER_NAMES = re.compile(r"(?i)^(jr|sr|ii|iii|iv|phd|md)\.?$")


def head_of(given) -> dict:
    """What's said of it, or {} for none. ("date": 2027-01-15, or as it was typed.)"""
    said = {k: " ".join(given[k].split())[:200] for k in HEAD if isinstance(given.get(k), str)} if isinstance(given, dict) else {}
    return {k: v for k, v in said.items() if v} if said.get("name") else {}


def dated(typed, style) -> str:
    """The day at its top: 15 January 2027 in MLA, January 15, 2027 in the others."""
    when = days.date_of(typed)
    if when is None:
        return typed
    month = days.MONTHS[when.month - 1]
    return f"{when.day} {month} {when.year}" if style == "mla" else f"{month} {when.day}, {when.year}"


def last_name(name) -> str:
    words = [w.strip(",") for w in name.split()]
    while len(words) > 1 and _AFTER_NAMES.match(words[-1]):
        words.pop()
    return words[-1] if words else ""


def corner(data, style) -> str | None:
    """What's before the number at the top right of each page ("" for the number alone), or None for no numbers."""
    head = data.get("head")
    return None if not head else f"{head.get('last') or last_name(head['name'])} " if style == "mla" else ""


def heading(head, style) -> list[str]:
    """Its lines, in the order its style has them."""
    keys = ("name", "teacher", "course", "date") if style == "mla" else ("name", "school", "course", "teacher", "date")
    return [dated(head[k], style) if k == "date" else head[k] for k in keys if head.get(k)]


def looks(given, some) -> dict:
    """What's right in it, of these."""
    out = {}
    for key in some if isinstance(given, dict) else ():
        value = given.get(key)
        if key in _BETWEEN:
            least, most = _BETWEEN[key]
            if isinstance(value, (int, float)) and not isinstance(value, bool) and least <= value <= most:
                out[key] = value
        elif key == "font" and isinstance(value, str) and re.fullmatch(r"[\w][\w .-]{0,59}", value) or key == "align" and value in tuple(ALIGNS):
            out[key] = value
    return out


def clean(data) -> dict:
    out = []
    for p in data.get("paragraphs", [])[:MOST] if isinstance(data, dict) and isinstance(data.get("paragraphs"), list) else []:
        if not isinstance(p, dict) or not isinstance(p.get("runs"), list):
            continue
        runs = []
        for r in p["runs"]:
            if isinstance(r, dict) and isinstance(r.get("cite"), str):
                runs.append({"cite": r["cite"][:64], "where": str(r.get("where") or "")[:40], **looks(r, ("font", "size"))})
            elif isinstance(r, dict) and isinstance(r.get("text"), str) and r["text"]:
                run = {"text": r["text"][:LONGEST], **{k: True for k in "bius" if r.get(k) is True}, **looks(r, ("font", "size")),
                       **({"raise": r["raise"]} if r.get("raise") in ("sup", "sub") else {})}
                if r.get("b") is False and p.get("kind") in ("h1", "h2"):
                    run["b"] = False  # (a heading's bold as it comes)
                if runs and "text" in runs[-1] and {**runs[-1], "text": ""} == {**run, "text": ""}:
                    runs[-1]["text"] += run["text"]  # (typed in two goes)
                else:
                    runs.append(run)
        kind = p["kind"] if p.get("kind") in KINDS else ""
        own = looks(p.get("as"), ("align", "spacing", "after", "first", "left"))
        level = p.get("level")
        listed = {"list": p["list"], "level": level if type(level) is int and 0 <= level < DEEPEST else 0} if p.get("list") in tuple(LISTS) and not kind else {}
        out.append({"kind": kind, **listed, **({"as": own} if own else {}), "runs": runs})
    look = looks(data.get("look"), LOOK) if isinstance(data, dict) else {}
    look = {k: v for k, v in look.items() if v != LOOK[k]}
    head = head_of(data.get("head")) if isinstance(data, dict) else {}
    return {"paragraphs": out, "raised": isinstance(data, dict) and data.get("raised") is True, **({"look": look} if look else {}), **({"head": head} if head else {})}


def paper_look(data) -> dict:
    return {**LOOK, **data.get("look", {})}


def bold(kind, style) -> bool:
    """As a paragraph of that kind comes."""
    return kind == "h2" or kind == "h1" and style != "mla"


def as_it_comes(p, look, style) -> dict:
    """{"align", "spacing", "after", "left", "first"} of a paragraph with nothing of its own."""
    plain = not p["kind"] and not p.get("list")
    return {"align": "center" if p["kind"] == "h1" and style in _CENTERED else "left", "spacing": look["spacing"], "after": look["after"],
            "left": STEP if p["kind"] == "quote" else STEP * (p["level"] + 1) if p.get("list") else 0, "first": look["first"] if plain else 0}


def set_as(p, look, style) -> dict:
    """The same, with what's its own. (How far in a list goes is its level.)"""
    own = p.get("as", {})
    return {**as_it_comes(p, look, style), **({k: v for k, v in own.items() if k not in ("left", "first")} if p.get("list") else own)}


def joined(runs, before, after, style) -> list:
    """A citation with another right `before` or `after` it: one bracket round them both, (Burke 3; Hare 4), or 1,2 raised."""
    if style in citations.NUMBERED:
        return [(",", "sup"), *runs] if before else runs
    runs = [list(r) for r in runs]
    if before and runs[0][0].startswith("("):
        runs[0][0] = runs[0][0][1:]
    if after and runs[-1][0].endswith(")"):
        runs[-1][0] = runs[-1][0][:-1] + ";"
    return [tuple(r) for r in runs if r[0]]


def spoken(runs, sources, style) -> list:
    """A paragraph's runs as they read: [(text, a run's own look, or citations.py's)]. Several citations together are put as the
    style has them, in its order: (Abel, 1960; Burke, 1966, 1970). (On the page they stay as you put them, each its own to click.)"""
    by_id, out, i = {s["id"]: s for s in sources}, [], 0
    while i < len(runs):
        last = i
        while "cite" in runs[last]:
            on = last + 1 if last + 1 < len(runs) and "cite" in runs[last + 1] else \
                last + 2 if last + 2 < len(runs) and runs[last + 1].get("text") == " " and "cite" in runs[last + 2] else 0
            if not on:
                break
            last = on
        some = [r for r in runs[i:last + 1] if "cite" in r]
        if len(some) > 1 and all(r["cite"] in by_id for r in some):
            out += _own(citations.together([(by_id[r["cite"]], r.get("where", "")) for r in some], style, sources), some[0])
        else:
            out += _each(runs[i:last + 1], sources, style)
        i = last + 1
    return out


def _own(parts, cite) -> list:
    """A citation's words, in its own font and size if it has one."""
    look = {k: cite[k] for k in ("font", "size") if k in cite}
    return [(text, {"how": how, **look}) for text, how in parts] if look else parts


def _each(runs, sources, style) -> list:
    beside = lambda i, way: 0 <= i + way < len(runs) and ("cite" in runs[i + way] or runs[i + way].get("text") == " " and 0 <= i + 2 * way < len(runs)  # noqa: E731
                                                          and "cite" in runs[i + 2 * way])
    return [part for i, r in enumerate(runs) for part in
            (_own(joined(runs_of(r, sources, style), beside(i, -1), beside(i, 1), style), r) if "cite" in r else [(r["text"], r)])]


def cited(data) -> list[str]:
    """The sources in it, in the order they first come."""
    return list(dict.fromkeys(r["cite"] for p in data["paragraphs"] for r in p["runs"] if "cite" in r))


def cited_sources(sources, order, style) -> list[dict]:
    """Those cited, for citations.py. In a numbered style, numbered as the paper has them: that's what those styles want. (Copies:
    the numbers you gave your list are left as they are.)"""
    by_id = {s["id"]: s for s in sources}
    some = [by_id[i] for i in order if i in by_id]
    return [{**s, "cited": n} for n, s in enumerate(some, 1)] if style in citations.NUMBERED else some


def runs_of(cite, sources, style) -> list:
    """What a citation says. `sources`: what cited_sources gave."""
    source = next((s for s in sources if s["id"] == cite["cite"]), None)
    return citations.in_text(source, style, sources, cite.get("where", "")) if source is not None else [(GONE, "")]


def words(data) -> int:
    """How many you've written: not the citations."""
    return sum(any(c.isalnum() for c in word) for p in data["paragraphs"] for word in "".join(r.get("text", "") for r in p["runs"]).split())


def as_plain(data, sources, style, called="") -> str:
    """All of it in plain words, its citations and its list with it (for Claude: constellation_ask.py)."""
    marks = {"h1": "# ", "h2": "## ", "quote": "> "}
    said = (marks.get(p["kind"], "- " if p["list"] else "") + "".join(r["said"] for r in p["runs"]) for p in worked_out(data, sources, style, called=called) if p["runs"])
    return "\n\n".join(said)


_CENTERED = ("mla", "apa")  # (whose title goes in the middle)


def _run(text, how, p, look, style) -> dict:
    """Some words with everything about them said. `how`: a run of yours, or what citations.py has ("i", "sup"...)."""
    how = {"how": how} if isinstance(how, str) else how
    cited = how.get("how", "")
    return {"text": text, "font": how.get("font", look["font"]), "size": how.get("size", look["size"]), "b": cited == "b" or how.get("b", bold(p["kind"], style)),
            "i": cited == "i" or how.get("i", False), "u": how.get("u", False), "s": how.get("s", False), "raise": "sup" if cited == "sup" else how.get("raise", ""),
            "said": citations.as_text([(text, cited)])}


def _together(runs) -> list[dict]:
    """Those side by side that look the same, as one."""
    out = []
    for r in runs:
        if out and {**out[-1], "text": "", "said": ""} == {**r, "text": "", "said": ""}:
            out[-1] = {**r, "text": out[-1]["text"] + r["text"], "said": out[-1]["said"] + r["said"]}
        elif r["text"]:
            out.append(r)
    return out


def _headed(out, data, style, called) -> list[dict]:
    """What goes before it: MLA's four lines, or a title page (APA's; the others have no one way, and take it too)."""
    look, head = paper_look(data), data["head"]
    plain = {"kind": "head", "list": "", "level": 0, "group": 0, "break": False, "align": "left", "spacing": look["spacing"], "after": look["after"], "left": 0, "first": 0}
    says = lambda text, how="": [_run(text, how, {"kind": ""}, look, style)]  # noqa: E731
    some = [{**plain, "runs": says(text)} for text in heading(head, style)]
    if style == "mla":
        return some + out
    title = next((p["runs"] for p in out if p["kind"] == "h1"), None) or says(called or "Untitled", "b")
    blank = {**plain, "runs": []}
    page = [{**p, "align": "center"} for p in (blank, blank, blank, {**plain, "runs": title}, blank, *some)]
    return page + [{**p, "break": p["break"] or n == 0} for n, p in enumerate(out)]


def worked_out(data, sources, style, access=False, listed=True, called="") -> list[dict]:
    """Its paragraphs as they are on paper: [{"kind", "list", "level", "group", "break", "align", "spacing", "after", "left", "first", "runs": [...]}],
    with the list of what's cited after them (`listed`; without, `sources` are as cited_sources gave them: it's some of a draft).
    `group`: which list it's in, as each numbered one starts at 1. `called`: its title, if it has no line that is one."""
    look = paper_look(data)
    some = cited_sources(sources, cited(data), style) if listed else sources
    out, group = [], 0
    for p in data["paragraphs"]:
        runs = [_run(text, how, p, look, style) for text, how in spoken(p["runs"], some, style)]
        if not "".join(r["text"] for r in runs).strip():
            if look["spacing"] >= 1.75:
                continue  # (they're spaced already)
            runs = []
        going = out and out[-1]["list"]
        group += 1 if p.get("list") and not going else 0
        out.append({"kind": p["kind"], "list": p.get("list", ""), "level": p.get("level", 0), "group": group, "break": False, **set_as(p, look, style), "runs": _together(runs)})
    while out and not out[-1]["runs"]:
        out.pop()
    if some and listed:
        flush = {"kind": "", "list": "", "level": 0, "group": 0, "align": "left", "spacing": look["spacing"], "after": look["after"], "left": 0, "first": 0}
        plain = {"kind": ""}
        name = _run(citations.LIST_NAME[style], "" if style == "mla" else "b", plain, look, style)
        out.append({**flush, "kind": "list", "break": True, "align": "center" if style in citations.MIDDLE else "left", "runs": [name]})
        hung = {} if style in citations.FLUSH else {"left": STEP, "first": -STEP}
        out += [{**flush, **hung, "break": False, "kind": "entry", "runs": _together([_run(text, how, plain, look, style) for text, how in entry])} for entry in citations.entries(some, style, access)]
    return _headed(out, data, style, called) if data.get("head") and listed else out


def counted(paragraphs) -> list[str]:
    """What's before each: "", a bullet, or its number."""
    out, counts, group = [], {}, None
    for p in paragraphs:
        if p["group"] != group or not p["list"]:
            counts, group = {}, p["group"]
        counts = {level: n for level, n in counts.items() if level <= p["level"]}
        if p["list"] == "number":
            counts[p["level"]] = n = counts.get(p["level"], 0) + 1
            out.append(f"{(n, chr(96 + (n - 1) % 26 + 1), roman(n))[p['level'] % 3]}. ")
        else:
            out.append("• " if p["list"] else "")
    return out


def roman(n) -> str:
    out = ""
    for value, letters in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        out, n = out + letters * (n // value), n % value
    return out


def page(data, sources, style, access=False, listed=True, called="") -> tuple[str, str]:
    """(as plain text, as HTML), to paste into Word or Google Docs."""
    paragraphs = worked_out(data, sources, style, access, listed, called)
    plain, before = "", None
    for p, mark in zip(paragraphs, counted(paragraphs)):
        near = before is not None and (p["kind"] == "entry" or p["list"] and before["list"] or p["kind"] == before["kind"] == "head")
        plain += ("" if before is None else "\n" if near else "\n\n") + "    " * (p["level"] if p["list"] else 0) + mark + "".join(r["said"] for r in p["runs"])
        before = p
    return plain, f'<html><head><meta charset="utf-8"></head><body>{_markup(paragraphs)}</body></html>'


_MARKS = {"number": ("decimal", "lower-alpha", "lower-roman"), "bullet": ("disc", "circle", "square")}


def _markup(paragraphs) -> str:
    out, within, group = [], [], 0  # (the lists it's in)
    for p in paragraphs:
        deep = p["level"] + 1 if p["list"] else 0
        while within and (len(within) > deep or p["group"] != group or len(within) == deep and within[-1] != p["list"]):
            out.append(f"</{'ol' if within.pop() == 'number' else 'ul'}>")
        group = p["group"]
        while len(within) < deep:
            out.append(f'<{"ol" if p["list"] == "number" else "ul"} style="margin-top: 0; margin-bottom: 0; list-style-type: {_MARKS[p["list"]][len(within) % 3]};">')
            within.append(p["list"])
        tag = "li" if p["list"] else "p"
        far = "" if p["list"] else f" margin-left: {p['left']:g}in; text-indent: {p['first']:g}in;"
        inside = "".join(_marked(r) for r in p["runs"]) or "<br>"
        out.append(f'<{tag} style="{"page-break-before: always; " if p["break"] else ""}margin-top: 0; margin-bottom: {p["after"]:g}pt; line-height: {round(p["spacing"] * 100)}%; '
                   f'text-align: {p["align"]};{far}">{inside}</{tag}>')
    out += [f"</{'ol' if kind == 'number' else 'ul'}>" for kind in reversed(within)]
    return "".join(out)


def _marked(r) -> str:
    out = html.escape(r["text"])
    for key in ("s", "u", "i", "b"):
        if r[key]:
            out = f"<{key}>{out}</{key}>"
    if r["raise"]:
        out = f"<{r['raise']}>{out}</{r['raise']}>"
    # (said on the words too, not only the paragraph: that's where Google Docs writes it itself)
    return f'<span style="font-family: \'{r["font"]}\'; font-size: {r["size"]:g}pt;">{out}</span>'

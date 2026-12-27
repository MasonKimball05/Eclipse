# A draft written in a Constellation, as it's kept and as it's copied. No Qt.
#
# It's paragraphs of runs, and a citation in it isn't words but which source it is, and where: what it says is worked out by
# citations.py each time, over the sources that are cited. So a new style, a name put right or a second paper by the same author
# changes every citation in it, and the list at its end.
#
#   {"paragraphs": [{"kind": "" | "h1" | "h2" | "quote", "runs": [{"text", "b", "i", "u"} | {"cite": source id, "where": "12"}]}]}

from . import citations

KINDS = ("", "h1", "h2", "quote")
LONGEST, MOST = 200_000, 5000  # (letters in a paragraph; paragraphs)
GONE = "[source removed]"


def clean(data) -> dict:
    out = []
    for p in data.get("paragraphs", [])[:MOST] if isinstance(data, dict) and isinstance(data.get("paragraphs"), list) else []:
        if not isinstance(p, dict) or not isinstance(p.get("runs"), list):
            continue
        runs = []
        for r in p["runs"]:
            if isinstance(r, dict) and isinstance(r.get("cite"), str):
                runs.append({"cite": r["cite"][:64], "where": str(r.get("where") or "")[:40]})
            elif isinstance(r, dict) and isinstance(r.get("text"), str) and r["text"]:
                run = {"text": r["text"][:LONGEST], **{k: True for k in "biu" if r.get(k) is True}}
                if runs and "text" in runs[-1] and {**runs[-1], "text": ""} == {**run, "text": ""}:
                    runs[-1]["text"] += run["text"]  # (typed in two goes)
                else:
                    runs.append(run)
        out.append({"kind": p["kind"] if p.get("kind") in KINDS else "", "runs": runs})
    return {"paragraphs": out, "raised": isinstance(data, dict) and data.get("raised") is True}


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
            out += citations.together([(by_id[r["cite"]], r.get("where", "")) for r in some], style, sources)
        else:
            out += _each(runs[i:last + 1], sources, style)
        i = last + 1
    return out


def _each(runs, sources, style) -> list:
    beside = lambda i, way: 0 <= i + way < len(runs) and ("cite" in runs[i + way] or runs[i + way].get("text") == " " and 0 <= i + 2 * way < len(runs)  # noqa: E731
                                                          and "cite" in runs[i + 2 * way])
    return [part for i, r in enumerate(runs) for part in
            (joined(runs_of(r, sources, style), beside(i, -1), beside(i, 1), style) if "cite" in r else [(r["text"], r)])]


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


_P = "margin: 0; line-height: 200%; font-family: 'Times New Roman', serif; font-size: 12pt;"
_CENTERED = ("mla", "apa")  # (whose title goes in the middle)


def page(data, sources, style, access=False, listed=True) -> tuple[str, str]:
    """(as plain text, as HTML), to paste into Word or Google Docs: double-spaced, each paragraph half an inch in, and the list of
    what's cited at its end (`listed`; without, `sources` are as cited_sources gave them: it's some of a draft)."""
    some = cited_sources(sources, cited(data), style) if listed else sources
    plain, out = [], []
    for p in data["paragraphs"]:
        runs = spoken(p["runs"], some, style)
        if not "".join(text for text, _how in runs).strip():
            continue  # (they're spaced already)
        plain.append("".join(citations.as_text([(text, how)]) if isinstance(how, str) else text for text, how in runs))
        inside = "".join(_marked(text, how) for text, how in runs)
        if p["kind"] in ("h1", "h2"):
            middle = " text-align: center;" if p["kind"] == "h1" and style in _CENTERED else ""
            bold = p["kind"] == "h2" or style != "mla"
            out.append(f'<p style="{_P}{middle}">{f"<b>{inside}</b>" if bold else inside}</p>')
        else:
            out.append(f'<p style="{_P} {"margin-left: 0.5in;" if p["kind"] == "quote" else "text-indent: 0.5in;"}">{inside}</p>')
    if some and listed:
        said, markup = citations.page(citations.entries(some, style, access), style=style, hanging=True, heading=citations.LIST_NAME[style])
        ending = markup.split("<body>", 1)[1].rsplit("</body>", 1)[0].replace("<p style=\"", "<p style=\"page-break-before: always; ", 1)
        plain.append(said)
        out.append(ending)
    return "\n\n".join(plain), f'<html><head><meta charset="utf-8"></head><body>{"".join(out)}</body></html>'


def _marked(text, how) -> str:
    if isinstance(how, str):
        return citations.as_html([(text, how)])
    out = citations.as_html([(text, "")])
    for key in "uib":
        if how.get(key):
            out = f"<{key}>{out}</{key}>"
    return out

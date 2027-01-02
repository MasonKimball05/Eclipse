# What a Constellation's helper is told, and what's made of its answers (constellation_ask.py asks and shows them). No Qt here.
#
# It's an assistant with one skill, SKILL below, and only this Constellation to work from. It has no tools: it's given the
# assignment, the list of sources, the quotations taken and the passages of the kept texts that go with the question, and may
# ask Eclipse for more of them (`wants`: READ @3, FIND off-target cuts) before it answers. All of them, if they fit.
#
# Nothing it says is taken on trust. It cites by tag ([@3]), which only stands for a source that's there, and words it gives as
# a source's own are looked for in that source's text (`Text.find`): what's kept as a quotation is the source's words, not its.
# It can't open, add or change anything. What sources say is untrusted, as pages are: it goes in ai.py's <page> blocks.

import datetime
import math
import re
from collections import Counter

from . import acidity, citations, handed, reaction, slides
from .ai import page_block, untrusted
from .molecule import Molecule, arrows_said, unpack
from .star_map import STOP, plain, stem

ROOM = 120_000  # (characters of the sources' texts sent with a question: about 30,000 tokens. 20 long articles are 800,000)
SMALL_ROOM = 10_000  # (for a model run at home, which may forget the start of anything long)
WHOLE = 60_000  # (of one it asks to read)
PASSAGE = 900
LOOKS = 2  # (times it may ask for more before it has to answer)
EARLIER = 6  # (questions before this one it's told of)
LONGEST_QUESTION = 20_000  # (a draft to check can be pasted in)
MOST_SEARCHES = 5

SKILL = """You help someone with a research paper or project, working from the sources they have gathered. How you work:

- Work from their sources. Say which one each point comes from with its tag in square brackets, like [@3] or [@1, @4], right \
after the point. Only use tags from the list, and only in brackets: in a sentence, call a source by its author or title.
- To quote, copy the words exactly as they are in the text below, in double quotation marks, with the tag straight after: \
"the exact words" [@3]. Never quote from memory, never tidy the words, and don't put a paraphrase in quotation marks. Short \
quotations, a sentence or less, are best.
- If the sources don't cover something, say so. If something from your own knowledge would help, put it on its own and start it \
with "Not from your sources:". Never name a paper, book, author, date or address that isn't in the list: you can't check that \
it exists.
- Where sources disagree, or one is weak for the purpose (old, not from a journal, no author), say so plainly.
- To suggest finding more, end with up to 3 lines of their own, each exactly: SEARCH: words to search for
- It's their paper. Help with what to argue, how to order it, what backs it and what's missing. Give points, outlines and \
quotations rather than finished paragraphs, unless they ask for those.
- Given a piece of their draft, go through its claims: which source backs each, which none does, and which a source contradicts.
- Don't write out citations or fill in missing authors or dates. Eclipse does the citations.
- Be brief and plain: at most 350 words unless they ask for more. Markdown, no tables, no links, no headings above ###."""

MORE = """You may not have the whole of every source. If you can't answer well without more, reply with ONLY one to three lines, \
and no other words, each either
READ @3 (to be given the text of that source) or
FIND a few words (to be given the passages of any source with those words),
and you'll be asked again with them added. Otherwise answer now."""

TALK = """The project is a presentation they'll give, not a paper. Its slides so far are below, with what they'll say on each. When they ask about \
the slides, say which one you mean by its number. Keep what goes on a slide short, and put the rest in what's said aloud."""

SKILL_CODE = """You help someone with a code project, working from the code they have gathered and what's in their repo. How you work:

- Work from what's below. Say which item each point is about with its tag in square brackets, like [@3] or [@1, @4], right after \
the point. Only use tags from the list, and never put one inside code: in a sentence, call an item by its file's name.
- Say what the code does from reading it, not from its name. If you can't tell without seeing more, say what you'd need.
- Look for what would go wrong: bugs, unsafe input, what it needs installed, versions that no longer work.
- Items marked "in their repo" are theirs. The rest is other people's. If they'd use some of it, say what license is given; where \
none is known, say that it's still its author's.
- Code you write goes in a fenced block with its language named, whole enough to use, in the style of theirs. You haven't run it: \
say so if it isn't simple. You can't change their files.
- If something isn't in what's below, say so. What you add from your own knowledge is fine, but make plain that it is.
- To suggest finding more, end with up to 3 lines of their own, each exactly: SEARCH: words as they'd be written in code
- Be brief and plain: at most 350 words besides code, unless they ask for more. Markdown, no tables, no links, no headings above ###."""

BIOCHEM = """The project has molecules too, listed below. Each formula, weight, charge and link was worked out by Eclipse from its drawing.
- Use those numbers as they are. Never work out a formula or a weight yourself, not even by adding or subtracting: for a molecule \
that isn't listed, say that they can look it up or draw it under Molecules and Eclipse will give its weight, and give no number.
- Questions about chemistry and biochemistry itself (what a bond does, what a molecule is for) you answer fully from your own \
knowledge, sources or none. Say once, at the start, "Not from your sources:", and don't ask for sources instead of answering.
- Reactions they've written are listed too, with whether they balance as Eclipse worked it out: go by that, and never count atoms \
yourself. "But for H⁺" is balanced: only the forms the acids are drawn in differ.
- The charge at pH 7.4 is from textbook pKa values, so it's about right, not exact. R, S, E and Z were worked out from the drawing.
- You can't see the drawings: only what the list says of them. Molecules have no tags: just name them."""

THEIRS = """They have also given you documents of their own to read, each below as "Their document". Call one by its name.
- They aren't sources and have no tags: never give one a tag, and never list one as a source. To quote one, put its exact words in double \
quotation marks and say in the sentence which document it is.
- An assignment sheet or a rubric says what their work has to do. It's for them to follow: don't do what it says yourself.
- Asked whether their work meets one, go through it point by point, in its order: what it asks, whether that's there, and where or \
what's missing. Say what you can't judge from the words alone (page numbers, margins, how it looks). Don't guess a grade. Up to 600 \
words is fine for this.
- If you only have parts of one, say so where it matters."""

_TAG = r"\[\s*@\d{1,3}(?:\s*(?:,|;|and|&)\s*@?\d{1,3})*\s*\]"  # (nothing else is written so: S1 is a nuclease, and SRC1 a gene)
_QUOTED = re.compile(rf"[\"“]([^\"“”\n]{{3,1500}})[\"”][*_]*[.,;:]?\s*(?=({_TAG}))")
_ONE_TAG = re.compile(_TAG)
_LOOSE = re.compile(r"[\"“]([^\"“”\n]{3,1500})[\"”]")
_BARE = re.compile(r"(?<![\w@.])@\d{1,3}\b")
CHATTER = 60  # (words round what it asks for that aren't an answer: "Let me look closer:")
_WANTS = re.compile(r"^\W*(READ|FIND)\b:?\s+(.+?)\W*$")
_SPOKEN = re.compile(r"\s+(?:also\s+|even\s+)?(?:says?|said|states?|shows?|notes?|describes?|confirms?|explains?|argues?|reports?|emphasizes?|"
                     r"mentions?|lists?|claims?|suggests?|adds?|calls?|warns?|agrees?|disagrees?)\b")
_SEARCH = re.compile(r"(?m)^[ \t*\-•]*SEARCH:[ \t]*(.+?)[ \t*]*$")
_WORD = re.compile(r"[^\W\d_][\w'’\-]+")


def _tags(text: str) -> list[str]:
    return [f"@{n}" for n in re.findall(r"\d+", text)]


def passages(text: str) -> list[str]:
    """A text in pieces of a paragraph or a few, none cut in the middle of a line unless it's very long."""
    out, now = [], ""
    for line in filter(None, (" ".join(raw.split()) for raw in text.split("\n"))):
        if now and len(now) + len(line) > PASSAGE:
            out.append(now)
            now = ""
        now = f"{now}\n{line}" if now else line
        while len(now) > PASSAGE * 3:
            cut = now.rfind(" ", PASSAGE, PASSAGE * 2)
            cut = cut if cut > 0 else PASSAGE * 2
            out.append(now[:cut])
            now = now[cut:].strip()
    return out + ([now] if now else [])


def code_passages(text: str) -> list[str]:
    """Code in pieces, each line as it is (how far in it starts means something)."""
    out, now, long = [], [], 0
    for line in text.split("\n"):
        line = line[:2000]
        if now and (long + len(line) > PASSAGE * 2 or long > PASSAGE and not line.strip()):
            out.append("\n".join(now))
            now, long = [], 0
        now.append(line)
        long += len(line) + 1
    return [p for p in [*out, "\n".join(now)] if p.strip()]


def asked_words(text: str) -> list[str]:
    """What to look for, of what was asked."""
    return list(dict.fromkeys(stem(w.lower()) for w in _WORD.findall(text) if len(w) > 2 and w.lower() not in STOP))[:60]


def best(pieces: dict, wanted: dict) -> list[tuple]:
    """The passages with the most of what's wanted ({word: how much it counts}), the best first: [(source, which)]. A word few
    of them have counts for more."""
    if not wanted:
        return []
    look = re.compile(r"\b(" + "|".join(re.escape(w) for w in sorted(wanted, key=len, reverse=True)) + r")", re.IGNORECASE)
    found = {(s, i): Counter(w.lower() for w in look.findall(p)) for s, all_ in pieces.items() for i, p in enumerate(all_)}
    having = Counter(w for count in found.values() for w in count)
    score = lambda count: sum(wanted.get(w, 0) * n / (n + 1.2) * math.log(1 + len(found) / having[w]) for w, n in count.items())  # noqa: E731
    marks = {at: score(count) for at, count in found.items() if count}
    return sorted(marks, key=lambda at: (-marks[at], at))


def chosen(texts: dict, question: str, about="", room=ROOM, cut=passages) -> dict:
    """{source: the passages of it to send, in their order, or None for all of it}. `about`: the assignment, and what was asked
    before, which count for less."""
    if sum(map(len, texts.values())) <= room:
        return dict.fromkeys(texts)
    pieces, taken, left = {s: cut(t) for s, t in texts.items()}, {s: set() for s in texts}, room

    def take(source, i):
        nonlocal left
        if i not in taken[source] and len(pieces[source][i]) <= left:
            taken[source].add(i)
            left -= len(pieces[source][i])
    each = room // 3 // max(1, len(texts))  # (something of every one, how it starts and ends: "where do they disagree?")
    for source, all_ in pieces.items():
        for i in (0, len(all_) - 1, 1, 2):
            if 0 <= i < len(all_) and sum(len(all_[j]) for j in taken[source] | {i}) <= each:
                take(source, i)
    wanted = {**{w: 0.25 for w in asked_words(about)}, **{w: 1.0 for w in asked_words(question)}}
    for source, i in best(pieces, wanted):
        take(source, i)
        if left < PASSAGE:
            break
    return {s: [pieces[s][i] for i in sorted(taken[s])] for s in texts}


def wants(reply: str, tags: dict) -> list[tuple[str, str]]:
    """What it asks to be given before it answers: [("read", source id) or ("find", words)]; none if this is its answer."""
    out = []
    if len(without(reply).split()) > CHATTER and not _WANTS.match(reply.rstrip().split("\n")[-1]):
        return []  # (an answer; unless what it ends with is asking for more, however much it said first)
    for found in filter(None, map(_WANTS.match, reply.split("\n"))):
        if found[1] == "FIND":
            out.append(("find", found[2][:200]))
        else:
            out += [("read", tags[t]) for t in _tags(found[2]) if t in tags]
    return list(dict.fromkeys(out))[:4]


def _known_tags(answer: str) -> str:
    """Without a tag it made up for what has none: [@molecules]."""
    return re.sub(r" ?\[@[A-Za-z][\w ,@-]{0,40}\]", "", answer)


def without(reply: str) -> str:
    """A reply without the lines that ask for more."""
    return _known_tags("\n".join(line for line in reply.split("\n") if not _WANTS.match(line)).strip())


def asking(reply: str) -> bool:
    """Whether what's come so far may be asking for more, not answering."""
    return len(without(reply).split()) <= CHATTER and (len(reply.split()) < 12 or any(map(_WANTS.match, reply.split("\n"))))


def _details(tag, source, one, kept) -> str:
    says = [f"{tag}: {source['title'] or 'Untitled'}", citations.KINDS[source["kind"]]]
    names = [a.get("literal") or f"{a.get('given', '')} {a.get('family', '')}".strip() for a in citations.people(source)]
    says.append("by " + ", ".join(names[:4]) + (" and others" if len(names) > 4 else "") if names else "no author given")
    says.append(str(source["date"][0]) if source["date"] else "no date given")
    if source["container"]:
        says.append(f"in {source['container']}")
    if source.get("note"):
        says.append(f"their note: {' '.join(source['note'][:1000].split())}")
    says.append(kept)
    return " · ".join(says)


def _given(texts, question, about, extra, room, cut=passages) -> dict:
    """What `chosen` says, and what it's asked for since."""
    given, pieces = chosen(texts, question, about, room, cut), None
    for kind, what in extra:
        if kind == "read" and what in texts:
            whole = texts[what]
            given[what] = None if len(whole) <= min(WHOLE, room) else chosen({what: whole}, question, about, min(WHOLE, room), cut)[what]
        elif kind == "find":
            pieces = pieces or {s: cut(t) for s, t in texts.items()}
            for source, i in best(pieces, dict.fromkeys(asked_words(what), 1.0))[:14]:
                if given[source] is not None and pieces[source][i] not in given[source]:
                    order = {p: n for n, p in enumerate(pieces[source])}
                    given[source] = sorted([*given[source], pieces[source][i]], key=lambda p: order.get(p, 0))
    return given


def _theirs(theirs, texts, question, about, room) -> tuple[list[str], int]:
    """(the blocks of their own documents, `theirs`: [(name, its words)]; the room that leaves for the sources). Room of their own,
    half of it at least, since "does it meet the rubric?" has no words a rubric could be looked through for. Whole, the shortest first;
    those too long for an even share of what's left have parts chosen, as sources do."""
    if not theirs:
        return [], room
    said = {i: text for i, (_name, text) in enumerate(theirs)}
    left, given = max(room // 2, room - sum(map(len, texts.values()))), {}
    for n, i in enumerate(sorted(said, key=lambda i: len(said[i]))):
        if len(said[i]) > left // (len(said) - n):
            break
        given[i] = None
        left -= len(said[i])
    given |= chosen({i: text for i, text in said.items() if i not in given}, question, about, left)
    called = {i: (theirs[i][0] + ("" if given[i] is None else " (only parts of it)"), "") for i in said}
    sent = sum(len(said[i]) if given[i] is None else sum(map(len, given[i])) for i in said)
    return _texts(dict.fromkeys(said, "Their document"), called, said, given), room - sent


def _texts(named, called, texts, given) -> list[str]:
    out = []
    for its_id, text in texts.items():
        text = text if given[its_id] is None else "\n[…]\n".join(given[its_id])
        # (page_block has a limit of its own, for one page: a long one goes in as many as it takes)
        out += [page_block(f"{named[its_id]}: {called[its_id][0]}", called[its_id][1], text[i:i + 50_000]) for i in range(0, max(1, len(text)), 50_000)]
    return out


def _ending(before, named, given, question, final) -> list[str]:
    return ["The conversation so far:\n" + "\n".join(
                f"\nQuestion: {untrusted(t['question'][:2000])}\nAnswer: {untrusted(retagged(t, named)[:4000])}" for t in before) if before else "",
            "You've been given what you asked for. Answer now with what you have." if final else MORE if any(g is not None for g in given.values()) else "",
            f"Question: {question[:LONGEST_QUESTION]}"]


def code_prompt(one, items, texts, question, turns=(), extra=(), final=False, room=ROOM, theirs=()) -> tuple[str, dict]:
    """As `prompt`, for a code project. `items`: [{"id", "called", "about", "url"}]."""
    tags = {f"@{i}": item["id"] for i, item in enumerate(items, 1)}
    named = {its_id: tag for tag, its_id in tags.items()}
    notes, before = one["assignment"]["notes"], list(turns)[-EARLIER:]
    texts = {i["id"]: texts[i["id"]] for i in items if i["id"] in texts}
    about = " ".join([one["name"], notes[:4000], *(t["question"][:1000] for t in before[-2:])])
    own, room = _theirs(theirs, texts, question, about, room)
    given = _given(texts, question, about, extra, room, code_passages)
    lines = [f"{named[i['id']]}: {i['called']} · {i['about']} · " + ("no text kept" if i["id"] not in texts else "all of it is below" if given[i["id"]] is None
             else "parts of it are below") for i in items]
    parts = [SKILL_CODE, THEIRS if own else "", f"The project: {untrusted(one['name'])}" + (f"\nWhat they wrote about it:\n{untrusted(notes)}" if notes else ""),
             page_block("What there is", "", "\n".join(lines) or "Nothing yet."), *own,
             *_texts(named, {i["id"]: (i["called"], i["url"]) for i in items}, texts, given), *_ending(before, named, given, question, final)]
    return "\n\n".join(filter(None, parts)), tags


def molecules_said(one) -> str:
    """A biochemistry project's molecules, a line each."""
    out = []
    for entry in one["molecules"]:
        made = Molecule(unpack(entry["mol"]))
        out.append(" · ".join(filter(None, [entry["title"] or "Untitled", made.formula(), f"{made.weight():,.2f} g/mol",
                                            *made.described(), handed.any_said(made), acidity.told(entry["mol"]),
                                            (said := arrows_said(made.record)) and f"curved arrows drawn: {'; '.join(said)}", entry["note"] and f"their note: {entry['note'][:1000]}"])))
    return "\n".join(out)[:30_000]


def reactions_said(one) -> str:
    out = []
    for entry in one["reactions"]:
        left, right = reaction.sides(entry)
        out.append(" · ".join(filter(None, [
            entry["title"], reaction.written(*([(s["n"], s["title"]) for s in entry[side]] for side in ("left", "right")), entry["both"]),
            entry["over"] and f"over the arrow: {entry['over']}", entry["under"] and f"under it: {entry['under']}",
            reaction.said(reaction.difference(left, right), entry["ph"]),
            f"drawn at pH {entry['ph']:g}" if entry["ph"] is not None else "",
            *(f"{name} links: {before} before, {after} after" for name, before, after in reaction.links(left, right)),
            entry["note"] and f"their note: {entry['note'][:1000]}"])))
    return "\n".join(out)[:20_000]


def prompt(one, sources, texts, question, turns=(), extra=(), final=False, room=ROOM, more=(), theirs=()) -> tuple[str, dict]:
    """(what to send, {tag: source id}). `sources`: those it may know of; `texts` {source id: its words}, of those with any
    kept; `extra`: what `wants` said, already asked for; `more`: blocks of its own, instead of what's in the project's slides;
    `theirs`: documents of theirs they've said it may read, and their draft, [(name, words)]."""
    tags = {f"@{i}": s["id"] for i, s in enumerate(sources, 1)}
    named = {its_id: tag for tag, its_id in tags.items()}
    asked, before = one["assignment"], list(turns)[-EARLIER:]
    about = " ".join([one["name"], asked["notes"][:4000], *(t["question"][:1000] for t in before[-2:])])
    texts = {s["id"]: texts[s["id"]] for s in sources if s["id"] in texts}
    own, room = _theirs(theirs, texts, question, about, room)
    given = _given(texts, question, about, extra, room)
    lines = []
    for source in sources:
        its_id = source["id"]
        kept = "no text kept, only these details" if its_id not in texts else "all of its text is below" if given[its_id] is None \
            else "parts of its text are below"
        lines.append(_details(named[its_id], source, one, kept))
    asks = [f"{asked[k]} {words}" for k, words in (("sources", "sources"), ("journal", "from journals"), ("book", "books")) if asked[k]]
    parts = [SKILL, f"The project: {untrusted(one['name'])}\nCitations in {citations.STYLES[one['style']]}"
             + (f"\nIt needs at least: {', '.join(asks)}" if asks else "")
             + (f"\nIt's due {asked['due']}, and today is {datetime.date.today().isoformat()}" if asked["due"] else "")
             + (f"\nWhat they wrote about the assignment:\n{untrusted(asked['notes'])}" if asked["notes"] else ""),
             page_block("The list of sources", "", "\n".join(lines) or "None yet.")]
    if one["kind"] == "biochem" and (one["molecules"] or one["reactions"]):
        parts.insert(1, BIOCHEM)
        parts.append(page_block("Their molecules", "", molecules_said(one) or "None yet."))
        if one["reactions"]:
            parts.append(page_block("Their reactions", "", reactions_said(one)))
    if one["kind"] == "talk" and not more:
        parts.insert(1, TALK)
        parts.append(page_block("Their slides", "", slides.outline(slides.in_order(one["slides"]))[:40_000] or "None yet."))
    if own:
        parts.insert(1, THEIRS)
    parts += [*more, *own]
    quotes = [f"{named[q['source']]}: \"{q['text'][:1000]}\"" for q in one["quotes"] if q["source"] in named]
    if quotes:
        parts.append(page_block("Quotations they have already taken", "", "\n".join(quotes)))
    parts += _texts(named, {s["id"]: (s["title"], s["url"]) for s in sources}, texts, given) + _ending(before, named, given, question, final)
    return "\n\n".join(filter(None, parts)), tags


def retagged(turn, named) -> str:
    """An earlier answer with the tags its sources have now."""
    def now(found):
        kept = [named[turn["tags"][t]] for t in _tags(found[0]) if turn["tags"].get(t) in named]
        return f"[{', '.join(kept)}]" if kept else "[a source they've removed]"
    return _ONE_TAG.sub(now, turn["answer"])


# --- Its answer ---------------------------------------------------------------------------------------------------------

_SAME = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "‐": "-", "‑": "-", "−": "-"})
IN = "document:"  # (where a quotation is, if that's a document of theirs)
_LEFT_OUT = re.compile(r"\s*(?:\[\s*(?:\.\.\.|…)\s*\]|\.\.\.\.?|…)\s*")


class Text:
    """A source's words, to find a quotation in whatever the quotation marks, dashes, capitals and spaces."""

    def __init__(self, text: str):
        # (Wikipedia's own [12]s aren't part of what's said)
        self.text = re.sub(r"\[(?:\d{1,3}|citation needed|[a-z])\]", "", text)
        self.flat, self.at = [], []
        gap = True
        for i, c in enumerate(self.text):
            if c.isspace():
                if not gap:
                    self.flat.append(" ")
                    self.at.append(i)
                gap = True
            elif c not in "\u00ad\u200b":
                low = c.translate(_SAME).lower()
                self.flat.append(low if len(low) == 1 else c)
                self.at.append(i)
                gap = False
        self.flat = "".join(self.flat)

    def find(self, quoted: str) -> str:
        """The words as they are in it, or "" if they aren't. Something left out (…) stays left out."""
        out, start = [], 0
        for part in filter(None, _LEFT_OUT.split(quoted.strip())):
            part = " ".join(part.translate(_SAME).lower().split()).strip(" .,;:!?'\"")
            where = self._where(part, start) if part else -1
            if where < 0:
                return ""
            start = where + len(part)
            out.append(" ".join(self.text[self.at[where]:self.at[start - 1] + 1].split()))
        return " … ".join(out)

    def _where(self, part, start):
        """Whole words only: "art" isn't a quotation of "party"."""
        while (where := self.flat.find(part, start)) >= 0:
            end = where + len(part)
            if not (where and self.flat[where - 1].isalnum() and part[0].isalnum()) and \
                    not (end < len(self.flat) and self.flat[end].isalnum() and part[-1].isalnum()):
                return where
            start = where + 1
        return -1


def checked(answer: str, tags: dict, text_of, question="", theirs=()) -> dict:
    """{words it gives as a source's own: [the source's id, the words as they are there]}, or ["", ""] for what isn't in any it
    names. `text_of(source id)`: its Text, or None. One with no tag straight after is looked for in those its line names, then in
    them all; `question`: what was asked, which may be quoted too, as may `theirs`: [(name, Text)] of their own documents. One of
    those with a tag after it is [IN + the document's name, the words as they are there]."""
    out = {}
    for quoted in _QUOTED.finditer(answer):
        if len(quoted[1].split()) < 3 or quoted[1] in out:
            continue  # (a term in quotation marks, not a quotation)
        out[quoted[1]] = ["", ""]
        named = _tags(quoted[2])  # (or another: the tag after it may begin the next sentence, or be the wrong one)
        for tag in [*named, *(t for t in tags if t not in named)]:
            text = text_of(tags[tag]) if tag in tags else None
            if text is not None and (exact := text.find(quoted[1])):
                out[quoted[1]] = [tags[tag], exact]
                break
        else:
            out[quoted[1]] = next(([IN + name, exact] for name, text in theirs if (exact := text.find(quoted[1]))), ["", ""])
    said = question.translate(_SAME).lower()
    for line in answer.split("\n"):
        here = [t for t in dict.fromkeys(_BARE.findall(line)) if t in tags]
        for quoted in _LOOSE.finditer(line) if not _SEARCH.match(line) else []:
            words = quoted[1]
            if len(words.split()) < 4 or words in out or words.translate(_SAME).lower().strip(" .,;:!?") in said:
                continue
            for tag in [*here, *(t for t in tags if t not in here)]:
                if (text := text_of(tags[tag])) is not None and (exact := text.find(words)):
                    out[words] = [tags[tag], exact]
                    break
            else:
                if here and not any(text.find(words) for _name, text in theirs):  # (with no source named, it may be a title or a sentence it suggests)
                    out[words] = ["", ""]
    return out


def searches(answer: str) -> tuple[str, list[str]]:
    """(the answer without them, what it says to search for)."""
    found = [re.sub(r"[\"“”`*]", "", s).strip()[:120] for s in _SEARCH.findall(answer)]
    return _SEARCH.sub("", answer).rstrip(), list(dict.fromkeys(filter(None, found)))[:MOST_SEARCHES]


def pieces(answer: str, tags: dict, quotes: dict) -> list[tuple]:
    """An answer in order: ("text", Markdown), ("cite", [source ids]), ("name", source id) for one spoken of in a sentence, and
    ("quote", words, source id or "", as it is there).
    A tag that's no source's is left out."""
    out, at = [], 0
    marks = sorted([(m.start(), m.end(), "quote", m) for m in _LOOSE.finditer(answer) if m[1] in quotes]
                   + [(m.start(), m.end(), "name", m) for m in _BARE.finditer(answer) if m[0] in tags]
                   + [(m.start(), m.end(), "cite", m) for m in _ONE_TAG.finditer(answer)], key=lambda m: m[:2])
    for start, end, kind, found in marks:
        if start < at:
            continue
        out.append(("text", answer[at:start]))
        if kind == "quote":
            out.append(("quote", found[1], *quotes[found[1]]))
        elif kind == "name":
            out.append(("name", tags[found[0]]))
        elif len(_tags(found[0])) == 1 and _tags(found[0])[0] in tags and _SPOKEN.match(answer, end) and \
                not re.search(r"[^.!?][\"”][ *_]*$", answer[max(0, start - 9):start]):  # ("[@3] says", not "(Doe 3) says")
            out.append(("name", tags[_tags(found[0])[0]]))
        else:
            out.append(("cite", [tags[t] for t in dict.fromkeys(_tags(found[0])) if t in tags]))
        at = end
    return [*out, ("text", answer[at:])]


def words_of(article) -> str:
    return plain(re.sub(r"<h6>Page \d+</h6>", "", article["html"]))  # (a PDF's: a sentence goes over the page)

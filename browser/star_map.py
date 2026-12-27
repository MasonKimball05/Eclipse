# How a Constellation's sources lie on its star map (star_map_view.py draws it): the nearer two are, the more they're about
# the same things. No Qt here, and nothing's sent anywhere: it's worked out from the words of what was kept.
#
# Two sources are as close as the words and pairs of words they share, those few of the others have counting for more: "guide
# RNA" says a lot, "cell" little. That can say why two are close (`why`), which a language model's idea of it can't; the
# Mac's own put gene editing nearer to Git than to gene editing. Tried on 24 real pages, 21 of them about gene editing in
# four parts: the nearest to 20 was of its own part, and nothing was near one about something else. Then on 16 about the
# French Revolution, that it hadn't been fitted to: all 16. Cut to an abstract's length, 32 of the 37.
#
# (The words that say nothing are the English ones: sources in another language are judged by theirs too, and less well.)
#
# The places come out the same each time from the same sources: they're put in one at a time, in the order they were added,
# each by what it's like, and the map's never turned over from how you last saw it, so one more leaves the rest about where
# they were.

import html
import math
import re
from collections import Counter

KEPT_TERMS = 150  # (of each source, the ones that say the most)
LONG = 600  # (words and pairs: more than an abstract)
LONGEST = 600_000  # (characters of a text that are read: a book's worth)
TITLE, QUOTED = 8, 3  # (how many times over a word of the title, at most, or of a quotation you took, counts)
RELATED = 0.05  # (less alike than this, two aren't)
NOTHING = 1.6  # (how far apart two with nothing in common should be: the most alike are 0.15)
LINES = 2  # (from each star, to those most like it)

STOP = frozenset("""a about above across after again against all almost alone along already also although always am among an and
another any anyone anything are aren't around as ask at away back be became because become becomes been before began being below
best better between both but by came can can't cannot come could couldn't did didn't do does doesn't doing don't done down during
each early either else end enough especially etc even ever every everyone everything example far few find first five for form found
four from full further gave get give given go going good got great had has hasn't have haven't having he he's help her here hers
herself high him himself his how however i i'm i've if in including indeed instead into is isn't it it's its itself just keep kept
kind know known large last late later least less let like likely little long look low made make makes making many may maybe me mean
means might more most much must my myself near need never new next no nobody none nor not nothing now of off often old on once
one only onto or other others our ours ourselves out over own part per perhaps put quite rather really recent same say says see
seem seems several shall she should show shown shows since six small so some someone something sometimes still such take taken than
that that's the their theirs them themselves then there therefore these they thing things think this those though three through
thus time times to together too toward towards two under until up upon us use used uses using usually various very via want was
wasn't way ways we we're well went were what when where whether which while who whole whom whose why will with within without won't
would year years yet you you're your yours yourself
january february march april june july august september october november december monday tuesday wednesday thursday friday saturday
sunday jan feb mar apr jun jul aug sep sept oct nov dec
according addition approach approximately based called case cases common considered different due general group help important
include includes included introduction list main number order particular possible result results said second similar single state
study studies term terms third total type types
abstract article articles chapter citation conclusion cookies copyright doi edit email external facebook figure html http https
isbn journal link links needed newsletter org original page pages pdf pmid policy press privacy published reference references
related retrieved archived reserved rights section share sign subscribe table twitter vol work www com et al""".split())

_BREAK = re.compile(r"(?i)</?(?:p|h\d|li|td|th|tr|div|br|hr|blockquote|figcaption|dd|dt|pre)\b[^>]*>")
_WORD = re.compile(r"[^\W_]+(?:['’\-‐][^\W_]+)*")
_NO_SPACES = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\u0e00-\u0e7f]")  # (Japanese, Chinese, Thai: no gaps between words)


def plain(markup: str) -> str:
    """An article's words, a line for each of its blocks."""
    return html.unescape(re.sub(r"<[^>]*>", "", _BREAK.sub("\n", markup[:LONGEST])))


def stem(word: str) -> str:
    """One for "cell" and "cells"."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("sses", "shes", "ches", "xes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


class Words:
    """What a text says, counted: `count` {a word, or two beside each other: how many times}, `said` {the same: how it's
    written there}."""

    def __init__(self, text: str):
        self.count, written = Counter(), {}
        for line in text.split("\n"):
            before = None  # (stem, as written, where it ended)
            for found in _WORD.finditer(line):
                raw = found[0].replace("’", "'").replace("‐", "-")
                if _NO_SPACES.search(raw):
                    for i in range(len(raw) - 1):
                        self._add(raw[i:i + 2], raw[i:i + 2], written)
                    before = None
                    continue
                raw = raw[:-2] if raw.lower().endswith("'s") else raw
                low = raw.lower()
                if len(low) < 3 or low in STOP or low[0].isdigit():
                    before = None
                    continue
                key = stem(low)
                self._add(key, raw, written)
                if before is not None and line[before[2]:found.start()].isspace():
                    self._add(f"{before[0]} {key}", f"{before[1]} {raw}", written)
                before = (key, raw, found.end())
        if sum(self.count.values()) > LONG:  # (what a long text says only once or twice is left out: a short one's all there is)
            self.count = Counter({k: n for k, n in self.count.items() if n > (2 if " " in k else 1)})
        self.said = {key: written[key].most_common(1)[0][0] for key in self.count}

    def _add(self, key, raw, written):
        self.count[key] += 1
        written.setdefault(key, Counter())[raw] += 1


class Nearness:
    """How alike some sources are. `texts`: for each (title, quotations, Words of its text or None if none was kept)."""

    def __init__(self, texts):
        counts, self.said = [], {}
        for title, quoted, text in texts:
            count, most = Counter(), 0
            if text is not None:
                count.update(text.count)
                most = max(count.values(), default=0)
            # (a word of the title counts as much as what's said most, up to a point)
            for words, times in ((Words(title), max(2, min(TITLE, most))), (Words(quoted), QUOTED)):
                for key, n in words.count.items():
                    count[key] += n * times
                for key, said in words.said.items():
                    self.said.setdefault(key, said)
            if text is not None:
                self.said.update(text.said)
            counts.append(count)
        having = Counter(key for count in counts for key in count)
        # (to say, a pair of words tells more than one, and a rare one more than one most of them have)
        self.telling = {k: math.log(1 + len(counts) / n) ** 2 * (3 if " " in k else 1) for k, n in having.items()}
        self.terms = []
        for count in counts:
            weights = {k: n ** 0.7 * math.log(1 + len(counts) / having[k]) * (1.3 if " " in k else 1) for k, n in count.items()}
            weights = dict(sorted(weights.items(), key=lambda i: (-i[1], i[0]))[:KEPT_TERMS])
            long = math.sqrt(sum(w * w for w in weights.values())) or 1.0
            self.terms.append({k: w / long for k, w in weights.items()})
        n = len(counts)
        self.like = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(i):
                self.like[i][j] = self.like[j][i] = self._alike(self.terms[i], self.terms[j])

    @staticmethod
    def _alike(a, b) -> float:
        if len(b) < len(a):
            a, b = b, a
        both = [k for k in a if k in b]
        if len(both) < min(2, len(a)):  # (one word can be there by chance)
            return 0.0
        found = sum(a[k] * b[k] for k in both)
        return min(1.0, found) if found >= RELATED else 0.0

    def nearest(self, i, most=3) -> list[int]:
        """Those most like it, the nearest first; none if there's nothing like it."""
        near = [j for j in range(len(self.like)) if self.like[i][j] > 0]
        return sorted(near, key=lambda j: (-self.like[i][j], j))[:most]

    def _said(self, keys, most) -> list[str]:
        out = []
        for key in keys:
            words = set(key.split())
            if not any(words & set(other.split()) for other in out):  # ("sickle cell", not "cell" and "sickle" too)
                out.append(key)
            if len(out) == most:
                break
        return [self.said.get(k, k) for k in out]

    def why(self, i, j, most=3) -> list[str]:
        """The words that put them near each other."""
        a, b = self.terms[i], self.terms[j]
        return self._said(sorted((k for k in a if k in b), key=lambda k: (-a[k] * b[k] * self.telling[k], k)), most)

    def about(self, i, most=3) -> list[str]:
        """The words that say the most about it."""
        a = self.terms[i]
        return self._said(sorted(a, key=lambda k: (-a[k], k)), most)

    def lines(self) -> list[tuple[int, int]]:
        """Which stars are joined: each to those nearest it."""
        return sorted({(min(i, j), max(i, j)) for i in range(len(self.like)) for j in self.nearest(i, LINES)})


def _apart(like) -> list[list[float]]:
    """How far apart each two should be."""
    most = max((v for row in like for v in row), default=0) or 1.0
    return [[1 - 0.85 * math.sqrt(v / most) if v else NOTHING for v in row] for row in like]


def _settle(at, apart, those, times):
    """Moves each of `those` toward where its distances to the others are right, the ones that should be near mattering
    most."""
    for _ in range(times):
        moved = 0.0
        for i in those:
            x, y = at[i]
            sx = sy = total = 0.0
            for j in those:
                if j == i:
                    continue
                ox, oy = at[j]
                dx, dy, want = x - ox, y - oy, apart[i][j]
                far = math.sqrt(dx * dx + dy * dy) or 1e-6
                w = 1 / (want * want)
                sx += w * (ox + dx * want / far)
                sy += w * (oy + dy * want / far)
                total += w
            if total:
                at[i] = (sx / total, sy / total)
                moved = max(moved, abs(at[i][0] - x), abs(at[i][1] - y))
        if moved < 0.001:
            break


def places(like, before=None) -> list[tuple[float, float]]:
    """Where each star goes, about their middle: distances as `_apart` has them, as near as a flat map can. `before`: where
    each was (None for a new one): they start from there, and the map's turned the way it was."""
    n, apart = len(like), _apart(like)
    at = [None] * n
    old = {i: spot for i, spot in enumerate(before or []) if spot is not None}
    if len(old) > 1:
        for i, spot in old.items():
            at[i] = spot
    there = [i for i in range(n) if at[i] is not None]
    settled = len(there)
    for i in [i for i in range(n) if at[i] is None]:
        near = sorted(there, key=lambda j: (apart[i][j], j))[:3]
        turn = i * 2.399963  # (the golden angle: each off another way)
        x = y = far = 0.0
        if near:
            pull = [1 / apart[i][j] ** 2 for j in near]
            x = sum(at[j][0] * w for j, w in zip(near, pull)) / sum(pull)
            y = sum(at[j][1] * w for j, w in zip(near, pull)) / sum(pull)
            far = apart[i][near[0]]
        at[i] = (x + far * math.cos(turn), y + far * math.sin(turn))
        there.append(i)
        if len(there) <= 60 or len(there) >= settled * 1.15:  # (with many, not after each: that'd take minutes)
            settled = len(there)
            _settle(at, apart, there, 12 if n <= 60 else 2)
    _settle(at, apart, there, 200 if n <= 60 else 30)
    return _turned(at, old if len(old) > 1 else {})


def _middle(at):
    cx, cy = sum(x for x, _ in at) / len(at), sum(y for _, y in at) / len(at)
    return [(x - cx, y - cy) for x, y in at]


def _turned(at, old) -> list[tuple[float, float]]:
    """About their middle, the way round they were before; or if they'd fit a page much better so (it's wider than it's
    tall), or there's no before, longest across."""
    if len(at) < 2:
        return [(0.0, 0.0) for _ in at]
    at = _middle(at)
    turn = 0.5 * math.atan2(2 * sum(x * y for x, y in at), sum(x * x - y * y for x, y in at))
    c, s = math.cos(turn), math.sin(turn)
    wide = [(x * c + y * s, y * c - x * s) for x, y in at]
    if not old:
        fx, fy = (-1 if wide[0][0] > 0 else 1), (-1 if wide[0][1] > 0 else 1)  # (the first source at the upper left)
        return [(x * fx, y * fy) for x, y in wide]
    here, was = _middle([at[i] for i in old]), _middle(list(old.values()))
    turn = math.atan2(sum(x * oy - y * ox for (x, y), (ox, oy) in zip(here, was)),
                      sum(x * ox + y * oy for (x, y), (ox, oy) in zip(here, was)))
    c, s = math.cos(turn), math.sin(turn)
    same = [(x * c - y * s, x * s + y * c) for x, y in at]
    if _fits(same) >= 0.7 * _fits(wide):
        return same
    at_old = [wide[i] for i in old]
    fx, fy = max(((a, b) for a in (1, -1) for b in (1, -1)),
                 key=lambda f: sum(x * f[0] * ox + y * f[1] * oy for (x, y), (ox, oy) in zip(at_old, was)))
    return [(x * fx, y * fy) for x, y in wide]


def _fits(at) -> float:
    """How large it can be drawn on something twice as wide as it's tall."""
    xs, ys = [x for x, _ in at], [y for _, y in at]
    return min(2 / (max(xs) - min(xs) or 1e-6), 1 / (max(ys) - min(ys) or 1e-6))

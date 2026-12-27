# Chains from their sequences: a peptide or protein (YGGFM), or DNA and RNA (GATTACA), one strand or two. Drawn as they are in a
# textbook: a peptide's backbone a zigzag with its side chains up and down in turn; a strand's backbone along the top with its
# bases under it, and the other strand the other way round below, joined by its hydrogen bonds. No Qt.
#
# What each piece is, and which way round its centers are, is checked against PubChem's structures (tests/test_chain.py).

import math
import re

from .molecule import MOST_ATOMS, unpack
from .refused import Refused

ACIDS = {"A": "Ala", "R": "Arg", "N": "Asn", "D": "Asp", "C": "Cys", "Q": "Gln", "E": "Glu", "G": "Gly", "H": "His", "I": "Ile", "L": "Leu", "K": "Lys",
         "M": "Met", "F": "Phe", "P": "Pro", "S": "Ser", "T": "Thr", "W": "Trp", "Y": "Tyr", "V": "Val"}
CALLED = {"A": "Alanine", "R": "Arginine", "N": "Asparagine", "D": "Aspartic acid", "C": "Cysteine", "Q": "Glutamine", "E": "Glutamic acid", "G": "Glycine",
          "H": "Histidine", "I": "Isoleucine", "L": "Leucine", "K": "Lysine", "M": "Methionine", "F": "Phenylalanine", "P": "Proline", "S": "Serine",
          "T": "Threonine", "W": "Tryptophan", "Y": "Tyrosine", "V": "Valine"}
KINDS = {"peptide": "Peptide or protein", "dna": "DNA", "rna": "RNA"}
PAIRS = {"dna": dict(zip("ACGT", "TGCA")), "rna": dict(zip("ACGU", "UGCA"))}
PITCH = 5.0  # (from one nucleotide to the next, in bond lengths)
ROOM = 0.8  # (nearer than this, two atoms that aren't joined look as if they are)
LEANS = [(1, 0), (-1, 0), (1, 30), (-1, -30), (1, -30), (-1, 30), (1, 60), (-1, -60)]  # (a side chain: which way it zigzags, and how far it's turned)
APART = 1.75  # (a base pair's hydrogen bonds)

# Side chains, for a backbone corner that points up: each atom is (element, what it's joined to (-1: the backbone's), which way, the bond).
# A chain that goes on and on zigzags: up, then up and to the right.
_SIDES = {
    "A": [("C", -1, 90, "single")],
    "V": [("C", -1, 90, "single"), ("C", 0, 150, "single"), ("C", 0, 30, "single")],
    "L": [("C", -1, 90, "single"), ("C", 0, 30, "single"), ("C", 1, 90, "single"), ("C", 1, -30, "single")],
    "I": [("C", -1, 90, "single"), ("C", 0, 150, "wedge"), ("C", 0, 30, "single"), ("C", 2, 90, "single")],
    "S": [("C", -1, 90, "single"), ("O", 0, 30, "single")],
    "T": [("C", -1, 90, "single"), ("O", 0, 150, "hash"), ("C", 0, 30, "single")],
    "C": [("C", -1, 90, "single"), ("S", 0, 30, "single")],
    "M": [("C", -1, 90, "single"), ("C", 0, 30, "single"), ("S", 1, 90, "single"), ("C", 2, 30, "single")],
    "D": [("C", -1, 90, "single"), ("C", 0, 30, "single"), ("O", 1, 90, "double"), ("O", 1, -30, "single")],
    "N": [("C", -1, 90, "single"), ("C", 0, 30, "single"), ("O", 1, 90, "double"), ("N", 1, -30, "single")],
    "E": [("C", -1, 90, "single"), ("C", 0, 30, "single"), ("C", 1, 90, "single"), ("O", 2, 150, "double"), ("O", 2, 30, "single")],
    "Q": [("C", -1, 90, "single"), ("C", 0, 30, "single"), ("C", 1, 90, "single"), ("O", 2, 150, "double"), ("N", 2, 30, "single")],
    "K": [("C", -1, 90, "single"), ("C", 0, 30, "single"), ("C", 1, 90, "single"), ("C", 2, 30, "single"), ("N", 3, 90, "single")],
    "R": [("C", -1, 90, "single"), ("C", 0, 30, "single"), ("C", 1, 90, "single"), ("N", 2, 30, "single"), ("C", 3, 90, "single"),
          ("N", 4, 150, "double"), ("N", 4, 30, "single")],
    "G": [],
}
# Those with rings: the ring's atoms from the one that's joined on, and which of its bonds are double
_RINGS = {"F": ("CCCCCC", (0, 2, 4)), "Y": ("CCCCCC", (0, 2, 4)), "H": ("CNCNC", (2, 4)), "W": ("CCNCC", (0, 3))}


class _Pen:
    def __init__(self):
        self.atoms, self.bonds, self.up = [], [], 1  # (`up`: -1 draws everything turned over, top to bottom)
        self.root = -1  # (the backbone's atom that a leaning side chain is on: the backbone doesn't lean with it)
        self.lean = (1, 0)  # (side to side too, for a side chain; and turned this far)

    def atom(self, el, x, y) -> int:
        self.atoms.append({"el": el, "x": round(x, 4), "y": round(y, 4), "charge": 0, "h": None, "iso": 0})
        return len(self.atoms) - 1

    def bond(self, a, b, kind="single"):
        if self.up * (1 if a == self.root else self.lean[0]) < 0:  # (turned over, what came toward you goes away)
            kind = {"wedge": "hash", "hash": "wedge"}.get(kind, kind)
        self.bonds.append({"a": a, "b": b, "type": kind})

    def _way(self, way) -> float:
        side, turned = self.lean
        return ((way if side > 0 else 180 - way) + turned) * self.up

    def on(self, el, to, way, kind="single", long=1.0) -> int:
        """Another atom joined to one, that way from it (degrees)."""
        at, way = self.atoms[to], math.radians(self._way(way))
        new = self.atom(el, at["x"] + long * math.cos(way), at["y"] + long * math.sin(way))
        self.bond(to, new, kind)
        return new

    def ring(self, first, way, others, double=(), turn=1) -> list[int]:
        """A ring that has `first` in it and goes off that way, `others` its other atoms."""
        n, at, facing, turn = len(others) + 1, self.atoms[first], math.radians(self._way(way)), turn * self.lean[0]
        out = 0.5 / math.sin(math.pi / n)
        x, y = at["x"] + out * math.cos(facing), at["y"] + out * math.sin(facing)
        spots = [facing + math.pi + turn * self.up * k * math.tau / n for k in range(1, n)]
        all_ = [first, *(self.atom(el, x + out * math.cos(s), y + out * math.sin(s)) for el, s in zip(others, spots))]
        for k in range(n):
            self.bond(all_[k], all_[(k + 1) % n], "double" if k in double else "single")
        return all_

    def fuse(self, a, b, others, double=()) -> list[int]:
        """Another ring on the bond from a to b, on its right as you go; `others` from b round to a."""
        n, p, q = len(others) + 2, self.atoms[a], self.atoms[b]
        up = self.up * self.lean[0]
        away = math.atan2(q["y"] - p["y"], q["x"] - p["x"]) - up * math.pi / 2
        high, out = 0.5 / math.tan(math.pi / n), 0.5 / math.sin(math.pi / n)
        x, y = (p["x"] + q["x"]) / 2 + high * math.cos(away), (p["y"] + q["y"]) / 2 + high * math.sin(away)
        start = math.atan2(q["y"] - y, q["x"] - x)
        new = [self.atom(el, x + out * math.cos(start - up * k * math.tau / n), y + out * math.sin(start - up * k * math.tau / n))
               for k, el in enumerate(others, 1)]
        all_ = [b, *new, a]
        for k in range(n - 1):
            self.bond(all_[k], all_[k + 1], "double" if k in double else "single")
        return new

    def record(self) -> dict:
        if len(self.atoms) > MOST_ATOMS:
            raise Refused(f"That's too long: {len(self.atoms):,} atoms, and {MOST_ATOMS:,} is the most")
        return {"atoms": self.atoms, "bonds": self.bonds}


def read(kind, typed) -> str:
    """The sequence in what's typed or pasted: a FASTA's first line, spaces, numbers and dashes don't matter, and neither does
    whether it's in capitals. Three letters each will do for a peptide (Tyr-Gly-Gly)."""
    text = "\n".join(line for line in typed.strip().split("\n") if not line.startswith((">", ";")))
    if kind == "peptide":
        words = re.findall(r"[A-Za-z]+", text)
        three = {v.upper(): k for k, v in ACIDS.items()}
        if words and all(len(w) == 3 for w in words) and all(w.upper() in three for w in words) and (len(words) > 1 or not words[0].isupper()):
            return "".join(three[w.upper()] for w in words)
    text = re.sub(r"[\s\d.*\-–—'′]+", "", text).upper()
    known = ACIDS if kind == "peptide" else PAIRS[kind]
    if not text:
        raise Refused("Type a sequence first")
    if wrong := next((c for c in text if c not in known), ""):
        hint = " (RNA has U in its place)" if kind == "rna" and wrong == "T" else " (DNA has T in its place)" if kind == "dna" and wrong == "U" else ""
        raise Refused(f"There's no {'amino acid' if kind == 'peptide' else 'base'} called {wrong[:1]} in {'a peptide' if kind == 'peptide' else KINDS[kind]}{hint}")
    return text


def read_bridges(typed, sequence) -> list[tuple[int, int]]:
    """Which cysteines are joined, from "1-6, 3-11": [(0, 5), (2, 10)]."""
    pairs, used = re.findall(r"(\d+)\s*[-–—:]\s*(\d+)", typed), set()
    if typed.strip() and re.sub(r"\d+\s*[-–—:]\s*\d+|[\s,;]+", "", typed):
        raise Refused("Say which cysteines are joined by their places, like 1-6")
    out = []
    for pair in pairs:
        a, b = sorted(int(n) - 1 for n in pair)
        for n in (a, b):
            if not 0 <= n < len(sequence) or sequence[n] != "C":
                raise Refused(f"Number {n + 1} isn't a cysteine (C)")
        if a == b or used & {a, b}:
            raise Refused("Each cysteine can be joined to one other")
        used |= {a, b}
        out.append((a, b))
    return out


def _side(pen, letter, ca, keep=()) -> int:
    """An amino acid's side chain, leaning whichever way there's room (`keep`: places to leave clear). The index of what a disulfide joins on to."""
    atoms, bonds = len(pen.atoms), len(pen.bonds)
    clear = [(a["x"], a["y"]) for i, a in enumerate(pen.atoms[-60:], max(0, atoms - 60)) if i != ca] + list(keep)

    def draw(lean):
        del pen.atoms[atoms:], pen.bonds[bonds:]
        pen.lean, pen.root = lean, ca
        end = _draw_side(pen, letter, ca)
        pen.lean, pen.root = (1, 0), -1
        return min((math.dist((a["x"], a["y"]), c) for a in pen.atoms[atoms:] for c in clear), default=9.0), end
    tried = []
    for lean in LEANS:
        room, end = draw(lean)
        if room >= ROOM:
            return end
        tried.append((room, lean))
    return draw(max(tried)[1])[1]


def _draw_side(pen, letter, ca) -> int:
    placed = []
    if letter in _RINGS:
        beta = pen.on("C", ca, 90, "wedge")
        others, double = _RINGS[letter]
        ring = pen.ring(pen.on("C", beta, 30), 30, others[1:], double, 1 if letter == "W" else -1)
        if letter == "Y":
            pen.on("O", ring[3], 30)
        elif letter == "W":
            pen.fuse(ring[3], ring[4], "CCCC", (1, 3))
        return beta
    for n, (el, to, way, kind) in enumerate(_SIDES[letter]):
        placed.append(pen.on(el, ca if to < 0 else placed[to], way, "wedge" if n == 0 else kind))
    return placed[-1] if placed else ca


def _ahead(pen, ca, after) -> list[tuple[float, float]]:
    """Where the backbone goes on to from there, for a side chain to keep clear of: `after` is the next two letters."""
    at, trial = pen.atoms[ca], _Pen()
    trial.up = pen.up
    n = trial.on("N", trial.on("C", trial.atom("C", at["x"], at["y"]), -30), 30)
    if after:
        trial.up = -pen.up
        ca = trial.on("C", n, 30)
        if after[0] == "P":
            trial.fuse(n, ca, "CCC")
        else:
            trial.on("H", n, -90, long=0.6)
            c = trial.on("C", ca, -30)
            trial.on("O", c, -90)
            if after[1:]:
                trial.up = pen.up
                trial.on("C", trial.on("C", trial.on("N", c, -30), 30), 90)
    return [(a["x"], a["y"]) for a in trial.atoms[1:]]


def peptide(sequence, bridges=(), amide=False) -> dict:
    """L-amino acids, from the end with the NH₂ to the one with the COOH (or CONH₂, for `amide`)."""
    pen, ends = _Pen(), {}
    n = pen.atom("N", 0.0, 0.0)
    for i, letter in enumerate(sequence):
        if letter == "P":  # (its side chain comes back round to its N, on the other side; the backbone steps over)
            ca = pen.on("C", n, 30)
            pen.fuse(n, ca, "CCC")
            c = pen.on("C", ca, 55, "hash")
            pen.on("O", c, 115, "double")
            way = -5
        else:
            ca = pen.on("C", n, 30)
            ends[i] = _side(pen, letter, ca, _ahead(pen, ca, sequence[i + 1:i + 3]))
            c = pen.on("C", ca, -30)
            pen.on("O", c, -90, "double")
            way = 30
        last = i == len(sequence) - 1
        n = pen.on(("N" if amide else "O") if last else "N", c, way)
        if letter != "P":
            pen.up = -pen.up  # (the next corner points the other way)
    pen.up = 1
    for a, b in bridges:
        pen.bond(ends[a], ends[b])
    return pen.record()


# --- DNA and RNA --------------------------------------------------------------------------------------------------------

def _base(pen, letter, c1, side) -> dict:
    """A base under a sugar's C1′, its pairing edge down: {what it pairs by: the atom}. `side`: 1 or -1, which way it leans."""
    at, s, purine = pen.atoms[c1], side * pen.flip, letter in "AG"
    deep = 2.68 if purine else 1.48
    x, y = at["x"] - 0.95 * s, at["y"] - deep * pen.flip
    spot = lambda way: (x + math.cos(math.radians(way)) * s, y + math.sin(math.radians(way)) * pen.flip)  # noqa: E731

    def out(el, to, way, kind):
        a = pen.atoms[to]
        new = pen.atom(el, a["x"] + math.cos(math.radians(way)) * s, a["y"] + math.sin(math.radians(way)) * pen.flip)
        pen.bond(to, new, kind)
        return new
    if purine:
        c4, c5, c6, n1, c2, n3 = (pen.atom(el, *spot(way)) for el, way in zip("CCCNCN", (90, 150, 210, 270, 330, 30)))
        px, py = -0.777, 1.346  # (the five-membered ring's middle)
        five = [(px + 0.8507 * math.cos(math.radians(w)), py + 0.8507 * math.sin(math.radians(w))) for w in (48, 120, 192)]
        n9, c8, n7 = (pen.atom(el, x + fx * s, y + fy * pen.flip) for el, (fx, fy) in zip("NCN", five))
        for a, b, kind in ((n9, c8, "single"), (c8, n7, "double"), (n7, c5, "single"), (c5, c4, "double"), (c4, n9, "single")):
            pen.bond(a, b, kind)
        join = n9
        if letter == "A":
            for a, b, kind in ((c5, c6, "single"), (c6, n1, "double"), (n1, c2, "single"), (c2, n3, "double"), (n3, c4, "single")):
                pen.bond(a, b, kind)
            ends = {"left": out("N", c6, 210, "single"), "middle": n1}
        else:
            for a, b, kind in ((c5, c6, "single"), (c6, n1, "single"), (n1, c2, "single"), (c2, n3, "double"), (n3, c4, "single")):
                pen.bond(a, b, kind)
            ends = {"left": out("O", c6, 210, "double"), "middle": n1, "right": out("N", c2, 330, "single")}
    else:
        n1, c2, n3, c4, c5, c6 = (pen.atom(el, *spot(way)) for el, way in zip("NCNCCC", (30, 330, 270, 210, 150, 90)))
        join = n1
        four = "double" if letter == "C" else "single"
        for a, b, kind in ((n1, c2, "single"), (c2, n3, "single"), (n3, c4, four), (c4, c5, "single"), (c5, c6, "double"), (c6, n1, "single")):
            pen.bond(a, b, kind)
        ends = {"right": out("O", c2, 330, "double"), "middle": n3, "left": out("N" if letter == "C" else "O", c4, 210, "single" if letter == "C" else "double")}
        if letter == "T":
            out("C", c5, 150, "single")
    pen.bond(c1, join, "hash")
    return ends


def _strand(pen, kind, sequence, x, y, side, phosphate) -> list[dict]:
    """One strand from its 5′ end, its first C1′ at x, y. `pen.flip` -1 is turned half round: it goes to the left, bases up."""
    f, before, bases = pen.flip, None, []
    for i, letter in enumerate(sequence):
        left = x + i * PITCH * f
        put = lambda el, dx, dy: pen.atom(el, left + dx * f, y + dy * f)  # noqa: E731, B023
        c1, c2, c3, c4, o4 = (put(el, dx, dy) for el, dx, dy in (("C", 0, 0), ("C", 0.809, 0.588), ("C", 0.5, 1.539), ("C", -0.5, 1.539), ("O", -0.809, 0.588)))
        for a, b in ((c1, c2), (c2, c3), (c3, c4), (c4, o4), (o4, c1)):
            pen.bond(a, b)
        c5, o3 = put("C", -1.088, 2.348), put("O", 1.088, 2.348)
        pen.bond(c4, c5, "hash")
        pen.bond(c3, o3, "wedge")
        if kind == "rna":
            pen.bond(c2, put("O", 1.76, 0.279), "wedge")
        o5 = put("O", -2.0, 2.76)
        pen.bond(c5, o5)
        if before is not None or phosphate:
            p = put("P", -2.92, 3.2)
            pen.bond(o5, p)
            pen.bond(p, put("O", -3.4, 4.08), "double")
            pen.bond(p, put("O", -2.44, 4.08))
            if before is None:
                pen.bond(p, put("O", -3.86, 2.86))
            else:
                pen.bond(before, p)
        before = o3
        bases.append(_base(pen, letter, c1, side))
    return bases


def strands(kind, sequence, double=False, phosphate=False) -> dict:
    """DNA or RNA, written from its 5′ end; `double`: with the other strand, and the hydrogen bonds between them."""
    pen = _Pen()
    pen.flip = 1
    top = _strand(pen, kind, sequence, 0.0, 0.0, 1, phosphate)
    if double:
        pairs = PAIRS[kind]
        other = "".join(pairs[c] for c in reversed(sequence))
        deep = 2.68 + 1.48 + 2 + APART
        pen.flip = -1
        bottom = _strand(pen, kind, other, (len(sequence) - 1) * PITCH, -deep, -1, phosphate)
        for i, one in enumerate(top):
            two = bottom[len(sequence) - 1 - i]
            for place in ("left", "middle", "right"):
                if place in one and place in two and not (place == "right" and "A" in (sequence[i], pairs[sequence[i]])):
                    a, b = one[place], two[place]
                    # (from who gives the hydrogen)
                    gives = sequence[i] == {"left": "A", "middle": "G", "right": "G"}[place] or sequence[i] == {"left": "C", "middle": "T", "right": ""}[place] \
                        or place == "middle" and sequence[i] == "U"
                    pen.bond(*((a, b) if gives else (b, a)), "hydrogen")
    return pen.record()


# --- Pieces to start from ----------------------------------------------------------------------------------------------

BASES = {"Adenine": ("dna", "A"), "Guanine": ("dna", "G"), "Cytosine": ("dna", "C"), "Thymine": ("dna", "T"), "Uracil": ("rna", "U")}
NUCLEOTIDES = {"AMP": ("rna", "A"), "GMP": ("rna", "G"), "CMP": ("rna", "C"), "UMP": ("rna", "U"),
               "dAMP": ("dna", "A"), "dGMP": ("dna", "G"), "dCMP": ("dna", "C"), "dTMP": ("dna", "T")}
SUGARS = {  # (PubChem's drawings of them, as the rings biochemistry has them in: five-membered, but for glucose and galactose)
    "Glucose": "O 4.269 1 0 - 0;O 2.5369 -1 0 - 0;O 4.269 -2 0 - 0;O 6.001 -1 0 - 0;O 6.001 1 0 - 0;O 2.5369 2 0 - 0;C 3.403 -0.5 0 - 0;C 4.269 -1 0 - 0;C 3.403 0.5 0 - 0;C 5.135 -0.5 0 - 0;C 5.135 0.5 0 - 0;C 2.5369 1 0 - 0|0 8 single;0 10 single;6 1 hash;7 2 wedge;9 3 hash;4 10 single;5 11 single;6 7 single;6 8 single;7 9 single;8 11 wedge;9 10 single",
    "Galactose": "O 4.269 1 0 - 0;O 2.5369 -1 0 - 0;O 4.269 -2 0 - 0;O 6.001 -1 0 - 0;O 6.001 1 0 - 0;O 2.5369 2 0 - 0;C 3.403 -0.5 0 - 0;C 4.269 -1 0 - 0;C 3.403 0.5 0 - 0;C 5.135 -0.5 0 - 0;C 5.135 0.5 0 - 0;C 2.5369 1 0 - 0|0 8 single;0 10 single;6 1 wedge;7 2 wedge;9 3 hash;4 10 single;5 11 single;6 7 single;6 8 single;7 9 single;8 11 wedge;9 10 single",
    "Fructose": "O 5.0298 0.1816 0 - 0;O 2.4608 0.4907 0 - 0;O 3.633 1.5784 0 - 0;O 3.133 -1.5784 0 - 0;O 5.8031 1.4739 0 - 0;O 6.3031 -1.4739 0 - 0;C 3.4118 0.1816 0 - 0;C 4.2208 0.7694 0 - 0;C 3.7208 -0.7694 0 - 0;C 4.7208 -0.7694 0 - 0;C 4.8086 1.5784 0 - 0;C 5.3086 -1.5784 0 - 0|0 7 single;0 9 single;6 1 hash;2 7 single;8 3 wedge;4 10 single;5 11 single;6 7 single;6 8 single;7 10 single;8 9 single;9 11 hash",
    "Ribose": "O 4.5576 1.0116 0 - 0;O 3.4699 -1.3362 0 - 0;O 5.6454 -1.3362 0 - 0;O 6.3177 0.7329 0 - 0;O 2.5897 1.711 0 - 0;C 4.0576 -0.5272 0 - 0;C 3.7486 0.4239 0 - 0;C 5.0576 -0.5272 0 - 0;C 5.3667 0.4239 0 - 0;C 2.7976 0.7329 0 - 0|0 6 single;0 8 single;5 1 hash;7 2 hash;3 8 single;4 9 single;5 6 single;5 7 single;6 9 wedge;7 8 single",
    "Deoxyribose": "O 4.5576 1.0116 0 - 0;O 3.4699 -1.3362 0 - 0;O 6.3177 0.7329 0 - 0;O 2.5897 1.711 0 - 0;C 4.0576 -0.5272 0 - 0;C 3.7486 0.4239 0 - 0;C 5.0576 -0.5272 0 - 0;C 5.3667 0.4239 0 - 0;C 2.7976 0.7329 0 - 0|0 5 single;0 7 single;4 1 hash;2 7 single;3 8 single;4 5 single;4 6 single;5 8 wedge;6 7 single",
}


def base(letter) -> dict:
    """A base by itself."""
    pen = _Pen()
    pen.flip = 1
    _base(pen, letter, pen.atom("C", 0.0, 0.0), 1)
    return {"atoms": pen.atoms[1:], "bonds": [{**b, "a": b["a"] - 1, "b": b["b"] - 1} for b in pen.bonds if b["a"]]}


def pieces() -> dict:
    """{what kind: {its name: what makes it}}"""
    return {"Amino Acids": {CALLED[c]: lambda c=c: peptide(c) for c in sorted(CALLED, key=CALLED.get)},
            "Sugars": {name: lambda s=said: unpack(s) for name, said in SUGARS.items()},
            "Bases": {name: lambda c=c: base(c) for name, (_kind, c) in BASES.items()},
            "Nucleotides": {name: lambda k=kind, c=c: strands(k, c, phosphate=True) for name, (kind, c) in NUCLEOTIDES.items()}}

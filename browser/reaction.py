# Reactions: molecules on each side of an arrow, and whether the two sides are the same atoms and the same charge. No Qt.
#
# Written as you'd write one: "glucose + ATP -> glucose 6-phosphate + ADP". A reaction is {"left", "right", "both" (it goes both
# ways), "over", "under" (what's on its arrow)}, a side [{"n", "title", "mol"}]: each molecule its own copy (as molecule.pack has it).
#
# H⁺ is said apart from the rest. The same acid is drawn with its hydrogens in one place and without them in another (ATP, ATP⁴⁻), so
# two sides that differ only by H⁺ are most likely right, and which form each one is in depends on the pH.

import math
import re
from fractions import Fraction

from .acidity import forms
from .molecule import Molecule, pack, unpack

MOST = 12  # (molecules on a side)
MOST_N = 999
_ARROW = re.compile(r"\s*(?:<\s*[-=–—]+\s*>|⇌|⇄|↔|[-=–—]+\s*>|→|⟶|(?<=\s)=(?=\s))\s*")
_BOTH = re.compile(r"<|⇌|⇄|↔")


def _small(atoms, bonds="") -> str:
    """As molecule.pack has it, from "O 0 0;C 1 0" (a charge, and a count of hydrogens, after that)."""
    out = []
    for atom in atoms.split(";"):
        el, x, y, charge, h = (atom.split() + ["0", "-"])[:5] if len(atom.split()) < 5 else atom.split()
        out.append(f"{el} {x} {y} {charge} {h} 0")
    return ";".join(out) + "|" + bonds


# What nobody should have to look up. The acids have their hydrogens, as PubChem's ATP and the rest do
_PHOSPHATE = _small("P 0 0;O 0 1;O 1 0;O 0 -1;O -1 0", "0 1 double;0 2 single;0 3 single;0 4 single")
_PYRO = _small("P 0 0;O 0 1;O -1 0;O 0 -1;O 0.87 0.5;P 1.73 0;O 1.73 1;O 2.73 0;O 1.73 -1",
               "0 1 double;0 2 single;0 3 single;0 4 single;4 5 single;5 6 double;5 7 single;5 8 single")
SMALL = {"H₂O": _small("O 0 0"), "H⁺": _small("H 0 0 1 0"), "H₂": _small("H 0 0;H 1 0", "0 1 single"), "O₂": _small("O 0 0;O 1 0", "0 1 double"),
         "CO₂": _small("O -1 0;C 0 0;O 1 0", "0 1 double;1 2 double"), "NH₃": _small("N 0 0"), "NH₄⁺": _small("N 0 0 1 -"),
         "H₂O₂": _small("O 0 0;O 1 0", "0 1 single"), "HCO₃⁻": _small("O -0.87 -0.5;C 0 0;O 0 1;O 0.87 -0.5 -1 -", "0 1 single;1 2 double;1 3 single"),
         "Pᵢ": _PHOSPHATE, "PPᵢ": _PYRO}
_OFFERED = ("H₂O", "CO₂", "NH₃", "NH₄⁺", "Pᵢ", "PPᵢ")  # (what's often left out. Never H₂ or O₂: in a cell, two hydrogens go to NAD⁺ or FAD)
_ALSO = {"water": "H₂O", "proton": "H⁺", "hydrogen ion": "H⁺", "hydrogen": "H₂", "oxygen": "O₂", "carbon dioxide": "CO₂", "ammonia": "NH₃",
         "ammonium": "NH₄⁺", "hydrogen peroxide": "H₂O₂", "bicarbonate": "HCO₃⁻", "phosphate": "Pᵢ", "inorganic phosphate": "Pᵢ", "orthophosphate": "Pᵢ",
         "pyrophosphate": "PPᵢ", "diphosphate": "PPᵢ"}


def flat(name) -> str:
    """A name to look for: "H₂O" and "h2o" are the same."""
    return " ".join(name.translate(str.maketrans("₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻−ᵢ", "01234567890123456789+--i")).lower().split())


_SMALL = {**{flat(k): k for k in SMALL}, **_ALSO}


def small(name) -> tuple[str, str] | None:
    """(what it's called, the molecule), for water and the like."""
    known = _SMALL.get(flat(name))
    return (known, SMALL[known]) if known else None


def plain(title) -> str:
    """A molecule's name so that it can be in an equation: no " + " of its own, nor an arrow."""
    return " ".join(_ARROW.sub(" to ", title.replace(" + ", "+")).split()) or "Untitled"


def read(text, known=()) -> tuple[list, list, bool]:
    """(left, right, whether it goes both ways): each side [(how many, a name)]. `known`: names that are there already, one of
    which may start with a number."""
    arrows = list(_ARROW.finditer(text.strip()))
    if not arrows:
        raise ValueError("Put an arrow between the two sides: ->")
    if len(arrows) > 1:
        raise ValueError("One arrow at a time: write each step as a reaction of its own")
    known = {flat(k) for k in known}

    def side(words):
        out = []
        for item in re.split(r"\s+\+\s+", words.strip()):
            item = " ".join(item.split())
            found = None if flat(item) in known else re.fullmatch(r"(\d{1,3})\s+(\S.*)", item)
            if not found and flat(item) not in known and (close := re.fullmatch(r"(\d{1,3})([^\W\d].*)", item)) and (small(close[2]) or flat(close[2]) in known):
                found = close  # (6CO2)
            if not item or re.search(r"(?:^|\s)\+$|^\+(?:\s|$)", item):
                raise ValueError("Something's missing beside a +")
            if found and int(found[1]) == 0:
                raise ValueError(f"None of {found[2]}? Leave it out, then")
            out.append((int(found[1]), found[2]) if found else (1, item))
        if len(out) > MOST:
            raise ValueError(f"That's more than {MOST} on one side")
        return out
    words = text.strip()
    left, right = words[:arrows[0].start()], words[arrows[0].end():]
    if not left.strip() or not right.strip():
        raise ValueError("Something goes on each side of the arrow")
    return side(left), side(right), bool(_BOTH.search(arrows[0][0]))


def written(left, right, both=False) -> str:
    """The other way: [(how many, a name)] each."""
    said = lambda side: " + ".join(f"{n} {name}" if n != 1 else name for n, name in side)  # noqa: E731
    return f"{said(left)} {'⇌' if both else '→'} {said(right)}"


def as_named(name, mol) -> str:
    """NAD⁺ has a charge of +1 in an equation, but not in PubChem, whose drawing has lost an H⁺ from a phosphate: it's put back."""
    if flat(name) not in ("nad+", "nadp+"):
        return mol
    record = unpack(mol)
    lost = [a for a in record["atoms"] if a["el"] == "O" and a["charge"] == -1]
    while lost and Molecule(record).charge < 1:
        lost.pop()["charge"] = 0
    return pack(record)


# --- Whether it's balanced ----------------------------------------------------------------------------------------------

def _counts(mol) -> dict:
    """{element: how many, "charge": …}"""
    made = Molecule(unpack(mol))
    return {**made.counts(), "charge": made.charge}


def difference(left, right) -> dict:
    """{element (or "charge"): how many more the left has}, of [(how many, a molecule)] each."""
    out = {}
    for side, sign in ((left, 1), (right, -1)):
        for n, mol in side:
            for what, many in _counts(mol).items():
                out[what] = out.get(what, 0) + sign * n * many
    return {k: v for k, v in out.items() if v}


def protons(off) -> int:
    """How many H⁺ more the left has, if that's all the two sides differ by; 0 if it isn't."""
    return off["H"] if set(off) == {"H", "charge"} and off["H"] == off["charge"] else 0


def missing(off) -> tuple[str, str, int] | None:
    """(which side, what, how many) of one small molecule would make up the difference."""
    for name, mol in ((name, SMALL[name]) for name in _OFFERED):
        one = {k: v for k, v in _counts(mol).items() if v}
        if set(one) == set(off):
            times = {Fraction(off[k], one[k]) for k in one}
            if len(times) == 1 and (n := times.pop()).denominator == 1 and abs(n) <= MOST_N:
                return ("right" if n > 0 else "left"), name, abs(int(n))
    return None


def solved(left, right) -> list[int] | None:
    """The smallest numbers that balance them (the left's, then the right's), H⁺ aside if they can't be otherwise. None if there are
    none, or more than one way to."""
    made = [(1, _counts(m)) for m in left] + [(-1, _counts(m)) for m in right]
    elements = {k for _s, c in made for k in c}
    exact = [[Fraction(s * c.get(k, 0)) for s, c in made] for k in elements]
    # (an H⁺ gained or lost changes the hydrogens and the charge alike: their difference stays)
    apart = [row for k, row in zip(elements, exact) if k not in ("H", "charge")] + [[Fraction(s * (c.get("H", 0) - c["charge"])) for s, c in made]]
    return _smallest(exact) or _smallest(apart)


def _smallest(rows) -> list[int] | None:
    """The one line of whole numbers, all above 0, that every row times it is nothing."""
    rows, wide, pivots = [r[:] for r in rows], len(rows[0]), []
    for column in range(wide):
        at = next((i for i in range(len(pivots), len(rows)) if rows[i][column]), None)
        if at is None:
            continue
        top = len(pivots)
        rows[top], rows[at] = rows[at], rows[top]
        rows[top] = [v / rows[top][column] for v in rows[top]]
        for i, row in enumerate(rows):
            if i != top and row[column]:
                rows[i] = [v - row[column] * w for v, w in zip(row, rows[top])]
        pivots.append(column)
    free = [c for c in range(wide) if c not in pivots]
    if len(free) != 1:
        return None
    numbers = [Fraction(0)] * wide
    numbers[free[0]] = Fraction(1)
    for i, column in enumerate(pivots):
        numbers[column] = -rows[i][free[0]]
    if any(v <= 0 for v in numbers):
        return None
    times = math.lcm(*(v.denominator for v in numbers))
    whole = [int(v * times) for v in numbers]
    whole = [v // math.gcd(*whole) for v in whole]
    return whole if max(whole) <= MOST_N else None


def said(off, ph=None) -> str:
    """"Balanced", or what's more on which side. `ph`: what its molecules are drawn at, when an H⁺ over is the reaction's own."""
    if ph is not None and (n := protons(off)):
        return f"At pH {ph:g} it {'gives off' if n > 0 else 'takes up'} {abs(n)} H⁺: add {'it' if abs(n) == 1 else 'them'} on the {'right' if n > 0 else 'left'}, and it's balanced"
    if not off:
        return "Balanced: the same atoms and the same charge on each side"
    if n := protons(off):
        return f"Balanced, but for {abs(n)} H⁺ extra on the {'left' if n > 0 else 'right'}. An acid can be drawn with its H⁺ or without, and which it is depends on the pH"
    parts = {"left": [], "right": []}
    for what, many in sorted(off.items(), key=lambda i: ("CHNOPS".find(i[0]) % 99, i[0])):
        if what != "charge":
            parts["left" if many > 0 else "right"].append(f"{abs(many)} {what}")
    words = [f"the {side} has {_listed(some)} more" for side, some in parts.items() if some]
    if charge := off.get("charge"):
        words.append(f"the charge is {abs(charge)} higher on the {'left' if charge > 0 else 'right'}")
    return "Not balanced: " + "; ".join(words)


def carried(off) -> str:
    """Two hydrogens (or four…), and nothing else: something has to carry them."""
    return "In a cell, hydrogens like these are often carried by NAD⁺ (it becomes NADH + H⁺) or FAD (it becomes FADH₂)" \
        if set(off) == {"H"} and off["H"] % 2 == 0 else ""


def _listed(some) -> str:
    return some[0] if len(some) == 1 else ", ".join(some[:-1]) + " and " + some[-1]


def links(left, right) -> list[tuple[str, int, int]]:
    """The links there are more or fewer of after than before: [(its name, before, after)]."""
    count = [{}, {}]
    for at, side in enumerate((left, right)):
        for n, mol in side:
            for link in Molecule(unpack(mol)).links():
                count[at][link["name"]] = count[at].get(link["name"], 0) + n
    return [(name, count[0].get(name, 0), count[1].get(name, 0)) for name in sorted({*count[0], *count[1]}) if count[0].get(name, 0) != count[1].get(name, 0)]


def at_ph(title, mol, ph) -> str:
    """A molecule in the form it has at a pH. (What's named for its form, NH₃ or H₂O, stays as it's named.)"""
    return mol if title in SMALL and title not in ("Pᵢ", "PPᵢ") else pack(forms(mol).at(ph))


def shown(entry) -> dict:
    """A kept one, with its molecules in the form they have at its pH, if it has one."""
    if entry.get("ph") is None:
        return entry
    return {**entry, **{side: [{**s, "mol": at_ph(s["title"], s["mol"], entry["ph"])} for s in entry[side]] for side in ("left", "right")}}


def sides(entry) -> tuple[list, list]:
    """A kept one's, as the above want them: [(how many, a molecule)]."""
    entry = shown(entry)
    return tuple([(s["n"], s["mol"]) for s in entry[side]] for side in ("left", "right"))

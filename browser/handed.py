# Which way round a molecule is: R or S at a center, E or Z at a double bond, by the Cahn–Ingold–Prelog rules. No Qt.
#
# What's joined to a center is ranked by atomic number, going outward a step at a time till two differ, then by mass (rules 1a and
# 2). What only differs by the labels of its own centers (rules 3 to 5: the middle of some symmetrical sugars) isn't ranked, and so
# gets no label rather than a wrong one. Only carbon's centers are named. Checked against PubChem's names (tests/labels.json).

import functools
import math

from .molecule import COVALENT, WEIGHTS, Molecule, pack, unpack

NUMBERS = {el: n for n, el in enumerate(WEIGHTS, 1)}
MOST = 6000  # (steps outward, all told, before it's given up)
_GHOST = -1  # (a stand-in for what's at the other end of a double bond, or for closing a ring)


def _ranked(made, center, around, back=None) -> list | None:
    """`around` (atoms, or "H" or None for a pair of electrons), the first to come first. None if two of them are alike."""
    for heavy in (False, True):
        order = _by(made, center, around, back, heavy)
        if order is not None:
            return order
    return None


def _by(made, center, around, back, heavy):
    atoms = made.atoms

    def key(node):
        atom = node[0]
        if atom is None:
            return (0, 0)
        if atom == "H":
            return (1, WEIGHTS["H"] if heavy else 0)
        a = atoms[atom]
        return (NUMBERS[a["el"]], (a["iso"] or WEIGHTS[a["el"]]) if heavy else 0)

    def onward(node):
        """[(atom, the way here)] from it: a double bond's other end again, as a ghost, and a ring's first atom too."""
        atom, way = node
        if atom in (None, "H") or way is _GHOST:
            return [(None, _GHOST)] * (3 if way is _GHOST and atom is not None else 0)
        if atoms[atom]["el"] == "H" and len(made.near[atom]) < 2:
            return []
        out, ring = [], []
        for other, bond in made.near[atom]:
            kind = made.bonds[bond]["type"]
            if kind not in COVALENT:
                continue
            extra = {"double": 1, "triple": 2}.get(kind, 0)
            if kind == "aromatic":
                ring.append(other)
            if other in way:
                out += [(other, _GHOST)] * (extra + (other != way[-1]))
            else:
                out += [(other, (*way, atom))] + [(other, _GHOST)] * extra
        if ring and atoms[atom]["el"] not in ("O", "S") and not (atoms[atom]["el"] == "N" and len(made.near[atom]) > 2):
            out.append((max(ring, key=lambda o: NUMBERS[atoms[o]["el"]]), _GHOST))
        out += [("H", way)] * made.hydrogens(atom)
        return out + [(None, _GHOST)] * (3 - len(out))
    way = (center,) if back is None else (back, center)
    branches = [[[(a, way)]] for a in around]  # (for each: its atoms so far out, in groups that are alike, the first to come first)
    ranks = [(key(b[0][0]),) for b in branches]
    steps = 0
    while len(set(ranks)) < len(ranks):
        alive, tied = False, [i for i, r in enumerate(ranks) if ranks.count(r) > 1]
        for i in tied:  # (what's told apart already needs no going further)
            groups = branches[i]
            new, said = [], []
            for group in groups:
                sets = []
                for node in group:
                    some = sorted(((key(n), n) for n in onward(node)), key=lambda p: p[0], reverse=True)
                    steps += len(some)
                    sets.append((tuple(k for k, _n in some), some))
                sets.sort(key=lambda p: p[0], reverse=True)
                said.append(tuple(k for k, _s in sets))
                for have in dict.fromkeys(k for k, _s in sets):
                    pool = {}
                    for k, some in sets:
                        if k == have:
                            for one, node in some:
                                pool.setdefault(one, []).append(node)
                    new += [pool[one] for one in sorted(pool, reverse=True)]
            branches[i] = new
            ranks[i] = (*ranks[i], tuple(said))
            alive = alive or bool(new)
        if not alive or steps > MOST:
            break
    if len(set(ranks)) < len(ranks):
        return None
    return [a for _r, a in sorted(zip(ranks, around), key=lambda p: p[0], reverse=True)]


def _det(a, b, c, d) -> float:
    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = ([p[k] - d[k] for k in range(3)] for p in (a, b, c))
    return ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)


def centers(made) -> dict:
    """{a carbon with four different things on it: "R", "S", or "" if the drawing doesn't say which}"""
    out = {}
    for i, atom in enumerate(made.atoms):
        if atom["el"] != "C" or atom["charge"]:
            continue
        near = [(o, made.bonds[b]) for o, b in made.near[i] if made.bonds[b]["type"] in COVALENT]
        water = made.hydrogens(i)
        if len(near) + water != 4 or water > 1 or any(b["type"] in ("double", "triple", "aromatic") for _o, b in near):
            continue
        order = _ranked(made, i, [o for o, _b in near] + ["H"] * water)
        if order is None:
            continue
        up = {o: {"wedge": 1.0, "hash": -1.0}[b["type"]] for o, b in near if b["a"] == i and b["type"] in ("wedge", "hash")}
        if not up or any(b["type"] == "wavy" and b["a"] == i for _o, b in near):
            out[i] = ""
            continue
        spots, lean = {}, sum(up.values())
        for o, _b in near:
            x, y = made.atoms[o]["x"] - atom["x"], made.atoms[o]["y"] - atom["y"]
            long = math.hypot(x, y) or 1.0
            spots[o] = (x / long, y / long, up.get(o, 0.0))
        if water:  # (behind what comes toward you, where there's room)
            spots["H"] = (-0.4 * sum(s[0] for s in spots.values()), -0.4 * sum(s[1] for s in spots.values()), -math.copysign(1.0, lean) if lean else 0.0)
        turned = _det(*(spots[o] for o in order))
        out[i] = "" if abs(turned) < 1e-3 else "S" if turned > 0 else "R"
    return out


def doubles(made) -> dict:
    """{a double bond with two ways it could be: "E", "Z", or "" if the drawing doesn't say which}"""
    out = {}
    for i, bond in enumerate(made.bonds):
        if bond["type"] != "double" or made.ring(i, 7):
            continue
        firsts, sure = [], True
        for end, other in ((bond["a"], bond["b"]), (bond["b"], bond["a"])):
            atom, water = made.atoms[end], made.hydrogens(end)
            near = [(o, made.bonds[b]) for o, b in made.near[end] if o != other and made.bonds[b]["type"] in COVALENT]
            full = {"C": 2, "N": 1}.get(atom["el"], 0) + (atom["el"] == "N" and atom["charge"] == 1)
            if not near or len(near) + water != full or water > 1 or atom["el"] == "N" and water or any(b["type"] in ("double", "triple") for _o, b in near):
                break
            some = [o for o, _b in near] + ["H"] * water + [None] * (2 - full)
            order = _ranked(made, end, some, other)
            if order is None:
                break
            sure = sure and not any(b["type"] == "wavy" for _o, b in near)
            x, y = made.atoms[other]["x"] - atom["x"], made.atoms[other]["y"] - atom["y"]
            side = {o: x * (made.atoms[o]["y"] - atom["y"]) - y * (made.atoms[o]["x"] - atom["x"]) for o, _b in near}
            level = 0.05 * (x * x + y * y)
            sides = list(side.values())
            sure = sure and all(abs(s) > level for s in sides) and (len(sides) < 2 or sides[0] * sides[1] < 0)
            first = order[0] if order[0] in side else next(iter(side))
            firsts.append(side[first] * (1 if order[0] in side else -1))
        else:
            # (seen from its two ends, so what's on the same side has the opposite sign)
            out[i] = "" if not sure else "Z" if firsts[0] * firsts[1] < 0 else "E"
    return out


@functools.lru_cache(maxsize=512)
def _labels(mol):
    made = Molecule(unpack(mol))
    return centers(made), doubles(made)


def labels(record) -> tuple[dict, dict]:
    """(its centers, its double bonds), remembered: a page is made again at each change to it."""
    found = _labels(pack({**record, "arrows": []})) if record["atoms"] else ({}, {})
    return dict(found[0]), dict(found[1])


def said(found) -> str:
    """"1 R · 3 S · 1 Z", and how many aren't said."""
    both = [*found[0].values(), *found[1].values()]
    parts = [f"{both.count(k)} {k}" for k in "RSEZ" if k in both]
    return " · ".join(parts + ([f"{both.count('')} not drawn either way"] if "" in both else []))


def any_said(made) -> str:
    found = labels(made.record)
    return f"centers and double bonds: {said(found)}" if any(found) else ""

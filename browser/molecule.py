# A molecule: its atoms and bonds, and what follows from them: hydrogens, formula, mass, charge, and what each link between its
# parts is called. No Qt, and nothing guessed: a link's name comes from the atoms it joins, never from what somebody called it.
#
# A record is {"atoms": [{"el", "x", "y", "charge", "h", "iso"}], "bonds": [{"a", "b", "type"}]}. "h" is None where the usual rules
# give the hydrogens (they aren't atoms here), or how many there are where they don't. "iso" is a mass number, or 0. y goes up.
#
# Checked against PubChem's own formulas and weights (tests/pubchem.json). It doesn't know 3D shapes, or what reacts with what.

import math
import re

from .refused import Refused

MOST_ATOMS = 2000
# (type: what it's called, how many of an atom's bonds it takes up)
BONDS = {"single": ("Single", 1), "double": ("Double", 2), "triple": ("Triple", 3), "aromatic": ("Aromatic", 1.5),
         "wedge": ("Wedge (toward you)", 1), "hash": ("Dash (away from you)", 1), "wavy": ("Wavy (either way)", 1),
         "ionic": ("Ionic", 0), "coordinate": ("Coordinate (dative)", 0), "hydrogen": ("Hydrogen bond", 0),
         "partial": ("Partial (forming or breaking)", 0), "hydrophobic": ("Hydrophobic contact", 0), "vdw": ("Van der Waals contact", 0),
         "stacking": ("Pi stacking", 0), "cation-pi": ("Cation–pi", 0)}
COVALENT = ("single", "double", "triple", "aromatic", "wedge", "hash", "wavy")
UNSAID = ("ionic", "partial", "hydrophobic", "vdw", "stacking", "cation-pi")  # (what no molecule file can say)
TO_RINGS = ("stacking", "cation-pi")  # (it's a ring's middle that they go to, not the atom of it they're kept with)
PLAIN = ("single", "wedge", "hash", "wavy")
DIRECTED = ("wedge", "hash", "coordinate")  # (from its first atom to its second: the point of a wedge, who gives the electrons)

NAMES = {"H": "Hydrogen", "C": "Carbon", "N": "Nitrogen", "O": "Oxygen", "S": "Sulfur", "P": "Phosphorus", "F": "Fluorine", "Cl": "Chlorine", "Br": "Bromine", "I": "Iodine",
         "Fe": "Iron", "Mg": "Magnesium", "Zn": "Zinc", "Ca": "Calcium", "Na": "Sodium", "K": "Potassium", "Se": "Selenium", "Cu": "Copper", "Mn": "Manganese", "Co": "Cobalt"}

# Standard atomic weights, from PubChem's periodic table (pubchem.ncbi.nlm.nih.gov/periodic-table), December 2026
WEIGHTS = {symbol: float(weight) for symbol, weight in (item.split(":") for item in (
    "H:1.008 He:4.0026 Li:7 Be:9.01218 B:10.81 C:12.011 N:14.007 O:15.999 F:18.9984 Ne:20.18 Na:22.9898 Mg:24.305 Al:26.9815 "
    "Si:28.085 P:30.9738 S:32.07 Cl:35.45 Ar:39.9 K:39.0983 Ca:40.08 Sc:44.9559 Ti:47.867 V:50.9415 Cr:51.996 Mn:54.938 "
    "Fe:55.84 Co:58.9332 Ni:58.693 Cu:63.55 Zn:65.4 Ga:69.723 Ge:72.63 As:74.9216 Se:78.97 Br:79.9 Kr:83.8 Rb:85.468 Sr:87.62 "
    "Y:88.9058 Zr:91.22 Nb:92.9064 Mo:95.95 Tc:96.9064 Ru:101.1 Rh:102.906 Pd:106.42 Ag:107.868 Cd:112.41 In:114.818 "
    "Sn:118.71 Sb:121.76 Te:127.6 I:126.904 Xe:131.29 Cs:132.905 Ba:137.33 La:138.905 Ce:140.116 Pr:140.908 Nd:144.24 "
    "Pm:144.913 Sm:150.4 Eu:151.964 Gd:157.25 Tb:158.925 Dy:162.5 Ho:164.93 Er:167.26 Tm:168.934 Yb:173.05 Lu:174.967 "
    "Hf:178.49 Ta:180.948 W:183.84 Re:186.207 Os:190.2 Ir:192.22 Pt:195.08 Au:196.967 Hg:200.59 Tl:204.383 Pb:207 Bi:208.98 "
    "Po:208.982 At:209.987 Rn:222.018 Fr:223.02 Ra:226.025 Ac:227.028 Th:232.038 Pa:231.036 U:238.029 Np:237.048 Pu:244.064 "
    "Am:243.061 Cm:247.07 Bk:247.07 Cf:251.08 Es:252.083 Fm:257.095 Md:258.098 No:259.101 Lr:266.12 Rf:267.122 Db:268.126 "
    "Sg:269.128 Bh:270.133 Hs:271.137 Mt:278.157 Ds:282.166 Rg:282.17 Cn:286.179 Nh:286.183 Fl:291.195 Mc:286.19 Lv:293.205 "
    "Ts:294.211 Og:295.216 ").split())}
ISOTOPES = {("H", 2): 2.014102, ("H", 3): 3.016049, ("C", 13): 13.003355, ("C", 14): 14.003242, ("N", 15): 15.000109, ("O", 17): 16.999132,
            ("O", 18): 17.999160, ("P", 32): 31.973908, ("P", 33): 32.971726, ("S", 35): 34.969032, ("I", 125): 124.904630, ("I", 131): 130.906126}
_OUTER = {"H": 1, "B": 3, "C": 4, "N": 5, "O": 6, "F": 7, "Si": 4, "P": 5, "S": 6, "Cl": 7, "Se": 6, "Br": 7, "I": 7}  # (electrons to bond with)
_VALENCES = {"H": (1,), "B": (3,), "C": (4,), "N": (3,), "O": (2,), "F": (1,), "Si": (4,), "P": (3, 5), "S": (2, 4, 6), "Cl": (1, 3, 5, 7), "Se": (2, 4, 6),
             "Br": (1, 3, 5, 7), "I": (1, 3, 5, 7)}


def valences(el, charge) -> tuple:
    """How many bonds it can have ((): not one there's a rule for, a metal say)."""
    if el in ("C", "Si", "H"):
        change = -abs(charge)
    elif el == "B":
        change = -charge
    else:
        change = charge
    return tuple(v + change for v in _VALENCES.get(el, ()) if v + change >= 0)


def _by_turns(bonds, must, may) -> set:
    """The atoms in pairs, along those bonds, with the fewest left out: of the ones that `must` first, then of the ones that `may`.
    (Edmonds' way, a longest matching: each atom that's left looks for a path of pairs to turn over that lets it in.)"""
    near = {i: [] for i in sorted(must | may)}
    for b in bonds:
        if b["a"] in near and b["b"] in near:
            near[b["a"]].append(b["b"])
            near[b["b"]].append(b["a"])
    pair = {}
    for i in (*sorted(must), *sorted(may)):  # (most are paired at once)
        if i not in pair and (o := next((o for o in near[i] if o not in pair), None)) is not None:
            pair[i], pair[o] = o, i
    for i in (*sorted(must), *sorted(may)):
        if i not in pair:
            _let_in(i, near, pair, may if i in must else ())
    return set(pair)


def _let_in(root, near, pair, instead_of):
    """`root` paired, by turning over the pairs on a path from it; or in the place of one of `instead_of`."""
    came, base, seen, look, spare = {}, {}, {root}, [root], None
    its = lambda i: base.get(i, i)  # noqa: E731  (an odd ring is as one atom, where the path came into it)

    def turn(i):
        while i is not None:
            before = came[i]
            on = pair.get(before)
            pair[i], pair[before] = before, i
            i = on

    def ring_from(a, b):
        above, i = set(), a
        while True:
            i = its(i)
            above.add(i)
            if i not in pair:
                break
            i = came[pair[i]]
        i = its(b)
        while i not in above:
            i = its(came[pair[i]])
        inside = set()
        for one, other in ((a, b), (b, a)):
            while its(one) != i:
                inside |= {its(one), its(pair[one])}
                came[one] = other
                other = pair[one]
                one = came[other]
        for n in near:
            if its(n) in inside:
                base[n] = i
                if n not in seen:
                    seen.add(n)
                    look.append(n)
    while look:
        i = look.pop(0)
        if i in instead_of and i in pair and spare is None:
            spare = i
        for o in near[i]:
            if its(i) == its(o) or pair.get(i) == o:
                continue
            if o == root or o in pair and pair[o] in came:
                ring_from(i, o)
            elif o not in came:
                came[o] = i
                if o not in pair:
                    return turn(o)
                seen.add(pair[o])
                look.append(pair[o])
    if spare is not None:
        turn(pair.pop(spare))


class Molecule:
    """A record, with what's asked of it worked out."""

    def __init__(self, record):
        self.record, self.atoms, self.bonds = record, record["atoms"], record["bonds"]
        self.near = [[] for _ in self.atoms]  # [[(the other atom, which bond)]]
        self._at = None
        for i, bond in enumerate(self.bonds):
            self.near[bond["a"]].append((bond["b"], i))
            self.near[bond["b"]].append((bond["a"], i))

    def used(self, i) -> int:
        """How many bonds it has, a double one as two. (Of a ring's aromatic ones, one is its double, if it has one.)"""
        return math.floor(sum(1 if self.bonds[b]["type"] == "aromatic" else BONDS[self.bonds[b]["type"]][1] for _other, b in self.near[i])) + (i in self._doubled())

    def _doubled(self) -> frozenset:
        """The atoms a double bond is at, if the aromatic bonds are drawn as single and double by turns: every carbon, and as many of the
        others as can. (The N left over in pyrrole has an H; the O of furan and the S of thiophene never have one.)"""
        if self._at is None:  # (once: a molecule that's changed is another Molecule)
            ringed = [b for b in self.bonds if b["type"] == "aromatic"]
            self._at = frozenset(_by_turns(ringed, *self._can_double(ringed)))
        return self._at

    def _can_double(self, ringed) -> tuple[set, set]:
        """(the atoms that must have a double bond, those that may)."""
        must, may = set(), set()
        for i in {e for b in ringed for e in (b["a"], b["b"])}:
            atom = self.atoms[i]
            plain = sum(1 if self.bonds[b]["type"] == "aromatic" else BONDS[self.bonds[b]["type"]][1] for _o, b in self.near[i]) + (atom["h"] or 0)
            if plain + 1 > min(valences(atom["el"], atom["charge"]), default=0):
                continue
            if (atom["el"], atom["charge"]) in (("C", 0), ("N", 1)):
                must.add(i)
            elif (atom["el"], atom["charge"]) in (("N", 0), ("P", 0), ("O", 1), ("S", 1)):
                may.add(i)
        return must, may

    def hydrogens(self, i) -> int:
        atom = self.atoms[i]
        if atom["h"] is not None:
            return atom["h"]
        used = self.used(i)
        return next((v - used for v in valences(atom["el"], atom["charge"]) if v >= used), 0)

    def wrong(self) -> list[int]:
        """Atoms with more bonds than they can have."""
        out = []
        for i, atom in enumerate(self.atoms):
            can = valences(atom["el"], atom["charge"])
            if atom["el"] in _VALENCES and self.used(i) + (atom["h"] or 0) > max(can, default=0):
                out.append(i)
        return out

    def unshared(self, i) -> int:
        """How many of its outer electrons aren't in a bond: two for each lone pair."""
        atom = self.atoms[i]
        if atom["el"] not in _OUTER:
            return 0
        left = _OUTER[atom["el"]] - atom["charge"] - self.used(i) - self.hydrogens(i)
        if left % 2 and sum(self.bonds[b]["type"] == "aromatic" for _o, b in self.near[i]) == 2:
            left += 1  # (its pair is in the ring's: a pyrrole's N)
        return max(0, left - 2 * sum(self.bonds[b]["type"] == "coordinate" and self.bonds[b]["a"] == i for _o, b in self.near[i]))

    @property
    def charge(self) -> int:
        return sum(a["charge"] for a in self.atoms)

    def counts(self) -> dict:
        out = {}
        for i, atom in enumerate(self.atoms):
            out[atom["el"]] = out.get(atom["el"], 0) + 1
            if h := self.hydrogens(i):
                out["H"] = out.get("H", 0) + h
        return out

    def formula(self) -> str:
        """In Hill's order (carbon, hydrogen, then by letter), with its charge."""
        counts = self.counts()
        first = [e for e in ("C", "H") if e in counts] if "C" in counts else []
        said = "".join(e + (str(counts[e]) if counts[e] > 1 else "") for e in first + sorted(set(counts) - set(first)))
        charge = self.charge
        return said + (f"{abs(charge) if abs(charge) > 1 else ''}{'+' if charge > 0 else '-'}" if charge else "")

    def weight(self) -> float:
        return sum(ISOTOPES.get((a["el"], a["iso"]), a["iso"] or WEIGHTS[a["el"]]) + self.hydrogens(i) * WEIGHTS["H"] for i, a in enumerate(self.atoms))

    # --- What's joined how ----------------------------------------------------------------------------------

    def _to(self, i, el="", types=COVALENT) -> list[tuple[int, int]]:
        """What it's bonded to: [(which atom, which bond)]."""
        return [(o, b) for o, b in self.near[i] if self.bonds[b]["type"] in types and (not el or self.atoms[o]["el"] == el)]

    def ring(self, bond, most=8) -> list[int]:
        """The atoms of the smallest ring that bond is in ([] if it's in none)."""
        start, end = self.bonds[bond]["a"], self.bonds[bond]["b"]
        came, look = {start: None}, [start]
        for _step in range(most - 1):
            on = []
            for i in look:
                for o, b in self._to(i):
                    if b != bond and o not in came:
                        came[o] = i
                        on.append(o)
            if end in came:
                path = [end]
                while came[path[-1]] is not None:
                    path.append(came[path[-1]])
                return path
            look = on
        return []

    def _acyl(self, i) -> bool:
        return self.atoms[i]["el"] == "C" and bool(self._to(i, "O", ("double",)))

    def _flat(self, ring) -> bool:
        """An aromatic-like ring (a base of DNA, say): what's in it isn't a link between two parts."""
        return bool(ring) and all(self.atoms[i]["el"] in ("N", "O", "S") or self._to(i, types=("double", "aromatic")) for i in ring)

    def flat_ring(self, i) -> list[int]:
        """The flat ring that atom's in, in order round it ([] if it's in none): the smaller, of two."""
        rings = [ring for _o, b in self._to(i) if len(ring := self.ring(b, 6)) in (5, 6) and self._flat(ring)]
        return min(rings, key=len, default=[])

    def _anomeric(self, i, link) -> bool:
        """A sugar's carbon that its links are made from: bonded to its ring's oxygen, and by `link` to what's outside the ring."""
        if self.atoms[i]["el"] != "C" or self._to(i, types=("double", "triple", "aromatic")):
            return False
        for o, b in self._to(i, "O", PLAIN):
            ring = self.ring(b, 6) if b != link else []
            if len(ring) in (5, 6) and link not in {n for a in ring for x, n in self.near[a] if x in ring} and \
                    [self.atoms[a]["el"] for a in ring].count("C") == len(ring) - 1 and \
                    not any(self._to(a, types=("double", "aromatic")) for a in ring) and \
                    sum(bool([x for x, _ in self._to(a) if self.atoms[x]["el"] in ("O", "N") and x not in ring]) for a in ring) >= 2:
                return True
        return False

    def links(self) -> list[dict]:
        """The links between its parts: [{"name", "bonds"}], each bond in one at most, by what the atoms are."""
        found, taken = [], set()

        def say(name, *bonds):
            if not taken & set(bonds):
                taken.update(bonds)
                found.append({"name": name, "bonds": sorted(bonds)})
        el = [a["el"] for a in self.atoms]
        plain = [(i, b["a"], b["b"]) for i, b in enumerate(self.bonds) if b["type"] in PLAIN]
        either = lambda a, b, x, y: (a, b) if (el[a], el[b]) == (x, y) else (b, a) if (el[b], el[a]) == (x, y) else None  # noqa: E731
        for i, a, b in plain:
            if el[a] == el[b] == "S":
                say("disulfide", i)
        # Phosphorus: what's on the other side of each of its oxygens
        for p in (i for i, e in enumerate(el) if e == "P"):
            esters = []
            for o, b in self._to(p, "O", PLAIN):
                for other, b2 in self._to(o, types=PLAIN):
                    if other == p:
                        continue
                    if el[other] == "P":
                        say("phosphoanhydride", b, b2)
                    elif self._acyl(other):
                        say("acyl phosphate", b, b2)
                    elif el[other] == "C":
                        esters.append((b, b2))
            if len(esters) == 2:
                say("phosphodiester", *esters[0], *esters[1])
            else:
                for pair in esters:
                    say("phosphoester" if len(esters) == 1 else "phosphotriester", *pair)
            for _n, b in self._to(p, "N", PLAIN):
                say("phosphoramidate", b)
        for i, a, b in plain:
            if pair := either(a, b, "C", "N"):
                c, n = pair
                if self._acyl(c) and not self._flat(self.ring(i)):
                    others = [x for x, _ in self._to(c, "N") if x != n]
                    if others or self._to(c, "O", PLAIN):
                        say("urea" if others else "carbamate", i)
                    else:
                        # (a peptide bond: from the carbon next to one amino acid's nitrogen to the next one's own nitrogen)
                        before = any(self._to(x, "N", PLAIN) for x, _ in self._to(c, "C", PLAIN))
                        after = any(self._acyl(y) for x, _ in self._to(n, "C", PLAIN) if x != c for y, _ in self._to(x, "C", PLAIN))
                        if self.ring(i):
                            say("lactam", i)
                        elif len(self._to(n, "C")) > 1:
                            say("peptide" if before and after else "amide", i)
                        else:
                            say("amide", i)
                elif self._anomeric(c, i) and not self._to(n, "H"):
                    say("N-glycosidic", i)
        for middle in (i for i, e in enumerate(el) if e in ("O", "S")):
            sides = self._to(middle, "C", PLAIN)
            if len(sides) != 2 or len(self._to(middle)) != 2:
                continue
            (c1, b1), (c2, b2) = sides
            what, acyl = el[middle], [self._acyl(c1), self._acyl(c2)]
            ring = self.ring(b1)
            if self._flat(ring) and middle in ring:
                continue
            if all(acyl):
                say("anhydride" if what == "O" else "thioanhydride", b1, b2)
            elif any(acyl):
                say("ester" if what == "O" else "thioester", b1, b2)
            elif self._anomeric(c1, b1) or self._anomeric(c2, b2):
                say(f"{what}-glycosidic", b1, b2)
            elif not (what == "O" and any(self._sugar_ring(b) for b in (b1, b2))):
                say("ether" if what == "O" else "thioether", b1, b2)
        for i, bond in enumerate(self.bonds):
            if bond["type"] == "double" and (pair := either(bond["a"], bond["b"], "C", "N")) and not self.ring(i) and not self.atoms[pair[1]]["charge"] \
                    and len(self._to(pair[0], "N")) == 1:
                say("imine (Schiff base)", i)
        return found

    def _sugar_ring(self, bond) -> bool:
        ring = self.ring(bond, 6)
        return len(ring) in (5, 6) and [self.atoms[a]["el"] for a in ring].count("O") == 1 and \
            not any(self._to(a, types=("double", "aromatic")) for a in ring)

    def described(self) -> list[str]:
        """Its links and its other kinds of bonds, counted: "2 peptide bonds"."""
        names = [k["name"] for k in self.links()]
        out = [f"{names.count(n)} {n}{'' if n.endswith(('ether', 'anhydride', 'ester', 'phosphate', 'amidate', 'amate', 'base)')) else ' bond'}"
               f"{'s' if names.count(n) > 1 else ''}" for n in dict.fromkeys(names)]
        types = [b["type"] for b in self.bonds]
        said = {"ionic": "ionic bond", "coordinate": "coordinate bond", "hydrogen": "hydrogen bond", "partial": "partial bond",
                "hydrophobic": "hydrophobic contact", "vdw": "van der Waals contact", "stacking": "pi stacking contact",
                "cation-pi": "cation–pi contact"}
        return out + [f"{types.count(t)} {w}{'s' if types.count(t) > 1 else ''}" for t, w in said.items() if t in types]


# --- Curved arrows -------------------------------------------------------------------------------------------------

_ORDER = {**dict.fromkeys(PLAIN, 1), "double": 2, "triple": 3}


def pushed(record) -> tuple[dict | None, str]:
    """What its curved arrows make of it, each moving a pair of electrons: (the molecule after, ""), or (None, why not).

    A pair leaving a bond, or an atom's own, and going to an atom or a bond, only changes who has them. So the bonds and the charges
    after are counted, not looked up, and whether it happens at all isn't said."""
    made, atoms, bonds = Molecule(record), record["atoms"], record["bonds"]
    order, charge, gives = {}, [0] * len(atoms), [0] * len(atoms)
    join = lambda a, b, by: order.__setitem__(frozenset((a, b)), order.get(frozenset((a, b)), 0) + by)  # noqa: E731
    name = lambda i: NAMES.get(atoms[i]["el"], atoms[i]["el"]).lower()  # noqa: E731
    for (kind, n), (into, m) in record.get("arrows", ()):
        if kind == "a":
            gives[n] += 2
            if made.unshared(n) < gives[n]:
                return None, f"An arrow starts at a {name(n)} with no pair of electrons to give. Start it from a lone pair or a bond"
            charge[n] += 2
            ends = (n,)
        else:
            ends = bonds[n]["a"], bonds[n]["b"]
            if bonds[n]["type"] not in _ORDER:
                return None, "An arrow starts at a bond that can't give a pair: draw a ring with single and double bonds first"
            join(*ends, -1)
            charge[ends[0]] += 1
            charge[ends[1]] += 1
        if into == "a" and kind == "b" and m in ends:  # (the bond breaks, and that one keeps the pair)
            charge[m] -= 2
            continue
        if into == "a":  # (a new bond, from whichever's nearer)
            two = min(ends, key=lambda e: math.dist((atoms[e]["x"], atoms[e]["y"]), (atoms[m]["x"], atoms[m]["y"]))), m
        else:
            two = bonds[m]["a"], bonds[m]["b"]
            if not set(two) & set(ends):
                return None, "An arrow goes to a bond that its electrons aren't beside"
        join(*two, 1)
        charge[two[0]] -= 1
        charge[two[1]] -= 1
    out, left = [dict(a) for a in atoms], []
    for bond in bonds:
        by = order.pop(frozenset((bond["a"], bond["b"])), 0)
        if by and bond["type"] not in _ORDER and bond["type"] in COVALENT:
            return None, "An arrow goes to an aromatic bond: draw its ring with single and double bonds first"
        now = _ORDER.get(bond["type"], 0) + by
        if not 0 <= now <= 3:
            return None, "A bond would have lost more than it has" if now < 0 else "A bond would be more than triple"
        if now or not by:
            left.append(dict(bond) if not by else {**bond, "type": ("", "single", "double", "triple")[now]})
    broke = [b for b in bonds if not any({b["a"], b["b"]} == {x["a"], x["b"]} for x in left)]
    new = [tuple(pair) for pair, by in order.items() if by > 0]
    for (a, b), by in ((tuple(p), by) for p, by in order.items()):
        if by > 0:
            left.append({"a": a, "b": b, "type": ("", "single", "double", "triple")[min(by, 3)]})
    double = {b[e] for b in left if b["type"] in ("double", "triple") for e in "ab"}
    for bond in left:
        if bond["type"] in ("wedge", "hash") and bond["a"] in double:  # (flat now)
            bond["type"] = "single"
    for i, atom in enumerate(out):
        atom["charge"] += charge[i]
        atom["h"] = None
    after = {"atoms": out, "bonds": left}
    plain = Molecule(after)
    for i, water in [(i, made.hydrogens(i)) for i in range(len(out)) if plain.hydrogens(i) != made.hydrogens(i)]:
        out[i]["h"] = water
    if wrong := Molecule(after).wrong():
        return None, f"That would leave a {name(wrong[0])} with more bonds than it can have: another arrow should take a bond away from it"
    _parted(after, new, [(b["a"], b["b"]) for b in broke])
    return after, ""


def arrows_said(record) -> list[str]:
    """Its curved arrows in words: "from a lone pair on O to C"."""
    atoms, bonds = record["atoms"], record["bonds"]
    name = lambda i: atoms[i]["el"] + ("" if not atoms[i]["charge"] else "+" if atoms[i]["charge"] > 0 else "-")  # noqa: E731

    def end(what, first):
        kind, n = what
        if kind == "b":
            line = {"double": "=", "triple": "≡"}.get(bonds[n]["type"], "–")
            return f"the {name(bonds[n]['a'])}{line}{name(bonds[n]['b'])} bond"
        return f"a lone pair on {name(n)}" if first else name(n)
    return [f"from {end(a, True)} to {end(b, False)}" for a, b in record.get("arrows", ())]


def _parted(record, new, broke):
    """Two that have joined, moved to a bond's length of one another; and two that have come apart, moved away."""
    atoms, bonds = record["atoms"], record["bonds"]
    lengths = sorted(math.dist((atoms[b["a"]]["x"], atoms[b["a"]]["y"]), (atoms[b["b"]]["x"], atoms[b["b"]]["y"])) for b in bonds
                     if tuple(sorted((b["a"], b["b"]))) not in {tuple(sorted(n)) for n in new})
    usual = lengths[len(lengths) // 2] if lengths else 1.0

    def piece(start, but=()) -> set:
        seen, look = {start}, [start]
        while look:
            i = look.pop()
            for b in bonds:
                if i in (b["a"], b["b"]) and {b["a"], b["b"]} != set(but):
                    o = b["b"] if b["a"] == i else b["a"]
                    if o not in seen:
                        seen.add(o)
                        look.append(o)
        return seen
    for pairs, far in ((new, 1.0), (broke, 2.2)):
        for a, b in pairs:
            with_b = piece(b, (a, b))
            if a in with_b:
                continue  # (still joined some other way)
            if len(with_b) > len(atoms) / 2:
                a, b, with_b = b, a, piece(a, (a, b))
            dx, dy = atoms[b]["x"] - atoms[a]["x"], atoms[b]["y"] - atoms[a]["y"]
            by = usual * far / (math.hypot(dx, dy) or 1.0) - 1
            for i in with_b:
                atoms[i]["x"], atoms[i]["y"] = round(atoms[i]["x"] + dx * by, 4), round(atoms[i]["y"] + dy * by, 4)


# --- Reading it from a file ---------------------------------------------------------------------------------------

def checked(record) -> dict | None:
    """A molecule from a file, with nothing in it that isn't what it should be; None if it isn't one."""
    if not isinstance(record, dict) or not isinstance(record.get("atoms"), list) or not isinstance(record.get("bonds"), list):
        return None
    if not 0 < len(record["atoms"]) <= MOST_ATOMS or len(record["bonds"]) > 4 * MOST_ATOMS:
        return None
    whole = lambda v, most: v if type(v) is int and abs(v) <= most else 0  # noqa: E731
    atoms, bonds, seen = [], [], set()
    for a in record["atoms"]:
        if not isinstance(a, dict) or a.get("el") not in WEIGHTS or not all(type(a.get(k)) in (int, float) and abs(a[k]) < 1e4 for k in "xy"):
            return None
        h = a.get("h")
        atoms.append({"el": a["el"], "x": round(float(a["x"]), 4), "y": round(float(a["y"]), 4), "charge": whole(a.get("charge"), 9),
                      "h": h if type(h) is int and 0 <= h <= 9 else None, "iso": max(0, whole(a.get("iso"), 400))})
    for b in record["bonds"]:
        if not isinstance(b, dict) or b.get("type") not in BONDS or not all(type(b.get(k)) is int and 0 <= b[k] < len(atoms) for k in "ab"):
            return None
        pair = frozenset((b["a"], b["b"]))
        if len(pair) == 2 and pair not in seen:
            seen.add(pair)
            bonds.append({"a": b["a"], "b": b["b"], "type": b["type"]})
    out, arrows = {"atoms": atoms, "bonds": bonds}, []
    for given in record.get("arrows") if isinstance(record.get("arrows"), list) else ():
        ends = [tuple(e) for e in given if isinstance(e, (list, tuple)) and len(e) == 2] if isinstance(given, (list, tuple)) else []
        if len(ends) == 2 and ends[0] != ends[1] and tuple(ends) not in arrows and len(arrows) < 60 and \
                all(k in ("a", "b") and type(n) is int and 0 <= n < len(atoms if k == "a" else bonds) for k, n in ends):
            arrows.append(tuple(ends))
    if arrows and len(bonds) == len(record["bonds"]):
        out["arrows"] = arrows  # (where pairs of electrons go: [(from, to)], each ("a", an atom) or ("b", a bond). None: not in it)
    return out


def pack(record) -> str:
    """As one short line, for the file it's kept in: "C 1.2 0.5 0 - 0;…|0 1 single;…"."""
    atoms = ";".join(f"{a['el']} {a['x']:g} {a['y']:g} {a['charge']} {'-' if a['h'] is None else a['h']} {a['iso']}" for a in record["atoms"])
    return atoms + "|" + ";".join(f"{b['a']} {b['b']} {b['type']}" for b in record["bonds"]) + \
        ("|" + ";".join(f"{k}{n} {to}{m}" for (k, n), (to, m) in record["arrows"]) if record.get("arrows") else "")


def unpack(text) -> dict | None:
    """The molecule in such a line, or None if it isn't one."""
    if not isinstance(text, str) or len(text) > 200 * MOST_ATOMS or text.count("|") not in (1, 2):
        return None
    first, last, *arrows = text.split("|")
    try:
        atoms = [dict(zip(("el", "x", "y", "charge", "h", "iso"), (p[0], float(p[1]), float(p[2]), int(p[3]), None if p[4] == "-" else int(p[4]), int(p[5]))))
                 for p in (a.split(" ") for a in first.split(";"))]
        bonds = [{"a": int(p[0]), "b": int(p[1]), "type": p[2]} for p in (b.split(" ") for b in last.split(";") if b)]
        arrows = [[(e[0], int(e[1:])) for e in a.split(" ")] for a in arrows[0].split(";") if a] if arrows else []
    except (ValueError, IndexError):
        return None
    return checked({"atoms": atoms, "bonds": bonds, "arrows": arrows})


_TYPES = {1: "single", 2: "double", 3: "triple", 4: "aromatic", 9: "coordinate", 10: "hydrogen"}
_PUBCHEM = {5: "coordinate", 6: "coordinate", 7: "ionic"}  # (its own list of the bonds a molfile can't say)
_CHARGES = {1: 3, 2: 2, 3: 1, 5: -1, 6: -2, 7: -3}


def from_molfile(text) -> dict:
    """A molecule from a .mol or .sdf file (V2000 or V3000, the first one in it)."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    try:
        atoms, bonds = _v3000(lines) if "V3000" in "".join(lines[3:4]) else _v2000(lines)
    except (ValueError, IndexError, KeyError):
        raise Refused("That file couldn't be read as a molecule") from None
    if not atoms:
        raise Refused("There's no molecule in that file")
    if len(atoms) > MOST_ATOMS:
        raise Refused(f"That's too big to draw ({len(atoms)} atoms)")
    if strange := next((a["el"] for a in atoms if a["el"] not in WEIGHTS), ""):
        raise Refused(f"It has something in it that isn't an element: {strange[:12]}")
    record = checked(_folded(atoms, bonds))
    if record is None:
        raise Refused("That file couldn't be read as a molecule")
    return record


def _atom(el, x, y, charge=0, iso=0):
    el, iso = ("H", {"D": 2, "T": 3}[el]) if el in ("D", "T") else (el, iso)
    return {"el": el, "x": float(x), "y": float(y), "charge": charge, "h": None, "iso": iso}


def _v2000(lines):
    many, joined = int(lines[3][:3]), int(lines[3][3:6])
    atoms, bonds, either = [], [], []
    for row in lines[4:4 + many]:
        el = row[31:34].strip()
        shift = int(row[34:36] or 0)
        atoms.append(_atom(el, row[:10], row[10:20], _CHARGES.get(int(row[36:39] or 0), 0), round(WEIGHTS.get(el, 0)) + shift if shift else 0))
        if (total := int(row[48:51] or 0)):
            atoms[-1]["total"] = 0 if total == 15 else total
    for row in lines[4 + many:4 + many + joined]:
        a, b, kind, way = int(row[:3]), int(row[3:6]), int(row[6:9]), int(row[9:12] or 0)
        if kind == 2 and way == 3:
            either.append(len(bonds))
        bonds.append({"a": a - 1, "b": b - 1, "type": {1: "wedge", 6: "hash", 4: "wavy"}.get(way, "single") if kind == 1 else _TYPES.get(kind, "single")})
    said = False
    for n, row in enumerate(lines[4 + many + joined:]):
        if row.startswith("M  RAD"):
            values = [int(v) for v in row[9:].split()]
            for i, value in zip(values[::2], values[1::2]):
                atoms[i - 1]["lone"] = {2: 1, 1: 2, 3: 2}.get(value, 0)
        elif row.startswith(("M  CHG", "M  ISO")):
            values = [int(v) for v in row[9:].split()]
            if row.startswith("M  CHG") and not said:
                said = True
                for atom in atoms:
                    atom["charge"] = 0
            for i, value in zip(values[::2], values[1::2]):
                atoms[i - 1]["charge" if row.startswith("M  CHG") else "iso"] = value
        elif row.startswith("$$$$"):
            break
        elif "<PUBCHEM_NONSTANDARDBOND>" in row:
            for more in lines[4 + many + joined + n + 1:]:
                if len(parts := more.split()) != 3:
                    break
                a, b, kind = (int(p) for p in parts)
                there = next((x for x in bonds if {x["a"], x["b"]} == {a - 1, b - 1}), None)
                if kind in _PUBCHEM:
                    if there is None:
                        bonds.append(there := {"a": a - 1, "b": b - 1, "type": ""})
                    there["type"] = _PUBCHEM[kind]
    _either(bonds, either)
    return atoms, bonds


def _either(bonds, some):
    """Double bonds that a file says go either way (crossed): a wavy one beside each says the same."""
    for i in some:
        ends = bonds[i]["a"], bonds[i]["b"]
        beside = next(((b, e) for b in bonds if b["type"] == "single" for e in ends if e in (b["a"], b["b"])), None)
        if beside is not None and not any(b["type"] == "wavy" and set(ends) & {b["a"], b["b"]} for b in bonds):
            bond, end = beside
            if bond["b"] == end:
                bond["a"], bond["b"] = bond["b"], bond["a"]
            bond["type"] = "wavy"


def _v3000(lines):
    atoms, bonds, either, where, places = [], [], [], "", {}
    rows = iter(re.sub(r"-\nM  V30 ", "", "\n".join(lines)).split("\n"))
    for row in rows:
        if not row.startswith("M  V30 "):
            if row.startswith("M  END"):
                break
            continue
        parts = row[7:].split()
        if parts[:1] in (["BEGIN"], ["END"]):
            where = parts[1] if parts[0] == "BEGIN" else ""
            continue
        more = dict(p.split("=", 1) for p in parts if "=" in p)
        if where == "ATOM":
            places[parts[0]] = len(atoms)
            atoms.append(_atom(parts[1], parts[2], parts[3], int(more.get("CHG", 0)), int(more.get("MASS", 0))))
            if (total := int(more.get("VAL", 0))):
                atoms[-1]["total"] = max(total, 0)
            atoms[-1]["lone"] = {2: 1, 1: 2, 3: 2}.get(int(more.get("RAD", 0)), 0)
        elif where == "BOND":
            kind, way = int(parts[1]), int(more.get("CFG", 0))
            if kind == 2 and way == 2:
                either.append(len(bonds))
            bonds.append({"a": places[parts[2]], "b": places[parts[3]],
                          "type": {1: "wedge", 3: "hash", 2: "wavy"}.get(way, "single") if kind == 1 else _TYPES.get(kind, "single")})
    _either(bonds, either)
    return atoms, bonds


def _folded(atoms, bonds) -> dict:
    """Hydrogens a file writes out, back into the atoms they're on: but not one that shows which way a bond goes, or a heavy one.
    The rest are as many as the rules give, less what the file says otherwise: how many bonds an atom has in all, or electrons
    left without a partner."""
    whole = Molecule({"atoms": atoms, "bonds": bonds})
    left = [max(0, a["total"] - whole.used(i)) if "total" in a else max(0, whole.hydrogens(i) - a.get("lone", 0)) for i, a in enumerate(atoms)]
    for atom in atoms:
        atom.pop("total", None), atom.pop("lone", None)
    many = {}
    for bond in bonds:
        many[bond["a"]] = many.get(bond["a"], 0) + 1
        many[bond["b"]] = many.get(bond["b"], 0) + 1
    gone, had = set(), {}
    for bond in bonds:
        for h, on in ((bond["a"], bond["b"]), (bond["b"], bond["a"])):
            if atoms[h]["el"] == "H" and not atoms[h]["charge"] and not atoms[h]["iso"] and many[h] == 1 and bond["type"] == "single" and \
                    atoms[on]["el"] != "H":
                gone.add(h)
                had[on] = had.get(on, 0) + 1
    stay = [i for i in range(len(atoms)) if i not in gone]
    at = {i: n for n, i in enumerate(stay)}
    record = {"atoms": [atoms[i] for i in stay], "bonds": [{**b, "a": at[b["a"]], "b": at[b["b"]]} for b in bonds if not {b["a"], b["b"]} & gone]}
    made = Molecule(record)
    for i in stay:
        if made.hydrogens(at[i]) != (many_here := had.get(i, 0) + left[i]):
            atoms[i]["h"] = many_here
    return record


def to_molfile(record, name="") -> str:
    """As a .mol file, for ChemDraw and the rest. V3000 where it has coordinate or hydrogen bonds, which V2000 can't say. (Ionic
    bonds, partial ones and contacts are in no such file: their atoms and charges are.)"""
    made, atoms = Molecule(record), record["atoms"]
    # (a count of hydrogens the rules wouldn't give is said as how many bonds the atom has in all)
    total = [made.used(i) + a["h"] if a["h"] is not None else None for i, a in enumerate(atoms)]
    bonds = [b for b in record["bonds"] if b["type"] in (*COVALENT, "coordinate", "hydrogen")]
    code = {name: n for n, name in _TYPES.items()}
    head = [" ".join(name.split())[:80], "  Eclipse", ""]
    if len(atoms) < 1000 and len(bonds) < 1000 and all(b["type"] in COVALENT for b in bonds):
        way = {"wedge": 1, "hash": 6, "wavy": 4}
        rows = [f"{len(atoms):3}{len(bonds):3}  0  0  0  0  0  0  0  0999 V2000"]
        rows += [f"{a['x']:10.4f}{a['y']:10.4f}{0:10.4f} {a['el']:<3} 0  0  0  0  0{0 if t is None else t or 15:3}  0  0  0  0  0  0" for a, t in zip(atoms, total)]
        rows += [f"{b['a'] + 1:3}{b['b'] + 1:3}{code.get(b['type'], 1):3}{way.get(b['type'], 0):3}  0  0  0" for b in bonds]
        for tag, key in (("CHG", "charge"), ("ISO", "iso")):
            some = [(i + 1, a[key]) for i, a in enumerate(atoms) if a[key]]
            rows += [f"M  {tag}{len(some[n:n + 8]):3}" + "".join(f"{i:4}{v:4}" for i, v in some[n:n + 8]) for n in range(0, len(some), 8)]
    else:
        way = {"wedge": 1, "hash": 3, "wavy": 2}
        rows = ["  0  0  0     0  0            999 V3000", "M  V30 BEGIN CTAB", f"M  V30 COUNTS {len(atoms)} {len(bonds)} 0 0 0", "M  V30 BEGIN ATOM"]
        rows += [f"M  V30 {i} {a['el']} {a['x']:.4f} {a['y']:.4f} 0 0" + (f" CHG={a['charge']}" if a["charge"] else "") +
                 (f" MASS={a['iso']}" if a["iso"] else "") + (f" VAL={t or -1}" if t is not None else "")
                 for i, (a, t) in enumerate(zip(atoms, total), 1)]
        rows += ["M  V30 END ATOM", "M  V30 BEGIN BOND"]
        rows += [f"M  V30 {i} {code.get(b['type'], 1)} {b['a'] + 1} {b['b'] + 1}" + (f" CFG={way[b['type']]}" if b["type"] in way else "")
                 for i, b in enumerate(bonds, 1)]
        rows += ["M  V30 END BOND", "M  V30 END CTAB"]
    return "\n".join([*head, *rows, "M  END", ""])

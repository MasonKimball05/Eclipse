# The form a molecule takes at a pH: which of its acids have let go of their H⁺, and which of its bases have taken one up. No Qt.
#
# Each acidic or basic group is found by what's round it, and has the pKa textbooks give for its kind (GROUPS), not one measured for
# this molecule: a neighbor or an enzyme's pocket can move it by a unit or more. At a pH equal to its pKa, half of them have the H⁺.
# Checked against the forms ChEBI gives for pH 7.3 (tests/forms.json).

import functools

from .molecule import COVALENT, Molecule, unpack

LOWEST, HIGHEST = 0.0, 14.0
# {a kind: (what it's called, its pKa)}
GROUPS = {
    "acid": ("carboxylic acid", 4.5), "aspartic": ("carboxylic acid of aspartic acid's kind", 3.7), "glutamic": ("carboxylic acid of glutamic acid's kind", 4.2),
     "alpha": ("carboxylic acid of an amino acid", 2.2), "end": ("carboxylic acid at a peptide's end", 3.3),
    "keto": ("carboxylic acid beside a C=O", 2.5), "carbonic": ("carbonic acid", 6.4), "carbonic 2": ("carbonic acid, second H⁺", 10.3),
    "phosphate 1": ("phosphate, first H⁺", 1.0), "phosphate 2": ("phosphate, second H⁺", 6.5), "free 1": ("phosphoric acid, first H⁺", 2.1),
    "free 2": ("phosphoric acid, second H⁺", 7.2), "free 3": ("phosphoric acid, third H⁺", 12.3), "last": ("pyrophosphate, last H⁺", 9.3),
    "sulfate": ("sulfate or sulfonic acid", -2.0), "thiol": ("thiol", 8.4), "aryl thiol": ("thiol on a flat ring", 6.6), "phenol": ("phenol", 10.0),
    "ascorbic": ("ascorbic acid's OH", 4.1), "imide": ("ring N–H beside a C=O", 9.5),
    "uric": ("ring N–H of uric acid", 5.4), "cytosine": ("ring N–H of cytosine", 12.2),
    "amine": ("amine", 10.5), "alpha amine": ("amine of an amino acid", 9.5), "first amine": ("amine at a peptide's start", 8.0),
    "aniline": ("amine on a flat ring", 4.6), "guanidine": ("guanidine", 12.5), "amidine": ("amidine", 11.5), "imidazole": ("imidazole", 6.0),
    "pyridine": ("pyridine", 5.2), "2-amino": ("ring N beside an amine's carbon", 6.8), "4-amino": ("ring N across from an amine", 9.1), "base": ("ring N of adenine or cytosine", 4.0)}


class Forms:
    """A molecule's groups, and its form at any pH."""

    def __init__(self, record):
        self.record, self.made = record, Molecule(record)
        self.near = [[(o, record["bonds"][b]["type"]) for o, b in some if record["bonds"][b]["type"] in COVALENT] for some in self.made.near]
        self.rings = {}
        self.groups = []  # [(its kind, the atom that has or hasn't the H⁺, that atom's charge with it)]
        self.taken = set()
        for find in (self._phosphates, self._sulfates, self._acids, self._bases, self._rest):
            find()

    # --- Finding them --------------------------------------------------------------------------------------

    def _ring(self, i) -> list[int]:
        if i not in self.rings:
            self.rings[i] = self.made.flat_ring(i)
        return self.rings[i]

    def _el(self, i):
        return self.record["atoms"][i]["el"]

    def _to(self, i, el, kinds=COVALENT) -> list:
        return [o for o, kind in self.near[i] if self._el(o) == el and kind in kinds]

    def _free(self, i, el="O") -> bool:
        """An –OH or –SH, or it without its H⁺."""
        atom = self.record["atoms"][i]
        return atom["el"] == el and i not in self.taken and len(self.near[i]) == 1 and self.near[i][0][1] not in ("double", "aromatic") and \
            (atom["charge"] == -1 or atom["charge"] == 0 and self.made.hydrogens(i) == 1)

    def _add(self, kind, i, whole=0):
        self.taken.add(i)
        self.groups.append((kind, i, whole))

    def _oxo(self, i) -> list:
        return self._to(i, "O", ("double",))

    def _flat(self, i) -> bool:
        return bool(self._ring(i)) or any(kind in ("double", "aromatic") for _o, kind in self.near[i])

    def _phosphates(self):
        for p in (i for i in range(len(self.near)) if self._el(i) == "P"):
            free = sorted((o for o in self._to(p, "O") if self._free(o)), key=lambda o: self.record["atoms"][o]["charge"])
            for n, o in enumerate(free):
                last = n == 1 and any(k == "phosphate 2" for k, _i, _w in self.groups) and self._whole_pyro(p)
                self._add("last" if last else f"free {n + 1}" if len(free) == 3 else f"phosphate {n + 1}", o)

    def _whole_pyro(self, p) -> bool:
        """Pyrophosphate, by itself: two phosphorus atoms, their oxygens, and nothing more."""
        seen, look = {p}, [p]
        while look:
            for o, _k in self.near[look.pop()]:
                if o not in seen:
                    seen.add(o)
                    look.append(o)
        return sorted(self._el(i) for i in seen if self._el(i) != "H") == ["O"] * 7 + ["P"] * 2

    def _sulfates(self):
        for s in (i for i in range(len(self.near)) if self._el(i) == "S" and len(self._oxo(i)) >= 2):
            for o in self._to(s, "O"):
                if self._free(o):
                    self._add("sulfate", o)

    def _acids(self):
        for c in (i for i in range(len(self.near)) if self._el(i) == "C" and self._oxo(i)):
            free = [o for o in self._to(c, "O") if self._free(o)]
            if not free:
                continue
            beside = self._to(c, "C")
            if len(self._to(c, "O")) == 3:
                for n, o in enumerate(sorted(free, key=lambda o: self.record["atoms"][o]["charge"])):
                    self._add("carbonic 2" if n else "carbonic", o)
                continue
            kind = "acid"
            for a in beside:
                amines = [n for n in self._to(a, "N") if not self._flat(n)]
                if self._oxo(a):
                    kind = "keto"
                elif amines and not self._flat(a):
                    kind = "end" if any(self._oxo(x) for n in amines for x in self._to(n, "C")) else "alpha"
            if kind == "acid":  # (as many carbons from an amino acid's own)
                for a in beside:
                    for b in (x for x in self._to(a, "C") if x != c):
                        if self._amino(b):
                            kind = "aspartic"
                        elif kind == "acid" and any(self._amino(x) for x in self._to(b, "C") if x != a):
                            kind = "glutamic"
            self._add(kind, free[0])

    def _amino(self, i) -> bool:
        return not self._flat(i) and any(not self._flat(n) for n in self._to(i, "N")) and any(self._oxo(x) for x in self._to(i, "C"))

    def _amine(self, n) -> bool:
        """A nitrogen with a pair of electrons to spare: on plain carbons (and hydrogens) alone."""
        atom, to = self.record["atoms"][n], [o for o, _k in self.near[n]]
        bonds = len(to) + self.made.hydrogens(n)
        return all(k in ("single", "wedge", "hash", "wavy") and self._el(o) == "C" for o, k in self.near[n]) and \
            (atom["charge"] == 0 and bonds == 3 or atom["charge"] == 1 and bonds == 4 and self.made.hydrogens(n) > 0)

    def _bases(self):
        for c in (i for i in range(len(self.near)) if self._el(i) == "C" and not self._ring(i)):  # (guanidines and amidines)
            some = self._to(c, "N")
            two = [n for n in some if n in self._to(c, "N", ("double",)) and self.record["atoms"][n]["charge"] in (0, 1) and
                   all(self._el(o) in ("C", "H") for o, _k in self.near[n])]
            if two and len(some) >= 2 and not any(self._oxo(x) for n in some for x in self._to(n, "C")):
                n = two[0]
                if self.record["atoms"][n]["charge"] == 0 or self.made.hydrogens(n):
                    self._add("guanidine" if len(some) == 3 else "amidine", n, 1)
                self.taken.update(some)
        for n in (i for i in range(len(self.near)) if self._el(i) == "N" and i not in self.taken):
            ring, atom = self._ring(n), self.record["atoms"][n]
            if ring:
                self._in_ring(n, ring, atom)
                continue
            if not self._amine(n):
                continue
            beside = self._to(n, "C")
            if any(self._oxo(c) or self._to(c, "S", ("double",)) or self._to(c, "N", ("double",)) for c in beside):
                continue  # (an amide)
            if any(self._flat(c) for c in beside):
                if all(len([a for a in self._ring(c) if self._el(a) == "N"]) == 0 for c in beside if self._flat(c)) and any(self._ring(c) for c in beside):
                    self._add("aniline", n, 1)
                continue
            kind = "amine"
            for c in beside:
                for acyl in (x for x in self._to(c, "C") if self._oxo(x)):
                    kind = "first amine" if self._to(acyl, "N") else "alpha amine" if any(self._free(o) or o in self.taken for o in self._to(acyl, "O")) else kind
            self._add(kind, n, 1)

    def _in_ring(self, n, ring, atom):
        water, inside = self.made.hydrogens(n), [a for a in ring if self._el(a) == "N"]
        two = any(k == "double" for _o, k in self.near[n]) or any(k == "aromatic" for _o, k in self.near[n]) and len(self.near[n]) == 2
        if two and (atom["charge"] == 0 and not water or atom["charge"] == 1 and water == 1):
            if len(ring) == 5 and len(inside) == 2 and not self._shared(ring):
                if atom["charge"] == 1 or not any(a in self.taken for a in inside):
                    self._add("imidazole", n, 1)
            elif len(ring) == 6:
                rich = [c for c in self._to(n, "C") if any(o not in ring and self._el(o) == "N" and self.made.hydrogens(o) == 2 for o, _k in self.near[c])]
                acid = [o for c in rich for o in self._to(c, "N") if o in ring and o != n and self.made.hydrogens(o)]
                across = ring[(ring.index(n) + 3) % 6]
                if len(inside) == 1 and any(o not in ring and self._el(o) == "N" and self._amine(o) for o, _k in self.near[across]):
                    self._add("4-amino", n, 1)
                elif len(inside) == 1 and rich:
                    self._add("2-amino", n, 1)
                elif rich and not acid:
                    self._add("base", n, 1)
                elif len(inside) == 1 and not rich:
                    self._add("pyridine", n, 1)
        elif len(ring) == 6 and (atom["charge"] == 0 and water == 1 or atom["charge"] == -1) and any(self._oxo(c) for c in self._to(n, "C")):
            rich = [c for c in ring if self._el(c) == "C" and any(o not in ring and self._el(o) == "N" for o, _k in self.near[c])]
            if len(inside) == 2 and sum(bool(self._oxo(c)) for c in ring) == 1 and any(n not in self._to(c, "N") for c in rich) and not self._shared(ring):
                self._add("cytosine", n)
            elif not any(a in self.taken for a in inside):  # (uracil's two: the one between its C=O's goes first)
                best = max((a for a in inside if self.made.hydrogens(a) == 1 or self.record["atoms"][a]["charge"] == -1),
                           key=lambda a: sum(bool(self._oxo(c)) for c in self._to(a, "C")))
                if self._uric(ring):  # (N3: the one beside only one)
                    best = min((a for a in inside if self.made.hydrogens(a) == 1 or self.record["atoms"][a]["charge"] == -1),
                               key=lambda a: (self.record["atoms"][a]["charge"] != -1, sum(bool(self._oxo(c)) for c in self._to(a, "C"))))
                    self._add("uric", best)
                else:
                    self._add("imide", best)

    def _uric(self, ring) -> bool:
        """Uric acid's: two C=O's in it, and a third in the ring at its side, between two nitrogens."""
        beside = [other for i in {o for a in ring for o, _k in self.near[a]} - set(ring) if sum(a in (other := self._ring(i)) for a in ring) == 2 and len(other) == 5]
        return sum(bool(self._oxo(c)) for c in ring) == 2 and any(self._oxo(c) and len(self._to(c, "N")) == 2 for other in beside for c in other if c not in ring)

    def _shared(self, ring) -> bool:
        """Whether another flat ring goes along one of its sides."""
        return any(sum(a in other for a in ring) == 2 for i in {o for a in ring for o, _k in self.near[a]} - set(ring) if (other := self._ring(i)))

    def _rest(self):
        for i in range(len(self.near)):
            if i in self.taken or self._el(i) not in ("O", "S") or not self.near[i]:
                continue
            c = self.near[i][0][0]
            if self._el(c) != "C" or not self._free(i, self._el(i)) or self._oxo(c):
                continue
            aryl = bool(self._ring(c))
            if self._el(i) == "S":
                self._add("aryl thiol" if aryl else "thiol", i)
            elif aryl:
                self._add("phenol", i)
            elif two := self._to(c, "C", ("double",)):  # (an enol, across from a ring ester's C=O)
                if any(self._oxo(x) and len(self._to(x, "O")) == 2 for x in self._to(two[0], "C")):
                    # (some draw its charge on the oxygen beside: it's one H⁺ either way)
                    self._add("ascorbic", next((o for o in self._to(two[0], "O") if self._free(o) and self.record["atoms"][o]["charge"] == -1), i))

    # --- At a pH -------------------------------------------------------------------------------------------

    def mean(self, ph) -> float:
        """Its charge on average, over all of its molecules in the solution."""
        moving = {i for _k, i, _w in self.groups}
        fixed = sum(a["charge"] for i, a in enumerate(self.record["atoms"]) if i not in moving)
        return fixed + sum(whole - 1 / (1 + 10 ** (GROUPS[kind][1] - ph)) for kind, _i, whole in self.groups)

    def neutral(self) -> float | None:
        """Its isoelectric point: the pH where its charge comes to nothing, on average. None if it hasn't both acids and bases."""
        if not {0, 1} <= {whole for _k, _i, whole in self.groups} or self.mean(LOWEST) <= 0 or self.mean(HIGHEST) >= 0:
            return None
        low, high = LOWEST, HIGHEST
        for _ in range(30):
            middle = (low + high) / 2
            low, high = (middle, high) if self.mean(middle) > 0 else (low, middle)
        return low

    def at(self, ph) -> dict:
        """It as most of its groups are at that pH: another record."""
        atoms = [dict(a) for a in self.record["atoms"]]
        water = {}
        for kind, i, whole in self.groups:
            has = ph < GROUPS[kind][1]
            now = whole if has else whole - 1
            if now != atoms[i]["charge"]:
                water[i] = max(0, self.made.hydrogens(i) + (now - atoms[i]["charge"]))
                atoms[i].update(charge=now, h=None)
        plain = Molecule({**self.record, "atoms": atoms})
        for i in [i for i in water if plain.hydrogens(i) != water[i]]:
            atoms[i]["h"] = water[i]
        return {**self.record, "atoms": atoms, "bonds": [dict(b) for b in self.record["bonds"]]}

    def said(self, ph) -> list[str]:
        """Its groups in words, by pKa: "2 carboxylic acids (pKa about 4.5): without H⁺"."""
        kinds = [k for k, _i, _w in self.groups]
        out = []
        for kind in sorted(dict.fromkeys(kinds), key=lambda k: GROUPS[k][1]):
            called, pka = GROUPS[kind]
            most = 1 / (1 + 10 ** (pka - ph))
            how = "about half with H⁺" if abs(pka - ph) < 0.3 else "mostly without H⁺" if 0.5 < most < 0.95 else "mostly with H⁺" if 0.05 < most < 0.5 else \
                "without H⁺" if most >= 0.95 else "with H⁺"
            out.append(f"{f'{kinds.count(kind)} × ' if kinds.count(kind) > 1 else ''}{called} ({'pKa below 0' if pka < 0 else f'pKa about {pka:g}'}): {how}")
        return out


@functools.lru_cache(maxsize=512)
def forms(mol) -> Forms:
    """A kept molecule's, remembered: a page is made again at each change to it."""
    return Forms(unpack(mol))


def told(mol, ph=7.4) -> str:
    """For Ask: "charge at pH 7.4 about -3.9; pI about 5.9"."""
    kept = forms(mol)
    if not kept.groups:
        return ""
    neutral = kept.neutral()
    return f"charge at pH {ph:g} about {kept.mean(ph):+.1f}" + (f", pI about {neutral:.1f}" if neutral is not None else "")

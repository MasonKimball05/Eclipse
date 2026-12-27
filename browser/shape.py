# A molecule's shape in 3D, worked out from its drawing (molecule.py). No Qt, and nothing asked of anyone: it works for what
# you've just drawn, which no list of compounds has.
#
# Each atom's bonds have their usual lengths, and the angles between them that go with how many there are (180, 120 or about
# 109 degrees; less in small rings). Double bonds, amides and aromatic rings are flat; which way round a double bond is comes from
# the drawing, and a center's handedness from its wedges. Atoms that aren't joined keep apart. Those are all distances, but for
# what's flat or handed, which is a volume; they're put right one after another, over and over, till they agree.
#
# It's an approximate shape: right in its lengths, angles and handedness (tests/test_shape.py has it beside PubChem's), but one of
# the many ways its single bonds can turn, and not a measured one.

import math

from .molecule import COVALENT, TO_RINGS, Molecule

MOST = 400  # (atoms, with the hydrogens: past that it takes too long)
ROUNDS = 420
# How long bonds are (Å): what PubChem's shapes average, by what's joined and how; and for the rest, the sum of two single-bond radii
# (Pyykkö and Atsumi, 2009), a little less for a double or triple one
_LONG = {("C", "C", 2): 1.34, ("C", "C", 3): 1.20, ("C", "N", 2): 1.29, ("C", "N", 3): 1.16, ("C", "O", 2): 1.22, ("C", "S", 1): 1.82,
         ("H", "N", 1): 1.015, ("C", "H", 1): 1.09, ("H", "O", 1): 0.97, ("H", "S", 1): 1.34, ("O", "P", 1): 1.61, ("O", "P", 2): 1.50,
         ("O", "S", 2): 1.44, ("S", "S", 1): 2.05, ("H", "H", 1): 0.74, ("N", "O", 2): 1.22}
RADII = {"H": 0.32, "B": 0.85, "C": 0.75, "N": 0.71, "O": 0.63, "F": 0.64, "Na": 1.55, "Mg": 1.39, "Al": 1.26, "Si": 1.16, "P": 1.11, "S": 1.03,
         "Cl": 0.99, "K": 1.96, "Ca": 1.71, "Cr": 1.22, "Mn": 1.19, "Fe": 1.16, "Co": 1.11, "Ni": 1.10, "Cu": 1.12, "Zn": 1.18, "Se": 1.16, "Br": 1.14,
         "Mo": 1.38, "Ag": 1.28, "I": 1.33, "Pt": 1.23, "Au": 1.24, "Hg": 1.33, "Pb": 1.44, "Li": 1.33}
SIZES = {"H": 1.10, "C": 1.70, "N": 1.55, "O": 1.52, "F": 1.47, "P": 1.80, "S": 1.80, "Cl": 1.75, "Br": 1.85, "I": 1.98}  # (van der Waals)
_LOOSE = {"ionic": 2.6, "hydrogen": 2.8, "partial": 2.0, "hydrophobic": 3.8, "vdw": 3.7, "stacking": 3.6, "cation-pi": 3.8}
STACKED = 3.5  # (how far from a flat ring what's over it is)
NOT_METAL = set("H He B C N O F Ne Si P S Cl Ar Ge As Se Br Kr Te I Xe".split())


def _between(one, two, angle) -> float:
    """How far apart two atoms are that are joined to the same one."""
    return math.sqrt(max(0.0, one * one + two * two - 2 * one * two * math.cos(math.radians(angle))))


def _det(a, b, c, d) -> float:
    """Six times the volume of the four, + or - by which way round they are."""
    ax, ay, az, bx, by, bz, cx, cy, cz = a[0] - d[0], a[1] - d[1], a[2] - d[2], b[0] - d[0], b[1] - d[1], b[2] - d[2], c[0] - d[0], c[1] - d[1], c[2] - d[2]
    return ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)


class Shape:
    """`atoms`: [(element, which atom of the drawing it is, or is on, whether it's a hydrogen that isn't in the drawing)];
    `bonds`: [(a, b, its type, which bond of the drawing, or -1)]; `places`: [[x, y, z]] in Å, z toward you."""

    def __init__(self, record):
        self.made = made = Molecule(record)
        self.atoms = [(a["el"], i, False) for i, a in enumerate(record["atoms"])]
        self.bonds = [(b["a"], b["b"], b["type"], i) for i, b in enumerate(record["bonds"])]
        for i in range(len(record["atoms"])):
            for _ in range(made.hydrogens(i)):
                self.bonds.append((i, len(self.atoms), "single", -1))
                self.atoms.append(("H", i, True))
        self.near = [[] for _ in self.atoms]  # [[(other, how many bonds it counts as)]]
        for a, b, kind, _i in self.bonds:
            if kind in COVALENT:
                order = {"double": 2, "triple": 3, "aromatic": 1.5}.get(kind, 1)
                self.near[a].append((b, order))
                self.near[b].append((a, order))
        self.places = self._start(record)
        if 1 < len(self.atoms) <= MOST:
            self._plan(record)
            self._settle()
        self._center()

    def finish(self):
        """Without what it was worked out from: only where things are."""
        for name in ("pull", "level", "hand", "clear", "joined", "flat_at", "flat", "rings"):
            self.__dict__.pop(name, None)

    # --- What it should be ---------------------------------------------------------------------------------

    def _rings(self) -> list[set]:
        found = []
        for i, b in enumerate(self.made.bonds):
            if b["type"] in COVALENT and (ring := set(self.made.ring(i))) and ring not in found:
                found.append(ring)
        return found

    def _flatness(self):
        """`self.steric`: how many ways each atom's bonds point (2 a line, 3 flat, 4)."""
        el = [a[0] for a in self.atoms]
        self.steric = []
        for i, near in enumerate(self.near):
            orders = [o for _n, o in near]
            if 3 in orders or orders.count(2) == 2 and el[i] == "C":
                self.steric.append(2)
            elif el[i] in ("P", "S", "Se", "Si") or not any(o > 1 for o in orders):
                self.steric.append(4)
            else:
                self.steric.append(3)
        first = list(self.steric)
        for i, near in enumerate(self.near):  # (an amide's nitrogen, aniline's, pyrrole's: flat, from what they're next to)
            if el[i] in ("N", "O") and first[i] == 4 and len(near) + (el[i] == "O") <= 3 and any(first[n] == 3 and el[n] in ("C", "N") for n, _o in near) \
                    and (el[i] == "N" or any(i in r for r in self.rings)):
                self.steric[i] = 3
        self.flat = [r for r in self.rings if len(r) <= 7 and all(self.steric[i] == 3 for i in r)]

    def _long(self, a, b, kind) -> float:
        one, two = sorted((self.atoms[a][0], self.atoms[b][0]))
        if kind == "hydrogen" and "H" in (one, two):
            return 1.9
        if kind in _LOOSE:
            return _LOOSE[kind]
        order = {"double": 2, "triple": 3}.get(kind, 1)
        both = any(a in r and b in r for r in self.flat)
        flat = (self.steric[a] < 4) + (self.steric[b] < 4)
        if (one, two) == ("C", "C") and (order == 1 or both):
            return 1.395 if both or kind == "aromatic" else (1.53, 1.51, 1.47)[flat]
        if (one, two) == ("C", "N") and (order == 1 or both):
            return 1.35 if both or kind == "aromatic" else (1.46, 1.46, 1.36)[flat]
        if (one, two) == ("C", "O") and order == 1:
            carbon = a if self.atoms[a][0] == "C" else b
            return 1.36 if self.steric[carbon] < 4 else 1.43
        said = _LONG.get((one, two, order))
        return said or (RADII.get(one, 1.4) + RADII.get(two, 1.4)) * {1: 1.0, 2: 0.88, 3: 0.80}[order]

    def _angle(self, i, one, two) -> float:
        el, steric = self.atoms[i][0], self.steric[i]
        inside = [len(r) for r in self.rings if i in r]
        both = min((len(r) for r in self.rings if {i, one, two} <= r), default=0)
        if both in (3, 4):
            return 60 if both == 3 else 89
        if steric == 2:
            return 180
        if both == 5:
            return 108 if steric == 3 else 96 if el in ("S", "Se") else 104
        if el == "C" and steric == 3 and not inside and len(self.near[i]) == 3 and \
                (oxygen := next((n for n, o in self.near[i] if o == 2 and self.atoms[n][0] == "O"), None)) is not None:
            return 123 if oxygen in (one, two) else 114
        if steric == 3:
            if inside and min(inside) in (4, 5) and len(self.near[i]) == 3 and sum(i in r for r in self.rings) == 1:
                return 126 if min(inside) == 5 else 134
            if both == 0 and sum(i in r for r in self.rings) == 2 and sorted(inside) == [5, 6]:
                return 132
            return 120
        if inside and min(inside) == 3:
            return 118
        if el in ("S", "Se") and len(self.near[i]) == 2:
            return 102
        if el == "O" and any(self.atoms[n][0] == "P" for n in (one, two)):
            return 128 if self.atoms[one][0] == self.atoms[two][0] else 119 if "C" in (self.atoms[one][0], self.atoms[two][0]) else 111
        if el == "O":
            return 104.5 if len(self.near[i]) == 2 and all(self.atoms[n][0] == "H" for n, _o in self.near[i]) else \
                117 if any(self.steric[n] < 4 for n, _o in self.near[i]) else 111
        if el == "N" and len(self.near[i]) == 3:
            return 108
        return 111 if both else 109.5

    def _plan(self, record):
        self.rings = self._rings()
        self._flatness()
        long = {}
        self.middles = {}  # {(a, b): [the ring that each is in]}, for a contact with a ring
        self.pull = []  # [(a, b, how far apart, how firmly)]
        for a, b, kind, _i in self.bonds:
            long[a, b] = long[b, a] = self._long(a, b, kind)
            if kind not in TO_RINGS or not self._over(a, b):
                self.pull.append((a, b, long[a, b], 0.5 if kind in COVALENT or kind == "coordinate" else 0.25))
        near = [[n for n, _o in each] for each in self.near]
        close = {frozenset(p[:2]) for p in self.pull}
        self.level, self.hand = [], []
        for i, others in enumerate(near):
            metal = self.atoms[i][0] not in NOT_METAL
            for x, one in enumerate(others):
                for two in others[x + 1:]:
                    if not metal and len(others) <= 4 and frozenset((one, two)) not in close:
                        close.add(frozenset((one, two)))
                        self.pull.append((one, two, _between(long[i, one], long[i, two], self._angle(i, one, two)), 0.4))
            if len(others) == 3 and self.steric[i] == 3:
                self.level.append((*others, i))
        for a, b, kind, _i in self.bonds:  # (flat across: the double bonds, an amide's, and every bond of a flat ring)
            ring = next((r for r in self.flat if a in r and b in r), None)
            if kind not in COVALENT or self.steric[a] != 3 or self.steric[b] != 3 or not (ring or kind in ("double", "aromatic") or self._stiff(a, b)):
                continue
            for x in near[a]:
                for y in near[b]:
                    if x in (b, y) or y == a or frozenset((x, y)) in close:
                        continue
                    same = self._same_side(a, b, x, y)
                    if ring and (x in ring) == (y in ring):
                        same = True
                    elif ring:
                        same = False
                    t1, t2 = math.radians(self._angle(a, x, b)), math.radians(self._angle(b, y, a))
                    along = long[a, b] - long[a, x] * math.cos(t1) - long[b, y] * math.cos(t2)
                    across = long[a, x] * math.sin(t1) - (1 if same else -1) * long[b, y] * math.sin(t2)
                    close.add(frozenset((x, y)))
                    self.pull.append((x, y, math.hypot(along, across), 0.25))
        for i, others in enumerate(near):
            if len(others) in (3, 4) and self.steric[i] == 4 and (way := self._handed(record, i, others)):
                self.hand.append((*(others if len(others) == 4 else (*others, i)), way, 1.0 if len(others) == 4 else 0.35))
        self.joined = close
        self._loose(long, near, close)

    def _over(self, a, b) -> bool:
        """Two flat rings one over the other, or an atom over a ring. False if neither is in one."""
        rings = [self.made.flat_ring(i) if i < len(self.made.atoms) else [] for i in (a, b)]
        if not any(rings):
            return False
        self.middles[a, b] = rings
        spots = []
        for i, ring in zip((a, b), rings):
            if not ring:
                spots.append([(i, 0.0, 0.0)])
                continue
            at = [(self.made.atoms[k]["x"], self.made.atoms[k]["y"]) for k in ring]
            if sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(at, at[1:] + at[:1])) < 0:
                ring = ring[::-1]  # (both the same way round, or one would have to turn over)
            out = 0.7 / math.sin(math.pi / len(ring))
            spots.append([(k, out * math.cos(n * math.tau / len(ring)), out * math.sin(n * math.tau / len(ring))) for n, k in enumerate(ring)])
        for i, x, y in spots[0]:
            for j, u, v in spots[1]:
                self.pull.append((i, j, math.sqrt((x - u) ** 2 + (y - v) ** 2 + STACKED ** 2), 0.08))
        return True

    def _loose(self, long, near, close):
        """What isn't a shared pair still has a side of an atom to be on: `self.clear`, [(a, b, how near they may be)]."""
        self.clear, given = [], set()
        for a, b, kind, _i in self.bonds:
            if kind == "hydrogen":  # (the hydrogen's between the two, in line with them)
                for giver, taker in ((a, b), (b, a)):
                    h = next((n for n in near[giver] if self.atoms[n][0] == "H" and n not in given), None)
                    if self.atoms[giver][0] in ("N", "O", "S", "F") and self.atoms[taker][0] != "H" and h is not None:
                        given.add(h)
                        close.add(frozenset((h, taker)))
                        self.pull.append((h, taker, long[a, b] - long[giver, h], 0.4))
                        break
            elif kind in ("coordinate", "partial"):  # (where the pair is that it's given; or the way in, for one that's forming)
                for one, two in ((a, b),) if kind == "coordinate" else ((a, b), (b, a)):
                    wide = 85 if kind == "partial" else 118 if len(near[one]) == 2 and self.steric[one] == 3 else 104
                    self.clear += [(n, two, _between(long[one, n], long[a, b], wide)) for n in near[one] if n != two]

    def _stiff(self, a, b) -> bool:
        """A carbonyl's carbon and the nitrogen (or oxygen) beside it."""
        for c, n in ((a, b), (b, a)):
            if self.atoms[c][0] == "C" and self.atoms[n][0] == "N" and any(o == 2 and self.atoms[x][0] in ("O", "N", "S") for x, o in self.near[c]):
                return True
        return False

    def _same_side(self, a, b, x, y) -> bool:
        """Whether two atoms are on the same side of a bond, in the drawing."""
        pa, pb, px, py = (self.flat_at[i] for i in (a, b, x, y))
        side = lambda p, o: (pb[0] - pa[0]) * (p[1] - o[1]) - (pb[1] - pa[1]) * (p[0] - o[0])  # noqa: E731
        return side(px, pa) * side(py, pb) > 0

    def _handed(self, record, i, others) -> int:
        """Which way round a center's four go, from its wedges: 1, -1, or 0 if it doesn't say."""
        up = {}
        for a, b, kind, n in self.bonds:
            if n >= 0 and a == i and kind in ("wedge", "hash"):
                up[b] = 1 if kind == "wedge" else -1
        if not up:
            return 0
        lean = sum(up.values())
        spots = []
        for n in others:
            x, y = self.flat_at[n][0] - self.flat_at[i][0], self.flat_at[n][1] - self.flat_at[i][1]
            if self.atoms[n][2]:  # (its hydrogen isn't in the drawing: it's behind what comes toward you)
                x, y = x * 0.2, y * 0.2
            spots.append((x, y, up.get(n, -lean if self.atoms[n][2] else 0) * 1.0))
        if len(spots) == 3:
            spots.append((0.0, 0.0, -0.01 * lean))
        said = _det(*spots)
        return 0 if abs(said) < 1e-3 else 1 if said > 0 else -1

    # --- Getting there -------------------------------------------------------------------------------------

    def _start(self, record) -> list[list[float]]:
        atoms = record["atoms"]
        lengths = sorted(math.dist((atoms[b["a"]]["x"], atoms[b["a"]]["y"]), (atoms[b["b"]]["x"], atoms[b["b"]]["y"])) for b in record["bonds"])
        scale = 1.45 / ((lengths[len(lengths) // 2] if lengths else 1.0) or 1.0)
        at = [[a["x"] * scale, a["y"] * scale, 0.0] for a in atoms]
        for a, b, kind, n in self.bonds:
            if n >= 0 and kind in ("wedge", "hash"):
                at[b][2] += 0.8 if kind == "wedge" else -0.8
        turn = {}
        for a, b, _kind, n in self.bonds[len(record["bonds"]):]:  # (the hydrogens: round the side with the most room)
            others = [at[o] for o, _ in self.near[a] if o < len(atoms)]
            count, which = sum(1 for o, _ in self.near[a] if o >= len(atoms)), turn.get(a, 0)
            turn[a] = which + 1
            x = sum(at[a][0] - o[0] for o in others) or 0.01
            y = sum(at[a][1] - o[1] for o in others)
            best = math.atan2(y, x) if math.hypot(x, y) > 0.3 or len(others) != 2 else math.atan2(others[0][0] - at[a][0], at[a][1] - others[0][1])
            spread = (which - (count - 1) / 2) * (1.9 if not others else 1.2)
            lean = 0.0 if count == 1 else 0.7 * (1 if which % 2 else -1)
            if count == 1 and (own := [k for p, q, k, _n in self.bonds[:len(record["bonds"])] if p == a and k in ("wedge", "hash")]):
                lean = -0.7 if own[0] == "wedge" else 0.7
            at.append([at[a][0] + math.cos(best + spread), at[a][1] + math.sin(best + spread), at[a][2] + lean])
        self.flat_at = [(p[0], p[1]) for p in at]
        for i, p in enumerate(at):  # (off the page a little, each its own way: flat, it would stay flat)
            p[0] += 0.05 * math.sin(i * 2.4)
            p[1] += 0.05 * math.cos(i * 3.1)
            p[2] += 0.28 * math.sin(i * 2.399963 + 0.7)
        return at

    def _apart(self) -> list[tuple]:
        """The pairs near enough to get in each other's way: [(a, b, how near they may be)]."""
        at, out = self.places, []
        cells = {}
        for i, p in enumerate(at):
            cells.setdefault((p[0] // 4, p[1] // 4, p[2] // 4), []).append(i)
        for (x, y, z), some in cells.items():
            for cell in ((x + a, y + b, z + c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)):
                for j in cells.get(cell, ()):
                    for i in some:
                        if i < j and (least := self._least(i, j)):
                            out.append((i, j, least))
        return out

    def _least(self, i, j) -> float:
        if frozenset((i, j)) in self.joined:
            return 0.0
        one, two = self.atoms[i][0], self.atoms[j][0]
        if one not in NOT_METAL or two not in NOT_METAL:
            return RADII.get(one, 1.4) + RADII.get(two, 1.4)
        least = (SIZES.get(one, 1.8) + SIZES.get(two, 1.8)) * 0.92
        return least - 0.55 if "H" in (one, two) and one != two and {one, two} & {"N", "O"} else least

    def _settle(self):
        at, near = self.places, []
        for turn in range(ROUNDS):
            if turn % 12 == 0:
                near = self._apart() + self.clear
            firm = min(1.0, turn / 120) * 0.25 if turn < ROUNDS - 60 else 0.06  # (what's joined has the last word)
            for a, b, far, how in self.pull:
                p, q = at[a], at[b]
                x, y, z = q[0] - p[0], q[1] - p[1], q[2] - p[2]
                now = math.sqrt(x * x + y * y + z * z) or 0.01
                move = how * (now - far) / now
                x, y, z = x * move, y * move, z * move
                p[0] += x
                p[1] += y
                p[2] += z
                q[0] -= x
                q[1] -= y
                q[2] -= z
            for a, b, least in near:
                p, q = at[a], at[b]
                x, y, z = q[0] - p[0], q[1] - p[1], q[2] - p[2]
                now = x * x + y * y + z * z
                if now < least * least:
                    now = math.sqrt(now) or 0.01
                    move = firm * (now - least) / now
                    p[0] += x * move
                    p[1] += y * move
                    p[2] += z * move
                    q[0] -= x * move
                    q[1] -= y * move
                    q[2] -= z * move
            for a, b, c, d in self.level:
                self._volume(a, b, c, d, 0.0, 0.5)
            for a, b, c, d, way, size in self.hand:
                now = _det(at[a], at[b], at[c], at[d]) * way
                if now < 6.0 * size:
                    self._volume(a, b, c, d, way * 6.0 * size, 0.3)

    def _volume(self, a, b, c, d, wanted, how):
        """Four atoms moved so that they hold that volume (none: flat)."""
        at = self.places
        pa, pb, pc, pd = at[a], at[b], at[c], at[d]
        u, v, w = [pa[k] - pd[k] for k in (0, 1, 2)], [pb[k] - pd[k] for k in (0, 1, 2)], [pc[k] - pd[k] for k in (0, 1, 2)]
        cross = lambda m, n: (m[1] * n[2] - m[2] * n[1], m[2] * n[0] - m[0] * n[2], m[0] * n[1] - m[1] * n[0])  # noqa: E731
        ga, gb, gc = cross(v, w), cross(w, u), cross(u, v)
        gd = [-(ga[k] + gb[k] + gc[k]) for k in (0, 1, 2)]
        size = sum(k * k for g in (ga, gb, gc, gd) for k in g)
        if size < 1e-6:
            return
        move = how * (wanted - (u[0] * ga[0] + u[1] * ga[1] + u[2] * ga[2])) / size
        for p, g in ((pa, ga), (pb, gb), (pc, gc), (pd, gd)):
            p[0] += move * g[0]
            p[1] += move * g[1]
            p[2] += move * g[2]

    def _center(self):
        middle = [sum(p[k] for p in self.places) / max(1, len(self.places)) for k in (0, 1, 2)]
        for p in self.places:
            for k in (0, 1, 2):
                p[k] -= middle[k]

"""Peptides, DNA and RNA from their sequences, against PubChem's own structures of them (tests/chains.json): the same atoms, joined
the same way, and each center the same way round."""
import json
import math
from pathlib import Path

import pytest

from browser import chain
from browser.molecule import Molecule, from_molfile, pack, unpack
from browser.refused import Refused
from browser.shape import Shape

KNOWN = json.loads((Path(__file__).parent / "chains.json").read_text())


def hands(record):
    """Each drawn center's neighbors as (index, x, y, z), from the drawing alone: a wedge is up, a hash down."""
    out, near = {}, {}
    for b in record["bonds"]:
        near.setdefault(b["a"], []).append((b["b"], {"wedge": 1, "hash": -1}.get(b["type"], 0)))
        near.setdefault(b["b"], []).append((b["a"], 0))
    A = record["atoms"]
    for i, n in near.items():
        if any(z for _, z in n) and len(n) in (3, 4):
            v = [(j, A[j]["x"] - A[i]["x"], A[j]["y"] - A[i]["y"], z) for j, z in n]
            if len(v) == 3: v.append((9 ** 9, *(-sum(p[k] for p in v) for k in (1, 2, 3))))
            out[i] = v
    return out


def hand(v):
    d = [[p[k] - v[0][k] for k in (1, 2, 3)] for p in v[1:]]
    return (d[0][0] * (d[1][1] * d[2][2] - d[1][2] * d[2][1]) - d[0][1] * (d[1][0] * d[2][2] - d[1][2] * d[2][0])
            + d[0][2] * (d[1][0] * d[2][1] - d[1][1] * d[2][0])) > 0


def tree(near, colors, rounds):
    c = dict(colors)
    for _ in range(rounds):
        full = {i: (c[i], tuple(sorted(c[j] for j in near[i]))) for i in c}
        names = {v: n for n, v in enumerate(sorted(set(full.values()), key=repr))}
        c = {i: names[v] for i, v in full.items()}
    return c


def compare(one, two):
    """"" if they're the same, or what's different. Both are refined together, so the same color means the same surroundings."""
    ms = [Molecule(one), Molecule(two)]
    if ms[0].formula() != ms[1].formula(): return f"formula {ms[0].formula()} {ms[1].formula()}"
    near, col = {}, {}
    for w, m in enumerate(ms):
        for i, a in enumerate(m.atoms):
            if a["el"] == "H": continue
            col[w, i] = (a["el"], m.hydrogens(i) + sum(m.atoms[j]["el"] == "H" for j, _ in m.near[i]) if a["el"] == "C" else 0)
            near[w, i] = [(w, j) for j, _ in m.near[i] if m.atoms[j]["el"] != "H"]
    c = tree(near, {k: repr(v) for k, v in col.items()}, 60)
    lists = [sorted(c[w, i] for i, a in enumerate(ms[w].atoms) if a["el"] != "H") for w in (0, 1)]
    if lists[0] != lists[1]: return "connections " + str(Counter(col[k] for k in col if k[0]==0 and c[k] not in lists[1])) + str(Counter(col[k] for k in col if k[0]==1 and c[k] not in lists[0]))
    # each center's hand, by its neighbors' colors in order
    out = []
    for w, rec in enumerate((one, two)):
        mine = []
        for i, v in hands(rec).items():
            key = lambda p: -1 if p[0] == 9 ** 9 or rec["atoms"][p[0]]["el"] == "H" else c[w, p[0]]
            v = sorted(v, key=key)
            if len({key(p) for p in v}) == 4: mine.append((c[w, i], hand(v)))
        out.append(sorted(mine))
    return "" if out[0] == out[1] else "hands " + str([(a, b) for a, b in zip(*out) if a != b][:6]) + f" of {len(out[0])},{len(out[1])}"


def known(name):
    return from_molfile(KNOWN[name])


@pytest.mark.parametrize("letter", chain.CALLED)
def test_an_amino_acid_is_the_one_its_letter_says_whichever_way_it_leans(letter, monkeypatch):
    right = known("glycine" if letter == "G" else "L-" + chain.CALLED[letter].lower())
    for lean in list(chain.LEANS):
        monkeypatch.setattr(chain, "LEANS", [lean])
        assert not compare(chain.peptide(letter), right)


@pytest.mark.parametrize("name, sequence, bridges, amide", [
    ("bradykinin", "RPPGFSPFR", "", False), ("angiotensin II", "DRVYIHPF", "", False), ("oxytocin", "CYIQNCPLG", "1-6", True),
    ("met-enkephalin", "YGGFM", "", False), ("leu-enkephalin", "YGGFL", "", False),
    ("glucagon", "HSQGTFTSDYSKYLDSRRAQDFVQWLMNT", "", False), ("melittin", "GIGAVLKVLTTGLPALISWIKRKRQQ", "", True)])
def test_known_peptides(name, sequence, bridges, amide):
    assert not compare(chain.peptide(sequence, chain.read_bridges(bridges, sequence), amide), known(name))


def test_the_comparison_tells_a_mirror_image():
    record = chain.peptide("YGGFM")
    turned = {**record, "bonds": [{**b, "type": {"wedge": "hash", "hash": "wedge"}.get(b["type"], b["type"])} for b in record["bonds"]]}
    assert compare(turned, known("met-enkephalin")).startswith("hands")


@pytest.mark.parametrize("kind, letter, name", [
    *(("dna", c, f"deoxy{n} monophosphate" if c != "T" else "thymidine monophosphate") for c, n in zip("ACGT", ("adenosine", "cytidine", "guanosine", ""))),
    *(("rna", c, f"{n} monophosphate") for c, n in zip("ACGU", ("adenosine", "cytidine", "guanosine", "uridine")))])
def test_known_nucleotides(kind, letter, name):
    assert not compare(chain.strands(kind, letter, phosphate=True), known(name))


def test_a_strand_is_joined_from_3_to_5():
    assert not compare(chain.strands("rna", "AA"), known("adenylyl-(3'-5')-adenosine"))


@pytest.mark.parametrize("kind, sequence, bonds", [("dna", "GATTACA", 16), ("dna", "GC", 6), ("rna", "AUGC", 10)])
def test_both_strands_have_the_right_hydrogen_bonds(kind, sequence, bonds):
    made = Molecule(chain.strands(kind, sequence, double=True))
    assert not made.wrong()
    assert f"{bonds} hydrogen bonds" in made.described() and f"{2 * len(sequence)} N-glycosidic bonds" in made.described()
    for b in made.bonds:
        if b["type"] == "hydrogen":  # (who's first has a hydrogen to give; the other's a lone pair)
            assert made.hydrogens(b["a"]) and {made.atoms[b["a"]]["el"], made.atoms[b["b"]]["el"]} <= {"N", "O"}


def test_nothing_is_drawn_on_top_of_anything():
    for sequence in ("ACDEFGHIKLMNPQRSTVWY", "WWPWPWHK", "HRPRPYRE", "PPPWRRKW", "RRRRRRRR", "WPWPWPWPYY", "IPKPQPEPMPF"):
        record = chain.peptide(sequence)
        atoms, joined = record["atoms"], {frozenset((b["a"], b["b"])) for b in record["bonds"]}
        assert min(math.dist((p["x"], p["y"]), (q["x"], q["y"])) for i, p in enumerate(atoms) for j, q in enumerate(atoms[:i])
                   if frozenset((i, j)) not in joined) > 0.7, sequence


def test_sequences_as_they_come():
    assert chain.read("peptide", ">sp|P01189 a hormone\nYGG FM\n") == "YGGFM" == chain.read("peptide", "Tyr-Gly-Gly-Phe-Met")
    assert chain.read("dna", "5'-gat tac a-3'") == "GATTACA"
    assert chain.read("peptide", "GLY") == "GLY"  # (three letters in capitals are three amino acids)
    for kind, wrong, said in (("rna", "GAT", "U in its place"), ("dna", "GAU", "T in its place"), ("peptide", "YGBX", "called B"), ("dna", " ", "Type a sequence")):
        with pytest.raises(Refused, match=said):
            chain.read(kind, wrong)
    for wrong in ("1-2", "1-9", "1-1", "one-six", "1-6, 6-1"):
        with pytest.raises(Refused):
            chain.read_bridges(wrong, "CYIQNC")
    with pytest.raises(Refused, match="too long"):
        chain.peptide("W" * 200)


def test_pieces_are_whole_and_kept_as_they_are():
    right = {"Glucose": "C6H12O6", "Deoxyribose": "C5H10O4", "Adenine": "C5H5N5", "Guanine": "C5H5N5O", "Cytosine": "C4H5N3O", "Thymine": "C5H6N2O2",
             "Uracil": "C4H4N2O2", "AMP": "C10H14N5O7P", "Tryptophan": "C11H12N2O2"}
    for some in chain.pieces().values():
        for name, make in some.items():
            made = Molecule(make())
            assert not made.wrong() and unpack(pack(make())) is not None
            assert made.formula() == right.get(name, made.formula()), name


def _ring(x):
    return [{"el": "C", "x": x + math.cos(math.radians(60 * i + 30)), "y": math.sin(math.radians(60 * i + 30)), "charge": 0, "h": None, "iso": 0} for i in range(6)]


@pytest.mark.parametrize("kind", ["stacking", "cation-pi"])
def test_a_contact_with_a_ring_is_with_its_middle(kind):
    stacked = kind == "stacking"
    atoms = _ring(0) + (_ring(4) if stacked else [{"el": "N", "x": 4, "y": 0, "charge": 1, "h": None, "iso": 0}])
    bonds = [{"a": s + i, "b": s + (i + 1) % 6, "type": "double" if i % 2 else "single"} for s in ((0, 6) if stacked else (0,)) for i in range(6)]
    record = {"atoms": atoms, "bonds": [*bonds, {"a": 0, "b": 8 if stacked else 6, "type": kind}]}
    assert unpack(pack(record))["bonds"][-1]["type"] == kind
    shape = Shape(record)
    middle = lambda some: [sum(shape.places[i][k] for i in some) / len(some) for k in range(3)]  # noqa: E731
    over = range(6, 12) if stacked else (6,)
    assert math.dist(middle(range(6)), middle(over)) == pytest.approx(3.5, abs=0.1)
    assert max(math.dist(shape.places[i], middle(over)) for i in range(6)) == pytest.approx(3.77, abs=0.1)  # (straight over it)


@pytest.mark.parametrize("record", [chain.peptide("CYIQNCPLG", [(0, 5)], True), chain.peptide("RPPGFSPFR"), chain.strands("dna", "GC", double=True)],
                         ids=["oxytocin", "bradykinin", "two base pairs"])
def test_a_chains_shape(record):
    shape, at = Shape(record), None
    at = shape.places
    joined = {frozenset(b[:2]) for b in shape.bonds}
    for a, b, kind, _n in shape.bonds:
        if shape.atoms[a][0] == shape.atoms[b][0] == "S":
            assert math.dist(at[a], at[b]) == pytest.approx(2.05, abs=0.15)
        elif kind == "hydrogen":
            assert 2.4 < math.dist(at[a], at[b]) < 3.4
        elif kind != "hydrogen":
            assert 0.85 < math.dist(at[a], at[b]) < 2.2
    assert min(math.dist(p, q) for i, p in enumerate(at) for j, q in enumerate(at[:i]) if frozenset((i, j)) not in joined) > 1.2
    centers = hands(record)
    assert centers
    for i, flat in centers.items():  # (each the way round that its wedge says)
        near = [n for n, _o in shape.near[i]]
        drawn = {j: (x, y, z) for j, x, y, z in flat}
        order = [n for n in near if n in drawn]
        rest = [n for n in near if n not in drawn] or ([9 ** 9] if 9 ** 9 in drawn else [])
        solid = [(j, *(at[j][k] - at[i][k] for k in range(3))) for j in order + [r for r in rest if r != 9 ** 9]]
        page = [(j, *drawn[j]) for j in order] + ([(rest[0], *drawn[9 ** 9])] if rest else [])
        assert hand(solid) == hand(page), i

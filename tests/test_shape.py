"""A molecule's shape in 3D, beside PubChem's own (tests/shapes.json: the bond lengths, angles and handedness in its 3D files)."""
import json
import math
from pathlib import Path

import pytest

from browser import molecule, pubchem
from browser.molecule import from_molfile
from browser.shape import Shape, _det

KNOWN = json.loads((Path(__file__).parent / "pubchem.json").read_text())
SHAPES = json.loads((Path(__file__).parent / "shapes.json").read_text())


def angle(p, a, i, b):
    u, v = [p[a][k] - p[i][k] for k in (0, 1, 2)], [p[b][k] - p[i][k] for k in (0, 1, 2)]
    return math.degrees(math.acos(max(-1, min(1, sum(s * t for s, t in zip(u, v)) / math.hypot(*u) / math.hypot(*v)))))


@pytest.mark.parametrize("name", SHAPES)
def test_its_like_pubchems(name):
    known = SHAPES[name]
    shape = Shape(from_molfile(known.get("sdf") or KNOWN[name]["sdf"]))
    p = shape.places
    for a, b, far in known["bonds"]:
        assert math.dist(p[a], p[b]) == pytest.approx(far, abs=0.14), (a, b)
    off = [abs(angle(p, a, i, b) - much) for a, i, b, much in known["angles"]]
    assert not off or max(off) < 15 and sum(off) / len(off) < 6
    for a, b, c, i, way in known["hands"]:
        assert _det(p[a], p[b], p[c], p[i]) * way > 0, i


@pytest.mark.parametrize("name", KNOWN)
def test_nothing_is_on_top_of_anything(name):
    shape = Shape(from_molfile(KNOWN[name]["sdf"]))
    assert all(math.isfinite(v) and abs(v) < 60 for p in shape.places for v in p)
    joined = getattr(shape, "joined", set())
    for i, p in enumerate(shape.places):
        for j in range(i):
            assert frozenset((i, j)) in joined or math.dist(p, shape.places[j]) > 1.6
    assert Shape(from_molfile(KNOWN[name]["sdf"])).places == shape.places  # (the same each time)


def test_the_two_alanines_are_mirror_images():
    one, two = (Shape(from_molfile(SHAPES[f"{way}-alanine"]["sdf"])) for way in "LD")
    center = next(i for i, near in enumerate(one.near) if len(near) == 4 and {one.atoms[n][0] for n, _ in near} == {"H", "C", "N"})
    hands = [_det(*(s.places[n] for n, _ in s.near[center][:3]), s.places[center]) for s in (one, two)]
    assert hands[0] * hands[1] < 0


def test_a_double_bond_stays_the_way_round_its_drawn():
    for name, far in (("cis-2-butene", 3.1), ("trans-2-butene", 3.9)):
        shape = Shape(from_molfile(SHAPES[name]["sdf"]))
        ends = [i for i, near in enumerate(shape.near) if shape.atoms[i][0] == "C" and sum(shape.atoms[n][0] == "H" for n, _ in near) == 3]
        assert math.dist(*(shape.places[i] for i in ends)) == pytest.approx(far, abs=0.25)


def test_odd_ones_have_a_shape_too():
    atom = lambda el, x, y=0.0: {"el": el, "x": x, "y": y, "charge": 0, "h": None, "iso": 0}  # noqa: E731
    for kind in molecule.BONDS:
        shape = Shape({"atoms": [atom("N", 0), atom("O", 1)], "bonds": [{"a": 0, "b": 1, "type": kind}]})
        assert 0.9 < math.dist(*shape.places[:2]) < 4.2, kind
    for record in ({"atoms": [], "bonds": []}, {"atoms": [atom("C", 0)], "bonds": []},
                   {"atoms": [atom("C", 0)] * 3, "bonds": [{"a": 0, "b": 1, "type": "single"}, {"a": 1, "b": 2, "type": "triple"}]},  # (all in one place)
                   {"atoms": [atom("C", 0)] + [atom("C", math.cos(n), math.sin(n)) for n in range(7)], "bonds": [{"a": 0, "b": n + 1, "type": "wedge"} for n in range(7)]}):
        assert all(math.isfinite(v) for p in Shape(record).places for v in p)


def test_a_smiles_is_told_from_a_name():
    for code in ("CC(=O)O", "c1ccccc1", "[NH4+]", "C#N", "CC(=O)Oc1ccccc1C(=O)O", "C[C@H](N)C(=O)O", "BrCCCl.O=C=O", "CCO", "CCCC"):
        assert pubchem.is_smiles(code), code
    for name in ("ATP", "NaCl", "iron(III) chloride", "2-(acetyloxy)benzoic acid", "vitamin B12", "N-acetylcysteine", "poly(A)", "(R)-carnitine", "CCCP", "NAD", "D-glucose"):
        assert not pubchem.is_smiles(name), name


def test_a_hydrogen_bond_has_its_hydrogen_along_it_and_a_metal_the_pairs_side():
    atom = lambda el, x, y=0.0: {"el": el, "x": x, "y": y, "charge": 0, "h": None, "iso": 0}  # noqa: E731
    shape = Shape({"atoms": [atom("N", 0), atom("O", 1)], "bonds": [{"a": 0, "b": 1, "type": "hydrogen"}]})
    p = shape.places
    assert math.dist(p[0], p[1]) == pytest.approx(2.8, abs=0.15)
    assert max(angle(p, 0, n, 1) for n, _ in shape.near[0]) > 160
    shape = Shape({"atoms": [atom("N", 0), atom("Fe", 1)], "bonds": [{"a": 0, "b": 1, "type": "coordinate"}]})
    assert all(angle(shape.places, n, 0, 1) > 98 for n, _ in shape.near[0]) and math.dist(*shape.places[:2]) == pytest.approx(1.87, abs=0.15)

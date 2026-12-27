"""Molecules, against what PubChem publishes of each (tests/pubchem.json: its structures, formulas and weights)."""
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from browser.molecule import Molecule

from browser import molecule as m
from browser.refused import Refused

KNOWN = json.loads((Path(__file__).parent / "pubchem.json").read_text())


@pytest.mark.parametrize("name", KNOWN)
def test_formula_and_weight_as_published(name):
    known = KNOWN[name]
    made = m.Molecule(m.from_molfile(known["sdf"]))
    assert m.checked({"atoms": made.atoms, "bonds": made.bonds}) == {"atoms": made.atoms, "bonds": made.bonds}
    assert (made.formula(), made.charge) == (known["formula"], known["charge"]) and made.wrong() == []
    digits = len(known["weight"].partition(".")[2])
    assert abs(made.weight() - float(known["weight"])) <= 1.01 * 10 ** -digits, made.weight()  # (its last digit is one off, now and then)
    # Out to a file and back: the same molecule
    again = m.Molecule(m.from_molfile(m.to_molfile({"atoms": made.atoms, "bonds": made.bonds}, name)))
    assert again.formula() == made.formula() and Counter(k["name"] for k in again.links()) == Counter(k["name"] for k in made.links())


def test_the_rules_give_nearly_every_hydrogen():
    odd = {n: [a["el"] for a in m.from_molfile(k["sdf"])["atoms"] if a["h"] is not None] for n, k in KNOWN.items()}
    assert {n: o for n, o in odd.items() if o} == {}


LINKS = {"glycine": {}, "alanylglycine": {"peptide": 1}, "glutathione": {"peptide": 1, "amide": 1}, "cystine": {"disulfide": 1},
         "adenosine-5'-triphosphate": {"phosphoanhydride": 2, "phosphoester": 1, "N-glycosidic": 1},
         "NAD+": {"phosphoanhydride": 1, "phosphoester": 2, "N-glycosidic": 2, "amide": 1}, "sucrose": {"O-glycosidic": 1}, "cholesterol": {},
         "acetyl-CoA": {"thioester": 1, "amide": 2, "phosphoester": 3, "phosphoanhydride": 1, "N-glycosidic": 1},
         "penicillin-G": {"amide": 1, "lactam": 1, "thioether": 1}, "tryptophan": {}, "palmitic-acid": {}, "adenosine": {"N-glycosidic": 1},
         "cyclic-AMP": {"phosphodiester": 1, "N-glycosidic": 1}, "glucose": {}, "urea": {"urea": 2}, "caffeine": {}, "triolein": {"ester": 3}, "heme": {}}


@pytest.mark.parametrize("name", LINKS)
def test_what_its_links_are(name):
    assert Counter(k["name"] for k in m.Molecule(m.from_molfile(KNOWN[name]["sdf"])).links()) == Counter(LINKS[name])


def test_bonds_that_arent_covalent():
    salt = m.Molecule(m.from_molfile(KNOWN["sodium-chloride"]["sdf"]))
    assert [b["type"] for b in salt.bonds] == ["ionic"] and salt.described() == ["1 ionic bond"]
    atoms = [{"el": e, "x": i, "y": 0} for i, e in enumerate(("O", "O", "N"))]
    pair = {"atoms": atoms, "bonds": [{"a": 0, "b": 1, "type": "hydrogen"}, {"a": 1, "b": 2, "type": "coordinate"}]}
    made = m.Molecule(m.checked(pair))
    assert made.formula() == "H7NO2"  # (they take none of an atom's own bonds)
    text = m.to_molfile(m.checked(pair))
    assert "V3000" in text and [b["type"] for b in m.from_molfile(text)["bonds"]] == ["hydrogen", "coordinate"]
    assert set(re.findall(r'"([\w-]+)": \(', Path(m.__file__).read_text().split("BONDS = ")[1].split("}")[0])) == set(m.BONDS)


def test_a_count_of_hydrogens_the_rules_wouldnt_give_is_kept():
    atoms = [{"el": "C", "x": 0, "y": 0, "h": 2}, {"el": "N", "x": 5, "y": 0, "h": 0}, {"el": "O", "x": 9, "y": 0}]
    for bonds in ([], [{"a": 0, "b": 2, "type": "coordinate"}]):  # (V2000, and V3000)
        made = m.checked({"atoms": atoms, "bonds": bonds})
        again = m.from_molfile(m.to_molfile(made))
        assert m.Molecule(again).formula() == m.Molecule(made).formula() == "CH4NO"
        assert [a["h"] for a in again["atoms"]] == [2, 0, None]


def test_what_cant_be():
    carbon = {"el": "C", "x": 0, "y": 0}
    five = m.checked({"atoms": [carbon] * 6, "bonds": [{"a": 0, "b": i, "type": "single"} for i in range(1, 6)]})
    assert m.Molecule(five).wrong() == [0]
    for bad in (None, {}, {"atoms": [], "bonds": []}, {"atoms": [{"el": "Xx", "x": 0, "y": 0}], "bonds": []}, {"atoms": [carbon], "bonds": [{"a": 0, "b": 4, "type": "single"}]},
                {"atoms": [{**carbon, "x": float("nan")}], "bonds": []}):
        assert m.checked(bad) is None
    for bad in ("", "a\nb\nc\nd\n", "a\nb\nc\n  1  0  0  0  0  0  0  0  0  0999 V2000\n    0.0000    0.0000    0.0000 Zz  0  0\nM  END"):
        with pytest.raises(Refused):
            m.from_molfile(bad)


def _aromatic(els, *more, n=0, charges=None):
    """A ring with aromatic bonds all the way round, and what's on it."""
    n = n or len(els)
    return Molecule({"atoms": [{"el": e, "x": float(i), "y": 0.0, "charge": (charges or {}).get(i, 0), "h": None, "iso": 0} for i, e in enumerate(els)],
                     "bonds": [*({"a": i, "b": (i + 1) % n, "type": "aromatic"} for i in range(n)), *({"a": a, "b": b, "type": t} for a, b, t in more)]})


@pytest.mark.parametrize("els, more, n, charges, says", [
    ("CCCCCC", (), 6, None, "C6H6"), ("SCCCC", (), 5, None, "C4H4S"), ("OCCCC", (), 5, None, "C4H4O"), ("NCCCC", (), 5, None, "C4H5N"),
    ("NCNCC", (), 5, None, "C3H4N2"), ("NCCCCC", (), 6, None, "C5H5N"), ("NCCCCC", (), 6, {0: 1}, "C5H6N+"), ("NCNCC", (), 5, {0: 1}, "C3H5N2+"),
    ("NCCCCC", ((0, 5, "single"),), 5, None, "C5H7N"), ("CCCCCCO", ((0, 6, "single"),), 6, None, "C6H6O"),
    ("CCCCC", (), 5, {0: -1}, "C5H5-"), ("CCCCCCC", (), 7, {0: 1}, "C7H7+"),
    ("CCCCCCNCC", ((5, 6, "aromatic"), (6, 7, "aromatic"), (7, 8, "aromatic"), (8, 0, "aromatic")), 6, None, "C8H7N"),  # (indole)
    ("CCCCCCCCCC", ((5, 6, "aromatic"), (6, 7, "aromatic"), (7, 8, "aromatic"), (8, 9, "aromatic"), (9, 0, "aromatic")), 6, None, "C10H8")])
def test_rings_drawn_with_aromatic_bonds(els, more, n, charges, says):
    made = _aromatic(els, *more, n=n, charges=charges)
    assert made.formula() == says and made.wrong() == []


def test_lone_pairs_in_an_aromatic_ring():
    assert [_aromatic(els).unshared(0) for els in ("NCCCC", "NCCCCC", "OCCCC", "SCCCC")] == [2, 2, 4, 4]


def test_pairing_is_the_longest_there_is():
    """Against every way of pairing, for a few hundred small graphs: the most of the atoms that must, then the most of all."""
    import random
    from browser.molecule import _by_turns
    rng = random.Random(3)

    def ways(free, edges):
        if not free:
            yield frozenset()
            return
        i = min(free)
        yield from ways(free - {i}, edges)
        for a, b in edges:
            if i in (a, b) and {a, b} <= free:
                yield from ({a, b} | w for w in ways(free - {a, b}, edges))
    for _ in range(300):
        n = rng.randint(2, 9)
        edges = [(a, b) for a in range(n) for b in range(a) if rng.random() < rng.choice((0.25, 0.4))]
        must = {i for i in range(n) if rng.random() < 0.6}
        may = set(range(n)) - must
        count = lambda w: (len(w & must), len(w))  # noqa: E731
        assert count(_by_turns([{"a": a, "b": b} for a, b in edges], must, may)) == max(map(count, ways(frozenset(range(n)), edges)))


def test_a_big_sheet_of_rings_is_soon_worked_out():
    import time
    rows, at = 24, {}
    for y in range(rows):  # (a triangle: more atoms of one kind than the other, so many can't be paired)
        for x in range(2 * (rows - y) + 1):
            at[x, y] = len(at)
    bonds = [{"a": i, "b": at[o], "type": "aromatic"} for (x, y), i in at.items() for o in ((x + 1, y), (x - 1, y + 1)) if o in at and (o[1] == y or x % 2)]
    made = Molecule({"atoms": [{"el": "C", "x": float(x), "y": float(y), "charge": 0, "h": None, "iso": 0} for x, y in at], "bonds": bonds})
    began = time.perf_counter()
    for _ in range(20):
        made.formula()
    assert len(at) > 550 and time.perf_counter() - began < 3

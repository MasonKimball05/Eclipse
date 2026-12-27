"""Reactions: read as they're written, and balanced, with PubChem's own molecules (tests/reactions.json)."""
import json
from pathlib import Path

import pytest

from browser import reaction
from browser.constellations import _reaction
from browser.molecule import Molecule, from_molfile, pack, unpack

KNOWN = json.loads((Path(__file__).parent / "reactions.json").read_text())["molecules"]


def mol(name):
    known = reaction.small(name)
    return known[1] if known else reaction.as_named(name, pack(from_molfile(KNOWN[name])))


def sides(text):
    left, right, _both = reaction.read(text)
    return [(n, mol(name)) for n, name in left], [(n, mol(name)) for n, name in right]


@pytest.mark.parametrize("text", [
    "glucose + ATP -> glucose 6-phosphate + ADP", "glucose 6-phosphate <-> fructose 6-phosphate", "pyruvate + NADH + H+ <-> lactate + NAD+",
    "ethanol + NAD+ -> acetaldehyde + NADH + H+", "ATP + H2O -> ADP + Pi", "succinate + FAD -> fumarate + FADH2", "urea + H2O -> 2 NH3 + CO2",
    "glucose + 6 O2 -> 6 CO2 + 6 H2O", "glycine + alanine -> glycylalanine + water", "glycerol + 3 palmitic acid -> tripalmitin + 3 H2O",
    "glucose 6-phosphate + NADP+ -> 6-phosphogluconolactone + NADPH + H+"])
def test_real_reactions_balance(text):
    assert reaction.difference(*sides(text)) == {}


@pytest.mark.parametrize("text, extra", [("acetyl-CoA + oxaloacetate + H2O -> citrate + CoA", 7), ("fumarate + H2O <-> malate", -2),
                                         ("phosphoenolpyruvate + ADP -> pyruvate + ATP", 1)])
def test_only_the_form_an_acids_drawn_in_differs(text, extra):
    off = reaction.difference(*sides(text))
    assert reaction.protons(off) == extra and reaction.said(off).startswith("Balanced, but for")


def test_what_isnt_balanced_is_said():
    off = reaction.difference(*sides("glucose + O2 -> CO2 + H2O"))
    assert reaction.protons(off) == 0 and reaction.said(off) == "Not balanced: the left has 5 C, 10 H and 5 O more"
    # (as many hydrogens as charges, but one the other way: not H⁺)
    assert reaction.protons({"H": 2, "charge": -2}) == 0 and "charge is 2 higher on the right" in reaction.said({"H": 2, "charge": -2})
    assert reaction.protons({"H": 1}) == 0


@pytest.mark.parametrize("text, numbers", [
    ("glucose + O2 -> CO2 + H2O", [1, 6, 6, 6]), ("glycerol + palmitic acid -> tripalmitin + H2O", [1, 3, 1, 3]), ("urea + H2O -> NH3 + CO2", [1, 1, 2, 1]),
    ("H2 + O2 -> H2O", [2, 1, 2]), ("H2O2 -> H2O + O2", [2, 2, 1]), ("glycine + alanine -> glycylalanine", None), ("glucose -> ethanol", None)])
def test_how_many_of_each(text, numbers):
    left, right = sides(text)
    found = reaction.solved([m for _n, m in left], [m for _n, m in right])
    assert found == numbers
    if found:
        off = reaction.difference([(n, m) for n, (_o, m) in zip(found, left)], [(n, m) for n, (_o, m) in zip(found[len(left):], right)])
        assert not off or reaction.protons(off)


def test_a_missing_water_is_found():
    assert reaction.missing(reaction.difference(*sides("glycine + alanine -> glycylalanine"))) == ("right", "H₂O", 1)
    assert reaction.missing(reaction.difference(*sides("ATP -> ADP + Pi"))) == ("left", "H₂O", 1)
    assert reaction.missing(reaction.difference(*sides("glucose + O2 -> CO2 + H2O"))) is None


@pytest.mark.parametrize("text", ["succinate -> fumarate", "lactic acid -> pyruvic acid"])
def test_hydrogen_gas_is_never_offered(text):
    off = reaction.difference(*sides(text))
    assert off == {"H": 2} and reaction.missing(off) is None and "NAD⁺" in reaction.carried(off)
    assert not reaction.carried({"H": 2, "O": 1}) and not reaction.carried({})


def test_the_links_that_change():
    assert reaction.links(*sides("glucose + ATP -> glucose 6-phosphate + ADP")) == [("phosphoanhydride", 2, 1), ("phosphoester", 1, 2)]
    assert reaction.links(*sides("glycerol + 3 palmitic acid -> tripalmitin + 3 H2O")) == [("ester", 0, 3)]


@pytest.mark.parametrize("name, formula", [("H₂O", "H2O"), ("h2o", "H2O"), ("Water", "H2O"), ("H+", "H+"), ("H⁺", "H+"), ("O2", "O2"), ("CO2", "CO2"), ("NH4+", "H4N+"),
                                           ("Pi", "H3O4P"), ("PPi", "H4O7P2"), ("HCO3-", "CHO3-"), ("NH3", "H3N"), ("H2O2", "H2O2")])
def test_small_ones_need_no_looking_up(name, formula):
    made = Molecule(unpack(reaction.small(name)[1]))
    assert made.formula() == formula and not made.wrong()


def test_reading_one():
    assert reaction.read("NAD+ + 2 H2O ⇌ 3-phosphoglycerate + H+") == ([(1, "NAD+"), (2, "H2O")], [(1, "3-phosphoglycerate"), (1, "H+")], True)
    assert reaction.read("CC(=O)O + H2O => x")[0][0] == (1, "CC(=O)O")
    for arrow, both in (("->", False), ("→", False), ("-->", False), ("=", False), ("<->", True), ("<=>", True), ("↔", True)):
        assert reaction.read(f"a {arrow} b") == ([(1, "a")], [(1, "b")], both), arrow
    assert reaction.read("4 thing -> b", {"4 thing"})[0] == [(1, "4 thing")]  # (that's its name)
    assert reaction.read("glucose + 6O2 -> 6CO2 + 2x", {"x"}) == ([(1, "glucose"), (6, "O2")], [(6, "CO2"), (2, "x")], False)
    assert reaction.read("2-phosphoglycerate -> 5x")[0::2] == ([(1, "2-phosphoglycerate")], False)
    left, right, both = reaction.read("2 a + b <-> 3 c")
    assert reaction.read(reaction.written(left, right, both)) == (left, right, both)
    assert reaction.read(f"{reaction.plain('a + b -> c')} -> d")[0] == [(1, "a+b to c")]
    for wrong in ("a + b", "a ->", "-> b", "a + -> b", "a + + b -> c", "a -> b -> c", "0 a -> b", " + ".join("abcdefghijklm") + " -> z"):
        with pytest.raises(ValueError):
            reaction.read(wrong)


def test_only_what_makes_sense_is_kept():
    good = {"id": "r1", "left": [{"n": 1, "title": "Water", "mol": mol("H2O")}], "right": [{"n": 2, "title": "x", "mol": mol("H+")}]}
    assert _reaction(good)["right"][0]["n"] == 2 and _reaction(_reaction(good)) == _reaction(good)
    for wrong in ({"left": []}, {"left": None}, {"right": [{"n": 0, "title": "", "mol": mol("H+")}]}, {"right": [{"n": True, "title": "", "mol": mol("H+")}]},
                  {"right": [{"n": 1, "mol": "nonsense"}]}, {"left": good["left"] * 13}):
        assert _reaction({**good, **wrong}) is None

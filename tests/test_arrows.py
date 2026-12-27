"""Curved arrows: the bonds and charges after each moves its pair of electrons."""
import pytest

from browser.molecule import Molecule, arrows_said, checked, pack, pushed, unpack


def drawn(text, *arrows):
    record = {**unpack(text), "arrows": [tuple((e[0], int(e[1:])) for e in a.split()) for a in arrows]}
    assert checked(record) == record == unpack(pack(record))
    return record


def after(text, *arrows):
    record = drawn(text, *arrows)
    made, why = pushed(record)
    assert not why, why
    was, now = Molecule(record), Molecule(made)
    assert was.counts() == now.counts() and was.charge == now.charge and not now.wrong() and "arrows" not in made
    assert unpack(pack(made)) == made
    return {tuple(sorted((b["a"], b["b"]))): b["type"] for b in made["bonds"]}, [a["charge"] for a in made["atoms"]]


def test_a_swap_at_a_carbon():
    """Hydroxide and bromomethane: methanol and bromide."""
    assert after("O -3 0 -1 - 0;C 0 0 0 - 0;Br 1 0 0 - 0|1 2 single", "a0 a1", "b0 a2") == ({(0, 1): "single"}, [0, 0, -1])


def test_an_amine_at_a_carbonyl():
    """The first step of making an amide."""
    assert after("N -2 0 0 - 0;C 0 0 0 - 0;O 0 1 0 - 0;O 1 0 0 - 0|1 2 double;1 3 single", "a0 a1", "b0 a2") == \
        ({(0, 1): "single", (1, 2): "single", (1, 3): "single"}, [1, 0, -1, 0])


def test_the_pair_that_moves_along():
    """Acetate's other way of being drawn, and an enolate's."""
    assert after("C 0 0 0 - 0;C 1 0 0 - 0;O 1.5 1 0 - 0;O 1.5 -1 -1 - 0|0 1 single;1 2 double;1 3 single", "a3 b2", "b1 a2") == \
        ({(0, 1): "single", (1, 2): "single", (1, 3): "double"}, [0, 0, -1, 0])
    assert after("C 0 0 0 - 0;C 1 0 0 - 0;O 2 0 -1 - 0|0 1 double;1 2 single", "a2 b1", "b0 a0") == ({(0, 1): "single", (1, 2): "double"}, [-1, 0, 0])


def test_an_h_plus_changes_hands():
    """Water's pair takes a carboxylic acid's hydrogen; and a double bond takes an H⁺, at the end that's nearer."""
    assert after("O -2 0 0 - 0;H 0 0 0 - 0;O 1 0 0 - 0;C 2 0 0 - 0;O 2 1 0 - 0|1 2 single;2 3 single;3 4 double", "a0 a1", "b0 a2") == \
        ({(0, 1): "single", (2, 3): "single", (3, 4): "double"}, [1, 0, -1, 0, 0])
    assert after("C 0 0 0 - 0;C 1 0 0 - 0;H 1.5 1.5 1 - 0|0 1 double", "b0 a2") == ({(0, 1): "single", (1, 2): "single"}, [1, 0, 0])


@pytest.mark.parametrize("text, arrows, why", [
    ("O -3 0 -1 - 0;C 0 0 0 - 0;Br 1 0 0 - 0|1 2 single", ["a0 a1"], "more bonds than it can have"),
    ("N 0 0 1 - 0;C 3 0 0 - 0;O 4 0 0 - 0|1 2 double", ["a0 a1", "b0 a2"], "no pair of electrons"),
    ("O 0 0 0 - 0;C 3 0 0 - 0;O 4 0 0 - 0|1 2 double", ["a0 b0"], "aren't beside"),
    ("C 0 0 0 - 0;C 1 0 0 - 0;O 1 2 0 - 0|0 1 aromatic", ["b0 a2"], "can't give a pair")])
def test_what_cant_be(text, arrows, why):
    made, said = pushed(drawn(text, *arrows))
    assert made is None and why in said


def test_only_arrows_that_make_sense_are_kept():
    base = "C 0 0 0 - 0;O 1 0 0 - 0|0 1 double"
    assert unpack(base + "|b0 a1")["arrows"] == [(("b", 0), ("a", 1))]
    for wrong in ("b0 b0", "b7 a1", "a0 a9", "x0 a1"):
        assert "arrows" not in unpack(f"{base}|{wrong}"), wrong
    assert unpack(base + "|b0") is None or "arrows" not in unpack(base + "|b0")
    assert unpack(base + "|b0 a1|b0 a1") is None and unpack(base + "|bx a1") is None


def test_electrons_that_arent_in_a_bond():
    made = Molecule(unpack("O 0 0 0 - 0;N 1 0 0 - 0;N 2 0 1 - 0;Cl 3 0 -1 - 0;C 4 0 -1 - 0;C 5 0 0 - 0;S 6 0 0 - 0;H 7 0 1 - 0|"))
    assert [made.unshared(i) for i in range(8)] == [4, 2, 0, 8, 2, 0, 4, 0]
    acyl = Molecule(unpack("C 0 0 0 - 0;O 1 0 0 - 0;P 2 0 0 - 0;O 3 0 0 - 0;O 2 1 0 - 0;O 2 -1 0 - 0;O 1.5 -1 0 - 0|0 1 double;2 3 double;2 4 single;2 5 single;2 6 single"))
    assert acyl.unshared(1) == 4 and acyl.unshared(2) == 0


def test_arrows_in_words():
    made = unpack("O -3 0.4 -1 - 0;C 0 0 0 - 0;Br 1 0 0 - 0;C 0 1 0 - 0|1 2 single;1 3 double|a0 a1;b0 a2;b1 a3")
    assert arrows_said(made) == ["from a lone pair on O- to C", "from the C–Br bond to Br", "from the C=C bond to C"]
    assert arrows_said({**made, "arrows": []}) == []

"""The form a molecule takes at a pH (tests/forms.json: PubChem's structures, and the charge ChEBI gives each at pH 7.3)."""
import copy
import json
from pathlib import Path

import pytest

from browser import acidity, handed, reaction
from browser.acidity import Forms, told
from browser.molecule import Molecule, from_molfile, pack, pushed, unpack

KNOWN = json.loads((Path(__file__).parent / "forms.json").read_text())


def forms(name):
    return Forms(from_molfile(KNOWN[name]["sdf"]))


@pytest.mark.parametrize("name", KNOWN)
def test_its_charge_in_a_cell(name):
    kept = forms(name)
    made = Molecule(kept.at(7.3))
    assert made.charge == KNOWN[name]["charge"] and not made.wrong()
    if KNOWN[name]["form"]:  # (the very same atoms; and found again from the charged form, it's the same)
        other = Forms(from_molfile(KNOWN[name]["form"]))
        assert made.formula() == Molecule(other.record).formula()
        assert sorted(g[0] for g in other.groups) == sorted(g[0] for g in kept.groups)
        assert Molecule(other.at(1.5)).formula() == Molecule(kept.at(1.5)).formula()


# Measured: the CRC Handbook's, as biochemistry textbooks print them
@pytest.mark.parametrize("name, measured", [("glycine", 5.97), ("L-lysine", 9.74), ("L-aspartic acid", 2.77), ("L-glutamic acid", 3.22), ("L-histidine", 7.59),
                                            ("L-arginine", 10.76), ("L-cysteine", 5.07), ("L-tyrosine", 5.66)])
def test_isoelectric_points(name, measured):
    assert forms(name).neutral() == pytest.approx(measured, abs=0.3)


def test_a_group_at_its_pka_is_half_and_half():
    glycine = forms("glycine")
    assert glycine.mean(0) == pytest.approx(1, abs=0.01) and glycine.mean(14) == pytest.approx(-1, abs=0.01) and glycine.mean(2.2) == pytest.approx(0.5, abs=0.01)
    assert "about half with H⁺" in glycine.said(2.2)[0]
    assert [Molecule(glycine.at(ph)).charge for ph in (1, 6, 12)] == [1, 0, -1]
    assert Molecule(glycine.at(6)).formula() == "C2H5NO2" and "pI about 5.8" in told("N 0 0 0 - 0;C 1 0 0 - 0;C 2 0 0 - 0;O 3 0 0 - 0;O 2 1 0 - 0|0 1 single;1 2 single;2 3 double;2 4 single")


def test_phosphate_by_itself():
    for name, charges in (("Pᵢ", (0, -1, -2, -3)), ("PPᵢ", (0, -2, -3, -4))):
        kept = Forms(unpack(reaction.SMALL[name]))
        assert tuple(Molecule(kept.at(ph)).charge for ph in (0, 5, 8, 13)) == charges


def test_whats_remembered_stays_as_it_was():
    """One is shared by every card, reaction and question it's in: nothing done with what it gives may change it."""
    mol = pack(from_molfile(KNOWN["ATP"]["sdf"]))
    kept, names = acidity.forms(mol), handed.labels(unpack(mol))
    was = copy.deepcopy((kept.record, kept.groups, names))
    for ph in (0, 4, 7.4, 14):
        form = kept.at(ph)
        kept.said(ph), kept.mean(ph), kept.neutral(), pushed({**form, "arrows": [(("b", 0), ("a", form["bonds"][0]["b"]))]})
        form["atoms"][0]["charge"], form["bonds"][0]["type"] = 9, "triple"
        form["atoms"].pop()
        form["bonds"].pop()
        got = handed.labels(unpack(mol))
        got[0].clear()
    assert (kept.record, kept.groups, handed.labels(unpack(mol))) == was and acidity.forms(mol) is kept


def _drawn(atoms, bonds):
    return {"atoms": [{"el": e, "x": float(n % 4), "y": float(n // 4), "charge": 0, "h": None, "iso": 0} for n, e in enumerate(atoms)],
            "bonds": [{"a": a, "b": b, "type": t} for a, b, t in bonds]}


def test_uric_acid_is_urate_in_the_blood():
    """pKa 5.4 (Merck Index), from its N3."""
    s, d = "single", "double"
    uric = _drawn("NCNCCCOONCNO", [(0, 1, s), (1, 2, s), (2, 3, s), (3, 4, d), (4, 5, s), (5, 0, s), (1, 6, d), (5, 7, d), (3, 8, s), (8, 9, s), (9, 10, s),
                                   (10, 4, s), (9, 11, d)])
    kept = Forms(uric)
    assert [(k, i) for k, i, _w in kept.groups] == [("uric", 2)] and round(kept.mean(7.4), 1) == -1 and round(kept.mean(3)) == 0
    again = Forms(kept.at(7.4))
    assert [(k, i) for k, i, _w in again.groups] == [("uric", 2)] and again.mean(7.4) == pytest.approx(kept.mean(7.4))


def test_cytosine_by_itself():
    """pKa 4.45 for its ring N and 12.2 for its N–H (CRC Handbook)."""
    s, d = "single", "double"
    for order in ([(0, 1, s), (1, 2, s), (2, 3, d), (3, 4, s), (4, 5, d), (5, 0, s), (1, 6, d), (3, 7, s)],):
        kept = Forms(_drawn("NCNCCCON", order))
        assert sorted(g[0] for g in kept.groups) == ["base", "cytosine"]
        assert [round(kept.mean(ph)) for ph in (2, 7, 9.5, 13.5)] == [1, 0, 0, -1]
        assert sorted(g[0] for g in Forms(kept.at(2)).groups) == sorted(g[0] for g in Forms(kept.at(13.5)).groups) == ["base", "cytosine"]


def test_aminopyridines():
    """Measured: 2-aminopyridine 6.8, 4-aminopyridine 9.1 (CRC Handbook): the ring N takes the H⁺, not the NH₂."""
    ring = [(i, (i + 1) % 6, "single" if i % 2 else "double") for i in range(6)]
    for at, kind, charge in ((1, "2-amino", 0), (3, "4-amino", 1)):
        kept = Forms(_drawn("NCCCCCN", [*ring, (at, 6, "single")]))
        assert [g[:2] for g in kept.groups] == [(kind, 0)] and round(kept.mean(7.4)) == charge
        assert [g[:2] for g in Forms(kept.at(3)).groups] == [(kind, 0)]

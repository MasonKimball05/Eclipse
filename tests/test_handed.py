"""R, S, E and Z, against the names PubChem gives (tests/labels.json)."""
import json
import re
from pathlib import Path

import pytest

from browser import handed
from browser.molecule import Molecule, from_molfile, unpack

KNOWN = json.loads((Path(__file__).parent / "labels.json").read_text())
AWAY = {"wedge": "hash", "hash": "wedge"}


def flipped(record):
    """Its mirror image."""
    return {**record, "bonds": [{**b, "type": AWAY.get(b["type"], b["type"])} for b in record["bonds"]]}


@pytest.mark.parametrize("name", KNOWN)
def test_as_pubchem_names_it(name):
    known, record = KNOWN[name], from_molfile(KNOWN[name]["sdf"])
    centers, doubles = handed.labels(record)
    found = [k for k in (*centers.values(), *doubles.values()) if k]
    assert sorted(found) == sorted(re.findall(r"(?<![A-Za-z])\d*[a-z]*([RSEZ])(?=[,)])", known["name"]))
    assert len(found) == known["centers"] + known["doubles"]
    # (in a mirror, each R is an S, and a double bond is what it was. And drawn from right to left instead, with wedge and dash swapped, it's the same)
    other, same = handed.labels(flipped(record))
    assert other == {i: {"R": "S", "S": "R", "": ""}[k] for i, k in centers.items()} and same == doubles
    turned = {**flipped(record), "atoms": [{**a, "x": -a["x"]} for a in record["atoms"]]}
    assert handed.labels(turned) == (centers, doubles)


def test_what_isnt_drawn_isnt_said():
    record = from_molfile(KNOWN["L-alanine"]["sdf"])
    plain = {**record, "bonds": [{**b, "type": "single"} for b in record["bonds"]]}
    assert list(handed.labels(plain)[0].values()) == [""] and handed.said(handed.labels(plain)) == "1 not drawn either way"
    # Two alike on a carbon, or a double bond in a small ring: nothing to say
    assert handed.labels(unpack("C 0 0 0 - 0;C 1 0 0 - 0;C -1 0 0 - 0;O 0 1 0 - 0|0 1 single;0 2 single;0 3 wedge")) == ({}, {})
    # A double bond that a file says goes either way
    file = "\n".join(["", "", "", "  4  3  0  0  0  0  0  0  0  0999 V2000", *(f"{x:10.4f}{y:10.4f}    0.0000 C   0  0" for x, y in ((0, 0), (1, 0), (1.5, 0.9), (-0.5, 0.9))),
                      "  1  2  2  3", "  2  3  1  0", "  1  4  1  0", "M  END"])
    assert list(handed.labels(from_molfile(file))[1].values()) == [""]
    assert list(handed.labels(from_molfile(file.replace("  1  2  2  3", "  1  2  2  0")))[1].values()) == ["Z"]


def test_a_symmetrical_one_ends():
    cube = "|".join([";".join(f"C {i} {i % 3} 0 - 0" for i in range(8)), ";".join(f"{a} {b} single" for a, b in
                     ((0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)))])
    assert handed.centers(Molecule(unpack(cube))) == {}

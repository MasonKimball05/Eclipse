"""A molecule at a pH, its R and S, its lone pairs, and curved arrows to follow, on a biochemistry project's page."""
import json
import os
from pathlib import Path

from live_helpers import pause, wait_until
from test_biochem import drag, lab  # noqa: F401 (a fixture)

from browser import chain, model_view, molecule

SHOTS = os.environ.get("NATIVE_SHOTS")
TESTS = Path(__file__).parents[1]
FORMS, LABELS = (json.loads((TESTS / f"{n}.json").read_text()) for n in ("forms", "labels"))
SWAP = "O -3 0.4 -1 - 0;C 0 0 0 - 0;Br 1 0 0 - 0|1 2 single"


def shot(widget, name):
    if SHOTS:
        widget.grab().save(f"{SHOTS}/{name}.png")


def add(feature, one, there, title, sdf="", mol=""):
    entry = feature.store.add_molecule(one, title, mol or molecule.pack(molecule.from_molfile(sdf)))
    assert wait_until(lambda: there().molecules.cards and there().molecules.cards[0].entry is entry, 3)
    return there().molecules.cards[0]


def test_a_molecule_at_a_ph(window, lab):  # noqa: F811
    feature, one, there = lab
    card = add(feature, one, there, "ATP", FORMS["ATP"]["sdf"])
    before = card.entry["mol"]
    assert not card.ph.isVisibleTo(card) and "charge" not in card.about.text()
    card.acid.click()
    assert "charge −4" in card.about.text() and "about −3.9" in card.groups.text() and "phosphate, second H⁺ (pKa about 6.5)" in card.groups.text()
    pause(0.3)
    shot(there(), "ph_atp")
    card.slide.setValue(40)
    assert card.ph.value() == 4 and "charge −3" in card.about.text() and molecule.Molecule(card.drawing.record).charge == -3
    # Its model's of the same form; the molecule kept is as it was; and the page made again shows it so still
    card.solid.click()
    assert wait_until(lambda: card.model.model.shape is not None, 10)
    card.ph.setValue(9)
    assert wait_until(lambda: card.model.model.shape is not None, 10)
    feature.store.change_molecule(one, card.entry, note="Energy")
    assert wait_until(lambda: there().molecules.cards[0] is not card, 3)
    card = there().molecules.cards[0]
    assert card.entry["mol"] == before and card.acid.isChecked() and card.ph.value() == 9 and "charge −4" in card.about.text()
    card.ph.setValue(2)
    assert card.slide.value() == 20
    kept = molecule.pack(card.record)
    card.keep_form.click()
    assert one["molecules"][0]["title"] == "ATP, pH 2" and one["molecules"][0]["mol"] == kept != before
    assert wait_until(lambda: len(there().molecules.cards) == 2, 3)
    there().molecules.cards[1].keep_form.click()  # (a second time: it's there)
    assert len(one["molecules"]) == 2
    card = there().molecules.cards[1]
    card.acid.click()
    assert not card.slide.isVisibleTo(card) and "charge" not in card.about.text() and card.record == molecule.unpack(before)


def test_r_and_s_and_lone_pairs(window, lab):  # noqa: F811
    feature, one, there = lab
    card = add(feature, one, there, "Prostaglandin E2", LABELS["prostaglandin E2"]["sdf"])
    assert card.names.text() == "3 R · 1 S · 1 E · 1 Z" and card.names.isVisibleTo(card)
    card.names.click()
    card.pairs.click()
    pause(0.2)
    shot(there(), "names_pge2")
    assert card.drawing.names and card.drawing.pairs and not card.drawing.picture().isNull()
    card = add(feature, one, there, "Ethane", mol="C 0 0 0 - 0;C 1 0 0 - 0|0 1 single")
    assert not any(b.isVisibleTo(card) for b in (card.names, card.pairs, card.acid))


def test_arrows_are_drawn_and_followed(window, lab):  # noqa: F811
    feature, one, there = lab
    add(feature, one, there, "Step 1", mol=SWAP).edit()
    form = feature.dialog
    pause(0.2)
    form.pick(("arrow", None))
    assert form.pairs.isChecked() and not form.follow.isEnabled()
    at = form.sketch.places()
    drag(form.sketch, at[0], at[1])
    assert form.sketch.record["arrows"] == [(("a", 0), ("a", 1))]
    form.follow.click()
    assert "more bonds than it can have" in form.wrong.text()
    assert form.sketch.record.get("arrows")  # (nothing's changed)
    drag(form.sketch, (at[1] + at[2]) / 2, at[2])
    assert form.sketch.record["arrows"][1] == (("b", 0), ("a", 2))
    assert "more bonds" not in form.wrong.text()  # (what was wrong before this arrow isn't now)
    pause(0.2)
    shot(form, "arrows_form")
    # The eraser takes one away, by clicking it, and Undo brings it back
    a, turn, b = form.sketch._curve(*form.sketch.record["arrows"][0], form.sketch.places(), form.sketch.unit())
    form.pick(("erase", None))
    form.sketch.use(a * 0.25 + turn * 0.5 + b * 0.25)
    assert form.sketch.record["arrows"] == [(("b", 0), ("a", 2))]
    form.sketch.undo()
    # An atom that goes takes its arrows with it, and the others' ends are still theirs
    form.sketch.use(at[0], None, 0)
    assert form.sketch.record["arrows"] == [(("b", 0), ("a", 1))]
    form.sketch.undo()
    form.save()
    assert wait_until(lambda: "arrows" in there().molecules.cards[0].record, 3)
    card = there().molecules.cards[0]
    pause(0.3)
    shot(there(), "arrows_card")
    card.next_step()
    form = feature.dialog
    assert form.name.text() == "Step 2" and molecule.Molecule(form.sketch.record).formula() == "CH4BrO-" and "arrows" not in form.sketch.record
    pause(0.3)
    shot(form, "arrows_next")
    form.save()
    assert [m["title"] for m in one["molecules"]] == ["Step 2", "Step 1"]


def test_a_reaction_at_a_ph(window, lab, monkeypatch):  # noqa: F811
    feature, one, there = lab
    for name in ("ATP", "ADP"):
        add(feature, one, there, name, FORMS[name]["sdf"])
    there().molecules.react()
    form = feature.dialog
    form.words.setText("ATP + H2O -> ADP + Pi")
    form.make()
    assert form.about.text().startswith("Balanced: ") and not form.ph.isVisibleTo(form)
    form.acid.click()
    assert "At pH 7.4 it gives off 1 H⁺" in form.about.text() and form.add.text() == "Add H⁺ on the Right"
    form.add.click()
    assert form.words.text() == "ATP + H2O → ADP + Pi + H⁺" and form.about.text().startswith("Balanced: ")
    pause(0.3)
    shot(form, "ph_reaction")
    form.save()
    kept = one["reactions"][0]
    assert kept["ph"] == 7.4 and molecule.Molecule(molecule.unpack(kept["left"][0]["mol"])).charge == 0  # (kept as it was looked up)
    assert wait_until(lambda: there().molecules.reactions, 3)
    assert "drawn at pH 7.4" in there().molecules.reactions[0].balance.text() and not there().molecules.reactions[0].fresh


def test_the_slider_with_the_model_showing(window, lab, monkeypatch):  # noqa: F811
    """Dragged from one end to the other: only the form it stops at has its shape worked out, whatever it went by."""
    feature, one, there = lab
    started = []
    class Slow(model_view.Shape):  # noqa: E306
        def __init__(self, record):
            started.append(record)
            super().__init__(record)
    monkeypatch.setattr(model_view, "Shape", Slow)
    card = add(feature, one, there, "Slide", mol=molecule.pack(chain.peptide("DEHCYKRDEHCYKR")))
    card.acid.click()
    card.solid.click()
    assert wait_until(lambda: card.model.model.shape is not None, 20)
    started.clear()
    for tenths in range(0, 141):
        card.slide.setValue(tenths)
    before = card.model
    assert wait_until(lambda: card.model is not before and card.model.model.shape is not None, 20)
    assert len(started) == 1 and molecule.Molecule(card.record).charge < -5

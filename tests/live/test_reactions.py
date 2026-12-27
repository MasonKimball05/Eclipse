"""Reactions on a biochemistry project's page. PubChem isn't asked: tests/reactions.json is what it said."""
import json
import os
from pathlib import Path

import pytest
from live_helpers import pause, wait_until
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtWidgets import QApplication, QMenu
from test_biochem import lab  # noqa: F401 (a fixture)

from browser import molecule, pubchem, reaction

SHOTS = os.environ.get("NATIVE_SHOTS")
KNOWN = json.loads((Path(__file__).parents[1] / "reactions.json").read_text())["molecules"]


def shot(widget, name):
    if SHOTS:
        widget.grab().save(f"{SHOTS}/{name}.png")


@pytest.fixture
def asked(monkeypatch):
    names = []

    def find(self, typed, done):
        names.append(typed)
        sdf = KNOWN.get(typed)
        done(*(({"title": typed, "cid": 100 + len(names), "record": molecule.from_molfile(sdf)}, "") if sdf else (None, "PubChem has no compound by that name")))
    monkeypatch.setattr(pubchem.Lookup, "find", find)
    return names


def write(there, feature, words):
    there().molecules.react()
    form = feature.dialog
    form.words.setText(words)
    form.make()
    return form


def test_a_reaction_is_written_looked_up_and_kept(window, lab, asked):  # noqa: F811
    feature, one, there = lab
    form = write(there, feature, "glucose + ATP -> glucose 6-phosphate + ADP")
    assert not asked and not form.save_btn.isEnabled() and not form.find.isHidden()  # (nothing's sent till you ask)
    form.look_up()
    assert asked == ["glucose", "ATP", "glucose 6-phosphate", "ADP"]
    assert form.about.text().startswith("Balanced: ") and "phosphoanhydride 2 → 1" in form.links.text()
    form.over.setText("hexokinase")
    form.under.setText("Mg²⁺")
    form.name.setText("First step of glycolysis")
    form.make()
    pause(0.3)
    shot(form, "rx_form")
    form.save()
    kept = one["reactions"][0]
    assert kept["over"] == "hexokinase" and [s["title"] for s in kept["right"]] == ["glucose 6-phosphate", "ADP"]
    assert wait_until(lambda: len(there().molecules.reactions) == 1, 3)
    card = there().molecules.reactions[0]
    pause(0.3)
    shot(there(), "rx_card")
    # Its molecules go in the list when asked to, once
    card.keep()
    assert [m["title"] for m in one["molecules"]] == ["glucose", "ATP", "glucose 6-phosphate", "ADP"] and all(m["cid"] for m in one["molecules"])
    assert wait_until(lambda: not there().molecules.reactions[0].fresh, 3)
    if SHOTS:
        there().molecules.reactions[0].equation.picture().save(f"{SHOTS}/rx_paper.png")
    # Written again, everything in it is known
    asked.clear()
    there().molecules.reactions[0].edit()
    form = feature.dialog
    assert form.parts is not None and form.words.text() == "glucose + ATP → glucose 6-phosphate + ADP" and form.name.text() == "First step of glycolysis"
    form.both.click()
    form.save()
    assert one["reactions"][0]["both"] and len(one["reactions"]) == 1 and not asked
    assert wait_until(lambda: there().molecules.reactions, 3)
    there().molecules.reactions[0].remove()
    assert not one["reactions"]


def test_its_balanced_for_you(window, lab, asked):  # noqa: F811
    feature, one, there = lab
    form = write(there, feature, "glucose + O2 -> CO2 + H2O")
    form.look_up()
    assert form.about.text().startswith("Not balanced: ") and form.add.isHidden()
    form.balance.click()
    assert form.words.text() == "glucose + 6 O2 → 6 CO2 + 6 H2O" and form.about.text().startswith("Balanced: ") and form.balance.isHidden()
    pause(0.2)
    shot(form, "rx_burn")
    form.words.setText("glycine + alanine -> glycylalanine")
    form.make()
    form.look_up()
    assert form.add.text() == "Add H₂O on the Right" and form.balance.isHidden()
    form.add.click()
    assert form.words.text().endswith("glycylalanine + H₂O") and form.about.text().startswith("Balanced: ")
    form.words.setText("glycine + unobtainium -> glycylalanine")
    form.make()
    form.look_up()
    assert "unobtainium: PubChem has no compound by that name" in form.about.text() and not form.save_btn.isEnabled()
    form.words.setText("ATP + ")
    form.make()
    assert "arrow" in form.about.text() and form.find.isHidden()


def test_a_long_one_goes_off_to_the_side(window, lab, asked):  # noqa: F811
    feature, one, there = lab
    form = write(there, feature, "acetyl-CoA + oxaloacetate + H2O <-> citrate + CoA")
    form.look_up()
    assert "7 H⁺" in form.about.text()
    form.over.setText("citrate synthase")
    form.save()
    assert wait_until(lambda: there().molecules.reactions, 3)
    pause(0.3)
    card = there().molecules.reactions[0]
    assert card.scroll.horizontalScrollBar().maximum() > 0
    shot(there(), "rx_long")
    # Over it, the wheel still moves the page
    window.resize(window.width(), 420)  # (short enough that there's some to scroll)
    pause(0.3)
    bar, over = there().scroll.verticalScrollBar(), card.equation
    assert bar.maximum() > 0
    before, widget, at = bar.value(), over, QPoint(100, 60)
    while widget is not None:  # (what it isn't for passes it to what it's in: Qt does that itself for real ones only)
        event = QWheelEvent(QPointF(at), QPointF(widget.mapToGlobal(at)), QPoint(0, -120), QPoint(0, -120), Qt.MouseButton.NoButton,
                            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        if QApplication.sendEvent(widget, event) and event.isAccepted():
            break
        at, widget = widget.mapToParent(at), widget.parentWidget()
    assert wait_until(lambda: bar.value() > before, 2) and card.scroll.verticalScrollBar().maximum() == 0
    if SHOTS:
        card.equation.picture().save(f"{SHOTS}/rx_long_paper.png")


def test_inserting_and_having_it_back(window, lab, asked, monkeypatch):  # noqa: F811
    feature, one, there = lab
    form = write(there, feature, "")
    for what in ("glucose", "ATP", "→", "ADP", "Pᵢ"):
        form.put(what)
    assert form.words.text().strip() == "glucose + ATP → ADP + Pᵢ"
    form.words.setCursorPosition(0)
    form.put("H₂O")
    assert form.words.text() == "H₂O + glucose + ATP → ADP + Pᵢ"
    form.look_up()
    menus = []
    monkeypatch.setattr(QMenu, "popup", lambda self, *_a: menus.append([a.text() for a in self.actions()]))
    form._menu()
    assert menus[0][-1] == "Small Ones" and len(menus[0]) == 3  # (no molecules of yours yet)
    # Closed by accident: Reopen has it all, with nothing to look up again
    said = []
    monkeypatch.setattr(feature.window, "toast", lambda *a, **_k: said.append(a))
    words = form.words.text()
    form.reject()
    assert said[-1][0] == "Reaction not saved" and len(said) == 1
    asked.clear()
    said[-1][1]()
    form = feature.dialog
    assert form.words.text() == words and form.parts is not None and not asked
    # Closed again at once, and its pH with it
    form.acid.click()
    form.ph.setValue(3)
    form.reject()
    assert len(said) == 2
    said[-1][1]()
    form = feature.dialog
    assert form.words.text() == words and form.acid.isChecked() and form.ph.value() == 3 and form.parts["ph"] == 3
    form.save()
    assert len(said) == 2 and len(one["reactions"]) == 1


def test_inserting_the_pages_own(window, lab, asked, monkeypatch):  # noqa: F811
    """Whatever they're called: put in from the menu, each is the page's own, with nothing to look up."""
    feature, one, there = lab
    titles = ["Step 1", "ATP, pH 2", "Mg + ATP", "NAD+", "2 ATP", "a -> b", "R&D"]
    for n, title in enumerate(titles):
        feature.store.add_molecule(one, title, f"C 0 0 0 - 0;C 1 0 0 - 0;{'N' if n % 2 else 'O'} {n + 2} 1 0 - 0|0 1 single;1 2 single")
    own = {reaction.plain(m["title"]): m["mol"] for m in one["molecules"]}
    form, menus = write(there, feature, ""), []
    monkeypatch.setattr(QMenu, "popup", lambda self, *_a: menus.append(self))
    asked.clear()
    form._menu()
    mine = {a.text().replace("&&", "&"): a for a in menus[0].actions()[2].menu().actions()}
    assert menus[0].actions()[2].text() == "Your Molecules" and list(mine) == list(own) and len(mine) == len(titles)
    names = list(mine)
    for name in names[:4]:
        mine[name].trigger()
    menus[0].actions()[0].trigger()
    for name in names[4:]:
        mine[name].trigger()
    assert form.parts is not None and not asked, form.about.text()
    got = [s for side in ("left", "right") for s in form.parts[side]]
    assert [(s["n"], s["title"]) for s in got] == [(1, n) for n in names]
    assert all(s["mol"] == own[s["title"]] for s in got if s["title"] != "NAD+")  # (whose charge is put right)
    assert len(form.parts["left"]) == 4

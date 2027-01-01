"""A biochemistry project: its molecules, looked up, drawn, opened and saved. PubChem is stood in for: what it sends is what it
really sent (tests/pubchem.json)."""
import json
import os
from pathlib import Path

import pytest
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtTest import QTest

from browser import chem_page, constellations, molecule
from live_helpers import pause, wait_until

KNOWN = json.loads((Path(__file__).parents[1] / "pubchem.json").read_text())
SHOTS = os.environ.get("NATIVE_SHOTS")


@pytest.fixture
def lab(window, monkeypatch):
    feature = window.feature("constellations")

    def find(typed, done):
        known = KNOWN.get(typed)
        done(*(({"title": known["title"], "cid": known["cid"], "record": molecule.from_molfile(known["sdf"])}, "") if known else
               (None, "PubChem has no compound by that name")))
    monkeypatch.setattr(feature.lookup, "find", find)
    one = feature.store.new("Energy in the cell", kind="biochem")
    window.store.add_room(one["id"], one["name"], window.store.outer_space)
    feature.open(one)
    assert wait_until(lambda: feature.page is not None if hasattr(feature, "page") else page(window) is not None, 5)
    yield feature, one, lambda: page(window)
    if feature.dialog is not None:
        try:
            feature.dialog.close()
        except RuntimeError:
            pass
    feature.store.delete(one)


def page(window):
    from browser.constellation_page import ConstellationPage
    return next((p for p in window.findChildren(ConstellationPage) if p.isVisible()), None)


def _shot(widget, name):
    if SHOTS:
        widget.grab().save(f"{SHOTS}/{name}.png")


def look_up(there, name):
    view = there().molecules
    view.box.setText(name)
    view.look_up()
    pause(0.3)


def test_compounds_are_looked_up_and_their_links_shown(window, lab):
    feature, one, there = lab
    assert there().molecules is not None and not one["molecules"]
    for name in ("glutathione", "adenosine-5'-triphosphate"):
        look_up(there, name)
    assert [m["title"] for m in one["molecules"]] == ["5'-Atp", "Glutathione"]
    card = there().molecules.cards[0]
    assert "C₁₀H₁₆N₅O₁₃P₃ · 507.18 g/mol" in card.about.text()
    button = card.links["phosphoanhydride"]
    button.click()
    assert button.text() == "2 phosphoanhydrides" and len(card.drawing.lit) == 4
    if SHOTS:
        window.grab().save(f"{SHOTS}/biochem.png")
    button.click()
    assert not card.drawing.lit
    look_up(there, "glutathione")  # (again)
    assert len(one["molecules"]) == 2 and "here already" in there().molecules.said.text()
    look_up(there, "nothing such")
    assert "no compound" in there().molecules.said.text() and there().molecules.box.text() == "nothing such"
    undo = feature.store.remove_molecule(one, one["molecules"][0])
    undo()
    assert [m["title"] for m in one["molecules"]] == ["5'-Atp", "Glutathione"]
    assert constellations._checked(json.loads(json.dumps(one)), one["id"]) == one


def test_one_is_drawn_and_changed(window, lab, tmp_path):
    feature, one, there = lab
    there().molecules.draw()
    form = feature.dialog
    pause(0.3)
    pen = form.sketch
    click = lambda at: QTest.mouseClick(pen, Qt.MouseButton.LeftButton, pos=at.toPoint())  # noqa: E731
    click(QPointF(300, 200))  # (a bond: ethane)
    assert pen.made.formula() == "C2H6"
    click(pen.places()[1])  # (and on from its end: propane)
    assert pen.made.formula() == "C3H8" and "44.10" in form.about.text()
    form.pick(("atom", "O"))
    click(pen.places()[2])
    assert pen.made.formula() == "C2H6O"
    form.pick(("bond", "double"))
    a, b = pen.places()[1:3]
    click((a + b) / 2)
    assert pen.made.formula() == "C2H4O"
    pen.undo()
    pen.redo()
    assert pen.made.formula() == "C2H4O"
    # Every type of bond is there to pick, and draws
    assert {t[1] for t in form.tools if t[0] == "bond"} == set(molecule.BONDS)
    for n, kind in enumerate(molecule.BONDS):
        form.pick(("bond", kind))
        QTest.mousePress(pen, Qt.MouseButton.LeftButton, pos=QPointF(40 + n * 48, 330).toPoint())
        QTest.mouseRelease(pen, Qt.MouseButton.LeftButton, pos=QPointF(72 + n * 48, 312).toPoint())
    assert [b["type"] for b in pen.record["bonds"][2:]] == list(molecule.BONDS)
    pause(0.2)
    if SHOTS:
        form.grab().save(f"{SHOTS}/biochem_draw.png")
    for _ in molecule.BONDS:
        pen.undo()
    assert pen.made.formula() == "C2H4O"
    form.name.setText("Acetaldehyde")
    form.save()
    pause(0.3)
    assert one["molecules"][0]["title"] == "Acetaldehyde"
    # To a file, and back in
    saved = tmp_path / "a.mol"
    there().molecules.cards[0].write(saved)
    feature.store.remove_molecule(one, one["molecules"][0])
    pause(0.3)
    there().molecules.take_file(saved)
    assert molecule.Molecule(molecule.unpack(one["molecules"][0]["mol"])).formula() == "C2H4O" and one["molecules"][0]["title"] == "Acetaldehyde"
    (tmp_path / "bad.mol").write_text("no")
    pause(0.3)
    there().molecules.take_file(tmp_path / "bad.mol")
    assert "couldn't be read" in there().molecules.said.text()


def drag(widget, *spots):
    """With the left button, by events of its own: the real pointer stays yours."""
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QApplication
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    kinds = [QEvent.Type.MouseButtonPress, *[QEvent.Type.MouseMove] * (len(spots) - 1), QEvent.Type.MouseButtonRelease]
    for kind, at in zip(kinds, [*spots, spots[-1]]):
        up = kind == QEvent.Type.MouseButtonRelease
        QApplication.sendEvent(widget, QMouseEvent(kind, at, widget.mapToGlobal(at), none if kind == QEvent.Type.MouseMove else left, none if up else left,
                                                   Qt.KeyboardModifier.NoModifier))


def test_a_molecule_is_turned_in_3d(window, lab):
    feature, one, there = lab
    look_up(there, "glutathione")
    card = there().molecules.cards[0]
    card.links["peptide"].click()
    card.solid.click()
    assert wait_until(lambda: card.model.model.shape is not None, 5) and card.flat.isHidden() and card.model.isVisible()
    model = card.model.model
    assert model.lit == set(card.links["peptide"].bonds)
    before = model.turned
    drag(model, QPointF(200, 100), QPointF(230, 110), QPointF(290, 130))
    assert model.turned != before and not card.model.said.text().startswith("Carbon")
    seen = model._seen()
    sulfur = next(i for i, a in enumerate(model.shape.atoms) if a[0] == "S")
    model.reset()
    model.choose(("atom", sulfur))
    assert card.model.said.text().startswith("Sulfur, joined to 2: bent")
    front = max(range(len(seen)), key=lambda i: model._seen()[i][2])
    x, y, *_ = model._seen()[front]
    drag(model, QPointF(x, y))
    assert model.chosen == ("atom", front)
    card.model.filling.click()
    card.model.hydrogens.click()
    assert model.filling and not model.hydrogens
    model.grab()
    card.model.filling.click()
    card.model.hydrogens.click()
    model.choose(None)
    if SHOTS:
        there().scroll.verticalScrollBar().setValue(260)
        pause(0.2)
        window.grab().save(f"{SHOTS}/biochem_3d.png")
    model.turn(0.8, 0.3)
    turned = model.turned
    feature.store.change_molecule(one, one["molecules"][0], note="An antioxidant")  # (the page is made again: still in 3D)
    pause(0.3)
    card = there().molecules.cards[0]
    assert card.solid.isChecked() and card.flat.isHidden() and card.model.model.turned == turned
    card.solid.click()
    assert not card.flat.isHidden() and card.model.isHidden()


def test_the_model_follows_what_you_draw(window, lab):
    feature, one, there = lab
    there().molecules.draw()
    form = feature.dialog
    pause(0.3)
    pen, model = form.sketch, form.solid.model
    middle = QPointF(pen.width() / 2, 200)
    form.pick(("ring", (6, True)))
    drag(pen, middle)
    assert pen.made.formula() == "C6H6" and wait_until(lambda: model.shape is not None and len(model.shape.atoms) == 12, 5)
    a, b = (pen.places()[pen.record["bonds"][0][e]] for e in "ab")
    drag(pen, (a + b) / 2)  # (sharing a bond: naphthalene)
    assert pen.made.formula() == "C10H8" and not pen.made.wrong()
    form.pick(("ring", (5, False)))
    far = max(range(10), key=lambda i: pen.places()[i].x())
    drag(pen, pen.places()[far])
    assert len(pen.record["atoms"]) == 14
    pen.undo()
    # A bond dragged round to an atom that's there joins up with it
    pen.set({"atoms": [], "bonds": []})
    pen.fit()
    form.pick(("bond", "single"))
    drag(pen, middle)
    for _ in range(2):
        start = pen.places()[-1]
        turn = 150 if len(pen.record["atoms"]) == 2 else 270
        from math import cos, radians, sin
        end = start + QPointF(cos(radians(turn)), -sin(radians(turn))) * pen.unit()
        drag(pen, start, (start + end) / 2, end)
    assert pen.made.formula() == "C3H6"  # (cyclopropane: three atoms, not four)
    # What a click would do shows before it's done, and changes nothing
    was = pen.record
    pen.inside, pen.now, pen.over = True, pen.places()[0], 0
    pen.grab()
    assert pen.record is was and pen.made.formula() == "C3H6"
    # A bond clicked in the model lights up in the drawing
    pen.set(molecule.from_molfile(KNOWN["adenosine"]["sdf"]))
    pen.fit()
    assert wait_until(lambda: model.shape is not None and len(model.shape.atoms) == 32, 5)
    double = next(i for i, b in enumerate(model.shape.bonds) if b[2] == "double")
    model.choose(("bond", double))
    assert "Double bond between" in form.solid.said.text() and "Å" in form.solid.said.text() and pen.lit == {model.shape.bonds[double][3]}
    pause(0.2)
    if SHOTS:
        form.grab().save(f"{SHOTS}/biochem_draw3d.png")
    room = form.screen().availableGeometry()
    assert form.width() <= room.width() and form.height() <= room.height()
    top = lambda w: w.mapTo(form, w.rect().topLeft()).y()  # noqa: E731
    assert top(model) + model.height() <= top(form.solid.hydrogens) and top(form.solid) + form.solid.height() <= top(form.save_btn)
    assert top(pen) >= top(form.undo) + form.undo.height() and top(pen) + pen.height() <= top(form.about)


def test_it_has_what_a_paper_has(window, lab):
    feature, one, there = lab
    assert list(there().views) == ["molecules", "list", "draft", "map", "ask", "documents"]
    there().set_view("list")
    pause(0.3)
    assert there().molecules is None and there().copy_all is not None
    assert "molecule" not in constellations.progress(one)
    assert any(c[0] == "Molecules" for c in feature.commands())


def test_asking_about_them(window, lab, monkeypatch):
    from test_constellation_ask import FakeAI
    ai = FakeAI()
    monkeypatch.setattr(window, "assistant", lambda other=False: ai)
    feature, one, there = lab
    look_up(there, "glutathione")
    there().set_view("ask")
    pause(0.3)
    ask = there().ask
    assert "your molecules" in ask.about.text() and ask.starters[0].text() == "What are these for?" and not ai.asked
    ask.starters[1].click()
    assert len(ai.asked) == 1 and "307.33 g/mol" in ai.asked[0]
    ai.requests[0].finished.emit("Its peptide bond is flat.")
    pause(0.3)
    assert one["asked"][-1]["answer"] == "Its peptide bond is flat."


def test_what_comes_toward_you_does_in_3d(window):
    from browser.model_view import Model, describe_atom, make
    atom = lambda el, x, y=0.0: {"el": el, "x": x, "y": y, "charge": 0, "h": None, "iso": 0}  # noqa: E731
    for kind, way in (("wedge", 1), ("hash", -1)):
        shape = make({"atoms": [atom("C", 0), atom("N", 0, 1), atom("O", 0.87, -0.5), atom("F", -0.87, -0.5)],
                      "bonds": [{"a": 0, "b": 1, "type": kind}, {"a": 0, "b": 2, "type": "single"}, {"a": 0, "b": 3, "type": "single"}]})
        model = Model(window.theme, shape)
        model.resize(300, 300)
        model.turned = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        seen = model._seen()
        hydrogen = next(n for n, _ in shape.near[0] if shape.atoms[n][0] == "H")
        assert (seen[1][2] - seen[hydrogen][2]) * way > 0
    metal = make({"atoms": [atom("Pt", 0), *[atom("Cl", x, y) for x, y in ((0, 1), (1, 0), (0, -1), (-1, 0))]], "bonds": [{"a": 0, "b": n, "type": "single"} for n in range(1, 5)]})
    assert describe_atom(metal, 0).endswith("joined to 4")


def test_turning_and_zooming_doesnt_eat_memory(window):
    from browser import model_view
    model = model_view.Model(window.theme, model_view.make(molecule.from_molfile(KNOWN["adenosine-5'-triphosphate"]["sdf"])), 380)
    model.resize(740, 380)
    for filling in (False, True):
        model.set_filling(filling)
        model.zoom = 0.4
        for _ in range(60):
            model._zoom(1.05)
            model.turn(0.1, 0.05)
            model.grab()
    held = sum(b.width() * b.height() * 4 for b in model_view._balls.values())
    assert len(model_view._balls) <= model_view.MOST_BALLS and held < 16_000_000  # (it was 500 MB: one for every size)
    for n in range(model_view.MOST_MADE + 9):
        atoms = [{"el": "C", "x": float(i), "y": 0.0, "charge": 0, "h": None, "iso": 0} for i in range(n % 60 + 1)]
        model_view.make({"atoms": atoms, "bonds": []})
    assert len(model_view._made) == model_view.MOST_MADE
    assert not hasattr(model.shape, "pull")  # (nor what it was worked out from)


def test_the_pen_is_handy(window, lab):
    feature, one, there = lab
    look_up(there, "adenosine")
    there().molecules.cards[0].edit()
    form = feature.dialog
    pause(0.3)
    pen = form.sketch
    # A key for a tool, and Delete for what's under the pointer
    QTest.keyClick(pen, Qt.Key.Key_N)
    assert pen.tool == ("atom", "N") and form.tools["atom", "N"].isChecked() and "(N)" in form.tools["atom", "N"].toolTip()
    QTest.keyClick(pen, Qt.Key.Key_2)
    assert pen.tool == ("bond", "double")
    many = len(pen.record["atoms"])
    pen.inside, pen.now = True, pen.places()[-1]
    QTest.keyClick(pen, Qt.Key.Key_Backspace)
    assert len(pen.record["atoms"]) == many - 1 and pen.tool == ("bond", "double")
    # A click with the bond that's there already leaves it be
    form.pick(("bond", "single"))
    was, index = pen.record, next(i for i, b in enumerate(pen.record["bonds"]) if b["type"] == "single")
    a, b = (pen.places()[was["bonds"][index][e]] for e in "ab")
    drag(pen, (a + b) / 2)
    assert pen.record is was
    # Zoomed round the pointer; what's moved comes along; and what'd be erased shows
    spot, there_ = QPointF(100, 90), pen.from_px(QPointF(100, 90))
    pen.zoom(1.5, spot)
    assert pen.from_px(spot) == pytest.approx(there_)
    pen.zoom(0.0001, spot)
    pen.zoom(10_000, spot)
    assert 5 < pen.unit() < 130
    pen.fit()
    form.pick(("move", None))
    pen.pressed, pen.start, pen.now = 0, pen.places()[0], pen.places()[0] + QPointF(60, 60)
    pen.grab()
    assert pen.record is was
    pen.pressed = None
    form.pick(("erase", None))
    pen.over = 0
    pen.grab()
    # Closed without saving: it can be had back
    toasts = []
    window.toast, real = lambda *a: toasts.append(a), window.toast
    try:
        form.name.setText("Mine")
        QTest.keyClick(form, Qt.Key.Key_Escape)
        pause(0.2)
        assert [t[0] for t in toasts] == ["Drawing not saved"] and len(molecule.unpack(one["molecules"][0]["mol"])["atoms"]) == many
        toasts[0][1]()
        pause(0.3)
        assert feature.dialog.name.text() == "Mine" and feature.dialog.sketch.record == was
        feature.dialog.save()
        pause(0.3)
        assert one["molecules"][0]["title"] == "Mine" and len(toasts) == 1
        there().molecules.cards[0].edit()  # (and nothing's said when nothing was changed)
        pause(0.2)
        feature.dialog.close()
        assert len(toasts) == 1
    finally:
        window.toast = real


def test_pictures_for_a_paper(window, lab, tmp_path):
    from PyQt6.QtGui import QImage
    feature, one, there = lab
    look_up(there, "glutathione")
    card = there().molecules.cards[0]
    card.write_picture(tmp_path / "flat.png")
    card.solid.click()
    assert wait_until(lambda: card.model.model.shape is not None, 5)
    card.write_picture(tmp_path / "solid.png")
    for name in ("flat", "solid"):
        picture = QImage(str(tmp_path / f"{name}.png"))
        assert picture.width() > 700 and picture.pixelColor(2, 2).lightness() > 250
        if SHOTS:
            picture.save(f"{SHOTS}/paper_{name}.png")


def test_two_fingers_move_the_drawing_and_nothing_else(window, lab):
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QWheelEvent
    from PyQt6.QtWidgets import QApplication
    feature, one, there = lab
    look_up(there, "adenosine")
    there().molecules.cards[0].edit()
    form = feature.dialog
    pause(0.3)
    pen, model = form.sketch, form.solid.model
    space, tab, middle = window.store.active_space_id, window.current_tab, QPointF(pen.middle)
    P = Qt.ScrollPhase
    for phase in (P.ScrollBegin, *[P.ScrollUpdate] * 12, P.ScrollEnd):
        QApplication.sendEvent(pen, QWheelEvent(QPointF(200, 200), pen.mapToGlobal(QPointF(200, 200)), QPoint(-40, 0), QPoint(-80, 0),
                                                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, phase, False))
    pause(0.4)
    assert pen.middle.x() > middle.x() and feature.dialog is form
    assert window.store.active_space_id == space and window.current_tab is tab
    # Emptied, the model says so; and back with Undo
    pen.set({"atoms": [], "bonds": []})
    assert wait_until(lambda: model.shape is None, 3)
    model.grab()
    pen.undo()
    assert wait_until(lambda: model.shape is not None, 3)


def test_a_chain_is_built_from_its_sequence(window, lab):
    feature, one, there = lab
    there().molecules.build()
    form = feature.dialog
    assert not form.save_btn.isEnabled()
    form.sequence.setPlainText("CYIQNCPLG")
    form.bridges.setText("1-6")
    form.amide.setChecked(True)
    form.make()
    assert "9 amino acids" in form.about.text() and "1 disulfide bond" in form.about.text() and "1,007.2" in form.about.text()
    pause(0.3)
    _shot(form, "chain_form")
    form.name.setText("Oxytocin")
    form.save()
    assert one["molecules"][0]["title"] == "Oxytocin" and "CYIQNCPLG" in one["molecules"][0]["note"]
    there().molecules.build()
    form = feature.dialog
    form.pick("dna")
    form.sequence.setPlainText("GATTACAX")
    form.make()
    assert "no base called X" in form.about.text() and not form.save_btn.isEnabled()
    form.sequence.setPlainText("GATTACA")
    form.both.setChecked(True)
    form.make()
    pause(0.3)
    assert "7 base pairs" in form.about.text() and "16 hydrogen bonds" in form.about.text()
    _shot(form, "chain_dna")
    form.save()
    pause(0.4)  # (the page is made again)
    assert wait_until(lambda: hasattr((c := there().molecules.cards[0]).drawing, "scale") and c.flat.horizontalScrollBar().maximum() > 0, 5)  # (painted)
    card = there().molecules.cards[0]
    # It's a long one: it goes off to the side at a size you can read, and a link's shown wherever it is
    bar = card.flat.horizontalScrollBar()
    assert bar.maximum() > 0 and card.drawing.scale * 1.0 > 15
    bar.setValue(bar.maximum())
    card.links["phosphodiester"].click()
    assert card.drawing.lit
    _shot(there(), "chain_cards")


def test_pieces_go_beside_whats_drawn(window, lab):
    from browser import chain
    feature, one, there = lab
    there().molecules.draw()
    form = feature.dialog
    form.sketch.add(chain.pieces()["Bases"]["Adenine"]())
    form.sketch.add(chain.pieces()["Sugars"]["Ribose"]())
    assert len(form.sketch.record["atoms"]) == 20
    xs = [a["x"] for a in form.sketch.record["atoms"]]
    assert min(xs[10:]) > max(xs[:10])
    form.sketch.undo()
    assert len(form.sketch.record["atoms"]) == 10
    form.sketch.redo()
    pause(0.4)
    _shot(form, "chain_pieces")


def test_a_piece_from_the_menu_and_a_bridge_where_its_drawn(window, lab, monkeypatch):
    from PyQt6.QtWidgets import QMenu
    from browser import chain
    feature, one, there = lab
    there().molecules.build()
    form = feature.dialog
    form.sequence.setPlainText(">a hormone\nCYIQ\nNCPLG")
    form.bridges.setText("1-6")
    form.save()
    assert one["molecules"][0]["title"] == "Peptide CYIQNCPLG" and wait_until(lambda: there().molecules.cards, 3)
    there().molecules.cards[0].edit()
    form = feature.dialog
    pause(0.3)
    pen = form.sketch
    bridge, = pen._bridges()
    ends = [pen.places()[pen.record["bonds"][bridge][e]] for e in "ab"]
    around = pen._round(bridge, pen.places(), pen.unit())
    assert pen.bond_at(around.pointAtPercent(0.5)) == bridge
    assert all(pen.bond_at(ends[0] + (ends[1] - ends[0]) * (n / 40)) != bridge for n in range(4, 37))  # (nothing's drawn there)
    form.pick(("erase", None))
    many = len(pen.record["bonds"])
    pen.use(around.pointAtPercent(0.5))
    assert len(pen.record["bonds"]) == many - 1 and not pen._bridges()
    pen.undo()
    shown = []
    monkeypatch.setattr(QMenu, "popup", lambda self, *_a: shown.append(self))
    form.pieces.click()
    names = {a.text(): a for under in shown[0].actions() for a in under.menu().actions()}
    assert len(names) == 39  # (38 pieces, and the one on the page)
    before = len(pen.record["atoms"])
    names["Tryptophan"].trigger()
    assert len(pen.record["atoms"]) == before + len(chain.peptide("W")["atoms"])


def test_a_molecules_menu(window, lab, monkeypatch):
    feature, one = window.feature("constellations"), window.feature("constellations").store.all()[0]
    known = KNOWN["glutathione"]
    feature.store.add_molecule(one, known["title"], molecule.pack(molecule.from_molfile(known["sdf"])), known["cid"])
    assert wait_until(lambda: page(window).molecules is not None and page(window).molecules.cards, 3)
    card, menu, opened = page(window).molecules.cards[0], window._menu(), []
    monkeypatch.setattr(window, "open_url", opened.append)
    card.fill_more(menu)
    there = {a.text(): a for a in menu.actions() if a.text()}
    assert list(there) == ["Add a Note…", "Save as File…", "Open on PubChem", "Remove"]
    there["Open on PubChem"].trigger()
    assert opened == [f"https://pubchem.ncbi.nlm.nih.gov/compound/{known['cid']}"]
    there["Remove"].trigger()
    assert not one["molecules"]


def test_the_ph_is_all_there_to_read(window, lab):
    feature, one = window.feature("constellations"), window.feature("constellations").store.all()[0]
    known = KNOWN["adenosine"]
    feature.store.add_molecule(one, known["title"], molecule.pack(molecule.from_molfile(known["sdf"])), known["cid"])
    assert wait_until(lambda: page(window).molecules is not None and page(window).molecules.cards, 3)
    card = page(window).molecules.cards[0]
    card.acid.click()
    line = card.ph.lineEdit()
    assert wait_until(card.ph.isVisible, 3)
    assert line.width() - 4 >= line.fontMetrics().horizontalAdvance("pH 14.0")

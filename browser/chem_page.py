# The molecules on a biochemistry project's page (a Constellation of the "biochem" kind: a paper, with these too). Each is a card:
# its structure, its formula and weight, and what its links are called, which light up where they are. Looked up in PubChem, drawn
# here, or opened from a file; saved as one for ChemDraw and the rest.

import re
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (QAbstractSpinBox, QDoubleSpinBox, QFileDialog, QFrame, QHBoxLayout, QLineEdit, QMenu, QPlainTextEdit, QScrollArea, QSlider,
                             QVBoxLayout, QWidget)

from . import acidity, chain, constellation_pdf, handed, model_view, molecule, molecule_view, prompt_fit, pubchem, reaction_page
from .errand import Errand
from .molecule import BONDS, Molecule
from .prompts import ask_text
from .refused import Refused
from .sidebar_common import allow

ELEMENTS = ("C", "N", "O", "H", "P", "S", "F", "Cl", "Br", "I", "Fe", "Mg", "Zn", "Ca", "Na", "K")
LARGEST = 5_000_000
RINGS = {"5-Ring": (5, False), "6-Ring": (6, False), "Benzene": (6, True)}
TOO_MANY = "Too many atoms for a 3D model"


def about(made) -> str:
    """"C₆H₁₂O₆ · 180.16 g/mol"."""
    charge = made.charge
    return " · ".join(filter(None, [molecule_view.formula_text(made), f"{made.weight():,.2f} g/mol",
                                    f"charge {'+' if charge > 0 else '−'}{abs(charge)}" if charge else ""]))


class Sideways(QScrollArea):
    """What's in it can go off to the side, never up or down: that's the page's to scroll."""

    def __init__(self):
        super().__init__()
        self.setObjectName("Quiet")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        bar = self.horizontalScrollBar()  # (thin, as the others are, but always there: it says that there's more)
        bar.setProperty("quiet", True)
        bar.setProperty("active", True)
        bar.style().unpolish(bar)
        bar.style().polish(bar)

    def fit(self, tall, over):
        """As tall as what's in it, and its bar if it goes `over`."""
        self.setFixedHeight(tall + (max(14, self.horizontalScrollBar().sizeHint().height() + 4) if over else 0))

    def wheelEvent(self, event):
        moved = event.pixelDelta() if not event.pixelDelta().isNull() else event.angleDelta()
        if abs(moved.y()) >= abs(moved.x()):
            event.ignore()  # (the page's)
        else:
            super().wheelEvent(event)


class Wide(Sideways):
    """A drawing, going off to the side when it's a long one (a peptide, a strand), rather than too small to read."""

    def __init__(self, theme, record, room=640, tall=460):
        super().__init__()
        self.theme, self.room, self.tall, self.drawing = theme, room, tall, None
        self.show_record(record)

    def show_record(self, record):
        self.drawing = drawing = molecule_view.Drawing(self.theme, record)
        box, usual = drawing._box(), molecule_view.LENGTH / molecule_view.bond_length(record)
        edge = 2 * molecule_view.MARGIN
        if self.long(record):
            size = min(usual * 0.85, (self.tall - edge) / max(box.height(), 0.01))
            drawing.setFixedSize(round(box.width() * size) + edge, round(box.height() * size) + edge)
        self.setWidgetResizable(not self.long(record))
        self.setWidget(drawing)
        self.fit(drawing.height(), self.long(record))

    def long(self, record) -> bool:
        box, usual = self.drawing._box(), molecule_view.LENGTH / molecule_view.bond_length(record)
        return box.width() * usual * 0.62 > self.room or box.height() * usual * 0.62 > 300

    def light(self, bonds):
        self.drawing.light(bonds)
        if bonds:  # (and into view, if it's off to the side)
            a = self.drawing.places()[self.drawing.record["bonds"][min(bonds)]["a"]]
            self.ensureVisible(round(a.x()), 0, 120, 0)


class MoleculesView(QWidget):
    def ways(self) -> list:
        """The ways to make one: a picture, what it is, what comes of it, and what does it."""
        return [("ph.pencil-simple", "Draw a Molecule", "Atom by atom, with its 3D model beside it", self.draw),
                ("ph.link", "Build a Chain", "A peptide, DNA or RNA, from the letters of its sequence", self.build),
                ("ph.arrows-left-right", "Write a Reaction", "As on paper: glucose + ATP -> glucose 6-phosphate + ADP. Eclipse checks that it balances", self.react),
                ("ph.folder-open", "Open a File", "A .mol or .sdf, from ChemDraw and the like", self.open_file)]

    def fill_make(self, menu):
        for picture, title, _about, does in self.ways():
            self.page.browser._act(menu, picture, f"{title}…", does)

    def __init__(self, page, one):
        super().__init__()
        from .constellation_page import _button, _label, _row
        self.page, self.one, self.store, self.feature = page, one, page.store, page.feature
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        self.box = QLineEdit(self.feature.typed.get(one["id"], ""))
        self.box.setPlaceholderText("A compound's name, or its SMILES: ATP, glutathione, CC(=O)O")
        self.box.setMaxLength(2000)
        self.box.textEdited.connect(lambda text: self.feature.typed.__setitem__(one["id"], text))
        self.box.returnPressed.connect(self.look_up)
        self.find = _button("Look Up", self.look_up, "Primary", "Look it up in PubChem")
        top = QHBoxLayout()
        top.addWidget(self.box, 1)
        top.addWidget(self.find)
        v.addLayout(top)
        self.said = _label("Looks in PubChem, a free list of compounds. Only what you type here is sent.", "Hint")
        v.addWidget(self.said)
        self.make = _button("Make One ▾", lambda: page.pop(self.make, self.fill_make), says="Draw a molecule, build a chain, write a reaction, or open a file")
        self.make.setVisible(bool(one["molecules"] or one["reactions"]))  # (with nothing here yet, each is said in full below)
        top.addWidget(self.make)
        page._finder(v, one, "Find in the molecules, reactions and notes here", len(one["molecules"]) + len(one["reactions"]))
        self.cards = []
        self.reactions = [reaction_page.ReactionCard(self, entry) for entry in one["reactions"]]
        if self.reactions:
            v.addWidget(_label("Reactions", "InfoTitle"))
            for card in self.reactions:
                v.addWidget(card)
            if one["molecules"]:
                v.addWidget(_label("Molecules", "InfoTitle"))
        if not one["molecules"] and not one["reactions"]:
            from .code_page import Step
            v.addWidget(_label("Or make one", "InfoTitle"))
            self.steps = []
            for picture, title, about, does in self.ways():
                step = Step(page.browser.theme, picture, title, about)
                step.clicked.connect(lambda _on=False, does=does: does())
                self.steps.append(step)
                v.addWidget(step)
        for entry in one["molecules"]:
            card = MoleculeCard(self, entry)
            self.cards.append(card)
            v.addWidget(card)

    def look_up(self):
        typed = self.box.text().strip()
        if not typed:
            self.box.setFocus()
            return
        self.find.setEnabled(False)
        self.said.setText("Looking in PubChem…")

        def done(found, why):
            here = not sip.isdeleted(self)
            if here:
                self.find.setEnabled(True)
                self.said.setText(why)
            if found and self.store.get(self.one["id"]) is self.one:
                self.feature.typed.pop(self.one["id"], None)
                if self.store.add_molecule(self.one, found["title"], molecule.pack(found["record"]), found["cid"]) is None:
                    if here:
                        self.box.clear()
                        self.said.setText(f"{found['title']} is here already")
        self.feature.lookup.find(typed, done)

    def draw(self):
        self.feature._show(SketchForm(self.feature, self.one))

    def react(self):
        self.feature._show(reaction_page.ReactionForm(self.feature, self.one))

    def build(self):
        self.feature._show(ChainForm(self.feature, self.one))

    def open_file(self):
        picked, _kind = QFileDialog.getOpenFileName(self, "Open a Molecule", "", "Molecules (*.mol *.sdf *.sd)")
        if picked:
            self.take_file(picked)

    def take_file(self, path):
        path = Path(path)
        try:
            if path.stat().st_size > LARGEST:
                raise Refused("That file's too big")
            text = path.read_text(encoding="utf-8", errors="replace")
            record = molecule.from_molfile(text)
        except OSError:
            self.said.setText("That file couldn't be opened")
            return
        except Refused as why:
            self.said.setText(str(why))
            return
        name = " ".join(text.split("\n", 1)[0].split())
        _found, cid = pubchem.read(text)
        self.store.add_molecule(self.one, name if name and not name.isdigit() else path.stem, molecule.pack(record), cid)


class MoleculeCard(QFrame):
    def __init__(self, view, entry):
        super().__init__()
        from .constellation_page import _button, _label, _row
        self.view, self.entry, self.store, self.one = view, entry, view.store, view.one
        self.setObjectName("OptionsCard")
        theme = view.page.browser.theme
        record = molecule.unpack(entry["mol"])
        self.made = Molecule(record)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 12)
        v.setSpacing(8)
        v.addWidget(_label(entry["title"] or "Untitled", "InfoTitle"))
        self.about = _label("")
        prompt_fit.selectable(self.about)
        v.addWidget(self.about)
        self.record, self.model, self.lit = record, None, []
        self.flat = Wide(theme, record)
        self.drawing = self.flat.drawing
        v.addWidget(self.flat)
        self.v, self.errand = v, Errand(self)
        # What its links are: point to one, or click it, to see where
        self.links = {}
        by_name = {}
        for link in self.made.links():
            by_name.setdefault(link["name"], []).extend(link["bonds"])
        said = self.made.described()
        for (name, bonds), words in zip(by_name.items(), said):
            button = self.links[name] = _button(words, lambda n=name: self.pick(n), "Segment", f"Show where: {words}")
            button.setCheckable(True)
            button.bonds = bonds
        others = [_label(words, "Hint", wrap=False) for words in said[len(by_name):]]
        if self.links or others:
            v.addLayout(_row(_label("Bonds in it", "Hint", wrap=False), *self.links.values(), *others))
        # Other ways to see it: kept while Eclipse is open, as whether it's in 3D is
        self.looks = view.feature.looks.setdefault(entry["id"], {"pairs": bool(record.get("arrows"))})
        self.solid = _button("3D", self.show_solid, "Segment", "Show it as a 3D model: drag to turn it")
        self.pairs = _button("Lone Pairs", self.look, "Segment", "Show the electrons that aren't in a bond")
        self.names = _button(handed.said(self.drawing.named()), self.look, "Segment", "Show which way round its centers (R, S) and double bonds (E, Z) are")
        self.forms = acidity.forms(entry["mol"])
        self.acid = _button("At a pH", self.look, "Segment", "Show it with the H⁺ and the charge it has at a pH")
        self.ph = ph_box(self.looks.get("ph") or 7.4)
        self.slide = QSlider(Qt.Orientation.Horizontal)
        self.slide.setRange(0, 140)
        self.slide.setFixedWidth(180)
        self.slide.setAccessibleName("pH, from 0 to 14")
        self.slide.setToolTip("How acidic it is around it: 0 is strong acid, 7 is water, 14 is strong base")
        self.slide.setValue(round(self.ph.value() * 10))
        self.slide.wheelEvent = lambda event: event.ignore()
        self.slide.valueChanged.connect(lambda tenths: self.ph.setValue(tenths / 10))
        self.ph.valueChanged.connect(lambda ph: self.slide.setValue(round(ph * 10)))
        self.ph.valueChanged.connect(self.look)
        self.settled = QTimer(self, singleShot=True, interval=200)
        self.settled.timeout.connect(self._model_again)
        self.keep_form = _button("Add This Form", self.add_form, "Link", "Add it as it is at this pH, as a molecule of its own")
        for button, key in ((self.solid, ""), (self.pairs, "pairs"), (self.names, "names"), (self.acid, "ph")):
            button.setCheckable(True)
            button.setChecked(bool(self.looks.get(key)))
            button.setToolTip(button.accessibleName())
        self.names.setVisible(any(self.drawing.named()))
        self.pairs.setVisible(any(self.made.unshared(i) for i in range(len(record["atoms"]))))
        self.acid.setVisible(bool(self.forms.groups))
        v.addLayout(_row(_label("Show", "Hint", wrap=False), self.solid, self.pairs, self.names, self.acid, self.ph, self.slide, self.keep_form))
        self.groups = _label("", "Hint")
        v.addWidget(self.groups)
        if wrong := self.made.wrong():
            v.addWidget(_label(too_many(wrong), "Hint"))
        if entry["note"]:
            v.addWidget(_label(entry["note"]))
        buttons = [_button("Edit…", self.edit), _button("Save Picture…", self.save_picture, says="Save it as a picture, on white, for a paper")]
        if record.get("arrows"):
            buttons.insert(1, _button("Next Step…", self.next_step, says="Follow its arrows, and go on from what they make"))
        self.more = _button("•••", lambda: view.page.pop(self.more, self.fill_more), says="More for this molecule")
        v.addLayout(_row(*buttons, self.more))
        self.look()
        if entry["id"] in view.feature.solid:  # (it was in 3D before the page was made again)
            self.solid.setChecked(True)
            self.show_solid()

    def fill_more(self, menu):
        window = self.view.feature.window
        window._act(menu, "ph.note-pencil", "Edit Note…" if self.entry["note"] else "Add a Note…", self.note)
        window._act(menu, "ph.floppy-disk", "Save as File…", self.save_as)  # (a .mol file, for ChemDraw and the like)
        if address := pubchem.page(self.entry["cid"]):
            window._act(menu, "ph.arrow-square-out", "Open on PubChem", lambda: window.open_url(address))
        menu.addSeparator()
        window._act(menu, "ph.trash", "Remove", self.remove)

    def look(self, _value=None):
        """As the buttons say: its lone pairs, its names, and its form at a pH."""
        ph = self.ph.value() if self.acid.isChecked() else None
        self.looks.update(pairs=self.pairs.isChecked(), names=self.names.isChecked(), ph=ph)
        for part in (self.ph, self.slide, self.keep_form):
            part.setVisible(ph is not None)
        record = molecule.unpack(self.entry["mol"])
        if ph is not None:
            record = self.forms.at(ph)
        if record != self.record:
            self.record, was = record, self.flat.horizontalScrollBar().value()
            self.flat.show_record(record)
            self.flat.horizontalScrollBar().setValue(was)
            self.drawing = self.flat.drawing
            self.drawing.light(self.lit)
            if self.model is not None:
                self.settled.start()
        self.drawing.pairs, self.drawing.names = self.pairs.isChecked(), self.names.isChecked()
        self.drawing.update()
        self.about.setText(about(Molecule(record)))
        self.groups.setVisible(ph is not None)
        if ph is not None:
            self.groups.setText("\n".join(at_ph(self.forms, ph)))

    def _model_again(self):
        """Its model at the pH the slider came to rest at: not at each it went by."""
        self.model.setParent(None)
        self.model.deleteLater()
        self.model = None
        if self.solid.isChecked():
            self.show_solid()

    def add_form(self):
        title = f"{self.entry['title'] or 'Untitled'}, pH {self.ph.value():g}"
        if self.store.add_molecule(self.one, title, molecule.pack(self.record)) is None:
            self.view.page.browser.toast("That form is here already")

    def next_step(self):
        after, why = molecule.pushed(molecule.unpack(self.entry["mol"]))
        if after is None:
            self.view.page.browser.toast(why)
            return
        self.view.feature._show(SketchForm(self.view.feature, self.one, None, {"name": _stepped(self.entry["title"]), "record": after, "heading": "Next Step"}))

    def show_solid(self):
        """The model in place of the drawing, or the drawing back."""
        on, kept = self.solid.isChecked(), self.view.feature.solid
        if on:
            kept.setdefault(self.entry["id"], None)
        else:
            kept.pop(self.entry["id"], None)
        if on and self.model is None:
            self.model = model_view.ModelBox(self.view.page.browser.theme, 380)
            self.v.insertWidget(self.v.indexOf(self.flat) + 1, self.model)
            self.model.model.turned = kept[self.entry["id"]] or self.model.model.turned
            self.model.model.moved_to.connect(lambda turned: self.entry["id"] in kept and kept.__setitem__(self.entry["id"], turned))

            record = self.record

            def made(shape):
                if sip.isdeleted(self) or self.model is None or self.record is not record:
                    return  # (or it's at another pH by now)
                if shape is None:
                    self.model.model.waiting = TOO_MANY
                    self.model.model.update()
                else:
                    self.model.show_shape(shape)
                    self.model.model.light(self.lit)
            if (shape := model_view.made_already(self.record)) is not None:
                made(shape)
            else:
                self.model.model.waiting = "Working out its shape…"
                wanted = lambda: not sip.isdeleted(self) and self.record is record  # noqa: E731 (not once it's at another pH)
                self.errand.run(lambda: model_view.make(record, wanted), made, lambda why: None if sip.isdeleted(self) else self.model.said.setText(why))
        if self.model is not None:
            self.model.setVisible(on)
        self.flat.setVisible(not on)

    def pick(self, name):
        """The bonds of one link lit up (and pressed again, not)."""
        for other, button in self.links.items():
            if other != name:
                button.setChecked(False)
        self.lit = self.links[name].bonds if self.links[name].isChecked() else []
        self.flat.light(self.lit)
        if self.model is not None:
            self.model.model.light(self.lit)

    def edit(self):
        self.view.feature._show(SketchForm(self.view.feature, self.one, self.entry))

    def note(self):
        def keep(text):
            self.store.change_molecule(self.one, self.entry, note=text)
        ask_text(self.view.page.browser, "Note", "What it does, where it's from, why it matters here.", keep, text=self.entry["note"])

    def _asked_where(self, title, end, kinds) -> tuple[str, str]:
        name = "".join(c if c.isalnum() or c in " -_()+" else "-" for c in self.entry["title"]).strip() or "Molecule"
        return QFileDialog.getSaveFileName(self, title, str(Path.home() / "Downloads" / f"{name}{end}"), kinds)

    def save_as(self):
        if picked := self._asked_where("Save the Molecule", ".mol", "Molecule (*.mol)")[0]:
            self.write(picked)

    def save_picture(self):
        """What's showing: the drawing, or the model as it's turned."""
        if picked := constellation_pdf.picked(self._asked_where("Save a Picture", ".png", "Picture (*.png);;PDF (*.pdf)")):
            self.write_picture(picked)

    def write_picture(self, path):
        model = self.model.model if self.model is not None and self.solid.isChecked() else None
        showing = model if model is not None and model.shape is not None else self.drawing
        self.view.page.browser.toast("Picture saved" if constellation_pdf.save_picture(showing, path, self.entry["title"]) else "It couldn't be saved there")

    def write(self, path):
        try:
            Path(path).write_text(molecule.to_molfile(self.record, self.entry["title"]), encoding="utf-8")
        except OSError:
            self.view.page.browser.toast("It couldn't be saved there")
            return
        lost = {b["type"] for b in self.record["bonds"]} & set(molecule.UNSAID)
        self.view.page.browser.toast("Saved" + (", without its ionic and partial bonds and contacts: files like it can't say those" if lost else ", without its curved arrows" if self.record.get("arrows") else ""))

    def remove(self):
        self.view.page.browser.toast("Molecule removed", self.store.remove_molecule(self.one, self.entry))


def signed(mean) -> str:
    """-3.94 as −3.9, and what's next to nothing as 0."""
    return "0" if abs(mean) < 0.05 else f"{'+' if mean > 0 else '−'}{abs(mean):.1f}"


def too_many(wrong) -> str:
    return f"{len(wrong)} atom{'s have' if len(wrong) > 1 else ' has'} more bonds than {'they' if len(wrong) > 1 else 'it'} can: circled in red"


def at_ph(forms, ph) -> list[str]:
    """What there is to say about it at a pH."""
    mean, neutral = forms.mean(ph), forms.neutral()
    return [f"Charge at pH {ph:g}: about {signed(mean)}" + (f" · no charge on average at pH {neutral:.1f} (its pI)" if neutral is not None else ""),
            *forms.said(ph), "From textbook pKa values for each kind of group. What's around it can move one by a unit or more."]


def ph_box(value) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setRange(acidity.LOWEST, acidity.HIGHEST)
    box.setDecimals(1)
    box.setSingleStep(0.5)
    box.setPrefix("pH ")
    box.setValue(value)
    box.setAccessibleName("pH")
    box.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)  # (type it, or the up and down keys)
    box.setFixedWidth(76)
    box.setFixedHeight(30)
    box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    box.wheelEvent = lambda event: event.ignore()  # (the page's)
    return box


def _stepped(title) -> str:
    """"Step 1" is followed by "Step 2", and "Ester" by "Ester, step 2"."""
    found = re.fullmatch(r"(.*\bstep )(\d{1,3})", title, re.IGNORECASE)
    return f"{found[1]}{int(found[2]) + 1}" if found else f"{title or 'Mechanism'}, step 2"


def SketchForm(feature, one, entry=None, draft=None):  # noqa: N802 (a dialog, made late: constellation_page's own come from there)
    from .constellation_page import Flow, _button, _Form, _label

    class Sketching(_Form):
        def __init__(self):
            super().__init__(feature, "Edit Molecule" if entry else (draft or {}).get("heading", "Draw a Molecule"))
            self.name = QLineEdit(draft["name"] if draft else entry["title"] if entry else "")
            self.name.setPlaceholderText("What it's called")
            self.name.setMaxLength(120)
            self.form.addRow("Name", self.name)
            theme = feature.window.theme
            self.sketch = molecule_view.Sketch(theme, molecule.unpack(entry["mol"]) if entry else None,
                                                tall=max(300, min(420, self.screen().availableGeometry().height() - 400)))
            self.tools = {}
            self.sketch.pairs = bool(self.sketch.record.get("arrows"))
            bonds = [self._tool(BONDS[kind][0], ("bond", kind), self._picture(kind)) for kind in BONDS]
            atoms = [self._tool(el, ("atom", el)) for el in ELEMENTS]
            other = _button("Other…", self._other, "Segment", "Another element")
            rest = [self._tool("+", ("charge", 1), says="Add a positive charge"), self._tool("−", ("charge", -1), says="Add a negative charge"),
                    self._tool("Move", ("move", None)), self._tool("Erase", ("erase", None)),
                    self._tool("Curved Arrow", ("arrow", None), says="Curved arrow: drag from a lone pair or a bond to where its electrons go")]
            self.follow = _button("Follow the Arrows", self._follow, "Segment", "Move the electrons as the arrows say, and see what's made")
            self.pairs = _button("Lone Pairs", self._shows, "Segment", "Show the electrons that aren't in a bond")
            self.names = _button("R/S, E/Z", self._shows, "Segment", "Show which way round each center and double bond is")
            for button in (self.pairs, self.names):
                button.setCheckable(True)
            self.pairs.setChecked(self.sketch.pairs)
            self.undo, self.redo = _button("Undo", self.sketch.undo, "Link"), _button("Redo", self.sketch.redo, "Link")
            self.pieces = _button("Add a Piece…", self._pieces, "Segment", "Add an amino acid, a sugar, a base or a nucleotide")
            for button in (other, self.pieces, self.follow, self.pairs, self.names, self.undo, self.redo, fit := _button("Fit", self.sketch.fit, "Link", "Show all of it")):
                button.setAutoDefault(False)
            rings = [self._tool(said, ("ring", ring), says=f"{said}: click a space, an atom or a bond") for said, ring in RINGS.items()]
            for tools in ([*bonds, *rings, self.pieces], [*atoms, other], [*rest, self.follow, self.pairs, self.names, self.undo, self.redo, fit]):
                self.v.addLayout(Flow(*tools, spacing=4))
            # The drawing, and beside it the model of it, made again a moment after each change
            self.solid, self.errand, self.turn = model_view.ModelBox(theme, self.sketch.height() - 136, zooms=True), Errand(self), 0
            self.solid.setFixedWidth(360)
            self.solid.setMinimumHeight(self.solid.layout().totalHeightForWidth(360))  # (its words wrap, which a row beside a drawing doesn't allow for)
            self.solid.model.picked.connect(lambda _said, bond: self.sketch.light([bond] if bond >= 0 else []))
            self.later = QTimer(self, singleShot=True, interval=90)
            self.later.timeout.connect(self._model)
            both = QHBoxLayout()
            both.setSpacing(14)
            both.addWidget(self.sketch, 1)
            both.addWidget(self.solid, 0, Qt.AlignmentFlag.AlignTop)
            self.v.addLayout(both)
            self.about = _label("", "Hint")
            self.v.addWidget(self.about)
            self.sketch.changed.connect(self._changed)
            self.sketch.wants.connect(self.pick)
            for tool, button in self.tools.items():
                if key := next((k for k, t in molecule_view.KEYS.items() if t == tool), ""):
                    button.setToolTip(f"{button.accessibleName()} ({key})")
            self.pick(("bond", "single"))
            self.saved = False
            self.was = self.name.text(), self.sketch.record
            if draft:
                self.was = ("", None)
                self.sketch.set(draft["record"])
                self.sketch.fit()
            self._changed()
            self.setMinimumWidth(min(1040, self.screen().availableGeometry().width() - 40))
            self.finish("Save" if entry else "Add")
            # (as tall as its rows of tools need once they've wrapped, which a window doesn't work out for itself)
            self.v.activate()
            self.resize(self.minimumWidth(), self.v.totalHeightForWidth(self.minimumWidth()))
            self.setMinimumHeight(self.height())
            (self.sketch if entry else self.name).setFocus()

        def _tool(self, called, tool, picture=None, says=""):
            button = self.tools[tool] = _button(called, lambda: self.pick(tool), "Segment", says or called)
            button.setCheckable(True)
            button.setAutoDefault(False)
            if picture is not None:
                button.setIcon(picture)
                button.setIconSize(picture.availableSizes()[0] / 2 if picture.availableSizes() else button.iconSize())
            return button

        def _picture(self, kind) -> QIcon:
            """The bond itself, on its button."""
            atoms = [{"el": "C", "x": x, "y": 0.0, "charge": 0, "h": None, "iso": 0} for x in (0.0, 1.0)]
            drawn = molecule_view.Drawing(feature.window.theme, {"atoms": atoms, "bonds": [{"a": 0, "b": 1, "type": kind}]})
            drawn.setFixedSize(26 + 2 * molecule_view.MARGIN, 20 + 2 * molecule_view.MARGIN)
            big = QPixmap(drawn.size() * 2)
            big.fill(Qt.GlobalColor.transparent)
            painter = QPainter(big)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.scale(2, 2)
            drawn.draw(painter)
            painter.end()
            m = molecule_view.MARGIN * 2
            return QIcon(big.copy(m - 6, m, 64, 40))

        def _shows(self):
            self.sketch.pairs, self.sketch.names = self.pairs.isChecked(), self.names.isChecked()
            self.sketch.update()

        def _follow(self):
            after, why = molecule.pushed(self.sketch.record)
            if after is None:
                self.say(why)
                return
            self.say("")
            self.sketch.set(after)
            self.sketch.fit()

        def pick(self, tool):
            self.sketch.tool = tool
            if tool[0] == "arrow" and not self.pairs.isChecked():  # (what they start from)
                self.pairs.setChecked(True)
                self._shows()
            for other, button in self.tools.items():
                button.setChecked(other == tool)

        def _pieces(self):
            menu = QMenu(self)
            if one["molecules"]:
                under = menu.addMenu("From This Page")
                for there in one["molecules"][:40]:
                    under.addAction(there["title"].replace("&", "&&") or "Untitled", lambda _on=False, mol=there["mol"]: self.sketch.add(molecule.unpack(mol)))
            for kind, some in chain.pieces().items():
                under = menu.addMenu(kind)
                for called, make in some.items():
                    under.addAction(called, lambda _on=False, make=make: self.sketch.add(make()))
            menu.popup(self.pieces.mapToGlobal(self.pieces.rect().bottomLeft()))

        def _other(self):
            def use(text):
                el = text.strip().capitalize()
                if el in molecule.WEIGHTS:
                    self.say("")
                    self.pick(("atom", el))
                else:
                    self.say(f"There's no element called {text.strip()[:12]}")
            ask_text(self, "Another Element", "Its symbol: Se, Cu, Mn…", use)

        def _model(self):
            self.turn += 1
            turn, record = self.turn, self.sketch.record

            def made(shape):
                if sip.isdeleted(self) or turn != self.turn:
                    return  # (drawn on since)
                self.solid.show_shape(shape)
                self.solid.model.waiting = TOO_MANY if record["atoms"] else model_view.START
            self.errand.run(lambda: model_view.make(record, lambda: turn == self.turn), made, lambda _why: None)

        def _changed(self):
            self.sketch.lit = set()
            self.say("")
            self.later.start()
            allow(self.undo, self.sketch.done, "Nothing to undo yet")
            allow(self.redo, self.sketch.undone, "Nothing to redo")
            allow(self.follow, self.sketch.record.get("arrows"), "Draw a curved arrow first")
            made = self.sketch.made
            said = [about(made), *made.described()] if self.sketch.record["atoms"] else \
                ["Click for a bond, drag to aim it, and click an atom to go on from it. Hydrogens are added for you."]
            if self.sketch.record["atoms"] and made.wrong():
                said.append("circled in red: more bonds than it can have")
            self.about.setText(" · ".join(said))

        def closeEvent(self, event):
            super().closeEvent(event)
            self._left()

        def reject(self):
            super().reject()
            self._left()

        def _left(self):
            """Closed without saving: what you drew can be had back."""
            if self.saved or not self.sketch.record["atoms"] or (self.name.text(), self.sketch.record) == self.was:
                return
            self.saved = True
            kept = {"name": self.name.text(), "record": self.sketch.record}
            feature.window.toast("Drawing not saved", lambda: feature.store.get(one["id"]) is one and feature._show(SketchForm(feature, one, entry, kept)), "Reopen")

        def save(self):
            if not self.sketch.record["atoms"]:
                self.say("Draw something first")
                return
            title, packed = " ".join(self.name.text().split()), molecule.pack(self.sketch.record)
            if entry is not None:
                # (changed from what PubChem has: its page isn't about this any more)
                feature.store.change_molecule(one, entry, title=title, mol=packed, cid=entry["cid"] if packed == entry["mol"] else 0)
            elif feature.store.add_molecule(one, title or self.sketch.made.formula(), packed) is None:
                self.say("That one's here already")
                return
            self.saved = True
            if self.sketch.record.get("arrows") and (kept := next((m for m in one["molecules"] if m["mol"] == packed), None)):
                feature.looks.setdefault(kept["id"], {})["pairs"] = self.sketch.pairs  # (its card shows what its arrows start from)
            self.close()
    return Sketching()


def ChainForm(feature, one):  # noqa: N802
    from .constellation_page import _button, _Form, _label, _row

    class Chaining(_Form):
        """A peptide, DNA or RNA from its sequence, shown as it's typed."""

        def __init__(self):
            super().__init__(feature, "Build a Chain")
            self.kind, self.record = "peptide", None
            self.kinds = {kind: _button(called, lambda k=kind: self.pick(k), "Segment") for kind, called in chain.KINDS.items()}
            for button in self.kinds.values():
                button.setCheckable(True)
                button.setAutoDefault(False)
            self.v.insertLayout(0, _row(*self.kinds.values()))
            self.sequence, self.bridges, self.name = QPlainTextEdit(), QLineEdit(), QLineEdit()  # (lines, for a FASTA file's: its first is its name)
            self.sequence.setTabChangesFocus(True)
            self.sequence.setFixedHeight(3 * self.sequence.fontMetrics().lineSpacing() + 18)
            self.bridges.setPlaceholderText("Cysteines joined to each other, by place: 1-6")
            self.name.setPlaceholderText("What it's called")
            self.name.setMaxLength(120)
            self.form.addRow("Sequence", self.sequence)
            self.form.addRow("Disulfides", self.bridges)
            self.form.addRow("Name", self.name)
            self.amide = _button("Ends in CONH₂", self.make, "Segment", "The last amino acid ends in an amide, as many hormones do")
            self.both = _button("Both Strands", self.make, "Segment", "With the other strand, and the hydrogen bonds between them")
            self.phosphate = _button("5′ Phosphate", self.make, "Segment", "With a phosphate on its first nucleotide")
            for button in (self.amide, self.both, self.phosphate):
                button.setCheckable(True)
                button.setAutoDefault(False)
            self.v.addLayout(_row(self.amide, self.both, self.phosphate))
            self.about = _label("", "Hint")
            self.v.addWidget(self.about)
            self.shown = Wide(feature.window.theme, {"atoms": [], "bonds": []}, 700, 380)
            self.v.addWidget(self.shown)
            self.v.addStretch(1)
            self.later = QTimer(self, singleShot=True, interval=120)
            self.later.timeout.connect(self.make)
            self.sequence.textChanged.connect(self.later.start)
            self.bridges.textEdited.connect(lambda _text: self.later.start())
            self.finish("Add")
            room = self.screen().availableGeometry()
            self.resize(min(820, room.width() - 40), min(700, room.height() - 60))
            self.pick("peptide")
            self.sequence.setFocus()

        def pick(self, kind):
            self.kind = kind
            for other, button in self.kinds.items():
                button.setChecked(other == kind)
            self.sequence.setPlaceholderText({"peptide": "From the end with the NH₂: YGGFM, or Tyr-Gly-Gly-Phe-Met", "dna": "From its 5′ end: GATTACA",
                                              "rna": "From its 5′ end: AUGGCC"}[kind])
            self.form.setRowVisible(self.bridges, kind == "peptide")
            self.amide.setVisible(kind == "peptide")
            self.both.setVisible(kind != "peptide")
            self.phosphate.setVisible(kind != "peptide")
            self.make()

        def make(self):
            self.later.stop()
            self.record, said = None, ""
            if not self.sequence.toPlainText().strip():
                said = "Its bonds, formula and weight are worked out as you type."
            else:
                try:
                    self.letters = letters = chain.read(self.kind, self.sequence.toPlainText()[:20_000])
                    if self.kind == "peptide":
                        self.record = chain.peptide(letters, chain.read_bridges(self.bridges.text(), letters), self.amide.isChecked())
                    else:
                        self.record = chain.strands(self.kind, letters, self.both.isChecked(), self.phosphate.isChecked())
                    made = Molecule(self.record)
                    many = len(letters)
                    unit = "amino acid" if self.kind == "peptide" else "base pair" if self.both.isChecked() else "nucleotide"
                    said = " · ".join([f"{many} {unit}{'s' if many != 1 else ''}", about(made), *made.described()])
                except Refused as why:
                    said = str(why)
            self.about.setText(said)
            self.save_btn.setEnabled(self.record is not None)
            self.shown.show_record(self.record or {"atoms": [], "bonds": []})
            self.shown.setVisible(self.record is not None)

        def save(self):
            self.make()
            if self.record is None:
                self.say("Type a sequence first")
                return
            both = self.kind != "peptide" and self.both.isChecked()
            called = {"peptide": "Peptide", "dna": "DNA", "rna": "RNA"}[self.kind]
            short = self.letters if len(self.letters) <= 24 else self.letters[:24] + "…"
            entry = feature.store.add_molecule(one, " ".join(self.name.text().split()) or f"{called} {short}", molecule.pack(self.record))
            if entry is None:
                self.say("That one's here already")
                return
            ends = "from its NH₂ end" if self.kind == "peptide" else "5′ to 3′" + (", with its other strand" if both else "")
            feature.store.change_molecule(one, entry, note=f"Sequence, {ends}: {self.letters}")
            self.close()
    return Chaining()

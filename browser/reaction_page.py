# Reactions on a biochemistry project's page (reaction.py has what they are): a card for each, its molecules drawn on either side of
# an arrow with whether it's balanced, and the form to write one in. A name that isn't one of your molecules is looked up in PubChem,
# when you press Look Up.

import re
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import QFileDialog, QFrame, QLineEdit, QMenu, QVBoxLayout, QWidget

from . import constellation_pdf, molecule, molecule_view, pubchem, reaction
from .prompts import ask_text
from .theme import mix

PLUS = 14  # (px: a plus sign, besides the room round each drawing)
TALLEST = 300


class Equation(QWidget):
    """The whole reaction, drawn. `entry`: as Constellations keeps it."""

    def __init__(self, theme, entry, room=640):
        super().__init__()
        entry = reaction.shown(entry)  # (its picture's made from this again, and it's the same at the same pH)
        self.theme, self.entry, self.room = theme, entry, room
        self.setAccessibleName(reaction.written(*([(s["n"], s["title"]) for s in entry[side]] for side in ("left", "right")), entry["both"]))
        self.big, self.small = QFont(self.font()), QFont(self.font())
        self.big.setPixelSize(19)
        self.big.setWeight(QFont.Weight.Medium)
        self.small.setPixelSize(12)
        big, small = QFontMetricsF(self.big), QFontMetricsF(self.small)
        self.told = [min(small.horizontalAdvance(entry[k]), 260.0) for k in ("over", "under")]
        self.arrow = max(84.0, *(w + 28 for w in self.told))
        tallest = min([1.0, *(self._most(s) for side in ("left", "right") for s in entry[side])])  # (all to one scale)
        for size in (0.8, 0.7, 0.6, 0.52):  # (as big as there's room for, but never too small to read: then it goes off to the side)
            self.parts = {side: [self._part(s, min(size, tallest), big, small) for s in entry[side]] for side in ("left", "right")}
            across = sum(p["wide"] for some in self.parts.values() for p in some) + PLUS * (len(entry["left"]) + len(entry["right"]) - 2) + self.arrow
            if across <= room:
                break
        self.tall = max([40.0, *(p["tall"] for some in self.parts.values() for p in some)])
        self.captions = 2 * small.lineSpacing() + 6
        self.setFixedSize(round(across) + 2, round(self.tall + self.captions) + 4)

    def _most(self, one) -> float:
        """How big one can be and still not be too tall."""
        if one["title"] in reaction.SMALL:
            return 1.0
        record = molecule.unpack(one["mol"])
        high = max(molecule_view.Drawing(self.theme, record)._box().height(), 0.01)
        return (TALLEST - 2 * molecule_view.MARGIN) / high * molecule_view.bond_length(record) / molecule_view.LENGTH

    def _part(self, one, size, big, small) -> dict:
        record = molecule.unpack(one["mol"])
        times = f"{one['n']} " if one["n"] > 1 else ""
        known, formula = one["title"] in reaction.SMALL, molecule_view.formula_text(molecule.Molecule(record))
        if known:  # (water and the like: written, not drawn)
            words = times + one["title"]
            under = [re.sub("(O[₀-₉]*)(P[₀-₉]*)", r"\2\1", formula)] if "ᵢ" in one["title"] else []  # (HPO₄²⁻, as chemists write it)
            return {"words": words, "under": under, "wide": max(big.horizontalAdvance(words), *(small.horizontalAdvance(u) for u in under), 0) + 22, "tall": 40.0}
        drawing = molecule_view.Drawing(self.theme, record)
        box, edge = drawing._box(), 2 * molecule_view.MARGIN
        scale = min(size * molecule_view.LENGTH / molecule_view.bond_length(record), (TALLEST - edge) / max(box.height(), 0.01))
        drawing.setFixedSize(round(box.width() * scale) + edge, round(box.height() * scale) + edge)
        under = [small.elidedText(one["title"], Qt.TextElideMode.ElideRight, max(150, drawing.width())), formula]
        before = big.horizontalAdvance(times)
        return {"words": times, "before": before, "drawing": drawing, "under": under, "tall": float(drawing.height()),
                "wide": max(before + drawing.width(), *(small.horizontalAdvance(u) + 12 for u in under))}

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.draw(painter)

    def draw(self, painter):
        x, middle, ink = 1.0, self.tall / 2, QColor(self.theme.text)
        faint, center = mix(QColor(self.theme.panel), ink, 0.62), Qt.AlignmentFlag.AlignCenter
        for side in ("left", "right"):
            for n, part in enumerate(self.parts[side]):
                painter.setPen(ink)
                painter.setFont(self.big)
                if n:
                    painter.drawText(QRectF(x, middle - 20, PLUS, 40), center, "+")
                    x += PLUS
                if drawing := part.get("drawing"):
                    start = x + (part["wide"] - part["before"] - drawing.width()) / 2
                    painter.drawText(QRectF(start, middle - 20, part["before"] + 20, 40), Qt.AlignmentFlag.AlignVCenter, part["words"])
                    painter.save()
                    painter.translate(start + part["before"], middle - drawing.height() / 2)
                    drawing.draw(painter)
                    painter.restore()
                else:
                    painter.drawText(QRectF(x, middle - 20, part["wide"], 40), center, part["words"])
                painter.setFont(self.small)
                top = self.tall + 2 if part.get("drawing") else middle + 16
                for line, words in enumerate(part["under"]):
                    painter.setPen(ink if line == 0 and part.get("drawing") else faint)
                    painter.drawText(QRectF(x - 10, top + line * self.captions / 2, part["wide"] + 20, self.captions / 2), center, words)
                x += part["wide"]
            if side == "left":
                self._arrow(painter, x, middle, ink, center)
                x += self.arrow

    def _arrow(self, painter, x, y, ink, center):
        start, end = x + 8, x + self.arrow - 8

        def head(tip, way, half=0):
            """`half`: only the barb on that side, as each arrow of a pair has."""
            painter.setBrush(ink)
            painter.setPen(Qt.PenStyle.NoPen)
            back = tip.x() - way * 11
            painter.drawPolygon(QPolygonF([tip, QPointF(back, tip.y() + (half or -1) * 5), QPointF(back + way * 3, tip.y()), *([] if half else [QPointF(back, tip.y() + 5)])]))
            painter.setPen(QPen(ink, 1.6))
        painter.setPen(QPen(ink, 1.6))
        if self.entry["both"]:
            painter.drawLine(QPointF(start, y - 3), QPointF(end - 1, y - 3))
            head(QPointF(end, y - 3), 1, -1)
            painter.drawLine(QPointF(start + 1, y + 3), QPointF(end, y + 3))
            head(QPointF(start, y + 3), -1, 1)
        else:
            painter.drawLine(QPointF(start, y), QPointF(end - 6, y))
            head(QPointF(end, y), 1)
        painter.setPen(ink)
        painter.setFont(self.small)
        metrics = QFontMetricsF(self.small)
        for words, top in ((self.entry["over"], y - 28), (self.entry["under"], y + 9)):
            painter.drawText(QRectF(x, top, self.arrow, 20), center, metrics.elidedText(words, Qt.TextElideMode.ElideRight, self.arrow - 20))

    def on_white(self):
        return Equation(molecule_view.Paper, self.entry, self.room)

    def picture(self):
        """It on white, big enough to print."""
        on = self.on_white()
        return molecule_view.painted(on, 4 if on.width() <= 3000 else max(1, 12_000 // on.width()))


def changes(entry) -> str:
    """"What changes: phosphoanhydride 2 → 1"."""
    found = reaction.links(*reaction.sides(entry))
    return "Links: " + " · ".join(f"{name} {before} → {after}" for name, before, after in found) if found else ""


def balance(entry) -> str:
    return reaction.said(reaction.difference(*reaction.sides(entry)), entry["ph"]) + ("" if entry["ph"] is None else f" · drawn at pH {entry['ph']:g}")


class ReactionCard(QFrame):
    def __init__(self, view, entry):
        super().__init__()
        from .chem_page import Sideways
        from .constellation_page import _button, _label, _row
        self.view, self.entry, self.store, self.one = view, entry, view.store, view.one
        self.setObjectName("OptionsCard")
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 12)
        v.setSpacing(8)
        v.addWidget(_label(entry["title"] or entry["over"] or "Reaction", "InfoTitle"))
        self.equation, self.scroll = Equation(view.page.browser.theme, entry), Sideways()
        self.scroll.setWidget(self.equation)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.scroll.fit(self.equation.height(), self.equation.width() > 640)
        v.addWidget(self.scroll)
        self.balance = _label(balance(entry))
        v.addWidget(self.balance)
        if said := changes(entry):
            v.addWidget(_label(said, "Hint"))
        if entry["note"]:
            v.addWidget(_label(entry["note"]))
        buttons = [_button("Edit…", self.edit), _button("Save Picture…", self.save_picture, says="Save it as a picture, on white, for a paper")]
        self.fresh = [s for s in (*entry["left"], *entry["right"]) if s["title"] not in reaction.SMALL and
                      not any(s["mol"] in (m["mol"], reaction.as_named(s["title"], m["mol"])) for m in self.one["molecules"])]
        self.more = _button("•••", lambda: view.page.pop(self.more, self.fill_more), says="More for this reaction")
        v.addLayout(_row(*buttons, self.more))

    def fill_more(self, menu):
        act = self.view.page.browser._act
        act(menu, "ph.note-pencil", "Edit Note…" if self.entry["note"] else "Add a Note…", self.note)
        if self.fresh:
            act(menu, "ph.flask", "Add Its Molecules to Your List", self.keep)
        menu.addSeparator()
        act(menu, "ph.trash", "Remove", self.remove)

    def edit(self):
        self.view.feature._show(ReactionForm(self.view.feature, self.one, self.entry))

    def keep(self):
        for one in reversed(self.fresh):
            self.store.add_molecule(self.one, one["title"], one["mol"], one["cid"])

    def note(self):
        ask_text(self.view.page.browser, "Note", "Where it happens, and what it's for.",
                 lambda text: self.store.change_reaction(self.one, self.entry, note=text), text=self.entry["note"])

    def save_picture(self):
        name = "".join(c if c.isalnum() or c in " -_()+" else "-" for c in self.entry["title"] or self.entry["over"]).strip() or "Reaction"
        picked = constellation_pdf.picked(QFileDialog.getSaveFileName(self, "Save a Picture", str(Path.home() / "Downloads" / f"{name}.png"),
                                                                      "Picture (*.png);;PDF (*.pdf)"))
        if picked:
            self.view.page.browser.toast("Picture saved" if constellation_pdf.save_picture(self.equation, picked, self.entry["title"]) else "It couldn't be saved there")

    def remove(self):
        self.view.page.browser.toast("Reaction removed", self.store.remove_reaction(self.one, self.entry))


def ReactionForm(feature, one, entry=None, draft=None):  # noqa: N802 (as chem_page's)
    from .chem_page import Sideways, ph_box
    from .constellation_page import _button, _Form, _label, _row

    class Writing(_Form):
        def __init__(self):
            super().__init__(feature, "Edit Reaction" if entry else "Write a Reaction")
            self.lookup, self.looking, self.failed = pubchem.Lookup(self), False, {}
            self.parts = None  # (it, as it's kept, once every molecule in it is known)
            self.known = {}  # {a name, flat: (it as it's said, the molecule, its number in PubChem)}
            for title, mol, cid in [*((m["title"], m["mol"], m["cid"]) for m in one["molecules"]),
                               *((s["title"], s["mol"], s["cid"]) for side in ("left", "right") for s in (entry[side] if entry else ()))]:
                self._know(reaction.plain(title), mol, cid)
            text = reaction.written(*([(s["n"], reaction.plain(s["title"])) for s in entry[side]] for side in ("left", "right")), entry["both"]) if entry else ""
            self.words = QLineEdit(text)
            self.saved = False
            self.words.setPlaceholderText("glucose + ATP -> glucose 6-phosphate + ADP")
            self.over, self.under, self.name = (QLineEdit(entry[k] if entry else "") for k in ("over", "under", "title"))
            self.over.setPlaceholderText("Goes over the arrow: hexokinase")
            self.under.setPlaceholderText("Goes under it: Mg²⁺, 37 °C")
            self.name.setPlaceholderText("What it's called")
            for box, most in ((self.words, 3000), (self.over, 200), (self.under, 200), (self.name, 120)):
                box.setMaxLength(most)
            for called, box in (("Reaction", self.words), ("Enzyme", self.over), ("Conditions", self.under), ("Name", self.name)):
                self.form.addRow(called, box)
            self.insert = _button("Insert…", self._menu, "Segment", "Put in one of your molecules, a small one, or an arrow")
            self.find = _button("Look Up", self.look_up, "Primary", "Look up its molecules in PubChem")
            self.balance = _button("Balance It", self.balanced, says="Work out how many of each it takes")
            self.add = _button("", self.add_missing)
            self.both = _button("Goes Both Ways", self.turn, "Segment", "An arrow each way")
            self.both.setCheckable(True)
            self.acid = _button("At a pH", self.make, "Segment", "Draw each with the H⁺ and the charge it has at a pH")
            self.acid.setCheckable(True)
            self.ph = ph_box(7.4 if entry is None or entry["ph"] is None else entry["ph"])
            self.acid.setChecked(entry is not None and entry["ph"] is not None)
            self.was = self._written()
            if draft:
                self.known.update(draft["known"])
                *words, ph = draft["words"]
                for box, there in zip((self.words, self.over, self.under, self.name), words):
                    box.setText(there)
                self.acid.setChecked(ph is not None)
                self.ph.setValue(self.ph.value() if ph is None else ph)
            self.ph.valueChanged.connect(lambda _value: self.later.start())
            for button in (self.insert, self.find, self.balance, self.add, self.both, self.acid):
                button.setAutoDefault(False)
            self.v.addLayout(_row(self.insert, self.find, self.balance, self.add, self.both, self.acid, self.ph))
            self.about, self.links = _label("", "Hint"), _label("", "Hint")
            self.v.addWidget(self.about)
            self.v.addWidget(self.links)
            self.shown = Sideways()
            self.v.addWidget(self.shown)
            self.v.addStretch(1)
            self.later = QTimer(self, singleShot=True, interval=150)
            self.later.timeout.connect(self.make)
            for box in (self.words, self.over, self.under):
                box.textEdited.connect(lambda _text: self.later.start())
            self.finish("Save" if entry else "Add")
            room = self.screen().availableGeometry()
            self.resize(min(860, room.width() - 40), min(680, room.height() - 60))
            self.make()
            self.words.setFocus()

        def _written(self) -> list:
            return [*(box.text() for box in (self.words, self.over, self.under, self.name)), self.ph.value() if self.acid.isChecked() else None]

        def _menu(self):
            menu = QMenu(self)
            for called, sign in (("→  Goes one way", "→"), ("⇌  Goes both ways", "⇌")):
                menu.addAction(called, lambda _on=False, sign=sign: self.put(sign))
            for called, names in (("Your Molecules", [reaction.plain(m["title"]) for m in one["molecules"][:40]]), ("Small Ones", list(reaction.SMALL))):
                if names:
                    under = menu.addMenu(called)
                    for name in dict.fromkeys(names):
                        under.addAction(name.replace("&", "&&"), lambda _on=False, name=name: self.put(name))
            menu.popup(self.insert.mapToGlobal(self.insert.rect().bottomLeft()))

        def put(self, what):
            """A name or an arrow, where the cursor is, with a + before it if it needs one."""
            at, text = self.words.cursorPosition(), self.words.text()
            before, after = text[:at].rstrip(), text[at:].strip()
            open_, arrow = re.search(r"(?:^|\s\+|[→⇌>=])(?:\s*\d{1,3})?$", before) is not None, what in "→⇌"  # (NAD+ and Step 1 end with what's theirs)
            middle = f" {what} " if arrow or open_ else f" + {what} "
            start = (before + middle).lstrip()
            follows = "" if not after or after[0] in "+→⇌-=<" or arrow else "+ "
            self.words.setText((start + follows + after).rstrip() if after else start)
            self.words.setCursorPosition(len(start))
            self.words.setFocus()
            self.make()

        def _know(self, name, mol, cid=0):
            kept = reaction.as_named(name, mol)
            self.known[reaction.flat(name)] = name, kept, cid if kept == mol else 0

        def _find(self, name):
            return (*some, 0) if (some := reaction.small(name)) else self.known.get(reaction.flat(name))

        def _read(self):
            return reaction.read(self.words.text(), self.known)

        def _names(self) -> list[str]:
            """What isn't known yet, each once."""
            left, right, _both = self._read()
            return list({reaction.flat(name): name for _n, name in left + right if self._find(name) is None}.values())

        def make(self):
            self.later.stop()
            self.parts, said, links, self.lacks = None, "", "", None
            offers = {self.find: False, self.balance: False, self.add: False}
            if not self.words.text().strip():
                said = "Write it as you would on paper, with names and a -> between the sides. A number in front is how many: 2 ATP."
            else:
                try:
                    left, right, both = self._read()
                    self.both.setChecked(both)
                    names = self._names()
                    if self.looking:
                        said = "Looking in PubChem…"
                    elif names:
                        wrong = [f"{name}: {self.failed[reaction.flat(name)]}" for name in names if reaction.flat(name) in self.failed]
                        said = ". ".join(wrong) + (". Check how it's spelled, or draw it under Molecules first and use its name here." if any("no compound" in w for w in wrong) else ".") if wrong else \
                            f"Not among your molecules yet: {', '.join(names)}. Look Up finds {'them' if len(names) > 1 else 'it'} in PubChem; only the name{'s are' if len(names) > 1 else ' is'} sent."
                        offers[self.find] = True
                    else:
                        self._whole(left, right, both, offers)
                        said, links = self.said, changes(self.parts)
                except ValueError as why:
                    said = str(why)
            self.ph.setVisible(self.acid.isChecked())
            for button, on in offers.items():
                button.setVisible(on)
            self.find.setDefault(offers[self.find])  # (what Return does)
            self.save_btn.setDefault(not offers[self.find])
            self.about.setText(said)
            self.links.setText(links)
            self.links.setVisible(bool(links))
            self.save_btn.setEnabled(self.parts is not None)
            self.shown.setVisible(self.parts is not None)
            if self.parts is not None:
                equation = Equation(feature.window.theme, self.parts, 800)
                self.shown.setWidget(equation)
                self.shown.fit(equation.height(), equation.width() > 800)

        def _whole(self, left, right, both, offers):
            made = [[{"n": n, "title": found[0], "mol": found[1], "cid": found[2]} for n, name in side if (found := self._find(name))] for side in (left, right)]
            self.parts = {"left": made[0], "right": made[1], "both": both, "over": " ".join(self.over.text().split()), "under": " ".join(self.under.text().split()),
                          "ph": round(self.ph.value(), 1) if self.acid.isChecked() else None}
            off = reaction.difference(*reaction.sides(self.parts))
            self.said = reaction.said(off, self.parts["ph"])
            own = reaction.protons(off) if self.parts["ph"] is not None else 0
            if own or off and not reaction.protons(off):
                self.numbers = None if own else reaction.solved(*([m for _n, m in side] for side in reaction.sides(self.parts)))
                offers[self.balance] = self.numbers is not None
                self.lacks = ("right" if own > 0 else "left", "H⁺", abs(own)) if own else None if self.numbers else reaction.missing(off)
                if not self.numbers and (carried := reaction.carried(off)):
                    self.said += f". {carried}."
                if self.lacks:
                    side, name, n = self.lacks
                    self.add.setText(f"Add {n if n > 1 else ''} {name} on the {side.title()}".replace("  ", " "))
                    self.add.setAccessibleName(self.add.text())
                    offers[self.add] = True

        def _write(self, left, right, both):
            self.words.setText(reaction.written(left, right, both))
            self.make()

        def balanced(self):
            left, right, both = self._read()
            self._write([(n, name) for n, (_n, name) in zip(self.numbers, left)], [(n, name) for n, (_n, name) in zip(self.numbers[len(left):], right)], both)

        def add_missing(self):
            left, right, both = self._read()
            where, name, n = self.lacks
            side = left if where == "left" else right
            at = next((i for i, (_n, there) in enumerate(side) if (reaction.small(there) or ("",))[0] == name), None)
            if at is None:
                side.append((n, name))
            else:
                side[at] = side[at][0] + n, side[at][1]
            self._write(left, right, both)

        def turn(self):
            try:
                left, right, _both = self._read()
            except ValueError:
                return
            self._write(left, right, self.both.isChecked())

        def look_up(self):
            """Those that aren't known, one after another."""
            try:
                names = self._names()
            except ValueError:
                return
            self.failed = {}
            self.looking = True

            def on():
                if sip.isdeleted(self):
                    return
                if not names:
                    self.looking = False
                    self.make()
                    return
                name = names.pop(0)

                def done(found, why):
                    if sip.isdeleted(self):
                        return
                    if found:
                        self._know(name, molecule.pack(found["record"]), found["cid"])
                    else:
                        self.failed[reaction.flat(name)] = why
                    on()
                self.lookup.find(name, done)
            on()
            self.make()

        def closeEvent(self, event):
            super().closeEvent(event)
            self._left()

        def reject(self):
            super().reject()
            self._left()

        def _left(self):
            """Closed without saving: what you wrote can be had back."""
            self.lookup.stop()
            if self.saved or not self.words.text().strip() or self._written() == self.was:
                return
            self.saved, kept = True, {"known": dict(self.known), "words": self._written()}
            feature.window.toast("Reaction not saved", lambda: feature.store.get(one["id"]) is one and feature._show(ReactionForm(feature, one, entry, kept)), "Reopen")

        def save(self):
            if self.looking:
                return
            self.make()
            if self.parts is None:
                if not self.find.isHidden():
                    self.look_up()  # (Return, with names that aren't known yet)
                return
            values = {**self.parts, "title": " ".join(self.name.text().split())}
            if entry is not None:
                feature.store.change_reaction(one, entry, **values)
            else:
                feature.store.add_reaction(one, **values)
            self.saved = True
            self.close()
    return Writing()

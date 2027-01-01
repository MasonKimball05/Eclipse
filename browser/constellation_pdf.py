# A Constellation's star map, molecules, sources and code as PDFs, to print or send to anyone. Drawn, not pictures of what's on the
# screen: lines and words stay sharp however big, and the words can be selected. Always dark on white. (All of it to open in Eclipse again is
# a file of its own: constellation_share.py.)

import contextlib
from pathlib import Path

from PyQt6.QtCore import QBuffer, QIODevice, QLocale, QMarginsF, QPointF, QRectF, QSizeF, Qt, QUrl
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QPageSize, QPainter, QPdfWriter, QPen, QTextCharFormat, QTextLayout, QTextOption
from PyQt6.QtWidgets import QFileDialog

from . import brand, citations
from .constellation_share import ask_first, mended, summary
from .page_actions import safe_filename


DOTS, FINE = 96, 10  # (a page's px to an inch: what's drawn here is as big as on the screen. And how finely each is divided: letters are placed on those)
EDGE, FOOT = 60, 34
LARGEST = 14_400 * DOTS / 72  # (px: as big as a page can be)
SMALLEST = 0.55  # (a drawing that'd be smaller than this to fit gets a page as wide as it needs)
INK, FAINT = QColor("#111111"), QColor("#5d5d66")
PARTS = {"molecules": "Molecules", "map": "Star Map", "sources": "Sources and Quotations", "code": "Code"}


def parts(one) -> tuple:
    """What there is of it to save, in the order it goes."""
    return tuple(key for key, there in (("molecules", one["molecules"] or one["reactions"]), ("map", len(one["sources"]) > 1), ("sources", one["sources"]),
                                        ("code", one["pieces"])) if there)


class Book:
    """Pages, filled from the top: words run on to the next, a drawing goes on one whole."""

    def __init__(self, title):
        self.whole = QBuffer()  # (it's a file only once it's all there)
        self.whole.open(QIODevice.OpenModeFlag.WriteOnly)
        self.writer, self.title, self.number = QPdfWriter(self.whole), title, 1
        self.writer.setTitle(title)
        self.writer.setCreator(brand.NAME)
        self.writer.setResolution(DOTS * FINE)
        self.writer.setPageMargins(QMarginsF(0, 0, 0, 0))
        us = QLocale.system().measurementSystem() == QLocale.MeasurementSystem.ImperialUSSystem
        self.paper = QPageSize(QPageSize.PageSizeId.Letter if us else QPageSize.PageSizeId.A4)
        self.writer.setPageSize(self.paper)
        self.painter = QPainter(self.writer)
        self.y, self.fresh = float(EDGE), True
        self._measure()

    def _measure(self):
        self.width, self.height = self.writer.width() / FINE, self.writer.height() / FINE
        self.painter.resetTransform()
        self.painter.scale(FINE, FINE)
        self.wide, self.bottom = self.width - 2 * EDGE, self.height - EDGE - FOOT / 2
        self.painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)

    def page(self, size=None):
        """On to the next, of this size (px) or the usual."""
        self._foot()
        self.writer.setPageSize(self.paper if size is None else QPageSize(QSizeF(*size) * 72 / DOTS, QPageSize.Unit.Point, "", QPageSize.SizeMatchPolicy.ExactMatch))
        self.writer.newPage()
        self.number, self.y, self.fresh = self.number + 1, float(EDGE), True
        self._measure()

    def _foot(self):
        self.painter.setFont(font(10))
        self.painter.setPen(FAINT)
        room = QRectF(EDGE, self.height - EDGE + 6, self.wide, 16)
        self.painter.drawText(room, Qt.AlignmentFlag.AlignRight, str(self.number))
        self.painter.drawText(room.adjusted(0, 0, -50, 0), Qt.AlignmentFlag.AlignLeft,
                              self.painter.fontMetrics().elidedText(self.title, Qt.TextElideMode.ElideRight, round(room.width() - 60)))

    def end(self) -> bytes:
        self._foot()
        self.painter.end()
        return self.whole.data().data()

    def need(self, tall):
        """That much together: on the next page, if there isn't room for it on this one."""
        if self.y + tall > self.bottom and not self.fresh:
            self.page()

    def gap(self, tall):
        if not self.fresh:
            self.y += tall

    def write(self, runs, size=12.5, bold=False, color=INK, inset=0, hang=0, middle=False, spacing=1.35, mono=False, after=4):
        """A paragraph (its words, or runs of them: [(text, how)], as citations.py has them), with its lines after the first `hang` further in."""
        runs = [(runs, "")] if isinstance(runs, str) else runs
        for text, how in _lines(runs):
            self._paragraph(text, how, font(size, bold, mono), color, inset, hang, middle, spacing)
        self.y += after

    def _paragraph(self, text, styled, face, color, inset, hang, middle, spacing):
        layout = QTextLayout(text, face)
        layout.setCacheEnabled(True)
        option = QTextOption(Qt.AlignmentFlag.AlignHCenter if middle else Qt.AlignmentFlag.AlignLeft)
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        looks, formats = {how: QTextCharFormat() for how in ("i", "b", "sup")}, []
        looks["i"].setFontItalic(True)
        looks["b"].setFontWeight(QFont.Weight.Bold)
        looks["sup"].setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignSuperScript)
        for start, length, how in styled:
            one = QTextLayout.FormatRange()
            one.start, one.length, one.format = start, length, looks[how]
            formats.append(one)
        layout.setFormats(formats)
        layout.beginLayout()
        lines = []
        while (line := layout.createLine()).isValid():
            line.setLineWidth(max(60.0, self.wide - inset - (hang if lines else 0)))
            line.setPosition(QPointF(0, 0))
            lines.append(line)
        layout.endLayout()
        for n, line in enumerate(lines):
            tall = line.height() * spacing
            self.need(tall)
            self.painter.setPen(color)
            line.draw(self.painter, QPointF(EDGE + inset + (hang if n else 0), self.y + (tall - line.height()) / 2))
            self.y, self.fresh = self.y + tall, False

    def draw(self, what, above=0.0, title=""):
        """Something with a size and a `draw(painter)`, with `above` left for what goes over it. A long one has a page of its own,
        with its `title` over it."""
        wide, tall = what.width(), what.height()
        room = self.bottom - EDGE - above
        size = min(1.0, self.wide / wide, room / tall)
        if size < SMALLEST:
            head = 40 if title else 0  # (one line)
            fits = min(1.0, (LARGEST - 2 * EDGE) / wide, (LARGEST - 2 * EDGE - FOOT - head) / tall)
            self.page((max(wide * fits, 400) + 2 * EDGE, tall * fits + 2 * EDGE + FOOT + head))
            if title:
                self.write(QFontMetricsF(font(15, True)).elidedText(title, Qt.TextElideMode.ElideRight, self.wide - 4), 15, True)
            self._draw(what, fits)
            self.page()
            return
        self.need(tall * size)
        self._draw(what, size)

    def _draw(self, what, size):
        self.painter.save()
        self.painter.translate(EDGE + max(0.0, (self.wide - what.width() * size) / 2), self.y)
        self.painter.scale(size, size)
        what.draw(self.painter)
        self.painter.restore()
        self.y, self.fresh = self.y + what.height() * size + 6, False

    def rule(self):
        self.painter.setPen(QPen(QColor("#d5d5da"), 1))
        self.painter.drawLine(QPointF(EDGE, self.y), QPointF(self.width - EDGE, self.y))
        self.y += 12


class Picture:
    """A picture (a 3D model's), as something to draw."""

    def __init__(self, image, tall):
        self.image, self.tall = image, tall

    def height(self):
        return self.tall

    def width(self):
        return self.tall * self.image.width() / max(1, self.image.height())

    def draw(self, painter):
        painter.drawImage(QRectF(0, 0, self.width(), self.height()), self.image)


def font(size, bold=False, mono=False) -> QFont:
    face = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont) if mono else QFont()
    face.setPixelSize(max(1, round(size)))
    face.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return face


def _lines(runs) -> list[tuple[str, list]]:
    """Runs as paragraphs: [(its words, [(where some in italics, bold or raised start, how long, which)])]."""
    out = [("", [])]
    for text, how in ((mended(text), how) for text, how in runs):
        for n, piece in enumerate(text.replace("\t", "    ").split("\n")):
            if n:
                out.append(("", []))
            said, styled = out[-1]
            if how in ("i", "b", "sup") and piece:
                styled.append((len(said.encode("utf-16-le")) // 2, len(piece.encode("utf-16-le")) // 2, how))
            out[-1] = said + piece, styled
    return out


# --- What goes in ---------------------------------------------------------------------------------------------------

def write(path, feature, one, which, without=()) -> bool:
    """`which`: some of PARTS. `without`: the ids of what's to be left out."""
    if without:
        one = {**one, "sources": [s for s in one["sources"] if s["id"] not in without], "pieces": [p for p in one["pieces"] if p["id"] not in without],
               "quotes": [q for q in one["quotes"] if q["source"] not in without]}
        which = [key for key in which if key in parts(one)]
    book = Book(mended(one["name"]))
    book.write(one["name"], 24, True, after=2)
    book.write(summary(one), 12, color=FAINT, after=10)
    for n, key in enumerate(which):
        if n:
            book.page()
        {"molecules": _molecules, "map": _map, "sources": _sources, "code": _code}[key](book, feature, one)
    return put(book.end(), path)


def put(whole, path) -> bool:
    """All of it, or what was there before."""
    path = Path(path)
    beside = path.with_name(path.name + ".partial")
    try:
        beside.write_bytes(whole)
        beside.replace(path)
        return True
    except OSError:
        with contextlib.suppress(OSError):
            beside.unlink(missing_ok=True)
        return False


def save_as(window, title, name, end, kind, make, google=""):
    """Asked where, then what `make` gives put there. `google`: the page of Google's to open next, where a file is put in."""
    from .downloads import reveal_in_finder
    from .shortcuts import for_here
    start = Path.home() / "Downloads" / f"{safe_filename(name[:60], 'Untitled')}{end}"
    path = QFileDialog.getSaveFileName(window, title, str(start), kind)[0]
    if not path:
        return
    path = path if path.lower().endswith(end) else path + end
    if not put(make(), path):
        window.toast("It couldn't be saved there")
        return
    show = lambda: reveal_in_finder(path)  # noqa: E731
    if google:
        window.open_url(google)
        window.toast(f"Saved as {Path(path).name}. Upload it on Google's page: its file picker has a place for one", show, for_here("Show in Finder"))
    else:
        window.toast(f"Saved as {Path(path).name}", show, for_here("Show in Finder"))


def _molecules(book, feature, one):
    from . import acidity, model_view, molecule
    from .chem_page import about, at_ph, too_many
    from .molecule_view import Paper
    from .reaction_page import Equation, balance, changes
    if one["reactions"]:
        book.gap(6)
        book.write("Reactions", 17, True, after=6)
    for entry in one["reactions"]:
        equation, title = Equation(Paper, entry, round(book.wide)), entry["title"] or entry["over"] or "Reaction"
        book.need(min(equation.height() + 70, book.bottom - EDGE))
        book.write(title, 14, True)
        book.draw(equation, 70, title)
        book.write(balance(entry), 12)
        if said := changes(entry):
            book.write(said, 12, color=FAINT)
        if entry["note"]:
            book.write(entry["note"], 12)
        book.gap(16)
    if one["molecules"]:
        book.need(160)
        book.write("Molecules", 17, True, after=6)
    for entry in one["molecules"]:
        looks, title = feature.looks.get(entry["id"], {}), entry["title"] or "Untitled"
        record, ph = molecule.unpack(entry["mol"]), looks.get("ph")
        forms = acidity.forms(entry["mol"]) if ph is not None else None
        if forms is not None:
            record = forms.at(ph)
        drawing, made = sized(record), molecule.Molecule(record)
        drawing.pairs, drawing.names = looks.get("pairs", bool(record.get("arrows"))), looks.get("names", False)
        shape = model_view.made_already(record) if entry["id"] in feature.solid else None
        book.need(min(drawing.height() + 80 + (270 if shape is not None else 0), book.bottom - EDGE))
        book.write(title, 14, True, after=0)
        book.write(about(made) + (f" · PubChem {entry['cid']}" if entry["cid"] else ""), 12, color=FAINT)
        book.draw(drawing, 80, title)
        if shape is not None:
            model = model_view.Model(Paper, shape, 380)
            model.turned = feature.solid[entry["id"]] or model.turned
            book.draw(Picture(model.picture(), 260))
        if links := made.described():
            book.write("Links: " + " · ".join(links), 12)
        for said in at_ph(forms, ph) if forms is not None else []:
            book.write(said, 11.5, color=FAINT, after=1)
        if wrong := made.wrong():
            book.write(too_many(wrong), 12, color=FAINT)
        if entry["note"]:
            book.write(entry["note"], 12)
        book.gap(16)


def sized(record):
    """A molecule's drawing on white, as big as it's usually drawn, however long."""
    from .molecule_view import LENGTH, MARGIN, Drawing, Paper, bond_length
    on = Drawing(Paper, record)
    box, unit = on._box(), LENGTH / bond_length(record)
    on.setFixedSize(round(min(box.width() * unit, 16_000)) + 2 * MARGIN, round(min(box.height() * unit, 16_000)) + 2 * MARGIN)
    return on


def _map(book, feature, one):
    from . import star_map_view
    sky = feature.store.sky(one, keep=False)
    chart = star_map_view.drawn(feature.window.theme, one, sky)
    chart.on_paper(round(book.wide), 540)
    book.gap(6)
    book.write("Star Map", 17, True, after=6)
    book.draw(chart)
    book.write(star_map_view.legend(one, sky, chart.led), 11.5, color=FAINT, after=12)
    near, names = sky["near"], [s["title"] or "Untitled" for s in sky["sources"]]
    for i, name in enumerate(names):
        book.need(40)
        about = near.about(i)
        book.write(name, 12.5, True, after=0)
        if about:
            book.write("Mostly about " + ", ".join(about), 11.5, color=FAINT, after=0)
        for j in near.nearest(i):
            book.write(f"Near {star_map_view.short(names[j])}: both say {', '.join(near.why(i, j))}", 11.5, inset=16, after=0)
        for a, b in chart.led:
            if a == i:
                book.write(f"Led to {star_map_view.short(names[b])}", 11.5, inset=16, after=0)
        book.gap(8)


def _sources(book, _feature, one):
    style = one["style"]
    book.gap(6)
    book.write(citations.LIST_NAME[style], 15, style != "mla", middle=style in citations.MIDDLE, after=8)
    for runs in citations.entries(one["sources"], style, one["assignment"]["access"]):
        book.write(runs, 13, hang=0 if style in citations.FLUSH else 48, spacing=1.6, after=6)
    noted = any(s["note"] for s in one["sources"])
    if not one["quotes"] and not noted:
        return
    book.gap(18)
    book.need(110)
    book.write(" and ".join(filter(None, [one["quotes"] and "Quotations", noted and "Notes"])), 15, True, after=6)
    for source in citations.in_order(one["sources"], style):
        quotes = [q for q in one["quotes"] if q["source"] == source["id"]]
        if quotes or source["note"]:
            book.gap(8)
            book.need(60)
            book.write(source["title"] or "Untitled", 12.5, True)
        if source["note"]:
            book.write(f"Note: {source['note']}", 12, after=6)
        for quote in quotes:
            for runs in citations.quotation(source, quote, style, one["sources"])[0]:
                book.write(runs, 12.5, inset=20, after=6)


def _code(book, feature, one):
    book.gap(6)
    book.write("Code", 17, True, after=6)
    for piece in one["pieces"]:
        book.need(80)
        book.write(piece["file"] or piece["title"].rsplit("/", 1)[-1 if piece["title"].startswith("~") else 0] or "Code", 14, True, after=0)
        lines = piece["lines"]
        book.write(" · ".join(filter(None, [piece["title"] if piece["file"] and not piece["title"].startswith("~") else "", f"line{'s' if '-' in lines else ''} {lines}" if lines else "",
                                            piece["license"] or "license not known"])), 11.5, color=FAINT, after=0)
        if piece["url"]:
            book.write(piece["url"], 11.5, color=FAINT)
        if piece["note"]:
            book.write(piece["note"], 12)
        book.gap(4)
        book.write(feature.store.code(one, piece).rstrip("\n"), 10.5, mono=True, inset=10, hang=16, spacing=1.25)
        book.gap(14)


# --- Saving ---------------------------------------------------------------------------------------------------------

def save(feature, one, which):
    kinds = {"sources": "sources", "map": "sources", "code": "pieces"}
    ask_first(feature, one, lambda without: _save(feature, one, which, without), {kinds[key] for key in which if key in kinds})


def _save(feature, one, which, without):
    said = f"{one['name'][:60]} - {PARTS[which[0]]}" if len(which) == 1 else one["name"][:60]
    start = Path.home() / "Downloads" / f"{safe_filename(said, 'Constellation')}.pdf"
    path = QFileDialog.getSaveFileName(feature.window, "Save as PDF", str(start), "PDF (*.pdf)")[0]
    if not path:
        return
    path = path if path.lower().endswith(".pdf") else path + ".pdf"
    if write(path, feature, one, which, without):
        feature.window.toast(f"Saved as {Path(path).name}", lambda: feature.window.open_url(QUrl.fromLocalFile(path).toString()), "Open")
    else:
        feature.window.toast("It couldn't be saved there")


def picked(asked) -> str:
    """Where a file window said, called what the kind chosen in it is called: its name may still say the other."""
    path, kind = asked
    if not path or (path.lower().endswith((".png", ".pdf")) and (not kind or path.lower().endswith(".pdf") == ("pdf" in kind.lower()))):
        return path
    path = path[:-4] if path.lower().endswith((".png", ".pdf")) else path
    end = ".pdf" if "pdf" in kind.lower() else ".png"
    new, n = Path(path + end), 1
    while new.exists():  # (it wasn't asked about by that name)
        n += 1
        new = Path(f"{path} {n}{end}")
    return str(new)


def save_picture(what, path, title="") -> bool:
    """A molecule, its model or a reaction by itself: a picture, or a PDF just its size, by what its file is called."""
    from .molecule_view import Drawing
    if not str(path).lower().endswith(".pdf"):
        return what.picture().save(str(path), "PNG")
    if isinstance(what, Drawing):
        on = sized(what.record)
        on.lit, on.names, on.pairs = what.lit, what.names, what.pairs
    elif hasattr(what, "on_white"):
        on = what.on_white()
    else:
        on = Picture(what.picture(), 480)
    size = min(1.0, LARGEST / max(on.width(), on.height()))
    whole = QBuffer()
    whole.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QPdfWriter(whole)
    writer.setTitle(mended(title) or "Molecule")
    writer.setCreator(brand.NAME)
    writer.setResolution(DOTS * FINE)
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    writer.setPageSize(QPageSize(QSizeF(on.width(), on.height()) * size * 72 / DOTS, QPageSize.Unit.Point, "", QPageSize.SizeMatchPolicy.ExactMatch))
    painter = QPainter(writer)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    painter.scale(size * FINE, size * FINE)
    on.draw(painter)
    painter.end()
    return put(whole.data().data(), path)

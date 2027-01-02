# Drawing a presentation's slides (slides.py): on the page, small in the strip, full screen, and in a PDF. Always laid out on one
# size, 1280 by 720, and that drawn bigger or smaller, so a slide's lines break the same everywhere.

from pathlib import Path

from PyQt6.QtCore import QBuffer, QIODevice, QMarginsF, QPointF, QRectF, QSize, QSizeF, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QImageReader, QPageSize, QPainter, QPdfWriter, QTextCharFormat, QTextLayout, QTextOption

from . import brand, citations, documents, slides

WIDE, TALL, EDGE = 1280, 720, 84
LEAST = 0.45  # (words get no smaller than this, of their usual size)
SMALL = 0.68  # (and smaller than this is hard to read from the back)
PICTURES = ("png", "jpg", "jpeg", "gif", "webp", "bmp", "tif", "tiff", "heic")
BIGGEST = 2560  # (px along a picture's longer side, as it's kept in memory)
ON_A_LIST = 7  # (sources on one slide of them)


class Words:
    """Some words in a space: broken into lines, and as big as fits. `parts` [(text, size, bold, italic, how far in, bullet, color key)]:
    a bullet's "•", "◦", "–", or a number. `text` can have **bold** and *italic* words in it."""

    def __init__(self, parts, wide, tall, gap=0.35, spacing=1.18, face=slides.FONT, align="left", chosen=False):
        self.parts, self.wide, self.scale = [(slides.marks(text), *rest) for text, *rest in parts], wide, 1.0
        self.gap, self.spacing, self.face, self.align, self.chosen = gap, spacing, face, align, chosen
        while True:
            self._lay()
            if self.tall <= tall or self.scale <= LEAST:
                break
            self.scale = max(LEAST, self.scale * (0.9 if self.tall > tall * 1.3 else 0.96))
        self.fits = self.tall <= tall + 1

    @property
    def empty(self) -> bool:
        return not any(text for some, *_rest in self.parts for text, _bold, _italic in some)

    def points(self) -> float:
        """How big the words are, as PowerPoint counts."""
        return self.parts[0][1] * self.scale * 0.75 if self.parts else 0

    def _lay(self):
        self.rows, y = [], 0.0
        for n, (some, size, bold, italic, inside, bullet, color) in enumerate(self.parts):
            size *= self.scale
            face = font(size, bold, italic, self.face)
            x = inside * self.scale
            layout = QTextLayout("".join(text for text, _b, _i in some), face)
            layout.setCacheEnabled(True)
            option = QTextOption()
            option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
            layout.setTextOption(option)
            ranges, at = [], 0
            for text, b, i in some:
                long = len(text.encode("utf-16-le", "surrogatepass")) // 2  # (as Qt counts)
                if b or i:
                    one = QTextLayout.FormatRange()
                    one.start, one.length = at, long
                    how = QTextCharFormat()
                    if b:
                        how.setFontWeight(QFont.Weight.Bold)
                    if i:
                        how.setFontItalic(True)
                    one.format = how
                    ranges.append(one)
                at += long
            layout.setFormats(ranges)
            layout.beginLayout()
            if n:
                y += size * self.gap
            first = True
            while (row := layout.createLine()).isValid():
                room = max(40.0, self.wide - x)
                row.setLineWidth(room)
                row.setPosition(QPointF(0, 0))
                over = 0 if self.align == "left" else max(0.0, room - row.naturalTextWidth()) * (0.5 if self.align == "center" else 1)
                self.rows.append((layout, row, x + over, y, bullet if first else "", face, color))
                y += row.height() * self.spacing
                first = False
            layout.endLayout()
        self.tall = y

    def draw(self, p, x, y, colors):
        for _layout, row, inside, down, bullet, face, color in self.rows:
            size = face.pixelSize()
            if bullet in ("•", "◦"):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(colors["accent"])
                dot = size * (0.24 if bullet == "•" else 0.16)
                p.drawEllipse(QRectF(x + inside - size * 0.85, y + down + row.ascent() - size * 0.36 - dot / 2, dot, dot))
            elif bullet:
                p.setPen(colors["accent"])
                p.setFont(face)
                p.drawText(QPointF(x + inside - hang(bullet, size), y + down + row.ascent()), bullet)
            p.setPen(colors[color])
            row.draw(p, QPointF(x + inside, y + down))


def hang(bullet, size) -> float:
    """How far before its words a bullet is."""
    return size * (1.35 if len(bullet) > 1 else 0.85)


def font(size, bold=False, italic=False, face="") -> QFont:
    made = QFont(face) if face else QFont()
    made.setPixelSize(max(1, round(size)))
    made.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
    made.setItalic(italic)
    made.setHintingPreference(QFont.HintingPreference.PreferNoHinting)  # (the same lines at every size)
    return made


def bulleted(some, how, size, under) -> list:
    """Points as parts of Words, with what this slide has before each."""
    out, counts = [], [0, 0]
    for level, text in some:
        counts = [counts[0], counts[1] + 1] if level else [counts[0] + 1, 0]
        kind = how["bullets"]
        bullet = {"dot": "•◦"[level], "dash": "–", "none": "", "number": f"{chr(96 + min(counts[1], 26))}." if level else f"{counts[0]}."}[kind]
        now, step = under if level else size, size * (1.4 if kind == "number" else 0.95)
        out.append((text, now, False, False, (step if kind != "none" else 0) + (step * 1.26 if level else 0), bullet, "dim" if level else "ink"))
    return out


def laid(slide, pictured=False, face=slides.FONT) -> list[tuple[float, float, Words, str]]:
    """Its words and where each lot goes: [(x, y, Words, "title" or "body")]. pptx.py puts them in the same places."""
    kind, title, some = slide["layout"], slide["title"].strip(), slides.points(slide["body"])
    how = {**slides.AS_IT_COMES, **slide.get("as", {})}
    head_size = lambda usual: how["title"] / 0.75 or usual  # noqa: E731
    size = lambda usual: how["text"] / 0.75 or usual  # noqa: E731
    wide = WIDE - 2 * EDGE

    def words(parts, room, tall, gap=0.35, spacing=1.18, title=False):
        return Words(parts, room, tall, gap, spacing * how["spacing"], face, how["align"], bool(how["title" if title else "text"]))

    def heading(usual, room, tall, spacing=1.08):
        return words([(title, head_size(usual), True, False, 0, "", "ink")], room, tall, spacing=spacing, title=True)
    if kind == "title":
        head = heading(76, wide, 300)
        under = words([(text, size(34), False, False, 0, "", "dim") for _level, text in some], wide, 190)
        top = max(EDGE, (TALL - head.tall - under.tall - 60) / 2)
        return [(EDGE, top, head, "title"), (EDGE, top + head.tall + 52, under, "body")]
    if kind == "line":
        head = heading(84, wide, 440 if not some else 330)
        under = words([(text, size(32), False, False, 0, "", "dim") for _level, text in some], wide, 170)
        top = max(EDGE - 20, (TALL - head.tall - (under.tall + 28 if some else 0)) / 2)
        return [(EDGE, top, head, "title"), (EDGE, top + head.tall + 28, under, "body")]
    if kind == "quote":
        said = words([(f"“{' '.join(text for _level, text in some).strip('“”\" ')}”" if some else "", size(50), False, True, 0, "", "ink")], wide - 60, 420, spacing=1.2)
        who = words([(f"— {title.lstrip('—– -')}" if title else "", head_size(30), False, False, 0, "", "dim")], wide - 60, 90, title=True)
        top = max(EDGE - 20, (TALL - said.tall - who.tall - 34) / 2)
        return [(EDGE + 60, top, said, "body"), (EDGE + 60, top + said.tall + 34, who, "title")]
    top = 66.0
    if kind == "picture":
        return [(EDGE, 40, heading(40, wide, 62, 1.05), "title")]
    head = heading(56, wide, 130)
    if kind == "sources":
        return [(EDGE, top, head, "title"), (EDGE, top + head.tall + 34, words([(t, 25, False, False, 0, "", "ink") for t in slide["body"].split("\n") if t],
                                                                              wide, TALL - top - head.tall - 34 - 70, gap=0.5), "body")]
    room = (wide - 40) / 2 if pictured else wide
    big = size(40)
    body = words(bulleted(some, how, big, big * 33 / 40), room, TALL - top - head.tall - 40 - 78, gap=0.45 * how["spacing"])
    return [(EDGE, top, head, "title"), (EDGE, top + head.tall + 40, body, "body")]


def accent(slide, words) -> QRectF | None:
    """The line of color on a title or beside a quotation."""
    align = slide.get("as", {}).get("align", "left")
    if slide["layout"] == "title":
        x = {"left": EDGE, "center": (WIDE - 96) / 2, "right": WIDE - EDGE - 96}[align]
        return QRectF(x, words[0][1] + words[0][2].tall + 20, 96, 6)
    if slide["layout"] == "quote" and align == "left":
        return QRectF(EDGE, words[0][1] + 6, 6, max(20.0, words[0][2].tall - 12))
    return None


def picture_room(slide, words) -> QRectF:
    """Where its picture goes. However long the title is, there's room for one: none at all had it upside down, and PowerPoint refuse
    the file."""
    least = 160
    if slide["layout"] == "picture":
        top = 40 + words[0][2].tall + 24 if slide["title"].strip() else 40
        top = min(top, TALL - 56 - least)
        return QRectF(40, top, WIDE - 80, TALL - top - 56)
    half, top = (WIDE - 2 * EDGE - 40) / 2, min(words[1][1], TALL - 78 - least)
    return QRectF(EDGE + half + 40, top, half, TALL - top - 78)


def shows_picture(slide) -> bool:
    return slide["layout"] in ("points", "picture")


def fitted(size, room) -> QRectF:
    """That shape, whole and in the middle of the room."""
    scale = min(room.width() / max(1, size.width()), room.height() / max(1, size.height()))
    wide, tall = size.width() * scale, size.height() * scale
    return QRectF(room.center().x() - wide / 2, room.center().y() - tall / 2, wide, tall)


def readable(slide, pictured=False, face=slides.FONT) -> bool:
    """From the back of a room."""
    return all(words.fits and (words.points() >= 20 if words.chosen else words.scale >= SMALL) for _x, _y, words, _what in laid(slide, pictured, face) if not words.empty)


def draw(p, slide, look, picture=None, cites="", number=0, face=slides.FONT):
    """On a painter whose slide is 1280 by 720."""
    colors = {k: QColor(v) for k, v in look.items()}
    p.fillRect(QRectF(0, 0, WIDE, TALL), colors["bg"])
    here = picture is not None and not picture.isNull() and shows_picture(slide)
    words = laid(slide, here, face)
    for x, y, some, _what in words:
        some.draw(p, x, y, colors)
    if (line := accent(slide, words)) is not None:
        p.fillRect(line, colors["accent"])
    if here:
        p.drawImage(fitted(picture.size(), picture_room(slide, words)), picture)
    p.setPen(colors["dim"])
    p.setFont(font(17, face=face))
    if cites:
        p.drawText(QRectF(EDGE, TALL - 48, WIDE - 2 * EDGE - 90, 28), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(cites, Qt.TextElideMode.ElideRight, WIDE - 2 * EDGE - 100))
    if number and slide["layout"] != "title":
        p.drawText(QRectF(WIDE - EDGE - 80, TALL - 48, 80, 28), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(number))


class Deck:
    """All a presentation's slides as they're shown: in order, with their pictures and who they cite, and the sources at the end."""

    def __init__(self, store, one):
        self.store, self.one, self.look, self.face = store, one, slides.look(one), one["face"]
        self.slides = slides.in_order(one["slides"])
        self.pictures = {}
        wanted = {c for s in self.slides for c in s["cites"]}
        cited = [s for s in one["sources"] if s["id"] in wanted]
        listed = ["".join(text for text, _how in runs) for runs in citations.entries(cited, one["style"], one["assignment"]["access"])] if cited else []
        heading = citations.LIST_NAME[one["style"]]
        self.own = len(self.slides)  # (how many are yours: the rest are lists of sources)
        for n in range(0, len(listed), ON_A_LIST):
            self.slides.append({"id": f"sources{n}", "layout": "sources", "title": heading + (" (continued)" if n else ""), "body": "\n".join(listed[n:n + ON_A_LIST]),
                                "notes": "", "cites": [], "picture": ""})

    def __len__(self):
        return len(self.slides)

    def cites(self, slide) -> str:
        some = [source for i in slide["cites"] if (source := self.store.source(self.one, i)) is not None]
        return "; ".join(citations.as_text(citations.named(s, self.one["style"], self.one["sources"])) for s in some)

    def picture_file(self, slide) -> Path | None:
        entry = next((d for d in self.one["documents"] if d["id"] == slide["picture"]), None) if slide["picture"] else None
        return self.store.document(self.one, entry) if entry is not None else None

    def picture(self, slide) -> QImage | None:
        if not slide["picture"] or not shows_picture(slide):
            return None
        if slide["picture"] not in self.pictures:
            self.pictures[slide["picture"]] = load(self.picture_file(slide))
        return self.pictures[slide["picture"]]

    def draw(self, p, i):
        slide = self.slides[i]
        draw(p, slide, self.look, self.picture(slide), self.cites(slide), i + 1, self.face)

    def paint(self, p, i, room):
        """That one, in this room on whatever's being drawn."""
        p.save()
        p.setClipRect(room, Qt.ClipOperation.IntersectClip)
        p.translate(room.topLeft())
        p.scale(room.width() / WIDE, room.height() / TALL)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.TextAntialiasing)
        self.draw(p, i)
        p.restore()


def load(path) -> QImage | None:
    """A picture, the right way up, and no bigger than a screen needs."""
    if path is None or documents.ending(path.name) not in PICTURES:
        return None
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > BIGGEST:
        reader.setScaledSize(size.scaled(QSize(BIGGEST, BIGGEST), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    return None if image.isNull() else image


def pdf(deck) -> bytes:
    """A page for each, just its size. The words stay words."""
    whole, fine = QBuffer(), 10
    whole.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QPdfWriter(whole)
    writer.setTitle(deck.one["name"])
    writer.setCreator(brand.NAME)
    writer.setResolution(72 * fine)
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    writer.setPageSize(QPageSize(QSizeF(WIDE * 0.75, TALL * 0.75), QPageSize.Unit.Point, "", QPageSize.SizeMatchPolicy.ExactMatch))
    p = QPainter(writer)
    for i in range(len(deck)):
        if i:
            writer.newPage()
        deck.paint(p, i, QRectF(0, 0, writer.width(), writer.height()))
    p.end()
    return whole.data().data()

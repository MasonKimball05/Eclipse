# A presentation saved as a PowerPoint file (.pptx), which Keynote and Google Slides open too: words you can change, where they are on
# the slides here, the pictures, and what's to be said in each one's notes. It's a zip of XML, written here; no Qt but what measures the words.

import io
import zipfile

from PyQt6.QtCore import QBuffer, QIODevice, QRectF

from . import slide_view, slides
from .docx import said

EMU = 9525  # (a px of a slide 1280 wide, in the file's own units)
_NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
       'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_GROUP = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
          '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')
_MAP = '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'


def _px(n) -> int:
    return round(n * EMU)


def _place(x, y, wide, tall) -> str:
    return f'<a:xfrm><a:off x="{_px(x)}" y="{_px(y)}"/><a:ext cx="{_px(wide)}" cy="{_px(tall)}"/></a:xfrm>'


def _run(text, size, bold, italic, color, face) -> str:
    look = f'lang="en-US" sz="{max(100, round(size * 75))}"{" b=\"1\"" if bold else ""}{" i=\"1\"" if italic else ""} dirty="0"'
    fill = f'<a:solidFill><a:schemeClr val="{color}"/></a:solidFill><a:latin typeface="{face}"/><a:cs typeface="{face}"/>'
    return f'<a:r><a:rPr {look}>{fill}</a:rPr><a:t>{said(text)}</a:t></a:r>' if text else ""


_COLOR = {"ink": "tx1", "dim": "tx2", "accent": "accent1"}


_ACROSS = {"left": "l", "center": "ctr", "right": "r"}


def _bullet(bullet) -> str:
    if not bullet:
        return "<a:buNone/>"
    color = '<a:buClr><a:schemeClr val="accent1"/></a:buClr>'
    if bullet[-1] == ".":
        return f'{color}<a:buFont typeface="+mj-lt"/><a:buAutoNum type="{"arabicPeriod" if bullet[0].isdigit() else "alphaLcPeriod"}"/>'
    return f'{color}<a:buFont typeface="Arial"/><a:buChar char="{"–" if bullet == "–" else "•"}"/>'


def _words(number, what, x, y, some, tall) -> str:
    """A box of words: its title is the slide's, so it's named by it in PowerPoint's own list."""
    rows = []
    for n, (parts, size, bold, italic, inside, bullet, color) in enumerate(some.parts):
        size *= some.scale
        gap = f'<a:spcBef><a:spcPts val="{round(size * some.gap * 75) if n else 0}"/></a:spcBef>'
        level = f'marL="{_px(inside * some.scale)}" indent="-{_px(slide_view.hang(bullet, size))}"' if bullet else f'marL="{_px(inside * some.scale)}" indent="0"'
        level += f'{" lvl=\"1\"" if color == "dim" and what == "body" and inside else ""} algn="{_ACROSS[some.align]}"'
        words = "".join(_run(text, size, bold or b, italic or i, _COLOR[color], some.face) for text, b, i in parts)
        rows.append(f'<a:p><a:pPr {level}><a:lnSpc><a:spcPct val="{round(some.spacing / 1.18 * 95) * 1000}"/></a:lnSpc>{gap}{_bullet(bullet)}</a:pPr>{words or "<a:endParaRPr lang=\"en-US\"/>"}</a:p>')
    held = '<p:nvPr><p:ph type="title"/></p:nvPr>' if what == "title" else '<p:nvPr><p:ph type="body" idx="1"/></p:nvPr>'
    name = "Title" if what == "title" else "Text"
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{number}" name="{name} {number}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>{held}</p:nvSpPr><p:spPr>{_place(x, y, some.wide, tall)}</p:spPr>'
            f'<p:txBody><a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="t"><a:normAutofit/></a:bodyPr><a:lstStyle/>{"".join(rows) or "<a:p><a:endParaRPr lang=\"en-US\"/></a:p>"}</p:txBody></p:sp>')


def _small(number, x, wide, text, face, right=False) -> str:
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{number}" name="{"Number" if right else "Sources"} {number}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr>{_place(x, slide_view.TALL - 48, wide, 28)}'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr><p:txBody><a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="ctr"/><a:lstStyle/>'
            f'<a:p><a:pPr algn="{"r" if right else "l"}"/>{_run(text, 17, False, False, "tx2", face)}</a:p></p:txBody></p:sp>')


def _bar(number, x, y, wide, tall) -> str:
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{number}" name="Line {number}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>{_place(x, y, wide, tall)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
            '<a:solidFill><a:schemeClr val="accent1"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>')


def _slide(deck, i, picture) -> str:
    slide = deck.slides[i]
    words, shapes, number = slide_view.laid(slide, picture is not None, deck.face), [], 2
    ends = [y + some.tall for _x, y, some, _what in words]
    for (x, y, some, what), end in zip(words, ends):
        after = min((oy for _x, oy, _s, _w in words if oy > y), default=slide_view.TALL - 60)
        if not some.empty:
            shapes.append(_words(number, what, x, y, some, max(end - y, after - y - 8 if after > y else 0, 30)))
            number += 1
    if (line := slide_view.accent(slide, words)) is not None:
        shapes.append(_bar(number, line.x(), line.y(), line.width(), line.height()))
        number += 1
    if picture is not None:
        spot = slide_view.fitted(picture.size(), slide_view.picture_room(slide, words))
        shapes.append(f'<p:pic><p:nvPicPr><p:cNvPr id="{number}" name="Picture {number}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
                      f'<p:blipFill><a:blip r:embed="rId3"/><a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr>{_rect(spot)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
        number += 1
    if cites := deck.cites(slide):
        shapes.append(_small(number, slide_view.EDGE, slide_view.WIDE - 2 * slide_view.EDGE - 90, cites, deck.face))
        number += 1
    if slide["layout"] != "title":
        shapes.append(_small(number, slide_view.WIDE - slide_view.EDGE - 80, 80, str(i + 1), deck.face, right=True))
    return f'{_HEAD}<p:sld {_NS}><p:cSld><p:spTree>{_GROUP}{"".join(shapes)}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'


def _rect(room: QRectF) -> str:
    return _place(room.x(), room.y(), room.width(), room.height())


def _theme(name, look, face=slides.FONT) -> str:
    color = lambda tag, value: f'<a:{tag}><a:srgbClr val="{value.lstrip("#").upper()}"/></a:{tag}>'  # noqa: E731
    colors = "".join([color("dk1", look["ink"]), color("lt1", look["bg"]), color("dk2", look["dim"]), color("lt2", look["bg"]),
                      *(color(f"accent{n}", look["accent"]) for n in range(1, 7)), color("hlink", look["accent"]), color("folHlink", look["dim"])])
    fonts = "".join(f'<a:{which}><a:latin typeface="{face}"/><a:ea typeface=""/><a:cs typeface=""/></a:{which}>' for which in ("majorFont", "minorFont"))
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    line = f'<a:ln w="9525">{fill}</a:ln>'
    effect = "<a:effectStyle><a:effectLst/></a:effectStyle>"
    return (f'{_HEAD}<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="{name}"><a:themeElements><a:clrScheme name="{name}">{colors}</a:clrScheme>'
            f'<a:fontScheme name="{name}">{fonts}</a:fontScheme><a:fmtScheme name="{name}"><a:fillStyleLst>{fill * 3}</a:fillStyleLst><a:lnStyleLst>{line * 3}</a:lnStyleLst>'
            f'<a:effectStyleLst>{effect * 3}</a:effectStyleLst><a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>')


def _held(number, kind, x, y, wide, tall, more="") -> str:
    name = {"title": "Title", "body": "Text"}.get(kind, kind)
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{number}" name="{name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="{kind}"{more}/></p:nvPr></p:nvSpPr><p:spPr>{_place(x, y, wide, tall)}'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr><p:txBody><a:bodyPr lIns="0" tIns="0" rIns="0" bIns="0"><a:normAutofit/></a:bodyPr><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"/><a:t>'
            f'{name}</a:t></a:r></a:p></p:txBody></p:sp>')


def _rels(*some) -> str:
    rows = "".join(f'<Relationship Id="rId{n}" Type="{_REL}/{kind}" Target="{target}"/>' for n, (kind, target) in enumerate(some, 1))
    return f'{_HEAD}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rows}</Relationships>'


def _level(tag, size, bold=False) -> str:
    return (f'<a:{tag} marL="0" indent="0" algn="l"><a:buNone/><a:defRPr sz="{size}"{" b=\"1\"" if bold else ""}><a:solidFill><a:schemeClr val="tx1"/></a:solidFill>'
            f'<a:latin typeface="+mn-lt"/></a:defRPr></a:{tag}>')


def _notes(text, i) -> str:
    rows = "".join(f'<a:p><a:r><a:rPr lang="en-US"/><a:t>{said(row)}</a:t></a:r></a:p>' if row.strip() else '<a:p><a:endParaRPr lang="en-US"/></a:p>' for row in text.split("\n"))
    return (f'{_HEAD}<p:notes {_NS}><p:cSld><p:spTree>{_GROUP}<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide {i}"/><p:cNvSpPr><a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldImg"/></p:nvPr></p:nvSpPr><p:spPr/></p:sp>'
            f'<p:sp><p:nvSpPr><p:cNvPr id="3" name="Notes"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>{rows}</p:txBody></p:sp>'
            '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>')


def _png(image) -> bytes:
    whole = QBuffer()
    whole.open(QIODevice.OpenModeFlag.WriteOnly)
    photo = not image.hasAlphaChannel()
    image.save(whole, "JPG" if photo else "PNG", 90 if photo else -1)
    return whole.data().data()


def whole(deck) -> bytes:
    """The file."""
    files, count = {}, len(deck)
    pictures = [deck.picture(slide) for slide in deck.slides]
    wide, tall, edge = slide_view.WIDE, slide_view.TALL, slide_view.EDGE
    types = ['<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>', '<Default Extension="xml" ContentType="application/xml"/>',
             '<Default Extension="png" ContentType="image/png"/>', '<Default Extension="jpg" ContentType="image/jpeg"/>']
    kind = "application/vnd.openxmlformats-officedocument.presentationml"

    def put(path, text, what=None):
        files[path] = text.encode() if isinstance(text, str) else text
        if what:
            types.append(f'<Override PartName="/{path}" ContentType="{what}"/>')
    put("_rels/.rels", _rels(("officeDocument", "ppt/presentation.xml")).replace("</Relationships>",
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>'))
    put("docProps/core.xml", f'{_HEAD}<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:title>{said(deck.one["name"])}</dc:title></cp:coreProperties>', "application/vnd.openxmlformats-package.core-properties+xml")
    ids = "".join(f'<p:sldId id="{256 + n}" r:id="rId{n + 3}"/>' for n in range(count))
    put("ppt/presentation.xml", f'{_HEAD}<p:presentation {_NS} saveSubsetFonts="1"><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:notesMasterIdLst><p:notesMasterId r:id="rId2"/></p:notesMasterIdLst>'
        f'<p:sldIdLst>{ids}</p:sldIdLst><p:sldSz cx="{_px(wide)}" cy="{_px(tall)}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>', f"{kind}.presentation.main+xml")
    put("ppt/_rels/presentation.xml.rels", _rels(("slideMaster", "slideMasters/slideMaster1.xml"), ("notesMaster", "notesMasters/notesMaster1.xml"),
                                                 *(("slide", f"slides/slide{n + 1}.xml") for n in range(count))))
    background = '<p:bg><p:bgPr><a:solidFill><a:schemeClr val="bg1"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
    holders = _held(2, "title", edge, 66, wide - 2 * edge, 90) + _held(3, "body", edge, 196, wide - 2 * edge, 440, ' idx="1"')
    levels = "".join(_level(f"lvl{n}pPr", 2400) for n in range(1, 10))
    put("ppt/slideMasters/slideMaster1.xml", f'{_HEAD}<p:sldMaster {_NS}><p:cSld>{background}<p:spTree>{_GROUP}{holders}</p:spTree></p:cSld>{_MAP}<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
        f'<p:txStyles><p:titleStyle>{_level("lvl1pPr", 3800, True)}</p:titleStyle><p:bodyStyle>{levels}</p:bodyStyle><p:otherStyle>{levels}</p:otherStyle></p:txStyles></p:sldMaster>', f"{kind}.slideMaster+xml")
    put("ppt/slideMasters/_rels/slideMaster1.xml.rels", _rels(("slideLayout", "../slideLayouts/slideLayout1.xml"), ("theme", "../theme/theme1.xml")))
    put("ppt/slideLayouts/slideLayout1.xml", f'{_HEAD}<p:sldLayout {_NS} type="obj" preserve="1"><p:cSld name="Title and Text"><p:spTree>{_GROUP}{holders}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>', f"{kind}.slideLayout+xml")
    put("ppt/slideLayouts/_rels/slideLayout1.xml.rels", _rels(("slideMaster", "../slideMasters/slideMaster1.xml")))
    put("ppt/theme/theme1.xml", _theme("Eclipse", deck.look, deck.face), "application/vnd.openxmlformats-officedocument.theme+xml")
    _name, bg, ink, dim, accent = slides.LOOKS["paper"]
    put("ppt/theme/theme2.xml", _theme("Notes", {"bg": bg, "ink": ink, "dim": dim, "accent": accent}), "application/vnd.openxmlformats-officedocument.theme+xml")
    put("ppt/notesMasters/notesMaster1.xml", f'{_HEAD}<p:notesMaster {_NS}><p:cSld>{background}<p:spTree>{_GROUP}'
        '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide"/><p:cNvSpPr><a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldImg" idx="2"/></p:nvPr></p:nvSpPr>'
        f'<p:spPr>{_place(72, 96, 576, 324)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:sp>{_held(3, "body", 72, 456, 576, 432, " idx=\"1\"")}</p:spTree></p:cSld>{_MAP}'
        f'<p:notesStyle>{_level("lvl1pPr", 1200)}</p:notesStyle></p:notesMaster>', f"{kind}.notesMaster+xml")
    put("ppt/notesMasters/_rels/notesMaster1.xml.rels", _rels(("theme", "../theme/theme2.xml")))
    for n, slide in enumerate(deck.slides, 1):
        picture = pictures[n - 1]
        put(f"ppt/slides/slide{n}.xml", _slide(deck, n - 1, picture), f"{kind}.slide+xml")
        beside = [("slideLayout", "../slideLayouts/slideLayout1.xml"), ("notesSlide", f"../notesSlides/notesSlide{n}.xml")]
        if picture is not None:
            data = _png(picture)
            name = f"image{n}.{'png' if data[:4] == b'\x89PNG' else 'jpg'}"
            files[f"ppt/media/{name}"] = data
            beside.append(("image", f"../media/{name}"))
        put(f"ppt/slides/_rels/slide{n}.xml.rels", _rels(*beside))
        put(f"ppt/notesSlides/notesSlide{n}.xml", _notes(slide["notes"], n), f"{kind}.notesSlide+xml")
        put(f"ppt/notesSlides/_rels/notesSlide{n}.xml.rels", _rels(("notesMaster", "../notesMasters/notesMaster1.xml"), ("slide", f"../slides/slide{n}.xml")))
    listed = f'{_HEAD}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">{"".join(types)}</Types>'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", listed)
        for path, data in files.items():
            archive.writestr(path, data)
    return out.getvalue()

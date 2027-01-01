# A draft saved as a Word file (.docx), which Google Docs and Pages open too, from what draft_text.worked_out says of it: the same
# fonts, sizes, spacing, indents and lists as it's written with. It's a zip of XML, written here. No Qt.

import io
import zipfile
from xml.sax.saxutils import escape

_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml"
INCH = 1440  # (in the file's own units: twentieths of a point)
STYLES = {"h1": "Title", "h2": "Heading1", "quote": "Quote", "list": "Heading1"}
_ALIGN = {"left": "left", "center": "center", "right": "right", "justify": "both"}


def said(text) -> str:
    """Words as XML can have them: no control characters, nor half of one letter."""
    text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    return escape("".join(c for c in text if c in "\t\n" or c >= " " and c not in "\ufffe\uffff"))


def _letters(r) -> str:
    font = escape(r["font"], {'"': "&quot;"})
    on = lambda key, tag: f"<w:{tag}/>" if r.get(key) else ""  # noqa: E731 (never "off": a Mac's reader takes that for on)
    size = round(r["size"] * 2)
    raised = {"sup": "superscript", "sub": "subscript"}.get(r.get("raise"))
    return (f'<w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>{on("b", "b")}{on("i", "i")}{on("s", "strike")}<w:color w:val="000000"/>'
            f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>{"<w:u w:val=\"single\"/>" if r.get("u") else ""}{f"<w:vertAlign w:val=\"{raised}\"/>" if raised else ""}</w:rPr>')


def _run(r) -> str:
    parts = said(r["text"]).replace("\n", " ").split("\t")
    return f'<w:r>{_letters(r)}{"<w:tab/>".join(f"<w:t xml:space=\"preserve\">{part}</w:t>" if part else "" for part in parts)}</w:r>'


def _spaced(p) -> str:
    return f'<w:spacing w:before="0" w:after="{round(p["after"] * 20)}" w:line="{round(p["spacing"] * 240)}" w:lineRule="auto"/>'


def _paragraph(p, numbers) -> str:
    style = STYLES.get(p["kind"])
    first = round(p["first"] * INCH)
    in_ = "" if p["list"] else f'<w:ind w:left="{round(p["left"] * INCH)}" {"w:hanging" if first < 0 else "w:firstLine"}="{abs(first)}"/>'
    # (in the order the format has them)
    about = "".join([f'<w:pStyle w:val="{style}"/>' if style else "", "<w:keepNext/>" if p["kind"] in ("h1", "h2", "list") else "", "<w:pageBreakBefore/>" if p["break"] else "",
                     f'<w:numPr><w:ilvl w:val="{p["level"]}"/><w:numId w:val="{numbers[p["group"], p["list"]]}"/></w:numPr>' if p["list"] else "",
                     _spaced(p), in_, f'<w:jc w:val="{_ALIGN[p["align"]]}"/>'])
    return f'<w:p><w:pPr>{about}</w:pPr>{"".join(_run(r) for r in p["runs"])}</w:p>'


def _numbering(numbers) -> str:
    def levels(kind):
        for n in range(9):
            shape = ("decimal", "lowerLetter", "lowerRoman")[n % 3] if kind == "number" else "bullet"
            mark = f"%{n + 1}." if kind == "number" else "•◦▪"[n % 3]
            yield (f'<w:lvl w:ilvl="{n}"><w:start w:val="1"/><w:numFmt w:val="{shape}"/><w:lvlText w:val="{mark}"/><w:lvlJc w:val="left"/>'
                   f'<w:pPr><w:ind w:left="{INCH // 2 * (n + 1)}" w:hanging="{INCH // 4}"/></w:pPr></w:lvl>')
    # (each list has a shape of its own, so each starts again at 1)
    shapes = "".join(f'<w:abstractNum w:abstractNumId="{its}"><w:multiLevelType w:val="hybridMultilevel"/>{"".join(levels(kind))}</w:abstractNum>' for (_group, kind), its in numbers.items())
    some = "".join(f'<w:num w:numId="{its}"><w:abstractNumId w:val="{its}"/></w:num>' for its in numbers.values())
    return f"{_HEAD}<w:numbering {_W}>{shapes}{some}</w:numbering>"


def _styles(look) -> str:
    base = {"font": look["font"], "size": look["size"], "b": False, "i": False}
    made = "".join(f'<w:style w:type="paragraph" w:styleId="{its}"><w:name w:val="{name}"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr>{outline}</w:pPr></w:style>'
                   for its, name, outline in (("Title", "Title", ""), ("Heading1", "heading 1", '<w:keepNext/><w:outlineLvl w:val="0"/>'), ("Quote", "Quote", "")))
    return (f'{_HEAD}<w:styles {_W}><w:docDefaults><w:rPrDefault>{_letters(base)}</w:rPrDefault><w:pPrDefault/></w:docDefaults>'
            f'<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/><w:pPr>{_spaced(look)}</w:pPr></w:style>{made}</w:styles>')


def _corner(before, look) -> str:
    """At the top right of each page, half an inch down: `before`, and the page's number."""
    how = _letters({"font": look["font"], "size": look["size"]})
    mark = lambda kind: f'<w:r>{how}<w:fldChar w:fldCharType="{kind}"/></w:r>'  # noqa: E731
    says = f'<w:r>{how}<w:t xml:space="preserve">{said(before)}</w:t></w:r>' if before else ""
    return (f'{_HEAD}<w:hdr {_W}><w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/><w:jc w:val="right"/></w:pPr>{says}{mark("begin")}'
            f'<w:r>{how}<w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>{mark("separate")}<w:r>{how}<w:t>1</w:t></w:r>{mark("end")}</w:p></w:hdr>')


def whole(name, paragraphs, look, corner=None) -> bytes:
    """The file. `look`: the paper's (draft_text.paper_look). `corner`: what's before each page's number, or None for no numbers."""
    numbers = {}
    for p in paragraphs:
        if p["list"]:
            numbers.setdefault((p["group"], p["list"]), len(numbers) + 1)
    body = "".join(_paragraph(p, numbers) for p in paragraphs) or "<w:p/>"
    rel = lambda n, kind, to: f'<Relationship Id="rId{n}" Type="{_REL}/{kind}" Target="{to}"/>'  # noqa: E731
    rels = lambda *some: f'{_HEAD}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{"".join(some)}</Relationships>'  # noqa: E731
    files = {
        "[Content_Types].xml": f'{_HEAD}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               f'<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="{_TYPE}.document.main+xml"/>'
                               f'<Override PartName="/word/styles.xml" ContentType="{_TYPE}.styles+xml"/><Override PartName="/word/numbering.xml" ContentType="{_TYPE}.numbering+xml"/>'
                               f'{"" if corner is None else f"<Override PartName=\"/word/header1.xml\" ContentType=\"{_TYPE}.header+xml\"/>"}'
                               '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>',
        "_rels/.rels": rels(rel(1, "officeDocument", "word/document.xml"),
                            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'),
        "docProps/core.xml": f'{_HEAD}<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{said(name)}</dc:title></cp:coreProperties>',
        "word/document.xml": f'{_HEAD}<w:document {_W} xmlns:r="{_REL}"><w:body>{body}<w:sectPr>{"" if corner is None else "<w:headerReference w:type=\"default\" r:id=\"rId3\"/>"}<w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="{INCH}" w:right="{INCH}" w:bottom="{INCH}" w:left="{INCH}" '
                             'w:header="720" w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>',
        "word/_rels/document.xml.rels": rels(rel(1, "styles", "styles.xml"), rel(2, "numbering", "numbering.xml"), "" if corner is None else rel(3, "header", "header1.xml")),
        "word/styles.xml": _styles(look),
        "word/numbering.xml": _numbering(numbers),
        **({} if corner is None else {"word/header1.xml": _corner(corner, look)}),
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, text in files.items():
            archive.writestr(path, text)
    return out.getvalue()

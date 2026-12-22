"""Word, Excel and PowerPoint files read for Ask About This Page."""

import zipfile

import pytest

from browser import office_text
from browser.page_chat import FILE_TEXT_LIMIT, read_file

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
P = 'xmlns:p="p" xmlns:a="a"'


def office(path, parts):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as file:
        for name, text in parts.items():
            file.writestr(name, text)
    return path


def rels(**targets):
    return "<Relationships xmlns='x'>" + "".join(f'<Relationship Id="{k}" Target="{v}"/>' for k, v in
                                                 targets.items()) + "</Relationships>"


def word(path, body):
    return office(path, {"word/document.xml": f"<w:document {W} xmlns:mc='mc'><w:body>{body}</w:body></w:document>"})


def test_a_word_files_paragraphs(tmp_path):
    path = word(tmp_path / "Plan.DOCX", """
      <w:p><w:pPr><w:tabs><w:tab w:val="left"/></w:tabs></w:pPr><w:r><w:t>Ship </w:t></w:r><w:r><w:t>it &amp; go</w:t></w:r></w:p>
      <w:p><w:r><w:t>One</w:t><w:tab/><w:t>two</w:t><w:br/><w:t>three</w:t></w:r><w:del><w:r><w:delText>gone</w:delText></w:r></w:del></w:p>
      <w:p><mc:AlternateContent><mc:Choice><w:r><w:t>Box</w:t></w:r></mc:Choice>
        <mc:Fallback><w:r><w:t>Box</w:t></w:r></mc:Fallback></mc:AlternateContent></w:p>""")
    assert read_file(path) == "Ship it & go\nOne\ttwo\nthree\nBox"


def test_the_file_says_which_part_is_the_document(tmp_path):
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    path = office(tmp_path / "web.docx", {
        "_rels/.rels": f'<Relationships xmlns="x"><Relationship Id="r" Type="{kind}" Target="/word/document2.xml"/></Relationships>',
        "word/document2.xml": f"<w:document {W}><w:p><w:r><w:t>From the web</w:t></w:r></w:p></w:document>"})
    assert read_file(path) == "From the web"


def test_an_excel_files_sheets_line_up_and_its_dates_read_as_dates(tmp_path):
    path = office(tmp_path / "Budget.xlsx", {
        "xl/workbook.xml": f'<workbook {S} {R}><sheets><sheet name="Costs" r:id="b"/><sheet name="Notes" r:id="a"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": rels(a="worksheets/sheet1.xml", b="/xl/worksheets/sheet2.xml"),
        "xl/sharedStrings.xml": f"<sst {S}><si><t>Item</t></si><si><r><t>Re</t></r><r><t>nt</t></r><rPh><t>no</t></rPh></si></sst>",
        "xl/styles.xml": f'<styleSheet {S}><numFmts><numFmt numFmtId="170" formatCode="yyyy\\-mm"/>'
                         '<numFmt numFmtId="171" formatCode="[Red]0.0&quot;days&quot;"/></numFmts><cellStyleXfs><xf numFmtId="14"/></cellStyleXfs>'
                         '<cellXfs><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="170"/><xf numFmtId="171"/><xf numFmtId="22"/></cellXfs></styleSheet>',
        "xl/worksheets/sheet1.xml": f'<worksheet {S}><sheetData><row><c r="A1" t="inlineStr"><is><t>Hello</t></is></c></row></sheetData></worksheet>',
        "xl/worksheets/sheet2.xml": f"""<worksheet {S}><sheetData>
            <row><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row><row><c r="A2" s="1"/></row>
            <row><c r="A3" s="1"><v>46012</v></c><c r="B3"><f>SUM(1,2)</f><v>1200.5</v></c><c r="C3" t="b"><v>1</v></c>
                 <c r="D3" s="3"><v>46012</v></c><c r="E3" s="4"><v>46012.5</v></c></row></sheetData></worksheet>"""})
    assert read_file(path) == ("Sheet: Costs\nItem\t\tRent\n2025-12-21\t1200.5\tTRUE\t46012\t2025-12-21 12:00\n\n"
                               "Sheet: Notes\nHello")


def test_a_powerpoint_files_slides_come_in_their_order(tmp_path):
    slide = f"<p:sld {P}><a:p><a:r><a:t>%s</a:t></a:r></a:p></p:sld>"
    path = office(tmp_path / "Deck.pptx", {
        "ppt/presentation.xml": f'<p:presentation {P} {R}><p:sldIdLst><p:sldId id="256" r:id="x"/><p:sldId id="257" r:id="y"/>'
                                '</p:sldIdLst></p:presentation>',
        "ppt/_rels/presentation.xml.rels": rels(y="slides/slide2.xml", x="slides/slide10.xml"),
        "ppt/slides/slide2.xml": slide % "Second", "ppt/slides/slide10.xml": slide % "First"})
    assert read_file(path) == "Slide 1\nFirst\n\nSlide 2\nSecond"


def test_a_long_one_stops_when_theres_enough(tmp_path):
    path = word(tmp_path / "long.docx", "<w:p><w:r><w:t>" + "word " * 100 + "</w:t></w:r></w:p>" * 1)
    assert len(office_text.read(path, 100)) >= 100
    path = word(tmp_path / "longer.docx", ("<w:p><w:r><w:t>" + "word " * 100 + "</w:t></w:r></w:p>") * 2000)
    assert FILE_TEXT_LIMIT <= len(read_file(path)) + 1 < FILE_TEXT_LIMIT + 1000


def test_what_cant_be_read_says_so(tmp_path, monkeypatch):
    def refused(path):
        with pytest.raises(ValueError) as error:
            read_file(path)
        return str(error.value)
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"not a zip")
    assert "an Excel file" in refused(bad)
    assert "a Word file" in refused(office(tmp_path / "empty.docx", {"other.xml": "<a/>"}))
    assert "a PowerPoint file" in refused(office(tmp_path / "cut.pptx", {"ppt/presentation.xml": "<a>",
                                                                         "ppt/_rels/presentation.xml.rels": rels()}))
    locked = tmp_path / "locked.docx"
    locked.write_bytes(b"\xd0\xcf\x11\xe0" + b"\0" * 600)
    assert "password" in refused(locked)
    old = tmp_path / "old.doc"
    old.write_bytes(b"\xd0\xcf\x11\xe0")
    assert ".docx" in refused(old)
    assert "no text" in refused(word(tmp_path / "blank.docx", "<w:p/>"))
    tricky = office(tmp_path / "tricky.docx", {"word/document.xml": '<!DOCTYPE a [<!ENTITY b "bb">]><a>&b;</a>'})
    assert "Office made" in refused(tricky)
    monkeypatch.setattr(office_text, "UNPACKED_LIMIT", 100_000)
    assert "too much" in refused(word(tmp_path / "bomb.docx", " " * 5_000_000))

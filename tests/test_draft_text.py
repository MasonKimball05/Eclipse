# A draft's citations are worked out each time, not words that go stale (browser/draft_text.py).

from browser import draft_text as draft
from tests.test_citation_check import BURKE, HARE, src


def paper(*cites, kind=""):
    return {"paragraphs": [{"kind": "h1", "runs": [{"text": "Symbols & Us"}]},
                           {"kind": kind, "runs": [r for c in cites for r in ({"text": "This is so ", "i": True}, {"cite": c, "where": "3"}, {"text": ". "})]}]}


def test_a_new_style_changes_every_citation_and_the_list():
    data = draft.clean(paper("b"))
    plain, markup = draft.page(data, [BURKE, HARE], "mla")
    assert "This is so (Burke 3)." in plain and "Works Cited" in plain and "Hare" not in plain
    assert "<i>This is so </i>" in markup and "Symbols &amp; Us" in markup and "text-align: center" in markup
    assert "(Burke, 1966, p. 3)" in draft.page(data, [BURKE, HARE], "apa")[0]


def test_two_of_one_year_are_told_apart_only_when_both_are_cited():
    other = src("b2", "Burke", "Another", 1966)
    assert "1966," in draft.page(paper("b"), [BURKE, other], "apa")[0]
    plain = draft.page(paper("b", "b2"), [BURKE, other], "apa")[0]
    assert "1966a" in plain and "1966b" in plain


def test_numbers_go_by_the_paper_and_leave_yours_alone():
    some = [{**BURKE, "cited": 1}, {**HARE, "cited": 2}]
    plain = draft.page(paper("h", "b", "h"), some, "acs")[0]
    assert plain.index("¹") < plain.index("²") and plain.index("Hare") < plain.index("Burke")
    assert [s["cited"] for s in some] == [1, 2]


def test_a_source_thats_gone_says_so():
    assert draft.GONE in draft.page(paper("nobody"), [BURKE], "mla")[0]
    assert "Works Cited" not in draft.page(paper("nobody"), [BURKE], "mla")[0]


def test_what_is_kept_is_only_what_it_should_be():
    data = draft.clean({"paragraphs": [3, {"kind": "script", "runs": [{"text": "a <b>", "b": 1}, {"cite": 4}, {"cite": "b", "where": 3}, "x"]}, {"runs": 3}]})
    assert data == {"paragraphs": [{"kind": "", "runs": [{"text": "a <b>"}, {"cite": "b", "where": "3"}]}], "raised": False}
    assert "a &lt;b&gt;" in draft.page(data, [BURKE], "mla")[1]
    for wrong in (None, [], {}, {"paragraphs": 3}):
        assert draft.clean(wrong) == {"paragraphs": [], "raised": False}
    assert draft.words(data) == 2 and draft.cited(data) == ["b"]


def test_two_together_share_a_bracket_or_a_comma():
    both = {"paragraphs": [{"kind": "", "runs": [{"text": "So it is "}, {"cite": "b", "where": "3"}, {"text": " "}, {"cite": "h", "where": "4"}, {"text": "."}]}]}
    assert "So it is (Burke 3; Hare and Lopez 4)." in draft.page(both, [BURKE, HARE], "mla")[0]
    both["paragraphs"][0]["runs"] = [{"text": "So it is."}, {"cite": "b", "where": ""}, {"cite": "h", "where": ""}]
    assert "<sup>1,2</sup>" in draft.page(both, [BURKE, HARE], "ama")[1]


def test_a_paper_copied_out_passes_its_own_check_in_every_style():
    from PyQt6.QtGui import QTextDocument
    from browser import citation_check, citations, draft_page
    for style in citations.STYLES:
        stop = [{"text": "."}] if style not in citations.NUMBERED else []
        first = [{"text": "."}] if style in citations.NUMBERED else []
        data = {"paragraphs": [{"kind": "", "runs": [{"text": "So it is"}, *first, *([] if first else [{"text": " "}]), {"cite": "b", "where": "3"}, *([] if first else [{"text": " "}]), {"cite": "h", "where": ""}, *stop]},
                               {"kind": "", "runs": [{"text": "He says “so it is”"}, *first, *([] if first else [{"text": " "}]), {"cite": "b", "where": "16"}, *stop]}]}
        plain, markup = draft.page(data, [BURKE, HARE], style)
        doc = QTextDocument()
        doc.setHtml(markup)
        for text in (plain, draft_page.marked(doc)):
            found = citation_check.check(text, [BURKE, HARE], style)
            assert not found["uncited"] and not found["unknown"], (style, text[:200], found)


FORMATTED = {"look": {"font": "Georgia", "size": 11, "spacing": 1.5, "after": 6}, "paragraphs": [
    {"kind": "h1", "runs": [{"text": "Symbols & Us"}]},
    {"kind": "", "runs": [{"text": "This is "}, {"text": "big", "size": 20, "font": "Arial", "b": True}, {"cite": "b", "where": "3"}, {"text": "H"}, {"text": "2", "raise": "sub"}, {"text": "O", "s": True}]},
    {"kind": "", "list": "number", "runs": [{"text": "one"}]}, {"kind": "", "list": "number", "level": 1, "runs": [{"text": "under"}]}, {"kind": "", "list": "number", "runs": [{"text": "two"}]},
    {"kind": "", "as": {"align": "justify", "left": 1, "first": 0, "spacing": 1}, "runs": [{"text": "between"}]}, {"kind": "", "list": "number", "runs": [{"text": "first again"}]}]}


def test_how_it_looks_goes_along_when_its_copied():
    data = draft.clean(FORMATTED)
    assert draft.clean(data) == data
    plain, markup = draft.page(data, [BURKE], "mla")
    assert "1. one\n    a. under\n2. two\n\nbetween\n\n1. first again" in plain
    assert "font-family: 'Georgia'; font-size: 11pt" in markup and "font-family: 'Arial'; font-size: 20pt;\"><b>big</b>" in markup
    assert "line-height: 150%" in markup and "margin-bottom: 6pt" in markup and "<sub>2</sub>" in markup and "<s>O</s>" in markup
    assert "line-height: 100%; text-align: justify; margin-left: 1in; text-indent: 0in;" in markup and markup.count("<ol") == markup.count("</ol>") == 3
    # The list of what's cited is in the paper's font too, hung as the style has it
    ending = markup[markup.index("Works Cited"):]
    assert "margin-left: 0.5in; text-indent: -0.5in;" in ending and "Times" not in markup


def test_only_what_a_look_can_be():
    wrong = draft.clean({"look": {"font": "x'; color: red", "size": 9999, "spacing": True, "nope": 1}, "paragraphs": [
        {"kind": "h2", "list": "bullet", "as": {"align": "up", "left": -4, "after": "6"}, "runs": [{"text": "a", "b": False, "font": 3, "raise": "x"}]},
        {"kind": "", "list": "what", "level": 99, "runs": [{"text": "b", "b": False}]}]})
    assert wrong == {"paragraphs": [{"kind": "h2", "runs": [{"text": "a", "b": False}]}, {"kind": "", "runs": [{"text": "b"}]}], "raised": False}
    assert draft.roman(4) == "iv" and draft.roman(29) == "xxix"


def test_a_word_file():
    import io
    import xml.etree.ElementTree as ET
    import zipfile
    from browser import docx, documents
    data = draft.clean(FORMATTED)
    whole = docx.whole("Us \x07& them", draft.worked_out(data, [BURKE], "mla"), draft.paper_look(data))
    archive = zipfile.ZipFile(io.BytesIO(whole))
    for name in archive.namelist():
        ET.fromstring(archive.read(name))
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    rows = list(ET.fromstring(archive.read("word/document.xml")).iter(f"{w}p"))
    about = lambda row, tag, key="val": (found := row.find(f"{w}pPr/{w}{tag}")) is not None and found.get(w + key)  # noqa: E731
    assert about(rows[0], "jc") == "center" and about(rows[0], "pStyle") == "Title" and about(rows[1], "ind", "firstLine") == "720" and about(rows[1], "spacing", "line") == "360"
    assert about(rows[5], "jc") == "both" and about(rows[5], "ind", "left") == "1440" and about(rows[-1], "ind", "hanging") == "720"
    numbers = [row.find(f"{w}pPr/{w}numPr/{w}numId").get(w + "val") for row in rows if row.find(f"{w}pPr/{w}numPr") is not None]
    assert numbers == ["1", "1", "1", "2"]  # (the second list starts again at 1)
    big = next(r for r in rows[1].iter(f"{w}r") if r.find(f"{w}t").text == "big")
    assert big.find(f"{w}rPr/{w}sz").get(w + "val") == "40" and big.find(f"{w}rPr/{w}rFonts").get(w + "ascii") == "Arial"
    assert "pageBreakBefore" in archive.read("word/document.xml").decode() and documents is not None


HEAD = {"name": "Jane Q. Doe, Jr.", "school": "Department of Biology, State University", "teacher": "Professor Lee", "course": "English 101", "date": "2027-01-15"}


def test_the_heading_a_style_wants():
    data = draft.clean({**FORMATTED, "head": {**HEAD, "nope": 1}})
    assert draft.clean(data) == data and data["head"] == HEAD
    assert draft.clean({"head": {"course": "x"}}).get("head") is None is draft.clean({"head": 3}).get("head")
    plain, markup = draft.page(data, [BURKE], "mla")
    assert plain.startswith("Jane Q. Doe, Jr.\nProfessor Lee\nEnglish 101\n15 January 2027\n\nSymbols & Us\n\nThis is") and draft.corner(data, "mla") == "Doe "
    rows = draft.worked_out(data, [BURKE], "mla")
    assert all((r["align"], r["left"], r["first"], r["spacing"]) == ("left", 0, 0, 1.5) for r in rows[:4]) and not any(r["break"] for r in rows[:5])
    # APA: a page of its own, the title three lines down in bold, and again where the paper starts
    rows = draft.worked_out(data, [BURKE], "apa")
    says = ["".join(r["text"] for r in p["runs"]) for p in rows]
    assert says[:11] == ["", "", "", "Symbols & Us", "", "Jane Q. Doe, Jr.", "Department of Biology, State University", "English 101", "Professor Lee", "January 15, 2027", "Symbols & Us"]
    assert rows[3]["runs"][0]["b"] and all(r["align"] == "center" and not r["break"] for r in rows[:10]) and rows[10]["break"] and draft.corner(data, "apa") == ""
    # With no line that's a title, what the Constellation's called; and only some of it copied has none of this
    bare = draft.clean({"head": {"name": "Ann Lee"}, "paragraphs": [{"kind": "", "runs": [{"text": "Bees."}]}]})
    assert "Bees and Us" in draft.page(bare, [], "apa", called="Bees and Us")[0] and "Bees and Us" not in draft.page(bare, [], "mla", called="Bees and Us")[0]
    assert draft.page(bare, [], "mla", listed=False)[0] == "Bees." and draft.corner({}, "mla") is None
    assert draft.last_name("Ann Lee III") == "Lee" and draft.last_name("Cher") == "Cher" and draft.dated("Spring 2027", "mla") == "Spring 2027"


def test_page_numbers_in_a_word_file():
    import io
    import xml.etree.ElementTree as ET
    import zipfile
    from browser import docx
    data = draft.clean({**FORMATTED, "head": {**HEAD, "last": "Doe & Co"}})
    make = lambda corner: zipfile.ZipFile(io.BytesIO(docx.whole("Us", draft.worked_out(data, [BURKE], "mla"), draft.paper_look(data), corner)))  # noqa: E731
    archive = make(draft.corner(data, "mla"))
    for name in archive.namelist():
        ET.fromstring(archive.read(name))
    read = lambda name: archive.read(name).decode()  # noqa: E731
    top = read("word/header1.xml")
    assert ">Doe &amp; Co </w:t>" in top and " PAGE " in top and 'w:val="right"' in top and top.count("fldChar ") == 3 and "Georgia" in top
    assert '/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"' in read("[Content_Types].xml")
    assert 'Id="rId3"' in read("word/_rels/document.xml.rels") and 'relationships/header" Target="header1.xml"' in read("word/_rels/document.xml.rels")
    assert '<w:sectPr><w:headerReference w:type="default" r:id="rId3"/><w:pgSz' in read("word/document.xml")
    archive = make(None)
    assert "word/header1.xml" not in archive.namelist() and "header1" not in read("[Content_Types].xml") + read("word/_rels/document.xml.rels") + read("word/document.xml")

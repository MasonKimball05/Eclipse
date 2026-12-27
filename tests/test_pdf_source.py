"""A PDF as a source: its words, what it says of itself, and which page something's on. (article.pdf: tools/make_test_pdf.py)"""
from pathlib import Path

import pytest

from browser import pdf_source
from browser.refused import Refused

pytest.importorskip("PyQt6.QtPdf")
PDF = Path(__file__).parent / "live" / "site" / "article.pdf"


def test_its_words_and_what_it_says_of_itself():
    got = pdf_source.read(PDF, "https://example.com/article.pdf")
    assert got["count"] == 3 and len(got["pages"]) == 3
    # A word cut at a line's end is whole again, and one with a hyphen of its own keeps it
    assert "is associated with more citations. We looked at eighty-five trials" in got["pages"][0]
    assert got["found"]["title"] == "" and got["found"]["doi"] == "10.1000/example.308" and got["found"]["kind"] == "journal"
    assert "found the well-known effect again. It was not small." in got["pages"][0] or not Path("/usr/share/dict/words").exists()


def test_only_whats_there_to_read():
    pages = ["Sharing Data\nJane Doe\n10.1000/abc.1.", "", ""]
    said = pdf_source.details({"title": "Sharing Data", "author": "Jane Doe"}, pages)
    assert said["title"] == "Sharing Data" and said["authors"] == [{"family": "Doe", "given": "Jane"}] and said["doi"] == "10.1000/abc.1"
    said = pdf_source.details({"title": "Another Thing", "author": "Some User"}, pages)
    assert said["title"] == "" and said["authors"] == []
    assert pdf_source.details({"title": "", "author": ""}, ["arXiv:2101.00001v2 [cs.CL]"])["doi"] == "10.48550/arXiv.2101.00001"
    assert pdf_source.details({"title": "", "author": ""}, ["x"], "https://arxiv.org/pdf/2101.00001v2")["doi"] == "10.48550/arXiv.2101.00001"


def test_mending():
    assert pdf_source.mended(["a co-\noperative one, as co-operative as any"])[0].startswith("a co-operative one")
    assert pdf_source.mended(["the eﬃcient trans\ufffeport of trans-\nport and transport"]) == ["the efficient transport of transport and transport"]
    if known := pdf_source._dictionary():
        said = pdf_source.mended(["re\ufffeleasing data\ufffesets, long\ufffeterm mono\ufffespace stud\ufffeies"])[0]
        assert known and said == "releasing datasets, long-term monospace studies"
    long = "This line is quite as long as the others in it are"
    assert pdf_source.mended([f"Heading\n{long}\nand it ends.\n{long}\n{long}"])[0] == f"Heading\n{long} and it ends.\n{long} {long}"


def test_pages():
    kept = pdf_source.article({"found": {"title": ""}, "pages": ["One <b> here and", "over the page. Twice said", "Twice said"]}, "x")["html"]
    assert "<b>" not in kept and pdf_source.page_of(kept, "One <b> here") == 1 and pdf_source.page_of(kept, "here and over the page") == 1
    assert pdf_source.page_of(kept, "twice said") == 0 and pdf_source.page_of(kept, "not there") == 0
    assert pdf_source.printed({"pages": "90-92", "leaves": 3}, 2) == "91" and pdf_source.printed({"pages": "90-94", "leaves": 3}, 2) == ""
    assert pdf_source.article({"found": {"title": ""}, "pages": ["", " "]}, "scan") is None


def test_what_isnt_one(tmp_path):
    (tmp_path / "a.pdf").write_text("no")
    with pytest.raises(Refused, match="isn't a PDF"):
        pdf_source.read(tmp_path / "a.pdf")
    (tmp_path / "b.pdf").write_bytes(b"%PDF-1.4\nbroken")
    with pytest.raises(Refused, match="damaged"):
        pdf_source.read(tmp_path / "b.pdf")
    with pytest.raises(Refused, match="any more"):
        pdf_source.read(tmp_path / "c.pdf")

"""Documents attached to a Constellation (browser/documents.py): kept as copies, let go with Undo, read, and never a way to anywhere else."""
import json
import sys
import zipfile

import pytest

from browser import constellations as c
from browser import documents as d

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def word(path, *paragraphs):
    body = "".join(f"<w:p><w:pPr><w:tabs><w:tab w:val='left'/></w:tabs></w:pPr><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", f"<w:document xmlns:w='{W}'><w:body>{body}</w:body></w:document>")
    return path


@pytest.fixture
def store(data_dir):
    return c.Constellations()


def attach(store, one, path, its_id="doc1"):
    d.copy_in(path, store.document_folder(one, its_id))
    return store.add_document(one, its_id, path.name, path.stat().st_size)


def test_a_copy_is_kept_and_comes_back(store, tmp_path):
    one, path = store.new("Paper"), tmp_path / "Rubric & notes.txt"
    path.write_text("Ten points")
    entry = attach(store, one, path)
    path.write_text("Changed since")
    again = c.Constellations()
    back = again.get(one["id"])
    assert back["documents"] == [entry] and again.document(back, entry).read_text() == "Ten points"
    assert not back["sources"] and c.progress(back) == c.progress(store.new("Another"))  # (not a source, nor counted as one)


def test_removed_with_undo_and_gone_the_next_time(store, tmp_path):
    one, path = store.new("Paper"), tmp_path / "data.json"  # (.json: a kept text's ending)
    path.write_text("{}")
    entry = attach(store, one, path)
    undo = store.remove_document(one, entry)
    assert not one["documents"] and store.document(one, entry).exists()
    undo()
    c.Constellations().all()
    assert one["documents"] == [entry] and store.document(one, entry).exists()
    store.remove_document(one, entry)
    c.Constellations().all()
    assert not store.document_folder(one, entry["id"]).exists()


def test_an_older_eclipse_leaves_them_be(store, tmp_path, monkeypatch):
    """One that's never heard of them keeps the list, as `_with_the_rest` keeps whatever it doesn't know, and only clears its own files."""
    one, path = store.new("Paper"), tmp_path / "a.json"
    path.write_text("{}")
    entry = attach(store, one, path)
    kept = json.loads((store.folder / f"{one['id']}.json").read_text())
    checked = c._checked
    monkeypatch.setattr(c, "_checked", lambda *a: {k: v for k, v in checked(*a).items() if k != "documents"})
    old = {**checked(kept, one["id"])}
    old.pop("documents")
    assert {**{k: v for k, v in kept.items() if k not in old}, **old}["documents"] == [entry]
    assert not list((store.folder / one["id"]).glob("*.json"))  # (all it clears)


def test_a_name_is_only_a_name(store):
    for name in ("../../x.txt", "/etc/passwd", "a\\b.txt", "..", "", "  ", "a\nb", "C:x.txt", 7, None, "x" * 300):
        assert d.checked({"id": "x", "name": name}) is None
    assert d.checked({"id": "x", "name": "Été 2.docx", "size": -4, "added": "now"}) == {"id": "x", "name": "Été 2.docx", "size": 0, "added": 0.0, "asks": False}


def test_what_isnt_kept(tmp_path):
    (tmp_path / "Thing.app").mkdir()
    for path, why in ((tmp_path / "Thing.app", "is a folder"), (tmp_path / "gone.txt", "isn't there")):
        with pytest.raises(d.Refused, match=why):
            d.copy_in(path, tmp_path / "to")
    big = tmp_path / "big.mov"
    with open(big, "wb") as file:
        file.truncate(d.LARGEST + 1)
    with pytest.raises(d.Refused, match="too big"):
        d.copy_in(big, tmp_path / "to")
    assert not (tmp_path / "to").exists()


def test_never_opened_if_opening_would_run_it():
    for name in ("a.command", "a.sh", "a.app", "a.exe", "a.desktop", "a.html", "a.pdf.command", "a.py", "none", ".docx"):
        assert not d.opens(name)
    assert d.opens("Essay.DOCX") and d.opens("a.pdf") and d.opens("Slides.key")
    assert (d.what("a.docx"), d.what("a.zip"), d.what("a")) == ("Word document", "ZIP file", "File")
    assert [d.size_words(n) for n in (1, 999, 1000, 24_400, 999_600, 1_500_000)] == ["1 byte", "999 bytes", "1 KB", "24 KB", "1.0 MB", "1.5 MB"]


def test_saved_under_another_name_its_still_found(tmp_path):
    (tmp_path / "Essay final.docx").write_text("x")
    (tmp_path / "~$say final.docx").write_text("Word's own")
    (tmp_path / ".DS_Store").write_text("")
    assert d.found(tmp_path, "Essay.docx").name == "Essay final.docx"
    (tmp_path / "Another.docx").write_text("x")
    assert d.found(tmp_path, "Essay.docx") is None and d.found(tmp_path, "Another.docx").name == "Another.docx"
    assert d.found(tmp_path / "gone", "x") is None


def test_the_words_in_them(tmp_path):
    assert d.words(word(tmp_path / "a.docx", "Use APA.", "At least 5 sources &amp; a title")) == "Use APA.\nAt least 5 sources & a title"
    with zipfile.ZipFile(tmp_path / "s.pptx", "w") as archive:
        for n, said in ((10, "Last"), (2, "Second"), (1, "First")):
            archive.writestr(f"ppt/slides/slide{n}.xml", "<s xmlns:a='http://schemas.openxmlformats.org/drawingml/2006/main'>"
                                                         f"<a:p><a:r><a:t>{said}</a:t></a:r></a:p></s>")
    assert d.words(tmp_path / "s.pptx") == "First\n\nSecond\n\nLast"
    (tmp_path / "u.txt").write_bytes("Überblick".encode("utf-16"))
    assert d.words(tmp_path / "u.txt") == "Überblick"
    (tmp_path / "bad.docx").write_text("not a zip")
    (tmp_path / "empty.txt").write_text(" \n")
    (tmp_path / "x.zip").write_text("x")
    for name, why in (("bad.docx", "damaged"), ("empty.txt", "no words"), ("x.zip", "can't read"), ("gone.txt", "couldn't be read")):
        with pytest.raises(d.Refused, match=why):
            d.words(tmp_path / name)


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS reads these")
def test_rich_text_is_read_by_the_mac(tmp_path):
    (tmp_path / "a.rtf").write_text(r"{\rtf1\ansi Due {\b January} 15.}")
    assert d.words(tmp_path / "a.rtf") == "Due January 15."


def test_not_in_a_file_you_share(store, tmp_path):
    from browser import constellation_share, constellation_sync
    one, path = store.new("Paper"), tmp_path / "private.txt"
    path.write_text("mine")
    attach(store, one, path)
    what, texts = constellation_share.gathered(store, one)
    assert "documents" not in what and not texts and "private.txt" not in json.dumps(constellation_sync.items_of(one))
    came, _texts = constellation_share.parse({"format": constellation_share.FORMAT, "version": 1, "constellation": {**what, "documents": one["documents"]}})
    assert came["documents"] == []


def test_in_a_backup(store, tmp_path):
    from browser import backup
    one, path = store.new("Paper"), tmp_path / "Essay.txt"
    path.write_text("words")
    attach(store, one, path)
    backup.create(tmp_path / "all.zip")
    with zipfile.ZipFile(tmp_path / "all.zip") as archive:
        assert any(n.endswith(f"constellations/{one['id']}/documents/doc1/Essay.txt") for n in archive.namelist())


def test_a_google_doc_is_its_link(store):
    doc = "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz01234/edit?tab=t.0"
    assert d.online(doc) == ("document", "1AbCdEfGhIjKlMnOpQrStUvWxYz01234") == d.online(doc.replace("/document/d", "/document/u/1/d").split("?")[0])
    for other in ("https://docs.google.com/document/u/0/", "https://docs.google.com.evil.com/document/d/" + "a" * 30, "http://docs.google.com/document/d/" + "a" * 30,
                  "https://docs.google.com/document/d/e/2PACX-1vabcdefghijklmnopq/pub", "javascript:alert(1)", None, 5):
        assert d.online(other) is None
    assert d.online_name("AI/ML plan - Google Docs", doc) == "AI/ML plan" and d.online_name("", doc) == "Google Doc"
    one = store.new("Paper")
    entry = store.add_document(one, "doc1", "AI/ML plan", 0, doc)
    back = c.Constellations().get(one["id"])
    assert back["documents"] == [entry] and entry["url"] == doc and store.document(one, entry) is None
    assert d.attached(back["documents"], doc.split("?")[0]) == entry and d.attached(back["documents"], doc.replace("1Ab", "2Ab")) is None
    assert d.checked({"id": "x", "name": "x", "url": "https://example.com/"}) is None

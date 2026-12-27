# Marking up a PDF (browser/pdf_markup.py, native/Sources/PdfMarkup.swift): each kind of mark, undone and redone, a
# form filled in, and the copy read back by macOS's own PDFKit; the original never touched.

import os
import subprocess
from pathlib import Path

import pytest
from live_helpers import open_page, pause, wait_until

# Two pages of text and a form with one field, "name" (written by hand: nothing here makes PDF forms)
def make_pdf(path: Path):
    text = (b"BT /F1 18 Tf 72 700 Td (The quick brown fox jumps over the lazy dog.) Tj ET",
            b"BT /F1 18 Tf 72 700 Td (A second page.) Tj ET")
    objects = [b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [8 0 R] /DA (/Helv 12 Tf 0 g) /DR << /Font << /Helv 7 0 R >> >> >> >>",
               b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>"]
    for i in (0, 1):
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 7 0 R >> >>%s >>" % (5 + i, b" /Annots [8 0 R]" if i == 0 else b""))
    for body in text:
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    objects.append(b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (name) /V () /Rect [72 600 300 622] /P 3 0 R /F 4 "
                   b"/DA (/Helv 12 Tf 0 g) >>")
    out, places = b"%PDF-1.6\n", []
    for n, body in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % p for p in places)
    out += b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    path.write_bytes(out)
    return path


@pytest.fixture
def markup(window, monkeypatch, tmp_path):
    monkeypatch.setenv("ECLIPSE_NATIVE", "1")
    from browser import native
    if not native.available():
        pytest.skip("the native pages aren't built")
    feature = window.feature("pdf_markup")
    source = make_pdf(tmp_path / "form.pdf")
    yield feature, source
    for page in list(feature.pages.values()):
        page.update({"command": {"do": "save", "path": str(tmp_path / "tidy.pdf")}})  # (nothing to ask about)
        page.close()
    wait_until(lambda: not feature.pages, 3)


def do(page, what, **more):
    page.update({"command": {"do": what, **more}})
    return page.state().get("result")


def kinds(page, path) -> str:
    """The kinds of mark in a saved PDF ("Highlight", "FreeText"…), read back by PDFKit."""
    return do(page, "marks", path=str(path))


def test_marks_go_into_a_copy_and_the_original_stays(markup, tmp_path):
    feature, source = markup
    before = source.read_bytes()
    assert feature.open(source)
    page = feature.pages[str(source.resolve())]
    assert do(page, "highlight", text="quick brown fox") is True
    do(page, "note", x=300, y=500, text="Check this")
    do(page, "text", x=80, y=450, text="Words on the page")
    do(page, "draw", x=80, y=380)
    do(page, "sign", x=200, y=300)
    assert do(page, "fill", field="name", text="A. Person") is True
    assert page.state()["unsaved"] is True
    shots = os.environ.get("NATIVE_SHOTS")
    if shots:
        pause(1.0)
        subprocess.run(["screencapture", "-x", "-o", "-l", str(page.window_number()), f"{shots}/pdf.png"])
    copy = tmp_path / "copy.pdf"
    assert do(page, "save", path=str(copy)) is True and page.state()["unsaved"] is False
    assert kinds(page, copy) == "FreeText Highlight Ink Ink Text"
    assert b"A. Person" in copy.read_bytes()
    assert do(page, "save", path=str(source)) is False  # (never over the original)
    assert source.read_bytes() == before


def test_undo_takes_marks_off_one_at_a_time(markup, tmp_path):
    feature, source = markup
    feature.open(source)
    page = feature.pages[str(source.resolve())]
    do(page, "highlight", text="lazy dog")
    do(page, "draw", x=80, y=380)
    do(page, "undo")
    do(page, "save", path=str(tmp_path / "one.pdf"))
    assert kinds(page, tmp_path / "one.pdf") == "Highlight"
    do(page, "undo")
    do(page, "redo")
    do(page, "redo")
    do(page, "save", path=str(tmp_path / "two.pdf"))
    assert kinds(page, tmp_path / "two.pdf") == "Highlight Ink"


def test_an_empty_note_is_never_added(markup):
    feature, source = markup
    feature.open(source)
    page = feature.pages[str(source.resolve())]
    do(page, "note", x=300, y=500, text="  ")
    assert page.state()["unsaved"] is False


def test_quitting_keeps_unsaved_marks_beside_the_original(markup):
    from browser.pdf_markup import KEPT_SETTING
    feature, source = markup
    feature.open(source)
    do(feature.pages[str(source.resolve())], "highlight", text="lazy dog")
    feature.shutdown()
    kept = source.with_name("form (marked up).pdf")
    assert wait_until(lambda: not feature.pages, 3)
    feature.open(source)
    assert kinds(feature.pages[str(source.resolve())], kept) == "Highlight"
    assert [Path(p).name for p in feature.window.store.settings[KEPT_SETTING]] == [kept.name]


def test_a_pdf_opens_its_own_window_and_links_go_to_tabs(markup, window, site, tmp_path):
    feature, source = markup
    tabs = len(list(window.store.all_tabs()))
    window.open_external(source.as_uri())
    assert wait_until(lambda: str(source.resolve()) in feature.pages, 3) and len(list(window.store.all_tabs())) == tabs
    feature._act("link", {"url": "file:///etc/hosts"})
    assert len(list(window.store.all_tabs())) == tabs
    feature._act("link", {"url": f"{site}/index.html"})
    assert len(list(window.store.all_tabs())) == tabs + 1
    broken = tmp_path / "broken.pdf"
    broken.write_text("not a pdf")
    assert feature.open(broken) is False and "Couldn't open" in window.toasts[-1]


def test_a_downloaded_pdf_offers_mark_up(markup, window, site, site_root):
    feature, source = markup
    window.store.settings["tidy_downloads"] = False
    window.store.settings["pdfs_in_tabs"] = False
    window.apply_pdfs()
    (Path(site_root) / "paper.pdf").write_bytes(source.read_bytes())
    window.open_url(f"{site}/paper.pdf")
    assert wait_until(lambda: any(t.startswith("Downloaded paper") for t in window.toasts), 10)
    window.toast_action()
    assert wait_until(lambda: any(Path(p).name.startswith("paper") for p in feature.pages), 3)
    item = next(i for i in window._downloads.items if Path(i.path or "").name.startswith("paper"))
    assert [label.split(" ")[0] for label, _ in window._downloads.file_actions(item)] == ["Mark", "Add"]
    window.store.settings.pop("pdfs_in_tabs")
    window.apply_pdfs()


def test_one_open_in_a_tab_is_marked_up_from_there(markup, window, site, site_root, tmp_path, monkeypatch):
    from browser import pdf_markup
    feature, source = markup
    (Path(site_root) / "shown.pdf").write_bytes(source.read_bytes())
    saved = tmp_path / "saved"
    saved.mkdir()
    monkeypatch.setattr(pdf_markup, "ytdlp_settings", lambda _store: {"folder": str(saved)})
    names = lambda: [name for name, *_more in feature.commands()]  # noqa: E731
    tab = open_page(window, f"{site}/index.html")
    pause(0.3)
    assert "Mark Up This PDF" not in names()
    tab = open_page(window, f"{site}/shown.pdf")
    assert wait_until(lambda: "Mark Up This PDF" in names(), 5)
    menu = window._menu()
    feature.tab_menu(menu, tab, "today")
    menu.actions()[0].trigger()
    assert wait_until(lambda: str((saved / "shown.pdf").resolve()) in feature.pages, 10)
    assert (saved / "shown.pdf").read_bytes() == source.read_bytes()


def test_the_mouse_draws_places_moves_and_picks(markup, tmp_path):
    feature, source = markup
    feature.open(source)
    page = feature.pages[str(source.resolve())]
    pause(0.5)  # (laid out: places on the page are where they'll be)
    do(page, "tool", text="draw")
    do(page, "mouse", points=[[100, 500], [140, 520], [180, 500]])
    do(page, "tool", text="select")
    at = do(page, "mouse", points=[[140, 510], [160, 530], [190, 560]])  # (picked up, and moved by 50, 50)
    assert at and abs(at[0] - 146) < 3 and abs(at[1] - 546) < 3, at
    do(page, "undo")
    assert do(page, "mouse", points=[[140, 510]]) != at  # (back where it was drawn, and picked there)
    do(page, "delete")
    do(page, "tool", text="text")
    do(page, "mouse", points=[[300, 400]])
    do(page, "type", text="Typed")
    do(page, "save", path=str(tmp_path / "mouse.pdf"))
    assert kinds(page, tmp_path / "mouse.pdf") == "FreeText"


def test_marks_kept_at_quitting_are_told_of_at_the_next_launch(markup, window, tmp_path):
    from browser import pdf_markup
    feature, source = markup
    window.store.settings[pdf_markup.KEPT_SETTING] = [str(source), str(tmp_path / "gone.pdf")]
    feature.ready()
    assert wait_until(lambda: window.toasts and window.toasts[-1] == f"Your marks were kept in “{source.name}”", 4)
    assert pdf_markup.KEPT_SETTING not in window.store.settings  # (once)

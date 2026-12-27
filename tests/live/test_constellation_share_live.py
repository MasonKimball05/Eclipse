"""Sending a Constellation as a file and opening one, and its PDFs."""
import sys
import json
import os
from pathlib import Path

import pytest
from PyQt6.QtCore import QEvent, QUrl
from PyQt6.QtWidgets import QFileDialog, QMenu

from browser import constellation_pdf, constellation_share, macos, molecule, pdf_source, prompts
from live_helpers import pause, wait_until

KNOWN = json.loads((Path(__file__).parents[1] / "pubchem.json").read_text())
SHOTS = os.environ.get("NATIVE_SHOTS")
TALK = ("Sharing research data is associated with more citations for the papers that share it.", "Coral reefs bleach when the sea water warms for weeks.",
        "Papers whose data is shared in public are cited more, across research fields.")


def packed(name):
    return molecule.pack(molecule.from_molfile(KNOWN[name]["sdf"]))


@pytest.fixture
def lab(window, monkeypatch):
    feature = window.feature("constellations")
    before = {one["id"] for one in feature.store.all()}
    store, one = feature.store, feature.store.new("Energy in the cell", "apa", kind="biochem")
    sources = []
    for n, words in enumerate(TALK):
        found = {"title": f"{words.split(' is ')[0].split(' when ')[0][:60]}: a study", "url": f"https://site{n}.example/page", "date": [2020 + n, 3, 1], "authors": [{"family": f"Writer{n}", "given": "Ada"}]}
        sources.append(store.add(one, found, {"title": found["title"], "html": f"<p>{words}</p>" * 9, "words": 100, "text": 900, "site": "Example"})[0])
    store.quote(one, sources[0], TALK[0], "12")
    names = list(KNOWN)[:3]
    for name in names:
        store.add_molecule(one, KNOWN[name]["title"], packed(name), KNOWN[name]["cid"])
    side = [{"n": 1, "title": KNOWN[names[0]]["title"], "mol": packed(names[0]), "cid": 0}]
    store.add_reaction(one, title="A step", left=side, right=side, both=True, over="an enzyme", under="", ph=None, note="Where it happens.")
    said = []
    toast = window.toast
    monkeypatch.setattr(window, "toast", lambda text, *rest: (said.append(text), toast(text, *rest)))
    feature.open(one)
    pause(0.3)
    yield feature, one, said
    for other in [c for c in feature.store.all() if c["id"] not in before]:
        feature.delete(other)


def page_sizes(path):
    from PyQt6.QtPdf import QPdfDocument
    document = QPdfDocument(None)
    document.load(str(path))
    return [(size.width(), size.height()) for size in map(document.pagePointSize, range(document.pageCount()))]


def page(window):
    return window.current_tab.view


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS's share menu (it asks where to save it elsewhere)")
def test_its_menu_sends_it_and_opening_the_file_adds_another(window, lab, monkeypatch, tmp_path):
    feature, one, said = lab
    menus, shared, asked = [], [], []
    monkeypatch.setattr(QMenu, "exec", lambda menu, *_a: menus.append([a.text() for a in menu.actions() if a.text()]))
    monkeypatch.setattr(macos, "share", lambda _w, url, anchor: shared.append((url, anchor)) or True)
    monkeypatch.setattr(prompts, "choose", lambda _p, _t, text, buttons, then, detail="", **_k: asked.append((text, buttons, detail, then)))
    page(window).share.click()
    assert menus[-1][1:] == ["Save as a File…", "Molecules as PDF…", "Star Map as PDF…", "Sources and Quotations as PDF…", "All of It as PDF…"]
    feature.share()
    if os.sys.platform != "darwin":
        return
    assert wait_until(lambda: shared, 5) and not asked
    path = QUrl(shared[0][0]).toLocalFile()
    assert path.endswith("Energy in the cell.eclipse-constellation") and "%20" in shared[0][0]

    class FileOpen:  # (as the Finder and the Dock send it)
        type = staticmethod(lambda: QEvent.Type.FileOpen)
        url = staticmethod(lambda: QUrl.fromLocalFile(path))
        file = staticmethod(lambda: path)
    from PyQt6.QtNetwork import QLocalServer
    from browser.app import LinkReceiver
    monkeypatch.setattr(window, "bring_to_front", lambda: None)
    assert LinkReceiver(window, QLocalServer()).eventFilter(None, FileOpen())
    assert wait_until(lambda: asked, 5)
    text, buttons, detail, then = asked[0]
    assert text == "Add the Constellation “Energy in the cell”, with 3 sources, 1 quotation, 3 molecules and 1 reaction?" and "by that name already" in detail
    count = len(feature.store.all())
    then(0)
    assert wait_until(lambda: len(feature.store.all()) == count + 1 and said[-1] == "Added “Energy in the cell”", 5)
    new = feature.here()
    assert new["id"] != one["id"] and window.store.active_space.id == new["id"]
    assert wait_until(lambda: getattr(page(window), "molecules", None) and len(page(window).molecules.cards) == 3, 5)
    assert [feature.store.article(new, s)["html"] for s in new["sources"]] == [feature.store.article(one, s)["html"] for s in one["sources"]]
    assert constellation_share.SUFFIX and feature.file_actions(path)[0][0] == "Open Constellation"
    # One that isn't one says so
    told = []
    monkeypatch.setattr(prompts, "tell", lambda _p, title, text, **_k: told.append(text))
    bad = tmp_path / "Bad.eclipse-constellation"
    bad.write_text("{}")
    feature.open_file(str(bad))
    assert wait_until(lambda: told, 5) and told[0].startswith("That isn't a Constellation") and len(feature.store.all()) == count + 1


def test_what_is_private_is_asked_about(window, lab, monkeypatch, tmp_path):
    from browser.page_index import SKIP_SETTING
    feature, one, said = lab
    asked, saved = [], tmp_path / "Mine.eclipse-constellation"
    monkeypatch.setitem(window.store.settings, SKIP_SETTING, ["site1.example"])
    monkeypatch.setattr(prompts, "choose", lambda _p, _t, text, buttons, then, **_k: asked.append((text, buttons, then)))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(saved).removesuffix(".eclipse-constellation"), ""))
    constellation_share.send(feature, one, save=True)
    assert asked[0][:2] == ("“Energy in the cell” has 1 source from your Excluded Sites. Put it in too?", ["Leave Out", "Put Everything In"]) and not saved.exists()
    for choice, many in ((0, 2), (1, 3)):
        saved.unlink(missing_ok=True)
        asked[0][2](choice)
        assert wait_until(saved.exists, 5)
        pause(0.1)
        assert len(constellation_share.read(saved)[0]["sources"]) == many


def test_its_pdfs_say_what_it_does(window, lab, monkeypatch, tmp_path):
    feature, one, said = lab
    to = Path(SHOTS) if SHOTS else tmp_path
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(to / "pdf_all"), ""))
    view = page(window).molecules
    view.cards[0].pairs.setChecked(True)
    view.cards[0].look()
    acid = next(c for c in view.cards if c.forms.groups and c is not view.cards[0])  # (another at a pH, and in 3D)
    acid.acid.setChecked(True)
    acid.ph.setValue(7.4)
    acid.look()
    acid.solid.setChecked(True)
    acid.show_solid()
    assert wait_until(lambda: acid.model.model.shape is not None, 10)
    if SHOTS:
        pause(0.3)
        window.grab().save(f"{SHOTS}/share_page.png")
    constellation_pdf.save(feature, one, constellation_pdf.parts(one))
    assert said[-1] == "Saved as pdf_all.pdf"
    got = pdf_source.read(to / "pdf_all.pdf")
    words = " ".join("\n".join(got["pages"]).split())
    for expected in ("Energy in the cell", "Reactions", "A step", "an enzyme", "Where it happens.", "Molecules", "g/mol", "Charge at pH 7.4", "textbook pKa", "Links:", "PubChem", "Star Map",
                     "both say", "References", "Writer0, A. (2020", "Quotations", TALK[0].rstrip(".")):
        assert expected in words, expected
    # Each by itself, just its size
    for name, what in (("pdf_molecule", view.cards[1].drawing), ("pdf_reaction", view.reactions[0].equation)):
        assert constellation_pdf.save_picture(what, to / f"{name}.pdf", "One")
        assert pdf_source.read(to / f"{name}.pdf")["count"] == 1
    assert not constellation_pdf.write(tmp_path / "nowhere" / "x.pdf", feature, one, ("map",))
    # Some of it left out, and what's kept is as it was
    before = json.dumps(one)
    assert constellation_pdf.write(tmp_path / "less.pdf", feature, one, constellation_pdf.parts(one), {one["sources"][1]["id"]})
    less = "\n".join(pdf_source.read(tmp_path / "less.pdf")["pages"])
    assert "Coral" not in less and "Writer0" in less and json.dumps(one) == before == json.dumps(json.loads((feature.store.folder / f"{one['id']}.json").read_text()))


def test_a_long_one_has_a_page_of_its_own_and_many_run_on(window, lab, tmp_path):
    from browser import chain
    feature, one, _said = lab
    to = Path(SHOTS) if SHOTS else tmp_path
    long = chain.peptide("ACDEFGHIKLMNPQRSTVWY" * 2)
    feature.store.add_molecule(one, "A long peptide", molecule.pack(long))
    code = feature.store.new("Code of mine", kind="code")
    feature.store.add_piece(code, {"text": "".join(f"def f{n}():\n\treturn {n}  # é ✓ and some words after it, as code of an ordinary width has, more or less\n" for n in range(120)), "title": "me/repo", "file": "f.py", "url": "https://github.com/me/repo", "lines": "1-240", "license": "MIT"})
    assert constellation_pdf.write(to / "pdf_long.pdf", feature, one, ("molecules",))
    assert constellation_pdf.write(to / "pdf_code.pdf", feature, code, constellation_pdf.parts(code))
    sizes = page_sizes(to / "pdf_long.pdf")
    assert sizes[0] == sizes[-1] and max(wide for wide, _tall in sizes) > 3 * sizes[0][0]
    got = pdf_source.read(to / "pdf_code.pdf")
    assert got["count"] > 2 and "def f119():" in "\n".join(got["pages"]) and "lines 1-240 · MIT" in " ".join(got["pages"][0].split())


def test_code_that_may_be_private(window, lab, monkeypatch, tmp_path):
    feature, _one, _said = lab
    asked, code = [], feature.store.new("Code of mine", kind="code")
    for title, more in (("~/Clients/Acme/x.py", {"file": "x.py"}), ("me/repo", {"url": "https://github.com/me/repo/blob/main/y.py", "private": True}), ("o/open", {"url": "https://github.com/o/open"})):
        feature.store.add_piece(code, {"text": f"from_{title[-4:]}", "title": title, **more})
    monkeypatch.setattr(prompts, "choose", lambda _p, _t, text, buttons, then, **_k: asked.append((text, then)))
    to = tmp_path / "c.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(to), ""))
    constellation_pdf.save(feature, code, ("code",))
    assert asked[0][0] == "“Code of mine” has 1 piece of code from repos that may be private, and 1 piece of code from your own files. Put them in too?" and not to.exists()
    for choice, many in ((0, 1), (1, 3)):
        asked[0][1](choice)
        words = "\n".join(pdf_source.read(to)["pages"])
        assert words.count("from_") == many and "Acme" not in words


def test_a_note_on_a_molecule_and_a_reaction(window, lab, monkeypatch):
    from browser import chem_page, reaction_page
    feature, one, _said = lab
    for module in (chem_page, reaction_page):
        monkeypatch.setattr(module, "ask_text", lambda parent, _title, _label, then, **_k: then("Kept") if parent is window else None)
    page(window).molecules.cards[0].note()
    page(window).molecules.reactions[0].note()
    assert one["molecules"][0]["note"] == one["reactions"][0]["note"] == "Kept"


def test_finding_a_molecule_from_either_page(window, lab):
    feature, one, _said = lab
    view = page(window)
    view.set_view("molecules")
    assert wait_until(lambda: view.molecules is not None and len(view.molecules.cards) == 3, 5)
    view.find_here()  # (⌘F: with only a few, the box isn't there till it's asked for)
    view.finder.setText("alanyl")
    assert [c.entry["title"] for c in view.molecules.cards if not c.isHidden()] == ["Alanylglycine"]
    view.finder.setText("coral")
    assert view.found.text().startswith("None of 4") and view.also.text() == "1 in Sources"
    view.also.click()  # (over there, still looking for it)
    assert wait_until(lambda: view.finder is not None and [c.source["title"][:5] for c in view.cards if not c.isHidden()] == ["Coral"], 3)
    if SHOTS:
        pause(0.3)
        view.grab().save(f"{SHOTS}/find_biochem.png")


def test_a_note_and_each_style_in_the_pdf(window, lab, tmp_path):
    feature, one, _said = lab
    feature.store.note(one, one["sources"][1], "Ask the lab about the winter counts.")
    for style in ("acs", "ama", "cse"):
        one["style"] = style
        to = Path(SHOTS or tmp_path) / f"pdf_{style}.pdf"
        assert constellation_pdf.write(str(to), feature, one, ("sources",))
        words = " ".join(" ".join(pdf_source.read(to)["pages"]).split())
        assert "Note: Ask the lab about the winter counts." in words and "Quotations and Notes" in words
        assert ("1. Writer0" in words) == (style != "cse")


def test_finding_code_kept_long_ago(window, lab):
    feature, _one, _said = lab
    code = feature.store.new("Code of mine", kind="code")
    for n in range(30):
        feature.store.add_piece(code, {"text": f"value_{n} = {n}", "title": f"o/repo{n}", "url": f"https://github.com/o/repo{n}"})
    feature.open(code)
    view = page(window)
    assert wait_until(lambda: view.code is not None and view.finder is not None, 5)
    first = next(p for p in code["pieces"] if p["title"] == "o/repo0")
    view.finder.setFocus()
    view.finder.setText("value_0")  # (its code, though it's too far back to be shown yet)
    seen = lambda: [c.piece for c in view.code.pieces if not c.isHidden()]  # noqa: E731
    assert wait_until(lambda: seen() == [first], 5), len(seen())
    assert view.finder.text() == "value_0" and view.found.text() == "1 of 30"
    if SHOTS:
        pause(0.3)
        view.grab().save(f"{SHOTS}/find_code.png")

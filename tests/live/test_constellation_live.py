"""Constellations: adding pages and quotations to one, its page, and what it copies."""
import os

import pytest
from PyQt6.QtCore import QUrl
from PyQt6.QtWidgets import QLabel, QMenu, QPushButton

from browser import citations, constellation_page, constellations
from live_helpers import open_page, pause, run_js, wait_until


def shot(widget, name):
    if folder := os.environ.get("NATIVE_SHOTS"):
        pause(0.4)
        widget.grab().save(f"{folder}/{name}.png")


@pytest.fixture
def feature(window, monkeypatch):
    feature = window.feature("constellations")
    feature.clipboard = []  # (the real one is never touched)
    monkeypatch.setattr(constellations, "put_on_clipboard", lambda text, markup: feature.clipboard.append((text, markup)))
    monkeypatch.setattr(feature, "look_up", lambda doi, done: pytest.fail("nothing's looked up unasked"))
    feature.said = []
    toast = window.toast
    monkeypatch.setattr(window, "toast", lambda text, *rest: (feature.said.append(text), toast(text, *rest)))
    yield feature
    if feature.dialog is not None:
        feature._show(QLabel())
        feature.dialog.close()
        feature.dialog = None
    for one in list(feature.store.all()):
        feature.delete(one)


def added(window, feature, address, one=None, quote=""):
    open_page(window, address)
    got = []
    feature.add_view(window.current_tab.view, one, lambda *all_: got.append(all_), quote)
    assert wait_until(lambda: got, 10)
    return got[0]


def shown(window, feature, one):
    feature.open(one)
    view = window.current_tab.view
    assert wait_until(lambda: view.isVisible() and len(view.cards) == len(one["sources"]), 5)
    pause(0.1)
    return view


def test_a_journals_page_a_plain_one_and_a_quotation(window, site, feature):
    one = feature.store.new("Biology paper", "mla", {"sources": 4, "journal": 2, "notes": "Five pages on open data."})
    _, journal, _ = added(window, feature, site + "/journal.html")
    assert journal["kind"] == "journal" and journal["date"] == [2007, 3, 21] and journal["doi"] == "10.1000/example.308"
    assert feature.said[-1] == "Added to “Biology paper”" and journal["offline"]
    words = run_js(window.current_tab.view, "document.querySelector('#first').innerText")
    _, same, quote = added(window, feature, site + "/journal.html", quote=words[:80])
    assert same is journal and quote["text"] == words[:80].strip()
    _, plain, _ = added(window, feature, site + "/index.html")
    assert "author" in citations.missing(plain) and "no author" in feature.said[-1]
    page = shown(window, feature, one)
    assert window.current_tab.title == "Biology paper" and "2 of 4 sources · 1 of 2 from journals" in page.progress.text()
    shot(window, "constellation_mla")
    page.copy_all.click()
    text, markup = feature.clipboard[-1]
    assert text.startswith("Works Cited\n") and "Piwowar, Heather A., and Roger S. Day. “Sharing" in text
    assert "vol. 2, no. 3, 21 Mar. 2007, pp. 90-94, https://doi.org/10.1000/example.308." in text and "text-indent: -0.5in" in markup
    card = next(c for c in page.cards if c.source is journal)
    card.quotes[0].set_where("91")
    assert wait_until(lambda: page.cards and card not in page.cards, 3)
    page.set_style("apa")
    assert wait_until(lambda: page.copy_all.text() == "Copy References", 3)
    card = next(c for c in page.cards if c.source is journal)
    card.quotes[0].copy()
    assert feature.clipboard[-1][0].endswith("(Piwowar & Day, 2007, p. 91)")
    card.copy_in_text()
    assert feature.clipboard[-1][0] == "(Piwowar & Day, 2007)"
    shot(window, "constellation_apa")
    # Half as wide (Split View): the buttons go on to another line, and nothing's cut off
    page.scroll.setFixedWidth(460)
    pause(0.2)
    assert page.scroll.horizontalScrollBar().maximum() == 0
    assert all(b.geometry().right() <= card.width() for b in card.findChildren(QPushButton) if b.parent() is card)
    if folder := os.environ.get("NATIVE_SHOTS"):
        page.scroll.grab().save(f"{folder}/constellation_narrow.png")
    page.scroll.setMinimumWidth(0), page.scroll.setMaximumWidth(16777215)
    # There isn't an author: said once, and not asked again
    lacking = next(c for c in page.cards if c.source is plain)
    lacking.lacks["author"][1].click()
    assert "author" not in citations.missing(plain)
    # The text that was kept, without the page
    feature.open_kept(one, journal)
    assert wait_until(lambda: window.current_tab.url.startswith("source:") and window.current_tab.view.isVisible(), 5)
    assert wait_until(lambda: "eighty five clinical trial" in (run_js(window.current_tab.view.view, "document.body.innerText") or ""), 5)
    window.close_tab()
    # Opened again: the tab it's in already
    page = shown(window, feature, one)
    tabs = [t for t in window.store.all_tabs() if t.url == "constellation:" + one["id"]]
    feature.open(one)
    assert len(tabs) == 1 and window.current_tab is tabs[0]
    feature.delete(one)
    assert not any(t.url.startswith("constellation:") for t in window.store.all_tabs())


def test_its_the_spaces_light_or_dark_not_the_macs(window, feature):
    one = feature.store.new("History essay", "apa", {"sources": 5})
    feature.store.add(one, {"kind": "entry", "title": "Oil Painting and Its Long History", "container": "Wikipedia", "date": [2020],
                            "check_day": True, "authors": [{"family": "WATSON", "given": "J."}]})
    page, space = shown(window, feature, one), window.store.active_space
    was = dict(space.theme)
    try:
        for mode in ("light", "dark"):
            space.theme = {**was, "mode": mode}
            window.apply_theme()
            pause(0.4)
            assert window.theme.dark == (mode == "dark")
            seen = page.grab().toImage().pixelColor(8, page.height() - 8)
            assert (seen.lightnessF() < 0.5) == (mode == "dark"), seen.name()
            shot(page, f"constellation_{mode}")
    finally:
        space.theme = was
        window.apply_theme()


def test_filling_in_what_was_missing(window, site, feature, monkeypatch):
    one = feature.store.new("Paper", "apa")
    _, source, _ = added(window, feature, site + "/index.html")
    page = shown(window, feature, one)
    page.cards[0].lacks["author"][0].click()
    form = feature.dialog
    form.authors.setPlainText("Doe, Jane\nExample University")
    form.boxes["date"].setText("03/04/2020")
    assert "Doe, J., &amp; Example University" in form.preview.text()
    form.save()
    assert form.isVisible() and "Type the date" in form.wrong.text()
    form.boxes["date"].setText("March 4, 2020")
    shot(form, "source_form")
    form.save()
    assert source["authors"] == [{"family": "Doe", "given": "Jane"}, {"literal": "Example University"}] and source["date"] == [2020, 3, 4]
    # By hand, filled in from a DOI only when asked, and only kept once saved
    asked = []
    monkeypatch.setattr(feature, "look_up", lambda doi, done: (asked.append(doi), done(
        {**constellations.clean({"kind": "book", "title": "Wolf Hall", "publisher": "Picador", "date": [2010], "doi": doi,
                                 "authors": [{"family": "Mantel", "given": "Hilary"}]})}, "")))
    page.add_by_hand()
    form = feature.dialog
    form.doi.setText("https://doi.org/10.1000/xyz")
    assert not asked
    form.look.click()
    assert asked == ["10.1000/xyz"] and form.title.text() == "Wolf Hall" and len(one["sources"]) == 1
    form.save()
    assert len(one["sources"]) == 2 and wait_until(lambda: len(page.cards) == 2, 3)


def test_the_first_one_is_made_as_you_add(window, site, feature):
    open_page(window, site + "/journal.html")
    feature.add_tab()
    assert wait_until(lambda: feature.dialog is not None and feature.dialog.isVisible(), 5)
    form = feature.dialog
    form.save()
    assert form.isVisible() and "name" in form.wrong.text()
    form.name.setText("History essay")
    form.counts["sources"].setValue(5)
    shot(form, "new_constellation")
    form.save()
    one = feature.store.current()
    assert one["name"] == "History essay" and len(one["sources"]) == 1 and one["assignment"]["sources"] == 5


def test_excluded_and_private_pages_never_go_in(window, site, feature, monkeypatch):
    one = feature.store.new("Paper")
    open_page(window, site + "/journal.html")
    view = window.current_tab.view
    menu = QMenu()
    assert [a.text() for a in feature.selection_menu(menu, view, "words")] == ["Quote in “Paper”"]
    from browser import page_index
    monkeypatch.setitem(window.store.settings, page_index.SKIP_SETTING, ["127.0.0.1"])
    assert "Excluded Sites" in feature.refusal(view.url().toString(), view.page())
    feature.add_tab(), feature.add_view(view, quote="words")
    assert feature.selection_menu(menu, view, "words") == []
    pause(0.5)
    assert not one["sources"]

    class Private:
        profile = lambda self: self
        isOffTheRecord = lambda self: True
    assert "private" in feature.refusal("https://a.example/", Private())


def test_clearing_history_leaves_them_and_one_that_isnt_here_says_so(window, feature):
    one = feature.store.new("Paper")
    window.emit("history_cleared")
    assert feature.store.get(one["id"]) is one
    window.open_url("constellation:nothere")
    assert any("isn't on this computer" in label.text() for label in window.current_tab.view.findChildren(QLabel))
    window.close_tab()
    window.open_url("source:nothere.either")
    assert wait_until(lambda: "no longer kept" in (run_js(window.current_tab.view.view, "document.body.innerText") or ""), 5)
    window.close_tab()


def test_a_pdf_its_details_and_a_quotation_with_its_page(window, site, feature, monkeypatch):
    from pathlib import Path
    pdf, got = Path(__file__).parent / "site" / "article.pdf", []
    monkeypatch.setattr(window.download_history, "entries", [{"path": str(pdf), "url": site + "/article.pdf"}])
    one = feature.store.new("Biology paper", "mla")
    assert [label for label, _ in feature.file_actions(str(pdf))] == ["Add to “Biology paper”"] and feature.file_actions("x.png") == []
    feature.add_pdf(str(pdf), one, lambda *a: got.append(a))
    assert wait_until(lambda: got, 10)
    source = got[0][1]
    assert source["leaves"] == 3 and source["offline"] and source["url"].endswith("/article.pdf") and "DOI can fill in" in feature.said[-1]
    # Looked up only when you say so, and looked over before it's kept
    looked = {"kind": "journal", "title": "Sharing Data and the Pace of Research", "authors": [{"family": "Doe", "given": "Jane"}], "container": "Made-Up Studies",
              "volume": "2", "issue": "3", "pages": "90-92", "date": [2007], "doi": source["doi"]}
    monkeypatch.setattr(feature, "look_up", lambda doi, done: done(constellations.clean(looked), ""))
    page = shown(window, feature, one)
    shot(window, "constellation_pdf")
    next(b for b in page.findChildren(QPushButton) if b.text() == "Look It Up").click()
    assert "Look it over" in feature.dialog.wrong.text() and not source["title"]
    feature.dialog.fill(constellations.clean({**looked, "title": "Something quite different altogether"}))
    assert "another work's" in feature.dialog.wrong.text()
    feature.dialog.fill(constellations.clean(looked))
    feature.dialog.save()
    assert source["title"] == looked["title"]
    # A quotation, from the text that was kept: the page that's printed on it
    feature.open_kept(one, source)
    kept = window.current_tab.view
    assert wait_until(lambda: "Laboratories" in str(run_js(kept.view, "document.body.innerText") or ""), 10)
    kept.quote.click()
    assert feature.said[-1] == "Select the words first" and not one["quotes"]
    feature.quote_kept(one, source, "cited more often than those that shared late")
    assert one["quotes"][0]["where"] == "" and one["quotes"][0]["leaf"] == 2 and feature.said[-1].endswith("p. 91")
    shot(window, "constellation_pdf_kept")
    page = shown(window, feature, one)
    assert "91" in page.cards[0].quotes[0].said.text()
    opened = []
    monkeypatch.setattr(constellations.QDesktopServices, "openUrl", lambda url: opened.append(url.toLocalFile()))
    page.cards[0].quotes[0].findChild(QPushButton, "ShowQuote").click()  # (the PDF, at the page it's on)
    assert window.current_tab.url == f"{QUrl.fromLocalFile(str(pdf)).toString()}#page=2" and not opened
    monkeypatch.setitem(window.store.settings, "pdfs_in_tabs", False)
    feature.open_source(source)
    assert opened == [str(pdf)]
    # The same one again adds nothing, and one that isn't a PDF says so
    feature.add_pdf(str(pdf), one, lambda *a: got.append(a))
    assert wait_until(lambda: len(got) == 2, 10) and len(one["sources"]) == 1 and one["sources"][0]["title"] == looked["title"]
    feature.add_pdf(str(Path(__file__)), one)
    assert wait_until(lambda: "isn't a PDF" in feature.said[-1], 10)


def three(feature, style="mla", kind="paper"):
    one = feature.store.new("Reefs", style, kind=kind)
    some = [feature.store.add(one, {"kind": "journal", "title": title, "url": f"https://s{n}.example/", "date": [2020], "volume": "3", "pages": "1-9",
                                    "authors": [{"family": who, "given": "Ada"}], "container": "Journal of Reefs"})[0]
            for n, (title, who) in enumerate([("Coral and warm water", "Reyes"), ("Open data", "Okafor"), ("Fish counts", "Lind")])]
    return one, some


def test_finding_something_in_one(window, feature):
    one, (coral, data, _fish) = three(feature)
    feature.store.quote(one, data, "Shared papers are cited more")
    view = shown(window, feature, one)
    window.open_find()  # (⌘F)
    assert not window.content.find_bar.isVisible()
    view.finder.setText("cited")
    seen = lambda: [c.source["title"] for c in view.cards if not c.isHidden()]  # noqa: E731
    assert seen() == ["Open data"] and view.found.text() == "1 of 3"
    shot(view, "find_sources")
    feature.store.note(one, coral, "Often cited by the others")  # (the page is made again: still looking for it, and it's found)
    assert wait_until(lambda: len(seen()) == 2 and view.finder.text() == "cited", 3)
    view.show_source(_fish["id"])  # (from the star map: shown whatever was looked for)
    assert wait_until(lambda: len(seen()) == 3, 3) and view.finder.text() == ""


def test_a_note_and_a_number_from_its_card(window, feature, monkeypatch):
    one, (coral, data, fish) = three(feature, "ama")
    feature.store.quote(one, fish, "Fewer in winter", "7")
    view = shown(window, feature, one)
    assert [c.source for c in view.cards] == [coral, data, fish]
    asked = []
    monkeypatch.setattr(constellation_page, "ask_text", lambda _w, title, _says, then, text="", **_more: asked.append((title, text, then)))
    next(c for c in view.cards if c.source is fish).ask_number()
    assert asked[0][:2] == ("Number", "3")
    asked[0][2]("1")
    assert wait_until(lambda: [c.source for c in view.cards] == [fish, coral, data], 3)
    view.cards[0].set_number("9")
    assert feature.said[-1] == "Its number has to be from 1 to 3"
    view.cards[0].edit_note()
    feature.dialog.note.setPlainText("Counts <b>only</b> in summer")
    feature.dialog.save()
    assert fish["note"] == "Counts <b>only</b> in summer"
    assert wait_until(lambda: any(l.text() == f"Note: {fish['note']}" for l in view.cards[0].findChildren(QLabel)), 3)
    shot(view, "ama_note")
    for style in ("acs", "cse"):
        view.set_style(style)
        assert wait_until(lambda s=style: view.cite.text().startswith(citations.STYLES[s]) and len(view.cards) == 3, 3)
        assert any("so it's left out" in l.text() for l in view.cards[0].findChildren(QLabel))
        shot(view, f"style_{style}")
        view.copy_list()
    acs, cse = feature.clipboard[-2:]
    assert "\n1. Lind, A. Fish counts." in acs[0] and "<b>2020</b>" in acs[1] and "Lind A. 2020. Fish counts." in cse[0]


def _pick(window, fill, words):
    """What's in the menu that `fill` makes, having chosen the one that says `words`."""
    menu = window._menu()
    fill(menu)
    there = {a.text(): a for a in menu.actions() if a.text()}
    if words:
        next(a for text, a in there.items() if text.startswith(words)).trigger()
    return list(there)


def test_what_a_source_and_the_page_have_in_their_menus(window, site, feature, monkeypatch):
    one = feature.store.new("Biology paper", "mla", {"due": "2099-01-15"})
    _, journal, _ = added(window, feature, site + "/journal.html")
    added(window, feature, site + "/index.html")
    page = shown(window, feature, one)
    assert page.due.text().startswith("Due ") and page.due.isVisible()
    card = lambda: next(c for c in page.cards if c.source is journal)  # noqa: E731
    assert _pick(window, card().fill_more, "")[1:] == ["Edit Details…", "Type a Quotation…", "Add a Note…", "Open Kept Text", "Remove"]
    _pick(window, card().fill_more, "Add a Note")
    feature.dialog.close()
    opened = []
    monkeypatch.setattr(feature, "open_kept", lambda *which: opened.append(which))
    _pick(window, card().fill_more, "Open Kept")
    assert opened == [(one, journal)]
    assert len(_pick(window, page.fill_styles, "AMA")) == 5 and one["style"] == "ama"
    assert wait_until(lambda: page.cite.text().startswith("AMA") and "Change Its Number…" in _pick(window, card().fill_more, ""), 3)
    _pick(window, card().fill_more, "Remove")
    assert wait_until(lambda: len(page.cards) == 1, 3) and journal not in one["sources"]
    assert _pick(window, page.fill_more, "Name and Assignment") == ["Name and Assignment…", "Count Down in a Moon", "Don't Remind Me It's Due", "Make It a Presentation", "Flashcards", "Finished", "Delete"]
    form = feature.dialog
    assert form.due.text() == "Jan 15, 2099"
    form.due.setText("whenever")
    form.save()
    assert "Type the day" in form.wrong.text() and form.isVisible()
    form.due.setText("")
    form.save()
    assert one["assignment"]["due"] == "" and wait_until(lambda: not page.due.isVisible(), 3)


def test_pages_open_in_it_are_offered_as_sources(window, site, feature):
    one = feature.store.new("Biology paper")
    feature.open(one)
    page = window.current_tab.view
    assert page.open_here.isHidden() and page.copy_all.isHidden()
    for name in ("journal", "index"):
        open_page(window, f"{site}/{name}.html")
    feature.open(one)
    page = window.current_tab.view
    assert wait_until(lambda: page.open_says.text() == "2 pages open in here aren't sources yet", 3) and page.open_here.isVisible()
    menu = _pick(window, page.fill_open, "Add All 2")
    assert len(menu) == 3
    assert wait_until(lambda: len(one["sources"]) == 2 and page.open_here.isHidden(), 8)
    assert feature.said[-1] == "Added 2 pages to “Biology paper”"
    feature.store.remove_source(one, one["sources"][0])  # (taken out: not offered at once again)
    assert wait_until(lambda: len(page.cards) == 1, 3) and page.open_here.isHidden()
    feature.passed.clear()
    page.look_at_open()
    assert "is open in here" in page.open_says.text() and page.open_here.isVisible()
    page.not_open()
    assert page.open_here.isHidden() and len(one["sources"]) == 1


def test_a_narrow_windows_name_has_the_width_to_itself(window, feature):
    from PyQt6.QtWidgets import QBoxLayout
    one = feature.store.new("A paper with quite a long name about plants", "mla", {"sources": 4})
    size = window.size()
    feature.open(one)
    page = window.current_tab.view
    assert wait_until(lambda: page.top is not None, 5)
    try:
        window.resize(1200, 760)
        pause(0.2)
        assert page.top.direction() == QBoxLayout.Direction.LeftToRight and page.share.y() < page.sign.geometry().bottom()
        page.resize(330, 560)
        pause(0.1)
        assert page.top.direction() == QBoxLayout.Direction.TopToBottom and page.share.y() > page.sign.geometry().bottom()
        page.resize(900, 560)
        pause(0.1)
        assert page.top.direction() == QBoxLayout.Direction.LeftToRight
    finally:
        window.resize(size)

"""A Constellation from nothing, as someone new to it goes about it: the form, the steps, the one box, and the sidebar's button."""
from PyQt6.QtWidgets import QMenu, QPushButton

from browser import constellation_page as cp
from browser.source_details import clean
from live_helpers import open_page, pause, run_js, wait_until
from test_constellation_live import feature, three  # noqa: F401


def part(window):
    return window.sidebar.constellations


def test_the_form_reads_the_assignment(window, feature):  # noqa: F811
    feature.new()
    form = feature.dialog
    assert form.choices["paper"].isChecked() and form.name.isVisible() and form.notes.isVisible()
    assert not any(w.isVisible() for w in (form.cite, form.due, form.access, form.folder, *form.counts.values()))
    form.notes.setPlainText("At least 8 sources, 3 of them from peer-reviewed journals. APA. Due January 15, 2099.")
    assert "APA citations · 8 sources · 3 from journals · due Jan 15, 2099" in form.found_says.text()
    form.options.click()
    assert form.cite.isVisible() and form.counts["sources"].value() == 8 and form.cite.currentData() == "apa" and not form.options.isVisible()
    form.counts["sources"].setValue(5)  # (yours: what's pasted after doesn't change it, and the rest follows)
    form.notes.setPlainText("Use MLA, with 9 sources.")
    assert form.counts["sources"].value() == 5 and form.cite.currentData() == "mla" and form.counts["journal"].value() == 0 and not form.due.text()
    form.choices["code"].click()
    assert form.kind.currentData() == "code" and form.folder.isVisible() and not form.cite.isVisible() and not form.choices["paper"].isChecked()
    form.choices["code"].click()  # (one's always chosen)
    assert form.choices["code"].isChecked()
    form.choices["paper"].click()
    form.name.setText("Reefs")
    form.save()
    one = feature.store.current()
    assert one["name"] == "Reefs" and one["assignment"]["sources"] == 5 and one["style"] == "mla"
    # Changing it later: all of it's there, and what's set isn't written over by its own assignment
    feature.edit(one)
    form = feature.dialog
    assert form.cite.isVisible() and form.counts["sources"].value() == 5 and not form.choices
    form.close()


def test_a_page_is_added_and_quoted_from_the_sidebar(window, site, feature):  # noqa: F811
    one = feature.store.new("Biology paper")
    feature.enter(one["id"])
    page = window.current_tab.view
    ticked = lambda: [done for _title, done in page.guide.steps]  # noqa: E731
    assert ticked() == [False] * 4 and part(window).offer is None
    tab = open_page(window, site + "/journal.html")
    assert wait_until(lambda: part(window).offer is not None and part(window).offer.accessibleName() == "Add This Page", 3)
    part(window).offer.action()
    assert wait_until(lambda: len(one["sources"]) == 1 and part(window).offer.accessibleName() == "Added", 5)
    run_js(tab.view, "getSelection().selectAllChildren(document.querySelector('p')); 1")
    assert wait_until(lambda: part(window).offer.accessibleName() == "Quote Selected Words", 5)
    part(window).offer.action()
    assert wait_until(lambda: len(one["quotes"]) == 1, 5) and one["quotes"][0]["text"].startswith("Sharing research data")
    run_js(tab.view, "getSelection().removeAllRanges(); 1")
    assert wait_until(lambda: part(window).offer.accessibleName() == "Added", 5)
    part(window).offer.action()  # (there: its page)
    assert window.current_tab is window.store.active_space.front and wait_until(lambda: ticked() == [True, True, True, False], 3)
    assert wait_until(lambda: part(window).offer is None, 3)
    page.copy_list()  # (all the way through: it isn't shown again, till it's asked for)
    assert wait_until(lambda: page.guide is None, 3)
    menu = QMenu()
    page.fill_more(menu)
    next(a for a in menu.actions() if a.text() == "How It Works").trigger()
    assert wait_until(lambda: page.guide is not None, 3)
    feature.leave()  # (nothing's offered outside of one)
    assert feature.offer() == {} and wait_until(lambda: part(window).offer is None, 3)


def test_one_box_takes_a_doi_a_link_or_a_topic(window, site, feature, monkeypatch):  # noqa: F811
    one = feature.store.new("Biology paper")
    feature.enter(one["id"])
    page = window.current_tab.view
    asked = []
    monkeypatch.setattr(feature, "look_up", lambda doi, done: (asked.append(doi), done(
        clean({"kind": "journal", "title": "Fish counts", "doi": doi}) if doi.endswith("1") else None, "" if doi.endswith("1") else "doi.org doesn't know that DOI")))
    page.add_box.setText("a topic")
    assert page.add_button.text() == "Search"
    page.add_box.setText("https://doi.org/10.1000/1")
    assert page.add_button.text() == "Add" and "doi.org" in page.add_says.text() and not asked  # (sent when you press it)
    page.add_button.click()
    assert asked == ["10.1000/1"] and [s["title"] for s in one["sources"]] == ["Fish counts"]
    assert wait_until(lambda: page.add_box.text() == "" and len(page.cards) == 1, 3)
    page.add_box.setText("10.1000/2")
    page.add_button.click()
    assert wait_until(lambda: page.add_says.text() == "doi.org doesn't know that DOI" and page.add_box.text() == "10.1000/2", 3)
    page.add_box.setText(site + "/journal.html")  # (opened behind this one, read, and added)
    page.add_button.click()
    assert wait_until(lambda: len(one["sources"]) == 2, 10) and window.current_tab is window.store.active_space.front
    assert one["sources"][1]["title"].startswith("Sharing Detailed") and one["sources"][1]["authors"]
    assert wait_until(lambda: page.add_box.text() == "" and page.add_button.text() == "Add", 3)
    went = []
    monkeypatch.setattr(window, "open_url", lambda url, background=False: went.append(url))
    page.add_box.setText("coral & fish")
    page.add_button.click()
    assert len(went) == 1 and "coral" in went[0] and len(one["sources"]) == 2


def test_a_card_has_few_buttons_and_one_line_for_what_is_missing(window, feature):  # noqa: F811
    one, _some = three(feature)
    source = feature.store.add(one, {"kind": "web", "title": "How reefs recover", "url": "https://noaa.example/reefs"})[0]
    feature.enter(one["id"])
    page = window.current_tab.view
    card = next(c for c in page.cards if c.source is source)
    said = [b.text() for b in card.findChildren(QPushButton)]
    assert said.count("Fill In…") == 1 and said.count("It Has None") == 1 and len(card.lacks) == 3 and len(said) == 5
    card.lacks["author"][1].click()
    assert wait_until(lambda: not next(c for c in page.cards if c.source["id"] == source["id"]).lacks, 3)
    # Its form shows what this kind has, and the rest when asked
    form = cp.SourceForm(feature, one, source)
    feature._show(form)
    assert form.boxes["url"].isVisible() and not form.boxes["publisher"].isVisible() and not form.doi.isVisible()
    form.details.click()
    assert form.boxes["publisher"].isVisible() and form.doi.isVisible() and not form.details.isVisible() and not form.boxes["volume"].isVisible()
    form.close()


def test_long_names_and_a_small_window(window, feature):  # noqa: F811
    """A name with no space to break at goes onto more lines, and nothing's off the side."""
    from browser.prompt_fit import BREAK
    window.resize(620, 700)
    long = "Results_from_the_second_experiment_without_any_spaces_at_all_v2_final"
    one = feature.store.new(f"Lab {long}")
    feature.store.add(one, {"kind": "web", "title": "أثر الضوء على النبات", "url": f"https://example.com/{long}"}, None)
    feature.store.add_cards(one, [{"front": long, "back": f"{long} {long}"}])
    for view in ("cards", "list", "draft", "map", "ask"):
        one["view"] = view
        feature.open(one)
        page = window.current_tab.view
        page.refresh()
        pause(0.2)
        assert page.scroll.horizontalScrollBar().maximum() == 0, view
        assert all(b.geometry().right() <= b.parentWidget().width() for b in page.views.values() if b.isVisible()), view
        if view == "list":
            assert BREAK not in page.cards[0].entry.text() and 'dir="ltr"' in page.cards[0].entry.text()

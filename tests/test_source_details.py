# What a page says about itself, made into a source (browser/source_details.py).

import json
import time

import pytest

from browser import source_details as d


def ld(**thing):
    return [json.dumps({"@context": "https://schema.org", **thing})]


def test_a_journals_own_tags():
    raw = {"tags": {"citation_title": ["Sharing Detailed Research Data"], "citation_author": ["Heather A. Piwowar", "Day, Roger S."],
                    "citation_journal_title": ["PLOS ONE"], "citation_volume": ["2"], "citation_issue": ["3"],
                    "citation_firstpage": ["90"], "citation_lastpage": ["94"], "citation_publication_date": ["2007/03/21"],
                    "citation_doi": ["doi:10.1371/journal.pone.0000308"], "og:site_name": ["Journals"]},
           "canonical": "https://journals.example/article?id=1", "title": "x"}
    source = d.details(raw, "https://journals.example/article?id=1&utm=2#s3")
    assert source["kind"] == "journal" and source["container"] == "PLOS ONE" and source["pages"] == "90-94"
    assert source["authors"] == [{"family": "Piwowar", "given": "Heather A."}, {"family": "Day", "given": "Roger S."}]
    assert source["date"] == [2007, 3, 21] and source["doi"] == "10.1371/journal.pone.0000308"
    assert source["url"] == "https://journals.example/article?id=1"


def test_a_news_article():
    data = ld(**{"@graph": [{"@type": "WebPage", "name": "no"}, {
        "@type": ["NewsArticle"], "headline": "A Headline", "datePublished": "2020-01-08T23:30:00-05:00",
        "dateModified": "2024-01-01", "author": [{"@type": "Person", "name": "Mike Stobbe"}, {"@type": "Person", "name": "Ana de la Cruz"}],
        "publisher": {"@type": "Organization", "name": "The Daily Example"}}]})
    source = d.details({"data": data}, "https://daily.example/a")
    assert (source["kind"], source["title"], source["container"], source["date"]) == \
        ("news", "A Headline", "The Daily Example", [2020, 1, 8])
    assert source["authors"] == [{"family": "Stobbe", "given": "Mike"}, {"family": "de la Cruz", "given": "Ana"}]
    assert d.details({"data": data}, "https://edition.cnn.com/a")["kind"] == "web"  # (as APA has it)


def test_wikipedia_is_cited_as_the_version_you_read():
    data = ld(**{"@type": "Article", "name": "Eclipse", "headline": "an event", "datePublished": "2001-11-05T12:00:00Z",
                 "dateModified": "2026-12-08T00:00:00Z", "author": {"@type": "Organization", "name": "Contributors to Wikimedia projects"},
                 "publisher": {"@type": "Organization", "name": "Wikimedia Foundation, Inc."}})
    raw = {"data": data, "heading": "Eclipse", "title": "Eclipse - Wikipedia", "canonical": "https://en.wikipedia.org/wiki/Eclipse",
           "version": "https://en.wikipedia.org/w/index.php?title=Eclipse&oldid=5"}
    source = d.details(raw, "https://en.wikipedia.org/wiki/Eclipse")
    assert (source["kind"], source["title"], source["container"], source["authors"], source["date"]) == \
        ("entry", "Eclipse", "Wikipedia", [], [2026, 12, 8]) and source["url"].endswith("oldid=5")


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="Windows can't be told another time zone")
def test_an_evening_in_america_isnt_the_next_day(monkeypatch):
    monkeypatch.setenv("TZ", "America/Chicago")
    time.tzset()
    try:
        assert d.date("2014-12-29T01:30:00Z") == [2014, 12, 28] and d.date("2014-12-29T01:30:00.123+00:00") == [2014, 12, 28]
        assert d.day_unsure("2014-12-29T01:30:00Z") and not d.day_unsure("2014-12-29T18:00:00Z")
        assert not d.day_unsure("2014-12-29T00:00:00Z") and not d.day_unsure("2014-12-29") and not d.day_unsure(None)
        source = d.details({"tags": {"article:published_time": ["2014-12-29T01:30:00Z"]}}, "https://a.example/")
        assert source["check_day"] and source["date"] == [2014, 12, 28]
        assert d.date("2014-12-29T00:00:00Z") == [2014, 12, 29] == d.date("2014-12-29T01:30:00-05:00")
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_page_that_says_little():
    source = d.details({"title": "How It Works | The Site", "tags": {"og:site_name": ["The Site"]}}, "https://a.example/x", "Tab")
    assert (source["kind"], source["title"], source["container"]) == ("web", "How It Works", "The Site")
    assert source["authors"] == [] and source["date"] == [] and source["url"] == "https://a.example/x"
    assert d.details(None, "https://a.example/x.pdf", "x.pdf")["title"] == "x.pdf"
    # The day it was changed isn't the day it came out
    assert d.details({"data": ld(**{"@type": "Article", "dateModified": "2024-01-01"})}, "https://a.example/")["date"] == []


@pytest.mark.parametrize("name, who", [
    ("By Jane Doe", {"family": "Doe", "given": "Jane"}), ("Ludwig van Beethoven", {"family": "van Beethoven", "given": "Ludwig"}),
    ("King, Martin Luther, Jr.", {"family": "King", "given": "Martin Luther", "suffix": "Jr."}),
    ("Martin Luther King Jr.", {"family": "King", "given": "Martin Luther", "suffix": "Jr."}),
    ("World Health Organization", {"literal": "World Health Organization"}), ("Plato", {"literal": "Plato"}),
    ("https://www.facebook.com/writer", None), ("@writer", None), ("admin", None), ("", None), ("12345", None)])
def test_names(name, who):
    assert d.person(name) == who


def test_a_line_of_names():
    doe, smith = {"family": "Doe", "given": "Jane"}, {"family": "Smith", "given": "John"}
    for text in ("Jane Doe and John Smith", "Doe, Jane; Smith, John", "Jane Doe, John Smith", "By Jane Doe & John Smith"):
        assert d.people(text) == [doe, smith], text
    assert d.people("Doe, Jane") == [doe]
    assert d.people("Centers for Disease Control and Prevention") == [{"literal": "Centers for Disease Control and Prevention"}]


@pytest.mark.parametrize("text, when", [
    ("2007/03/21", [2007, 3, 21]), ("2007-03", [2007, 3]), ("2007", [2007]), ("2008 Apr 29", [2008, 4, 29]), ("2008 Apr", [2008, 4]), ("20070321", [2007, 3, 21]),
    ("21 March 2007", [2007, 3, 21]), ("March 21, 2007", [2007, 3, 21]), ("Mar. 2007", [2007, 3]), ("Sept. 5, 2021", [2021, 9, 5]),
    ("2020-01-08T00:00:00Z", [2020, 1, 8]), ("25/12/2020", [2020, 12, 25]), ("03/04/2020", [2020]), ("Spring 2010", [2010]),
    ("2007-13-40", [2007]), ("2021-02-31", [2021, 2]), ("yesterday", []), ("", []), (None, []), ({"a": 1}, [])])
def test_dates(text, when):
    assert d.date(text) == when


def test_what_doi_org_answers():
    source = d.from_csl({"type": "journal-article", "title": "On <i>E. coli</i>", "container-title": "PLoS ONE", "volume": "2",
                         "issue": "3", "page": "e308", "DOI": "10.1371/journal.pone.0000308", "publisher": "P",
                         "issued": {"date-parts": [[2007, 3, 21]]}, "author": [{"family": "Piwowar", "given": "Heather A."},
                                                                             {"name": "A Group"}]})
    assert source["title"] == "On E. coli" and source["date"] == [2007, 3, 21] and source["pages"] == "e308"
    assert source["authors"] == [{"family": "Piwowar", "given": "Heather A."}, {"literal": "A Group"}]
    for junk in (None, [], {"issued": {"date-parts": [["x"]]}, "author": "no", "title": []}):
        d.from_csl(junk)


def test_junk_from_a_page_does_no_harm():
    raw = {"tags": {"citation_author": [{"a": 1}, None, "A" * 5000], "og:title": ["x\n\u202e" * 900], "citation_title": 5},
           "data": ["{", "[" * 3000, json.dumps({"@type": {"a": 1}}), json.dumps({"@type": "Article", "author": {"name": []}, "headline": {}})],
           "canonical": "javascript:alert(1)"}
    raw["tags"]["citation_title"] = []
    source = d.details(raw, "https://a.example/x")
    assert source["url"] == "https://a.example/x" and len(source["title"]) <= 500 and "\n" not in source["title"]
    assert d.clean({"url": "javascript:alert(1)", "kind": "nope", "date": [2020, "x"], "authors": "no"}) == d.clean({})

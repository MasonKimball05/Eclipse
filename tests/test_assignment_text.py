"""What an assignment asks for, from its own words."""
import datetime

from browser import assignment_text as a

TODAY = datetime.date(2026, 12, 26)
read = lambda text: a.read(text, TODAY)  # noqa: E731


def test_what_it_says_is_found():
    assert read("Write a 6-8 page research paper on coral reefs using at least eight (8) credible sources, 3 of which must be from peer-reviewed "
                "journals. Use APA format. Due Friday, January 15th by 11:59 PM.") == {"style": "apa", "sources": 8, "journal": 3, "due": "2027-01-15"}
    assert read("You need 5-7 sources, including two books. MLA 9. Deadline: 2/3/2027. Include access dates for websites.") == {
        "style": "mla", "sources": 5, "book": 2, "due": "2027-02-03", "access": True}
    assert read("Minimum of ten scholarly references in ACS style.") == {"style": "acs", "sources": 10}
    assert read("At least 4 journal articles. The paper is due on 12 March 2027.") == {"journal": 4, "due": "2027-03-12"}


def test_what_it_does_not_say_is_left():
    assert read("") == {} == read("Write about reefs in 5 pages, double spaced, 12 point font. Read page 40 of the book.")
    assert read("Use MLA or APA.") == {}  # (either: it's yours to choose)
    assert read("Chicago style, 6 sources") == {"other": "Chicago", "sources": 6} and read("A history of Chicago") == {}
    assert read("The draft was due October 3, 2020.") == {}  # (gone by)
    assert read("Sit in the APAC region; the mla file") == {}


def test_how_it_is_said():
    found = read("8 sources, 1 book, 3 from journals, APA, due Jan 15")
    assert a.said(found, TODAY).startswith("APA citations · 8 sources") and "due Jan 15" in a.said(found, TODAY)
    assert a.said({}) == ""

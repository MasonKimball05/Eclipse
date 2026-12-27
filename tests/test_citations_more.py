"""Chapters, names that nearly match, the order of a list, and several cited together."""
import re

import pytest

from browser import citations as c
from browser import draft_text
from browser.source_details import clean, details, from_csl, person
from tests.test_citations import marked, src

CHAPTER = {**from_csl({"type": "book-chapter", "title": "Sleep &amp; memory", "container-title": ["The Big Book"], "page": "145-167", "publisher": "Springer",
                       "DOI": "10.1007/1", "edition-number": "2", "issued": {"date-parts": [[2019, 3]]}, "author": [{"family": "Lee", "given": "Ann B"}],
                       "editor": [{"family": "Doe", "given": "Jane"}, {"family": "Roe", "given": "Carl"}]}), "id": "ch"}


@pytest.mark.parametrize("style, says", [
    ("mla", "Lee, Ann B. “Sleep & memory.” *The Big Book*, edited by Jane Doe and Carl Roe, 2nd ed., Springer, Mar. 2019, pp. 145-67, https://doi.org/10.1007/1."),
    ("apa", "Lee, A. B. (2019). Sleep & memory. In J. Doe & C. Roe (Eds.), *The Big Book* (2nd ed., pp. 145–167). Springer. https://doi.org/10.1007/1"),
    ("acs", "1. Lee, A. B. Sleep & memory. In *The Big Book*, 2nd ed.; Doe, J., Roe, C., Eds.; Springer, 2019; pp 145-167. DOI: 10.1007/1"),
    ("ama", "1. Lee AB. Sleep & memory. In: Doe J, Roe C, eds. *The Big Book*. 2nd ed. Springer; 2019:145-167. doi:10.1007/1"),
    ("cse", "Lee AB. 2019. Sleep & memory. In: Doe J, Roe C, editors. The Big Book. 2nd ed. Springer. p. 145–167. https://doi.org/10.1007/1")])
def test_a_chapter_by_its_doi(style, says):
    assert CHAPTER["kind"] == "chapter" and marked(c.entry(CHAPTER, style)) == says
    assert c.missing(CHAPTER) == [] and clean(CHAPTER)["editors"] == CHAPTER["editors"]


def test_a_chapters_page_says_its_book():
    found = details({"tags": {"citation_title": ["On Sleep"], "citation_inbook_title": ["The Big Book"], "citation_isbn": ["978"], "citation_author": ["Lee, Ann"]}},
                    "https://books.example.org/ch1")
    assert (found["kind"], found["container"]) == ("chapter", "The Big Book")


def test_names_as_pubmed_has_them():
    assert person("Watson JD") == {"family": "Watson", "given": "J. D."} and person("van der Berg J") == {"family": "van der Berg", "given": "J"}
    assert person("Smith, JA") == {"family": "Smith", "given": "J. A."} and person("Doe JF Jr") == {"family": "Doe", "given": "J. F.", "suffix": "Jr"}
    assert person("Malcolm X")["family"] == "X" and person("Jane Lee")["family"] == "Lee" and person("Kim ANN")["family"] == "ANN"
    assert c.initials("JA") == "J. A." and c.initials("Jo") == "J."


def test_one_person_by_two_names():
    short, whole = src("journal", ["Kahneman, D."], "First thing", container="Nature", date=[2011]), src("book", ["Kahneman, Daniel"], "Thinking", date=[2011], publisher="F")
    both = [short, whole]
    assert [marked(c.in_text(s, "apa", both)) for s in both] == ["(Kahneman, 2011a)", "(Kahneman, 2011b)"]
    assert [marked(c.in_text(s, "mla", both)) for s in both] == ["(Kahneman, “First thing”)", "(Kahneman, *Thinking*)"]
    jane, john = src("book", ["Smith, Jane"], "A", date=[2010]), src("book", ["Smith, John"], "B", date=[2011])
    assert marked(c.in_text(jane, "mla", [jane, john])) == "(Jane Smith)" and marked(c.in_text(jane, "apa", [jane, john])) == "(Smith, 2010)"


def test_a_list_goes_letter_by_letter():
    names = ["Oakes", "O’Neil", "O'Brien", "Dean", "De Vries", "Deaver", "Ødegaard", "Smithers", "Smith-Jones", "Vance", "Van Dyke"]
    for style in ("mla", "apa", "cse"):
        said = [s["authors"][0]["family"] for s in c.in_order([src("book", [f"{n}, A"], "T", date=[2010]) for n in names], style)]
        assert said == ["Dean", "Deaver", "De Vries", "Oakes", "O'Brien", "Ødegaard", "O’Neil", "Smithers", "Smith-Jones", "Vance", "Van Dyke"]


def test_only_the_year_shows_so_its_title_decides():
    late, soon = (src("journal", ["Lee, A"], t, container="N", date=[2020, m]) for t, m in (("Alpha", 9), ("Beta", 3)))
    assert c.letters([soon, late]) == {late["id"]: "a", soon["id"]: "b"}


@pytest.mark.parametrize("pages, says", [("1287-1290", "pp. 1287-90"), ("96–101", "pp. 96-101"), ("395-401", "pp. 395-401"), ("103-104", "pp. 103-04"),
                                         ("923-1003", "pp. 923-1003"), ("S12-S18", "pp. S12-S18"), ("e123", "e123"), ("7", "p. 7")])
def test_mla_pages(pages, says):
    assert marked(c.entry(src("journal", ["Doe, J"], "T", container="N", pages=pages), "mla")).endswith(f", {says}.")


def test_a_title_that_ends_in_quotation_marks():
    assert "“The Meaning of ‘Truth.’” " in marked(c.entry(src("news", [], 'The Meaning of "Truth"', container="Time"), "mla"))
    assert "“What Is ‘Truth?’” " in marked(c.entry(src("news", [], 'What Is "Truth?"', container="Time"), "mla"))
    assert "“For the Boys’.” " in marked(c.entry(src("news", [], "For the Boys'", container="Time"), "mla"))


def test_several_together():
    burke, abel, again = (src("book", [f"{n}, K"], t, date=[y], publisher="P") for n, t, y in (("Burke", "T", 1966), ("Abel", "U", 1960), ("Burke", "V", 1970)))
    more = src("book", ["Cole, K"], "W", date=[1980], publisher="P")

    def said(style, *some, between=" "):
        runs = [r for s, where in some for r in ({"cite": s["id"], "where": where}, {"text": between}) if r != {"text": ""}]
        text = draft_text.page({"paragraphs": [{"kind": "", "runs": [{"text": "So "}, *runs, {"text": "it is"}]}]}, [burke, abel, again, more], style)[0].split("\n")[0]
        return re.fullmatch(r"So (.*?) ?it is", text)[1]
    three = [(burke, ""), (abel, ""), (again, "")]
    for between in (" ", ""):
        assert said("apa", *three, between=between) == "(Abel, 1960; Burke, 1966, 1970)"
        assert said("cse", *three, between=between) == "(Abel 1960; Burke 1966, 1970)"
        assert said("ama", *three, between=between) == said("acs", *three, between=between) == "¹⁻³"
    assert said("mla", (burke, "3"), (abel, "4")) == "(Burke 3; Abel 4)"
    assert said("apa", (burke, "3"), (again, "")) == "(Burke, 1966, p. 3; Burke, 1970)"
    assert said("ama", (burke, ""), (abel, "")) == "¹,²" and said("ama", (burke, "3"), (abel, ""), (again, "")) == "¹⁽ᵖ³⁾,²,³"
    assert said("ama", *three, (more, ""), (abel, "")) == "¹⁻⁴"


@pytest.mark.parametrize("style", c.STYLES)
def test_checking_a_paper_knows_several_together(style):
    from browser import citation_check
    three = [src("book", [f"{n}, K"], t, date=[y], publisher="P") for n, t, y in (("Burke", "One Idea", 1966), ("Abel", "Two", 1960), ("Burke", "Three Ideas", 1970))]
    runs = [{"text": "So it is"}, *({"cite": s["id"], "where": ""} for s in three), {"text": " then. " * 9}]
    markup = draft_text.page({"paragraphs": [{"kind": "", "runs": runs}]}, three, style)[1].split("page-break-before")[0]
    text = re.sub(r"<(?!/?sup)[^>]+>", "", markup).replace("<sup>", citation_check.RAISED[0]).replace("</sup>", citation_check.RAISED[1])
    found = citation_check.check(text, three, style)
    assert not found["uncited"] and not found["unknown"] and not found["unclear"], found


def test_a_degree_isnt_a_name():
    from browser.source_details import people
    for said in ("Jane Doe, MD", "Jane Doe MD", "Jane Doe, M.D., Ph.D.", "Jane Doe RN", "Jane Doe, MA", "Doe, Jane, MPH"):
        assert person(said) == {"family": "Doe", "given": "Jane"}, said
    assert person("Watson MD") == {"family": "Watson", "given": "M. D."} and person("van Dyke MD")["family"] == "van Dyke"
    assert person("Smith J.A.") == {"family": "Smith", "given": "J.A."} and person("J. A. Smith")["family"] == "Smith" and person("Jane Doe")["family"] == "Doe"
    assert people("Jane Doe, MD, and John Smith, PhD") == [{"family": "Doe", "given": "Jane"}, {"family": "Smith", "given": "John"}]


def test_other_people_with_the_same_first_author_arent_one():
    one = src("book", ["Smith, A", "Jones, B", "Lee, C"], "T", date=[1966], publisher="P")
    two = src("book", ["Smith, A", "Brown, B", "Kim, C"], "V", date=[1970], publisher="P")
    assert marked(c.together([(one, ""), (two, "")], "apa", [one, two])) == "(Smith et al., 1970; Smith et al., 1966)"
    assert marked(c.together([(one, "12"), (one, "15")], "acs", [one, two])) == "^1^"
    assert marked(c.together([(one, "12"), (one, "15")], "cse", [one, two])) == "(Smith et al 1966)"


EDITED = {**from_csl({"type": "edited-book", "title": "Chemistry and Crime", "publisher": "Springer", "issued": {"date-parts": [[2019]]},
                      "editor": [{"family": "Doe", "given": "Jane"}, {"family": "Roe", "given": "Carl"}]}), "id": "ed"}


@pytest.mark.parametrize("style, says, cited", [
    ("mla", "Doe, Jane, and Carl Roe, editors. *Chemistry and Crime*. Springer, 2019.", "(Doe and Roe)"),
    ("apa", "Doe, J., & Roe, C. (Eds.). (2019). *Chemistry and Crime*. Springer.", "(Doe & Roe, 2019)"),
    ("acs", "1. *Chemistry and Crime*; Doe, J., Roe, C., Eds.; Springer, 2019.", "^1^"),
    ("ama", "1. Doe J, Roe C, eds. *Chemistry and Crime*. Springer; 2019.", "^1^"),
    ("cse", "Doe J, Roe C, editors. 2019. Chemistry and Crime. Springer.", "(Doe and Roe 2019)")])
def test_an_edited_book_goes_by_its_editors(style, says, cited):
    assert marked(c.entry(EDITED, style)) == says and marked(c.in_text(EDITED, style, [EDITED])) == cited
    assert c.missing(EDITED) == []
    written = {**EDITED, "authors": [{"family": "Poe", "given": "Ann"}]}  # (one with an author goes by them)
    assert "Poe" in marked(c.entry(written, style)) and "Doe" not in marked(c.entry(written, style))


def test_one_editor_and_the_same_again():
    one, two = ({**EDITED, "id": i, "title": i, "editors": EDITED["editors"][:1]} for i in ("Aa", "Bb"))
    assert [marked(e) for e in c.entries([one, two], "mla")] == ["Doe, Jane, editor. *Aa*. Springer, 2019.", "---, editor. *Bb*. Springer, 2019."]
    assert marked(c.entry(one, "apa")).startswith("Doe, J. (Ed.). (2019).")

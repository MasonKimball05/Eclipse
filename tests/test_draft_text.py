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

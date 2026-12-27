# Going over a paper for citations with no source, and sources never cited (browser/citation_check.py).

from browser import citation_check as check, citations
from browser.citation_check import RAISED


def src(its_id, family, title, year, given="Ann", **more):
    return {"id": its_id, "kind": "book", "authors": [{"family": f, "given": given} for f in family.split("+")] if family else [], "title": title,
            "date": [year] if year else [], **more}


BURKE, HARE = src("b", "Burke", "Language as Symbolic Action", 1966), src("h", "Hare+Lopez", "Another Book", 2011)
SITE = src("w", "", "How Bees Find Home", 2020, kind="web", container="Nature Notes")
ids = lambda some: [s["id"] for s in some]  # noqa: E731


def test_mla():
    said = check.check("Symbols matter (Burke 3). Bees do not (“How Bees” 2). Others agree (Smith and Jones 23; Hare and Lopez 4).", [BURKE, HARE, SITE], "mla")
    assert said["uncited"] == [] and said["unknown"] == ["Smith and Jones 23"] and said["count"] == 4
    said = check.check("Burke argues that symbols matter (3), as Table 2 shows (Table 2), in a war (June 1944) and (NASA).", [BURKE, HARE], "mla")
    assert ids(said["uncited"]) == ["h"] and said["unknown"] == []


def test_apa_in_brackets_and_in_the_sentence():
    text = "Symbols matter (Burke, 1966, p. 3). Hare and Lopez (2011) disagree. So does Smith (2019), and others (e.g., Doe & Roe, 2001; Burke, 1966)."
    said = check.check(text, [BURKE, HARE, SITE], "apa")
    assert ids(said["uncited"]) == ["w"]
    assert sorted(said["unknown"]) == ["Doe & Roe, 2001", "Smith (2019)"]
    # The wrong year isn't that source
    said = check.check("Symbols matter (Burke, 1986).", [BURKE], "apa")
    assert ids(said["uncited"]) == ["b"] and said["unknown"] == ["Burke, 1986"]


def test_two_by_one_author():
    other = src("b2", "Burke", "A Grammar of Motives", 1945)
    said = check.check("One thing (Burke 3).", [BURKE, other], "mla")
    assert said["unclear"] == ["Burke 3"] and said["unknown"] == []
    said = check.check("One thing (Burke, Grammar 3).", [BURKE, other], "mla")
    assert said["unclear"] == [] and ids(said["uncited"]) == ["b"]


def test_its_own_list_isnt_the_paper():
    text = "A paper that says a good deal about symbols and how people use them (Burke 3).\n\nWorks Cited\n\nHare, Ann, and Ann Lopez. Another Book. 2011."
    assert ids(check.check(text, [BURKE, HARE], "mla")["uncited"]) == ["h"]


def test_raised_numbers():
    up = lambda n: f"{RAISED[0]}{n}{RAISED[1]}"  # noqa: E731
    some = [BURKE, HARE, SITE]
    said = check.check(f"One.{up('1')} Two.{up('2,5')} It was 10{up('3')} cells in 4 cm{up('2')}.", some, "ama")
    assert ids(said["uncited"]) == ["w"] and said["unknown"] == ["5"] and said["count"] == 2
    assert check.check(f"All.{up('1–3')}", some, "acs")["uncited"] == []
    assert check.check(f"One.{up('2(p12)')}", some, "ama")["unknown"] == []
    nothing = check.check("One.1 Two.2", some, "ama")  # (pasted as plain text: nothing's said about any)
    assert nothing["count"] == 0 and nothing["uncited"] == []


def test_what_citations_writes_is_always_found():
    some = [BURKE, HARE, SITE, src("b2", "Burke", "A Grammar of Motives", 1945), src("o", "Burke", "Another of That Year", 1966), src("n", "Ng", "No Date Here", 0)]
    for style in ("mla", "apa", "cse"):
        for where in ("", "12"):
            for one in some:
                written = citations.as_text(citations.in_text(one, style, some, where))
                said = check.check(f"This is so {written}.", some, style)
                assert ids(said["uncited"]) == [s["id"] for s in some if s is not one], (style, written, ids(said["uncited"]))
                assert not said["unknown"] and not said["unclear"], (style, written, said)


def test_nothing_strange_breaks_it():
    for text in ("", "(((", "()" * 500, "(" + "a" * 5000 + ")", "\x02\x03"):
        for style in citations.STYLES:
            check.check(text, [BURKE], style)
            check.check(text, [], style)

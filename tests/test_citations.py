# Citations (browser/citations.py) against the styles' own examples: APA's are from apastyle.apa.org (its reference examples,
# "Missing reference information", "Author–date citation system" and "Quotations"), MLA's from style.mla.org ("Works Cited:
# A Quick Guide", "Citations by Format") and Purdue's Online Writing Lab. CSE's are from its own Citation Quick Guide
# (csemanual.org, 9th edition, name–year); ACS's from the University of British Columbia's guide to the ACS Guide's 2026
# text and Berkeley's; AMA's from James Cook University's guide to the 11th edition and the University of North Florida's.
# Each says which.

import re

import pytest

from browser import citations as c


def who(*names):
    out = []
    for name in names:
        family, _, given = name.partition(", ")
        out.append({"family": family, "given": given} if given else {"literal": family})
    return out


def src(kind, authors, title, **more):
    src.n += 1
    return {"id": f"s{src.n}", "kind": kind, "authors": who(*authors), "title": title, **more}


src.n = 0


def marked(runs) -> str:
    """The text, with its italics in *asterisks*."""
    return re.sub(r"\*\*", "", "".join(f"*{t}*" if how == "i" and t else f"^{t}^" if how == "sup" else f"_{t}_" if how == "b" else t for t, how in runs))


MLA = [
    # style.mla.org, an article on a website (its address cut short here)
    (src("news", ["Deresiewicz, William"], "The Death of the Artist—and the Birth of the Creative Entrepreneur",
         container="The Atlantic", date=[2014, 12, 28], url="https://theatlantic.com/magazine/383497/"),
     "Deresiewicz, William. “The Death of the Artist—and the Birth of the Creative Entrepreneur.” *The Atlantic*, 28 Dec. "
     "2014, theatlantic.com/magazine/383497/."),
    # Purdue: no author
    (src("web", [], "Athlete's Foot - Topic Overview", container="WebMD", date=[2014, 9, 25],
         url="https://www.webmd.com/athletes-foot-topic-overview"),
     "“Athlete’s Foot - Topic Overview.” *WebMD*, 25 Sept. 2014, www.webmd.com/athletes-foot-topic-overview."),
    # Purdue: no date
    (src("web", ["Lundman, Susan"], "How to Make Vegetarian Chili", container="eHow", url="https://www.ehow.com/chili",
         accessed=[2025, 7, 6]),
     "Lundman, Susan. “How to Make Vegetarian Chili.” *eHow*, www.ehow.com/chili. Accessed 6 July 2025."),
    # Purdue: a journal article with a DOI (without the database it was found in)
    (src("journal", ["Alonso, Alvaro", "Camargo, Julio A."], "Toxicity of Nitrite", container="Environmental Toxicology",
         volume="21", issue="1", date=[2006, 2, 3], pages="90-94", doi="10.1002/tox.20155"),
     "Alonso, Alvaro, and Julio A. Camargo. “Toxicity of Nitrite.” *Environmental Toxicology*, vol. 21, no. 1, 3 Feb. 2006, "
     "pp. 90-94, https://doi.org/10.1002/tox.20155."),
    # style.mla.org, a book
    (src("book", ["Mantel, Hilary"], "Wolf Hall", publisher="Picador", date=[2010]),
     "Mantel, Hilary. *Wolf Hall*. Picador, 2010."),
    # Purdue: two authors, three, a later edition, an organization that published it itself
    (src("book", ["Gillespie, Paula", "Lerner, Neal"], "The Allyn and Bacon Guide to Peer Tutoring",
         publisher="Allyn and Bacon", date=[2000]),
     "Gillespie, Paula, and Neal Lerner. *The Allyn and Bacon Guide to Peer Tutoring*. Allyn and Bacon, 2000."),
    (src("book", ["Wysocki, Anne Frances", "B, C", "D, E"], "Writing New Media", publisher="Utah State UP", date=[2004]),
     "Wysocki, Anne Frances, et al. *Writing New Media*. Utah State UP, 2004."),
    (src("book", ["Crowley, Sharon", "Hawhee, Debra"], "Ancient Rhetorics for Contemporary Students", publisher="Pearson",
         edition="3", date=[2004]),
     "Crowley, Sharon, and Debra Hawhee. *Ancient Rhetorics for Contemporary Students*. 3rd ed., Pearson, 2004."),
    (src("book", ["Aspen Law & Business"], "Fair Housing—Fair Lending", publisher="Aspen Law & Business", date=[1985]),
     "*Fair Housing—Fair Lending*. Aspen Law & Business, 1985."),
]

APA = [
    # A newspaper's article, a news website's, an agency's page, an organization's
    (src("news", ["Carey, Benedict"], "Can we get better at forgetting?", container="The New York Times",
         date=[2019, 3, 22], url="https://www.nytimes.com/2019/03/22/health/memory-forgetting-psychology.html"),
     "Carey, B. (2019, March 22). Can we get better at forgetting? *The New York Times*. "
     "https://www.nytimes.com/2019/03/22/health/memory-forgetting-psychology.html"),
    (src("web", ["Schaeffer, Katherine"], "What we know about online learning and the homework gap amid the pandemic",
         container="Pew Research Center", date=[2021, 10, 1], url="https://www.pewresearch.org/x/"),
     "Schaeffer, K. (2021, October 1). *What we know about online learning and the homework gap amid the pandemic*. "
     "Pew Research Center. https://www.pewresearch.org/x/"),
    (src("web", ["National Institute of Mental Health"], "Anxiety disorders", date=[2018, 7],
         container="U.S. Department of Health and Human Services, National Institutes of Health",
         url="https://www.nimh.nih.gov/health/topics/anxiety-disorders/index.shtml"),
     "National Institute of Mental Health. (2018, July). *Anxiety disorders*. U.S. Department of Health and Human Services, "
     "National Institutes of Health. https://www.nimh.nih.gov/health/topics/anxiety-disorders/index.shtml"),
    (src("web", ["World Health Organization"], "The top 10 causes of death", container="World Health Organization",
         date=[2018, 5, 24], url="https://www.who.int/news-room/fact-sheets/detail/the-top-10-causes-of-death"),
     "World Health Organization. (2018, May 24). *The top 10 causes of death*. "
     "https://www.who.int/news-room/fact-sheets/detail/the-top-10-causes-of-death"),
    # Journal articles
    (src("journal", ["Grady, J. S.", "Her, M.", "Moreno, G.", "Perez, C.", "Yelinek, J."],
         "Emotions in storybooks: A comparison of storybooks that represent ethnic and racial groups in the United States",
         container="Psychology of Popular Media Culture", volume="8", issue="3", pages="207-217", date=[2019, 7],
         doi="10.1037/ppm0000185"),
     "Grady, J. S., Her, M., Moreno, G., Perez, C., & Yelinek, J. (2019). Emotions in storybooks: A comparison of storybooks "
     "that represent ethnic and racial groups in the United States. *Psychology of Popular Media Culture*, *8*(3), 207–217. "
     "https://doi.org/10.1037/ppm0000185"),
    # Books: an edition and a DOI, none, two authors
    (src("book", ["Jackson, Lynne M."], "The psychology of prejudice: From attitudes to social action", edition="2nd",
         publisher="American Psychological Association", date=[2019], doi="10.1037/0000168-000"),
     "Jackson, L. M. (2019). *The psychology of prejudice: From attitudes to social action* (2nd ed.). American "
     "Psychological Association. https://doi.org/10.1037/0000168-000"),
    (src("book", ["Sapolsky, Robert M."], "Behave: The biology of humans at our best and worst", publisher="Penguin Books",
         date=[2017]),
     "Sapolsky, R. M. (2017). *Behave: The biology of humans at our best and worst*. Penguin Books."),
    # No author (Purdue), no date (the template: Author. (n.d.). Title. Source.)
    (src("book", [], "Merriam-Webster's collegiate dictionary", edition="11", publisher="Merriam-Webster", date=[2003]),
     "*Merriam-Webster’s collegiate dictionary* (11th ed.). (2003). Merriam-Webster."),
    # apastyle.apa.org, "Wikipedia references"
    (src("entry", [], "Oil painting", container="Wikipedia", publisher="Wikimedia Foundation", date=[2019, 12, 8],
         url="https://en.wikipedia.org/w/index.php?title=Oil_painting&oldid=929802398"),
     "Oil painting. (2019, December 8). In *Wikipedia*. https://en.wikipedia.org/w/index.php?title=Oil_painting&oldid=929802398"),
    (src("web", ["Doe, Jane"], "A page", container="A Site", url="https://a.example/"),
     "Doe, J. (n.d.). *A page*. A Site. https://a.example/"),
]


@pytest.mark.parametrize("source, said", MLA)
def test_mla_entries(source, said):
    assert marked(c.entry(source, "mla")) == said


@pytest.mark.parametrize("source, said", APA)
def test_apa_entries(source, said):
    assert marked(c.entry(source, "apa")) == said


def cited(source, style, sources=(), where=""):
    return marked(c.in_text(source, style, sources, where))


def test_mla_in_the_text():
    one, two = src("book", ["Burke, Kenneth"], "Language"), src("book", ["Best, S", "Marcus, S"], "Surface")
    three = src("journal", ["Franck, C", "B, B", "C, C"], "Agricultural")
    assert [cited(one, "mla", where="3"), cited(two, "mla", where="p. 9"), cited(three, "mla", where="327"), cited(one, "mla")] == \
        ["(Burke 3)", "(Best and Marcus 9)", "(Franck et al. 327)", "(Burke)"]
    warming = "The Impact of Global Warming in North America"
    assert cited(src("web", [], warming), "mla") == "(“Impact of Global Warming”)"
    assert cited(src("book", [], "Write to Learn"), "mla", where="6") == "(*Write to Learn* 6)"
    studies, other = src("journal", ["Elkins, James"], "Visual Studies"), src("book", ["Elkins, James"], "Pictures")
    assert cited(studies, "mla", [studies, other], "63") == "(Elkins, “Visual Studies” 63)"
    r, a = src("book", ["Miller, R."], "One"), src("book", ["Miller, A."], "Two")
    assert [cited(r, "mla", [r, a], "12"), cited(a, "mla", [r, a], "46")] == ["(R. Miller 12)", "(A. Miller 46)"]


def test_apa_in_the_text():
    of = lambda *names, **more: src("web", names, "Tutoring and APA", **{"date": [2020], **more})  # noqa: E731
    assert cited(of("Luna, A"), "apa") == "(Luna, 2020)"
    assert cited(of("Salas, A", "D'Agostino, B"), "apa") == "(Salas & D’Agostino, 2020)"
    assert cited(of("Martin, A", "B, B", "C, C"), "apa") == "(Martin et al., 2020)"
    assert cited(of("Stanford University", date=[2020, 5, 1]), "apa") == "(Stanford University, 2020)"
    assert cited(of(), "apa") == "(*Tutoring and APA*, 2020)"
    assert cited(src("news", [], "Using citations", date=[2001]), "apa") == "(“Using Citations,” 2001)"
    assert cited(of("Luna, A", date=None), "apa") == "(Luna, n.d.)"
    ervin = of("Ervin, J", "B, B", "C, C", date=[2018])
    assert cited(ervin, "apa", where="470") == "(Ervin et al., 2018, p. 470)"
    assert cited(of("Jones, A", date=[1998]), "apa", where="199-201") == "(Jones, 1998, pp. 199–201)"
    assert cited(of("Jones, A", date=[1998]), "apa", where="paragraph 4") == "(Jones, 1998, para. 4)"


def test_apa_tells_alike_ones_apart():
    of = lambda names, title, date: src("web", names, title, date=date)  # noqa: E731
    e, l = of(["Johnson, Eve"], "A", [2001]), of(["Johnson, Lee"], "B", [1998])
    assert [cited(e, "apa", [e, l]), cited(l, "apa", [e, l])] == ["(E. Johnson, 2001)", "(L. Johnson, 1998)"]
    liu = of(["Jones, A", "Smith, B", "Liu, C", "W, W", "X, X"], "A", [2020])
    ruiz = of(["Jones, A", "Smith, B", "Ruiz, C", "W, W", "X, X"], "B", [2020])
    assert [cited(liu, "apa", [liu, ruiz]), cited(ruiz, "apa", [liu, ruiz])] == \
        ["(Jones, Smith, Liu, et al., 2020)", "(Jones, Smith, Ruiz, et al., 2020)"]
    later, first = of(["Berndt, T"], "Two", [1981, 5]), of(["Berndt, T"], "One", [1981])
    none, none2 = of(["Berndt, T"], "Zed", None), of(["Berndt, T"], "Alpha", None)
    all_ = [later, first, none, none2]
    assert [marked(e).split(").")[0] + ")" for e in c.entries(all_, "apa")] == \
        ["Berndt, T. (n.d.-a)", "Berndt, T. (n.d.-b)", "Berndt, T. (1981a)", "Berndt, T. (1981b, May)"]
    assert cited(later, "apa", all_) == "(Berndt, 1981b)" and cited(none, "apa", all_) == "(Berndt, n.d.-b)"


def test_more_than_twenty_authors():
    many = src("journal", [f"N{chr(97 + i)}, A" for i in range(22)], "T", date=[2020])
    said = marked(c.entry(many, "apa"))
    assert "Ns, A., . . . Nv, A. (2020)" in said and "&" not in said


def test_the_list_is_in_order():
    a, b, the = (src("book", who_, title, date=[y]) for who_, title, y in
                 ((["Zed, A"], "The Zoo", 2001), (["Zed, A"], "Apes", 2009), ([], "The Moth", 1999)))
    e = src("book", ["Édouard, X"], "E", date=[1990])
    assert [marked(r) for r in c.entries([a, b, the, e], "mla")] == \
        ["Édouard, X. *E*. 1990.", "*The Moth*. 1999.", "Zed, A. *Apes*. 2009.", "---. *The Zoo*. 2001."]
    assert [s["title"] for s in c.in_order([a, b, the, e], "apa")] == ["E", "The Moth", "The Zoo", "Apes"]


def test_a_quotation_keeps_its_words():
    ervin = src("journal", ["Ervin, J", "B, B", "C, C"], "Teams", date=[2018])
    said = "high performance along one domain does not translate to high performance along another"
    runs, block = c.quotation(ervin, {"text": said + ".", "where": "470"}, "apa")
    assert not block and marked(runs[0]) == f"“{said}” (Ervin et al., 2018, p. 470)."
    runs, block = c.quotation(ervin, {"text": 'Why "not"?'}, "mla")
    assert marked(runs[0]) == "“Why ‘not’?” (Ervin et al.)"
    # Forty words is a block to APA: no marks round it, its own stop before the brackets and none after
    runs, block = c.quotation(ervin, {"text": "word " * 39 + "“end.”", "where": "957"}, "apa")
    assert block and marked(runs[0]).endswith("word “end.” (Ervin et al., 2018, p. 957)")
    assert not c.quotation(ervin, {"text": "word " * 38 + "end."}, "apa")[1]
    runs, block = c.quotation(ervin, {"text": "One.\n\nTwo."}, "mla")
    assert block and [marked(r) for r in runs] == ["One.", "Two. (Ervin et al.)"]


def test_what_is_missing_is_said_till_you_say_there_isnt_one():
    page = src("web", [], "A page", container="Site")
    assert c.missing(page) == ["author", "date"]
    assert c.missing({**page, "settled": ["author"]}) == ["date"]
    assert c.missing(src("book", ["A, B"], "T", date=[2000])) == ["publisher"]
    assert c.checks(src("web", [], "Why Some People With Anxiety Love Watching Horror"), "apa")
    assert not c.checks(src("web", [], "Why some people with anxiety love watching horror"), "apa")
    assert c.checks(src("web", [], "Why some people with anxiety love watching horror"), "mla")


def test_what_is_pasted_is_escaped_and_hangs():
    bad = src("web", ['<b>, "x"'], "<script>alert(1)</script>", container="A & B", url='https://a.example/"><img src=x>')
    for style in c.STYLES:
        text, markup = c.page(c.entries([bad], style), style=style, hanging=True, heading=c.LIST_NAME[style])
        assert "<script" not in markup and "<img" not in markup and "A &amp; B" in markup
        assert '<meta charset="utf-8">' in markup and ("text-indent: -0.5in" in markup) == (style != "acs") and text.startswith(c.LIST_NAME[style] + "\n")


def test_a_source_with_nothing_in_it_still_says_something():
    for kind in c.KINDS:
        for style in c.STYLES:
            empty = {"id": "x", "kind": kind, "authors": [], "title": ""}
            c.entries([empty], style), c.in_text(empty, style), c.quotation(empty, {"text": "a"}, style)


# --- ACS, AMA and CSE -----------------------------------------------------------------------------------------------

ACS = [
    # UBC: a journal article, one with more than ten authors (the eleventh here made up), one with an article number
    (src("journal", ["Pan, X. J.", "Kadla, J. F.", "Ehara, K.", "Gilke, N.", "Saddler, J. N."], "Organosolv ethanol lignin from hybrid poplar",
         container="Journal of Agricultural and Food Chemistry", date=[2006], volume="54", issue="16", pages="5806-5813", doi="10.1021/jf0605392"),
     "Pan, X. J.; Kadla, J. F.; Ehara, K.; Gilke, N.; Saddler, J. N. Organosolv ethanol lignin from hybrid poplar. *Journal of Agricultural and "
     "Food Chemistry* _2006_, *54* (16), 5806-5813. DOI: 10.1021/jf0605392"),
    (src("journal", ["Jiang, Y.", "Wang, Z. X.", "Xu, C. X.", "Li, W. X.", "Li, Y.", "Huang, S. S.", "Chen, Z. W.", "Zhao, B.", "Sun, X. L.",
                     "Wilkinson, D. P.", "Else, S."], "Atomic layer deposition", container="Energy Storage Materials", date=[2020], volume="28",
         pages="17-26", doi="10.1016/j.ensm.2020.01.019"),
     "Jiang, Y.; Wang, Z. X.; Xu, C. X.; Li, W. X.; Li, Y.; Huang, S. S.; Chen, Z. W.; Zhao, B.; Sun, X. L.; Wilkinson, D. P.; et al. Atomic "
     "layer deposition. *Energy Storage Materials* _2020_, *28*, 17-26. DOI: 10.1016/j.ensm.2020.01.019"),
    (src("journal", ["Weiler, M.", "McGlynn, B. L."], "How does rainfall become runoff? A combined approach", container="Water Resources Research",
         date=[2003], volume="39", issue="11", pages="1315", doi="10.1029/2003WR002331"),
     "Weiler, M.; McGlynn, B. L. How does rainfall become runoff? A combined approach. *Water Resources Research* _2003_, *39* (11), 1315. "
     "DOI: 10.1029/2003WR002331"),
    # UBC: books
    (src("book", ["Waterhouse, A. L.", "Sacks, G. L.", "Jeffery, D. W."], "Understanding wine chemistry", publisher="Wiley", date=[2016],
         doi="10.1002/9781118730720"),
     "Waterhouse, A. L.; Sacks, G. L.; Jeffery, D. W. *Understanding wine chemistry*; Wiley, 2016. DOI: 10.1002/9781118730720"),
    (src("book", ["Grainger, K.", "Tattersall, H."], "Wine production and quality", publisher="Wiley", edition="2", date=[2016]),
     "Grainger, K.; Tattersall, H. *Wine production and quality*, 2nd ed.; Wiley, 2016."),
    # UBC: a page of an organization's own site; Wikipedia; and Berkeley's newspaper article
    (src("web", ["Interior Health"], "Radon Detector Set-Up in Daycares – Instruction Sheet", container="Interior Health",
         url="https://www.interiorhealth.ca/radon.pdf"),
     "*Radon Detector Set-Up in Daycares – Instruction Sheet*. Interior Health, n.d. https://www.interiorhealth.ca/radon.pdf"),
    (src("entry", [], "Chromatography", container="Wikipedia", publisher="Wikimedia Foundation", date=[2023, 9, 1],
         url="https://en.wikipedia.org/wiki/Chromatography", accessed=[2023, 10, 16]),
     "Chromatography. *Wikipedia*. https://en.wikipedia.org/wiki/Chromatography (accessed 2023-10-16)"),
    (src("news", ["Jones, M."], "Panel Urges NASA to Save Hubble Space Telescope", container="New York Times", date=[2004, 7, 16], pages="A1"),
     "Jones, M. Panel Urges NASA to Save Hubble Space Telescope. *New York Times*, July 16, 2004, p A1."),
]

AMA = [
    # JCU: journal articles, by print, DOI and address
    (src("journal", ["Chiang, H C", "Huang, V", "Cornelius, L A"], "Cancer and itch", container="Seminars in Cutaneous Medicine and Surgery",
         short="Semin. Cutan. Med. Surg.", date=[2011], volume="30", issue="2", pages="107-112"),
     "Chiang HC, Huang V, Cornelius LA. Cancer and itch. *Semin Cutan Med Surg*. 2011;30(2):107-112."),
    (src("journal", ["Ho, D T N", "Le, T P T", "Wolbers, M", "D, D", "E, E", "F, F", "G, G"], "Risk factors of Streptococcus suis infection in Vietnam: "
         "a case-control study", container="PLoS One", date=[2011], volume="6", issue="3", pages="e17604", doi="10.1371/journal.pone.0017604"),
     "Ho DTN, Le TPT, Wolbers M, et al. Risk factors of Streptococcus suis infection in Vietnam: a case-control study. *PLoS One*. "
     "2011;6(3):e17604. doi:10.1371/journal.pone.0017604"),
    (src("journal", ["Finnan, R P", "Crosby, L A"], "Partial-thickness rotator cuff tears", container="J Shoulder Elbow Surg", date=[2010], volume="19",
         issue="4", pages="609-616", accessed=[2012, 4, 26], url="https://a.example/x"),
     "Finnan RP, Crosby LA. Partial-thickness rotator cuff tears. *J Shoulder Elbow Surg*. 2010;19(4):609-616. Accessed April 26, 2012. "
     "https://a.example/x"),
    # UNF: only its full date
    (src("journal", ["Tamburini, S", "Shen, N"], "The microbiome in early life: implications for health outcomes", container="Nat Med",
         date=[2016, 7, 7], doi="10.1038/nm4142"),
     "Tamburini S, Shen N. The microbiome in early life: implications for health outcomes. *Nat Med*. Published online July 7, 2016. "
     "doi:10.1038/nm4142"),
    # JCU: books (the last by the organization that published it)
    (src("book", ["Drake, R L", "Vogl, W", "Mitchell, A W M", "Gray, H"], "Gray's Anatomy for Students", edition="4", publisher="Elsevier", date=[2020]),
     "Drake RL, Vogl W, Mitchell AWM, Gray H. *Gray’s Anatomy for Students*. 4th ed. Elsevier; 2020."),
    (src("book", ["World Health Organization"], "Health Worker Roles in Providing Safe Abortion Care and Post-abortion Contraception",
         publisher="World Health Organization", date=[2015], accessed=[2021, 12, 9], url="https://a.example/x"),
     "*Health Worker Roles in Providing Safe Abortion Care and Post-abortion Contraception*. World Health Organization; 2015. Accessed "
     "December 9, 2021. https://a.example/x"),
    # JCU: newspapers, in print and online
    (src("news", ["Packham, B"], "Australian-made vaccine available within months", container="The Australian", date=[2020, 9, 7], pages="5"),
     "Packham B. Australian-made vaccine available within months. *The Australian*. September 7, 2020:5."),
    (src("news", ["Scott, M"], "More than 60 treated in hospital after Townsville music festival", container="The Australian", date=[2019, 5, 7],
         accessed=[2020, 9, 7], url="https://a.example/x"),
     "Scott M. More than 60 treated in hospital after Townsville music festival. *The Australian*. May 7, 2019. Accessed September 7, 2020. "
     "https://a.example/x"),
    # JCU: a dictionary's entry (without its editors, whom a source here hasn't got); pages
    (src("entry", [], "Antihistamines", container="Black's Veterinary Dictionary", publisher="Bloomsbury", date=[2015], accessed=[2015, 7, 20],
         url="https://a.example/x"),
     "Antihistamines. In: *Black’s Veterinary Dictionary*. Bloomsbury; 2015. Accessed July 20, 2015. https://a.example/x"),
    (src("web", ["University of California Television"], "Ketogenesis and fasting: Fuel for the brain", container="YouTube", date=[2020, 8, 14],
         accessed=[2020, 8, 31], url="https://a.example/x"),
     "University of California Television. Ketogenesis and fasting: Fuel for the brain. YouTube. August 14, 2020. Accessed August 31, 2020. "
     "https://a.example/x"),
    (src("web", ["Johns Hopkins Medicine"], "Postural orthostatic tachycardia syndrome (POTS)", container="Johns Hopkins Medicine",
         accessed=[2023, 9, 24], url="https://a.example/x"),
     "Postural orthostatic tachycardia syndrome (POTS). Johns Hopkins Medicine. Date unknown. Accessed September 24, 2023. https://a.example/x"),
]

CSE = [  # (each with what goes in the text)
    (src("journal", ["Fauci, A S", "Lane, H C"], "Four decades of HIV/AIDS—much accomplished, much to do", container="New England Journal of Medicine",
         short="N Engl J Med", date=[2020, 7, 2], volume="383", issue="1", pages="1-4", doi="10.1056/NEJMp1916753"),
     "Fauci AS, Lane HC. 2020. Four decades of HIV/AIDS—much accomplished, much to do. N Engl J Med. 383(1):1–4. "
     "https://doi.org/10.1056/NEJMp1916753", "(Fauci and Lane 2020)"),
    (src("journal", ["Haasnoot, M", "Lawrence, J", "Magnan, A K"], "Pathways to coastal retreat", container="Science", date=[2021], volume="372",
         issue="6548", pages="1287-1290", doi="10.1126/science.abi6594"),
     "Haasnoot M, Lawrence J, Magnan AK. 2021. Pathways to coastal retreat. Science. 372(6548):1287–1290. "
     "https://doi.org/10.1126/science.abi6594", "(Haasnoot et al 2021)"),
    (src("journal", ["Liu, L", "Bai, P", "Liu, C", "Tian, W", "Liang, K"], "Changes in extreme precipitation in the Mekong Basin",
         container="Advances in Meteorology", short="Adv Meteorol", date=[2020], pages="8874869", doi="10.1155/2020/8874869"),
     "Liu L, Bai P, Liu C, Tian W, Liang K. 2020. Changes in extreme precipitation in the Mekong Basin. Adv Meteorol. 8874869. "
     "https://doi.org/10.1155/2020/8874869", "(Liu et al 2020)"),
    (src("book", ["Reiss, M J", "Ruse, M"], "The new biology: a battle between mechanism and organicism", publisher="Harvard University Press", date=[2023]),
     "Reiss MJ, Ruse M. 2023. The new biology: a battle between mechanism and organicism. Harvard University Press.", "(Reiss and Ruse 2023)"),
    (src("book", ["Agarwal, A", "B, B", "C, C", "D, D", "E, E", "F, F"], "Oxford handbook of clinical surgery", edition="5",
         publisher="Oxford University Press", date=[2022], doi="10.1093/med/9780198799481.001.0001"),
     "Agarwal A et al. 2022. Oxford handbook of clinical surgery. 5th ed. Oxford University Press. "
     "https://doi.org/10.1093/med/9780198799481.001.0001", "(Agarwal et al 2022)"),
    (src("news", ["Zimmer, C"], "To speed vaccination, some call for delaying second shots", container="The New York Times", date=[2021, 4, 9],
         url="https://www.nytimes.com/x.html", accessed=[2022, 1, 3]),
     "Zimmer C. 2021 Apr 9. To speed vaccination, some call for delaying second shots. The New York Times. https://www.nytimes.com/x.html",
     "(Zimmer 2021)"),
    (src("web", [], "Health equity considerations and racial and ethnic minority groups", container="US Centers for Disease Control and Prevention",
         date=[2020, 4, 30], url="https://www.cdc.gov/x.html"),
     "Health equity considerations and racial and ethnic minority groups. 2020 Apr 30. US Centers for Disease Control and Prevention. "
     "https://www.cdc.gov/x.html", "(Health equity . . . 2020)"),
    (src("web", [], "Montrose Point Bird Sanctuary, Chicago, Illinois", container="Google Maps", url="https://goo.gl/maps/G", accessed=[2022, 1, 3]),
     "Montrose Point Bird Sanctuary, Chicago, Illinois. [date unknown]. Google Maps; [accessed 2022 Jan 3]. https://goo.gl/maps/G",
     "(Montrose Point . . . [date unknown])"),
]


@pytest.mark.parametrize("source, said", ACS)
def test_acs_entries(source, said):
    assert marked(c.entry(source, "acs")) == "1. " + said


@pytest.mark.parametrize("source, said", AMA)
def test_ama_entries(source, said):
    assert marked(c.entry(source, "ama")) == "1. " + said


@pytest.mark.parametrize("source, said, text", CSE)
def test_cse_entries(source, said, text):
    assert marked(c.entry(source, "cse")) == said
    assert cited(source, "cse") == text


def test_a_name_with_more_to_it():
    corrigan = {"kind": "book", "authors": [{"family": "Corrigan", "given": "Thomas James", "suffix": "Jr."}], "title": "T", "date": [2021], "publisher": "P"}
    assert marked(c.entry(corrigan, "cse")).startswith("Corrigan TJ Jr. 2021.")  # (CSE's guide)
    assert marked(c.entry(corrigan, "ama")).startswith("1. Corrigan TJ Jr. *T*")
    assert marked(c.entry(corrigan, "acs")).startswith("1. Corrigan, T. J., Jr. *T*")


def test_cse_tells_alike_ones_apart():
    of = lambda names, title, date=(2020,): src("journal", names, title, date=list(date), container="J")  # noqa: E731
    six = lambda second: ["Lee, S M C", second, "C, C", "D, D", "E, E", "F, F"]  # noqa: E731
    b, a = of(six("Other, O"), "Efficacy of gradient compression garments"), of(six("Rib, R"), "Arterial structure and function")
    both = [b, a]  # (its guide's: the names it gives are the same, so they're lettered, by title)
    assert [marked(e)[:22] for e in c.entries(both, "cse")] == ["Lee SMC et al. 2020a. ", "Lee SMC et al. 2020b. "]
    assert [cited(a, "cse", both), cited(b, "cse", both)] == ["(Lee et al 2020a)", "(Lee et al 2020b)"]
    one, two = src("web", [], "Health equity now", date=[2020]), src("web", [], "Health equity later", date=[2020])
    assert cited(one, "cse", [one, two]) == "(Health equity now 2020)"


def test_a_numbered_list_goes_by_when_they_were_added_till_you_say():
    a, b, d = (src("book", [f"{n}, X"], n, date=[2020]) for n in ("Zed", "Alpha", "Mid"))
    all_ = [a, b, d]
    for style in ("acs", "ama"):
        assert [marked(e)[:5] for e in c.entries(all_, style)] == ["1. Ze", "2. Al", "3. Mi"]
        assert cited(d, style, all_) == "^3^" and marked(c.entry(d, style, all_)).startswith("3. Mid")
        assert marked(c.mention(b, style, all_)) == "Alpha^2^"
    d["cited"], a["cited"], b["cited"] = 1, 2, 3
    assert [s["title"] for s in c.in_order(all_, "ama")] == ["Mid", "Zed", "Alpha"]
    assert [s["title"] for s in c.in_order(all_, "apa")] == ["Alpha", "Mid", "Zed"]  # (theirs is alphabetical whatever you say)


def test_a_number_goes_after_the_stop_and_the_marks():
    source, quote = src("book", ["Rey, A"], "T", date=[2020]), {"text": "I’m not defending it because I believe it.", "where": "125"}
    (runs,), block = c.quotation(source, quote, "ama")
    assert marked(runs) == "“I’m not defending it because I believe it.”^1(p125)^" and not block  # (JCU's)
    assert marked(c.in_text(source, "ama", where="12–14")) == "^1(pp12-14)^"
    assert c.as_text(c.in_text(source, "ama", where="6")) == "¹⁽ᵖ⁶⁾"  # (pasted as plain text, still raised)
    long = {"text": " ".join(["word"] * 40) + ".", "where": "188"}
    (runs,), block = c.quotation(source, long, "ama")
    assert block and marked(runs).endswith("word.^1(p188)^") and "“" not in marked(runs)
    assert marked(c.quotation(source, quote, "acs")[0][0]).endswith("believe it.”^1^")  # (its page: not said how)
    assert marked(c.quotation(source, quote, "cse")[0][0]) == "“I’m not defending it because I believe it” (Rey 2020)."


def test_a_journals_short_name_is_asked_for_where_it_matters():
    source = src("journal", ["A, B"], "T", container="Journal of Biological Chemistry", date=[2020], volume="1", pages="2")
    assert c.missing(source) == c.missing(source, "acs") == [] and c.missing(source, "ama") == c.missing(source, "cse") == ["short"]
    assert c.missing({**source, "container": "Nature"}, "ama") == c.missing({**source, "short": "J Biol Chem"}, "ama") == []
    assert c.missing({**source, "settled": ["short"]}, "cse") == []


def test_only_mla_and_apa_have_their_heading_in_the_middle():
    source = src("book", ["A, B"], "T", date=[2020])
    for style in c.STYLES:
        _text, markup = c.page(c.entries([source], style), style=style, hanging=True, heading=c.LIST_NAME[style])
        assert ("text-align: center" in markup) == (style in ("mla", "apa")) and ("<b>" in markup.split("</p>")[0]) == (style != "mla")
        assert ("text-indent" in markup) == (style != "acs")  # (UBC: its lines are all at the left)


@pytest.mark.parametrize("style", c.STYLES)
@pytest.mark.parametrize("kind", c.KINDS)
def test_whatever_it_hasnt_got_it_reads_right(style, kind):
    whole = src(kind, ["Doe, Jane"], "A Title", container="Some Place", publisher="A Press", date=[2020, 3, 4], volume="3", issue="2", pages="4-9",
                edition="2", url="https://a.example/x", accessed=[2021, 1, 2], editors=who("Roe, Carl", "A Museum"))
    fields = ["authors", "title", "container", "publisher", "date", "volume", "issue", "pages", "edition", "url", "accessed"]
    for n in range(1 << len(fields)):
        source = {k: v for k, v in whole.items() if k not in fields or n >> fields.index(k) & 1}
        if not (source.get("authors") or source.get("title")):
            continue  # (nothing to call it by)
        for runs in (c.entry(source, style, [source]), *c.entries([source], style, True), c.in_text(source, style, [source], "3"), c.mention(source, style, [source]),
                     c.quotation(source, {"text": "Said.", "where": "3"}, style, [source])[0][0]):
            said = re.sub(r"https?://\S+|a\.example/\S+|\. \. \.|^\d+\. ", lambda m: "" if m[0][0].isdigit() else "U", "".join(t for t, _how in runs))
            assert not re.search(r"[.,;:]\s*[,;:]|\.\s*\.|  |\( | \)|\(\)|^[ .,;:]|None", re.sub(r"ed\.(?=[;,])", "ed", said).replace("n.d.,", "n.d,").replace("n.d.;", "n.d;").replace("Roe, C.,", "Roe, C,").replace("Eds.;", "Eds;")), (n, said)


def test_an_apostrophe_for_whats_left_out_faces_the_right_way():
    from browser.citations import _curly
    assert _curly("Music of the '90s") == "Music of the ’90s" and _curly("Rock 'n' Roll") == "Rock ’n’ Roll"
    assert _curly("'90s Kids") == "’90s Kids"
    assert _curly("On 'Truth' and '84'") == "On ‘Truth’ and ‘84’" and _curly("The 'new' '20s") == "The ‘new’ ’20s"

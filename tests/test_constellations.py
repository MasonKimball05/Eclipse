# Constellations as they're kept (browser/constellations.py): the files, what's added twice, Undo, and what's never let in.

import json

import pytest

from browser import constellations as c

PAGE = {"kind": "web", "title": "A Page", "authors": [], "container": "Site", "url": "https://a.example/page#part"}


def article():
    return {"title": "A Page", "site": "Site", "html": "<p>" + "word " * 400 + "</p>", "words": 400, "text": 2000, "lang": "en"}


@pytest.fixture
def store(data_dir):
    return c.Constellations()


def test_one_is_kept_and_comes_back(store):
    one = store.new("Biology paper", "apa", {"sources": 8, "journal": 3})
    source, fresh = store.add(one, PAGE, article())
    store.quote(one, source, "  Some words.\n\nMore.  ", "12")
    again = c.Constellations()
    back = again.get(one["id"])
    assert fresh and back == one and again.article(back, back["sources"][0])["html"] == article()["html"]
    assert back["quotes"][0]["text"] == "Some words.\n\nMore." and back["sources"][0]["url"] == PAGE["url"]
    assert c.progress(back) == "1 of 8 sources · 0 of 3 from journals · 1 quotation · 1 with something missing"


def test_the_one_used_last_is_where_things_go(store):
    first, second = store.new("First"), store.new("Second")
    assert store.current() is second
    store.use(first)
    assert store.current() is first and c.Constellations().current()["id"] == first["id"]


def test_a_page_added_again_never_loses_what_you_typed(store):
    one = store.new("Paper")
    source, _ = store.add(one, PAGE)
    store.edit(one, source, {"title": "What I Typed", "container": ""})
    same, fresh = store.add(one, {**PAGE, "title": "A Page, Changed", "container": "Site", "date": [2020]}, article())
    assert same is source and not fresh and len(one["sources"]) == 1
    assert (source["title"], source["container"], source["date"]) == ("What I Typed", "", [2020]) and source["offline"]
    # The same article at another address, known by its DOI; and a page known by where it was read
    doi, _ = store.add(one, {"kind": "journal", "title": "J", "doi": "10.1000/ABC"})
    assert store.add(one, {"kind": "journal", "title": "J", "doi": "10.1000/abc", "url": "https://b.example/"})[0] is doi
    own, _ = store.add(one, {**PAGE, "url": "https://c.example/own"}, page="https://c.example/?from=mail")
    assert store.add(one, {**PAGE, "url": ""}, page="https://c.example/?from=mail#x")[0] is own


def test_removing_and_undoing(store):
    one = store.new("Paper")
    source, _ = store.add(one, PAGE, article())
    quote = store.quote(one, source, "Words")
    assert store.quote(one, source, "Words") is quote and len(one["quotes"]) == 1
    undo = store.remove_quote(one, quote)
    assert not one["quotes"]
    undo()
    undo = store.remove_source(one, source)
    assert not one["sources"] and not one["quotes"]
    undo(), undo()
    assert one["sources"] == [source] and one["quotes"] == [quote] and store.article(one, source)
    undo = store.delete(one)
    assert store.get(one["id"]) is None and not list(store.folder.glob("*.json"))
    undo()
    assert store.get(one["id"]) is one and c.Constellations().get(one["id"])["sources"] and store.article(one, source)


def test_what_was_removed_is_gone_the_next_time(store):
    keep, gone = store.new("Keep"), store.new("Gone")
    kept, _ = store.add(keep, PAGE, article())
    other, _ = store.add(keep, {**PAGE, "url": "https://b.example/"}, article())
    store.add(gone, PAGE, article())
    store.remove_source(keep, other)
    store.delete(gone)
    assert [x["id"] for x in c.Constellations().all()] == [keep["id"]]
    assert sorted(p.relative_to(store.folder).as_posix() for p in store.folder.rglob("*") if p.is_file()) == \
        sorted([f"{keep['id']}.json", f"{keep['id']}/{kept['id']}.json"])


def test_a_file_with_anything_in_it_does_no_harm(store, data_dir):
    folder = data_dir / "constellations"
    folder.mkdir(exist_ok=True)
    (folder / "bad1.json").write_text("{")
    (folder / "bad2.json").write_text("[1]")
    (folder / "odd.json").write_text(json.dumps({
        "name": {"a": 1}, "style": "zzz", "assignment": {"sources": -4, "book": True, "notes": 5}, "used": "x",
        "sources": [1, {"id": "../../x"}, {"id": "s1", "title": ["x"], "url": "javascript:alert(1)", "kind": "nope", "date": ["a"]}],
        "quotes": [{"id": "q1", "source": "s1", "text": "fine"}, {"id": "q2", "source": "nobody", "text": "x"}, {"id": "q3", "source": "s1"}]}))
    one = store.get("odd")
    assert [x["id"] for x in store.all()] == ["odd"] and one["name"] == "Constellation" and one["style"] == "mla"
    assert [s["id"] for s in one["sources"]] == ["s1"] and one["sources"][0]["url"] == "" and [q["id"] for q in one["quotes"]] == ["q1"]
    c.progress(one)


def test_only_real_ids_name_a_file():
    assert c.id_in("constellation:abc123") == "abc123"
    assert c.id_in("constellation:../session") == c.id_in("note:abc") == c.id_in("constellation:") == ""


def test_backups_have_them_and_their_tabs():
    from browser import backup
    assert "constellations" in backup.INCLUDED and "constellation_tabs.json" in backup.INCLUDED
    assert "constellation_tabs.json" not in backup.KEEP_IF_MISSING  # (an older backup's restore: none, not today's)


def test_names_and_dates_in_the_boxes_come_back_the_same(qapp):
    from browser.constellation_page import names_from, names_text
    who = [{"family": "King", "given": "Martin Luther", "suffix": "Jr."}, {"family": "van Dam", "given": "A."}, {"family": "Plato"},
           {"literal": "World Health Organization"}, {"literal": "Smith, Jones & Co"}]
    assert names_from(names_text(who)) == who
    assert names_from("\n Doe, Jane \n\nCenters for Disease Control and Prevention") == \
        [{"family": "Doe", "given": "Jane"}, {"literal": "Centers for Disease Control and Prevention"}]


def test_a_note_on_a_source_is_kept(store):
    one = store.new("Paper")
    source, _ = store.add(one, PAGE)
    store.note(one, source, "  Good on method.\nWeak on numbers. ")
    store.edit(one, source, {"title": "Changed"})  # (its details changed: the note's still there)
    store.add(one, {**PAGE, "title": "Again"})
    kept = c.Constellations().get(one["id"])["sources"]
    assert len(kept) == 1 and kept[0]["note"] == "Good on method.\nWeak on numbers." and kept[0]["title"] == "Changed"


def test_numbers_move_for_each_other(store):
    one = store.new("Paper", "ama")
    a, b, d = (store.add(one, {**PAGE, "title": n, "url": f"https://{n}.example/"})[0] for n in "abd")
    order = lambda: "".join(s["title"] for s in c.citations.in_order(one["sources"], "ama"))  # noqa: E731
    assert order() == "abd"
    store.number(one, d, 1)
    assert order() == "dab" and [s["cited"] for s in (d, a, b)] == [1, 2, 3]
    late, _ = store.add(one, {**PAGE, "title": "e", "url": "https://e.example/"})
    assert order() == "dabe"  # (one added since: last)
    store.number(one, d, 3)
    assert c.Constellations().get(one["id"])["style"] == "ama" and order() == "abde" and [s["cited"] for s in c.Constellations().get(one["id"])["sources"]] == [1, 2, 3, 4]


def test_finding_something_in_one(store):
    one = store.new("Paper")
    a, _ = store.add(one, {**PAGE, "title": "Coral reefs", "authors": [{"family": "Müller", "given": "Ana"}], "date": [2019]})
    b, _ = store.add(one, {**PAGE, "title": "Open data", "url": "https://b.example/"})
    store.quote(one, b, "Papers don’t share enough")
    store.note(one, a, "Ask about BLEACHING")
    found = lambda words: c.matching(one, words)["sources"]  # noqa: E731
    assert found("muller coral") == found("bleaching") == found("2019") == {a["id"]}
    assert found("don't share") == {b["id"]} and found("coral share") == set() and found("") == {a["id"], b["id"]}


def test_the_day_its_due_is_read_as_people_write_it():
    import datetime
    from browser import days
    today = datetime.date(2026, 12, 23)
    for typed in ("Jan 15", "January 15th", "15 Jan", "1/15", "1-15", "2027-01-15", "Jan. 15, 2027", "1/15/27", "15 january 2027"):
        assert days.day_in(typed, today) == "2027-01-15", typed
    assert days.day_in("Dec 23", today) == "2026-12-23" and days.day_in("sept 3", today) == "2027-09-03"
    assert days.day_in("Feb 29", today) == "2028-02-29" and days.day_in("dec 1 2026", today) == "2026-12-01"
    for typed in ("", "soon", "Feb 30", "13/45", "2027-02-29", "Friday", "ja 5", "15"):
        assert days.day_in(typed, today) == "", typed
    say = lambda due, **how: c.due_words({"assignment": {"due": due}}, today, **how)  # noqa: E731
    assert say("") == "" and say("2027-01-15") == "Due Jan 15"
    assert say("2027-01-15", long=True) == "Due Friday, Jan 15 · 23 days left"
    assert say("2026-12-23", long=True).endswith("today") and say("2026-12-24", long=True).endswith("tomorrow")
    assert say("2026-12-20", long=True) == "Due Sunday, Dec 20, 2026 · 3 days ago"
    assert c._assignment({"due": "2027-01-15"})["due"] == "2027-01-15" and c._assignment({"due": "<b>"})["due"] == "" == c._assignment({"due": 5})["due"]


def test_short_names_keep_their_capitals():
    import json
    from browser import pubchem
    title = lambda name: pubchem._title(json.dumps({"PropertyTable": {"Properties": [{"Title": name}]}}))  # noqa: E731
    assert [title(n) for n in ("5'-Atp", "Camp", "Camphor", "acetyl CoA", "Palmitic Acid", "Nadh")] == \
        ["5'-ATP", "cAMP", "Camphor", "acetyl CoA", "Palmitic Acid", "NADH"]
    assert pubchem._title("{}") == ""


def test_one_kept_before_due_dates_still_opens(store):
    from browser import constellation_sync
    one = store.new("Old paper", "mla", {"sources": 8})
    path = store.folder / f"{one['id']}.json"
    data = json.loads(path.read_text())
    del data["assignment"]["due"]
    path.write_text(json.dumps(data))
    back = c.Constellations().get(one["id"])
    assert back["assignment"]["due"] == "" and c.due_words(back) == "" and c.progress(back).startswith("0 of 8 sources")
    sent = constellation_sync.clean_item(constellation_sync.KEY + one["id"], data)  # (from an Eclipse without them)
    assert sent["assignment"]["due"] == ""
    del data["assignment"]
    path.write_text(json.dumps(data))
    assert c.Constellations().get(one["id"])["assignment"]["due"] == ""


def test_a_page_is_opened_where_it_says_something():
    assert c.at_words("https://a.example/x", "a well-known fact, twice") == "https://a.example/x#:~:text=a%20well%2Dknown%20fact%2C%20twice"
    long = c.at_words("https://a.example/x#part", "one two three four five six seven eight nine ten")
    assert long == "https://a.example/x#part:~:text=one%20two%20three%20four%20five,six%20seven%20eight%20nine%20ten"


def test_whats_left_to_find():
    from browser.constellations import _checked, left
    asks = lambda has=(), **asked: left(_checked({"name": "P", "assignment": asked, "sources": [{"id": f"s{i}", "kind": k, "title": "T"} for i, k in enumerate(has)]}, "a"))  # noqa: E731
    assert asks(sources=5) == "5 more sources to find" and asks(["web"] * 4, sources=5) == "1 more source to find"
    assert asks(["web", "journal"], sources=5, journal=3) == "3 more sources to find, 2 from journals"
    assert asks(["web"] * 5, sources=5, journal=2) == "2 more journal articles to find" and asks(["web"] * 5, sources=5, book=1) == "1 more book to find"
    assert asks(["web"] * 5, sources=5) == asks() == asks(["web"]) == ""
    assert asks(["web"], sources=4, journal=1, book=1) == "3 more sources to find, 1 from a journal and 1 book"


def test_reminded_three_days_before_the_day_before_and_on_the_day():
    import datetime
    from browser.constellations import _checked, reminder
    one = _checked({"name": "Bees", "assignment": {"due": "2027-01-15"}}, "a")
    said = []
    for day in range(8, 18):
        today = datetime.date(2027, 1, day)
        if words := reminder(one, today):
            said.append((day, words))
            one["told"] = today.isoformat()
    assert said == [(12, "“Bees” is due in 3 days"), (14, "“Bees” is due tomorrow"), (15, "“Bees” is due today")]
    # Eclipse wasn't open that day: as soon as it is
    one["told"] = ""
    assert reminder(one, datetime.date(2027, 1, 13)) == "“Bees” is due in 2 days"
    for change in ({"finished": True}, {"assignment": {"due": "2027-01-15", "quiet": True}}, {"assignment": {}}):
        assert reminder(_checked({"name": "Bees", "assignment": {"due": "2027-01-15"}, **change}, "a"), datetime.date(2027, 1, 14)) == ""


def test_cards_are_synced_and_shared_without_how_well_you_know_them():
    from browser import constellation_share, constellation_sync
    from browser.constellations import _checked
    one = _checked({"name": "Midterm", "kind": "study", "sources": [{"id": "s1", "kind": "web", "title": "T"}],
                    "cards": [{"id": "c1", "front": "Q", "back": "A", "source": "s1", "box": 3, "due": "2027-01-01", "added": 5.0}, {"id": "c2", "front": "", "back": "A"}]}, "a")
    assert [c["id"] for c in one["cards"]] == ["c1"] and one["view"] == "cards"
    key, item = next((k, v) for k, v in constellation_sync.items_of(one).items() if "/c/" in k)
    assert key == "star:a/c/c1" and constellation_sync.clean_item(key, item) == item and item["box"] == 3
    assert constellation_sync.clean_item(key, {"front": "Q"}) is None
    given, _texts = constellation_share.parse({"format": constellation_share.FORMAT, "version": constellation_share.VERSION, "constellation": one})
    card = given["cards"][0]
    assert (card["front"], card["box"], card["due"]) == ("Q", 0, "") and card["source"] == given["sources"][0]["id"] != "s1"

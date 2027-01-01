# Reading what Open Library says of a book (browser/open_library.py), as it answered on 2026-12-26.

import json

from browser import open_library as books

ISBN = {"ISBN:9780312429980": {"title": "Wolf Hall", "authors": [{"name": "Hilary Mantel"}], "publishers": [{"name": "Picador"}], "publish_date": "2010"}}
SEARCH = {"docs": [{"author_name": ["Hilary Mantel"], "title": "Wolf Hall", "editions": {"docs": [
    {"title": "Wolf Hall", "publisher": ["HarperCollins Pub."], "publish_date": ["2009"], "isbn": ["9781554687732"]}]}},
    {"author_name": ["Ann Lee"], "title": "Bees", "editions": {"docs": []}}]}


def test_isbns():
    assert books.isbn_in("978-0-312-42998-0") == books.isbn_in("ISBN: 9780312429980") == "9780312429980"
    assert books.isbn_in("155468773X") == "155468773X"
    for wrong in ("9780312429981", "1554687731", "1234567890123", "10.1000/xyz", "wolf hall", "", "2026-12-26"):
        assert books.isbn_in(wrong) == "", wrong


def test_one_edition():
    found = books.read_isbn(json.dumps(ISBN).encode())
    assert (found["kind"], found["title"], found["publisher"], found["date"]) == ("book", "Wolf Hall", "Picador", [2010])
    assert found["authors"] == [{"family": "Mantel", "given": "Hilary"}]
    for wrong in (b"{}", b"[]", b"", b"null", b'{"a": 3}', b'{"a": {"authors": 3}}', b"[" * 9000):
        assert books.read_isbn(wrong) is None


def test_a_few_to_choose_from():
    first, second = books.read_search(json.dumps(SEARCH).encode())
    assert (first["title"], first["publisher"], first["date"]) == ("Wolf Hall", "HarperCollins Pub.", [2009])
    assert second["title"] == "Bees" and not second["publisher"] and not second["date"]
    for wrong in (b"{}", b"[]", b"", b'{"docs": 3}', b'{"docs": [3]}', b'{"docs": [{"editions": 3}]}'):
        assert books.read_search(wrong) == []


def test_editions_are_only_sent_with_the_key_asked_for(monkeypatch):
    asked = []
    monkeypatch.setattr(books.Books, "__init__", lambda self: None)
    monkeypatch.setattr(books.Books, "_ask", lambda _self, path, given, then: asked.append((path, given)))
    books.Books().search("silent spring", lambda *_a: None)
    assert asked[0][1]["fields"].split(",")[0] == "key"


EDITIONS = {"entries": [
    {"title": "Wolf Hall", "publishers": ["Picador"], "publish_date": "August 31, 2010", "edition_name": "1st ed."},
    {"title": "Wolf Hall", "publishers": ["Fourth Estate"], "publish_date": "2009"}, {"title": "Wolf Hall", "publishers": ["Fourth Estate"], "publish_date": "2009"},
    {"title": "Wolf Hall", "publishers": ["Picador"], "publish_date": "2021", "edition_name": "Second revised edition"}, {"title": "Wolf Hall"}, {"publishers": 3}]}


def test_the_editions_of_one():
    body = {"docs": [{**SEARCH["docs"][0], "key": "/works/OL1W", "edition_count": 3}, {**SEARCH["docs"][1], "key": "/../x", "edition_count": 9}]}
    first, second = books.read_search(json.dumps(body).encode())
    assert (first["work"], first["count"]) == ("/works/OL1W", 3) and (second["work"], second["count"]) == ("", 0)
    some = books.read_editions(json.dumps(EDITIONS).encode(), first)
    assert [(b["publisher"], b["date"], b["edition"]) for b in some] == [("Picador", [2021], "2"), ("Picador", [2010], ""), ("Fourth Estate", [2009], "")]
    assert all(b["authors"] == first["authors"] and b["title"] == "Wolf Hall" for b in some)
    for wrong in (b"{}", b"[]", b"", b"null", b'{"entries": 3}', b'{"entries": [3]}'):
        assert books.read_editions(wrong, first) == []


def test_which_edition():
    for said, n in {"2nd ed.": "2", "Third edition": "3", "12th ed": "12", "4th rev. ed.": "4", "1st ed.": "", "First edition": "", "New ed.": "", "": "", None: "", "Vintage Books ed.": ""}.items():
        assert books.edition_in(said) == n, said

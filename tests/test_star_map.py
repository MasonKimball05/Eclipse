# The star map's sums (browser/star_map.py) and what's kept of it: how alike sources are and why, where the stars go, and
# that one more leaves the rest about where they were.

import json
import math

import pytest

from browser import constellations as c
from browser import star_map

TEXTS = {
    "Base editing": "Base editing changes one letter of DNA. The guide RNA leads the Cas9 enzyme to its target. Guide RNA design decides "
                    "how often the Cas9 enzyme cuts the wrong place. Base editing makes no double-strand break. The guide RNA matters.",
    "Prime editing": "Prime editing writes new DNA at the target. A longer guide RNA carries the template, and the Cas9 enzyme nicks one "
                     "strand. The guide RNA and Cas9 enzyme are joined to another enzyme. Prime editing makes no double-strand break.",
    "Off-target cuts": "Off-target cuts happen where the guide RNA nearly matches. The Cas9 enzyme cuts there too. Counting off-target cuts "
                       "needs the whole genome read. A better guide RNA makes fewer off-target cuts by the Cas9 enzyme.",
    "Oil paint": "Oil paint dries slowly. Painters build up layers of oil paint on canvas, thin layers first. Linseed oil binds the pigment. "
                 "Canvas took over from wood panels, and painters carried canvas rolled up. Pigment and linseed oil are ground together.",
    "Fresco": "Fresco is painted on wet plaster. Painters worked fast, before the plaster dried. The pigment sinks into the plaster. "
              "Painters of fresco had pigment ground in water, never linseed oil. Wet plaster holds the pigment.",
}


def near(titles, quoted=""):
    return star_map.Nearness([(t, quoted, star_map.Words(TEXTS[t]) if t in TEXTS else None) for t in titles])


def test_whats_about_the_same_things_is_near_and_it_says_why():
    titles = list(TEXTS)
    found = near(titles)
    for i, title in enumerate(titles):
        assert (found.nearest(i, 1)[0] < 3) == (i < 3), title
    assert all(found.like[i][j] == 0 for i in range(3) for j in (3, 4))
    why = found.why(0, 1)
    assert "guide RNA" in why and "RNA" not in why and "guide" not in why  # (a pair of words, not each of them again)
    assert "editing" in " ".join(found.about(1)).lower()
    assert all(found.like[i][j] == found.like[j][i] for i in range(5) for j in range(5))


def test_a_title_alone_and_quotations_count():
    found = near(["Base editing", "Oil paint", "Safer base editing with a new guide RNA"])
    assert found.nearest(2) == [0]
    # One word there by chance joins nothing
    assert near(["Base editing", "Oil paint", "Layers of society in Rome"]).nearest(2) == []
    # (a quotation you took says what you were after)
    apart = star_map.Nearness([("One", "", None), ("Two", "", None)])
    alike = star_map.Nearness([("One", "linseed oil on canvas", None), ("Two", "canvas and linseed oil", None)])
    assert not apart.nearest(0) and alike.nearest(0) == [1]


def test_words_as_they_are_in_the_text():
    words = star_map.Words(star_map.plain("<p>Cells &amp; a cell's <b>wall</b></p><p>Cells divide. 1984 10th the and</p>"))
    assert words.count["cell"] == 3 and words.said["cell"] == "Cells"
    assert "wall cell" not in words.count  # (not across from one paragraph to the next)
    assert not {"the", "and", "1984", "10th"} & set(words.count)
    assert star_map.Words("光合作用は植物").count["光合"] == 1  # (no gaps between words)
    assert star_map.plain("<p>a < b</p>")  # (whatever it is, it isn't an error)


def test_nearer_on_the_map_too_and_the_same_every_time():
    found = near(list(TEXTS))
    at = star_map.places(found.like)
    assert at == star_map.places(found.like)
    far = lambda i, j: math.dist(at[i], at[j])  # noqa: E731
    assert max(far(0, 1), far(0, 2), far(1, 2)) < min(far(i, j) for i in range(3) for j in (3, 4))
    xs, ys = [x for x, _ in at], [y for _, y in at]
    assert max(xs) - min(xs) >= max(ys) - min(ys)  # (wider than it's tall, as the page is)


def test_one_more_leaves_the_rest_about_where_they_were():
    titles = list(TEXTS)
    before = star_map.places(near(titles[:4]).like)
    after = star_map.places(near(titles).like, [*before, None])
    size = max(math.dist(a, b) for a in after for b in after)
    assert max(math.dist(a, b) for a, b in zip(before, after)) < size * 0.3
    # Upside down before: it stays so
    turned = [(-x, -y) for x, y in before]
    again = star_map.places(near(titles[:4]).like, turned)
    assert all(math.dist(a, b) < 0.1 for a, b in zip(turned, again))


@pytest.mark.parametrize("count", [0, 1, 2, 3, 70])
def test_however_many_there_are(count):
    at = star_map.places([[0.0] * count for _ in range(count)])
    assert len(at) == count and all(math.isfinite(v) for p in at for v in p)
    assert len({(round(x, 3), round(y, 3)) for x, y in at}) == count
    assert star_map.Nearness([("", "", None)] * count).lines() == []


def test_the_same_source_twice_over_is_no_trouble():
    found = star_map.Nearness([("Base editing", "", star_map.Words(TEXTS["Base editing"]))] * 3)
    assert found.like[0][1] == pytest.approx(1) and len(star_map.places(found.like)) == 3


@pytest.fixture
def store(data_dir):
    return c.Constellations()


def article(title):
    return {"title": title, "site": "", "html": f"<p>{TEXTS[title] * 4}</p>", "words": 200, "text": 1500, "lang": "en"}


def test_whats_kept_of_it(store):
    one = store.new("Paper")
    for title in list(TEXTS)[:3]:
        store.add(one, {"kind": "web", "title": title, "url": f"https://a.example/{len(title)}"}, article(title))
    by_hand, _ = store.add(one, {"kind": "book", "title": "The History of Oil Paint"})
    told = []
    store.changed.connect(told.append)
    sky = store.sky(one)
    assert sky["bare"] == {by_hand["id"]} and set(one["map"]) == {s["id"] for s in one["sources"]} and not told
    # Opened again: each star where it was
    again = c.Constellations()
    back = again.get(one["id"])
    assert back["map"] == one["map"] and back["view"] == "list"
    assert all(math.dist(a, b) < 0.02 for a, b in zip(again.sky(back)["places"], sky["places"]))
    # A text is read once, and its file only written when something's moved
    read, path = [], store.folder / f"{one['id']}.json"
    before = path.stat().st_mtime_ns
    store.article = lambda *which: read.append(which)
    store.sky(one), store.sky(one)
    assert not read and path.stat().st_mtime_ns == before
    # One that's gone leaves no place kept
    store.remove_source(one, by_hand)
    store.sky(one)
    assert by_hand["id"] not in one["map"]


def test_a_file_with_nonsense_in_it(store):
    one = store.new("Paper")
    first, _ = store.add(one, {"kind": "web", "title": "A", "url": "https://a.example/1"})
    second, _ = store.add(one, {"kind": "web", "title": "B", "url": "https://a.example/2"}, led=first["id"])
    path = store.folder / f"{one['id']}.json"
    data = json.loads(path.read_text())
    data.update(view="sideways", map={first["id"]: ["x", 1], second["id"]: [1e9, 0], "gone": [0, 0]})
    data["sources"][0]["led"] = "../nobody"
    path.write_text(json.dumps(data))
    back = c.Constellations().get(one["id"])
    assert back["view"] == "list" and back["map"] == {}
    # (one that's since been removed may still be named: blanked, it'd be a change of this computer's, to send to the others)
    assert [s["led"] for s in back["sources"]] == ["", first["id"]]

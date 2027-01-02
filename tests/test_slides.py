"""A presentation's slides: from an outline, in order, saved as PowerPoint and PDF, synced and shared."""
import io
import re
import json
import time
import xml.etree.ElementTree as ET
import zipfile

import pytest
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QImage, QPainter

from browser import constellation_helper, constellation_share, constellation_sync, constellations, pptx, slide_view, slides, storage

GOOGLE = """Budget: $4,000
Slide 1: Title - An AI Lab
Spring 2027

Slide 2: Why now
\u25cf Most use it weekly
    \u25cb few were shown how
\u25cf Employers ask for it
Speaker notes: Start with the survey.
Then pause.

**Slide 3 (The ask): One room, one year**
"""


@pytest.fixture
def store(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "data_dir", lambda: tmp_path)
    return constellations.Constellations()


def talk(store, text=GOOGLE):
    one = store.new("Pitch", kind="talk")
    store.add_slides(one, slides.read(text)[0])
    return one


def titles(one):
    return [s["title"] for s in slides.in_order(one["slides"])]


def test_an_outline_from_a_google_doc():
    some, before = slides.read(GOOGLE)
    assert [s["title"] for s in some] == ["An AI Lab", "Why now", "One room, one year"] and before == "Budget: $4,000"
    assert [s["layout"] for s in some] == ["title", "points", "line"]
    assert slides.points(some[1]["body"]) == [(0, "Most use it weekly"), (1, "few were shown how"), (0, "Employers ask for it")]
    assert some[1]["notes"] == "Start with the survey.\nThen pause."


@pytest.mark.parametrize("text, want", [
    ("# A\nme\n\n## B\n- **x**\n- [y](https://a.example)", ["A", "B"]), ("A\n\nB\n- x\n- y", ["A", "B"]), ("A\n---\nB\n- x\n\n- y", ["A", "B"]),
    ("A\r\n\r\nB\r\n1. x\r\n2. y", ["A", "B"]), ("", []), ("\n \n---\n", []), ("Slide 1:\n- only a point", ["only a point"])])
def test_other_outlines(text, want):
    some, _before = slides.read(text)
    assert [s["title"] for s in some] == want
    if len(want) == 2:
        assert slides.points(some[1]["body"]) == [(0, "x"), (0, "y")]


def test_too_many_points_go_on_another_slide():
    some, _ = slides.read("Slide 1: Lots\n" + "\n".join(f"- point {n}" for n in range(20)) + "\nNotes: once")
    assert [len(slides.points(s["body"])) for s in some] == [8, 8, 4] and [s["notes"] for s in some] == ["once", "", ""]
    assert some[1]["title"] == "Lots (continued)"


def test_the_outline_it_gives_makes_the_same_slides():
    some, _ = slides.read(GOOGLE)
    again, _ = slides.read(slides.outline(some))
    assert again == some


def test_who_claude_cites_by_tag():
    some, _ = slides.read("Slide 1: A\n- b\nFrom: [@2, @9]", {"@1": "one", "@2": "two"})
    assert some[0]["cites"] == ["two"] and "From" not in some[0]["body"]
    some, _ = slides.read("Slide 1: Why [@1]\n- Most use it weekly [@2, @1].\nNotes: As she says [@1], it's so.\nFrom: [@2]", {"@1": "one", "@2": "two"})
    assert some == [{"layout": "points", "title": "Why", "body": "Most use it weekly.", "notes": "As she says, it's so.", "cites": ["one", "two"]}]


def test_put_between_moved_and_taken_out(store):
    one = talk(store)
    store.add_slides(one, [{"title": "x"}, {"title": "y"}], 0)
    assert titles(one) == ["An AI Lab", "x", "y", "Why now", "One room, one year"]
    store.add_slides(one, [{"title": "first"}], -1)
    assert titles(one)[0] == "first"
    store.move_slide(one, slides.in_order(one["slides"])[0], 3)
    assert titles(one) == ["An AI Lab", "x", "first", "y", "Why now", "One room, one year"]
    store.move_slide(one, slides.in_order(one["slides"])[-1], 0)
    assert titles(one)[0] == "One room, one year"
    undo = store.remove_slides(one, slides.in_order(one["slides"])[1:3])
    assert len(one["slides"]) == 4
    undo()
    assert titles(one)[:3] == ["One room, one year", "An AI Lab", "x"]
    for _ in range(80):  # (always just after the first: the numbers run out between two)
        store.add_slides(one, [{"title": "z"}], 0)
    assert titles(one)[0] == "One room, one year" and titles(one)[81] == "An AI Lab"


def test_what_is_in_the_file_is_checked(store):
    one = talk(store)
    path = store.folder / f"{one['id']}.json"
    data = json.loads(path.read_text())
    data["look"] = "nope"
    data["slides"][0].update(at="x", layout=3, title=None, body=["a"], cites="no", picture="../../x", later=1)
    data["slides"].append("what")
    path.write_text(json.dumps(data))
    again = constellations.Constellations().get(one["id"])
    first = next(s for s in again["slides"] if s["id"] == data["slides"][0]["id"])
    assert first == {"id": first["id"], "at": 0.0, "layout": "points", "title": "", "body": "", "notes": "", "cites": [], "picture": "", "as": {}, "added": first["added"], "later": 1}
    assert again["look"] == slides.FIRST and len(again["slides"]) == 3


def test_what_is_said_about_it(store):
    one = store.new("Pitch", kind="talk", assignment={"due": "2027-01-15"})
    assert constellations.progress(one) == "No slides yet" and constellations.due_words(one).startswith("Presenting ")
    store.add_slides(one, [{"title": "A", "notes": "word " * 390}, {"title": "B"}])
    assert constellations.progress(one) == "2 slides · about 3 min"
    assert constellations.matching(one, "word")["slides"] == {one["slides"][0]["id"]}


def picture(folder, name="Room.png"):
    image = QImage(300, 200, QImage.Format.Format_RGB32)
    image.fill(QColor("#cc9966"))
    folder.mkdir(parents=True, exist_ok=True)
    assert image.save(str(folder / name))


def with_everything(store):
    one = talk(store)
    source, _ = store.add(one, {"title": "Symbolic Action", "kind": "book", "authors": [{"family": "Burke", "given": "Kenneth"}], "date": [1966]})
    picture(store.document_folder(one, "pic1"))
    store.add_document(one, "pic1", "Room.png", 10)
    some = slides.in_order(one["slides"])
    some[1].update(cites=[source["id"], "gone"], picture="pic1", title="Us & <them> \x07\ud800")
    return one, source


def test_powerpoint_and_pdf(store):
    one, _source = with_everything(store)
    deck = slide_view.Deck(store, one)
    assert len(deck) == 4 and deck.own == 3 and "Burke" in deck.slides[3]["body"]
    archive = zipfile.ZipFile(io.BytesIO(pptx.whole(deck)))
    assert archive.testzip() is None
    names = set(archive.namelist())
    for name in names:
        if name.endswith((".xml", ".rels")):
            ET.fromstring(archive.read(name))
    # Everything that's pointed to is there, and everything there has its kind said
    for name in names:
        if name.endswith(".rels"):
            base = name.replace("_rels/", "").rsplit("/", 1)[0] if "/" in name.replace("_rels/", "") else ""
            for link in ET.fromstring(archive.read(name)):
                parts = [p for p in base.split("/") if p]
                for step in link.get("Target").split("/"):
                    parts = parts[:-1] if step == ".." else [*parts, step]
                assert "/".join(parts) in names, (name, link.get("Target"))
    said = {o.get("PartName") for o in ET.fromstring(archive.read("[Content_Types].xml")) if o.get("PartName")}
    assert {f"/{n}" for n in names if n.endswith(".xml") and n != "[Content_Types].xml"} == said
    second = archive.read("ppt/slides/slide2.xml").decode()
    assert "Us &amp; &lt;them&gt; " in second and "r:embed" in second and "Burke" in second
    assert "Start with the survey." in archive.read("ppt/notesSlides/notesSlide2.xml").decode()
    made = slide_view.pdf(deck)
    assert made.startswith(b"%PDF") and made.count(b"/Type /Page\n") == 4


def test_every_layout_and_look_draws(qapp):
    for look in slides.LOOKS:
        for kind in slides.LAYOUTS:
            for title, body in (("", ""), ("A title " * 30, "a point that is long\n  and under it\n" * 40), ("مرحبا", "日本語" * 100)):
                image = QImage(320, 180, QImage.Format.Format_RGB32)
                p = QPainter(image)
                p.scale(0.25, 0.25)
                slide = slides.checked({"id": "a", "layout": kind, "title": title, "body": body})
                slide_view.draw(p, slide, slides.look({"look": look}))
                p.end()
                assert image.pixelColor(2, 2).name() == slides.look({"look": look})["bg"]
                if not title:
                    assert slide_view.readable(slide)
    assert not slide_view.readable(slides.checked({"id": "a", "title": "x", "body": "a point that is long\n" * 14}))


def test_the_looks_can_be_read():
    def light(color):
        parts = [c / 12.92 if (c := v / 255) <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for v in QColor(color).getRgb()[:3]]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    for _name, bg, *others in slides.LOOKS.values():
        for color in others:
            high, low = sorted((light(bg), light(color)), reverse=True)
            assert (high + 0.05) / (low + 0.05) >= 4.5, (bg, color)


def test_on_the_other_computer(store):
    one, source = with_everything(store)
    items = constellation_sync.items_of(one)
    key = constellation_sync.KEY + one["id"]
    assert items[key]["look"] == "night" and sum("/t/" in k for k in items) == 3
    for k, data in items.items():
        assert constellation_sync.clean_item(k, json.loads(json.dumps(data))) == data, k
    paper = constellation_sync.items_of(store.new("Paper"))
    assert all("look" not in data for data in paper.values())  # (or every one would seem changed)


def test_sent_to_someone(store, tmp_path):
    one, source = with_everything(store)
    one["look"] = "sand"
    what, texts = constellation_share.gathered(store, one)
    constellation_share.write(tmp_path / "x", what, texts)
    back, _ = constellation_share.read(tmp_path / "x")
    assert titles(back)[0] == "An AI Lab" and back["look"] == "sand" and back["kind"] == "talk"
    second = slides.in_order(back["slides"])[1]
    assert second["cites"] == [back["sources"][0]["id"]] and second["picture"] == ""
    assert constellation_share.summary(back) == "1 source and 3 slides"
    what, _texts = constellation_share.gathered(store, one, {source["id"]})
    assert source["id"] not in json.dumps(what)


def test_what_claude_is_told(store):
    one = talk(store)
    text, _tags = constellation_helper.prompt(one, [], {}, "Is it clear?")
    assert "a presentation" in text and "Slide 2: Why now" in text and "Start with the survey." in text
    text, _tags = constellation_helper.prompt(one, [], {}, "x", more=("THE OUTLINE",))
    assert "THE OUTLINE" in text and "Slide 2: Why now" not in text
    assert "presentation" not in constellation_helper.prompt(store.new("P"), [], {}, "x")[0]


def test_a_long_one_is_quick(store):
    one = talk(store, "\n".join(f"Slide {n}: Number {n}\n- a point\n- another\nNotes: words to say" for n in range(1, 301)))
    assert len(one["slides"]) == 300 and store.add_slides(one, [{"title": "more"}]) == []
    start = time.monotonic()
    image = QImage(144, 81, QImage.Format.Format_RGB32)
    deck = slide_view.Deck(store, one)
    p = QPainter(image)
    for i in range(20):
        deck.paint(p, i, QRectF(0, 0, 144, 81))
    p.end()
    assert time.monotonic() - start < 1.0


def test_bold_and_italic_words():
    assert slides.marks("a **b** and *c*, ***d***") == [("a ", False, False), ("b", True, False), (" and ", False, False), ("c", False, True), (", ", False, False), ("d", True, True)]
    for plain in ("5 * 3 * 2", "a*b*c", "**", "* not one", "**open"):
        assert slides.marks(plain) == [(plain, False, False)]
    some, _ = slides.read("Slide 1: A **big** day\n- **All of it**\n- **Cost:** $4\n- __this__ too")
    assert some[0]["title"] == "A big day" and some[0]["body"] == "All of it\n**Cost:** $4\n**this** too"
    assert slides.read(slides.outline(some))[0] == some
    from browser.slides_page import starred
    assert starred("one\n  two", 2) == "**one**\n  **two**" and starred("**one**\n  **two**", 2) == "one\n  two"
    assert starred("*one*", 2) == "***one***" and starred("***one***", 1) == "**one**" and starred("- one", 1) == "- *one*"


def test_how_a_slide_looks_is_in_the_file(store):
    one = talk(store)
    one["face"] = "Georgia"
    slide = slides.in_order(one["slides"])[1]
    slide.update({"as": {"title": 32, "text": 24, "align": "center", "spacing": 1.5, "bullets": "number"}, "body": "One **big** thing\n  under\nTwo"})
    store.save(one)
    again = constellations.Constellations().get(one["id"])
    assert again["face"] == "Georgia" and slides.in_order(again["slides"])[1]["as"] == slide["as"]
    archive = zipfile.ZipFile(io.BytesIO(pptx.whole(slide_view.Deck(store, one))))
    xml = archive.read("ppt/slides/slide2.xml").decode()
    ET.fromstring(xml)
    assert 'sz="3200"' in xml and 'sz="2400"' in xml and 'algn="ctr"' in xml and 'type="arabicPeriod"' in xml and 'type="alphaLcPeriod"' in xml
    assert 'typeface="Georgia"' in xml and "Georgia" in archive.read("ppt/theme/theme1.xml").decode() and "Helvetica" not in archive.read("ppt/theme/theme1.xml").decode()
    big = next(run for run in xml.split("<a:r>") if "<a:t>big</a:t>" in run)
    assert 'b="1"' in big and "**" not in xml
    # Wrong ones are left out, and it goes to your other computer and in a shared file
    assert slides.looks({"title": "9", "text": 9999, "align": "up", "spacing": True, "bullets": 3, "x": 1}) == {} == slides.looks("no") and slides.looks({"align": "left"}) == {}
    items = constellation_sync.items_of(one)
    assert items[constellation_sync.KEY + one["id"]]["face"] == "Georgia"
    assert all(constellation_sync.clean_item(k, json.loads(json.dumps(v))) == v for k, v in items.items())
    what, _texts = constellation_share.gathered(store, one)
    assert what["face"] == "Georgia" and any(s["as"] == slide["as"] for s in what["slides"])


def test_every_way_a_slide_can_look_draws(qapp):
    for kind in slides.LAYOUTS:
        for align in slides.ALIGNS:
            for bullets in slides.BULLETS:
                slide = slides.checked({"id": "a", "layout": kind, "title": "A *title*", "body": "one **and** 😀 *more*\n  under\ntwo", "as": {"align": align, "bullets": bullets, "spacing": 1.25, "text": 28}})
                image = QImage(320, 180, QImage.Format.Format_RGB32)
                p = QPainter(image)
                p.scale(0.25, 0.25)
                slide_view.draw(p, slide, slides.look({"look": "night"}), face="Georgia")
                p.end()
                for x, _y, words, _what in slide_view.laid(slide):
                    assert all(-1 <= inside and inside + row.naturalTextWidth() <= words.wide + 2 for _l, row, inside, *_rest in words.rows)
    small = slides.checked({"id": "a", "title": "x", "body": "y", "as": {"text": 16}})
    assert not slide_view.readable(small) and slide_view.readable({**small, "as": {"text": 24}})


def test_a_picture_has_room_however_long_the_title(store):
    one, _source = with_everything(store)
    for layout in slides.LAYOUTS:
        store.add_slides(one, [{"title": "A very long title " * 16, "body": "words " * 400, "layout": layout, "picture": "pic1", "as": {"title": 120}}])
    archive = zipfile.ZipFile(io.BytesIO(pptx.whole(slide_view.Deck(store, one))))
    sizes = [int(n) for name in archive.namelist() if name.startswith("ppt/slides/slide") for n in re.findall(r'<a:ext cx="(-?\d+)" cy="-?\d+"', archive.read(name).decode())
             + re.findall(r'<a:ext cx="-?\d+" cy="(-?\d+)"', archive.read(name).decode())]
    assert sizes and min(sizes) >= 0  # (PowerPoint says a file with one below nothing is damaged)
    for slide in one["slides"][-len(slides.LAYOUTS):]:
        if slide_view.shows_picture(slide):
            room = slide_view.picture_room(slide, slide_view.laid(slide, True))
            assert room.height() >= 150 and room.bottom() <= slide_view.TALL

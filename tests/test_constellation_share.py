"""A Constellation as a file: what goes, what comes back, and what a bad one can't do."""
import json
import zlib

import pytest

from browser import constellation_share as share
from browser import constellations, star_map
from browser.constellations import Constellations, _checked
from browser.refused import Refused

WATER, ARROWED = "O 0 0 0 - 0|", "O 0 0 0 - 0;C 1 0 0 - 0|0 1 single|a0 b0"
SIDE = [{"n": 2, "title": "Water", "mol": WATER, "cid": 962}]
ARTICLE = {"title": "Sharing Data", "byline": "H. P.", "site": "Example", "words": 500, "text": 3000, "lang": "en",
           "html": '<div><p>It “works” &amp; it\'s <a href="https://a.example/?x=1&amp;y=2">here</a>.<br>H<sub>2</sub>O</p></div>'
                   '<section data-page="2"><h6>Page 2</h6><p>More</p></section>'}


@pytest.fixture
def store(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(constellations.storage, "data_dir", lambda: tmp_path)
    return Constellations()


def full(store, kind="biochem"):
    one = store.new("Energy / in the cell", "apa", {"sources": 4, "notes": "Five pages."}, kind, repo="/Users/someone/secret-folder")
    first, _ = store.add(one, {"kind": "journal", "title": "Sharing", "url": "https://a.example/1", "doi": "10.1000/x", "date": [2007, 3, 21],
                               "authors": [{"family": "Piwowar", "given": "H."}]}, ARTICLE, page="https://library.example/session-token")
    second, _ = store.add(one, {"title": "Second", "url": "https://b.example/2"}, led=first["id"])
    first["short"] = "J Sharing"
    store.note(one, first, "Good <b>method</b> & all")
    store.number(one, second, 1)
    store.quote(one, first, "It “works” & it's here", "91")
    one["map"] = {first["id"]: [0.5, 0.25], second["id"]: [-0.5, 1]}
    one.update(folders=["/Users/someone/looked-in"], asked=[{"question": "asked-this", "answer": "a", "at": 0.0, "tags": {}, "quotes": {}}])
    store.add_molecule(one, "Water", WATER, 962)
    store.add_reaction(one, title="Nothing much", left=SIDE, right=SIDE, both=True, over="enzyme", under="", ph=7.4, note="Why")
    store.add_piece(one, {"text": "def f():\n\treturn '<b>'\n", "title": "~/private-folder/x.py", "file": "x.py", "url": "", "license": "MIT"})
    store.save(one)
    return one


def sent(store, one, path, without=()):
    share.write(path, *share.gathered(store, one, without))
    return path


def without_ids(one):
    """What it is, whatever its parts are called."""
    names = {e["id"]: f"{name}{n}" for name in share.MOST for n, e in enumerate(one[name])}
    return {**{k: one[k] for k in share.WHOLE if k != "created"}, "map": {names[k]: v for k, v in one["map"].items()},
            **{name: [{**share.part(which, e), **({"source": names[e["source"]]} if which == "q" else {}),
                       **({"led": names.get(e["led"], ""), "page": ""} if which == "s" else {}),
                       **({"title": "x.py"} if which == "p" else {})} for e in one[name]] for which, name in share.LISTS.items()}}


def test_it_comes_back_the_same_as_one_of_its_own(store, tmp_path):
    one = full(store)
    path = sent(store, one, tmp_path / f"It{share.SUFFIX}")
    whole = zlib.decompress(path.read_bytes(), 31).decode()
    for word in ("secret-folder", "looked-in", "asked-this", "session-token", "private-folder", "placed", '"held"'):
        assert word not in whole, word
    back, texts = share.read(path)
    assert back["id"] != one["id"] and store.get(back["id"]) is None and back["repo"] == "" and back["folders"] == back["asked"] == []
    share.put_in(store, back, texts)
    assert not (store.folder / back["id"]).exists()  # (closed now, it'd be cleared away)
    share.add(store, back)
    assert without_ids(back) == without_ids(one)
    theirs = {e["id"] for name in share.MOST for e in one[name]}
    assert not theirs & {e["id"] for name in share.MOST for e in back[name]}
    source = back["sources"][0]
    assert (source["note"], source["short"], source["cited"]) == ("Good <b>method</b> & all", "J Sharing", 2)
    assert source["offline"] and store.article(back, source) == ARTICLE and source["hash"] == source["held"] == one["sources"][0]["hash"]
    assert store.code(back, back["pieces"][0]) == "def f():\n\treturn '<b>'\n" and back["pieces"][0]["count"] == 2
    assert _checked(json.loads(json.dumps(back)), back["id"]) == back  # (it's kept as it is)
    assert share.summary(back) == "2 sources, 1 quotation, 1 piece of code, 1 molecule and 1 reaction"


@pytest.mark.parametrize("kind", list(constellations.KINDS))
def test_every_kind(store, tmp_path, kind):
    one = store.new("X", kind=kind)
    back, texts = share.read(sent(store, one, tmp_path / "x"))
    assert back["kind"] == kind and not texts and share.summary(back) == "nothing in it yet"


def test_arrows_go_too(store, tmp_path):
    from browser.molecule import unpack
    assert unpack(ARROWED)["arrows"]
    one = store.new("X", kind="biochem")
    store.add_molecule(one, "M", ARROWED)
    assert share.read(sent(store, one, tmp_path / "x"))[0]["molecules"][0]["mol"] == ARROWED


def test_what_is_private_can_stay(store, tmp_path):
    one = full(store)
    piece, _ = store.add_piece(one, {"text": "x", "title": "me/hidden", "file": "y.py", "url": "https://github.com/me/hidden/y.py", "private": True})
    from browser import page_index
    settings = {page_index.SKIP_SETTING: ["a.example"]}
    sources, pieces = share.from_excluded(one, settings)
    assert sources == {one["sources"][0]["id"]} and not pieces
    path = sent(store, one, tmp_path / "x", sources | {piece["id"]})
    assert "me/hidden" not in zlib.decompress(path.read_bytes(), 31).decode()
    back, texts = share.read(path)
    assert [s["title"] for s in back["sources"]] == ["Second"] and back["sources"][0]["led"] == "" and not back["quotes"] and len(back["pieces"]) == 1
    # And coming in: nothing's kept from a site you've excluded
    back, texts = share.read(sent(store, one, tmp_path / "x"))
    assert share.without_sites(back, texts, settings) == 1
    assert len(back["sources"]) == 1 and not back["quotes"] and len(back["map"]) == 1 and len(texts) == 2


def packed(tmp_path, data):
    path = tmp_path / "bad"
    path.write_bytes(zlib.compress(data if isinstance(data, bytes) else json.dumps(data).encode(), 6, 31))
    return path


def test_nothing_in_a_file_is_trusted(store, tmp_path):
    bad = {"format": share.FORMAT, "version": 1, "constellation": {
        "kind": "code", "name": "‮Evil\x00 name" + "x" * 500, "style": "neon", "sign": "../x", "repo": "/etc", "folders": ["/"], "view": "files", "asked": [{"question": "q", "answer": "a"}],
        "used": 9e99, "created": "soon", "assignment": {"notes": 5, "sources": -4},
        "sources": [{"id": "../../up", "title": "bad id"}, {"id": "a", "title": "One", "url": "javascript:alert(1)", "page": "https://t.example/", "offline": True, "hash": "f" * 64, "held": "f" * 64, "led": "gone", "leaves": 10 ** 30, "added": 9e99},
                    {"id": "a", "title": "Two"}, {"title": "no id"}, "junk"],
        "quotes": [{"id": "q", "source": "nowhere", "text": "x"}, {"id": "r", "source": "a", "text": "y" * 100_000}],
        "pieces": [{"id": "p", "title": "t", "placed": {"file": "/etc/passwd"}, "url": "file:///etc/passwd", "count": 10 ** 20}],
        "molecules": [{"id": "m", "mol": "nonsense"}], "reactions": [{"id": "r", "left": [], "right": []}], "map": {"a": [1e9, 0]}},
        "texts": {"s/a": {"html": '<p onclick="x()">Hi<script>bad()</script><img src="https://t.example/seen.png"><meta http-equiv="refresh" content="0;url=https://t.example/">'
                                  '<a href="javascript:x()">j</a><a href="https://ok.example/&quot;onx=" target=x>k</a></main><svg><style>*{}</style><p>in</p></svg><b>open', "extra": [1], "title": 7},
                  "s/../x": {"html": "x"}, "p/p": {"code": 5}}}
    one, texts = share.read(packed(tmp_path, bad))
    assert (one["repo"], one["folders"], one["asked"], one["view"], one["style"], one["map"]) == ("", [], [], "list", "mla", {})
    assert len(one["name"]) <= 120 and one["name"].isprintable() and one["sign"] in constellations.star_signs.SIGNS and one["assignment"]["sources"] == 0
    source, = one["sources"]
    assert source["title"] == "One" and source["url"] == source["page"] == source["led"] == source["hash"] == "" and not source["offline"]
    assert source["leaves"] == 100_000 and source["added"] <= one["used"] < 9e10
    assert len(one["quotes"]) == 1 and len(one["quotes"][0]["text"]) == constellations.MAX_QUOTE and one["quotes"][0]["source"] == source["id"]
    assert one["pieces"][0]["placed"] == {} and one["pieces"][0]["url"] == "" and one["pieces"][0]["count"] == 0
    assert one["molecules"] == one["reactions"] == []
    assert list(texts) == [source["id"]]
    assert texts[source["id"]]["html"] == '<p>Hij<a href="https://ok.example/&quot;onx=">k</a><b>open</b></p>' and texts[source["id"]]["title"] == "7"
    share.put_in(store, one, texts)
    assert {p.name for p in tmp_path.rglob("*.json")} == {f"{source['id']}.json"}


@pytest.mark.parametrize("data, says", [
    (b"not json", share.NOT_ONE), ([], share.NOT_ONE), ({}, share.NOT_ONE), ({"format": share.FORMAT}, share.NOT_ONE),
    ({"format": share.FORMAT, "version": 2, "constellation": {}}, share.LATER), ({"format": share.FORMAT, "version": True, "constellation": {}}, share.NOT_ONE),
    ({"format": share.FORMAT, "version": 1, "constellation": {"kind": "opera"}}, share.LATER),
    ({"format": share.FORMAT, "version": 1, "constellation": {"kind": "paper", "sources": {}}}, share.NOT_ONE),
    ({"format": share.FORMAT, "version": 1, "constellation": {"kind": "paper", "quotes": [0] * 5001}}, share.NOT_ONE),
    (b"[" * 200_000, share.NOT_ONE), (b'{"a": ' + b"9" * 10_000 + b"}", share.NOT_ONE)])
def test_what_is_not_one_says_so(qapp, tmp_path, data, says):
    with pytest.raises(Refused) as why:
        share.read(packed(tmp_path, data))
    assert str(why.value) == says


def test_a_file_that_unpacks_to_too_much_is_stopped(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(share, "UNPACKED", 1_000_000)
    with pytest.raises(Refused, match="too big"):
        share.read(packed(tmp_path, b" " * 50_000_000))
    path = packed(tmp_path, b"{}")
    path.write_bytes(path.read_bytes()[:-6])  # (cut short)
    with pytest.raises(Refused, match="damaged"):
        share.read(path)
    with pytest.raises(Refused):
        share.read(tmp_path / "nowhere")


def test_nothing_is_left_behind_when_it_cannot_be_written(store, tmp_path, monkeypatch):
    one = full(store)
    back, texts = share.read(sent(store, one, tmp_path / "x"))
    monkeypatch.setattr(constellations.storage, "write_json", lambda *a, **k: (_ for _ in ()).throw(OSError()))
    with pytest.raises(Refused):
        share.put_in(store, back, texts)
    assert not list(store.folder.glob(f"{back['id']}*")) and store.get(back["id"]) is None
    with pytest.raises(Refused):
        sent(store, one, tmp_path / "no folder" / "x")


def test_closed_before_it_was_all_there_it_goes(store, tmp_path):
    back, texts = share.read(sent(store, full(store), tmp_path / "x"))
    share.put_in(store, back, texts)
    assert list(store.folder.glob(f"{back['id']}*"))
    Constellations().all()
    assert not list(store.folder.glob(f"{back['id']}*"))


def test_texts_that_are_not_here_are_counted(store, tmp_path):
    one = full(store)
    what, texts = share.gathered(store, one)
    store.text_file(one, one["pieces"][0]).unlink()
    assert share.write(tmp_path / "x", what, texts) == 1
    import shutil
    shutil.rmtree(store.folder / one["id"])  # (all of them still to come, from your other computer)
    assert share.write(tmp_path / "x", what, texts) == len(texts)
    store.delete(one)
    with pytest.raises(Refused, match="any more"):
        share.write(tmp_path / "y", what, texts)


def test_odd_words_and_numbers(qapp, tmp_path):
    head = {"format": share.FORMAT, "version": 1}
    source = {"id": "a", "title": "Half \ud800 one", "added": float("nan")}
    one, texts = share.read(packed(tmp_path, {**head, "constellation": {"kind": "paper", "name": "\udfffX", "sources": [source]}, "texts": {"s/a": {"html": "<p>\ud800x</p>"}}}))
    json.dumps([one, texts], ensure_ascii=False, allow_nan=False).encode()
    for strange in ({"style": {}}, {"sources": [{"id": "a", "kind": []}]}):
        with pytest.raises(Refused, match="damaged"):
            share.read(packed(tmp_path, {**head, "constellation": {"kind": "paper", **strange}}))


def test_molecules_that_take_too_long_are_refused(qapp, tmp_path, monkeypatch):
    data = {"format": share.FORMAT, "version": 1, "constellation": {"kind": "biochem", "molecules": [{"id": "m", "mol": WATER}]}}
    assert share.read(packed(tmp_path, data))[0]["molecules"]
    monkeypatch.setattr(share, "SECONDS", -1)
    side = {"n": 1, "title": "Odd", "mol": WATER}
    acted = {**data, "constellation": {"kind": "biochem", "reactions": [{"id": "r", "left": [side], "right": [side], "ph": 7.0}]}}
    with pytest.raises(Refused, match="too long"):
        share.read(packed(tmp_path, acted))
    with pytest.raises(Refused, match="too long"):
        share.read(packed(tmp_path, data))
    monkeypatch.setattr(share, "ATOMS", 0)
    with pytest.raises(Refused, match="more molecules"):
        share.read(packed(tmp_path, data))


def test_a_picture_is_the_kind_chosen(tmp_path):
    from browser.constellation_pdf import picked
    at, png, pdf = str(tmp_path / "Water"), "Picture (*.png)", "PDF (*.pdf)"
    assert picked(("", "")) == "" and picked((at + ".png", png)) == at + ".png" and picked((at + ".PDF", pdf)) == at + ".PDF"
    assert picked((at + ".png", pdf)) == at + ".pdf" and picked((at + ".pdf", png)) == at + ".png" and picked((at, pdf)) == at + ".pdf"
    (tmp_path / "Water.pdf").touch()
    assert picked((at + ".png", pdf)) == at + " 2.pdf" and picked((at + ".pdf", "")) == at + ".pdf"


def test_an_almost_upright_molecule_is_its_usual_size(qapp):
    from browser import constellation_pdf, molecule, molecule_view
    for across in (0, 0.012, 0.018, 0.03, 0.2):
        on = constellation_pdf.sized(molecule.unpack(f"C 0 0 0 - 0;C {across} 1 0 - 0;O 0 2 0 - 0|0 1 single;1 2 single"))
        assert on._fit()[0] > molecule_view.LENGTH * 0.85, across


def test_words_are_the_same_after(qapp):
    assert star_map.plain(share.plain(ARTICLE["html"])) == star_map.plain(ARTICLE["html"]) and share.plain(ARTICLE["html"]) == ARTICLE["html"]


def test_the_file_type_is_the_same_everywhere():
    import sys
    sys.path.insert(0, "tools")
    from browser import app
    import build_app
    said = build_app.info_plist()
    assert share.SUFFIX in app.OWN_FILES
    assert share.SUFFIX[1:] in [e for t in said["UTExportedTypeDeclarations"] for e in t["UTTypeTagSpecification"]["public.filename-extension"]]
    assert {t["UTTypeIdentifier"] for t in said["UTExportedTypeDeclarations"]} <= {i for t in said["CFBundleDocumentTypes"] for i in t["LSItemContentTypes"]}


def test_a_shared_file_on_the_command_line(tmp_path):
    from browser.app import _links
    path = tmp_path / f"My paper{share.SUFFIX}"
    path.write_bytes(b"")
    assert _links([str(path), str(path) + "x", "nowhere" + share.SUFFIX]) == [f"file://{'/' if path.drive else ''}{path.as_posix()}"]

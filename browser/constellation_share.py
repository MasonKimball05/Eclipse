# A Constellation as a file (.eclipse-constellation): what you send someone, who opens the whole of it in Eclipse. JSON, packed
# small: {"format", "version", "constellation": what it is, "texts": {"s/<source>": an article, "p/<piece>": its code}}.
#
# What goes is a list of what's let in, as it is for Sync (constellation_sync.py), whose parts these are. Never which folder its repo's in or
# the ones looked in, where a page was read (its own address goes), or what you've asked Claude. Asked about first, for a PDF too: code from
# your own files or a repo that may be private (only GitHub can say), and pages from sites you've since excluded.
#
# One you're sent could say anything, so nothing in it is trusted: sizes and counts have limits (unpacked too), every part is read
# the way Eclipse's own files are, texts are made again out of a short list of tags, and it's added as a new one, with ids of its own.
# Pictures in a text aren't kept: opening it would ask some site for them, and say that you had.

import contextlib
import html
import json
import re
import shutil
import sys
import time
import zlib
from html.parser import HTMLParser
from pathlib import Path

from PyQt6.QtCore import QPoint, QRect, QSize, QStandardPaths, Qt, QUrl
from PyQt6.QtWidgets import QFileDialog

from . import brand, constellations, macos, prompts, slides, storage
from .code_find import LARGEST as MOST_CODE
from .constellation_sync import LISTS, WHOLE, clean_text, part, whole_of
from .models import new_id
from .molecule import unpack
from .page_actions import safe_filename
from .page_index import matches_site, skipped_sites
from .refused import Refused

SUFFIX = ".eclipse-constellation"
FORMAT, VERSION = "eclipse-constellation", 1
PACKED, UNPACKED = 60_000_000, 150_000_000  # (bytes)
MOST = {"sources": 500, "quotes": 5000, "pieces": 2000, "molecules": 500, "reactions": 500, "cards": 1000, "slides": slides.MOST}
ATOMS, SECONDS = 50_000, 3  # (in all its molecules; and to work out what there is to say about them)
SAYS = {"sources": "source", "quotes": "quotation", "pieces": "piece of code", "molecules": "molecule", "reactions": "reaction", "cards": "flashcard", "slides": "slide"}
ARTICLE = ("title", "byline", "site", "html", "words", "text", "lang")
NOT_ONE = "That isn't a Constellation, or it's damaged"
LATER = f"That was made by a newer {brand.NAME}. Update this one, then open it again"


def counted(number, what) -> str:
    many = what.replace("piece", "pieces", 1) if what.startswith("piece ") else what + "s"
    return f"{number} {what if number == 1 else many}"


# --- Its texts ------------------------------------------------------------------------------------------------------

class _Plain(HTMLParser):
    """A text made again from the tags Reader keeps (reader.py's EXTRACT, and a PDF's pages), with nothing else on them."""
    KEEP = frozenset("p h1 h2 h3 h4 h5 h6 ul ol li blockquote pre figure figcaption table thead tbody tr td th dl dt dd hr br em i strong "
                     "b code sup sub small mark s u abbr time q kbd div a section".split())
    WITHIN = frozenset("script style noscript template iframe object svg math title textarea select".split())  # (what's in them goes too)

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.inside, self.open = [], 0, []

    def handle_starttag(self, tag, attrs):
        if tag in self.WITHIN:
            self.inside += 1
        if self.inside or tag not in self.KEEP:
            return
        said = {k: v or "" for k, v in attrs}
        if tag in ("br", "hr"):
            self.out.append(f"<{tag}>")
            return
        extra = ""
        if tag == "a":
            if not re.match(r"https?://", said.get("href", ""), re.I):
                return
            extra = f' href="{self.safe(said["href"])}"'
        elif tag == "section" and re.fullmatch(r"\d{1,6}", said.get("data-page", ""), re.A):
            extra = f' data-page="{said["data-page"]}"'
        self.open.append(tag)
        self.out.append(f"<{tag}{extra}>")

    def handle_startendtag(self, tag, attrs):
        if tag not in self.WITHIN:
            self.handle_starttag(tag, attrs)
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in self.WITHIN:
            self.inside = max(0, self.inside - 1)
        elif not self.inside and tag in self.open[-60:]:
            while True:  # (whatever was left open in it, too)
                last = self.open.pop()
                self.out.append(f"</{last}>")
                if last == tag:
                    break

    def handle_data(self, data):
        if not self.inside:
            self.out.append(self.safe(data))

    @staticmethod
    def safe(text) -> str:
        return html.escape(text, quote=False).replace('"', "&quot;")


def plain(markup: str) -> str:
    reader = _Plain()
    reader.feed(markup)
    reader.close()
    return "".join(reader.out + [f"</{tag}>" for tag in reversed(reader.open)])


def _text(content, which) -> dict | None:
    """A text as it goes, and as it's let in: the same either way."""
    content = clean_text(content, which)
    if content is None:
        return None
    if which == "p":
        return content if len(content["code"].encode(errors="replace")) <= MOST_CODE else None
    out = {k: content[k] for k in ARTICLE if k in content}
    for key in ("title", "byline", "site", "lang"):
        out[key] = constellations.line(out.get(key), 500)
    for key in ("words", "text"):
        out[key] = min(max(out[key], 0), 10 ** 8) if type(out.get(key)) is int else 0
    out["html"] = plain(out["html"])
    return out if out["html"].strip() and len(out["html"]) <= constellations.MAX_HTML else None


# --- Writing one ----------------------------------------------------------------------------------------------------

def from_excluded(one, settings) -> tuple[set, set]:
    """(the sources, the pieces) from sites you've excluded, by id."""
    sites = skipped_sites(settings)
    kept_out = lambda *urls: any(matches_site(QUrl(url).host(), site) for url in urls if url for site in sites)  # noqa: E731
    return {s["id"] for s in one["sources"] if kept_out(s["url"], s["page"])}, {p["id"] for p in one["pieces"] if kept_out(p["url"])}


def gathered(store, one, without=()) -> tuple[dict, list]:
    """(what it is, [(which text, its file)]), all there is to write it from: that's done on a thread."""
    out = {**whole_of(one), "map": {k: v for k, v in one["map"].items() if k not in without}}
    for which, name in LISTS.items():
        out[name] = [{"id": e["id"], **part(which, e)} for e in one[name] if e["id"] not in without and e.get("source") not in without]
    for source in out["sources"]:
        source.pop("page")
    for piece in out["pieces"]:
        if piece["title"].startswith("~"):
            piece["title"] = piece["file"]  # (a file of yours: not which folders it was in)
    for slide in out["slides"]:  # (its picture's a file of yours: those stay)
        slide.update(picture="", cites=[c for c in slide["cites"] if c not in without])
    texts = [(f"{which}/{e['id']}", store.text_file(one, e)) for which in ("s", "p") for e in one[LISTS[which]]
             if e["id"] not in without and (which == "p" or e["offline"] or constellations.waiting(e))]
    return json.loads(json.dumps(out)), texts


def write(path, what, texts) -> int:
    """The file, all of it or nothing. How many texts weren't there to go in it."""
    if texts and not (folder := texts[0][1].parent).with_name(f"{folder.name}.json").exists():
        raise Refused("That Constellation isn't there any more")
    if over := next((name for name, most in MOST.items() if len(what[name]) > most), ""):
        raise Refused(f"It has too much in it to send: {MOST[over]:,} {SAYS[over]}s at most" if over != "pieces" else "It has too much code in it to send")
    said = {}
    for key, file in texts:
        try:
            content = _text(json.loads(file.read_text(encoding="utf-8")), key[0])
        except (OSError, ValueError, RecursionError):
            continue  # (not here yet, from your other computer, say)
        if content is not None:
            said[key] = content
    whole = json.dumps({"format": FORMAT, "version": VERSION, "constellation": what, "texts": said}, separators=(",", ":")).encode()
    packed = zlib.compress(whole, 6, 31)  # (31: as gzip has it)
    if len(whole) > UNPACKED or len(packed) > PACKED:
        raise Refused("There's too much text in it for one file")
    path = Path(path)
    beside = path.with_name(path.name + ".partial")
    try:
        beside.write_bytes(packed)
        beside.replace(path)
    except OSError:
        with contextlib.suppress(OSError):
            beside.unlink(missing_ok=True)
        raise Refused("It couldn't be saved there") from None
    return len(texts) - len(said)


# --- Reading one ----------------------------------------------------------------------------------------------------

def read(path) -> tuple[dict, dict]:
    """(a Constellation of its own, with new ids, that's nowhere yet; {the id of a source or piece: its text}), or Refused."""
    try:
        path = Path(path)
        if path.stat().st_size > PACKED:
            raise Refused("That file is too big to be a Constellation")
        opened = zlib.decompressobj(31)
        whole = opened.decompress(path.read_bytes(), UNPACKED)
        if opened.unconsumed_tail:
            raise Refused("That file is too big to be a Constellation")
        if not opened.eof:
            raise Refused(NOT_ONE)
        one, texts = parse(json.loads(whole.decode("utf-8")))
    except (OSError, TypeError, zlib.error, ValueError, OverflowError, RecursionError, MemoryError):
        raise Refused(NOT_ONE) from None
    _drawable(one)
    return one, texts


def _drawable(one):
    """Its molecules worked through here, not on the page, which does it for each as it's shown (and finds the last of them done)."""
    from . import acidity, handed, reaction
    kept = {m["mol"] for m in one["molecules"]}
    sides = {(s["title"], s["mol"], r["ph"]) for r in one["reactions"] for s in r["left"] + r["right"]}
    drawn = kept | {mol for _title, mol, _ph in sides}
    until = time.monotonic() + SECONDS
    if sum(mol.count(";") + 1 for mol in drawn) > 3 * ATOMS:
        raise Refused("It has more molecules in it than can be drawn")
    works = [lambda m=mol: (acidity.forms(m), handed.labels(unpack(m))) for mol in kept]
    for work in works + [lambda s=side: reaction.at_ph(*s) for side in sides if side[2] is not None]:
        work()
        if time.monotonic() > until:
            raise Refused("It has molecules in it that would take too long to draw")


def _mended(data):
    """Whatever it is, with no half characters in its words: they can't be written to a page."""
    if isinstance(data, str):
        return mended(data)
    if isinstance(data, list):
        return [_mended(i) for i in data]
    return {mended(k): _mended(v) for k, v in data.items()} if isinstance(data, dict) else data


def mended(text) -> str:
    return text if text.isascii() else text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def parse(data) -> tuple[dict, dict]:
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise Refused(NOT_ONE)
    given = data.get("constellation")
    if type(data.get("version")) is not int or not isinstance(given, dict):
        raise Refused(NOT_ONE)
    if data["version"] > VERSION or isinstance(given.get("kind"), str) and given["kind"] not in constellations.KINDS:
        raise Refused(LATER)
    let_in = {k: given[k] for k in (*WHOLE, "look", "face", "map") if k in given}
    for name, most in MOST.items():
        some = given.get(name, [])
        if not isinstance(some, list) or len(some) > most:
            raise Refused(NOT_ONE)
        seen = {str(e["id"]): e for e in reversed(some) if isinstance(e, dict) and "id" in e}  # (two by one id: the first)
        let_in[name] = [{k: v for k, v in e.items() if k not in ("offline", "held", "hash", "placed", "page")} for e in reversed(seen.values())]
    now = time.time()
    one = constellations._checked({**_mended(let_in), "created": now, "used": now, "finished": False}, new_id())
    texts, came = {}, data.get("texts") if isinstance(data.get("texts"), dict) else {}
    ids = {}
    for which, name in LISTS.items():
        for entry in one[name]:
            was, entry["id"] = entry["id"], new_id()
            ids[which, was] = entry["id"]
            entry["added"] = min(max(entry["added"], 0.0), now)
            if which in "sp" and (text := _text(_mended(came.get(f"{which}/{was}")), which)) is not None:
                texts[entry["id"]] = text
    for source in one["sources"]:
        source["led"] = ids.get(("s", source["led"]), "")
        source["leaves"] = min(max(source["leaves"], 0), 100_000)
    for piece in one["pieces"]:
        piece["count"] = len(texts[piece["id"]]["code"].rstrip("\n").split("\n")) if piece["id"] in texts else 0
    for quote in one["quotes"]:
        quote.update(source=ids["s", quote["source"]], text=quote["text"][:constellations.MAX_QUOTE], leaf=min(max(quote["leaf"], 0), 100_000))
    for card in one["cards"]:  # (how well you know them is your own)
        card.update(source=ids.get(("s", card["source"]), ""), box=0, due="")
    for slide in one["slides"]:
        slide.update(picture="", cites=[ids["s", c] for c in slide["cites"] if ("s", c) in ids])
    one["map"] = {ids["s", was]: spot for was, spot in one["map"].items()}
    return one, texts


def without_sites(one, texts, settings) -> int:
    """Nothing's kept from your Excluded Sites, from a file either. How many of its parts were."""
    gone = set.union(*from_excluded(one, settings))
    for name in ("sources", "pieces"):
        one[name] = [e for e in one[name] if e["id"] not in gone]
    for name in ("quotes", "cards"):
        one[name] = [e for e in one[name] if e["source"] not in gone]
    for slide in one["slides"]:
        slide["cites"] = [c for c in slide["cites"] if c not in gone]
    one["map"] = {k: v for k, v in one["map"].items() if k not in gone}
    for its_id in gone:
        texts.pop(its_id, None)
    return len(gone)


def summary(one) -> str:
    """"5 sources, 12 quotations and 3 molecules"."""
    said = [counted(len(one[name]), what) for name, what in SAYS.items() if one[name]]
    return f"{', '.join(said[:-1])} and {said[-1]}" if len(said) > 1 else said[0] if said else "nothing in it yet"


def put_in(store, one, texts):
    """Its texts in their files, on a thread. It isn't there till `add`: its folder's called what a deleted one's is till then, so
    if Eclipse is closed first, it's cleared away the next time it's opened."""
    aside = {"id": one["id"] + constellations.GONE}
    try:
        for entry in one["sources"] + one["pieces"]:
            if entry["id"] in texts:
                store.write_text(aside, entry, texts[entry["id"]])
                if "offline" in entry:
                    entry["offline"] = True
    except OSError:
        shutil.rmtree(store.folder / aside["id"], ignore_errors=True)
        raise Refused("There's no room on your disk for it, or it can't be written to") from None


def add(store, one):
    if (aside := store.folder / f"{one['id']}{constellations.GONE}").is_dir():
        aside.rename(store.folder / one["id"])
    store.take(one)
    store.save(one)


# --- Sending and opening --------------------------------------------------------------------------------------------

def fill_menu(feature, menu, one, anchor=None):
    """What Share… offers."""
    from . import constellation_pdf
    act = feature.window._act
    act(menu, "ph.share-network", "Send…" if sys.platform == "darwin" else "Send as a File…", lambda: send(feature, one, anchor))
    act(menu, "ph.floppy-disk", "Save as a File…", lambda: send(feature, one, save=True))
    if constellations.is_talk(one) and one["slides"]:
        from .slides_page import fill_saves
        menu.addSeparator()
        fill_saves(feature, menu, one, "Slides ")
    parts = constellation_pdf.parts(one)
    if parts:
        menu.addSeparator()
    for key in parts:
        act(menu, "ph.file-pdf", f"{constellation_pdf.PARTS[key]} as PDF…", lambda k=key: constellation_pdf.save(feature, one, (k,)))
    if len(parts) > 1:
        act(menu, "ph.file-pdf", "All of It as PDF…", lambda: constellation_pdf.save(feature, one, parts))


def send(feature, one, anchor=None, save=False):
    """The whole of it as a file: in macOS's share menu (AirDrop, Messages, Mail…), or saved where you choose."""
    ask_first(feature, one, lambda without: _send(feature, one, without, anchor, save))


def ask_first(feature, one, then, parts=("sources", "pieces")):
    """then(the ids of what's to be left out), once you've said about what may be private."""
    sources, elsewhere = from_excluded(one, feature.window.store.settings)
    yours = {p["id"] for p in one["pieces"] if not p["url"]} - elsewhere
    hidden = {p["id"] for p in one["pieces"] if p["private"]} - elsewhere - yours
    found = [(some, what, where) for part, some, what, where in (
        ("sources", sources, "source", "your Excluded Sites"), ("pieces", elsewhere, "piece of code", "your Excluded Sites"),
        ("pieces", hidden, "piece of code", "repos that may be private"), ("pieces", yours, "piece of code", "your own files")) if some and part in parts]
    if not found:
        then(set())
        return
    said = [f"{counted(len(some), what)} from {where}" for some, what, where in found]
    many = sum(len(some) for some, _what, _where in found)
    prompts.choose(feature.window, "Share Constellation", f"“{one['name']}” has {', and '.join(said)}. Put {'them' if many > 1 else 'it'} in too?",
                   ["Leave Out", "Put Everything In"], lambda i: then(set() if i else set().union(*(some for some, _what, _where in found))),
                   detail="Whoever has the file can read all that's in it.")


def _send(feature, one, without, anchor, save):
    window = feature.window
    name = safe_filename(one["name"][:60], "Constellation") + SUFFIX
    documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    kinds = f"Constellations (*{SUFFIX})"

    def ask() -> str:
        found, _ = QFileDialog.getSaveFileName(window, "Save Constellation", str(Path(documents) / name), kinds)
        return found if not found or found.endswith(SUFFIX) else found + SUFFIX
    if save or sys.platform != "darwin":
        if not (path := ask()):
            return
        save = True
    else:
        folder = storage.data_dir() / "shared constellations"
        folder.mkdir(exist_ok=True)
        for old in folder.iterdir():
            old.unlink(missing_ok=True)  # (only the latest is kept: it's there to be sent)
        path = folder / name

    def done(lacking):
        less = f", without {counted(lacking, 'text')} that {'are' if lacking > 1 else 'is'}n't on this computer" if lacking else ""
        if not save:
            address = bytes(QUrl.fromLocalFile(str(path)).toEncoded()).decode()
            if macos.share(window, address, anchor or _middle(window)):
                if less:
                    window.toast(f"“{one['name']}” is ready to send{less}")
                return
            if not (chosen := ask()):
                return
            try:
                shutil.copyfile(path, chosen)
            except OSError:
                window.toast("It couldn't be saved there")
                return
            window.toast(f"Saved as {Path(chosen).name}{less}")
            return
        window.toast(f"Saved as {Path(path).name}{less}. Anyone with {brand.NAME} can open it")
    what, texts = gathered(feature.store, one, without)
    feature.errand.run(lambda: write(path, what, texts), done, window.toast)


def _middle(window) -> QRect:
    return QRect(window.content.mapTo(window, QPoint(window.content.width() // 2, 0)), QSize(1, 1))


def choose_file(feature):
    folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    path, _ = QFileDialog.getOpenFileName(feature.window, "Open Constellation", folder, f"Constellations (*{SUFFIX})")
    if path:
        open_file(feature, path)


def open_file(feature, path):
    """One someone sent: added as a new one, after asking."""
    window, store = feature.window, feature.store
    window.bring_to_front()

    def failed(why):
        prompts.tell(window, "Can't Open Constellation", f"{why}.", warning=True)

    def ask(found):
        one, texts = found
        left = without_sites(one, texts, window.store.settings)
        detail = ["It goes in the Space you're in, as one of your own."]
        if any(c["name"] == one["name"] for c in store.all()):
            detail.append("You have one by that name already: this will be another.")
        if left:
            detail.append(f"{left} of its parts {'are' if left > 1 else 'is'} from your Excluded Sites, and won't be added.")
        prompts.choose(window, "Open Constellation", f"Add the Constellation “{one['name']}”, with {summary(one)}?", ["Add Constellation"],
                       lambda _i: feature.errand.run(lambda: put_in(store, one, texts), lambda _nothing: added(one), failed), detail=" ".join(detail))

    def added(one):
        try:
            add(store, one)
        except OSError:
            failed("It couldn't be written to your disk")
            return
        feature.open(one)
        window.toast(f"Added “{one['name']}”")
    feature.errand.run(lambda: read(path), ask, failed)

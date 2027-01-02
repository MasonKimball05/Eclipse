# Documents attached to a Constellation: the assignment sheet, a rubric, notes, slides, the paper itself in Word. Kept with it, but
# not sources: they're in no list, map or count. A Google Doc, Sheet or Slides is one too: its link's kept, and it stays in Google.
#
# Each is a copy, in constellations/<id>/documents/<its id>/ under its own name (Word shows that name), and opening one opens that
# copy, so what's changed in it stays with the project. The file you attached is never touched. A folder for each, as some apps put
# files of their own beside the one that's open.
#
# Not synced or shared: a file can be 200 MB, and two computers' changes to one can't be merged. Claude is given the words of one only
# while it's switched on under Ask ("asks": constellation_ask.py), and it's off till then. This file has no widgets (documents_page.py).

import filecmp
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from .refused import Refused

FOLDER = "documents"
LARGEST = 200_000_000  # (bytes)
MOST = 200  # (in one Constellation)
# What Open opens: documents, never what a double-click would run. Anything else can be kept, and shown in its folder
OPENS = {**dict.fromkeys(("doc", "docx", "docm", "dot", "dotx"), "Word document"), "pages": "Pages document", "odt": "Document", "rtf": "Rich text",
         "txt": "Text", "md": "Markdown", "tex": "LaTeX", "bib": "Bibliography", "pdf": "PDF", "epub": "Book",
         **dict.fromkeys(("xls", "xlsx", "xlsm"), "Excel spreadsheet"), "numbers": "Numbers spreadsheet", "ods": "Spreadsheet", "csv": "Table (CSV)", "tsv": "Table (TSV)",
         **dict.fromkeys(("ppt", "pptx", "pptm", "pps", "ppsx"), "PowerPoint slides"), "key": "Keynote slides", "odp": "Slides",
         **dict.fromkeys(("png", "jpg", "jpeg", "gif", "heic", "webp", "tif", "tiff", "bmp"), "Picture"),
         **dict.fromkeys(("mp3", "m4a", "wav", "aac", "flac"), "Recording"), **dict.fromkeys(("mp4", "mov", "m4v"), "Video"), "mol": "Molecule", "sdf": "Molecules", "cif": "Structure", "pdb": "Structure"}
_PLAIN = ("txt", "md", "tex", "csv", "tsv")
_BY_THE_MAC = ("doc", "rtf", "odt")  # (macOS's own reader has these)
READS = ("pdf", "docx", "docm", "pptx", "pptm", *_PLAIN, *(_BY_THE_MAC if sys.platform == "darwin" else ()))
MOST_XML, MOST_WORDS = 40_000_000, 400_000


# (which account, "/u/1", is in some; "/d/e/…" is one published as a page, which can only be read)
_ONLINE = re.compile(r"https://docs\.google\.com/(?:a/[\w.-]+/)?(document|spreadsheets|presentation)/(?:u/\d+/)?d/([\w-]{20,})(?:[/?#]|$)")
ONLINE = {"document": "Google Doc", "spreadsheets": "Google Sheet", "presentation": "Google Slides"}


def online(url) -> tuple[str, str] | None:
    """(which kind, its id) of a Google Doc, Sheet or Slides at this address."""
    found = _ONLINE.match(url) if isinstance(url, str) and len(url) < 2000 else None
    return (found[1], found[2]) if found else None


def online_name(title, url) -> str:
    """What it's called, from its tab: "Budget - Google Docs" is "Budget"."""
    said = re.sub(r"\s+[-–—]\s+Google (Docs|Sheets|Slides)\s*$", "", " ".join(str(title or "").split()))[:200].strip()
    return said if said and not said.startswith(("http", "docs.google.com")) else ONLINE[online(url)[0]]


def attached(some, url) -> dict | None:
    """The one of these that's at this address."""
    which = online(url)
    return next((d for d in some if d.get("url") and online(d["url"]) == which), None) if which else None


def ending(name) -> str:
    return Path(str(name)).suffix.lower().removeprefix(".")


def opens(name) -> bool:
    return ending(name) in OPENS


def what(name) -> str:
    """"Word document", or "ZIP file"."""
    end = ending(name)
    return OPENS.get(end) or (f"{end.upper()} file" if 0 < len(end) <= 8 else "File")


def size_words(size) -> str:
    if size < 1000:
        return f"{size} byte{'' if size == 1 else 's'}"
    return f"{max(1, round(size / 1000))} KB" if size < 999_500 else f"{size / 1_000_000:.1f} MB"


def checked(given) -> dict | None:
    """One, from the file: its name is only ever a name, never a way to somewhere else."""
    name = given.get("name")
    if given.get("url") is not None:
        if not online(given["url"]) or not isinstance(name, str) or not name.strip():
            return None
        return {"id": str(given["id"]), "name": " ".join(name.split())[:200], "size": 0, "added": _number(given.get("added")), "url": given["url"]}
    if not isinstance(name, str) or not name.strip() or len(name) > 255 or name in (".", "..") or re.search(r"[/\\\x00-\x1f]", name) or re.match(r"[A-Za-z]:", name):
        return None
    return {"id": str(given["id"]), "name": name, "size": int(_number(given.get("size"))), "added": _number(given.get("added")), "asks": given.get("asks") is True}


def _number(v) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 1e15 else 0.0


def file_of(folder: Path) -> Path | None:
    """The document in its folder: the one file there, whatever it's called by now (an app can save it under another name)."""
    try:
        some = [p for p in folder.iterdir() if p.is_file() and not p.is_symlink() and not p.name.startswith((".", "~$"))]
    except OSError:
        return None
    return some[0] if len(some) == 1 else None


def found(folder: Path, name: str) -> Path | None:
    path = folder / name
    return path if path.is_file() and not path.is_symlink() else file_of(folder)


def copy_in(path, folder: Path):
    """The file at `path`, copied into `folder`, which is its alone. On a thread. Refused says why not."""
    path = Path(path)
    if path.is_dir():
        raise Refused(f"“{path.name}” is a folder. Attach the files in it, or compress it first")
    if not path.is_file():
        raise Refused(f"“{path.name}” isn't there any more")
    if checked({"id": "x", "name": path.name}) is None:
        raise Refused(f"“{path.name}” has a name that can't be kept. Rename it, then attach it")
    if path.stat().st_size > LARGEST:
        raise Refused(f"“{path.name}” is too big: 200 MB at most")
    try:
        folder.mkdir(parents=True)
        to = folder / path.name
        if sys.platform == "darwin":  # (takes no room till one's changed, and keeps macOS's note that it was downloaded)
            if subprocess.run(["/bin/cp", "-cp", str(path.absolute()), str(to)], capture_output=True, timeout=300).returncode:
                raise OSError
        else:
            shutil.copy2(path, to)
    except (OSError, subprocess.SubprocessError):
        shutil.rmtree(folder, ignore_errors=True)
        raise Refused(f"“{path.name}” couldn't be copied: it can't be read, or the disk is full") from None


def same(path, other: Path | None) -> bool:
    try:
        return other is not None and Path(path).name == other.name and filecmp.cmp(path, other, shallow=False)
    except OSError:
        return False


# --- What one says ---------------------------------------------------------------------------------------------------

def _xml(archive, name):
    with archive.open(name) as file:
        data = file.read(MOST_XML + 1)
    if len(data) > MOST_XML:
        raise Refused("That document is too long to read")
    return ElementTree.fromstring(data)


def _paragraphs(root, paragraph) -> list[str]:
    """Word's and PowerPoint's: paragraphs of runs, with tabs and line breaks among them."""
    out = []
    for each in root.iter(paragraph):
        said = []
        for part in each.iter():
            tag = part.tag.rsplit("}", 1)[-1]
            said.append(part.text or "" if tag == "t" else "\t" if tag == "tab" and not part.attrib else "\n" if tag in ("br", "cr") else "")
        out.append("".join(said).strip())
    return out


def words(path) -> str:
    """The words in it. On a thread; Refused if it has none that can be read."""
    path = Path(path)
    end = ending(path.name)
    try:
        if end == "pdf":
            from . import pdf_source
            said = "\n\n".join(pdf_source.read(path)["pages"])
        elif end in ("docx", "docm"):
            with zipfile.ZipFile(path) as archive:
                said = "\n".join(_paragraphs(_xml(archive, "word/document.xml"), "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"))
        elif end in ("pptx", "pptm"):
            with zipfile.ZipFile(path) as archive:
                slides = sorted((int(m[1]), n) for n in archive.namelist() if (m := re.fullmatch(r"ppt/slides/slide(\d{1,5})\.xml", n)))
                said = "\n\n".join("\n".join(_paragraphs(_xml(archive, name), "{http://schemas.openxmlformats.org/drawingml/2006/main}p")) for _n, name in slides)
        elif end in _PLAIN:
            with open(path, "rb") as file:
                data = file.read(4 * MOST_WORDS)
            said = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", errors="replace")
        elif end in _BY_THE_MAC and sys.platform == "darwin":
            said = subprocess.run(["/usr/bin/textutil", "-convert", "txt", "-stdout", str(path.absolute())], capture_output=True, timeout=30,
                                  check=True).stdout.decode(errors="replace")
        else:
            raise Refused("Eclipse can't read the words in that kind of file")
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ElementTree.ParseError, RuntimeError, NotImplementedError, subprocess.SubprocessError):
        raise Refused("That document couldn't be read: it may be damaged, or locked with a password") from None
    said = re.sub(r"\n{3,}", "\n\n", said.replace("\r\n", "\n")).strip()
    if not said:
        raise Refused("There are no words in it to read. It may be a scan")
    return said[:MOST_WORDS]

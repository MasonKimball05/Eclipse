# The words in a Word, Excel or PowerPoint file, for Ask About This Page. Each is a zip of XML files: read here with what
# Python has (no Office, nothing to install), a piece at a time, stopping once there's enough. The file can be anyone's,
# so what's unpacked is counted (a small zip can hold gigabytes), and XML that declares things of its own is refused.

import posixpath
import re
import zipfile
import zlib
from datetime import datetime, timedelta
from xml.parsers import expat

SUFFIXES = {".docx": "Word", ".docm": "Word", ".xlsx": "Excel", ".xlsm": "Excel", ".pptx": "PowerPoint",
            ".pptm": "PowerPoint"}
OLDER = {".doc": ".docx", ".xls": ".xlsx", ".ppt": ".pptx"}
FILE_LIMIT = 100_000_000  # (mostly its pictures, which aren't read)
UNPACKED_LIMIT = 40_000_000  # of XML, from the whole file
MOST_COLUMNS = 100  # (a cell further along isn't lined up under its column)
DATES = {*range(14, 23), *range(45, 48)}  # Excel's own date and time formats


class _Enough(Exception):
    """All the text that's wanted has been read."""


class _Office:
    def __init__(self, path, limit):
        self.zip = zipfile.ZipFile(path)
        self.limit, self.left = limit, UNPACKED_LIMIT
        self.words, self.length = [], 0

    def add(self, text):
        self.words.append(text)
        self.length += len(text)
        if self.length >= self.limit:
            raise _Enough

    def walk(self, part, start=None, end=None, text=None):
        """One XML part read through: start(name, attributes), end(name), text(words), each name without its
        namespace (it differs between the kinds of file Office saves)."""
        parser = expat.ParserCreate(namespace_separator=" ")
        parser.buffer_text = True

        def refuse(*_):
            raise ValueError("it isn't one Office made")
        parser.StartDoctypeDeclHandler = refuse
        if start is not None:
            parser.StartElementHandler = lambda name, attrs: start(name.rpartition(" ")[2], attrs)
        if end is not None:
            parser.EndElementHandler = lambda name: end(name.rpartition(" ")[2])
        if text is not None:
            parser.CharacterDataHandler = text
        with self.zip.open(part) as file:
            while data := file.read(65536):
                self.left -= len(data)
                if self.left < 0:
                    raise ValueError("there's too much in it")
                parser.Parse(data)
        parser.Parse(b"", True)

    def has(self, part) -> bool:
        return part in self.zip.NameToInfo

    def links(self, part="") -> list:
        """[(id, kind, the part)] for what a part (or the file itself) says it goes with."""
        folder, name = posixpath.split(part)
        found = []
        self.walk(posixpath.join(folder, "_rels", f"{name}.rels"), lambda tag, a: tag == "Relationship" and found.append(
            (a.get("Id"), a.get("Type", "").rpartition("/")[2],
             posixpath.normpath(posixpath.join("/", folder, a.get("Target", ""))).lstrip("/"))))
        return found

    def main(self, usual) -> str:
        """The part everything starts from: nearly always the usual one, but it's the file that says."""
        if self.has("_rels/.rels"):
            return next((p for _id, kind, p in self.links() if kind == "officeDocument" and self.has(p)), usual)
        return usual

    def listed(self, part, item) -> list:
        """[(attributes, the part it's kept in)] for each `item` a workbook or presentation lists, in its order."""
        targets, found = {name: target for name, _kind, target in self.links(part)}, []

        def start(tag, attrs):
            if tag == item:
                link = next((v for k, v in attrs.items() if k.endswith("/relationships id")), None)
                if self.has(targets.get(link, "")):
                    found.append((attrs, targets[link]))
        self.walk(part, start)
        return found

    def paragraphs(self, part):
        """The text of a document or a slide, a line for each paragraph."""
        inside = []  # (the elements open now)

        def start(tag, _attrs):
            inside.append(tag)
            if "Fallback" in inside:
                return
            if tag in ("br", "cr"):
                self.add("\n")
            elif tag == "tab" and "r" in inside:  # (elsewhere it's where a tab stop is)
                self.add("\t")

        def end(tag):
            inside.pop()
            if tag == "p" and "Fallback" not in inside:
                self.add("\n")

        def text(words):
            if inside[-1] == "t" and "Fallback" not in inside:  # (that's the same words again, for older versions)
                self.add(words)
        self.walk(part, start, end, text)

    # --- Excel -------------------------------------------------------------------------------------------

    def shared(self) -> list:
        """The words cells point to by number."""
        kept, now, inside = [], [], []
        if not self.has("xl/sharedStrings.xml"):
            return kept

        def end(tag):
            inside.pop()
            if tag == "si":
                kept.append("".join(now))
                now.clear()
        self.walk("xl/sharedStrings.xml", lambda tag, _a: inside.append(tag), end,  # (rPh: how it's said, not it)
                  lambda words: inside[-1] == "t" and "rPh" not in inside and now.append(words))
        return kept

    def date_styles(self) -> set:
        """The cell styles that show a number as a date or a time."""
        custom, styles, inside = set(), [], []
        if not self.has("xl/styles.xml"):
            return set()

        def start(tag, a):
            inside.append(tag)
            if tag == "numFmt" and "dxf" not in inside and \
                    re.search(r"[ymdhs]", re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", a.get("formatCode", "")), re.I):
                custom.add(a.get("numFmtId"))
            elif tag == "xf" and "cellXfs" in inside:
                styles.append(a.get("numFmtId", "0"))
        self.walk("xl/styles.xml", start, lambda _tag: inside.pop())
        return {n for n, f in enumerate(styles) if f in custom or (f.isdigit() and int(f) in DATES)}

    def sheet(self, part, shared, dates, epoch):
        row, value, cell = [], [], {}

        def start(tag, attrs):
            if tag == "c":
                cell.clear()
                cell.update(attrs)
                value.clear()
            cell["in"] = tag

        def end(tag):
            cell["in"] = ""
            if tag == "c" and value:
                column = _column(cell.get("r", ""))
                row.extend([""] * (min(column, MOST_COLUMNS) - len(row)))
                row.append(_shown("".join(value), cell, shared, dates, epoch).replace("\n", " "))
                value.clear()
            elif tag == "row":
                if row:
                    self.add("\t".join(row) + "\n")
                row.clear()
        self.walk(part, start, end, lambda words: cell.get("in") in ("v", "t") and value.append(words))


def _column(place: str) -> int:
    """"C7" → 2."""
    number = 0
    for letter in re.match(r"[A-Z]{0,3}", place).group():
        number = number * 26 + ord(letter) - 64
    return max(number - 1, 0)


def _shown(value, cell, shared, dates, epoch) -> str:
    kind = cell.get("t", "n")
    if kind == "s":
        return shared[int(value)] if value.isdigit() and int(value) < len(shared) else ""
    if kind == "b":
        return "TRUE" if value == "1" else "FALSE"
    if kind == "n" and cell.get("s", "0").isdigit() and int(cell.get("s", "0")) in dates:
        try:
            days = float(value)
            when = epoch + timedelta(seconds=round(days * 86400))
        except (ValueError, OverflowError):
            return value
        if days < 1:
            return f"{when:%H:%M:%S}"
        return f"{when:%Y-%m-%d}" if days == int(days) else f"{when:%Y-%m-%d %H:%M}"
    return value


def _word(file):
    file.paragraphs(file.main("word/document.xml"))


def _powerpoint(file):
    for number, (_attrs, part) in enumerate(file.listed(file.main("ppt/presentation.xml"), "sldId"), 1):
        file.add(f"Slide {number}\n")
        file.paragraphs(part)
        file.add("\n")


def _excel(file):
    epoch, book = [datetime(1899, 12, 30)], file.main("xl/workbook.xml")
    file.walk(book, lambda tag, a: tag == "workbookPr" and a.get("date1904") in ("1", "true")
              and epoch.insert(0, datetime(1904, 1, 1)))
    shared, dates = file.shared(), file.date_styles()
    for attrs, part in file.listed(book, "sheet"):
        file.add(f"Sheet: {attrs.get('name', '')}\n")
        file.sheet(part, shared, dates, epoch[0])
        file.add("\n")


def read(path, limit) -> str:
    """The first `limit` characters or so of its text. Raises OSError, or ValueError with what's wrong."""
    app = SUFFIXES[path.suffix.lower()]
    if path.stat().st_size > FILE_LIMIT:
        raise ValueError(f"it's too big ({FILE_LIMIT // 1_000_000} MB at most)")
    with open(path, "rb") as file:
        if file.read(4) == b"\xd0\xcf\x11\xe0":  # (what Office wraps a locked file in)
            raise ValueError("it has a password")
    file = None
    try:
        file = _Office(path, limit)
        {"Word": _word, "Excel": _excel, "PowerPoint": _powerpoint}[app](file)
    except _Enough:
        pass
    except (zipfile.BadZipFile, zlib.error, expat.ExpatError, EOFError, LookupError, RuntimeError) as error:
        raise ValueError(f"it isn't {'an Excel' if app == 'Excel' else f'a {app}'} file that can be read") from error
    finally:
        if file is not None:
            file.zip.close()
    text = re.sub(r"\n{3,}", "\n\n", "".join(file.words)).strip()
    if not text:
        raise ValueError("there's no text in it")
    return text

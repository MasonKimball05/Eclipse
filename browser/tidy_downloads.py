# Arc Max's "Tidy Downloads": when a download finishes, Claude gives the file a name a person
# would choose ("IMG_3847.pdf" → "Acme Invoice March 2026.pdf"), from its original name, where it
# came from and, for PDFs and text files, how it starts. The extension never changes, nothing is
# ever overwritten or made into something that runs, and Claude can leave a name alone if it's already clear.

import re
import unicodedata
from pathlib import Path

from PyQt6.QtPdf import QPdfDocument

from .page_actions import not_reserved

TEXT_TYPES = {".txt", ".md", ".csv", ".json", ".html", ".htm", ".xml", ".log", ".tsv"}
EXCERPT_CHARS = 1500
MAX_PDF_BYTES = 25_000_000  # (named from its page and address alone above this: reading it would hold up the window)
MAX_NAME = 80


def excerpt(path: Path) -> str:
    """The start of the file's text, if it has any we can read cheaply."""
    suffix = path.suffix.lower()
    try:
        if suffix == ".pdf":
            if path.stat().st_size > MAX_PDF_BYTES:
                return ""  # (read here, as it finishes: a big or scanned one froze the window while it loaded)
            doc = QPdfDocument(None)
            if doc.load(str(path)) != QPdfDocument.Error.None_ or doc.pageCount() == 0:
                return ""
            text = " ".join(doc.getAllText(page).text() for page in range(min(doc.pageCount(), 2)))
            doc.close()
            return text[:EXCERPT_CHARS]
        if suffix in TEXT_TYPES and path.stat().st_size < 5_000_000:
            with path.open(encoding="utf-8", errors="replace") as f:
                return f.read(EXCERPT_CHARS)
    except OSError:
        pass
    return ""


def where_from(url: str) -> str:
    """Where a download came from, as told to Claude: the site and path, not the query (a signed link's token) nor,
    for a data: or blob: one, the address (the whole file, past the excerpt's cap)."""
    from urllib.parse import urlsplit
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https"):
        return ""
    return f"{parts.scheme}://{parts.hostname or ''}{parts.path}"[:300]


def build_prompt(name: str, source_url: str, page_title: str, text: str) -> str:
    source = where_from(source_url)
    parts = [f"A file just finished downloading in a web browser.\nFile name: {name}" +
             (f"\nDownloaded from: {source}" if source else "")]
    if page_title:
        parts.append(f"From the page: {page_title}")
    if text.strip():
        parts.append(f"It starts:\n<<<\n{' '.join(text.split())[:EXCERPT_CHARS]}\n>>>")
    parts.append("Suggest a clear, specific file name a person would choose, 2-8 words, in Title Case, like "
                 "'Acme Invoice March 2026' or 'Python Packaging Guide'. No extension, no dates unless they're "
                 "meaningful, no words like 'download' or 'file'. If the current name is already clear and "
                 "readable, reply KEEP. Reply with the name only.")
    return "\n\n".join(parts)


def clean_name(reply: str) -> str | None:
    """The suggested name made safe for a file name, or None to keep the current one."""
    lines = reply.strip().splitlines()
    name = lines[0].strip(" \"'“”‘’`*.") if lines else ""
    if not name or name.upper() == "KEEP":
        return None
    name = re.sub(r"\.(?!\d+$)[A-Za-z0-9]{2,4}$", "", name)  # drop an extension Claude added anyway (not "Report v1.25"'s)
    name = re.sub(r"\.tar$", "", name, flags=re.IGNORECASE)    # (the rest of one: "Archive.tar.gz")
    name = re.sub(r'[/\\:*?"<>|\x00-\x1f]', " ", name)        # characters macOS or other systems won't take
    # Nor ones that change how the rest reads: a right-to-left override makes "Invoice\u202efdp.command" show as
    # "Invoicedmmoc.pdf" (and zero-width ones hide things)
    name = "".join(c for c in name if unicodedata.category(c) not in ("Cf", "Cc"))
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:MAX_NAME].strip() or None


def unique_path(folder: Path, stem: str, suffix: str, current: Path | None = None) -> Path:
    candidate = folder / f"{stem}{suffix}"
    n = 2
    # (the file itself is no clash: renamed only in its capitals, on a Mac's disk, which doesn't tell them apart,
    # it was "Name (2)")
    while candidate.exists() and candidate != current and not (current is not None and _same_file(candidate, current)):
        candidate = folder / f"{stem} ({n}){suffix}"
        n += 1
    return candidate


def _same_file(a: Path, b: Path) -> bool:
    try:
        return a.samefile(b)
    except OSError:
        return False


def full_suffix(path: Path) -> str:
    """The file's extension, all of it: ".tar.gz" is one (only ".gz" kept, a renamed archive unpacked to a file
    with none, where it was a folder)."""
    parts = path.suffixes
    return "".join(parts[-2:]) if len(parts) >= 2 and parts[-2].lower() == ".tar" else path.suffix


def new_path(path: Path, reply: str) -> Path | None:
    """Where Claude's name for the file puts it, or None to leave it. Never a name that makes it something that
    runs when opened: the reply can be steered by the page and the file's own text, and a file with no extension
    ("README", a script inside) named "Read Me.command" would become one, without the question a download of one
    asks."""
    from .downloads import risky
    stem = clean_name(reply)
    suffix = full_suffix(path)
    if stem is None or stem == path.name[:len(path.name) - len(suffix)]:
        return None
    target = unique_path(path.parent, not_reserved(stem), suffix, current=path)
    return None if risky(target.name) and not risky(path.name) else target


def tidy(browser, item, request):
    """Ask Claude for a better name for a finished BrowserDownload, then rename it."""
    path = Path(item.path)
    if not path.exists() or not browser.feature("claude").claude.available:
        return
    # (as it was when it started: a tab closed since has taken its page with it, and asking Qt for that one crashes)
    title = getattr(item, "page_title", "") or ""
    ask = browser.feature("claude").claude.ask(build_prompt(path.name, request.url().toString(), title, excerpt(path)))

    def rename(reply):
        target = new_path(path, reply)
        if target is None or not path.exists():
            return
        try:
            path.rename(target)
        except OSError:
            return
        item.path, item.title = str(target), target.name
        item.original_name = path.name
        item.changed.emit()

        def undo():
            if not target.exists() or path.exists():
                browser.toast(f"“{target.name}” has moved since: it keeps its name")
                return
            try:
                target.rename(path)
            except OSError:
                return
            item.path, item.title = str(path), path.name
            item.changed.emit()
        browser.toast(f"Renamed “{path.name}” to “{target.name}”", undo)
    ask.finished.connect(rename)

# Finding code for a code project: on GitHub, in folders on this computer, and on the web pages you read.
#
# GitHub's search is asked through the GitHub CLI (`gh`), with the account you're signed in to, only when you press Return: it
# allows ten a minute. What it finds is at one commit, and that's the address that's kept, so it's always the code you saw. The
# license is what GitHub says the repo's is; when it can't tell, neither can we, and that's what's said.
#
# On this computer it looks only in folders you've chosen for the project, and never at hidden files or ones that hold keys.
# Nothing it reads is sent anywhere. These wait for what they ask, so they're run off the main thread.

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from .code_repo import LARGEST, QUICK, Refused, words

MOST = 30
LOOK_FOR = 8.0  # (seconds in your folders)
SKIP = {"node_modules", "venv", "env", "build", "dist", "target", "vendor", "__pycache__", "site-packages", "DerivedData", "Pods", "Library",
        "bower_components", "coverage"}
KINDS = {"py": "Python", "pyi": "Python", "js": "JavaScript", "mjs": "JavaScript", "cjs": "JavaScript", "jsx": "JavaScript", "ts": "TypeScript",
         "tsx": "TypeScript", "swift": "Swift", "java": "Java", "kt": "Kotlin", "c": "C", "h": "C", "cpp": "C++", "cc": "C++", "hpp": "C++",
         "m": "Objective-C", "mm": "Objective-C", "cs": "C#", "go": "Go", "rs": "Rust", "rb": "Ruby", "php": "PHP", "sh": "Shell", "zsh": "Shell",
         "bash": "Shell", "sql": "SQL", "r": "R", "lua": "Lua", "scala": "Scala", "html": "HTML", "css": "CSS", "scss": "CSS", "vue": "Vue",
         "ipynb": "Jupyter Notebook", "json": "JSON", "yaml": "YAML", "yml": "YAML", "toml": "TOML", "md": "Markdown", "tex": "LaTeX", "jl": "Julia",
         "dart": "Dart", "ex": "Elixir", "hs": "Haskell", "pl": "Perl"}
_SECRET = re.compile(r"(?i)(secret|credential|password|passwd|token|private.?key|id_(rsa|dsa|ecdsa|ed25519)|\.(pem|key|p12|pfx|keystore)$)")
_KEEPERS = re.compile(r"(?i)\.(env.*|npmrc|netrc|pypirc|htpasswd|git-credentials|aws|ssh|gnupg|kube|docker|azure|gcloud)|_netrc|.*service.?account.*")
_PART = re.compile(r"[A-Za-z0-9._-]{1,100}")


def secret(name: str) -> bool:
    """Whether a file looks like it holds keys or passwords, by its name or a folder it's in (secrets/prod.yaml)."""
    return any(_SECRET.search(part) or _KEEPERS.fullmatch(part) for part in str(name).replace("\\", "/").split("/"))


def language(name: str) -> str:
    return KINDS.get(name.rsplit(".", 1)[-1].lower(), "") if "." in name else ""


def ending(called: str) -> str:
    """How a file in a language ends, from what a block of code says it's in ("python", "py")."""
    called = {"bash": "shell", "zsh": "shell"}.get(called.lower(), called.lower())
    return called if called in KINDS else next((end for end, name in KINDS.items() if name.lower() == called), "txt")


# --- GitHub -------------------------------------------------------------------------------------------------------------

def _gh(*args) -> bytes:
    from .downloads import find_tool, install_hint
    gh = find_tool("gh")
    if gh is None:
        raise Refused(f"This needs the GitHub CLI: {install_hint('gh')}, then gh auth login, in Terminal")
    hidden = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    try:
        done = subprocess.run([gh, *args], capture_output=True, timeout=QUICK * 2, stdin=subprocess.DEVNULL,
                              env={**os.environ, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "NO_COLOR": "1"}, **hidden)
    except (OSError, subprocess.TimeoutExpired):
        raise Refused("GitHub didn't answer. Try again in a moment") from None
    if done.returncode:
        said = done.stderr.decode(errors="replace").lower()
        if "rate limit" in said:
            raise Refused("GitHub allows ten searches a minute. Wait a moment, then try again")
        if "auth login" in said or "401" in said:
            raise Refused("The GitHub CLI is signed out. Run gh auth login in Terminal")
        if args[0] == "search" and "422" in said:
            raise Refused("GitHub couldn't make sense of that search. Try it as plain words")
        if "404" in said:
            raise Refused("GitHub doesn't have that, or your account can't see it")
        raise Refused("GitHub couldn't do that: " + (done.stderr.decode(errors="replace").strip().split("\n")[0][:160] or "no reason given"))
    return done.stdout


def github(query, lang="") -> list[dict]:
    """[{"title", "file", "url", "lines": [what matched], "private"}]."""
    said = _gh("search", "code", "--limit", str(MOST), "--json", "path,repository,url,textMatches",
               *(["--language", lang] if lang else []), "--", *query.split())
    out = []
    for hit in json.loads(said or b"[]"):
        repo = (hit.get("repository") or {})
        if blob(hit.get("url") or "") is None:
            continue
        shown = [m.get("fragment") or "" for m in hit.get("textMatches") or [] if m.get("property") == "content"]
        out.append({"title": repo.get("nameWithOwner") or "", "file": hit.get("path") or "", "url": hit["url"],
                    "lines": "\n…\n".join(s.strip("\n") for s in shown[:2])[:1200], "private": repo.get("isPrivate") is True})
    return out


def blob(url: str) -> tuple[str, str, str, str] | None:
    """(owner, repo, its branch or commit, the file) for a file's page on GitHub, or its plain text's."""
    at = urlsplit(url)
    parts = [unquote(p) for p in at.path.strip("/").split("/")]
    if at.scheme != "https":
        return None
    if at.hostname in ("github.com", "www.github.com") and len(parts) > 4 and parts[2] in ("blob", "raw", "blame"):
        owner, repo, _, ref, *path = parts
    elif at.hostname == "raw.githubusercontent.com" and len(parts) > 3:
        owner, repo, ref, *path = parts
        if ref == "refs" and len(path) > 2 and path[0] == "heads":
            ref, path = path[1], path[2:]
    else:
        return None
    fine = all(_PART.fullmatch(p) and p not in (".", "..") for p in (owner, repo, ref)) and not any(p in ("", ".", "..") for p in path)
    return (owner, repo, ref, "/".join(path)) if fine else None


def hidden(url) -> bool:
    """Whether what's at an address may be in a private repo: GitHub's asked, and only a plain no is one."""
    at = urlsplit(url)
    parts = [p for p in at.path.split("/") if p][:2]
    if at.hostname not in ("github.com", "www.github.com", "raw.githubusercontent.com") or len(parts) < 2:
        return False
    if not all(_PART.fullmatch(p) and p not in (".", "..") for p in parts):
        return True
    try:
        return _gh("api", f"repos/{parts[0]}/{parts[1]}", "--jq", ".private").decode().strip() != "false"
    except Refused:
        return True


def from_github(url) -> dict:
    """The file at a page on GitHub, as it was at one commit: {"text", "title", "file", "url", "license", "private"}."""
    found = blob(url)
    if found is None:
        raise Refused("That isn't a file's page on GitHub")
    owner, repo, ref, path = found
    where = f"repos/{owner}/{repo}"
    if not re.fullmatch(r"[0-9a-f]{40}", ref):  # (a branch: which commit it's at now)
        try:
            ref = _gh("api", f"{where}/commits/{quote(ref, safe='')}", "--jq", ".sha").decode().strip()
        except Refused as why:
            if "422" in str(why):  # (a branch with a / in its name can't be told from the folder after it)
                raise Refused("GitHub couldn't tell which version that is. Press Y on its page, then keep it again") from None
            raise
        if not re.fullmatch(r"[0-9a-f]{40}", ref):
            raise Refused("GitHub couldn't say which version that is")
    data = _gh("api", "-H", "Accept: application/vnd.github.raw", f"{where}/contents/{quote(path)}?ref={ref}")
    if len(data) > LARGEST:
        raise Refused("It's too big to add (1 MB at most)")
    text = words(data)
    if text is None:
        raise Refused("That file isn't text")
    try:
        license_ = _gh("api", f"{where}/license", "--jq", ".license.spdx_id").decode().strip()
    except Refused:
        license_ = ""
    said = re.search(r"SPDX-License-Identifier: *([A-Za-z0-9.+() -]{2,60}?) *(?:\*\/|-->)?$", text[:3000], re.MULTILINE)  # (the file says its own)
    return {"text": text, "title": f"{owner}/{repo}", "file": path.rsplit("/", 1)[-1], "private": hidden(url),
            "url": f"https://github.com/{owner}/{repo}/blob/{ref}/{quote(path)}",
            "license": said[1] if said else "" if license_ in ("NOASSERTION", "null", "") else license_[:60]}


# --- This computer ------------------------------------------------------------------------------------------------------

def _looked_at(folder: Path, until):
    for at, folders, names in os.walk(folder):
        folders[:] = sorted(f for f in folders if not f.startswith(".") and f not in SKIP and not secret(f))
        for name in sorted(names):
            if time.monotonic() > until:
                return
            if not name.startswith(".") and language(name) and not secret(name):
                path = Path(at, name)
                if not path.is_symlink():
                    yield path


def here(query, folders, lang="", leave_out=None) -> tuple[list[dict], bool]:
    """(what's found in your folders, whether all of them were looked through): the words together first, then files with
    them all somewhere."""
    phrase, each = " ".join(query.lower().split()), query.lower().split()
    if not phrase:
        return [], True
    until, together, apart = time.monotonic() + LOOK_FOR, [], []
    for folder in folders:
        root = Path(folder).expanduser()
        for path in _looked_at(root, until):
            if lang and language(path.name) != lang or leave_out and Path(leave_out) in path.parents:
                continue
            try:
                if path.stat().st_size > LARGEST or (text := words(path.read_bytes())) is None:
                    continue
            except OSError:
                continue
            low = text.lower()
            whole = phrase in low
            if not whole and not all(w in low for w in each):
                continue
            lines = text.split("\n")
            at = next(i for i, line in enumerate(low.split("\n")) if (phrase if whole and "\n" not in phrase else each[0]) in line) \
                if any((phrase if whole else each[0]) in line for line in low.split("\n")) else 0
            (together if whole else apart).append({"title": root.name, "file": str(path.relative_to(root)), "path": str(path), "line": at + 1,
                                                   "lines": "\n".join(line[:200] for line in lines[max(0, at - 1):at + 4])})
            if len(together) >= MOST:
                return together, False
    return (together + apart)[:MOST], time.monotonic() <= until


def from_here(path) -> dict:
    """A file of yours. Where it was is said with ~ for your own folder: the repo may be shared one day."""
    path = Path(path)
    try:
        if path.stat().st_size > LARGEST:
            raise Refused("It's too big to add (1 MB at most)")
        text = words(path.read_bytes())
    except OSError:
        raise Refused("It isn't there any more") from None
    if text is None:
        raise Refused("That file isn't text")
    home = Path.home()
    said = f"~/{path.relative_to(home).as_posix()}" if home in path.parents else path.name
    return {"text": text, "title": said, "file": path.name, "url": "", "license": ""}

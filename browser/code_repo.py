# A code project's repo: an ordinary folder of yours with Git in it, which a Constellation of the "code" kind puts what you find
# into (code_find.py finds it, code_page.py shows it). No Qt here: these wait for git, so they're run off the main thread.
#
# The folder is yours. It's never in Eclipse's own data, never deleted by Eclipse, and nothing's ever pushed from it. A commit
# holds the file that was added and SOURCES.md, which says where each came from, and never anything else you've changed.
#
# What's written has a name and words from outside, so `placed` is asked about every name: it stays in the folder, isn't
# reached through a link, and is never Git's own (".GIT/hooks/pre-commit" is, on a Mac: a program that'd be run at your next
# commit). Nothing that's added is ever run, nor marked as something that can be.

import os
import re
import signal
import subprocess
import sys
import unicodedata
from pathlib import Path

from .refused import Refused

LARGEST = 1_000_000  # (bytes of a file that's added or shown)
MOST_FILES, MOST_COMMITS = 5000, 200
ORIGINS = "SOURCES.md"
QUICK, SLOW = 15, 300  # (seconds: a commit may have hooks of yours to run, or be signed)
_RESERVED = re.compile(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?")
_SHA = re.compile(r"[0-9a-f]{7,64}")


def find_git() -> str | None:
    from .downloads import find_tool
    git = find_tool("git")
    if git == "/usr/bin/git":  # (Apple's stand-in, which puts up a window offering to install it if it's not there)
        try:
            there = subprocess.run(["/usr/bin/xcode-select", "-p"], capture_output=True, timeout=QUICK).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            there = False
        return git if there else None
    return git


def _stop(doing):
    """Git, and any hook it's running. Asked first: it takes its locks away as it goes (killed, it left the repo locked)."""
    for how in ("SIGTERM", "SIGKILL"):
        try:
            if os.name == "posix":
                os.killpg(doing.pid, getattr(signal, how))
            else:
                doing.kill()
            doing.communicate(timeout=5)
            return
        except subprocess.TimeoutExpired:
            continue
        except OSError:
            return  # (it's gone already)


def git(repo, *args, say=None, wait=QUICK, literal=True) -> tuple[bool, str, str]:
    """(whether it worked, what it said, what went wrong). It never asks anything, nor touches another repo."""
    exe = find_git()
    if exe is None:
        return False, "", "Git isn't installed"
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", "GIT_SSH_COMMAND")}
    env |= {"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "GCM_INTERACTIVE": "never", "LC_ALL": "C.UTF-8"}
    alone = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {"start_new_session": True}
    pipe = subprocess.PIPE
    try:
        doing = subprocess.Popen([exe, "-C", str(repo), *(["--literal-pathspecs"] if literal else []), "-c", "core.fsmonitor=false", "-c", "core.quotepath=off", *args],
                                 stdin=pipe, stdout=pipe, stderr=pipe, env=env, **alone)
    except OSError as error:
        return False, "", str(error)
    try:
        said, wrong = doing.communicate((say or "").encode(), timeout=wait)
    except subprocess.TimeoutExpired:
        _stop(doing)
        return False, "", "Git took too long"
    return doing.returncode == 0, said.decode(errors="replace"), wrong.decode(errors="replace").strip()


# --- The folder ---------------------------------------------------------------------------------------------------------

def folder_name(name: str) -> str:
    """A folder for a project called this."""
    kept = re.sub(r"[^\w\- ]+", " ", unicodedata.normalize("NFC", name))
    return re.sub(r"[\s_]+", "-", kept.strip()).strip("-.")[:60].lower() or "project"


PARENTS = ("projects", "Projects", "Developer", "code", "src")  # (where people keep them. Not Documents: macOS asks about looking in there)


def suggested(name: str) -> Path:
    home = Path.home()
    parent = next((home / p for p in PARENTS if (home / p).is_dir()), home / "Eclipse Projects")
    return parent / folder_name(name)


def yours(home=None) -> list[Path]:
    """The repos you have already where people keep them, or a folder further in (~/projects/GitHub/…). Only names are looked at."""
    def inside(folder):
        try:
            return sorted(p for p in folder.iterdir() if not p.name.startswith(".") and not p.is_symlink() and p.is_dir())[:500]
        except OSError:
            return []
    found, seen, home = [], set(), home or Path.home()
    for parent in (home / p for p in PARENTS):
        if not parent.is_dir() or (real := parent.stat().st_ino) in seen:
            continue  # (projects and Projects are the same one on most Macs)
        seen.add(real)
        for folder in inside(parent):
            found += [folder] if is_repo(folder) else [p for p in inside(folder) if is_repo(p)]
    return found


def called(name: str, repos) -> Path | None:
    """The one of `repos` that's called this, if there's one: not one with nothing in it."""
    plain = lambda text: re.sub(r"[\W_]+", "", text).casefold()  # noqa: E731
    if not plain(name):
        return None

    def used(repo):
        try:
            return any(p.name != ".git" for p in repo.iterdir())
        except OSError:
            return False
    fits = [r for r in repos if plain(r.name) == plain(name) and used(r)]
    return fits[0] if len(fits) == 1 else None


def is_repo(folder) -> bool:
    folder = Path(folder)  # (none chosen is "", which would be wherever Eclipse was started)
    return folder.is_absolute() and folder.is_dir() and (folder / ".git").exists()


def unusable(folder, data=None) -> str:
    """Why this folder can't be a project's ("" if it can)."""
    if not str(folder).strip():
        return "Choose a folder for its code"
    path = Path(folder).expanduser()
    if not path.is_absolute():
        return "Give the folder's whole address, or choose one"
    path = path.resolve()
    if path == Path.home() or path in Path.home().parents:
        return "Choose a folder just for this project"
    if data is not None and (Path(data).resolve() == path or Path(data).resolve() in path.parents):
        return "That's where Eclipse keeps its own things. Choose another folder"
    if path.exists() and not path.is_dir():
        return "That's a file, not a folder"
    if not is_repo(path):
        inside = next((p for p in path.parents if (p / ".git").exists()), None)
        if inside is not None:
            return f"That's inside another repo, “{inside.name}”. Choose that one, or a folder outside it"
        if path.is_dir() and (found := next((p for deep in ("*/.git", "*/*/.git") for p in path.glob(deep)), None)):
            return f"There are other repos in there, such as “{found.parent.name}”. Choose a folder just for this project"
    return ""


def make(folder, data=None) -> Path:
    """The folder with a repo in it, made if there wasn't one. What's in it already is left as it is."""
    if wrong := unusable(folder, data):
        raise Refused(wrong)
    path = Path(folder).expanduser().resolve()
    if is_repo(path):
        return path
    if find_git() is None:
        from .downloads import install_hint
        raise Refused("Git isn't installed on this computer. " + (
            f"To add it: {install_hint('git')}" if sys.platform == "linux" else
            "On a Mac, xcode-select --install in Terminal adds it"))
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise Refused(f"That folder couldn't be made: {error.strerror}") from None
    fine, _, wrong = git(path, "init", "-q", "-b", "main")
    if not fine:
        raise Refused(f"Git couldn't start there: {wrong[-200:]}")
    return path


# --- Names, and what's in it --------------------------------------------------------------------------------------------

def _gits_own(part: str) -> bool:
    """".git" as any computer's folders might read it: whatever its capitals, unseen characters, or Windows' short name."""
    seen = "".join(c for c in unicodedata.normalize("NFKC", part) if unicodedata.category(c) not in ("Cf", "Cc", "Mn"))
    seen = seen.casefold().split(":")[0].rstrip(". ")
    return seen in (".git", ".gitmodules") or bool(re.fullmatch(r"git~\d+", seen))


def placed(repo, name: str) -> tuple[Path, str]:
    """(where a file with this name goes, its name in the repo). Refused if that's anywhere it shouldn't be."""
    name = unicodedata.normalize("NFC", name).strip().replace("\\", "/")
    parts = [p for p in name.split("/")]
    if not name or name.endswith("/"):
        raise Refused("Give it a file name")
    if name.startswith(("/", "~")) or re.match(r"[A-Za-z]:", name) or any(p in ("", ".", "..") for p in parts):
        raise Refused("Its name has to be inside the project's folder, such as lib/debounce.py")
    if any(_gits_own(p) for p in parts):
        raise Refused("Git keeps its own things under that name. Choose another")
    if len(name) > 200 or any(len(p.encode()) > 200 or _RESERVED.fullmatch(p) or p != p.strip() or p.endswith(".")
                              or re.search(r'[<>:"|?*\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]', p) for p in parts):
        raise Refused("Some computers can't have a file with that name. Choose a plainer one")
    root = Path(repo).resolve()
    path = root.joinpath(*parts)
    walk = root
    for part in parts:
        walk = walk / part
        if walk.is_symlink():
            raise Refused("That goes through a link to somewhere else. Choose another name")
    if root not in path.resolve().parents:
        raise Refused("Its name has to be inside the project's folder")
    return path, "/".join(parts)


def files(repo) -> list[str]:
    """What's in it that Git knows of, or would (not what it ignores)."""
    fine, said, _ = git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    return sorted(set(filter(None, said.split("\0"))), key=lambda f: (f.count("/") > 0, f.lower()))[:MOST_FILES] if fine else []


def words(data: bytes) -> str | None:
    """A file's text, or None if it isn't any."""
    if b"\0" in data[:8000]:
        return None
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n")


def read(repo, name) -> str:
    path, _ = placed(repo, name)
    try:
        if path.stat().st_size > LARGEST:
            raise Refused("It's too big to show here")
        text = words(path.read_bytes())
    except OSError:
        raise Refused("It isn't there any more") from None
    if text is None:
        raise Refused("It isn't text")
    return text


def changed(repo) -> list[str]:
    """What you've changed and not committed."""
    fine, said, _ = git(repo, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames")
    return [entry[3:] for entry in said.split("\0") if len(entry) > 3] if fine else []


# --- Putting something in it --------------------------------------------------------------------------------------------

def _one_line(text, most=300) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in str(text or "")).split())[:most]


def origin_lines(name, origin) -> str:
    """What SOURCES.md says about a piece."""
    said = [f"## {_one_line(name)}", ""]
    if origin.get("title"):
        said.append(f"- From: {_one_line(origin['title'])}")
    if origin.get("url"):
        said.append(f"- Address: <{_one_line(origin['url'], 1000).replace('>', '%3E').replace('<', '%3C')}>")
    if origin.get("lines"):
        said.append(f"- Lines: {_one_line(origin['lines'])}")
    said.append(f"- License: {_one_line(origin.get('license')) or 'not known: check before you share it'}")
    said.append(f"- Added: {_one_line(origin['day'])}")
    if origin.get("note"):
        said.append(f"- Note: {_one_line(origin['note'], 1000)}")
    return "\n".join(said) + "\n"


def _author(repo) -> list[str]:
    """Git won't commit without a name: Eclipse's own, for one who's never given theirs."""
    known = all(git(repo, "config", key)[1].strip() for key in ("user.name", "user.email"))
    return [] if known else ["-c", "user.name=Eclipse", "-c", "user.email=eclipse@localhost"]


def _ready(repo):
    """Refused if a commit now would go wrong: with conflicts in it, or where you'd lose it."""
    _, said, _ = git(repo, "rev-parse", *(x for name in _MIDDLE for x in ("--git-path", name)))
    middle = next((what for at, what in zip(said.splitlines(), _MIDDLE.values()) if (Path(repo) / at).exists()), "")
    if middle or git(repo, "ls-files", "-z", "--unmerged")[1]:
        raise Refused(f"There's a {middle or 'merge'} going on in this repo. Finish it first, or give it up")
    if not git(repo, "symbolic-ref", "-q", "HEAD")[0]:
        raise Refused("This repo isn't on a branch now, so what's committed could be lost. Switch to one first, such as with git switch main")


_MIDDLE = {"MERGE_HEAD": "merge", "CHERRY_PICK_HEAD": "cherry-pick", "REVERT_HEAD": "revert", "rebase-merge": "rebase", "rebase-apply": "rebase"}


def _spelled(repo, name) -> str:
    """The name with the capitals it has already: src/new.py for SRC/new.py, where those are one folder. Git tells them apart."""
    at, out = Path(repo), []
    for part in name.split("/"):
        try:
            there = os.listdir(at) if (at / part).exists() else []
        except OSError:
            there = []
        if part not in there:
            same = lambda n: unicodedata.normalize("NFC", n)  # noqa: E731
            part = next((same(n) for n in there if same(n).casefold() == part.casefold()), part)
        out.append(part)
        at /= part
    return "/".join(out)


def _ignored(repo, name) -> bool:
    return git(repo, "check-ignore", "-q", "--", name, literal=False)[0]  # (it only takes names, and won't have the option)


def _commit(repo, names, message, cleanup) -> tuple[bool, str]:
    """Those files as they are now, and nothing else. If Git won't, what you'd staged is as it was."""
    new = [n for n in git(repo, "ls-files", "-z", "--others", "--", *names)[1].split("\0") if n]
    fine, _, wrong = git(repo, "add", "--intent-to-add", "--", *new) if new else (True, "", "")
    if fine:
        fine, _, wrong = git(repo, *_author(repo), "commit", "-q", f"--cleanup={cleanup}", "-F", "-", "--only", "--", *names, say=message, wait=SLOW)
    if not fine and new:
        git(repo, "reset", "-q", "--", *new)
    return fine, wrong


def add(repo, name, text, origin, more=False) -> dict:
    """`text` as a new file (or, `more`, at the end of one that's there), committed with where it came from. {"file", "commit",
    "wrong"}: `wrong` says why it's there but not committed."""
    if not is_repo(repo):
        raise Refused("The project's folder isn't there any more, or has no repo in it")
    _ready(repo)
    path, name = placed(repo, _spelled(repo, placed(repo, name)[1]))
    if name.casefold() == ORIGINS.casefold():
        raise Refused(f"{ORIGINS} says where everything came from. Choose another name")
    text = text.replace("\r\n", "\n").rstrip("\n") + "\n"
    if len(text.encode()) > LARGEST:
        raise Refused("It's too big to add (1 MB at most)")
    if _ignored(repo, name):
        raise Refused(f"Your .gitignore leaves out {name}, so it couldn't be committed. Choose another name")
    dirty = {c.casefold() for c in changed(repo)}
    if name.casefold() in dirty and (more or not path.exists()):
        raise Refused(f"You have changes in {name} that aren't committed. Commit them first, so they aren't mixed in with this")
    if more:
        read(repo, name)  # (it's there, it's text, and not too big)
        before = path.read_bytes()  # (what's there stays as it is, byte for byte; and what's added ends its lines the same way)
        ends = b"\r\n" if b"\r\n" in before else b"\n"
        gap = b"" if not before.strip() else ends if before.endswith(b"\n") else ends * 2
        with open(path, "ab") as out:
            out.write(gap + text.encode().replace(b"\n", ends))
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(path, "xb") as out:  # (never over one that's there)
                out.write(text.encode())
        except FileExistsError:
            raise Refused(f"There's a {name} already. Choose another name") from None
        os.chmod(path, 0o644)
    ours = [name]
    try:
        sources, listed = placed(repo, _spelled(repo, ORIGINS))
        fresh = not sources.exists()
        with open(sources, "a", encoding="utf-8", newline="\n") as out:
            out.write(("# Where this code came from\n\n" if fresh else "\n") + origin_lines(name, origin))
        if ORIGINS.casefold() not in dirty and not _ignored(repo, listed):
            ours.append(listed)
    except (OSError, Refused):
        pass  # (the commit says it too)
    message = f"{'Add to' if more else 'Add'} {name}\n\n" + "\n".join(filter(None, [
        f"From: {_one_line(origin.get('title'))}" if origin.get("title") else "", _one_line(origin.get("url"), 1000),
        f"Lines: {_one_line(origin['lines'])}" if origin.get("lines") else "",
        f"License: {_one_line(origin.get('license')) or 'not known'}", _one_line(origin.get("note"), 1000)]))
    fine, wrong = _commit(repo, ours, message, "verbatim")
    sha = git(repo, "rev-parse", "HEAD")[1].strip() if fine else ""
    return {"file": name, "commit": sha, "wrong": "" if fine else wrong[-300:] or "Git wouldn't commit it"}


# --- Committing what you've changed --------------------------------------------------------------------------------------

def guarded(name) -> bool:
    """Whether a file looks like it holds keys or passwords."""
    from .code_find import secret
    return secret(name)


def working(repo, name) -> str:
    """What you've changed in one file, as Git writes it; or all of one it doesn't know of yet."""
    if name not in changed(repo):
        return ""
    known = git(repo, "ls-files", "--error-unmatch", "--", name)[0]
    if known and git(repo, "rev-parse", "--verify", "HEAD")[0]:
        return git(repo, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "HEAD", "--", name)[1][:400_000]
    try:
        return "".join(f"+{line}\n" for line in read(repo, name).split("\n"))[:400_000]
    except Refused as why:
        return str(why)


def commit(repo, names, message) -> str:
    """Those files as they are now, and nothing else (what else you'd staged stays staged). The commit's id."""
    message = message.strip()
    if not message:
        raise Refused("Say what you changed first")
    there = set(changed(repo))
    names = [n for n in names if n in there]
    if not names:
        raise Refused("There's nothing to commit in those any more")
    if inner := next((n for n in names if n.endswith("/")), None):
        raise Refused(f"{inner} is a repo of its own: only a pointer to it would be committed, with none of its files")
    _ready(repo)
    fine, wrong = _commit(repo, names, message, "whitespace")
    if not fine:
        raise Refused(f"Git wouldn't commit it: {wrong[-300:] or 'it gave no reason'}")
    return git(repo, "rev-parse", "HEAD")[1].strip()


# --- What's happened in it ----------------------------------------------------------------------------------------------

def history(repo, name="") -> list[dict]:
    """[{"commit", "who", "at", "title", "more"}], the latest first."""
    fine, said, _ = git(repo, "log", f"-n{MOST_COMMITS}", "--no-show-signature", "--format=%H%x00%an%x00%at%x00%s%x00%b%x1e", *(["--", name] if name else []))
    out = []
    for entry in said.split("\x1e") if fine else []:
        parts = entry.strip("\n").split("\0")
        if len(parts) == 5 and parts[2].isdigit():
            out.append({"commit": parts[0], "who": parts[1], "at": int(parts[2]), "title": parts[3], "more": parts[4].strip()})
    return out


def difference(repo, commit) -> str:
    """What a commit changed, as Git writes it."""
    if not _SHA.fullmatch(commit):
        return ""
    fine, said, _ = git(repo, "show", "--no-ext-diff", "--no-textconv", "--no-color", "--no-show-signature", "--format=", "-p", commit)
    each = re.split(r"(?m)^(?=diff --git )", said) if fine else []
    return "".join(sorted(each, key=lambda part: part.startswith(f"diff --git a/{ORIGINS} ")))[:400_000]  # (the code first)

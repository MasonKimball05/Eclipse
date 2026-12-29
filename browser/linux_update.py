# Updates for Eclipse on Linux: the same releases as on a Mac, from GitHub (release_update.py), as their source, which is
# what Eclipse runs from there (a folder with run-linux.sh in it and its Python in .venv).
#
# A release's source is a file of its own on GitHub, with a small one beside it saying which build it is and its checksum,
# signed with the maker's key (update_key.py has the public half; tools/sign_linux.py makes both). One that isn't signed, or
# is for another build, or whose source isn't the one signed for, is never put in, whoever put it on GitHub. (With no key in
# update_key.py yet, it's what GitHub packs for the release's tag, with only the connection to GitHub checked.)
# Before it's put in:
#   - it's unpacked out of the way (.update, in Eclipse's folder), with nothing in it reaching outside
#   - what it needs is installed beside it if that's changed, in a .venv of its own: the one you're using isn't touched
#   - it's opened far enough to see that it can be
# It goes in once Eclipse has quit, by renaming and nothing else: nothing's deleted, what it replaces waits in .update till
# the new one has run a while. If it doesn't start, the old one's put back. Anything else in the folder is left alone.

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from . import net, release_update, update_key
from .release_update import Canceled, Failed

SOURCE = f"https://github.com/{release_update.REPOSITORY}/archive/refs/tags/{{tag}}.tar.gz"
ARCHIVE, SIGNED, FORMAT = "Eclipse-linux.tar.gz", "Eclipse-linux.json", "eclipse-linux-update-1"
BUILD = re.compile(r"\(build (\d{12})\)")
NEEDED = ("main.py", "run-linux.sh", "requirements.txt", "browser/app.py", "browser/linux_update.py")
STARTED = "started"  # (in .update: the new copy writes it once it's been running a few seconds)


def work_dir(home: Path) -> Path:
    """On Eclipse's own disk, so that putting an update in is only renames."""
    return home / ".update"


def build_of(home: Path) -> int:
    """Which build a copy is (its BUILD file, written as an update's got ready); 0 for one copied here by hand."""
    try:
        found = BUILD.search((home / "BUILD").read_text(encoding="utf-8"))
    except OSError:
        return 0
    return int(found.group(1)) if found else 0


def _number(version: str) -> tuple:
    found = re.search(r"\d+(?:\.\d+)+", version)
    return tuple(int(n) for n in found.group().split(".")) if found else ()


def version_of(home: Path) -> tuple:
    """The version a copy's code is of, by its release notes, () if they don't say."""
    try:
        notes = (home / "browser" / "release_notes.py").read_text(encoding="utf-8")
    except OSError:
        return ()
    found = re.search(r"^# (\d+(?:\.\d+)+)\s*$", notes, re.M)
    return _number(found.group(1)) if found else ()


def checked(beside, build: int, keys=None) -> dict:
    """What the file beside a release's source says of it, once its signature's been checked. ValueError if it's not to be trusted."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        said, signature = beside["signed"].encode(), base64.b64decode(beside["signature"], validate=True)
    except (TypeError, KeyError, AttributeError, ValueError):
        raise ValueError("it isn't signed") from None
    for key in update_key.KEYS if keys is None else keys:
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(key)).verify(signature, said)
            break
        except InvalidSignature:
            continue
    else:
        raise ValueError("its signature isn't Eclipse's")
    of = json.loads(said)
    # (an old release's own files, put on a newer one, are signed too)
    if of.get("format") != FORMAT or of.get("build") != build or not re.fullmatch(r"[0-9a-f]{64}", str(of.get("sha256"))):
        raise ValueError("its signature is for something else")
    return of


def inspect(home: Path, fetch=release_update._fetch_json) -> dict:
    """Like release_update.inspect."""
    from .shortcuts import for_here
    try:
        release = fetch(release_update.LATEST)
    except Exception as error:  # (offline, GitHub down, rate limited: all just "try later")
        return {"state": "unavailable", "reason": f"Couldn't reach GitHub: {net.describe(error)}."}
    tag, name = str(release.get("tag_name", "")), release.get("name") or ""
    number = tag.removeprefix(release_update.TAG_PREFIX)
    build = int(number) if tag != number and re.fullmatch(r"\d{12}", number) else 0
    mine = build_of(home)
    # (one with no build of its own goes by its version: newer code, copied here before its release, isn't put back)
    if not build or build <= mine or (not mine and version_of(home) > _number(name)):
        return {"state": "current", "behind": 0}
    body = for_here(release_update.NEEDS.sub("", release.get("body") or "").strip())
    found = {"behind": 1, "build": build, "url": SOURCE.format(tag=tag), "size": 0, "version": name or tag,
             "subjects": release_update.notes(body), "notes": body[:6000]}
    if not os.access(home, os.W_OK):
        return {**found, "state": "blocked", "reason": f"This account can't change {home}."}
    if update_key.KEYS:
        assets = {a.get("name"): a for a in release.get("assets") or [] if isinstance(a, dict)}
        if ARCHIVE not in assets or SIGNED not in assets:
            return {**found, "state": "blocked", "reason": "This update isn't signed, so Eclipse won't put it in."}
        try:
            beside = fetch(assets[SIGNED]["browser_download_url"])
        except Exception as error:
            return {"state": "unavailable", "reason": f"Couldn't reach GitHub: {net.describe(error)}."}
        try:
            of = checked(beside, build)
        except ValueError as why:
            return {**found, "state": "blocked", "reason": f"This update can't be trusted ({why}), so Eclipse won't put it in."}
        found.update(url=assets[ARCHIVE]["browser_download_url"], size=int(of.get("size") or 0), sha256=of["sha256"])
    return {**found, "state": "available"}


def start(found: dict, after, home: Path) -> release_update.Download:
    return release_update.start(found, after, work_dir(home), ".tar.gz")


def unpack(archive: Path, into: Path) -> Path | None:
    """The one folder inside, as into/new: nothing in it may land outside, or point there."""
    try:
        into.mkdir(parents=True)
        with tarfile.open(archive) as packed:
            packed.extractall(into / "all", filter="data")
        inside = list((into / "all").iterdir())
        if len(inside) != 1 or not all((inside[0] / name).is_file() for name in NEEDED):
            return None
        return inside[0].rename(into / "new")
    except (tarfile.TarError, EOFError, OSError):  # (OSError: a gzip that's damaged, too)
        return None


def _requirements_hash(folder: Path) -> str:
    return hashlib.sha1((folder / "requirements.txt").read_bytes()).hexdigest()  # (as run-linux.sh reckons it)


def _run(*command, **how) -> tuple[int, str]:
    try:
        done = subprocess.run([str(c) for c in command], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              timeout=1800, **how)
    except (OSError, subprocess.TimeoutExpired) as error:
        return 1, str(error)
    return done.returncode, (done.stderr or done.stdout).strip()


def get_python(new: Path, home: Path, run=_run) -> tuple[Path | None, str]:
    """The Python the new copy runs with: the one here, or a .venv of its own if what it needs has changed."""
    try:
        have = (home / ".venv" / ".requirements-hash").read_text().strip()
    except OSError:
        have = ""
    if have == _requirements_hash(new):
        return home / ".venv" / "bin" / "python", ""
    python = new / ".venv" / "bin" / "python"
    code, _ = run(sys.executable, "-m", "venv", "--copies", new / ".venv")  # (copies: see run-linux.sh)
    if code == 0:
        code, _ = run(python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", new / "requirements.txt")
    if code != 0:
        return None, "Installing what it needs failed (are you online, with room on this disk?). Try again in a while."
    (new / ".venv" / ".requirements-hash").write_text(_requirements_hash(new) + "\n")
    return python, ""


def opens(new: Path, python: Path, run=_run) -> bool:
    """Whether its code loads, with the Python it'll have: out of sight, with nothing of yours."""
    with tempfile.TemporaryDirectory(prefix="eclipse-check-") as data:
        env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "ECLIPSE_DATA_DIR": data, "PYTHONDONTWRITEBYTECODE": "1"}
        return run(python, "-c", "import browser.app, browser.window", cwd=new, env=env)[0] == 0


def prepare(download, home: Path) -> tuple[Path | None, str]:
    """Fetch a release and get it ready: (its folder, "") or (None, why). Canceled part way, what came is deleted."""
    archive = download.to
    folder = archive.with_name(archive.name.removesuffix(".tar.gz"))
    new, why = None, ""
    try:
        download.fetch()
        download.check()
        download.phase = "unpacking"
        if update_key.KEYS and hashlib.sha256(archive.read_bytes()).hexdigest() != download.found.get("sha256"):
            archive.unlink(missing_ok=True)
            return None, "What came isn't what was signed for, so it wasn't put in. Try again in a while."
        new = unpack(archive, folder)
        archive.unlink(missing_ok=True)
        download.check()
        if new is None:
            why = "The download wasn't a working copy, or there isn't room on this disk to unpack it. Try again in a while."
        else:
            found = download.found
            (new / "BUILD").write_text(f"{found['version']} (build {found['build']})\n", encoding="utf-8")
            download.phase = "installing"
            python, why = get_python(new, home)
            download.check()
            if python is not None:
                download.phase = "checking"
                if not opens(new, python):
                    why = "The new version doesn't open on this computer, so it wasn't put in."
                download.check()
    except Canceled:
        archive.unlink(missing_ok=True)
        shutil.rmtree(folder, ignore_errors=True)
        return None, "Canceled"
    except Failed as error:
        return None, str(error)
    if why:
        shutil.rmtree(folder, ignore_errors=True)
        return None, why
    return new, ""


# Run by /bin/sh once this process has quit: $0 its pid, $1 Eclipse's folder, $2 the update's (the new copy is new, in
# it), $3 the file the new copy writes once it's started, $4 "open", or nothing when it's going in as you quit.
#   - another copy still running from this folder: nothing's changed
#   - each thing in the new copy takes the place of the one of its name; all of them go back if any can't
#   - opened, and gone again before it said it had started: the old one's put back, and opened
# Nothing is deleted here: what's replaced goes to "old", and what's put out again to "failed", both in the update's folder.
SWAP = r'''
home=${1:?}; update=${2:?}; started=${3:?}; opening=$4
new="$update/new"; old="$update/old"; failed="$update/failed"; names="$update/names"
pat=$(printf '%s' "$home/main.py" | sed 's/[][\.*^$(){}?+|]/\\&/g')
running() { pgrep -f "$pat" >/dev/null; }
begin() { "$home/run-linux.sh" >/dev/null 2>&1 </dev/null & child=$!; }
leave() { [ -z "$opening" ] || running || begin; exit 0; }
put_back() {
  mkdir -p "$failed"
  while IFS= read -r n; do
    [ -e "$old/$n" ] || continue
    [ ! -e "$home/$n" ] || mv "$home/$n" "$failed/$n"
    mv "$old/$n" "$home/$n"
  done < "$names"
}
while kill -0 "$0" 2>/dev/null; do sleep 0.2; done
i=0; while running && [ $i -lt "${ECLIPSE_QUIT_WAIT:-300}" ]; do sleep 0.2; i=$((i+1)); done
running && leave
[ -f "$new/main.py" ] && mkdir "$old" && ls -A "$new" > "$names" || leave
while IFS= read -r n; do
  if [ -e "$home/$n" ] && ! mv "$home/$n" "$old/$n"; then put_back; leave; fi
  mv "$new/$n" "$home/$n" || { put_back; leave; }
done < "$names"
[ -n "$opening" ] || exit 0
begin
i=0
while [ ! -e "$started" ] && kill -0 "$child" 2>/dev/null && [ $i -lt "${ECLIPSE_SWAP_WAIT:-450}" ]; do
  sleep 0.2; i=$((i+1))
done
if [ ! -e "$started" ] && ! running; then put_back; begin; fi
'''


def swap_command(home: Path, new: Path, pid: int, opening=True) -> list[str]:
    """What puts the new copy in place once this one's quit, and opens it (opening=False: only puts it there)."""
    started = work_dir(home) / STARTED
    started.unlink(missing_ok=True)  # (said by an update before this one)
    return ["/bin/sh", "-c", SWAP, str(pid), str(home), str(new.parent), str(started), "open" if opening else ""]


def mark_started(home: Path):
    if work_dir(home).exists():
        (work_dir(home) / STARTED).touch()


def tidy(home: Path):
    """What the last update left (the copy before it), once this one has run a while."""
    shutil.rmtree(work_dir(home), ignore_errors=True)

"""Your Eclipse on another computer: Spaces, tabs, settings, notes, extensions and the rest, sent over SSH.

    ./run.sh --send-to mini        (a computer you can `ssh` to, with Eclipse in ~/Eclipse there)

It makes the same backup as File → Back Up Everything…, copies it over, and gets it ready there, as Restore from Backup
does: it's swapped in the next time Eclipse opens on that computer, and what was there is kept in a "before-restore-…"
folder. Nothing's changed on this one. Passwords and passkeys go locked: your recovery PIN opens them there. Sign-ins
and cookies stay here (sites tie them to this computer).
"""

import argparse
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SSH = ["-o", "ConnectTimeout=10"]


def _ready():
    from PyQt6.QtCore import QCoreApplication

    from browser import brand
    QCoreApplication.setApplicationName(brand.INTERNAL_NAME)  # (where your data lives, as app.run says it)
    QCoreApplication.setOrganizationName(brand.ORGANIZATION)


def there(host: str, command: str, **how) -> subprocess.CompletedProcess:
    return subprocess.run(["ssh", *SSH, "--", host, command], text=True, **how)


def send(host: str, folder: str) -> int:
    from browser import backup
    where = "~/" + shlex.quote(folder)
    look = there(host, f"test -x {where}/.venv/bin/python && test -f {where}/tools/send_to.py", capture_output=True)
    if look.returncode == 255:
        print(f"Couldn't reach {host}: {look.stderr.strip()}", file=sys.stderr)
        return 1
    if look.returncode:
        print(f"There's no Eclipse ready in ~/{folder} on {host}: copy it there and run ./run-linux.sh once.", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory(prefix="eclipse-send-") as made:  # (only you can read it, and it goes at the end)
        path = Path(made) / "backup.zip"
        backup.create(path)
        about = backup.describe(path)
        spaces, tabs = len(about["spaces"]), about["tabs"]
        print(f"Sending {spaces} Space{'s' * (spaces != 1)} and {tabs} tab{'s' * (tabs != 1)} ({path.stat().st_size / 1e6:.0f} MB)…")
        # Through the one connection, into a folder only you can read there, gone again whatever happens
        with path.open("rb") as data:
            done = there(host, 'umask 077; d=$(mktemp -d) || exit 1; trap \'rm -rf "$d"\' EXIT; cat > "$d/backup.zip" && '
                               f'{where}/.venv/bin/python {where}/tools/send_to.py --receive "$d/backup.zip"', stdin=data)
    if done.returncode:
        print("It didn't go in: nothing's changed there.", file=sys.stderr)
        return 1
    print(f"Done. On {host}, quit Eclipse if it's open, then open it again. For your passwords, enter your recovery PIN "
          "there (Settings → Passwords → Recover…).")
    return 0


def receive(path: str) -> int:
    from browser import backup
    try:
        backup.stage(Path(path))
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def main() -> int:
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("host", nargs="?", help="the computer, as you'd `ssh` to it")
    ask.add_argument("--folder", default="Eclipse", help="Eclipse's folder in your home folder there")
    ask.add_argument("--receive", metavar="FILE", help=argparse.SUPPRESS)
    asked = ask.parse_args()
    os.umask(0o077)
    if not asked.receive and not asked.host:
        ask.error("which computer?")
    _ready()
    return receive(asked.receive) if asked.receive else send(asked.host, asked.folder)


if __name__ == "__main__":
    sys.exit(main())

"""The signed source Eclipse on Linux updates from (browser/linux_update.py checks it).

    ./run.sh --make-update-key      once: makes the signing key

The key's private half is kept in this Mac's Keychain ("Eclipse Linux Updates") and never written anywhere else. Its public
half goes in browser/update_key.py, to commit. From then on every release (tools/release.py) has two more files: the
source, and a small one with its version, build and checksum, signed.

Keep a copy of the private half somewhere safe (a password manager): copies already out there only take updates signed with
it, so if it's lost they'd have to be put in by hand once more. To read it:
    security find-generic-password -s "Eclipse Linux Updates" -w
"""

import argparse
import base64
import gzip
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SERVICE, ACCOUNT = "Eclipse Linux Updates", "eclipse"
KEY_FILE = ROOT / "browser" / "update_key.py"


def _kept(keychain=()) -> str:
    done = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", SERVICE, "-a", ACCOUNT, "-w", *keychain], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else ""


def _keep(secret: str, keychain=()):
    # (told on its input: on the command line, any program running then could read it)
    words = " ".join(f'"{w}"' for w in ("add-generic-password", "-s", SERVICE, "-a", ACCOUNT, "-w", secret, *keychain))
    subprocess.run(["/usr/bin/security", "-i"], input=words + "\n", capture_output=True, text=True)
    if _kept(keychain) != secret:
        raise SystemExit("The Keychain didn't keep the key, so nothing was changed.")


def _public(secret: str) -> str:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return base64.b64encode(Ed25519PrivateKey.from_private_bytes(base64.b64decode(secret)).public_key().public_bytes_raw()).decode()


def make_key(key_file: Path = KEY_FILE, keychain=()):
    secret = _kept(keychain)
    if secret:
        print("This Mac already has the key.")
    else:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        secret = base64.b64encode(Ed25519PrivateKey.generate().private_bytes_raw()).decode()
        _keep(secret, keychain)
        print(f"Made the key, and kept it in your Keychain as “{SERVICE}”.")
    public, text = _public(secret), key_file.read_text(encoding="utf-8")
    if public in text:
        print("Its public half is already in browser/update_key.py.")
        return
    now = re.search(r"^KEYS: tuple\[str, \.\.\.\] = \((.*)\)$", text, re.M)
    if now is None:
        raise SystemExit("browser/update_key.py isn't as it should be")
    have = [k for k in re.findall(r'"([^"]+)"', now.group(1))]
    line = "KEYS: tuple[str, ...] = (" + "".join(f'"{k}", ' for k in [public, *have]).rstrip(" ") + ")"
    key_file.write_text(text.replace(now.group(0), line), encoding="utf-8")
    print("Its public half is in browser/update_key.py: commit that. Keep a copy of the private half somewhere safe, such as your\n"
          f"password manager. This shows it:   security find-generic-password -s \"{SERVICE}\" -w")


def signed(archive: Path, build: int, version: str, secret: str) -> dict:
    """What goes beside the source: what it is, and the signature of just that."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from browser.linux_update import FORMAT
    data = archive.read_bytes()
    said = json.dumps({"format": FORMAT, "build": int(build), "version": version, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)})
    key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(secret))
    return {"signed": said, "signature": base64.b64encode(key.sign(said.encode())).decode()}


def pack(commit: str, build, version: str, into: Path, keychain=()) -> list[Path]:
    """The source at `commit` and its signature, as files for a release; none where there's no key to check them by yet."""
    from browser import linux_update, update_key
    if not update_key.KEYS:
        print("Linux: no signing key yet (./run.sh --make-update-key), so this release's source isn't signed.")
        return []
    secret = _kept(keychain)
    if not secret or _public(secret) not in update_key.KEYS:
        raise SystemExit("Can't sign the Linux update: this Mac's Keychain hasn't got the key in browser/update_key.py. Nothing was published.")
    packed = subprocess.run(["git", "archive", "--format=tar", f"--prefix=Eclipse-{build}/", commit], cwd=ROOT, capture_output=True, check=True).stdout
    archive, beside = into / linux_update.ARCHIVE, into / linux_update.SIGNED
    archive.write_bytes(gzip.compress(packed, mtime=0))
    beside.write_text(json.dumps(signed(archive, build, version, secret)), encoding="utf-8")
    linux_update.checked(json.loads(beside.read_text(encoding="utf-8")), int(build))  # (as the copies out there will)
    return [archive, beside]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="The key Eclipse's Linux updates are signed with")
    parser.add_argument("--make-key", action="store_true", required=True)
    parser.parse_args()
    make_key()

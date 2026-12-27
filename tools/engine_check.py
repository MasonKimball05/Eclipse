"""Is there a newer Qt (its web engine above all) than the one Eclipse is kept to in requirements.txt? The engine is
where a browser's security fixes come from, and the pins there mean it never updates by itself.

    python tools/engine_check.py            says so here
    python tools/engine_check.py --issue    and opens an issue on GitHub, or updates the one that's open
                                            (.github/workflows/engine.yml, once a week)

Only asks PyPI, and sends nothing about you or this copy."""

import argparse
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = "PyQt6-WebEngine-Qt6"
TITLE = "Newer browser engine: "


def pins(text: str) -> dict[str, str]:
    """{package: what it's kept to ("6.11.*")} for each Qt package requirements.txt names with ==."""
    return dict(re.findall(r"^(PyQt6[\w-]*)==([\w.*]+)", text, re.M))


def number(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in version.split("."))


def allowed(version: str, pin: str) -> bool:
    return version.startswith(pin[:-1]) if pin.endswith("*") else version == pin


def releases(package: str, fetch=None) -> dict[str, dict]:
    """{version: {"on": its day, "macos": the oldest macOS its Mac wheel says, or ""}}, betas left out."""
    if fetch is None:
        def fetch(name):
            with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/json", timeout=30) as answer:
                return json.load(answer)
    found = {}
    for version, files in fetch(package).get("releases", {}).items():
        if not re.fullmatch(r"[\d.]+", version) or not files or all(f.get("yanked") for f in files):
            continue
        mac = [m for f in files for m in re.findall(r"macosx_(\d+)_(\d+)_(?:universal2|arm64)", f["filename"])]
        found[version] = {"on": files[0]["upload_time"][:10], "macos": ".".join(max(mac, key=lambda m: tuple(map(int, m)))) if mac else ""}
    return found


def compare(kept: dict[str, str], fetch=None) -> list[dict]:
    """Each package with something newer than its pin lets in: {"package", "ours", "newest", "on", "macos"}."""
    behind = []
    for package, pin in kept.items():
        known = releases(package, fetch)
        if not known:
            continue
        newest = max(known, key=number)
        ours = max((v for v in known if allowed(v, pin)), key=number, default=pin)
        if not allowed(newest, pin):
            behind.append({"package": package, "ours": ours, "newest": newest, **known[newest]})
    return behind


def report(behind: list[dict]) -> str:
    rows = "\n".join(f"| {b['package']} | {b['ours']} | {b['newest']} | {b['on']} | {b['macos'] or '–'} |" for b in behind)
    return ("Qt has a newer release than `requirements.txt` lets Eclipse use. Its web engine carries Chromium's security "
            "fixes, so an old one leaves known holes open.\n\n"
            "| Package | Eclipse's | Newest | Released | Built for macOS |\n|---|---|---|---|---|\n" + rows +
            "\n\n- What each engine has: https://wiki.qt.io/QtWebEngine/ChromiumVersions\n"
            "- Try it in a virtualenv of its own first: `tools/smoke.py`, the unit tests, then `tools/live_tests.py`.\n"
            "- The macOS here is the package's label. What it really needs is in the library (`otool -l … | grep minos`): "
            "check it before dropping anyone.\n- Move all of the Qt packages together.\n")


def tell_github(title: str, body: str, run=subprocess.run, start: str = TITLE):
    """One open issue about it (whose title starts with `start`), whatever happens: made, or brought up to date."""
    listed = run(["gh", "issue", "list", "--state", "open", "--search", f'in:title "{start.strip()}"', "--json", "number,title"],
                 capture_output=True, text=True, check=True).stdout
    open_ = [i for i in json.loads(listed or "[]") if i["title"].startswith(start)]
    if open_:
        run(["gh", "issue", "edit", str(open_[0]["number"]), "--title", title, "--body", body], check=True)
    else:
        run(["gh", "issue", "create", "--title", title, "--body", body], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--issue", action="store_true", help="say so in a GitHub issue")
    asked = parser.parse_args()
    behind = compare(pins((ROOT / "requirements.txt").read_text()))
    if not behind:
        print("Eclipse is on the newest Qt.")
        return
    body = report(behind)
    print(body)
    if asked.issue:
        engine = next((b for b in behind if b["package"] == ENGINE), behind[0])
        tell_github(f"{TITLE}{engine['package']} {engine['newest']}", body)


if __name__ == "__main__":
    sys.exit(main())

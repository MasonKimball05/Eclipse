"""What Eclipse knows of other people's sites is in browser/sites.py, and tools/site_check.py's verdicts on them."""
import re
import sys
from pathlib import Path

from browser import sites

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import site_check as check  # noqa: E402

THERE, GONE, UNKNOWN = check.THERE, check.GONE, check.UNKNOWN


def test_youtubes_parts_are_named_in_one_place():
    named = re.compile(r"\b(ytd-|ytp-|tp-yt-|yt-lockup|ytInitial)[-\w]*")
    for path in (ROOT / "browser").rglob("*.py"):
        code = "\n".join(line for line in path.read_text(encoding="utf-8").split("\n") if not line.lstrip().startswith("#"))
        assert path.name == "sites.py" or not named.search(code), path.name


def test_a_part_is_gone_only_if_its_missing_both_times():
    two = [("a", ""), ("b", "")]
    first, second = check.verdicts(two, [False, False], False), check.verdicts(two, [True, False], False)
    assert check.both(first, second) == [("a", THERE), ("b", GONE)]


def test_a_page_that_never_came_or_asks_if_youre_a_robot_says_nothing():
    assert check.verdicts([("a", "")], None, False) == [("a", UNKNOWN)]
    assert check.verdicts([("a", ""), ("b", "")], [True, False], True) == [("a", THERE), ("b", UNKNOWN)]
    assert check.both([("a", GONE)], [("a", UNKNOWN)]) == [("a", UNKNOWN)]


def test_the_report_names_the_page_and_whats_gone():
    said = check.report({"https://site.example/": [("Its button", GONE), ("Its name", THERE)]})
    assert "https://site.example/" in said and "**gone**: Its button" in said and "✓: Its name" in said


def test_every_check_is_something_to_ask():
    for page, checks in sites.CHECKS.items():
        assert page.startswith("https://") and checks and all(what and asked for what, asked in checks)


def test_the_issue_is_found_again_by_its_own_title():
    import json
    import subprocess

    from engine_check import tell_github
    ran = []

    def run(args, **_k):
        ran.append(args)
        return subprocess.CompletedProcess(args, 0, json.dumps([{"number": 7, "title": "Websites changed: The player"}]))
    tell_github("Websites changed: Another", "…", run=run, start=check.TITLE)
    assert ran[1][:4] == ["gh", "issue", "edit", "7"]

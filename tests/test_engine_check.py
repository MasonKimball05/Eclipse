"""tools/engine_check.py: whether Qt has a newer engine than requirements.txt lets Eclipse use."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import engine_check  # noqa: E402


def _pypi(name):
    def of(day, mac):
        return [{"upload_time": f"{day}T00:00:00", "filename": f"x-{mac}.whl", "yanked": False}]
    return {"releases": {"6.11.2": of("2026-08-23", "macosx_11_0_arm64"), "6.9.0": of("2025-04-08", "macosx_11_0_arm64"),
                         "6.140.1": of("2026-12-18", "macosx_14_0_universal2"), "7.0.0b1": of("2026-12-20", "macosx_14_0_arm64"),
                         "6.150.0": [{**of("2026-12-21", "x")[0], "yanked": True}]}}


def test_a_newer_engine_is_found_and_a_beta_or_a_withdrawn_one_isnt():
    kept = engine_check.pins("# Qt\nPyQt6-WebEngine-Qt6==6.11.*\nqtawesome>=1.4\n")
    assert kept == {"PyQt6-WebEngine-Qt6": "6.11.*"}
    found, = engine_check.compare(kept, _pypi)
    assert (found["ours"], found["newest"], found["macos"]) == ("6.11.2", "6.140.1", "14.0")
    assert "6.140.1" in engine_check.report([found])
    assert engine_check.compare({"PyQt6-WebEngine-Qt6": "6.140.*"}, _pypi) == []


def test_eclipses_own_requirements_name_the_engine():
    assert engine_check.ENGINE in engine_check.pins((engine_check.ROOT / "requirements.txt").read_text())


def test_theres_only_ever_one_issue_about_it():
    asked = []

    def gh(command, **_):
        asked.append(command[2])
        return SimpleNamespace(stdout=json.dumps(listed))
    listed = []
    engine_check.tell_github("Newer browser engine: x", "", gh)
    listed = [{"number": 7, "title": "Newer browser engine: y"}]
    engine_check.tell_github("Newer browser engine: x", "", gh)
    assert asked == ["list", "create", "list", "edit"]

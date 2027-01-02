# EclipseKit (native/EclipseKit, Swift) works out a Space's look as theme.py does. This makes the fixture its tests check
# that against, and fails when theme.py's answers change: ECLIPSE_WRITE_FIXTURES=1 makes it again.

import json
import os
from pathlib import Path

from browser import theme

FIXTURE = Path(__file__).resolve().parent.parent / "native" / "EclipseKit" / "Tests" / "EclipseKitTests" / "Fixtures" / "themes.json"
COLORS = [["#8b7cf6"], ["#eab308"], ["#000000"], ["#ffffff"], ["#0b1f4b"], ["#64748b"], ["#f43f5e", "#f97316"],
          ["#14b8a6", "#3b82f6", "#a855f7"], ["#ffffff", "#000000"]]


def test_the_fixture_is_what_theme_py_answers(monkeypatch):
    cases = []
    for contrast in (False, True):
        monkeypatch.setattr(theme, "_contrast", contrast)
        for colors in COLORS:
            for dark in (False, True):
                for intensity in (0, 0.5, 1):
                    for texture, amount in (("", 0.4), ("paper", 1.0)):
                        t = theme.make_theme(colors[0], dark, colors, intensity, texture=texture, amount=amount)
                        cases.append({"colors": colors, "dark": dark, "intensity": intensity, "texture": texture, "amount": amount,
                                      "contrast": contrast, "stops": [c.name() for c in t.stops], "text": t.text.name(),
                                      "accent": t.accent_text.name()})
    now = "[\n" + ",\n".join(json.dumps(c) for c in cases) + "\n]\n"
    if os.environ.get("ECLIPSE_WRITE_FIXTURES"):
        FIXTURE.write_text(now, encoding="utf-8")
    assert FIXTURE.read_text(encoding="utf-8") == now, "theme.py's answers changed: make EclipseKit's match, then ECLIPSE_WRITE_FIXTURES=1"

"""What a Space's background can have over its colors: one at a time, and how much."""
import pytest
from PyQt6.QtGui import QColor, QImage

from browser import textures, theme
from browser.models import Space
from browser.space_share import look_of
from browser.theme_editor import theme_sections, theme_values


def _space(**look):
    space = Space("Work", "#3b82f6")
    space.theme = look
    return space


def _drawn(kind, amount, dark=True, wide=400, tall=300):
    theme._smooth.clear()
    made = theme.make_theme("#3b82f6", dark=dark, texture=kind, amount=amount)
    return made, theme._smooth_gradient(made, wide, tall, 2.0)


def _apart(a: QImage, b: QImage) -> float:
    points = [(x, y) for x in range(0, a.width(), 3) for y in range(0, a.height(), 3)]
    return sum(abs(a.pixelColor(*p).lightness() - b.pixelColor(*p).lightness()) for p in points) / len(points)


@pytest.mark.parametrize("dark", [True, False])
@pytest.mark.parametrize("kind", textures.KINDS)
def test_each_goes_from_hardly_there_to_plain_to_see(qapp, kind, dark):
    plain = _drawn("", 0, dark)[1]
    little, some, most = (_apart(plain, _drawn(kind, amount, dark)[1]) for amount in (0, 0.4, 1))
    assert 0 < little < some < most < 45 and little < 3


def test_the_words_stay_readable_over_it(qapp):
    for color in ("#3b82f6", "#000000", "#ffffff", "#f5d76e", "#0b1d51"):
        for dark in (True, False):
            for kind in textures.KINDS:
                made = theme.make_theme(color, dark=dark, intensity=1, texture=kind, amount=1)
                assert min(theme.contrast(made.text, stop) for stop in made.stops) >= 5.9


def test_the_grain_you_had_is_a_little_static(qapp):
    old = theme.theme_for_space(_space(grain=True, mode="dark"))
    assert (old.texture, old.amount) == ("static", textures.AS_GRAIN)
    assert theme.theme_for_space(_space(mode="dark")).texture == ""
    assert theme.theme_for_space(_space(texture="velvet", texture_amount="lots")).texture == ""
    assert textures.of({"texture": "dots", "texture_amount": 7}) == ("dots", textures.USUAL)


def test_what_the_form_gives_is_what_is_kept(qapp):
    fields = {f["id"]: f for s in theme_sections(["#3b82f6"], {**theme.DEFAULT_SPACE_THEME, "texture": "stars", "texture_amount": 0.7}) for f in s["fields"]}
    assert fields["texture"]["value"] == "stars" and fields["texture_amount"]["value"] == 0.7
    assert fields["texture"]["options"][0]["value"] == "" and "" not in fields["texture_amount"]["shown_when"]["is"]
    color, look = theme_values({"colors": ["#112233"], "texture": "static", "texture_amount": 0.7})
    assert look["texture"] == "static" and look["texture_amount"] == 0.7 and look["grain"] is True  # (an Eclipse from before draws its grain)
    assert theme_values({"colors": ["#112233"], "texture": "dots", "texture_amount": 1})[1]["grain"] is False
    assert look_of(look) == {k: v for k, v in look.items() if k != "colors"}  # (shared, and through Sync)
    assert look_of({"texture": ["x"], "texture_amount": float("nan"), "intensity": float("nan")}) == {}
    assert theme.theme_for_space(_space(texture=["x"], intensity=float("nan"))) == theme.theme_for_space(_space())
    assert look_of({"texture": "velvet", "texture_amount": 9}) == {"texture_amount": 1.0}


def test_nothing_behind_the_words_with_more_contrast(qapp, monkeypatch):
    monkeypatch.setattr(theme, "more_contrast", lambda: True)
    assert theme.make_theme("#3b82f6", dark=True, texture="grid", amount=1).texture == ""


def test_a_tile_meets_itself(qapp):
    """No line where one ends and the next begins."""
    for kind in ("static", "paper", "linen", "brushed"):
        tile, n = textures._tile(kind), textures.SIZE
        shade = lambda x, y: (lambda c: c.alpha() * (1 if QColor(c).lightness() > 127 else -1))(tile.pixelColor(x, y))  # noqa: E731
        step = lambda a, b: sum(abs(shade(a, y) - shade(b, y)) for y in range(n)) / n  # noqa: E731
        inside = max(step(x, x + 1) for x in range(20, 200, 20))
        assert step(n - 1, 0) <= inside * 1.6 + 4, kind

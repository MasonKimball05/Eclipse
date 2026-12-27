"""What a script may write in a Moon, made safe, and how far along it says it is."""
from browser.moon_script import LONGEST, MOST_LINES, Script, clean_text, done


def test_its_words_are_made_safe():
    assert clean_text("  Frame  120\r\n\r\n40%\x07\x1b ") == "Frame 120\n40%"
    assert len(clean_text("a" * 5000)) == LONGEST
    assert len(clean_text("\n".join("abcdefghij")).split("\n")) == MOST_LINES


def test_how_far_along():
    assert [done(t) for t in ("40%", "Frame 120\n12.5 %", "All 100%", "no", "250%", "up -5%", "x12%")] == \
        [0.4, 0.125, 1.0, None, None, None, None]


def test_its_record():
    assert Script.clean({"name": " Render ", "text": "4%", "at": 12.5}) == {"name": "Render", "text": "4%", "at": 12.5}
    assert Script.clean({"name": "R", "text": 4, "at": True}) == {"name": "R", "text": "", "at": 0}
    assert Script.clean({"name": " "}) is None and Script.clean(None) is None

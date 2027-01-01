"""A photo of a page's lines, as words to quote (browser/page_photo.py)."""
from browser import page_photo


def line(text, x=0.1, wide=0.8):
    return [text, x, 0.1, wide, 0.02]


def test_lines_as_one_piece():
    assert page_photo.words([line("Man is the symbol-using, sym-"), line("bol-making  animal; so says"), line("the well-"), line("Known Burke")]) == \
        "Man is the symbol-using, symbol-making animal; so says the well- Known Burke"
    assert page_photo.words([]) == ""


def test_a_book_open_flat():
    left, right = [line(f"l{n}", 0.05, 0.4) for n in range(6)], [line(f"r{n}", 0.55, 0.4) for n in range(6)]
    mixed = [one for pair in zip(left, right) for one in pair]
    assert page_photo.words(mixed) == " ".join(f"l{n}" for n in range(6)) + " " + " ".join(f"r{n}" for n in range(6))
    assert page_photo.words([line("Title"), *left[:2], *right[:2]]) == "Title l0 l1 r0 r1"  # (too few to say)

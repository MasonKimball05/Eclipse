"""Small pieces of how things are drawn: what's marked in a search result, and titles too long for their row."""


def test_what_you_typed_is_marked_in_the_results():
    from browser.command_bar import runs
    assert runs("Counties of France", ["cou"]) == [("Cou", True), ("nties of France", False)]
    assert runs("France: counties", ["fra", "count"]) == [("Fra", True), ("nce: ", False), ("count", True), ("ies", False)]
    assert runs("C++ (draft)", ["c++", "("]) == [("C++", True), (" (draft)", False)]  # (typed, not a pattern)
    assert runs("Almoravid", ["a"]) == [("Almoravid", False)]  # (one letter is in everything)
    assert runs("GitHub", []) == [("GitHub", False)]
    assert "".join(p for p, _ in runs("İstanbul and Iceland", ["ice"])) == "İstanbul and Iceland"


def test_a_long_title_fades_out_at_its_end():
    from PyQt6.QtGui import QColor, QFont
    from browser.theme import FADE, faded_title, right_to_left
    assert right_to_left("مرحبا بالعالم") and right_to_left("12 שלום") and not right_to_left("Hello") \
        and not right_to_left("123") and not right_to_left("")
    image = faded_title("M" * 80, QFont("Helvetica", 13), QColor("black"), 120, 34, 1.0).toImage()

    def strongest(xs):
        return max(image.pixelColor(x, y).alpha() for x in xs for y in range(34))
    assert strongest(range(0, 120 - FADE)) > 200 and strongest(range(118, 120)) < 60

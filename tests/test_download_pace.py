"""What's left of a download, guessed from its last few seconds."""

from browser.downloads import DownloadItem, Pace, can_retry, left_said


def test_what_is_left_in_words():
    assert [left_said(s) for s in (2, 12, 54, 58, 130, 3600, 4800, 7300)] == [
        "a few seconds left", "10 seconds left", "55 seconds left", "1 minute left", "2 minutes left", "1 hour left",
        "1 hr 20 min left", "2 hr 2 min left"]


def test_the_pace_is_its_last_few_seconds():
    pace = Pace()
    assert pace.left(0, 1000, 0) == "" and pace.left(10, 1000, 1) == ""  # (nothing to go by yet)
    assert pace.left(20, 1000, 2) == "2 minutes left"  # (10 a second)
    for second in range(3, 30):
        said = pace.left(20 + 20 * (second - 2), 1000, second)
    assert said == "20 seconds left"  # (20 a second now: the slow start's forgotten)
    assert pace.left(700, 0, 31) == ""  # (no telling how big it is)
    pace.reset()
    assert pace.left(700, 1000, 90) == ""


def test_what_can_be_tried_again(qapp):
    item = DownloadItem("a.zip", "ph.download-simple")
    item.url = "https://a.example/a.zip"
    assert not can_retry(item)
    item.state = "failed"
    assert can_retry(item)
    item.private = True  # (it'd come through an ordinary window)
    assert not can_retry(item)

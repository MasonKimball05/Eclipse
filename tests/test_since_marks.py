"""New since you were here: which paragraphs count as new, and when it says nothing. (On a page: live/test_since.py.)"""
import time

from browser.since import fresh, marks, pack, since_when, suggests, unpack

OLD = [f"A paragraph about {word}, long enough" for word in "apples pears plums figs dates limes".split()]


def test_only_whats_added():
    before = set(marks(OLD))
    now = marks([*OLD[:3], "Something that wasn't there before", *OLD[3:]])
    assert fresh(now, before) == {now[3]}
    assert fresh(marks(OLD), before) == set()


def test_times_and_counts_going_up_arent_new():
    before = marks(["Posted 3 minutes ago by somebody, 1,204 views so far"])
    assert marks(["Posted 2 days ago by  somebody, 9,870 views so far"]) == before
    assert marks(["Distance: 360,962 km from here"]) == marks(["Distance: 360,958 km from here"])
    assert marks(["Reply", "12", "", "日本語の段落はこれで十分に長いです"])[:3] == [0, 0, 0]
    assert marks(["日本語の段落はこれで十分に長いです"])[0]


def test_another_page_altogether_says_nothing():
    before = set(marks(OLD))
    other = [f"A different story about {n * 'x'} entirely" for n in range(1, 9)]
    assert fresh(marks(other), before) == set()
    assert fresh(marks(OLD[:2] + other), before) == set()  # (most of the last one's gone)
    assert fresh(marks(OLD + other * 1 + [f"More and more of it {n * 'y'}" for n in range(1, 30)]), before) == set()
    assert fresh(marks(OLD), set()) == set()  # (never been)


def test_the_end_of_a_very_long_page_isnt_new():
    """Its end is left off, and where that comes depends on what's above it."""
    before = set(marks(OLD))
    now = marks([OLD[0], "Something that wasn't there before", *OLD[1:], "The end of it, that didn't fit last time"])
    assert fresh(now, before) == {now[1], now[-1]} and fresh(now, before, cut=True) == {now[1]}


def test_kept_and_read_back():
    found = marks(OLD)
    assert unpack(pack(found)) == set(found) and len(pack(found)) == 4 * len(OLD)
    assert unpack(None) == unpack(b"odd") == set()


def test_when_you_were_last_here():
    now = time.mktime((2026, 12, 21, 15, 0, 0, 0, 0, -1))
    assert since_when(now - 3600, now) == "earlier today" and since_when(now - 86400, now) == "yesterday"
    assert since_when(now - 3 * 86400, now) == "Friday" and since_when(now - 20 * 86400, now) == "December 1"


def test_not_on_sites_that_are_mostly_suggestions():
    """YouTube's suggested videos are others each time, and every title was tinted."""
    for url in ("https://www.youtube.com/watch?v=aqz-KE-bpKQ", "https://m.youtube.com/", "https://music.youtube.com/"):
        assert suggests(url)
    for url in ("https://github.com/youtube.com", "https://notyoutube.com/", "https://youtube.com.example.org/"):
        assert not suggests(url)

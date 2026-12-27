# Read Later's list (browser/read_later.py) and Listen's places in an article (browser/listen.py), as plain data.

import pytest


def article(text=2000, **more):
    return {"title": "A Title", "site": "Example", "html": "<p>" + "word " * 400 + "</p>", "words": 400, "text": text,
            "lang": "en", **more}


@pytest.fixture
def reading(data_dir):
    from browser.read_later import ReadingList
    return ReadingList()


def test_a_page_is_kept_with_its_text_and_comes_back(reading):
    from browser.read_later import ReadingList, about
    item = reading.add("https://example.com/a#part", "Tab title", article())
    again = ReadingList()
    assert [i["url"] for i in again.items] == ["https://example.com/a"]
    assert again.article(again.items[0])["html"] == article()["html"]
    assert about(item) == "Example · 2 min read"


def test_saving_again_moves_it_up_and_never_loses_its_text(reading):
    first = reading.add("https://example.com/a", "A", article())
    reading.mark_read(first)
    reading.add("https://example.com/b", "B")
    again = reading.add("https://example.com/a", "", None)  # (behind a sign-in now, say: what was kept stays)
    assert [i["title"] for i in reading.items] == ["A Title", "B"]
    assert again["id"] == first["id"] and not again["read"] and reading.article(again)


def test_a_page_without_an_article_is_its_link(reading):
    from browser.read_later import about, usable
    assert not usable(article(text=20)) and not usable(None) and not usable(article(html=""))
    item = reading.add("https://www.example.com/app", "An App", article(text=20))
    assert reading.article(item) is None and about(item) == "example.com · Link only"


def test_removing_takes_the_text_too(reading):
    item = reading.add("https://example.com/a", "A", article())
    assert list(reading.folder.glob("*.json"))
    reading.remove(item)
    assert not reading.items and not list(reading.folder.glob("*.json"))


def test_a_tampered_list_reaches_no_other_file(reading, data_dir):
    import json
    from browser.read_later import ReadingList, is_article
    (data_dir / "read_later.json").write_text(json.dumps({"pages": [
        {"id": "../session", "url": "https://example.com"}, {"id": "ok", "url": "file:///etc/hosts"}, "nonsense"]}))
    assert ReadingList().items == []
    assert is_article("article:abc123") and not is_article("article:../session")


def test_it_goes_in_the_backup():
    from browser import backup
    assert {"read_later.json", "read later"} <= set(backup.INCLUDED)


def test_listening_skips_by_paragraph_and_says_what_is_left():
    from browser.listen import article_language, minutes_left, next_block
    sentences = [{"text": "One two.", "block": 0}, {"text": "Three.", "block": 0}, {"text": "Four.", "block": 2}]
    assert next_block(sentences, 0) == 2 and next_block(sentences, 2) is None
    assert minutes_left(sentences, 0) == "Under a minute left"
    assert minutes_left([{"text": "word " * 700, "block": 0}], 0) == "4 min left"
    assert minutes_left([{"text": "这是一个很长的句子" * 100, "block": 0}], 0) == "3 min left"  # (one word, by its spaces)
    assert article_language({"lang": "es"}) == "es" and article_language({"lang": "??"}) == ""


def test_releases_carry_the_voices():
    from tools import release, release_windows
    assert "QtTextToSpeech" in release.QT_MODULES and "texttospeech" in release.QT_PLUGINS
    # (the Windows build names what it leaves out: the voices' library, or the one that loads, was among them)
    assert not any(dll.startswith(release_windows.LEAVE_OUT_QT) for dll in ("Qt6TextToSpeech.dll", "Qt6Multimedia.dll"))


def test_whats_taken_off_or_saved_over_can_be_put_back(reading):
    from browser.reader import MIN_TEXT
    article = lambda words: {"title": "T", "site": "S", "html": f"<p>{words}</p>", "text": MIN_TEXT, "words": 9}  # noqa: E731
    first = reading.add("https://a.example/1", "One", article("as it was"))
    reading.add("https://a.example/2", "Two", article("two"))
    reading.mark_read(first)
    kept = reading.as_kept(first)
    again = reading.add("https://a.example/1", "One", article("as it is now"))
    assert reading.items[0] is again and "now" in reading.article(again)["html"]
    reading.put_back(kept)  # (saving it again, undone)
    assert [i["url"][-1] for i in reading.items] == ["2", "1"] and reading.items[1]["read"]
    assert "as it was" in reading.article(reading.items[1])["html"]
    reading.remove(reading.items[1])
    reading.put_back(kept)
    assert "as it was" in reading.article(reading.items[1])["html"]

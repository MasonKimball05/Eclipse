

def test_percent_dates_phones_and_utc_offsets():
    import datetime
    from browser.answers import answer
    assert answer("20% * 50").text == "10" and answer("10 % 3").text == "1" and answer("12.5% of 80").text == "10"
    assert answer("100-58").text == "42"
    for not_a_sum in ("2024-10-26", "555-1234", "415-555-1234"):
        assert answer(not_a_sum) is None, not_a_sum
    noon_utc = datetime.datetime(2026, 1, 15, 12, 0, tzinfo=datetime.timezone.utc)
    from browser.answers import world_time
    assert world_time("time in gmt+5", noon_utc).text.startswith("5:00 PM")  # (five hours ahead of UTC)
    assert world_time("time in utc-3:30", noon_utc).text.startswith("8:30 AM")


def test_choosing_another_model_lets_answers_being_written_finish(qapp):
    """Changing the model shut every Claude process down, so a Browse for Me run or a page answer being written
    stopped with "Claude stopped unexpectedly" (and the window froze a second for each). Only the waiting one goes."""
    from PyQt6.QtCore import QObject
    from browser import ai

    class Worker:
        def __init__(self):
            self.killed = False

        def kill(self):
            self.killed = True
    claude = ai.Claude(QObject())
    waiting, busy = Worker(), Worker()
    claude._warm, claude._workers = waiting, {waiting, busy}
    claude.drop_warm()
    assert waiting.killed and not busy.killed and claude._warm is None and claude._workers == {busy}


def test_sums_as_people_type_them():
    from browser.answers import answer
    for typed, said, detail in (("2 + 2 =", "4", "2 + 2"), ("12 x 12", "144", "12 × 12"), ("20% off 50", "40", "20% off 50"),
                                ("15% of $84.50", "$12.68", "15% of $84.50"), ("120% off $10", "-$2.00", "120% off $10")):
        found = answer(typed)
        assert (found.text, found.detail) == (said, detail), typed
    for a_search in ("1920x1080", "2x4", "4 x games", "0x1f", "3.5.1% of 80", "=", "20% off shoes"):
        assert answer(a_search) is None, a_search  # (Return would copy it, not search)


def test_amounts_as_people_say_them():
    from browser.answers import answer
    for typed, said, detail in (
            ("6'2\" in cm", "188 cm", "6′ 2″"), ("6’2” in cm", "188 cm", "6′ 2″"), ("5 foot 10 to m", "1.778 m", "5′ 10″"),
            ("6 ft 2 in in cm", "188 cm", "6′ 2″"), ("1/2 cup in ml", "118.3 mL", "0.5 cups"), ("1 cup in ml", "236.6 mL", "1 cup"),
            ("1 1/2 cups in ml", "354.9 mL", "1.5 cups"), ("24 hours in days", "1 day", "24 h"),
            ("100 degrees f to c", "37.78 °C", "100 °F"), ("1 acre in sq ft", "43,560 sq ft", "1 acre"),
            ("20 m2 to ft2", "215.3 sq ft", "20 sq m"), ("1 atm in kpa", "101.3 kPa", "1 atm"), ("1 kcal in kj", "4.184 kJ", "1 kcal"),
            ("5 ft in cm", "152.4 cm", "5 ft")):
        found = answer(typed)
        assert found is not None and (found.text, found.detail) == (said, detail), (typed, found)
    for nothing in ("1/0 cup in ml", "6'14\" in cm", "2 1 cups in ml", "5 foot 10 in kg", "10 things in 2 days"):
        assert answer(nothing) is None, nothing


def test_a_time_there_from_a_time_here_or_elsewhere():
    import datetime
    from browser.answers import answer, time_between
    noon_utc = datetime.datetime(2026, 1, 15, 12, 0, tzinfo=datetime.timezone.utc)
    for typed, said, detail in (("3pm est in pst", "12:00 PM · Thu Jan 15", "3:00 PM EST, in PST"),
                                ("15:30 london to tokyo", "12:30 AM · Fri Jan 16", "3:30 PM London, in Tokyo"),
                                ("12 am utc+5 in utc", "7:00 PM · Wed Jan 14", "12:00 AM UTC+5, in UTC")):
        found = time_between(typed, noon_utc)
        assert found is not None and (found.text, found.detail) == (said, detail), (typed, found)
    here = time_between("5pm in tokyo", noon_utc)
    now = noon_utc.astimezone()
    local = datetime.datetime(now.year, now.month, now.day, 17).astimezone()
    assert here.detail == "5:00 PM here, in Tokyo"
    assert here.text.startswith(local.astimezone(datetime.timezone(datetime.timedelta(hours=9))).strftime("%I:%M %p").lstrip("0"))
    for nothing in ("5 est to pst", "13pm est in pst", "3pm est in atlantis", "3pm showing in tokyo", "10:75 in tokyo",
                    "9:00 to 5:00", "8pm to close"):
        assert answer(nothing) is None, nothing


def test_more_sites_share_tags_are_taken_off_links():
    from browser.clean_links import clean
    for url, cleaned in (
            ("https://www.amazon.co.uk/dp/B0TEST?pd_rd_w=x&th=1", "https://www.amazon.co.uk/dp/B0TEST?th=1"),
            ("https://www.amazon.de/dp/B0TEST?pf_rd_p=x", "https://www.amazon.de/dp/B0TEST"),
            ("https://www.facebook.com/a/posts/1?__cft__[0]=AZ&__tn__=%2CO", "https://www.facebook.com/a/posts/1"),
            ("https://www.facebook.com/a/posts/1?__cft__%5B0%5D=AZ&id=2", "https://www.facebook.com/a/posts/1?id=2"),
            ("https://www.tiktok.com/@a/video/1?_t=8a&_r=1", "https://www.tiktok.com/@a/video/1"),
            ("https://www.nytimes.com/a.html?smid=url-share", "https://www.nytimes.com/a.html"),
            ("https://www.youtube.com/watch?v=a&feature=shared&t=30", "https://www.youtube.com/watch?v=a&t=30")):
        assert clean(url) == cleaned, url
    for kept in ("https://www.youtube.com/watch?v=a&feature=emb_title", "https://example.com/?_t=1&feature=share&smid=2",
                 "https://notamazon.de/?pd_rd_w=x"):
        assert clean(kept) == kept


def test_addresses_as_they_are_pasted():
    from browser.answers import answer
    from browser.command_bar import go_to, instant_url, to_url
    for typed, url in (("10.1038/s41586-020-2649-2", "https://doi.org/10.1038/s41586-020-2649-2"),
                       ("doi: 10.1000/182", "https://doi.org/10.1000/182"), ("10.1000/182", "https://doi.org/10.1000/182"),
                       ("10.1002/(SICI)1097-4679(199901)55:1", "https://doi.org/10.1002/(SICI)1097-4679(199901)55:1"),
                       ("<https://example.com/a>", "https://example.com/a"), ("“https://example.com/a”", "https://example.com/a"),
                       ("http:/example.com", "http://example.com"), ("https:example.com/a", "https://example.com/a"),
                       ("https://example.com/a", "https://example.com/a"), ("file:///Users", "file:///Users"),
                       ("nas:8080", "http://nas:8080"), ("[::1]:3000", "http://[::1]:3000")):
        assert to_url(typed) == url, typed
    for searched in ("tel:5551234", "tel:911", "myserver:99999", "10.5/2", "“quoted words”"):
        assert to_url(searched) is None, searched
    assert answer("10.1000/182") is None and answer("10.5/2").text == "5.25"
    assert "google" in go_to("node.js", "google") and go_to("github.com", "google") == "https://github.com"
    assert "duckduckgo" in instant_url("package.json")

"""Small pure functions: URL detection, ad-block matching, yt-dlp arguments, themes."""

import pytest

from browser.adblock import _site, parse_list, should_block
from browser.command_bar import search_url, to_url
from browser.downloads import DEFAULT_SETTINGS, InfoFetch, _error_message, build_arguments
from browser.theme import make_theme


@pytest.mark.parametrize("text, url", [
    ("github.com", "https://github.com"),
    ("github.com/MasonKimball05", "https://github.com/MasonKimball05"),
    ("localhost:3000", "http://localhost:3000"),
    ("http://example.com", "http://example.com"),
    ("about:blank", "about:blank"),
    ("how do tabs work", None),
    ("python", None),
    ("3.14", None),
    ("", None),
])
def test_to_url(text, url):
    assert to_url(text) == url


def test_search_url_encodes():
    assert search_url("c++ & rust") == "https://www.google.com/search?q=c%2B%2B%20%26%20rust"


@pytest.mark.parametrize("host, site", [
    ("news.bbc.co.uk", "bbc.co.uk"), ("www.example.com", "example.com"), ("a.b.cdn.example.com", "example.com"),
    ("shop.example.co.nl", "example.co.nl"),  # (a country's second level that isn't listed)
    # A short name under a country isn't a second level: mail.web.de is web.de's (it was its own site)
    ("mail.web.de", "web.de"), ("www.gmx.de", "gmx.de"), ("news.orf.at", "orf.at"), ("api.x.ai", "x.ai"),
])
def test_site(host, site):
    assert _site(host) == site


def test_parse_list_handles_hosts_files_and_plain_lists():
    text = """# comment
0.0.0.0 ads.example.com
127.0.0.1 tracker.net  # trailing comment
localhost
plain-domain.org
0.0.0.0 0.0.0.0
"""
    assert parse_list(text) == {"ads.example.com", "tracker.net", "plain-domain.org"}


def test_should_block():
    domains = {"doubleclick.net", "ads.example.com"}
    assert should_block("securepubads.g.doubleclick.net", "news.com", domains)  # subdomain of a listed domain
    assert not should_block("cdn.news.com", "www.news.com", domains)             # first party is never blocked
    assert not should_block("doubleclick.net", "doubleclick.net", domains)       # ...even if it's on the list
    assert not should_block("example.com", "news.com", domains)                  # parent of a listed host
    assert not should_block("doubleclick.net", "news.com", domains, ["news.com"])  # site allowed by the user


def _args(**overrides):
    return build_arguments({**DEFAULT_SETTINGS, "folder": "/tmp/dl", **overrides}, "https://youtu.be/x", playlist=False)


def test_ytdlp_video_mp4_caps_height_and_prefers_h264():
    args = _args(max_height=720)
    fmt = args[args.index("-f") + 1]
    assert fmt.startswith("bv*[height<=?720][vcodec^=avc]+ba[ext=m4a]")
    assert args[args.index("--merge-output-format") + 1] == "mp4/mkv"
    assert "--no-playlist" in args and args[-2:] == ["--", "https://youtu.be/x"]


def test_ytdlp_4k_is_4k_when_its_asked_for():
    """YouTube's H.264 stops at 1080p, and H.264 came first whatever you chose."""
    choice = lambda **kw: (lambda a: a[a.index("-f") + 1])(_args(**kw))  # noqa: E731
    assert choice(max_height=2160).startswith("bv*[height<=?2160][height>1080][vcodec^=avc]+ba[ext=m4a]/"
                                              "bv*[height<=?2160][height>1080][ext=mp4]+ba[ext=m4a]/")
    assert "height>1080" not in choice(max_height=1080) + choice(max_height=0)


def test_ytdlp_audio_formats():
    mp3 = _args(kind="audio", audio_format="mp3")
    assert mp3[mp3.index("--audio-format") + 1] == "mp3" and "--embed-thumbnail" in mp3
    wav = _args(kind="audio", audio_format="wav")
    assert "--embed-thumbnail" not in wav  # WAV can't hold cover art


def test_ytdlp_subtitles_cookies_rate_and_playlists():
    args = _args(subtitle_langs="en, es", embed_subs=True, cookies_from="safari", rate_limit="5M")
    assert args[args.index("--sub-langs") + 1] == "en,es" and "--embed-subs" in args
    assert args[args.index("--cookies-from-browser") + 1] == "safari"
    assert args[args.index("-r") + 1] == "5M"
    playlist = build_arguments({**DEFAULT_SETTINGS, "folder": "/tmp"}, "https://x", playlist=True)
    assert "--yes-playlist" in playlist


def test_ytdlp_error_message():
    stderr = "WARNING: x\nERROR: [youtube] abc123: Video unavailable\n"
    assert _error_message(stderr) == "Video unavailable"
    assert _error_message("all fine") is None


def test_ytdlp_info_summary():
    video = InfoFetch._summarize({"title": "T", "uploader": "U", "duration": 61, "formats": [
        {"height": 1080, "vcodec": "avc1"}, {"height": 720, "vcodec": "vp9"}, {"vcodec": "none", "acodec": "opus"}],
        "subtitles": {"en": [], "live_chat": []}, "automatic_captions": {"de-orig": [], "fr": []}})
    assert video["heights"] == [1080, 720] and video["subtitles"] == ["en", "de-orig"] and not video["playlist"]
    playlist = InfoFetch._summarize({"_type": "playlist", "title": "P", "entries": [
        {"url": "a"}, {"url": "b"}, {"_type": "playlist", "url": "nested"}]})
    assert playlist["playlist"] and playlist["count"] == 2


def test_themes():
    single = make_theme("#3b82f6", dark=False, intensity=0.5)
    assert len(single.stops) == 2 and not single.dark
    triple = make_theme("#ff0000", colors=["#ff0000", "#00ff00", "#0000ff"], mode="dark")
    assert len(triple.stops) == 3 and triple.dark
    # More intensity means more color (less white) in light mode
    pale = make_theme("#ff0000", dark=False, intensity=0.1).bottom
    vivid = make_theme("#ff0000", dark=False, intensity=0.9).bottom
    assert vivid.green() < pale.green()


def test_site_search_shortcuts():
    from browser.command_bar import parse_site_search, site_for_tab, site_url
    assert parse_site_search("yt lofi beats") == ("youtube", "lofi beats")
    assert parse_site_search("GH pyqt6") == ("github", "pyqt6")
    assert parse_site_search("x factor") is None       # one-letter keywords need Tab
    assert parse_site_search("so what happened") is None  # everyday words need Tab too
    assert parse_site_search("yt") is None
    assert site_for_tab("you") == "youtube" and site_for_tab("w") == "wikipedia"
    assert site_for_tab("zzz") is None
    assert site_url("youtube", "a&b c") == "https://www.youtube.com/results?search_query=a%26b%20c"


def test_inline_completion():
    from browser.command_bar import haystack, inline_completion, matches_query, url_key
    c = [("https://github.com/pyqt/pyqt6", "PyQt6", 50), ("https://github.com/", "GitHub", 30),
         ("https://gitlab.com/", "GitLab", 10), ("https://www.google.com/", "Google", 500)]
    assert inline_completion("git", c) == ("github.com", "https://github.com/", "GitHub")  # the most-used site
    assert inline_completion("Git", c)[0] == "Github.com"  # your typing keeps its case
    assert inline_completion("goo", c)[:2] == ("google.com", "https://www.google.com/")  # "www." ignored, kept
    assert inline_completion("github.com/py", c)[:2] == ("github.com/pyqt/pyqt6", "https://github.com/pyqt/pyqt6")
    assert inline_completion("git hub", c) is None and inline_completion("zzz", c) is None
    assert inline_completion("github.com", c) is None  # already complete
    assert url_key("https://www.x.com/a") == "x.com/a"
    assert matches_query(["python", "docs"], haystack("Qt for Python docs", "https://doc.qt.io/qtforpython/"))
    assert not matches_query(["pyqt", "rust"], haystack("Qt for Python docs", "https://doc.qt.io/"))


def test_frecency_and_visits(store):
    import time
    from browser.models import frecency
    now = time.time()
    assert frecency({"ts": now, "visits": 3}, now) > frecency({"ts": now - 100 * 86400, "visits": 20}, now)
    assert frecency({"ts": now}, now) == 100  # older entries without a count count once
    store.record_history("https://a.example/", "A")
    store.record_history("https://a.example/", "A")
    assert store.history[0]["visits"] == 2
    store.merge_history([{"url": "https://a.example/", "title": "A", "ts": 1, "visits": 9}])
    assert store.history[0]["visits"] == 9


def test_page_action_helpers():
    from browser.page_actions import markdown_link, safe_filename
    assert safe_filename("Q3: Budget / Forecast?") == "Q3 Budget Forecast"
    assert safe_filename("   ") == "Page" and len(safe_filename("x" * 300)) == 120
    assert markdown_link("Arrays [MDN]", "https://x.dev/a_(b)") == "[Arrays \\[MDN\\]](https://x.dev/a_%28b%29)"


def test_recent_tabs_order():
    from browser.models import Tab
    from browser.tab_switcher import recent_tabs
    a, b, c, d = (Tab(f"https://{n}.example/") for n in "abcd")
    a.last_active, b.last_active, c.last_active, d.last_active = 1, 4, 3, 2
    assert recent_tabs([a, b, c, d], [c.id, a.id]) == [c, a, b, d]  # used recently first, then by last use
    assert recent_tabs([a, b], [c.id]) == [b, a]  # tabs from other Spaces are left out
    assert len(recent_tabs([a, b, c, d], [], limit=2)) == 2


def test_network_addresses_and_file_names():
    from browser.command_bar import looks_like_a_file, site_for_tab, to_url
    assert to_url("192.168.1.1") == "http://192.168.1.1"
    assert to_url("10.0.0.5:8080/admin") == "http://10.0.0.5:8080/admin"
    assert to_url("my-nas.local") == "http://my-nas.local" and to_url("printer.lan:631") == "http://printer.lan:631"
    assert to_url("999.1.1.1") is None or to_url("999.1.1.1").startswith("https://")  # (not an address)
    assert to_url("github.com").startswith("https://")
    for name in ("node.js", "index.html", "config.yaml", "three.js"):
        assert looks_like_a_file(name), name
    for site in ("github.com", "bun.sh/docs", "example.io"):
        assert not looks_like_a_file(site), site
    assert site_for_tab("you") is not None and site_for_tab("youtube.com") is None  # (the Tab key uses what was typed)


def test_instant_links_go_straight_to_the_top_result_or_the_address():
    from browser.command_bar import instant_url
    assert instant_url("qt webengine docs") == "https://duckduckgo.com/?q=%5Cqt%20webengine%20docs"
    assert instant_url("  rust & go  ").endswith("%5Crust%20%26%20go")
    assert instant_url("github.com/MasonKimball05/Eclipse").startswith("https://github.com/MasonKimball05/Eclipse")


def test_memory_says_how_much_to_keep(monkeypatch):
    from browser import memory
    assert memory.total_gb() > 0.5
    monkeypatch.setattr(memory, "total_gb", lambda: 8.0)
    assert memory.small() and memory.kept(40, 20) == 20
    monkeypatch.setattr(memory, "total_gb", lambda: 32.0)
    assert not memory.small() and memory.kept(40, 20) == 40


def test_memory_says_how_short_it_is(monkeypatch):
    from types import SimpleNamespace
    from browser import memory
    assert memory.pressure() in (memory.NORMAL, memory.LOW, memory.CRITICAL)  # (whatever it is right now)
    monkeypatch.setattr(memory.sys, "platform", "win32")  # (Windows: how much of it's in use)
    for load, level in ((40, memory.NORMAL), (88, memory.LOW), (97, memory.CRITICAL)):
        monkeypatch.setattr(memory, "_windows_status", lambda load=load: SimpleNamespace(load=load))
        assert memory.pressure() == level
    monkeypatch.setattr(memory, "_windows_status", lambda: None)
    assert memory.pressure() == memory.NORMAL  # (can't tell: as if fine)


def test_which_pages_have_a_live_preview():
    from browser.tab_preview import live_kind
    assert live_kind("https://mail.google.com/mail/u/0/") == "mail"
    assert live_kind("https://calendar.google.com/calendar/r") == "calendar"
    assert live_kind("https://github.com/notifications?query=is%3Aunread") == "github"
    assert live_kind("https://github.com/MasonKimball05/Eclipse") is None  # (a repo: its picture)
    assert live_kind("https://app.slack.com/client/T1/C2") == "slack"
    assert live_kind("https://www.youtube.com/playlist?list=WL") == "youtube"
    assert live_kind("https://www.youtube.com/playlist?list=PL123") is None  # (someone's playlist)
    assert live_kind("https://www.youtube.com/watch?v=abc") is None


def test_a_sites_letter_is_its_names_not_a_subdomains():
    from browser.theme import site_letter
    assert site_letter("en.wikipedia.org") == "W"
    assert site_letter("mail.google.com") == "G"
    assert site_letter("bbc.co.uk") == "B" and site_letter("news.abc.net.au") == "A"
    assert site_letter("github.com") == "G" and site_letter("localhost") == "L"
    assert site_letter("127.0.0.1") == "1" and site_letter("Wikipedia") == "W"
    assert site_letter("Q3 plan. Draft") == "Q" and site_letter("") == "?"


def test_notes_split_into_sections_for_the_native_pages():
    from browser import native
    notes = "## This week\n\n- **A**: one\n  carrying on\n- B\n\n## Lately\nPlain line"
    assert native.note_sections(notes) == [
        {"heading": "This week", "lines": [{"text": "**A**: one carrying on", "bullet": True},
                                           {"text": "B", "bullet": True}]},
        {"heading": "Lately", "lines": [{"text": "Plain line", "bullet": False}]}]
    assert native.available() is False  # (offscreen, as the tests run: Qt's pages)


def test_command_links_are_asked_about_every_time():
    from browser import external_links
    settings = {}
    external_links.set_allowed(settings, "https://example.com", "zoommtg", True)
    external_links.set_allowed(settings, "https://example.com", "hop", True)  # (allowed before this rule)
    assert external_links.allowed(settings, "https://example.com", "zoommtg")
    assert not external_links.allowed(settings, "https://example.com", "hop")
    external_links.set_allowed(settings, "https://example.com", "umbra", True)  # (it opens terminals)
    assert not external_links.allowed(settings, "https://example.com", "umbra")


def test_a_long_address_loses_whole_parts_from_the_front_not_its_site_name(qapp):
    from browser.sidebar import site_labels
    assert site_labels("dash.cloudflare.com") == 2  # (→ cloudflare.com, never "…udflare.com")
    assert site_labels("news.bbc.co.uk") == 3        # (→ bbc.co.uk)
    assert site_labels("127.0.0.1") == 4             # (an address isn't cut into parts)
    assert site_labels("localhost") == 1


def test_a_cancel_knows_what_yt_dlp_was_writing():
    """--print turned yt-dlp's quiet mode on, which kept back its "Destination:" lines: a cancel had nothing to clear
    away, and the partial files stayed in your Downloads folder."""
    assert "--no-quiet" in _args()


@pytest.mark.mac  # (a /bin/sh stand-in for yt-dlp)
def test_a_playlist_with_one_video_unavailable_is_done_with_the_rest(qapp, tmp_path):
    """yt-dlp goes on past a private video and says so at the end: taken for a failure, the 2 downloaded couldn't be
    shown or opened from the list."""
    import stat
    from browser.downloads import FILE_MARKER, YtDlpDownload
    from tests.live.live_helpers import wait_until
    files = [tmp_path / "one.mp4", tmp_path / "two.mp4"]
    for f in files:
        f.write_bytes(b"x")
    fake = tmp_path / "yt-dlp"
    fake.write_text("#!/bin/sh\n" + "".join(f"echo '{FILE_MARKER}{f}'\n" for f in files) +
                    "echo 'ERROR: [youtube] abc: Private video' >&2\nexit 1\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    item = YtDlpDownload(str(fake), {**DEFAULT_SETTINGS, "folder": str(tmp_path)}, "https://x", "List",
                         playlist_count=3)
    assert wait_until(lambda: item.state != "running", 5)
    assert item.state == "done" and item.path == str(files[-1])
    assert item.status == "Done · 2 of 3 · 1 couldn't be downloaded: Private video"


@pytest.mark.parametrize("text, url", [
    ("16:9", None), ("14:30", None), ("3000:1", None), ("myserver:8080", "http://myserver:8080"),
    ("президент.рф", "https://президент.рф"), ("example.xn--p1ai", "https://example.xn--p1ai"), ("привет.как", None)])
def test_ratios_and_times_are_searched_and_other_alphabets_open(text, url):
    assert to_url(text) == url


def test_a_profile_can_be_named_in_any_alphabet():
    from browser.storage import profile_name
    assert [profile_name(n) for n in ("Work Stuff", " École ", "学校", "Учёба", "हिन्दी", "../a/b", "!!!")] == [
        "work-stuff", "école", "学校", "учёба", "हिन्दी", "a-b", ""]


def test_an_and_sign_shows_in_a_menus_own_menus(qapp):
    from browser.theme import PlainMenu
    menu = PlainMenu()
    sub = menu.addMenu("Q&A")
    assert sub.title() == "Q&&A" and sub.addAction("AT&T").text() == "AT&&T" and menu.actions()[0].menu() is sub


def test_a_profile_no_space_uses_is_still_cleared(data_dir):
    from browser import storage
    folder = storage.profile_dir("bank")
    (folder / storage.SITE_DATA_FOLDERS[0]).mkdir(parents=True)
    storage.ask_to_clear_site_data(folder)
    assert storage.profiles_kept() == ["bank"]
    storage.clear_unopened_site_data.__wrapped__()
    assert not (folder / storage.SITE_DATA_FOLDERS[0]).exists() and not (folder / storage.CLEAR_SITE_DATA).exists()

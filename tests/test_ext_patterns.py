import re

import pytest

from browser.ext.patterns import glob_pattern, host_permission, match_pattern, matches
from browser.ext.userscripts import from_source, parse_metadata

SCRIPT = """// ==UserScript==
// @name         Hide Shorts
// @namespace    https://example.dev
// @version      1.2
// @description  Removes YouTube Shorts
// @match        https://www.youtube.com/*
// @include      http*://m.youtube.com/*
// @exclude      https://www.youtube.com/embed/*
// @run-at       document-start
// @grant        GM_addStyle
// @grant        GM_getValue
// @grant        GM_cookie
// @require      https://cdn.example.com/lib.js
// @noframes
// ==/UserScript==
GM_addStyle('ytd-reel-shelf-renderer { display: none }');
"""


@pytest.mark.parametrize("pattern, url, hit", [
    ("<all_urls>", "https://a.com/x", True),
    ("*://*.example.com/*", "https://docs.example.com/a", True),
    ("*://*.example.com/*", "http://example.com/", True),
    ("*://*.example.com/*", "https://notexample.com/", False),
    ("https://example.com/path*", "https://example.com/path/to", True),
    ("https://example.com/path*", "http://example.com/path", False),
    ("https://example.com/*", "https://example.com:8443/x", True),
])
def test_match_patterns(pattern, url, hit):
    assert bool(re.search(match_pattern(pattern), url)) is hit


def test_a_host_permission_is_for_the_whole_site():
    for pattern, url, hit in (("https://*/", "https://account.proton.me/api/auth", True),
                              ("https://example.com/", "https://example.com/a?b=1", True),
                              ("https://example.com/only/this", "https://example.com/that", True),
                              ("https://example.com/", "https://example.com.evil.net/", False),
                              ("https://*/", "http://example.com/", False)):
        assert matches(url, [host_permission(pattern)]) is hit, (pattern, url)
    assert host_permission("file:///*") is None and host_permission("nonsense") is None
    assert matches("http://example.com/x", [host_permission("<all_urls>")])


def test_invalid_match_pattern():
    assert match_pattern("example.com") is None


def test_globs():
    assert re.search(glob_pattern("http*://m.youtube.com/*"), "https://m.youtube.com/watch")
    assert re.search(glob_pattern("https://google.tld/*"), "https://google.co.uk/search")
    assert glob_pattern("/^https?:\\/\\/x\\.com/") == "^https?:\\/\\/x\\.com"


def test_parse_userscript():
    meta = parse_metadata(SCRIPT)
    assert meta["grant"] == ["GM_addStyle", "GM_getValue", "GM_cookie"]
    s = from_source(SCRIPT, "https://greasyfork.org/x.user.js")
    assert (s.name, s.version, s.run_at, s.noframes) == ("Hide Shorts", "1.2", "document-start", True)
    assert s.requires == ["https://cdn.example.com/lib.js"]
    assert s.uses_gm and s.unsupported_grants == ["GM_cookie"]
    assert matches("https://www.youtube.com/watch?v=1", s.include_regexes, s.exclude_regexes)
    assert matches("https://m.youtube.com/feed", s.include_regexes, s.exclude_regexes)
    assert not matches("https://www.youtube.com/embed/abc", s.include_regexes, s.exclude_regexes)
    assert not matches("https://vimeo.com/", s.include_regexes, s.exclude_regexes)


def test_script_without_match_runs_everywhere_and_grant_none_is_page_world():
    s = from_source("// ==UserScript==\n// @name A\n// ==/UserScript==\nalert(1)")
    assert not s.uses_gm and matches("https://anything.org/", s.include_regexes)


def test_extensions_never_reach_the_files_on_your_mac():
    """Chrome keeps file:// behind a switch of its own, off by default ("Allow access to file URLs"); here <all_urls>
    took them in, so an extension could open ~/.ssh/id_rsa in a tab and read it with its content script."""
    import re
    from browser.ext.patterns import match_pattern
    everything = match_pattern("<all_urls>")
    assert re.match(everything, "https://example.com/") and not re.match(everything, "file:///Users/me/.ssh/id_rsa")
    assert match_pattern("file:///*") is None


def test_tld_is_a_top_level_domain_not_anything_after_the_name():
    """Taken for ".*": @include http*://www.paypal.tld/* ran (with its GM_* grants) on www.paypal.attacker.net."""
    source = glob_pattern("http*://www.paypal.tld/*")
    for url in ("https://www.paypal.com/x", "https://www.paypal.co.uk/x", "https://www.paypal.de/"):
        assert re.search(source, url), url
    for url in ("https://www.paypal.attacker.net/x", "https://www.paypal.com.evil.io/"):
        assert not re.search(source, url), url

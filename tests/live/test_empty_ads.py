"""An ad that's blocked leaves no blank space behind; what else is there stays."""
from PyQt6.QtCore import QUrl

from live_helpers import open_page, run_js, wait_until

HOME = """<html><body><ytd-rich-grid-renderer><div id="contents" style="display: flex">
%s<ytd-rich-item-renderer id="film"><yt-lockup-view-model>A film</yt-lockup-view-model></ytd-rich-item-renderer>
</div></ytd-rich-grid-renderer></body></html>"""


def shown(tab, *ids):
    return [run_js(tab.view, f"document.getElementById('{i}').getClientRects().length > 0") for i in ids]


def test_the_box_round_an_ad_goes_with_it(window, site):
    tab = open_page(window, f"{site}/ads.html")
    assert wait_until(lambda: shown(tab, "outer", "slot", "later", "flex") == [False] * 4, 5)
    assert all(shown(tab, "main", "first", "second", "mixed", "words", "photo", "coming"))
    # A place for one by the site's own name, once it's had time to be filled; not a small one, or one that isn't empty
    assert wait_until(lambda: shown(tab, "named") == [False], 5)
    assert all(shown(tab, "bait", "header-shadow", "house"))
    # What was kept tall for one isn't any more
    height = lambda: run_js(tab.view, "document.getElementById('tall').offsetHeight")
    assert shown(tab, "held", "tall") == [False, True] and height() < 60
    run_js(tab.view, "document.getElementById('held').append('Words'); 1")
    assert wait_until(lambda: height() == 300, 5)
    run_js(tab.view, "document.getElementById('ad_bnr_01').append('A notice from us'); 1")
    assert wait_until(lambda: all(shown(tab, "named", "ad_bnr_01")), 5)
    # Something put in one since: shown again, as it was
    run_js(tab.view, "for (const id of ['later', 'flex']) document.getElementById(id).append('News'); 1")
    assert wait_until(lambda: all(shown(tab, "later", "flex")), 5)
    assert run_js(tab.view, "document.getElementById('flex').style.cssText") == "display: flex;"
    # One the page adds as you scroll
    run_js(tab.view, """const d = document.createElement('div'); d.id = 'more'; d.className = 'room';
        d.innerHTML = 'Sponsored<ins class="adsbygoogle"></ins>'; document.getElementById('main').prepend(d); scrollTo(0, 900); 1""")
    assert wait_until(lambda: shown(tab, "more") == [False], 5)


def test_where_ads_are_allowed_nothings_hidden(window, site):
    ads = window.adblock
    host = QUrl(site).host()
    ads.set_allowed(host, True)
    try:
        tab = open_page(window, f"{site}/ads.html")
        assert all(shown(tab, "outer", "slot", "later"))
    finally:
        ads.set_allowed(host, False)


def test_youtubes_place_for_an_ad_goes_wherever_the_ad_is_in_it(window, site):
    slot = "<ytd-ad-slot-renderer>Buy this</ytd-ad-slot-renderer>"
    places = "".join(f'<ytd-rich-item-renderer id="{name}" style="height: 300px">{held}</ytd-rich-item-renderer>'
                     for name, held in (("now", slot), ("before", f'<div id="content">{slot}</div>')))
    tab = open_page(window, f"{site}/index.html")
    came = []
    tab.view.loadFinished.connect(came.append)
    tab.view.setHtml(HOME % places, QUrl("https://www.youtube.com/"))
    assert wait_until(lambda: came, 15) and run_js(tab.view, "!!document.getElementById('film')")
    assert wait_until(lambda: shown(tab, "now", "before", "film") == [False, False, True], 3)

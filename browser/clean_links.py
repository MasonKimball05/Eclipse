# Clean links: the tracking tags that ride along on shared links (utm_source, fbclid, gclid, …) are
# taken off before a page opens, and links you copy are copied without them. Nothing else in the
# address changes, so the page is the same page.
#
# Only parameters that exist purely for tracking are removed: a site never needs them to show you
# the page. The "si" share tag is removed only on the sites known to use it that way (YouTube,
# Spotify), since elsewhere "si" can mean something real.

import re
import threading
import time
from urllib.parse import unquote_plus, urlsplit, urlunsplit

SETTING = "clean_links"

TRACKING = {
    "fbclid", "gclid", "gclsrc", "dclid", "gbraid", "wbraid", "msclkid", "yclid", "twclid", "ttclid",
    "igshid", "igsh", "mc_cid", "mc_eid", "mkt_tok", "_hsenc", "_hsmi", "__hssc", "__hstc", "__hsfp",
    "hsctatracking", "oly_anon_id", "oly_enc_id", "vero_id", "vero_conv", "_openstat", "rb_clickid",
    "s_kwcid", "ef_id", "srsltid", "ref_src", "wt_mc", "wt.mc_id", "spm",
    # Google Ads and Analytics' cross-site tag, LinkedIn's, Facebook's shares, Klaviyo's, Pinterest's, Impact's
    "gad_source", "gad_campaignid", "_gl", "li_fat_id", "mibextid", "_kx", "epik", "irclickid",
    # Matomo's, by name: as "pk_", a site's own "?pk__in=1,2" (a list filtered by id) went too
    "pk_campaign", "pk_kwd", "pk_keyword", "pk_source", "pk_medium", "pk_content", "pk_cid", "pk_vid",
}
# (not "ref_url": some sites send you back there after you sign in)
TRACKING_PREFIXES = ("utm_", "mtm_", "hsa_")
# Names that are tracking tags only on these sites
SITE_TRACKING = {
    "youtube.com": {"si", "pp"}, "youtu.be": {"si"}, "music.youtube.com": {"si"},
    "open.spotify.com": {"si"}, "x.com": {"s", "t"}, "twitter.com": {"s", "t"},
    "instagram.com": {"igsh"}, "linkedin.com": {"trk", "trackingid", "lipi"},
    "amazon.com": {"pd_rd_r", "pd_rd_w", "pd_rd_wg", "pf_rd_p", "pf_rd_r", "pd_rd_i", "content-id"},
    "reddit.com": {"share_id", "rdt"}, "nytimes.com": {"smid", "smtyp"},
    "facebook.com": {"__tn__", "__cft__[0]", "__xts__[0]"},
    "tiktok.com": {"_t", "_r", "is_from_webapp", "sender_device"},
}
# …and only when they say this ("feature" can be a site's own)
SHARED = {"youtube.com": {"feature=share", "feature=shared", "feature=youtu.be"}, "youtu.be": {"feature=share", "feature=shared"}}


def _site_params(host: str, table=SITE_TRACKING) -> set:
    host = host.lower().removeprefix("www.").removeprefix("m.")
    host = re.sub(r"(^|\.)amazon\.(?:com?\.)?[a-z]{2}$", r"\1amazon.com", host)  # (amazon.co.uk, amazon.de…: the same shop)
    for site, names in table.items():
        if host == site or host.endswith("." + site):
            return names
    return set()


def is_tracking(name: str, host: str = "") -> bool:
    key = name.lower()
    return key in TRACKING or key.startswith(TRACKING_PREFIXES) or key in _site_params(host)


def clean(url: str) -> str:
    """The same address without its tracking parameters (unchanged if it has none)."""
    if "?" not in url or not url.startswith(("http://", "https://")):
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    host = parts.hostname or ""
    # Cut the tracking pieces out of the query as written, so everything else keeps its exact spelling
    pieces = parts.query.split("&")
    shared = _site_params(host, SHARED)
    kept = [piece for piece in pieces if piece and piece.lower() not in shared
            and not is_tracking(unquote_plus(piece.split("=", 1)[0]), host)]
    if len(kept) == len([piece for piece in pieces if piece]):
        return url
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "&".join(kept), parts.fragment))


def for_copy(url: str, settings: dict) -> str:
    """A link as it should go on the clipboard."""
    return clean(url) if settings.get(SETTING, True) else url


class Cleaner:
    """For the request interceptor (it runs off the main thread): the cleaned address for a page about
    to open, or None to leave it alone. A site that keeps putting the tags back (a redirect that adds
    them again) is let through rather than bounced back and forth."""

    def __init__(self):
        self._recent: dict[str, float] = {}
        self._lock = threading.Lock()

    def redirect_for(self, url: str) -> str | None:
        cleaned = clean(url)
        if cleaned == url:
            return None
        now = time.monotonic()
        with self._lock:
            if len(self._recent) > 200:
                self._recent = {u: t for u, t in self._recent.items() if now - t < 10}
            if now - self._recent.get(cleaned, -100) < 5:
                return None  # cleaned this one a moment ago and it came straight back
            self._recent[cleaned] = now
        return cleaned


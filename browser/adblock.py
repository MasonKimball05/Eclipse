# Built-in ad & tracker blocking (Qt 6.11 can't run extensions like uBlock yet).
#
# Three layers:
#   1. Network: third-party requests to domains on well-known block lists are cancelled
#      before they leave the browser. Requests to the site you're on are never blocked,
#      which is what keeps sites from breaking.
#   2. Cosmetic: a few conservative CSS rules hide the empty boxes ads leave behind, and a script what was only
#      there to hold one (EMPTY_PLACES).
#   3. YouTube: its ads come from the same servers as the videos, so no domain list can
#      stop them. Instead, before YouTube's player reads a video's details, the part that
#      schedules its ads is taken out (as uBlock Origin does), so none are planned; the ad
#      slots in the feed, banners and overlays are hidden; and should an ad play anyway, a
#      small script skips it (mutes it, jumps to its end or plays it at 16×, clicks Skip).
#      Kept out of YouTube's sight: its checks for a blocker (bait requests, native-looking
#      functions) find nothing, and its "ad blockers aren't allowed" message is taken out
#      of what it sends, or put away should it show over a video. A video YouTube refuses to
#      play says so, in the player.
#
# Block lists are downloaded in the background and refreshed weekly; a short built-in
# list covers the biggest ad networks until the first download finishes.

import ipaddress
import threading
import time

from PyQt6.QtCore import QTimer, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWebEngineCore import QWebEngineScript, QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor

from . import clean_links, cookies, site_quirks, storage

BLOCK_LISTS = {
    # Peter Lowe's ad & tracking server list: small and careful about false positives
    "peter-lowe.txt": "https://pgl.yoyo.org/adservers/serverlist.php?hostformat=nohtml&showintro=0&mimetype=plaintext",
    # StevenBlack's unified hosts (ads + malware), the list Pi-hole setups commonly use
    "stevenblack-hosts.txt": "https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts",
}
REFRESH_SECONDS = 7 * 24 * 3600

BUILTIN_DOMAINS = {
    "doubleclick.net", "googlesyndication.com", "googleadservices.com", "google-analytics.com",
    "googletagservices.com", "googletagmanager.com", "adservice.google.com", "amazon-adsystem.com",
    "adnxs.com", "criteo.com", "criteo.net", "taboola.com", "outbrain.com", "scorecardresearch.com",
    "quantserve.com", "moatads.com", "rubiconproject.com", "pubmatic.com", "openx.net",
    "casalemedia.com", "adsrvr.org", "advertising.com", "yieldmo.com", "sharethrough.com", "teads.tv",
    "smartadserver.com", "33across.com", "hotjar.com", "media.net", "bidswitch.net", "indexww.com",
    "lijit.com", "contextweb.com", "adform.net", "zemanta.com", "revcontent.com", "mgid.com",
}
_NOT_DOMAINS = {"localhost", "localhost.localdomain", "local", "broadcasthost", "0.0.0.0", "ip6-localhost"}

_SKIPPED_TYPES = {
    QWebEngineUrlRequestInfo.ResourceType.ResourceTypeMainFrame,
    QWebEngineUrlRequestInfo.ResourceType.ResourceTypeNavigationPreloadMainFrame,
}

ADS = ("ins.adsbygoogle, .adsbygoogle, amp-ad, amp-embed[type='taboola'], iframe[id^='google_ads_iframe'], "
       "div[id^='div-gpt-ad'], div[id^='taboola-'], .OUTBRAIN, [data-ad-slot], [data-google-query-id]")
COSMETIC_CSS = ADS + " { display: none !important; }"

# The box round an ad, with room kept for it and perhaps "Advertisement" over it: an ad gone, that was a blank space.
# Hidden if there's nothing else in it at all (and looked at again: shown, if something's put in it since). So is one
# that says it's for an ad, by a name of the site's own (CNN's ad-slot, Fox's gam), if it's big and still empty once the
# page is there; a small one's left alone, as sites put those out to see whether ads are blocked. Looked for
# as the page comes in and as you scroll, which is when a page adds more of them; not all the time.
EMPTY_PLACES = r"""
(() => {
  const ADS = %s, LABEL = /^[\s\-–—:·|]*(?:(?:advertisements?|ads?|advert|sponsored|ad feedback|story continues below(?: advertisement)?|continue reading below|article continues (?:below|after)(?: this)?(?: ad(?:vertisement)?)?|(?:scroll|keep scrolling) (?:down )?to continue(?: with content)?|remove ads?|report (?:this )?ad)[\s\-–—:·|.]*)*$/i;
  const NOTHING = new Set(['SCRIPT', 'STYLE', 'LINK', 'META', 'NOSCRIPT', 'TEMPLATE', 'BR']);
  const STOP = new Set(['BODY', 'HTML', 'MAIN', 'ARTICLE', 'HEADER', 'NAV', 'FORM', 'TR', 'TBODY', 'TABLE']);
  const SHOWS = 'img, picture, svg, video, audio, canvas, iframe, object, embed, input, textarea, select, button';
  const NAMED = /(^|[^a-z])(ads?|ad-?(?:slot|unit|wrap|wrapper|container|banner)s?|advert|advertisements?|dfp|gam)(?![a-z])/;
  const empty = new Set();  // (what says it's for an ad, and has nothing in it)
  const words = (el) => (el.id + ' ' + (el.getAttribute('class') || '')).replace(/([a-z])([A-Z])/g, '$1-$2').toLowerCase();
  const isAd = (el) => el.matches(ADS) || empty.has(el);
  const hasAd = (el) => !!el.querySelector(ADS) || [...empty].some((one) => el.contains(one));
  const label = (words) => words.length < 200 && LABEL.test(words);
  const filled = new MutationObserver(() => later(100));  // (something's put in one that's hidden: it may be wanted)
  const put = new Map();  // (each box that's hidden: what undoes it)
  const only = (box) => {  // (nothing but an ad, and what says it's one)
    for (const node of box.childNodes) {
      if (node.nodeType === Node.TEXT_NODE) { if (!label(node.data)) return false; continue; }
      if (node.nodeType !== Node.ELEMENT_NODE || NOTHING.has(node.tagName) || isAd(node)) continue;
      if (node.shadowRoot || node.matches(SHOWS)) return false;
      if (hasAd(node)) { if (!only(node)) return false; continue; }
      const said = node.textContent.trim();
      if (node.querySelector(SHOWS) || !label(said)) return false;
      if (!said && (node.id || node.tagName.includes('-'))) return false;  // (something's to be put there yet)
    }
    return true;
  };
  const set = (el, name, to) => {  // (and how to have it as it was)
    const was = el.style.getPropertyValue(name), how = el.style.getPropertyPriority(name);
    el.style.setProperty(name, to, 'important');
    return () => was ? el.style.setProperty(name, was, how) : el.style.removeProperty(name);
  };
  const hide = (box) => {
    const back = [set(box, 'display', 'none')];
    // (what it was in can be kept tall for it: CNN's header is, 317 pixels of it)
    for (let up = box.parentElement, n = 0; up && n < 5 && !['BODY', 'MAIN', 'ARTICLE'].includes(up.tagName); up = up.parentElement, n++) {
      const least = parseFloat(getComputedStyle(up).minHeight);
      if (least >= 60 && least <= 600 && Math.abs(up.offsetHeight - least) < 1) back.push(set(up, 'min-height', '0'));
    }
    put.set(box, back);
    filled.observe(box, {childList: true, subtree: true, characterData: true});
  };
  const show = (box) => {
    put.get(box).forEach((undo) => undo());
    put.delete(box);
  };
  let there = false;  // (the page is, and has had a moment to fill its places)
  const find = () => {
    for (const el of [...empty]) if (!el.isConnected || !only(el)) empty.delete(el);
    if (!there) return;
    for (const el of [...document.querySelectorAll('[id*="ad" i], [class*="ad" i], [class*="dfp" i], [id*="dfp" i]')].reverse()) {
      if (empty.has(el) || STOP.has(el.tagName) || !/^(DIV|ASIDE|SECTION|SPAN|INS|LI)$/.test(el.tagName) || !NAMED.test(words(el)) || el.shadowRoot) continue;
      if (only(el) && el.offsetHeight >= 40 && el.offsetWidth >= 100 && getComputedStyle(el).backgroundImage === 'none') empty.add(el);
    }
  };
  const look = () => {
    find();
    for (const box of [...put.keys()]) if (!box.isConnected || !(isAd(box) || hasAd(box)) || !only(box)) show(box);
    for (const ad of [...document.querySelectorAll(ADS), ...empty]) {
      let box = empty.has(ad) && !put.has(ad) ? ad : null;
      for (let up = ad.parentElement, n = 0; up && n < 5 && !STOP.has(up.tagName) && !put.has(up) &&
           up.getAttribute('role') !== 'main' && only(up); up = up.parentElement, n++) box = up;
      if (!box) continue;
      hide(box);
    }
  };
  let soon = 0;
  const later = (ms) => { if (!soon) soon = setTimeout(() => { soon = 0; look(); }, ms); };
  document.addEventListener('DOMContentLoaded', () => {  // (some pages never finish loading)
    look(); setTimeout(() => { there = true; look(); }, 4000);
  });
  addEventListener('load', () => { look(); setTimeout(() => { there = true; look(); }, 1500); setTimeout(look, 5000); });
  addEventListener('scroll', () => later(700), {passive: true, capture: true});
})();
""" % repr(ADS)

YOUTUBE_SKIPPER = """
// (four times a second, one look for a player showing an ad: ten, in every YouTube tab all day, was more than it
// needed, and an ad's still gone within a quarter of a second)
let putAway = [], from = '';
const hide = (el) => { el.style.setProperty('display', 'none', 'important'); putAway.push(el); };
setInterval(() => {
  // (YouTube's "ad blockers violate YouTube's Terms" message, should one get past the pruner: put away, and the
  // video it paused carries on. Once for each video: it uses the same message, and the same shade behind it, again,
  // and that shade is its other dialogs' too, so it's let go of once the message has gone)
  const notice = document.querySelector('tp-yt-paper-dialog ytd-enforcement-message-view-model');
  if (!notice && putAway.length) {
    putAway.forEach(el => el.style.removeProperty('display'));
    putAway = []; from = '';
  }
  if (notice && from !== location.href) {
    from = location.href;
    const dialog = notice.closest('tp-yt-paper-dialog');
    if (dialog) hide(dialog);
    document.querySelectorAll('tp-yt-iron-overlay-backdrop').forEach(hide);
    const paused = document.querySelector('#movie_player video');
    if (paused && paused.paused) paused.play().catch(() => {});
  }
  const player = document.querySelector('.html5-video-player.ad-showing');
  if (!player) return;
  const skip = document.querySelector('.ytp-skip-ad-button, .ytp-ad-skip-button, .ytp-ad-skip-button-modern');
  if (skip) { skip.click(); return; }
  const video = player.querySelector('video');
  if (!video) return;
  video.muted = true;
  if (isFinite(video.duration) && video.duration > 0) video.currentTime = video.duration;
  else video.playbackRate = 16;  // (not seekable yet: over in a moment anyway)
}, 250);
"""

# YouTube's ads in the feed and around the player (hidden; the video's own are taken out before they're planned). A
# place in the feed is hidden wherever in it the ad is: YouTube has moved it, and a blank space was left. Its message
# about blockers is hidden only as a pop-up: in the player's place, YouTube has refused the video, and that's what says
# so (hidden there too, the player was plain black)
YOUTUBE_CSS = (
    "ytd-ad-slot-renderer, ytd-in-feed-ad-layout-renderer, ytd-promoted-sparkles-web-renderer, "
    "ytd-promoted-video-renderer, ytd-display-ad-renderer, ytd-banner-promo-renderer, ytd-statement-banner-renderer, "
    "ytd-compact-promoted-video-renderer, ytd-player-legacy-desktop-watch-ads-renderer, #masthead-ad, #player-ads, "
    ".ytp-ad-overlay-container, .ytp-ad-image-overlay, ytd-rich-item-renderer:has(ytd-ad-slot-renderer), "
    "ytd-rich-section-renderer:has(> #content > ytd-ad-slot-renderer), "
    "ytd-item-section-renderer:has(> #contents > ytd-ad-slot-renderer:only-child), "
    "ytd-rich-section-renderer:has(ytd-statement-banner-renderer), "
    "tp-yt-paper-dialog:has(ytd-enforcement-message-view-model)"
    " { display: none !important; }"
)

# In the page's own world, before YouTube's scripts: the details of a video (the page's first, and each one
# fetched as you go to the next) lose the parts that plan its ads, and the "ad blockers aren't allowed" message
# YouTube sends along with them when it thinks one is here. Everything else in them is left alone.
# JSON.parse and Response.json are wrapped in Proxies, as uBlock Origin does: a wrapper of our own was a function
# whose source anyone could read (Function.prototype.toString showed it, whatever its own toString said), which
# is one of the ways YouTube tells a blocker is here; a Proxy of a native function reads as native.
YOUTUBE_PRUNER = r"""
(() => {
  if (!/(^|\.)youtube\.com$/.test(location.hostname)) return;
  const done = Symbol.for('eclipse.noads');
  if (JSON.parse[done]) return;
  const KEYS = ['adPlacements', 'adSlots', 'playerAds', 'adBreakHeartbeatParams'];
  const prune = (data, depth) => {
    if (!data || typeof data !== 'object' || depth > 3) return data;
    if (Array.isArray(data)) { for (const item of data) prune(item, depth + 1); return data; }
    for (const key of KEYS) if (key in data) delete data[key];
    const messages = data.auxiliaryUi && data.auxiliaryUi.messageRenderers;
    if (messages && typeof messages === 'object' && 'enforcementMessageViewModel' in messages)
      delete messages.enforcementMessageViewModel;
    if (data.playerResponse) prune(data.playerResponse, depth + 1);
    return data;
  };
  const wrap = (real, after) => new Proxy(real, {
    apply: (target, self, args) => after(Reflect.apply(target, self, args)),
    get: (target, key, receiver) => key === done || Reflect.get(target, key, receiver),
  });
  JSON.parse = wrap(JSON.parse, data => prune(data, 0));
  Response.prototype.json = wrap(Response.prototype.json, promise => promise.then(data => prune(data, 0)));
  let initial;
  Object.defineProperty(window, 'ytInitialPlayerResponse', {configurable: true,
    get: () => initial, set: value => { initial = prune(value, 0); }});
})();
"""

# Requests YouTube makes to see whether a blocker is here: a script that only sets a variable, an id. Blocked (as
# everything on doubleclick.net is, from the lists), they told it one was, and the "ad blockers violate YouTube's
# Terms" message followed: let through from YouTube alone. They show no ad.
YOUTUBE_BAIT = ("static.doubleclick.net/instream/ad_status.js", "googleads.g.doubleclick.net/pagead/id")


def youtube_bait(url: QUrl, first_party_host: str) -> bool:
    if _site(first_party_host) != "youtube.com":
        return False
    where = _ace(url.host()) + url.path()
    return any(where.startswith(bait) for bait in YOUTUBE_BAIT)


from .passkey_store import PUBLIC_SUFFIXES  # noqa: E402 (names anyone can have one under)


def _ace(host: str) -> str:
    """A host in punycode ("xn--…"), the form block lists use; Qt hands us international hosts decoded."""
    host = host.rstrip(".")  # ("example.com." is example.com: a trailing dot slipped past every list)
    if host.isascii():
        return host.lower()
    return bytes(QUrl.toAce(host)).decode().lower() or host.lower()


_SECOND_LEVELS = {"co", "com", "net", "org", "ac", "edu", "gov", "gob", "or", "ne", "go", "mil", "nic", "ltd", "plc"}


def _site(host: str) -> str:
    """Rough "registrable domain": news.bbc.co.uk -> bbc.co.uk, cdn.example.com -> example.com. An IP address is
    its own site (127.0.0.1 isn't "0.1")."""
    host = host.strip("[]")
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    labels = _ace(host).removeprefix("www.").split(".")
    # One under a name anyone can have one of (alice.github.io, a shop on myshopify.com): its own site, not the
    # whole platform's (allowing ads on one allowed them on all of them, and their trackers counted as its own)
    for size in (3, 2):
        if len(labels) > size and ".".join(labels[-size:]) in PUBLIC_SUFFIXES:
            return ".".join(labels[-size - 1:])
    # A country's second level not listed (co.uk, com.au, …): only the usual names for one. Any short name under
    # two letters was taken for one, so mail.web.de was its own site, not web.de's (as gmx.de, orf.at, srf.ch):
    # ads allowed on web.de stayed blocked there, and web.de's own requests counted as another site's
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVELS:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def should_block(host: str, first_party_host: str, domains: set[str], allowed_sites=()) -> bool:
    """Block third-party requests to listed domains (or their subdomains), unless the site is allowed."""
    host = _ace(host)
    first_party = _site(first_party_host)
    if not host or _site(host) == first_party or first_party in allowed_sites:
        return False
    labels = host.split(".")
    return any(".".join(labels[i:]) in domains for i in range(len(labels) - 1))


def parse_list(text: str) -> set[str]:
    """Reads both plain domain lists and hosts files ("0.0.0.0 ads.example.com")."""
    domains = set()
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        domain = parts[1] if len(parts) >= 2 and parts[0] in ("0.0.0.0", "127.0.0.1", "::1", "::") else parts[0]
        domain = domain.lower().strip(".")
        if "." in domain and domain not in _NOT_DOMAINS:
            domains.add(domain)
    return domains


PARSED = "parsed.txt"  # (the lists' sites as last read, one a line, under what they were read from)


def read_lists(paths) -> set[str]:
    """The sites in these lists. Kept as read, beside them, till a list changes: working through the lists'
    80,000-odd lines was 30 to 45 ms of every launch, and reading them back is about 5."""
    found = [(path, path.stat()) for path in paths if path.exists()]
    if not found:
        return set()
    key = "read 1 " + " ".join(f"{path.name}:{stat.st_size}:{stat.st_mtime_ns}" for path, stat in found)
    kept = found[0][0].with_name(PARSED)
    try:
        first, _, rest = kept.read_text(encoding="utf-8").partition("\n")
        if first == key and rest:
            return set(rest.split("\n"))
    except (OSError, ValueError):
        pass  # (none yet, or damaged)
    domains = set()
    for path, _stat in found:
        domains |= parse_list(path.read_text(errors="replace"))
    if domains:
        try:
            storage.write_text(kept, key + "\n" + "\n".join(domains))
        except OSError:
            pass  # (a full disk: read the long way next time too)
    return domains


class AdBlocker(QWebEngineUrlRequestInterceptor):
    # A request was blocked on this site (the first-party host, without "www.")
    blocked = pyqtSignal(str)
    # For the privacy report (privacy_report.py): (the site you're on, the tracker's site) as one's blocked, and
    # the site a link's tracking was taken off on. Never from a private window (see OffTheRecord).
    tracker_blocked = pyqtSignal(str, str)
    link_cleaned = pyqtSignal(str)
    _lists_read = pyqtSignal(object)  # (a list downloaded and read, on a thread: every site on them now)
    reports = True

    def __init__(self, store, parent):
        super().__init__(parent)
        self.store = store
        self.profiles = []
        self.domains: set[str] = set(BUILTIN_DOMAINS)
        self.counts: dict[str, int] = {}
        self._network = QNetworkAccessManager(self)
        self.link_cleaner = clean_links.Cleaner()
        self._reading = threading.Lock()  # (one list at a time: they're read together, into one file)
        self._lists_read.connect(self._use_lists)
        self._load_cached_lists()
        QTimer.singleShot(5000, self.update_lists)

    def attach(self, profile, private=False):
        """Start blocking in a profile (every Space profile gets the same blocker; a private window's, its twin
        that tells nothing)."""
        if private and getattr(self, "off_the_record", None) is None:
            self.off_the_record = OffTheRecord(self)
        self.profiles.append(profile)
        profile.setUrlRequestInterceptor(self.off_the_record if private else self)
        self._install_scripts(profile)

    def detach(self, profile):
        if profile in self.profiles:
            self.profiles.remove(profile)
            profile.setUrlRequestInterceptor(None)

    def detach_all(self):
        for profile in self.profiles:
            profile.setUrlRequestInterceptor(None)

    # --- Settings ---------------------------------------------------------------------

    @property
    def enabled(self) -> bool:
        return self.store.settings.get("adblock_enabled", True)

    @property
    def allowed_sites(self) -> list[str]:
        return self.store.settings.setdefault("adblock_allowed_sites", [])

    def set_enabled(self, enabled):
        self.store.settings["adblock_enabled"] = enabled
        self.store.schedule_save()
        self.install_scripts()

    def is_allowed(self, host) -> bool:
        return _site(host) in self.allowed_sites

    def set_allowed(self, host, allowed):
        site = _site(host)
        sites = self.allowed_sites
        if allowed and site not in sites:
            sites.append(site)
        elif not allowed and site in sites:
            sites.remove(site)
        self.store.schedule_save()
        self.install_scripts()

    def count_for(self, url: str) -> int:
        return self.counts.get(_site(QUrl(url).host()), 0)

    # --- Blocking ---------------------------------------------------------------------

    # Set by the extension runtime: applies extensions' declarativeNetRequest rules first;
    # returns True when one of them decided the request
    extension_rules = None

    def interceptRequest(self, info):
        agent = site_quirks.user_agent_for(info.requestUrl().host())
        if agent is not None:
            info.setHttpHeader(b"User-Agent", agent.encode())  # (Google's sign-in: see site_quirks.py)
        if self.extension_rules is not None and self.extension_rules(info):
            return
        if (info.resourceType() == QWebEngineUrlRequestInfo.ResourceType.ResourceTypeMainFrame
                and info.requestMethod() == b"GET" and self.store.settings.get(clean_links.SETTING, True)):
            cleaned = self.link_cleaner.redirect_for(bytes(info.requestUrl().toEncoded()).decode())
            if cleaned:
                info.redirect(QUrl.fromEncoded(cleaned.encode()))
                if self.reports:
                    self.link_cleaned.emit(_site(info.requestUrl().host()))
                return
        if not self.enabled or info.resourceType() in _SKIPPED_TYPES:
            return
        first_party_host = info.firstPartyUrl().host()
        if youtube_bait(info.requestUrl(), first_party_host):
            return
        if should_block(info.requestUrl().host(), first_party_host, self.domains, self.allowed_sites):
            info.block(True)
            first_party = _site(first_party_host)
            self.counts[first_party] = self.counts.get(first_party, 0) + 1
            self.blocked.emit(first_party)
            if self.reports:
                self.tracker_blocked.emit(first_party, _site(info.requestUrl().host()))

    def install_scripts(self):
        for profile in self.profiles:
            self._install_scripts(profile)

    @property
    def reject_cookies(self) -> bool:
        return self.store.settings.get(cookies.SETTING, True)

    def set_reject_cookies(self, on):
        self.store.settings[cookies.SETTING] = on
        self.store.schedule_save()
        self.install_scripts()

    def _install_scripts(self, profile):
        """(Re)install the page scripts, with the current on/off state and allowed sites baked in."""
        cookies.install(profile, self.reject_cookies, self.allowed_sites)  # banners: on even if ads are allowed
        scripts = profile.scripts()
        for old in scripts.find("eclipse-adblock"):
            scripts.remove(old)
        if not self.enabled:
            return
        allowed = repr(self.allowed_sites)
        source = f"""
        (() => {{
          if (location.protocol === 'pbext:') return;  // extension pages aren't websites
          const site = location.hostname.replace(/^www\\./, '');
          if ({allowed}.some(s => site === s || site.endsWith('.' + s))) return;
          const style = document.createElement('style');
          style.textContent = {COSMETIC_CSS!r};
          const add = () => (document.head || document.documentElement).appendChild(style);
          document.documentElement ? add() : document.addEventListener('DOMContentLoaded', add);
          if (/(^|\\.)youtube\\.com$/.test(location.hostname)) {{
            const yt = document.createElement('style');
            yt.textContent = {YOUTUBE_CSS!r};
            document.documentElement ? (document.head || document.documentElement).appendChild(yt)
              : document.addEventListener('DOMContentLoaded', () => document.head.appendChild(yt));
            {YOUTUBE_SKIPPER}
          }} else {{
            {EMPTY_PLACES}
          }}
        }})();
        """
        script = QWebEngineScript()
        script.setName("eclipse-adblock")
        script.setSourceCode(source)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)  # isolated from page scripts
        script.setRunsOnSubFrames(False)
        scripts.insert(script)
        if not self.is_allowed("youtube.com"):
            pruner = QWebEngineScript()
            pruner.setName("eclipse-adblock")  # (the same name: removed with the rest when blocking's turned off)
            pruner.setSourceCode(YOUTUBE_PRUNER)
            pruner.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
            pruner.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)  # (YouTube's own JSON and fetch: theirs)
            pruner.setRunsOnSubFrames(True)  # (videos embedded in other sites too)
            scripts.insert(pruner)

    # --- Block lists ------------------------------------------------------------------

    def _list_dir(self):
        folder = storage.data_dir() / "blocklists"
        folder.mkdir(exist_ok=True)
        return folder

    def _list_paths(self):
        return [self._list_dir() / name for name in BLOCK_LISTS]

    def _load_cached_lists(self):
        self._use_lists(read_lists(self._list_paths()))

    def _use_lists(self, sites):
        self.domains = set(BUILTIN_DOMAINS) | sites

    def update_lists(self, force=False):
        for name, url in BLOCK_LISTS.items():
            path = self._list_dir() / name
            if force or not path.exists() or time.time() - path.stat().st_mtime > REFRESH_SECONDS:
                reply = self._network.get(QNetworkRequest(QUrl(url)))
                reply.finished.connect(lambda reply=reply, path=path: self._list_downloaded(reply, path))

    def _list_downloaded(self, reply, path):
        reply.deleteLater()
        if reply.error() != QNetworkReply.NetworkError.NoError:
            return  # keep the cached copy; we'll try again next launch
        # On a thread: reading them takes a tenth of a second or so, twice over when both lists come, with no page
        # or key answered meanwhile
        threading.Thread(target=self._take_list, args=(bytes(reply.readAll()), path, self._list_paths()),
                         name="block lists", daemon=True).start()

    def _take_list(self, data, path, paths):
        """(On a thread.) Keep a downloaded list, if it is one, and read them all again."""
        text = data.decode(errors="replace")
        with self._reading:
            if len(parse_list(text)) < 500:
                return  # an error page, not a block list
            try:
                storage.write_text(path, text)
            except OSError:
                return  # (a full disk: the one before still stands, and it's tried again next launch)
            sites = read_lists(paths)
        try:
            self._lists_read.emit(sites)
        except RuntimeError:
            pass  # (the window's gone: closing)


class OffTheRecord(AdBlocker):
    """Private windows' blocker: blocks just as the main one does (its lists and settings), but reports nothing, so
    nothing of private browsing reaches the privacy report. Its blocks are counted on its own (private windows'
    shields), never in the main window's: a site's count there told of a visit in a private window. Extensions' rules aren't applied: extensions don't run here, and with
    them, their webRequest listeners were told every address you went to."""

    reports = False
    domains = property(lambda self: self.main.domains)
    extension_rules = None

    def __init__(self, main):
        QWebEngineUrlRequestInterceptor.__init__(self, main)
        self.main, self.store, self.link_cleaner, self.profiles = main, main.store, main.link_cleaner, []
        self.counts = {}  # (its own: gone with the private session)

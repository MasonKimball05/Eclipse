# What Eclipse knows of other people's websites: the names of YouTube's parts, where Gmail keeps its unread mail, which
# button on the Chrome Web Store is Google's. A site can change any of it on any day, and what leaned on it stops working,
# mostly without a word. So it's all here, in one place to mend, and tools/site_check.py looks at the real sites every
# day (.github/workflows/sites.yml) and says what's gone (CHECKS, at the end).
#
# Only the sites' own markup: what's done with it is in the file that takes it from here. Google's sign-in has a file of
# its own (site_quirks.py), and so has each kind of live folder.

import json


# --- YouTube: its ads (adblock.py) -----------------------------------------------------------------------------------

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


# --- What a page plays, and its buttons (now_playing.py, media_control.py, mini_player.py) ---------------------------

# The site's own next button (YouTube, Spotify, SoundCloud, YouTube Music…), shown: Now Playing's next track too
NEXT_BUTTON = """['.ytp-next-button', '[data-testid="control-button-skip-forward"]', '.skipControl__next',
   'button[aria-label="Next"]', 'button[aria-label="Next track"]', 'ytmusic-player-bar .next-button']
  .map((s) => document.querySelector(s)).find((b) => b && b.offsetParent !== null)"""
PREVIOUS_BUTTON = """['.ytp-prev-button', '[data-testid="control-button-skip-back"]', '.skipControl__previous',
   'button[aria-label="Previous"]', 'button[aria-label="Previous track"]', 'ytmusic-player-bar .previous-button']
  .map((s) => document.querySelector(s)).find((b) => b && b.offsetParent !== null)"""
# On YouTube, never one of the ads and previews that play in its lists (hidden by the ad blocker, they still play). `ad`:
# what plays is an ad, in the player or in a list. `said`: what the page says is playing. YouTube says it of its ads too, and
# can leave an ad's words up over the video after it, so there the player's own title is what counts.
FIND = """
  const youtube = /(^|\\.)youtube\\.com$/.test(location.hostname);
  const player = youtube && document.querySelector('#movie_player, #shorts-player');
  const listed = (m) => youtube && !!m.closest('ytd-ad-slot-renderer, ytd-in-feed-ad-layout-renderer, ' +
    'ytd-promoted-video-renderer, ytd-promoted-sparkles-web-renderer, ytd-video-preview, #inline-preview-player');
  const everything = [...document.querySelectorAll('video, audio')];
  const media = everything.filter((m) => !listed(m));
  const goes = (m) => !m.paused && !m.ended;
  const last = window.__pbNowPlaying;
  const el = media.find((m) => player && player.contains(m) && goes(m)) || media.find(goes) ||
             (last && !listed(last) ? last : null) || media.find((m) => m.currentTime > 0);
  const ad = el ? !!player && player.contains(el) && /(^|\\s)ad-(showing|interrupting)(\\s|$)/.test(player.className)
                : everything.some((m) => listed(m) && goes(m));
  const words = (s) => { const found = document.querySelector(s); return found ? found.textContent.trim() : ''; };
  const meta = navigator.mediaSession && navigator.mediaSession.metadata;
  const covers = [...((meta && meta.artwork) || [])].map((a) => a.src).filter((s) => s.startsWith('https://'));
  let said = {title: (meta && meta.title) || '', artist: (meta && meta.artist) || '', album: (meta && meta.album) || '',
              artwork: covers.pop() || ''};
  const watching = youtube && location.pathname === '/watch' ? new URLSearchParams(location.search).get('v') : null;
  if (player && el && player.contains(el) && said.title) {
    const named = words('#movie_player .ytp-title-link');
    const page = document.title.replace(/^\\(\\d+\\) /, '').replace(/ - YouTube$/, '');
    if (named && named !== said.title && (!watching || named === page))
      said = {title: named, artist: watching ? words('ytd-watch-metadata ytd-channel-name a') : '', album: '',
              artwork: watching ? `https://i.ytimg.com/vi/${encodeURIComponent(watching)}/hqdefault.jpg` : ''};
  }
  const root = document.documentElement;
  const detached = !el && root.getAttribute('data-pb-media');
  const send = (command) => {
    root.setAttribute('data-pb-media-command', command);
    document.dispatchEvent(new Event('pb-media'));
    return root.getAttribute('data-pb-media') === 'paused';
  };
  const next = """ + NEXT_BUTTON + """;
"""
# YouTube's own buttons, where they'd do something: captions if the video has them, like if you're signed in and it's the
# page's video that plays
YOUTUBE_BUTTONS = """
  const seen = (b) => b && b.offsetParent !== null && !b.disabled && b.getAttribute('aria-disabled') !== 'true';
  const pressed = (b) => b.getAttribute('aria-pressed') === 'true';
  const captions = player && el && player.contains(el) && [player.querySelector('.ytp-subtitles-button')].find((b) =>
    seen(b) && !b.querySelector('svg[fill-opacity="0.3"]') && b.hasAttribute('aria-pressed'));
  const like = watching && player && el && player.contains(el) && document.querySelector('ytd-masthead #avatar-btn') &&
    [...document.querySelectorAll('ytd-watch-metadata like-button-view-model button')].find((b) =>
      seen(b) && b.hasAttribute('aria-pressed'));
"""
# A YouTube video's chapters, [[second, title]]: from the page's own lists of them (more than one, so each second once),
# whose links name their video. The page goes on to the next video before its lists do
CHAPTERS = """
  const chapters = new Map();
  if (watching && player && el && player.contains(el))
    for (const a of document.querySelectorAll('ytd-macro-markers-list-item-renderer a[href*="/watch"]')) {
      const to = new URL(a.href, location.href).searchParams, at = parseFloat(to.get('t') || 0);  // (the first has no time)
      const title = a.textContent.split('\\n').map((s) => s.replace(/\\s+/g, ' ').trim())
        .find((s) => s && !/^[\\d:.]+$/.test(s));
      if (to.get('v') === watching && at >= 0 && title && !chapters.has(at)) chapters.set(at, title);
    }
"""


# --- What a tab's preview reads (tab_preview.py) ---------------------------------------------------------------------

LIVE = {
    "mail": ("Unread", r"""
        [...document.querySelectorAll('tr.zA.zE')].slice(0, %d).map(row => {
            const who = row.querySelector('.yX [name], .yX [email], .zF, .yP');
            const subject = row.querySelector('.bog, .bqe, .y6');
            return [who && (who.getAttribute('name') || who.textContent), subject && subject.textContent]
                .filter(Boolean).map(s => s.trim()).join(' — ');
        }).filter(Boolean)"""),
    "calendar": ("Coming up", r"""
        [...document.querySelectorAll('[data-eventid]')].map(chip => {
            const text = (chip.querySelector('.XuJrye') || chip).textContent || chip.getAttribute('aria-label') || '';
            return text.split(',').slice(0, 2).map(s => s.trim()).filter(Boolean).join(' · ');
        }).filter((text, i, all) => text && all.indexOf(text) === i).slice(0, %d)"""),
    # GitHub's notifications page: the unread ones (all of them, if it marks none), repo and title
    "github": ("Notifications", r"""
        (() => {
            const items = [...document.querySelectorAll('.notifications-list-item')];
            const unread = items.filter(item => item.classList.contains('notification-unread'));
            return (unread.length ? unread : items).slice(0, %d).map(item => {
                const title = item.querySelector('.markdown-title');
                const repo = item.querySelector('.f6 .text-bold, .f6');
                const where = repo && repo.textContent.trim().split(/\s+/)[0];
                return [where, title && title.textContent.trim()].filter(Boolean).join(' — ');
            }).filter(Boolean);
        })()"""),
    # Slack: the channels and messages with something unread, and how many mention you
    "slack": ("Unread", r"""
        [...document.querySelectorAll('.p-channel_sidebar__channel--unread')].slice(0, %d).map(channel => {
            const name = channel.querySelector('.p-channel_sidebar__name');
            const badge = channel.querySelector('.p-channel_sidebar__badge');
            const mentions = badge && parseInt(badge.textContent, 10);
            return name && (name.textContent.trim() +
                (mentions ? ` · ${mentions} mention${mentions === 1 ? '' : 's'}` : ''));
        }).filter(Boolean)"""),
    # YouTube's Watch Later list: the top of it, title and channel. (Its lists are made of yt-lockup-view-model since late
    # 2026, not for everyone at once; the old kind is still read)
    "youtube": ("Watch later", r"""
        [...document.querySelectorAll('ytd-playlist-video-renderer, ytd-browse[page-subtype="playlist"] yt-lockup-view-model')]
          .slice(0, %d).map(video => {
            const title = video.querySelector('#video-title, h3');
            const channel = video.querySelector('ytd-channel-name a, ytd-channel-name #text, ' +
                'yt-content-metadata-view-model a[href^="/@"], yt-content-metadata-view-model a[href^="/channel/"]');
            return [title && title.textContent.trim(), channel && channel.textContent.trim()]
                .filter(Boolean).join(' — ');
        }).filter(Boolean)"""),
}


# --- The Chrome Web Store (ext/host.py) ------------------------------------------------------------------------------

# On an extension's page in the Chrome Web Store, "Add to Eclipse" where Google's "Add to Chrome" is (grayed out: it takes
# us for a browser that can't), and its "currently unavailable" banner goes, as it isn't so here. Any other banner stays:
# they're warnings about the extension. The store's class names change, so its button is found by where it is, the
# disabled one in the section with the extension's name; if it can't be, ours floats at the bottom right.
STORE_BUTTON = """(() => {
  if (location.hostname !== 'chromewebstore.google.com') return;
  const button = document.createElement('button');
  button.textContent = 'Add to Eclipse';
  button.id = 'add-to-eclipse';
  const look = 'border:0;border-radius:999px;background:#6d4aff;color:#fff;cursor:pointer;white-space:nowrap;' +
    'font:500 14px "Google Sans",Roboto,-apple-system,sans-serif;';
  // Eclipse says how it's going ('downloading', 'added' or ''), when asked and as that changes (ui.tell_store)
  const words = {downloading: 'Downloading…', added: 'Downloaded  ▾'};
  let state = '';
  window.eclipseStoreState = (href, now) => {
    if (href !== location.href) return;
    state = now;
    button.textContent = words[state] || 'Add to Eclipse';
    button.disabled = state === 'downloading';
    button.style.background = state ? '#e8e4fb' : '#6d4aff';
    button.style.color = state === 'downloading' ? '#5f5f66' : state ? '#4a2fd0' : '#fff';
    button.style.cursor = button.disabled ? 'default' : 'pointer';
  };
  const say = what => console.log('%s' + what + location.href);  // with this session's secret
  const inPlace = look + 'height:40px;padding:0 24px';
  const floating = look + 'position:fixed;right:24px;bottom:24px;z-index:2147483647;padding:12px 20px;' +
    'box-shadow:0 8px 28px rgba(0,0,0,.25)';
  button.onclick = event => {
    event.stopPropagation();
    const at = button.getBoundingClientRect();
    say(state === 'added' ? `!${Math.round(at.left)},${Math.round(at.bottom + 4)}|` : '');
  };
  const onDetail = () => /\\/detail\\/.*[a-p]{32}/.test(location.pathname);
  let since = 0, page = '';
  const hidden = new Set();
  const hide = element => { element.style.setProperty('display', 'none', 'important'); hidden.add(element); };
  const theirs = () => {
    // (the pages you came from are still there, hidden: the name that's showing is this one's. With its icon: the search's
    // page has a title and a disabled button too, and shows till this one's come)
    const section = [...document.querySelectorAll('h1')].filter(h => h.getClientRects().length && h.parentElement.querySelector('img'))
      .map(h => h.closest('section')).find(s => s);
    return section && [...section.querySelectorAll('button[disabled]')].find(b => b !== button && b.textContent.trim());
  };
  const banner = () => [...document.querySelectorAll('button[aria-label]')]
    .filter(b => /currently unavailable/i.test(b.getAttribute('aria-label')))
    .map(b => { let e = b; while (e && !e.querySelector('[role="img"]')) e = e.parentElement; return e; })
    .filter(e => e && !e.querySelector('h1'));
  // (signed out, Google's ad for Chrome is right over the button)
  const ad = () => [...document.querySelectorAll('iframe[name="callout"]')].map(f => f.parentElement);
  // The store is a single-page app: show the button only on an extension's page
  const update = () => {
    if (location.pathname !== page) {
      page = location.pathname;
      since = Date.now();
      button.remove();
      window.eclipseStoreState(location.href, '');
      if (onDetail()) say('?');
      for (const element of hidden) element.style.removeProperty('display');
      hidden.clear();
    }
    if (!onDetail() || !document.body) return;
    const old = theirs();
    if (old) {
      const place = old.closest('[data-is-touch-wrapper]') || old;
      if (button.nextElementSibling !== place) {
        button.style.cssText = inPlace;
        window.eclipseStoreState(location.href, state);
        place.before(button);
      }
      if (place.style.display !== 'none') hide(place);
      [...banner(), ...ad()].forEach(e => { if (e.style.display !== 'none') hide(e); });
    } else if (!button.isConnected && Date.now() - since > 2500) {
      button.style.cssText = floating;
      window.eclipseStoreState(location.href, state);
      document.body.appendChild(button);
    }
  };
  setInterval(update, 300);
  update();
})();"""


# --- What's looked for every day ------------------------------------------------------------------------------------------
#
# {page: [(what stops working, what's asked of the page: true if it's still as we know it)]}. Signed out, on a clean
# browser with no ad blocker, so nothing of Gmail, Google Calendar, Slack or GitHub's notifications: those need someone
# signed in, and are looked at by hand.

def _has(*selectors) -> str:
    return "[" + ", ".join(json.dumps(s) for s in selectors) + "].every((s) => document.querySelector(s))"


CHECKS = {
    "https://www.youtube.com/watch?v=aqz-KE-bpKQ": [  # (Big Buck Bunny, from the people who made it)
        ("The player, for Now Playing, Moons and the mini player", _has("#movie_player video", ".html5-video-player")),
        ("The next and previous buttons", _has(".ytp-next-button", ".ytp-prev-button")),
        ("The captions button", _has("#movie_player .ytp-subtitles-button")),
        ("The channel's name, in Now Playing", _has("ytd-watch-metadata ytd-channel-name a")),
        ("The like button", _has("ytd-watch-metadata like-button-view-model button")),
        ("The page's bar, which tells if you're signed in", _has("ytd-masthead")),
        ("What a video's details are kept in, where its ads are taken out",
         "!!window.ytInitialPlayerResponse && 'videoDetails' in ytInitialPlayerResponse"),
    ],
    "https://www.youtube.com/watch?v=rfscVS0vtbw": [
        ("A video's chapters", _has('ytd-macro-markers-list-item-renderer a[href*="/watch"]')),
    ],
    "https://www.youtube.com/results?search_query=music": [
        ("The lists ads are hidden in", _has("ytd-item-section-renderer > #contents", "ytd-video-renderer #video-title")),
    ],
    "https://www.youtube.com/playlist?list=PLbpi6ZahtOH6Blw3RGYpWkSByi_T7Rygb": [
        ("A playlist's videos, for Watch Later's preview", "(" + (LIVE["youtube"][1] % 3).strip() + ").length === 3"),
    ],
    "https://chromewebstore.google.com/detail/ublock-origin-lite/ddkjiahejlhfcafbddmgiahcphecmpfh": [
        ("Google's button, which Add to Eclipse takes the place of", """(() => {
            const section = [...document.querySelectorAll('h1')].filter((h) => h.parentElement.querySelector('img'))
              .map((h) => h.closest('section')).find((s) => s);
            return !!section && [...section.querySelectorAll('button')].some((b) => b.textContent.trim());
          })()"""),
    ],
}
# A page that's no page: a site asking for consent, or whether you're a robot, says nothing about its markup
WALLS = """/consent\\.(youtube|google)\\.com|\\/sorry\\//.test(location.href) ||
  /unusual traffic|not a bot|before you continue/i.test((document.body && document.body.innerText || '').slice(0, 4000))"""

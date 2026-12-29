# Privacy Report: what each site tried and asked for, what it was given, and what Eclipse stopped. From the shield in the address pill ("Privacy
# Report for <site>…") or ⌘T ("Privacy Report"): the trackers blocked there over the last 30 days, by the
# company behind them where it's a well-known one, and the links whose tracking was taken off. The whole report
# shows the same across every site, with the sites that tried hardest.
#
# The blocker (adblock.py) says what it blocks; this keeps a count per day, in a small file in your data folder,
# for 30 days. Nothing from private windows (their blocker reports nothing), and it's cleared with history.
#
# What a site asked for (the camera, your location, to open an app…) and what it was told comes through the site_asked hook,
# as does what you chose to give it (a password filled in). Only that it was, and how often: never what it was. A site you've
# decided about for good is there too, by its permissions, whether or not it has asked lately.

import datetime
import html

from PyQt6 import sip
from PyQt6.QtCore import QObject, Qt, QTimer, QUrl
from PyQt6.QtWidgets import QComboBox, QDialogButtonBox, QTextBrowser, QVBoxLayout, QWidget

from . import external_links, gpc, native, storage, webview
from .adblock import _site
from .features import Feature
from .models import display_host
from .motion import FadesIn
from .theme import quiet_scrollbars, stylesheet

DAYS = 30
SAVE_MS = 60 * 1000
FILE = "privacy_report.json"
# The companies behind the trackers seen most (by the tracker's site): anything else is named by its site
OWNERS = {
    "google-analytics.com": "Google", "googletagmanager.com": "Google", "doubleclick.net": "Google",
    "googlesyndication.com": "Google", "googleadservices.com": "Google", "googletagservices.com": "Google",
    "2mdn.net": "Google", "adservice.google.com": "Google", "app-measurement.com": "Google",
    "facebook.net": "Meta", "facebook.com": "Meta", "fbcdn.net": "Meta", "instagram.com": "Meta",
    "amazon-adsystem.com": "Amazon", "bing.com": "Microsoft", "clarity.ms": "Microsoft",
    "adnxs.com": "Microsoft (Xandr)", "linkedin.com": "LinkedIn", "licdn.com": "LinkedIn",
    "ads-twitter.com": "X", "twitter.com": "X", "tiktok.com": "TikTok", "tiktokv.com": "TikTok",
    "pinterest.com": "Pinterest", "snapchat.com": "Snap", "sc-static.net": "Snap", "reddit.com": "Reddit",
    "redditstatic.com": "Reddit", "criteo.com": "Criteo", "criteo.net": "Criteo", "taboola.com": "Taboola",
    "outbrain.com": "Outbrain", "hotjar.com": "Hotjar", "hotjar.io": "Hotjar", "segment.io": "Segment",
    "segment.com": "Segment", "mixpanel.com": "Mixpanel", "amplitude.com": "Amplitude",
    "fullstory.com": "FullStory", "quantserve.com": "Quantcast", "scorecardresearch.com": "Comscore",
    "chartbeat.com": "Chartbeat", "chartbeat.net": "Chartbeat", "newrelic.com": "New Relic",
    "nr-data.net": "New Relic", "rubiconproject.com": "Magnite", "pubmatic.com": "PubMatic",
    "openx.net": "OpenX", "casalemedia.com": "Index Exchange", "adsrvr.org": "The Trade Desk",
    "moatads.com": "Oracle (Moat)", "bluekai.com": "Oracle", "yahoo.com": "Yahoo", "yieldmo.com": "Yieldmo",
    "hubspot.com": "HubSpot", "hs-analytics.net": "HubSpot", "optimizely.com": "Optimizely",
}


def owner(tracker_site: str) -> str:
    return OWNERS.get(tracker_site, tracker_site)


class PrivacyLog:
    """Counts per day: {"2026-10-28": {site: {"trackers": {tracker site: n}, "cleaned": n, "banners": n,
    "asked": {what: {"given": n, "refused": n}}}}}. (The last two only where there are any.)"""

    def __init__(self, path):
        self.path = path
        self.days: dict = storage.read_json(path) or {}
        self.dirty = False
        self.prune()

    @staticmethod
    def today() -> str:
        return datetime.date.today().isoformat()

    def _day(self, site):
        return self.days.setdefault(self.today(), {}).setdefault(site, {"trackers": {}, "cleaned": 0})

    def tracker(self, site, tracker):
        trackers = self._day(site)["trackers"]
        trackers[tracker] = trackers.get(tracker, 0) + 1
        self.dirty = True

    def cleaned(self, site):
        self._day(site)["cleaned"] += 1
        self.dirty = True

    def banner(self, site):
        day = self._day(site)
        day["banners"] = day.get("banners", 0) + 1
        self.dirty = True

    def asked(self, site, what, answer):
        counts = self._day(site).setdefault("asked", {}).setdefault(what, {"given": 0, "refused": 0})
        counts["given" if answer == "given" else "refused"] += 1
        self.dirty = True

    def prune(self):
        oldest = (datetime.date.today() - datetime.timedelta(days=DAYS - 1)).isoformat()
        for day in [d for d in self.days if d < oldest]:
            del self.days[day]
            self.dirty = True

    def clear(self):
        self.days, self.dirty = {}, True
        self.save()

    def save(self):
        if self.dirty:
            self.dirty = False
            storage.write_json(self.path, self.days, private=True)

    def report(self, site=None) -> dict:
        """The last 30 days, for one site (None: every site): {"trackers": {tracker: n}, "cleaned": n, "banners": n,
        "asked": {what: {"given", "refused"}}, "sites": {site: trackers blocked there}, "days": days with anything}."""
        trackers, sites, asked, cleaned, banners, days = {}, {}, {}, 0, 0, set()
        for day, by_site in self.days.items():
            for where, counts in by_site.items():
                if site is not None and where != site:
                    continue
                days.add(day)
                cleaned += counts.get("cleaned", 0)
                banners += counts.get("banners", 0)
                for what, said in counts.get("asked", {}).items():
                    sums = asked.setdefault(what, {"given": 0, "refused": 0})
                    for answer in sums:
                        sums[answer] += said.get(answer, 0)
                for tracker, n in counts.get("trackers", {}).items():
                    trackers[tracker] = trackers.get(tracker, 0) + n
                    sites[where] = sites.get(where, 0) + n
        return {"trackers": trackers, "cleaned": cleaned, "banners": banners, "asked": asked, "sites": sites, "days": len(days)}

    def seen(self) -> dict[str, dict]:
        """{site: {"total": trackers blocked, "asked": what it asked for}}, the last 30 days."""
        out: dict[str, dict] = {}
        for by_site in self.days.values():
            for site, counts in by_site.items():
                one = out.setdefault(site, {"total": 0, "asked": set()})
                one["total"] += sum(counts.get("trackers", {}).values())
                one["asked"] |= set(counts.get("asked", {}))
        return out


# What a site can ask for: what it's called, and its picture (an SF Symbol)
ASKED = {
    "MediaVideoCapture": ("Your camera", "video"), "MediaAudioCapture": ("Your microphone", "mic"),
    "MediaAudioVideoCapture": ("Your camera and microphone", "video"),
    "DesktopVideoCapture": ("Your screen", "rectangle.on.rectangle"), "DesktopAudioVideoCapture": ("Your screen and its sound", "rectangle.on.rectangle"),
    "Geolocation": ("Your location", "location"), "Notifications": ("To send you notifications", "bell"),
    "ClipboardReadWrite": ("What you've copied", "doc.on.clipboard"), "LocalFontsAccess": ("The fonts on this computer", "textformat"),
    "awake": ("To keep the screen on", "sun.max"),
    "password": ("Your password", "key"), "username": ("Your username", "person"), "passkey": ("Your passkey", "person.badge.key"),
    "card": ("Your payment card", "creditcard"), "address": ("Your address", "house"),
}
YOURS = {"password", "username", "passkey", "card", "address"}  # (never without you choosing to)
ALWAYS = ("Every site also sees your internet address, the kind of browser and computer you use, your language, and how big its "
          "window is. Sites need those to work, and Eclipse doesn't hide them. A few requests, such as for Bluetooth, are always refused "
          "before Eclipse hears of them, so they aren't counted here.")


def _times(n: int) -> str:
    return {1: "once", 2: "twice"}.get(n, f"{n:,} times")


def asked_words(given: int, refused: int, now: str | None = None) -> str:
    """What came of it: "Given twice, refused once · Allowed now"."""
    parts = [f"{word} {_times(n)}" for word, n in (("given", given), ("refused", refused)) if n]
    said = ", ".join(parts)
    standing = {"allow": "Always allowed", "block": "Always refused"}.get(now or "", "")
    return " · ".join(p for p in (said[:1].upper() + said[1:], standing) if p)


def asked_rows(asked: dict, rules: dict | None = None) -> list[dict]:
    """What was asked for, and whether it was given: [{"name", "symbol", "said", "given": "yes", "no" or "some"}].
    `rules`: {what: "allow" or "block"}, where it's decided for good (a site with one doesn't ask again)."""
    rules, rows = rules or {}, []
    for what in {**asked, **rules}:
        counts = asked.get(what, {})
        given, refused, now = counts.get("given", 0), counts.get("refused", 0), rules.get(what)
        if what.startswith("app:"):
            name, symbol = f"To open another app ({what[4:]}: links)", "arrow.up.forward.app"
        else:
            name, symbol = ASKED.get(what, (f"Something else ({what})", "questionmark.circle"))
        yes, no = given or now == "allow", refused or now == "block"
        rows.append({"name": name, "symbol": symbol, "said": asked_words(given, refused, now), "yours": what in YOURS,
                     "given": "some" if yes and no else "yes" if yes else "no"})
    return sorted(rows, key=lambda r: (r["yours"], r["name"]))


def did_rows(report: dict, signal: bool, cookies: int | None = None) -> list[dict]:
    """What Eclipse did there: [{"name", "symbol", "said"}]."""
    total, cleaned, banners = sum(report["trackers"].values()), report["cleaned"], report["banners"]
    rows = []
    if total:
        rows.append({"name": f"Blocked {total:,} tracker{'' if total == 1 else 's'}", "symbol": "shield.lefthalf.filled",
                     "said": "Requests to companies that follow you from site to site"})
    if cleaned:
        rows.append({"name": f"Took tracking off {cleaned:,} link{'' if cleaned == 1 else 's'}", "symbol": "link",
                     "said": f"Before {'it' if cleaned == 1 else 'they'} opened"})
    if banners:
        rows.append({"name": f"Answered {banners:,} cookie banner{'' if banners == 1 else 's'}", "symbol": "hand.raised",
                     "said": "With “Reject all”, or only what's necessary"})
    rows.append({"name": ("Asks " if signal else "Doesn't ask ") + ("sites" if cookies is None else "it") + " not to sell or share your data",
                 "symbol": "megaphone", "said": "With every request (Global Privacy Control)" if signal else "Turned off in Settings → Privacy"})
    if cookies is not None:
        rows.append({"name": f"Keeps {cookies:,} cookie{'' if cookies == 1 else 's'} for it", "symbol": "circle.grid.2x2",
                     "said": "How it knows you when you're back. Clear them in Site Settings"})
    return rows


def _companies(report: dict) -> dict[str, dict]:
    companies: dict[str, dict] = {}
    for tracker, n in report["trackers"].items():
        company = companies.setdefault(owner(tracker), {"count": 0, "sites": set()})
        company["count"] += n
        company["sites"].add(tracker)
    return companies


def summary(total: int, asked: int) -> str:
    """A site in the list: "12 blocked · asked for 2 things"."""
    return " · ".join(p for p in (f"{total:,} blocked" if total else "", f"asked for {asked} thing{'' if asked == 1 else 's'}" if asked else "") if p)


def report_html(report: dict, site: str | None, asked=(), did=()) -> str:
    """The report as a page: what it asked for, what was done, and what was blocked, by company."""
    e = html.escape
    total, companies = sum(report["trackers"].values()), _companies(report)
    where = f"on {e(site)}" if site else "across every site"
    parts = [f"<h2>Privacy Report</h2><p style='opacity:.7'>The last {DAYS} days, {where}.</p>"]

    def table(title, rows):
        if rows:
            parts.append(f"<h3>{title}</h3><table width='100%' cellpadding='4'>")
            for row in rows:
                parts.append(f"<tr><td><b>{e(row['name'])}</b><br><span style='opacity:.6'>{e(row['said'])}</span></td></tr>")
            parts.append("</table>")
    table("What it asked for" if site else "What sites asked for", [r for r in asked if not r["yours"]])
    table("What you gave it" if site else "What you gave sites", [r for r in asked if r["yours"]])
    table("What Eclipse did", did)
    if not total and not report["cleaned"]:
        parts.append("<p>Nothing blocked yet. Trackers this site tries to load will show here.</p>" if site else
                     "<p>Nothing blocked yet.</p>")
    else:
        noun = "tracker" if total == 1 else "trackers"
        parts.append(f"<p><b style='font-size:22px'>{total:,}</b> {noun} blocked"
                     + (f" from <b>{len(companies)}</b> compan{'y' if len(companies) == 1 else 'ies'}" if total else "")
                     + "</p>")
    if report["cleaned"]:
        parts.append(f"<p><b>{report['cleaned']:,}</b> link{'s' if report['cleaned'] != 1 else ''} had tracking "
                     "taken off before they opened.</p>")
    if companies:
        parts.append("<h3>Who tried to track you</h3><table width='100%' cellpadding='4'>")
        for company, info in sorted(companies.items(), key=lambda c: -c[1]["count"])[:25]:
            hosts = ", ".join(sorted(info["sites"])[:4])
            parts.append(f"<tr><td><b>{e(company)}</b><br><span style='opacity:.6'>{e(hosts)}</span></td>"
                         f"<td align='right'>{info['count']:,}</td></tr>")
        parts.append("</table>")
    if site is None and report["sites"]:
        parts.append("<h3>Sites that tried hardest</h3><table width='100%' cellpadding='4'>")
        for where_site, n in sorted(report["sites"].items(), key=lambda s: -s[1])[:15]:
            parts.append(f"<tr><td>{e(where_site)}</td><td align='right'>{n:,}</td></tr>")
        parts.append("</table>")
    parts.append(f"<p style='opacity:.6'>{e(ALWAYS)}</p>")
    return "".join(parts)


def report_state(report: dict, site: str | None, asked=(), did=()) -> dict:
    """The same for the native window (native/Sources/PrivacyReport.swift)."""
    total, cleaned = sum(report["trackers"].values()), report["cleaned"]
    companies = _companies(report)
    empty = ""
    if not total and not cleaned:
        empty = "Nothing blocked yet." + (" Trackers this site tries to load will show here." if site else "")
    of = f" from {len(companies)} compan{'y' if len(companies) == 1 else 'ies'}" if total else ""
    return {"where": f"The last {DAYS} days, {f'on {site}' if site else 'across every site'}.", "empty": empty, "chosen": site or "",
            "asked": [r for r in asked if not r["yours"]], "gave": [r for r in asked if r["yours"]], "did": list(did), "always": ALWAYS,
            "total": f"{total:,}", "total_words": f"tracker{'' if total == 1 else 's'} blocked{of}",
            "cleaned": f"{cleaned:,}" if cleaned else "",
            "cleaned_words": f"link{'' if cleaned == 1 else 's'} had tracking taken off before opening",
            "companies": [{"name": name, "count": c["count"],
                           "detail": ", ".join(sorted(c["sites"])[:4]) if c["sites"] != {name} else ""}
                          for name, c in sorted(companies.items(), key=lambda c: -c[1]["count"])[:25]],
            "sites": [{"name": where, "count": n, "detail": ""}
                      for where, n in sorted(report["sites"].items(), key=lambda s: -s[1])[:15]] if site is None else []}


class NativeReport(QObject):
    """The report in a window drawn by SwiftUI: every site down its side, and the one you're on."""

    def __init__(self, browser, site):
        super().__init__(browser)
        self.feature = browser.feature("privacy_report")
        self.page = native.NativePage({
            "page": "privacy_report", "title": "Privacy Report", "width": 860, "height": 660, "min_width": 640, "min_height": 420,
            "list": self.feature.sites(site), **self.feature.state(site), **native.theme_state(browser.theme)}, self)
        self.page.action.connect(self._act)
        self.page.closed.connect(self.deleteLater)

    def _act(self, name, event):
        if name == "close":
            self.page.close()
        elif name == "pick":
            self.page.update(self.feature.state(str(event.get("site") or "") or None))


class ReportWindow(FadesIn, QWidget):
    def __init__(self, browser, site):
        super().__init__(None, Qt.WindowType.Window)
        self.feature = browser.feature("privacy_report")
        self.setWindowTitle(f"Privacy Report · {site}" if site else "Privacy Report")
        self.setProperty("panel", True)
        self.setStyleSheet(stylesheet(browser.theme))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(560, 640)
        self.setMinimumSize(420, 360)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 14)
        self.which = QComboBox()
        self.which.setAccessibleName("Site")
        self.which.addItem("Every site", "")
        for one in self.feature.sites(site):
            self.which.addItem(one["name"], one["name"])
        self.which.setCurrentIndex(max(0, self.which.findData(site or "")))
        self.which.currentIndexChanged.connect(lambda _at: self._show(self.which.currentData() or None))
        layout.addWidget(self.which)
        self.text = QTextBrowser()
        self.text.setObjectName("Answer")
        self.text.setOpenLinks(False)
        quiet_scrollbars(self.text)
        layout.addWidget(self.text, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)
        self._show(site)

    def _show(self, site):
        self.setWindowTitle(f"Privacy Report · {site}" if site else "Privacy Report")
        self.text.setHtml(report_html(self.feature.log.report(site), site, *self.feature.told(site)))


class PrivacyReportFeature(Feature):
    name = "privacy_report"

    def __init__(self, window):
        super().__init__(window)
        self.log = PrivacyLog(storage.data_dir() / FILE)
        window.adblock.tracker_blocked.connect(self.log.tracker)
        window.adblock.link_cleaned.connect(self.log.cleaned)
        self.timer = QTimer(window, interval=SAVE_MS, timeout=lambda: (self.log.prune(), self.log.save()))
        self.timer.start()
        self.shown = None
        webview.WebPage.banner_answered = self._banner

    def site_asked(self, site, what, answer):
        self.log.asked(_site(site), what, answer)

    def _banner(self, page):
        url = page.url()
        if url.host() and not page.profile().isOffTheRecord():
            self.log.banner(_site(url.host()))

    def _rules(self) -> dict[str, dict]:
        """{site: {what: "allow" or "block"}}: what's decided for good."""
        out: dict[str, dict] = {}
        for origin, _label, kind, value, _profile in self.window.permissions.all_rules():
            if host := QUrl(origin).host():
                out.setdefault(_site(host), {})[kind.name] = value
        for origin, scheme in external_links.all_rules(self.window.store.settings):
            if host := QUrl(origin).host():
                out.setdefault(_site(host), {})[f"app:{scheme}"] = "allow"
        return out

    def _cookies(self, site) -> int:
        """How many are kept for it now, in every profile."""
        n = 0
        for profile in self.window._profiles.values():
            for _name, domain, _path in list(webview.cookie_ledger(profile).cookies):
                n += _site(domain.lstrip(".")) == site
        return n

    def told(self, site) -> tuple[list, list]:
        """(what it asked for, what Eclipse did), for a site or every one."""
        report, rules = self.log.report(site), self._rules().get(site, {}) if site else {}
        return asked_rows(report["asked"], rules), did_rows(report, gpc.on(self.window.store.settings), self._cookies(site) if site else None)

    def state(self, site) -> dict:
        return report_state(self.log.report(site), site, *self.told(site))

    def sites(self, also=None) -> list[dict]:
        """Every site there's something to say of, most blocked first; `also` is one to have whatever's known of it."""
        seen, rules = self.log.seen(), self._rules()
        for site in [*rules, *([also] if also else [])]:
            seen.setdefault(site, {"total": 0, "asked": set()})
        order = sorted(seen.items(), key=lambda s: (-s[1]["total"], s[0]))
        return [{"name": site, "said": summary(one["total"], len(one["asked"] | set(rules.get(site, ()))))} for site, one in order]

    def show(self, site=None):
        """The report for a site (None: every site), as it is now: one that's still open gives way to it."""
        if self.shown is not None and not sip.isdeleted(self.shown):
            (self.shown.page if isinstance(self.shown, NativeReport) else self.shown).close()
        if native.available():
            self.shown = NativeReport(self.window, site)
            if self.shown.page.id:
                return self.shown
        self.shown = ReportWindow(self.window, site)
        self.shown.show()
        return self.shown

    def site_menu(self, menu, tab):
        host = QUrl(tab.url).host() if tab and tab.url else ""
        if host:
            site = _site(host)
            menu.addAction(f"Privacy Report for {display_host(tab.url)}…").triggered.connect(lambda: self.show(site))

    def commands(self):
        return [("Privacy Report", "ph.shield-check", self.show)]

    def history_cleared(self):
        self.log.clear()

    def shutdown(self):
        webview.WebPage.banner_answered = None
        self.log.prune()
        self.log.save()


FEATURE = PrivacyReportFeature

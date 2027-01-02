// The sites you visit most, each once, as the Mac's start page has them (browser/start_view.py).

import Foundation

public struct Site: Equatable, Identifiable, Sendable {
    public var host: String
    public var url: String  // (its home page if you've been there, else the page you visit most)
    public var name: String

    public var id: String { host }
}

extension History {
    /// By visits, the recent ones worth more. `without`: hosts that aren't wanted.
    public func sites(most limit: Int, without: Set<String> = [], now: Date) -> [Site] {
        struct Found { var worth = 0.0, best: Visit, most: Double, home: Visit? }
        var found: [String: Found] = [:]
        for visit in visits {
            let host = siteHost(visit.url), worth = visit.worth(now)
            guard !host.isEmpty, !without.contains(host) else { continue }
            var site = found[host] ?? Found(best: visit, most: worth, home: nil)
            site.worth += worth
            if worth > site.most { (site.best, site.most) = (visit, worth) }
            if site.home == nil, let parts = URLComponents(string: visit.url), ["", "/"].contains(parts.path), parts.query == nil { site.home = visit }
            found[host] = site
        }
        // (by name where two are worth the same: a dictionary's order is never the same twice)
        return found.sorted { ($0.value.worth, $1.key) > ($1.value.worth, $0.key) }.prefix(limit).map { host, site in
            let page = site.home ?? site.best
            return Site(host: host, url: page.url, name: siteName(page.title, host, home: site.home != nil))
        }
    }
}

extension Visit {
    /// (worth half as much every two weeks)
    func worth(_ now: Date) -> Double { min(20, 4 * log2(1 + Double(count))) * pow(0.5, max(0, now.timeIntervalSince(last)) / 86400 / 14) }
}

/// A site's name from its page's title (the part that's its address's name: "BBC" from "BBC - Homepage"; else the last,
/// "Gmail" from "Inbox (3) - Gmail", or a home page's first), or from its address.
public func siteName(_ title: String, _ host: String, home: Bool) -> String {
    let own = siteWord(host), said = { (words: String) in words.lowercased().filter { $0.isLetter || $0.isNumber } }
    let all = title.replacing(#/\s+[·|—–-]\s+/#, with: "\u{0}").split(separator: "\u{0}").map { $0.trimmingCharacters(in: .whitespaces) }
    // (a count, a version, a long headline: the site's own name reads better)
    let parts = all.filter { !$0.isEmpty && $0.count <= 18 && !$0.contains(where: \.isNumber) && !$0.contains("(") }
    if let same = parts.first(where: { said($0) == said(own) }) { return same }
    if home {
        let little: Set = ["home", "homepage", "welcome", "login", "sign in", "log in", "dashboard"]
        if let first = parts.first(where: { !little.contains($0.lowercased()) }) { return first }
    } else if let last = all.last, parts.contains(last) {
        return last
    }
    return own.prefix(1).uppercased() + own.dropFirst()
}

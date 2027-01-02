// The pages you've been to, and what the search bar offers as you type: open tabs, pinned tabs and history, the ones
// you use most and used last first. And which of Today's tabs are due to be tidied away.

import Foundation

public struct Visit: Codable, Equatable, Identifiable, Sendable {
    public var url: String
    public var title: String
    public var count: Int
    public var last: Date

    public var id: String { url }

    public init(url: String, title: String, count: Int = 1, last: Date) {
        (self.url, self.title, self.count, self.last) = (url, title, count, last)
    }
}

/// The pages visited, newest first, each once.
public struct History: Codable, Equatable, Sendable {
    public static let limit = 3000
    public private(set) var visits: [Visit] = []

    public init() {}

    /// A page opened. `again`: the same visit told of once more (its title came, say), not another one.
    public mutating func add(url: String, title: String, at when: Date, again: Bool = false) {
        guard url.hasPrefix("http://") || url.hasPrefix("https://"), url.utf8.count <= 4096 else { return }
        var visit = Visit(url: url, title: title, count: 0, last: when)
        if let i = visits.firstIndex(where: { $0.url == url }) {
            visit = visits.remove(at: i)
            visit.last = max(visit.last, when)
            if !title.isEmpty { visit.title = title }
        }
        if !again || visit.count == 0 { visit.count += 1 }
        visits.insert(visit, at: 0)
        if visits.count > Self.limit { visits.removeLast(visits.count - Self.limit) }
    }

    public mutating func remove(_ url: String) { visits.removeAll { $0.url == url } }

    public mutating func clear(since: Date? = nil) {
        if let since { visits.removeAll { $0.last >= since } } else { visits = [] }
    }
}

/// A line under the search bar.
public struct Suggestion: Equatable, Identifiable, Sendable {
    public enum Kind: Equatable, Sendable { case tab(String), pinned, visited }  // (a tab: its id)
    public var kind: Kind
    public var url: String
    public var title: String

    public var id: String {
        if case .tab(let tab) = kind { return "tab:\(tab)" }
        return url
    }

    public init(kind: Kind, url: String, title: String) { (self.kind, self.url, self.title) = (kind, url, title) }
}

public enum Suggest {
    /// What matches `typed`, best first, each address once (an open tab before the same page pinned or visited).
    public static func find(_ typed: String, open: [Suggestion], pinned: [Suggestion], history: History, now: Date,
                            limit: Int = 8) -> [Suggestion] {
        let typed = typed.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let words = typed.split(separator: " ").map(String.init)
        guard !words.isEmpty else { return [] }
        var found: [(Suggestion, Double)] = []
        var seen = Set<String>()
        func look(_ one: Suggestion, _ worth: Double) {
            guard let fit = match(words, typed, one.title, one.url), seen.insert(key(one.url)).inserted else { return }
            found.append((one, fit + worth))
        }
        for tab in open { look(tab, 30) }
        for tab in pinned { look(tab, 25) }
        for visit in history.visits {
            look(Suggestion(kind: .visited, url: visit.url, title: visit.title), visit.worth(now))
        }
        // (in the order found where two are as good: sorted isn't promised to keep it)
        return found.enumerated().sorted { ($0.element.1, -$0.offset) > ($1.element.1, -$1.offset) }
            .prefix(limit).map(\.element.0)
    }

    private static func match(_ words: [String], _ typed: String, _ title: String, _ url: String) -> Double? {
        let host = siteHost(url).lowercased(), title = title.lowercased(), within = title + " " + url.lowercased()
        guard words.allSatisfy(within.contains) else { return nil }
        if host.hasPrefix(typed) { return 40 }
        if title.hasPrefix(typed) { return 20 }
        return words.allSatisfy { title.contains($0) || host.contains($0) } ? 10 : 0
    }

    /// The same page, whether http or https, with "www." or a last slash or not.
    public static func key(_ url: String) -> String {
        var rest = url[...]
        if let scheme = rest.range(of: "://") { rest = rest[scheme.upperBound...] }
        if rest.hasPrefix("www.") { rest = rest.dropFirst(4) }
        if rest.hasSuffix("/") { rest = rest.dropLast() }
        return String(rest)
    }
}

public enum Tidy {
    public static let hours = [12, 24, 24 * 7, 24 * 30, 0]  // (0: never; the Mac's choices)

    /// The tabs left alone for longer than `hours`, but never the one you're on.
    public static func due(_ tabs: [(id: String, used: Date)], keeping: String?, hours: Int, now: Date) -> [String] {
        guard hours > 0 else { return [] }
        let cutoff = now.addingTimeInterval(-Double(hours) * 3600)
        return tabs.filter { $0.id != keeping && $0.used < cutoff }.map(\.id)
    }
}

// What you type, as a place to go: an address if it looks like one, otherwise a search. The same rules as the Mac's
// command bar (browser/command_bar.py's to_url, go_to and search_url), checked against what it answers
// (Fixtures/addresses.json), but only for the web: a phone has no files or browser pages to open by address.

import Foundation

public enum SearchEngine: String, CaseIterable, Codable, Sendable, Identifiable {
    case google, duckduckgo, bing, brave, kagi, ecosia

    public var id: String { rawValue }

    public var name: String {
        switch self {
        case .google: return "Google"
        case .duckduckgo: return "DuckDuckGo"
        case .bing: return "Bing"
        case .brave: return "Brave Search"
        case .kagi: return "Kagi"
        case .ecosia: return "Ecosia"
        }
    }

    private var address: String {
        switch self {
        case .google: return "https://www.google.com/search?q="
        case .duckduckgo: return "https://duckduckgo.com/?q="
        case .bing: return "https://www.bing.com/search?q="
        case .brave: return "https://search.brave.com/search?q="
        case .kagi: return "https://kagi.com/search?q="
        case .ecosia: return "https://www.ecosia.org/search?q="
        }
    }

    public func url(for text: String) -> String { address + percentEncoded(text.trimmingCharacters(in: .whitespacesAndNewlines)) }
}

public enum Address {
    // (endings in other alphabets by name: "你好.世界" is far more often a search)
    private static let endings = "[a-z]{2,}|xn--[a-z0-9-]+|рф|рус|укр|бел|бг|срб|мкд|қаз|мон|онлайн|сайт|москва|ελ|ευ|հայ|გე|ישראל|امارات|السعودية|مصر|"
        + "قطر|المغرب|ایران|भारत|ভারত|இந்தியா|ไทย|한국|닷컴|닷넷|中国|中國|香港|台湾|台灣|新加坡|公司|网络|网址|网站|在线|商城|中文网|みんな|コム"
    private static let domain = Pattern("^([\\w-]+\\.)+(\(endings))(:\\d+)?([/?#].*)?$")
    private static let local = Pattern("^(([\\w-]+\\.)*localhost|127\\.0\\.0\\.1|\\[[0-9a-f:.]+\\]|([\\w-]+\\.)+test|[\\w-]*[^\\W\\d_][\\w-]*:\\d+)(:\\d+)?([/?#].*)?$")
    private static let ipv4 = Pattern("^((25[0-5]|2[0-4]\\d|1?\\d?\\d)\\.){3}(25[0-5]|2[0-4]\\d|1?\\d?\\d)(:\\d+)?([/?#].*)?$")
    private static let lan = Pattern("^[\\w-]+(\\.[\\w-]+)*\\.(local|lan|home\\.arpa|internal)(:\\d+)?([/?#].*)?$")
    private static let fileLike = Pattern("^[\\w-]+\\.(js|ts|jsx|tsx|mjs|html?|css|json|ya?ml|toml|txt|pdf|png|jpe?g|gif|svg|csv|xml|"
        + "py|rb|rs|go|java|kt|swift|cpp|c|h|sh|zsh|lock|log|zip|md)$")
    private static let web = Pattern("^(https?):/{0,3}(?=[^/])")
    private static let otherScheme = Pattern("^(https?|file|about|chrome|view-source|data|javascript):")
    private static let doi = Pattern("^(?:doi:\\s*)?(10\\.\\d{4,9}/[^\\s\"<>]+)$")
    private static let wrapped = Pattern("^[<\"'“(\\[](https?://[^\\s<>\"”]+)[>\"'”)\\]]$")
    private static let notAName = Pattern("^(tel|sms|fax|callto|sip):")
    private static let port = Pattern(":(\\d+)(?:[/?#]|$)")

    /// A web address if the text looks like one, otherwise nil (meaning: search for it).
    public static func url(from typed: String) -> String? {
        var text = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        if let number = doi.group(1, in: text) { return "https://doi.org/" + percentEncoded(number, keeping: "/:;()") }
        if let inside = wrapped.group(1, in: text) { text = inside }
        if text.isEmpty || text.contains(" ") { return nil }
        if let scheme = web.group(1, in: text) {
            return web.replacing(in: text, with: "\(scheme)://")  // (http:/example.com)
        }
        if otherScheme.matches(text) || notAName.matches(text) { return nil }
        if let number = port.group(1, in: text), (Int(number) ?? .max) > 65535 { return nil }
        if local.matches(text) || ipv4.matches(text) || lan.matches(text) { return "http://" + text }
        return domain.matches(text) ? "https://" + text : nil
    }

    /// "node.js", "config.yaml": more likely something to search for than a site to open.
    public static func looksLikeAFile(_ text: String) -> Bool {
        fileLike.matches(text.trimmingCharacters(in: .whitespacesAndNewlines))
    }

    /// Where Return goes.
    public static func goTo(_ text: String, engine: SearchEngine) -> String {
        (looksLikeAFile(text) ? nil : url(from: text)) ?? engine.url(for: text)
    }
}

/// As Qt's toPercentEncoding: everything but letters, digits and -._~ (and what's kept).
func percentEncoded(_ text: String, keeping: String = "") -> String {
    let plain = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~" + keeping)
    return text.addingPercentEncoding(withAllowedCharacters: plain) ?? text
}

/// A regular expression that doesn't mind case.
private struct Pattern: @unchecked Sendable {
    let expression: NSRegularExpression

    init(_ pattern: String) { expression = try! NSRegularExpression(pattern: pattern, options: [.caseInsensitive]) }

    private func first(_ text: String) -> NSTextCheckingResult? {
        expression.firstMatch(in: text, range: NSRange(text.startIndex..., in: text))
    }

    func matches(_ text: String) -> Bool { first(text) != nil }

    func group(_ n: Int, in text: String) -> String? {
        first(text).flatMap { Range($0.range(at: n), in: text) }.map { String(text[$0]) }
    }

    func replacing(in text: String, with new: String) -> String {
        guard let range = first(text).flatMap({ Range($0.range, in: text) }) else { return text }
        return text.replacingCharacters(in: range, with: new)
    }
}

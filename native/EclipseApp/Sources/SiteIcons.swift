// The sites' own icons, for their tabs and tiles. A page you open says where its icon is, and it's asked for there; a pinned
// tab or Favorite you haven't opened here has its own site asked. Nobody else is, nothing about you goes along (no cookies),
// and a private tab's is never looked for. They're kept in the app's own folder, and go as you clear your history.

import EclipseKit
import ImageIO
import Observation
import UIKit
import WebKit

@MainActor @Observable
final class SiteIcons {
    private var changed = 0
    @ObservationIgnored private var pictures: [String: UIImage] = [:]
    @ObservationIgnored private var onDisk: Set<String>
    @ObservationIgnored private var asked: Set<String> = []  // (since the app was opened: once is enough)
    @ObservationIgnored private var age = 0  // (one more each time they're cleared: what's on its way then isn't kept)
    private let folder: URL
    private static let session: URLSession = {
        let how = URLSessionConfiguration.ephemeral
        (how.httpShouldSetCookies, how.httpCookieAcceptPolicy, how.urlCredentialStorage) = (false, .never, nil)
        (how.timeoutIntervalForRequest, how.timeoutIntervalForResource) = (10, 20)
        return URLSession(configuration: how)
    }()
    nonisolated static let side = 128
    private static let most = 1_000_000  // (bytes)

    init(folder: URL) {
        self.folder = folder
        onDisk = Set((try? FileManager.default.contentsOfDirectory(atPath: folder.path)) ?? [])
    }

    func icon(_ url: String) -> UIImage? {
        _ = changed
        let host = siteHost(url)
        if let made = pictures[host] { return made }
        guard !host.isEmpty, onDisk.contains(name(host)), let kept = UIImage(contentsOfFile: file(host).path) else { return nil }
        pictures[host] = kept
        return kept
    }

    /// A page that has loaded: the icon it names, unless there's one from this week.
    func look(at web: WKWebView) async {
        guard let page = web.url, ["http", "https"].contains(page.scheme), wanted(siteHost(page.absoluteString)) else { return }
        let host = siteHost(page.absoluteString)
        // (largest first; an SVG can't be drawn from here)
        let found = try? await web.callAsyncJavaScript("""
            return [...document.querySelectorAll('link[rel~="icon" i], link[rel^="apple-touch-icon" i]')]
                .filter(l => l.href && !/svg/i.test(l.type + l.href.split(/[?#]/)[0].slice(-4)))
                .map(l => [parseInt(l.sizes?.[0]) || (/apple/i.test(l.rel) ? 180 : 32), l.href])
                .sort((a, b) => b[0] - a[0]).slice(0, 4).map(a => a[1])
            """, contentWorld: .defaultClient) as? [String]
        let tries = (found ?? []).compactMap { URL(string: $0) } + ["/apple-touch-icon.png", "/favicon.ico"].compactMap { URL(string: $0, relativeTo: page) }
        await fetch(tries, for: host)
    }

    /// Pinned tabs and Favorites with no icon yet. (Not an address on your own network: asking there would have the system ask
    /// you about it, before you'd opened anything.)
    func look(for pins: [EclipseKit.Tab]) async {
        for pin in pins {
            let host = siteHost(pin.url)
            guard let page = URL(string: pin.url), page.scheme == "https", host.contains("."), !host.hasSuffix(".local"), !host.hasSuffix(".internal"),
                  !host.hasSuffix(".ts.net"), !host.allSatisfy({ $0.isNumber || $0 == "." || $0 == ":" }), !onDisk.contains(name(host)), wanted(host) else { continue }
            await fetch(["/apple-touch-icon.png", "/favicon.ico"].compactMap { URL(string: $0, relativeTo: page) }, for: host)
        }
    }

    /// Takes the icon out with the last of a site's history.
    func forget(_ host: String) {
        (pictures[host], age, changed) = (nil, age + 1, changed + 1)
        asked.remove(host)
        onDisk.remove(name(host))
        try? FileManager.default.removeItem(at: file(host))
    }

    func clear(since: Date) {
        for one in onDisk {
            let at = folder.appending(path: one)
            guard let when = (try? FileManager.default.attributesOfItem(atPath: at.path))?[.modificationDate] as? Date, when >= since else { continue }
            try? FileManager.default.removeItem(at: at)
            onDisk.remove(one)
        }
        (pictures, asked, age, changed) = ([:], [], age + 1, changed + 1)
    }

    private func wanted(_ host: String) -> Bool {
        guard !host.isEmpty, asked.insert(host).inserted else { return false }
        let when = (try? FileManager.default.attributesOfItem(atPath: file(host).path))?[.modificationDate] as? Date
        return when.map { $0.timeIntervalSinceNow < -7 * 86400 } ?? true
    }

    private func fetch(_ tries: [URL], for host: String) async {
        let age = age
        for url in tries {
            guard let data = await Self.load(url), let made = await Self.small(data) else { continue }
            guard age == self.age else { return }
            try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            try? made.write(to: file(host), options: .atomic)
            onDisk.insert(name(host))
            (pictures[host], changed) = (UIImage(data: made), changed + 1)
            return
        }
    }

    private static func load(_ url: URL) async -> Data? {
        if url.scheme == "data" { return try? Data(contentsOf: url) }
        guard ["http", "https"].contains(url.scheme ?? ""), let (data, answer) = try? await session.data(from: url),
              (answer as? HTTPURLResponse)?.statusCode == 200, data.count <= most else { return nil }
        return data
    }

    /// As a PNG no larger than it's shown (the largest, where there are several in one file).
    private nonisolated static func small(_ data: Data) async -> Data? {
        guard let source = CGImageSourceCreateWithData(data as CFData, nil) else { return nil }
        func wide(_ i: Int) -> Int { (CGImageSourceCopyPropertiesAtIndex(source, i, nil) as? [CFString: Any])?[kCGImagePropertyPixelWidth] as? Int ?? 0 }
        guard let best = (0..<min(CGImageSourceGetCount(source), 20)).max(by: { wide($0) < wide($1) }), (16...4096).contains(wide(best)),
              let image = CGImageSourceCreateThumbnailAtIndex(source, best, [kCGImageSourceCreateThumbnailFromImageAlways: true,
                                                                             kCGImageSourceThumbnailMaxPixelSize: side] as CFDictionary) else { return nil }
        return UIImage(cgImage: image).pngData()
    }

    private func name(_ host: String) -> String { host.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? host }
    private func file(_ host: String) -> URL { folder.appending(path: name(host)) }
}

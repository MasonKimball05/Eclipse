import XCTest
@testable import EclipseKit

final class BrowsingTests: XCTestCase {
    private let now = Date(timeIntervalSince1970: 1_800_000_000)

    /// What the Mac's command bar answers for each (made by tests/test_address_swift_fixture.py).
    func testAddressesAsTheMacHasThem() throws {
        let file = try XCTUnwrap(Bundle.module.url(forResource: "addresses", withExtension: "json", subdirectory: "Fixtures"))
        let cases = try XCTUnwrap(JSONValue(data: Data(contentsOf: file)).array)
        XCTAssertGreaterThan(cases.count, 40)
        for one in cases {
            let typed = try XCTUnwrap(one["typed"]?.string)
            XCTAssertEqual(Address.url(from: typed), one["url"]?.string, typed)
            XCTAssertEqual(Address.goTo(typed, engine: .duckduckgo), one["go"]?.string, typed)
        }
    }

    func testOnlyTheWebOpensByAddress() {
        for typed in ["javascript:alert(1)", "file:///etc/hosts", "data:text/html,hi", "about:blank", "chrome://version"] {
            XCTAssertNil(Address.url(from: typed), typed)
            XCTAssertTrue(Address.goTo(typed, engine: .google).hasPrefix("https://www.google.com/search?q="), typed)
        }
    }

    func testEachPageOnceNewestFirst() {
        var history = History()
        history.add(url: "https://a.example/", title: "", at: now)
        history.add(url: "https://a.example/", title: "A", at: now, again: true)
        history.add(url: "https://b.example/", title: "B", at: now.addingTimeInterval(5))
        history.add(url: "https://a.example/", title: "A", at: now.addingTimeInterval(9))
        history.add(url: "about:blank", title: "", at: now)
        XCTAssertEqual(history.visits.map(\.title), ["A", "B"])
        XCTAssertEqual(history.visits.map(\.count), [2, 1])
        history.clear(since: now.addingTimeInterval(7))
        XCTAssertEqual(history.visits.map(\.title), ["B"])
    }

    func testHistoryStaysItsSize() {
        var history = History()
        for i in 0..<(History.limit + 20) { history.add(url: "https://a.example/\(i)", title: "", at: now) }
        XCTAssertEqual(history.visits.count, History.limit)
        XCTAssertEqual(history.visits.first?.url, "https://a.example/\(History.limit + 19)")
    }

    func testTheSitesYouVisitMost() {
        var history = History()
        func visit(_ url: String, _ title: String, _ times: Int, daysAgo: Double = 0) {
            for _ in 0..<times { history.add(url: url, title: title, at: now.addingTimeInterval(-86400 * daysAgo)) }
        }
        visit("https://mail.post.example/inbox", "Inbox (3) - Post", 9)
        visit("https://www.garden.example/", "The Garden - Growing things since long ago", 2)
        visit("https://garden.example/roses", "Roses", 5)
        visit("https://old.example/", "Old", 9, daysAgo: 90)
        visit("https://news.example/a-story", "Something very long that happened somewhere today", 1)
        let sites = history.sites(most: 3, now: now)
        XCTAssertEqual(sites.map(\.host), ["garden.example", "mail.post.example", "news.example"])
        XCTAssertEqual(sites.map(\.name), ["The Garden", "Post", "News"])
        XCTAssertEqual(sites[0].url, "https://www.garden.example/")  // (its home page, though one within is visited more)
        XCTAssertEqual(history.sites(most: 1, without: ["garden.example"], now: now).map(\.host), ["mail.post.example"])
        XCTAssertEqual(History().sites(most: 8, now: now), [])
        XCTAssertEqual(siteName("BBC - Homepage", "bbc.co.uk", home: true), "BBC")
        XCTAssertEqual(siteName("Welcome", "docs.python.org", home: true), "Python")
        XCTAssertEqual(siteName("", "localhost", home: false), "Localhost")
    }

    func testSuggestions() {
        var history = History()
        for _ in 0..<5 { history.add(url: "https://github.com/", title: "GitHub", at: now) }
        history.add(url: "https://news.example/git-tips", title: "Ten tips", at: now)
        history.add(url: "https://www.library.example/", title: "Library", at: now)
        let tab = Suggestion(kind: .tab("t1"), url: "https://gitlab.example/", title: "GitLab")
        let pinned = Suggestion(kind: .pinned, url: "https://library.example", title: "My library")
        func find(_ typed: String) -> [String] {
            Suggest.find(typed, open: [tab], pinned: [pinned], history: history, now: now).map(\.title)
        }
        XCTAssertEqual(find("git"), ["GitLab", "GitHub", "Ten tips"])
        XCTAssertEqual(find("library"), ["My library"])  // (pinned and visited: once)
        XCTAssertEqual(find("TIPS git"), ["Ten tips"])
        XCTAssertEqual(find("  "), [])
        XCTAssertEqual(find("nothing"), [])
    }

    func testTidying() {
        let tabs = [(id: "old", used: now.addingTimeInterval(-13 * 3600)), (id: "on", used: now.addingTimeInterval(-99 * 3600)),
                    (id: "new", used: now.addingTimeInterval(-3600))]
        XCTAssertEqual(Tidy.due(tabs, keeping: "on", hours: 12, now: now), ["old"])
        XCTAssertEqual(Tidy.due(tabs, keeping: nil, hours: 0, now: now), [])
    }
}

// The browser without its screens, with real pages in Apple's web view.

import EclipseKit
import WebKit
import XCTest
@testable import Eclipse

@MainActor
final class BrowserTests: XCTestCase {
    private var folder: URL!
    private var window: UIWindow!
    private static let site = try! Site()
    private var site: String { Self.site.address }

    override func setUp() async throws {
        folder = .temporaryDirectory.appending(path: "EclipseTests-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        window = UIWindow(windowScene: try XCTUnwrap(UIApplication.shared.connectedScenes.first as? UIWindowScene))
        window.rootViewController = UIViewController()
        window.makeKeyAndVisible()
    }

    override func tearDown() async throws {
        window.isHidden = true
        window = nil
        try? FileManager.default.removeItem(at: folder)
    }

    /// Its page on screen: WebKit lets pages nobody sees sleep, even as they load.
    private func see(_ tab: WebTab) {
        let screen = window.rootViewController!.view!
        screen.subviews.forEach { $0.removeFromSuperview() }
        tab.page().frame = screen.bounds
        screen.addSubview(tab.page())
    }

    private func browser() -> Browser { Browser(folder: folder, downloadsTo: folder.appending(path: "Downloads"), store: .nonPersistent()) }

    private func wait(_ what: String, for seconds: Double = 30, _ until: () -> Bool) async {
        let end = Date.now.addingTimeInterval(seconds)
        while !until() {
            if Date.now > end { return XCTFail("Waited for: \(what)") }
            try? await Task.sleep(for: .milliseconds(50))
        }
    }

    private func kept(_ name: String) -> String { (try? String(contentsOf: folder.appending(path: name), encoding: .utf8)) ?? "" }

    func testAPageGoesIntoHistoryAndComesBackNextTime() async {
        let first = browser()
        let tab = first.open(site + "/")
        see(tab)
        await wait("its title") { tab.title == "Field notes" && !tab.isLoading }
        tab.load(site + "/two")  // (at once: a page you leave quickly is in History too)
        await wait("both in History") { first.history.visits.map(\.title) == ["Second page", "Field notes"] }
        XCTAssertEqual(first.history.visits.map(\.count), [1, 1])
        first.saveNow(states: true)

        let second = browser()
        XCTAssertEqual(second.today.map(\.title), ["Second page"])
        XCTAssertEqual(second.current?.id, tab.id)
        XCTAssertFalse(second.showingTabs)
        XCTAssertNil(second.current?.web)  // (nothing loads until it's on screen)
        see(second.current!)
        await wait("the page behind it, too") { second.current?.canGoBack == true && second.current?.isLoading == false }
        second.current?.back()
        await wait("back") { second.current?.title == "Field notes" }
    }

    func testAPrivateTabLeavesNothingBehind() async throws {
        let browser = browser()
        let tab = browser.open(site + "/two", privately: true)
        see(tab)
        await wait("its title") { tab.title == "Second page" }
        try await Task.sleep(for: .seconds(1.5))  // (longer than History waits for a page to settle)
        XCTAssertEqual(browser.history.visits, [])
        see(tab)
        browser.showTabs()
        await wait("the tabs") { browser.showingTabs }
        XCTAssertNotNil(tab.picture)  // (in memory)
        browser.saveNow(states: true)
        for name in try FileManager.default.subpathsOfDirectory(atPath: folder.path) {
            XCTAssertFalse(name.contains(tab.id), name)
            let data = (try? Data(contentsOf: folder.appending(path: name))) ?? Data()
            XCTAssertNil(data.range(of: Data("localhost".utf8)), name)
            XCTAssertNil(data.range(of: Data(tab.id.utf8)), name)
        }
        let cookies = browser.dataStore(privately: true)
        XCTAssertFalse(cookies.isPersistent)
        XCTAssertFalse(cookies === browser.dataStore(privately: false))
        browser.close(tab)
        XCTAssertEqual(browser.closed, [])
        XCTAssertFalse(browser.dataStore(privately: true) === cookies)  // (the next ones start afresh)
        XCTAssertEqual(self.browser().tabs.count, 0)
    }

    func testClosingGoesBackToWhatOpenedItAndCanBeUndone() {
        let browser = browser()
        let first = browser.open(site + "/"), second = browser.open(site + "/two", from: first)
        browser.close(second)
        XCTAssertTrue(browser.current === first)
        browser.close(first)
        XCTAssertNil(browser.current)
        XCTAssertTrue(browser.showingTabs)
        browser.reopen()
        XCTAssertEqual(browser.current?.url, site + "/")
        XCTAssertEqual(browser.closed.map(\.url), [site + "/two"])
    }

    func testPagesLongUnusedAreLetGoAndComeBackWhereTheyWere() async {
        let browser = browser()
        let first = browser.open(site + "/")
        see(first)
        await wait("its title") { first.title == "Field notes" }
        first.load(site + "/two")
        await wait("the next") { first.title == "Second page" && !first.isLoading }
        for _ in 0..<Browser.liveLimit { browser.open(site + "/foot") }
        await wait("the first let go") { first.web == nil }
        XCTAssertEqual(browser.tabs.filter { $0.web != nil }.count, Browser.liveLimit)
        XCTAssertEqual(first.title, "Second page")
        browser.show(first)
        see(first)
        await wait("its way back") { first.canGoBack }
    }

    func testTodayTidiesItself() {
        let browser = browser()
        let old = browser.open(site + "/"), on = browser.open(site + "/two")
        (old.used, on.used) = (.now.addingTimeInterval(-20 * 3600), .now.addingTimeInterval(-20 * 3600))
        browser.choices.tidyHours = 0
        browser.tidy()
        XCTAssertEqual(browser.tabs.count, 2)
        browser.choices.tidyHours = 12
        browser.tidy()
        XCTAssertEqual(browser.tabs.map(\.id), [on.id])
    }

    func testClearing() async {
        let browser = browser()
        let tab = browser.open(site + "/")
        see(tab)
        await wait("History") { browser.history.visits.count == 1 }
        browser.saveNow(states: true)
        await browser.clear(since: .distantPast)
        XCTAssertEqual(browser.history.visits, [])
        XCTAssertFalse(kept("history.json").contains("localhost"))
        XCTAssertTrue((try? FileManager.default.contentsOfDirectory(atPath: folder.appending(path: "Pages").path))?.isEmpty ?? true)
        XCTAssertTrue(browser.current === tab)
    }

    func testAPageThatIsntThere() async {
        let browser = browser()
        let tab = browser.open("http://nowhere.invalid/")
        see(tab)
        await wait("the reason") { tab.problem != nil }
        XCTAssertEqual(tab.url, "http://nowhere.invalid/")
        XCTAssertEqual(browser.history.visits, [])
        tab.load(site + "/")
        await wait("a page that is") { tab.title == "Field notes" }
        XCTAssertNil(tab.problem)
    }

    func testBackFromAPageThatIsntThere() async {
        let browser = browser()
        let tab = browser.open(site + "/two")
        see(tab)
        await wait("a page") { tab.title == "Second page" && !tab.isLoading }
        tab.load(site + "/")
        await wait("the next") { tab.title == "Field notes" && !tab.isLoading }
        tab.load("http://nowhere.invalid/")
        await wait("the reason") { tab.problem != nil }
        XCTAssertEqual(tab.url, "http://nowhere.invalid/")
        tab.reload()  // (Try Again tries that one, not the page before it)
        XCTAssertNil(tab.problem)
        await wait("the reason, again") { tab.problem != nil }
        XCTAssertEqual(tab.url, "http://nowhere.invalid/")
        tab.back()
        XCTAssertNil(tab.problem)
        XCTAssertEqual(tab.url, site + "/")
        XCTAssertEqual(tab.title, "Field notes")
        tab.back()
        await wait("the page before") { tab.title == "Second page" }
    }

    func testTextSizeIsKeptForItsSite() async {
        let browser = browser()
        let tab = browser.open(site + "/")
        see(tab)
        await wait("its title") { tab.title == "Field notes" }
        tab.zoom(to: 1.3)
        let other = browser.open(site + "/two")
        await wait("the same size") { other.web?.pageZoom == 1.3 }
        other.zoom(to: 1)
        XCTAssertEqual(browser.choices.zoom, [:])
    }

    func testFileNames() throws {
        XCTAssertEqual(Downloads.free("a/b.txt", in: folder).lastPathComponent, "a-b.txt")
        XCTAssertEqual(Downloads.free("..hidden", in: folder).lastPathComponent, "hidden")
        XCTAssertEqual(Downloads.free(" ", in: folder).lastPathComponent, "Download")
        try Data().write(to: folder.appending(path: "Notes.pdf"))
        XCTAssertEqual(Downloads.free("Notes.pdf", in: folder).lastPathComponent, "Notes 2.pdf")
    }

    func testAPageAsksAndIsAnswered() async throws {
        let screen = window.rootViewController!
        let browser = browser()
        let tab = browser.open(site + "/two", behind: true)
        let web = tab.page()
        see(tab)
        tab.load(site + "/ask")
        func answer(_ asked: String) async throws {
            await wait(asked) { (screen.presentedViewController as? UIAlertController)?.message == asked }
            let box = try XCTUnwrap(screen.presentedViewController as? UIAlertController)
            XCTAssertEqual(box.title, "localhost")
            XCTAssertEqual(box.actions.map(\.title), ["Cancel", "OK"])
            let press = try XCTUnwrap(box.actions[1].value(forKey: "handler") as AnyObject?)
            await withCheckedContinuation { done in box.dismiss(animated: false) { done.resume() } }
            unsafeBitCast(press, to: (@convention(block) (UIAlertAction) -> Void).self)(box.actions[1])
        }
        try await answer("Keep going?")
        try await answer("Your name?")
        var said = ""
        for _ in 0..<50 where said != "true Ada" {
            try await Task.sleep(for: .milliseconds(100))
            said = (try? await web.evaluateJavaScript("a.textContent")) as? String ?? ""
        }
        XCTAssertEqual(said, "true Ada")
    }

    func testACardHasItsPagesPicture() async throws {
        let browser = browser()
        let tab = browser.open(site + "/")
        see(tab)
        await wait("the page") { tab.title == "Field notes" && !tab.isLoading }
        browser.showTabs()
        await wait("its picture, then the tabs") { browser.showingTabs }
        XCTAssertNotNil(tab.picture)
        browser.saveNow(states: false)
        XCTAssertNotNil(self.browser().tabs.first?.picture)
        browser.close(tab)
        XCTAssertTrue(try FileManager.default.contentsOfDirectory(atPath: folder.appending(path: "Pages").path).isEmpty)
    }

    func testChoicesAreKeptAndAnOldFileCostsNothing() throws {
        let first = browser()
        let tab = first.open(site + "/two")
        first.choices.look = .dark
        first.choices.textSize = 1.2
        XCTAssertEqual(tab.web?.pageZoom, 1.2)
        tab.zoom(to: 1.2)
        XCTAssertEqual(first.choices.zoom, [:])
        first.choices.desktop = true
        XCTAssertFalse(tab.desktop)
        XCTAssertTrue(first.open(site + "/").desktop)
        first.saveNow(states: false)
        XCTAssertEqual(browser().choices, first.choices)
        XCTAssertFalse(browser().showingTabs)

        // From a version with fewer choices, and one this version doesn't know
        let file = folder.appending(path: "tabs.json")
        var kept = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [String: Any])
        kept["choices"] = ["tidyHours": 24, "engine": "someday", "opensTo": "tabs"]
        try JSONSerialization.data(withJSONObject: kept).write(to: file)
        let old = browser()
        XCTAssertEqual(old.tabs.count, 2)
        XCTAssertEqual(old.choices.tidyHours, 24)
        XCTAssertEqual(old.choices.engine, .google)
        XCTAssertTrue(old.showingTabs)
        XCTAssertNil(old.sheet)
        old.choices.opensTo = .newTab
        old.saveNow(states: false)
        XCTAssertEqual(browser().sheet, .search)
    }

    func testClearingTheLastHour() async {
        let browser = browser()
        let old = browser.open(site + "/two"), on = browser.open(site + "/")
        see(on)
        await wait("History") { !browser.history.visits.isEmpty }
        old.used = .now.addingTimeInterval(-7200)
        old.picture = UIImage()
        await browser.clear(since: .now.addingTimeInterval(-3600))
        XCTAssertEqual(browser.history.visits, [])
        XCTAssertNotNil(old.picture)
        XCTAssertEqual(browser.tabs.count, 2)
    }

    // MARK: Spaces

    private func synced(_ spaces: [String] = ["home", "work"]) -> Synced {
        var items: [String: JSONValue] = ["order": .array(spaces.map { .string($0) }),
                                          "favorites": .array([.object(["id": .string("fav"), "url": .string(site + "/foot"), "title": .string("Foot")])])]
        for id in spaces {
            items["space:\(id)"] = .object(["name": .string(id), "color": .string("#14b8a6"), "pinned": .array([
                .object(["id": .string("pin-\(id)"), "url": .string(site + "/two"), "title": .string("Pinned")])])])
        }
        return Synced(items: items)
    }

    func testEachSpaceHasItsOwnTabs() {
        let one = browser()
        let before = one.open(site + "/")  // (from before there were any Spaces)
        XCTAssertNil(before.space)
        one.know(synced())
        XCTAssertEqual(one.here?.id, "home")
        one.space = "work"
        let work = one.open(site + "/two")
        let (home, its) = (one.shown[0], one.shown[1])
        XCTAssertTrue(one.today(in: home) == [before])
        XCTAssertTrue(one.today(in: its) == [work])
        // A link's new tab is in its page's Space; a private one in none
        one.space = "home"
        XCTAssertEqual(one.open(site + "/foot", behind: true, from: work).space, "work")
        XCTAssertNil(one.open(site + "/foot", privately: true).space)
        // Going to a tab goes to its Space
        one.show(work)
        XCTAssertEqual(one.here?.id, "work")
        one.move(work, to: "home")
        XCTAssertEqual(one.today(in: home).count, 2)
    }

    func testNoTabIsLostWhenSpacesComeAndGo() {
        let one = browser()
        one.know(synced())
        one.space = "work"
        let tab = one.open(site + "/two")
        one.open(one.spaces[1].pinned[0].tabs[0], in: "work")
        // iCloud is still bringing them, or the folder's gone: every tab is in Today, and none forgets where it was
        one.know(Synced(items: [:]))
        XCTAssertEqual(one.today.count, 2)
        XCTAssertEqual(one.today(in: one.here!).count, 2)
        one.know(nil)
        one.saveNow(states: false)
        let again = browser()
        XCTAssertEqual(again.today.map(\.space), ["work", "work"])
        // Its Space deleted on a computer: in the first one, its pinned tab's too
        again.know(synced(["home"]))
        XCTAssertEqual(again.today(in: again.shown[0]).count, 2)
        again.know(synced())
        XCTAssertEqual(again.today(in: again.shown[0]).count, 0)
        XCTAssertEqual(again.today(in: again.shown[1]).map(\.id), [tab.id])
        XCTAssertEqual(again.here?.id, "work")
        // Hidden here: the same, and the last one can't be
        for id in ["work", "home"] {
            again.choices.spaces[id, default: .init()].hidden = true
            XCTAssertEqual(again.shown.map(\.id), ["home"])
            XCTAssertEqual(again.today(in: again.shown[0]).count, 2)
        }
    }

    func testASpacesTabsAreKeptAsItSaysEvenWhenItIsntThere() {
        let one = browser()
        one.know(synced())
        one.choices.spaces["work", default: .init()].tidyHours = 0
        one.space = "work"
        let tab = one.open(site + "/two")
        one.space = "home"
        one.open(site + "/")
        tab.used = .distantPast
        one.know(Synced(items: [:]))  // (iCloud is still bringing them)
        one.tidy()
        XCTAssertTrue(one.tabs.contains { $0 === tab })
        one.know(synced())
        one.choices.spaces["work"]?.hidden = true
        one.tidy()
        XCTAssertTrue(one.tabs.contains { $0 === tab })
        one.choices.spaces["work"]?.tidyHours = 12
        one.tidy()
        XCTAssertFalse(one.tabs.contains { $0 === tab })
    }

    func testASitesIcon() async throws {
        let one = browser()
        let hidden = one.open(site + "/icon", privately: true)
        see(hidden)
        await wait("the private page") { hidden.title == "With an icon" && !hidden.isLoading }
        try await Task.sleep(for: .seconds(1))
        XCTAssertNil(one.icons.icon(site))  // (never looked for, from a private tab)
        let tab = one.open(site + "/icon")
        see(tab)
        await wait("its icon") { one.icons.icon(self.site) != nil }
        XCTAssertEqual(one.icons.icon(site)?.size.width, CGFloat(SiteIcons.side))  // (the larger one, no larger than it has to be)
        XCTAssertNotNil(browser().icons.icon(site + "/two"))  // (kept, for the whole site)
        await one.clear(since: .distantPast)
        XCTAssertNil(one.icons.icon(site))
        XCTAssertNil(browser().icons.icon(site))
    }

    func testTheHomePagesSites() {
        let one = browser(), seen = WebTab(browser: one, url: "", isPrivate: false)
        for _ in 0..<3 { one.visited(seen, url: "https://garden.example/", title: "Garden", again: false) }
        one.visited(seen, url: "https://news.example/", title: "News", again: false)
        let here = one.here!
        XCTAssertEqual(here.id, Browser.own.id)
        XCTAssertEqual(one.visited(in: here, most: 8).map(\.name), ["Garden", "News"])
        one.choices.hiddenSites = ["garden.example"]
        XCTAssertEqual(one.visited(in: here, most: 8).map(\.name), ["News"])
        one.choices.suggestsHistory = false
        XCTAssertEqual(one.visited(in: here, most: 8), [])
    }

    func testWhatYouClosedIsThereNextTime() async {
        let first = browser()
        let (a, b) = (first.open(site + "/two"), first.open(site + "/foot"))
        let hidden = first.open(site + "/icon", privately: true)
        for tab in [a, b, hidden] { first.close(tab) }
        first.saveNow(states: false)
        let second = browser(), here = second.here!
        XCTAssertEqual(second.closed(in: here).map(\.url), [site + "/foot", site + "/two"])
        second.reopen(second.closed[1])  // (the one you tapped, not the last)
        XCTAssertEqual(second.current?.url, site + "/two")
        XCTAssertEqual(second.closed.map(\.url), [site + "/foot"])
        await second.clear(since: .distantPast)
        XCTAssertEqual(second.closed, [])
    }

    /// With no Spaces there's Eclipse's own, which is never written down: the Space you were in is still that when they're back.
    func testEclipsesOwnSpaceIsOnlyAStandIn() {
        let one = browser()
        one.know(synced())
        one.space = "work"
        let pinned = one.open(site + "/foot", in: "work", pin: "gone")
        one.know(Synced(items: [:]))
        XCTAssertEqual(one.here?.id, Browser.own.id)
        let tab = one.open(site + "/two")
        XCTAssertEqual(tab.space, "work")
        XCTAssertEqual(one.today(in: one.here!).count, 2)  // (all of them, a pinned tab's too)
        _ = pinned
        one.know(synced())
        XCTAssertEqual(one.here?.id, "work")
    }

    func testAFileFromBeforeSpaces() throws {
        let kept = #"{"tabs":[{"id":"a","url":"\#(site)/two","title":"Second page","used":700000000}],"current":"a","choices":{"engine":"kagi","tidyHours":24,"zoom":{},"textSize":1,"desktop":true,"suggestsHistory":true,"opensTo":"lastPage","look":"dark"}}"#
        try Data(kept.utf8).write(to: folder.appending(path: "tabs.json"))
        let one = browser()
        XCTAssertEqual(one.today.map(\.title), ["Second page"])
        XCTAssertEqual(one.current?.id, "a")
        XCTAssertEqual(one.choices.engine, .kagi)
        XCTAssertTrue(one.current!.desktop)
        one.know(synced())
        XCTAssertEqual(one.today(in: one.shown[0]).map(\.id), ["a"])
    }

    func testAPinnedTabIsOneTabThatStays() {
        let one = browser()
        one.know(synced())
        let pin = one.spaces[0].pinned[0].tabs[0], favorite = one.favorites[0]
        one.open(pin, in: "home")
        let tab = one.open(of: pin)
        XCTAssertNotNil(tab)
        XCTAssertEqual(one.today(in: one.shown[0]).count, 0)
        one.open(pin, in: "home")
        XCTAssertEqual(one.tabs.count, 1)
        tab?.used = .distantPast
        // A Favorite comes along to the Space you open it from
        one.open(favorite, in: "home")
        one.open(favorite, in: "work")
        XCTAssertEqual(one.tabs.count, 2)
        XCTAssertEqual(one.here?.id, "work")
        one.tidy()
        XCTAssertEqual(one.tabs.count, 2)
        one.close(tab!)
        one.reopen()
        XCTAssertNotNil(one.open(of: pin))
        // Unpinned on a computer: an ordinary tab, tidied like one
        one.open(of: pin)?.used = .distantPast
        one.show(one.open(of: favorite)!)
        one.open(of: pin)?.used = .distantPast
        one.know(synced(["work"]))
        XCTAssertEqual(one.today(in: one.shown[0]).count, 1)
        one.tidy()
        XCTAssertEqual(one.tabs.count, 1)
    }

    func testASpacesOwnChoices() {
        let one = browser()
        one.know(synced())
        one.choices.spaces["work", default: .init()].engine = .kagi
        one.choices.spaces["work", default: .init()].tidyHours = 0
        one.choices.spaces["work", default: .init()].desktop = true
        one.choices.spaces["work", default: .init()].look = Look(colors: ["#000000"], mode: .dark)
        one.space = "work"
        one.newTab(privately: false)
        XCTAssertEqual(one.engine, .kagi)
        let work = one.open(site + "/two")
        XCTAssertTrue(work.desktop)
        work.used = .distantPast
        one.newTab(privately: true)
        XCTAssertEqual(one.engine, .google)
        one.space = "home"
        one.newTab(privately: false)
        XCTAssertEqual(one.engine, .google)
        let home = one.open(site + "/")
        XCTAssertFalse(home.desktop)
        one.open(site + "/foot")
        (work.used, home.used) = (.distantPast, .distantPast)
        one.tidy()
        XCTAssertTrue(one.tabs.contains { $0 === work })
        XCTAssertFalse(one.tabs.contains { $0 === home })
        XCTAssertTrue(one.theme(of: one.spaces[1]).dark)
        XCTAssertEqual(one.look(of: one.spaces[0]).colors, ["#14b8a6"])
        one.saveNow(states: false)
        XCTAssertEqual(browser().choices.spaces, one.choices.spaces)
    }

    func testForgettingASite() async {
        let one = browser()
        let tab = one.open(site + "/")
        see(tab)
        await wait("the page") { tab.title == "Field notes" }
        _ = try? await tab.web?.evaluateJavaScript("document.cookie = 'bee=1; max-age=9999'; localStorage.setItem('a', 'b'); 1")
        var sites: [WKWebsiteDataRecord] = []
        for _ in 0..<40 where sites.isEmpty {
            sites = await one.websiteData()
            try? await Task.sleep(for: .milliseconds(100))
        }
        XCTAssertFalse(sites.isEmpty)
        tab.discard()
        await one.forget(sites)
        var left = await one.websiteData()
        for _ in 0..<40 where !left.isEmpty {
            try? await Task.sleep(for: .milliseconds(100))
            left = await one.websiteData()
        }
        XCTAssertEqual(left.map { "\($0.displayName): \($0.dataTypes)" }, [])
    }
}

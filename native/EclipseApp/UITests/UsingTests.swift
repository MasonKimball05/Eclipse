// The app used as you'd use it: taps and typing on its own screens, with a made-up site.

import XCTest

@MainActor
final class UsingTests: XCTestCase {
    private static let site = try! Site()
    private var app: XCUIApplication!

    override func setUp() async throws {
        continueAfterFailure = false
        app = XCUIApplication()
        app.launchEnvironment["ECLIPSE_TEST"] = UUID().uuidString  // (a browser of its own, with nothing in it)
    }

    private func shot(_ name: String) {
        let made = XCTAttachment(screenshot: XCUIScreen.main.screenshot())  // (the app's own is cut off on its side)
        made.name = name
        made.lifetime = .keepAlways
        add(made)
    }

    private func see(_ one: XCUIElement, _ seconds: Double = 40, line: UInt = #line) {
        XCTAssertTrue(one.waitForExistence(timeout: seconds), "\(one)", line: line)
    }

    private func go(_ path: String) {
        let typed = app.textFields["typed"]
        see(typed)
        typed.typeText(Self.site.address.replacingOccurrences(of: "http://", with: "") + path + "\n")
    }

    private func begin(_ path: String = "/") {
        app.launch()
        app.buttons["New Tab"].tap()
        go(path)
    }

    private func editAddress() {
        app.buttons["More"].tap()
        see(app.buttons["address"])
        app.buttons["address"].tap()
    }

    private func back() {
        app.buttons["More"].tap()
        app.buttons["Back"].tap()
        putAway()
    }

    /// The sheet, by swiping it down.
    private func putAway() {
        let top = app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.12))
        top.tap()  // (the page over it)
        XCTAssertTrue(app.buttons["Reload"].waitForNonExistence(timeout: 5))
    }

    private var web: XCUIElement { app.webViews.firstMatch }

    func testGoingAbout() {
        begin()
        see(web.links["Second page"])
        shot("page")
        // What a site fixes to its foot can be reached above the toolbar
        web.links["Foot link"].tap()
        see(web.staticTexts["Foot"])
        back()
        see(web.links["Second page"])
        // A new window is a new tab, and closing it comes back
        web.links["New window"].tap()
        see(web.staticTexts["Two"])
        app.buttons["Tabs"].tap()
        see(app.buttons["Field notes"])
        XCTAssertTrue(app.buttons["Second page"].exists)
        shot("tabs")
        app.buttons["Close Second page"].tap()
        XCTAssertTrue(app.buttons["Second page"].waitForNonExistence(timeout: 5))
        // What you type finds the tab that's open
        app.buttons["New Tab"].tap()
        see(app.textFields["typed"])
        see(app.staticTexts["Open tab · localhost"])  // (the tabs used last, before you type)
        app.textFields["typed"].typeText("field")
        see(app.buttons["go"])
        see(app.staticTexts["Open tab · localhost"])
        shot("search")
        app.staticTexts["Open tab · localhost"].tap()
        see(web.links["Second page"])
        // A new tab, from the page
        app.buttons["New Tab"].tap()
        see(app.textFields["typed"])
        shot("newtab")
        go("/foot")
        see(web.staticTexts["Foot"])
        app.buttons["Tabs"].tap()
        see(app.buttons["Field notes"].firstMatch)  // (the page it was typed over is still a tab)
        app.buttons["Foot page"].firstMatch.tap()
        see(web.staticTexts["Foot"])
        see(app.buttons["Tabs"])
        // The address, ready to be typed over
        XCTAssertEqual(app.buttons["site"].value as? String, "localhost")
        app.buttons["site"].tap()
        go("/two")
        see(web.staticTexts["Two"])
        // And it's all there the next time
        sleep(2)
        app.terminate()
        app.launch()
        see(web.staticTexts["Two"])
    }

    func testWhatPagesAsk() {
        begin("/two")
        see(web.staticTexts["Two"])  // (its yes or no boxes are in BrowserTests: a page waiting on one stops the screen being read)
        editAddress()
        go("/secret")
        let name = app.alerts.textFields["Name"]
        see(name)
        name.tap()
        name.typeText("ada")
        app.alerts.secureTextFields["Password"].tap()
        app.alerts.secureTextFields["Password"].typeText("bees")
        app.alerts.buttons["Sign In"].tap()
        let save = XCUIApplication(bundleIdentifier: "com.apple.springboard").buttons["Not Now"]  // (iOS offers to keep the password)
        for one in [app.buttons["Not Now"], save] where one.waitForExistence(timeout: 4) { one.tap(); break }
        see(web.staticTexts["Welcome in"])
        for _ in 0..<2 where !app.textFields["typed"].exists {  // (the first tap can go to iOS's own question on its way out)
            app.buttons["More"].tap()
            if app.buttons["address"].waitForExistence(timeout: 5) { app.buttons["address"].tap() }
            _ = app.textFields["typed"].waitForExistence(timeout: 5)
        }
        go("/")
        see(web.links["Call"])
        web.links["Call"].tap()
        see(app.alerts["Leave Eclipse?"])
        app.alerts.buttons["Cancel"].tap()
        web.links["Broken"].tap()
        see(app.buttons["Try Again"])
        shot("broken")
        back()
        see(web.links["Call"])
    }

    func testDownloading() {
        begin()
        see(web.links["Get the file"])
        web.links["Get the file"].tap()
        see(app.alerts.buttons["Download"])
        app.alerts.buttons["Download"].tap()
        let file = app.staticTexts["Bee notes.txt"]
        see(file)
        shot("downloads")
        file.tap()
        see(app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS 'Bees dance' OR value CONTAINS 'Bees dance'")).firstMatch)
        shot("file")
    }

    func testFindingAndPrivate() {
        begin()
        see(web.links["Second page"])
        app.buttons["More"].tap()
        see(app.buttons["Find on Page"])
        shot("menu")
        app.buttons["Find on Page"].tap()
        let find = app.searchFields.firstMatch
        see(find)
        find.typeText("honeybees")
        see(app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH '1' OR value BEGINSWITH '1'")).firstMatch)
        sleep(2)
        shot("find")
        XCTAssertFalse(app.buttons["site"].exists)  // (it would be behind the find bar)
        find.typeText("\n")
        app.buttons.matching(NSPredicate(format: "label IN {'Done', 'done', 'Close'}")).firstMatch.tap()
        see(app.buttons["site"], 5)
        app.buttons["More"].tap()
        app.steppers.firstMatch.buttons["Increment"].tap()
        sleep(1)
        shot("larger")
        app.steppers.firstMatch.buttons["Increment"].tap()
        XCTAssertTrue("\(app.steppers.firstMatch.label) \(app.steppers.firstMatch.value ?? "")".contains("120") || app.staticTexts["120%"].exists, app.steppers.firstMatch.debugDescription)
        app.buttons["Private Tab"].tap()
        go("/two")
        see(web.staticTexts["Two"])
        XCTAssertEqual(app.buttons["New Tab"].label, "New Private Tab")
        shot("private")
        app.buttons["More"].tap()
        app.buttons["History"].tap()
        see(app.staticTexts["Field notes"])
        XCTAssertFalse(app.staticTexts["Second page"].exists)
        shot("history")
        app.buttons["Close"].firstMatch.exists ? app.buttons["Close"].firstMatch.tap() : app.buttons["Done"].firstMatch.tap()
        app.buttons["More"].tap()
        app.buttons["Settings"].tap()
        see(app.staticTexts["Search With"])
        shot("settings")
        app.swipeUp()
        see(app.buttons["Website Data"])
        sleep(1)
        shot("settings-2")
        app.buttons["Website Data"].tap()
        see(app.navigationBars["Website Data"])
        sleep(1)
        shot("sites")
        app.navigationBars["Website Data"].buttons.firstMatch.tap()
        app.swipeDown()
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Spaces'")).firstMatch.tap()
        see(app.buttons["Choose the Eclipse Sync Folder…"])
        app.navigationBars["Spaces"].buttons.firstMatch.tap()
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Appearance'")).firstMatch.tap()
        app.buttons["Dark"].tap()
        sleep(1)
        shot("settings-dark")
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Open Eclipse To'")).firstMatch.tap()
        app.buttons["A New Tab"].tap()
        sleep(3)
        app.terminate()
        app.launch()
        see(app.textFields["typed"])
    }

    /// The home page with no Spaces synced: a new phone's, and one that's been used.
    func testHome() {
        let device = XCUIDevice.shared
        defer { device.appearance = .light }
        app.launch()
        see(app.buttons["Spaces"])
        shot("home-new")
        app.buttons["Not Now"].tap()
        XCTAssertTrue(app.buttons["Spaces"].waitForNonExistence(timeout: 5))
        app.buttons["Private"].tap()
        see(app.staticTexts["No Private Tabs"])
        sleep(1)
        shot("home-private")
        app.terminate()
        let sites = [("garden", "The Garden"), ("weather", "Weather"), ("library", "City Library"), ("recipes", "Recipes"), ("maps", "Maps"), ("radio", "Radio")]
        let visits = sites.enumerated().map { #"{"url": "https://\#($1.0).example/", "title": "\#($1.1)", "count": \#(20 - $0), "last": \#(Date.now.timeIntervalSinceReferenceDate)}"# }
        app.launchEnvironment["ECLIPSE_TEST"] = UUID().uuidString
        app.launchEnvironment["ECLIPSE_TEST_HISTORY"] = #"{"visits": [\#(visits.joined(separator: ","))]}"#
        app.launch()
        see(app.buttons["City Library"])
        app.buttons["New Tab"].tap()
        go("/icon")
        see(web.staticTexts["Icon"])
        app.buttons["New Tab"].tap()
        go("/")
        see(web.links["Second page"])
        app.buttons["New Tab"].tap()
        go("/two")
        see(web.staticTexts["Two"])
        app.buttons["Tabs"].tap()
        see(app.buttons["Close Second page"])
        app.buttons["Close Second page"].tap()
        sleep(1)
        shot("home-used")
        device.appearance = .dark
        sleep(1)
        shot("home-dark")
        app.buttons["City Library"].press(forDuration: 1)
        app.buttons["Don't Show Here"].tap()
        XCTAssertTrue(app.buttons["City Library"].waitForNonExistence(timeout: 5))
        app.swipeUp()
        see(app.buttons["Reopen Second page"])
        sleep(1)
        shot("home-below")
        app.buttons["Reopen Second page"].tap()
        see(web.staticTexts["Two"])
    }

    /// The system's folder picker opens, from the home page's card and from Settings, and Eclipse is there when it's put away.
    func testChoosingTheSyncFolder() {
        app.launch()
        app.buttons["Spaces"].tap()
        see(app.buttons["Choose the Eclipse Sync Folder"])
        app.buttons["Choose the Eclipse Sync Folder"].tap()
        see(app.buttons["Browse"])
        shot("folder-picker")
        app.terminate()
        app.launch()
        app.buttons["More"].tap()
        app.buttons["Settings"].tap()
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Spaces'")).firstMatch.tap()
        see(app.buttons["Choose the Eclipse Sync Folder…"])
        app.buttons["Choose the Eclipse Sync Folder…"].tap()
        see(app.buttons["Browse"])
        shot("folder-picker-settings")
        XCTAssertEqual(app.state, .runningForeground)
    }

    /// A made-up computer's Spaces: with colors that are hard to read over, and a name on Studio's for each.
    private func sync() throws {
        let folder = FileManager.default.temporaryDirectory.appending(path: "Sync-\(UUID().uuidString)"), site = Self.site.address
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        addTeardownBlock { try? FileManager.default.removeItem(at: folder) }
        func space(_ name: String, _ color: String, _ icon: String, _ theme: String, _ pinned: String = "") -> String {
            #""space:\#(name)": {"modified": 1, "data": {"name": "\#(name)", "color": "\#(color)", "icon": "\#(icon)", "theme": {\#(theme)}, "pinned": [\#(pinned)]}}"#
        }
        func tab(_ id: String, _ path: String, _ title: String) -> String { #"{"type": "tab", "id": "\#(id)", "url": "\#(site)\#(path)", "title": "\#(title)"}"# }
        let spaces = [
            space("Home", "#14b8a6", "🏡", ##""colors": ["#14b8a6", "#3b82f6"], "intensity": 0.6"##,
                  [tab("t1", "/two", "Pinned page"), #"{"type": "folder", "id": "f1", "name": "Garden", "children": [\#(tab("t2", "/foot", "Compost"))]}"#,
                   #"{"type": "folder", "id": "f2", "name": "News", "children": [], "live": {"kind": "feed", "url": "\#(site)/feed"}}"#].joined(separator: ",")),
            space("Night", "#8b7cf6", "", #""mode": "dark", "intensity": 0.7, "texture": "stars", "texture_amount": 0.7"#, tab("t3", "/foot", "Night page")),
            space("Yellow", "#eab308", "", #""intensity": 1, "texture": "paper", "texture_amount": 0.8"#, tab("t4", "/foot", "Yellow page")),
            space("Black", "#000000", "", #""intensity": 1"#, tab("t5", "/foot", "Black page")),
            space("White", "#ffffff", "", #""intensity": 1, "mode": "dark", "texture": "linen""#, tab("t6", "/foot", "White page")),
        ]
        let favorites = [("a", "Mail"), ("b", "Calendar"), ("c", "Notes")].map { tab($0.0, "/foot?" + $0.0, $0.1) }.joined(separator: ",")
        let file = """
            {"format": "eclipse-sync", "version": 1, "device": "mac", "name": "Studio", "written": 1800000000, "deleted": {}, "items": {
            "order": {"modified": 1, "data": ["Home", "Night", "Yellow", "Black", "White"]},
            "favorites": {"modified": 1, "data": [\(favorites)]},
            \(spaces.joined(separator: ",\n"))}}
            """
        try Data(file.utf8).write(to: folder.appending(path: "mac.json"))
        app.launchEnvironment["ECLIPSE_SYNC_DIR"] = folder.path
    }

    func testSpaces() throws {
        try sync()
        app.launch()
        see(app.buttons["Pinned page"])
        app.buttons["Garden"].tap()
        see(app.buttons["Compost"])
        // A pinned tab opens, and is where you left it
        app.buttons["Pinned page"].tap()
        see(web.staticTexts["Two"])
        shot("space-page")
        app.buttons["site"].tap()
        go("/foot")
        see(web.staticTexts["Foot"])
        app.buttons["New Tab"].tap()
        go("/")
        see(web.links["Second page"])
        app.buttons["Tabs"].tap()
        see(app.buttons["Field notes"])
        sleep(1)
        shot("space-home")
        app.buttons["Pinned page"].tap()
        see(web.staticTexts["Foot"])
        app.buttons["Tabs"].tap()
        see(app.buttons["Close Pinned page"])
        app.buttons["Close Pinned page"].tap()
        XCTAssertTrue(app.buttons["Close Pinned page"].waitForNonExistence(timeout: 5))
        XCTAssertTrue(app.buttons["Pinned page"].exists)
        // Each Space has its own, by swiping and by its button
        app.swipeLeft()
        see(app.buttons["Night page"])
        XCTAssertTrue(app.navigationBars["Night"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.buttons["Field notes"].isHittable)
        sleep(1)
        shot("space-night")
        for (name, page) in [("Yellow", "Yellow page"), ("Black", "Black page"), ("White", "White page")] {
            app.buttons[name].tap()
            see(app.buttons[page])
            XCTAssertTrue(app.navigationBars[name].waitForExistence(timeout: 5))
            sleep(1)
            shot("space-\(name.lowercased())")
        }
        app.buttons["Private"].tap()
        see(app.staticTexts["No Private Tabs"])
        XCTAssertEqual(app.buttons["New Tab"].label, "New Private Tab")
        // It opens in the Space you were in, with what was open there
        app.buttons["Home"].tap()
        see(app.navigationBars["🏡 Home"])
        sleep(2)
        app.terminate()
        app.launch()
        see(app.navigationBars["🏡 Home"])
        see(app.buttons["Field notes"])
        XCTAssertTrue(app.buttons["Compost"].exists)  // (the folder's still open)
    }

    func testASpacesThemeAndSettings() throws {
        try sync()
        app.launch()
        see(app.buttons["Theme and Settings"])
        app.buttons["Night"].tap()
        XCTAssertTrue(app.navigationBars["Night"].waitForExistence(timeout: 5))
        app.buttons["Theme and Settings"].tap()
        see(app.buttons["Rose"])
        sleep(1)
        shot("theme")
        // Going to another Space puts its sheet away
        let high = app.coordinate(withNormalizedOffset: CGVector(dx: 0.9, dy: 0.3))
        high.press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.1, dy: 0.3)))
        XCTAssertTrue(app.navigationBars["Yellow"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["Rose"].waitForNonExistence(timeout: 5))
        app.buttons["Night"].tap()
        XCTAssertTrue(app.navigationBars["Night"].waitForExistence(timeout: 5))
        app.buttons["Theme and Settings"].tap()
        see(app.buttons["Rose"])
        app.buttons["Rose"].tap()
        app.buttons["Add a Color"].tap()
        sleep(1)
        shot("theme-rose")
        app.swipeUp()
        app.swipeUp()
        let engine = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Search With'")).firstMatch
        see(engine)
        sleep(1)
        shot("theme-settings")
        engine.tap()
        app.buttons["Kagi"].tap()
        app.buttons["Done"].tap()
        sleep(1)
        shot("theme-after")
        app.buttons["New Tab"].tap()
        see(app.textFields["typed"])
        app.textFields["typed"].typeText("bees")
        see(app.buttons["Search Kagi"])
        app.buttons["Cancel"].tap()
        XCTAssertTrue(app.textFields["typed"].waitForNonExistence(timeout: 5))
        // Hidden here, and the computer it's from
        app.buttons["More"].tap()
        app.buttons["Settings"].tap()
        let spaces = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Spaces' AND label CONTAINS 'Connected'")).firstMatch
        see(spaces)
        spaces.tap()
        see(app.staticTexts["Studio"])
        app.swipeUp()
        let black = app.switches["Black"]
        see(black)
        black.switches.firstMatch.tap()
        sleep(1)
        shot("settings-spaces")
        app.navigationBars["Spaces"].buttons.firstMatch.tap()
        see(app.buttons["Done"])
        app.buttons["Done"].tap()
        see(app.buttons["Yellow"])
        XCTAssertFalse(app.buttons["Black"].exists)
    }

    /// Spaces on their side and with very large text.
    func testSpacesInOtherShapes() throws {
        let device = XCUIDevice.shared
        defer { device.orientation = .portrait }
        try sync()
        app.launchArguments = ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityL"]
        app.launch()
        for (name, way) in [("portrait", UIDeviceOrientation.portrait), ("landscape", .landscapeLeft)] {
            device.orientation = way
            see(app.buttons["Pinned page"])
            sleep(1)
            for one in ["Theme and Settings", "New Tab", "More", "Home", "Night", "Private"] { XCTAssertTrue(app.buttons[one].isHittable, "\(one), \(name)") }
            shot("spaces-\(name)")
            let next = app.buttons["Night page"]
            XCTAssertTrue(!next.exists || next.frame.minX >= app.frame.maxX, "\(next.frame) in \(app.frame)")  // (the next Space, looking in)
            app.buttons["Night"].tap()
            XCTAssertTrue(app.navigationBars["Night"].waitForExistence(timeout: 5))
            app.buttons["Theme and Settings"].tap()
            see(app.buttons["Rose"])
            sleep(1)
            shot("theme-\(name)")
            app.buttons["Done"].tap()
            XCTAssertTrue(app.buttons["Rose"].waitForNonExistence(timeout: 5))
            // (turned over while on the second: still on it)
            device.orientation = way == .portrait ? .landscapeLeft : .portrait
            sleep(2)
            XCTAssertTrue(app.navigationBars["Night"].exists)
            XCTAssertTrue(app.buttons["Night page"].isHittable)
            device.orientation = way
            sleep(1)
            app.buttons["Home"].tap()
            XCTAssertTrue(app.navigationBars["🏡 Home"].waitForExistence(timeout: 5))
        }
    }

    /// Dark, on its side, and with very large text: everything you need is still there to tap.
    func testOtherShapes() {
        let device = XCUIDevice.shared
        defer { (device.appearance, device.orientation) = (.light, .portrait) }
        device.appearance = .dark
        app.launchArguments = ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityL"]
        begin()
        for (name, way) in [("portrait", UIDeviceOrientation.portrait), ("landscape", .landscapeLeft)] {
            device.orientation = way
            see(web.links["Second page"])
            sleep(1)
            for one in ["Tabs", "New Tab", "More", "site"] { XCTAssertTrue(app.buttons[one].isHittable, "\(one), \(name)") }
            shot("page-\(name)")
            app.buttons["More"].tap()
            see(app.buttons["Find on Page"])
            sleep(1)
            shot("menu-\(name)")
            app.buttons["address"].tap()
            see(app.textFields["typed"])
            sleep(1)
            shot("search-\(name)")
            go("/")
            see(web.links["Second page"])
            app.buttons["Tabs"].tap()
            see(app.buttons["New Tab"])
            XCTAssertTrue(app.buttons["New Tab"].isHittable)
            XCTAssertTrue(app.buttons["Theme and Settings"].isHittable)
            XCTAssertTrue(app.buttons["More"].isHittable)
            shot("tabs-\(name)")
            app.buttons["Field notes"].firstMatch.tap()
        }
    }
}

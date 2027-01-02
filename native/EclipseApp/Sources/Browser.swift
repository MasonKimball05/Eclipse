// The browser: your open tabs (Today's, and private ones), which one you're on, your history and your choices. Tabs,
// history and choices are kept in the app's own folder, so everything is there when you come back. A private tab is
// never written down: not its address, its history or its cookies.

import EclipseKit
import Foundation
import Observation
import UIKit
import WebKit

@MainActor @Observable
final class Browser {
    /// Newest first.
    private(set) var tabs: [WebTab] = []
    private(set) var current: WebTab?
    /// Your tabs are on screen, not the page.
    var showingTabs = true
    /// The private ones are shown.
    var showingPrivate = false
    private(set) var typingInNewTab = true
    private(set) var typingPrivately = false
    private(set) var history = History()
    private(set) var closed: [Saved.Tab] = []
    /// Your Spaces and Favorites, as they're synced (none until they've been read, or with no folder: Today is then all your tabs).
    private(set) var spaces: [Space] = []
    private(set) var favorites: [EclipseKit.Tab] = []
    @ObservationIgnored private var pins = Set<String>()
    /// The Space you're in. (`here` is that, or the first where it's gone.)
    var space: String? { didSet { if space != oldValue { save() } } }
    var choices = Choices() {
        didSet {
            guard choices != oldValue else { return }
            if choices.spaces != oldValue.spaces { countPins() }
            if choices.textSize != oldValue.textSize || choices.zoom != oldValue.zoom { for tab in tabs { tab.web?.pageZoom = tab.zoom } }
            save()
        }
    }
    let downloads: Downloads
    let icons: SiteIcons
    /// What a page asked you, over whatever's on screen.
    var sheet: Sheet?

    enum Sheet: String, Identifiable { case page, search, history, downloads, settings, spaces, space; var id: String { rawValue } }

    struct Choices: Codable, Equatable {
        var engine = SearchEngine.google
        var tidyHours = 12
        var zoom: [String: Double] = [:]  // (a site's text size, where you changed it)
        var textSize = 1.0  // (every other site's)
        var desktop = false
        var suggestsHistory = true
        var opensTo = OpensTo.lastPage
        var look = Look.system
        var spaces: [String: SpaceChoices] = [:]  // (on this device: your computers keep their own)
        var folders: Set<String> = []  // (the ones you've opened)
        var hiddenSites: Set<String> = []  // (not in Most Visited)
        var offersSpaces = true  // (the card about them, until you put it away)

        init() {}

        /// (one that isn't there, or that this version doesn't know, is as it comes: it never costs you the rest, or your tabs)
        init(from decoder: Decoder) throws {
            let kept = try decoder.container(keyedBy: CodingKeys.self)
            func read<T: Decodable>(_ key: CodingKeys, _ into: inout T) { if let value = try? kept.decode(T.self, forKey: key) { into = value } }
            read(.engine, &engine)
            read(.tidyHours, &tidyHours)
            read(.zoom, &zoom)
            read(.textSize, &textSize)
            read(.desktop, &desktop)
            read(.suggestsHistory, &suggestsHistory)
            read(.opensTo, &opensTo)
            read(.look, &look)
            read(.spaces, &spaces)
            read(.folders, &folders)
            read(.hiddenSites, &hiddenSites)
            read(.offersSpaces, &offersSpaces)
        }
    }

    enum OpensTo: String, Codable, CaseIterable, Identifiable {
        case lastPage, tabs, newTab
        var id: String { rawValue }
        var name: String {
            switch self {
            case .lastPage: "The Last Page"
            case .tabs: "Your Tabs"
            case .newTab: "A New Tab"
            }
        }
    }

    enum Look: String, Codable, CaseIterable, Identifiable {
        case system, light, dark
        var id: String { rawValue }
        var name: String { self == .system ? "Automatic" : rawValue.capitalized }
        var style: UIUserInterfaceStyle { self == .light ? .light : self == .dark ? .dark : .unspecified }
        /// (the device's own, when it's Automatic: not the window's, which may be wearing a Space's)
        @MainActor var isDark: Bool {
            self == .dark || self == .system && (UIApplication.shared.connectedScenes.first as? UIWindowScene)?.screen.traitCollection.userInterfaceStyle == .dark
        }
    }

    /// What's kept of the tabs.
    struct Saved: Codable {
        struct Tab: Codable, Equatable, Identifiable {
            var id, url, title: String
            var used: Date
            // (not in a file from before there were these)
            var desktop: Bool?
            var space: String?
            var pin: String?
        }
        var tabs: [Tab] = []
        var current: String?
        var space: String?
        var choices = Choices()
        var closed: [Tab]?  // (not in a file from before they were kept)
    }

    static let closedLimit = 25
    /// Pages kept loaded: the others come back from where they were when you return to them.
    static let liveLimit = 6

    @ObservationIgnored private var afterSheet: (() -> Void)?
    private let folder: URL
    private let store: WKWebsiteDataStore
    private var privateStore: WKWebsiteDataStore?
    private var saving: Task<Void, Never>?
    private var loaded = false

    init(folder: URL = Browser.ownFolder, downloadsTo: URL = .documentsDirectory, store: WKWebsiteDataStore? = nil) {
        (self.folder, self.store) = (folder, store ?? .default())
        downloads = Downloads(folder: downloadsTo)
        icons = SiteIcons(folder: folder.appending(path: "Icons"))
        load()
    }

    nonisolated static var ownFolder: URL { .applicationSupportDirectory.appending(path: "Browser") }

    var today: [WebTab] { tabs.filter { !$0.isPrivate } }
    var privates: [WebTab] { tabs.filter(\.isPrivate) }

    // MARK: Spaces

    /// What's synced now. Nothing about your tabs is changed by it: a Space that isn't there yet, or any more, has its tabs
    /// shown in the first one until it's back.
    func know(_ synced: Synced?) {
        if spaces != synced?.spaces ?? [] { spaces = synced?.spaces ?? [] }
        if favorites != synced?.favorites ?? [] { favorites = synced?.favorites ?? [] }
        countPins()
    }

    /// The one there is before any are synced. It's only looked at: no tab is ever said to be in it, nor are you, so a list that
    /// goes missing for a moment changes nothing.
    static let own = Space(id: "eclipse", name: "Eclipse", look: EclipseKit.Look(colors: ["#534ab7", "#8b7cf6"], intensity: 0.6, texture: .stars, amount: 0.5))

    /// The ones you haven't hidden here (one at least).
    var shown: [Space] {
        guard !spaces.isEmpty else { return [Self.own] }
        let shown = spaces.filter { choices.spaces[$0.id]?.hidden != true }
        return shown.isEmpty ? Array(spaces.prefix(1)) : shown
    }

    /// The Space you're in, unless you're among the private tabs.
    var here: Space? { showingPrivate ? nil : space(space) }

    private func space(_ id: String?) -> Space? { shown.first { $0.id == id } ?? shown.first }

    func space(of tab: WebTab) -> Space? { tab.isPrivate ? nil : space(tab.space) }

    /// A Space's Today: its open tabs, but those a pinned tab or Favorite has.
    func today(in space: Space) -> [WebTab] { space.id == Self.own.id ? today : today.filter { !isPinned($0) && self.space(of: $0)?.id == space.id } }

    /// Whether a pinned tab or Favorite on screen has it (one taken out on a computer leaves its open tab in Today).
    func isPinned(_ tab: WebTab) -> Bool { tab.pin.map { spaces.isEmpty || pins.contains($0) } ?? false }

    /// The sites you visit most, but those you took off, and those a Favorite or this Space's pinned tab is already for.
    func visited(in space: Space, most: Int) -> [Site] {
        guard choices.suggestsHistory else { return [] }
        return history.sites(most: most, without: choices.hiddenSites.union((favorites + space.pinned.flatMap(\.tabs)).map { siteHost($0.url) }), now: .now)
    }

    /// A site, in the tab that has it if one does.
    func go(to site: Site, in space: Space) {
        if let tab = today(in: space).first(where: { Suggest.key($0.url) == Suggest.key(site.url) }) { show(tab) } else { open(site.url) }
    }

    /// The icons of your pinned tabs and Favorites.
    func findIcons() {
        let pins = favorites + shown.flatMap { $0.pinned.flatMap(\.tabs) }
        Task { await icons.look(for: pins) }
    }

    func closed(in space: Space) -> [Saved.Tab] { closed.filter { self.space($0.space)?.id == space.id } }

    private func countPins() {
        pins = Set(favorites.map(\.id) + shown.flatMap { $0.pinned.flatMap(\.tabs) }.map(\.id))
    }

    func open(of pin: EclipseKit.Tab) -> WebTab? { tabs.first { $0.pin == pin.id && !$0.isPrivate } }

    /// A pinned tab or Favorite: where you left it if it's open, else its page. A Favorite comes to the Space you're in.
    func open(_ pin: EclipseKit.Tab, in space: String?) {
        showingPrivate = false
        if let tab = open(of: pin) {
            tab.space = space
            show(tab)
        } else {
            open(pin.url, in: space, pin: pin.id)
        }
    }

    func move(_ tab: WebTab, to space: String) {
        tab.space = space
        save()
    }

    /// What you chose for a Space, or what Settings has.
    func choice<Value>(_ space: String?, _ own: KeyPath<SpaceChoices, Value?>, else usual: KeyPath<Choices, Value>) -> Value {
        space.flatMap { choices.spaces[$0]?[keyPath: own] } ?? choices[keyPath: usual]
    }

    func look(of space: Space) -> EclipseKit.Look { choices.spaces[space.id]?.look ?? space.look }

    /// What its site's letter is on.
    func color(of tab: WebTab?) -> String { tab.flatMap { space(of: $0) }.flatMap { look(of: $0).colors.first } ?? "#534ab7" }

    func theme(of space: Space) -> Theme {
        let look = look(of: space)
        return Theme(look, dark: look.mode == .auto ? choices.look.isDark : look.mode == .dark, moreContrast: UIAccessibility.isDarkerSystemColorsEnabled)
    }

    /// The search engine for what you're typing.
    var engine: SearchEngine {
        let on = typingInNewTab ? (typingPrivately ? nil : here?.id) : current.flatMap { space(of: $0)?.id }
        return choice(on, \.engine, else: \.engine)
    }

    // MARK: Tabs

    /// Opens an address in a new tab and goes to it (`behind`: it loads, and you stay where you are).
    @discardableResult
    func open(_ url: String, privately: Bool = false, behind: Bool = false, from: WebTab? = nil, in space: String? = nil, pin: String? = nil) -> WebTab {
        let tab = WebTab(browser: self, url: url, isPrivate: privately, space: privately ? nil : space ?? from?.space ?? (spaces.isEmpty ? self.space : here?.id ?? self.space))
        tab.pin = pin
        tab.opener = from?.id
        tabs.insert(tab, at: 0)
        if behind { _ = tab.page() } else { show(tab) }
        save()
        return tab
    }

    /// A tab for a window a page opened: its web view has to be made from what WebKit hands over.
    func adopt(_ configuration: WKWebViewConfiguration, from: WebTab) -> WKWebView {
        let tab = WebTab(browser: self, url: "", isPrivate: from.isPrivate, space: from.space)
        tab.opener = from.id
        tabs.insert(tab, at: 0)
        let web = tab.page(configuration)
        show(tab)
        return web
    }

    func show(_ tab: WebTab) {
        if let leaving = current, leaving !== tab, !showingTabs {
            Task {
                await leaving.takePicture()
                keepPicture(leaving)
            }
        }
        current?.used = .now
        tab.used = .now
        current = tab
        showingTabs = false
        showingPrivate = tab.isPrivate
        if !tab.isPrivate, let on = tab.space { space = on }
        _ = tab.page()
        letGo(keeping: Self.liveLimit)
        save()
    }

    /// The search bar, for a tab that isn't there until you go somewhere. It's over the page you're on, which stays.
    func newTab(privately: Bool) {
        typingInNewTab = true
        typingPrivately = privately
        // (now: by the time there's a page to go to, this one is off the screen)
        if let tab = current, !showingTabs {
            Task {
                await tab.takePicture()
                keepPicture(tab)
            }
        }
        sheet = .search
    }

    /// The search bar, for the tab you're on.
    func editAddress() {
        typingInNewTab = false
        typingPrivately = current?.isPrivate ?? false
        sheet = .search
    }

    /// Puts the sheet away, and then does this (the page can't show its own find bar from under one).
    func then(_ next: @escaping () -> Void) {
        afterSheet = next
        sheet = nil
    }

    func sheetWentAway() {
        afterSheet?()
        afterSheet = nil
    }

    /// Your tabs, each with a picture of its page: the one you're leaving has its picture taken first.
    func showTabs() {
        guard let tab = current, !showingTabs else { return }
        Task {
            await tab.takePicture()
            keepPicture(tab)
            showingTabs = true
            save()
        }
    }

    /// What you typed: in the tab you're on, or a new one.
    func go(_ typed: String) {
        let url = Address.goTo(typed, engine: engine)
        if !typingInNewTab, let current { current.load(url) } else { open(url, privately: typingPrivately, from: showingTabs ? nil : current) }
    }

    func close(_ tab: WebTab) {
        guard let i = tabs.firstIndex(where: { $0 === tab }) else { return }
        tabs.remove(at: i)
        if !tab.isPrivate && !tab.url.isEmpty {
            closed.insert(tab.saved, at: 0)
            closed = Array(closed.prefix(Self.closedLimit))
        }
        tab.discard()
        try? FileManager.default.removeItem(at: stateFile(tab.id))
        try? FileManager.default.removeItem(at: pictureFile(tab.id))
        if current === tab {
            current = nil
            // (back to the page that opened it, if that's still here; else the list)
            if !showingTabs, let back = tabs.first(where: { $0.id == tab.opener }) { show(back) } else { showingTabs = true }
        }
        if privates.isEmpty { privateStore = nil }  // (their cookies go with the last of them)
        save()
    }

    func closeAll(_ these: [WebTab]) {
        for tab in these { close(tab) }
        showingTabs = true
    }

    /// The one closed last, or this one.
    func reopen(_ one: Saved.Tab? = nil) {
        guard let i = one == nil ? closed.indices.first : closed.firstIndex(where: { $0.id == one?.id }) else { return }
        let tab = closed.remove(at: i)
        // (a pinned tab's, unless it's open again by now)
        open(tab.url, in: tab.space, pin: tabs.contains { $0.pin == tab.pin } ? nil : tab.pin)
    }

    /// Today's tabs you've left alone for longer than you chose, closed (they're still in History).
    func tidy(now: Date = .now) {
        // (as its own Space has it, even while that one's hidden or hasn't been read: not as the one it's shown in has)
        for (hours, tabs) in Dictionary(grouping: today.filter { !isPinned($0) }, by: { choice($0.space ?? space(of: $0)?.id, \.tidyHours, else: \.tidyHours) }) {
            let due = Set(Tidy.due(tabs.map { ($0.id, $0.used) }, keeping: current?.id, hours: hours, now: now))
            for tab in tabs where due.contains(tab.id) { close(tab) }
        }
    }

    /// Lets go of the pages used longest ago, not the one you're on nor any that's playing or has the camera or microphone.
    func letGo(keeping most: Int) {
        let live = tabs.filter { $0.web != nil && $0 !== current }.sorted { $0.used > $1.used }
        for tab in live.dropFirst(max(0, most - 1)) {
            Task {
                guard let web = tab.web, await web.requestMediaPlaybackState() != .playing,
                      web.cameraCaptureState == .none, web.microphoneCaptureState == .none, tab !== current else { return }
                keepState(tab)
                tab.discard()
            }
        }
    }

    // MARK: What a page needs

    func dataStore(privately: Bool) -> WKWebsiteDataStore {
        guard privately else { return store }
        if privateStore == nil { privateStore = .nonPersistent() }
        return privateStore!
    }

    func visited(_ tab: WebTab, url: String, title: String, again: Bool) {
        guard !tab.isPrivate else { return }
        history.add(url: url, title: title, at: .now, again: again)
        save()
    }

    func forget(_ visit: Visit) {
        history.remove(visit.url)
        closed.removeAll { $0.url == visit.url }
        let host = siteHost(visit.url)
        if !history.visits.contains(where: { siteHost($0.url) == host }) { icons.forget(host) }
        save()
    }

    func forgetClosed(_ tab: Saved.Tab) {
        closed.removeAll { $0.id == tab.id }
        save()
    }

    /// History, and what sites kept here (cookies, so sign-ins too). Open tabs stay, each at its page, with nothing to go back to.
    func clear(since: Date) async {
        history.clear(since: since)
        closed = []
        icons.clear(since: since)
        for tab in today where tab === current || tab.used >= since {
            tab.discard()
            tab.picture = nil
            try? FileManager.default.removeItem(at: stateFile(tab.id))
            try? FileManager.default.removeItem(at: pictureFile(tab.id))
        }
        await store.removeData(ofTypes: WKWebsiteDataStore.allWebsiteDataTypes(), modifiedSince: since)
        if !showingTabs, let current { _ = current.page() }
        saveNow(states: false)
    }

    /// The sites that keep something here (never a private tab's).
    func websiteData() async -> [WKWebsiteDataRecord] {
        await store.dataRecords(ofTypes: WKWebsiteDataStore.allWebsiteDataTypes())
            .sorted { $0.displayName.localizedStandardCompare($1.displayName) == .orderedAscending }
    }

    func forget(_ sites: [WKWebsiteDataRecord]) async {
        await store.removeData(ofTypes: WKWebsiteDataStore.allWebsiteDataTypes(), for: sites)
    }

    // MARK: Kept

    func save() {
        guard loaded else { return }
        saving?.cancel()
        saving = Task {
            try? await Task.sleep(for: .seconds(1))
            if !Task.isCancelled { saveNow(states: false) }
        }
    }

    /// `states`: where each page is, too, and what's behind it (as the app leaves the screen).
    func saveNow(states: Bool) {
        saving?.cancel()
        let coder = JSONEncoder()
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let saved = Saved(tabs: today.filter { !$0.url.isEmpty }.map(\.saved),
                          current: showingTabs || current?.isPrivate == true ? nil : current?.id, space: space, choices: choices, closed: closed)
        try? coder.encode(saved).write(to: folder.appending(path: "tabs.json"), options: .atomic)
        try? coder.encode(history).write(to: folder.appending(path: "history.json"), options: .atomic)
        if states { for tab in today where tab.web != nil { keepState(tab) } }
    }

    private func load() {
        defer { loaded = true }
        let coder = JSONDecoder()
        func read<T: Decodable>(_ name: String, _ type: T.Type) -> T? {
            (try? Data(contentsOf: folder.appending(path: name))).flatMap { try? coder.decode(type, from: $0) }
        }
        history = read("history.json", History.self) ?? History()
        guard let saved = read("tabs.json", Saved.self) else { return }
        choices = saved.choices
        space = saved.space
        closed = saved.closed ?? []
        tabs = saved.tabs.map { WebTab(browser: self, saved: $0) }
        for tab in tabs { tab.picture = UIImage(contentsOfFile: pictureFile(tab.id).path) }
        current = tabs.first { $0.id == saved.current }
        showingTabs = current == nil || choices.opensTo != .lastPage
        if choices.opensTo == .newTab { newTab(privately: false) }
    }

    private func stateFile(_ id: String) -> URL { folder.appending(path: "Pages").appending(path: id) }
    private func pictureFile(_ id: String) -> URL { folder.appending(path: "Pages").appending(path: id + ".jpg") }

    private func keepPicture(_ tab: WebTab) {
        guard !tab.isPrivate, let data = tab.picture?.jpegData(compressionQuality: 0.8) else { return }  // (a private one's is in memory only)
        let file = pictureFile(tab.id)
        try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? data.write(to: file, options: .atomic)
    }

    private func keepState(_ tab: WebTab) {
        guard !tab.isPrivate, let state = tab.web?.interactionState as? Data else {
            if tab.isPrivate { tab.state = tab.web?.interactionState as? Data }  // (in memory only)
            return
        }
        let file = stateFile(tab.id)
        try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? state.write(to: file, options: .atomic)
    }

    func keptState(_ tab: WebTab) -> Data? { tab.isPrivate ? tab.state : try? Data(contentsOf: stateFile(tab.id)) }
}

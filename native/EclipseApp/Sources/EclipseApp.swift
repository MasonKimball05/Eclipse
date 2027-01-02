// Eclipse for iPhone and iPad: a browser made of the system's own parts, with your Spaces from Eclipse on your Mac.

import EclipseKit
import SwiftUI

@main
struct EclipseApp: App {
    @State private var store = SyncStore()
    @State private var browser = Self.browser()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            MainScreen()
                .environment(store)
                .environment(browser)
                .onChange(of: phase, initial: true) { _, now in
                    switch now {
                    case .active:
                        store.reload()
                        browser.know(store.synced)  // (before tidying: a pinned tab's isn't Today's)
                        browser.tidy()
                    case .background: browser.saveNow(states: true)
                    default: break
                    }
                }
                .onReceive(NotificationCenter.default.publisher(for: UIApplication.didReceiveMemoryWarningNotification)) { _ in
                    browser.letGo(keeping: 1)
                }
        }
    }
}

extension EclipseApp {
    /// (the tests have one of their own, so they never touch yours)
    private static func browser() -> Browser {
        #if DEBUG
        if let test = ProcessInfo.processInfo.environment["ECLIPSE_TEST"] {
            let folder = URL.temporaryDirectory.appending(path: "Test-\(test)")
            // (made-up history, for how the home page looks with some)
            if let history = ProcessInfo.processInfo.environment["ECLIPSE_TEST_HISTORY"], !FileManager.default.fileExists(atPath: folder.path) {
                try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
                try? Data(history.utf8).write(to: folder.appending(path: "history.json"))
            }
            return Browser(folder: folder, downloadsTo: folder.appending(path: "Downloads"), store: .nonPersistent())
        }
        #endif
        return Browser()
    }
}

/// The page you're on or the list of tabs, and whatever's over them.
struct MainScreen: View {
    @Environment(Browser.self) private var browser
    @Environment(SyncStore.self) private var store
    @Environment(\.colorScheme) private var scheme  // (so the accent is worked out again when the device changes)
    @Environment(\.accessibilityReduceMotion) private var still

    var body: some View {
        @Bindable var browser = browser
        Group {
            if let tab = browser.current, !browser.showingTabs {
                PageScreen(tab: tab).transition(still ? .opacity : .scale(scale: 0.86).combined(with: .opacity))
            } else {
                TabsScreen().transition(.opacity)
            }
        }
        .animation(.snappy(duration: 0.25), value: browser.showingTabs)
        .modifier(PrivateCover())
        .sheet(item: $browser.sheet, onDismiss: browser.sheetWentAway) { inside($0).modifier(PrivateCover()).tint(accent) }
        .onAppear {
            browser.downloads.onStart = { browser.sheet = .downloads }
            browser.know(store.synced)  // (at once: the first thing you see is your Space)
            browser.findIcons()
            wear(style)
        }
        .onChange(of: style) { _, style in wear(style) }
        .onChange(of: store.synced) {
            browser.know(store.synced)
            browser.findIcons()
        }
        // (a Space's theme, put away as you leave that Space: what's behind its sheet can be swiped and tapped)
        .onChange(of: browser.here?.id) { if browser.sheet == .space { browser.sheet = nil } }
        .onChange(of: browser.showingTabs) { if browser.sheet == .space { browser.sheet = nil } }
        .tint(accent)
    }

    /// Light or dark: a Space's own among your tabs, and Settings' everywhere else (a website is as you chose it there, whatever
    /// Space it's in, as on the Mac).
    private var style: UIUserInterfaceStyle {
        if browser.showingTabs && browser.showingPrivate { return .dark }  // (so are their tabs)
        if browser.showingTabs, let space = browser.here {
            switch browser.look(of: space).mode {
            case .light: return .light
            case .dark: return .dark
            case .auto: break
            }
        }
        return browser.choices.look.style
    }

    /// The Space's color, for buttons, as deep or light as it has to be.
    private var accent: Color? {
        guard let space = browser.here else { return nil }
        let look = browser.look(of: space), dark = style == .unspecified ? browser.choices.look.isDark : style == .dark
        return Color(Theme(look, dark: dark).accent)
    }

    /// (on the window, so sheets and pages follow too)
    private func wear(_ style: UIUserInterfaceStyle) {
        for case let scene as UIWindowScene in UIApplication.shared.connectedScenes {
            for window in scene.windows { window.overrideUserInterfaceStyle = style }
        }
    }

    @ViewBuilder private func inside(_ sheet: Browser.Sheet) -> some View {
        switch sheet {
        case .page: if let tab = browser.current { PageSheet(tab: tab) }
        case .search: SearchScreen()
        case .history: HistoryScreen()
        case .downloads: DownloadsScreen().presentationDetents([.medium, .large])
        case .settings: SettingsScreen()
        case .spaces: RootView()
        case .space: if let space = browser.here { SpaceScreen(space: space, accent: accent ?? .accentColor) }
        }
    }
}

/// The app switcher's picture of Eclipse never shows a private page, tab or search.
private struct PrivateCover: ViewModifier {
    @Environment(Browser.self) private var browser
    @Environment(\.scenePhase) private var phase

    func body(content: Content) -> some View {
        content.overlay {
            if phase != .active && (browser.showingPrivate || browser.sheet == .search && browser.typingPrivately) {
                ContentUnavailableView("Private", systemImage: "eyeglasses").background(Color(uiColor: .systemBackground))
            }
        }
    }
}

/// Your Spaces, as your Macs have them.
struct RootView: View {
    @Environment(SyncStore.self) private var store
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        @Bindable var store = store
        Group {
            if !store.hasFolder {
                closable { WelcomeView() }
            } else if let problem = store.problem {
                closable { ProblemView(text: problem) }  // (before the Spaces kept from before: behind them, it was never seen)
            } else if let synced = store.synced {
                if synced.spaces.isEmpty {
                    closable {
                        ContentUnavailableView(store.waiting > 0 ? "Downloading from iCloud" : "Nothing Synced Yet", systemImage: "icloud",
                                               description: Text(store.waiting > 0 ? "Your Spaces are on their way."
                                                                 : "Turn on Sync in Eclipse on your computer: Settings → General → Sync. Another folder can be chosen in Settings here."))
                    }
                } else {
                    Color.clear.onAppear { dismiss() }  // (they're read: on your tabs screen)
                }
            } else {
                closable { ProgressView("Reading your Spaces…") }
            }
        }
        .fileImporter(isPresented: $store.choosing, allowedContentTypes: [.folder]) { result in
            if case .success(let url) = result { store.choose(url) }
        }
    }

    private func closable(@ViewBuilder _ inside: () -> some View) -> some View {
        NavigationStack {
            inside().toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done", role: .close) { dismiss() } } }
        }
    }
}

struct WelcomeView: View {
    @Environment(SyncStore.self) private var store

    var body: some View {
        VStack(spacing: 18) {
            Spacer()
            Image(systemName: "circle.lefthalf.filled")
                .font(.system(size: 64, weight: .light))
                .foregroundStyle(.tint)
            Text("Your Spaces, from your Mac")
                .font(.title2.bold())
            Text("Eclipse on your Mac syncs your Spaces, pinned tabs and Favorites through iCloud Drive. Turn on Sync there (Settings → General → Sync), then choose its folder here.")
                .multilineTextAlignment(.center)
                .foregroundStyle(.secondary)
            Spacer()
            Button {
                store.choosing = true
            } label: {
                Text("Choose the Eclipse Sync Folder").frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)
            Text("In iCloud Drive, pick “\(SyncKey.folder)”. Eclipse only reads it.")
                .font(.footnote)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
        }
        .padding(28)
        .frame(maxWidth: 520)
    }
}

struct ProblemView: View {
    @Environment(SyncStore.self) private var store
    let text: String

    var body: some View {
        ContentUnavailableView {
            Label("Can't Read Your Spaces", systemImage: "icloud.slash")
        } description: {
            Text(text)
        } actions: {
            Button("Choose the Folder") { store.choosing = true }
                .buttonStyle(.borderedProminent)
        }
    }
}

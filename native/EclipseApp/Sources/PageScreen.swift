// The page you're on: Apple's web view, and the system's own toolbar under it: your tabs, a new tab, and what you can do.
// The site's name is just above it. Back is a swipe from the edge, as everywhere, and in the menu.

import EclipseKit
import SwiftUI
import WebKit

struct PageScreen: View {
    @Environment(Browser.self) private var browser
    let tab: WebTab

    var body: some View {
        NavigationStack {
            ZStack {
                Color(uiColor: .systemBackground)
                if let web = tab.web {
                    GeometryReader { around in
                        WebView(web: web, covered: around.safeAreaInsets.bottom).id(tab.id).ignoresSafeArea(.container, edges: .bottom)
                    }
                }
                if let problem = tab.problem {
                    ContentUnavailableView {
                        Label(problem.title, systemImage: "exclamationmark.triangle")
                    } description: {
                        Text(problem.text)
                    } actions: {
                        Button("Try Again") { tab.reload() }.buttonStyle(.borderedProminent)
                    }
                    .background(Color(uiColor: .systemBackground))
                }
            }
            .overlay(alignment: .bottom) {
                if tab.isLoading { ProgressView(value: tab.progress).accessibilityLabel("Loading") }
            }
            .safeAreaInset(edge: .bottom, spacing: 0) { site }  // (the page is told: what it fixes to its foot is above this)
            .onAppear { _ = tab.page() }  // (the one you were on when the app opens: nothing has loaded it yet)
            .ignoresSafeArea(.keyboard)
            .toolbar(.hidden, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .bottomBar) {
                    Button("Tabs", systemImage: "square.on.square") { browser.showTabs() }
                }
                NewTabItem(privately: tab.isPrivate)
                ToolbarItem(placement: .bottomBar) {
                    Button("More", systemImage: "ellipsis") { browser.sheet = .page }
                }
            }
        }
    }

    /// Which site this is, always in sight. A tap changes the address.
    @ViewBuilder private var site: some View {
        if !tab.url.isEmpty && !tab.finding {
            Button { browser.editAddress() } label: {
                HStack(spacing: 4) {
                    if tab.url.hasPrefix("http://") { Image(systemName: "lock.open").accessibilityLabel("Not encrypted") }
                    Text(siteHost(tab.url)).lineLimit(1).truncationMode(.head)
                }
                .font(.footnote)
                .dynamicTypeSize(...DynamicTypeSize.accessibility1)
                .padding(.horizontal, 12)
                .padding(.vertical, 5)
                .glassEffect(.regular.interactive())
                .padding(.horizontal, 24)
                .padding(.vertical, 6)
                .contentShape(Rectangle())  // (easier to hit than it looks)
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("site")
            .accessibilityLabel("Address")
            .accessibilityValue(siteHost(tab.url))
        }
    }
}

/// The + in the middle of the toolbar, in the same place on a page and among your tabs.
struct NewTabItem: ToolbarContent {
    @Environment(Browser.self) private var browser
    let privately: Bool

    var body: some ToolbarContent {
        ToolbarSpacer(.flexible, placement: .bottomBar)
        ToolbarItem(placement: .bottomBar) {
            Button { browser.newTab(privately: privately) } label: {
                HStack(spacing: 8) {
                    if privately { Image(systemName: "eyeglasses") }
                    Image(systemName: "plus").fontWeight(.semibold)
                }
                .frame(width: 88)  // (a toolbar gives a button only what it asks for)
            }
            .buttonStyle(.glassProminent)
            .accessibilityLabel(privately ? "New Private Tab" : "New Tab")
            .accessibilityIdentifier("New Tab")
        }
        ToolbarSpacer(.flexible, placement: .bottomBar)
    }
}

/// The rest of Eclipse, the same from a page and from your tabs.
struct LibraryButtons: View {
    @Environment(Browser.self) private var browser

    var body: some View {
        Section {
            Button("History", systemImage: "clock") { browser.sheet = .history }
            Button("Downloads", systemImage: "arrow.down.circle") { browser.sheet = .downloads }
            Button("Settings", systemImage: "gearshape") { browser.sheet = .settings }
        }
    }
}

/// A web view that's already there, on screen (a tab's page outlives the screen that shows it).
private struct WebView: UIViewRepresentable {
    let web: WKWebView
    /// How much of its foot is under the toolbar: the page is told, so what it fixes to its foot is above it.
    let covered: CGFloat

    func makeUIView(context: Context) -> UIView { UIView() }

    func updateUIView(_ holder: UIView, context: Context) {
        let insets = UIEdgeInsets(top: 0, left: 0, bottom: covered, right: 0)
        if web.obscuredContentInsets != insets { web.obscuredContentInsets = insets }
        guard web.superview !== holder else { return }
        holder.subviews.forEach { $0.removeFromSuperview() }
        web.frame = holder.bounds
        web.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        holder.addSubview(web)
    }
}

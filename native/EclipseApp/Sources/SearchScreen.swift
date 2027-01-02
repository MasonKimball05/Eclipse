// Search or an address: over the page you're on, with the tabs you used last, and as you
// type your open tabs, pinned tabs and history.
// Nothing you type is sent anywhere until you go.

import EclipseKit
import SwiftUI

struct SearchScreen: View {
    @Environment(Browser.self) private var browser
    @Environment(\.dismiss) private var dismiss
    @State private var typed = ""
    @FocusState private var typing: Bool

    private var inNewTab: Bool { browser.typingInNewTab || browser.current == nil }
    private var empty: Bool { typed.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    /// Nothing typed yet: the field is empty, or has the address it opened with.
    private var untouched: Bool { empty || !inNewTab && typed == browser.current?.url }

    var body: some View {
        List {
            if !untouched {
                Button { go() } label: {
                    let goes = Address.looksLikeAFile(typed) ? nil : Address.url(from: typed)
                    Label(goes.map { "Go to \(siteHost($0))" } ?? "Search \(browser.engine.name)",
                          systemImage: goes == nil ? "magnifyingglass" : "globe")
                }
                .accessibilityIdentifier("go")
            }
            ForEach(untouched ? recent : found) { one in
                Button { pick(one) } label: {
                    HStack(spacing: 12) {
                        SiteTile(url: one.url, color: color(one), size: 28)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(one.title.isEmpty ? siteHost(one.url) : one.title).lineLimit(1)
                            Text(said(one)).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                        }
                    }
                }
            }
        }
        .listStyle(.plain)
        .scrollContentBackground(.hidden)
        .tint(.primary)
        .safeAreaBar(edge: .top) { field }
        .presentationDetents([.fraction(0.68), .large])
        .presentationDragIndicator(.visible)
        .onAppear {
            if !inNewTab, let tab = browser.current {
                typed = tab.url
            }
            typing = true
        }
    }

    private var field: some View {
        HStack(spacing: 10) {
            entry
            // (with the keyboard up the sheet is nearly the whole screen: there's nowhere else to tap)
            Button("Cancel", systemImage: "xmark") { dismiss() }
                .labelStyle(.iconOnly).font(.body.weight(.semibold)).frame(width: 48, height: 48).contentShape(Circle())
                .glassEffect(.regular.interactive(), in: .circle).buttonStyle(.plain)
        }
        .padding(.horizontal)
        .padding(.top, 24)
        .padding(.bottom, 4)
    }

    private var entry: some View {
        HStack {
            if browser.typingPrivately { Image(systemName: "eyeglasses").accessibilityLabel("Private") }
            TextField(browser.typingPrivately ? "Search privately" : "Search or address", text: $typed)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .keyboardType(.webSearch)
                .submitLabel(.go)
                .focused($typing)
                .onSubmit { go() }
                // (the address it opens with is selected, so typing replaces it)
                .onReceive(NotificationCenter.default.publisher(for: UITextField.textDidBeginEditingNotification)) { note in
                    if untouched { (note.object as? UITextField)?.selectAll(nil) }
                }
                .accessibilityIdentifier("typed")
            if !typed.isEmpty {
                Button("Clear", systemImage: "xmark.circle.fill") { typed = "" }.labelStyle(.iconOnly).foregroundStyle(.secondary)
            }
        }
        .padding(.horizontal, 16)
        .frame(minHeight: 48)
        .glassEffect(.regular.interactive())
    }

    /// Your open tabs, but the one you're on: private ones only in private.
    private var open: [Suggestion] {
        (browser.typingPrivately ? browser.privates : browser.today).filter { ($0 !== browser.current || browser.showingTabs) && !$0.url.isEmpty }
            .sorted { $0.used > $1.used }.map { Suggestion(kind: .tab($0.id), url: $0.url, title: $0.title) }
    }

    /// Before you type: the tabs you used last, then the pages (never in private).
    private var recent: [Suggestion] {
        let tabs = open.prefix(6), here = Set(tabs.map(\.url) + [browser.current?.url ?? ""])
        let pages = browser.typingPrivately || !browser.choices.suggestsHistory ? [] : browser.history.visits.lazy.filter { !here.contains($0.url) }.prefix(8 - tabs.count)
            .map { Suggestion(kind: .visited, url: $0.url, title: $0.title) }
        return tabs + pages
    }

    /// Each with the Space it's in (a Favorite: whichever you're in).
    private var pinned: [(EclipseKit.Tab, Space?)] {
        browser.favorites.map { ($0, browser.here) } + browser.shown.flatMap { space in space.pinned.flatMap(\.tabs).map { ($0, space) } }
    }

    private var found: [Suggestion] {
        Suggest.find(typed, open: open, pinned: pinned.map { Suggestion(kind: .pinned, url: $0.0.url, title: $0.0.label) },
                            history: browser.choices.suggestsHistory ? browser.history : History(), now: .now)
    }

    private func said(_ one: Suggestion) -> String {
        switch one.kind {
        case .tab:
            let space = space(one)
            return (space == nil || space?.id == browser.here?.id ? "Open tab" : "Open in \(space!.title)") + " · \(siteHost(one.url))"
        case .pinned: return "Pinned · \(siteHost(one.url))"
        case .visited: return Suggest.key(one.url)
        }
    }

    private func space(_ one: Suggestion) -> Space? {
        switch one.kind {
        case .tab(let id): return browser.tabs.first { $0.id == id }.flatMap { browser.space(of: $0) }
        case .pinned: return pinned.first { $0.0.url == one.url }?.1
        case .visited: return browser.here
        }
    }

    private func color(_ one: Suggestion) -> String { space(one).flatMap { browser.look(of: $0).colors.first } ?? browser.color(of: nil) }

    private func go() {
        guard !empty else { return }
        browser.go(typed)
        dismiss()
    }

    private func pick(_ one: Suggestion) {
        if case .tab(let id) = one.kind, let tab = browser.tabs.first(where: { $0.id == id }) {
            browser.show(tab)
        } else if one.kind == .pinned, inNewTab, !browser.typingPrivately, let (pin, space) = pinned.first(where: { $0.0.url == one.url }) {
            browser.open(pin, in: space?.id)
        } else {
            browser.go(one.url)
        }
        dismiss()
    }
}

extension Node {
    /// The tab itself, or a folder's.
    var tabs: [EclipseKit.Tab] {
        switch self {
        case .tab(let tab): return [tab]
        case .folder(let folder): return folder.children.flatMap(\.tabs)
        }
    }
}

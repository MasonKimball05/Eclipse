// A Space, as one page of your tabs screen: Favorites, its pinned tabs and folders, and the tabs open in it.

import EclipseKit
import SwiftUI

struct SpacePage: View {
    @Environment(Browser.self) private var browser
    @Environment(\.verticalSizeClass) private var tall
    @Environment(\.colorScheme) private var scheme  // (so the eclipse is drawn again when the device changes)
    let space: Space

    var body: some View {
        let color = browser.look(of: space).colors.first ?? space.color, tabs = browser.today(in: space)
        let sites = browser.visited(in: space, most: browser.favorites.isEmpty ? 8 : 4), closed = browser.closed(in: space).prefix(3)
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 12) {
                if tall != .compact { HomeHeader(theme: browser.theme(of: space)) }  // (a phone on its side has no room for it)
                if space.id == Browser.own.id { SpacesOffer() }
                if !browser.favorites.isEmpty { FavoritesGrid(space: space, color: color) }
                if !space.pinned.isEmpty {
                    heading("Pinned")
                    VStack(spacing: 0) {
                        ForEach(space.pinned) { NodeRow(node: $0, space: space, color: color) }
                    }
                    .padding(.vertical, 4)
                    .plate()
                }
                if !sites.isEmpty {
                    heading("Most Visited")
                    MostVisited(sites: sites, space: space, color: color)
                }
                if !tabs.isEmpty {
                    heading("Today")
                    TabGrid(tabs: tabs)
                }
                if !closed.isEmpty {
                    heading("Recently Closed")
                    RecentlyClosed(tabs: Array(closed), color: color)
                }
                if tabs.isEmpty && closed.isEmpty {
                    Text(sites.isEmpty && space.pinned.isEmpty && browser.favorites.isEmpty ? "Tap + to search or type an address. The sites you visit most will be here." : "Nothing open. Tap + to search or type an address.")
                        .font(.subheadline).foregroundStyle(.primary.opacity(0.75)).padding(.horizontal, 4).padding(.top, 8)
                }
            }
            .padding(.horizontal)
            .padding(.vertical, 8)
            .frame(maxWidth: 1000)
            .frame(maxWidth: .infinity)
        }
        .scrollEdgeEffectStyle(.soft, for: .all)
    }

    private func heading(_ text: LocalizedStringKey) -> some View {
        Text(text).font(.subheadline.weight(.semibold)).foregroundStyle(.primary.opacity(0.75)).padding(.top, 8).padding(.horizontal, 4)
            .accessibilityAddTraits(.isHeader)
    }
}

private struct FavoritesGrid: View {
    @Environment(Browser.self) private var browser
    let space: Space
    let color: String

    var body: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 72), spacing: 10)], spacing: 10) {
            ForEach(browser.favorites) { pin in
                let tab = browser.open(of: pin)
                Button { browser.open(pin, in: space.id) } label: {
                    VStack(spacing: 5) {
                        SiteTile(url: pin.url, color: color, size: 32)
                        Text(pin.label).font(.caption2).lineLimit(1).dynamicTypeSize(...DynamicTypeSize.xxLarge)
                    }
                    .padding(.horizontal, 6)
                    .frame(maxWidth: .infinity, minHeight: 68)
                    .plate(18, strong: tab != nil)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(pin.label)
                .accessibilityValue(tab == nil ? "" : "Open")
                .contextMenu { PinMenu(pin: pin, tab: tab) }
            }
        }
    }
}

private struct NodeRow: View {
    @Environment(Browser.self) private var browser
    let node: Node
    let space: Space
    let color: String
    var depth = 0

    var body: some View {
        switch node {
        case .tab(let pin): PinRow(pin: pin, space: space, color: color, depth: depth)
        case .folder(let folder):
            if let live = folder.live {
                row("dot.radiowaves.up.forward", folder.name,
                    "Live folder\(live["url"]?.string.map { " · " + siteHost($0) } ?? ""): fills itself in on your computer")
            } else {
                let open = browser.choices.folders.contains(folder.id)
                Button {
                    withAnimation(.snappy(duration: 0.25)) { browser.choices.folders.formSymmetricDifference([folder.id]) }
                } label: {
                    HStack {
                        row(open ? "folder.fill" : "folder", folder.name)
                        Image(systemName: "chevron.forward").font(.footnote.weight(.semibold)).foregroundStyle(.secondary)
                            .rotationEffect(.degrees(open ? 90 : 0)).padding(.trailing, 16)
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(folder.name)
                .accessibilityValue(open ? "Expanded" : "Collapsed")
                if open {
                    if folder.children.isEmpty { Text("Empty").font(.subheadline).foregroundStyle(.secondary).padding(.vertical, 8) }
                    ForEach(folder.children) { NodeRow(node: $0, space: space, color: color, depth: depth + 1) }
                }
            }
        }
    }

    private func row(_ symbol: String, _ name: String, _ detail: String? = nil) -> some View {
        HStack(spacing: 12) {
            Image(systemName: symbol).frame(width: 28).foregroundStyle(.tint)
            VStack(alignment: .leading, spacing: 2) {
                Text(name).lineLimit(1)
                if let detail { Text(detail).font(.caption).foregroundStyle(.secondary) }
            }
            Spacer(minLength: 0)
        }
        .padding(.leading, 12 + 20 * CGFloat(min(depth, 4)))
        .padding(.vertical, 6)
        .frame(minHeight: 48)
    }
}

/// A pinned tab. Open, it's where you left it, and can be closed: it stays pinned, and starts at its own page the next time.
private struct PinRow: View {
    @Environment(Browser.self) private var browser
    let pin: EclipseKit.Tab
    let space: Space
    let color: String
    let depth: Int

    var body: some View {
        let tab = browser.open(of: pin), away = tab.map { Suggest.key($0.url) != Suggest.key(pin.url) } ?? false
        HStack(spacing: 0) {
            Button { browser.open(pin, in: space.id) } label: {
                HStack(spacing: 12) {
                    SiteTile(url: pin.url, color: color, size: 28)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(pin.label).fontWeight(tab == nil ? .regular : .semibold).lineLimit(1)
                        Text(away && tab?.title.isEmpty == false ? tab!.title : siteHost(pin.url))
                            .font(.caption).foregroundStyle(.secondary).lineLimit(1)
                    }
                    Spacer(minLength: 0)
                }
                .padding(.leading, 12 + 20 * CGFloat(min(depth, 4)))
                .padding(.vertical, 6)
                .frame(minHeight: 48)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(pin.label)
            .accessibilityValue(tab == nil ? "" : "Open")
            if let tab {
                Button("Close \(pin.label)", systemImage: "xmark") { browser.close(tab) }
                    .labelStyle(.iconOnly).font(.footnote.weight(.semibold)).foregroundStyle(.secondary)
                    .frame(width: 48, height: 48).contentShape(Rectangle())
                    .buttonStyle(.plain)
            }
        }
        .contextMenu { PinMenu(pin: pin, tab: tab) }
    }
}

private struct PinMenu: View {
    @Environment(Browser.self) private var browser
    let pin: EclipseKit.Tab
    let tab: WebTab?

    var body: some View {
        if let tab {
            if Suggest.key(tab.url) != Suggest.key(pin.url) {
                Button("Back to Its Own Page", systemImage: "arrow.uturn.backward") {
                    tab.load(pin.url)
                    browser.show(tab)
                }
            }
            Button("Close", systemImage: "xmark") { browser.close(tab) }
            Divider()
        }
        TabMenu(tab: pin)
    }
}

struct TabMenu: View {
    let tab: EclipseKit.Tab
    @Environment(\.openURL) private var openURL

    var body: some View {
        if let url = URL(string: tab.url) {
            Button("Open in Safari", systemImage: "safari") { openURL(url) }
            Button("Copy Link", systemImage: "doc.on.doc") { UIPasteboard.general.url = url }
            ShareLink(item: url) { Label("Share…", systemImage: "square.and.arrow.up") }
        }
    }
}

/// A site's icon, or its letter on its Space's color, deepened until the white letter reads (as the Mac's tiles are).
struct SiteTile: View {
    @Environment(Browser.self) private var browser
    let url: String
    let color: String
    let size: CGFloat

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: size * 0.26)
        Group {
            if let icon = browser.icons.icon(url) {
                let whole = icon.size.width >= 96  // (made for a tile; a small one has room around it, or it's a blur)
                Image(uiImage: icon).resizable().interpolation(.high).scaledToFit()
                    .frame(width: size * (whole ? 1 : 0.64), height: size * (whole ? 1 : 0.64))
                    .frame(width: size, height: size)
                    .background(.white)
                    .clipShape(shape)
                    .overlay { shape.strokeBorder(.black.opacity(0.1), lineWidth: 0.5) }
            } else {
                Text(siteLetter(siteHost(url)))
                    .font(.system(size: size * 0.5, weight: .semibold, design: .rounded))
                    .foregroundStyle(.white)
                    .frame(width: size, height: size)
                    .background(Color(hex: color, readableUnderWhite: true).gradient, in: shape)
            }
        }
        .accessibilityHidden(true)
    }
}

/// A Space's look: its colors as a gradient, and what's over them, as the Mac draws it.
struct SpaceBackground: View {
    @Environment(Browser.self) private var browser
    @Environment(\.colorScheme) private var scheme  // (so it's drawn again when the device changes)
    @Environment(\.colorSchemeContrast) private var contrast
    let space: Space

    var body: some View {
        let theme = browser.theme(of: space)
        LinearGradient(colors: theme.stops.map(Color.init), startPoint: .topLeading, endPoint: UnitPoint(x: 0.6, y: 1))
            .overlay { if let texture = theme.texture { TextureView(texture: texture, amount: theme.amount, dark: theme.dark) } }
    }
}

extension Space {
    /// The Space's icon when it's an emoji (the Mac's line icons aren't on iOS).
    var title: String { emoji.map { "\($0) \(name)" } ?? name }
    var emoji: String? { icon.isEmpty || icon.hasPrefix("ph.") ? nil : icon }
}

extension Color {
    /// From "#rrggbb" (gray if it isn't one); `readableUnderWhite` deepens a pale color until white text reads.
    init(hex: String, readableUnderWhite: Bool = false) {
        let value = UInt32(hex.dropFirst(), radix: 16) ?? 0x6b7280
        var r = Double((value >> 16) & 0xff) / 255, g = Double((value >> 8) & 0xff) / 255, b = Double(value & 0xff) / 255
        if readableUnderWhite {
            func linear(_ c: Double) -> Double { c <= 0.03928 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4) }
            for _ in 0..<12 where 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b) > 0.32 {
                (r, g, b) = (r / 1.12, g / 1.12, b / 1.12)
            }
        }
        self.init(red: r, green: g, blue: b)
    }
}

extension Color {
    init(_ color: RGB) { self.init(red: color.red, green: color.green, blue: color.blue) }

    /// As "#rrggbb" (a color picked outside what that can say: the nearest).
    var hex: String {
        var (r, g, b, a) = (CGFloat.zero, CGFloat.zero, CGFloat.zero, CGFloat.zero)
        UIColor(self).getRed(&r, green: &g, blue: &b, alpha: &a)
        return RGB(r, g, b).hex
    }
}

// What a Space's page has besides its tabs: a greeting under an eclipse in its colors, the sites you visit most, what you
// closed last, and (until you've connected them, or put it away) a word about your computer's Spaces.

import EclipseKit
import SwiftUI

struct HomeHeader: View {
    @Environment(\.colorScheme) private var scheme
    let theme: Theme

    var body: some View {
        TimelineView(.everyMinute) { now in
            VStack(alignment: .leading, spacing: 2) {
                Text(Self.greeting(Calendar.current.component(.hour, from: now.date))).font(.largeTitle.bold()).minimumScaleFactor(0.6).lineLimit(1)
                    .accessibilityAddTraits(.isHeader)
                Text(now.date, format: .dateTime.weekday(.wide).month(.wide).day()).font(.headline.weight(.medium)).foregroundStyle(.primary.opacity(0.75))
            }
        }
        .frame(maxWidth: .infinity, minHeight: 104, alignment: .leading)
        .padding(.trailing, 104)
        .background(alignment: .trailing) { EclipseMark(theme: theme).frame(width: 220, height: 220).offset(x: 62).accessibilityHidden(true).allowsHitTesting(false) }
        .padding(.horizontal, 4)
    }

    static func greeting(_ hour: Int) -> LocalizedStringKey {
        switch hour {
        case 5..<12: "Good morning"
        case 12..<17: "Good afternoon"
        default: "Good evening"
        }
    }
}

/// A total eclipse, as the last of the sun goes: the moon in the Space's color, its light around it.
private struct EclipseMark: View {
    let theme: Theme

    var body: some View {
        Canvas { canvas, size in
            let middle = CGPoint(x: size.width / 2, y: size.height / 2), r = size.width * 0.19
            func disc(_ r: Double, _ at: CGPoint) -> Path { Path(ellipseIn: CGRect(x: at.x - r, y: at.y - r, width: 2 * r, height: 2 * r)) }
            let light = Color(theme.accent.mixed(.white, theme.dark ? 0.55 : 0.75)), deep = Color(theme.accent.mixed(RGB(hex: "#08080c")!, theme.dark ? 0.82 : 0.35))
            func glow(_ at: CGPoint, _ from: Double, _ to: Double, _ colors: [Color]) {
                canvas.fill(disc(to, at), with: .radialGradient(Gradient(colors: colors), center: at, startRadius: from, endRadius: to))
            }
            glow(middle, r * 0.9, r * 2.6, [light.opacity(0.6), light.opacity(0.16), light.opacity(0)])
            glow(middle, r * 0.95, r * 1.35, [.white.opacity(0.95), .white.opacity(0)])
            canvas.fill(disc(r, middle), with: .linearGradient(Gradient(colors: [deep, Color(theme.accent.mixed(RGB(hex: "#08080c")!, theme.dark ? 0.68 : 0.15))]),
                                                               startPoint: CGPoint(x: middle.x - r, y: middle.y - r), endPoint: CGPoint(x: middle.x + r, y: middle.y + r)))
            let last = CGPoint(x: middle.x - r * 0.71, y: middle.y - r * 0.71)  // (the last of the sun, at its edge)
            glow(last, 0, r * 0.75, [.white, .white.opacity(0.35), .white.opacity(0)])
            canvas.fill(disc(r * 0.13, last), with: .color(.white))
        }
    }
}

/// The plate the parts of a page are on.
extension View {
    func plate(_ radius: CGFloat = 22, strong: Bool = false) -> some View {
        background(.background.opacity(strong ? 0.9 : 0.55), in: RoundedRectangle(cornerRadius: radius))
    }
}

struct MostVisited: View {
    @Environment(Browser.self) private var browser
    let sites: [Site]
    let space: Space
    let color: String

    var body: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 72), spacing: 4)], spacing: 12) {
            ForEach(sites) { site in
                Button { browser.go(to: site, in: space) } label: {
                    VStack(spacing: 6) {
                        SiteTile(url: site.url, color: color, size: 48)
                        Text(site.name).font(.caption).lineLimit(1).dynamicTypeSize(...DynamicTypeSize.xxLarge)
                    }
                    .frame(maxWidth: .infinity)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(site.name)
                .contextMenu {
                    if let link = URL(string: site.url) { ShareLink(item: link) }
                    Button("Open in Private Tab", systemImage: "eyeglasses") { browser.open(site.url, privately: true) }
                    Button("Don't Show Here", systemImage: "eye.slash", role: .destructive) { withAnimation { _ = browser.choices.hiddenSites.insert(site.host) } }
                }
            }
        }
        .padding(.vertical, 14)
        .padding(.horizontal, 8)
        .plate()
    }
}

struct RecentlyClosed: View {
    @Environment(Browser.self) private var browser
    let tabs: [Browser.Saved.Tab]
    let color: String

    var body: some View {
        VStack(spacing: 0) {
            ForEach(tabs) { tab in
                let name = tab.title.isEmpty ? siteHost(tab.url) : tab.title
                Button { browser.reopen(tab) } label: {
                    HStack(spacing: 12) {
                        SiteTile(url: tab.url, color: color, size: 28)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(name).lineLimit(1)
                            Text(siteHost(tab.url)).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                        }
                        Spacer(minLength: 0)
                        Image(systemName: "arrow.uturn.backward").font(.footnote.weight(.semibold)).foregroundStyle(.secondary)
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 6)
                    .frame(minHeight: 48)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Reopen \(name)")
                .contextMenu { Button("Remove", systemImage: "trash", role: .destructive) { withAnimation { browser.forgetClosed(tab) } } }
            }
        }
        .padding(.vertical, 4)
        .plate()
    }
}

/// Before there are any Spaces: where they come from, or that they're on their way.
struct SpacesOffer: View {
    @Environment(Browser.self) private var browser
    @Environment(SyncStore.self) private var sync

    var body: some View {
        if sync.hasFolder || browser.choices.offersSpaces {
            HStack(spacing: 0) {
                Button { browser.sheet = .spaces } label: {
                    HStack(spacing: 14) {
                        Image(systemName: sync.hasFolder ? "icloud.and.arrow.down" : "rectangle.stack.fill").font(.title2).foregroundStyle(.tint).frame(width: 34)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(sync.hasFolder ? "No Spaces yet" : "Bring your Spaces").font(.headline)
                            Text(sync.hasFolder ? "Nothing has come from your computer so far." : "Your pinned tabs, Favorites and themes from Eclipse on your computer.")
                                .font(.subheadline).foregroundStyle(.primary.opacity(0.7))
                        }
                        Spacer(minLength: 0)
                    }
                    .padding(.leading, 14)
                    .padding(.vertical, 14)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("Spaces")
                if !sync.hasFolder {
                    Button("Not Now", systemImage: "xmark") { withAnimation { browser.choices.offersSpaces = false } }
                        .labelStyle(.iconOnly).font(.footnote.weight(.semibold)).foregroundStyle(.secondary)
                        .frame(width: 48, height: 48).contentShape(Rectangle())
                        .buttonStyle(.plain)
                }
            }
            .plate()
        }
    }
}

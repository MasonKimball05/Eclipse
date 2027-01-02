// Your tabs. With Spaces synced, a page for each (swipe between them, or tap its button), and the private tabs after the last.
// Without, Eclipse's own (Browser.own) is the only one.

import EclipseKit
import SwiftUI

struct TabsScreen: View {
    @Environment(Browser.self) private var browser
    @Environment(SyncStore.self) private var sync
    @State private var closing: [WebTab] = []
    @State private var closingAll = false
    @State private var swipe = Swipe()

    /// One page of the screen.
    enum Place: Hashable { case space(String), privately }

    /// How far along the pages you are, as you swipe: only the background looks at it.
    @MainActor @Observable final class Swipe { var at = 0.0 }

    var body: some View {
        @Bindable var browser = browser
        let spaces = browser.shown, here = browser.here, privately = browser.showingPrivate
        let tabs = privately ? browser.privates : here.map { browser.today(in: $0) } ?? browser.today
        NavigationStack {
            pages(spaces)
            .navigationTitle(privately ? "Private" : here?.title ?? "Today")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarBackgroundVisibility(.hidden, for: .navigationBar)  // (the Space's colors go on behind it)
            .toolbar {
                ToolbarItem(placement: .bottomBar) {
                    Button("Theme and Settings", systemImage: "paintpalette") { browser.sheet = .space }.disabled(here == nil)
                }
                NewTabItem(privately: privately)
                ToolbarItem(placement: .bottomBar) { menu(tabs, privately) }
            }
            .confirmationDialog("Close \(closing.count) Tabs?", isPresented: $closingAll) {
                Button("Close \(closing.count) Tabs", role: .destructive) { browser.closeAll(closing) }
            }
        }
    }

    private func pages(_ spaces: [Space]) -> some View {
        GeometryReader { around in
            ScrollView(.horizontal) {
                LazyHStack(spacing: 0) {
                    ForEach(spaces) { SpacePage(space: $0).page(around).id(Place.space($0.id)) }
                    PrivatePage(tabs: browser.privates).page(around).id(Place.privately)
                }
                .scrollTargetLayout()
            }
            .scrollTargetBehavior(.paging)
            .scrollPosition(id: place)
            .scrollIndicators(.hidden)
            .scrollEdgeEffectHidden(true, for: .all)  // (each page has its own: this one was a band across the top)
            .onScrollGeometryChange(for: Double.self) { $0.containerSize.width > 0 ? $0.contentOffset.x / $0.containerSize.width : 0 } action: { swipe.at = $1 }
            .ignoresSafeArea(.container, edges: .horizontal)
        }
        .background { Blend(spaces: spaces, swipe: swipe).ignoresSafeArea() }
        .safeAreaInset(edge: .top, spacing: 0) { if sync.problem != nil { problem } }
        .safeAreaInset(edge: .bottom, spacing: 0) { Switcher(spaces: spaces, place: place) }
    }

    private var place: Binding<Place?> {
        Binding { browser.here.map { .space($0.id) } ?? .privately } set: {
            guard let to = $0, to != self.place.wrappedValue else { return }
            switch to {
            case .space(let id):
                browser.showingPrivate = false
                if id != Browser.own.id { browser.space = id }
            case .privately: browser.showingPrivate = true
            }
        }
    }

    private var problem: some View {
        Button { browser.sheet = .spaces } label: {
            Label("Your Spaces can't be read. These are from before.", systemImage: "icloud.slash").font(.footnote).padding(.horizontal, 14).padding(.vertical, 8)
                .glassEffect(.regular.interactive())
        }
        .buttonStyle(.plain)
        .padding(.horizontal)
        .padding(.vertical, 4)
    }

    private func menu(_ tabs: [WebTab], _ privately: Bool) -> some View {
        Menu("More", systemImage: "ellipsis") {
            if !privately {
                Button("Reopen Closed Tab", systemImage: "arrow.uturn.backward") { browser.reopen() }.disabled(browser.closed.isEmpty)
            }
            Button("Close All Tabs", systemImage: "xmark.square", role: .destructive) {
                closing = tabs
                closingAll = true
            }
            .disabled(tabs.isEmpty)
            LibraryButtons()
        }
    }
}

private extension View {
    /// As wide as the screen, with what's on it clear of a phone's notch on its side. (Only as wide as what's clear, the next
    /// page looked in at the edge.)
    func page(_ around: GeometryProxy) -> some View {
        safeAreaPadding(.leading, around.safeAreaInsets.leading).safeAreaPadding(.trailing, around.safeAreaInsets.trailing)
            // (what scrolls up goes as it nears the title, not through it)
            .mask {
                VStack(spacing: 0) {
                    LinearGradient(stops: [.init(color: .clear, location: 0.88), .init(color: .black, location: 1)], startPoint: .top, endPoint: .bottom)
                        .frame(height: around.safeAreaInsets.top)
                    Color.black
                }
                .ignoresSafeArea()
            }
            .containerRelativeFrame(.horizontal)
    }
}

/// The Spaces' backgrounds, one melting into the next as you swipe.
private struct Blend: View {
    let spaces: [Space]
    let swipe: TabsScreen.Swipe

    var body: some View {
        let at = min(max(swipe.at, 0), Double(spaces.count)), low = Int(at)
        ZStack {
            one(low)
            if at > Double(low) { one(low + 1).opacity(at - Double(low)) }
        }
    }

    @ViewBuilder private func one(_ i: Int) -> some View {
        if spaces.indices.contains(i) { SpaceBackground(space: spaces[i]).id(spaces[i].id) } else { PrivateBackground() }
    }
}

/// A button for each Space (its emoji, or a dot of its color), and the private tabs', the one you're on lit.
private struct Switcher: View {
    @Environment(Browser.self) private var browser
    let spaces: [Space]
    @Binding var place: TabsScreen.Place?

    var body: some View {
        ViewThatFits(in: .horizontal) {
            row
            ScrollViewReader { scroll in
                ScrollView(.horizontal) { row }
                    .scrollIndicators(.hidden)
                    .onChange(of: place, initial: true) { withAnimation { scroll.scrollTo(place) } }
            }
        }
        .glassEffect()
        .clipShape(Capsule())
        .padding(.horizontal)
        .padding(.vertical, 6)
        .sensoryFeedback(.selection, trigger: place)
    }

    private var row: some View {
        HStack(spacing: 2) {
            ForEach(spaces) { space in
                button(.space(space.id), space.name) {
                    if space.id == Browser.own.id {
                        Image(systemName: "house.fill").font(.system(size: 15))
                    } else if let emoji = space.emoji {
                        Text(emoji).font(.system(size: 18))
                    } else {
                        Circle().fill(Color(hex: browser.look(of: space).colors.first ?? space.color)).frame(width: 13, height: 13)
                            .overlay { Circle().strokeBorder(.primary.opacity(0.25), lineWidth: 0.5) }  // (a white one, on white)
                    }
                }
            }
            button(.privately, "Private") { Image(systemName: "eyeglasses").font(.system(size: 15)) }
        }
        .padding(.horizontal, 4)
    }

    private func button(_ to: TabsScreen.Place, _ name: String, @ViewBuilder _ face: () -> some View) -> some View {
        let on = place == to
        return Button { withAnimation(.snappy) { place = to } } label: {
            face()
                .frame(width: 44, height: 36)
                .background(on ? AnyShapeStyle(.primary.opacity(0.14)) : AnyShapeStyle(.clear), in: Capsule())
                .opacity(on ? 1 : 0.65)
                .frame(height: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .id(Optional(to))
        .accessibilityLabel(name)
        .accessibilityAddTraits(on ? .isSelected : [])
    }
}

/// The private tabs, and nothing else.
private struct PrivatePage: View {
    let tabs: [WebTab]

    var body: some View {
        ScrollView { TabGrid(tabs: tabs).padding(.horizontal).padding(.vertical, 8) }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .scrollEdgeEffectStyle(.soft, for: .all)
            .overlay {
                if tabs.isEmpty {
                    ContentUnavailableView("No Private Tabs", systemImage: "eyeglasses",
                                           description: Text("Eclipse keeps no history, cookies or addresses from private tabs. Sites, and whoever runs your network, can still see you visit."))
                }
            }
    }
}

/// Behind them: night, whatever your Spaces look like.
private struct PrivateBackground: View {
    var body: some View {
        LinearGradient(colors: [Color(hex: "#26232f"), Color(hex: "#0e0d13")], startPoint: .top, endPoint: .bottom)
            .overlay { TextureView(texture: .stars, amount: 0.25, dark: true) }
    }
}

struct TabGrid: View {
    @Environment(Browser.self) private var browser
    let tabs: [WebTab]

    var body: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 150, maximum: 240), spacing: 16)], spacing: 20) {
            ForEach(tabs) { TabCard(tab: $0, on: $0 === browser.current) }
        }
        .animation(.snappy, value: tabs.map(\.id))
    }
}

private struct TabCard: View {
    @Environment(Browser.self) private var browser
    let tab: WebTab
    let on: Bool

    private var color: String { browser.color(of: tab) }

    var body: some View {
        Button { browser.show(tab) } label: {
            VStack(spacing: 0) {
                HStack(spacing: 8) {
                    SiteTile(url: tab.url, color: color, size: 22)
                    Text(tab.label).font(.footnote.weight(.medium)).lineLimit(1)
                    Spacer(minLength: 30)  // (its close button's)
                }
                .padding(.leading, 10)
                .frame(minHeight: 44)
                Color(uiColor: .secondarySystemGroupedBackground)
                    .aspectRatio(0.95, contentMode: .fit)
                    .overlay(alignment: .top) {
                        if let picture = tab.picture { Image(uiImage: picture).resizable().scaledToFill() }
                    }
                    .overlay { if tab.picture == nil { SiteTile(url: tab.url, color: color, size: 52) } }
                    .clipped()
            }
            .background(.background.opacity(0.8))
            .clipShape(shape)
            .overlay { shape.strokeBorder(on ? AnyShapeStyle(.tint) : AnyShapeStyle(.primary.opacity(0.08)), lineWidth: on ? 2.5 : 1) }
            .shadow(color: .black.opacity(0.12), radius: 8, y: 3)
            .contentShape(shape)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(tab.label)
        .accessibilityAddTraits(on ? [.isButton, .isSelected] : .isButton)
        .overlay(alignment: .topTrailing) {
            Button("Close \(tab.label)", systemImage: "xmark") { browser.close(tab) }
                .labelStyle(.iconOnly)
                .font(.caption.bold())
                .foregroundStyle(.secondary)
                .frame(width: 44, height: 44)
                .contentShape(Rectangle())
                .buttonStyle(.plain)
        }
        .contextMenu {
            if let link = tab.link {
                ShareLink(item: link)
                Button("Copy Link", systemImage: "doc.on.doc") { UIPasteboard.general.url = link }
            }
            if let space = browser.space(of: tab), browser.shown.count > 1 {
                Menu("Move to", systemImage: "rectangle.stack") {
                    ForEach(browser.shown.filter { $0.id != space.id }) { to in Button(to.title) { browser.move(tab, to: to.id) } }
                }
            }
            Button("Close Tab", systemImage: "xmark", role: .destructive) { browser.close(tab) }
        }
    }

    private var shape: RoundedRectangle { RoundedRectangle(cornerRadius: 20) }
}

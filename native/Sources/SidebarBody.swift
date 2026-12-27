// The sidebar's Space part, drawn by SwiftUI inside the Qt window (Embedded.swift): each Space's name, its pinned
// tabs and folders, the divider with Tidy and Clear, New Tab and its Today tabs. The rest of the sidebar (the
// navigation buttons, the address pill, Favorites, the cards and the bottom bar) stays Qt's. Python keeps the
// tabs and does what's asked (browser/sidebar_native.py): this only draws them and says what was done.
//
// The Spaces are pages of a paging scroll view: a two-finger swipe moves them with your fingers and lands with the
// system's spring, and a switch from elsewhere (⌃2, the switcher) is the same scroll, animated, so the frames come
// from the system's compositor at the display's own rate. A swipe that lands on another Space says so ("swiped"),
// once the scroll has come to rest: the view's position turns to the next Space as soon as it's halfway over, and
// the window's change of Space (its colors, its page: 40 ms and more of Python) done then stopped the scroll mid-swipe.
//
// State: "spaces": [{id, name, emoji, icon, profile, profile_tip, hint, tidy {label, enabled, tip}, clear, pinned:
// [node], today: [node]}], "current", "go" (a counter: animate to "current" when it changes), "selected_id" (the
// tab you're on: scrolled into view when it changes), "colors" {text, accent, accent_text, hover, selected: [r, g,
// b, a]}, and pictures as "icons_add" {key: base64 PNG}. A node is a tab {id, kind: "tab", title, icon, away, dim,
// fresh, badge, audio ("playing", "muted"), selected, marked, insplit, close ("close", "unload", "" for none), tip,
// label, hint (VoiceOver's)} or a folder {id, kind: "folder", name, icon, count, expanded, fixed (a Live Folder's
// own), locked (nothing's dropped in), size, tip, children}.
// A Space also has its "constellations": [{id, name, sign_name, progress, short, count, stars: [[x, y, size]], lines: [[a,
// b]]}] (a row each: browser/constellations.py); inside one, there's one page only, with "room": the same, and {back (its
// Space's name), keys, lit}, in place of the Space's name.
// "drop_test" (the tests'): {ids, x, y, width, height} drops tabs at a point as a drag would, with "hover_only" holds
// one there, or without ids, says where every drop spot is (SidebarDrops). "dragging": the tab being carried.

import AppKit
import SwiftUI
import UniformTypeIdentifiers

/// Settings → Appearance → Tab size (Python's "tab_scale"): every tab and folder row's height, title and icon, times
/// this. Set from the page's state as the body draws, before its rows (SidebarShared carries it, so they draw again).
nonisolated(unsafe) private var rowScale: CGFloat = 1
private var rowHeight: CGFloat { (34 * rowScale).rounded() }
private var rowIcon: CGFloat { (16 * rowScale).rounded() }
private func rowFont(_ size: CGFloat) -> CGFloat { (size * rowScale).rounded() }
/// A row's highlight, short of its row above and below: two side by side (the tab you're on, the one under the pointer)
/// have a gap between them. The row itself is still rowHeight, with no dead strip between rows to click or drop on.
private let rowInset: CGFloat = 1.5
private let indent: CGFloat = 16
/// The room above and below an open folder's card. (A tab dropped in it goes to the row nearest: SidebarDrops.spot)
private let cardGap: CGFloat = 3

private func rgba(_ value: Any?) -> Color {
    let v = (value as? [NSNumber] ?? []).map(\.doubleValue)
    guard v.count == 4 else { return .primary }
    return Color(.sRGB, red: v[0], green: v[1], blue: v[2], opacity: v[3])
}

/// What the rows need of the Space's look.
struct SidebarLook: Equatable {
    let text: Color
    let accent: Color
    let accentText: Color
    let hover: Color
    let selected: Color
    let contrast: Bool

    init(_ json: JSON) {
        text = rgba(json["text"])
        accent = rgba(json["accent"])
        accentText = rgba(json["accent_text"])
        hover = rgba(json["hover"])
        selected = rgba(json["selected"])
        contrast = json.flag("contrast")
    }

    /// The text's color, fainter: but for who's asked for more contrast, words nearly as strong as the rest (theme.py's
    /// ink) and lines to be seen (its line).
    func ink(_ alpha: Double) -> Color { text.opacity(contrast && alpha >= 0.4 && alpha < 1 ? max(alpha, 0.88) : alpha) }
    func line(_ alpha: Double) -> Color { text.opacity(contrast ? max(alpha, 0.5) : alpha) }
}

/// What every row draws from besides its own node, handed down as values. The rows hold the model only to tell Python
/// what's done on them: watching it, one tab's title changing drew every row of every Space again (11 ms of it, for a
/// page in the background counting its messages). Each is compared instead (SameNode), and drawn when it's changed.
struct SidebarShared: Equatable {
    let compact: Bool
    let nameAtTop: Bool  // (the Space's name is beside the traffic lights: not over its tabs too)
    let dragging: String
    let marked: [String]
    let pictures: Int  // (how many there are: one that's come, the rows look for theirs again)
    let scale: Double  // (the tab size: changed, every row's drawn again)

    @MainActor init(_ model: PageModel) {
        scale = (model.state["tab_scale"] as? NSNumber)?.doubleValue ?? 1
        rowScale = CGFloat(scale)
        compact = model.bool("compact")
        nameAtTop = model.bool("name_at_top")
        dragging = model.string("dragging")
        marked = model.state["marked"] as? [String] ?? []
        pictures = model.images.count
    }
}

/// Whether two nodes (or Spaces) are the same, all they hold included: Python numbers each, and gives it a new number
/// whenever anything in it changes (sidebar_native.py's _numbered). One without a number is never the same.
private func sameNode(_ a: JSON, _ b: JSON) -> Bool {
    guard let one = a.int("rev"), let other = b.int("rev") else { return false }
    return one == other && a.str("id") == b.str("id")
}

@available(macOS 14, *)
struct SidebarBodyView: View {
    @ObservedObject var model: PageModel
    @State private var current: String?
    @State private var going = false  // (a switch from Python under way: its scroll isn't a swipe)
    @StateObject private var settling = Settling()  // (when a swipe's done with: said then)
    @State private var leash = FingerLeash()  // (a hard swipe's fingers drag the Spaces most of one over, no further)
    @State private var chosen = SwipeChoice()  // (the Space a swipe chose as your fingers left: OneSpaceAtATime)
    // Where the scroll is and whether it's moving: kept out of the view's state, read when wanted. As state, they
    // changed every frame of a swipe, every change ran this view's body again, and with it every Space's list and
    // row (their dictionaries can't be compared to tell nothing had changed): a stall as a swipe began and stopped,
    // and work on every frame between
    @State private var track = ScrollTrack()
    @State private var pointer = ListPointer()  // (not watched here: only the × of the tab you're on is drawn for it)
    @State private var headingFor: String?  // (the Space a swipe's been said to be on its way to)
    @StateObject private var meter = FrameMeter()  // (the benchmark's: frames counted while a switch is measured)

    private var spaces: [JSON] { model.state["spaces"] as? [JSON] ?? [] }
    private var look: SidebarLook { SidebarLook(model.state["colors"] as? JSON ?? [:]) }

    var body: some View {
        let shared = SidebarShared(model)
        ScrollView(.horizontal) {
            LazyHStack(spacing: 0) {
                ForEach(Array(spaces.enumerated()), id: \.element.spaceId) { _, space in
                    SpaceList(space: space, look: (space["colors"] as? JSON).map(SidebarLook.init) ?? look, model: model,
                              shared: shared, selectedId: model.string("selected_id"))
                        .equatable()
                        .containerRelativeFrame(.horizontal)
                        .id(Optional(space.spaceId))
                }
            }
            .scrollTargetLayout()
            .background(ScrollViewProbe { leash.scrollView = $0 })
        }
        .scrollTargetBehavior(OneSpaceAtATime(chosen: chosen))
        .scrollPosition(id: $current)
        .scrollIndicators(.never)
        .scrollClipDisabled(false)
        .coordinateSpace(.named("sidebarBody"))
        .background(MeterView(meter: meter).frame(width: 1, height: 1))
        .environmentObject(pointer)
        .onHover { pointer.inside = $0 }
        .onAppear {
            current = model.string("current")
            settling.onTouch = { [track] in track.landing = false }  // (fingers on it again: not done with after all)
            settling.start()
            leash.start()
        }
        .onDisappear { meter.stop(); settling.stop(); leash.stop() }
        .onChange(of: model.state["go"] as? Int) { _ in
            let target = model.string("current")
            settling.cancel()  // (a switch from Python has the last word over a swipe not yet told)
            track.landing = false
            guard target != current else { return }
            if let seconds = (model.state["measure"] as? NSNumber)?.doubleValue {  // (tests/live/test_spaces_benchmark.py)
                meter.measure(for: seconds) { ticks, started in
                    model.act("bench", ["first_ms": ((ticks.first ?? started) - started) * 1000,
                                        "frames_ms": zip(ticks.dropFirst(), ticks).map { ($0 - $1) * 1000 },
                                        "took_ms": ((ticks.last ?? started) - started) * 1000])
                }
            }
            if model.bool("animate", true) {
                going = true
                withAnimation(.smooth(duration: 0.3)) { current = target } completion: { going = false }
            } else {
                current = target
            }
        }
        .onChange(of: current) { now in
            if #unavailable(macOS 15), let now, let page = spaces.firstIndex(where: { $0.spaceId == now }) {
                moved(to: Double(page))  // (no scroll geometry: the scroll position's id, which can lag)
            }
        }
        .modifier(AtRest(moving: { [track, model] now in
                             track.moving = now
                             if now { track.unhover() }  // (the row the pointer was on: no longer pointed at)
                             model.act("moving", ["on": now])  // (Python holds its changes till it stops)
                         }, position: { now in moved(to: now) }, touched: { here in chosen.from = here.rounded() },
                             stopped: { if settling.waiting { settling.poke(after: Settling.restWait) } }) { page in
            // A switch from Python come to rest: on its Space (switches interrupting each other could leave it on
            // another, the window on one Space and the sidebar showing the next, and `going` set for good)
            going = false
            chosen.from = Double(page)  // (where the next swipe starts)
            let target = model.string("current")
            guard spaces.indices.contains(page), spaces[page].spaceId != target,
                  spaces.contains(where: { $0.spaceId == target }) else { return }
            current = nil  // (then the Space: set straight to it, it may already think it's there)
            DispatchQueue.main.async { current = target }
        })
        .onChange(of: settling.settled) { _ in landed() }
        .onChange(of: model.string("dragging").isEmpty) { idle in
            // (the button's up, as Python sees it: however the drag ended, the room it opened closes)
            if idle { SidebarDrops.of(model.id).ended() }
        }
        .onChange(of: model.state["drop_test"] as? JSON != nil) { _ in
            // (tests/live: a tab dropped at a point, as a drag would, and where every drop spot is)
            guard let test = model.state["drop_test"] as? JSON else { return }
            let point = CGPoint(x: (test["x"] as? NSNumber)?.doubleValue ?? 0, y: (test["y"] as? NSNumber)?.doubleValue ?? 0)
            let bounds = CGRect(x: 0, y: 0, width: (test["width"] as? NSNumber)?.doubleValue ?? 10_000,
                                height: (test["height"] as? NSNumber)?.doubleValue ?? 10_000)
            if let path = test["path"] as? [[NSNumber]], let ids = test["ids"] as? String {
                // (a whole drag, as macOS sends it, through the sidebar view's own handlers: Embedded.swift)
                let points = path.map { CGPoint(x: $0[0].doubleValue, y: $0[1].doubleValue) }
                // ("stale": the drag pasteboard still holding the drag before's tab, as a quick drop could read it)
                if test["stale"] is String { SidebarDrops.of(model.id).carrying = ids }
                let pasted = test["stale"] as? String ?? ids
                let result = (EmbeddedView.views[model.id]?.host as? DragTesting)?.testDrag(points, ids: pasted)
                model.act("drop_test", result ?? ["error": "no sidebar view"])
            } else if test["ghosts"] as? Bool == true {
                // (another Space's spots left where it last showed, over this one's: none of them should take a drop)
                SidebarDrops.of(model.id).haunt { section in
                    { _, ids in
                        model.act("move", ["id": ids, "space": "ghost", "section": section, "index": 0])
                        return true
                    }
                }
                model.act("drop_test", ["ghosts": true])
            } else if test["room"] as? Bool == true {  // (where the rows part, if they do)
                let drops = SidebarDrops.of(model.id)
                var answer: [String: Any] = drops.room.map { ["y": $0.y, "depth": $0.depth] } ?? ["y": -1]
                answer["home"] = drops.home ?? ""  // (or the carried tab's own row, lit up)
                model.act("drop_test", answer)
            } else if test["hover_only"] as? Bool == true {  // (held over a spot: no drop)
                model.act("drop_test", ["over": SidebarDrops.of(model.id).over(point, in: bounds)])
            } else if let ids = test["ids"] as? String {
                let over = SidebarDrops.of(model.id).over(point, in: bounds)
                let dropped = SidebarDrops.of(model.id).drop(point, in: bounds, ids: ids)
                model.act("drop_test", ["over": over, "dropped": dropped])
            } else {
                model.act("drop_test", ["spots": SidebarDrops.of(model.id).places.mapValues {
                    [$0.minX, $0.minY, $0.width, $0.height]
                }])
            }
        }
        .environment(\.sidebarTrack, track)
        .environment(\.sidebarDrops, SidebarDrops.of(model.id))
        .onAppear { SidebarDrops.of(model.id).space = model.string("current") }
        .onReceive(model.$state) { state in
            // (rows taken away: their spots go too. A row not drawn again since it last changed isn't always told it's
            // gone, and its spot, where the row was, took drops meant for what's there now)
            SidebarDrops.of(model.id).keep(rows: Self.rowKeys(state["spaces"] as? [JSON] ?? []))
        }
        .onChange(of: model.string("current")) { now in SidebarDrops.of(model.id).space = now }
    }

    /// The drop spots of every row there is ("row <space> <id>"): tabs and folders, in folders that are open.
    static func rowKeys(_ spaces: [JSON]) -> Set<String> {
        var keys = Set<String>()
        func add(_ nodes: [JSON], _ space: String) {
            for node in nodes {
                keys.insert("row \(space) \(node.str("id"))")
                add(node.list("children"), space)
            }
        }
        for space in spaces { add(space.list("pinned") + space.list("today"), space.spaceId) }
        return keys
    }

    /// The scroll's moved (every frame of it): where the next swipe's measured from, landed if it's on its way in,
    /// and where it's heading.
    private func moved(to now: Double) {
        let was = track.position
        track.position = now
        chosen.position = now
        // (the window's colors follow it, part way between the Spaces it's between: Python paints them)
        if abs(now - was) > 0.0005 { model.act("scrolled", ["at": now]) }
        if track.landing { landed() }
        heading()
    }

    /// A swipe more than halfway to another Space: said, so its tab starts loading before it's there.
    private func heading() {
        let index = Int(track.position.rounded())
        guard settling.waiting, spaces.indices.contains(index) else { return }
        let id = spaces[index].spaceId
        guard id != model.string("current"), id != headingFor else { return }
        headingFor = id
        model.act("heading", ["id": id])
    }

    /// A swipe done with (Settling): told where it's come to rest. Read from the scroll's own offset, not the scroll
    /// position's id or its phases, neither of which is always told of a swipe: the id was left on the Space before
    /// till something redrew the sidebar (a page open in a tab, say: the window changed Space seconds late, or with
    /// nothing to redraw it, not at all), and the phase could say it was at rest a few points into a swipe.
    private func landed() {
        going = false  // (it's your fingers' scroll: a switch from Python it interrupted has given way)
        let position = track.position
        let page = position.rounded()
        let heading = chosen.page.flatMap { ProcessInfo.processInfo.systemUptime - chosen.at < SwipeChoice.lasts ? $0 : nil }
        guard abs(position - page) < 0.02, heading.map({ $0 == CGFloat(page) }) ?? true else {
            // (or passing another Space on its way to the one the swipe chose: said there, the window went to the one
            // passed, and pulled the sidebar back from the one it was going to)
            // Its spring's still taking it into place: told the moment it's there (waiting another moment and
            // looking again had it told up to a quarter of a second after it had arrived)
            track.landing = true
            return settling.poke()  // (and looked at again in a moment, should it stop just short)
        }
        track.landing = false
        settling.waiting = false
        chosen.from = Double(page)  // (where the next swipe starts, should its fingers going down not be told)
        headingFor = nil
        let index = Int(page)
        guard spaces.indices.contains(index) else { return }
        let id = spaces[index].spaceId
        guard id != model.string("current") else { return }
        model.merge(["current": id])  // (so a refresh before Python answers doesn't scroll it back)
        if current != id { current = id }
        model.act("swiped", ["id": id])
    }
}

/// When a swipe is done with: the scroll at rest and no more scrolling from the trackpad for a moment, so swiping
/// across several Spaces quickly, the window changes Space once, at the end (its change and fade, done after each
/// one, stalled the next). AppKit reports every live scroll of any scroll view in the app (not an animation's): each
/// from your fingers puts it off again. Their momentum doesn't: a trackpad's runs on a second or more after a flick,
/// long after the Space has snapped into place, and waiting it out had the window change Space seconds late.
@MainActor
private final class Settling: ObservableObject {
    @Published private(set) var settled = 0
    var waiting = false
    private var task: Task<Void, Never>?
    private var observers: [NSObjectProtocol] = []
    var onTouch: () -> Void = {}  // (a scroll from your fingers: said. Published, it redrew the sidebar on every one)
    private let quiet: UInt64 = 150_000_000
    /// After the Spaces have come to rest, before the window's told: a moment, for the next of several quick swipes to
    /// begin (it carries on, and the window changes once, at the end). Told at once, each of them stopped the next,
    /// now the glide has them there in a quarter of a second
    static let restWait: UInt64 = 120_000_000

    func start() {
        guard observers.isEmpty else { return }
        for name in [NSScrollView.willStartLiveScrollNotification, NSScrollView.didLiveScrollNotification,
                     NSScrollView.didEndLiveScrollNotification] {
            observers.append(NotificationCenter.default.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated {
                    if let event = NSApp.currentEvent, event.type == .scrollWheel, !event.momentumPhase.isEmpty {
                        return
                    }
                    self?.waiting = true
                    self?.onTouch()
                    self?.poke()
                }
            })
        }
    }

    func stop() {
        observers.forEach(NotificationCenter.default.removeObserver)
        observers = []
        cancel()
    }

    /// Wait a moment (again) before it's settled: `after` nanoseconds, the quiet moment if not given. (0: the
    /// Spaces have stopped, a swipe's done with now. Waited for the moment after the last scroll from the fingers,
    /// only told late of it, the window changed Space up to two seconds after the sidebar)
    func poke(after: UInt64? = nil) {
        task?.cancel()
        task = Task { @MainActor [weak self, quiet] in
            try? await Task.sleep(nanoseconds: after ?? quiet)
            if !Task.isCancelled { self?.settled += 1 }
        }
    }

    func cancel() {
        waiting = false
        task?.cancel()
    }
}

/// `moving` while the scroll is (fingers on it, or its spring still settling), `position` the Space it's scrolled to
/// (from its offset), and `animated` with the page an animated switch came to rest on, on macOS 15 and later.
private struct AtRest: ViewModifier {
    let moving: (Bool) -> Void
    let position: (Double) -> Void
    var touched: (Double) -> Void = { _ in }  // (fingers down on the trackpad: where the Spaces are scrolled to then)
    var stopped: () -> Void = {}  // (the Spaces at rest again, however they moved)
    let animated: (Int) -> Void

    func body(content: Content) -> some View {
        if #available(macOS 15, *) {
            content
                .onScrollGeometryChange(for: Double.self) { geometry in
                    geometry.containerSize.width > 0 ? geometry.contentOffset.x / geometry.containerSize.width : 0
                } action: { _, now in
                    position(now)
                }
                .onScrollPhaseChange { old, phase, context in
                    if (phase != .idle) != (old != .idle) { moving(phase != .idle) }
                    let width = context.geometry.containerSize.width
                    if phase == .interacting, old != .interacting, width > 0 {
                        touched(context.geometry.contentOffset.x / width)
                    }
                    if phase == .idle, old != .idle {
                        stopped()
                    }
                    if old == .animating, phase == .idle, width > 0 {
                        animated(Int((context.geometry.contentOffset.x / width).rounded()))
                    }
                }
        } else {
            content
        }
    }
}

/// Paging, a Space at a time: on a Mac, the system's paging let a quick swipe's momentum carry it past the next Space
/// to the one after. Wherever the swipe would have ended, it lands on the next Space over (or back where it started,
/// for a swipe that hardly went anywhere).
///
/// It's asked as your fingers leave the trackpad, and asked again as the momentum after ends, with the scroll mid-way
/// as its "original target" (0.3 of the way from the Space two over, say): measured from there, a hard flick now and
/// then landed two Spaces over. So what was chosen as your fingers left stands.
@available(macOS 14, *)
private struct OneSpaceAtATime: ScrollTargetBehavior {
    let chosen: SwipeChoice

    func updateTarget(_ target: inout ScrollTarget, context: TargetContext) {
        let width = context.containerSize.width
        guard width > 0 else { return }
        // The glide after a swipe (FingerLeash) has brought it onto its Space and is ending the swipe there: that
        // stands. (Measured from where the swipe before began, with a second begun before the first had landed, it
        // went somewhere else: two Spaces, or back)
        if let page = MainActor.assumeIsolated({ FingerLeash.endingOn }) {
            target.rect.origin.x = page * width
            chosen.page = page
            chosen.at = ProcessInfo.processInfo.systemUptime
            chosen.from = Double(page)
            return
        }
        let isMomentum: Bool? = MainActor.assumeIsolated {
            guard let event = NSApp?.currentEvent, event.type == .scrollWheel else { return nil }
            return !event.momentumPhase.isEmpty  // (phases are only a scroll's to ask: another event's raise)
        }
        // A switch from Python (a click, a shortcut), not a swipe: its own Space, however far. (Asked at every step
        // of its animation, it was held to a Space at a time and taken for a swipe's choice)
        guard let momentum = isMomentum else { return }
        let now = ProcessInfo.processInfo.systemUptime
        if momentum, let page = chosen.page, now - chosen.at < SwipeChoice.lasts {
            target.rect.origin.x = page * width
            return
        }
        // From the Space your fingers went down on (mid-way through a swipe before, the one it was nearest), or where
        // it last came to rest, if that wasn't told. Not the "original target", which is only the last target asked
        // for: Space 0 on a launch on Space 1, say, and a hard swipe measured from there was a Space short, then
        // pulled back one. Nor where it is now, rounded: a swipe's fingers take it past halfway
        var start = CGFloat(chosen.from ?? chosen.position.rounded())
        if abs(CGFloat(chosen.position) - start) > 1, let page = chosen.page, now - chosen.at < SwipeChoice.lasts {
            start = page  // (more than a Space from there: swipes in a row, the fingers not said to go down again)
        }
        let travel = target.rect.minX - start * width
        let step: CGFloat = abs(travel) >= width * 0.3 ? (travel > 0 ? 1 : -1) : 0
        let last = max(0, (context.contentSize.width / width).rounded() - 1)
        target.rect.origin.x = min(max(start + step, 0), last) * width
        if !momentum {
            chosen.page = target.rect.origin.x / width
            chosen.at = now
        }
    }
}

/// A swipe across the Spaces, Arc's way: the Spaces go just as your fingers do, a whole Space at most (and a little
/// give past it), and as they let go, glide on at the speed they were going and settle on the Space the swipe chose,
/// on a spring, at the display's own rate. The trackpad's momentum after is dropped: the swipe's chosen its Space.
///
/// Before, they followed your fingers for half a Space, then eased towards three quarters and stopped there, and the
/// system's paging glided the rest: in a quick swipe, the Spaces stood still for a moment under fingers still going, then
/// crept the last quarter at a twentieth of their speed. It felt like the swipe slowing down.
@available(macOS 14, *)
@MainActor
final class FingerLeash {
    static let give: CGFloat = 0.08  // (of a Space: how far past a whole Space your fingers can pull, against them)
    static let spring: Double = 0.022  // (how quickly the glide settles: per millisecond. About a quarter of a second)
    static let back: Double = 0.03  // (and springing back from the give past a Space: quicker, as it's not far)
    static let flick: Double = 0.3  // (points a millisecond: as quick as this as they let go goes on to the next Space…)
    static let flickAtLeast: CGFloat = 0.06  // (…once it's gone this far that way, of a Space: a twitch as fingers lift,
    //                                           quick but going nowhere, took the Spaces one further)
    static var endingOn: CGFloat?  // (the Space a glide's ending a swipe on, while it does: OneSpaceAtATime keeps to it)
    static var composited = true  // (the glide drawn by Core Animation: Glide.composite)

    /// How far fingers that have gone `fingers` move the Spaces: just as far, to a whole Space, then a little more,
    /// pulling against them.
    static func shown(_ fingers: CGFloat, width: CGFloat) -> CGFloat {
        let free = width, give = Self.give * width
        let along = abs(fingers)
        let moved = along <= free ? along : free + give * tanh((along - free) / give)
        return fingers < 0 ? -moved : moved
    }
    weak var scrollView: NSScrollView? {
        didSet {
            guard let scrollView else { return }
            Self.leashes[ObjectIdentifier(scrollView)] = Weak(self)
            Self.intercept(type(of: scrollView))
        }
    }
    private var active = false
    private var fingers: CGFloat = 0  // (how far your fingers have gone this swipe, in points)
    private var shown: CGFloat = 0  // (and how far they've been let move the Spaces)
    private var dragging = false
    private var sideways = false  // (this swipe went sideways: its momentum's dropped)
    private var startOffset: CGFloat = 0  // (where the Spaces were as your fingers went down)
    private var velocity: Double = 0  // (how fast your fingers were moving the Spaces, points a millisecond: + is on)
    private var lastAt: CFTimeInterval?
    private var glide: Glide?

    func start() { active = true }
    func stop() { active = false }

    // Scrolls are taken at the scroll view itself: in Eclipse they don't all go through the app's event queue (a
    // monitor there dropped them, and the Spaces moved anyway), but every one goes through its scrollWheel(with:)
    private final class Weak {
        weak var leash: FingerLeash?
        init(_ leash: FingerLeash) { self.leash = leash }
    }
    private static var leashes: [ObjectIdentifier: Weak] = [:]
    private static var intercepted: Set<ObjectIdentifier> = []
    private typealias Original = @convention(c) (AnyObject, Selector, NSEvent) -> Void
    private static var originals: [ObjectIdentifier: Original] = [:]  // (each scroll view kind's own scrollWheel)

    private static func intercept(_ kind: AnyClass) {
        guard intercepted.insert(ObjectIdentifier(kind)).inserted else { return }
        let selector = #selector(NSResponder.scrollWheel(with:))
        guard let method = class_getInstanceMethod(kind, selector) else { return }
        let original = unsafeBitCast(method_getImplementation(method), to: Original.self)
        originals[ObjectIdentifier(kind)] = original
        let replacement: @convention(block) (AnyObject, NSEvent) -> Void = { view, event in
            let leash = MainActor.assumeIsolated { leashes[ObjectIdentifier(view)]?.leash }
            guard let leash else { return original(view, selector, event) }
            if let let_through = MainActor.assumeIsolated({ leash.leash(event) }) {
                original(view, selector, let_through)
            }
        }
        class_replaceMethod(kind, selector, imp_implementationWithBlock(replacement), method_getTypeEncoding(method))
    }

    /// The scroll to give the scroll view in place of `event`: itself, a shorter one, or none.
    private func leash(_ event: NSEvent) -> NSEvent? {
        guard active, let view = scrollView else { return event }
        if !event.momentumPhase.isEmpty {
            // A sideways swipe's momentum: it's chosen its Space, and is on its way there. Let through, the momentum
            // kept pushing the Spaces about as they went, and had the Space asked for again and again: a stutter as
            // your fingers let go. (An up-and-down scroll's, in a Space's tabs, is its own)
            guard sideways, abs(event.scrollingDeltaX) >= abs(event.scrollingDeltaY) else { return event }
            return nil
        }
        guard !event.phase.isEmpty else { return event }
        let width = view.contentView.bounds.width
        guard width > 0 else { return event }
        if event.phase.contains(.began) || event.phase.contains(.mayBegin) {
            glide?.stop()  // (fingers down again mid-glide: they have it, from where it is)
            glide = nil
            fingers = 0
            shown = 0
            dragging = true
            sideways = false
            startOffset = view.contentView.bounds.origin.x
            velocity = 0
            lastAt = nil
        }
        if event.phase.contains(.ended) || event.phase.contains(.cancelled) {
            dragging = false
            // Sideways: glided onto its Space here, the ending held till it's there (so nothing's left for the system's
            // own paging to do, at its own pace)
            if sideways, event.phase.contains(.ended), startGlide(view, ending: event) { return nil }
            return event
        }
        let dx = event.scrollingDeltaX
        guard dragging, dx != 0, abs(dx) >= abs(event.scrollingDeltaY) else { return event }
        sideways = true
        // Counted here, not read from the scroll view: its offset's told late, the same for several scrolls in a row,
        // and measured against that, the Spaces were pushed back against your fingers at the limit
        fingers += dx
        let now = Self.shown(fingers, width: width)
        let allowed = now - shown
        shown = now
        // (how fast: the Spaces' own movement, smoothed over the last few scrolls; content moves against the fingers. By
        // the clock as each comes, not the event's own time, which not every scroll has)
        let at = CACurrentMediaTime()
        if let lastAt, at - lastAt > 0.001 {
            let instant = Double(-allowed) / ((at - lastAt) * 1000)
            velocity = velocity * 0.4 + instant * 0.6
        }
        lastAt = at
        if abs(allowed - dx) < 0.01 { return event }
        if abs(allowed) < 0.05, !event.phase.contains(.began) { return nil }
        return Self.scaled(event, by: allowed / dx)
    }

    /// The Space a swipe let go of here goes to: the next one over if your fingers were still going that way quickly
    /// enough, or had brought it most of a third of the way; else back where it started.
    private func chosen(at offset: CGFloat, width: CGFloat, last: CGFloat) -> CGFloat {
        let start = (startOffset / width).rounded()
        let travel = offset / width - start
        var page = start
        let way: CGFloat = velocity > 0 ? 1 : -1
        if abs(velocity) >= Self.flick, travel * way >= Self.flickAtLeast {
            page = start + way
        } else if abs(velocity) >= Self.flick, travel * way < -Self.flickAtLeast {
            page = start  // (pulling back as they let go: back where it was)
        } else if abs(travel) >= 0.3 {
            page = start + (travel > 0 ? 1 : -1)
        }
        return min(max(page, 0), last)
    }

    private func startGlide(_ view: NSScrollView, ending: NSEvent) -> Bool {
        guard let original = Self.originals[ObjectIdentifier(type(of: view))] else { return false }
        let width = view.contentView.bounds.width
        let content = view.documentView?.frame.width ?? 0
        guard width > 0, content > width else { return false }
        let last = (content / width).rounded() - 1
        let offset = view.contentView.bounds.origin.x
        let target = chosen(at: offset, width: width, last: last) * width
        let glide = Glide(view: view, ending: ending, original: original, from: offset, to: target, speed: velocity,
                          page: target / width)
        self.glide = glide
        glide.start()
        return true
    }

    /// The glide after your fingers let go: a spring from where the Spaces are, at the speed they were going, onto
    /// the Space chosen, given to the scroll view as more of the same swipe; then the swipe's ending, once there.
    @MainActor
    private final class Glide: NSObject {
        private weak var view: NSScrollView?
        private let ending: NSEvent
        private let original: Original
        private let target: CGFloat
        private let page: CGFloat
        private let x0: Double  // (how far from its Space it starts: + is past it)
        private let v0: Double
        private var started: CFTimeInterval = 0
        private var link: CADisplayLink?
        private var backup: Timer?  // (a window covered over gets no display link ticks: the glide finished anyway)
        private var lastTick: CFTimeInterval = 0
        private var owed: Double = 0  // (the part of a point not moved yet: scrolls move whole points)
        private var done = false

        init(view: NSScrollView, ending: NSEvent, original: Original, from: CGFloat, to target: CGFloat, speed: Double,
             page: CGFloat) {
            self.view = view
            self.ending = ending
            self.original = original
            self.target = target
            self.page = page
            let x0 = Double(from - target)
            self.x0 = x0
            // Its speed as your fingers let go, toward its Space, but not so quick it flies far past it. Away from it
            // (fingers pulling into the give past a Space), none: it springs straight back. (Carried on away, it went
            // further out first, and seemed to stop there)
            if speed * -x0 > 0 {
                let toward = min(abs(speed), FingerLeash.spring * 2.2 * abs(x0) + 0.6)
                self.v0 = speed >= 0 ? toward : -toward
            } else {
                self.v0 = 0
            }
        }

        func start() {
            guard let view else { return finish() }
            if composite(view) { return }
            started = CACurrentMediaTime() - 1.0 / 120  // (a frame's worth at once: no pause as your fingers let go)
            let link = view.displayLink(target: self, selector: #selector(tick(_:)))
            if let range = Frames.range { link.preferredFrameRateRange = range }
            link.add(to: .main, forMode: .common)
            self.link = link
            let backup = Timer(timeInterval: 1.0 / 60, repeats: true) { [weak self] _ in
                MainActor.assumeIsolated {
                    guard let self, !self.done, CACurrentMediaTime() - self.lastTick > 0.025 else { return }
                    self.step()
                }
            }
            RunLoop.main.add(backup, forMode: .common)
            self.backup = backup
            tick(link)
        }

        /// The glide drawn by Core Animation, as Arc's is: the scroll put on its Space at once (the window told at once
        /// too, its work done while it glides), and the clip view's layer sprung there from where it was, in the system's
        /// render server. Frame by frame from the main thread, as before, any moment Python or Qt held it (a page, the
        /// window's colors, other apps keeping the Mac busy) was a frame the glide never drew: it stuck, then jumped.
        private func composite(_ view: NSScrollView) -> Bool {
            let clip = view.contentView
            guard FingerLeash.composited, let layer = clip.layer, abs(x0) >= 0.5 else { return false }
            let from = clip.bounds.origin.x
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            clip.scroll(to: NSPoint(x: target, y: clip.bounds.origin.y))  // (straight there: a scroll sent was taken later)
            view.reflectScrolledClipView(clip)
            finish()
            let landed = clip.bounds.origin.x
            CATransaction.commit()
            guard abs(landed - target) < 1, let model = layer.presentation()?.bounds ?? Optional(layer.bounds),
                  abs(layer.bounds.origin.x - landed) < 1 else {
                return true  // (somewhere else: on it, unanimated, rather than a glide to the wrong place)
            }
            var start = model
            start.origin.x = from
            let spring = CASpringAnimation(keyPath: "bounds")
            // (per second; ECLIPSE_GLIDE_SLOWER: slowed down, for a test that pictures it from another program)
            let slower = getenv("ECLIPSE_GLIDE_SLOWER").flatMap { Double(String(cString: $0)) } ?? 1
            let w = (v0 == 0 ? FingerLeash.back : FingerLeash.spring) * 1000 / max(slower, 1)
            spring.mass = 1
            spring.stiffness = w * w
            spring.damping = 2 * w  // (critically damped: on it, at most a touch past)
            // (its speed as your fingers let go, toward its Space, as a share of the way there each second)
            spring.initialVelocity = x0 == 0 ? 0 : -v0 * 1000 / x0
            spring.fromValue = NSValue(rect: start)
            spring.toValue = NSValue(rect: layer.bounds)
            spring.duration = min(spring.settlingDuration, 0.9 * max(slower, 1))
            spring.isRemovedOnCompletion = true
            if let range = Frames.range { spring.preferredFrameRateRange = range }
            layer.add(spring, forKey: Self.key)
            CATransaction.flush()  // (to the render server now: not at the end of this turn of the main thread, however long)
            animating = layer
            return true
        }
        static let key = "eclipse.glide"
        private weak var animating: CALayer?

        /// Fingers down again mid-glide: the Spaces stay where they're shown, and the fingers have them from there.
        private func catchComposited() {
            guard let layer = animating, layer.animation(forKey: Self.key) != nil, let view else { return }
            let shown = layer.presentation()?.bounds.origin.x ?? layer.bounds.origin.x
            layer.removeAnimation(forKey: Self.key)
            animating = nil
            let clip = view.contentView
            clip.scroll(to: NSPoint(x: shown, y: clip.bounds.origin.y))
            view.reflectScrolledClipView(clip)
        }

        func stop() {
            catchComposited()
            link?.invalidate()
            link = nil
            backup?.invalidate()
            backup = nil
            done = true
        }

        @objc private func tick(_ link: CADisplayLink) {
            step()
        }

        private func step() {
            guard !done, let view else { return stop() }
            lastTick = CACurrentMediaTime()
            let t = (CACurrentMediaTime() - started) * 1000
            var x: Double, v: Double
            if v0 == 0 {
                // Springing back from the give past a Space (or a nudge back where it was): quickest at once, easing in
                // to it. (From rest, on the spring, it seemed to stick out there a moment first)
                let w = FingerLeash.back
                x = x0 * exp(-w * t)
                v = -w * x
            } else {
                let w = FingerLeash.spring
                let decay = exp(-w * t)
                x = (x0 + (v0 + w * x0) * t) * decay  // (critically damped: on it, at most a little past)
                v = (v0 - w * (v0 + w * x0) * t) * decay
            }
            let width = Double(view.contentView.bounds.width)
            if x * x0 < 0 { x = max(-0.03 * width, min(0.03 * width, x)) }  // (past it: a touch, no more)
            let arrived = (abs(x) < 0.4 && abs(v) < 0.04) || t > 900
            let wanted = Double(target) + (arrived ? 0 : x)
            owed += wanted - Double(view.contentView.bounds.origin.x)
            let move = owed.rounded()
            owed -= move
            if move != 0 { send(move: move, phase: 2) }  // (changed: more of the swipe)
            if arrived {
                stop()
                finish()
            }
        }

        private func finish() {
            guard let view else { return }
            done = true
            FingerLeash.endingOn = page  // (the paging asked as it ends keeps to this Space)
            send(move: 0, phase: 4, from: ending)  // (ended: the swipe's own, there now)
            FingerLeash.endingOn = nil
            _ = view
        }

        private func send(move: Double, phase: Int64, from template: NSEvent? = nil) {
            guard let view, let source = (template ?? ending).cgEvent else { return }
            let dx = -move  // (content moves against the fingers)
            guard let fresh = CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 2, wheel1: 0,
                                      wheel2: Int32(dx), wheel3: 0) else { return }
            fresh.location = source.location
            fresh.flags = source.flags
            for raw: UInt32 in [88, 91, 92] {  // (continuous, the windows it's for)
                if let field = CGEventField(rawValue: raw) {
                    fresh.setIntegerValueField(field, value: source.getIntegerValueField(field))
                }
            }
            if let field = CGEventField(rawValue: 99) { fresh.setIntegerValueField(field, value: phase) }
            if let field = CGEventField(rawValue: 123) { fresh.setIntegerValueField(field, value: 0) }
            fresh.setIntegerValueField(.scrollWheelEventPointDeltaAxis1, value: 0)
            fresh.setIntegerValueField(.scrollWheelEventPointDeltaAxis2, value: Int64(dx))
            fresh.setDoubleValueField(.scrollWheelEventFixedPtDeltaAxis1, value: 0)
            fresh.setDoubleValueField(.scrollWheelEventFixedPtDeltaAxis2, value: dx / 10)
            guard let event = NSEvent(cgEvent: fresh) else { return }
            original(view, #selector(NSResponder.scrollWheel(with:)), event)
        }
    }

    /// The same scroll, its sideways part `factor` as far: a new one, not a copy (a trackpad's scroll carries its
    /// fingers' own movement too, and a copy with smaller numbers still scrolled the whole way).
    static func scaled(_ event: NSEvent, by factor: CGFloat) -> NSEvent {
        guard let source = event.cgEvent else { return event }
        // (in points: the fixed-point fields are lines, a tenth as much)
        let dx = Double(source.getIntegerValueField(.scrollWheelEventPointDeltaAxis2)) * factor
        let dy = Double(source.getIntegerValueField(.scrollWheelEventPointDeltaAxis1))
        let lines = source.getDoubleValueField(.scrollWheelEventFixedPtDeltaAxis2) * factor
        let linesY = source.getDoubleValueField(.scrollWheelEventFixedPtDeltaAxis1)
        guard let fresh = CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 2,
                                  wheel1: Int32(dy.rounded()), wheel2: Int32(dx.rounded()), wheel3: 0) else { return event }
        fresh.location = source.location
        fresh.flags = source.flags
        fresh.timestamp = source.timestamp
        for raw: UInt32 in [88, 99, 123, 91, 92] {  // (continuous, its phase, momentum's phase, the windows it's for)
            if let field = CGEventField(rawValue: raw) {
                fresh.setIntegerValueField(field, value: source.getIntegerValueField(field))
            }
        }
        fresh.setIntegerValueField(.scrollWheelEventPointDeltaAxis1, value: Int64(dy.rounded()))
        fresh.setIntegerValueField(.scrollWheelEventPointDeltaAxis2, value: Int64(dx.rounded()))
        fresh.setDoubleValueField(.scrollWheelEventFixedPtDeltaAxis1, value: linesY)
        fresh.setDoubleValueField(.scrollWheelEventFixedPtDeltaAxis2, value: lines)
        guard let made = NSEvent(cgEvent: fresh) else { return event }
        return made
    }
}

/// Where the tab you're on is drawn, in its list's view (SpaceList's pill).
private struct SelectedRowFrame: PreferenceKey {
    static let defaultValue: CGRect? = nil
    static func reduce(value: inout CGRect?, nextValue: () -> CGRect?) { value = nextValue() ?? value }
}

/// A list's own scroll view, held (not watched) for going back to where it was scrolled, and where the tab you're on is
/// in it: that changes with every frame of a scroll, and as state it drew the whole list again each time.
final class ScrollBox {
    weak var view: NSScrollView?
    var selected: CGRect?
    var height: CGFloat = 0

    /// Which way the tab you're on is: -1 above, 1 below, 0 in sight (or not known).
    var edge: Int {
        guard let frame = selected, height > 0 else { return 0 }
        if frame.maxY < 10 { return -1 }
        if frame.minY > height - 16 { return 1 }  // (under the fade at the bottom counts as out of sight)
        return 0
    }
}

/// Hands over the scroll view it's inside, once it's in one.
private struct ScrollViewProbe: NSViewRepresentable {
    let found: (NSScrollView) -> Void

    func makeNSView(context: Context) -> NSView { Probe(found: found) }
    func updateNSView(_ view: NSView, context: Context) {}

    final class Probe: NSView {
        let found: (NSScrollView) -> Void
        init(found: @escaping (NSScrollView) -> Void) {
            self.found = found
            super.init(frame: .zero)
        }
        required init?(coder: NSCoder) { nil }
        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            if let scroll = enclosingScrollView { found(scroll) }
        }
        override func hitTest(_ point: NSPoint) -> NSView? { nil }  // (never in the way of a click)
    }
}

/// What a swipe chose as your fingers left the trackpad, kept for its momentum, and where the Spaces are scrolled to
/// (OneSpaceAtATime).
final class SwipeChoice {
    static let lasts: TimeInterval = 3  // (a trackpad's momentum runs a second or two: after that it's no swipe's)
    var page: CGFloat?
    var at: TimeInterval = 0
    var position = 0.0  // (the Spaces' scroll, in Spaces, as it is: kept up to date by the sidebar)
    var from: Double?  // (the Space your fingers last went down on, or the sidebar last came to rest on)
}

/// The Spaces' scroll, as it is: kept out of the views' state, so a swipe redraws nothing it needn't. Rows read
/// `moving` as the pointer comes onto them (none lights up or opens a preview as the Spaces pass under it), and the
/// one pointed at leaves `unhover` to be put out when a swipe begins.
@MainActor
final class ScrollTrack {
    var position = 0.0  // (which Space it's scrolled to, from its offset: 1.5 is halfway to the second)
    var moving = false
    var landing = false  // (a swipe done with, its spring still taking it into place: told once it's there)
    var unhovered: (() -> Void)?

    func unhover() {
        let done = unhovered
        unhovered = nil
        done?()
    }
}

private struct SidebarTrackKey: EnvironmentKey {
    @MainActor static let defaultValue = ScrollTrack()
}

extension EnvironmentValues {
    /// The Spaces' scroll: rows don't light up or open previews as the Spaces pass under the pointer.
    var sidebarTrack: ScrollTrack {
        get { self[SidebarTrackKey.self] }
        set { self[SidebarTrackKey.self] = newValue }
    }
}

private extension Dictionary where Key == String, Value == Any {
    var spaceId: String { str("id") }
}

@available(macOS 14, *)
private struct SpaceList: View, Equatable {
    let space: JSON
    let look: SidebarLook
    let model: PageModel  // (not watched: see SidebarShared)
    let shared: SidebarShared
    let selectedId: String

    nonisolated static func == (a: SpaceList, b: SpaceList) -> Bool {
        sameNode(a.space, b.space) && a.look == b.look && a.shared == b.shared && a.selectedId == b.selectedId
    }

    // The tab you're on, scrolled out of sight: a pill at that edge points to it, as Dia's does. Clicked, the list
    // goes to it; clicked again, back to where you'd scrolled.
    @State private var offEdge = 0  // (ScrollBox.edge, when it changes)
    @State private var jumpedFrom: CGFloat? = nil
    @State private var arrived = false  // (gone to it, and it's in sight: the pill now goes back)
    @State private var scroller = ScrollBox()

    private func measured(height: CGFloat) {
        scroller.height = height
        if offEdge != scroller.edge { offEdge = scroller.edge }
    }

    private func node(_ id: String, in nodes: [JSON]) -> JSON? {
        for node in nodes {
            if node.str("id") == id { return node }
            if let found = self.node(id, in: node.list("children")) { return found }
        }
        return nil
    }

    @ViewBuilder private func jumpPill(_ proxy: ScrollViewProxy) -> some View {
        let edge = offEdge
        if !shared.compact, !selectedId.isEmpty, edge != 0 || (jumpedFrom != nil && arrived) {
            let tab = node(selectedId, in: space.list("pinned") + space.list("today"))
            Button {
                if let back = jumpedFrom, edge == 0, arrived, let clip = scroller.view?.contentView {
                    jumpedFrom = nil
                    arrived = false
                    NSAnimationContext.runAnimationGroup { context in
                        context.duration = 0.25
                        clip.animator().setBoundsOrigin(NSPoint(x: clip.bounds.origin.x, y: back))
                    }
                } else {
                    jumpedFrom = scroller.view?.contentView.bounds.origin.y
                    arrived = false
                    withAnimation(.smooth(duration: 0.25)) { proxy.scrollTo(selectedId, anchor: .center) }
                }
            } label: {
                HStack(spacing: 5) {
                    if let picture = tab.flatMap({ model.images[$0.str("icon")] }) {
                        Image(nsImage: picture).resizable().frame(width: 14, height: 14)
                    }
                    // (to the tab, or once there, back the way you came)
                    Image(systemName: edge == 0 ? "arrow.uturn.backward" : edge < 0 ? "arrow.up" : "arrow.down")
                        .font(.system(size: 10, weight: .semibold))
                        .foregroundStyle(look.ink(0.75))
                }
                .padding(.horizontal, 10).padding(.vertical, 5)
                .background(.ultraThinMaterial, in: Capsule())
                .overlay(Capsule().strokeBorder(look.line(0.12), lineWidth: 1))
                .contentShape(Capsule())
            }
            .buttonStyle(.plain)
            .help(edge == 0 ? "Back to where you were" : "Go to the tab you're on"
                  + (tab.map { ": " + ($0.str("label").isEmpty ? $0.str("title") : $0.str("label")) } ?? ""))
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: edge > 0 ? .bottom : .top)
            .padding(.vertical, edge > 0 ? 18 : 4)
            .transition(.opacity.combined(with: .scale(scale: 0.9)))
        }
    }

    var body: some View {
        let pinned = space.list("pinned"), today = space.list("today")
        ScrollViewReader { proxy in
            ScrollView(.vertical) {
                LazyVStack(alignment: .leading, spacing: 0) {
                    if let room = space["room"] as? JSON {
                        RoomHeader(room: room, look: look, model: model, compact: shared.compact, space: space.spaceId)
                            .equatable()
                    } else if !shared.nameAtTop { header }
                    ForEach(space.list("constellations"), id: \.nodeId) { one in
                        ConstellationRow(one: one, look: look, model: model, compact: shared.compact, scale: shared.scale)
                            .equatable()
                            .modifier(DropAway(model: model, look: look, space: space.spaceId, into: one.str("id")))
                            .transition(.opacity.combined(with: .move(edge: .leading)))
                    }
                    if space.flag("new_constellation") {
                        NewTabRow(look: look, model: model, compact: shared.compact, scale: shared.scale, constellation: true)
                    }
                    if pinned.isEmpty, !space.str("hint").isEmpty {
                        Text(space.str("hint"))
                            .font(.system(size: 12))
                            .foregroundStyle(look.ink(0.5))
                            .frame(maxWidth: .infinity, minHeight: rowHeight)
                            .modifier(DropAt(model: model, look: look, space: space.str("id"), place: "hint",
                                             section: "pinned", index: 0))
                    }
                    ForEach(Array(pinned.enumerated()), id: \.element.nodeId) { index, node in
                        NodeView(node: node, depth: 0, section: "pinned", index: index, parent: nil, locked: false,
                                 look: look, model: model, shared: shared, space: space.str("id"))
                            .equatable()
                            .transition(.opacity.combined(with: .move(edge: .leading)))
                    }
                    // The divider and New Tab are one place to drop: first in Today, the room under New Tab (on its own
                    // the divider was the end of Pinned, a thin strip right under the last pinned tab where a tab
                    // dragged out of Pinned landed back where it was, the room it opened pushing New Tab down)
                    VStack(alignment: .leading, spacing: 0) {
                        divider()
                        NewTabRow(look: look, model: model, compact: shared.compact, scale: shared.scale)
                    }
                    .modifier(DropAt(model: model, look: look, space: space.str("id"), place: "new tab",
                                     section: "today", index: 0, below: true))
                    ForEach(Array(today.enumerated()), id: \.element.nodeId) { index, node in
                        NodeView(node: node, depth: 0, section: "today", index: index, parent: nil, locked: false,
                                 look: look, model: model, shared: shared, space: space.str("id"))
                            .equatable()
                            // (closed, it fades where it is as the rows under it come up: going down, it crossed them)
                            .transition(.asymmetric(insertion: .opacity.combined(with: .move(edge: .top)),
                                                    removal: .opacity.combined(with: .scale(scale: 0.96))))
                    }
                    Color.clear.frame(height: 40)  // (room to drop a tab at the end of Today)
                        .contentShape(Rectangle())
                        .modifier(DropAt(model: model, look: look, space: space.str("id"), place: "end",
                                         section: "today", index: today.count))
                }
                .padding(.top, 2)
                .background(ScrollViewProbe { scroller.view = $0 })
                // Rows grow in and shrink out, folders open and close, Clear sweeps Today away (as Qt's do)
                .animation(.snappy(duration: 0.22), value: structure(space.list("constellations") + pinned + today))
            }
            .scrollIndicators(.automatic)
            .coordinateSpace(.named("spaceList"))
            .background(GeometryReader { g in
                Color.clear.onAppear { measured(height: g.size.height) }
                    .onChange(of: g.size.height) { measured(height: $0) }
            })
            .onPreferenceChange(SelectedRowFrame.self) { frame in
                // (a row far out of sight isn't kept by the list, and says nothing: where it was last stands)
                guard let frame else { return }
                scroller.selected = frame
                let edge = scroller.edge
                if offEdge != edge { offEdge = edge }
                guard jumpedFrom != nil else { return }
                if edge == 0 {
                    if !arrived { arrived = true }
                } else if arrived {  // (scrolled away by hand after going there: it points to the tab again)
                    jumpedFrom = nil
                    arrived = false
                }
            }
            .mask {  // (the list fades out at the bottom, as Qt's ListFade)
                VStack(spacing: 0) {
                    Color.black
                    LinearGradient(colors: [.black, .clear], startPoint: .top, endPoint: .bottom).frame(height: 14)
                }
            }
            .onAppear {
                // (its tab already in view as it slides in: scrolled there once you'd landed, the list jumped)
                let remembered = space.str("selected")
                if !remembered.isEmpty { proxy.scrollTo(remembered) }
            }
            .overlay { jumpPill(proxy) }
            .animation(.easeOut(duration: 0.15), value: offEdge)
            .onChange(of: selectedId) { id in
                scroller.selected = nil
                offEdge = 0
                jumpedFrom = nil
                arrived = false
                // A tab you switch to that's out of sight comes into view (only on switching, as Qt's)
                guard !id.isEmpty, space.str("id") == model.string("current") else { return }
                withAnimation(.smooth(duration: 0.25)) { proxy.scrollTo(id) }
            }
        }
    }

    /// What's in the list and which folders are open: what an animation follows (not titles or icons changing).
    private func structure(_ nodes: [JSON]) -> [String] {
        nodes.flatMap { node in
            [node.str("id") + (node.flag("expanded") ? "+" : "")] + structure(node.list("children"))
        }
    }

    private var header: some View {
        Button {
            model.act("space_title")
        } label: {
            HStack(spacing: 6) {
                if let icon = model.images[space.str("icon")] {
                    Image(nsImage: icon).resizable().frame(width: 16, height: 16)
                } else if !space.str("emoji").isEmpty {
                    Text(space.str("emoji")).font(.system(size: 14))
                }
                if !shared.compact {
                    Text(space.str("name")).font(.system(size: 13, weight: .semibold)).foregroundStyle(look.text)
                }
                if !space.str("profile").isEmpty && !shared.compact {
                    Text(space.str("profile"))
                        .font(.system(size: 10, weight: .semibold))
                        .foregroundStyle(look.ink(0.6))
                        .padding(.horizontal, 5).padding(.vertical, 1)
                        .background(look.ink(0.1), in: Capsule())
                        .help(space.str("profile_tip"))
                }
            }
            .padding(.horizontal, 8).padding(.vertical, 5)
            .frame(maxWidth: shared.compact ? .infinity : nil)
            .contentShape(Rectangle())
        }
        .buttonStyle(HoverButtonStyle(look: look))
        .help("Your Spaces (right-click to edit this one)")
        .overlay(RightClick { model.act("space_edit") } middle: {})  // (as Qt's)
        .padding(.bottom, 4)
    }

    /// The line between Pinned and Today, with Tidy and Clear; a tab dropped on it goes at the end of Pinned.
    private func divider() -> some View {
        HStack(spacing: 4) {
            Rectangle().fill(look.line(0.10)).frame(height: 1)
            let tidy = space["tidy"] as? JSON ?? [:]
            if !tidy.str("label").isEmpty {
                Button(tidy.str("label")) { model.act("tidy") }
                    .buttonStyle(SmallButtonStyle(look: look))
                    .disabled(!tidy.flag("enabled", true))
                    .help(tidy.str("tip"))
            }
            if space.flag("clear") {
                Button("↓ Clear") { model.act("clear") }.accessibilityLabel("Clear Today's Tabs")
                    .buttonStyle(SmallButtonStyle(look: look))
                    .help("Archive all of today's tabs in this Space")
            }
            // (room for them kept whether or not they show: shown only on the Space you're on, they came as a swipe
            // landed, and every row under them moved down)
            // (its own size, taking no width: squeezed to none instead, its words stood a letter to a line, a tall gap)
            Button("↓ Clear") {}.buttonStyle(SmallButtonStyle(look: look)).fixedSize().hidden().frame(width: 0).accessibilityHidden(true)
        }
        .padding(.leading, 6).padding(.top, 8).padding(.bottom, 2)
        .contentShape(Rectangle())
    }
}

private extension Dictionary where Key == String, Value == Any {
    var nodeId: String { str("id") }
}

@available(macOS 14, *)
private struct NodeView: View, Equatable {
    let node: JSON
    let depth: Int
    let section: String
    let index: Int
    let parent: String?
    let locked: Bool  // (its folder's a Live Folder's: nothing's dropped beside it)
    let look: SidebarLook
    let model: PageModel  // (not watched: see SidebarShared)
    let shared: SidebarShared
    let space: String
    var outer: FolderPlace? = nil  // (the folder it's in, where that is)
    var last = false  // (the last in its folder)

    nonisolated static func == (a: NodeView, b: NodeView) -> Bool {
        sameNode(a.node, b.node) && a.index == b.index && a.depth == b.depth && a.section == b.section
            && a.parent == b.parent && a.locked == b.locked && a.look == b.look && a.shared == b.shared
            && a.space == b.space && a.outer == b.outer && a.last == b.last
    }

    /// Being dragged (it, or the picked tabs it's one of): faded where it was, so it isn't in two places at once.
    private var carried: Bool {
        let dragging = shared.dragging, id = node.str("id")
        guard !dragging.isEmpty else { return false }
        return id == dragging || (shared.marked.contains(dragging) && shared.marked.contains(id))
    }

    /// An open folder at the top of its list, with tabs in it, is drawn as a card around them (as Qt's).
    private var card: Bool {
        depth == 0 && node.flag("expanded") && !node.list("children").isEmpty && !shared.compact
    }

    private var folderCard: some View {
        let shape = RoundedRectangle(cornerRadius: 11, style: .continuous)
        return shape.fill(look.ink(0.05))
            .overlay(shape.strokeBorder(look.line(0.09), lineWidth: 1))
            .allowsHitTesting(false)
    }

    var body: some View {
        if node.str("kind") == "folder" {
            VStack(alignment: .leading, spacing: 0) {
                FolderRow(folder: node, depth: depth, look: look, model: model, compact: shared.compact,
                          scale: shared.scale)
                    .opacity(carried ? 0.35 : 1)
                    .modifier(RowDrop(model: model, look: look, id: node.str("id"), space: space, section: section,
                                      index: index, parent: parent, depth: depth, locked: locked, folder: node,
                                      outer: outer, last: last && !node.flag("expanded")))
                if node.flag("expanded") {
                    let children = node.list("children")
                    ForEach(Array(children.enumerated()), id: \.element.nodeId) { i, child in
                        NodeView(node: child, depth: depth + 1, section: section, index: i, parent: node.str("id"),
                                 locked: node.flag("locked"), look: look, model: model, shared: shared, space: space,
                                 outer: FolderPlace(parent: parent, index: index, depth: depth),
                                 last: i == children.count - 1)
                            .equatable()
                            .transition(.opacity.combined(with: .move(edge: .top)))
                    }
                }
            }
            .background { if card { folderCard } }  // (an open folder: one card holding it and its tabs, as Dia's)
            .modifier(FolderClip())  // (its tabs slide out from under it as it opens)
            .padding(.vertical, card ? cardGap : 0)  // (two open folders, one above the other, don't touch)
            .animation(.snappy(duration: 0.22), value: card)
        } else {
            TabRow(tab: node, depth: depth, look: look, model: model, compact: shared.compact,
                   dragging: !shared.dragging.isEmpty, scale: shared.scale)
                .opacity(carried ? 0.35 : 1)
                .animation(.easeOut(duration: 0.15), value: carried)
                .id(node.str("id"))  // (scrolled to when it's the tab you switch to)
                .background {  // (where the tab you're on is in the list's view: out of it, a pill points to it)
                    if node.flag("selected") {
                        GeometryReader { g in
                            Color.clear.preference(key: SelectedRowFrame.self, value: g.frame(in: .named("spaceList")))
                        }
                    }
                }
                .modifier(RowDrop(model: model, look: look, id: node.str("id"), space: space, section: section,
                                  index: index, parent: parent, depth: depth, locked: locked, folder: nil,
                                  outer: outer, last: last))
        }
    }
}

/// Where a folder is: the folder it's in (nil, at the top of its section), its place there, and how deep it is.
struct FolderPlace: Equatable {
    let parent: String?
    let index: Int
    let depth: Int
}

/// Where a dragged tab would go, as Qt's sidebar decides: the top half of a row is before it, the bottom half after
/// (or first inside an open folder), and the middle third of a folder row is into it, at its end.
private enum DropMark: Equatable {
    case above
    case below(depth: Int)
    case into
}

private var dropGap: CGFloat { rowHeight }  // (the room the rows make for a dragged tab)

/// The room the rows make for a dragged tab: where it'll go, shown faintly.
private struct DropRoom: View {
    let look: SidebarLook
    let depth: Int

    var body: some View {
        RoundedRectangle(cornerRadius: 9, style: .continuous)
            .fill(look.ink(0.08))
            .frame(height: dropGap - 4)
            .padding(.vertical, 2)
            .padding(.leading, CGFloat(depth) * indent)
            .transition(.opacity)
    }
}

private struct RowDrop: ViewModifier {
    let model: PageModel
    let look: SidebarLook
    let id: String
    let space: String
    let section: String
    let index: Int
    let parent: String?
    let depth: Int
    let locked: Bool
    let folder: JSON?
    var outer: FolderPlace? = nil  // (the folder it's in, where that is: the last row in it can drop after it)
    var last = false  // (the last row in its folder)
    @Environment(\.sidebarDrops) private var drops
    @State private var into = false  // (a tab held over its middle: dropped into it, outlined)
    @State private var opening: Task<Void, Never>?  // (a closed folder held over a moment: it opens)

    func body(content: Content) -> some View {
        let into = $into
        content
            .overlay {
                if self.into {
                    RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(look.ink(0.7), lineWidth: 1.5)
                        .padding(.horizontal, 1).padding(.vertical, rowInset)
                }
            }
            .modifier(DropSpotPlace(key: "row \(space) \(id)", look: look, spot: DropSpot(
                section: section,
                over: { at in
                    // (over the tab being carried, faded where it was, or just before or after it, nothing would
                    // change: its own row lights up, rather than room being made beside it)
                    if let own = stays(model.string("dragging"), at) {
                        into.wrappedValue = false
                        springOpen(false)
                        return .home(own)
                    }
                    guard model.string("dragging") != id, let target = target(at) else {
                        into.wrappedValue = false
                        return nil
                    }
                    into.wrappedValue = target.mark == .into
                    springOpen(target.mark == .into)
                    switch target.mark {
                    case .into: return .outline
                    case .above: return .room(top: true, depth: depth)
                    case .below(let d): return .room(top: false, depth: d)
                    }
                },
                left: {
                    into.wrappedValue = false
                    springOpen(false)
                },
                drop: { at, ids in
                    into.wrappedValue = false
                    springOpen(false)
                    let carried = model.string("dragging") == id
                    model.merge(["dragging": ""])
                    if stays(ids, at) != nil { return true }  // (it's there already)
                    guard !carried, let target = target(at) else { return false }
                    var event: [String: Any] = ["id": ids, "space": space, "section": section, "index": target.index]
                    if let folder = target.folder { event["folder"] = folder }
                    model.act("move", event)
                    return true
                },
                depth: depth)))
    }

    /// The carried tab's own spot, if a drop at `at` in this row would leave it where it is.
    private func stays(_ carried: String, _ at: CGPoint) -> String? {
        guard let drops else { return nil }
        if carried == id { return drops.own(carried, space) }
        guard let target = target(at), target.mark != .into else { return nil }
        return drops.stays(carried, space, model, section: section, parent: target.folder, index: target.index)
    }

    /// A closed folder with a tab held over its middle opens after a moment (as Arc's do), to drop it among what's in
    /// it; anything else held over, or the tab moved on, and it doesn't.
    private func springOpen(_ held: Bool) {
        guard held, let folder, !folder.flag("expanded"), !folder.flag("locked") else {
            opening?.cancel()
            opening = nil
            return
        }
        guard opening == nil else { return }
        let id = folder.str("id")
        opening = Task { @MainActor in
            try? await Task.sleep(nanoseconds: 600_000_000)
            if !Task.isCancelled {
                drops?.folderOpens()
                model.act("folder", ["id": id])
            }
        }
    }

    /// The mark, folder and index for a drop at `at` in the row (from its top-left); nil where it can't go. A folder's
    /// middle half is into it (a third, it was too thin a band to find), its top and bottom quarters beside it; a Live
    /// Folder (its feed's) takes nothing, its bottom half after it even when it's open. The bottom of the last row in a
    /// folder, to the left of where its indent starts, is after that folder: past an open folder, as in Arc (there
    /// was otherwise nowhere that meant after it).
    func target(_ at: CGPoint) -> (mark: DropMark, folder: String?, index: Int)? {
        let y = at.y, live = folder?.flag("locked") ?? false
        if let folder, !live {
            let quarter = rowHeight / 4
            if y >= quarter && y <= rowHeight - quarter { return (.into, folder.str("id"), folder.int("size") ?? 0) }
        }
        if y >= rowHeight / 2, last, let outer, at.x < 10 + CGFloat(depth) * indent {
            return (.below(depth: outer.depth), outer.parent, outer.index + 1)
        }
        if y < rowHeight / 2 { return locked ? nil : (.above, parent, index) }
        if let folder, folder.flag("expanded"), !live {
            return (.below(depth: depth + 1), folder.str("id"), 0)
        }
        return locked ? nil : (.below(depth: depth), parent, index + 1)
    }
}

/// A place that isn't a row that a tab drops on (the empty Pinned hint, the divider, the end of Today): there, in
/// that section, with the line above it.
private struct DropAt: ViewModifier {
    let model: PageModel
    let look: SidebarLook
    let space: String
    let place: String  // (which it is: its spot's own name, two of them can drop at the same place)
    let section: String
    let index: Int
    var below = false  // (the room opens under it: New Tab, which Today's tabs come after)
    @Environment(\.sidebarDrops) private var drops

    func body(content: Content) -> some View {
        content
            .modifier(DropSpotPlace(key: "at \(space) \(place)", look: look, spot: DropSpot(
                section: section,
                over: { _ in
                    if let own = drops?.stays(model.string("dragging"), space, model, section: section, parent: nil, index: index) {
                        return .home(own)
                    }
                    return .room(top: !below, depth: 0)
                },
                left: {},
                drop: { _, ids in
                    model.merge(["dragging": ""])
                    if drops?.stays(ids, space, model, section: section, parent: nil, index: index) != nil { return true }
                    model.act("move", ["id": ids, "space": space, "section": section, "index": index])
                    return true
                })))
    }
}

/// A Constellation, or the way out of the one you're in (`into` ""), that tabs drop on: outlined while they're held over it.
private struct DropAway: ViewModifier {
    let model: PageModel
    let look: SidebarLook
    let space: String
    let into: String
    @Environment(\.sidebarDrops) private var drops
    @State private var over = false

    func body(content: Content) -> some View {
        let over = $over
        content
            .overlay {
                if self.over {
                    RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(look.ink(0.7), lineWidth: 1.5)
                        .padding(.horizontal, 1).padding(.vertical, rowInset)
                }
            }
            .modifier(DropSpotPlace(key: "at \(space) \(into.isEmpty ? "out" : "into " + into)", look: look, spot: DropSpot(
                section: "pinned",  // (above the divider)
                over: { _ in
                    let carried = drops?.carrying ?? model.string("dragging")
                    over.wrappedValue = drops?.tabs(carried, space, model) == true
                    return over.wrappedValue ? .away : nil
                },
                left: { over.wrappedValue = false },
                drop: { _, ids in
                    over.wrappedValue = false
                    model.merge(["dragging": ""])
                    guard drops?.tabs(ids, space, model) == true else { return false }
                    model.act("constellation_drop", ["ids": ids, "into": into])
                    return true
                })))
    }
}

/// What a spot shows for a tab held over it: room made for it (above the spot, or below), an outline (into a folder),
/// or the tab's own row lit up (its spot's key), where a drop would leave it where it is.
enum DropShow: Equatable {
    case home(String)
    case room(top: Bool, depth: Int)
    case outline
    case away  // (out of this list altogether, outlined: any room made in it closes)
}

/// Where a dragged tab can be dropped, and what it does there: `over` with where in it the pointer is, from its
/// top-left (what it shows, or nil if it can't go there), `left` when it's gone elsewhere, and `drop` with the tabs'
/// ids (comma-separated).
struct DropSpot {
    let section: String  // ("pinned" or "today": which side of the divider it drops on)
    let over: (CGPoint) -> DropShow?
    let left: () -> Void
    let drop: (CGPoint, String) -> Bool
    var depth = 0  // (a row's: how far in it is)
}

/// A sidebar's drop spots, by where they're laid out (in the sidebar view's own coordinates), for the view to hand a
/// dragged tab to the one it's over (Embedded.swift: PassThroughHostingView); SwiftUI's own drops (onDrop) never
/// reach a row in a view inside Qt's window. The rows make room where it'd go by sliding down on screen (RoomShift),
/// not by moving in the layout: places stay as they were laid out while a tab's carried, so what's under the pointer
/// never shifts with the room it opens (opened in the layout, the room had the spot under the pointer change and the
/// room jump about, and a drop in it land nowhere).
@MainActor
final class SidebarDrops: ObservableObject {
    struct Room: Equatable {
        let y: CGFloat  // (where the rows part: those laid out from here down slide down)
        let depth: Int
    }

    static let none = SidebarDrops()  // (outside a sidebar: nothing to drop on)
    private static var pages: [Int32: SidebarDrops] = [:]

    /// The drop spots of the sidebar that's page `page` (one a window: a closed window's rows mustn't take a drop).
    static func of(_ page: Int32) -> SidebarDrops {
        if let drops = pages[page] { return drops }
        let drops = SidebarDrops()
        pages[page] = drops
        return drops
    }

    static func forget(_ page: Int32) { pages[page] = nil }

    @Published private(set) var room: Room?
    @Published private(set) var home: String?  // (the carried tab's own spot, lit up: a drop would leave it there)
    var carrying: String?  // (the tabs being dragged from this sidebar, their ids comma-separated)
    var space = ""  // (the Space showing: only its spots take a drop)
    private var spots: [String: (rect: CGRect, spot: DropSpot)] = [:]
    private var current: String?  // (the spot the pointer's over, showing what a drop there does)
    private var roomFor: (key: String, at: CGPoint)?  // (the spot that made the room: a drop in it goes where it says)

    private var opening = Date.distantPast  // (a folder held over is opening until then)

    /// A folder held over is about to open, maybe with room made above it: until its rows are where they'll be, every
    /// spot's place is taken afresh, and the room stays put. (They kept the places they had partway through: a tab
    /// dropped among the folder's own went in under the folder instead.)
    func folderOpens() { opening = Date().addingTimeInterval(0.6) }

    func place(_ key: String, _ rect: CGRect, _ spot: DropSpot) {
        if let room, Date() < opening {
            // (drawn a room lower than it's laid out, from the room down)
            let slid = spots[key] == nil ? rect.minY >= room.y - 0.5 : shifts(key)
            let laid = slid ? rect.offsetBy(dx: 0, dy: -dropGap) : rect
            let above = roomFor?.key == key && spots[key].map { abs($0.rect.minY - room.y) < 0.5 } == true
            spots[key] = (laid, spot)
            if above, abs(laid.minY - room.y) >= 0.5 {  // (the room above it goes with it: its card has a gap over it)
                DispatchQueue.main.async {  // (not while the rows are being drawn)
                    if self.room == room { self.room = Room(y: laid.minY, depth: room.depth) }
                }
            }
            return
        }
        // (while room's made, rows that slid keep where they were laid out)
        spots[key] = (room == nil ? rect : spots[key]?.rect ?? rect, spot)
    }

    /// Only these rows' spots (`rows`) are kept, and every spot that isn't a row's (the hint, New Tab, the end of
    /// Today) or is the tests' ("ghost").
    func keep(rows: Set<String>) {
        for key in spots.keys where key.hasPrefix("row ") && !key.hasPrefix("row ghost ") && !rows.contains(key) {
            remove(key)
        }
    }

    func remove(_ key: String) {
        spots[key] = nil
        if current == key { current = nil }
        if roomFor?.key == key { roomFor = nil }
    }

    /// The spot of the one tab (or folder) carried, `id`; nil for several together: they'd be brought together.
    func own(_ id: String, _ space: String) -> String? {
        let key = "row \(space) \(id)"
        return id.isEmpty || id.contains(",") || carrying?.contains(",") == true || spots[key] == nil ? nil : key
    }

    /// Its spot, if put there it'd be where it is already: before itself, or after. Where it is comes from the list
    /// itself: a row just moved is still fading out of its old place, and says it's there.
    func stays(_ id: String, _ space: String, _ model: PageModel, section: String, parent: String?, index: Int) -> String? {
        guard let key = own(id, space),
              let list = (model.state["spaces"] as? [JSON] ?? []).first(where: { $0.str("id") == space }) else { return nil }
        func place(_ nodes: [JSON], _ folder: String?) -> (folder: String?, index: Int)? {
            for (at, node) in nodes.enumerated() {
                if node.str("id") == id { return (folder, at) }
                if let found = place(node.list("children"), node.str("id")) { return found }
            }
            return nil
        }
        guard let at = place(list.list(section), nil), at.folder == parent,
              index == at.index || index == at.index + 1 else { return nil }
        return key
    }

    /// Whether `ids` (comma-separated) are all tabs in the Space's own list (not a folder, nor a Favorite).
    func tabs(_ ids: String, _ space: String, _ model: PageModel) -> Bool {
        guard let list = (model.state["spaces"] as? [JSON] ?? []).first(where: { $0.str("id") == space }) else { return false }
        var known = Set<String>()
        func add(_ nodes: [JSON]) {
            for node in nodes {
                if node.str("kind") == "tab" { known.insert(node.str("id")) }
                add(node.list("children"))
            }
        }
        add(list.list("pinned") + list.list("today"))
        return !ids.isEmpty && ids.split(separator: ",").allSatisfy { known.contains(String($0)) }
    }

    /// Whether the spot `key` slides down out of the way (laid out where the rows part, or below).
    func shifts(_ key: String) -> Bool {
        guard let room, let rect = spots[key]?.rect else { return false }
        return rect.minY >= room.y - 0.5
    }

    var homeDepth: Int { home.flatMap { spots[$0]?.spot.depth } ?? 0 }

    /// Whether the room opens just above the spot `key` (it shows the room, faintly).
    func opensAbove(_ key: String) -> Bool {
        guard let room, let rect = spots[key]?.rect else { return false }
        return abs(rect.minY - room.y) < 0.5
    }

    /// Whether the spot `key` ("row <space> <id>", "at <space> <place>") is the showing Space's. The other Spaces'
    /// pages, scrolled away, keep the places they had when they last showed (just where this one's are): a drop
    /// could be taken for one of theirs, and Python, rightly, wouldn't move a tab into a Space that isn't showing.
    private func shows(_ key: String) -> Bool {
        space.isEmpty || key.split(separator: " ").dropFirst().first.map(String.init) == space
    }

    /// The tests': a copy of every spot of the Space showing, as another Space's ("ghost"), a little smaller (so it
    /// would be the one a drop's taken for, were it looked at), dropping as `drop` says.
    func haunt(_ drop: (String) -> (CGPoint, String) -> Bool) {
        for (key, held) in spots where shows(key) {
            let ghost = key.split(separator: " ").enumerated().map { $0.offset == 1 ? "ghost" : String($0.element) }
            spots[ghost.joined(separator: " ")] = (held.rect.insetBy(dx: 1, dy: 1),
                                                   DropSpot(section: held.spot.section, over: held.spot.over, left: {},
                                                            drop: drop(held.spot.section)))
        }
    }

    /// Every spot's place, for the tests ("drop_spots").
    var places: [String: CGRect] { spots.mapValues(\.rect) }

    /// The spot at `point` (the smallest, should two overlap), among those in `bounds` (the Space showing); below
    /// them all, the lowest (the end of Today: a tab dragged out of Pinned into the empty sidebar under it goes there,
    /// as in Arc, where it had nowhere to go).
    private func spot(at point: CGPoint, in bounds: CGRect) -> (key: String, rect: CGRect, spot: DropSpot)? {
        let showing = spots.filter { shows($0.key) && bounds.intersects($0.value.rect) }
        let found = showing.filter { $0.value.rect.contains(point) }
            .min { $0.value.rect.width * $0.value.rect.height < $1.value.rect.width * $1.value.rect.height }
            ?? beside(point, showing)
            ?? showing.max { $0.value.rect.maxY < $1.value.rect.maxY }.flatMap { $0.value.rect.maxY <= point.y ? $0 : nil }
        return found.map { ($0.key, $0.value.rect, $0.value.spot) }
    }

    /// The row nearest `point`, in the gap round an open folder's card: with nothing there, the room made for a
    /// dragged tab closed as it crossed, and opened again.
    private func beside(_ point: CGPoint, _ showing: [String: (rect: CGRect, spot: DropSpot)]) -> (key: String, value: (rect: CGRect, spot: DropSpot))? {
        func away(_ rect: CGRect) -> CGFloat { max(rect.minY - point.y, point.y - rect.maxY) }
        return showing.filter { $0.value.rect.minX <= point.x && point.x <= $0.value.rect.maxX && away($0.value.rect) <= 2 * cardGap }
            .min { away($0.value.rect) < away($1.value.rect) }
            .map { (key: $0.key, value: $0.value) }
    }

    /// Where `point` (on screen) is in the layout: below the room, the rows are drawn a room lower than they're laid
    /// out; in the room's top half, nil (it's where the tab will go already); in its bottom half, the top of what
    /// comes after it. Judged by the layout alone, the row drawn just below the room was taken for the one after it:
    /// the room jumped a row further down than the pointer, and back, flickering. Between two rows both halves are
    /// the same place; where Pinned ends, the top half is the end of Pinned and the bottom half Today (a tab dragged
    /// out of Pinned quickly and let go past the room just opened after the last pinned tab went back into Pinned).
    private func laidOut(_ point: CGPoint) -> CGPoint? {
        guard let room, point.y >= room.y else { return point }
        if point.y < room.y + dropGap / 2 { return nil }
        return CGPoint(x: point.x, y: point.y < room.y + dropGap ? room.y + 1 : point.y - dropGap)
    }

    /// What a drop at `point` (on screen) is on: the spot, and where in it. Which side of the divider is decided by
    /// where the divider's laid out, which never moves while a tab's carried; where on that side, by what's drawn
    /// (the room taken into account: laidOut). In a quick drag the rows are always still sliding to a room just
    /// opened, drawn a room lower than they'll look a moment later: let go just past the last pinned tab, a tab was
    /// judged against them and went back into Pinned.
    private func target(_ point: CGPoint, in bounds: CGRect) -> (key: String, rect: CGRect, spot: DropSpot, at: CGPoint)? {
        var drawn: (key: String, rect: CGRect, spot: DropSpot, at: CGPoint)?
        if let laid = laidOut(point) {
            drawn = spot(at: laid, in: bounds).map { ($0.key, $0.rect, $0.spot, CGPoint(x: laid.x - $0.rect.minX, y: laid.y - $0.rect.minY)) }
        } else if let roomFor, let held = spots[roomFor.key] {  // (in the room: where it said)
            drawn = (roomFor.key, held.rect, held.spot, roomFor.at)
        }
        guard let divider = spots.first(where: { $0.key.hasSuffix(" new tab") && shows($0.key) })?
            .value.rect.minY else { return drawn }
        let side = point.y >= divider ? "today" : "pinned"
        if let drawn, drawn.spot.section == side { return drawn }
        let under = spot(at: point, in: bounds)  // (the other side: what's laid out under the pointer, on this one)
        guard let under, under.spot.section == side else { return drawn }
        return (under.key, under.rect, under.spot, CGPoint(x: point.x - under.rect.minX, y: point.y - under.rect.minY))
    }

    /// A tab dragged to `point`: whether it can be dropped there (room's made for it, or its folder outlined). A
    /// folder outlined to take it leaves any room as it is: closed, the rows moved back up and the folder slid out
    /// from under the pointer, the pointer was beside it again, the room opened again, and so on (it flickered).
    func over(_ point: CGPoint, in bounds: CGRect) -> Bool {
        let found = target(point, in: bounds)
        if found?.key != current {
            if let current { spots[current]?.spot.left() }
            current = found?.key
        }
        guard let found, let show = found.spot.over(found.at) else {
            closeRoom()
            return false
        }
        if case .home(let own) = show {
            closeRoom()
            home = own
            return true
        }
        if home != nil { home = nil }
        if Date() < opening { return true }  // (the room stays put: folderOpens)
        if show == .away { closeRoom() }
        if case .room(let top, let depth) = show {
            let made = Room(y: top ? found.rect.minY : found.rect.maxY, depth: depth)
            if room != made { room = made }
            roomFor = (found.key, found.at)
        }
        return true
    }

    private func closeRoom() {
        if room != nil { room = nil }
        if home != nil { home = nil }
        roomFor = nil
    }

    func left() {
        if let current { spots[current]?.spot.left() }
        current = nil
        closeRoom()
    }

    /// The drag's over, however it ended.
    func ended() {
        left()
        carrying = nil
    }


    /// Tabs (`ids`, comma-separated) dropped at `point`: moved there, if they can go.
    func drop(_ point: CGPoint, in bounds: CGRect, ids: String) -> Bool {
        defer { left() }
        guard let found = target(point, in: bounds) else { return false }
        return found.spot.drop(found.at, ids)
    }

    /// The tab ids a drag carries (several picked, or one), from Eclipse's own or Qt's sidebar.
    static func ids(on pasteboard: NSPasteboard) -> String? {
        for type in [TabDrag.qtManyType, TabDrag.qtType] {
            if let data = pasteboard.data(forType: NSPasteboard.PasteboardType(type)),
               let ids = String(data: data, encoding: .utf8), !ids.isEmpty {
                return ids
            }
        }
        return nil
    }
}

/// Puts a drop spot in its sidebar's SidebarDrops, where it's laid out in the sidebar view (kept up to date as it
/// moves), and slides it down out of the way when room's made above it for a dragged tab.
private struct DropSpotPlace: ViewModifier {
    let key: String
    let look: SidebarLook
    let spot: DropSpot
    @Environment(\.sidebarDrops) private var drops

    func body(content: Content) -> some View {
        content
            .background(GeometryReader { geometry in
                let _ = drops?.place(key, geometry.frame(in: .named("sidebarBody")), spot)
                Color.clear
            })
            .modifier(RoomShift(drops: drops ?? SidebarDrops.none, key: key, look: look))
            .onDisappear { drops?.remove(key) }
    }
}

/// A folder's tabs, clipped to it (they slide out from under it as it opens), but not while room's made for a dragged
/// tab: its rows that slid down out of the way would go out of sight.
private struct FolderClip: ViewModifier {
    @Environment(\.sidebarDrops) private var drops

    func body(content: Content) -> some View {
        Clipped(drops: drops ?? SidebarDrops.none) { content }
    }

    private struct Clipped<Inner: View>: View {
        @ObservedObject var drops: SidebarDrops
        @ViewBuilder let inner: () -> Inner

        var body: some View {
            inner().clipShape(Bounds(open: drops.room != nil))  // (one view either way: its rows stay where they are)
        }
    }

    private struct Bounds: Shape {
        let open: Bool

        func path(in rect: CGRect) -> Path { Path(open ? rect.insetBy(dx: -2000, dy: -2000) : rect) }
    }
}

/// A spot below where the rows part for a dragged tab: slid down a row's room (the one just below shows the room).
private struct RoomShift: ViewModifier {
    @ObservedObject var drops: SidebarDrops
    let key: String
    let look: SidebarLook

    func body(content: Content) -> some View {
        let shifted = drops.shifts(key)
        content
            .background(alignment: .top) {
                if drops.opensAbove(key), let room = drops.room {
                    DropRoom(look: look, depth: room.depth).offset(y: -dropGap)
                }
                if drops.home == key { DropRoom(look: look, depth: drops.homeDepth) }  // (it's staying where it is)
            }
            .offset(y: shifted ? dropGap : 0)
            .animation(.snappy(duration: 0.18), value: shifted)
    }
}

private struct SidebarDropsKey: EnvironmentKey {
    static let defaultValue: SidebarDrops? = nil
}

extension EnvironmentValues {
    /// The sidebar's drop spots, for its rows to put themselves in.
    var sidebarDrops: SidebarDrops? {
        get { self[SidebarDropsKey.self] }
        set { self[SidebarDropsKey.self] = newValue }
    }
}

/// The row clicked last, and when: a second click soon after is a double-click.
@MainActor private enum LastClick {
    static var id = ""
    static var at = 0.0
    static var count = 0
}

@available(macOS 14, *)
private struct TabRow: View {
    let tab: JSON
    let depth: Int
    let look: SidebarLook
    let model: PageModel  // (not watched: see SidebarShared)
    let compact: Bool
    let dragging: Bool
    var scale: Double = 1  // (the tab size: only so a change draws it again; rowHeight and the rest read it)
    @State private var hovering = false
    @Environment(\.sidebarTrack) private var track
    @State private var part: String?
    @State private var frame = FrameBox()

    private var id: String { tab.str("id") }

    /// The pointer on the row or off it: its highlight and its tab preview (none while the Spaces scroll past it).
    private func hovered(_ now: Bool) {
        guard now != hovering, !(now && (track.moving || !model.string("dragging").isEmpty)) else { return }
        hovering = now
        if now { track.unhovered = { hovered(false) } }  // (put out if a swipe begins under it)
        model.act("hover", now ? ["id": id, "y": frame.rect.minY, "height": frame.rect.height] : ["id": ""])
    }

    /// Clicked: gone to. The second of two clicks renames it, so which it is goes too, with where the row is.
    private func clicked() {
        // (as macOS counts them; or, busy, it may be on to another event by now: by how soon after the last one it was)
        let now = ProcessInfo.processInfo.systemUptime
        let counted = NSApp.currentEvent.map { $0.type == .leftMouseUp ? $0.clickCount : 1 } ?? 1
        let soon = LastClick.id == id && now - LastClick.at < NSEvent.doubleClickInterval
        let clicks = max(counted, soon ? LastClick.count + 1 : 1)
        LastClick.id = id
        LastClick.at = now
        LastClick.count = clicks
        model.act("activate", ["id": id, "clicks": clicks,
                               "x": frame.rect.minX, "y": frame.rect.minY, "width": frame.rect.width,
                               "height": frame.rect.height, "depth": depth])
    }

    var body: some View {
        if compact { compactRow } else { fullRow }
    }

    /// Collapsed to icons: the icon alone, in the middle, with a dot for anything unread.
    private var compactRow: some View {
        icon
            .overlay(alignment: .topTrailing) {
                if !tab.str("badge").isEmpty { Circle().fill(look.accent).frame(width: 7, height: 7).offset(x: 3, y: -3) }
            }
            .frame(maxWidth: .infinity)
            .frame(height: rowHeight)
            .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(rowFill)
                .strokeBorder(look.text.opacity(look.contrast && tab.flag("selected") ? 0.7 : 0), lineWidth: 1.5).padding(.vertical, rowInset))
            .contentShape(Rectangle())
            .onHover(perform: hovered)
            .onChange(of: dragging) { now in if now { hovered(false) } }
            .background(GeometryReader { geometry in
                let _ = frame.rect = geometry.frame(in: .named("sidebarBody"))
                Color.clear
            })
            .gesture(TapGesture().modifiers(.command).onEnded { model.act("activate", ["id": id, "mark": "add"]) })
            .gesture(TapGesture().modifiers(.shift).onEnded { model.act("activate", ["id": id, "mark": "extend"]) })
            .onTapGesture(perform: clicked)
            .overlay(RightClick { model.act("menu", ["id": id, "kind": "tab"]) } middle: { model.act("middle", ["id": id]) })
            .onDrag { TabDrag.provider(id, model: model) } preview: { dragPicture }
            .help(tab.str("tip").isEmpty ? "" : tab.str("tip"))
            .accessibilityElement(children: .combine)
            .accessibilityLabel(tab.str("label").isEmpty ? tab.str("title") : tab.str("label"))
            .accessibilityHint(tab.str("hint"))
            .accessibilityAddTraits(tab.flag("selected") ? [.isButton, .isSelected] : .isButton)
            .accessibilityAction(.default, clicked)  // (else VoiceOver's press could be a ⌘-click's: the first of its taps)
        // (its menu and its close button, for VoiceOver too: the menu only came from a right click, and the button
        // only showed under the pointer)
        .accessibilityAction(named: Text("Show Menu")) { model.act("menu", ["id": id, "kind": "tab"]) }
        .accessibilityAction(named: Text("Close Tab")) { model.act("close", ["id": id]) }
    }

    /// What's dragged: the row, or a stack with a count when it's one of several picked.
    private var dragPicture: some View {
        let marked = model.state["marked"] as? [String] ?? []
        return DragPicture(title: tab.str("title"), image: model.images[tab.str("icon")],
                           count: marked.count > 1 && marked.contains(id) ? marked.count : 1)
    }

    private var rowFill: Color {
        tab.flag("selected") || tab.flag("marked") ? look.selected
            : hovering || tab.flag("insplit") ? look.hover : .clear  // (the other tabs of your split, as Qt's)
    }

    private var fullRow: some View {
        HStack(spacing: 9) {
            icon
            if tab.flag("away") {
                Text("/").font(.system(size: rowFont(11))).foregroundStyle(look.ink(0.4))
            }
            FadingTitle(text: tab.str("title"), fills: true)
                .font(.system(size: rowFont(13), weight: tab.flag("fresh") ? .bold : .medium))
                .foregroundStyle(look.ink(tab.flag("dim") ? 0.72 : 1))
            if !tab.str("badge").isEmpty {
                Text(tab.str("badge"))
                    .font(.system(size: 10, weight: .bold))
                    .foregroundStyle(look.accentText)
                    .padding(.horizontal, 5)
                    .frame(minWidth: 16, minHeight: 16)
                    .background(look.accent, in: Capsule())
            }
            if !tab.str("audio").isEmpty {
                RowButton(symbol: tab.str("audio") == "muted" ? "speaker.slash.fill" : "speaker.wave.2.fill",
                          look: look) { model.act("audio", ["id": id]) }
                    .tipped(tab.str("audio") == "muted" ? "Unmute Tab" : "Mute Tab")
            }
            if !tab.str("close").isEmpty && (hovering || tab.flag("selected")) {
                WhilePointed(always: hovering) {
                    RowButton(symbol: tab.str("close") == "unload" ? "minus" : "xmark", look: look) {
                        model.act("close", ["id": id])
                    }
                    .tipped(tab.str("close") == "unload" ? "Unload Tab" : tab.flag("selected") ? model.string("close_tip") : "Close Tab")
                }
            }
        }
        .padding(.leading, 10 + CGFloat(depth) * indent)
        .padding(.trailing, 5)
        .frame(height: rowHeight)
        .background { RoundedRectangle(cornerRadius: 9, style: .continuous).fill(rowFill)
                .strokeBorder(look.text.opacity(look.contrast && tab.flag("selected") ? 0.7 : 0), lineWidth: 1.5).padding(.vertical, rowInset) }
        .contentShape(Rectangle())
        .background(GeometryReader { geometry in
            // (where the row is, kept without redrawing it: its tab preview opens beside it)
            let _ = frame.rect = geometry.frame(in: .named("sidebarBody"))
            Color.clear
        })
        .onHover(perform: hovered)
        .onChange(of: dragging) { now in if now { hovered(false) } }
        .animation(.easeOut(duration: 0.12), value: hovering)
        .gesture(TapGesture().modifiers(.command).onEnded { model.act("activate", ["id": id, "mark": "add"]) })
        .gesture(TapGesture().modifiers(.shift).onEnded { model.act("activate", ["id": id, "mark": "extend"]) })
        .onTapGesture(perform: clicked)
        .overlay(RightClick { model.act("menu", ["id": id, "kind": "tab"]) } middle: { model.act("middle", ["id": id]) })
        .onDrag { TabDrag.provider(id, model: model) } preview: { dragPicture }
        .help(tab.str("tip"))
        .accessibilityElement(children: .combine)
        .accessibilityLabel(tab.str("label").isEmpty ? tab.str("title") : tab.str("label"))
        .accessibilityHint(tab.str("hint"))
        .accessibilityAddTraits(tab.flag("selected") ? [.isButton, .isSelected] : .isButton)
            .accessibilityAction(.default, clicked)  // (else VoiceOver's press could be a ⌘-click's: the first of its taps)
        // (its menu and its close button, for VoiceOver too: the menu only came from a right click, and the button
        // only showed under the pointer)
        .accessibilityAction(named: Text("Show Menu")) { model.act("menu", ["id": id, "kind": "tab"]) }
        .accessibilityAction(named: Text("Close Tab")) { model.act("close", ["id": id]) }
    }

    @ViewBuilder private var icon: some View {
        let picture = model.images[tab.str("icon")]
        Group {
            if tab.flag("away") && part == "home" {
                Image(systemName: "arrow.uturn.left").font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(look.text)
            } else if let picture {
                Image(nsImage: picture).resizable().interpolation(.high)
            } else {
                RoundedRectangle(cornerRadius: 4).fill(look.ink(0.15))
            }
        }
        .frame(width: rowIcon, height: rowIcon)
        .modifier(HomeButton(away: tab.flag("away"), part: $part) { model.act("home", ["id": id]) })
    }
}

/// Whether the pointer's in the sidebar's list. Only the tab you're on watches it, so coming and going draws one row.
final class ListPointer: ObservableObject {
    @Published var inside = false
}

@available(macOS 14, *)
/// The × of the tab you're on: there while the pointer's anywhere in the list (closing several in a row, each next
/// one's is already under it), gone while you read, so the title has its room.
private struct WhilePointed<Content: View>: View {
    @EnvironmentObject private var pointer: ListPointer
    let always: Bool
    @ViewBuilder let content: () -> Content

    var body: some View {
        if always || pointer.inside { content() }
    }
}

@available(macOS 14, *)
/// A title that fades out at its end when it's too long: no dots, so more of it is there.
private struct FadingTitle: View {
    let text: String
    var fills = false  // (takes all the room there is, to the row's end: no spacer after it)

    /// Reads from the right (Arabic, Hebrew): keeps the dots, as cut at the right it would lose its beginning.
    private var rightToLeft: Bool {
        let first = text.unicodeScalars.first { $0.properties.isAlphabetic }
        return first.map { (0x0590...0x08FF).contains($0.value) || (0xFB1D...0xFEFC).contains($0.value) } ?? false
    }

    var body: some View {
        if rightToLeft {
            Text(text).lineLimit(1).frame(maxWidth: fills ? .infinity : nil, alignment: .leading)
        } else {
            // (a plain title gives it its size, so the row's laid out as ever; what's seen is drawn over it)
            Text(text).lineLimit(1).hidden()
                .frame(maxWidth: fills ? .infinity : nil, alignment: .leading)
                .overlay(alignment: .leading) {
                    ViewThatFits(in: .horizontal) {
                        Text(text).lineLimit(1).fixedSize()
                        Text(text).lineLimit(1).fixedSize()
                            .frame(minWidth: 0, maxWidth: .infinity, alignment: .leading)
                            .clipped()
                            .mask {
                                HStack(spacing: 0) {
                                    Color.black
                                    LinearGradient(colors: [.black, .clear], startPoint: .leading, endPoint: .trailing)
                                        .frame(width: 18)
                                }
                            }
                    }
                }
        }
    }
}

/// A tab that's wandered from its pinned page: its icon takes it back (the row's own clicks everywhere else).
private struct HomeButton: ViewModifier {
    let away: Bool
    @Binding var part: String?
    let home: () -> Void

    func body(content: Content) -> some View {
        if away {
            content
                .contentShape(Rectangle())
                .onHover { part = $0 ? "home" : nil }
                .onTapGesture(perform: home)
                .help("Back to the pinned page")
        } else {
            content
        }
    }
}

@available(macOS 14, *)
private struct FolderRow: View {
    let folder: JSON
    let depth: Int
    let look: SidebarLook
    let model: PageModel  // (not watched: see SidebarShared)
    let compact: Bool
    var scale: Double = 1  // (the tab size, as TabRow's)
    @State private var hovering = false
    @Environment(\.sidebarTrack) private var track

    var body: some View {
        HStack(spacing: 9) {
            if compact { Spacer(minLength: 0) }
            Group {
                if let picture = model.images[folder.str("icon")] {
                    Image(nsImage: picture).resizable()
                } else {
                    Image(systemName: folder.flag("expanded") ? "folder" : "folder.fill")
                }
            }
            .frame(width: rowIcon, height: rowIcon)
            .overlay(alignment: .topTrailing) {
                if compact && !folder.str("count").isEmpty {
                    Circle().fill(look.accent).frame(width: 7, height: 7).offset(x: 3, y: -3)
                }
            }
            if !compact {
                FadingTitle(text: folder.str("name"))
                    .font(.system(size: rowFont(13), weight: .medium)).foregroundStyle(look.text)
                if folder.flag("live") {  // (a Live Folder: fills itself from its feed)
                    Image(systemName: "dot.radiowaves.left.and.right")
                        .font(.system(size: 9, weight: .semibold))
                        .foregroundStyle(look.ink(0.5))
                        .help(folder.str("live_tip"))
                }
            }
            Spacer(minLength: 0)
            if !compact && !folder.str("count").isEmpty {
                Text(folder.str("count")).font(.system(size: rowFont(11))).foregroundStyle(look.ink(0.55))
            }
        }
        .padding(.leading, compact ? 0 : 10 + CGFloat(depth) * indent)
        .padding(.trailing, compact ? 0 : 10)
        .help(compact ? "\(folder.str("name"))\n\(folder.str("tip"))".trimmingCharacters(in: .whitespacesAndNewlines)
                      : folder.str("tip"))
        .frame(height: rowHeight)
        .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(hovering ? look.hover : .clear)
            .padding(.vertical, rowInset))
        .contentShape(Rectangle())
        .onHover { now in
            hovering = now && !track.moving && model.string("dragging").isEmpty
            if hovering { track.unhovered = { hovering = false } }  // (put out if a swipe begins under it)
        }
        .animation(.easeOut(duration: 0.12), value: hovering)
        .onTapGesture { model.act("folder", ["id": folder.str("id")]) }
        .overlay(RightClick { model.act("menu", ["id": folder.str("id"), "kind": "folder"]) } middle: {})
        .accessibilityAction(named: Text("Show Menu")) { model.act("menu", ["id": folder.str("id"), "kind": "folder"]) }
        .modifier(DraggableUnless(model: model, fixed: folder.flag("fixed"), id: folder.str("id"), title: folder.str("name")))
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isButton)
        .accessibilityAction { model.act("folder", ["id": folder.str("id")]) }
        .accessibilityLabel("\(folder.str("name")), \(folder.flag("live") ? "Live Folder" : "folder"), \(folder.flag("expanded") ? "open" : "closed")")
    }
}

private struct DraggableUnless: ViewModifier {
    let model: PageModel
    let fixed: Bool
    let id: String
    let title: String

    func body(content: Content) -> some View {
        if fixed {
            content
        } else {
            content.onDrag { TabDrag.provider(id, model: model) } preview: { DragPicture(title: title, image: nil, count: 1) }
        }
    }
}

/// A Constellation's star sign (star_signs.py: its stars in a square from 0 to 1, and which are joined).
/// Pointed at, a bright line is drawn through it, `trace` of the way, each star swelling as it's reached (as in paint()).
private struct StarSign: View, Animatable {
    let one: JSON
    let color: Color
    var star: CGFloat = 1  // (how big its stars are, times what suits its size)
    var trace: Double = 0
    var shine: Double = 0  // (how bright that line is)

    var animatableData: AnimatablePair<Double, Double> {
        get { AnimatablePair(trace, shine) }
        set { trace = newValue.first; shine = newValue.second }
    }

    var body: some View {
        Canvas { context, size in
            let stars = (one["stars"] as? [[NSNumber]] ?? []).map { $0.map { CGFloat($0.doubleValue) } }.filter { $0.count == 3 }
            let side = min(size.width, size.height), big = max(1.3, side * 0.055) * star, room = side - 2 * big
            let at = stars.map { CGPoint(x: size.width / 2 + ($0[0] - 0.5) * room, y: size.height / 2 + ($0[1] - 0.5) * room) }
            var lines = Path(), bright = Path()
            let pairs = one["lines"] as? [[NSNumber]] ?? []
            var reached = [Double](repeating: 1, count: at.count)
            let gone = trace * 1.3 * Double(pairs.count)  // (1.3: the last star swells and settles too)
            var i = -1.0
            for pair in pairs where pair.count == 2 {
                i += 1
                let a = pair[0].intValue, b = pair[1].intValue
                guard at.indices.contains(a), at.indices.contains(b) else { continue }
                lines.move(to: at[a])
                lines.addLine(to: at[b])
                reached[a] = min(reached[a], i / Double(pairs.count))
                reached[b] = min(reached[b], (i + 1) / Double(pairs.count))
                let part = min(1, gone - i)
                if part > 0 {
                    bright.move(to: at[a])
                    bright.addLine(to: CGPoint(x: at[a].x + (at[b].x - at[a].x) * part, y: at[a].y + (at[b].y - at[a].y) * part))
                }
            }
            context.stroke(lines, with: .color(color.opacity(0.45)), lineWidth: max(0.8, side * 0.018))
            if shine > 0 {
                context.stroke(bright, with: .color(color.opacity(shine)), lineWidth: max(1.1, side * 0.026))
            }
            for (n, point) in at.enumerated() {
                let since = min(1, max(0, (trace * 1.3 - reached[n]) / 0.3))
                let r = big * stars[n][2] * (1 + shine * (0.7 * sin(.pi * since) + 0.12 * since))
                context.fill(Path(ellipseIn: CGRect(x: point.x - r, y: point.y - r, width: 2 * r, height: 2 * r)), with: .color(color))
            }
        }
        .accessibilityHidden(true)
    }
}

/// The sign, coming alive while it's pointed at; `pointed` says when it is, for its real name to be shown.
@available(macOS 14, *)
private struct LiveSign: View {
    let one: JSON
    let color: Color
    var star: CGFloat = 1
    @Binding var pointed: Bool
    @State private var trace = 0.0
    @State private var shine = 0.0
    @Environment(\.accessibilityReduceMotion) private var still
    @Environment(\.sidebarTrack) private var track

    var body: some View {
        StarSign(one: one, color: color, star: star, trace: trace, shine: shine)
            .contentShape(Rectangle())
            .onHover { now in point(now && !track.moving) }
            .help(one.str("sign_name"))
            .onAppear { if one.flag("pointed") { point(true) } }  // (only a test says so)
    }

    private func point(_ now: Bool) {
        guard now != pointed else { return }
        withAnimation(still ? nil : .easeOut(duration: 0.15)) { pointed = now }
        if now {
            var at_once = Transaction()
            at_once.disablesAnimations = true
            withTransaction(at_once) { trace = 0; shine = 1 }
            withAnimation(still ? nil : .easeInOut(duration: 1.1)) { trace = 1 }
        } else {
            withAnimation(still ? nil : .easeOut(duration: 0.26)) { shine = 0 }
        }
    }
}

private func sameConstellation(_ a: JSON, _ b: JSON) -> Bool { NSDictionary(dictionary: a).isEqual(to: b) }

/// One of a Space's Constellations: click it to go inside.
@available(macOS 14, *)
private struct ConstellationRow: View, Equatable {
    let one: JSON
    let look: SidebarLook
    let model: PageModel  // (not watched: see SidebarShared)
    let compact: Bool
    let scale: Double
    @State private var hovering = false
    @State private var pointed = false  // (at its stars)
    @Environment(\.sidebarTrack) private var track

    nonisolated static func == (a: Self, b: Self) -> Bool {
        sameConstellation(a.one, b.one) && a.look == b.look && a.compact == b.compact && a.scale == b.scale
    }

    var body: some View {
        HStack(spacing: 6) {
            if compact { Spacer(minLength: 0) }
            LiveSign(one: one, color: look.text, star: 1.35, pointed: $pointed).frame(width: 24 * scale, height: 24 * scale)
            if !compact {
                Text(one.str("name")).font(.system(size: rowFont(13), weight: .medium)).foregroundStyle(look.text).lineLimit(1)
                Spacer(minLength: 4)
                Text(pointed ? one.str("sign_name") : one.str("count")).font(.system(size: 11, weight: .medium))
                    .foregroundStyle(look.ink(0.55)).lineLimit(1).fixedSize().contentTransition(.opacity)
            } else {
                Spacer(minLength: 0)
            }
        }
        .padding(.leading, compact ? 0 : 6).padding(.trailing, compact ? 0 : 10)
        .frame(height: rowHeight)
        .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(hovering ? look.hover : .clear)
            .padding(.vertical, rowInset))
        .contentShape(Rectangle())
        .onHover { now in
            hovering = now && !track.moving && model.string("dragging").isEmpty
            if hovering { track.unhovered = { hovering = false } }
        }
        .onTapGesture { model.act("constellation", ["id": one.str("id")]) }
        .overlay(RightClick { model.act("constellation_menu", ["id": one.str("id")]) } middle: {})
        .help(one.str("name") + "\n" + one.str("progress"))
        .accessibilityElement(children: .ignore)
        .accessibilityAddTraits(.isButton)
        .accessibilityLabel(one.str("name") + ", Constellation, " + one.str("progress"))
        .accessibilityAction { model.act("constellation", ["id": one.str("id")]) }
        .accessibilityAction(named: Text("Show Menu")) { model.act("constellation_menu", ["id": one.str("id")]) }
    }
}

/// Inside a Constellation: the way back to its Space, then its star sign and name, which go to its own page.
@available(macOS 14, *)
private struct RoomHeader: View, Equatable {
    let room: JSON
    let look: SidebarLook
    let model: PageModel  // (not watched: see SidebarShared)
    let compact: Bool
    let space: String
    @State private var hovering = false
    @State private var pointed = false  // (at its stars)
    @State private var there = false  // (it comes in as you do)
    @Environment(\.accessibilityReduceMotion) private var still

    nonisolated static func == (a: Self, b: Self) -> Bool {
        sameConstellation(a.room, b.room) && a.look == b.look && a.compact == b.compact
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Button { model.act("leave") } label: {
                HStack(spacing: 5) {
                    Image(systemName: "chevron.left").font(.system(size: 10, weight: .bold))
                    if !compact { Text(room.str("back")).font(.system(size: 12, weight: .semibold)).lineLimit(1) }
                }
                .foregroundStyle(look.ink(0.65))
                .padding(.horizontal, 8).padding(.vertical, 6)
                .frame(maxWidth: compact ? .infinity : nil)
                .contentShape(Rectangle())
            }
            .buttonStyle(HoverButtonStyle(look: look))
            .modifier(DropAway(model: model, look: look, space: space, into: ""))
            .help(room.str("back_tip"))
            .accessibilityLabel("Back to \(room.str("back"))")
            HStack(spacing: 10) {
                if compact { Spacer(minLength: 0) }
                LiveSign(one: room, color: look.text, pointed: $pointed)
                    .frame(width: compact ? 30 : 46, height: compact ? 30 : 46)
                    .scaleEffect(there || still ? 1 : 0.55)
                if !compact {
                    VStack(alignment: .leading, spacing: 1) {
                        Text(room.str("name")).font(.system(size: 14, weight: .semibold)).foregroundStyle(look.text).lineLimit(2)
                        Text(pointed ? room.str("sign_name") : room.str("short")).font(.system(size: 11)).contentTransition(.opacity).foregroundStyle(look.ink(0.65)).lineLimit(1)
                    }
                }
                Spacer(minLength: 0)
            }
            .padding(8)
            .background(RoundedRectangle(cornerRadius: 9, style: .continuous)
                .fill(room.flag("lit") ? look.selected : hovering ? look.hover : .clear))
            .contentShape(Rectangle())
            .onHover { hovering = $0 }
            .onTapGesture { model.act("constellation", ["id": room.str("id")]) }
            .overlay(RightClick { model.act("constellation_menu", ["id": room.str("id")]) } middle: {})
            .help(room.str("name") + ": its sources and citations (its star sign is " + room.str("sign_name") + ")")
            .accessibilityElement(children: .ignore)
            .accessibilityAddTraits(.isButton)
            .accessibilityLabel(room.str("name") + ", Constellation, " + room.str("short"))
            .accessibilityAction { model.act("constellation", ["id": room.str("id")]) }
            .accessibilityAction(named: Text("Show Menu")) { model.act("constellation_menu", ["id": room.str("id")]) }
            if let offer = room["offer"] as? JSON, !offer.str("does").isEmpty { offered(offer) }
        }
        .animation(still ? nil : .snappy(duration: 0.2), value: (room["offer"] as? JSON)?.str("does") ?? "")
        .padding(.bottom, 4)
        .opacity(there || still ? 1 : 0)
        .onAppear { withAnimation(.snappy(duration: 0.35)) { there = true } }
    }

    /// Add This Page, or Quote Selected Words: what the page on screen can give it.
    private func offered(_ offer: JSON) -> some View {
        let added = offer.str("does") == "show"
        let symbol = added ? "checkmark.circle" : offer.str("does") == "quote" ? "quote.opening" : "plus.circle"
        return Button { model.act("constellation_offer") } label: {
            HStack(spacing: 8) {
                Image(systemName: symbol).font(.system(size: 13, weight: .semibold))
                if !compact {
                    Text(offer.str("says")).font(.system(size: 13, weight: added ? .medium : .semibold)).lineLimit(1)
                    Spacer(minLength: 0)
                }
            }
            .foregroundStyle(added ? look.ink(0.6) : look.text)
            .padding(.horizontal, compact ? 0 : 10).padding(.vertical, 7)
            .frame(maxWidth: .infinity)
            .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(added ? .clear : look.ink(0.12)))
            .contentShape(Rectangle())
        }
        .buttonStyle(HoverButtonStyle(look: look))
        .help(offer.str("about"))
        .accessibilityLabel(offer.str("says"))
        .accessibilityHint(offer.str("about"))
    }
}

@available(macOS 14, *)
private struct NewTabRow: View {
    let look: SidebarLook
    let model: PageModel  // (not watched: see SidebarShared)
    let compact: Bool
    var scale: Double = 1  // (the tab size, as TabRow's)
    var constellation = false  // (New Constellation, under those there are)
    @State private var hovering = false
    @Environment(\.sidebarTrack) private var track
    private var name: String { constellation ? "New Constellation" : "New Tab" }

    var body: some View {
        HStack(spacing: 9) {
            if compact { Spacer() }
            Image(systemName: constellation ? "sparkle" : "plus").font(.system(size: rowFont(12), weight: .medium)).frame(width: rowIcon, height: rowIcon)
            if !compact { Text(name).lineLimit(1).font(.system(size: rowFont(13), weight: .medium)) }
            Spacer()
        }
        .foregroundStyle(look.ink(0.65))
        .padding(.leading, compact ? 0 : 10)
        .help(compact ? name : constellation ? "A paper or a project kept whole: its sources, notes and tabs in a place of their own" : "")
        .frame(height: rowHeight)
        .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(hovering ? look.hover : .clear)
            .padding(.vertical, rowInset))
        .contentShape(Rectangle())
        .onHover { now in
            hovering = now && !track.moving && model.string("dragging").isEmpty
            if hovering { track.unhovered = { hovering = false } }  // (put out if a swipe begins under it)
        }
        .onTapGesture { model.act(constellation ? "new_constellation" : "new_tab") }
        .overlay {
            if constellation { RightClick { model.act("new_constellation_menu") } middle: {} }
        }
        .accessibilityElement(children: .ignore)  // (its sign and its words were each a "New Tab")
        .accessibilityAddTraits(.isButton)
        .accessibilityLabel(name)
        .accessibilityAction { model.act(constellation ? "new_constellation" : "new_tab") }
    }
}

/// A row's place, kept by reference: written as it's laid out, read when the pointer comes, never a redraw.
final class FrameBox {
    var rect = CGRect.zero
}

private struct RowButton: View {
    let symbol: String
    let look: SidebarLook
    let action: () -> Void
    @State private var hovering = false

    var body: some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(.system(size: 10, weight: .bold))
                .foregroundStyle(look.ink(hovering ? 0.9 : 0.6))
                .frame(width: 22, height: 22)
                .background(RoundedRectangle(cornerRadius: 6).fill(hovering ? look.ink(0.1) : .clear))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .onHover { hovering = $0 }
    }
}

private struct HoverButtonStyle: ButtonStyle {
    let look: SidebarLook
    @State private var hovering = false

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .background(RoundedRectangle(cornerRadius: 8).fill(hovering ? look.hover : .clear))
            .onHover { hovering = $0 }
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}

private struct SmallButtonStyle: ButtonStyle {
    let look: SidebarLook
    @State private var hovering = false

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 11, weight: .medium))
            .foregroundStyle(look.ink(hovering ? 1 : 0.55))
            .padding(.horizontal, 6).padding(.vertical, 2)
            .background(RoundedRectangle(cornerRadius: 6).fill(hovering ? look.hover : .clear))
            .onHover { hovering = $0 }
    }
}

/// A tab dragged, in Qt's own form (its TAB_MIME, as Qt names it on the Mac's pasteboard), so it drops onto Qt's
/// Favorites, the page (to split) and the Space buttons, and a tab dragged from Qt drops here. Python hears when a
/// drag starts ("drag"), to open the page's drop zone for it.
enum TabDrag {
    static let qtType = "com.trolltech.anymime.application--x-eclipse-tab"
    static let qtManyType = "com.trolltech.anymime.application--x-eclipse-tabs"  // (TABS_MIME: ids, in order)
    static let types = [UTType(importedAs: qtType)]

    @MainActor
    static func provider(_ id: String, model: PageModel) -> NSItemProvider {
        model.act("drag", ["id": id])
        model.merge(["dragging": id])  // (its row fades while it's carried: Python clears it when the button's up)
        let marked = model.state["marked"] as? [String] ?? []
        // (what's carried, known here too: a quick drop could come before the drag's own data is there to read)
        SidebarDrops.of(model.id).carrying = marked.count > 1 && marked.contains(id) ? marked.joined(separator: ",") : id
        let provider = NSItemProvider()
        provider.registerDataRepresentation(forTypeIdentifier: qtType, visibility: .ownProcess) { done in
            done(Data(id.utf8), nil)
            return nil
        }
        if marked.count > 1 && marked.contains(id) {  // (one of several picked: they all go)
            provider.registerDataRepresentation(forTypeIdentifier: qtManyType, visibility: .ownProcess) { done in
                done(Data(marked.joined(separator: ",").utf8), nil)
                return nil
            }
        }
        return provider
    }
}

private struct DragPicture: View {
    let title: String
    let image: NSImage?
    let count: Int

    var body: some View {
        HStack(spacing: 8) {
            if let image { Image(nsImage: image).resizable().frame(width: 16, height: 16) }
            Text(title).font(.system(size: 13, weight: .medium)).lineLimit(1)
            if count > 1 {  // (several picked: how many go)
                Text("\(count)").font(.system(size: 11, weight: .bold)).foregroundStyle(.white)
                    .padding(.horizontal, 6).padding(.vertical, 1)
                    .background(Color.accentColor, in: Capsule())
            }
        }
        .padding(.horizontal, 10).padding(.vertical, 7)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 9))
        .background {  // (and a card or two behind it, as Qt's stack)
            if count > 1 {
                RoundedRectangle(cornerRadius: 9).fill(.regularMaterial).offset(x: 4, y: 4).opacity(0.7)
            }
        }
        .padding(count > 1 ? 4 : 0)
    }
}

/// Right and middle clicks, which SwiftUI's gestures don't give: right opens Python's own menu (the same one Qt's
/// sidebar shows), middle closes the tab.
private struct RightClick: NSViewRepresentable {
    let right: () -> Void
    let middle: () -> Void

    func makeNSView(context: Context) -> ClickCatcher {
        let view = ClickCatcher()
        view.right = right
        view.middle = middle
        return view
    }

    func updateNSView(_ view: ClickCatcher, context: Context) {
        view.right = right
        view.middle = middle
    }

    final class ClickCatcher: NSView {
        var right: () -> Void = {}
        var middle: () -> Void = {}

        // Only right and middle clicks stop here: everything else goes on to the row beneath
        override func hitTest(_ point: NSPoint) -> NSView? {
            guard let event = NSApp.currentEvent else { return nil }
            switch event.type {
            case .rightMouseDown, .rightMouseUp, .otherMouseDown, .otherMouseUp: return super.hitTest(point)
            default: return nil
            }
        }

        override func rightMouseDown(with event: NSEvent) { right() }
        override func otherMouseDown(with event: NSEvent) { if event.buttonNumber == 2 { middle() } }
        override func menu(for event: NSEvent) -> NSMenu? { nil }
    }
}

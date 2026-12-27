// A native part inside a Qt window (the sidebar's tabs), where VoiceOver can find it. Qt's window tells macOS only of
// what Qt drew: its own views stand in for its widgets, and one it took in from elsewhere isn't among them. So the
// sidebar's tabs, folders and Constellations weren't there at all for VoiceOver, or for anything else that reads a
// window this way.

import AppKit

@MainActor
enum Reachable {
    private static var taught: Set<ObjectIdentifier> = []

    /// Has `window`'s class say what's embedded in it too: beside its own children, and at a point in one. (Asked each
    /// time, not kept: the sidebar floats in a window of its own at times, or is hidden.)
    static func teach(_ window: NSWindow) {
        guard let kind = object_getClass(window), taught.insert(ObjectIdentifier(kind)).inserted else { return }

        typealias Children = @convention(c) (AnyObject, Selector) -> NSArray?
        let children = #selector(NSWindow.accessibilityChildren)
        if let method = class_getInstanceMethod(kind, children) {
            let own = unsafeBitCast(method_getImplementation(method), to: Children.self)
            let said: @convention(block) (NSWindow) -> NSArray? = { window in
                let base = own(window, children) as? [Any] ?? []
                let inside = MainActor.assumeIsolated { Reachable.inside(window) }
                return (base + NSAccessibility.unignoredChildren(from: inside)) as NSArray
            }
            class_replaceMethod(kind, children, imp_implementationWithBlock(said), method_getTypeEncoding(method))
        }

        typealias Hit = @convention(c) (AnyObject, Selector, NSPoint) -> Unmanaged<AnyObject>?
        let hit = #selector(NSWindow.accessibilityHitTest(_:))
        if let method = class_getInstanceMethod(kind, hit) {
            let own = unsafeBitCast(method_getImplementation(method), to: Hit.self)
            let said: @convention(block) (NSWindow, NSPoint) -> AnyObject? = { window, point in
                let there = MainActor.assumeIsolated {
                    Reachable.inside(window).first { $0.accessibilityFrame().contains(point) }?.accessibilityHitTest(point)
                }
                return (there as AnyObject?) ?? own(window, hit, point)?.takeUnretainedValue()
            }
            class_replaceMethod(kind, hit, imp_implementationWithBlock(said), method_getTypeEncoding(method))
        }
    }

    private static func inside(_ window: NSWindow) -> [NSView] {
        EmbeddedView.views.values.filter { $0.reachable && $0.host.window === window && !$0.host.isHiddenOrHasHiddenAncestor }
            .map(\.host)
    }
}

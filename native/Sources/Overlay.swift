// A native page laid over a Qt window: a clear panel of its own, joined to that window (it moves with it, and is always
// just above it), so it's over everything Qt draws there. Used by ⌃Tab's cards (TabSwitcher below), which only draw:
// their panel never takes the keyboard, which stays with the page.
//
// Kept once made, shown and hidden as asked ("shown"): opening it is then only a matter of putting it on screen.

import AppKit
import SwiftUI

final class OverlayPanel: NSPanel {
    var takesKeys = false
    override var canBecomeKey: Bool { takesKeys }
    override var canBecomeMain: Bool { false }
}

@MainActor
final class Overlay {
    let model: PageModel
    let panel: OverlayPanel
    private let over: UInt  // (the Qt window's content view: its winId)

    init?(model: PageModel, host: NSView, takesKeys: Bool) {
        guard let wanted = (model.state["over_view"] as? NSNumber)?.uintValue, wanted != 0 else { return nil }
        self.model = model
        over = wanted
        panel = OverlayPanel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: true)
        panel.takesKeys = takesKeys && !model.bool("behind")  // (the live tests: never the keyboard)
        panel.isFloatingPanel = false
        panel.hidesOnDeactivate = false
        panel.isReleasedWhenClosed = false
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.animationBehavior = .none
        panel.collectionBehavior = [.fullScreenAuxiliary, .ignoresCycle]
        panel.contentView = host
        model.window = panel
        apply()
    }

    private var parent: NSWindow? {
        NSApp.windows.first { $0.contentView.map { UInt(bitPattern: Unmanaged.passUnretained($0).toOpaque()) } == over }
    }

    /// On screen or not, and where: "at", [x, y, width, height] in the Qt window's content, from its top left (all of it
    /// if not given).
    func apply() {
        guard model.bool("shown"), let parent, let content = parent.contentView else { hide(); return }
        var area = content.bounds
        if let r = (model.state["at"] as? [NSNumber])?.map({ CGFloat($0.doubleValue) }), r.count == 4 {
            area = NSRect(x: r[0], y: content.isFlipped ? r[1] : content.bounds.height - r[1] - r[3], width: r[2], height: r[3])
        }
        panel.setFrame(parent.convertToScreen(content.convert(area, to: nil)), display: false)
        panel.alphaValue = 1
        panel.ignoresMouseEvents = false
        if panel.parent == nil { parent.addChildWindow(panel, ordered: .above) }
        if panel.takesKeys && !model.bool("behind") && !panel.isKeyWindow { panel.makeKeyAndOrderFront(nil) }
    }

    func hide() {
        guard let parent = panel.parent else { return }
        if panel.isKeyWindow { parent.makeKey() }  // (the browser window has the keyboard again, at once)
        let gone = { [weak self] in
            guard let self, !self.model.bool("shown") else { return }  // (opened again meanwhile)
            self.panel.parent?.removeChildWindow(self.panel)
            self.panel.orderOut(nil)
        }
        guard model.bool("takes_keys"), !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { gone(); return }
        panel.ignoresMouseEvents = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.12) { gone() }  // (the page fades itself out: its "shown")
    }
}

/// ⌃Tab's cards: the tabs used most recently, a picture of each page, the one you'd go to ringed.
struct TabSwitcherView: View {
    @ObservedObject var model: PageModel

    private var tabs: [JSON] { model.state["tabs"] as? [JSON] ?? [] }
    private var frames: [[CGFloat]] {
        (model.state["frames"] as? [[NSNumber]] ?? []).map { $0.map { CGFloat($0.doubleValue) } }
    }

    var body: some View {
        let index = (model.state["index"] as? NSNumber)?.intValue ?? 0
        ZStack(alignment: .topLeading) {
            Color.black.opacity(0.27).contentShape(Rectangle()).onTapGesture { model.act("cancel") }
            if let all = (model.state["around"] as? [NSNumber])?.map({ CGFloat($0.doubleValue) }), all.count == 4 {
                RoundedRectangle(cornerRadius: 20, style: .continuous).fill(.regularMaterial)
                    .overlay(RoundedRectangle(cornerRadius: 20, style: .continuous).strokeBorder(.primary.opacity(0.1)))
                    .shadow(color: .black.opacity(0.25), radius: 24, y: 8)
                    .frame(width: all[2], height: all[3]).offset(x: all[0], y: all[1])
            }
            ForEach(Array(zip(tabs, frames).enumerated()), id: \.offset) { i, pair in
                let (tab, r) = pair
                card(tab, on: i == index, width: r[2], height: r[3]).offset(x: r[0], y: r[1])
                    .onTapGesture { model.act("choose", ["index": i]) }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .accessibilityHidden(true)  // (Python says which tab it's on, as it moves)
    }

    private func card(_ tab: JSON, on: Bool, width: CGFloat, height: CGFloat) -> some View {
        let words: CGFloat = 38
        return VStack(alignment: .leading, spacing: 0) {
            ZStack {
                if let picture = model.images["page:\(tab.str("id"))"], tab.flag("pictured") {
                    Image(nsImage: picture).resizable().interpolation(.high).aspectRatio(contentMode: .fill)
                        .frame(width: width - 12, height: height - words - 6, alignment: .top)
                } else {
                    Rectangle().fill(.tint.opacity(0.22))
                    if let icon = model.images["icon:\(tab.str("id"))"] {
                        Image(nsImage: icon).resizable().interpolation(.high).frame(width: 32, height: 32)
                    }
                }
            }
            .frame(width: width - 12, height: height - words - 6, alignment: .top)
            .clipShape(RoundedRectangle(cornerRadius: 7, style: .continuous))
            .padding(6)
            VStack(alignment: .leading, spacing: 1) {
                Text(verbatim: tab.str("title")).font(.system(size: 12, weight: .semibold))
                Text(verbatim: tab.str("site")).font(.system(size: 10)).foregroundStyle(.secondary)
            }
            .lineLimit(1).truncationMode(.tail).padding(.horizontal, 10).offset(y: -2)
        }
        .frame(width: width, height: height, alignment: .top)
        .background(RoundedRectangle(cornerRadius: 11, style: .continuous).fill(.primary.opacity(0.06)))
        .overlay(RoundedRectangle(cornerRadius: 13, style: .continuous).strokeBorder(.tint, lineWidth: on ? 2.5 : 0).padding(-2))
        .contentShape(Rectangle())
    }
}

// The welcome tour, and importing from another browser. What it says and where it's up to come from Python
// (welcome_native.py), which does what's pressed; the pictures (a little Eclipse window in your Space's colors) are drawn
// here.

import AppKit
import SwiftUI

struct WelcomeView: View {
    @ObservedObject var model: PageModel
    @Environment(\.accessibilityReduceMotion) private var still

    private var step: String { model.string("step") }
    private var steps: [String] { model.state["steps"] as? [String] ?? [] }

    var body: some View {
        VStack(spacing: 0) {
            ZStack {
                page.id(step).transition(.opacity)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
            .padding(.horizontal, 28).padding(.top, 34)
            .animation(still ? nil : .easeInOut(duration: 0.22), value: step)
            buttons.padding(.horizontal, 24).padding(.vertical, 16)
        }
        .background(.background)
        .onAppear { model.window?.styleMask.remove(.resizable) }  // (one size for every page: the buttons stay put)
    }

    @ViewBuilder private var page: some View {
        switch step {
        case "import": ImportSteps(model: model)
        case "yours": YoursPage(model: model)
        case "permissions": PermissionsPage(model: model)
        default: TourPage(step: step, words: (model.state["words"] as? JSON ?? [:])[step] as? JSON ?? [:], model: model)
        }
    }

    private var buttons: some View {
        ZStack {
            if model.bool("tour") {
                HStack(spacing: 7) {
                    ForEach(steps, id: \.self) { each in
                        Circle().fill(each == step ? AnyShapeStyle(model.mark) : AnyShapeStyle(.quaternary)).frame(width: 7, height: 7)
                    }
                }
                .accessibilityElement()
                .accessibilityLabel("Page \((steps.firstIndex(of: step) ?? 0) + 1) of \(steps.count)")
            }
            HStack {
                if model.bool("back_shown") {
                    Button("Back") { model.act("back") }.disabled(!model.bool("back"))
                }
                Spacer()
                if model.bool("skip_shown") { Button("Skip") { model.act("skip") } }
                if model.bool("go_shown") {
                    Button(model.string("go_text")) { model.act("go") }
                        .keyboardShortcut(.defaultAction).buttonStyle(.borderedProminent).disabled(!model.bool("go"))
                }
            }
        }
        .controlSize(.large)
        .frame(height: 32)  // (as tall with no buttons, on the grid of browsers)
    }
}

private struct Heading: View {
    let title: String
    let about: String
    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            Text(title).font(.title.weight(.bold)).accessibilityAddTraits(.isHeader)
            Text(about).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

// MARK: - The tour's own pages

private struct TourPage: View {
    let step: String
    let words: JSON
    @ObservedObject var model: PageModel

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            if !words.str("picture").isEmpty {
                WelcomeScene(kind: step, model: model).accessibilityElement().accessibilityLabel(words.str("picture"))
                    .accessibilityAddTraits(.isImage)
            }
            Heading(title: words.str("title"), about: words.str("about"))
            VStack(alignment: .leading, spacing: 13) {
                ForEach(Array(words.list("rows").enumerated()), id: \.offset) { _, row in
                    HStack(spacing: 12) {
                        Image(systemName: row.str("symbol")).font(.system(size: 16)).foregroundStyle(model.mark).frame(width: 24)
                            .accessibilityHidden(true)
                        Text(row.str("text")).fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: 8)
                        if !row.str("keys").isEmpty {
                            Text(row.str("keys")).font(.callout.weight(.semibold)).padding(.horizontal, 8).padding(.vertical, 3)
                                .background(RoundedRectangle(cornerRadius: 6, style: .continuous).fill(.quaternary.opacity(0.6)))
                        }
                    }
                    .accessibilityElement(children: .combine)
                }
            }
        }
        .frame(maxHeight: .infinity, alignment: .top)
    }
}

private struct YoursPage: View {
    @ObservedObject var model: PageModel

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            WelcomeScene(kind: "yours", model: model).accessibilityElement().accessibilityLabel("A window in your Space's color")
            Heading(title: "Make it yours", about: "Two quick things. Both are in Settings later, too.")
            HStack {
                Text(model.bool("is_default") ? "Eclipse is your default browser." : "Open links from other apps in Eclipse.")
                Spacer()
                if !model.bool("is_default") {
                    Button("Make Default") { model.act("default") }.disabled(model.bool("default_asked"))
                }
            }
            VStack(alignment: .leading, spacing: 10) {
                Text(verbatim: "Your Space's color (\(model.string("space"))):")
                HStack(spacing: 9) {
                    ForEach(Array((model.state["palette"] as? [JSON] ?? []).enumerated()), id: \.offset) { _, each in
                        let on = each.str("color") == model.string("color")
                        Button { model.act("color", ["color": each.str("color")]) } label: {
                            Circle().fill(Color(hex: each.str("color")) ?? .gray).frame(width: 28, height: 28)
                                .overlay { Circle().strokeBorder(.background, lineWidth: on ? 2.5 : 0).padding(2) }
                                .overlay { Circle().strokeBorder(.primary.opacity(on ? 0.8 : 0.12), lineWidth: on ? 2 : 1) }
                        }
                        .buttonStyle(.plain).help(each.str("name"))
                        .accessibilityLabel("\(each.str("name")) color").accessibilityAddTraits(on ? .isSelected : [])
                    }
                }
            }
        }
        .frame(maxHeight: .infinity, alignment: .top)
    }
}

private struct PermissionsPage: View {
    @ObservedObject var model: PageModel

    var body: some View {
        VStack(alignment: .leading, spacing: 22) {
            Heading(title: model.string("permissions_title"), about: model.string("permissions_about"))
            VStack(spacing: 0) {
                let rows = model.state["permissions"] as? [JSON] ?? []
                ForEach(Array(rows.enumerated()), id: \.offset) { i, row in
                    HStack(spacing: 12) {
                        Image(systemName: row.str("symbol")).font(.system(size: 18)).foregroundStyle(model.mark).frame(width: 28)
                            .accessibilityHidden(true)
                        VStack(alignment: .leading, spacing: 1) {
                            Text(row.str("name")).fontWeight(.medium)
                            Text(row.str("use")).font(.callout).foregroundStyle(.secondary)
                        }
                        Spacer()
                        if !row.str("said").isEmpty {
                            Label(row.str("said"), systemImage: row.flag("allowed") ? "checkmark.circle.fill" : "minus.circle")
                                .foregroundStyle(row.flag("allowed") ? AnyShapeStyle(.green) : AnyShapeStyle(.secondary)).font(.callout)
                        }
                        if !row.str("button").isEmpty {
                            Button(row.str("button")) { model.act("permission", ["kind": row.str("kind")]) }
                                .disabled(!model.bool("can_ask")).accessibilityLabel("\(row.str("button")) \(row.str("name"))")
                        }
                    }
                    .padding(.horizontal, 14).frame(height: 58)
                    if i < rows.count - 1 { Divider().padding(.leading, 54) }
                }
            }
            .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(.quaternary.opacity(0.4)))
            if !model.string("permissions_note").isEmpty {
                Text(model.string("permissions_note")).font(.callout).foregroundStyle(.secondary)
            }
        }
        .frame(maxHeight: .infinity, alignment: .top)
    }
}

// MARK: - Importing

private struct ImportSteps: View {
    @ObservedObject var model: PageModel
    @Environment(\.accessibilityReduceMotion) private var still
    @State private var arrived = false

    private var sources: [JSON] { model.state["sources"] as? [JSON] ?? [] }
    private var picking: Bool { model.string("stage", "pick") == "pick" }

    var body: some View {
        ZStack {
            if picking { grid.transition(.opacity) } else { work.transition(.opacity) }
        }
        .animation(still ? nil : .easeInOut(duration: 0.2), value: picking)
    }

    private var grid: some View {
        VStack(alignment: .leading, spacing: 16) {
            Heading(title: model.string("grid_title"), about: model.string("grid_about"))
            ScrollView {
                LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 12), count: 3), spacing: 12) {
                    ForEach(Array(sources.enumerated()), id: \.offset) { i, source in
                        BrowserTile(source: source, icon: model.images["browser:\(i)"]) { model.act("pick", ["index": i]) }
                            .scaleEffect(arrived || still ? 1 : 0.8).opacity(arrived || still ? 1 : 0)
                            .animation(still ? nil : .spring(response: 0.38, dampingFraction: 0.75).delay(Double(i) * 0.045), value: arrived)
                    }
                }
                .padding(2)  // (a tile's edge and its lift, not cut off)
            }
            .scrollIndicators(.automatic)
        }
        .onAppear { arrived = true }.onDisappear { arrived = false }
    }

    private var chosen: Int { (model.state["chosen"] as? NSNumber)?.intValue ?? -1 }

    private var work: some View {
        let stage = model.string("stage")
        return VStack(spacing: 14) {
            Journey(browser: model.images["browser:\(chosen)"], eclipse: model.images["eclipse"], stage: stage, worked: model.bool("worked"))
                .padding(.top, 20)
            Text(verbatim: model.string("import_title")).font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
            if !model.string("import_about").isEmpty {
                Text(verbatim: model.string("import_about")).foregroundStyle(.secondary).multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if stage == "choose" {
                HStack(spacing: 8) {
                    chip(model.string("things_text"), "things")
                    if model.bool("has_passwords") { chip("Passwords", "passwords") }
                }
                .padding(.top, 4)
            }
            if stage == "done" {
                VStack(spacing: 8) {
                    ForEach(Array((model.state["results"] as? [JSON] ?? []).enumerated()), id: \.offset) { _, line in
                        HStack(alignment: .firstTextBaseline, spacing: 8) {
                            Image(systemName: line.flag("ok") ? "checkmark.circle.fill" : "exclamationmark.circle.fill")
                                .foregroundStyle(line.flag("ok") ? .green : .orange)
                                .accessibilityLabel(line.flag("ok") ? "Done" : "Not done")
                            Text(verbatim: line.str("text")).fixedSize(horizontal: false, vertical: true)
                        }
                        .accessibilityElement(children: .combine)
                    }
                }
            }
            if !model.string("import_note").isEmpty {
                Text(verbatim: model.string("import_note")).font(.callout).foregroundStyle(.secondary).multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 0)
            if stage == "done" {
                Button("Import from Another Browser") { model.act("another") }.controlSize(.large)
            }
        }
        .frame(maxWidth: .infinity)
    }

    /// Something to bring: filled in with a check while it's picked, an outline with a plus while it isn't.
    private func chip(_ text: String, _ name: String) -> some View {
        let on = model.bool(name)
        return Button { model.act(name) } label: {
            HStack(spacing: 6) {
                Image(systemName: on ? "checkmark" : "plus").font(.system(size: 11, weight: .bold)).foregroundStyle(on ? AnyShapeStyle(model.mark) : AnyShapeStyle(.primary))
                Text(verbatim: text).lineLimit(1).truncationMode(.middle)
            }
            .padding(.horizontal, 13).frame(height: 30)
            .background(Capsule().fill(on ? AnyShapeStyle(.tint.opacity(0.22)) : AnyShapeStyle(.clear)))
            .overlay(Capsule().strokeBorder(.primary.opacity(on ? 0 : 0.2)))
            .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(on ? .isSelected : [])
    }
}

private struct BrowserTile: View {
    @EnvironmentObject private var model: PageModel
    let source: JSON
    let icon: NSImage?
    let pick: () -> Void
    @State private var over = false
    @Environment(\.accessibilityReduceMotion) private var still

    var body: some View {
        Button(action: pick) {
            VStack(spacing: 5) {
                Group {
                    if let icon { Image(nsImage: icon).resizable().interpolation(.high).scaledToFit() }
                    else { Image(systemName: "globe").font(.system(size: 40)).foregroundStyle(model.mark) }
                }
                .frame(width: 52, height: 52).scaleEffect(over && !still ? 1.08 : 1)
                Text(verbatim: source.str("name")).fontWeight(.semibold).lineLimit(1)
                Text(verbatim: source.str("what")).font(.caption).foregroundStyle(.secondary).lineLimit(1)
            }
            .padding(.horizontal, 6)
            .frame(maxWidth: .infinity).frame(height: 124)
            .background(RoundedRectangle(cornerRadius: 14, style: .continuous).fill(.primary.opacity(over ? 0.1 : 0.05)))
            .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).strokeBorder(.tint.opacity(over ? 0.55 : 0), lineWidth: 1.5))
            .contentShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
        }
        .buttonStyle(.plain)
        .onHover { over = $0 }
        .animation(still ? nil : .easeOut(duration: 0.12), value: over)
        .accessibilityLabel("\(source.str("name")): \(source.str("what"))")
    }
}

/// The browser on one side, Eclipse on the other, and what's coming over crossing between them.
private struct Journey: View {
    @EnvironmentObject private var model: PageModel
    let browser: NSImage?
    let eclipse: NSImage?
    let stage: String
    let worked: Bool
    @Environment(\.accessibilityReduceMotion) private var still

    var body: some View {
        HStack(spacing: 18) {
            picture(browser, 64)
            TimelineView(.animation(minimumInterval: 1 / 30, paused: stage != "going" || still)) { time in
                Canvas { context, size in
                    let going = stage == "going" && !still
                    let flow = going ? time.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 2) / 2 : 0
                    for i in 0..<7 {
                        let at = (Double(i) + (going ? flow : 0.5)) / 7
                        let dot = CGRect(x: at * size.width - 3.2, y: size.height / 2 - 3.2, width: 6.4, height: 6.4)
                        context.opacity = going ? sin(.pi * at) : 0.35  // (in from one, out into the other)
                        context.fill(Path(ellipseIn: dot), with: .color(model.mark))
                    }
                }
            }
            .frame(width: 150, height: 20)
            picture(eclipse, 68).overlay(alignment: .bottomTrailing) {
                if stage == "done" {
                    Image(systemName: worked ? "checkmark.circle.fill" : "exclamationmark.circle.fill")
                        .font(.system(size: 26)).symbolRenderingMode(.palette)
                        .foregroundStyle(.white, worked ? .green : .orange).offset(x: 8, y: 6)
                        .transition(still ? .opacity : .scale.combined(with: .opacity))
                }
            }
            .animation(.spring(response: 0.4, dampingFraction: 0.6), value: stage)
        }
        .frame(height: 84).accessibilityHidden(true)
    }

    @ViewBuilder private func picture(_ image: NSImage?, _ size: CGFloat) -> some View {
        if let image { Image(nsImage: image).resizable().interpolation(.high).scaledToFit().frame(width: size, height: size) }
        else { Color.clear.frame(width: size, height: size) }
    }
}

// MARK: - The pictures

/// The colors a little window is drawn in (a Space's).
private struct Look {
    let stops: [Color]
    let text, accent, accentText, panel, panelText, onAccent: Color
    let dark: Bool

    init(_ json: JSON) {
        func color(_ key: String) -> Color { Color(hex: json.str(key)) ?? .gray }
        stops = (json["stops"] as? [String] ?? []).compactMap { Color(hex: $0) }
        text = color("text"); accent = color("accent"); accentText = color("accent_text"); panel = color("panel")
        panelText = color("panel_text"); onAccent = color("on_accent"); dark = json.flag("dark")
    }

    var gradient: LinearGradient {
        LinearGradient(colors: stops.isEmpty ? [.gray] : stops, startPoint: .topLeading, endPoint: UnitPoint(x: 0.6, y: 1))
    }
}

private struct WelcomeScene: View {
    let kind: String
    @ObservedObject var model: PageModel
    @Environment(\.accessibilityReduceMotion) private var still
    @State private var at = 0

    private var looks: [Look] { (model.state["looks"] as? [JSON] ?? []).map(Look.init) }

    var body: some View {
        let looks = looks
        ZStack(alignment: .top) {
            if let first = looks.first {
                if kind == "hello" {
                    Rectangle().fill(first.gradient)
                    if let icon = model.images["eclipse"] {
                        Image(nsImage: icon).resizable().interpolation(.high).frame(width: 180, height: 180).frame(maxHeight: .infinity)
                    }
                } else {
                    Rectangle().fill(first.panelText.opacity(0.06))
                    MiniWindow(look: looks[at % looks.count], base: first, at: at, count: looks.count, kind: kind)
                        .frame(width: 400, height: 210).offset(y: 22)  // (its foot runs off the picture)
                }
            }
        }
        .frame(maxWidth: .infinity).frame(height: 210)
        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
        .task(id: kind) {  // (the Spaces slide while they're on screen, unless macOS is set to reduce motion)
            guard kind == "spaces", !still else { return }
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 2_200_000_000)
                if Task.isCancelled { return }
                withAnimation(.easeInOut(duration: 0.45)) { at += 1 }
            }
        }
    }
}

private struct MiniWindow: View {
    let look: Look
    let base: Look
    let at: Int
    let count: Int
    let kind: String
    private let side: CGFloat = 132

    var body: some View {
        ZStack(alignment: .topLeading) {
            Rectangle().fill(look.gradient).id(at).transition(.opacity)
            page.padding(.leading, side + 8).padding(.trailing, 8).padding(.top, 8)
            ZStack { MiniTabs(look: look, which: at % max(count, 1)).id(at).transition(.push(from: .trailing)) }
                .frame(width: side, height: 210).clipped()
            HStack(spacing: 4) {
                ForEach(["#ff5f57", "#febc2e", "#28c840"], id: \.self) { Circle().fill(Color(hex: $0) ?? .gray).frame(width: 8, height: 8) }
            }
            .padding(.leading, 11).padding(.top, 10)
            if kind == "spaces" {  // (a dot each at the foot of the sidebar, the one you're in lit)
                HStack(spacing: 7) {
                    ForEach(0..<count, id: \.self) { Circle().fill(look.accentText.opacity($0 == at % count ? 1 : 0.35)).frame(width: 9, height: 9) }
                }
                .frame(width: side).padding(.top, 170)
            }
            if kind == "sidebar" {  // (which part is which, named beside it over the page)
                ForEach([("Favorites", 41.0), ("Pinned", 80.0), ("Today", 133.0)], id: \.0) { name, y in
                    Text(name).font(.system(size: 11, weight: .semibold)).foregroundStyle(base.onAccent)
                        .padding(.horizontal, 9).frame(height: 20).background(Capsule().fill(base.accent))
                        .offset(x: side + 2, y: y - 10)
                }
            }
            if kind == "command" { command }
        }
        .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
    }

    private var page: some View {
        VStack(alignment: .leading, spacing: 8) {
            Capsule().fill(base.panelText.opacity(0.16)).frame(width: 110, height: 10).padding(.bottom, 5)
            ForEach([210.0, 190, 204, 150], id: \.self) { Capsule().fill(base.panelText.opacity(0.08)).frame(width: $0, height: 7) }
        }
        .padding(.leading, 18).padding(.top, 20)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(RoundedRectangle(cornerRadius: 7, style: .continuous).fill(Color(hex: base.dark ? "#1b1b1e" : "#ffffff") ?? .white))
    }

    private var command: some View {
        let rows = [("Search for “weather”", "Search"), ("Weekend weather", "Open tab"), ("weather.example", "History")]
        return ZStack(alignment: .top) {
            Color.black.opacity(0.28)
            VStack(spacing: 0) {
                HStack(spacing: 1) {
                    Text("weather").font(.system(size: 13))
                    Rectangle().fill(base.accentText).frame(width: 1.5, height: 16)
                    Spacer()
                }
                .padding(.horizontal, 16).frame(height: 36)
                Rectangle().fill(base.panelText.opacity(0.1)).frame(height: 1)
                VStack(spacing: 2) {
                    ForEach(rows, id: \.0) { name, what in
                        HStack {
                            Text(name)
                            Spacer()
                            Text(what).opacity(0.5)
                        }
                        .font(.system(size: 11)).padding(.horizontal, 10).frame(height: 24)
                        .background(RoundedRectangle(cornerRadius: 6, style: .continuous).fill(base.accent.opacity(name == rows[0].0 ? 0.25 : 0)))
                    }
                }
                .padding(6)
            }
            .foregroundStyle(base.panelText)
            .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(base.panel).shadow(color: .black.opacity(0.3), radius: 10, y: 3))
            .frame(width: 270).padding(.top, 34)
        }
    }
}

private struct MiniTabs: View {
    let look: Look
    let which: Int

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 4.6) {
                ForEach(0..<4, id: \.self) { _ in RoundedRectangle(cornerRadius: 6, style: .continuous).fill(look.text.opacity(0.13)).frame(width: 25, height: 22) }
            }
            .padding(.top, 30).padding(.bottom, 9)
            ForEach(0..<5, id: \.self) { n in
                HStack(spacing: 6) {
                    Circle().fill(look.accentText.opacity(n < 2 ? 0.9 : 0.5)).frame(width: 8, height: 8)
                    Capsule().fill(look.text.opacity(0.4)).frame(width: CGFloat(40 + (n * 23 + which * 17) % 46), height: 6)
                    Spacer(minLength: 0)
                }
                .padding(.horizontal, 5).frame(width: 118, height: 17)
                .background(RoundedRectangle(cornerRadius: 5, style: .continuous).fill(look.text.opacity(n == (2 + which) % 5 ? 0.18 : 0)))
                .padding(.bottom, 1)
                if n == 1 { Rectangle().fill(look.text.opacity(0.2)).frame(width: 118, height: 1).padding(.vertical, 4) }
            }
            Spacer(minLength: 0)
        }
        .padding(.leading, 9)
    }
}

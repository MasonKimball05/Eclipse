// The small windows: "Add this extension?" (and a userscript) and Send Feedback. What each says
// comes from Python (ext/install_dialog.py, feedback.py), which does what's pressed.

import AppKit
import SwiftUI

private struct ContentHeight: PreferenceKey {
    static let defaultValue: CGFloat = 0
    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) { value = max(value, nextValue()) }
}

/// A window as tall as what's in it (to `most`, then it scrolls), with the buttons under it always in sight.
private struct FittedWindow<Content: View, Buttons: View>: View {
    let model: PageModel
    var most: CGFloat = 620
    @ViewBuilder let content: () -> Content
    @ViewBuilder let buttons: () -> Buttons
    @State private var bar: CGFloat = 0
    @State private var tall: CGFloat = 0

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                content().background(GeometryReader { g in Color.clear.preference(key: ContentHeight.self, value: g.size.height) })
            }
            .onPreferenceChange(ContentHeight.self) { tall = $0; fit() }
            Divider()
            buttons().background(GeometryReader { g in
                Color.clear.onAppear { bar = g.size.height; fit() }.onChange(of: g.size.height) { bar = $0; fit() }
            })
        }
        .background(.background)
    }

    private func fit() {
        guard tall > 0, bar > 0, let window = model.window else { return }
        let title = window.frame.height - window.contentLayoutRect.height  // (its title bar: what's under it is moved down)
        let height = min(tall + bar + 1 + title, most)
        guard abs(window.frame.height - height) > 1 else { return }
        DispatchQueue.main.async {  // (not while it's being laid out)
            var frame = window.frame
            frame.origin.y += frame.height - height
            frame.size.height = height
            window.setFrame(frame, display: true, animate: false)
        }
    }
}

/// An extension or a userscript about to be added: what it is, and what it will be able to do. Its own name and words are
/// shown as they are (verbatim), so it can't dress itself up or hide what this says about it.
struct AddExtensionView: View {
    @ObservedObject var model: PageModel
    @State private var details = false

    private var able: [JSON] { model.state["able"] as? [JSON] ?? [] }
    private var notes: [String] { model.state["notes"] as? [String] ?? [] }

    var body: some View {
        FittedWindow(model: model) {
            VStack(alignment: .leading, spacing: 14) {
                HStack(alignment: .top, spacing: 14) {
                    Group {
                        if let icon = model.images["icon"] {
                            Image(nsImage: icon).resizable().interpolation(.high).scaledToFit().accessibilityHidden(true)
                        } else {
                            Image(systemName: model.string("symbol", "puzzlepiece.extension")).font(.system(size: 34, weight: .light))
                                .foregroundStyle(.tint).accessibilityHidden(true)
                        }
                    }
                    .frame(width: 48, height: 48)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(verbatim: model.string("name")).font(.title2.weight(.semibold)).lineLimit(3)
                        Text(verbatim: model.string("version")).font(.callout).foregroundStyle(.secondary)
                    }
                    Spacer(minLength: 0)
                }
                if !model.string("about").isEmpty { words(model.string("about")) }
                words(model.string("able_title")).fontWeight(.medium)
                if !able.isEmpty {
                    VStack(alignment: .leading, spacing: 9) {
                        ForEach(Array(able.enumerated()), id: \.offset) { _, item in
                            HStack(alignment: .firstTextBaseline, spacing: 10) {
                                Image(systemName: item.str("symbol")).foregroundStyle(.tint).frame(width: 20).accessibilityHidden(true)
                                words(item.str("text"))
                            }
                        }
                    }
                }
                ForEach(Array(notes.enumerated()), id: \.offset) { _, note in
                    words(note).font(.callout).foregroundStyle(.secondary)
                }
                if details || model.bool("show_details") {
                    words(model.string("details")).font(.callout).foregroundStyle(.secondary).textSelection(.enabled)
                }
            }
            .padding(.horizontal, 24).padding(.top, 24).padding(.bottom, 18)
            .frame(maxWidth: .infinity, alignment: .leading)
        } buttons: {
            HStack {
                if !model.string("details").isEmpty {
                    Button(details ? "Hide Details" : "Details") { details.toggle() }
                }
                Spacer()
                Button("Cancel") { model.act("cancel") }.keyboardShortcut(.cancelAction)
                Button(model.string("action", "Add")) { model.act("add") }
                    .keyboardShortcut(.defaultAction).buttonStyle(.borderedProminent)
            }
            .controlSize(.large)
            .padding(.horizontal, 20).padding(.vertical, 14)
        }
    }

    private func words(_ text: String) -> Text { Text(verbatim: text) }
}

/// Send Feedback: what happened, in your words, and the technical details if you leave them in (all of them readable).
struct FeedbackView: View {
    @ObservedObject var model: PageModel
    @State private var said = ""
    @State private var include = true
    @State private var reading = false
    @FocusState private var writing: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            VStack(alignment: .leading, spacing: 4) {
                Text(model.string("heading")).font(.title.weight(.bold))
                Text(model.string("about")).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            ZStack(alignment: .topLeading) {
                TextEditor(text: $said).font(.body).scrollContentBackground(.hidden).focused($writing).padding(8)
                    .accessibilityLabel("What happened")
                if said.isEmpty {
                    Text("I was… / It would be nice if…").foregroundStyle(.tertiary).padding(.horizontal, 13).padding(.vertical, 8)
                        .allowsHitTesting(false).accessibilityHidden(true)
                }
            }
            .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(.quaternary.opacity(0.5)))
            .frame(minHeight: 110)
            HStack {
                Toggle("Include technical details: version, macOS, recent error and crash logs", isOn: $include)
                Spacer(minLength: 8)
                Button(reading ? "Hide" : "See Them") { reading.toggle() }.buttonStyle(.link).disabled(!include)
            }
            if reading && include {
                ScrollView {
                    Text(verbatim: model.string("details")).font(.system(size: 11, design: .monospaced)).textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading).padding(10)
                }
                .frame(height: 150)
                .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(.quaternary.opacity(0.3)))
            }
            HStack {
                Spacer()
                Button("Copy Report") { send("copy") }
                Button("Open GitHub Issue") { send("issue") }.buttonStyle(.borderedProminent)
            }
            .controlSize(.large)
        }
        .padding(.horizontal, 24).padding(.top, 34).padding(.bottom, 20)
        .background(.background)
        .onAppear { writing = true }
        .onChange(of: model.string("test_said")) { said = $0 }  // (the tests': as if typed)
    }

    private func send(_ name: String) { model.act(name, ["said": said, "include": include]) }
}

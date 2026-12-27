// Release Notes (browser/release_notes.py): the parts of the app that changed on the left, with a dot till you've
// looked at each, and on the right what's new, changed and fixed in the one you're on.
// State: "app", "updated", "releases": [{version, areas: [{name, symbol, settings, unseen, groups: [{kind, title,
// notes}]}]}]. Actions: seen {version, area}, settings {page}, close.

import SwiftUI

struct ReleaseNotesView: View {
    @ObservedObject var model: PageModel
    @State private var release = 0
    @State private var selection: String?
    @State private var seen: Set<String> = []

    private var releases: [JSON] { model.state["releases"] as? [JSON] ?? [] }
    private var shown: JSON { releases.indices.contains(release) ? releases[release] : [:] }
    private var areas: [JSON] { shown.list("areas") }
    private var area: JSON? { areas.first { $0.str("name") == selection } ?? areas.first }

    var body: some View {
        NavigationSplitView {
            List(selection: $selection) {
                Section {
                    ForEach(areas, id: \.areaName) { area in
                        HStack {
                            Label(area.str("name"), systemImage: area.str("symbol"))
                            Spacer()
                            if area.flag("unseen"), !seen.contains(area.str("name")) {
                                Circle().fill(.tint).frame(width: 7, height: 7).accessibilityLabel("Not looked at yet")
                            }
                        }
                        .tag(area.str("name"))
                    }
                } header: {
                    Text(release == 0 ? "What changed" : "Changed in \(shown.str("version"))")
                }
            }
            .safeAreaInset(edge: .top) { heading }
            .navigationSplitViewColumnWidth(min: 200, ideal: 226, max: 300)
        } detail: {
            VStack(spacing: 0) {
                if let area { AreaNotes(area: area, model: model).id("\(release) \(area.str("name"))") }
                Divider()
                HStack {
                    Spacer()
                    Button("Done") { model.act("close") }
                        .keyboardShortcut(.defaultAction)
                        .controlSize(.large)
                }
                .padding(.horizontal, 20)
                .padding(.vertical, 12)
            }
        }
        .onAppear { selection = areas.first?.str("name"); look(selection) }
        .onChange(of: selection) { look($0) }
        .onChange(of: release) { _ in selection = areas.first?.str("name") }
    }

    /// Eclipse, its version and the one before; with notes for more than one version, which to read.
    private var heading: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 10) {
                Image(nsImage: NSApp.applicationIconImage).resizable().frame(width: 34, height: 34)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 1) {
                    Text(model.string("app")).font(.headline)
                    if !model.string("updated").isEmpty {
                        Text(model.string("updated")).font(.caption).foregroundStyle(.secondary)
                    }
                }
            }
            if releases.count > 1 {
                Picker("Version", selection: $release) {
                    ForEach(Array(releases.enumerated()), id: \.offset) { i, one in Text(one.str("version")).tag(i) }
                }
                .labelsHidden()
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
    }

    private func look(_ name: String?) {
        guard release == 0, let name, !seen.contains(name) else { return }
        seen.insert(name)
        model.act("seen", ["version": shown.str("version"), "area": name])
    }
}

private extension Dictionary where Key == String, Value == Any {
    var areaName: String { str("name") }
}

/// One part's notes: a card each for what's new, changed and fixed.
private struct AreaNotes: View {
    let area: JSON
    let model: PageModel

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                HStack(spacing: 12) {
                    Image(systemName: area.str("symbol")).font(.title).foregroundStyle(.tint).frame(width: 36)
                        .accessibilityHidden(true)
                    Text(area.str("name")).font(.title.weight(.bold))
                    Spacer()
                    if !area.str("settings").isEmpty {
                        Button("Open Settings") { model.act("settings", ["page": area.str("settings")]) }
                    }
                }
                ForEach(Array(area.list("groups").enumerated()), id: \.offset) { _, group in
                    VStack(alignment: .leading, spacing: 8) {
                        Text(group.str("title")).font(.headline)
                        card(group.str("kind"), group["notes"] as? [String] ?? [])
                    }
                }
            }
            .padding(.horizontal, 24)
            .padding(.vertical, 18)
        }
    }

    private func card(_ kind: String, _ notes: [String]) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(Array(notes.enumerated()), id: \.offset) { i, note in
                if i > 0 { Divider() }
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    if kind == "new" { Image(systemName: "plus.circle.fill").foregroundStyle(.tint).accessibilityHidden(true) }
                    Text(markdown: note)
                        .fixedSize(horizontal: false, vertical: true)
                        .textSelection(.enabled)
                }
                .padding(.vertical, 11)
            }
        }
        .padding(.horizontal, 14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.quaternary.opacity(0.5), in: RoundedRectangle(cornerRadius: 10))
    }
}

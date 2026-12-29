// The Privacy Report (browser/privacy_report.py): every site down the side, and for the one you're on (or all of them) what
// it asked for and whether it was given, what you gave it, what Eclipse did, and who tried to track you.
// State: "list": [{name, said}], "chosen" ("" for every site), "where", "asked"/"gave": [{name, symbol, said, given}],
// "did": [{name, symbol, said}], "companies"/"sites": [{name, count, detail}], "always". Actions: pick {site}, close.

import SwiftUI

struct PrivacyReportView: View {
    @ObservedObject var model: PageModel
    @State private var selection: String? = ""
    @State private var query = ""

    private var sites: [JSON] {
        let all = model.state["list"] as? [JSON] ?? []
        return query.isEmpty ? all : all.filter { $0.str("name").localizedCaseInsensitiveContains(query) }
    }

    var body: some View {
        NavigationSplitView {
            List(selection: $selection) {
                if query.isEmpty {
                    Label("Every Site", systemImage: "checkmark.shield").tag("")
                }
                Section("Sites") {
                    ForEach(sites, id: \.siteName) { site in
                        VStack(alignment: .leading, spacing: 1) {
                            Text(verbatim: site.str("name")).lineLimit(1).truncationMode(.middle)
                            if !site.str("said").isEmpty {
                                Text(verbatim: site.str("said")).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                            }
                        }
                        .padding(.vertical, 1)
                        .accessibilityElement(children: .combine)
                        .tag(site.str("name"))
                    }
                }
            }
            .searchable(text: $query, placement: .sidebar, prompt: "Find a site")
            .navigationSplitViewColumnWidth(min: 200, ideal: 240, max: 320)
        } detail: {
            VStack(spacing: 0) {
                SiteReport(model: model).id(model.string("chosen"))
                Divider()
                HStack {
                    Spacer()
                    Button("Done") { model.act("close") }.keyboardShortcut(.defaultAction).controlSize(.large)
                }
                .padding(.horizontal, 20).padding(.vertical, 12)
            }
        }
        .background { Button("") { model.act("close") }.keyboardShortcut(.cancelAction).hidden() }  // (Esc, too)
        .onAppear { selection = model.string("chosen") }
        .onChange(of: selection) { site in
            if let site, site != model.string("chosen") { model.act("pick", ["site": site]) }
        }
    }
}

private extension Dictionary where Key == String, Value == Any {
    var siteName: String { str("name") }
}

private struct SiteReport: View {
    @ObservedObject var model: PageModel

    private func rows(_ key: String) -> [JSON] { model.state[key] as? [JSON] ?? [] }
    private var one: Bool { !model.string("chosen").isEmpty }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(verbatim: one ? model.string("chosen") : "Privacy Report").font(.largeTitle.weight(.bold))
                        .lineLimit(1).minimumScaleFactor(0.6).truncationMode(.middle)
                    Text(verbatim: model.string("where")).foregroundStyle(.secondary)
                }
                card(one ? "What it asked for" : "What sites asked for", rows("asked"), none: one ? "It hasn't asked for anything." : "No site has asked for anything.")
                if !rows("gave").isEmpty { card(one ? "What you gave it" : "What you gave sites", rows("gave")) }
                card("What Eclipse did", rows("did"))
                bars("Who tried to track you", rows("companies"))
                bars("Sites that tried hardest", rows("sites"))
                Text(verbatim: model.string("always")).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, 28).padding(.vertical, 24)
            .frame(maxWidth: 720, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
    }

    @ViewBuilder private func card(_ title: String, _ rows: [JSON], none: String = "") -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(title).font(.headline).accessibilityAddTraits(.isHeader)
            VStack(alignment: .leading, spacing: 0) {
                if rows.isEmpty { Text(none).foregroundStyle(.secondary).padding(14) }
                ForEach(Array(rows.enumerated()), id: \.offset) { i, row in
                    if i > 0 { Divider().padding(.leading, 48) }
                    HStack(alignment: .center, spacing: 12) {
                        Image(systemName: row.str("symbol")).font(.title3).foregroundStyle(.tint).frame(width: 24).accessibilityHidden(true)
                        VStack(alignment: .leading, spacing: 1) {
                            Text(verbatim: row.str("name"))
                            Text(verbatim: row.str("said")).font(.callout).foregroundStyle(.secondary)
                        }
                        .fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: 8)
                        answer(row.str("given"))
                    }
                    .padding(.horizontal, 12).padding(.vertical, 9)
                    .accessibilityElement(children: .combine)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(.quaternary.opacity(0.5)))
        }
    }

    /// Said in words, not by color alone.
    @ViewBuilder private func answer(_ given: String) -> some View {
        switch given {
        case "yes": Label("Given", systemImage: "checkmark.circle.fill").foregroundStyle(.orange)
        case "no": Label("Not given", systemImage: "xmark.shield.fill").foregroundStyle(.green)
        case "some": Label("Sometimes", systemImage: "circle.lefthalf.filled").foregroundStyle(.secondary)
        default: EmptyView()
        }
    }

    @ViewBuilder private func bars(_ title: String, _ rows: [JSON]) -> some View {
        if !rows.isEmpty {
            let most = max(rows.compactMap { ($0["count"] as? NSNumber)?.doubleValue }.max() ?? 1, 1)
            VStack(alignment: .leading, spacing: 10) {
                Text(title).font(.headline).accessibilityAddTraits(.isHeader)
                ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                    let count = (row["count"] as? NSNumber)?.doubleValue ?? 0
                    VStack(alignment: .leading, spacing: 4) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(verbatim: row.str("name")).lineLimit(1)
                            Text(verbatim: row.str("detail")).font(.caption).foregroundStyle(.secondary).lineLimit(1).truncationMode(.tail)
                            Spacer(minLength: 12)
                            Text(Int(count).formatted()).monospacedDigit().foregroundStyle(.secondary)
                        }
                        GeometryReader { g in
                            Capsule().fill(.quaternary.opacity(0.5))
                            Capsule().fill(.tint).frame(width: max(4, g.size.width * count / most))
                        }
                        .frame(height: 4).accessibilityHidden(true)
                    }
                    .help(row.str("detail"))
                    .accessibilityElement(children: .combine)
                }
            }
        }
    }
}

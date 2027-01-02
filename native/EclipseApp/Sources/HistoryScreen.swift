// History, by day: a plain system list.

import EclipseKit
import SwiftUI

struct HistoryScreen: View {
    @Environment(Browser.self) private var browser
    @Environment(\.dismiss) private var dismiss
    @State private var query = ""

    private var days: [(day: Date, visits: [Visit])] {
        let found = browser.history.visits.filter {
            query.isEmpty || $0.title.localizedCaseInsensitiveContains(query) || $0.url.localizedCaseInsensitiveContains(query)
        }
        return Dictionary(grouping: found) { Calendar.current.startOfDay(for: $0.last) }.sorted { $0.key > $1.key }
            .map { ($0.key, $0.value.sorted { $0.last > $1.last }) }
    }

    var body: some View {
        let days = days
        NavigationStack {
            List {
                ForEach(days, id: \.day) { day, visits in
                    Section(day.formatted(.relative(presentation: .named).calendarDay)) {
                        ForEach(visits) { visit in
                            Button {
                                browser.open(visit.url)
                                dismiss()
                            } label: {
                                LabeledContent {
                                    Text(visit.last, style: .time)
                                } label: {
                                    Text(visit.title.isEmpty ? siteHost(visit.url) : visit.title).lineLimit(1)
                                    Text(Suggest.key(visit.url)).lineLimit(1)
                                }
                            }
                            .tint(.primary)
                        }
                        .onDelete { at in at.map { visits[$0] }.forEach(browser.forget) }
                    }
                }
            }
            .overlay {
                if days.isEmpty {
                    if query.isEmpty { ContentUnavailableView("No History Yet", systemImage: "clock") } else { ContentUnavailableView.search(text: query) }
                }
            }
            .searchable(text: $query, prompt: "Search History")
            .navigationTitle("History")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done", role: .close) { dismiss() } } }
        }
    }
}

private extension Date.RelativeFormatStyle {
    /// "today", "yesterday", "3 days ago", as a heading.
    var calendarDay: Self {
        var style = self
        style.allowedFields = [.day, .week, .month, .year]
        style.capitalizationContext = .beginningOfSentence
        return style
    }
}

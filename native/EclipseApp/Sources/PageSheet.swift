// What you can do with the page you're on, in a sheet over it: the page stays in sight, and its text size can be changed
// a few times without opening this again.

import EclipseKit
import SwiftUI

struct PageSheet: View {
    @Environment(Browser.self) private var browser
    @Environment(\.dismiss) private var dismiss
    let tab: WebTab

    var body: some View {
        List {
            Section {
                HStack(spacing: 12) {
                    action("Find on Page", "text.page.badge.magnifyingglass") { browser.then { tab.find() } }
                    if let link = tab.link {
                        ShareLink(item: link) { face("Share", "square.and.arrow.up") }.buttonStyle(.plain)
                        action("Copy Link", "link") {
                            UIPasteboard.general.url = link
                            dismiss()
                        }
                    }
                    action("Private Tab", "eyeglasses") { browser.newTab(privately: true) }
                }
                .listRowInsets(EdgeInsets(top: 0, leading: 4, bottom: 14, trailing: 4))  // (the row's round corners cut off what is in them)
                .listRowBackground(Color.clear)
            }
            Section {
                Stepper {
                    HStack {
                        Label("Text Size", systemImage: "textformat.size")
                        Spacer()
                        Text(tab.zoom, format: .percent.precision(.fractionLength(0))).foregroundStyle(.secondary).monospacedDigit().lineLimit(1).fixedSize()
                    }
                } onIncrement: {
                    tab.zoom(to: tab.zoom + 0.1)
                } onDecrement: {
                    tab.zoom(to: tab.zoom - 0.1)
                }
                Toggle("Desktop Site", systemImage: "desktopcomputer", isOn: Binding { tab.desktop } set: { tab.askForDesktop($0) })
            }
            .disabled(tab.problem != nil)
            LibraryButtons()
            Section {
                Button("Close Tab", systemImage: "xmark", role: .destructive) {
                    dismiss()
                    browser.close(tab)
                }
            }
        }
        .listSectionSpacing(.compact)
        .scrollContentBackground(.hidden)
        .safeAreaBar(edge: .top) { bar }
        .tint(.primary)
        .presentationDetents([.medium, .large])
        .presentationDragIndicator(.visible)
    }

    private var bar: some View {
        HStack(spacing: 24) {
            Button("Back", systemImage: "chevron.backward") { tab.back() }.disabled(!tab.canGoBack && !tab.aside)
            Button("Forward", systemImage: "chevron.forward") { tab.forward() }.disabled(!tab.canGoForward)
            Button { browser.editAddress() } label: {
                HStack(spacing: 5) {
                    if tab.isPrivate { Image(systemName: "eyeglasses").accessibilityLabel("Private") }
                    if tab.url.hasPrefix("http://") { Image(systemName: "lock.open").accessibilityLabel("Not encrypted") }
                    Text(siteHost(tab.url)).lineLimit(1).truncationMode(.head).minimumScaleFactor(0.75)
                }
                .frame(maxWidth: .infinity)
            }
            .accessibilityIdentifier("address")
            .accessibilityLabel("Address")
            .accessibilityValue(siteHost(tab.url))
            if tab.isLoading {
                Button("Stop", systemImage: "xmark") { tab.stop() }
            } else {
                Button("Reload", systemImage: "arrow.clockwise") { tab.reload() }
            }
        }
        .labelStyle(.iconOnly)
        .font(.title3)
        .padding(.horizontal, 20)
        .frame(minHeight: 52)
        .glassEffect(.regular.interactive())
        .padding(.horizontal)
        .padding(.top, 24)
    }

    private func action(_ name: String, _ symbol: String, _ then: @escaping () -> Void) -> some View {
        Button(action: then) { face(name, symbol) }.buttonStyle(.plain)
    }

    private func face(_ name: String, _ symbol: String) -> some View {
        VStack(spacing: 6) {
            Image(systemName: symbol).font(.title2)
                .frame(maxWidth: .infinity, minHeight: 60)
                .background(Color(uiColor: .secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 20))
            Text(name).font(.caption).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.8)
                .dynamicTypeSize(...DynamicTypeSize.xLarge)  // (four to a row: larger, they would be cut short)
        }
        .contentShape(Rectangle())
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(name)
    }
}

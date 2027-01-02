// Settings: the system's own form, and only what there's a reason to change.

import EclipseKit
import SwiftUI
import WebKit

struct SettingsScreen: View {
    @Environment(Browser.self) private var browser
    @Environment(SyncStore.self) private var sync
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL
    @State private var clearing = false
    @State private var cleared = false

    var body: some View {
        @Bindable var browser = browser
        NavigationStack {
            Form {
                Section {
                    NavigationLink { SpacesSettings() } label: {
                        LabeledContent { Text(sync.hasFolder ? sync.problem == nil ? "Connected" : "Needs Attention" : "Not Set Up") } label: {
                            Label("Spaces", systemImage: "rectangle.stack")
                        }
                    }
                }
                Section("Tabs") {
                    Picker("Open Eclipse To", selection: $browser.choices.opensTo) {
                        ForEach(Browser.OpensTo.allCases) { Text($0.name).tag($0) }
                    }
                    Picker("Close Unused Tabs", selection: $browser.choices.tidyHours) {
                        ForEach(Tidy.hours, id: \.self) { Text(SpaceScreen.after($0)).tag($0) }
                    }
                }
                Section {
                    Picker("Search With", selection: $browser.choices.engine) {
                        ForEach(SearchEngine.allCases) { Text($0.name).tag($0) }
                    }
                    Toggle("Suggest Pages from History", isOn: $browser.choices.suggestsHistory)
                    if !browser.choices.hiddenSites.isEmpty {
                        Button("Show \(browser.choices.hiddenSites.count) Hidden Sites in Most Visited") { browser.choices.hiddenSites = [] }
                    }
                } header: {
                    Text("Search")
                } footer: {
                    Text("Suggestions, and the sites under Most Visited, come from this device only. What you type isn't sent anywhere until you search.")
                }
                Section {
                    Picker("Appearance", selection: $browser.choices.look) {
                        ForEach(Browser.Look.allCases) { Text($0.name).tag($0) }
                    }
                    Stepper(value: $browser.choices.textSize, in: 0.5...3, step: 0.1) {
                        LabeledContent("Text Size") { Text(browser.choices.textSize, format: .percent.precision(.fractionLength(0))).monospacedDigit() }
                    }
                    if !browser.choices.zoom.isEmpty {
                        NavigationLink { SiteSizes() } label: { LabeledContent("Sites with Their Own Size", value: "\(browser.choices.zoom.count)") }
                    }
                    Toggle("Always Ask for Desktop Sites", isOn: $browser.choices.desktop)
                } header: {
                    Text("Pages")
                } footer: {
                    Text("Desktop sites are for tabs you open from now on. Each page's ••• menu can change it for that tab.")
                }
                Section {
                    NavigationLink("Website Data") { WebsiteData() }
                    Button("Camera, Microphone and Location") {
                        if let link = URL(string: UIApplication.openSettingsURLString) { openURL(link) }
                    }
                    Button(cleared ? "Cleared" : "Clear History and Website Data…", role: .destructive) { clearing = true }.disabled(cleared)
                        .confirmationDialog("Clear History and Website Data?", isPresented: $clearing, titleVisibility: .visible) {
                            Button("Last Hour", role: .destructive) { clear(since: .now.addingTimeInterval(-3600)) }
                            Button("Today", role: .destructive) { clear(since: Calendar.current.startOfDay(for: .now)) }
                            Button("Everything", role: .destructive) { clear(since: .distantPast) }
                        } message: {
                            Text("This can sign you out of sites on this device. Your open tabs, downloads and Spaces stay.")
                        }
                } header: {
                    Text("Privacy")
                } footer: {
                    Text("Camera, microphone and location are chosen in your device's own Settings.")
                }
                Section("About") {
                    LabeledContent("Version", value: Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "")
                    Button("Eclipse on GitHub") {
                        browser.open("https://github.com/MasonKimball05/Eclipse")
                        dismiss()
                    }
                }
            }
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done", role: .close) { dismiss() } } }
        }
    }

    private func clear(since: Date) {
        Task {
            await browser.clear(since: since)
            cleared = true
        }
    }
}

/// Where your Spaces come from: the folder, and the computers that write to it.
private struct SpacesSettings: View {
    @Environment(Browser.self) private var browser
    @Environment(SyncStore.self) private var sync
    @State private var stopping = false

    var body: some View {
        @Bindable var sync = sync
        Form {
            if sync.hasFolder {
                Section {
                    LabeledContent("Folder", value: sync.folderName)
                    if sync.waiting > 0 { LabeledContent("Coming from iCloud", value: "\(sync.waiting)") }
                    Button("Change Folder…") { sync.choosing = true }
                } footer: {
                    Text(sync.problem ?? "Eclipse only reads it. Changes you make on your computers show here when you open Eclipse.")
                }
                if !sync.devices.isEmpty {
                    Section("Your Computers") {
                        ForEach(sync.devices) { one in
                            LabeledContent(one.name) { Text(min(one.written, .now), format: .relative(presentation: .named)) }
                        }
                    }
                }
                if !browser.spaces.isEmpty {
                    Section {
                        ForEach(browser.spaces) { space in
                            Toggle(space.title, isOn: Binding { browser.shown.contains(space) } set: {
                                browser.choices.spaces[space.id, default: SpaceChoices()].hidden = !$0
                            })
                            .disabled(browser.shown == [space])
                        }
                    } header: {
                        Text("Show on This Device")
                    } footer: {
                        Text("The tabs open in one you hide are shown in the first Space. Its theme and settings are under the palette on your tabs screen.")
                    }
                }
                Section {
                    Button("Stop Showing Spaces", role: .destructive) { stopping = true }
                        .confirmationDialog("Stop Showing Spaces?", isPresented: $stopping, titleVisibility: .visible) {
                            Button("Stop", role: .destructive) { sync.forget() }
                        } message: {
                            Text("They stay on your computers, and the folder stays as it is. Your open tabs here are all in Today.")
                        }
                }
            } else {
                Section {
                    Button("Choose the Eclipse Sync Folder…") { sync.choosing = true }
                } footer: {
                    Text("Turn on Sync in Eclipse on your computer (Settings → General → Sync), then pick “\(SyncKey.folder)” in iCloud Drive. Eclipse only reads it.")
                }
            }
        }
        .navigationTitle("Spaces")
        .refreshable { await sync.refresh() }
        .fileImporter(isPresented: $sync.choosing, allowedContentTypes: [.folder]) { result in
            if case .success(let url) = result { sync.choose(url) }
        }
    }
}

/// The sites whose text size you changed: swipe one away for the usual size.
private struct SiteSizes: View {
    @Environment(Browser.self) private var browser

    var body: some View {
        let sites = browser.choices.zoom.sorted { $0.key < $1.key }
        List {
            ForEach(sites, id: \.key) { site in
                LabeledContent(site.key) { Text(site.value, format: .percent.precision(.fractionLength(0))) }
            }
            .onDelete { for i in $0 { browser.choices.zoom[sites[i].key] = nil } }
        }
        .overlay { if sites.isEmpty { ContentUnavailableView("All Sites Use the Usual Size", systemImage: "textformat.size") } }
        .navigationTitle("Text Sizes")
        .toolbar { EditButton() }
    }
}

/// What sites keep on this device (cookies and so on): swipe one away, and it forgets you.
private struct WebsiteData: View {
    @Environment(Browser.self) private var browser
    @State private var sites: [WKWebsiteDataRecord]?

    var body: some View {
        List {
            // (named as WebKit names them: the site a cookie is for)
            ForEach(sites ?? [], id: \.displayName) { Text($0.displayName) }
                .onDelete { gone in
                    let records = gone.compactMap { sites?[$0] }
                    sites?.remove(atOffsets: gone)
                    Task { await browser.forget(records) }
                }
        }
        .overlay {
            if let sites {
                if sites.isEmpty { ContentUnavailableView("No Website Data", systemImage: "internaldrive") }
            } else {
                ProgressView()
            }
        }
        .navigationTitle("Website Data")
        .toolbar { EditButton() }
        .task { sites = await browser.websiteData() }
    }
}

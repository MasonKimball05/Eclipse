// A Space's theme and settings, in a sheet over it, so each change is seen as it's made. They're this device's own: the phone
// only reads what your computers sync, so theirs stay as they are.

import EclipseKit
import SwiftUI

struct SpaceScreen: View {
    @Environment(Browser.self) private var browser
    @Environment(\.dismiss) private var dismiss
    let space: Space
    let accent: Color

    /// The Mac's (theme.py's PALETTE).
    private static let presets = [("Lavender", "#8b7cf6"), ("Ocean", "#3b82f6"), ("Mint", "#14b8a6"), ("Rose", "#f43f5e"),
                                  ("Peach", "#f97316"), ("Sunflower", "#eab308"), ("Grape", "#a855f7"), ("Slate", "#64748b")]

    /// Eclipse's own, with no Spaces synced: what it does is in Settings.
    private var mine: Bool { space.id == Browser.own.id }

    private var own: Binding<SpaceChoices> {
        Binding { browser.choices.spaces[space.id] ?? SpaceChoices() } set: {
            browser.choices.spaces[space.id] = $0 == SpaceChoices() ? nil : $0
        }
    }

    private var look: Binding<Look> {
        Binding { browser.look(of: space) } set: { own.wrappedValue.look = $0 == space.look ? nil : $0 }
    }

    var body: some View {
        let colors = look.wrappedValue.colors
        NavigationStack {
            Form {
                Section {
                    HStack(spacing: 0) {
                        ForEach(Self.presets, id: \.1) { name, color in
                            Button { look.wrappedValue.colors = [color] } label: {
                                Circle().fill(Color(hex: color)).frame(width: 28, height: 28)
                                    .overlay { if colors == [color] { Image(systemName: "checkmark").font(.caption.bold()).foregroundStyle(.white) } }
                                    .frame(maxWidth: .infinity, minHeight: 44)
                                    .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            .accessibilityLabel(name)
                            .accessibilityAddTraits(colors == [color] ? .isSelected : [])
                        }
                    }
                    .listRowInsets(EdgeInsets(top: 4, leading: 8, bottom: 4, trailing: 8))
                    ForEach(colors.indices, id: \.self) { i in
                        HStack {
                            ColorPicker(colors.count == 1 ? "Color" : "Color \(i + 1)", selection: color(i), supportsOpacity: false)
                            if colors.count > 1 {
                                Button("Remove Color \(i + 1)", systemImage: "minus.circle.fill", role: .destructive) { look.wrappedValue.colors.remove(at: i) }
                                    .labelStyle(.iconOnly).buttonStyle(.borderless).foregroundStyle(.red)
                            }
                        }
                    }
                    if colors.count < Look.most {
                        Button("Add a Color", systemImage: "plus") {
                            look.wrappedValue.colors.append(Self.presets.map(\.1).first { !colors.contains($0) } ?? "#64748b")
                        }
                    }
                } header: {
                    Text("Theme")
                }
                Section {
                    slider("Intensity", look.intensity)
                    Picker("Appearance", selection: look.mode) {
                        Text("Automatic").tag(Look.Mode.auto)
                        Text("Light").tag(Look.Mode.light)
                        Text("Dark").tag(Look.Mode.dark)
                    }
                    Picker("Texture", selection: look.texture) {
                        Text("None").tag(Texture?.none)
                        ForEach(Texture.allCases) { Text($0.name).tag(Optional($0)) }
                    }
                    if look.wrappedValue.texture != nil { slider("How Much", look.amount) }
                    if own.wrappedValue.look != nil {
                        Button(mine ? "Use Eclipse's Theme" : "Use My Computer's Theme", systemImage: "arrow.uturn.backward") { own.wrappedValue.look = nil }
                    }
                } footer: {
                    Text(mine ? "Websites follow Settings." : "On this device only. Your computers keep their own theme for it, and websites follow Settings.")
                }
                if !mine { Section {
                    Picker("Search With", selection: own.engine) {
                        Text("Same as Settings").tag(SearchEngine?.none)
                        ForEach(SearchEngine.allCases) { Text($0.name).tag(Optional($0)) }
                    }
                    Picker("Close Unused Tabs", selection: own.tidyHours) {
                        Text("Same as Settings").tag(Int?.none)
                        ForEach(Tidy.hours, id: \.self) { Text(Self.after($0)).tag(Optional($0)) }
                    }
                    Picker("Desktop Sites", selection: own.desktop) {
                        Text("Same as Settings").tag(Bool?.none)
                        Text("Always Ask").tag(Optional(true))
                        Text("Don't Ask").tag(Optional(false))
                    }
                } header: {
                    Text("In This Space")
                } footer: {
                    Text("Pinned tabs are never closed for you. Desktop sites are for tabs you open from now on.")
                } }
            }
            .navigationTitle(space.title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done", role: .close) { dismiss() } } }
        }
        .tint(.primary)  // (words in the Space's color, on glass with the Space behind it, couldn't be read)
        .presentationDetents([.medium, .large])
        .presentationBackgroundInteraction(.enabled(upThrough: .medium))  // (the Space isn't dimmed: you're choosing its colors)
    }

    private func color(_ i: Int) -> Binding<Color> {
        Binding { Color(hex: look.wrappedValue.colors.indices.contains(i) ? look.wrappedValue.colors[i] : space.color) } set: {
            if look.wrappedValue.colors.indices.contains(i) { look.wrappedValue.colors[i] = $0.hex }
        }
    }

    private func slider(_ name: LocalizedStringKey, _ value: Binding<Double>) -> some View {
        LabeledContent(name) { Slider(value: value, in: 0...1) { Text(name) }.tint(accent).frame(maxWidth: 200) }
    }

    static func after(_ hours: Int) -> LocalizedStringKey {
        switch hours {
        case 0: "Never"
        case ..<24: "After \(hours) Hours"
        case 24: "After 1 Day"
        default: "After \(hours / 24) Days"
        }
    }
}

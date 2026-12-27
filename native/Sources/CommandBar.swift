// ⌘T: the box you type in and what it found, in a panel over the browser window (Overlay.swift). What's typed, and the
// keys that mean something, go to Python (command_native.py), which has worked out what to show before that call returns:
// so the rows, and the rest of an address filled in and selected, are drawn in the same frame as the letter.

import AppKit
import SwiftUI

struct CommandBarView: View {
    @ObservedObject var model: PageModel
    @Environment(\.accessibilityReduceMotion) private var still
    @Environment(\.colorScheme) private var scheme
    @Namespace private var space
    @State private var here = false

    private let rowHigh: CGFloat = 44
    private var place: [CGFloat] { (model.state["panel"] as? [NSNumber] ?? []).map { CGFloat($0.doubleValue) } }
    private var rows: [JSON] { model.state["rows"] as? [JSON] ?? [] }
    private var shownRows: Int { (model.state["list_rows"] as? NSNumber)?.intValue ?? 0 }
    private var current: Int { (model.state["current"] as? NSNumber)?.intValue ?? 0 }
    private var inPlace: Bool { model.bool("in_place") }

    var body: some View {
        let shown = model.bool("shown")
        ZStack(alignment: .topLeading) {
            Color.black.opacity((scheme == .dark ? 0.24 : 0.11) * (inPlace ? 0.5 : 1)).opacity(here ? 1 : 0)
                .contentShape(Rectangle()).onTapGesture { model.act("close") }.accessibilityHidden(true)
            if place.count == 3 {
                panel.frame(width: place[2]).offset(x: place[0], y: place[1] - (here || inPlace ? 0 : 12)).opacity(here ? 1 : 0)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .onChange(of: shown) { on in
            withAnimation(still ? nil : on ? .spring(response: 0.28, dampingFraction: 0.82) : .easeOut(duration: 0.1)) { here = on }
        }
        .onAppear { withAnimation(still ? nil : .spring(response: 0.28, dampingFraction: 0.82)) { here = shown } }
    }

    private var panel: some View {
        VStack(spacing: 0) {
            box
            if !model.string("answer").isEmpty {
                Divider().padding(.horizontal, 20)
                AnswerView(model: model)
            } else if shownRows > 0 {
                Divider().padding(.horizontal, 20)
                list
            }
            if inPlace { foot }
        }
        .background(RoundedRectangle(cornerRadius: 20, style: .continuous).fill(.regularMaterial))
        .overlay(RoundedRectangle(cornerRadius: 20, style: .continuous).strokeBorder(.primary.opacity(0.12)))
        .clipShape(RoundedRectangle(cornerRadius: 20, style: .continuous))
        .shadow(color: .black.opacity(0.32), radius: 24, y: 12)
        .accessibilityElement(children: .contain).accessibilityAddTraits(.isModal)
    }

    private var box: some View {
        HStack(spacing: 8) {
            if !inPlace {
                Image(systemName: "magnifyingglass").font(.system(size: 17, weight: .medium)).foregroundStyle(model.mark).frame(width: 22)
                    .accessibilityHidden(true)
            }
            if !model.string("site").isEmpty {
                Text(verbatim: model.string("site")).font(.system(size: 14, weight: .semibold))
                    .foregroundStyle(Color(hex: model.string("on_accent")) ?? .white)
                    .padding(.horizontal, 9).padding(.vertical, 3)
                    .background(RoundedRectangle(cornerRadius: 8, style: .continuous).fill(.tint))
            }
            CommandField(model: model, size: inPlace ? 13 : 19).accessibilityLabel("Search or enter an address")
            if !model.string("tab_hint").isEmpty {
                Text(verbatim: model.string("tab_hint")).font(.system(size: 11, weight: .semibold)).foregroundStyle(.secondary)
                    .padding(.horizontal, 9).padding(.vertical, 4)
                    .background(RoundedRectangle(cornerRadius: 8, style: .continuous).fill(.primary.opacity(0.08))).fixedSize()
            }
        }
        .padding(.leading, inPlace ? CGFloat(model.double("text_left") ?? 38) - 2 : 20).padding(.trailing, 18)
        .frame(height: CGFloat(model.double("box") ?? 60))
    }

    private var list: some View {
        ScrollViewReader { reader in
            ScrollView {
                LazyVStack(spacing: 0) {
                    ForEach(Array(rows.enumerated()), id: \.offset) { i, row in
                        CommandRow(row: row, on: i == current, icon: model.images[row.str("icon")], space: space, mark: model.mark)
                            .frame(height: rowHigh).id(i)
                            .contentShape(Rectangle()).onTapGesture { model.act("run", ["index": i]) }
                            .accessibilityAction { model.act("run", ["index": i]) }
                    }
                }
                .padding(.horizontal, 8)
                .animation(still ? nil : .easeOut(duration: 0.13), value: current)
            }
            .scrollIndicators(.never)
            .frame(height: CGFloat(min(shownRows, max(rows.count, 1))) * rowHigh)
            .padding(.vertical, 8)
            .onChange(of: current) { reader.scrollTo($0) }
            .onChange(of: model.string("text")) { _ in reader.scrollTo(0) }
        }
    }

    private var foot: some View {
        HStack(spacing: 6) {
            if model.bool("add_shown") {
                Button { model.act("add") } label: { Label("Add tabs or files", systemImage: "plus") }.buttonStyle(.bordered)
                    .help("Ask About This Page, with other tabs or files")
            }
            Spacer()
            Button { model.act("mic") } label: { Image(systemName: "mic").foregroundStyle(.secondary) }.buttonStyle(.plain)
                .help("Say it (macOS Dictation)").accessibilityLabel("Say it")
            Button { model.act("go") } label: {
                Text(verbatim: "Go  ↩").font(.system(size: 12, weight: .semibold)).foregroundStyle(Color(hex: model.string("on_control")) ?? .white)
                    .padding(.horizontal, 18).padding(.vertical, 5)
                    .background(Capsule().fill(Color(hex: model.string("control")) ?? model.accent)).contentShape(Capsule())
            }.buttonStyle(.plain)
        }
        .padding(.horizontal, 10).padding(.top, 2).padding(.bottom, 10)
    }
}

private struct CommandRow: View {
    let row: JSON
    let on: Bool
    let icon: NSImage?
    let space: Namespace.ID
    let mark: Color

    var body: some View {
        HStack(spacing: 12) {
            Group {
                if let icon { Image(nsImage: icon).resizable().interpolation(.high) } else { Color.clear }
            }
            .frame(width: 18, height: 18).frame(width: 28, height: 28)
            .background(RoundedRectangle(cornerRadius: 8, style: .continuous).fill(.primary.opacity(0.07)))
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                title.font(.system(size: 14, weight: .medium)).layoutPriority(1)
                if !row.str("subtitle").isEmpty {
                    Text(verbatim: row.str("subtitle")).font(.system(size: 12)).foregroundStyle(.secondary)
                }
            }
            .lineLimit(1).truncationMode(.tail)
            Spacer(minLength: 4)
            if !row.str("badge").isEmpty {
                let key = row.str("badge") == "Tab"  // (a key to press, not a label: drawn as one)
                Text(verbatim: row.str("badge")).font(.system(size: 11)).foregroundStyle(.secondary)
                    .padding(.horizontal, 8).frame(height: 20)
                    .background(RoundedRectangle(cornerRadius: key ? 5 : 10, style: .continuous).fill(.primary.opacity(key ? 0.1 : 0.07)))
                    .overlay(RoundedRectangle(cornerRadius: 5, style: .continuous).strokeBorder(.primary.opacity(key ? 0.3 : 0)))
                    .fixedSize()
            }
            Image(systemName: "return").font(.system(size: 11, weight: .medium)).foregroundStyle(.secondary).opacity(on ? 1 : 0).frame(width: 16)
        }
        .padding(.leading, 8).padding(.trailing, 8)
        .frame(maxHeight: .infinity)
        .background {
            if on {
                RoundedRectangle(cornerRadius: 12, style: .continuous).fill(.tint.opacity(0.24))
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(mark.opacity(0.45)))
                    .padding(.vertical, 1).matchedGeometryEffect(id: "chosen", in: space)
            }
        }
        .help(row.str("tip"))
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(on ? [.isButton, .isSelected] : .isButton)
    }

    private var title: Text {  // (what you typed, bolder)
        (row["title"] as? [[Any]] ?? []).reduce(Text(verbatim: "")) { all, piece in
            let words = piece.first as? String ?? "", typed = (piece.last as? Bool) ?? false
            return all + (typed ? Text(verbatim: words).bold() : Text(verbatim: words))
        }
    }
}

/// Claude's answer, as it comes: its headings, lines and links.
private struct AnswerView: View {
    @ObservedObject var model: PageModel
    @State private var tall: CGFloat = 60

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 8) {
                ForEach(model.sections()) { section in
                    if !section.heading.isEmpty { Text(markdown: section.heading).font(.headline) }
                    ForEach(section.lines) { line in
                        HStack(alignment: .firstTextBaseline, spacing: 7) {
                            if line.bullet { Text("•").foregroundStyle(.secondary) }
                            Text(markdown: line.text).fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
            }
            .font(.system(size: 14)).lineSpacing(3).textSelection(.enabled)
            .frame(maxWidth: .infinity, alignment: .leading).padding(18)
            .background(GeometryReader { g in Color.clear.onAppear { tall = g.size.height }.onChange(of: g.size.height) { tall = $0 } })
        }
        .frame(height: min(tall, CGFloat(model.double("answer_most") ?? 400)))
        .environment(\.openURL, OpenURLAction { url in
            model.act("link", ["url": url.absoluteString])
            return .handled
        })
    }
}

/// The box: AppKit's own text field, so typing, the clipboard, dictation and input methods are as everywhere else.
private struct CommandField: NSViewRepresentable {
    @ObservedObject var model: PageModel
    let size: CGFloat

    func makeCoordinator() -> Keys { Keys(model) }

    func makeNSView(context: Context) -> NSTextField {
        let field = CommandTextField()
        field.keys = context.coordinator
        field.isBordered = false
        field.drawsBackground = false
        field.focusRingType = .none
        field.usesSingleLineMode = true
        field.lineBreakMode = .byTruncatingTail
        field.cell?.isScrollable = true
        field.delegate = context.coordinator
        field.setAccessibilityLabel("Search or enter an address")
        field.cell?.setAccessibilityLabel("Search or enter an address")  // (what VoiceOver is given is its cell)
        context.coordinator.field = field
        return field
    }

    func updateNSView(_ field: NSTextField, context: Context) {
        field.font = .systemFont(ofSize: size, weight: size < 15 ? .medium : .regular)
        field.placeholderString = model.string("placeholder")
        context.coordinator.show()
    }

    @MainActor
    final class Keys: NSObject, NSTextFieldDelegate {
        let model: PageModel
        weak var field: NSTextField?
        private var telling = false  // (Python's being told: what comes back is put in the box once, after)
        private var wasShown = false

        init(_ model: PageModel) { self.model = model }

        /// The Space's color for what's selected, and for the cursor.
        func color() {
            let accent = NSColor(model.accent)
            editor?.selectedTextAttributes = [.backgroundColor: accent.withAlphaComponent(0.4)]
            editor?.insertionPointColor = NSColor(model.mark)
        }

        private var editor: NSTextView? { field?.currentEditor() as? NSTextView }

        /// What Python says is in the box: put there if it isn't already (the rest of an address, filled in and selected;
        /// a site's name taken out of it).
        func show(pressed: Bool = false) {
            guard let field, !telling else { return }
            let shown = model.bool("shown"), arriving = shown && !wasShown
            wasShown = shown
            if arriving { field.window?.makeFirstResponder(field) }  // (the panel may only be about to have the keyboard)
            if arriving { color() }
            guard shown, editor?.hasMarkedText() != true else { return }
            let text = model.string("text")
            let selection = (model.state["selection"] as? [NSNumber] ?? []).map(\.intValue)
            if field.stringValue != text {
                if let editor { editor.string = text } else { field.stringValue = text }
            } else if !arriving, selection.count == 2, selection[1] == 0,
                      !pressed || (editor?.selectedRange().length ?? 0) == 0 {
                return  // (the cursor's where you put it; but → took what was filled in, and it's not selected any more)
            }
            if selection.count == 2, let editor {
                let range = Self.units(text, selection[0], selection[1])
                if editor.selectedRange() != range { editor.setSelectedRange(range) }
            }
        }

        // Python counts characters as Qt does, in UTF-16: as AppKit's ranges do
        private static func units(_ text: String, _ start: Int, _ length: Int) -> NSRange {
            let all = (text as NSString).length, from = min(max(start, 0), all)
            return NSRange(location: from, length: min(max(length, 0), all - from))
        }

        private func tell(_ name: String, _ extra: [String: Any] = [:]) {
            guard let field else { return }
            let range = editor?.selectedRange() ?? NSRange(location: (field.stringValue as NSString).length, length: 0)
            telling = true
            model.act(name, ["text": field.stringValue, "selection": [range.location, range.length]].merging(extra) { $1 })
            telling = false
            show(pressed: name == "key")
        }

        func controlTextDidChange(_ notification: Notification) {
            guard editor?.hasMarkedText() != true else { return }  // (an input method's still at it)
            tell("typed")
        }

        func press(_ key: String, held: [String] = []) { tell("key", ["key": key, "held": held]) }

        func control(_ control: NSControl, textView: NSTextView, doCommandBy command: Selector) -> Bool {
            guard !textView.hasMarkedText() else { return false }
            let flags = NSApp.currentEvent?.modifierFlags ?? []
            switch command {
            case #selector(NSResponder.moveDown(_:)): press("down")
            case #selector(NSResponder.moveUp(_:)): press("up")
            case #selector(NSResponder.insertNewline(_:)), #selector(NSResponder.insertLineBreak(_:)),
                 #selector(NSResponder.insertNewlineIgnoringFieldEditor(_:)):
                press("return", held: flags.contains(.shift) ? ["shift"] : [])
            case #selector(NSResponder.cancelOperation(_:)): press("escape")
            case #selector(NSResponder.insertTab(_:)): press("tab")
            case #selector(NSResponder.insertBacktab(_:)): press("backtab")
            case #selector(NSResponder.moveRight(_:)), #selector(NSResponder.moveToEndOfLine(_:)),
                 #selector(NSResponder.moveToRightEndOfLine(_:)), #selector(NSResponder.moveToEndOfParagraph(_:)):
                let range = textView.selectedRange()
                guard model.bool("completing"), range.length > 0, NSMaxRange(range) == (textView.string as NSString).length else { return false }
                press("right")
            case #selector(NSResponder.deleteBackward(_:)):
                guard textView.string.isEmpty, !model.string("site").isEmpty else { return false }
                press("backspace")
            default: return false
            }
            return true
        }
    }
}

private final class CommandTextField: NSTextField {
    weak var keys: CommandField.Keys?

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        let flags = event.modifierFlags.intersection(.deviceIndependentFlagsMask)
        if flags.contains(.command), event.keyCode == 36 || event.keyCode == 76, currentEditor() != nil {  // (⌘↩: Browse for Me)
            keys?.press("return", held: ["command"])
            return true
        }
        return super.performKeyEquivalent(with: event)
    }

    override func becomeFirstResponder() -> Bool {
        let took = super.becomeFirstResponder()
        keys?.color()
        return took
    }
}

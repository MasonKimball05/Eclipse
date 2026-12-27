// Marking up a PDF: a window of its own around Apple's PDFKit (the engine Preview uses), opened by
// browser/pdf_markup.py. Highlight text, put a note or words on a page, draw, sign, and fill in the PDF's own form
// fields; then Save a Copy…. The file it was opened from is never written to.
//
// Everything done is an ordinary PDF annotation, so other PDF apps show it (and can take it off again). A signature
// is kept only while Eclipse runs, never on the disk.

import AppKit
import PDFKit
import SwiftUI

enum MarkupTool: String { case select, highlight, note, text, draw, sign }

/// A signature as drawn: its strokes, in points from the bottom left of its own box.
struct Signature {
    let strokes: [[CGPoint]]
    let size: CGSize
}

@MainActor
final class PdfMarkup: NSObject, ObservableObject, PDFViewDelegate, NSOpenSavePanelDelegate, NSPopoverDelegate {
    static var signature: Signature?  // (the last one drawn, for the next document: gone when Eclipse quits)
    static let colors: [(name: String, color: NSColor)] = [
        ("Yellow", NSColor(red: 1, green: 0.84, blue: 0.04, alpha: 1)), ("Green", NSColor(red: 0.36, green: 0.85, blue: 0.4, alpha: 1)),
        ("Blue", NSColor(red: 0.35, green: 0.72, blue: 1, alpha: 1)), ("Pink", NSColor(red: 1, green: 0.5, blue: 0.7, alpha: 1))]
    /// A color's dot (a picture: a menu's label draws nothing else in color).
    static func dot(_ color: Int) -> NSImage {
        NSImage(size: NSSize(width: 13, height: 13), flipped: false) { rect in
            colors[color].color.setFill()
            NSBezierPath(ovalIn: rect).fill()
            return true
        }
    }

    static let ink = NSColor(red: 0.07, green: 0.13, blue: 0.4, alpha: 1)

    let view = MarkupPDFView()
    let source: URL
    let undo = UndoManager()
    weak var model: PageModel?
    @Published var tool: MarkupTool = .select { didSet { if tool != oldValue { toolChanged() } } }
    @Published var color = 0
    @Published var page = ""
    @Published var canUndo = false
    @Published var message = ""
    @Published var signing = false  // (the signature pad's up)
    private(set) var selected: PDFAnnotation?
    private var changes = 0, savedChanges = 0
    private var savedForm: [String] = []
    private var popover: NSPopover?
    private var editing: (annotation: PDFAnnotation, page: PDFPage, isNew: Bool, before: String, text: NSTextView)?

    init?(path: String, model: PageModel) {
        source = URL(fileURLWithPath: path)
        guard let document = PDFDocument(url: source) else { return nil }
        self.model = model
        super.init()
        undo.groupsByEvent = false
        view.markup = self
        view.delegate = self
        view.autoScales = true
        view.displayMode = .singlePageContinuous
        view.document = document
        savedForm = form()
        NotificationCenter.default.addObserver(self, selector: #selector(pageChanged), name: .PDFViewPageChanged, object: view)
        // (one with a password shows no form till it's given: what's in it then was taken for something you'd typed)
        NotificationCenter.default.addObserver(self, selector: #selector(unlocked), name: .PDFDocumentDidUnlock, object: document)
        pageChanged()
    }

    @objc private func unlocked() { savedForm = form() }

    // --- What's been done ---------------------------------------------------------------------------------------

    /// What's typed and ticked in the PDF's own form (PDFKit fills it in itself, and says nothing of it).
    private func form() -> [String] {
        guard let document = view.document else { return [] }
        return (0..<document.pageCount).flatMap { i in
            (document.page(at: i)?.annotations ?? []).filter { $0.type == "Widget" }.map {
                "\($0.fieldName ?? "")=\($0.widgetStringValue ?? "")/\($0.buttonWidgetState.rawValue)"
            }
        }
    }

    var unsaved: Bool { changes != savedChanges || form() != savedForm }

    private func changed(_ by: Int) {
        changes += by
        canUndo = undo.canUndo
        view.refreshOverlay()
    }

    /// How to take back what's just been done: a step of its own (left to itself, AppKit takes two marks made in one
    /// turn of its loop back together).
    private func undoable(_ back: @escaping @MainActor (PdfMarkup) -> Void) {
        undo.beginUndoGrouping()
        undo.registerUndo(withTarget: self) { me in MainActor.assumeIsolated { back(me) } }
        undo.endUndoGrouping()
    }

    private func add(_ items: [(PDFAnnotation, PDFPage)]) {
        for (annotation, page) in items { page.addAnnotation(annotation) }
        undoable { $0.remove(items) }
        changed(1)
        for (_, page) in items { view.annotationsChanged(on: page) }
    }

    private func remove(_ items: [(PDFAnnotation, PDFPage)]) {
        if items.contains(where: { $0.0 === selected }) { select(nil) }
        for (annotation, page) in items { page.removeAnnotation(annotation) }
        undoable { $0.add(items) }
        changed(1)
        for (_, page) in items { view.annotationsChanged(on: page) }
    }

    func undoLast() { closeEditor(); undo.undo(); canUndo = undo.canUndo }
    func redoLast() { undo.redo(); canUndo = undo.canUndo }

    @objc private func pageChanged() {
        guard let document = view.document, let current = view.currentPage else { return }
        page = "\(document.index(for: current) + 1) of \(document.pageCount)"
    }

    private func toolChanged() {
        select(nil)
        message = switch tool {
        case .select: ""
        case .highlight: "Select text to highlight it"
        case .note: "Click where the note should go"
        case .text: "Click where the text should go"
        case .draw: "Drag to draw"
        case .sign: "Click where your signature should go"
        }
        view.window?.invalidateCursorRects(for: view)
    }

    // --- Highlights ---------------------------------------------------------------------------------------------

    /// The selected text, highlighted: a box for each line of it, undone as one.
    @discardableResult
    func highlightSelection() -> Bool {
        guard let selection = view.currentSelection, !(selection.string ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        else { return false }
        var items: [(PDFAnnotation, PDFPage)] = []
        for line in selection.selectionsByLine() {
            for page in line.pages {
                let bounds = line.bounds(for: page)
                guard bounds.width > 0, bounds.height > 0 else { continue }
                let annotation = PDFAnnotation(bounds: bounds, forType: .highlight, withProperties: nil)
                annotation.color = PdfMarkup.colors[color].color.withAlphaComponent(0.5)
                items.append((annotation, page))
            }
        }
        guard !items.isEmpty else { return false }
        add(items)
        view.clearSelection()
        return true
    }

    // --- Notes and text -----------------------------------------------------------------------------------------

    func place(_ tool: MarkupTool, at point: CGPoint, on page: PDFPage) {
        switch tool {
        case .note:
            let annotation = PDFAnnotation(bounds: CGRect(x: point.x - 10, y: point.y - 10, width: 20, height: 20), forType: .text,
                                           withProperties: nil)
            annotation.color = PdfMarkup.colors[color].color
            annotation.iconType = .comment
            edit(annotation, on: page, isNew: true)
        case .text:
            let annotation = PDFAnnotation(bounds: CGRect(x: point.x, y: point.y - 16, width: 40, height: 20), forType: .freeText,
                                           withProperties: nil)
            annotation.font = NSFont(name: "Helvetica", size: 13) ?? .systemFont(ofSize: 13)
            annotation.fontColor = .black
            annotation.color = .clear
            edit(annotation, on: page, isNew: true)
        case .sign:
            guard let signature = PdfMarkup.signature else { signing = true; return }
            place(signature, at: point, on: page)
        default: break
        }
    }

    /// What's written in a note or a piece of text, in a small box beside it. An empty new one is never added.
    func edit(_ annotation: PDFAnnotation, on page: PDFPage, isNew: Bool = false) {
        closeEditor()
        let scroll = NSTextView.scrollableTextView()
        scroll.frame = NSRect(x: 0, y: 0, width: 240, height: 110)
        guard let text = scroll.documentView as? NSTextView else { return }
        text.isRichText = false
        text.font = .systemFont(ofSize: 13)
        text.textContainerInset = NSSize(width: 6, height: 8)
        text.allowsUndo = true
        text.string = annotation.contents ?? ""
        text.setAccessibilityLabel(annotation.type == "FreeText" ? "Text" : "Note")
        let controller = NSViewController()
        controller.view = scroll
        let popover = NSPopover()
        popover.contentViewController = controller
        popover.contentSize = scroll.frame.size
        popover.behavior = .transient
        popover.delegate = self
        self.popover = popover
        editing = (annotation, page, isNew, annotation.contents ?? "", text)
        let rect = view.convert(annotation.bounds, from: page)
        popover.show(relativeTo: rect, of: view, preferredEdge: .maxY)
        controller.view.window?.makeFirstResponder(text)
    }

    func popoverWillClose(_ notification: Notification) { commitEditor() }

    private func closeEditor() {
        commitEditor()
        popover?.close()
        popover = nil
    }

    private func commitEditor() {
        guard let (annotation, page, isNew, before, text) = editing else { return }
        editing = nil
        let words = text.string.trimmingCharacters(in: .whitespacesAndNewlines)
        if isNew {
            guard !words.isEmpty else { return }
            write(words, in: annotation)
            add([(annotation, page)])
            tool = .select  // (one at a time, as Preview: the next click is for reading again)
        } else if words.isEmpty {
            remove([(annotation, page)])
        } else if words != before {
            rewrite(annotation, on: page, words)
        }
    }

    private func rewrite(_ annotation: PDFAnnotation, on page: PDFPage, _ words: String) {
        let before = annotation.contents ?? ""
        write(words, in: annotation)
        undoable { $0.rewrite(annotation, on: page, before) }
        changed(1)
        view.annotationsChanged(on: page)
    }

    private func write(_ words: String, in annotation: PDFAnnotation) {
        annotation.contents = words
        guard annotation.type == "FreeText", let font = annotation.font else { return }
        // As big as its words, growing down from where it was put
        let size = (words as NSString).boundingRect(with: NSSize(width: 360, height: 2000), options: [.usesLineFragmentOrigin],
                                                    attributes: [.font: font]).size
        let top = annotation.bounds.maxY
        let height = ceil(size.height) + 8
        annotation.bounds = CGRect(x: annotation.bounds.minX, y: top - height, width: ceil(size.width) + 12, height: height)
    }

    // --- Drawing and signing ------------------------------------------------------------------------------------

    func draw(_ points: [CGPoint], on page: PDFPage) {
        guard points.count > 1 else { return }
        add([(PdfMarkup.ink([points], width: 2), page)])
    }

    func sign(_ signature: Signature) {
        PdfMarkup.signature = signature
        signing = false
        tool = .sign
    }

    func place(_ signature: Signature, at point: CGPoint, on page: PDFPage) {
        let scale = min(170 / signature.size.width, 60 / signature.size.height)
        let strokes = signature.strokes.map { stroke in
            stroke.map { CGPoint(x: point.x + ($0.x - signature.size.width / 2) * scale,
                                 y: point.y + ($0.y - signature.size.height / 2) * scale) }
        }
        add([(PdfMarkup.ink(strokes, width: 1.6), page)])
        tool = .select
    }

    /// Strokes (in the page's points) as one ink annotation: PDFKit wants them measured from its own corner.
    private static func ink(_ strokes: [[CGPoint]], width: CGFloat) -> PDFAnnotation {
        let all = strokes.flatMap { $0 }
        let box = CGRect(x: all.map(\.x).min() ?? 0, y: all.map(\.y).min() ?? 0,
                         width: (all.map(\.x).max() ?? 0) - (all.map(\.x).min() ?? 0),
                         height: (all.map(\.y).max() ?? 0) - (all.map(\.y).min() ?? 0)).insetBy(dx: -width * 2, dy: -width * 2)
        let annotation = PDFAnnotation(bounds: box, forType: .ink, withProperties: nil)
        annotation.color = ink
        let border = PDFBorder()
        border.lineWidth = width
        annotation.border = border
        for stroke in strokes where stroke.count > 1 {
            let path = NSBezierPath()
            path.move(to: CGPoint(x: stroke[0].x - box.minX, y: stroke[0].y - box.minY))
            for point in stroke.dropFirst() { path.line(to: CGPoint(x: point.x - box.minX, y: point.y - box.minY)) }
            annotation.add(path)
        }
        return annotation
    }

    // --- Picking something already there ------------------------------------------------------------------------

    static let movable: Set<String> = ["Text", "FreeText", "Ink"]

    /// The mark at a point: never the PDF's links or form fields.
    func mark(at point: CGPoint, on page: PDFPage) -> PDFAnnotation? {
        page.annotations.reversed().first {
            ["Highlight", "Text", "FreeText", "Ink"].contains($0.type ?? "") && $0.bounds.insetBy(dx: -3, dy: -3).contains(point)
        }
    }

    func select(_ annotation: PDFAnnotation?) {
        selected = annotation
        view.refreshOverlay()
    }

    func deleteSelected() {
        guard let annotation = selected, let page = annotation.page else { return }
        remove([(annotation, page)])
    }

    func move(_ annotation: PDFAnnotation, on page: PDFPage, to bounds: CGRect, from before: CGRect) {
        annotation.bounds = bounds
        undoable { $0.move(annotation, on: page, to: before, from: bounds) }
        changed(1)
        view.annotationsChanged(on: page)
    }

    // --- Links, saving, closing ---------------------------------------------------------------------------------

    /// A link in the PDF opens in Eclipse, not in whatever macOS would pick (and only a web address: Python checks).
    nonisolated func pdfViewWillClick(onLink sender: PDFView, with url: URL) {
        let address = url.absoluteString
        MainActor.assumeIsolated { model?.act("link", ["url": address]) }
    }

    private func finishTyping() {
        closeEditor()
        view.window?.makeFirstResponder(view)  // (a form field being typed in hands over what's in it)
    }

    @discardableResult
    func save(to url: URL) -> Bool {
        finishTyping()
        guard url.resolvingSymlinksInPath().standardizedFileURL != source.resolvingSymlinksInPath().standardizedFileURL,
              let document = view.document, document.write(to: url) else { return false }
        savedChanges = changes
        savedForm = form()
        return true
    }

    var copyName: String { source.deletingPathExtension().lastPathComponent + " (marked up).pdf" }

    func saveCopy(then: (() -> Void)? = nil) {
        guard let window = view.window else { return }
        finishTyping()
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.pdf]
        panel.nameFieldStringValue = copyName
        panel.directoryURL = source.deletingLastPathComponent()
        panel.delegate = self
        panel.beginSheetModal(for: window) { [weak self] answer in
            guard let self, answer == .OK, let url = panel.url else { return }
            if self.save(to: url) {
                self.model?.act("saved", ["path": url.path])
                then?()
            } else {
                let alert = NSAlert()
                alert.messageText = "Couldn’t save the copy"
                alert.informativeText = "Nothing was lost: try another folder."
                alert.beginSheetModal(for: window)
            }
        }
    }

    nonisolated func panel(_ sender: Any, validate url: URL) throws {
        if url.resolvingSymlinksInPath().standardizedFileURL == source.resolvingSymlinksInPath().standardizedFileURL {
            throw NSError(domain: "Eclipse", code: 1, userInfo: [
                NSLocalizedDescriptionKey: "That’s the original",
                NSLocalizedRecoverySuggestionErrorKey: "Give the copy another name, so the original stays as it is."])
        }
    }

    /// Whether the window can go now; with marks not saved, it asks first (and closes it itself, after).
    func shouldClose() -> Bool {
        finishTyping()
        guard unsaved, let window = view.window else { return true }
        let alert = NSAlert()
        alert.messageText = "Save a copy with your changes?"
        alert.informativeText = "The original stays as it was. Without a copy, your changes are lost."
        alert.addButton(withTitle: "Save a Copy…")
        alert.addButton(withTitle: "Cancel")
        alert.addButton(withTitle: "Don’t Save").hasDestructiveAction = true
        alert.beginSheetModal(for: window) { [weak self] answer in
            guard let self else { return }
            if answer == .alertFirstButtonReturn {
                DispatchQueue.main.async { self.saveCopy { window.close() } }
            } else if answer == .alertThirdButtonReturn {
                window.close()
            }
        }
        return false
    }

    /// The window's own keys: Qt's menu bar would take them otherwise (⌘S hides the sidebar of the window behind).
    func key(_ key: String, shift: Bool) -> Bool {
        switch key {
        case "s": saveCopy()
        case "z": shift ? redoLast() : undoLast()
        case "c": view.copy(nil)
        case "a": view.selectAll(nil)
        case "p": view.print(with: NSPrintInfo.shared, autoRotate: true)
        case "=", "+": view.zoomIn(nil)
        case "-": view.zoomOut(nil)
        case "0": view.autoScales = true
        default: return false
        }
        return true
    }

    /// From Python: closing everything as Eclipse quits ("keep": a copy beside the original, if there's anything to
    /// lose), and the tests, which do what a click or a drag would. What came of it is in the page's state ("result").
    func command(_ what: JSON) {
        var result: Any = true
        let target = view.document?.page(at: what.int("page") ?? 0)
        let point = CGPoint(x: what.int("x") ?? 100, y: what.int("y") ?? 100)
        switch what.str("do") {
        case "keep":
            finishTyping()
            result = unsaved && save(to: URL(fileURLWithPath: what.str("path")))
        case "save": result = save(to: URL(fileURLWithPath: what.str("path")))
        case "highlight":
            view.setCurrentSelection(view.document?.findString(what.str("text"), withOptions: []).first, animate: false)
            result = highlightSelection()
        case "note", "text":
            if let target, let kind = MarkupTool(rawValue: what.str("do")) {
                place(kind, at: point, on: target)
                editing?.text.string = what.str("text")
                closeEditor()
            }
        case "sign":
            if let target {
                sign(Signature(strokes: [[CGPoint(x: 0, y: 0), CGPoint(x: 60, y: 40), CGPoint(x: 120, y: 5)]],
                               size: CGSize(width: 120, height: 40)))
                place(.sign, at: point, on: target)
            }
        case "tool": tool = MarkupTool(rawValue: what.str("text")) ?? .select
        case "mouse":  // (a press, a drag and a release, sent to the view itself: the pointer stays where it is)
            if let target, let window = view.window {
                let points = (what["points"] as? [[NSNumber]] ?? []).map {
                    view.convert(view.convert(CGPoint(x: $0[0].doubleValue, y: $0[1].doubleValue), from: target), to: nil)
                }
                for (i, at) in (points + [points.last ?? .zero]).enumerated() {
                    let kind: NSEvent.EventType = i == 0 ? .leftMouseDown : i == points.count ? .leftMouseUp : .leftMouseDragged
                    guard let event = NSEvent.mouseEvent(with: kind, location: at, modifierFlags: [], timestamp: 0,
                                                         windowNumber: window.windowNumber, context: nil, eventNumber: 0,
                                                         clickCount: 1, pressure: 1) else { continue }
                    switch kind {
                    case .leftMouseDown: view.mouseDown(with: event)
                    case .leftMouseUp: view.mouseUp(with: event)
                    default: view.mouseDragged(with: event)
                    }
                }
            }
            result = selected.map { [$0.bounds.minX, $0.bounds.minY] } ?? []
        case "type":
            editing?.text.string = what.str("text")
            closeEditor()
        case "delete": deleteSelected()
        case "draw": if let target { draw([point, CGPoint(x: point.x + 60, y: point.y + 20)], on: target) }
        case "fill":
            let field = target?.annotations.first { $0.type == "Widget" && $0.fieldName == what.str("field") }
            field?.widgetStringValue = what.str("text")
            result = field != nil
        case "marks":  // (a saved copy read back: the kinds of mark in it)
            let copy = PDFDocument(url: URL(fileURLWithPath: what.str("path")))
            result = (0..<(copy?.pageCount ?? 0)).flatMap { (copy?.page(at: $0)?.annotations ?? []).map { $0.type ?? "" } }
                .filter { !["Widget", "Popup", "Link"].contains($0) }.sorted().joined(separator: " ")
        case "undo": undoLast()
        case "redo": redoLast()
        default: break
        }
        model?.merge(["result": result, "unsaved": unsaved])
    }
}

/// PDFKit's view, its mouse going to the tool in hand.
final class MarkupPDFView: PDFView {
    weak var markup: PdfMarkup?
    private var stroke: (page: PDFPage, points: [CGPoint])?
    private var moving: (annotation: PDFAnnotation, page: PDFPage, from: CGPoint, bounds: CGRect)?

    private func spot(_ event: NSEvent) -> (PDFPage, CGPoint)? {
        let point = convert(event.locationInWindow, from: nil)
        guard let page = page(for: point, nearest: false) else { return nil }
        return (page, convert(point, to: page))
    }

    override func mouseDown(with event: NSEvent) {
        guard let markup, let (page, point) = spot(event) else { return super.mouseDown(with: event) }
        switch markup.tool {
        case .note, .text, .sign: markup.place(markup.tool, at: point, on: page)
        case .draw: stroke = (page, [point])
        case .highlight:
            super.mouseDown(with: event)
            // (where PDFKit follows the whole drag itself, the button's up by now, and mouseUp never comes)
            if NSEvent.pressedMouseButtons & 1 == 0 { markup.highlightSelection() }
        case .select:
            let mark = markup.mark(at: point, on: page)
            markup.select(mark)
            guard let mark else { return super.mouseDown(with: event) }
            window?.makeFirstResponder(self)
            if mark.type == "Text" || (mark.type == "FreeText" && event.clickCount == 2) { editAfter = (mark, page) }
            if PdfMarkup.movable.contains(mark.type ?? "") { moving = (mark, page, point, mark.bounds) }
        }
    }

    private var editAfter: (PDFAnnotation, PDFPage)?  // (a click on a note opens it, once it's not a drag)

    override func mouseDragged(with event: NSEvent) {
        if stroke != nil, let (page, point) = spot(event), page === stroke?.page {
            stroke?.points.append(point)
            refreshOverlay()
        } else if let moving, let (page, point) = spot(event), page === moving.page {
            let by = CGPoint(x: point.x - moving.from.x, y: point.y - moving.from.y)
            if abs(by.x) + abs(by.y) > 3 { editAfter = nil }
            if editAfter == nil {
                moving.annotation.bounds = moving.bounds.offsetBy(dx: by.x, dy: by.y)
                annotationsChanged(on: page)
                refreshOverlay()
            }
        } else if markup?.tool != .draw {
            super.mouseDragged(with: event)
        }
    }

    override func mouseUp(with event: NSEvent) {
        if let stroke {
            self.stroke = nil
            markup?.draw(stroke.points, on: stroke.page)
        } else if let moving {
            self.moving = nil
            let now = moving.annotation.bounds
            if now != moving.bounds { markup?.move(moving.annotation, on: moving.page, to: now, from: moving.bounds) }
            if let (annotation, page) = editAfter { markup?.edit(annotation, on: page) }
        } else {
            super.mouseUp(with: event)
            if markup?.tool == .highlight { markup?.highlightSelection() }
        }
        editAfter = nil
    }

    override func keyDown(with event: NSEvent) {
        if let markup, markup.selected != nil, [51, 117].contains(event.keyCode) { return markup.deleteSelected() }
        if let markup, event.keyCode == 53, markup.tool != .select { markup.tool = .select; return }
        super.keyDown(with: event)
    }

    override func menu(for event: NSEvent) -> NSMenu? {
        guard let markup, let (page, point) = spot(event) else { return super.menu(for: event) }
        let menu = NSMenu()
        if let mark = markup.mark(at: point, on: page) {
            markup.select(mark)
            if mark.type == "Text" || mark.type == "FreeText" {
                menu.addItem(ClosureItem("Edit…") { markup.edit(mark, on: page) })
            }
            menu.addItem(ClosureItem("Delete") { markup.deleteSelected() })
            return menu
        }
        if !(currentSelection?.string ?? "").isEmpty {
            menu.addItem(ClosureItem("Highlight") { markup.highlightSelection() })
            menu.addItem(ClosureItem("Copy") { [weak self] in self?.copy(nil) })
            return menu
        }
        menu.addItem(ClosureItem("Add Note Here") { markup.place(.note, at: point, on: page) })
        menu.addItem(ClosureItem("Add Text Here") { markup.place(.text, at: point, on: page) })
        return menu
    }

    override func cursorUpdate(with event: NSEvent) {
        if let tool = markup?.tool, [.note, .text, .draw, .sign].contains(tool) { NSCursor.crosshair.set() } else { super.cursorUpdate(with: event) }
    }

    override func mouseMoved(with event: NSEvent) {
        super.mouseMoved(with: event)
        if let tool = markup?.tool, [.note, .text, .draw, .sign].contains(tool) { NSCursor.crosshair.set() }
    }

    // --- The line being drawn, and a box around what's picked: over the page, not in it (PDFKit draws its pages on
    // threads of its own, where none of this can be read) ---

    private let overlay = MarkupOverlay()

    func refreshOverlay() {
        if overlay.superview == nil {
            overlay.autoresizingMask = [.width, .height]
            addSubview(overlay)
            overlay.markup = self
            NotificationCenter.default.addObserver(forName: NSView.boundsDidChangeNotification, object: nil, queue: .main) {
                [weak self] note in
                MainActor.assumeIsolated {  // (scrolled or zoomed: the box goes with the page)
                    guard let self, let clip = note.object as? NSView, clip.isDescendant(of: self) else { return }
                    self.overlay.needsDisplay = true
                }
            }
        }
        overlay.frame = bounds
        overlay.needsDisplay = true
    }

    fileprivate func drawOverlay() {
        if let stroke {
            let path = NSBezierPath()
            path.lineWidth = 2 * scaleFactor
            path.lineCapStyle = .round
            path.move(to: convert(stroke.points[0], from: stroke.page))
            for point in stroke.points.dropFirst() { path.line(to: convert(point, from: stroke.page)) }
            PdfMarkup.ink.setStroke()
            path.stroke()
        }
        if let selected = markup?.selected, let page = selected.page {
            NSColor.controlAccentColor.setStroke()
            NSBezierPath(rect: convert(selected.bounds, from: page).insetBy(dx: -2, dy: -2)).stroke()
        }
    }
}

/// Drawn over the PDF, never in the way of a click.
private final class MarkupOverlay: NSView {
    weak var markup: MarkupPDFView?
    override func hitTest(_ point: NSPoint) -> NSView? { nil }
    override func draw(_ dirtyRect: NSRect) { markup?.drawOverlay() }
}

/// A menu item that runs a closure.
final class ClosureItem: NSMenuItem {
    private let run: () -> Void

    init(_ title: String, _ run: @escaping () -> Void) {
        self.run = run
        super.init(title: title, action: #selector(go), keyEquivalent: "")
        target = self
    }

    required init(coder: NSCoder) { fatalError("not from a nib") }

    @objc private func go() { run() }
}

struct PdfKitView: NSViewRepresentable {
    let view: PDFView
    func makeNSView(context: Context) -> PDFView { view }
    func updateNSView(_ view: PDFView, context: Context) {}
}

struct PdfMarkupView: View {
    @ObservedObject var model: PageModel
    @ObservedObject var markup: PdfMarkup

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 4) {
                tool(.select, "cursorarrow", "Select and move")
                tool(.highlight, "highlighter", "Highlight text")
                Menu {
                    ForEach(PdfMarkup.colors.indices, id: \.self) { i in
                        Button { markup.color = i } label: {
                            Label(PdfMarkup.colors[i].name, systemImage: markup.color == i ? "checkmark" : "circle")
                        }
                    }
                } label: {
                    Image(nsImage: PdfMarkup.dot(markup.color))
                }
                .menuStyle(.borderlessButton).fixedSize().help("Highlight and note color")
                .accessibilityLabel("Color: \(PdfMarkup.colors[markup.color].name)")
                Divider().frame(height: 18).padding(.horizontal, 4)
                tool(.note, "note.text", "Add a note")
                tool(.text, "textformat", "Add text")
                tool(.draw, "pencil.tip", "Draw")
                Button {
                    if PdfMarkup.signature == nil { markup.signing = true } else { markup.tool = .sign }
                } label: { icon("signature", on: markup.tool == .sign) }
                    .buttonStyle(.plain).help("Sign").accessibilityLabel("Sign")
                    .contextMenu { Button("Draw a New Signature…") { markup.signing = true } }
                    .popover(isPresented: $markup.signing) { SignaturePad { markup.sign($0) } }
                Spacer(minLength: 12)
                Text(markup.message.isEmpty ? markup.page : markup.message)
                    .font(.callout).foregroundStyle(.secondary).lineLimit(1)
                Spacer(minLength: 12)
                Button { markup.undoLast() } label: { icon("arrow.uturn.backward", on: false) }
                    .buttonStyle(.plain).disabled(!markup.canUndo).help("Undo (⌘Z)").accessibilityLabel("Undo")
                Button("Save a Copy…") { markup.saveCopy() }.help("The original stays as it is (⌘S)")
            }
            .padding(.leading, 84)  // (clear of the window's own buttons)
            .padding(.trailing, 14)
            .frame(height: 44)
            .background(.bar)
            Divider()
            PdfKitView(view: markup.view)
        }
        .ignoresSafeArea()
    }

    private func tool(_ tool: MarkupTool, _ symbol: String, _ name: String) -> some View {
        Button { markup.tool = markup.tool == tool ? .select : tool } label: { icon(symbol, on: markup.tool == tool) }
            .buttonStyle(.plain).help(name).accessibilityLabel(name)
            .accessibilityAddTraits(markup.tool == tool ? .isSelected : [])
    }

    private func icon(_ symbol: String, on: Bool) -> some View {
        Image(systemName: symbol).font(.system(size: 14))
            .foregroundStyle(on ? AnyShapeStyle(.tint) : AnyShapeStyle(.primary))
            .frame(width: 30, height: 28)
            .background(RoundedRectangle(cornerRadius: 7).fill(on ? AnyShapeStyle(.tint.opacity(0.18)) : AnyShapeStyle(.clear)))
            .contentShape(Rectangle())
    }
}

/// Where you draw your signature, with the mouse or a finger on the trackpad.
struct SignaturePad: View {
    let done: (Signature) -> Void
    @State private var strokes: [[CGPoint]] = []
    @State private var drawing = false
    private let size = CGSize(width: 360, height: 140)

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Draw your signature").font(.headline)
            Canvas { context, _ in
                for stroke in strokes {
                    var path = Path()
                    path.addLines(stroke)
                    context.stroke(path, with: .color(Color(nsColor: PdfMarkup.ink)),
                                   style: StrokeStyle(lineWidth: 2.4, lineCap: .round, lineJoin: .round))
                }
            }
            .frame(width: size.width, height: size.height)
            .background(RoundedRectangle(cornerRadius: 8).fill(.white))
            .gesture(DragGesture(minimumDistance: 0).onChanged { value in
                if drawing { strokes[strokes.count - 1].append(value.location) } else { strokes.append([value.location]) }
                drawing = true
            }.onEnded { _ in drawing = false })
            .accessibilityLabel("Signature")
            HStack {
                Text("Kept until you quit Eclipse").font(.caption).foregroundStyle(.secondary)
                Spacer()
                Button("Clear") { strokes = [] }.disabled(strokes.isEmpty)
                Button("Use") { use() }.keyboardShortcut(.defaultAction).disabled(!strokes.contains { $0.count > 1 })
            }
        }
        .padding(16)
    }

    private func use() {
        let real = strokes.filter { $0.count > 1 }, all = real.flatMap { $0 }
        guard let left = all.map(\.x).min(), let right = all.map(\.x).max(), let top = all.map(\.y).min(),
              let bottom = all.map(\.y).max() else { return }
        done(Signature(strokes: real.map { $0.map { CGPoint(x: $0.x - left, y: bottom - $0.y) } },  // (a PDF counts up)
                       size: CGSize(width: max(right - left, 1), height: max(bottom - top, 1))))
    }
}

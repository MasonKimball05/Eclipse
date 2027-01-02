// Downloads: into the app's folder in the Files app ("On My iPhone", Eclipse). The list is what's in that folder, so a
// file you delete or move in Files is gone from here too. One that's still coming, or that failed, is above them.

import Observation
import QuickLook
import SwiftUI
import WebKit

@MainActor @Observable
final class Downloads: NSObject {
    struct File: Identifiable, Equatable {
        var url: URL
        var size: Int
        var added: Date
        var id: URL { url }
    }

    @MainActor @Observable
    final class Coming: Identifiable {
        let id = UUID()
        @ObservationIgnored let download: WKDownload
        @ObservationIgnored var to: URL?
        @ObservationIgnored let begun: () -> Void
        @ObservationIgnored let screen: () -> UIViewController?
        var name = ""
        var failed: String?
        init(_ download: WKDownload, screen: @escaping () -> UIViewController?, begun: @escaping () -> Void) {
            (self.download, self.screen, self.begun) = (download, screen, begun)
        }
    }

    private(set) var files: [File] = []
    private(set) var coming: [Coming] = []
    /// A file was agreed to: its list is shown.
    @ObservationIgnored var onStart: () -> Void = {}
    private let folder: URL

    init(folder: URL) {
        self.folder = folder
        super.init()
        look()
    }

    func look() {
        let keys: Set<URLResourceKey> = [.fileSizeKey, .addedToDirectoryDateKey, .creationDateKey, .isRegularFileKey]
        let found = (try? FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: Array(keys), options: .skipsHiddenFiles)) ?? []
        let unfinished = Set(coming.compactMap { $0.to?.lastPathComponent })
        files = found.compactMap { url in
            guard let about = try? url.resourceValues(forKeys: keys), about.isRegularFile == true, !unfinished.contains(url.lastPathComponent) else { return nil }
            return File(url: url, size: about.fileSize ?? 0, added: about.addedToDirectoryDate ?? about.creationDate ?? .distantPast)
        }.sorted { $0.added > $1.added }
    }

    func take(_ download: WKDownload, screen: @escaping () -> UIViewController?, begun: @escaping () -> Void) {
        download.delegate = self
        coming.insert(Coming(download, screen: screen, begun: begun), at: 0)
    }

    func stop(_ one: Coming) {
        one.download.cancel { _ in }
        drop(one)
    }

    private func drop(_ one: Coming) {
        if let to = one.to { try? FileManager.default.removeItem(at: to) }
        coming.removeAll { $0 === one }
        look()
    }

    func delete(_ file: File) {
        try? FileManager.default.removeItem(at: file.url)
        look()
    }

    private func find(_ download: WKDownload) -> Coming? { coming.first { $0.download === download } }

    /// A name that's free: "Notes.pdf", then "Notes 2.pdf".
    static func free(_ suggested: String, in folder: URL) -> URL {
        var name = suggested.replacingOccurrences(of: "/", with: "-").trimmingCharacters(in: .whitespacesAndNewlines)
        while name.hasPrefix(".") { name.removeFirst() }
        if name.isEmpty { name = "Download" }
        let end = (name as NSString).pathExtension, start = String((name as NSString).deletingPathExtension.prefix(120))
        var n = 1
        while true {
            let url = folder.appending(path: (n == 1 ? start : "\(start) \(n)") + (end.isEmpty ? "" : ".\(end)"))
            if !FileManager.default.fileExists(atPath: url.path) { return url }
            n += 1
        }
    }
}

extension Downloads: WKDownloadDelegate {
    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String) async -> URL? {
        guard let one = find(download) else { return nil }
        guard let screen = one.screen() else {
            drop(one)
            return nil
        }
        let size = response.expectedContentLength > 0 ? " (\(response.expectedContentLength.formatted(.byteCount(style: .file))))" : ""
        let yes = await withCheckedContinuation { done in
            let ask = UIAlertController(title: "Download “\(suggestedFilename)”?", message: "From \(response.url?.host() ?? "this page")\(size)", preferredStyle: .alert)
            ask.addAction(UIAlertAction(title: "Cancel", style: .cancel) { _ in done.resume(returning: false) })
            ask.addAction(UIAlertAction(title: "Download", style: .default) { _ in done.resume(returning: true) })
            screen.present(ask, animated: true)
        }
        guard yes else {
            drop(one)
            one.begun()
            return nil
        }
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let to = Self.free(suggestedFilename, in: folder)
        (one.to, one.name) = (to, to.lastPathComponent)
        one.begun()
        onStart()
        return to
    }

    func downloadDidFinish(_ download: WKDownload) {
        coming.removeAll { $0.download === download }
        look()
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        guard let one = find(download) else { return }
        if one.to == nil { coming.removeAll { $0 === one }; return }  // (you said no, or it never began)
        if let to = one.to { try? FileManager.default.removeItem(at: to) }
        one.failed = error.localizedDescription
    }
}

struct DownloadsScreen: View {
    @Environment(Browser.self) private var browser
    @Environment(\.dismiss) private var dismiss
    @State private var looking: URL?

    var body: some View {
        let downloads = browser.downloads
        NavigationStack {
            List {
                ForEach(downloads.coming.filter { !$0.name.isEmpty }) { one in
                    HStack {
                        VStack(alignment: .leading) {
                            Text(one.name).lineLimit(1).truncationMode(.middle)
                            if let failed = one.failed {
                                Text(failed).font(.caption).foregroundStyle(.red)
                            } else {
                                ProgressView(one.download.progress).labelsHidden()
                            }
                        }
                        Button(one.failed == nil ? "Stop" : "Remove", systemImage: "xmark.circle.fill") { downloads.stop(one) }
                            .labelStyle(.iconOnly).foregroundStyle(.secondary).buttonStyle(.borderless)
                    }
                }
                ForEach(downloads.files) { file in
                    Button { looking = file.url } label: {
                        LabeledContent {
                            Text(file.size.formatted(.byteCount(style: .file)))
                        } label: {
                            Text(file.url.lastPathComponent).lineLimit(1).truncationMode(.middle)
                            Text(file.added, format: .relative(presentation: .named))
                        }
                    }
                    .tint(.primary)
                    .swipeActions {
                        Button("Delete", systemImage: "trash", role: .destructive) { downloads.delete(file) }
                        ShareLink(item: file.url)
                    }
                    .contextMenu {
                        ShareLink(item: file.url)
                        Button("Delete", systemImage: "trash", role: .destructive) { downloads.delete(file) }
                    }
                }
            }
            .overlay {
                if downloads.files.isEmpty && downloads.coming.allSatisfy({ $0.name.isEmpty }) {
                    ContentUnavailableView("No Downloads", systemImage: "arrow.down.circle", description: Text("Files you download are kept in the Files app, in Eclipse's folder."))
                }
            }
            .navigationTitle("Downloads")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done", role: .close) { dismiss() } } }
            .quickLookPreview($looking)
            .refreshable { downloads.look() }
            .onAppear { downloads.look() }
        }
    }
}

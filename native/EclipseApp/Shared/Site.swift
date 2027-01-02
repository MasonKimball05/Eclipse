// A small made-up site for the tests, on this machine only.

import Foundation
import Network
import UIKit

final class Site: @unchecked Sendable {
    private let listener: NWListener
    private let queue = DispatchQueue(label: "site")
    var address: String { "http://localhost:\(listener.port!.rawValue)" }

    static let pages = [
        "/": page("Field notes", """
            <h1>Field notes</h1><p><a href="/two">Second page</a></p><p><a href="/two" target="_blank">New window</a></p>
            <p><a href="/file">Get the file</a></p><p><a href="/ask">Questions</a></p><p><a href="/secret">Members</a></p>
            <p><a href="tel:+15550100">Call</a></p><p><a href="http://nowhere.invalid/">Broken</a></p>
            <p>A word about honeybees.</p><div style="height:3000px"></div><p>The end</p>
            <footer style="position:fixed;bottom:0;left:0;right:0"><a href="/foot">Foot link</a></footer>
            """),
        "/two": page("Second page", "<h1>Two</h1>"),
        "/icon": page("With an icon", "<link rel=icon href='/small.ico' sizes='16x16'><link rel=apple-touch-icon href='/icon.png'><h1>Icon</h1>"),
        "/foot": page("Foot page", "<h1>Foot</h1>"),
        "/secret": page("Members", "<h1>Welcome in</h1>"),
        "/ask": page("Questions", "<p id=a></p><script>setTimeout(() => { a.textContent = confirm('Keep going?') + ' ' + prompt('Your name?', 'Ada') }, 300)</script>"),
    ]

    /// A red square.
    private static let icon = UIGraphicsImageRenderer(size: CGSize(width: 180, height: 180)).pngData {
        UIColor.red.setFill()
        $0.fill(CGRect(x: 0, y: 0, width: 180, height: 180))
    }

    static func page(_ title: String, _ body: String) -> String {
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>\(title)</title><body style='font:17px system-ui'>\(body)"
    }

    init() throws {
        listener = try NWListener(using: .tcp)
        let ready = DispatchSemaphore(value: 0)
        listener.stateUpdateHandler = { if case .ready = $0 { ready.signal() } }
        listener.newConnectionHandler = { [queue] connection in
            connection.start(queue: queue)
            connection.receive(minimumIncompleteLength: 1, maximumLength: 65536) { data, _, _, _ in
                let asked = String(decoding: data ?? Data(), as: UTF8.self)
                connection.send(content: Self.answer(asked), contentContext: .finalMessage, isComplete: true,
                                completion: .contentProcessed { _ in connection.cancel() })
            }
        }
        listener.start(queue: queue)
        guard ready.wait(timeout: .now() + 10) == .success else { throw CocoaError(.fileReadUnknown) }
    }

    deinit { listener.cancel() }

    private static func answer(_ asked: String) -> Data {
        let words = asked.split(separator: " ")
        let path = words.count > 1 ? String(words[1]) : "/"
        func made(_ status: String, _ headers: String, _ body: String) -> Data {
            Data("HTTP/1.1 \(status)\r\n\(headers)Content-Length: \(body.utf8.count)\r\nConnection: close\r\n\r\n\(body)".utf8)
        }
        if path == "/file" {
            return made("200 OK", "Content-Type: text/plain\r\nContent-Disposition: attachment; filename=\"Bee notes.txt\"\r\n", "Bees dance to point the way.")
        }
        if path == "/icon.png" {
            return Data("HTTP/1.1 200 OK\r\nContent-Type: image/png\r\nContent-Length: \(icon.count)\r\nConnection: close\r\n\r\n".utf8) + icon
        }
        if path == "/secret" && !asked.contains("Basic " + Data("ada:bees".utf8).base64EncodedString()) {
            return made("401 Unauthorized", "WWW-Authenticate: Basic realm=\"Members\"\r\n", "")
        }
        guard let page = pages[path] else { return made("404 Not Found", "Content-Type: text/html\r\n", "Nothing here") }
        return made("200 OK", "Content-Type: text/html\r\n", page)
    }
}

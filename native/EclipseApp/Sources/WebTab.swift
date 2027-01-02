// A tab: one page in Apple's own web view (WKWebView), and what a screen needs to know of it. Nothing is added to the
// pages themselves. Alerts, sign-in boxes, link menus, find, video and file choosing are all the system's own.

import EclipseKit
import Observation
import UIKit
import WebKit

@MainActor @Observable
final class WebTab: NSObject, Identifiable {
    let id: String
    let isPrivate: Bool
    private(set) var url: String
    private(set) var title: String
    var used: Date
    private(set) var progress = 0.0
    private(set) var isLoading = false
    private(set) var canGoBack = false
    /// The page that isn't there was never gone to: the one before it is still in the web view, under the reason.
    private(set) var aside = false
    private(set) var canGoForward = false
    /// Why the page isn't there.
    private(set) var problem: Problem?
    private(set) var desktop = false
    /// The Space it's in, and the pinned tab or Favorite it was opened from.
    var space: String?
    var pin: String?
    /// Its page, while it's loaded (the ones you used longest ago aren't).
    private(set) var web: WKWebView?

    struct Problem: Equatable { var title, text: String }

    /// How its page looked when you left it, for its card.
    var picture: UIImage?

    @ObservationIgnored var opener: String?
    @ObservationIgnored var state: Data?
    @ObservationIgnored private weak var browser: Browser?
    @ObservationIgnored private var watching: [NSKeyValueObservation] = []
    @ObservationIgnored private var noting: Task<Void, Never>?
    @ObservationIgnored private var noted = ""
    @ObservationIgnored private var untitled = true
    @ObservationIgnored private var crashes: [Date] = []

    init(browser: Browser, url: String, isPrivate: Bool, space: String? = nil) {
        (self.browser, self.url, self.isPrivate) = (browser, url, isPrivate)
        (id, title, used) = (UUID().uuidString, "", .now)
        self.space = space
        desktop = browser.choice(space, \.desktop, else: \.desktop)
    }

    init(browser: Browser, saved: Browser.Saved.Tab) {
        (self.browser, id, url, title, used, isPrivate) = (browser, saved.id, saved.url, saved.title, saved.used, false)
        (space, pin) = (saved.space, saved.pin)
        desktop = saved.desktop ?? browser.choices.desktop
    }

    var saved: Browser.Saved.Tab { .init(id: id, url: url, title: title, used: used, desktop: desktop, space: space, pin: pin) }
    var label: String { !title.isEmpty ? title : url.isEmpty ? "New Tab" : siteHost(url) }
    var link: URL? { URL(string: url) }

    // MARK: Its page

    /// The web view, made if it isn't there (where it was, if that's known). `configuration`: WebKit's, for a window a page opened.
    func page(_ configuration: WKWebViewConfiguration? = nil) -> WKWebView {
        if let web { return web }
        let web = WKWebView(frame: .zero, configuration: configuration ?? self.configuration())
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = true
        web.isFindInteractionEnabled = true
        #if DEBUG
        web.isInspectable = true
        #endif
        let refresh = UIRefreshControl()
        refresh.addAction(UIAction { [weak self, weak refresh] _ in
            self?.reload()
            refresh?.endRefreshing()
        }, for: .valueChanged)
        web.scrollView.refreshControl = refresh
        self.web = web
        watch(web)
        if configuration == nil {
            if let state = browser?.keptState(self) { web.interactionState = state }
            if web.url == nil && !web.isLoading { load(url) }
        }
        return web
    }

    private func configuration() -> WKWebViewConfiguration {
        let made = WKWebViewConfiguration()
        made.websiteDataStore = browser?.dataStore(privately: isPrivate) ?? .nonPersistent()
        made.applicationNameForUserAgent = "Version/\(UIDevice.current.systemVersion) Mobile/15E148 Safari/604.1"  // (as Safari says)
        made.allowsInlineMediaPlayback = true
        made.allowsPictureInPictureMediaPlayback = true
        made.mediaTypesRequiringUserActionForPlayback = .all
        return made
    }

    func discard() {
        noting?.cancel()
        watching = []
        web?.stopLoading()
        web?.navigationDelegate = nil
        web?.uiDelegate = nil
        web?.removeFromSuperview()
        web = nil
        (isLoading, progress, canGoBack, canGoForward) = (false, 0, false, false)
    }

    private func watch(_ web: WKWebView) {
        // (WebKit changes these on the main thread)
        func on<T>(_ key: KeyPath<WKWebView, T>, _ then: @escaping @MainActor (WebTab, WKWebView) -> Void) {
            watching.append(web.observe(key, options: [.initial, .new]) { [weak self] web, _ in
                MainActor.assumeIsolated { if let self { then(self, web) } }
            })
        }
        on(\.estimatedProgress) { $0.progress = $1.estimatedProgress }
        on(\.isLoading) { $0.isLoading = $1.isLoading }
        on(\.canGoBack) { $0.canGoBack = $1.canGoBack }
        on(\.canGoForward) { $0.canGoForward = $1.canGoForward }
        on(\.title) { tab, web in
            guard let title = web.title, !title.isEmpty else { return }
            tab.title = String(title.prefix(300))
            tab.note(after: tab.untitled ? 0 : 1)
        }
        on(\.url) { tab, web in
            guard let url = web.url?.absoluteString, url != "about:blank", url != tab.url else { return }
            if siteHost(url) != siteHost(tab.url) { tab.title = "" }
            tab.url = url
            tab.note()
        }
    }

    /// Into History: a page that's here, at once; an address or title that changes as you read, once it has settled.
    private func note(after seconds: Double = 1) {
        noting?.cancel()
        guard seconds > 0 else { return visited() }
        noting = Task {
            try? await Task.sleep(for: .seconds(seconds))
            if !Task.isCancelled && !isLoading { visited() }
        }
    }

    /// The page that's here, which isn't always `url`: that's already the next one while it's on its way.
    private func visited() {
        guard problem == nil, let web, let here = web.backForwardList.currentItem?.url.absoluteString else { return }
        let title = String((web.title ?? "").prefix(300))
        browser?.visited(self, url: here, title: title, again: noted == here)
        (noted, untitled) = (here, title.isEmpty)
    }

    // MARK: Going places

    func load(_ address: String) {
        guard let link = URL(string: address) else { return }
        url = address
        (problem, aside) = (nil, false)
        page().load(URLRequest(url: link))
    }

    func reload() {
        let again = aside
        (problem, aside) = (nil, false)
        let web = page()
        if again || web.url == nil { load(url) } else { web.reload() }
    }

    /// A picture of the page as it is now (small: it's for a card).
    func takePicture() async {
        guard let web, web.window != nil, web.bounds.width > 0, problem == nil else { return }
        let how = WKSnapshotConfiguration()
        how.snapshotWidth = 220
        how.afterScreenUpdates = false
        if let made = try? await web.takeSnapshot(configuration: how) { picture = made }
    }

    func stop() { web?.stopLoading() }

    func back() {
        defer { (problem, aside) = (nil, false) }
        guard aside, let web, let here = web.backForwardList.currentItem else {
            web?.goBack()
            return
        }
        (url, title) = (here.url.absoluteString, web.title ?? "")
    }

    func forward() {
        (problem, aside) = (nil, false)
        web?.goForward()
    }

    /// The system's find bar is up. (It doesn't tell when it's closed, so that's looked at while it's there.)
    private(set) var finding = false

    func find() {
        guard let bar = web?.findInteraction else { return }
        bar.presentFindNavigator(showingReplace: false)
        guard !finding else { return }
        finding = true
        Task { [weak self] in
            repeat { try? await Task.sleep(for: .milliseconds(400)) } while self?.web?.findInteraction?.isFindNavigatorVisible == true
            self?.finding = false
        }
    }

    func askForDesktop(_ on: Bool) {
        desktop = on
        browser?.save()
        reload()
    }

    var zoom: Double { browser?.choices.zoom[siteHost(url)] ?? usual }
    private var usual: Double { browser?.choices.textSize ?? 1 }

    /// A site's text and pictures larger or smaller, and so the next time too (at the usual size, nothing's kept).
    func zoom(to size: Double) {
        let size = (min(3, max(0.5, size)) * 100).rounded() / 100
        web?.pageZoom = size
        guard !isPrivate else { return }
        browser?.choices.zoom[siteHost(url)] = abs(size - usual) < 0.005 ? nil : size
    }

    /// The screen it's on, to ask you something (none while you're elsewhere: it isn't asked, and the page is told no).
    private var screen: UIViewController? {
        guard var top = web?.window?.rootViewController else { return nil }
        while let over = top.presentedViewController, !over.isBeingDismissed { top = over }
        return top is UIAlertController ? nil : top
    }
}

// MARK: - Pages coming and going

extension WebTab: WKNavigationDelegate {
    func webView(_ web: WKWebView, decidePolicyFor action: WKNavigationAction, preferences: WKWebpagePreferences) async
        -> (WKNavigationActionPolicy, WKWebpagePreferences) {
        preferences.preferredContentMode = desktop ? .desktop : .recommended
        if action.shouldPerformDownload { return (.download, preferences) }
        guard let link = action.request.url, let scheme = link.scheme?.lowercased() else { return (.cancel, preferences) }
        if ["http", "https", "about", "blob", "data", "javascript", "file"].contains(scheme) { return (.allow, preferences) }
        openElsewhere(link)
        return (.cancel, preferences)
    }

    /// A phone number, an email address, another app's link: only if you say so.
    private func openElsewhere(_ link: URL) {
        guard let screen else { return }
        let known = ["tel", "sms", "mailto", "facetime"].contains(link.scheme?.lowercased() ?? "")
        let what = known ? link.absoluteString.removingPercentEncoding ?? link.absoluteString : "another app (\(link.scheme ?? "")://)"
        let ask = UIAlertController(title: "Leave Eclipse?", message: "\(siteHost(url)) wants to open \(String(what.prefix(120))).", preferredStyle: .alert)
        ask.addAction(UIAlertAction(title: "Cancel", style: .cancel))
        ask.addAction(UIAlertAction(title: "Open", style: .default) { _ in UIApplication.shared.open(link) })
        screen.present(ask, animated: true)
    }

    func webView(_ web: WKWebView, decidePolicyFor response: WKNavigationResponse) async -> WKNavigationResponsePolicy {
        let attached = ((response.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition") ?? "").lowercased().hasPrefix("attachment")
        return response.canShowMIMEType && !(attached && response.isForMainFrame) ? .allow : .download
    }

    func webView(_ web: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) { take(download) }
    func webView(_ web: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) { take(download) }

    private func take(_ download: WKDownload) {
        browser?.downloads.take(download, screen: { [weak self] in self?.screen }) { [weak self] in
            // (a tab opened only for the file has nothing to show)
            guard let self, let browser = self.browser, self.web?.url == nil || self.web?.backForwardList.currentItem == nil else { return }
            browser.close(self)
        }
    }

    func webView(_ web: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) { (problem, aside) = (nil, false) }

    func webView(_ web: WKWebView, didCommit navigation: WKNavigation!) {
        web.pageZoom = zoom
        (noted, untitled) = ("", true)
    }

    func webView(_ web: WKWebView, didFinish navigation: WKNavigation!) {
        note(after: 0)
        if !isPrivate, problem == nil, let icons = browser?.icons { Task { await icons.look(at: web) } }
    }

    func webView(_ web: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { failed(error) }
    func webView(_ web: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { failed(error) }

    private func failed(_ error: Error) {
        let error = error as NSError
        // (stopped, gone elsewhere first, or turned into a download: nothing's wrong)
        if error.domain == NSURLErrorDomain && error.code == NSURLErrorCancelled || error.domain == "WebKitErrorDomain" { return }
        if let wanted = error.userInfo[NSURLErrorFailingURLErrorKey] as? URL { url = wanted.absoluteString }
        let site = siteHost(url), here = web?.backForwardList.currentItem?.url.absoluteString
        aside = here != nil && here != url
        switch error.code {
        case NSURLErrorNotConnectedToInternet, NSURLErrorDataNotAllowed:
            problem = Problem(title: "You're Offline", text: "Eclipse can't open \(site) without a connection.")
        case NSURLErrorCannotFindHost, NSURLErrorDNSLookupFailed:
            problem = Problem(title: "Can't Find This Site", text: "There's nothing at \(site). Check the address.")
        case NSURLErrorTimedOut:
            problem = Problem(title: "No Answer", text: "\(site) took too long to answer.")
        case NSURLErrorServerCertificateUntrusted, NSURLErrorServerCertificateHasBadDate, NSURLErrorServerCertificateNotYetValid,
             NSURLErrorServerCertificateHasUnknownRoot, NSURLErrorSecureConnectionFailed:
            problem = Problem(title: "Not a Private Connection", text: "Eclipse can't be sure this is really \(site), so it wasn't opened.")
        default:
            problem = Problem(title: "Can't Open This Page", text: error.localizedDescription)
        }
    }

    func webViewWebContentProcessDidTerminate(_ web: WKWebView) {
        // (the system takes a page's memory back: it's loaded again, but one that keeps falling over isn't, over and over)
        crashes = crashes.filter { $0.timeIntervalSinceNow > -60 } + [.now]
        if crashes.count <= 2 { web.reload() } else { problem = Problem(title: "This Page Keeps Stopping", text: "It may need more memory than there is.") }
    }

    func webView(_ web: WKWebView, respondTo challenge: URLAuthenticationChallenge) async -> (URLSession.AuthChallengeDisposition, URLCredential?) {
        let space = challenge.protectionSpace
        guard [NSURLAuthenticationMethodHTTPBasic, NSURLAuthenticationMethodHTTPDigest].contains(space.authenticationMethod) else {
            return (.performDefaultHandling, nil)
        }
        guard let screen, challenge.previousFailureCount < 3 else { return (.cancelAuthenticationChallenge, nil) }
        return await withCheckedContinuation { done in
            let ask = UIAlertController(title: "Sign In to \(space.host)", message: space.receivesCredentialSecurely || space.protocol == "https"
                                        ? nil : "Your password will be sent without encryption.", preferredStyle: .alert)
            ask.addTextField { $0.placeholder = "Name"; $0.textContentType = .username; $0.autocapitalizationType = .none; $0.autocorrectionType = .no }
            ask.addTextField { $0.placeholder = "Password"; $0.textContentType = .password; $0.isSecureTextEntry = true }
            ask.addAction(UIAlertAction(title: "Cancel", style: .cancel) { _ in done.resume(returning: (.cancelAuthenticationChallenge, nil)) })
            ask.addAction(UIAlertAction(title: "Sign In", style: .default) { _ in
                let credential = URLCredential(user: ask.textFields?[0].text ?? "", password: ask.textFields?[1].text ?? "", persistence: .forSession)
                done.resume(returning: (.useCredential, credential))
            })
            screen.present(ask, animated: true)
        }
    }
}

// MARK: - What a page asks of you

extension WebTab: WKUIDelegate {
    func webView(_ web: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        browser?.adopt(configuration, from: self)
    }

    func webViewDidClose(_ web: WKWebView) { browser?.close(self) }

    private func ask(_ text: String, cancel: Bool, field: String? = nil) async -> String? {
        guard let screen else { return nil }
        return await withCheckedContinuation { done in
            let ask = UIAlertController(title: siteHost(url), message: String(text.prefix(2000)), preferredStyle: .alert)
            if let field { ask.addTextField { $0.text = field } }
            if cancel { ask.addAction(UIAlertAction(title: "Cancel", style: .cancel) { _ in done.resume(returning: nil) }) }
            ask.addAction(UIAlertAction(title: "OK", style: .default) { _ in done.resume(returning: ask.textFields?.first?.text ?? "") })
            screen.present(ask, animated: true)
        }
    }

    func webView(_ web: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo) async {
        _ = await ask(message, cancel: false)
    }

    func webView(_ web: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo) async -> Bool {
        await ask(message, cancel: true) != nil
    }

    func webView(_ web: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?, initiatedByFrame frame: WKFrameInfo) async -> String? {
        await ask(prompt, cancel: true, field: defaultText ?? "")
    }

    /// A link held down: the system's own menu, with new tabs at its top.
    func webView(_ web: WKWebView, contextMenuConfigurationFor element: WKContextMenuElementInfo) async -> UIContextMenuConfiguration? {
        guard let link = element.linkURL, ["http", "https"].contains(link.scheme?.lowercased() ?? "") else { return nil }
        return UIContextMenuConfiguration(identifier: nil, previewProvider: nil) { [weak self] suggested in
            guard let self, let browser = self.browser else { return nil }
            var mine = [UIAction(title: "Open in New Tab", image: UIImage(systemName: "plus.square.on.square")) { _ in
                browser.open(link.absoluteString, privately: self.isPrivate, behind: true, from: self)
            }]
            if !self.isPrivate {
                mine.append(UIAction(title: "Open in Private Tab", image: UIImage(systemName: "eyeglasses")) { _ in
                    browser.open(link.absoluteString, privately: true, from: self)
                })
            }
            return UIMenu(children: [UIMenu(options: .displayInline, children: mine)] + suggested)
        }
    }
}

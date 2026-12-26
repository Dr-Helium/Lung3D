import Cocoa
import WebKit
import UniformTypeIdentifiers

final class Desktop: NSObject, NSApplicationDelegate, NSWindowDelegate, WKScriptMessageHandler, WKNavigationDelegate {
    private var checkingUpdates = false
    private var manualCheck = false
    var window: NSWindow!
    var web: WKWebView!
    var worker: Process!
    var input: Pipe!
    var fileStem = "Lung3D"
    var pendingModel: URL?
    var pageReady = false
    var hasFile = false
    private var savingModel = false
    private var quitAfterSave = false

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        if !sender.isDocumentEdited && !savingModel { return true }
        // The last window exits the app. Route both close and Cmd-Q through
        // the same decision while keeping the web view alive for saving.
        DispatchQueue.main.async { NSApp.terminate(nil) }
        return false
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if savingModel {
            quitAfterSave = true
            return .terminateCancel
        }
        if quitAfterSave { return .terminateCancel }
        guard window?.isDocumentEdited == true else { return .terminateNow }
        let alert = NSAlert()
        alert.messageText = "退出前要保存模型吗？"
        alert.informativeText = "「\(fileStem)」有未保存的更改。直接退出将丢失这些更改。"
        alert.addButton(withTitle: "保存并退出")
        alert.addButton(withTitle: "取消").keyEquivalent = "\u{1b}"
        alert.addButton(withTitle: "不保存并退出").hasDestructiveAction = true
        switch alert.runModal() {
        case .alertThirdButtonReturn:
            return .terminateNow
        case .alertFirstButtonReturn:
            quitAfterSave = true
            web.evaluateJavaScript("receive({requestSave:true}); void 0") { _, error in
                if let error {
                    self.quitAfterSave = false
                    NSAlert(error: error).runModal()
                }
            }
        default:
            break
        }
        return .terminateCancel
    }

    private func finishSave(_ ok: Bool) {
        savingModel = false
        let shouldQuit = quitAfterSave && ok && !window.isDocumentEdited
        quitAfterSave = false
        if shouldQuit { DispatchQueue.main.async { NSApp.terminate(nil) } }
    }

    func modelSavePanel() -> NSSavePanel {
        let panel = NSSavePanel()
        panel.allowedContentTypes = [UTType(filenameExtension:"lung3d")!]
        panel.isExtensionHidden = false
        panel.nameFieldStringValue = fileStem + ".lung3d"
        return panel
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        for url in urls where url.isFileURL && url.pathExtension.lowercased() == "lung3d" {
            receiveModel(url)
        }
    }

    func receiveModel(_ url: URL) {
        if hasFile || pendingModel != nil {
            // Keep the existing case and any unsaved edits in their own window.
            let config = NSWorkspace.OpenConfiguration()
            config.createsNewApplicationInstance = true
            NSWorkspace.shared.open([url], withApplicationAt: Bundle.main.bundleURL,
                                    configuration: config) { _, error in
                if let error { DispatchQueue.main.async { NSAlert(error:error).runModal() } }
            }
        } else if pageReady {
            openCase(url)
        } else {
            pendingModel = url
        }
    }

    @objc private func openTimings(_ sender: Any?) {
        let folder = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/Lung3D")
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        NSWorkspace.shared.open(folder)
    }

    @objc private func openProject(_ sender: Any?) {
        NSWorkspace.shared.open(Updates.project)
    }

    @objc private func checkForUpdates(_ sender: NSMenuItem) {
        checkUpdates(manual: true)
    }

    private func checkUpdates(manual: Bool) {
        if manual { manualCheck = true }
        guard !checkingUpdates else { return }
        checkingUpdates = true
        Task { @MainActor in
            defer {
                checkingUpdates = false
                manualCheck = false
            }
            if !manual {
                let claimed = await Task.detached(priority: .utility) {
                    let directory = URL.applicationSupportDirectory
                        .appendingPathComponent(Bundle.main.bundleIdentifier!)
                    return (try? Updates.claimDay(in: directory)) == true
                }.value
                if !claimed && !manualCheck { return }
            }
            let current = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as! String
            let alert = NSAlert()
            do {
                if let version = try await Updates.check(current: current) {
                    alert.messageText = "发现新版本 Lung3D \(version)"
                    alert.informativeText = "当前版本为 \(current)。是否前往 GitHub 发布页下载更新？"
                    alert.addButton(withTitle: "前往下载")
                    alert.addButton(withTitle: "稍后").keyEquivalent = "\u{1b}"
                    if await alert.beginSheetModal(for: window) == .alertFirstButtonReturn {
                        NSWorkspace.shared.open(Updates.latest)
                    }
                    return
                }
                guard manualCheck else { return }
                alert.messageText = "Lung3D 已是最新版本"
                alert.informativeText = "当前版本为 \(current)。"
            } catch {
                guard manualCheck else { return }
                alert.messageText = "暂时无法检查更新"
                alert.informativeText = "无法获取 GitHub 上的版本信息，请检查网络连接或稍后重试。"
            }
            alert.addButton(withTitle: "好")
            _ = await alert.beginSheetModal(for: window)
        }
    }

    @objc private func showAbout(_ sender: Any?) {
        let paragraph = NSMutableParagraphStyle()
        paragraph.alignment = .center
        paragraph.lineSpacing = 3
        let credits = NSAttributedString(
            string: "在 Mac 上离线重建胸部 CT，对照查看肺血管、支气管、肺叶与肺段。\n\n仅供非商业研究，未经临床验证。\n请勿用于诊断、治疗或手术规划。",
            attributes: [.paragraphStyle: paragraph, .font: NSFont.systemFont(ofSize: 12),
                         .foregroundColor: NSColor.labelColor])
        NSApp.orderFrontStandardAboutPanel(options: [.credits: credits])
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if action.navigationType == .linkActivated {
            decisionHandler(.cancel)
            if action.request.url == Updates.project { openProject(nil) }
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        pageReady = true
        if let url = pendingModel {
            pendingModel = nil
            openCase(url)
        }
    }

    func openCase(_ url: URL) {
        hasFile = true
        fileStem = Self.stem(for: url)
        window.title = "Lung3D  ·  " + fileStem
        web.evaluateJavaScript("opening()")
        send(["op":"open", "path":url.path])
    }

    static func stem(for url: URL) -> String {
        let name = (url.hasDirectoryPath ? url : url.deletingPathExtension()).lastPathComponent
        return name.isEmpty ? "Lung3D" : name
    }
    let root = Bundle.main.resourceURL!
    func applicationDidFinishLaunching(_ notification: Notification) {
        let menu = NSMenu()
        let appItem = menu.addItem(withTitle: "Lung3D", action:nil, keyEquivalent:"")
        let items = NSMenu()
        items.addItem(withTitle:"关于 Lung3D", action:#selector(showAbout(_:)), keyEquivalent:"").target = self
        items.addItem(withTitle:"检查更新…", action:#selector(checkForUpdates(_:)), keyEquivalent:"").target = self
        items.addItem(.separator())
        items.addItem(withTitle:"关闭窗口", action:#selector(NSWindow.performClose(_:)), keyEquivalent:"w")
        items.addItem(withTitle:"退出 Lung3D", action:#selector(NSApplication.terminate(_:)), keyEquivalent:"q")
        appItem.submenu = items
        let help = NSMenu(title: "帮助")
        help.addItem(withTitle:"Lung3D 帮助（GitHub）", action:#selector(openProject(_:)), keyEquivalent:"?").target = self
        help.addItem(withTitle:"打开重建耗时日志文件夹", action:#selector(openTimings(_:)), keyEquivalent:"").target = self
        menu.addItem(withTitle:help.title, action:nil, keyEquivalent:"").submenu = help
        NSApp.mainMenu = menu
        NSApp.helpMenu = help
        let config = WKWebViewConfiguration()
        config.userContentController.add(self,name:"desktop")
        web = WKWebView(frame:NSRect(x:0,y:0,width:1160,height:760),configuration:config)
        web.navigationDelegate = self
        window = NSWindow(contentRect:web.frame, styleMask:[.titled,.closable,.resizable,.miniaturizable],backing:.buffered,defer:false)
        window.delegate = self
        window.isReleasedWhenClosed = false
        window.title = "Lung3D"
        window.appearance = NSAppearance(named:.darkAqua)
        window.contentMinSize = NSSize(width:840,height:570)
        window.contentView = web
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        start()
        let html = try! String(contentsOf:root.appendingPathComponent("index.html"),encoding:.utf8)
        web.loadHTMLString(html,baseURL:nil)
        checkUpdates(manual: false)
    }
    private func stopWorker() {
        guard worker.isRunning else { return }
        let pid = worker.processIdentifier
        if getpgid(pid) == pid { kill(-pid, SIGTERM) }
        else { worker.terminate() }
    }

    func start() {
        let proc = Process(), output = Pipe()
        worker = proc
        input = Pipe()
        proc.executableURL = root.appendingPathComponent("python/bin/python3.12")
        proc.environment = ProcessInfo.processInfo.environment.merging(["LUNG_TIMING": "1"]) { _, new in new }
        proc.arguments = ["-I","-B","-u",root.appendingPathComponent("engine.py").path]
        proc.standardInput = input
        proc.standardOutput = output
        do { try proc.run() } catch {
            NSAlert(error:error).runModal()
            NSApp.terminate(nil)
            return
        }
        DispatchQueue.global().async {
            var buffer = Data()
            while true {
                let chunk = output.fileHandleForReading.availableData
                if chunk.isEmpty { break }
                buffer.append(chunk)
                if !chunk.contains(10) { continue }
                while let i = buffer.firstIndex(of:10) {
                    let json = String(decoding:buffer[..<i],as:UTF8.self)
                    buffer.removeSubrange(...i)
                    DispatchQueue.main.async {
                        if proc === self.worker {
                            self.web.evaluateJavaScript("receive("+json+")")
                        }
                    }
                }
            }
            DispatchQueue.main.async {
                if proc === self.worker { self.web.evaluateJavaScript("receive({dead:true})") }
            }
        }
    }
    func userContentController(_ controller: WKUserContentController,didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, var request = message.body as? [String:Any],
              let op = request["op"] as? String else { return }
        if op == "modelState" {
            window.isDocumentEdited = request["dirty"] as? Bool == true
            return
        }
        if op == "saveFinished" {
            finishSave(request["ok"] as? Bool == true)
            return
        }
        if op == "reset" {
            finishSave(false)
            stopWorker()
            start()
            return
        }
        if op == "snapshot" {
            guard let encoded = request["png"] as? String, let png = Data(base64Encoded: encoded) else {return}
            let panel = NSSavePanel()
            panel.allowedContentTypes = [.png]
            let timestamp = DateFormatter()
            timestamp.locale = Locale(identifier: "en_US_POSIX")
            timestamp.timeZone = .current
            timestamp.dateFormat = "yyyyMMdd_HHmmss_SSS"
            panel.nameFieldStringValue = "\(fileStem)_\(timestamp.string(from: Date())).png"
            guard panel.runModal() == .OK, let url = panel.url else {return}
            do {
                try png.write(to: url, options: .atomic)
                web.evaluateJavaScript("receive({snapshotSaved:true})")
            } catch { NSAlert(error:error).runModal() }
            return
        }
        if op == "open" || op == "save" {
            let panel:NSSavePanel
            if op == "open" {
                let picker = NSOpenPanel()
                let model = UTType(filenameExtension:"lung3d")!
                let kind = request["kind"] as? String
                let archives: [UTType] = [.zip, UTType(filenameExtension:"rar")!,
                                          UTType(filenameExtension:"7z")!]
                picker.canChooseDirectories = kind != "model"
                picker.canChooseFiles = true
                switch kind {
                case "dicom":
                    picker.title = "选择 DICOM 压缩包或文件夹"
                    picker.message = "支持 ZIP、RAR、7Z，或直接选择包含 CT 影像的文件夹。"
                    picker.allowedContentTypes = archives
                case "model":
                    picker.title = "打开重建模型"
                    picker.allowedContentTypes = [model]
                default:
                    picker.allowedContentTypes = archives + [model]
                }
                panel = picker
            } else {
                panel = modelSavePanel()
            }
            guard panel.runModal() == .OK, let url = panel.url else {
                if op == "save" { finishSave(false) }
                return
            }
            if op == "open" {
                openCase(url)
                return
            }
            savingModel = true
            request["path"] = url.path
            web.evaluateJavaScript("saving()")
        }
        send(request)
    }
    func send(_ request: [String:Any]) {
        do {
            var data = try JSONSerialization.data(withJSONObject:request)
            data.append(10)
            try input.fileHandleForWriting.write(contentsOf:data)
        } catch { web.evaluateJavaScript("receive({dead:true})") }
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool { true }
    func applicationWillTerminate(_ notification:Notification) {
        stopWorker()
    }
}
let app = NSApplication.shared
let delegate = Desktop()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()

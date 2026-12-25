// Brain Wallpaper (shareable build).
// Plays the looping brain video that ships inside the app as a live wallpaper: behind the
// desktop icons, on every screen and every Space. The regular wallpaper is never changed,
// so quitting the app brings it straight back.
import AVFoundation
import Cocoa
import ServiceManagement

let fm = FileManager.default
let home = fm.homeDirectoryForCurrentUser
let logURL = home.appendingPathComponent("Library/Logs/Brain Wallpaper.log")
let defaults = UserDefaults.standard

func log(_ msg: String) {
    let line = "\(ISO8601DateFormatter().string(from: Date()))  \(msg)\n"
    try? fm.createDirectory(at: logURL.deletingLastPathComponent(), withIntermediateDirectories: true)
    if let h = try? FileHandle(forWritingTo: logURL) {
        h.seekToEndOfFile(); h.write(line.data(using: .utf8)!); try? h.close()
    } else {
        try? line.write(to: logURL, atomically: true, encoding: .utf8)
    }
}

func resource(_ name: String, _ ext: String) -> URL? {
    Bundle.main.url(forResource: name, withExtension: ext)
}

func fileSize(_ u: URL) -> Int {
    (try? fm.attributesOfItem(atPath: u.path)[.size] as? Int) ?? -1
}

func showAlert(_ title: String, _ text: String) {
    NSApp.activate(ignoringOtherApps: true)
    let a = NSAlert()
    a.messageText = title
    a.informativeText = text
    a.runModal()
}

// MARK: Live wallpaper window

final class ScreenWallpaper {
    let window: NSWindow
    let player = AVQueuePlayer()
    let looper: AVPlayerLooper

    init(screen: NSScreen, video: URL) {
        looper = AVPlayerLooper(player: player, templateItem: AVPlayerItem(url: video))
        player.isMuted = true
        player.preventsDisplaySleepDuringVideoPlayback = false

        window = NSWindow(contentRect: screen.frame, styleMask: [.borderless],
                          backing: .buffered, defer: false)
        window.setFrame(screen.frame, display: false)
        // just above the system wallpaper, below the desktop icons
        window.level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.desktopWindow)) + 1)
        window.collectionBehavior = [.canJoinAllSpaces, .stationary, .ignoresCycle, .fullScreenNone]
        window.ignoresMouseEvents = true
        window.isOpaque = true
        window.hasShadow = false
        window.backgroundColor = .black
        window.isReleasedWhenClosed = false

        let view = NSView(frame: NSRect(origin: .zero, size: screen.frame.size))
        view.wantsLayer = true
        view.layer?.backgroundColor = NSColor.black.cgColor
        let pl = AVPlayerLayer(player: player)
        pl.videoGravity = .resizeAspectFill
        pl.frame = view.bounds
        pl.autoresizingMask = [.layerWidthSizable, .layerHeightSizable]
        view.layer?.addSublayer(pl)
        window.contentView = view
        window.orderFrontRegardless()
        player.play()
    }

    func close() {
        player.pause()
        window.orderOut(nil)
        window.close()
    }
}

// MARK: Screen saver
// macOS has no public way to add a video screen saver, so the video is added to the list of
// Aerial screen savers (a file in the user's Library). It is only added or removed when the
// user picks the menu item, and macOS can drop it when it updates its Aerials, so it is
// re-added hourly while the option is on.

let aerialsDir: URL = {
    if let p = ProcessInfo.processInfo.environment["BRAIN_WALLPAPER_AERIALS_DIR"] {
        return URL(fileURLWithPath: p)  // for testing on a copy
    }
    return home.appendingPathComponent("Library/Application Support/com.apple.wallpaper/aerials")
}()
let ssAssetID = "B7A1B000-0000-4000-8000-000000000020"
let ssCategoryID = "B7A1B000-0000-4000-8000-000000000021"
let ssSubcategoryID = "B7A1B000-0000-4000-8000-000000000022"
let ssName = "Brain Wallpaper"
var manifestURL: URL { aerialsDir.appendingPathComponent("manifest/entries.json") }
var ssVideo: URL { aerialsDir.appendingPathComponent("videos/\(ssAssetID).mov") }
var ssThumb: URL { aerialsDir.appendingPathComponent("thumbnails/\(ssAssetID).png") }

enum ScreenSaverError: Error {
    case noList, unreadable, missingFiles
    case copyFailed(String), writeFailed(String)
}

func readManifest() throws -> [String: Any] {
    guard fm.fileExists(atPath: manifestURL.path) else { throw ScreenSaverError.noList }
    guard let data = try? Data(contentsOf: manifestURL),
          let doc = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
          doc["assets"] is [[String: Any]], doc["categories"] is [[String: Any]]
    else { throw ScreenSaverError.unreadable }
    return doc
}

func writeManifest(_ doc: [String: Any]) throws {
    do {
        let out = try JSONSerialization.data(withJSONObject: doc,
                                             options: [.prettyPrinted, .withoutEscapingSlashes])
        try out.write(to: manifestURL, options: .atomic)
    } catch { throw ScreenSaverError.writeFailed(error.localizedDescription) }
}

func screenSaverListed() -> Bool {
    guard let doc = try? readManifest(), let assets = doc["assets"] as? [[String: Any]] else { return false }
    return assets.contains { $0["id"] as? String == ssAssetID }
}

/// Copies the video into the Aerials folder and lists it. Safe to call repeatedly.
func addScreenSaver() throws {
    var doc = try readManifest()
    guard let video = resource("BrainWallpaper", "mov"), let thumb = resource("Thumbnail", "png")
    else { throw ScreenSaverError.missingFiles }
    for (src, dst) in [(video, ssVideo), (thumb, ssThumb)] where fileSize(src) != fileSize(dst) {
        do {
            try fm.createDirectory(at: dst.deletingLastPathComponent(), withIntermediateDirectories: true)
            if fm.fileExists(atPath: dst.path) { try fm.removeItem(at: dst) }
            try fm.copyItem(at: src, to: dst)
            log("screen saver: copied \(dst.lastPathComponent)")
        } catch { throw ScreenSaverError.copyFailed(error.localizedDescription) }
    }
    var assets = doc["assets"] as! [[String: Any]]
    var cats = doc["categories"] as! [[String: Any]]
    let hasAsset = assets.contains { $0["id"] as? String == ssAssetID }
    let hasCat = cats.contains { $0["id"] as? String == ssCategoryID }
    if hasAsset && hasCat { return }
    assets.removeAll { $0["id"] as? String == ssAssetID }
    cats.removeAll { $0["id"] as? String == ssCategoryID }
    let preview = ssThumb.absoluteString
    assets.append([
        "accessibilityLabel": ssName, "localizedNameKey": ssName,
        "id": ssAssetID, "shotID": "BRAIN_000020",
        "categories": [ssCategoryID], "subcategories": [ssSubcategoryID],
        "includeInShuffle": false, "showInTopLevel": true, "preferredOrder": 0,
        "pointsOfInterest": [String: String](),
        "previewImage": preview,
        "url-4K-SDR-240FPS": ssVideo.absoluteString,
    ])
    cats.append([
        "id": ssCategoryID, "localizedNameKey": ssName, "localizedDescriptionKey": ssName,
        "preferredOrder": 0, "previewImage": preview, "representativeAssetID": ssAssetID,
        "subcategories": [[
            "id": ssSubcategoryID, "localizedNameKey": ssName, "localizedDescriptionKey": ssName,
            "preferredOrder": 0, "previewImage": preview, "representativeAssetID": ssAssetID,
        ]],
    ])
    doc["assets"] = assets
    doc["categories"] = cats
    try writeManifest(doc)
    log("screen saver: added to the Aerials list")
}

func removeScreenSaver() throws {
    var doc = try readManifest()
    var assets = doc["assets"] as! [[String: Any]]
    var cats = doc["categories"] as! [[String: Any]]
    assets.removeAll { $0["id"] as? String == ssAssetID }
    cats.removeAll { $0["id"] as? String == ssCategoryID }
    doc["assets"] = assets
    doc["categories"] = cats
    try writeManifest(doc)
    try? fm.removeItem(at: ssVideo)
    try? fm.removeItem(at: ssThumb)
    log("screen saver: removed from the Aerials list")
}

func openScreenSaverSettings() {
    if let u = URL(string: "x-apple.systempreferences:com.apple.ScreenSaver-Settings.extension") {
        NSWorkspace.shared.open(u)
    }
}

// MARK: App

final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuDelegate {
    var walls: [ScreenWallpaper] = []
    var statusItem: NSStatusItem!
    var pauseItem: NSMenuItem!
    var loginItem: NSMenuItem!
    var screenSaverItem: NSMenuItem!
    var paused = false
    var rebuildPending = false
    let video = resource("BrainWallpaper", "mov")
    var translocated: Bool { Bundle.main.bundlePath.contains("/AppTranslocation/") }

    func applicationDidFinishLaunching(_ notification: Notification) {
        guard video != nil else {
            showAlert("Brain Wallpaper is damaged", "Its video is missing. Please download it again.")
            NSApp.terminate(nil); return
        }
        log("started \(Bundle.main.bundlePath)")
        setupMenu()
        build()
        NotificationCenter.default.addObserver(
            self, selector: #selector(screensChanged),
            name: NSApplication.didChangeScreenParametersNotification, object: nil)
        let ws = NSWorkspace.shared.notificationCenter
        ws.addObserver(self, selector: #selector(screensSlept),
                       name: NSWorkspace.screensDidSleepNotification, object: nil)
        ws.addObserver(self, selector: #selector(screensWoke),
                       name: NSWorkspace.screensDidWakeNotification, object: nil)
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) { self.logStatus() }
        keepScreenSaver()
        Timer.scheduledTimer(withTimeInterval: 3600, repeats: true) { _ in self.keepScreenSaver() }
        DispatchQueue.main.async { self.firstRunChecks() }
    }

    func firstRunChecks() {
        if translocated {
            NSApp.activate(ignoringOtherApps: true)
            let a = NSAlert()
            a.messageText = "Move Brain Wallpaper to Applications"
            a.informativeText = "macOS is running it from a temporary copy, so it can't open at login. "
                + "Quit, drag Brain Wallpaper into your Applications folder, and open it from there."
            a.addButton(withTitle: "Quit")
            a.addButton(withTitle: "Keep Running")
            if a.runModal() == .alertFirstButtonReturn { NSApp.terminate(nil) }
            return
        }
        guard !defaults.bool(forKey: "welcomed") else { return }
        defaults.set(true, forKey: "welcomed")
        NSApp.activate(ignoringOtherApps: true)
        let a = NSAlert()
        a.messageText = "Brain Wallpaper is running"
        a.informativeText = "Your desktop now shows the live brain on every screen. "
            + "Use the brain icon in the menu bar to pause it, add it as a screen saver, or quit. "
            + "Quitting brings back your regular wallpaper.\n\nOpen Brain Wallpaper automatically when you log in?"
        a.addButton(withTitle: "Open at Login")
        a.addButton(withTitle: "Not Now")
        if a.runModal() == .alertFirstButtonReturn { setLogin(true) }
    }

    func setupMenu() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        statusItem.button?.image = NSImage(systemSymbolName: "brain", accessibilityDescription: "Brain Wallpaper")
        let menu = NSMenu()
        menu.delegate = self
        menu.addItem(NSMenuItem(title: "Brain Wallpaper", action: nil, keyEquivalent: ""))
        menu.addItem(.separator())
        pauseItem = item("Pause", #selector(togglePause))
        menu.addItem(pauseItem)
        loginItem = item("Open at Login", #selector(toggleLogin))
        menu.addItem(loginItem)
        screenSaverItem = item("Add to Screen Savers…", #selector(toggleScreenSaver))
        menu.addItem(screenSaverItem)
        menu.addItem(.separator())
        menu.addItem(item("About Brain Wallpaper", #selector(about)))
        menu.addItem(item("Quit Brain Wallpaper", #selector(quit), key: "q"))
        statusItem.menu = menu
    }

    func item(_ title: String, _ action: Selector, key: String = "") -> NSMenuItem {
        let i = NSMenuItem(title: title, action: action, keyEquivalent: key)
        i.target = self
        return i
    }

    func menuNeedsUpdate(_ menu: NSMenu) {
        pauseItem.title = paused ? "Resume" : "Pause"
        loginItem.state = SMAppService.mainApp.status == .enabled ? .on : .off
        loginItem.isEnabled = !translocated
        screenSaverItem.title = screenSaverListed() ? "Remove from Screen Savers" : "Add to Screen Savers…"
    }

    func build() {
        walls.forEach { $0.close() }
        walls = []
        guard let video else { return }
        for s in NSScreen.screens {
            let w = ScreenWallpaper(screen: s, video: video)
            if paused { w.player.pause() }
            walls.append(w)
            log("screen \(s.localizedName) \(Int(s.frame.width))x\(Int(s.frame.height))")
        }
    }

    func logStatus() {
        for (i, w) in walls.enumerated() {
            let st = w.player.timeControlStatus == .playing ? "playing" : "not playing (\(w.player.timeControlStatus.rawValue))"
            let t = CMTimeGetSeconds(w.player.currentTime())
            log("wall \(i): \(st), t=\(String(format: "%.1f", t))s, err=\(String(describing: w.player.currentItem?.error))")
        }
    }

    // MARK: Open at login

    func setLogin(_ on: Bool) {
        let svc = SMAppService.mainApp
        do {
            if on { try svc.register() } else { try svc.unregister() }
            log("open at login: \(on) -> status \(svc.status.rawValue)")
        } catch {
            log("open at login failed: \(error)")
        }
        if on && svc.status == .requiresApproval {
            showAlert("Allow Brain Wallpaper to open at login",
                      "Turn on Brain Wallpaper in System Settings → General → Login Items.")
            SMAppService.openSystemSettingsLoginItems()
        } else if on && svc.status != .enabled {
            showAlert("Couldn't turn on Open at Login",
                      "You can add Brain Wallpaper yourself in System Settings → General → Login Items.")
        }
    }

    @objc func toggleLogin() { setLogin(SMAppService.mainApp.status != .enabled) }

    // MARK: Screen saver

    func keepScreenSaver() {
        guard defaults.bool(forKey: "screenSaver") else { return }
        do { try addScreenSaver() } catch { log("screen saver: could not keep it listed: \(error)") }
    }

    @objc func toggleScreenSaver() {
        if screenSaverListed() {
            do {
                try removeScreenSaver()
                defaults.set(false, forKey: "screenSaver")
                showAlert("Removed from screen savers",
                          "If Brain Wallpaper was your screen saver, choose another one in System Settings → Screen Saver.")
            } catch { screenSaverFailed(error) }
            return
        }
        do {
            try addScreenSaver()
            defaults.set(true, forKey: "screenSaver")
        } catch { screenSaverFailed(error); return }
        NSApp.activate(ignoringOtherApps: true)
        let a = NSAlert()
        a.messageText = "Added to screen savers"
        a.informativeText = "In System Settings → Screen Saver, choose Brain Wallpaper.\n\n"
            + "If it isn't in the list yet, click Reload List. macOS reloads its wallpaper service, "
            + "so your desktop may blink once."
        a.addButton(withTitle: "Open Screen Saver Settings")
        a.addButton(withTitle: "Reload List")
        a.addButton(withTitle: "Done")
        switch a.runModal() {
        case .alertFirstButtonReturn:
            openScreenSaverSettings()
        case .alertSecondButtonReturn:
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/killall")
            p.arguments = ["WallpaperAgent"]  // launchd restarts it, and it re-reads the list
            try? p.run()
            p.waitUntilExit()
            log("screen saver: reloaded WallpaperAgent")
            DispatchQueue.main.asyncAfter(deadline: .now() + 2) { openScreenSaverSettings() }
        default:
            break
        }
    }

    func screenSaverFailed(_ error: Error) {
        log("screen saver: \(error)")
        let text: String
        switch error {
        case ScreenSaverError.noList:
            text = "This Mac's screen saver list wasn't found. Open System Settings → Screen Saver once "
                + "so macOS creates it, then try again."
        case ScreenSaverError.unreadable:
            text = "This version of macOS keeps its screen saver list in a format Brain Wallpaper doesn't "
                + "recognise. The live wallpaper still works."
        default:
            text = "Something went wrong (\(error)). The live wallpaper still works."
        }
        showAlert("Couldn't change the screen saver list", text)
    }

    // MARK: Other menu actions

    @objc func about() {
        NSApp.activate(ignoringOtherApps: true)
        let credits = """
        Brain fibers: Advanced Atlas of 80 Bundles in MNI space, © Eleftherios Garyfallidis, \
        licensed CC BY 4.0 (creativecommons.org/licenses/by/4.0). Curated from the HCP-842 atlas: \
        Garyfallidis et al., NeuroImage 170 (2017) 283–297; Yeh et al., NeuroImage 178 (2018) 57–68.

        Brain surface: MNI ICBM152 2009c template. Copyright (C) 1993–2009 Louis Collins, \
        McConnell Brain Imaging Centre, Montreal Neurological Institute, McGill University.
        """
        NSApp.orderFrontStandardAboutPanel(options: [
            .credits: NSAttributedString(string: credits, attributes: [.font: NSFont.systemFont(ofSize: 11)]),
        ])
    }

    @objc func screensChanged() {
        guard !rebuildPending else { return }
        rebuildPending = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) {
            self.rebuildPending = false
            self.build()
        }
    }
    @objc func screensSlept() { walls.forEach { $0.player.pause() } }
    @objc func screensWoke() { if !paused { walls.forEach { $0.player.play() } } }
    @objc func togglePause() {
        paused.toggle()
        walls.forEach { paused ? $0.player.pause() : $0.player.play() }
    }
    @objc func quit() { NSApp.terminate(nil) }
}

// Command line: --screensaver-add / --screensaver-remove do just that and exit.
let args = CommandLine.arguments
if args.contains("--screensaver-add") || args.contains("--screensaver-remove") {
    do {
        if args.contains("--screensaver-add") { try addScreenSaver() } else { try removeScreenSaver() }
        print("ok: listed=\(screenSaverListed())")
        exit(0)
    } catch {
        print("failed: \(error)")
        exit(1)
    }
}

// Only one copy at a time.
if let id = Bundle.main.bundleIdentifier,
   NSRunningApplication.runningApplications(withBundleIdentifier: id)
       .contains(where: { $0.processIdentifier != ProcessInfo.processInfo.processIdentifier }) {
    exit(0)
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()

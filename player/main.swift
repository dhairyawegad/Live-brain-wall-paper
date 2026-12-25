// Brain Wallpaper: plays a looping video behind the desktop icons on every screen.
// The built-in display gets the MacBook-sized video; external displays get the 4K one.
import AVFoundation
import Cocoa

let home = FileManager.default.homeDirectoryForCurrentUser
let root = home.appendingPathComponent("brain-wallpaper")
let outDir = root.appendingPathComponent("out")
let logURL = root.appendingPathComponent("wallpaper.log")

func log(_ msg: String) {
    let line = "\(ISO8601DateFormatter().string(from: Date()))  \(msg)\n"
    if let h = try? FileHandle(forWritingTo: logURL) {
        h.seekToEndOfFile(); h.write(line.data(using: .utf8)!); try? h.close()
    } else {
        try? line.write(to: logURL, atomically: true, encoding: .utf8)
    }
}

func displayID(_ s: NSScreen) -> CGDirectDisplayID {
    (s.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value ?? 0
}

// Which rendered version plays, as named in out/ and screensaver/ ("v2" multicolor, "v3-Gold", "v4-Gold-Firing", "v5-Gold-PFC", "v6-Gold-Outline", "v7-Gold-Faint", "v8-Gold-Slow").
let version = "v8-Gold-Slow"

func media(for s: NSScreen) -> (video: URL, still: URL) {
    let builtin = CGDisplayIsBuiltin(displayID(s)) != 0
    let tag = builtin ? "MacBook" : "4K"
    return (outDir.appendingPathComponent("Brain-MRI-Tractography-\(tag)-\(version).mp4"),
            outDir.appendingPathComponent("Still-\(tag)-\(version).png"))
}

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
// The brain video is offered as an entry in macOS's Aerial screen saver list.
// macOS can rewrite that list when it updates its Aerials, so the entry is re-added if missing.
// This only keeps the entry in the list; it never changes which screen saver is selected.
let aerialsDir = home.appendingPathComponent("Library/Application Support/com.apple.wallpaper/aerials")
let ssAssetID = "B7A1B000-0000-4000-8000-000000000010"
let ssCategoryID = "B7A1B000-0000-4000-8000-000000000001"
let ssSubcategoryID = "B7A1B000-0000-4000-8000-000000000002"
let ssName = "Brain MRI Tractography"
let ssGroup = "Brain Wallpaper"

func fileSize(_ u: URL) -> Int {
    (try? FileManager.default.attributesOfItem(atPath: u.path)[.size] as? Int) ?? -1
}

func ensureScreenSaverAsset() {
    let fm = FileManager.default
    let srcVideo = root.appendingPathComponent("screensaver/Brain-MRI-Tractography-4K-\(version)-HEVC.mov")
    let srcThumb = root.appendingPathComponent("screensaver/thumbnail-\(version).png")
    let manifest = aerialsDir.appendingPathComponent("manifest/entries.json")
    let video = aerialsDir.appendingPathComponent("videos/\(ssAssetID).mov")
    let thumb = aerialsDir.appendingPathComponent("thumbnails/\(ssAssetID).png")
    guard fm.fileExists(atPath: srcVideo.path), fm.fileExists(atPath: manifest.path) else {
        log("screen saver: source video or Aerials list not found"); return
    }
    for (src, dst) in [(srcVideo, video), (srcThumb, thumb)] where fileSize(src) != fileSize(dst) {
        try? fm.createDirectory(at: dst.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? fm.removeItem(at: dst)
        do { try fm.copyItem(at: src, to: dst); log("screen saver: copied \(dst.lastPathComponent)") }
        catch { log("screen saver: copy failed \(error)") }
    }
    guard let data = try? Data(contentsOf: manifest),
          var doc = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
          var assets = doc["assets"] as? [[String: Any]],
          var cats = doc["categories"] as? [[String: Any]] else {
        log("screen saver: could not read Aerials list"); return
    }
    if assets.contains(where: { $0["id"] as? String == ssAssetID }) { return }
    let preview = thumb.absoluteString
    assets.append([
        "accessibilityLabel": ssName, "localizedNameKey": ssName,
        "id": ssAssetID, "shotID": "BRAIN_000010",
        "categories": [ssCategoryID], "subcategories": [ssSubcategoryID],
        "includeInShuffle": false, "showInTopLevel": true, "preferredOrder": 0,
        "pointsOfInterest": [String: String](),
        "previewImage": preview,
        "url-4K-SDR-240FPS": video.absoluteString,
    ])
    cats.removeAll { $0["id"] as? String == ssCategoryID }
    cats.append([
        "id": ssCategoryID, "localizedNameKey": ssGroup, "localizedDescriptionKey": ssGroup,
        "preferredOrder": 0, "previewImage": preview, "representativeAssetID": ssAssetID,
        "subcategories": [[
            "id": ssSubcategoryID, "localizedNameKey": ssGroup, "localizedDescriptionKey": ssGroup,
            "preferredOrder": 0, "previewImage": preview, "representativeAssetID": ssAssetID,
        ]],
    ])
    doc["assets"] = assets
    doc["categories"] = cats
    do {
        let out = try JSONSerialization.data(withJSONObject: doc, options: [.prettyPrinted, .withoutEscapingSlashes])
        try out.write(to: manifest, options: .atomic)
        log("screen saver: added \(ssName) to the Aerials list")
    } catch { log("screen saver: could not write Aerials list \(error)") }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    var walls: [ScreenWallpaper] = []
    var statusItem: NSStatusItem!
    var pauseItem: NSMenuItem!
    var paused = false
    var rebuildPending = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        setupMenu()
        rememberPreviousWallpapers()
        build()
        NotificationCenter.default.addObserver(
            self, selector: #selector(screensChanged),
            name: NSApplication.didChangeScreenParametersNotification, object: nil)
        let ws = NSWorkspace.shared.notificationCenter
        ws.addObserver(self, selector: #selector(screensSlept),
                       name: NSWorkspace.screensDidSleepNotification, object: nil)
        ws.addObserver(self, selector: #selector(screensWoke),
                       name: NSWorkspace.screensDidWakeNotification, object: nil)
        // Each Space keeps its own desktop picture, so refresh the still when a Space is entered.
        ws.addObserver(self, selector: #selector(spaceChanged),
                       name: NSWorkspace.activeSpaceDidChangeNotification, object: nil)
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) { self.logStatus() }
        ensureScreenSaverAsset()
        Timer.scheduledTimer(withTimeInterval: 3600, repeats: true) { _ in ensureScreenSaverAsset() }
    }

    func setupMenu() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        statusItem.button?.image = NSImage(systemSymbolName: "brain", accessibilityDescription: "Brain Wallpaper")
        let menu = NSMenu()
        menu.addItem(NSMenuItem(title: "Brain Wallpaper", action: nil, keyEquivalent: ""))
        menu.addItem(.separator())
        pauseItem = NSMenuItem(title: "Pause", action: #selector(togglePause), keyEquivalent: "")
        pauseItem.target = self
        menu.addItem(pauseItem)
        let quit = NSMenuItem(title: "Quit Brain Wallpaper", action: #selector(quit), keyEquivalent: "q")
        quit.target = self
        menu.addItem(quit)
        statusItem.menu = menu
    }

    // Save what the wallpaper was before, once, so it can be put back.
    func rememberPreviousWallpapers() {
        let f = root.appendingPathComponent("previous-wallpaper.txt")
        guard !FileManager.default.fileExists(atPath: f.path) else { return }
        var text = "Wallpaper before Brain Wallpaper was set up:\n"
        for s in NSScreen.screens {
            let url = NSWorkspace.shared.desktopImageURL(for: s)?.path ?? "(unknown)"
            text += "\(s.localizedName): \(url)\n"
        }
        try? text.write(to: f, atomically: true, encoding: .utf8)
    }

    func build() {
        walls.forEach { $0.close() }
        walls = []
        for s in NSScreen.screens {
            let m = media(for: s)
            guard FileManager.default.fileExists(atPath: m.video.path) else {
                log("missing video \(m.video.path)"); continue
            }
            setStill(m.still, on: s)
            let w = ScreenWallpaper(screen: s, video: m.video)
            if paused { w.player.pause() }
            walls.append(w)
            log("screen \(s.localizedName) \(Int(s.frame.width))x\(Int(s.frame.height)) -> \(m.video.lastPathComponent)")
        }
    }

    func setStill(_ still: URL, on s: NSScreen) {
        guard FileManager.default.fileExists(atPath: still.path),
              NSWorkspace.shared.desktopImageURL(for: s)?.standardizedFileURL != still.standardizedFileURL
        else { return }
        do {
            try NSWorkspace.shared.setDesktopImageURL(still, for: s, options: [
                .imageScaling: NSImageScaling.scaleProportionallyUpOrDown.rawValue,
                .allowClipping: true,
                .fillColor: NSColor.black])
        } catch { log("could not set still on \(s.localizedName): \(error)") }
    }

    @objc func spaceChanged() {
        for s in NSScreen.screens { setStill(media(for: s).still, on: s) }
    }

    func logStatus() {
        for (i, w) in walls.enumerated() {
            let st = w.player.timeControlStatus == .playing ? "playing" : "not playing (\(w.player.timeControlStatus.rawValue))"
            let t = CMTimeGetSeconds(w.player.currentTime())
            log("wall \(i): \(st), t=\(String(format: "%.1f", t))s, err=\(String(describing: w.player.currentItem?.error))")
        }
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
        pauseItem.title = paused ? "Resume" : "Pause"
    }
    @objc func quit() { NSApp.terminate(nil) }
}

// Only one copy at a time (login agent + manual open must not double up).
if let id = Bundle.main.bundleIdentifier,
   NSRunningApplication.runningApplications(withBundleIdentifier: id)
       .contains(where: { $0.processIdentifier != ProcessInfo.processInfo.processIdentifier }) {
    log("another instance is already running; exiting")
    exit(0)
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()

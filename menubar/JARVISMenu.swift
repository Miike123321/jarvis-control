import Cocoa
import Foundation

final class AppDelegate: NSObject, NSApplicationDelegate {
    private var statusItem: NSStatusItem!
    private let rootPath = ProcessInfo.processInfo.environment["JARVIS_ROOT"] ?? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("J.A.R.V.I.S").path
    private let baseURL = "http://127.0.0.1:8765"

    func applicationDidFinishLaunching(_ notification: Notification) {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let button = statusItem.button {
            button.title = "J.A.R.V.I.S."
            button.toolTip = "J.A.R.V.I.S. Control Room"
        }

        let menu = NSMenu()

        let openItem = NSMenuItem(title: "Открыть панель управления", action: #selector(openDashboard), keyEquivalent: "o")
        openItem.target = self
        menu.addItem(openItem)

        menu.addItem(NSMenuItem.separator())

        let devicesItem = NSMenuItem(title: "Устройства и подключения", action: #selector(openDevices), keyEquivalent: "")
        devicesItem.target = self
        menu.addItem(devicesItem)

        let chromeItem = NSMenuItem(title: "Chrome CDP", action: #selector(openChrome), keyEquivalent: "")
        chromeItem.target = self
        menu.addItem(chromeItem)

        let ffItem = NSMenuItem(title: "Freefall · Управление Mac", action: #selector(openComputer), keyEquivalent: "")
        ffItem.target = self
        menu.addItem(ffItem)

        let agentsItem = NSMenuItem(title: "Агенты и профили", action: #selector(openAgents), keyEquivalent: "")
        agentsItem.target = self
        menu.addItem(agentsItem)

        let effItem = NSMenuItem(title: "Аудит, тарифы и Eval-правила", action: #selector(openEfficiency), keyEquivalent: "")
        effItem.target = self
        menu.addItem(effItem)

        menu.addItem(NSMenuItem.separator())

        let restartItem = NSMenuItem(title: "Запустить / Перезапустить сервер", action: #selector(restartServer), keyEquivalent: "r")
        restartItem.target = self
        menu.addItem(restartItem)

        let folderItem = NSMenuItem(title: "Открыть папку J.A.R.V.I.S.", action: #selector(openFolder), keyEquivalent: "")
        folderItem.target = self
        menu.addItem(folderItem)

        let ffAppItem = NSMenuItem(title: "Открыть Freefall JARVIS.app", action: #selector(openFreefallApp), keyEquivalent: "")
        ffAppItem.target = self
        menu.addItem(ffAppItem)

        menu.addItem(NSMenuItem.separator())

        let quitItem = NSMenuItem(title: "Скрыть иконку из меню", action: #selector(quitApp), keyEquivalent: "q")
        quitItem.target = self
        menu.addItem(quitItem)

        statusItem.menu = menu
    }

    private func ensureServerAndOpen(_ anchor: String) {
        let target = baseURL + anchor
        guard let url = URL(string: "\(baseURL)/api/state") else { return }
        var req = URLRequest(url: url)
        req.timeoutInterval = 1.0
        URLSession.shared.dataTask(with: req) { [weak self] _, response, _ in
            let isUp = (response as? HTTPURLResponse)?.statusCode == 200
            DispatchQueue.main.async {
                if isUp {
                    if let openURL = URL(string: target) {
                        NSWorkspace.shared.open(openURL)
                    }
                } else {
                    self?.runShell("\(self?.rootPath ?? "")/J.A.R.V.I.S.command")
                    DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) {
                        if let openURL = URL(string: target) {
                            NSWorkspace.shared.open(openURL)
                        }
                    }
                }
            }
        }.resume()
    }

    private func runShell(_ path: String) {
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/bin/zsh")
        proc.arguments = ["-lc", path]
        try? proc.run()
    }

    @objc private func openDashboard() { ensureServerAndOpen("/") }
    @objc private func openDevices() { ensureServerAndOpen("/#devices") }
    @objc private func openChrome() { ensureServerAndOpen("/#chrome") }
    @objc private func openComputer() { ensureServerAndOpen("/#computer") }
    @objc private func openAgents() { ensureServerAndOpen("/#agents") }
    @objc private func openEfficiency() { ensureServerAndOpen("/#efficiency") }

    @objc private func restartServer() {
        runShell("\(rootPath)/jarvis-control/restart.command")
    }

    @objc private func openFolder() {
        NSWorkspace.shared.open(URL(fileURLWithPath: rootPath))
    }

    @objc private func openFreefallApp() {
        let appURL = URL(fileURLWithPath: NSHomeDirectory() + "/Applications/JARVIS/Freefall JARVIS.app")
        NSWorkspace.shared.open(appURL)
    }

    @objc private func quitApp() {
        NSApplication.shared.terminate(nil)
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let delegate = AppDelegate()
app.delegate = delegate
app.run()

import Flutter
import UIKit
import AVFoundation
import UserNotifications

/// نسخة فلاتر من الجسر اللي كان في WebViewController (ios/NQPhone/WebViewController.swift).
///
/// الصفحة بتنادي `window.NQiOS.post(type, data)` → فلاتر (lib/phone_host.dart) → هنا (القناة "nq/native", method = "ios").
/// وكل اللي iOS عاوز يقوله للصفحة (توكن VoIP، push وصل، أوامر CallKit) بيروح لفلاتر كـ "js".
final class PageBridge: NSObject {
    static let shared = PageBridge()

    private var channel: FlutterMethodChannel?
    private var inCall = false
    /// الصفحة قالت hello — قبلها أي أوامر للصفحة بتستنى في الطابور
    private var pageReady = false
    private var pendingJS: [String] = []

    func attach(_ messenger: FlutterBinaryMessenger) {
        let ch = FlutterMethodChannel(name: "nq/native", binaryMessenger: messenger)
        ch.setMethodCallHandler { [weak self] call, result in self?.handle(call, result) }
        channel = ch
    }

    private func handle(_ call: FlutterMethodCall, _ result: @escaping FlutterResult) {
        switch call.method {
        case "info":
            let ver = (Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String) ?? ""
            result(["version": ver, "env": CallManager.shared.apnsEnv])
        case "ios":
            let m = call.arguments as? [String: Any] ?? [:]
            fromPage(m["t"] as? String ?? "", m["d"].flatMap { $0 is NSNull ? nil : $0 })
            result(nil)
        case "loadStart":
            pageReady = false   // الصفحة بتتحمّل من جديد: نستنى hello تاني
            result(nil)
        case "pageLoaded", "micSettingsHint":
            result(nil)
        default:
            result(FlutterMethodNotImplemented)
        }
    }

    // MARK: - من الصفحة
    private func fromPage(_ t: String, _ d: Any?) {
        switch t {
        case "call": setCall((d as? Bool) ?? false)
        case "speaker": setSpeaker((d as? Bool) ?? false)
        case "notify":
            let m = d as? [String: Any] ?? [:]
            notify(title: m["title"] as? String ?? "NQ Phone", body: m["body"] as? String ?? "")
        case "open":
            if let s = d as? String, let u = URL(string: s) { UIApplication.shared.open(u) }
        case "share":
            if let s = d as? String, let vc = topViewController() {
                let a = UIActivityViewController(activityItems: [s], applicationActivities: nil)
                a.popoverPresentationController?.sourceView = vc.view
                a.popoverPresentationController?.sourceRect = CGRect(x: vc.view.bounds.midX, y: vc.view.bounds.midY, width: 1, height: 1)
                vc.present(a, animated: true)
            }
        case "haptic": UIImpactFeedbackGenerator(style: .medium).impactOccurred()
        // ---- CallKit / VoIP push ----
        case "hello":
            pageReady = true
            sendVoipToken()
            let q = pendingJS; pendingJS = []
            q.forEach { channel?.invokeMethod("js", arguments: $0) }
        case "sip-in": if let id = (d as? [String: Any])?["id"] as? String { CallManager.shared.sipArrived(id: id) }
        case "sip-answered": if let id = (d as? [String: Any])?["id"] as? String { CallManager.shared.sipAnswered(id: id) }
        case "sip-hangup": if let id = (d as? [String: Any])?["id"] as? String { CallManager.shared.hangupFromPage(id: id) }
        case "sip-end":
            if let m = d as? [String: Any], let id = m["id"] as? String {
                CallManager.shared.sipEnded(id: id, answered: (m["answered"] as? Bool) ?? false)
            }
        default: break
        }
    }

    private func setCall(_ on: Bool) {
        let s = AVAudioSession.sharedInstance()
        inCall = on
        UIDevice.current.isProximityMonitoringEnabled = on     // الشاشة تطفي لما تقرّب الموبايل من ودنك
        if CallManager.shared.hasActiveCall {
            // المكالمة ماشية من شاشة الآيفون (CallKit): هو اللي بيفتح ويقفل جلسة الصوت
            if on { try? s.setCategory(.playAndRecord, mode: .voiceChat, options: [.allowBluetooth, .allowBluetoothA2DP]) }
            return
        }
        if on {
            try? s.setCategory(.playAndRecord, mode: .voiceChat, options: [.allowBluetooth, .allowBluetoothA2DP])
            try? s.setActive(true)
        } else {
            try? s.overrideOutputAudioPort(.none)
            try? s.setActive(false, options: .notifyOthersOnDeactivation)
        }
    }

    private func setSpeaker(_ on: Bool) {
        let s = AVAudioSession.sharedInstance()
        if s.category != .playAndRecord { try? s.setCategory(.playAndRecord, mode: .voiceChat, options: [.allowBluetooth, .allowBluetoothA2DP]) }
        try? s.setActive(true)
        try? s.overrideOutputAudioPort(on ? .speaker : .none)
    }

    private func notify(title: String, body: String) {
        let c = UNMutableNotificationContent()
        c.title = title; c.body = body; c.sound = .default
        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: UUID().uuidString, content: c, trigger: nil))
    }

    private func topViewController() -> UIViewController? {
        let scene = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first
        var vc = scene?.windows.first { $0.isKeyWindow }?.rootViewController ?? scene?.windows.first?.rootViewController
        while let p = vc?.presentedViewController { vc = p }
        return vc
    }

    // MARK: - CallKit ↔ الصفحة
    private func js(_ code: String) {
        if pageReady, let ch = channel { ch.invokeMethod("js", arguments: code) } else { pendingJS.append(code) }
    }
    private func jsStr(_ s: String) -> String {
        let d = (try? JSONSerialization.data(withJSONObject: [s])) ?? Data("[\"\"]".utf8)
        let a = String(data: d, encoding: .utf8) ?? "[\"\"]"
        return String(a.dropFirst().dropLast())   // "..." مع escape صح
    }
    /// توكن الـ VoIP للصفحة (وهي بتسجّله على السيرفر مع رقم التحويلة)
    func sendVoipToken() {
        guard pageReady else { return }
        channel?.invokeMethod("js", arguments: "try{ window.NQiOSToken && NQiOSToken(\(jsStr(CallManager.shared.token)), '\(CallManager.shared.apnsEnv)') }catch(e){}")
    }
    /// push وصل: الصفحة توصل بالسنترال وتقول للسيرفر «جاهز»
    func pushArrived(id: String) {
        js("try{ window.NQiOSPush && NQiOSPush(\(jsStr(id))) }catch(e){}")
    }
    /// الموظف عمل حاجة من شاشة الآيفون: answer / reject / hangup / mute / unmute / dtmf:X / audio
    func callkit(_ action: String, id: String) {
        js("try{ window.NQiOSCK && NQiOSCK(\(jsStr(action)), \(jsStr(id))) }catch(e){}")
    }
}

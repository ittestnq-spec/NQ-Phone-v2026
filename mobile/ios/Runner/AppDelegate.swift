import Flutter
import UIKit
import UserNotifications

@main
@objc class AppDelegate: FlutterAppDelegate {
    /// محرك فلاتر بيتعمل هنا مش في الشاشة (scene): لما VoIP push يصحّي التطبيق في الخلفية iOS ممكن مايفتحش شاشة،
    /// والصفحة لازم تحمّل وتوصل بالسنترال وتقول «جاهز» برضه. الـ scene بس بيعرضه لما الشاشة تتفتح.
    lazy var engine = FlutterEngine(name: "nq", project: nil, allowHeadlessExecution: true)

    override func application(
        _ application: UIApplication,
        didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?
    ) -> Bool {
        CallManager.shared.start()      // لازم أول حاجة: PushKit بيصحّي التطبيق في الخلفية عشان المكالمات
        CallManager.shared.web = PageBridge.shared
        engine.run()                    // الصفحة تبدأ تحمّل على طول (حتى من غير شاشة) — lib/main.dart
        GeneratedPluginRegistrant.register(with: engine)
        PageBridge.shared.attach(engine.binaryMessenger)
        UNUserNotificationCenter.current().delegate = self
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge]) { _, _ in }
        return super.application(application, didFinishLaunchingWithOptions: launchOptions)
    }

    // الإشعار يظهر حتى والتطبيق مفتوح
    override func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                         withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .sound])
    }
}

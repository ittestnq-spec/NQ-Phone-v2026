import Flutter
import UIKit
import AVFoundation

/// iOS 27 بيلزم UIScene (من غيره التطبيق بيقفل أول ما يفتح).
/// الشاشة بتعرض نفس محرك فلاتر اللي اتعمل في AppDelegate (والصفحة ممكن تكون شغالة من قبل الشاشة بسبب VoIP push).
final class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options connectionOptions: UIScene.ConnectionOptions) {
        guard let ws = scene as? UIWindowScene, let app = UIApplication.shared.delegate as? AppDelegate else { return }
        let vc = FlutterViewController(engine: app.engine, nibName: nil, bundle: nil)
        vc.view.backgroundColor = UIColor(red: 0.96, green: 0.97, blue: 0.98, alpha: 1)
        let w = UIWindow(windowScene: ws)
        w.rootViewController = vc
        window = w
        w.makeKeyAndVisible()
        AVAudioSession.sharedInstance().requestRecordPermission { _ in }
    }
}

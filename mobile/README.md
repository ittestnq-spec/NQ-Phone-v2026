# NQ Phone — Flutter (أندرويد + آيفون)

تطبيق واحد للأندرويد والآيفون. صفحة التليفون (`phone.html`) بتتحمّل من السيرفر
`https://3.89.245.93.sslip.io/phone/` (في `lib/config.dart`)، فأي تحديث على السيرفر بيوصل الموبايلات على طول.

## الأرقام (نفس تطبيق NQ Phone)
| | أندرويد | آيفون |
|---|---|---|
| Package / Bundle ID | `sa.nq.phone` | `sa.nq.phone` |
| النسخة | `7.0.25` (versionCode 97) — `android/app/build.gradle.kts` | `1.0.0` (build 2) — `version:` في `pubspec.yaml` (البيلد بعد الـ `+`) |
| التوقيع | نفس Secrets: `NQ_KEYSTORE_FILE` / `NQ_KEYSTORE_PASS` / `NQ_KEY_ALIAS` / `NQ_KEY_PASS` | Team `2A5WW7DCG8` |

زوّد الأرقام قبل كل نسخة جديدة (TestFlight مابيقبلش رقم build اترفع قبل كده).

## إزاي بيشتغل
- `lib/phone_host.dart`: الـ WebView (flutter_inappwebview)، الروابط، المايك، التنزيلات، صفحة «مفيش نت».
- `lib/bridge_js.dart`: بيعمل `window.Android` و`window.NQiOS` بنفس الأسماء القديمة، فالصفحة مش محتاجة تتغير.
  دوال أندرويد اللي بترجع قيمة على طول (`audioRoutes`، `inSimCall`، `ringtoneName`…) بتقرا من نسخة Kotlin بيحدّثها.
- القناة `nq/native` بين Dart والكود الـ native:
  - **أندرويد** `android/app/src/main/kotlin/sa/nq/phone/`: `MainActivity` (كل دوال الجسر القديمة) +
    `PhoneService` و`BootReceiver` و`AudioRoute` و`KeepAlive` و`SimRecSync` و`LocalNet` و`FilesNet` و`PdfPrint` منقولين زي ما هم.
  - **آيفون** `ios/Runner/`: `CallManager.swift` (PushKit + CallKit) زي ما هو، و`PageBridge.swift` (الجسر القديم)،
    والمحرك بيتعمل في `AppDelegate` عشان الصفحة تشتغل لما VoIP push يصحّي التطبيق من غير شاشة.

## التشغيل
```bash
flutter pub get
flutter run                      # على الموبايل المتوصل
flutter build apk --release      # أندرويد
flutter build ipa                # آيفون (TestFlight)
```

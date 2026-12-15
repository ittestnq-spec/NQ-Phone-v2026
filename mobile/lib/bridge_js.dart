import 'dart:convert';

import 'config.dart';

/// السكربتات اللي بتتحقن في صفحة التليفون أول ما تبدأ تحمّل.
///
/// صفحة `phone.html` بتكلّم التطبيق القديم عن طريق `window.Android` (أندرويد) و`window.NQiOS` (آيفون).
/// هنا بنعمل نفس الاتنين بنفس الأسماء بالظبط، وجوّاهم بيكلّموا Flutter (`callHandler`)،
/// فالصفحة نفسها مش محتاجة تتغير وبتشتغل على التطبيق القديم والجديد.

/// دوال `window.Android` اللي مابترجعش حاجة → بتروح لـ Kotlin زي ما هي.
const List<String> kAndroidCalls = [
  'openUrl', 'copyText', 'keepAlive', 'onIncoming', 'onCallStateChanged', 'setAudioRoute',
  'ringButtons', 'dictate', 'dictateStop', 'pickRingtone', 'testRingtone', 'pickContact',
  'callWithSim', 'savePdf', 'setSimUpload', 'simSyncNow', 'localStart', 'localStop',
  'localRefresh', 'localSetReceive', 'localPickAndSend', 'localSendLastScan', 'openUri',
  'shareUriStr', 'setCreds', 'scanDocument', 'openLastScan', 'shareLastScan', 'sendLastScan',
  'openLink', 'notify', 'shareText', 'setSpeaker',
];

/// مشترك: الحارس (صفحة السيرفر بتاعنا بس) + طابور لحد ما جسر Flutter يجهز + تحميل ملفات blob:
String _common() => '''
(function () {
  if (window.__nqHost) return;
  window.__nqHost = ${jsonEncode(kServerUri.host)};
  var q = [];
  function flush() { var x = q; q = []; x.forEach(function (c) { c.res(window.__nqCall.apply(null, c.args)); }); }
  window.__nqCall = function (name) {
    var args = Array.prototype.slice.call(arguments, 1);
    if (location.host !== window.__nqHost) return Promise.resolve(null);
    var w = window.flutter_inappwebview;
    if (w && w.callHandler) return w.callHandler.apply(w, [name].concat(args));
    return new Promise(function (res) { q.push({ args: [name].concat(args), res: res }); });
  };
  window.addEventListener("flutterInAppWebViewPlatformReady", flush);
  // ملف blob: (تصدير Excel / صورة / PDF من الصفحة) → بايتس للتطبيق يحفظها أو يشاركها
  window.__nqBlob = function (url, name) {
    return fetch(url).then(function (r) { return r.blob(); }).then(function (b) {
      return new Promise(function (res) {
        var fr = new FileReader();
        fr.onload = function () { var s = String(fr.result), i = s.indexOf(","); res(window.__nqCall("blob", name || "", b.type || "", s.slice(i + 1))); };
        fr.readAsDataURL(b);
      });
    }).catch(function () { return null; });
  };
  // <a download href="blob:..."> : نمسكه قبل ما المتصفح يحاول ينزّله
  document.addEventListener("click", function (e) {
    var a = e.target && e.target.closest ? e.target.closest("a[href^='blob:']") : null;
    if (!a) return;
    e.preventDefault(); e.stopImmediatePropagation();
    window.__nqBlob(a.href, a.getAttribute("download") || "");
  }, true);
})();
''';

/// أندرويد: `window.Android` — الدوال اللي بترجع قيمة على طول (sync) بتقرا من نسخة محفوظة
/// التطبيق بيحدّثها (`__nqState`)، لأن الجسر في Flutter async بس.
String androidShim(Map<String, dynamic> state) => '''
${_common()}
(function () {
  if (window.Android) return;
  var S = window.__nqState = Object.assign(window.__nqState || {}, ${jsonEncode(state)});
  var A = {};
  ${jsonEncode(kAndroidCalls)}.forEach(function (m) {
    A[m] = function () { window.__nqCall("android", m, Array.prototype.slice.call(arguments)); };
  });
  A.keepAliveStatus = function () { return S.keepAliveStatus || '{"battery":true,"autostart":null,"xiaomi":false}'; };
  A.audioRoutes = function () { return S.audioRoutes || '{"current":"earpiece","bt":null,"wired":false}'; };
  A.inSimCall = function () { return !!S.inSimCall; };
  A.ringtoneName = function () { return S.ringtoneName || ""; };
  A.simUploadStatus = function () { return S.simUploadStatus || "{}"; };
  A.appVersion = function () { return S.appVersion || ""; };
  // الحافظة: الصفحة بتستناها على طول (مش Promise) — Kotlin بيحدّث النسخة دي كل ما حاجة جديدة تتنسخ
  A.clipboardText = function () { return S.clipboardText || ""; };
  // الحفظ بيحصل في الخلفية؛ الفشل بيطلع للموظف رسالة من التطبيق نفسه
  A.saveAndOpen = function (n, m, b) { window.__nqCall("android", "saveAndOpen", [n, m, b]); return true; };
  A.saveAndShare = function (n, m, b) { window.__nqCall("android", "saveAndShare", [n, m, b]); return true; };
  A.saveFile = function (n, c) { window.__nqCall("android", "saveFile", [n, c]); return "Download/" + n; };
  window.Android = A;
})();
''';

/// آيفون: `window.NQiOS` بنفس شكل التطبيق القديم (version / callkit / env / post).
String iosShim({required String version, required String env}) => '''
${_common()}
(function () {
  if (window.NQiOS) return;
  window.NQiOS = {
    version: ${jsonEncode('iOS $version')}, callkit: true, env: ${jsonEncode(env)},
    post: function (t, d) { window.__nqCall("ios", t, d === undefined ? null : d); }
  };
})();
''';

/// لما التطبيق يحدّث القيم المحفوظة (مخرج الصوت، مكالمة شريحة، النغمة…)
String androidStateUpdate(Map<String, dynamic> state) =>
    'window.__nqState && Object.assign(window.__nqState, ${jsonEncode(state)});';

/// صفحة «مفيش نت / السيرفر مش بيرد» (نفس اللي كانت في تطبيق الآيفون)
String offlineHtml() => '''
<html dir="rtl"><meta name="viewport" content="width=device-width,initial-scale=1">
<body style="font-family:-apple-system,Roboto,sans-serif;text-align:center;padding:60px 24px;color:#334155;background:#f4f7f9">
<div style="font-size:52px">📡</div><h2>مش قادر يوصل للسيرفر</h2>
<p style="opacity:.7">اتأكد إن النت شغال وجرّب تاني.</p>
<a href="$kServerUrl" style="display:inline-block;margin-top:16px;padding:12px 28px;border-radius:12px;background:#14b8a6;color:#fff;text-decoration:none;font-weight:600">حاول تاني</a>
</body></html>
''';

import 'dart:async';
import 'dart:collection';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_inappwebview/flutter_inappwebview.dart';
import 'package:http/http.dart' as http;
import 'package:path_provider/path_provider.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:share_plus/share_plus.dart';
import 'package:url_launcher/url_launcher.dart';

import 'bridge_js.dart';
import 'config.dart';

/// القناة بين Dart والكود الـ native (Kotlin في أندرويد، Swift في الآيفون)
const MethodChannel nativeChannel = MethodChannel('nq/native');

/// صاحب صفحة التليفون: الـ WebView، والجسر بين الصفحة والكود الـ native.
class PhoneHost {
  PhoneHost._();
  static final PhoneHost instance = PhoneHost._();

  InAppWebViewController? web;

  /// الآيفون: الصفحة بتشتغل من غير شاشة (VoIP push بيصحّي التطبيق في الخلفية من غير UI)،
  /// ولما الشاشة تتفتح نفس الـ WebView بيتعرض.
  HeadlessInAppWebView? headless;
  PullToRefreshController? pullToRefresh;

  /// الـ WebView مايتقفلش لو الشاشة اتبنت من جديد (الآيفون: الشاشة ممكن تتقفل وترجع والصفحة شغالة)
  final InAppWebViewKeepAlive keepAlive = InAppWebViewKeepAlive();

  /// صفحة السيرفر خلصت تحميل؟ قبلها أي أوامر للصفحة بتستنى في الطابور
  bool _loaded = false;
  final List<String> _pending = [];

  /// الآيفون: في مكالمة؟ (مانعملش ريفريش وسط مكالمة)
  bool inCall = false;

  /// نسخة القيم اللي `window.Android` بيرجّعها على طول
  final Map<String, dynamic> _androidState = {};

  late final UserScript _shim;

  /// القيمة اللي `onRequestFocus` / الشير محتاجها على الآيباد
  Rect shareOrigin = const Rect.fromLTWH(0, 0, 1, 1);

  Future<void> init() async {
    nativeChannel.setMethodCallHandler(_fromNative);
    final info = Map<String, dynamic>.from(await nativeChannel.invokeMethod<Map>('info') ?? const {});
    if (Platform.isAndroid) {
      _androidState.addAll(Map<String, dynamic>.from(info['state'] as Map? ?? const {}));
      _shim = UserScript(source: androidShim(_androidState), injectionTime: UserScriptInjectionTime.AT_DOCUMENT_START);
    } else {
      _shim = UserScript(
        source: iosShim(version: '${info['version'] ?? ''}', env: '${info['env'] ?? 'prod'}'),
        injectionTime: UserScriptInjectionTime.AT_DOCUMENT_START,
      );
      pullToRefresh = PullToRefreshController(
        settings: PullToRefreshSettings(color: const Color(0xFF14B8A6)),
        onRefresh: () async {
          if (inCall) { await pullToRefresh?.endRefreshing(); return; }
          await web?.reload();
          Future.delayed(const Duration(seconds: 1), () => pullToRefresh?.endRefreshing());
        },
      );
      headless = HeadlessInAppWebView(
        initialUrlRequest: _request(),
        initialUserScripts: UnmodifiableListView([_shim]),
        initialSettings: settings(),
        pullToRefreshController: pullToRefresh,
        onWebViewCreated: onWebViewCreated,
        onLoadStart: onLoadStart,
        onLoadStop: onLoadStop,
        shouldOverrideUrlLoading: shouldOverrideUrlLoading,
        onCreateWindow: onCreateWindow,
        onPermissionRequest: onPermissionRequest,
        onReceivedError: onReceivedError,
        onDownloadStartRequest: onDownloadStartRequest,
      );
      await headless!.run();
    }
  }

  URLRequest _request() => URLRequest(
        url: WebUri(kServerUrl),
        cachePolicy: URLRequestCachePolicy.RELOAD_REVALIDATING_CACHE_DATA,
        timeoutInterval: 20,
      );
  URLRequest get initialRequest => _request();
  UnmodifiableListView<UserScript> get userScripts => UnmodifiableListView([_shim]);

  InAppWebViewSettings settings() => InAppWebViewSettings(
        javaScriptEnabled: true,
        domStorageEnabled: true,
        mediaPlaybackRequiresUserGesture: false,
        allowsInlineMediaPlayback: true,
        useShouldOverrideUrlLoading: true,
        useOnDownloadStart: true,
        supportMultipleWindows: true,
        javaScriptCanOpenWindowsAutomatically: true,
        allowsBackForwardNavigationGestures: false,
        // أندرويد: الصفحة تفضل شغالة بأولوية عالية حتى والشاشة مقفولة (عشان المكالمات الواردة)
        rendererPriorityPolicy: RendererPriorityPolicy(
          rendererRequestedPriority: RendererPriority.RENDERER_PRIORITY_IMPORTANT,
          waivedWhenNotVisible: false,
        ),
        contentInsetAdjustmentBehavior: ScrollViewContentInsetAdjustmentBehavior.NEVER,
        isInspectable: kDebugMode,
        transparentBackground: true,
      );

  // ---------------------------------------------------------------- الصفحة ← → Dart

  void onWebViewCreated(InAppWebViewController c) {
    web = c;
    c.addJavaScriptHandler(handlerName: 'android', callback: (a) => _guard(c, () => _android(a)));
    c.addJavaScriptHandler(handlerName: 'ios', callback: (a) => _guard(c, () => _ios(a)));
    c.addJavaScriptHandler(handlerName: 'blob', callback: (a) => _guard(c, () async {
          final b64 = a.length > 2 ? '${a[2]}' : '';
          if (b64.isEmpty) return false;
          await saveBytes('${a[0]}'.isEmpty ? 'file' : '${a[0]}', '${a[1]}', base64Decode(b64));
          return true;
        }));
  }

  /// الجسر شغال لصفحة السيرفر بتاعنا بس
  Future<dynamic> _guard(InAppWebViewController c, Future<dynamic> Function() f) async {
    final u = await c.getUrl();
    if (!isOurHost(u)) return null;
    return f();
  }

  Future<dynamic> _android(List<dynamic> a) async {
    final m = a.isNotEmpty ? '${a[0]}' : '';
    final args = a.length > 1 && a[1] is List ? a[1] as List : const [];
    return nativeChannel.invokeMethod('android', {'m': m, 'a': args});
  }

  Future<dynamic> _ios(List<dynamic> a) async {
    final t = a.isNotEmpty ? '${a[0]}' : '';
    final d = a.length > 1 ? a[1] : null;
    if (t == 'call') inCall = d == true;
    return nativeChannel.invokeMethod('ios', {'t': t, 'd': d});
  }

  /// الـ native عاوز يكلّم الصفحة
  Future<dynamic> _fromNative(MethodCall call) async {
    switch (call.method) {
      case 'js':
        runJs('${call.arguments}');
        return null;
      case 'state':
        final s = Map<String, dynamic>.from(call.arguments as Map);
        _androidState.addAll(s);
        if (_loaded) web?.evaluateJavascript(source: androidStateUpdate(s));
        return null;
    }
    return null;
  }

  void runJs(String code) {
    if (_loaded && web != null) {
      web!.evaluateJavascript(source: code);
    } else {
      _pending.add(code);
    }
  }

  // ---------------------------------------------------------------- التحميل

  void onLoadStart(InAppWebViewController c, WebUri? url) {
    _loaded = false;
    nativeChannel.invokeMethod('loadStart');
  }

  void onLoadStop(InAppWebViewController c, WebUri? url) {
    if (!isOurHost(url)) return;
    _loaded = true;
    // القيم ممكن تكون اتغيرت وإحنا بنحمّل
    if (Platform.isAndroid) c.evaluateJavascript(source: androidStateUpdate(_androidState));
    final q = List<String>.from(_pending);
    _pending.clear();
    for (final code in q) {
      c.evaluateJavascript(source: code);
    }
    nativeChannel.invokeMethod('pageLoaded');
    pullToRefresh?.endRefreshing();
  }

  void onReceivedError(InAppWebViewController c, WebResourceRequest req, WebResourceError err) {
    if (req.isForMainFrame != true) return;
    if (err.type == WebResourceErrorType.CANCELLED) return;
    pullToRefresh?.endRefreshing();
    c.loadData(data: offlineHtml(), baseUrl: WebUri('about:blank'));
  }

  // ---------------------------------------------------------------- الروابط

  /// أندرويد: لينك يتفتح بره بس لو نوعه آمن (مش intent: ولا file: ولا content:)
  static const _safeSchemes = {'http', 'https', 'tel', 'mailto', 'sms', 'smsto', 'whatsapp', 'geo'};

  Future<bool> openExternal(Uri u) async {
    if (Platform.isAndroid && !_safeSchemes.contains(u.scheme.toLowerCase())) return false;
    try {
      return await launchUrl(u, mode: LaunchMode.externalApplication);
    } catch (_) {
      return false;
    }
  }

  Future<NavigationActionPolicy> shouldOverrideUrlLoading(InAppWebViewController c, NavigationAction a) async {
    final u = a.request.url;
    if (u == null) return NavigationActionPolicy.CANCEL;
    final scheme = u.scheme.toLowerCase();
    if (scheme == 'blob') {
      if (a.isForMainFrame) { _blob(c, u.toString()); return NavigationActionPolicy.CANCEL; }
      return NavigationActionPolicy.ALLOW;
    }
    if (scheme == 'data' || scheme == 'about') return NavigationActionPolicy.ALLOW;
    if (scheme != 'http' && scheme != 'https') {
      openExternal(u);
      return NavigationActionPolicy.CANCEL;
    }
    if (!isOurHost(u) && a.isForMainFrame) {
      openExternal(u);
      return NavigationActionPolicy.CANCEL;
    }
    return NavigationActionPolicy.ALLOW;
  }

  /// target=_blank / window.open
  Future<bool> onCreateWindow(InAppWebViewController c, CreateWindowAction a) async {
    final u = a.request.url;
    if (u == null) return false;
    if (u.scheme == 'blob') {
      _blob(c, u.toString());
    } else if (isOurHost(u)) {
      c.loadUrl(urlRequest: URLRequest(url: u));
    } else {
      openExternal(u);
    }
    return false;
  }

  void _blob(InAppWebViewController c, String url, [String name = '']) =>
      c.evaluateJavascript(source: 'window.__nqBlob && __nqBlob(${jsonEncode(url)}, ${jsonEncode(name)})');

  // ---------------------------------------------------------------- المايك والكاميرا

  Future<PermissionResponse> onPermissionRequest(InAppWebViewController c, PermissionRequest r) async {
    if (!isOurHost(r.origin)) return PermissionResponse(resources: r.resources, action: PermissionResponseAction.PROMPT);
    final granted = <PermissionResourceType>[];
    for (final res in r.resources) {
      Permission? p;
      if (res == PermissionResourceType.MICROPHONE || res == PermissionResourceType.CAMERA_AND_MICROPHONE) p = Permission.microphone;
      if (res == PermissionResourceType.CAMERA) p = Permission.camera;
      if (p == null) continue;
      var st = await p.status;
      if (!st.isGranted) st = await p.request();
      if (res == PermissionResourceType.CAMERA_AND_MICROPHONE && st.isGranted) {
        st = await Permission.camera.request();
      }
      if (st.isGranted) granted.add(res);
      if (st.isPermanentlyDenied && p == Permission.microphone) nativeChannel.invokeMethod('micSettingsHint');
    }
    return PermissionResponse(
      resources: granted,
      action: granted.isEmpty ? PermissionResponseAction.DENY : PermissionResponseAction.GRANT,
    );
  }

  // ---------------------------------------------------------------- التنزيلات

  void onDownloadStartRequest(InAppWebViewController c, DownloadStartRequest r) async {
    final u = r.url;
    final name = r.suggestedFilename ?? (u.pathSegments.isNotEmpty ? u.pathSegments.last : 'file');
    if (u.scheme == 'blob') { _blob(c, u.toString(), name); return; }
    if (u.scheme != 'http' && u.scheme != 'https') return;
    try {
      final res = await http.get(u);
      if (res.statusCode != 200) return;
      await saveBytes(name, r.mimeType ?? res.headers['content-type'] ?? 'application/octet-stream', res.bodyBytes);
    } catch (_) {}
  }

  /// ملف جاي من الصفحة: أندرويد → التنزيلات ويتفتح، آيفون → شاشة المشاركة/الحفظ
  Future<void> saveBytes(String name, String mime, Uint8List bytes) async {
    if (Platform.isAndroid) {
      await nativeChannel.invokeMethod('android', {'m': 'saveAndOpen', 'a': [name, mime, base64Encode(bytes)]});
      return;
    }
    final dir = await getTemporaryDirectory();
    final f = File('${dir.path}/${name.replaceAll('/', '_')}');
    await f.writeAsBytes(bytes, flush: true);
    await SharePlus.instance.share(ShareParams(files: [XFile(f.path, mimeType: mime)], sharePositionOrigin: shareOrigin));
  }

  // ---------------------------------------------------------------- دورة حياة التطبيق

  void onPaused() {
    // أندرويد: الصفحة ماتقفش لما الشاشة تتقفل (عشان المكالمات الواردة)
    if (Platform.isAndroid) web?.resumeTimers();
  }

  void onResumed() {
    // الآيفون: رجع من الخلفية → نوصل بالسنترال تاني لو الاتصال وقع
    if (Platform.isIOS) {
      runJs('try{ if (window.NQPhone && NQPhone.ua && !NQPhone.ua.isConnected()) NQPhone.ua.start(); }catch(e){}');
    }
  }

  Future<dynamic> eval(String code) async => web?.evaluateJavascript(source: code);
}

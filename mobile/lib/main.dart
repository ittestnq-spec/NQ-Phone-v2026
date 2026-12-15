import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_inappwebview/flutter_inappwebview.dart';

import 'phone_host.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  // الآيفون: الصفحة بتبدأ تحمّل هنا على طول، حتى لو التطبيق صاحي في الخلفية من VoIP push ومفيش شاشة
  await PhoneHost.instance.init();
  runApp(const NQApp());
}

class NQApp extends StatelessWidget {
  const NQApp({super.key});

  @override
  Widget build(BuildContext context) => MaterialApp(
        title: 'NQ Phone',
        debugShowCheckedModeBanner: false,
        theme: ThemeData(colorSchemeSeed: const Color(0xFF14B8A6), useMaterial3: true),
        builder: (context, child) => Directionality(textDirection: TextDirection.rtl, child: child!),
        home: const PhoneScreen(),
      );
}

class PhoneScreen extends StatefulWidget {
  const PhoneScreen({super.key});

  @override
  State<PhoneScreen> createState() => _PhoneScreenState();
}

class _PhoneScreenState extends State<PhoneScreen> with WidgetsBindingObserver {
  final host = PhoneHost.instance;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    if (s == AppLifecycleState.inactive || s == AppLifecycleState.hidden || s == AppLifecycleState.paused) host.onPaused();
    if (s == AppLifecycleState.resumed) host.onResumed();
  }

  Widget _webView() => InAppWebView(
        // الآيفون: نفس الـ WebView اللي كان شغال من غير شاشة (والـ callbacks بتيجي من هنا بعد النقل)
        headlessWebView: host.headless,
        keepAlive: host.keepAlive,
        initialUrlRequest: host.initialRequest,
        initialUserScripts: host.userScripts,
        initialSettings: host.settings(),
        pullToRefreshController: host.pullToRefresh,
        onWebViewCreated: host.onWebViewCreated,
        onLoadStart: host.onLoadStart,
        onLoadStop: host.onLoadStop,
        shouldOverrideUrlLoading: host.shouldOverrideUrlLoading,
        onCreateWindow: host.onCreateWindow,
        onPermissionRequest: host.onPermissionRequest,
        onReceivedError: host.onReceivedError,
        onDownloadStartRequest: host.onDownloadStartRequest,
      );

  // ---------- زرار الرجوع (أندرويد) ----------
  Future<void> _back() async {
    // الأول نسيب الصفحة تقفل اللوحة المفتوحة أو ترجع لشاشة الاتصال
    final handled = await host.eval('(window.nqBack && nqBack()) ? 1 : 0');
    if ('$handled' == '1') return;
    final inCall = await host.eval('(window.NQPhone && NQPhone.session) ? 1 : 0');
    if (!mounted) return;
    final msg = '$inCall' == '1'
        ? 'في مكالمة شغّالة. لو خرجت المكالمة هتقفل ومش هتستقبل مكالمات.'
        : 'لو خرجت مش هتستقبل مكالمات لحد ما تفتح التطبيق تاني.';
    final pick = await showDialog<String>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('تخرج من NQ Phone؟'),
        content: Text(msg),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c), child: const Text('إلغاء')),
          TextButton(onPressed: () => Navigator.pop(c, 'min'), child: const Text('تصغير (يفضل يستقبل)')),
          TextButton(onPressed: () => Navigator.pop(c, 'exit'), child: const Text('خروج')),
        ],
      ),
    );
    if (pick == 'min') await nativeChannel.invokeMethod('minimize');
    if (pick == 'exit') {
      await host.eval('try{NQPhone.hangup();NQPhone.ua&&NQPhone.ua.stop()}catch(e){}');
      await Future.delayed(const Duration(milliseconds: 400));
      await nativeChannel.invokeMethod('exit');
    }
  }

  @override
  Widget build(BuildContext context) {
    final size = MediaQuery.sizeOf(context);
    host.shareOrigin = Rect.fromLTWH(size.width / 2, size.height / 2, 1, 1);
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: SystemUiOverlayStyle.dark,
      child: PopScope(
        canPop: false,
        onPopInvokedWithResult: (didPop, _) {
          if (!didPop && Platform.isAndroid) _back();
        },
        child: Scaffold(
          backgroundColor: const Color(0xFFF4F7F9),
          body: SafeArea(bottom: false, child: _webView()),
        ),
      ),
    );
  }
}

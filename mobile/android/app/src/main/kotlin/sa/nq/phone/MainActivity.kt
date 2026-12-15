package sa.nq.phone

import android.Manifest
import android.annotation.SuppressLint
import android.app.NotificationManager
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.webkit.WebView
import android.webkit.WebViewClient
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import org.json.JSONObject

/**
 * نسخة فلاتر من MainActivity القديمة (app/src/main/java/sa/nq/phone/MainActivity.kt).
 *
 * صفحة التليفون بقت في WebView بتاع فلاتر (lib/phone_host.dart) ومحمّلة من السيرفر،
 * و`window.Android` اللي الصفحة بتكلّمه بيوصل هنا عن طريق القناة "nq/native" (method = "android").
 * كل اللي كان في Bridge القديم موجود هنا بنفس الأسماء والسلوك.
 * الدوال اللي بترجع قيمة على طول (audioRoutes، inSimCall…) بتتبعت لفلاتر مقدماً كـ "state".
 */
class MainActivity : FlutterActivity() {

    companion object {
        const val EXTRA_ACTION = "nq_action"
        // أرقام الطلبات: بعيد عن أرقام المكتبات (flutter_inappwebview بيستخدم 1 و 3)
        private const val RC_PERMS = 7101
        private const val RC_SIM_CALL = 7102
        private const val RC_CONTACT = 7103
        private const val RC_DICTATE = 7104
        private const val RC_DICT_MIC = 7106
        private const val RC_SIM_UPLOAD = 7107
        private const val RC_SCAN = 7110
        private const val RC_LOCAL_PICK = 7111
        private const val RC_RINGTONE = 7112
        private const val RC_DIAL_MIC = 7113
    }

    private var channel: MethodChannel? = null
    private val main = Handler(Looper.getMainLooper())
    private var pendingSimNumber: String? = null
    // اتصال جاي من تطبيق تاني (tel: / nqphone://call?number= / extra "number")
    private var pageReady = false
    private var pendingDial: String? = null
    private var lastDial = ""
    private var lastDialAt = 0L

    // ================================================================ القناة مع فلاتر

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "nq/native").apply {
            setMethodCallHandler { call, result -> onCall(call, result) }
        }
    }

    private fun onCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "info" -> result.success(mapOf("state" to stateMap()))
            "android" -> {
                val m = call.argument<String>("m") ?: ""
                val a = call.argument<List<Any?>>("a") ?: emptyList()
                bridge(m, a, result)
            }
            "pageLoaded" -> {
                pageReady = true
                // الصفحة لسه بتجهّز نفسها (الدخول والسنترال) — نسيبها لحظة وبعدين نديها الرقم
                main.postDelayed({ flushDial() }, 400)
                result.success(null)
            }
            "loadStart" -> { pageReady = false; result.success(null) }
            "micSettingsHint" -> { micSettingsHint(); result.success(null) }
            "minimize" -> { moveTaskToBack(true); result.success(null) }
            "exit" -> {
                result.success(null)
                stopService(Intent(this, PhoneService::class.java))
                finishAndRemoveTask()
            }
            else -> result.notImplemented()
        }
    }

    /** كود JavaScript للصفحة (فلاتر بيستنى لحد ما الصفحة تحمّل لو لسه) */
    private fun js(code: String) = runOnUiThread { channel?.invokeMethod("js", code) }

    /** القيم اللي window.Android بيرجّعها على طول */
    private fun pushState(vararg kv: Pair<String, Any?>) = runOnUiThread { channel?.invokeMethod("state", mapOf(*kv)) }

    private fun keepAliveJson() =
        "{\"battery\":${KeepAlive.batteryOk(this)},\"autostart\":${KeepAlive.autostartOk(this)},\"xiaomi\":${KeepAlive.isXiaomi}}"

    private fun appVersion(): String = try { packageManager.getPackageInfo(packageName, 0).versionName ?: "" } catch (e: Exception) { "" }

    /** الموظف في مكالمة شريحة (GSM) دلوقتي؟ — من غير صلاحيات إضافية */
    private fun inSimCall(): Boolean = try {
        (getSystemService(AUDIO_SERVICE) as android.media.AudioManager).mode == android.media.AudioManager.MODE_IN_CALL
    } catch (e: Exception) { false }

    private fun stateMap(): Map<String, Any?> = mapOf(
        "keepAliveStatus" to keepAliveJson(),
        "audioRoutes" to audio.json(),
        "inSimCall" to inSimCall(),
        "ringtoneName" to ringName(),
        "simUploadStatus" to SimRecSync.statusJson(this),
        "appVersion" to appVersion(),
        "clipboardText" to clipText,
    )

    // ---------- الحافظة ----------
    // الصفحة بتنادي Android.clipboardText() ومستنية النص على طول، والجسر في فلاتر async.
    // فبنحتفظ بآخر نص اتنسخ ونبعته مقدماً. بنقرا النص بس لما حاجة جديدة تتنسخ
    // (التاريخ من الـ description مابيطلّعش رسالة «اتلصق من الحافظة» في أندرويد 12+).
    private var clipText = ""
    private var clipTs = -1L
    private val clipboard by lazy { getSystemService(CLIPBOARD_SERVICE) as android.content.ClipboardManager }
    private val clipListener = android.content.ClipboardManager.OnPrimaryClipChangedListener { refreshClip() }

    private fun refreshClip() {
        try {
            val d = clipboard.primaryClipDescription
            if (d == null) { if (clipText.isNotEmpty()) { clipText = ""; pushState("clipboardText" to "") }; return }
            val ts = d.timestamp
            if (ts == clipTs) return
            clipTs = ts
            val t = clipboard.primaryClip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.coerceToText(this)?.toString() ?: ""
            if (t != clipText) { clipText = t; pushState("clipboardText" to t) }
        } catch (_: Exception) {}
    }

    // أندرويد 10+ بيسمح بقراية الحافظة بس والتطبيق قدام (focus)
    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) refreshClip()
    }

    // مكالمة الشريحة: بنراقبها عشان الصفحة تقدر تسأل عليها على طول وقت المكالمة الواردة
    private var lastSimCall = false
    private val simCallWatch = object : Runnable {
        override fun run() {
            val now = inSimCall()
            if (now != lastSimCall) { lastSimCall = now; pushState("inSimCall" to now) }
            main.postDelayed(this, 1500)
        }
    }

    // ================================================================ window.Android

    private fun bridge(m: String, a: List<Any?>, result: MethodChannel.Result) {
        fun s(i: Int) = a.getOrNull(i)?.toString() ?: ""
        fun b(i: Int) = a.getOrNull(i) as? Boolean ?: false
        fun n(i: Int) = (a.getOrNull(i) as? Number)?.toInt() ?: 0
        when (m) {
            "openUrl" -> openSafe(s(0))
            "copyText" -> (getSystemService(CLIPBOARD_SERVICE) as android.content.ClipboardManager)
                .setPrimaryClip(android.content.ClipData.newPlainText("NQ", s(0)))
            "keepAlive" -> KeepAlive.show(this)
            "onIncoming" -> {
                if (PhoneService.instance != null) PhoneService.incoming(s(0))
                else PhoneService.send(this, PhoneService.ACTION_INCOMING, s(0))
            }
            "onCallStateChanged" -> {
                PhoneService.stopRing()
                audio.callActive(b(0))   // بلوتوث العربية/السماعات بيتوصل لوحده
                pushState("audioRoutes" to audio.json())
            }
            "setAudioRoute" -> { audio.pick(s(0)); pushState("audioRoutes" to audio.json()) }
            "ringButtons" -> audio.mediaButtons(b(0))
            "dictate" -> startDictation(s(0))
            "dictateStop" -> stopDictation()
            "pickRingtone" -> pickRingtone()
            "testRingtone" -> PhoneService.send(this, if (b(0)) PhoneService.ACTION_TEST_RING else PhoneService.ACTION_STOP_TEST_RING, "")
            "pickContact" -> {
                @Suppress("DEPRECATION")
                startActivityForResult(Intent(Intent.ACTION_PICK, android.provider.ContactsContract.CommonDataKinds.Phone.CONTENT_URI), RC_CONTACT)
            }
            "callWithSim" -> {
                if (checkSelfPermission(Manifest.permission.CALL_PHONE) == PackageManager.PERMISSION_GRANTED) placeSimCall(s(0))
                else { pendingSimNumber = s(0); requestPermissions(arrayOf(Manifest.permission.CALL_PHONE), RC_SIM_CALL) }
            }
            "saveFile" -> { bg(result) { saveCsv(s(0), s(1)) }; return }
            "saveAndOpen" -> { bg(result) { saveB64(s(0), s(1), s(2), share = false) }; return }
            "saveAndShare" -> { bg(result) { saveB64(s(0), s(1), s(2), share = true) }; return }
            "savePdf" -> makePdf(s(0), s(1))
            "setSimUpload" -> {
                val enabled = b(3)
                SimRecSync.configure(this, s(0), s(1), s(2), enabled)
                if (enabled && !SimRecSync.hasPermissions(this)) requestPermissions(SimRecSync.neededPermissions(), RC_SIM_UPLOAD)
                else if (enabled) SimRecSync.runAsync(this) { simStatusToJs() }
                simStatusToJs()
            }
            "simSyncNow" -> SimRecSync.runAsync(this) { simStatusToJs() }
            // ---------- نفس الواي فاي (متوافق مع LocalSend) ----------
            "localStart" -> { local.alias = s(0).ifBlank { "NQ Phone" }; local.receiving = b(1); local.start(); local.pushDevices() }
            "localStop" -> local.stop()
            "localRefresh" -> { local.announce(); local.pushDevices() }
            "localSetReceive" -> local.receiving = b(0)
            "localPickAndSend" -> {
                localTarget = s(0)
                val i = Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
                    .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
                @Suppress("DEPRECATION")
                startActivityForResult(Intent.createChooser(i, "اختار الملفات"), RC_LOCAL_PICK)
            }
            "localSendLastScan" -> lastScan?.let { local.sendFiles(s(0), listOf(it)) }
            "openUri" -> openFile(Uri.parse(s(0)), s(1))
            "shareUriStr" -> shareUri(Uri.parse(s(0)), s(1))
            "setCreds" -> FilesNet.saveCreds(this, s(0), s(1), s(2))
            "scanDocument" -> startScan()
            "openLastScan" -> lastScan?.let { openFile(it, "application/pdf") }
            "shareLastScan" -> lastScan?.let { shareUri(it, "application/pdf") }
            "sendLastScan" -> {
                val u = lastScan
                if (u != null) {
                    val host = s(0); val ext = s(1); val pass = s(2); val to = s(3)
                    Thread {
                        val r = FilesNet.upload(this, host, ext, pass, to, u, lastScanName, "application/pdf")
                        js("window.onScanSent && onScanSent(" + JSONObject.quote(r) + ")")
                    }.start()
                }
            }
            // يفتح رابط بره التطبيق (واتساب wa.me، خرايط…)
            "openLink" -> if (!openSafe(s(0))) toast("مقدرتش أفتح اللينك ده")
            "notify" -> notifyInbox(n(0), s(1), s(2))
            "shareText" -> startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain")
                .putExtra(Intent.EXTRA_TEXT, s(0)), "مشاركة"))
            /** السبيكر: على أندرويد 12+ لازم setCommunicationDevice */
            "setSpeaker" -> {
                audio.pick(if (b(0)) "speaker" else if (audio.btName() != null) "bluetooth" else if (audio.wired()) "wired" else "earpiece")
                pushState("audioRoutes" to audio.json())
            }
            else -> { result.notImplemented(); return }
        }
        result.success(null)
    }

    /** شغل تقيل (حفظ ملفات كبيرة) بره الـ UI thread، والرد يرجع على الـ UI thread */
    private fun bg(result: MethodChannel.Result, work: () -> Any?) = Thread {
        val r = try { work() } catch (e: Exception) { null }
        runOnUiThread { result.success(r) }
    }.start()

    private fun toast(t: String) = runOnUiThread { android.widget.Toast.makeText(this, t, android.widget.Toast.LENGTH_SHORT).show() }

    /** يحفظ التقرير (CSV) في فولدر التنزيلات */
    private fun saveCsv(name: String, content: String): String = try {
        writeDownload(name, "text/csv", content.toByteArray(Charsets.UTF_8)); "Download/$name"
    } catch (e: Exception) { toast("✖ مش قادر أحفظ الملف"); "" }

    /** يحفظ ملف جاله في التنزيلات وبعدين يفتحه أو يشاركه */
    private fun saveB64(name: String, mime: String, b64: String, share: Boolean): Boolean = try {
        val uri = writeDownload(name, mime, android.util.Base64.decode(b64, android.util.Base64.DEFAULT))
        runOnUiThread { if (share) shareUri(uri, mime) else openFile(uri, mime) }
        true
    } catch (e: Exception) { toast("✖ مش قادر أحفظ الملف"); false }

    // تنبيه على الموبايل (عميل فاتك، متابعة، عميل جديد، الخط واقف)
    private fun notifyInbox(id: Int, title: String, text: String) {
        try {
            val nm = getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(android.app.NotificationChannel("inbox", "المطلوب مني", NotificationManager.IMPORTANCE_HIGH))
            val open = android.app.PendingIntent.getActivity(this, 9, Intent(this, MainActivity::class.java)
                .putExtra(EXTRA_ACTION, "inbox").addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
                android.app.PendingIntent.FLAG_IMMUTABLE or android.app.PendingIntent.FLAG_UPDATE_CURRENT)
            nm.notify(1000 + (id and 0xffff), android.app.Notification.Builder(this, "inbox")
                .setSmallIcon(android.R.drawable.stat_notify_missed_call).setContentTitle(title).setContentText(text)
                .setStyle(android.app.Notification.BigTextStyle().bigText(text))
                .setContentIntent(open).setAutoCancel(true).build())
        } catch (_: Exception) {}
    }

    // ================================================================ نغمة الرنين

    private fun ringName(): String {
        val cur = getSharedPreferences("nq_ring", 0).getString("uri", null) ?: return "نغمة الموبايل الافتراضية"
        if (cur == "silent") return "صامت (اهتزاز بس)"
        return try { android.media.RingtoneManager.getRingtone(this, Uri.parse(cur))?.getTitle(this) ?: "نغمة مختارة" } catch (e: Exception) { "نغمة مختارة" }
    }

    private fun pickRingtone() {
        val cur = getSharedPreferences("nq_ring", 0).getString("uri", null)
        val i = Intent(android.media.RingtoneManager.ACTION_RINGTONE_PICKER)
            .putExtra(android.media.RingtoneManager.EXTRA_RINGTONE_TYPE, android.media.RingtoneManager.TYPE_RINGTONE)
            .putExtra(android.media.RingtoneManager.EXTRA_RINGTONE_TITLE, "نغمة مكالمات NQ")
            .putExtra(android.media.RingtoneManager.EXTRA_RINGTONE_SHOW_DEFAULT, true)
            .putExtra(android.media.RingtoneManager.EXTRA_RINGTONE_SHOW_SILENT, true)
            .putExtra(android.media.RingtoneManager.EXTRA_RINGTONE_EXISTING_URI,
                when (cur) { null -> Settings.System.DEFAULT_RINGTONE_URI; "silent" -> null; else -> Uri.parse(cur) })
        try { @Suppress("DEPRECATION") startActivityForResult(i, RC_RINGTONE) } catch (e: Exception) {
            android.widget.Toast.makeText(this, "الموبايل مفيهوش شاشة اختيار النغمات", android.widget.Toast.LENGTH_LONG).show() }
    }

    // ================================================================ نتايج الشاشات والأذونات

    @Deprecated("startActivityForResult is enough here")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)   // المكتبات (اختيار الملفات في الصفحة وغيره)
        when (requestCode) {
            RC_SCAN -> onScanResult(resultCode, data)
            RC_RINGTONE -> if (resultCode == RESULT_OK && data != null) {
                @Suppress("DEPRECATION")
                val u: Uri? = data.getParcelableExtra(android.media.RingtoneManager.EXTRA_RINGTONE_PICKED_URI)
                getSharedPreferences("nq_ring", 0).edit().putString("uri", u?.toString() ?: "silent").apply()
                pushState("ringtoneName" to ringName())
                js("window.onRingtone && onRingtone(" + JSONObject.quote(ringName()) + ")")
            }
            RC_LOCAL_PICK -> {
                val uris = mutableListOf<Uri>()
                if (resultCode == RESULT_OK && data != null) {
                    data.clipData?.let { c -> for (k in 0 until c.itemCount) uris += c.getItemAt(k).uri }
                    if (uris.isEmpty()) data.data?.let { uris += it }
                }
                if (uris.isNotEmpty()) local.sendFiles(localTarget, uris)
            }
            RC_DICTATE -> {
                val text = if (resultCode == RESULT_OK)
                    data?.getStringArrayListExtra(android.speech.RecognizerIntent.EXTRA_RESULTS)?.firstOrNull() ?: "" else ""
                js("window.onDictation && onDictation(" + JSONObject.quote(text) + ")")
            }
            RC_CONTACT -> {
                if (resultCode != RESULT_OK) return
                val uri = data?.data ?: return
                var name = ""; var number = ""
                contentResolver.query(uri, arrayOf(
                    android.provider.ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
                    android.provider.ContactsContract.CommonDataKinds.Phone.NUMBER), null, null, null)?.use { c ->
                    if (c.moveToFirst()) { name = c.getString(0) ?: ""; number = c.getString(1) ?: "" }
                }
                js("window.onContactPicked && onContactPicked(" + JSONObject.quote(name) + "," + JSONObject.quote(number) + ")")
            }
        }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        val granted = grantResults.isNotEmpty() && grantResults[0] == PackageManager.PERMISSION_GRANTED
        when (requestCode) {
            RC_SIM_UPLOAD -> {
                if (SimRecSync.canReadLog(this)) SimRecSync.runAsync(this) { simStatusToJs() }
                if (!SimRecSync.hasPermissions(this)) android.app.AlertDialog.Builder(this)
                    .setTitle("محتاج إذن")
                    .setMessage("عشان يلاقي تسجيلات مكالمات الشريحة ويرفعها، اسمح للتطبيق بـ: سجل المكالمات، والملفات الصوتية. افتح الإعدادات ← الأذونات.")
                    .setPositiveButton("فتح الإعدادات") { _, _ ->
                        startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName")))
                    }.setNegativeButton("إلغاء", null).show()
                simStatusToJs()
            }
            RC_DIAL_MIC -> if (granted) flushDial() else { pendingDial = null; micSettingsHint() }   // المايك لمكالمة جاية من تطبيق تاني
            RC_DICT_MIC -> if (granted) startDictation(dictLang) else { js("window.onDictEnd && onDictEnd()"); micSettingsHint() }
            RC_SIM_CALL -> {
                val n = pendingSimNumber ?: return
                pendingSimNumber = null
                if (granted) placeSimCall(n)
                else startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + Uri.encode(n))))
            }
        }
    }

    private fun simStatusToJs() {
        val st = SimRecSync.statusJson(this)
        pushState("simUploadStatus" to st)
        js("window.onSimStatus && onSimStatus($st)")
    }

    override fun onResume() {
        super.onResume()
        SimRecSync.runAsync(this) { simStatusToJs() } // بعد ما يرجع من مكالمة شريحة
        try { getSystemService(NotificationManager::class.java).cancel(3) } catch (e: Exception) {}   // إشعار "التطبيق اتقفل"
        pushState("keepAliveStatus" to keepAliveJson(), "audioRoutes" to audio.json(), "ringtoneName" to ringName())
        js("window.NQKeep && NQKeep.render()")
    }

    // ================================================================ إملاء مستمر

    private var sr: android.speech.SpeechRecognizer? = null
    private var dictating = false
    private var dictLang = "ar-EG"

    private val audio: AudioRoute by lazy {
        AudioRoute(this) { code -> js(code); pushState("audioRoutes" to audio.json()) }
    }

    private fun startDictation(lang: String) {
        dictLang = lang
        if (!android.speech.SpeechRecognizer.isRecognitionAvailable(this)) { js("window.onDictation && onDictation(null)"); return }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), RC_DICT_MIC); return
        }
        dictating = true
        sr?.destroy()
        sr = android.speech.SpeechRecognizer.createSpeechRecognizer(this).apply {
            setRecognitionListener(object : android.speech.RecognitionListener {
                override fun onResults(b: Bundle?) {
                    val t = b?.getStringArrayList(android.speech.SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull() ?: ""
                    if (t.isNotBlank()) js("window.onDictChunk && onDictChunk(" + JSONObject.quote(t) + ")")
                    if (dictating) listen() else endDictation()
                }
                override fun onPartialResults(b: Bundle?) {
                    val t = b?.getStringArrayList(android.speech.SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull() ?: return
                    js("window.onDictPartial && onDictPartial(" + JSONObject.quote(t) + ")")
                }
                override fun onError(error: Int) {
                    if (!dictating) { endDictation(); return }
                    when (error) {
                        android.speech.SpeechRecognizer.ERROR_NO_MATCH,
                        android.speech.SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> listen()
                        android.speech.SpeechRecognizer.ERROR_RECOGNIZER_BUSY,
                        android.speech.SpeechRecognizer.ERROR_CLIENT -> main.postDelayed({ if (dictating) listen() }, 400)
                        else -> { dictating = false; endDictation() }
                    }
                }
                override fun onReadyForSpeech(p: Bundle?) {}
                override fun onBeginningOfSpeech() {}
                override fun onRmsChanged(v: Float) {}
                override fun onBufferReceived(b: ByteArray?) {}
                override fun onEndOfSpeech() {}
                override fun onEvent(t: Int, p: Bundle?) {}
            })
        }
        listen()
    }

    private fun listen() {
        val i = Intent(android.speech.RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE_MODEL, android.speech.RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(android.speech.RecognizerIntent.EXTRA_LANGUAGE, dictLang)
            .putExtra(android.speech.RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            .putExtra(android.speech.RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 5000L)
            .putExtra(android.speech.RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 5000L)
        try { sr?.startListening(i) } catch (e: Exception) { dictating = false; endDictation() }
    }

    private fun stopDictation() {
        if (!dictating) { endDictation(); return }
        dictating = false
        try { sr?.stopListening() } catch (_: Exception) {}
        main.postDelayed({ if (sr != null) endDictation() }, 2500) // لو الخدمة مرجّعتش نتيجة
    }

    private fun endDictation() {
        sr?.destroy(); sr = null
        js("window.onDictEnd && onDictEnd()")
    }

    private fun micSettingsHint() {
        if (shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO)) return
        android.app.AlertDialog.Builder(this)
            .setTitle("إذن المايك مقفول")
            .setMessage("مكالمات السنترال محتاجة المايك. افتح الإعدادات ← الأذونات ← الميكروفون واختار \"السماح دائمًا أثناء استخدام التطبيق\".")
            .setPositiveButton("فتح الإعدادات") { _, _ ->
                startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName")))
            }
            .setNegativeButton("إلغاء", null).show()
    }

    /** اتصال مباشر من شريحة الموبايل عن طريق نظام الاتصال نفسه (من غير ما يسأل أنهي تطبيق) */
    @SuppressLint("MissingPermission")
    private fun placeSimCall(number: String) {
        val uri = Uri.fromParts("tel", number, null)
        try {
            getSystemService(android.telecom.TelecomManager::class.java).placeCall(uri, Bundle())
        } catch (e: Exception) {
            val i = Intent(Intent.ACTION_CALL, uri)
            val dialer = getSystemService(android.telecom.TelecomManager::class.java)?.defaultDialerPackage
            if (dialer != null) i.setPackage(dialer)
            startActivity(i)
        }
    }

    // ================================================================ التشغيل

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true) }
        askPermissions()
        PhoneService.send(this, PhoneService.ACTION_START)
        KeepAlive.maybeShow(this)   // شاومي وغيره: Autostart + بدون قيود بطارية
        handleAction(intent)
        // فتح من «الأخيرة» بعد ما النظام قفل التطبيق: نفس الـ Intent القديم بيرجع — مانتصلش تاني
        if (savedInstanceState == null && (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) == 0) handleDial(intent)
        consumeDial()
        main.post(simCallWatch)
        clipboard.addPrimaryClipChangedListener(clipListener)
    }

    override fun onDestroy() {
        main.removeCallbacks(simCallWatch)
        try { clipboard.removePrimaryClipChangedListener(clipListener) } catch (_: Exception) {}
        super.onDestroy()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleAction(intent)
        handleDial(intent)
        setIntent(intent); consumeDial()
    }

    /** الرقم من الـ Intent: tel:… أو nqphone://call?number=… أو extra "number" — بعد التنضيف، أو null */
    private fun dialNumber(i: Intent?): String? {
        if (i == null) return null
        val d = i.data
        val raw = when {
            d?.scheme.equals("tel", true) -> d?.schemeSpecificPart
            d?.scheme.equals("nqphone", true) && d?.host.equals("call", true) -> d?.getQueryParameter("number")
            else -> null
        } ?: i.getStringExtra("number") ?: return null
        var n = raw.trim().replace(Regex("[\\s\\-(). ]"), "")
        // أرقام عربي/فارسي → إنجليزي
        n = n.map { c -> when (c) { in '٠'..'٩' -> '0' + (c - '٠'); in '۰'..'۹' -> '0' + (c - '۰'); else -> c } }.joinToString("")
        if (!Regex("^\\+?\\d{3,15}$").matches(n)) return null   // فاضي أو فيه حروف: نتجاهله
        return n
    }

    private fun handleDial(i: Intent?) {
        val n = dialNumber(i) ?: return
        val now = System.currentTimeMillis()
        if (n == lastDial && now - lastDialAt < 2000) return   // نفس الرقم اتبعت تاني بسرعة
        lastDial = n; lastDialAt = now
        pendingDial = n
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), RC_DIAL_MIC); return   // المكالمة محتاجة المايك — نتصل بعد الموافقة
        }
        flushDial()
    }

    private fun flushDial() {
        val n = pendingDial ?: return
        if (!pageReady) return   // أول ما الصفحة تخلص تحميل بتنادي flushDial تاني
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) return
        pendingDial = null
        js("window.NQExtDial && NQExtDial(" + JSONObject.quote(n) + ")")
    }

    /** نستهلك الـ Intent بعد القراءة: لف الشاشة أو الرجوع للتطبيق مايعيدش الاتصال */
    private fun consumeDial() {
        val i = intent ?: return
        if (i.data != null || i.hasExtra("number")) {
            i.data = null
            i.removeExtra("number")
            i.action = Intent.ACTION_MAIN
        }
    }

    private fun handleAction(i: Intent?) {
        when (i?.getStringExtra(EXTRA_ACTION)) {
            "answer" -> js("NQPhone.answer()")
            "reject" -> js("NQPhone.hangup()")
            "files" -> main.postDelayed({ js("NQFiles.open(); NQFiles.setPane('inbox')") }, 600)
            "inbox" -> main.postDelayed({ js("NQInbox.open()") }, 600)
        }
        i?.removeExtra(EXTRA_ACTION)
    }

    private fun askPermissions() {
        val need = mutableListOf(Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= 33) need += Manifest.permission.POST_NOTIFICATIONS
        if (Build.VERSION.SDK_INT >= 31) need += Manifest.permission.BLUETOOTH_CONNECT   // بلوتوث العربية والسماعات
        if (Build.VERSION.SDK_INT <= 28) need += Manifest.permission.WRITE_EXTERNAL_STORAGE
        val missing = need.filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (missing.isNotEmpty()) requestPermissions(missing.toTypedArray(), RC_PERMS)

        if (Build.VERSION.SDK_INT >= 34) {
            val nm = getSystemService(NotificationManager::class.java)
            if (!nm.canUseFullScreenIntent()) {
                startActivity(Intent(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT, Uri.parse("package:$packageName")))
            }
        }
    }

    // ================================================================ الملفات والسكانر

    private var pdfView: WebView? = null
    private val local by lazy { LocalNet(this) { fn, json -> js("window.$fn && $fn($json)") } }
    private var localTarget = ""
    private var lastScan: Uri? = null
    private var lastScanName = "scan.pdf"

    // ---------- سكانر المستندات (زي CamScanner) ----------
    private fun startScan() {
        val opts = com.google.mlkit.vision.documentscanner.GmsDocumentScannerOptions.Builder()
            .setGalleryImportAllowed(true)
            .setPageLimit(50)
            .setResultFormats(com.google.mlkit.vision.documentscanner.GmsDocumentScannerOptions.RESULT_FORMAT_PDF)
            .setScannerMode(com.google.mlkit.vision.documentscanner.GmsDocumentScannerOptions.SCANNER_MODE_FULL)
            .build()
        com.google.mlkit.vision.documentscanner.GmsDocumentScanning.getClient(opts)
            .getStartScanIntent(this)
            .addOnSuccessListener { sender ->
                try { @Suppress("DEPRECATION") startIntentSenderForResult(sender, RC_SCAN, null, 0, 0, 0) }
                catch (e: Exception) { scanFail(e.message) }
            }
            .addOnFailureListener { e -> scanFail(e.message) }
    }

    private fun scanFail(msg: String?) =
        js("window.onScanDone && onScanDone(" + JSONObject().put("ok", false)
            .put("error", msg ?: "السكانر مش متاح — حدّث Google Play Services").toString() + ")")

    private fun onScanResult(resultCode: Int, data: Intent?) {
        if (resultCode != RESULT_OK) { js("window.onScanDone && onScanDone({ok:false,cancel:true})"); return }
        val res = com.google.mlkit.vision.documentscanner.GmsDocumentScanningResult.fromActivityResultIntent(data)
        val pdf = res?.pdf ?: run { scanFail("مفيش صفحات"); return }
        Thread {
            try {
                val bytes = contentResolver.openInputStream(pdf.uri)!!.use { it.readBytes() }
                val name = "NQ-Scan-" + java.text.SimpleDateFormat("yyyyMMdd-HHmmss", java.util.Locale.US)
                    .format(java.util.Date()) + ".pdf"
                val uri = writeDownload(name, "application/pdf", bytes)
                lastScan = uri; lastScanName = name
                js("window.onScanDone && onScanDone(" + JSONObject().put("ok", true).put("name", name)
                    .put("pages", pdf.pageCount).put("size", bytes.size).toString() + ")")
            } catch (e: Exception) { scanFail(e.message) }
        }.start()
    }

    private fun shareUri(uri: Uri, mime: String) {
        try {
            val i = Intent(Intent.ACTION_SEND).setType(mime).putExtra(Intent.EXTRA_STREAM, uri)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            startActivity(Intent.createChooser(i, "مشاركة").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
        } catch (e: Exception) {
            android.widget.Toast.makeText(this, "مفيش برنامج للمشاركة", android.widget.Toast.LENGTH_SHORT).show()
        }
    }

    private fun writeDownload(name: String, mime: String, bytes: ByteArray): Uri {
        if (Build.VERSION.SDK_INT >= 29) {
            val v = android.content.ContentValues().apply {
                put(android.provider.MediaStore.Downloads.DISPLAY_NAME, name)
                put(android.provider.MediaStore.Downloads.MIME_TYPE, mime)
            }
            val uri = contentResolver.insert(android.provider.MediaStore.Downloads.EXTERNAL_CONTENT_URI, v)!!
            contentResolver.openOutputStream(uri)!!.use { it.write(bytes) }
            return uri
        }
        @Suppress("DEPRECATION")
        val dir = android.os.Environment.getExternalStoragePublicDirectory(android.os.Environment.DIRECTORY_DOWNLOADS)
        dir.mkdirs()
        val f = java.io.File(dir, name); f.writeBytes(bytes)
        return Uri.fromFile(f)
    }

    private fun openFile(uri: Uri, mime: String) {
        try {
            if (uri.scheme == "file") {
                android.os.StrictMode.setVmPolicy(android.os.StrictMode.VmPolicy.Builder().build())
            }
            val i = Intent(Intent.ACTION_VIEW).setDataAndType(uri, mime)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
            startActivity(Intent.createChooser(i, "فتح الملف").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (e: Exception) {
            android.widget.Toast.makeText(this, "الملف في التنزيلات — مفيش برنامج يفتحه", android.widget.Toast.LENGTH_LONG).show()
        }
    }

    /** تقرير HTML → PDF في التنزيلات (WebView مخفي، زي التطبيق القديم) */
    private fun makePdf(name: String, html: String) {
        val v = WebView(this)
        pdfView = v
        v.settings.javaScriptEnabled = false
        v.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView, url: String?) {
                val attrs = android.print.PrintAttributes.Builder()
                    .setMediaSize(android.print.PrintAttributes.MediaSize.ISO_A4.asLandscape())
                    .setResolution(android.print.PrintAttributes.Resolution("pdf", "pdf", 600, 600))
                    .setMinMargins(android.print.PrintAttributes.Margins.NO_MARGINS).build()
                val tmp = java.io.File(cacheDir, "report.pdf")
                android.print.PdfPrint(attrs).print(view.createPrintDocumentAdapter(name), tmp) { ok ->
                    runOnUiThread {
                        var saved = false
                        if (ok) try {
                            val uri = writeDownload(name, "application/pdf", tmp.readBytes())
                            saved = true
                            openFile(uri, "application/pdf")
                        } catch (_: Exception) {}
                        js("window.onFileSaved && onFileSaved($saved)")
                        pdfView?.destroy(); pdfView = null
                    }
                }
            }
        }
        v.loadDataWithBaseURL(null, html, "text/html", "utf-8", null)
    }

    // لينك من الصفحة يتفتح بره بس لو نوعه آمن (مش intent: ولا file: ولا content:)
    private val safeSchemes = setOf("http", "https", "tel", "mailto", "sms", "smsto", "whatsapp", "geo")
    fun openSafe(url: String): Boolean {
        val u = try { Uri.parse(url) } catch (e: Exception) { null } ?: return false
        if ((u.scheme ?: "").lowercase() !in safeSchemes) return false
        return try { startActivity(Intent(Intent.ACTION_VIEW, u).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); true } catch (e: Exception) { false }
    }
}

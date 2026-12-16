package sa.nq.admin

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.print.PrintAttributes
import android.print.PrintManager
import android.webkit.JavascriptInterface
import android.webkit.CookieManager
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient

/** NQ Admin: صفحة «أداء المناديب» من السيرفر — الدخول بحساب اللوحة، والجلسة بتتحفظ */
class MainActivity : Activity() {
    private lateinit var web: WebView
    private val home = Uri.parse(BuildConfig.SERVER)

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = Color.parseColor("#0f7a6c")
        web = WebView(this)
        setContentView(web)
        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true
        CookieManager.getInstance().setAcceptCookie(true)
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, req: WebResourceRequest): Boolean {
                // أي رابط برّه السيرفر يفتح في المتصفح
                if (req.url.host == home.host) return false
                try { startActivity(Intent(Intent.ACTION_VIEW, req.url)) } catch (_: Exception) {}
                return true
            }
            override fun onReceivedError(view: WebView, req: WebResourceRequest, err: WebResourceError) {
                if (req.isForMainFrame) view.loadDataWithBaseURL(null,
                    "<html dir='rtl'><body style='font-family:sans-serif;text-align:center;padding:60px 20px;color:#14202b'>" +
                    "<div style='font-size:48px'>📡</div><h3>مش قادر أوصل للسيرفر</h3><p style='color:#6b7a88'>اتأكد من النت</p>" +
                    "<button style='margin-top:16px;padding:12px 28px;border:0;border-radius:12px;background:#0f7a6c;color:#fff;font-size:16px' " +
                    "onclick=\"location.href='${home}'\">حاول تاني</button></body></html>", "text/html", "utf-8", null)
            }
        }
        web.addJavascriptInterface(Bridge(), "NQAdmin")
        if (savedInstanceState != null) web.restoreState(savedInstanceState) else web.loadUrl(home.toString())
    }

    /** الصفحة بتنادي NQAdmin.print(…): طباعة أندرويد (طابعة أو «حفظ كـ PDF») — WebView مابيدعمش window.print() */
    inner class Bridge {
        @JavascriptInterface fun print(title: String) = runOnUiThread {
            val pm = getSystemService(PRINT_SERVICE) as PrintManager
            val name = title.ifBlank { "NQ Admin" }.take(80)
            pm.print(name, web.createPrintDocumentAdapter(name),
                PrintAttributes.Builder().setMediaSize(PrintAttributes.MediaSize.ISO_A4).build())
        }
    }

    override fun onSaveInstanceState(out: Bundle) { super.onSaveInstanceState(out); web.saveState(out) }
    override fun onPause() { super.onPause(); CookieManager.getInstance().flush() }   // الدخول يفضل محفوظ

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() { if (web.canGoBack()) web.goBack() else super.onBackPressed() }
}

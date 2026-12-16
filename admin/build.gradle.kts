// NQ Admin — تطبيق الإدارة: صفحة «أداء المناديب» من السيرفر (/calls/m) جوه WebView، بنفس تسجيل دخول اللوحة
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "sa.nq.admin"
    compileSdk = 34

    defaultConfig {
        applicationId = "sa.nq.admin"
        minSdk = 26
        targetSdk = 34
        versionCode = 2
        versionName = "1.1.0"
        // عنوان السيرفر بس (مش سر) — نفس اللي تطبيق المناديب بيستخدمه
        buildConfigField("String", "SERVER", "\"https://3.89.245.93.sslip.io/calls/m\"")
    }
    buildFeatures { buildConfig = true }
    // نفس مفتاح التوقيع بتاع NQ Phone (من GitHub Secrets) — عشان النسخ الجاية تتسطّب فوق بعض
    val ks = System.getenv("NQ_KEYSTORE_FILE")?.let { file(it) }?.takeIf { it.exists() }
    signingConfigs {
        if (ks != null) create("nq") {
            storeFile = ks
            fun env(n: String) = System.getenv(n)?.trim()?.takeIf { it.isNotEmpty() }
            storePassword = env("NQ_KEYSTORE_PASS")
            keyAlias = env("NQ_KEY_ALIAS") ?: "nq"
            keyPassword = env("NQ_KEY_PASS") ?: env("NQ_KEYSTORE_PASS")
        }
    }
    buildTypes {
        getByName("debug") { if (ks != null) signingConfig = signingConfigs.getByName("nq") }
        release { isMinifyEnabled = false; if (ks != null) signingConfig = signingConfigs.getByName("nq") }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

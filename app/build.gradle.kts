plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "sa.nq.phone"
    compileSdk = 34

    defaultConfig {
        applicationId = "sa.nq.phone"
        minSdk = 26
        targetSdk = 34
        versionCode = 105
        versionName = "7.0.33"
    }
    // مفتاح توقيع ثابت (من GitHub Secrets): من غيره كل بناء بيطلع بمفتاح مختلف،
    // والموبايل بيرفض يثبّت النسخة الجديدة فوق القديمة ("التطبيق لم يتم تثبيته")
    val ks = System.getenv("NQ_KEYSTORE_FILE")?.let { file(it) }?.takeIf { it.exists() }
    signingConfigs {
        if (ks != null) create("nq") {
            storeFile = ks
            // الـ Secret اللي مش متحط بيوصل فاضي (مش null) — فنعتبر الفاضي مش موجود، ونشيل أي سطر جديد في الآخر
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

dependencies {
    // سكانر المستندات (زي CamScanner) من Google ML Kit
    implementation("com.google.android.gms:play-services-mlkit-document-scanner:16.0.0-beta1")
}

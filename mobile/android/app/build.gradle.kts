plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    // نفس الـ package بتاع التطبيق القديم: النسخة دي بتتسطب فوقه (لازم نفس مفتاح التوقيع)
    namespace = "sa.nq.phone"
    compileSdk = 37
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        applicationId = "sa.nq.phone"
        minSdk = 26
        // زي التطبيق القديم (قواعد الخدمة الدايمة والإشعارات اللي اتجربت عليها)
        targetSdk = 34
        // نفس أرقام تطبيق NQ Phone (app/build.gradle.kts) — زوّدهم مع أي نسخة جديدة
        versionCode = 97
        versionName = "7.0.25"
    }

    // مفتاح توقيع ثابت (من GitHub Secrets) — نفس التطبيق القديم. من غيره الموبايل بيرفض يحدّث فوق النسخة القديمة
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
        release {
            signingConfig = if (ks != null) signingConfigs.getByName("nq") else signingConfigs.getByName("debug")
            isMinifyEnabled = false
            isShrinkResources = false
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

dependencies {
    // سكانر المستندات (زي CamScanner) من Google ML Kit
    implementation("com.google.android.gms:play-services-mlkit-document-scanner:16.0.0-beta1")
}

flutter {
    source = "../.."
}

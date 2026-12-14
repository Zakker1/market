import java.util.Properties

// Release signing: android/key.properties (never committed) with storeFile, storePassword, keyAlias, keyPassword.
val keystoreProperties = Properties().apply {
    val file = rootProject.file("key.properties")
    if (file.exists()) file.inputStream().use { load(it) }
}

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "kz.sauda.sauda"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        // TODO: Specify your own unique Application ID (https://developer.android.com/studio/build/application-id.html).
        applicationId = "kz.sauda.sauda"
        // You can update the following values to match your application needs.
        // For more information, see: https://flutter.dev/to/review-gradle-config.
        minSdk = flutter.minSdkVersion
        // Site host for App Links (https://<host>/listing/...). Pass -PsaudaHost=<domain> once the domain is chosen.
        manifestPlaceholders["saudaHost"] = (project.findProperty("saudaHost") as String?) ?: "sauda.local"
        // Plain HTTP for a test build against http://<computer IP>:8010: -PsaudaCleartext=true. Off by default.
        manifestPlaceholders["saudaCleartext"] = (project.findProperty("saudaCleartext") as String?) ?: "false"
        targetSdk = flutter.targetSdkVersion
        // Uses the version code from pubspec.yaml. When using split APKs, 1000 * ABI_VERSION
        // is added automatically by Flutter. (https://developer.android.com/studio/build/configure-apk-splits#configure-APK-versions)
        // You can force using the value of versionCode by specifying the `-P force-version-code-ignoring-abi=true`
        // flag during build.
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    signingConfigs {
        if (keystoreProperties.isNotEmpty()) {
            create("release") {
                storeFile = file(keystoreProperties.getProperty("storeFile"))
                storePassword = keystoreProperties.getProperty("storePassword")
                keyAlias = keystoreProperties.getProperty("keyAlias")
                keyPassword = keystoreProperties.getProperty("keyPassword")
            }
        }
    }

    lint {
        // lintVitalAnalyzeRelease crashes inside Lint itself (NoSuchMethodError in JavaDocParser) on this
        // AGP/JDK pair: a tool bug, not a finding. Release builds skip it; `gradlew lint` still works.
        checkReleaseBuilds = false
    }

    buildTypes {
        release {
            // Without key.properties the build falls back to debug keys: fine for testing, rejected by Google Play.
            signingConfig = if (keystoreProperties.isNotEmpty()) signingConfigs.getByName("release")
                            else signingConfigs.getByName("debug")
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}

dependencies {
    // LaunchTheme inherits Theme.AppCompat: local_auth crashes on Android 8 and below otherwise.
    implementation("androidx.appcompat:appcompat:1.7.1")
}

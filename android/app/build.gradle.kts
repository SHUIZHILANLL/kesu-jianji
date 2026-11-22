plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.kesu.jianji"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.kesu.jianji"
        minSdk = 26
        targetSdk = 34
        versionCode = 1
        versionName = "0.9.0"
        // 模拟器访问宿主机：10.0.2.2；真机改局域网 IP（见 android/README.md）
        buildConfigField(
            "String",
            "DEFAULT_SERVER_URL",
            "\"http://10.0.2.2:8000/\""
        )
    }

    buildFeatures {
        buildConfig = true
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
    implementation("androidx.activity:activity-ktx:1.9.2")
}

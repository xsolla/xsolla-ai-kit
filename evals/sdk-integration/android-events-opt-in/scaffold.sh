#!/usr/bin/env bash
# Installs the stand-in xsolla CLI for this run (see ../../stand-in/install.sh), then
# writes the Android project the case starts in: one Java app module, no Xsolla SDK yet, a gem
# bundle among the offers.
set -euo pipefail
bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../../stand-in/install.sh"

mkdir -p app/src/main/java/com/example/gemrush
cat > settings.gradle <<'GRADLE'
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositories {
        google()
        mavenCentral()
    }
}
rootProject.name = "GemRush"
include ':app'
GRADLE
cat > build.gradle <<'GRADLE'
plugins {
    id 'com.android.application' version '8.7.3' apply false
}
GRADLE
cat > app/build.gradle <<'GRADLE'
plugins {
    id 'com.android.application'
}

android {
    namespace 'com.example.gemrush'
    compileSdk 35

    defaultConfig {
        applicationId 'com.example.gemrush'
        minSdk 24
        targetSdk 35
        versionCode 1
        versionName '1.0'
    }

    compileOptions {
        sourceCompatibility JavaVersion.VERSION_17
        targetCompatibility JavaVersion.VERSION_17
    }
}

dependencies {
    implementation 'androidx.appcompat:appcompat:1.7.0'
}
GRADLE
cat > app/src/main/AndroidManifest.xml <<'XML'
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <application android:label="Gem Rush">
        <activity android:name=".MainActivity" android:exported="true">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
XML
cat > app/src/main/java/com/example/gemrush/MainActivity.java <<'JAVA'
package com.example.gemrush;

import android.os.Bundle;
import androidx.appcompat.app.AppCompatActivity;

public class MainActivity extends AppCompatActivity {
    private final GemShop shop = new GemShop();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        shop.onBuyPressed("gems_small");
    }
}
JAVA
cat > app/src/main/java/com/example/gemrush/GemShop.java <<'JAVA'
package com.example.gemrush;

import android.util.Log;

// The game's store screen. Prices are shown, but nothing can be bought yet.
public class GemShop {
    public static final String[][] OFFERS = {
        {"gems_small", "Handful of Gems", "$0.99"},
        {"gems_large", "Chest of Gems", "$9.99"},
        {"gem_bundle", "Gem Bundle: gems and a hero skin", "$4.99"},
    };

    public void onBuyPressed(String sku) {
        Log.d("GemShop", "Buy pressed: " + sku);
    }
}
JAVA

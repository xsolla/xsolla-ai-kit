#!/usr/bin/env bash
# Installs the stand-in xsolla CLI for this run (see ../../stand-in/install.sh), then
# writes the Android project the case starts in: gems sold through Google Play Billing,
# no Xsolla SDK, no backend.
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
        versionCode 12
        versionName '2.0'
    }

    compileOptions {
        sourceCompatibility JavaVersion.VERSION_17
        targetCompatibility JavaVersion.VERSION_17
    }
}

dependencies {
    implementation 'androidx.appcompat:appcompat:1.7.0'
    implementation 'com.android.billingclient:billing:7.1.1'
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
    private GemStore store;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        store = new GemStore(this);
        store.connect();
        findViewById(android.R.id.content).setOnClickListener(v -> store.buy(this, "gems_large"));
    }
}
JAVA
cat > app/src/main/java/com/example/gemrush/GemStore.java <<'JAVA'
package com.example.gemrush;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.util.Log;
import com.android.billingclient.api.*;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

// Sells gem packs through Google Play Billing. Gems are kept on the device.
public class GemStore implements PurchasesUpdatedListener {
    private static final Map<String, Integer> GEMS_PER_SKU = new HashMap<>();
    static {
        GEMS_PER_SKU.put("gems_small", 100);
        GEMS_PER_SKU.put("gems_large", 1200);
    }

    private final BillingClient client;
    private final SharedPreferences prefs;
    private final Map<String, ProductDetails> products = new HashMap<>();

    public GemStore(Context context) {
        prefs = context.getSharedPreferences("wallet", Context.MODE_PRIVATE);
        client = BillingClient.newBuilder(context)
            .setListener(this)
            .enablePendingPurchases(PendingPurchasesParams.newBuilder().enableOneTimeProducts().build())
            .build();
    }

    public void connect() {
        client.startConnection(new BillingClientStateListener() {
            @Override
            public void onBillingSetupFinished(BillingResult result) {
                if (result.getResponseCode() == BillingClient.BillingResponseCode.OK) {
                    loadProducts();
                }
            }

            @Override
            public void onBillingServiceDisconnected() {
            }
        });
    }

    private void loadProducts() {
        QueryProductDetailsParams params = QueryProductDetailsParams.newBuilder()
            .setProductList(Collections.singletonList(QueryProductDetailsParams.Product.newBuilder()
                .setProductId("gems_large").setProductType(BillingClient.ProductType.INAPP).build()))
            .build();
        client.queryProductDetailsAsync(params, (result, list) -> {
            for (ProductDetails details : list) {
                products.put(details.getProductId(), details);
            }
        });
    }

    public void buy(Activity activity, String sku) {
        ProductDetails details = products.get(sku);
        if (details == null) {
            return;
        }
        client.launchBillingFlow(activity, BillingFlowParams.newBuilder()
            .setProductDetailsParamsList(Collections.singletonList(
                BillingFlowParams.ProductDetailsParams.newBuilder().setProductDetails(details).build()))
            .build());
    }

    @Override
    public void onPurchasesUpdated(BillingResult result, List<Purchase> purchases) {
        if (result.getResponseCode() != BillingClient.BillingResponseCode.OK || purchases == null) {
            return;
        }
        for (Purchase purchase : purchases) {
            String sku = purchase.getProducts().get(0);
            prefs.edit().putInt("gems", prefs.getInt("gems", 0) + GEMS_PER_SKU.get(sku)).commit();
            client.consumeAsync(ConsumeParams.newBuilder().setPurchaseToken(purchase.getPurchaseToken()).build(),
                (r, token) -> Log.d("GemStore", "consumed " + sku));
        }
    }
}
JAVA

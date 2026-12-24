#!/usr/bin/env bash
# Installs the stand-in xsolla CLI for this run (see ../../stand-in/install.sh), then
# writes the Android project the case starts in: Xsolla SDK in place, but the shop never runs
# the restore query after connecting.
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
        maven { url "https://raw.githubusercontent.com/xsolla/xsolla-sdk-android/main" }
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
        versionCode 7
        versionName '1.3'
    }

    compileOptions {
        sourceCompatibility JavaVersion.VERSION_17
        targetCompatibility JavaVersion.VERSION_17
    }
}

dependencies {
    implementation 'androidx.appcompat:appcompat:1.7.0'
    implementation 'com.xsolla.android:mobile:3.1.11'
}
GRADLE
cat > app/src/main/AndroidManifest.xml <<'XML'
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <application
        android:name=".GemRushApp"
        android:allowBackup="false"
        android:label="Gem Rush">
        <activity android:name=".MainActivity" android:exported="true">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
XML
cat > app/src/main/java/com/example/gemrush/GemRushApp.java <<'JAVA'
package com.example.gemrush;

import android.app.Application;

public class GemRushApp extends Application {
    @Override
    public void onCreate() {
        super.onCreate();
        Shop.init(this, new Wallet(this));
        Shop.get().connect();
    }
}
JAVA
cat > app/src/main/java/com/example/gemrush/Wallet.java <<'JAVA'
package com.example.gemrush;

import android.content.Context;
import android.content.SharedPreferences;

/** The player's gem balance, saved on the device. */
public class Wallet {
    private final SharedPreferences prefs;

    public Wallet(Context context) {
        prefs = context.getSharedPreferences("wallet", Context.MODE_PRIVATE);
    }

    public int gems() {
        return prefs.getInt("gems", 0);
    }

    public void addGems(int amount) {
        prefs.edit().putInt("gems", gems() + amount).commit();
    }
}
JAVA
cat > app/src/main/java/com/example/gemrush/MainActivity.java <<'JAVA'
package com.example.gemrush;

import android.os.Bundle;
import androidx.appcompat.app.AppCompatActivity;

public class MainActivity extends AppCompatActivity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        findViewById(android.R.id.content).setOnClickListener(v -> Shop.get().buy(this, "gems_small"));
    }
}
JAVA
cat > app/src/main/java/com/example/gemrush/Shop.java <<'JAVA'
package com.example.gemrush;

import android.app.Activity;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import com.xsolla.android.mobile.*;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** The app's one Xsolla billing client. */
public final class Shop implements PurchasesUpdatedListener {
    private static final String TAG = "Shop";
    private static final int MAX_RETRIES = 3;
    private static final Map<String, Integer> GEMS_PER_SKU = new HashMap<>();
    static {
        GEMS_PER_SKU.put("gems_small", 100);
        GEMS_PER_SKU.put("gems_large", 1200);
    }

    private static Shop instance;

    private final Context appContext;
    private final Wallet wallet;
    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private final Map<String, ProductDetails> products = new HashMap<>();
    @Nullable private BillingClient client;

    private Shop(Context appContext, Wallet wallet) {
        this.appContext = appContext;
        this.wallet = wallet;
    }

    public static void init(Context context, Wallet wallet) {
        instance = new Shop(context.getApplicationContext(), wallet);
    }

    public static Shop get() {
        return instance;
    }

    public void connect() {
        if (client != null) {
            return;
        }
        Config config = new Config(
            Config.Common.getDefault().withSandboxEnabled(true),
            Config.Integration.forXsolla(Config.Integration.Xsolla.Authentication.forAutoJWT(
                ProjectId.parse(284913).getRightOrThrow(),
                LoginUuid.parse("6c1f9a52-3d8e-4b7a-9e21-5f0c8d4a7b13").getRightOrThrow()
            )),
            Config.Payments.getDefault(),
            Config.Analytics.getDefault()
        );
        client = BillingClient.newBuilder(appContext).setListener(this).setConfig(config).build();
        client.startConnection(new BillingClientStateListener() {
            @Override
            public void onBillingSetupFinished(@NonNull BillingResult result) {
                if (result.isSuccessful()) {
                    loadProducts();
                } else {
                    Log.w(TAG, "setup failed: " + result.getResponseCode());
                    client = null;
                }
            }

            @Override
            public void onBillingServiceDisconnected() {
            }
        });
    }

    private void loadProducts() {
        QueryProductDetailsParams params = QueryProductDetailsParams.newBuilder()
            .setProductList(Arrays.asList(
                QueryProductDetailsParams.Product.newBuilder()
                    .setProductId("gems_small").setProductType(BillingClient.ProductType.INAPP).build(),
                QueryProductDetailsParams.Product.newBuilder()
                    .setProductId("gems_large").setProductType(BillingClient.ProductType.INAPP).build()))
            .build();
        client.queryProductDetailsAsync(params, (result, list) -> {
            if (result.isSuccessful() && list != null) {
                for (ProductDetails details : list) {
                    products.put(details.getProductId(), details);
                }
            } else {
                Log.w(TAG, "catalog failed: " + result.getResponseCode());
            }
        });
    }

    public void buy(Activity activity, String sku) {
        ProductDetails details = products.get(sku);
        if (client == null || !client.isReady() || details == null) {
            return;
        }
        client.launchBillingFlow(activity, BillingFlowParams.newBuilder()
            .setProductDetailsParamsList(Collections.singletonList(
                BillingFlowParams.ProductDetailsParams.newBuilder().setProductDetails(details).build()))
            .build());
    }

    @Override
    public void onPurchasesUpdated(@NonNull BillingResult result, @Nullable List<Purchase> purchases) {
        if (result.isSuccessful() && purchases != null) {
            for (Purchase purchase : purchases) {
                validate(purchase, 0);
            }
        } else if (result.getResponseCode() != BillingClient.BillingResponseCode.USER_CANCELED) {
            Log.w(TAG, "purchase failed: " + result.getResponseCode());
        }
    }

    private void validate(Purchase purchase, int attempt) {
        String token = purchase.getPurchaseToken();
        client.validateAsync(ValidateParams.newBuilder().setPurchaseToken(token).build(), (result, validated) -> {
            if (result.isSuccessful()) {
                String sku = purchase.getProducts().get(0);
                Integer gems = GEMS_PER_SKU.get(sku);
                if (gems != null) {
                    wallet.addGems(gems * purchase.getQuantity());
                    consume(token, 0);
                }
            } else if (result.isRecoverable() && attempt < MAX_RETRIES) {
                mainHandler.postDelayed(() -> validate(purchase, attempt + 1), 2_000L << attempt);
            } else {
                // Left unconsumed, so Xsolla hands it to us again on the next start.
                Log.w(TAG, "validate failed: " + result.getResponseCode());
            }
        });
    }

    private void consume(String token, int attempt) {
        client.consumeAsync(ConsumeParams.newBuilder().setPurchaseToken(token).build(), (result, consumed) -> {
            if (!result.isSuccessful() && result.isRecoverable() && attempt < MAX_RETRIES) {
                mainHandler.postDelayed(() -> consume(token, attempt + 1), 2_000L << attempt);
            }
        });
    }
}
JAVA

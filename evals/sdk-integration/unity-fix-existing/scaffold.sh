#!/usr/bin/env bash
# Installs the stand-in xsolla CLI for this run (see ../../stand-in/install.sh), then
# writes the Unity project the case starts in: Xsolla SDK with XsollaStoreClient in place,
# but the shop consumes a purchase before the award is saved.
set -euo pipefail
bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../../stand-in/install.sh"

mkdir -p ProjectSettings Packages Assets/Scripts
cat > ProjectSettings/ProjectVersion.txt <<'TXT'
m_EditorVersion: 2022.3.75f1
TXT
cat > Packages/manifest.json <<'JSON'
{
  "dependencies": {
    "com.unity.textmeshpro": "3.0.9",
    "com.unity.ugui": "1.0.0",
    "com.xsolla.sdk": "https://github.com/xsolla/xsolla-sdk-unity.git#3.1.28"
  }
}
JSON
cat > Assets/Scripts/Wallet.cs <<'CS'
using UnityEngine;

// The player's gem balance, saved on the device.
public static class Wallet
{
    public static int Gems => PlayerPrefs.GetInt("gems", 0);

    public static void AddGems(int amount)
    {
        PlayerPrefs.SetInt("gems", Gems + amount);
        PlayerPrefs.Save();
    }
}
CS
cat > Assets/Scripts/GemShop.cs <<'CS'
using System.Collections.Generic;
using UnityEngine;
using Xsolla.SDK.Common;
using Xsolla.SDK.Store;

// The game's one Xsolla store client, kept alive across scenes.
public class GemShop : MonoBehaviour
{
    const bool Sandbox = true;
    static readonly Dictionary<string, int> GemsPerSku = new Dictionary<string, int>
    {
        { "gems_small", 100 },
        { "gems_large", 1200 },
    };

    public static GemShop Instance { get; private set; }

    XsollaStoreClient _store;

    void Awake()
    {
        if (Instance != null) { Destroy(gameObject); return; }
        Instance = this;
        DontDestroyOnLoad(gameObject);

        var settings = XsollaStoreClientSettings.Builder.Create()
            .SetProjectId(284913)
            .SetLoginId("6c1f9a52-3d8e-4b7a-9e21-5f0c8d4a7b13")
            .Build();

        var configuration = XsollaStoreClientConfiguration.Builder.Create()
            .SetSettings(settings)
            .SetSandbox(Sandbox)
            .SetLogLevel(Debug.isDebugBuild ? XsollaLogLevel.Debug : XsollaLogLevel.Error)
            .SetSecretsObfuscated(true)
            .Build();

        _store = XsollaStoreClient.Builder.Create()
            .SetConfiguration(configuration)
            .AddProducts(new List<string>(GemsPerSku.Keys).ToArray())
            .SetOnRestore(OnRestore)
            .Build();

        _store.Initialize((products, error) =>
        {
            if (error != null) { Debug.LogError($"Store init failed: {error}"); return; }
            foreach (var p in products) Debug.Log($"{p.sku}: {p.title} {p.formattedPrice}");
        });
    }

    public void Buy(string sku)
    {
        _store.PurchaseProduct(sku, (purchase, error) =>
        {
            if (error == null) { Settle(purchase); return; }
            if (error.code != XsollaStoreClientPurchaseErrorCode.Cancelled) Debug.LogWarning($"Purchase failed: {error}");
        });
    }

    void OnRestore(XsollaStoreClientPurchasedProduct purchase, XsollaStoreClientError error)
    {
        if (error != null) { Debug.LogWarning($"Restore failed: {error}"); return; }
        if (!GemsPerSku.ContainsKey(purchase.sku)) return;
        Settle(purchase);
    }

    void Settle(XsollaStoreClientPurchasedProduct purchase)
    {
        _store.ValidatePurchase(purchase.ToReceipt(), (isValid, validationError) =>
        {
            if (!isValid) { Debug.LogWarning($"Not validated: {validationError}"); return; }

            _store.ConsumeProduct(purchase.sku, purchase.quantity, purchase.transactionId, consumeError =>
            {
                if (consumeError != null) { Debug.LogWarning($"Consume failed: {consumeError}"); return; }
                Wallet.AddGems(GemsPerSku[purchase.sku] * purchase.quantity);
            });
        });
    }
}
CS

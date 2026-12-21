# Unity IAP 4.x — complete example

Load when writing the store listener (SKILL.md → Phase 2); it belongs to
[`unity-iap.md`](unity-iap.md).

## Complete example

Inventory API (the default) with client validation. Its restore arithmetic (`Settle`, the cap in
`OnInitialized`) holds on the Inventory API only. `PlayerPrefs` stands in for the game's own
per-player save; with account switching, prefix every key with the player ID.

```csharp
using System;
using System.Collections;
using System.Collections.Generic;
using Newtonsoft.Json;
using UnityEngine;
using UnityEngine.Purchasing;
using UnityEngine.Purchasing.Extension;
using Xsolla.SDK.Common;
using Xsolla.SDK.Store;
using Xsolla.SDK.UnityPurchasing;

public class XsollaIapShop : MonoBehaviour, IDetailedStoreListener
{
    const bool Sandbox = true; // false only for the live build
    const int MaxValidationRetries = 5;

    public static XsollaIapShop Instance { get; private set; }

    IStoreController _controller;
    IXsollaPurchasingStoreExtension _xsolla;
    readonly HashSet<string> _unconfirmed = new HashSet<string>(); // SKUs with a delivery being validated or left pending

    void Awake()
    {
        if (Instance != null) { Destroy(gameObject); return; }
        Instance = this;
        DontDestroyOnLoad(gameObject);

        var settings = XsollaStoreClientSettings.Builder.Create()
            .SetProjectId(<PROJECT_ID>)
            .SetLoginId("<LOGIN_ID>")
            .SetCollapseRestoredMultiUnitPurchases(true) // a restore reports each SKU once, with every unit held
            .Build();

        var configuration = XsollaStoreClientConfiguration.Builder.Create()
            .SetSettings(settings)
            .SetSandbox(Sandbox)
            .SetLogLevel(Debug.isDebugBuild ? XsollaLogLevel.Debug : XsollaLogLevel.Error)
            .SetSecretsObfuscated(true)
            .Build();

        var module = XsollaPurchasingModule.Builder.Create().SetConfiguration(configuration).Build();
        var builder = ConfigurationBuilder.Instance(module)
            .AddProduct("<SKU>", ProductType.Consumable)
            .AddProduct("<NON_CONSUMABLE_SKU>", ProductType.NonConsumable);
        UnityPurchasing.Initialize(this, builder);
    }

    public bool CanBuy(string sku) =>
        _controller?.products.WithID(sku) is Product p && p.availableToPurchase && !_unconfirmed.Contains(sku)
        && !(p.definition.type == ProductType.NonConsumable && IsUnlocked(sku));

    public void Buy(string sku)
    {
        if (CanBuy(sku)) _controller.InitiatePurchase(sku);
    }

    public void OnInitialized(IStoreController controller, IExtensionProvider extensions)
    {
        _controller = controller;
        _xsolla = extensions.GetExtension<IXsollaPurchasingStoreExtension>();
        foreach (var p in controller.products.all)
        {
            // The receipt is the startup restore: nothing beyond its quantity is left unconsumed. iOS has none yet.
            if (p.definition.type == ProductType.Consumable && Application.platform != RuntimePlatform.IPhonePlayer)
            {
                var key = "pending:" + p.definition.id;
                var held = p.hasReceipt ? QuantityOf(ReadReceipt(p.receipt)) : 0;
                PlayerPrefs.SetInt(key, Mathf.Min(PlayerPrefs.GetInt(key, 0), held));
            }
            Debug.Log($"{p.definition.id}: {p.metadata.localizedTitle} {p.metadata.localizedPriceString}");
        }
        PlayerPrefs.Save();
    }

    public void OnInitializeFailed(InitializationFailureReason error) => OnInitializeFailed(error, null);

    public void OnInitializeFailed(InitializationFailureReason error, string message) =>
        Debug.LogError($"Init failed: {error} {message}");

    // Live purchases and restores both land here.
    public PurchaseProcessingResult ProcessPurchase(PurchaseEventArgs args)
    {
        _unconfirmed.Add(args.purchasedProduct.definition.id);
        Validate(args.purchasedProduct, 0);
        return PurchaseProcessingResult.Pending;
    }

    void Validate(Product product, int attempt)
    {
        _xsolla.GetValidator().Validate(product.receipt, (success, error) =>
        {
            if (error != null)
            {
                // The check didn't run (network), or on Android the order isn't paid.
                // Stays pending: retried here, else replayed next launch.
                Debug.LogWarning($"Validation failed, kept pending: {error}");
                if (attempt < MaxValidationRetries) StartCoroutine(RetryValidate(product, attempt + 1));
                return;
            }
            if (!success) { Debug.LogWarning($"Not valid, not awarded, kept pending: {product.definition.id}"); return; }

            Settle(product);
            _unconfirmed.Remove(product.definition.id);
        });
    }

    IEnumerator RetryValidate(Product product, int attempt)
    {
        yield return new WaitForSecondsRealtime(Mathf.Pow(2, attempt));
        Validate(product, attempt);
    }

    // A live purchase adds its units; any other delivery says how many units of its SKU are held in total.
    void Settle(Product product)
    {
        var sku = product.definition.id;
        if (product.definition.type == ProductType.NonConsumable)
        {
            if (!IsUnlocked(sku)) { PlayerPrefs.SetInt("unlocked:" + sku, 1); PlayerPrefs.Save(); }
            _controller.ConfirmPendingPurchase(product); // not consumed, except a limit-1 unlock on iOS (Inventory API)
            return;
        }

        var receipt = ReadReceipt(product.receipt);
        var quantity = QuantityOf(receipt);
        var isLive = receipt?.origin == XsollaStoreClientPurchasedProduct.Origin.Live;
        var key = "pending:" + sku;
        var pending = PlayerPrefs.GetInt(key, 0);
        Award(sku, isLive ? quantity : Mathf.Max(0, quantity - pending));
        PlayerPrefs.SetInt(key, isLive ? pending + quantity : quantity);
        PlayerPrefs.Save(); // award and pending count in one save, before the confirm

        _controller.ConfirmPendingPurchase(product); // consumes on the Xsolla side; no result comes back
        PlayerPrefs.SetInt(key, PlayerPrefs.GetInt(key, 0) - quantity);
        PlayerPrefs.Save();
    }

    static int QuantityOf(XsollaStoreClientPurchaseReceipt receipt) => Mathf.Max(1, receipt?.quantity ?? 1);

    // The Xsolla receipt (orderId, quantity, origin, ...) is the Payload of Unity IAP's receipt.
    static XsollaStoreClientPurchaseReceipt ReadReceipt(string unityReceipt)
    {
        try
        {
            var payload = JsonUtility.FromJson<UnifiedReceipt>(unityReceipt)?.Payload;
            return string.IsNullOrEmpty(payload) ? null : JsonConvert.DeserializeObject<XsollaStoreClientPurchaseReceipt>(payload);
        }
        catch (Exception e)
        {
            Debug.LogWarning($"Unreadable receipt, treated as a restore: {e.Message}");
            return null;
        }
    }

    public void OnPurchaseFailed(Product product, PurchaseFailureReason reason) =>
        OnPurchaseFailed(product, new PurchaseFailureDescription(product.definition.id, reason, null));

    public void OnPurchaseFailed(Product product, PurchaseFailureDescription description)
    {
        if (description.reason == PurchaseFailureReason.UserCancelled) { Debug.Log("Cancelled"); return; }
        Debug.LogError($"Purchase failed: {product.definition.id} {description.reason} {description.message}");
    }

    static bool IsUnlocked(string sku) => PlayerPrefs.GetInt("unlocked:" + sku, 0) == 1;

    // Adds to the player's saved state (PlayerPrefs here); saved by the caller.
    void Award(string sku, int quantity) { /* grant the items */ }
}
```

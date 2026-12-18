# Unity IAP 4.x — Xsolla store for `UnityEngine.Purchasing` (SDK 3)

**Contents:** Prerequisite: Unity IAP version · Wire the module · Listener: all six
`IDetailedStoreListener` methods · Pitfalls · Complete example · Done when · Sources

Use this file when the game uses **Unity IAP 4.x** (`IStoreListener` / `IDetailedStoreListener`,
`UnityPurchasing.Initialize`). Xsolla plugs in as a custom store, `XsollaPurchasingModule`, inside
`com.xsolla.sdk`, so the listener code mostly stays. Unity IAP **5.x** (`StoreController`,
`OnPurchasePending`) → [`unity-iap5.md`](unity-iap5.md) instead.

Install, settings, configuration, sandbox, Android (EDM4U), platform notes and IDs are shared with
[`unity.md`](unity.md). Read its **Install** and **Configure & initialize** sections first. This
file covers only what differs.

**Keep what the developer asked for:** stay on Unity IAP (SKILL.md → Hard stops).

## Prerequisite: Unity IAP version

- **4.x path: `com.unity.purchasing` 4.13.0 up to (not including) 5.0.0.** 4.15.1 or a later 4.x
  release is recommended. The SDK package depends on 4.15.1, so a Git or tarball install raises an
  older 4.x to 4.15.1. Ask before installing, in the first message; without the upgrade there is no
  Xsolla module.
- `com.xsolla.sdk` at the **latest release tag** (lookup in [`unity.md`](unity.md), At a glance),
  the same package as the direct API. `com.xsolla.iap-sdk` does not exist.
- From SDK **3.1.25**, the `Xsolla.SDK.UnityPurchasing` assembly compiles only on Unity IAP
  4.13–4.x (version define `XSOLLA_SDK_UIAP_4`). On any other version `XsollaPurchasingModule`
  doesn't exist and the editor logs a warning. **3.1.24 and older have no such guard**: with Unity
  IAP 5 installed, the bridge itself fails to compile. Don't pin those.
- **Unity IAP 4 support status.** The Package Manager marks 4.x unsupported (since 2026-06-08; the label comes from Unity's package registry, not from the Xsolla SDK, which depends on `com.unity.purchasing` 4.15.1);
  the Xsolla module works on 4.15.1 and nothing needs to change now. Mention it once, as a fact,
  not a warning. For a new project that wants Unity IAP, ask whether they have the 5.x adapter
  ([`unity-iap5.md`](unity-iap5.md)) before choosing 4.x.
- Unity IAP 4 logs that Unity Gaming Services aren't initialized. The Xsolla store doesn't need
  UGS; to silence it, `await UnityServices.InitializeAsync()` (`Unity.Services.Core`) before
  `UnityPurchasing.Initialize`.
- `.unitypackage` install: add `com.unity.purchasing` yourself. asmdef projects: reference
  `UnityEngine.Purchasing`, `Xsolla.SDK.Common`, `Xsolla.SDK.Store` and `Xsolla.SDK.UnityPurchasing`.

## Wire the module

```csharp
var configuration = XsollaStoreClientConfiguration.Builder.Create()   // release switches as in unity.md
    .SetSettings(XsollaStoreClientSettings.Builder.Create()
        .SetProjectId(<PROJECT_ID>).SetLoginId("<LOGIN_ID>").Build())
    .SetSandbox(Sandbox)                                               // own const flag, not isDebugBuild
    .SetLogLevel(Debug.isDebugBuild ? XsollaLogLevel.Debug : XsollaLogLevel.Error)
    .SetSecretsObfuscated(true)
    .Build();

var module = XsollaPurchasingModule.Builder.Create()
    .SetConfiguration(configuration)
    .Build();

var builder = ConfigurationBuilder.Instance(module)       // UnityEngine.Purchasing.ConfigurationBuilder
    .AddProduct("<SKU>", ProductType.Consumable)
    .AddProduct("<NON_CONSUMABLE_SKU>", ProductType.NonConsumable);
UnityPurchasing.Initialize(this, builder);                 // `this` : IDetailedStoreListener
```

- Sandbox, log level, token masking and their defaults: see [`unity.md`](unity.md#configure--initialize).
- **One controller for the app.** Call `UnityPurchasing.Initialize` once, from a
  `DontDestroyOnLoad` object with a guard against a second instance (Complete example). A shop
  built per scene initializes again on every reload.
- **Declare each catalog `non_consumable` SKU as `ProductType.NonConsumable`.** The bridge skips the
  consume only for SKUs declared that way. Declared `Consumable`, a "No Ads" is consumed on confirm.
  Grant once per SKU and disable the purchase button as in
  [`unity.md` → Validate, award, consume](unity.md#validate-award-consume).
- Pass **only** `XsollaPurchasingModule` to `ConfigurationBuilder.Instance`. Product IDs are Xsolla
  SKUs. If a product's Google Play/App Store ID differs, map it with
  `new IDs { { "<SKU>", XsollaPurchasingModule.StoreName } }`.
- Device ID sign-in and catalog fetch happen inside `UnityPurchasing.Initialize`. `OnInitialized`
  means the catalog is loaded. More products later: `controller.FetchAdditionalProducts(...)`.
- Xsolla extension, available after `OnInitialized`:
  `extensions.GetExtension<IXsollaPurchasingStoreExtension>()`:
  - `GetValidator()` → `XsollaPurchasingStoreValidator.Validate(string receipt, Action<bool, string>)`.
    The error is a **string**: `(true/false, null)` when the check ran, `(false, error)` when it
    didn't (network).
  - `RestoreTransactions(Action<bool>, Action<string>)`
  - `InitiatePurchase(Product | string productId, XsollaStoreClientPurchaseArgs)` for developer
    payload, external ID or payment method. The result still arrives in `ProcessPurchase`.
  - `TryGetProduct(Product, out XsollaStoreClientProduct)`, `TryGetProductIconUrl(Product, out string)`
  - `UpdateAccessToken(string, Action, Action<string>)`, `GetAccessToken`, `GetAppleStorefront`
- **iOS:** link-out by storefront, keeping App Store purchases for other countries (a different
  module per launch), the external purchase token, alternative distribution and the simulator
  build: [`unity.md` → iOS: storefronts, build and simulator](unity.md#ios-storefronts-build-and-simulator).

## Listener: all six `IDetailedStoreListener` methods

The Complete example implements all six. Not visible there:

- `OnInitializeFailed(InitializationFailureReason, string)`: the Xsolla store reports
  `PurchasingUnavailable` (store failed to start; the message says why) or `NoProductsAvailable`
  (no declared SKU was returned, product fetch failed, or the delayed-token task faulted). The
  Xsolla `Debug` log has the cause. The one-argument overload is obsolete but still required.
- `PurchaseFailureDescription` lives in `UnityEngine.Purchasing.Extension`.

**Purchase:** `controller.InitiatePurchase("<SKU>")` (or `(sku, developerPayload)`). Nothing
comes back from the call. Success arrives in `ProcessPurchase`, failure in `OnPurchaseFailed`.

**Validate, award, confirm:** in `ProcessPurchase`, pass `args.purchasedProduct.receipt` (Unity IAP's
JSON receipt as is; the SDK extracts `Payload`) to `Validate` and return `Pending`.

- `success && error == null`: award, save it to disk synchronously, then
  `controller.ConfirmPendingPurchase(product)`. That consumes a consumable on the Xsolla side.
- `error != null`: the check didn't run. Don't award and don't confirm. Retry with backoff, or
  leave it pending: it comes back next launch.
- `!success && error == null`: invalid. Don't award, don't confirm.

**Award exactly once:** the rules are [`unity.md` → Validate, award, consume](unity.md#validate-award-consume);
never key grants on `transactionID`. In Unity IAP terms:

- The Xsolla receipt is the `Payload` of Unity IAP's receipt (`UnifiedReceipt`). Its fields
  include `orderId`, `quantity` and `origin` (`Live`, `EventsRestore`, `InventoryRestore`, `Unknown`).
  With `SetCollapseRestoredMultiUnitPurchases(true)` (sample), a delivery that isn't `Live` is a
  snapshot: its `quantity` is every unit of the SKU held. Where `unity.md` consumes, confirm.
- Unity IAP 4 reports no consume result: subtract from the pending count right after
  `ConfirmPendingPurchase`, and save.
- `OnInitialized` runs before the startup restore reaches `ProcessPurchase`. On Android, Windows,
  macOS and WebGL a consumable's receipt there is that restore: cap its pending count at the
  receipt's `quantity` (0 without `hasReceipt`). iOS has no receipt yet at that point: leave the
  counts alone.
- Disable a SKU's purchase button while a delivery of it is being validated, and until the next launch
  if one is left pending (iOS: a confirm finishes the SKU's oldest unfinished purchase). Unity IAP 4
  and the Xsolla store don't block buying it again.
- **Not covered**, besides [`unity.md`'s list](unity.md#validate-award-consume): a confirm whose
  consume fails (the units are awarded again at the next launch); iOS purchases restored at
  sign-in before the catalog loads (they arrive at the next launch); on iOS, a crash between
  `ConfirmPendingPurchase` and the save after it (the stale count withholds a later restored unit
  of that SKU). Backend granting on `order_paid` removes them; so does the Events API ledger, if
  the project uses it.

**Failure reasons from the Xsolla store:** only `PurchaseFailureReason.UserCancelled` (user closed
Pay Station: no error UI) and `PaymentDeclined` (everything else: declined payment, purchase that
failed to start, tracking timeout). Unity IAP itself can also raise `PurchasingUnavailable`,
`ExistingPurchasePending`, `ProductUnavailable`, `DuplicateTransaction`, `SignatureInvalid` and
`Unknown`. Handle them generically.

**Restore:** automatic. After initialization, unconsumed purchases and owned non-consumables are
replayed into `ProcessPurchase` like live ones, so the same path covers them. A "Restore
purchases" button (`_xsolla.RestoreTransactions(ok => …, err => …)`, items in `ProcessPurchase`)
on iOS only: on Android, Windows, macOS and WebGL it can hand over again units already delivered
this session, which no count tells from new ones. There the next launch restores.

## Pitfalls

- **Returning `Complete` from `ProcessPurchase`** makes Unity IAP finish (consume) at once, before
  validation. The docs quick-start does this for brevity. Return `Pending` and confirm in the
  validation callback. When explaining the flow, describe only Pending → validate → award →
  `ConfirmPendingPurchase`; never present the quick-start's `Complete` as an option or a default.
- **`validator.ValidatePurchase(...)` does not exist.** The method is `Validate(string, Action<bool, string>)`.
  Widget and docs snippets that call `ValidatePurchase` on the validator don't compile.
  (`ValidatePurchase` is the `XsollaStoreClient` method in the direct API.)
- **Implementing only `IStoreListener`:** `UnityPurchasing.Initialize(IStoreListener, …)` is
  obsolete. Implement `IDetailedStoreListener`, all six methods.
- **Unity IAP below 4.13 or on 5.x:** "type `XsollaPurchasingModule` could not be found". Below
  4.13, see Prerequisite above. On 5.x, use the adapter package ([`unity-iap5.md`](unity-iap5.md)).
- Shared pitfalls (int project ID, Device ID login ON, SKUs must be available virtual items,
  WebGL needs a token): see [`unity.md`](unity.md#pitfalls). Windows / macOS / WebGL need **Run In
  Background**: see [`unity.md`](unity.md#platform-notes).

## Complete example

Inventory API (the default) with client validation. `PlayerPrefs` stands in for the game's own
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
                // The check didn't run (network). Stays pending: retried here, else replayed next launch.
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
            _controller.ConfirmPendingPurchase(product); // never consumed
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

## Done when

- `com.unity.purchasing` is 4.13–4.x (4.15.1+ preferred) and `XsollaPurchasingModule` resolves.
- `OnInitialized` fires in sandbox with the declared SKUs and prices.
- A test-card purchase reaches `ProcessPurchase`, `Validate` returns `true`, the item is awarded
  once, and `ConfirmPendingPurchase` runs. The purchase is not replayed on the next launch.
- A non-consumable unlocks once, its purchase button is disabled, and its replay on the next launch
  awards nothing.
- Cancelling Pay Station gives `UserCancelled` and no error UI.
- Killing the app right after paying, then relaunching, replays the purchase once into
  `ProcessPurchase`, and it is awarded once in total.

## Sources

- https://github.com/xsolla/xsolla-sdk-unity (README "Quick Start" is the Unity IAP flow)
- https://developers.xsolla.com/sdk/unity/sdk/initialization?integration-method=with
- https://developers.xsolla.com/sdk/unity/sdk/purchase?integration-method=with
- https://developers.xsolla.com/sdk/unity/sdk/validation
- https://developers.xsolla.com/sdk/unity/quick-start (its `ProcessPurchase` returns `Complete`
  for brevity: don't follow or cite that part, see Pitfalls)
- Unity IAP 4.15 manual: https://docs.unity3d.com/Packages/com.unity.purchasing@4.15/manual/GettingStarted.html

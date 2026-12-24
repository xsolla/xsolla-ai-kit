# Unity IAP 5.x — Xsolla adapter package (SDK 3)

**Contents:** Detect first · Get the package · Requirements · Install · Wire it · Notes and
pitfalls · Done when · Sources

Use this file when the game uses **Unity IAP 5.x** (`com.unity.purchasing` 5.x: `StoreController`,
`UnityIAPServices`, `OnPurchasePending`), or the developer asks for Unity IAP 5. Unity IAP 4.x
(`IStoreListener`, `UnityPurchasing.Initialize`) → [`unity-iap.md`](unity-iap.md) instead.

Unity IAP 5.x replaced `IStoreListener` with `StoreController`. Xsolla supports it through a
**separate package, `com.xsolla.sdk.unitypurchasing.v5`**. It registers Xsolla as a Unity IAP 5
custom store, so the game keeps `FetchProducts`, `PurchaseProduct`, `OnPurchasePending` and
`ConfirmPurchase`.

Settings, configuration, sandbox, Android (EDM4U), platform notes and IDs are shared with
[`unity.md`](unity.md). Read its **Configure & initialize** section first. This file covers only
what differs.

**Keep what the developer asked for:** stay on Unity IAP (SKILL.md → Hard stops).

## Detect first

Run [`unity.md`](unity.md) → Detect first, then check:

- **The adapter `.tgz`** (Get the package → step 1). Its version sets the exact `com.xsolla.sdk`
  version (Requirements). Not in or next to the project: ask for its path in the first message,
  e.g. in Downloads (pre-release, sent by their Xsolla integration manager).
- **`com.unity.purchasing`** in `Packages/manifest.json`: 5.0.0 to below 6.0.0. Below 5.0 →
  [`unity-iap.md`](unity-iap.md); 6.0 or later: not supported, stop and tell the developer.
- **`com.xsolla.sdk` already installed:** its version must equal the adapter's. Ask before
  changing it.
- **CS0234 / CS0246 on `Xsolla.SDK.UnityPurchasing`:** the game uses the 4.x bridge
  (`XsollaPurchasingModule`) with Unity IAP 5 installed, so the module is compiled out. The fix is
  this adapter: Get the package.
- **Stores the game sells through today** (Google Play, App Store) and where each build ships:
  ask, as in `unity.md`.

## Get the package

The adapter is **pre-release**: it is not on the public GitHub repo or any registry, and only pilot
partners get it, from their Xsolla integration manager, before the integration starts. The drop
is a shared folder: `README.md` (install instructions), `CHANGELOG.md`, and one folder per version holding
`com.xsolla.sdk.unitypurchasing.v5-<version>.tgz` and `….unitypackage`. The developer is
expected to have it before asking for this integration.

1. **Look for it** (`*unitypurchasing.v5*.tgz`) in the project's `Packages/` folder (where it is
   installed from), the project root, and the folder that contains the project.
2. **Not found → ask whether they have it, and where**, in the same message as the IDs (SKILL.md →
   *Collecting the IDs*): "Do you have the Unity IAP 5 adapter `.tgz` from your Xsolla integration
   manager? If so, put it in `<project>/Packages/`, or give me its path, e.g. a Downloads folder."
   The `.tgz`, its version folder or the whole drop folder are all fine: in a drop folder, take
   the highest version unless the developer names one. A `.zip` (a folder downloaded from the
   drive comes as one): extract it into a new empty folder outside the project first.
3. **Found or given:** copy the `.tgz` into `Packages/` (copy, don't move) and [Install](#install).
   Don't use the Package Manager's **Add package from tarball**: it references the file where it
   is, outside the project and the repository. If the drop's `README.md` is there, read it:
   for versions, install steps and known issues it is newer than this file, so follow it and tell
   the developer. Its quick start grants by transaction ID: award by the rule in *Wire it*
   instead.
4. **The developer doesn't have it:** don't search the internet for it and don't write your own
   adapter. Say it comes from their Xsolla integration manager, and offer the options:
   - **use `XsollaStoreClient` now (recommended)** ([`unity.md`](unity.md)): it works with Unity
     IAP 5 still installed (the SDK compiles its Unity IAP module only for 4.x), so nothing is
     downgraded; Xsolla purchases go through `XsollaStoreClient` instead of the game's Unity IAP
     5 code;
   - use Unity IAP 4.15.1 with `XsollaPurchasingModule` ([`unity-iap.md`](unity-iap.md)): keeps
     Unity IAP code, but downgrades the package and rewrites the IAP 5 calls;
   - wait for the adapter: no working Xsolla purchases until it arrives.

   The first two change the game's code or packages: change nothing until the developer picks one
   and says yes.
5. **While they wait:** change no files and write no code. The adapter fixes the
   `com.xsolla.sdk` version, so nothing written now can be compiled. Do only:
   - draft the request for the developer to send their integration manager: Unity version,
     `com.unity.purchasing` version, target platforms, asking for the latest adapter build;
   - check the SKUs (SKILL.md → Phase 2 → *Check the SKUs*);
   - settle the Publisher Account setup: Device ID login, the restore source and its toggle;
   - collect the IDs.

   Then report what is done, and that the install resumes at step 3 once the `.tgz` is in
   `Packages/`.

The file is named `com.xsolla.sdk.unitypurchasing.v5-<version>.tgz`, or `…v5-ne-<version>.tgz`
straight from a build. Both are the same package. Keep the file name as it is. Use the
`.unitypackage` only when the Package Manager route is impossible (see Install).

## Requirements

Unity 2022.3+, `com.unity.purchasing` **5.0.0 to below 6.0.0**, and `com.xsolla.sdk` of **exactly
the adapter's version** (read it from the file name or the adapter's `package.json`). Adapter `<V>` → main SDK `#<V>`, even if a newer main SDK tag exists. Update both together.
With `com.xsolla.sdk` installed through the Package Manager, a mismatch is a compile error
("requires another `com.xsolla.sdk` version"). From a `.unitypackage` nothing checks it: import
both from the same release.

## Install

The main SDK must be in the manifest first, or adding the adapter fails with "Package `com.xsolla.sdk@<version>` cannot be found". Keep the `.tgz` in `Packages/` and
reference it with `file:` (path relative to `Packages/`):

```json
{
  "dependencies": {
    "com.xsolla.sdk": "https://github.com/xsolla/xsolla-sdk-unity.git#<VERSION>",
    "com.xsolla.sdk.unitypurchasing.v5": "file:<ADAPTER .tgz FILE NAME>",
    "com.unity.purchasing": "<GAME'S 5.x VERSION>"
  }
}
```

Keep the game's Unity IAP 5.x version; with no `com.unity.purchasing` entry the adapter brings
5.0.0. It also replaces a 4.x entry, which breaks `IStoreListener` code: on a 4.x project, add it
only once the developer has chosen to move to IAP 5. `.unitypackage` route: add `com.unity.purchasing` 5.x to the
manifest first, then import the main SDK's `.unitypackage`, then the adapter's.

- asmdef projects: reference `Unity.Purchasing`, `Xsolla.SDK.Common`, `Xsolla.SDK.Store` and
  `Xsolla.SDK.UnityPurchasing.Next` (the adapter's assembly).

## Wire it

Settings and configuration use the base types `XsollaClientSettings` /
`XsollaClientConfiguration` (`Xsolla.SDK.Common`), with the release switches from
[`unity.md`](unity.md#configure--initialize). Award rules are
[`unity.md` → Validate, award, finish](unity.md#validate-award-finish); the sample applies them
with the Inventory API (the default). `PlayerPrefs` stands in for the game's own per-player
save; with account switching, prefix every key with the player ID.

```csharp
using System;
using System.Collections.Generic;
using System.Linq;
using Newtonsoft.Json;
using UnityEngine;
using UnityEngine.Purchasing;
using Xsolla.SDK.Common;
using Xsolla.SDK.Store;
using Xsolla.SDK.UnityPurchasing;

public class Shop : MonoBehaviour
{
    const bool Sandbox = true; // false only for the live build

    public static Shop Instance { get; private set; }

    XsollaPurchasingStoreWrapper _wrapper;
    StoreController _controller;
    IXsollaPurchasingStoreExtension _xsolla;
    readonly Dictionary<string, int> _claimed = new Dictionary<string, int>(); // awarded this session, not confirmed yet
    readonly HashSet<string> _unsettled = new HashSet<string>();               // a restore of the SKU failed validation
    readonly HashSet<string> _unconfirmed = new HashSet<string>();             // an order of the SKU is not confirmed yet

    // Outside iOS, a restore leaves out the units this session already handed over and didn't confirm.
    static readonly bool RestoresSkipHandedOver = Application.platform != RuntimePlatform.IPhonePlayer;

    void Awake()
    {
        if (Instance != null) { Destroy(gameObject); return; }
        Instance = this;
        DontDestroyOnLoad(gameObject);
        Connect();
    }

    async void Connect()
    {
        var configuration = XsollaClientConfiguration.Builder.Create()
            .SetSettings(XsollaClientSettings.Builder.Create()
                .SetProjectId(<PROJECT_ID>).SetLoginId("<LOGIN_ID>")
                .SetCollapseRestoredMultiUnitPurchases(true) // a restore reports each SKU once, with every unit held
                .Build())
            .SetSandbox(Sandbox)
            .SetLogLevel(Debug.isDebugBuild ? XsollaLogLevel.Debug : XsollaLogLevel.Error)
            .SetSecretsObfuscated(true)
            .Build();

        _wrapper = XsollaPurchasingStoreWrapper.Builder.Create().SetConfiguration(configuration).Build();
        UnityIAPServices.AddNewCustomStore(_wrapper);                                   // once per app
        UnityIAPServices.AddNewExtendedPurchaseService(_wrapper.name, _wrapper.CreateExtendedPurchaseService);
        _controller = UnityIAPServices.StoreController(_wrapper.name);                  // not the default store
        _xsolla = _wrapper.Extension;

        _controller.OnStoreDisconnected += f => Debug.LogWarning($"Store not connected: {f.Message}");
        _controller.OnProductsFetched += _ => _controller.FetchPurchases();
        _controller.OnPurchasePending += OnPurchasePending;
        _controller.OnPurchaseConfirmed += OnPurchaseConfirmed;
        _controller.OnPurchaseFailed += order => Debug.Log($"Purchase failed: {order.FailureReason} {order.Details}");

        await _controller.Connect();
        if (_wrapper.GetStoreConnectionState() != ConnectionState.Connected) return;   // Connect doesn't throw
        _controller.FetchProducts(new List<ProductDefinition>
        {
            new ProductDefinition("<SKU>", ProductType.Consumable),
            new ProductDefinition("<NON_CONSUMABLE_SKU>", ProductType.NonConsumable),
        });
    }

    public bool CanBuy(string sku) =>
        _controller?.GetProductById(sku) is Product p && !_unconfirmed.Contains(sku)
        && !(p.definition.type == ProductType.NonConsumable && IsUnlocked(sku));

    public void Buy(string sku)
    {
        if (CanBuy(sku)) _controller.PurchaseProduct(sku);
    }

    // Live purchases and restores both land here.
    void OnPurchasePending(PendingOrder order)
    {
        var receipt = ReadReceipt(order.Info.Receipt);
        var isLive = receipt?.origin == XsollaStoreClientPurchasedProduct.Origin.Live;
        var skus = order.CartOrdered.Items().Select(item => item.Product.definition.id).ToList();
        _unconfirmed.UnionWith(skus); // iOS: a confirm finishes the SKU's oldest unfinished order
        if (!isLive && skus.Any(_unsettled.Contains)) { Debug.Log("Restore left for the next session"); return; }

        _xsolla.GetValidator().Validate(order.Info.Receipt, (isValid, error) =>
        {
            // Not confirmed either way; an error means the check didn't run, and the order comes back next session.
            if (!isValid)
            {
                Debug.LogWarning($"Not validated, not awarded: {error}");
                if (!isLive) _unsettled.UnionWith(skus);
                return;
            }
            Grant(order, receipt, isLive);
            _controller.ConfirmPurchase(order);
        });
    }

    // A live order adds its units; a restored one says how many units of its SKU are held beyond those handed over.
    void Grant(PendingOrder order, XsollaStoreClientPurchaseReceipt receipt, bool isLive)
    {
        foreach (var item in order.CartOrdered.Items())
        {
            var sku = item.Product.definition.id;
            if (item.Product.definition.type == ProductType.NonConsumable)
            {
                PlayerPrefs.SetInt("unlocked:" + sku, 1); // once per SKU; confirming doesn't consume it
                continue;
            }

            var quantity = QuantityOf(receipt, item);
            var pending = PlayerPrefs.GetInt("pending:" + sku, 0);
            _claimed.TryGetValue(sku, out var claimed);
            var unclaimed = RestoresSkipHandedOver ? Mathf.Max(0, pending - claimed) : pending;
            Award(sku, isLive ? quantity : Mathf.Max(0, quantity - unclaimed));
            PlayerPrefs.SetInt("pending:" + sku, isLive ? pending + quantity : pending - unclaimed + quantity);
            _claimed[sku] = claimed + quantity;
        }
        PlayerPrefs.Save(); // award and pending count in one save, before the confirm
    }

    void OnPurchaseConfirmed(Order order)
    {
        if (order is FailedOrder f) { Debug.LogWarning($"Confirm failed, kept pending: {f.FailureReason} {f.Details}"); return; }
        var receipt = ReadReceipt(order.Info.Receipt);
        foreach (var item in order.CartOrdered.Items())
        {
            var sku = item.Product.definition.id;
            _unconfirmed.Remove(sku);
            if (item.Product.definition.type != ProductType.Consumable) continue;
            var quantity = QuantityOf(receipt, item);
            PlayerPrefs.SetInt("pending:" + sku, Mathf.Max(0, PlayerPrefs.GetInt("pending:" + sku, 0) - quantity));
            _claimed.TryGetValue(sku, out var claimed);
            _claimed[sku] = Mathf.Max(0, claimed - quantity);
        }
        PlayerPrefs.Save();
    }

    // Below Unity IAP 5.1 a cart item can say 1 where the receipt holds more.
    static int QuantityOf(XsollaStoreClientPurchaseReceipt receipt, CartItem item) =>
        receipt != null && receipt.quantity > 0 ? receipt.quantity : item.Quantity;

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

    static bool IsUnlocked(string sku) => PlayerPrefs.GetInt("unlocked:" + sku, 0) == 1;

    // Adds to the player's saved state (PlayerPrefs here); saved by the caller.
    void Award(string sku, int quantity) { /* grant the items */ }
}
```

## Notes and pitfalls

- **iOS:** link-out by storefront, the external purchase token, alternative distribution and the
  simulator build (Target minimum iOS Version 15.0+ for Unity IAP 5):
  [`unity.md` → iOS: storefronts, build and simulator](unity.md#ios-storefronts-build-and-simulator).
  Keeping App Store purchases for other countries means picking the store per launch:
  `StoreController(_wrapper.name)` where Xsolla takes payments, Apple's store elsewhere (not the
  default `StoreController()` once `SetStoreAsDefault` named Xsolla's).
- Existing IAP 5 code: swap the store (`UnityIAPServices.StoreController(_wrapper.name)` instead of
  the default `UnityIAPServices.StoreController()`), add the two registrations, and add validation
  before `ConfirmPurchase`. Keep the rest.
- **One wrapper for the app.** Register it once, from the `DontDestroyOnLoad` object's guarded
  `Awake` (sample). A shop built per scene registers the store again on every reload. Register
  `CreateExtendedPurchaseService` before the first `StoreController` call, or
  `RestoreTransactions` fails.
- A failed `Connect` is final for the session; check `GetStoreConnectionState()`.
- **Declare each catalog `non_consumable` SKU as `ProductType.NonConsumable`.** The adapter skips
  the consume only for those. Grant once per SKU and disable the purchase button as in
  [`unity.md` → Validate, award, finish](unity.md#validate-award-finish). Ownership can also
  be read with `StoreController.CheckEntitlement(product)` (answer in `OnCheckEntitlement`,
  `Entitlement.Status`), but only after `FetchPurchases`: before it, a held non-consumable can
  read `Unknown`.
- **Never key grants on `Info.TransactionID`.** Award by [`unity.md` → Validate, award, finish](unity.md#validate-award-finish)
  (the sample's pending count); where it consumes, confirm. Unconfirmed purchases and owned
  non-consumables come back to `OnPurchasePending` every session. The Xsolla receipt is the
  `Payload` of `Info.Receipt`: its `orderId` keys the Events API ledger, and its `origin` (`Live`,
  `EventsRestore`, `InventoryRestore`, `Unknown`) tells a restore from a live purchase.
- Every purchase is quantity 1: a cart with several items or a higher quantity fails with
  `Unknown`. A restored order can carry several units: read them from the receipt's `quantity`
  (below Unity IAP 5.1 `item.Quantity` can say 1). Outside iOS, a restored order's quantity is
  the units held minus those handed to `OnPurchasePending` this session and not confirmed, or
  bought and not answered yet; the sample's `_claimed` count matches that. On iOS it is every unit
  held. A SKU whose restored order failed validation waits for the next session. The sample
  disables a SKU's purchase button while an order of it is unconfirmed (iOS: a confirm finishes the
  SKU's oldest unfinished order).
- Purchase args (developer payload etc.): `_xsolla.InitiatePurchase(product, XsollaStoreClientPurchaseArgs…)`;
  the result still arrives in `OnPurchasePending` / `OnPurchaseFailed`.
- Windows / macOS / WebGL need **Run In Background**: see
  [`unity.md`](unity.md#platform-notes). WebGL needs `SetAccessToken` before `Connect`.
- Unity 2022.3 + Android + Unity IAP 5.4+: dexing fails on `androidx.core` 1.15.0. Use Unity IAP
  5.3.1 or add R8 8.3.37 to a custom `baseProjectTemplate.gradle` (the adapter README has the
  snippet). Unity 6 isn't affected.
- With IAP 5 and no adapter, the main SDK's editor warns once per session that
  `XsollaPurchasingModule` is disabled. Expected only if the developer chose `XsollaStoreClient`;
  silencing it: [`unity.md` → Pitfalls](unity.md#pitfalls).
- The installed package's own `README.md` (`Packages/com.xsolla.sdk.unitypurchasing.v5`) covers
  restore, entitlements and user switching in full. Read it once installed, but award by the
  rule above, not by its "already granted transaction ID" snippet.

## Done when

Both packages resolve at the same version, `Connect` reaches `Connected`, the SKU
is fetched with its price, and a sandbox test-card purchase reaches `OnPurchasePending`, validates,
is awarded once, and `ConfirmPurchase` succeeds. A non-consumable unlocks once, its purchase button is
disabled, and its re-delivery in the next session awards nothing.

## Sources

- The adapter package's `README.md` and `CHANGELOG.md` (`Packages/com.xsolla.sdk.unitypurchasing.v5`)
- Unity IAP 5 manual: https://docs.unity3d.com/Packages/com.unity.purchasing@5.0/manual/index.html

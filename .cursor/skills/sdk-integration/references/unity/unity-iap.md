# Unity IAP 4.x — Xsolla store for `UnityEngine.Purchasing` (SDK 3)

**Contents:** Prerequisite: Unity IAP version · Wire the module · Listener: all six
`IDetailedStoreListener` methods · Pitfalls · Complete example (`unity-iap-sample.md`) · Done when ·
Sources

Use this file when the game uses **Unity IAP 4.x** (`IStoreListener` / `IDetailedStoreListener`,
`UnityPurchasing.Initialize`). Xsolla plugs in as a custom store, `XsollaPurchasingModule`, inside
`com.xsolla.sdk`, so the listener code mostly stays. Unity IAP **5.x** (`StoreController`,
`OnPurchasePending`) → [`unity-iap5.md`](unity-iap5.md) instead.

Install, settings, configuration, sandbox, Android (EDM4U), platform notes and IDs are shared with
[`unity.md`](unity.md). Read its **Install** and **Configure & initialize** sections first. This
file covers only what differs.

**Keep what the developer asked for:** stay on Unity IAP (SKILL.md → Hard stops).

**The steps by name** (SKILL.md → The one mental model): configure as in `unity.md`, plus
`XsollaPurchasingModule` → initialize `UnityPurchasing.Initialize` → load catalog
`ConfigurationBuilder.AddProduct` → purchase `InitiatePurchase` → `ProcessPurchase` → validate with
the store extension validator → award → finish `ConfirmPendingPurchase`.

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
  `DontDestroyOnLoad` object with a guard against a second instance (`unity-iap-sample.md`). A shop
  built per scene initializes again on every reload.
- **Declare each one-time unlock (limit-1 consumable or legacy `non_consumable`) as `ProductType.NonConsumable`.** The Xsolla store skips
  the consume for every SKU not declared `Consumable`. Declared `Consumable`, a "No Ads" is
  consumed on confirm.
  Grant once per SKU and disable the purchase button as in
  [`unity.md` → Validate, award, finish](unity.md#validate-award-finish).
- Pass **only** `XsollaPurchasingModule` to `ConfigurationBuilder.Instance`. Product IDs are Xsolla
  SKUs. If a product's Google Play/App Store ID differs, map it with
  `new IDs { { "<SKU>", XsollaPurchasingModule.StoreName } }`.
- Device ID sign-in and catalog fetch happen inside `UnityPurchasing.Initialize`. `OnInitialized`
  means the catalog is loaded. More products later: `controller.FetchAdditionalProducts(...)`.
- Xsolla extension, available after `OnInitialized`:
  `extensions.GetExtension<IXsollaPurchasingStoreExtension>()`:
  - `GetValidator()` → `XsollaPurchasingStoreValidator.Validate(string receipt, Action<bool, string>)`.
    The error is a **string**: `(true, null)` valid; `(false, null)` invalid (Windows/macOS/WebGL);
    `(false, error)` when the check didn't run, or on Android when the order isn't paid.
  - `RestoreTransactions(Action<bool>, Action<string>)`
  - `InitiatePurchase(Product | string productId, XsollaStoreClientPurchaseArgs)` for developer
    payload, external ID or payment method. The result still arrives in `ProcessPurchase`.
  - `TryGetProduct(Product, out XsollaStoreClientProduct)`, `TryGetProductIconUrl(Product, out string)`
  - `UpdateAccessToken(string, Action, Action<string>)`, `GetAccessToken`, `GetAppleStorefront`
- **iOS:** link-out by storefront, keeping App Store purchases for other countries (a different
  module per launch), the external purchase token, alternative distribution and the simulator
  build: [`unity.md` → iOS: storefronts, build and simulator](unity.md#ios-storefronts-build-and-simulator).

## Listener: all six `IDetailedStoreListener` methods

The sample (`unity-iap-sample.md`) implements all six. Not visible there:

- `OnInitializeFailed(InitializationFailureReason, string)`: the Xsolla store reports
  `PurchasingUnavailable` (store failed to start; the message says why) or `NoProductsAvailable`
  (no declared SKU was returned, product fetch failed, or the delayed configuration task
  (`SetDelayedConfigurationTask`) failed). The Xsolla `Debug` log has the cause. The one-argument overload is obsolete but still required.
- `PurchaseFailureDescription` lives in `UnityEngine.Purchasing.Extension`.

**Purchase:** `controller.InitiatePurchase("<SKU>")` (or `(sku, developerPayload)`). Nothing
comes back from the call. Success arrives in `ProcessPurchase`, failure in `OnPurchaseFailed`.

**Validate, award, confirm:** in `ProcessPurchase`, pass `args.purchasedProduct.receipt` (Unity IAP's
JSON receipt as is; the SDK extracts `Payload`) to `Validate` and return `Pending`.

- `success && error == null`: award, save it to disk synchronously, then
  `controller.ConfirmPendingPurchase(product)`. That consumes a consumable on the Xsolla side.
- `error != null`: the check didn't run (or, on Android, the order isn't paid). Don't award and
  don't confirm. Retry with backoff, or leave it pending: it comes back next launch.
- `!success && error == null`: invalid. Don't award, don't confirm.

**Award exactly once:** the rules are [`unity.md` → Validate, award, finish](unity.md#validate-award-finish);
never key grants on `transactionID`. In Unity IAP terms:

- The Xsolla receipt is the `Payload` of Unity IAP's receipt (`UnifiedReceipt`). Its fields
  include `orderId`, `quantity` and `origin` (`Live`, `EventsRestore`, `InventoryRestore`, `Unknown`).
  With `SetCollapseRestoredMultiUnitPurchases(true)` (sample) on the Inventory API, an
  `InventoryRestore` on Android, Windows, macOS or WebGL is a snapshot: its `quantity` is every
  unit of the SKU held. An `EventsRestore` is one order. Where `unity.md` consumes, confirm.
- Unity IAP 4 reports no consume result: subtract from the pending count right after
  `ConfirmPendingPurchase`, and save.
- `OnInitialized` runs before the startup restore reaches `ProcessPurchase`. On Android, Windows,
  macOS and WebGL a consumable's receipt there is that restore: cap its pending count at the
  receipt's `quantity` (0 without `hasReceipt`). iOS has no receipt yet at that point: leave the
  counts alone. This cap, like the sample's restore arithmetic, holds on the Inventory API only.
- Disable a SKU's purchase button while a delivery of it is being validated, and until the next launch
  if one is left pending (iOS: a confirm finishes the SKU's oldest unfinished purchase). Unity IAP 4
  and the Xsolla store don't block buying it again.
- **Not covered**, besides [`unity.md`'s list](unity.md#validate-award-finish): a confirm whose
  consume fails (the units are awarded again at the next launch); iOS purchases the native SDK restores at
  sign-in before the first catalog fetch completes (left unfinished, they block restores for that
  launch and arrive at the next); on iOS, a crash between
  `ConfirmPendingPurchase` and the save after it (the stale count withholds a later restored unit
  of that SKU). Backend granting on `order_paid` removes them; so does the Events API ledger, if
  the project uses it.

**Failure reasons from the Xsolla store:** only `PurchaseFailureReason.UserCancelled` (user closed
Pay Station: no error UI) and `PaymentDeclined` (everything else: declined payment, purchase that
failed to start, tracking timeout). Unity IAP itself can also raise `PurchasingUnavailable`,
`ExistingPurchasePending`, `ProductUnavailable`, `DuplicateTransaction`, `SignatureInvalid` and
`Unknown`. Handle them generically.

**Restore:** automatic. After initialization, unconsumed purchases are replayed into
`ProcessPurchase` like live ones, and so are owned `NonConsumable` products (on Android, only on a new
install; never on iOS once confirmed), so the same path covers them. A "Restore purchases" button
(`_xsolla.RestoreTransactions(ok => …, err => …)`, items in `ProcessPurchase`; on iOS `ok` is
always `false`, as the bridge answers an empty list: ignore it) on iOS only: on Android, Windows,
macOS and WebGL it can hand over again units already delivered this session, which no count tells
from new ones. There the next launch restores.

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

Writing the store listener: load [`unity-iap-sample.md`](unity-iap-sample.md) (Inventory API, client
validation, all six `IDetailedStoreListener` methods).

## Done when

- `com.unity.purchasing` is 4.13–4.x (4.15.1+ preferred) and `XsollaPurchasingModule` resolves.
- `OnInitialized` fires in sandbox with the declared SKUs and prices.
- A test-card purchase reaches `ProcessPurchase`, `Validate` returns `true`, the item is awarded
  once, and `ConfirmPendingPurchase` runs. The purchase is not replayed on the next launch.
- A one-time unlock unlocks once, its purchase button is disabled, and its replay on the next launch
  awards nothing.
- Cancelling Pay Station gives `UserCancelled` and no error UI.
- Killing the app right after paying, then relaunching, replays the purchase once into
  `ProcessPurchase`, and it is awarded once in total.

## Sources

Checked against the SDK source: Unity SDK 3.1.28, Android SDK 3.1.11 and iOS SDK 3.16.0 · December 2026.

- https://github.com/xsolla/xsolla-sdk-unity (README "Quick Start" is the Unity IAP flow)
- https://developers.xsolla.com/sdk/unity/sdk/initialization?integration-method=with
- https://developers.xsolla.com/sdk/unity/sdk/purchase?integration-method=with
- https://developers.xsolla.com/sdk/unity/sdk/validation
- https://developers.xsolla.com/sdk/unity/quick-start (its `ProcessPurchase` returns `Complete`
  for brevity: don't follow or cite that part, see Pitfalls)
- Unity IAP 4.15 manual: https://docs.unity3d.com/Packages/com.unity.purchasing@4.15/manual/GettingStarted.html

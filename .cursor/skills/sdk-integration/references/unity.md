# Unity — Xsolla SDK for Unity, direct `XsollaStoreClient` (SDK 3)

**Contents:** At a glance · Detect first · Choose the variant · Install · Configure & initialize ·
Purchase · Validate, award, consume · Restore · Errors · Platform notes · iOS: storefronts, build and
simulator · Migrating from the legacy Xsolla SDK for Unity · Pitfalls · Complete example · Done when · Sources

## At a glance

- **One UPM package, `com.xsolla.sdk`**, with two APIs: the direct `XsollaStoreClient` (this
  file) and the Unity IAP 4.x bridge `XsollaPurchasingModule` ([`unity-iap.md`](unity-iap.md)).
  Unity IAP 5.x needs a separate adapter package ([`unity-iap5.md`](unity-iap5.md)).
- **Version: always the latest release tag**, looked up at install time:
  `git ls-remote --tags --refs --sort=-v:refname https://github.com/xsolla/xsolla-sdk-unity.git | head -1`.
  Use it for `<VERSION>` below. Never go below 3.1.25: older tags break the build when Unity IAP 5
  is installed. With the Unity IAP 5 adapter, use the adapter's version instead.
- Requires **Unity 2022.3 LTS or later** (Unity 6 supported). Package dependencies (versions in its
  `package.json`): `com.unity.purchasing` 4.x and `com.unity.nuget.newtonsoft-json`.
- Platforms: **Android, iOS, Windows, macOS, WebGL**. The Editor runs the Windows/macOS
  implementation, so sandbox purchases work in Play mode.
- Payments open **Xsolla Pay Station**. Only **virtual items** (`virtual_good`) can be sold: no
  bundles, virtual currency packages or bare currency (the SDK requests in-app items only). If the
  game sells one of those, stop and tell the developer. Namespaces: `Xsolla.SDK.Common` (settings,
  configuration, `XsollaLogLevel`) and `Xsolla.SDK.Store` (client, products, errors).

## Detect first

Read the project, then ask what is open in the **first** message, with the IDs (SKILL.md →
Collecting the IDs):

- **Unity IAP in the game code**, and the `com.unity.purchasing` version: it picks the variant
  (below). Below 4.13, ask first ([`unity-iap.md`](unity-iap.md) → Prerequisite: Unity IAP
  version).
- **Which platforms the game ships on** (Android, iOS, Windows, macOS, WebGL; for Android also
  where: Google Play or elsewhere, as `android.md` → *Detect first* → Where the build ships).
  Android adds the EDM4U steps (Install) and needs Minimum API Level 24: ask before raising a
  lower one. WebGL needs the game's own sign-in token (Platform notes).
- **Each SKU's catalog type and whether it is consumable**, only when the catalog can't be read
  (SKILL.md → Phase 2 → *Check the SKUs* reads them with the Xsolla CLI or the public Store API).
- **iOS builds:** which storefronts the game ships to; whether App Store purchases (Unity IAP's
  Apple store, or another StoreKit plugin) stay for players outside the storefronts where Apple
  allows external payments, or Xsolla takes every payment; whether the developer reports external
  purchases to Apple; whether the game ships through alternative distribution (EU marketplaces or
  the web). Details: [iOS: storefronts, build and simulator](#ios-storefronts-build-and-simulator).
  In plain words: in some markets payment can open in the browser instead of inside the app
  (which markets: [`buy-button.md`](buy-button.md) → *Where link-outs are allowed*). Optional for a
  test build, skipped by default (payment opens inside the app everywhere); decide before release.
- **A legacy Xsolla SDK in `Assets/Xsolla/`**: list the features it is used for and ask whether
  to delete it ([Migrating](#migrating-from-the-legacy-xsolla-sdk-for-unity)).
- **IDs already in the project** (`XsollaSettings.asset`, constants, sample code): handle them as
  SKILL.md → Collecting the IDs and other input says: ask to confirm or replace them, and use
  only the confirmed ones. Don't delete the file they sit in without a yes; name any copy of demo
  IDs left in the project so it doesn't ship.

## Choose the variant

| Project | Use |
|---|---|
| No Unity IAP code, or new project | **this file** (`XsollaStoreClient`) |
| Already has `IStoreListener` / `IDetailedStoreListener`, `UnityPurchasing.Initialize`, Unity IAP **4.13–4.x** | [`unity-iap.md`](unity-iap.md) |
| Unity IAP **5.x** code (`StoreController`, `OnPurchasePending`), or the developer asks for Unity IAP 5 | [`unity-iap5.md`](unity-iap5.md): adapter package `com.xsolla.sdk.unitypurchasing.v5` |
| Legacy Xsolla SDK in `Assets/Xsolla/` (`com.xsolla.commerce-sdk`, `XsollaAuth` / `XsollaCatalog`, `XsollaSettings.asset`) | [Migrating from the legacy SDK](#migrating-from-the-legacy-xsolla-sdk-for-unity), then this file |
| WebGL | either variant, but you must supply an access token (see Platform notes) |

## Install

Pick one. All need the Publisher Account **Project ID** (int) and **Login ID** (UUID).

**A. Git URL (default).** Requires `git` on PATH. Window > Package Manager > **+** > *Add package
from git URL…* > `https://github.com/xsolla/xsolla-sdk-unity.git`, or edit `Packages/manifest.json`.
Pin a tag:

```json
{
  "dependencies": {
    "com.xsolla.sdk": "https://github.com/xsolla/xsolla-sdk-unity.git#<VERSION>"
  }
}
```

The Package Manager pulls both dependencies, so the package adds `com.unity.purchasing` to a
project without it: say so in the first message. If the project already has it at another
version, ask before installing (SKILL.md → Hard stops). `XsollaStoreClient` doesn't use
`com.unity.purchasing`, but it ships in the build:
- **Android:** Unity IAP adds Google Play Billing (`com.android.billingclient:billing`) and the
  `com.android.vending.BILLING` permission. Tell the developer, especially when Xsolla is meant to
  take payments outside Google Play billing.
- Its startup hooks only register with Unity Services and start Codeless IAP if the project has a
  non-empty Codeless IAP catalog with auto-initialize on. Nothing else runs until the game calls
  Unity IAP.
- `com.xsolla.sdk` depends on Unity IAP 4.15.1, which the Package Manager marks unsupported (since
  2026-06-08, seen on Unity 6.6; the label comes from Unity's package registry, not from the Xsolla SDK). That is expected and changes nothing for a game that doesn't use
  Unity IAP. Mention it once, as a fact, not a warning.

Don't switch to the `.unitypackage` to avoid this: it copies the SDK into `Assets/` and makes
updates harder.

**B. Tarball.** Download `com.xsolla.sdk-ne-<VERSION>.tgz` from
https://github.com/xsolla/xsolla-sdk-unity/releases/tag/<VERSION> → Package Manager > **+** >
*Add package from tarball…*, or keep it in the project and reference it
(`"com.xsolla.sdk": "file:com.xsolla.sdk-ne-<VERSION>.tgz"`, path relative to `Packages/`).
GitHub's "Source code (zip)" is not a UPM tarball.

**C. `.unitypackage`.** Download `com.xsolla.sdk-ne-<VERSION>.unitypackage` from the same
release → Assets > Import Package > Custom Package. It lands in `Assets/Xsolla.SDK/` and does
**not** pull dependencies: add `com.unity.nuget.newtonsoft-json` (and `com.unity.purchasing`
4.15.1+ if you use Unity IAP) yourself.

**Android dependencies (EDM4U).** The native library `com.xsolla.android:mobile`, at the version
the SDK release sets, is declared in `Editor/XsollaSDKDependencies.xml` for Google's **External
Dependency Manager** (EDM4U), which the Git URL package lacks. No *Assets > External Dependency Manager*
menu: install EDM4U from OpenUPM (a `scopedRegistries` entry for `https://package.openupm.com`
with scope `com.google.external-dependency-manager`, plus that dependency, e.g. `1.2.190`) or the
`.unitypackage` on https://github.com/googlesamples/unity-jar-resolver/releases (Git
`?path=upm` logs a deprecation warning). In **Player Settings > Publishing Settings** turn on
**Custom Main Gradle Template** (EDM4U writes the dependency into
`Assets/Plugins/Android/mainTemplate.gradle`), **Custom Gradle Properties Template** (Jetifier)
and **Custom Gradle Settings Template** (Xsolla Maven repo). Each toggle is just the file in
`Assets/Plugins/Android/`; headless, copy `mainTemplate.gradle`, `gradleTemplate.properties` and
`settingsTemplate.gradle` from `<Editor>/Data/PlaybackEngines/AndroidPlayer/Tools/GradleTemplates/`. With Android as the build target,
run **Assets > External Dependency Manager > Android Resolver > Resolve** (new project failing
with `DirectoryNotFoundException`: run **Force Resolve** once more). Headless, once the templates
exist: add a temporary editor script under `Assets/Editor/` whose static method calls
`GooglePlayServices.PlayServicesResolver.ResolveSync(true)` (when a direct call doesn't compile,
because the script can't see EDM4U's resolver assembly, find the type by name across
`AppDomain.CurrentDomain.GetAssemblies()` and invoke it through reflection), run it with
`-batchmode -nographics -quit -buildTarget Android -executeMethod <Class>.<Method> -logFile -`,
then delete the script and its `.meta`. Re-run after every SDK update.
Check with **Window > Xsolla > SDK > Dev Tools > Validate Android Dependencies**; it reads only
`mainTemplate.gradle`, so without that template it validates nothing. The validator is menu-only:
headless, check instead that `mainTemplate.gradle` has the `com.xsolla.android:mobile` line and
`settingsTemplate.gradle` the Xsolla Maven URL, and leave the menu check to the developer. Set
**Player Settings > Other Settings > Minimum API Level** to **24**+ (the native SDK needs it); never work around it
with `tools:overrideLibrary`. Without EDM4U, add the dependency and the Maven repo
`https://raw.githubusercontent.com/xsolla/xsolla-sdk-android/main` to a custom
`mainTemplate.gradle` yourself. The SDK ships its own ProGuard keep rules and Gradle fix-ups:
don't add `-keep` lines.

**iOS.** No manual steps. A post-build step adds the iOS SDK as a Swift package
(`https://github.com/xsolla/xsolla-sdk-ios`, up to the next minor of 3.15.0), so the Xcode build
needs network access to GitHub. It also adds a `CFBundleURLTypes` entry with scheme
`$(PRODUCT_BUNDLE_IDENTIFIER)` so Pay Station can return to the game. Don't remove either.

**asmdef projects:** reference `Xsolla.SDK.Common` and `Xsolla.SDK.Store`. **Done when** the
project compiles with `using Xsolla.SDK.Store;` and the **Window > Xsolla > SDK** menu exists.

## Configure & initialize

Settings come from code (below) or the asset: **Window > Xsolla > SDK > Edit Settings**, fill
Project ID / Login ID, then `var settings = XsollaStoreClientSettingsAsset.Instance().settings;`.

```csharp
var settings = XsollaStoreClientSettings.Builder.Create()
    .SetProjectId(<PROJECT_ID>)            // int, no quotes
    .SetLoginId("<LOGIN_ID>")              // UUID string
    .Build();

var configuration = XsollaStoreClientConfiguration.Builder.Create()
    .SetSettings(settings)
    .SetSandbox(Sandbox)                   // a const the developer flips for the live build
    .SetLogLevel(Debug.isDebugBuild ? XsollaLogLevel.Debug : XsollaLogLevel.Error)
    .SetSecretsObfuscated(true)            // mask tokens and receipts in SDK logs
    .Build();

_store = XsollaStoreClient.Builder.Create()
    .SetConfiguration(configuration)
    .AddProducts(new[] { "<SKU>", "<SKU_2>" })   // or .AddProduct("<SKU>") per item
    .SetOnRestore(OnPurchase)                    // purchases delivered outside PurchaseProduct
    .Build();

_store.Initialize((products, error) => { /* XsollaStoreClientProduct[] or error */ });
```

- **Split the setters across statements** (e.g. `SetOAuthClientId` only on WebGL)? Declare the
  variable as `XsollaClientSettings.Builder` (configuration: `XsollaClientConfiguration.Builder`):
  the setters return the base builder, so `var b = XsollaStoreClientSettings.Builder.Create();`
  followed by `b = b.SetLoginId(…);` doesn't compile (CS0266). `Build()` returns the same settings.
- **`Initialize` signs in and loads the catalog in one call.** Without a token it signs in by
  **device ID**. A SKU not declared via `AddProduct(s)`, or not an available virtual item, is
  missing from `products`, with no error. Load more later with
  `FetchAdditionalProducts(string[], Action<XsollaStoreClientProduct[], XsollaStoreClientError>)`.
- `XsollaStoreClientProduct`: `sku`, `title`, `description`, `iconUrl`, `currency`, `price` (long, in
  micros: divide by 1,000,000; show `formattedPrice`), `formattedPrice`, `priceWithDiscount` /
  `formattedPriceWithDiscount`, `priceWithoutDiscount` / `formattedPriceWithoutDiscount` (micros
  too), `discountPercentage`.
- Own Xsolla Login token instead of device ID: `.SetAccessToken("<token>")`. If the token comes
  later, `.SetDelayedConfigurationTask(Task<XsollaClientConfiguration.OnDelayedConfiguration>)`; the
  task returns a delegate that rebuilds the configuration with
  `XsollaStoreClientConfiguration.Builder.Update(cfg).SetAccessToken(t).Build()`. To swap the token
  at runtime: `_store.UpdateAccessToken(token, Action<XsollaStoreClientError>)`. `ConsumeProduct`
  consumes by SKU under whichever token is current: finish the previous player's consumes before
  swapping, never after.
- Defaults: sandbox **off**, log level `None`, token masking **off**. Sandbox gets its own flag,
  not `Debug.isDebugBuild`: a release candidate is tested in sandbox until the developer goes live.
- Other setters: configuration `SetUserId`, `SetLocale` (Android: also sets the country and
  currency); settings `SetOAuthClientId(int)`,
  `SetWebViewType(XsollaClientSettings.WebViewType.…)`,
  `SetWebhooksMode(XsollaClientSettings.WebhooksMode.EventsApi)` (Restore),
  `SetLocalPurchasesRestore(bool)` (Validate, award, consume).
- **One client for the whole app.** Build and `Initialize` it once, on a `DontDestroyOnLoad`
  object guarded against a second instance (Complete example). A shop built per scene adds a
  client on every reload, and both deliver restores: double awards. Don't call
  `_store.Deinitialize(…)` in `OnDestroy`: an open purchase then fails with `Aborted`, as on a
  second `Initialize`. Deinitialize only when the player signs out or switches account.

## Purchase

- `_store.PurchaseProduct("<SKU>", (purchase, error) => …)` opens Pay Station. The result
  arrives in the callback, **once**.
- Overloads take a developer payload or `XsollaStoreClientPurchaseArgs`
  (`XsollaStoreClientPurchaseArgs.Builder.Create()…Build()`). Use them only if the game needs one.
- `XsollaStoreClientPurchasedProduct`: `sku`, `orderId` (long), `invoiceId`, `transactionId`,
  `receipt`, `quantity`, `purchaseTimeMillis`, `status` (`Unknown, New, Paid, Done, Canceled,
  Restored, RestoredByEvent, Free`), `developerPayload`, `origin` (`Unknown, Live, EventsRestore,
  InventoryRestore`). `ToReceipt()` gives the validation receipt.

## Validate, award, consume

Validate, then award, then consume. **Never award before `isValid == true`.**

```csharp
_store.ValidatePurchase(purchase.ToReceipt(), (isValid, error) => { ... });            // Action<bool, XsollaStoreClientError>
_store.ConsumeProduct(purchase.sku, purchase.quantity, purchase.transactionId, err => { ... }); // Action<XsollaStoreClientError>
```

- `isValid == false` with an `error`: the check didn't run (network). Don't award or consume. Retry
  with backoff, or leave it: the unconsumed purchase comes back through `OnRestore` on the next launch.
- One purchase is `quantity` units of `sku`. Save the award to disk **before** consuming
  (`PlayerPrefs.Save()` or a flushed file, not on quit or a timer): a consumed purchase never
  comes back, so an award lost in a crash is lost for good. If the game's wallet saves by itself
  (`AddCoins` → `Save`), add a variant that credits without saving, so award and bookkeeping land
  in one save.

**One-time unlocks** ("No Ads": a consumable item with a purchase limit of 1 per player, or a
legacy catalog `non_consumable`; new items can't be non-consumable): never consume them, except on
iOS. There `ConsumeProduct` is what finishes the native transaction, so call it for every unlock: an
unfinished one makes the native SDK refuse every restore for the rest of that launch, and a limit-1
one comes back on every launch. For a limit-1 consumable that consumes it on the server, so the
game's save is then its only record; a legacy `non_consumable` is only finished. Grant **once per SKU** from a saved set of unlocked SKUs: on Android, Windows, macOS and
WebGL a held one comes back on every restore, under a new ID, and unlocks nothing new. **iOS
restores consumables only**: a limit-1 unlock comes back until it is consumed, but under the
Inventory API a legacy `non_consumable` never comes back, so the
game's save is its only record on the device (under the Events API an unfinished one comes back
once). The SDK doesn't refuse a second purchase of a
held item, so disable its purchase button while unlocked. Nothing on the purchase says whether it is
consumable: the game names those SKUs itself.

**Consumables: award exactly once.** A purchase can be delivered twice: live, then through
`OnRestore` after a crash or a failed consume. Recognising the repeat depends on the restore
source (asked up front, SKILL.md):

- **Inventory API (default):** restored IDs change every session and differ from the live
  purchase's, so **no ID is a ledger key**. Count units instead:
  - Settings `.SetCollapseRestoredMultiUnitPurchases(true)`: a restore then reports each SKU
    **once**, its `quantity` being every unconsumed unit the player holds (H). The default `false`
    splits H into one-unit purchases. iOS ignores the flag and always reports H.
  - Keep a saved **pending** count per SKU: units awarded and not yet known to be consumed.
  - **Live** purchase (the `PurchaseProduct` callback): in **one** save award `quantity` and add
    it to pending. Consume. On success subtract it and save; on failure keep it.
  - **Restored** purchase: a snapshot "the player holds H", not a new purchase. In one save award
    `max(0, H - pending)` and set pending to H. Consume H; on success subtract H and save.
  - Android, Windows, macOS, WebGL: a snapshot is exact only if nothing of its SKU was bought,
    validated or consumed while it was read. Count only the rows of your **own**
    `RestorePurchases`, collected until its completion (one per SKU; a later row of a SKU
    replaces the earlier). Ignore every other non-`Live` row: the SDK's own restore after
    `Initialize` is covered by yours, started inside the `Initialize` callback. Restore only while
    no purchase, validation or consume is open, and disable the purchase buttons while it runs. At its
    completion, a consumable missing from it is held by nobody: pending 0. A completion reporting
    none means every row collected came from the SDK's restore: discard them. Restore again once
    idle after a purchase error or cancel (a paid purchase reported as failed comes back this way),
    after a failed consume, and in place of awarding a `Live` purchase that arrives in
    `OnRestore`.
  - iOS: restored purchases arrive on their own (Restore). Handle each as a snapshot on arrival.
    Disable a SKU's purchase button while its purchase is validated or consumed, and until the next
    launch if it failed validation: a consume finishes the oldest unfinished purchase of the SKU,
    so a new purchase would finish the restored one.
    `ConsumeProduct` reports success at once; the server consume runs later, with retries.
  - **Not covered** by client-only awarding:
    - a consume that reached the server but reported failure, then a new unit of that SKU before
      the next restore: the new unit is not awarded;
    - iOS: a server consume that fails after its retries (the units are awarded again at the
      next launch), and a restore arriving while a server consume of that SKU is still running
      (awarded again);
    - Android, Windows, macOS, WebGL: the SDK's own restore after `Initialize` answering after
      your first restore completed, inside a later one of yours (a SKU consumed since is awarded
      again). Its answer carries no identity. On Android it normally shares your first restore's
      read; on Windows, macOS and WebGL it is a separate request that a token refresh can delay;
    - the same player on two devices at once: one device's restore counts units the other has
      awarded and not consumed yet;
    - Unity IAP 4: see [`unity-iap.md`](unity-iap.md#listener-all-six-idetailedstorelistener-methods).

    Granting on the backend (below) removes all of these. The Events API ledger removes all but
    the two-device case, if the project uses the Events API.
- **Events API:** a saved ledger keyed on **(`orderId`, `sku`)**, saved with the award. Award only
  what isn't in it; consume every delivered purchase ([`validation-and-restore.md`](validation-and-restore.md)
  → Award exactly once). Exact on every platform, iOS included.

**The ledger belongs to the player.** The pending counts, the (`orderId`, `sku`) ledger and the
unlocked set are per player: keep them in the player's save, or prefix every key with the player
ID (`pending:<playerId>:<sku>`). Kept per device, they break when the game switches accounts: one
player's pending units make another's restored purchase look already awarded, and a
non-consumable shows as unlocked for every player on the device.

**Backend grants on `order_paid`** (recommended for anything valuable; client validation can be
bypassed, → `webhooks-impl`): the client validates for UI only and never awards. Usually with
`SetLocalPurchasesRestore(false)`: the client then never restores, and its consumes succeed
without reaching the server, so the backend must also consume (settle this with Xsolla). Without
it, the client consumes what it is handed, but still doesn't award.

## Restore

- `SetOnRestore(Action<XsollaStoreClientPurchasedProduct, XsollaStoreClientError>)` receives every
  purchase that did not come through a `PurchaseProduct` callback:
  - Android, Windows, macOS, WebGL: the SDK's own restore right after `Initialize` answers, and
    every `RestorePurchases`
  - iOS: the native SDK's restore, once per launch after sign-in (again after some deep-link
    purchases)
  - a Windows/macOS/WebGL purchase that completed after its tracking timed out (`origin` `Live`)
- It is also called with `(null, error)` when the SDK's own restore fails. Check the error first.
- A restore returns everything the player holds in the project, including SKUs this game doesn't
  sell (sold by another client or the Web Shop). Skip those: never award or consume them. iOS: a
  skipped purchase stays unfinished, and while one is unfinished the native SDK refuses every
  restore for the rest of that launch (`RestorePurchases` fails, Events polling stops). New
  purchases still work. Tell the developer when the project sells items the game doesn't.
- `_store.RestorePurchases((anyRestored, error) => …)` hands its purchases to `OnRestore`, all of
  them, then calls the completion; the bool only says whether there were any. iOS: the completion
  always reports none, any purchases arrive in `OnRestore`, and the call fails while a restored
  purchase is unfinished or a purchase is open.
- What a restored purchase means, and when to restore: Validate, award, consume. A
  player-facing "Restore" button runs that same restore.
- `origin` tells `Live` from `EventsRestore` / `InventoryRestore`. Use it for UI (skip "thank
  you" on a restore), never alone to skip the award.
- **Events API:** settings `SetWebhooksMode(XsollaClientSettings.WebhooksMode.EventsApi)` **and**
  **Use API** in Publisher Account (Project settings > Integration settings); with only the client
  side, restores come back empty. Turning it on disables the project's webhooks. Opt-in
  only, never the default: use it only after the developer turned the toggle on and one
  interrupted sandbox purchase came back through it (Decision rule), and a live game switching
  from the Inventory API replays its whole history: both in
  [`validation-and-restore.md`](validation-and-restore.md).

## Errors

`XsollaStoreClientError`: `code` (`XsollaStoreClientPurchaseErrorCode`), `message`, plus
`statusCode` / `errorCode` / `errorMessage` when an Xsolla API response failed. `ToString()`
prints all but `errorMessage`.

| `XsollaStoreClientPurchaseErrorCode` | Meaning / action |
|---|---|
| `None` (0) | no error |
| `Internal` (1) | SDK-side failure. Log it and retry later |
| `Unknown` (2) | everything unclassified, including most `Initialize` failures. Device ID login off reports `Unknown` too, on Windows/macOS with `errorCode` 0: `003-054` ("Authentication via device disabled") appears only in `message`. Check Device ID login and the Login ID. With "Login with device ID" disabled `XsollaStoreClient.Initialize` fails on every Unity platform: on Windows/macOS Device ID is the last sign-in fallback; WebGL never uses Device ID (it needs a saved or social token); on Android the native connection succeeds and the error comes from the product fetch that `Initialize` runs |
| `Unauthorized` (3) | iOS: the login token was refused when the order was created (HTTP 401/403, after one token refresh); the purchase fails at once. In SDK 3.1.28 it is never reported on Android, Windows, macOS or WebGL: a refused or missing token ends the purchase as `Unknown` after the 10-minute tracking limit. Don't build cross-platform token handling on this code |
| `Cancelled` (4) | the user closed Pay Station. Not an error, so show no error UI |
| `Aborted` (5) | the purchase was still open at `Deinitialize` or a second `Initialize` (all platforms), or Win/Mac/WebGL tracking stopped or was replaced by a newer purchase of the same item. Not a payment failure: if the order was paid, a later restore delivers it |

The mapping differs by platform. Branch only on `Cancelled`, checking
`error?.code == XsollaStoreClientPurchaseErrorCode.Cancelled` before `error != null`, and log
`error.ToString()` for everything else.

## Platform notes

- **Android:** if you set `SetOAuthClientId`, always register `app://xlogin.<applicationId>`
  on the OAuth client (device ID sign-in, token refresh and the widget use it); add
  `https://login.xsolla.com/api/blank` too if the game uses social-token sign-in. Custom Tabs/TWA tuning: `SetWebViewType(System|Trusted)` +
  `SetAdvancedSettingsAndroid(...)`. See https://developers.xsolla.com/sdk/unity/sdk/configuration/android
- **Windows / macOS OAuth redirect:** `https://login.xsolla.com/api/blank` on the OAuth client.
  Exception: with `XsollaStoreClient`, if the game calls `SetRedirectUrl`, that URL is the OAuth
  redirect instead and must be listed on the client. `XsollaLoginClient` always uses `api/blank`.
- **iOS:** link-out by storefront, App Store purchases kept for other countries, alternative
  distribution, building and running on the simulator: next section.
- **Windows / macOS / WebGL / Editor:** turn on **Run In Background** (Player Settings >
  Resolution and Presentation), in the install step. A mobile-only game needs it too, for Play-mode
  tests in the Editor; iOS builds ignore it, and an Android build keeps running only while visible
  but unfocused (e.g. split screen), so it changes nothing while Pay Station covers the game. Pay
  Station takes the focus; with it off Unity pauses, the SDK stops tracking the order, and on WebGL a paid purchase can be reported as cancelled (the next
  restore delivers it). On Windows / macOS / Editor Pay Station opens in a browser and the SDK
  tracks the order for **10 minutes** (Events API too, unless `SetLocalPurchasesRestoreInterval`
  is set); a completion after that arrives in `OnRestore` only with the Events API on; with the Inventory API (default) at the next `Initialize` or `RestorePurchases`.
- **Editor vs device:** the Editor signs in with the computer's device ID, a different player
  from the phone's. Test restores and interrupted purchases on the device build.
- **WebGL:** **device ID sign-in is not supported**; `Initialize` fails without a token. Supply it
  at runtime from the game's own sign-in or backend via `SetAccessToken` /
  `SetDelayedConfigurationTask`; never write a token into the code. No such sign-in: tell the
  developer WebGL needs one. Pay Station opens as an in-page widget.
- **WebGL sign-in with Xsolla Login:** `XsollaLoginClient.Builder.Create().SetConfiguration(configuration).Build()`,
  then `Login` (opens the Login widget), `LoginWithPassword`, `Register` or
  `ResendConfirmationLink` (`using Xsolla.SDK.Login;`, asmdef `Xsolla.SDK.Login`). Hand the result's `accessToken` to the store (`SetAccessToken`, or
  `_store.UpdateAccessToken` later). Publisher Account steps:
  [`publisher-account.md`](publisher-account.md).
  - **When the OAuth 2.0 client ID (`SetOAuthClientId`) is needed.** On Windows, macOS and WebGL
    (`XsollaLoginClient`), `LoginWithPassword`, `Register`, `ResendConfirmationLink` and
    `RefreshToken` require it (without it the first three fail with "… requires an OAuth 2.0 client
    ID in the configuration", `RefreshToken` with "The access token refresh requires OAuth2
    authentication.");
    `ResetPassword` does not. The Windows/macOS Login widget (`Login` with no saved session)
    requires it; the WebGL Login widget does not. Device ID and social-token sign-in use OAuth only
    when a client ID is set, otherwise they work without one. On Unity Android, `LoginWithPassword`
    needs the Login ID and the OAuth client; `Register`, `ResetPassword` and `ResendConfirmationLink`
    are not supported there (they fail with "not supported on Android yet").
  - The widget opens `window.location.origin + "/xl-widget.html"`: add `<game origin>/xl-widget.html`
    to the **Login project's Callback URLs** (Publisher Account: Login project → Callback URLs), not
    to the OAuth client's redirect URIs: the WebGL widget sends no OAuth client ID. The server
    matches scheme, host and path exactly (case-sensitive) and ignores port, query, fragment and a
    trailing slash; `localhost` always passes without being listed. The build step copies `xl-widget.html` to the build output
    root only, so a build hosted under a sub-path (GamePix, itch.io, GitHub Pages project sites)
    gets a 404 unless the file is also served at the origin root. Where it can't be, sign in with
    `LoginWithPassword` instead.
  - A WebGL widget sign-in returns an access token only, no refresh token, so `RefreshToken` fails
    (the Windows/macOS widget gets one). When
    the token expires, sign the player in again and pass the new token to `UpdateAccessToken`.

## iOS: storefronts, build and simulator

The Unity SDK runs the native iOS SDK underneath, so the iOS rules in
[`ios-swift.md`](ios-swift.md) → *Regional rules / storefront* apply: facts, not legal advice, and
the developer confirms Apple's current rules per market. With device ID sign-in (no access
token) the iOS player is `identifierForVendor`: a reinstall is usually a new player (unless another
app from the same developer stays installed).

**Link-out by storefront.** Which markets allow external payment links, and the commission and
reporting rules: [`buy-button.md`](buy-button.md) → *Where link-outs are allowed*. Read the
storefront **before** building the settings, then `Initialize`:

```csharp
XsollaStoreClientInfo.GetAppleStorefront((storefront, error) =>   // Xsolla.SDK.Common
{
    // Three-letter code ("USA"); empty below iOS 15 and possibly under alternative distribution;
    // an error outside an iOS build (Editor included).
    bool external = error == null && (storefront == "USA" || storefront == "JPN" || storefront == "BRA");
    settings = XsollaClientSettings.Builder.Update(settings)
        .SetWebViewType(external ? XsollaClientSettings.WebViewType.External
                                 : XsollaClientSettings.WebViewType.Auto)
        .Build();
    // build the configuration and the client, then Initialize, here
});
```

`Builder.Update` changes the settings object itself. With settings from
`XsollaStoreClientSettingsAsset`, that is the asset: in the Editor the call always errors, so
`Auto` would be written into it. Set the field on settings built in code, or copy the asset's first.

`External` opens Pay Station in the browser (the native SDK's `openExternalBrowser`); `Auto`
keeps it in the app. Add EU codes only if the developer links out there. JP, BR and EU also need
an Apple entitlement and reporting external purchases to Apple from the developer's server
(https://developers.xsolla.com/sdk/compliance/ios); the US currently needs neither. If they report,
pass Apple's external purchase token with each purchase (SDK 3.1.26+):
`XsollaStoreClientPurchaseArgs.Builder.Create().SetExternalTransactionToken(token).Build()` into
the `PurchaseProduct` overload that takes args (Unity IAP 4:
`IXsollaPurchasingStoreExtension.InitiatePurchase(product, args)`; Unity IAP 5:
`_wrapper.Extension.InitiatePurchase(product, args)`). Not with a payment-token purchase or Web
Shop mode: the purchase fails. Apple's token API (`ExternalPurchaseCustomLink`) is Swift only, so
the game needs a small native plugin to get it; that stays with the developer.

**App Store purchases for the other storefronts.** The Unity SDK always takes payments once it is
initialized; there is no switch that hands a storefront back to Apple. So a game that keeps App
Store purchases outside those countries picks the store per launch from the storefront: Unity
IAP 4 initializes with `XsollaPurchasingModule` there and with Unity's `StandardPurchasingModule`
elsewhere (one store per `UnityPurchasing.Initialize`); Unity IAP 5 uses
`StoreController(_wrapper.name)` there and Apple's store elsewhere (not the default
`StoreController()` once `SetStoreAsDefault` named Xsolla's); a `XsollaStoreClient` game initializes
Xsolla only there and keeps its existing App Store code for the rest. Don't add this split
unasked: ask "Players outside US/JP/BR(/EU): keep App Store purchases for them, or Xsolla for
everyone?" A game moving off App Store purchases entirely uses Xsolla everywhere, with the
link-out set by storefront as above. Make the first sandbox test without a storefront split.

**Alternative distribution** (EU marketplaces and web distribution, iOS 17.4+):
`XsollaStoreClientInfo.GetAppleDistributionStatus((isAlternative, error) => …)`. The storefront
can then be empty: decide the flow from this instead.

**Build for iOS and run on the simulator.**
- Build Settings > iOS > **Build** produces an Xcode project. Its post-build step adds the
  `xsolla-sdk-ios` Swift package and the URL scheme (Install), so `xcodebuild` resolves the package
  from GitHub on the first build.
- **Simulator:** Player Settings > iOS > Other Settings > **Target SDK: Simulator SDK** and, on an
  Apple Silicon Mac, **Simulator Architecture: ARM64**: an x86_64 build didn't install on the
  iOS 27 simulators we tried. Headless, in an editor build script: `PlayerSettings.iOS.sdkVersion =
  iOSSdkVersion.SimulatorSDK` and `PlayerSettings.iOS.simulatorSdkArchitecture =
  AppleMobileArchitectureSimulator.ARM64`, then `BuildPipeline.BuildPlayer` with `BuildTarget.iOS`,
  run with `-batchmode -quit -buildTarget iOS -executeMethod <Class>.<Method>`. Set the Target SDK
  back to Device SDK afterwards: it is saved in `ProjectSettings.asset`, and committed it makes
  every later build a simulator build.
- Build the export without signing: `xcodebuild -project Unity-iPhone.xcodeproj -scheme
  Unity-iPhone -configuration Debug -sdk iphonesimulator -destination 'generic/platform=iOS
  Simulator' -derivedDataPath <dir> CODE_SIGNING_ALLOWED=NO build`, or `BuildProject` through the
  Xcode MCP ([`ios-swift.md`](ios-swift.md) → *Tools*). With a `Podfile` in the export (EDM4U,
  other plugins), run `pod install` and build `Unity-iPhone.xcworkspace` instead.
- Install and run it as [`ios-swift.md`](ios-swift.md) → *Run it and make the first test payment*
  describes, including the test card and the kill-and-relaunch check. Read Unity's `Debug.Log` in
  Xcode's console (an Xcode run, or the MCP `GetConsoleOutput`); `log stream` doesn't show it.
- **UIScene on iOS 27:** an app built with the Xcode 27 SDK must use the UIScene life cycle. An
  export without it (Unity 2022.3, and Unity 6 before 6000.3) stopped at launch on iOS 27
  simulators; 6000.3 exports run. With an older Unity, test on an older simulator runtime (iOS 18)
  and tell the developer.
- **Unity IAP 5** needs iOS 15.0+ (it dropped StoreKit 1): set Player Settings > iOS > **Target
  minimum iOS Version** to 15.0 or later.
- Device builds need the developer's signing team (Player Settings > iOS > Signing Team ID, or in
  Xcode). Test restores and interrupted purchases on a device or simulator build, not in the
  Editor (Platform notes).

## Migrating from the legacy Xsolla SDK for Unity

The older **Xsolla SDK for Unity** (`com.xsolla.commerce-sdk`, GitHub `xsolla/store-unity-sdk`, also called the Commerce / Store SDK,
v1–v3.x, imported into `Assets/Xsolla/`) is a **different product** from SDK 3 (`com.xsolla.sdk`):
it wraps the Login and Store REST APIs (`XsollaAuth.SignIn`, `XsollaCatalog.Purchase`,
`XsollaSettings.asset` in `Resources/`). Its version numbers overlap SDK 3's; tell them apart by
package name and namespaces (`Xsolla.Auth`, `Xsolla.Catalog`, `Xsolla.Core`).

1. **Say what will change and ask before deleting** (first message). List the legacy features the
   game uses: login UI, catalog, cart, inventory, subscriptions, game keys. SDK 3 covers sign-in
   by device ID or token, a virtual-item catalog, purchase, validation and restore; a legacy
   purchase plus `ConsumeInventoryItem` maps to `PurchaseProduct` → `ConsumeProduct`. Anything
   else (email/social login UI, spending inventory items in gameplay, game keys) needs its own
   plan. Don't drop it silently.
2. **IDs.** Read the old Project ID / Login ID from `XsollaSettings.asset` and handle them as
   SKILL.md → Collecting the IDs and other input says (demo IDs included). **Login with device
   ID** must be ON (SKILL.md → Prerequisites); legacy setups usually didn't use it.
3. **Remove the legacy SDK**, after the yes, all in one change: `Assets/Xsolla/` (+ `.meta`),
   `XsollaSettings.asset` (usually under a `Resources/` folder; find it by name), and the legacy
   code paths. Find scene and prefab references by script GUID first. Leave unrelated packages
   the legacy import added (e.g. Cinemachine) unless the developer says to remove them.
4. **Install SDK 3** and rewrite the purchase on `XsollaStoreClient` (or Unity IAP, if the game
   uses it).
5. **Existing players and the backend.** Tell the developer:
   - Legacy email / social accounts are not device-ID users. To keep their purchases and
     inventory, sign them in with their existing Xsolla Login token (`SetAccessToken`).
   - Legacy device-ID players may not get the same account: SDK 3 sends a different device name,
     and on iOS may use another sign-in route. The game's local save stays; server-side
     inventory may not follow. Check with one test player per platform before shipping.
   - Items already granted stay granted; only new purchases use the new flow.
   - Webhooks keep working, but now also receive SDK purchases: check the `order_paid` handler
     grants by SKU and is idempotent (→ `webhooks-impl`).

**Done when** no `Xsolla.Auth` / `Xsolla.Catalog` / `XsollaSettings` references remain, the project
compiles, and a sandbox purchase works with the developer's own IDs.

## Pitfalls

- **Callbacks, not coroutines or `await`.** Every call takes an `Action<…>` and returns `void`. Don't
  wrap them in `yield return`; do follow-up work inside the callback.
- **`SetProjectId` and `SetOAuthClientId` take an `int`; `SetLoginId` takes a `string`.** Quoting
  the project ID doesn't compile.
- **Own Project/Login IDs need "Login with device ID" ON** (SKILL.md → Prerequisites), or
  `Initialize` fails with an authorization error.
- **Unity IAP 5.x in the project:** `XsollaPurchasingModule` doesn't exist there. If the developer
  picks this API over the adapter, leave `com.unity.purchasing` alone unless they agree to remove
  it, and silence the editor warning with the scripting define `XSOLLA_SDK_UNITY_PURCHASING_DISABLE`
  (Player Settings > Other Settings > Scripting Define Symbols, every target platform).
- **`UnityWebRequestTexture` does not exist (CS0103) inside the SDK:** the project disabled the
  built-in module `com.unity.modules.unitywebrequesttexture`. Turn it back on.
- **Widget / old docs snippets:** `openupm add com.xsolla.sdk` and "add by name" don't work. Use
  the Install routes above.

## Complete example

Inventory API (the default) with client validation; under the Events API, the saved
(`orderId`, `sku`) ledger replaces the pending counts and the restore bookkeeping (Validate,
award, consume). `PlayerPrefs` stands in for the game's own per-player save; with account
switching, prefix every key with the player ID. Put the component on an object in the first scene,
or create it from a `[RuntimeInitializeOnLoadMethod]`. Drive each purchase button from `CanBuy`, and refresh the store UI
(balances, unlocks, buttons) from the `Changed` event.

```csharp
using System.Collections.Generic;
using UnityEngine;
using Xsolla.SDK.Common;
using Xsolla.SDK.Store;

public class XsollaShop : MonoBehaviour
{
    const bool Sandbox = true; // false only for the live build
    static readonly string[] Skus = { "<SKU>", "<NON_CONSUMABLE_SKU>" };
    static readonly HashSet<string> NonConsumables = new HashSet<string> { "<NON_CONSUMABLE_SKU>" };

    // iOS restores on its own once per launch; RestorePurchases brings nothing new there.
    static readonly bool RestoresOnRequest = Application.platform != RuntimePlatform.IPhonePlayer;

    public static XsollaShop Instance { get; private set; }

    // Raised after an award, an unlock, or a change to CanBuy.
    public event System.Action Changed;

    XsollaStoreClient _store;
    readonly HashSet<string> _loaded = new HashSet<string>();
    readonly HashSet<string> _busy = new HashSet<string>(); // SKUs being bought, validated or consumed
    readonly Dictionary<string, XsollaStoreClientPurchasedProduct> _restored = new Dictionary<string, XsollaStoreClientPurchasedProduct>();
    bool _restoring;
    bool _restoreNeeded = true;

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

        _store = XsollaStoreClient.Builder.Create()
            .SetConfiguration(configuration)
            .AddProducts(Skus)
            .SetOnRestore(OnRestore)
            .Build();

        _store.Initialize((products, error) =>
        {
            if (error != null) { Debug.LogError($"Init failed: {error}"); return; }
            foreach (var p in products) { _loaded.Add(p.sku); Debug.Log($"{p.sku}: {p.title} {p.formattedPrice}"); }
            TryRestore(); // here, so it goes out ahead of the SDK's own restore after Initialize
            Changed?.Invoke();
        });
    }

    public bool CanBuy(string sku) =>
        _loaded.Contains(sku) && !_restoring && !_busy.Contains(sku)
        && !(NonConsumables.Contains(sku) && IsUnlocked(sku));

    public void Buy(string sku)
    {
        if (!CanBuy(sku)) return;
        _busy.Add(sku);
        Changed?.Invoke();
        _store.PurchaseProduct(sku, (purchase, error) =>
        {
            if (error == null) { Settle(purchase, isSnapshot: false); return; }
            if (error.code != XsollaStoreClientPurchaseErrorCode.Cancelled) Debug.LogWarning($"Purchase failed: {error}");
            Release(sku, recheck: true); // a paid purchase reported as failed shows up in the restore
        });
    }

    void OnRestore(XsollaStoreClientPurchasedProduct purchase, XsollaStoreClientError error)
    {
        if (error != null) { Debug.LogWarning($"Restore failed: {error}"); return; }
        if (System.Array.IndexOf(Skus, purchase.sku) < 0) return; // not sold by this game: never award or consume it

        if (purchase.origin == XsollaStoreClientPurchasedProduct.Origin.Live)
        {
            // A Windows/macOS/WebGL purchase that completed after its tracking ended: the restore counts it.
            _restoreNeeded = true;
            TryRestore();
        }
        else if (_restoring)
        {
            _restored[purchase.sku] = purchase;
        }
        else if (!RestoresOnRequest)
        {
            _busy.Add(purchase.sku);
            Settle(purchase, isSnapshot: true);
        }
        // Any other restored purchase comes from the SDK's own restore after Initialize: ours covers it.
    }

    void TryRestore()
    {
        if (!RestoresOnRequest || !_restoreNeeded || _restoring || _busy.Count > 0) return;
        _restoreNeeded = false;
        _restoring = true;
        _restored.Clear();
        Changed?.Invoke();
        _store.RestorePurchases((anyRestored, error) =>
        {
            _restoring = false;
            Changed?.Invoke();
            if (error != null) { Debug.LogWarning($"Restore failed, retried later: {error}"); _restoreNeeded = true; return; }
            if (!anyRestored) _restored.Clear(); // what was collected came from the SDK's own restore

            foreach (var sku in Skus)
                if (!NonConsumables.Contains(sku) && !_restored.ContainsKey(sku)) PlayerPrefs.DeleteKey("pending:" + sku);
            PlayerPrefs.Save();

            var held = new List<XsollaStoreClientPurchasedProduct>(_restored.Values);
            foreach (var purchase in held) _busy.Add(purchase.sku);
            foreach (var purchase in held) Settle(purchase, isSnapshot: true);
            TryRestore();
        });
    }

    // A live purchase adds its units; a restored one says how many units of its SKU are held in total.
    void Settle(XsollaStoreClientPurchasedProduct purchase, bool isSnapshot)
    {
        _store.ValidatePurchase(purchase.ToReceipt(), (isValid, validationError) =>
        {
            if (!isValid)
            {
                Debug.LogWarning($"Not validated, not awarded: {validationError}");
                // iOS: left unfinished, and the next consume of the SKU would finish it: no buying it until the next launch.
                if (RestoresOnRequest) Release(purchase.sku, recheck: validationError != null);
            }
            else if (NonConsumables.Contains(purchase.sku))
            {
                if (!IsUnlocked(purchase.sku)) { PlayerPrefs.SetInt("unlocked:" + purchase.sku, 1); PlayerPrefs.Save(); }
                // iOS only: finishes the native transaction (and consumes a limit-1 unlock). Elsewhere: never.
                if (Application.platform == RuntimePlatform.IPhonePlayer)
                    _store.ConsumeProduct(purchase.sku, purchase.quantity, purchase.transactionId, _ => { });
                Release(purchase.sku, recheck: false);
            }
            else
            {
                var key = "pending:" + purchase.sku;
                var pending = PlayerPrefs.GetInt(key, 0);
                Award(purchase.sku, isSnapshot ? Mathf.Max(0, purchase.quantity - pending) : purchase.quantity);
                PlayerPrefs.SetInt(key, isSnapshot ? purchase.quantity : pending + purchase.quantity);
                PlayerPrefs.Save(); // award and pending count in one save
                _store.ConsumeProduct(purchase.sku, purchase.quantity, purchase.transactionId, consumeError =>
                {
                    if (consumeError == null)
                    {
                        PlayerPrefs.SetInt(key, PlayerPrefs.GetInt(key, 0) - purchase.quantity);
                        PlayerPrefs.Save();
                    }
                    else
                    {
                        Debug.LogWarning($"Consume failed, settled by the next restore: {consumeError}");
                    }
                    Release(purchase.sku, recheck: consumeError != null);
                });
            }
        });
    }

    void Release(string sku, bool recheck)
    {
        _busy.Remove(sku);
        _restoreNeeded |= recheck;
        TryRestore();
        Changed?.Invoke();
    }

    static bool IsUnlocked(string sku) => PlayerPrefs.GetInt("unlocked:" + sku, 0) == 1;

    // Adds to the player's saved state (PlayerPrefs here); saved by the caller.
    void Award(string sku, int quantity) { /* grant the items */ }
}
```

## Done when

- The project compiles. On Android: the EDM4U steps are done, the validator shows no errors
  (headless: the template check above, with the menu check left to the developer), Minimum API
  Level 24+.
- `Initialize` returns the declared SKUs with prices in sandbox (Editor Play mode is enough for a
  first check).
- A test-card purchase reaches the `PurchaseProduct` callback, validates `true`, awards once, and consumes without
  error. A non-consumable unlocks once, isn't consumed, and its purchase button stays disabled.
- On a device or simulator build: killing the app right after paying for a consumable, then
  relaunching, awards the purchase once, through the restore (iOS never restores a non-consumable
  under the Inventory API). iOS: the Xcode build carries the `xsolla-sdk-ios` package
  and the bundle-ID URL scheme, and a storefront split, if the developer asked for one, picks the
  right store.
- Release builds log at `Error` with token masking on (as configured above). Before going live:
  sandbox off and the developer's own Project/Login IDs.

## Sources

- Repo / package (public): https://github.com/xsolla/xsolla-sdk-unity (README, CHANGELOG, releases)
- Docs, base https://developers.xsolla.com/sdk/unity/sdk/ : `installation`,
  `installation/resolving-android-dependencies`, `configuration` (+ `/android`, `/ios`),
  `initialization`, `purchase`, `validation`, `testing`
- Events API: https://developers.xsolla.com/sdk/unity/sdk/configuration#using-xsolla-events-api-for-restoration
  (SDK side), https://developers.xsolla.com/sdk/publisher-account/webhooks#enabling-xsolla-events-api
  (Publisher Account toggle)
- https://developers.xsolla.com/sdk/publisher-account/login#enable-device-id-login-in-publisher-account
- Platform overviews: https://developers.xsolla.com/sdk/unity/mobile, `/unity/pc`, `/unity/web`

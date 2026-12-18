# Android — Xsolla Mobile SDK (SDK 3)

**Contents:** At a glance · Detect first · Migrating from Google Play Billing · Upgrading an
existing Xsolla integration · Migrating from the legacy Xsolla Android SDK · Install · Configure &
initialize · Load catalog · Purchase · Validate & finish · Restore / pending purchases · Errors ·
Pitfalls · Done when · Minimal integration (Java) · Sources

## At a glance

- **Drop-in replacement for Google Play Billing.** Same shapes: `BillingClient`,
  `BillingClientStateListener`, `QueryProductDetailsParams`, `ProductDetails`, `BillingFlowParams`,
  `Purchase`, `PurchasesUpdatedListener`, `ConsumeParams`, `BillingResult`. Payments open Xsolla
  Pay Station instead of the Play sheet.
- **Every class lives in `com.xsolla.android.mobile`.** Migrating = swap the
  `com.android.billingclient.api.*` imports, add a `Config` to the builder, rework what
  *Migrating from Google Play Billing* lists, and remove the `com.android.billingclient:billing`
  dependency unless Google Play Billing stays beside Xsolla (*Detect first* → Hybrid builds).
- Maven coordinate `com.xsolla.android:mobile`. **Version: always the latest release**, looked up at
  install time (this file pins none); see Install.
- Requirements: **minSdk 24**, a **JDK 11+** toolchain (the SDK targets SDK 34). Leave the app's
  `compileOptions` / `jvmTarget` alone unless the build fails reading SDK classes; then raise
  them to 11. No manifest edits and no ProGuard / R8 rules: the library merges in its own redirect
  activity and consumer rules.
- Package-private, so not callable: `acknowledgePurchase`, `enablePendingPurchases`,
  `queryPurchaseHistoryAsync`, `getBillingConfigAsync`, subscription offer details.

## Detect first

Read the project before writing code. Each item below either routes elsewhere or adds a question
to the one message SKILL.md → *Collecting the IDs* sends; write no code until it is answered.

- **Xsolla already in the build.** An older `com.xsolla.android:mobile`: *Upgrading an existing
  Xsolla integration*. The legacy libraries `com.xsolla.android:store`, `login`,
  `payments`, `inventory` (`XStore`, `XLogin`, `XPayments`, `XInventory`): *Migrating from the
  legacy Xsolla Android SDK*; its questions join the one message.
- **Engine exports.** An `unityLibrary/` module or `com.unity3d.player` classes: a Unity export.
  Integrate in the Unity project (SKILL.md → *Pick the platform reference*), not in the export.
  Godot, Cocos or Defold Android projects: not covered by this skill; say so and ask. libGDX:
  declare a store interface in `:core` and implement it in `:android` with this file.
- **Other billing layers.** RevenueCat, Adapty, Qonversion or similar: ask, because replacing them
  changes the developer's backend and analytics too. Offer: keep the layer for Google Play and add
  Xsolla in a separate flavor (recommended when the game also ships on Google Play), replace it
  (recommended when every build ships outside Google Play), or run both where store rules allow. Their
  package / offering IDs are not Xsolla SKUs: map each to a catalog SKU. The grant moves from the
  layer's success callback into the validated purchase listener (*Migrating* below applies).
- **Subscriptions.** `ProductType.SUBS`, `getSubscriptionOfferDetails` or `isAutoRenewing` in the
  code: the SDK doesn't sell subscriptions (`FEATURE_NOT_SUPPORTED`). Ask whether to keep Google
  Play Billing for them beside Xsolla, or drop them.
- **Where the build ships.** Ask. Google Play: its payments policy limits other billing; point to
  https://developers.xsolla.com/sdk/compliance/android and keep Xsolla in a build that follows it
  (often a separate product flavor). Whether one build is enough is the developer's call; don't
  give legal advice.
- **minSdk.** Read it in every module on the app's path: the module's `build.gradle(.kts)`, the
  version catalog, convention plugins. Below 24: ask before raising it. Never work around it with
  `tools:overrideLibrary`: the SDK is built for API 24 and up, and older devices can crash.
- **Player accounts.** Only if the game signs players in (its own backend, Xsolla Login, social):
  ask which identity purchases belong to before writing `Config`. No sign-in: Device ID, no
  question. Device ID (`forAutoJWT`) ties them
  to the device (*Device ID identity* below). `forJWT` takes a JWT the game supplies; the SDK
  source only calls it "externally generated", so use an Xsolla Login user JWT. A game with its own
  accounts gets one server-side through Login's *server custom ID* auth (`login-setup` →
  `auth-flows.md`). Pair it with `withCustomUserId` so webhooks name the game's player.
- **Restore source.** Decide it now, not after the purchase code, with the recommendation SKILL.md
  → *Collecting the IDs* gives (`validation-and-restore.md` → Decision rule): the Inventory API
  unless the developer opts into Events. Events code only once the toggle is on and one
  interrupted sandbox purchase came back through it; until then, Inventory. The sample below is
  Inventory; its Events changes are listed under it. If anything else fills the
  project's Xsolla inventory (a web shop, the legacy SDK, other platforms), read *Migrating from
  the legacy Xsolla Android SDK* → Where the player's items live first.
- **Storage.** The `Store` must survive a restart. A game that keeps its balance only in memory:
  ask to persist it first.
- **Hybrid builds.** Wherever Google Play Billing stays beside Xsolla, the two packages share
  class names (`BillingClient`, `Purchase`, `BillingResult`, …), so one file can't import both,
  not even class by class. Keep each store in its own file that imports only its own package,
  behind an app-owned interface (recommended). A file that must see both: Kotlin
  `import com.xsolla.android.mobile.BillingClient as XsollaBillingClient`; Java has no import
  aliases, so write one side's names fully qualified.
- **Flavors.** When only some builds use Xsolla, add the dependency per flavor
  (`xsollaImplementation …`; Kotlin DSL: `"xsollaImplementation"(libs.xsolla.mobile)`) in the
  module that holds the billing code, and keep the Xsolla code in that module's
  `src/<flavor>/` behind an app-owned interface. A library module needs the same flavors as the
  app (or `missingDimensionStrategy`). With one `Application` for all flavors, connect in the
  flavor's `Shop` itself (first use) rather than in `onCreate`.
- **Multi-module.** Ask which module only when there is more than one `com.android.application`
  module. Put the SDK and the `Shop` in the module the app's billing code already lives in, or
  else in that app module.

## Migrating from Google Play Billing

Swapping the imports is not enough. Rework these (also when replacing a layer such as RevenueCat):

| GPB code | Xsolla SDK |
|---|---|
| `enablePendingPurchases(…)`, `PendingPurchasesParams` | Delete: pending purchases are always on. |
| `acknowledgePurchase`, `AcknowledgePurchaseParams` | `consumeAsync` for consumables; nothing for one-time unlocks (Validate & finish → One-time unlocks). |
| `queryPurchaseHistoryAsync` | Not available. Restore with `queryPurchasesAsync` (Restore). |
| `SkuDetails`, `querySkuDetailsAsync` (GPB ≤ 4) | `ProductDetails`, `queryProductDetailsAsync`. |
| `ProductType.SUBS` | Not available (*Detect first* → Subscriptions). |
| `billing-ktx` suspend wrappers (`queryProductDetails`, …) | Not provided. Wrap callbacks yourself, with a timeout: a closed client never calls back. |
| Kotlin non-null `List<Purchase>` / `List<ProductDetails>` in callbacks | The lists are platform types and can be `null` on failure: declare them nullable. |
| Grant code keyed on the purchased package SKU | A currency package arrives as the **currency** SKU × amount; a bundle as its items. Grant on what is delivered (`getProducts().get(0)` × `getQuantity()`). Don't consume a SKU the game can't grant. |

Purchases made through Google Play stay there: see SKILL.md → *Moving off Google Play Billing*.

## Upgrading an existing Xsolla integration

The game already depends on `com.xsolla.android:mobile`. 2.x was this SDK's alpha series (same
package; the public Maven repo lists only 3.x, so a 2.x build came from elsewhere), and 3.0.0
ended it with no breaking changes. Raise it to the latest release (Install; an old build may lack
the Maven repo), read `CHANGELOG.md` in the SDK repo from the installed version up, and check the
code against each step it crosses. Tell the developer what changed before upgrading across one.

| Upgrading past | Check |
|---|---|
| 2.1.17-alpha | `setCustomPayload` → `setDeveloperPayload` and `setExternalId` → `setExternalTransactionId`, both moved from `ProductDetailsParams` to `BillingFlowParams`. Removed: `setOfferToken`, `setIsOfferPersonalized`, `getSubscriptionOfferDetails`, `PricingPhases`, `RecurrenceMode`. |
| 3.0.27 | `PendingOrderStatusQueryRetryProfileOverride` moved from `Common.Payments` to `RetryPolicies`: old config stops compiling. |
| 3.0.46 | No longer brings in `com.xsolla.android:store` / `inventory`: code importing them declares them itself. |
| 3.0.47 / 3.0.49 | Bundles are products (`BUNDLE`), and a bundle purchase arrives as its content items: grant code keyed on the bundle SKU grants nothing. Buying a bare `VIRTUAL_CURRENCY` SKU fails (`ITEM_UNAVAILABLE`). |
| 3.0.51 | An `INAPP` restore query no longer returns currency: add the `VIRTUAL_CURRENCY` query (Restore). |
| 3.0.55 / 3.0.59 | Inventory-restored IDs stay the same across queries (they change once when updating across 3.0.59), and `validateAsync` accepts restored purchases (before 3.0.59 it failed, so a restore was never granted). A ledger keyed on restored IDs must move to *Granting exactly once*. |
| 3.0.56 | `XsollaEvent.Payment.toPurchases()` / `OrderPaid.toPurchases()` are internal. Events API live purchases report `LIVE`. |
| 3.1.0 | No longer brings in the Xsolla Login SDK. Code importing `com.xsolla.android.login.*` declares it itself, and this SDK takes over its saved session (*Migrating from the legacy…* → Drop `XLogin`). |
| 3.1.0 / 3.1.2 | An Inventory API consume that fails after the request was sent is not resent and reports non-recoverable: *Granting exactly once* step 4. |
| 3.1.1 | Release builds no longer mask tokens in logs by default: add `withSecretsObfuscated(true)`. |

Then re-check the purchase path against *Done when* (SKILL.md → *Fixing an existing integration*).

## Migrating from the legacy Xsolla Android SDK

In the legacy flow the player is an Xsolla Login user, Pay Station opens from a Store order's
payment token, and the items land in that user's **Xsolla inventory**, which the game reads and
spends through `XInventory`. This SDK replaces all four libraries:

| Legacy | This SDK |
|---|---|
| `XLogin` sign-in, `XLogin.token` | `Config` with `forJWT` (same Login user) or `forAutoJWT` (a new device player) |
| `XStore.getVirtualItems`, `getVirtualCurrencyPackage`, … | `queryProductDetailsAsync` |
| `XStore.createOrder…` + `XPayments` intent + `Result.fromResultIntent` | `launchBillingFlow` → `onPurchasesUpdated` |
| `XStore.getOrderStatus` / order tracking | `validateAsync` |
| `XInventory.getInventory` / `getVirtualBalance` | `queryPurchasesAsync` (`INAPP` / `VIRTUAL_CURRENCY`) |
| `XInventory.consumeItem` | `consumeAsync` |

Ask in the one message, before any code:

- **Where the player's items live.** Under the Inventory API the restore query returns the user's
  inventory items for platform `android_standalone`, except time-limited ones (currency only from
  the `VIRTUAL_CURRENCY` query), and the sample grants and consumes all of it. Whether legacy
  purchases show up depends on how the project keeps inventory: check one legacy account in
  sandbox first. If the game spends from the Xsolla inventory, or a web shop or other platform
  shares it, keep it as the source of truth (recommended): show holdings from
  `queryPurchasesAsync`, never grant locally, and `consumeAsync` only where the game called
  `consumeItem` before. Moving holdings into local storage (the sample's model) empties the Xsolla
  inventory: only with the developer's yes.
- **Which player.** Keep legacy players on the same Login user: `forJWT` with the token the game
  already gets from Xsolla Login, renewed through `JWTRefresher.update` (the SDK passes it on
  unchecked; read from the source, not tested). `forAutoJWT` is a new device player with an empty
  inventory (a game that used `XLogin.authenticateViaDeviceId` may map to the same user; unverified).
- **Backend.** A backend that matches legacy integer order IDs from `createOrder…` must match the
  webhook's order instead.

Then:

- **Move every Pay Station launch at once.** This SDK routes `app://xpayment.<applicationId>` to
  its own activity, which forwards only its own flows, and removes the intent filter of the legacy
  `ActivityPayStationRedirect`: an `XPayments` flow left behind loses its return to the game. This
  SDK also raises the shared `com.xsolla.android:payments` library to its own version.
- **Drop `XLogin` if you can.** From 3.1.0 this SDK moves the Login SDK's saved session into its
  own storage, discards a saved device-ID session, clears it on its `signOut`, and both claim
  `app://xlogin.<applicationId>` (Android shows a chooser). Keeping the Login SDK means declaring
  it yourself.
- The legacy libraries came from Maven Central; this SDK also needs its own Maven repo (Install).
  Remove the legacy dependencies and their keep rules only after the developer's yes. Legacy
  `XPayments` defaults to sandbox on: check what the shipped build used before comparing results.

## Install

`settings.gradle` / `settings.gradle.kts`:

```groovy
dependencyResolutionManagement {
    repositories {
        google()
        mavenCentral()
        maven { url "https://raw.githubusercontent.com/xsolla/xsolla-sdk-android/main" }            // Groovy
        // maven { url = uri("https://raw.githubusercontent.com/xsolla/xsolla-sdk-android/main") } // Kotlin DSL
    }
}
```

Module `build.gradle` / `build.gradle.kts`:

```groovy
implementation "com.xsolla.android:mobile:<VERSION>"      // Groovy
implementation("com.xsolla.android:mobile:<VERSION>")     // Kotlin DSL
```

`<VERSION>` is the `<release>` value of
https://raw.githubusercontent.com/xsolla/xsolla-sdk-android/main/com/xsolla/android/mobile/maven-metadata.xml
(the Maven repo above). Look it up at install time; don't copy a number from older snippets. The
SDK isn't on Maven Central: the `maven` line is required. Add it next to the project's
existing `google()` line: in older projects that is the root `build.gradle`
(`allprojects { repositories { … } }`).

Version catalog (`gradle/libs.versions.toml`) in use: add the entry there and reference it.

```toml
[versions]
xsolla-mobile = "<VERSION>"
[libraries]
xsolla-mobile = { module = "com.xsolla.android:mobile", version.ref = "xsolla-mobile" }
```

then `implementation(libs.xsolla.mobile)`. Sync with `./gradlew` (`gradlew.bat` on Windows). No
JDK on the PATH: Android Studio's bundled one (`jbr/`) works as `JAVA_HOME`.

## Configure & initialize

`Config` takes four parts: `Common`, `Integration`, `Payments`, `Analytics`.

```java
Config config = new Config(
    Config.Common.getDefault().withSandboxEnabled(true),   // sandbox ON for all testing
    Config.Integration.forXsolla(
        Config.Integration.Xsolla.Authentication.forAutoJWT(
            ProjectId.parse(<PROJECT_ID>).getRightOrThrow(),        // int, no quotes
            LoginUuid.parse("<LOGIN_ID>").getRightOrThrow()         // UUID string
        )
    ),
    Config.Payments.getDefault(),
    Config.Analytics.getDefault()
);
```

**Kotlin:** `Common`, `Payments`, `Analytics` are nested in `ConfigWithoutIntegration`, the Java
superclass of `Config`, and Kotlin doesn't inherit nested classes: write
`ConfigWithoutIntegration.Common.getDefault()` (same for `Payments`, `Analytics`).
`Config.Integration…` works in both.

Authentication options (`Config.Integration.Xsolla.Authentication.*`):

| Factory | Use when |
|---|---|
| `forAutoJWT(projectId, loginUuid)` | Default. SDK logs the player in by device ID (`NATIVE_DEVICE_ID`). Needs **Login with device ID ON** in Publisher Account. |
| `forAutoJWT(projectId, loginUuid, Config.Integration.Xsolla.Authentication.ForAutoJWT.DeviceIdGenerationMethod.RANDOM_UUID, false)` | Throwaway identity per auth (tests only; purchases can't be restored). 4th arg `forceLogoutExistingJWTs`. |
| `forJWT(projectId, JWT.parse(token).getRightOrThrow())` | Game backend / Xsolla Login already issues a user JWT. Add a `JWTRefresher` as 3rd arg and call `refresher.update(JWT.parse(newToken).getRightOrThrow())` when it rotates. |
| `forOAuth2(projectId, loginUuid, OAuth2ClientId.parse(<int>).getRightOrThrow())` | Xsolla Login OAuth2 client. |
| `forSocial(projectId, loginUuid, LoginUtils.SocialProvider.GOOGLE, accessToken)` | Player signed in with a social provider; pass its access token. |

A game that needs a sign-in screen but has none can use the SDK's `LoginXsollaWidget`; how its
result feeds `Config` isn't covered here (SKILL.md → *Look it up*).

**Device ID identity.** `NATIVE_DEVICE_ID` is Android's `ANDROID_ID`, which differs per device and
per app signing key and changes on a factory reset. With `forAutoJWT` the Xsolla player is
therefore tied to that device: unconsumed purchases and inventory don't follow the player to a
new device, a reset, or a build signed with another key (debug vs release). If the game has
accounts, use `forJWT` / `forOAuth2` / `forSocial` so the purchases follow the account; otherwise
tell the developer about this limit. `RANDOM_UUID` makes a new player on every sign-in. The
reverse holds too: apps signed with the same key on one device are the **same** player, and every
debug build on a machine shares `~/.android/debug.keystore`. A new test app on a project another
app already uses (e.g. Xsolla's demo projects) therefore receives that app's unconsumed purchases
on its first restore, and the sample grants and consumes them. Test on the developer's own
project, or sign the test build with its own key.

Useful `Common` switches: `withLogLevel(LogLevel.DEBUG)` and `withDebugEnabled(true)` in debug
builds only; `withSecretsObfuscated(true)` (masks tokens in log lines; off by default) in every
release build from the start; `withDeferredAuthenticationEnabled` (default `true`: sign-in waits
until first needed). Drive them from one flag in one place: the sample reads
`ApplicationInfo.FLAG_DEBUGGABLE`, which needs nothing in Gradle (`BuildConfig` is off by default
on AGP 8). Masking misses some values (the Pay Station token shows at `DEBUG`), and
`getDebugMessage()` can contain purchase tokens: keep both out of release logs. `LogLevel`:
`VERBOSE`, `DEBUG`, `INFO`, `WARN`, `ERROR` (default; there is no `NONE`).

Pay Station options are set in code: `Common.withLocaleOverride(LocaleInfo)` sets the language and
also the country and currency of prices and orders; `Payments.withTheme(…)`;
`Payments.withRedirectUrl(…)` / `withRedirectCondition(Integer)` / `withRedirectTimeoutSecs(Integer)`
for the return to the game; per purchase, `BillingFlowParams.Builder.setForcePaymentMethodId(Integer)`
preselects a payment method.

Build and connect (full code in the sample below):
`BillingClient.newBuilder(context).setListener(purchasesUpdatedListener).setConfig(config).build()`,
then `startConnection(BillingClientStateListener)`. Query/buy only after `onBillingSetupFinished`
reports `isSuccessful()`. `isReady()` is true only in `ConnectionState.CONNECTED`.

- **One client for the whole app**, held by an app-scoped object (the `Application`, or a
  singleton built with the application context), never by an Activity. `endConnection()` drops
  every result still in flight without calling back: a purchase, validate or consume that
  finishes after it is neither granted nor consumed. So never call `endConnection()` in
  `onDestroy`; call it only when the player switches accounts (`forJWT` / `forOAuth2` /
  `forSocial`), then build a new client with the new authentication.
- **A failed setup has already closed the client.** If `onBillingSetupFinished` is not OK, build a
  new client to retry (Errors → `SERVICE_DISCONNECTED`). The Xsolla client never calls
  `onBillingServiceDisconnected`; keep the override empty.
- **Threads.** Every listener is called on the main thread, so keep the work in it short.
  `build()` waits on the calling thread for the client. With `forXsolla` the client is ready at
  once, so the main thread is fine; with `Config.Integration.Auto` / Google Play it can wait up
  to 30 s: call it off the main thread there, or use `buildAsync(listener)`, whose listener is
  **not** called on the main thread. `build()` throws `IllegalArgumentException` when the client
  can't be created (missing listener or config, timeout): catch it.
- Setup succeeds before sign-in: with deferred authentication (the default), a sign-in problem
  such as Device ID login being off shows up as an `ERROR` on the **first query**, not in
  `onBillingSetupFinished`. Surface query failures; don't just leave the store empty.

## Load catalog

```java
QueryProductDetailsParams params = QueryProductDetailsParams.newBuilder()
    .setProductList(Arrays.asList(
        QueryProductDetailsParams.Product.newBuilder()
            .setProductId("<SKU>").setProductType(BillingClient.ProductType.INAPP).build()))
    .build();
billingClient.queryProductDetailsAsync(params, (r, list) -> {
    if (r.isSuccessful() && list != null) { /* cache List<ProductDetails> */ }
});
```

- Request each SKU with the `ProductType` of its catalog type:

  | Catalog `type` | `ProductType` |
  |---|---|
  | `virtual_good` | `INAPP` |
  | `bundle` (virtual currency packages are bundles) | `BUNDLE` |
  | `virtual_currency` | `VIRTUAL_CURRENCY`: shows the item, but it can't be bought |
  | anything else (e.g. `game_key`) | none: the SDK doesn't sell it |

  **One query per `ProductType`**: `QueryProductDetailsParams.Builder.build()` throws
  `IllegalArgumentException` when the list mixes types, so query `INAPP` and `BUNDLE` SKUs
  separately. To request everything as `INAPP`, set
  `Common.withAllowBundlesAsInApp(true)` (and `withAllowVirtualCurrencyAsInApp(true)`); `getProductType()` still reports the real type.
- By default a SKU that is missing, unavailable or requested with the wrong type is dropped from
  `list` with only a log warning. Compare requested vs returned. When none resolves, the result
  is `ITEM_UNAVAILABLE` with a null list. `Common.withSkipNonExistentProductsOnQuery(false)` fails
  the whole query with `ITEM_UNAVAILABLE` instead.
- Display: `getTitle()`, `getOneTimePurchaseOfferDetails().getFormattedPrice()` (null-check the
  offer details).
- Sell virtual currency through a **virtual currency package** (a `BUNDLE`). Buying a bare
  `VIRTUAL_CURRENCY` SKU returns `ITEM_UNAVAILABLE`.

## Purchase

```java
BillingFlowParams flow = BillingFlowParams.newBuilder()
    .setProductDetailsParamsList(Collections.singletonList(
        BillingFlowParams.ProductDetailsParams.newBuilder()
            .setProductDetails(productDetails)   // from queryProductDetailsAsync, never hand-built
            .build()))
    .build();
BillingResult launch = billingClient.launchBillingFlow(activity, flow);  // UI thread
```

- The returned `BillingResult` only says whether the flow **launched**. The outcome (success,
  `USER_CANCELED`, error) arrives in `PurchasesUpdatedListener.onPurchasesUpdated`.
- `ProductDetailsParams.Builder.setQuantity(n)` buys n units (default 1).
- One product per `launchBillingFlow`: a list with more than one `ProductDetailsParams` returns
  `FEATURE_NOT_SUPPORTED`.
- If Android kills the game while the player pays in the browser, the return redirect does
  nothing by default. `Config.Payments.getDefault().withRedirectAppRelaunch(true)` relaunches the
  game instead; the restore query on connect then delivers the purchase.
- `BillingFlowParams.Builder.setExternalTransactionToken(String)` sends the token Google Play's
  alternative billing gives the game, only when the developer reports alternative-billing
  purchases to Google (https://developers.xsolla.com/sdk/compliance/android). The game gets the
  token from Google's Play Billing library, which it keeps as a dependency.

## Validate & finish

Never award before the purchase is validated. Pick one model:

1. **Server-side (recommended for production).** Xsolla sends a webhook to your backend; the
   backend validates by order ID and grants. The client uses `onPurchasesUpdated` for UI only.
   - Tell the backend which player paid: with `forAutoJWT` the webhook's user is the Xsolla
     device-ID user, which the backend can't map to its own account. Set
     `Config.Payments.getDefault().withCustomUserId(playerId)`; the ID comes back in the order's
     `custom_parameters.custom_user_id`. (`BillingFlowParams.Builder.setObfuscatedAccountId` is
     sent too, as `custom_oaid`.)
   - The client doesn't grant, but it still consumes each delivered purchase so it isn't
     delivered again. The Xsolla docs describe the backend consuming in this mode; confirm with
     Xsolla before relying on that and dropping the client consume.
2. **Client-side** (serverless / low-value goods): `validateAsync(ValidateParams.newBuilder()
   .setPurchaseToken(token).build(), (result, token) -> …)` checks the token with Xsolla; on
   `isSuccessful()` grant, then consume (code in the sample below). Failure → do NOT grant.
   It checks only that the order is paid. An Inventory-restored purchase (`INVENTORY_RESTORE`)
   has no order and passes without a server check.
   - If the result `isRecoverable()` (network, server), retry with backoff a few times.
   - If it still fails, leave the purchase **unconsumed**: the restore query on the next connect
     delivers it again. Never consume a purchase you didn't grant.

**What to grant.** One `Purchase` is one product: grant `getQuantity()` units of
`getProducts().get(0)`. A bundle arrives as one `Purchase` per content item, all with the **same**
order ID. A virtual currency package arrives as the currency SKU, with the amount as its quantity.
`setQuantity(n)` purchases and restored holdings also carry a quantity above 1.

**Granting exactly once.** The same purchase can be delivered more than once (live, then restored
after a crash). How to recognise a repeat depends on the restore source (Restore below):

- **Events API:** live (`LIVE`) and restored (`EVENTS_RESTORE`) purchases are built from the same
  payment event, so they carry the same IDs. Keep a ledger keyed on
  **(`getOriginalOrderId()`, SKU)**: `getOriginalOrderId()` is the Xsolla order ID and is always
  set, while `getOrderId()` is the invoice ID and is null for free items. Not the order ID alone,
  which would drop every bundle item after the first. A purchase already in the ledger isn't
  granted again, but it is still consumed. Match backend records (webhooks) on the same order ID.
- **Inventory API (the default):** a restored purchase (`INVENTORY_RESTORE`) carries IDs the SDK
  makes up per SKU and position. They differ from the live purchase's IDs and are reused after a
  consume, so they are **not** a ledger key: checking them can skip a real purchase or grant one
  twice. Instead, for every purchase:
  1. In **one** synchronous local save, grant and record the purchase token as "consume pending"
     (`SharedPreferences.commit()`, not `apply()`). Android Auto Backup (`allowBackup`) can
     restore an old save on a new install; exclude this file from backup (below).
  2. Consume. On success, delete the record.
  3. After every connect, first consume the tokens still recorded. Run the full restore query
     only once **none** is left: a recorded purchase is still held, so the query would return it
     and it would be granted twice. Whatever the query then returns was never granted: grant it
     with no ledger check. Keep the purchase buttons disabled from connect until the restore has
     answered: a purchase granted while the query reads, before its consume lands, comes back in
     the answer too, under another token, and is granted twice. After an interrupted purchase
     the consume retries (the SDK's own, then the backoff below) can hold the restore back for
     seconds to tens of seconds, which is when a player buys again.
  4. Retry a consume only while it answers `isRecoverable()`, with backoff. If it still fails,
     keep the record; until a later `connect()` (the next `onResume` or launch) clears it,
     restore only the non-consumables (never consumed, and unlocking one again does nothing), so
     their buttons know what is held, and leave consumables and currency for that later full
     restore. Keep every purchase button off until that full restore: a purchase still validating
     when it runs would come back in its answer too. A non-recoverable failure
     either provably didn't consume (a 4xx answer, a bad token, a sign-in failure) or has an
     unknown outcome; the record can't tell which, and a second consume of the same SKU would
     take another unit: delete the record. At worst, the next restore grants that item again.
  5. Two rare risks remain. If the app dies between a successful consume and deleting the
     record, the next connect consumes that token again and can take an ungranted unit of the
     SKU. A consume whose outcome is unknown (the connection dropped after the request was sent,
     or the server answered 5xx: `ERROR`, and the message says the server may have consumed it)
     deletes the record; if it didn't go through, the next restore grants the item again. Server
     granting removes both; so does the Events API, where the developer opted into it.

**Backup exclusion.** A restored record names a token of the old player's holdings, and consuming
it on the new install can take a unit the player never got. One save needs one file, so the
balance shares the excluded file and loses cloud backup and device transfer too: tell the
developer. With Device ID login the purchases don't follow to a new device anyway (*Device ID
identity*); a game that must keep balances across devices needs accounts and server granting.
If `allowBackup` is `false`, skip this. Otherwise, with the file named `xsolla_store` (merge the
lines into existing rule files instead of replacing them):

```xml
<!-- res/xml/backup_rules.xml: Android 11 and lower -->
<full-backup-content>
    <exclude domain="sharedpref" path="xsolla_store.xml" />
</full-backup-content>

<!-- res/xml/data_extraction_rules.xml: Android 12 and up -->
<data-extraction-rules>
    <cloud-backup>
        <exclude domain="sharedpref" path="xsolla_store.xml" />
    </cloud-backup>
    <device-transfer>
        <exclude domain="sharedpref" path="xsolla_store.xml" />
    </device-transfer>
</data-extraction-rules>
```

and on `<application>` in the manifest: `android:fullBackupContent="@xml/backup_rules"` and
`android:dataExtractionRules="@xml/data_extraction_rules"`. Exclude-only rules keep backing up
everything else.

**Grant, then consume every consumable.** A consumed purchase is never delivered again, so
consuming before the grant loses the item if the app dies in between. Until consumed, a purchase
comes back from `queryPurchasesAsync`. `isAcknowledged()` is always `false`.

**One-time unlocks** ("No Ads": a consumable item with a purchase limit of 1 per player, or a
legacy catalog `non_consumable`; new items can't be non-consumable): never consume them. Under the
Inventory API the restore query returns a held unlock on **every** query, so grant it **once per
SKU**: the game keeps a set of unlocked SKUs, and adding one that is already there does nothing.
The SDK doesn't refuse a second purchase of a held unlock (no `ITEM_ALREADY_OWNED`) or a consume of
one; the backend refuses the purchase (the limit) and the consume of a `non_consumable`. Disable its
purchase button while it is held and until the first restore query after connect has answered
(the sample's `held`). Nothing on `Purchase` or `ProductDetails` says whether the game consumes an
item, so the game names its unlock SKUs itself (asked in the catalog check). Time-limited items (`non_renewing_subscription`) are never
restored by the SDK: don't sell them through it.

## Restore / pending purchases

Two restoration strategies, chosen by config:

| Strategy | Enabled by | Restored data |
|---|---|---|
| **Inventory API** (default) | no `Events` config | Holdings per SKU; synthesized order IDs, `getPurchaseTime() == 0`, bundles not restorable. |
| **Events API** | `Config.Integration.forXsolla(auth).withEvents(Config.Integration.Xsolla.Events.newBuilder().build())` **and** Events API ON in Publisher Account | One record per payment, real order IDs and times. The SDK polls and pushes **only purchases this client started** into `PurchasesUpdatedListener`; it skips older ones. |

- **Run the restore query after every successful connect, in both modes.** The SDK never runs it
  for you. Without it, a purchase interrupted by a crash, a failed validation or a failed consume
  is never delivered again: `billingClient.queryPurchasesAsync(QueryPurchasesParams.newBuilder()
  .setProductType(BillingClient.ProductType.INAPP).build(), (r, purchases) -> …)`. Route what it
  returns through the **same** validate → grant → consume path as live purchases. With a backend
  that grants on webhooks, that path skips the grant: restored purchases are only consumed
  (Validate & finish → Server-side). It returns everything the player holds in the Xsolla project,
  in both modes, so also SKUs this game doesn't sell (another game, client or the Web Shop sells
  them): skip those, never grant or consume them.
- **Inventory API: query `INAPP`, then `VIRTUAL_CURRENCY`.** `INAPP` returns held items but
  skips currency; currency (bought through a package) comes back only from a `VIRTUAL_CURRENCY`
  query, which returns the balances; run it only when the game sells currency packages. Start the
  second query in the first one's callback, never at the same time: a `queryPurchasesAsync` still
  in flight is shared with the next one whatever its type, so the second would get the first
  one's result. A product details query alongside is fine. Under Events, a query returns every
  unconsumed event whatever type you pass, so one `INAPP` query is enough.
- Inventory restore quantities: a restored `VIRTUAL_CURRENCY` purchase is the player's **whole
  balance** as one purchase. Granting and consuming it moves the balance into the game's own
  storage, where the Web Shop and other games in the project no longer see it. If the game spends
  currency on Xsolla's side instead (Xsolla's inventory or store APIs), skip the `VIRTUAL_CURRENCY` query and ask the developer how currency is delivered.
  Other SKUs come back one purchase per unit below 100 units (one purchase with the full quantity
  from 100 up, or always with
  `Common.withCollapseRestoredMultiUnitPurchases(true)`). Grant `getQuantity()` either way.
  `ConsumeParams.Builder.setQuantity(n)` consumes part of a purchase under the Inventory API
  only; under Events a smaller quantity returns `FEATURE_NOT_SUPPORTED`.
- `Purchase.getOrigin()`: `LIVE`, `EVENTS_RESTORE`, `INVENTORY_RESTORE`; `isRestored()` is
  `origin != LIVE` (3.0.55+; 3.0.56 fixed Events-mode live purchases being marked as replays). Use
  it to skip "purchase complete" UI on replays, not to skip granting unconsumed items.
- `Events.Builder.withEventListener(event -> false)` observes raw **non-payment** events (payment
  events go to the SDK's purchase handling and never reach it). Returning `true`
  consumes that event on the server, so it is never delivered as a purchase: return `false`
  unless the game handled the event itself.
- Moving a live project Inventory → Events: the docs warn that it replays the event history. Read
  `validation-and-restore.md` → Migrating before switching.

## Errors

`BillingResult.getResponseCode()` (`BillingClient.BillingResponseCode`) + `getDebugMessage()`;
`isSuccessful()` is true only for `OK`.

What the Xsolla client returns (SDK 3.1.8 source):

| Code | Value | When / action |
|---|---|---|
| `OK` | 0 | Success. |
| `USER_CANCELED` | 1 | Player closed Pay Station (also `BillingFlowCanceller`), and by default a **failed payment** too (e.g. declined card). Also when the SDK gave up querying the order's status: that order may still be paid, and then the restore query delivers it. No grant, no error UI. `Config.Payments.getDefault().withQueryCancellationReasonEnabled(true)` reports failed payments as `ERROR` instead. |
| `ERROR` | 6 | Most failures: network and server errors, sign-in failures (e.g. Device ID login off, wrong Login ID), a call made before the client connected. Read `getDebugMessage()`; retry only while `isRecoverable()`. |
| `ITEM_UNAVAILABLE` | 4 | Catalog query where no SKU resolved; purchase of a bare virtual currency SKU. |
| `DEVELOPER_ERROR` | 5 | API misuse: `startConnection` while already connecting, consuming more units than the purchase carries. Fix the code. (A missing or mixed product type throws `IllegalArgumentException` at the params' `build()` instead.) |
| `ITEM_NOT_OWNED` | 8 | Only from `validateAsync`: the order isn't paid (yet). Don't grant; leave unconsumed. |
| `SERVICE_DISCONNECTED` | -1 | `launchBillingFlow` or `startConnection` on a closed client (after `endConnection()` or a failed setup). Its other async calls get **no callback**. Build a new client. |
| `FEATURE_NOT_SUPPORTED` | -2 | Google Play Billing features the Xsolla client lacks (subscriptions, purchase history, several products in one `launchBillingFlow`, …). |
| `BILLING_UNAVAILABLE` | 3 | Client creation with `Config.Integration.Auto` when no listed integration could start (then `build()` throws). Also the answer of the non-public GPB calls (acknowledge, purchase history, billing config). |

Never returned by the Xsolla client, so don't build flows on them: `ITEM_ALREADY_OWNED` (an
unconsumed purchase doesn't block buying again), `NETWORK_ERROR`, `SERVICE_UNAVAILABLE`.

`BillingResult.isRecoverable()` is true when retrying can help: `SERVICE_DISCONNECTED`, or an
error the SDK marked as transient (network, server).

## Pitfalls

- **Guard with `isReady()`** before every query, launch, validate and consume.
- **Block repeated taps.** Every `launchBillingFlow` call is its own purchase, even for the same
  product; the SDK queues the payment views. Disable buying until `onPurchasesUpdated` reports.
- **Consume in exactly one place** (the shared purchase handler). A missed consume raises no
  error: the purchase just comes back from every restore query (the only symptom), and buying the
  same SKU again still works. A second consume of the same SKU can take another owned unit.
- **Check `isSuccessful()`** (there is no `isSuccess()`), and null-check the callback lists.
- **App architecture.** Hilt: provide the `Shop` as `@Singleton`, built from
  `@ApplicationContext`. A ViewModel never holds an Activity: the UI passes it to `buy()` at tap
  time. Compose: `LocalContext.current` can be a `ContextWrapper`; unwrap it to the `Activity`
  before calling `launchBillingFlow`.

## Done when

In sandbox (`withSandboxEnabled(true)`), on a device/emulator:
1. `onBillingSetupFinished` returns `OK` and `queryProductDetailsAsync` returns every requested SKU.
2. Tapping buy opens Pay Station; paying with a test card (list: testing guide below) delivers the
   purchase to `PurchasesUpdatedListener` with `OK`.
3. The purchase validates (client `validateAsync` OK, or backend webhook received), the item is
   granted exactly once, and the purchase is consumed (`consumeAsync` OK); a non-consumable is
   unlocked once and never consumed.
4. Cancelling yields `USER_CANCELED` with no grant; relaunching the app does not re-grant.
5. Killing the app right after paying, before the grant, and relaunching it grants the item once
   through the restore query. The purchase buttons stay disabled until that restore answered.
6. `./gradlew assembleRelease` builds, with R8 on if the project uses it. Sandbox is still on, so
   this build isn't ready to ship (SKILL.md → Phase 6).

## Minimal integration (Java)

One app-wide `Shop` holds the client. In `Application.onCreate`: `Shop.init(this, store);
Shop.get().connect();`. On a purchase button: `Shop.get().buy(activity, sku)`, with the button enabled
from `canBuy(sku)`. The store screen calls `Shop.get().connect()` and sets
`setOnChanged(this::refresh)` in `onResume`, and clears it in `onPause`: `onChanged` runs after every
grant, unlock and finished purchase, so balances and buttons update without polling, and
`connect()` retries what an offline start left failed (the catalog, pending consumes, the restore);
the purchase buttons stay off until then. It follows the Inventory API rules from *Granting exactly once*; for the
Events API see the variant below it. Fill `SELLS`, `CONSUMABLES`, `NON_CONSUMABLES` and
`SELLS_CURRENCY` from the catalog check. Register the `Application` subclass with `android:name`
in the manifest. All SDK callbacks run on the main thread, so the fields need no locking.

```java
import android.app.Activity;
import android.content.Context;
import android.content.pm.ApplicationInfo;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import com.xsolla.android.mobile.*;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** The app's one billing client. Call every method on the main thread. */
public final class Shop implements PurchasesUpdatedListener {
    /** The game's persistent grant storage. */
    public interface Store {
        /** Adds the items and records {@code token} as consume-pending, in one synchronous save. */
        void grant(String sku, int quantity, String token);

        /** Unlocks a non-consumable; unlocking it again does nothing. */
        void unlock(String sku);

        /** The tokens granted but not yet consumed, from earlier sessions too. */
        List<String> pendingTokens();

        /** Removes {@code token} from the consume-pending records. */
        void clearPending(String token);
    }

    private static final String TAG = "Xsolla";

    /**
     * SKUs the store shows and sells, each with the {@code ProductType} of its catalog type.
     * <p>{@code INAPP} for a virtual good, {@code BUNDLE} for a bundle or virtual currency package.
     */
    private static final Map<String, String> SELLS = Collections.singletonMap("<SKU>", BillingClient.ProductType.INAPP);

    /**
     * SKUs the game grants and consumes, as a purchase delivers them: a bundle's items, and the currency
     * SKU of a virtual currency package (the package and bundle SKUs never arrive).
     * <p>Purchases of any SKU outside this set and {@link #NON_CONSUMABLES} are skipped: restore returns
     * everything the player holds in the project, also what another game or the Web Shop sells.
     */
    private static final Set<String> CONSUMABLES = Collections.singleton("<SKU>");

    /**
     * One-time unlock SKUs, whatever their catalog type.
     * <p>A consumable item with a purchase limit of 1, or a legacy {@code non_consumable}. They are granted
     * once per SKU and never consumed: the restore query returns them while held.
     */
    private static final Set<String> NON_CONSUMABLES = Collections.emptySet();

    /**
     * Whether the catalog sells virtual currency packages.
     * <p>Only then does restore query currency balances: a balance the game can't grant must stay unconsumed.
     */
    private static final boolean SELLS_CURRENCY = false;

    private static final int MAX_RETRIES = 3;

    private static Shop instance;

    private final Context appContext;

    private final Store store;

    /** Debug builds log at {@code DEBUG} and show debug messages; release builds don't. */
    private final boolean debuggable;

    private final Handler mainHandler = new Handler(Looper.getMainLooper());

    /** Loaded products by SKU. */
    private final Map<String, ProductDetails> products = new HashMap<>();

    @Nullable
    private BillingClient client;

    /** Refreshes the store UI after a grant, an unlock or a change to {@link #canBuy}; {@code null} for none. */
    @Nullable
    private Runnable onChanged;

    /** Set from a successful launch until the listener reports; every launch is a new purchase. */
    private boolean purchaseInFlight;

    /**
     * Purchases delivered but not yet granted, unlocked or given up on.
     * <p>{@link #canBuy} is false while any is left: the listener reports when Pay Station closes, before the
     * order is checked, so a quick second tap would otherwise pay for a second order.
     */
    private int validating;

    /**
     * Set while a restore runs: after connect, or retried by {@link #connect()}.
     * <p>{@link #canBuy} is false meanwhile: a purchase granted while the restore query reads would come
     * back in its answer and be granted twice.
     */
    private boolean restoring;

    /**
     * Whether a restore delivered the goods in this process, after every consume-pending token was cleared.
     * <p>Never queried again once set: its purchases may still be validating, and a second answer would
     * grant them twice.
     */
    private boolean goodsRestored;

    /** Whether a restore delivered the currency balances in this process; only used with {@link #SELLS_CURRENCY}. */
    private boolean currencyRestored;

    /**
     * Non-consumable SKUs the player holds on Xsolla's side, or {@code null} until the first restore returns.
     * <p>The SDK lets a held non-consumable be bought again, so {@link #buy} checks this first.
     */
    @Nullable
    private Set<String> held;

    private Shop(final Context appContext, final Store store) {
        this.appContext = appContext;
        this.store = store;
        this.debuggable = (appContext.getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0;
    }

    public static void init(final Context context, final Store store) {
        instance = new Shop(context.getApplicationContext(), store);
    }

    public static Shop get() {
        return instance;
    }

    /** Sets what runs on the main thread when balances, unlocks or purchase buttons may have changed. */
    public void setOnChanged(@Nullable final Runnable onChanged) {
        this.onChanged = onChanged;
    }

    /**
     * Connects, or, when connected, retries the restore and the catalog if they failed; safe to call at any time.
     * <p>An offline start connects, but the catalog, the pending consumes and the restore fail until a later call.
     */
    public void connect() {
        if (client != null) {
            if (client.isReady()) {
                if (!restoring && !isRestored()) {
                    restoreAfterConnect();
                }
                if (products.isEmpty()) {
                    loadProducts();
                }
            }
            return;
        }
        final Config config = new Config(
            Config.Common.getDefault()
                .withSandboxEnabled(true)                                   // off only at go-live
                .withLogLevel(debuggable ? LogLevel.DEBUG : LogLevel.ERROR)
                .withSecretsObfuscated(!debuggable),
            Config.Integration.forXsolla(Config.Integration.Xsolla.Authentication.forAutoJWT(
                ProjectId.parse(<PROJECT_ID>).getRightOrThrow(),
                LoginUuid.parse("<LOGIN_ID>").getRightOrThrow()
            )),
            Config.Payments.getDefault(),
            Config.Analytics.getDefault()
        );
        final BillingClient newClient;
        try {
            newClient = BillingClient.newBuilder(appContext)    // returns at once for forXsolla
                .setListener(this)
                .setConfig(config)
                .build();
        } catch (final IllegalArgumentException e) {
            Log.w(TAG, "build: " + e.getMessage());
            return;
        }
        client = newClient;
        newClient.startConnection(new BillingClientStateListener() {
            @Override
            public void onBillingSetupFinished(@NonNull final BillingResult result) {
                if (result.isSuccessful()) {
                    restoreAfterConnect();
                    loadProducts();
                } else {
                    warn("setup", result);
                    if (client == newClient) {
                        client = null;      // the SDK already closed it; connect() again to retry
                    }
                }
            }

            @Override
            public void onBillingServiceDisconnected() {
                // Not called by the Xsolla client.
            }
        });
    }

    /**
     * Whether {@link #buy} can open Pay Station for {@code sku} now: connected, restored in this process,
     * the product loaded, no purchase in flight or validating, and for a non-consumable, known not to be held.
     */
    public boolean canBuy(final String sku) {
        return !purchaseInFlight && validating == 0 && !restoring && isRestored() && client != null && client.isReady()
            && products.containsKey(sku) && !(NON_CONSUMABLES.contains(sku) && (held == null || held.contains(sku)));
    }

    /**
     * Opens Pay Station for {@code sku}.
     * <p>Returns {@code false} when nothing opened ({@link #canBuy} false, or the launch failed): show
     * the store as unavailable, and call {@link #connect()} again later.
     */
    public boolean buy(final Activity activity, final String sku) {
        if (client == null || !canBuy(sku)) {
            return false;
        }
        final BillingResult result = client.launchBillingFlow(activity, BillingFlowParams.newBuilder()
            .setProductDetailsParamsList(Collections.singletonList(
                BillingFlowParams.ProductDetailsParams.newBuilder().setProductDetails(products.get(sku)).build()
            ))
            .build()
        );
        if (result.isSuccessful()) {
            purchaseInFlight = true;
            changed();
        } else {
            warn("launch", result);
        }
        return purchaseInFlight;
    }

    @Override
    public void onPurchasesUpdated(@NonNull final BillingResult result, @Nullable final List<Purchase> purchases) {
        purchaseInFlight = false;
        if (result.getResponseCode() != BillingClient.BillingResponseCode.USER_CANCELED) {
            deliver("purchase", result, purchases);
        }
        changed();
    }

    private void deliver(final String step, final BillingResult result, @Nullable final List<Purchase> purchases) {
        if (result.isSuccessful() && purchases != null) {
            for (final Purchase purchase : purchases) {
                final String sku = purchase.getProducts().get(0);
                if (CONSUMABLES.contains(sku) || NON_CONSUMABLES.contains(sku)) {
                    if (held != null && NON_CONSUMABLES.contains(sku)) {
                        held.add(sku);
                    }
                    validating++;
                    validate(purchase, 0);
                } else if (debuggable) {
                    Log.d(TAG, step + ": skipped " + sku + ", not sold by this game");  // never granted or consumed
                }
            }
        } else {
            warn(step, result);
        }
    }

    /** Loads {@link #SELLS}: a query can't mix product types, so one query per type, one after another. */
    private void loadProducts() {
        final Map<String, List<QueryProductDetailsParams.Product>> byType = new HashMap<>();
        for (final Map.Entry<String, String> entry : SELLS.entrySet()) {
            byType.computeIfAbsent(entry.getValue(), type -> new ArrayList<>()).add(
                QueryProductDetailsParams.Product.newBuilder().setProductId(entry.getKey()).setProductType(entry.getValue()).build()
            );
        }
        queryProducts(new ArrayList<>(byType.values()), 0);
    }

    private void queryProducts(final List<List<QueryProductDetailsParams.Product>> batches, final int index) {
        if (client == null) {
            return;
        }
        if (index == batches.size()) {
            for (final String sku : SELLS.keySet()) {
                if (!products.containsKey(sku)) {
                    Log.w(TAG, "products: " + sku + " missing, unavailable or of another type");
                }
            }
            changed();
            return;
        }
        final QueryProductDetailsParams params = QueryProductDetailsParams.newBuilder().setProductList(batches.get(index)).build();
        client.queryProductDetailsAsync(params, (result, list) -> {
            if (result.isSuccessful() && list != null) {
                for (final ProductDetails details : list) {
                    products.put(details.getProductId(), details);
                }
            } else {
                warn("products", result);   // sign-in failures (Device ID login off) show up here first
            }
            queryProducts(batches, index + 1);
        });
    }

    /** Whether the goods and, when the game sells currency, the currency balances were restored in this process. */
    private boolean isRestored() {
        return goodsRestored && (currencyRestored || !SELLS_CURRENCY);
    }

    /** Runs the restore after connect, or the part of it that failed before: goods, then currency. */
    private void restoreAfterConnect() {
        restoring = true;
        changed();
        if (goodsRestored) {
            restoreCurrency();
        } else {
            finishPending(store.pendingTokens(), 0);
        }
    }

    /**
     * Consumes what was granted but not consumed, from earlier sessions too, then restores.
     * <p>A token still pending is still held, so a full restore before it is cleared would grant it twice:
     * when one stays pending, the restore delivers only the non-consumables until a later {@link #connect()}.
     */
    private void finishPending(final List<String> tokens, final int index) {
        if (index == tokens.size()) {
            restore(true);
        } else {
            final String token = tokens.get(index);
            consume(token, 0, () -> {
                if (store.pendingTokens().contains(token)) {
                    restore(false);
                } else {
                    finishPending(tokens, index + 1);
                }
            });
        }
    }

    /**
     * Queries goods, then currency balances; never both at once, since an in-flight query is shared.
     * <p>With {@code consumablesSettled} false (a consume-pending token is left), it delivers only the
     * non-consumables, which are never consumed and unlock once, and skips the currency query: consumables
     * and currency wait for a later {@link #connect()}. {@link #held} is filled either way.
     */
    private void restore(final boolean consumablesSettled) {
        if (client == null) {
            return;
        }
        client.queryPurchasesAsync(
            QueryPurchasesParams.newBuilder().setProductType(BillingClient.ProductType.INAPP).build(),
            (goodsResult, goods) -> {
                if (goodsResult.isSuccessful()) {
                    held = new HashSet<>();
                    goodsRestored = consumablesSettled;
                }
                final List<Purchase> delivered = new ArrayList<>();
                if (goods != null) {
                    for (final Purchase purchase : goods) {
                        if (consumablesSettled || NON_CONSUMABLES.contains(purchase.getProducts().get(0))) {
                            delivered.add(purchase);
                        }
                    }
                }
                deliver("restore goods", goodsResult, delivered);
                if (goodsRestored) {
                    restoreCurrency();
                } else {
                    restoring = false;
                    changed();
                }
            }
        );
    }

    /** Queries currency balances when the game sells currency packages, then ends the restore. */
    private void restoreCurrency() {
        if (SELLS_CURRENCY && client != null) {
            client.queryPurchasesAsync(
                QueryPurchasesParams.newBuilder().setProductType(BillingClient.ProductType.VIRTUAL_CURRENCY).build(),
                (result, currency) -> {
                    currencyRestored = result.isSuccessful();
                    deliver("restore currency", result, currency);
                    restoring = false;
                    changed();
                }
            );
        } else {
            restoring = false;
            changed();
        }
    }

    private void validate(final Purchase purchase, final int attempt) {
        if (client == null) {
            validating--;
            return;
        }
        final String token = purchase.getPurchaseToken();
        client.validateAsync(ValidateParams.newBuilder().setPurchaseToken(token).build(), (result, validated) -> {
            if (result.isSuccessful()) {
                final String sku = purchase.getProducts().get(0);
                if (NON_CONSUMABLES.contains(sku)) {
                    store.unlock(sku);
                } else {
                    store.grant(sku, purchase.getQuantity(), token);
                    consume(token, 0, () -> { });
                }
                validating--;
                changed();
            } else if (result.isRecoverable() && attempt < MAX_RETRIES) {
                mainHandler.postDelayed(() -> validate(purchase, attempt + 1), 2_000L << attempt);
            } else {
                warn("validate", result);   // left unconsumed: the restore at the next app start delivers it again
                validating--;
                changed();
            }
        });
    }

    /** Consumes {@code token}, then runs {@code then}; if it keeps failing recoverably, it stays pending. */
    private void consume(final String token, final int attempt, final Runnable then) {
        if (client == null) {
            return;
        }
        client.consumeAsync(ConsumeParams.newBuilder().setPurchaseToken(token).build(), (result, consumed) -> {
            if (result.isSuccessful() || !result.isRecoverable()) {
                store.clearPending(token);  // non-recoverable: consumed, not consumed, or unknown; never retried
                then.run();
            } else if (attempt < MAX_RETRIES) {
                mainHandler.postDelayed(() -> consume(token, attempt + 1, then), 2_000L << attempt);
            } else {
                warn("consume", result);    // still pending: the next connect retries it before a full restore
                then.run();
            }
        });
    }

    private void changed() {
        if (onChanged != null) {
            onChanged.run();
        }
    }

    /** Logs a failed step; the debug message can contain purchase tokens, so only debug builds show it. */
    private void warn(final String step, final BillingResult result) {
        Log.w(TAG, step + ": " + result.getResponseCode() + (debuggable ? " " + result.getDebugMessage() : ""));
    }
}
```

**Events API variant.** Opt-in only. Use it only once Events is on in Publisher Account and one
interrupted sandbox purchase came back through it (*Detect first* → Restore source), and only for a game with no live Inventory-mode purchases: a
switch replays every earlier payment, which the empty ledger would grant again
(`validation-and-restore.md` → Migrating). Every purchase carries its real order ID, so a ledger
replaces the consume-pending records. Start from the class above and change these members; the
others stay as they are, and `finishPending`, `restoreCurrency`, `currencyRestored`
and `SELLS_CURRENCY` go (under Events one `INAPP` query returns every unconsumed purchase, so
`CONSUMABLES` lists the currency SKUs the game sells either way). A live purchase reaches the
listener only when its payment event arrives (polled every few seconds), so `buy` stays blocked
until then.

```java
    /** The game's persistent grant storage, with a ledger of granted purchases. */
    public interface Store {
        /**
         * Adds the items and records ({@code orderId}, {@code sku}) in one synchronous save.
         * <p>Does nothing when that pair is already recorded. Bundle items share one order ID, so the
         * SKU is part of the key; an order that delivers one SKU twice (nested bundles) grants it once.
         */
        void grantOnce(String orderId, String sku, int quantity);

        /** Unlocks a non-consumable; unlocking it again does nothing. */
        void unlock(String sku);
    }

    // In connect(), the integration turns the Events API on:
            Config.Integration.forXsolla(Config.Integration.Xsolla.Authentication.forAutoJWT(
                ProjectId.parse(<PROJECT_ID>).getRightOrThrow(),
                LoginUuid.parse("<LOGIN_ID>").getRightOrThrow()
            )).withEvents(Config.Integration.Xsolla.Events.newBuilder().build()),

    private boolean isRestored() {
        return goodsRestored;
    }

    private void restoreAfterConnect() {
        restoring = true;
        changed();
        restore();
    }

    /** Queries every unconsumed purchase, live or replayed, whatever its type. */
    private void restore() {
        if (client == null) {
            return;
        }
        client.queryPurchasesAsync(
            QueryPurchasesParams.newBuilder().setProductType(BillingClient.ProductType.INAPP).build(),
            (result, purchases) -> {
                if (result.isSuccessful()) {
                    held = new HashSet<>();
                    goodsRestored = true;
                }
                deliver("restore", result, purchases);
                restoring = false;
                changed();
            }
        );
    }

    private void validate(final Purchase purchase, final int attempt) {
        if (client == null) {
            validating--;
            return;
        }
        final String token = purchase.getPurchaseToken();
        client.validateAsync(ValidateParams.newBuilder().setPurchaseToken(token).build(), (result, validated) -> {
            if (result.isSuccessful()) {
                final String sku = purchase.getProducts().get(0);
                if (NON_CONSUMABLES.contains(sku)) {
                    store.unlock(sku);
                } else {
                    store.grantOnce(purchase.getOriginalOrderId(), sku, purchase.getQuantity());
                    consume(token, 0);
                }
                validating--;
                changed();
            } else if (result.isRecoverable() && attempt < MAX_RETRIES) {
                mainHandler.postDelayed(() -> validate(purchase, attempt + 1), 2_000L << attempt);
            } else {
                warn("validate", result);   // left unconsumed: the restore at the next app start delivers it again
                validating--;
                changed();
            }
        });
    }

    /** Consumes {@code token}; a purchase still unconsumed comes back and the ledger skips its grant. */
    private void consume(final String token, final int attempt) {
        if (client == null) {
            return;
        }
        client.consumeAsync(ConsumeParams.newBuilder().setPurchaseToken(token).build(), (result, consumed) -> {
            if (result.isRecoverable() && attempt < MAX_RETRIES) {
                mainHandler.postDelayed(() -> consume(token, attempt + 1), 2_000L << attempt);
            } else if (!result.isSuccessful()) {
                warn("consume", result);
            }
        });
    }
```

Kotlin: the same structure with lambdas and `listOf(...)`. Differences that break a literal
port: `ConfigWithoutIntegration.Common/Payments/Analytics` for the config parts; callback lists
are nullable (`List<Purchase>?`, `List<ProductDetails>?`); `2_000L shl attempt`; hold the client
in a nullable `var` and read it into a local `val` before calling it.

## Sources

- Repo, README, CHANGELOG: https://github.com/xsolla/xsolla-sdk-android
- Docs (installation, configuration, purchase, validation, testing): https://developers.xsolla.com/sdk/mobilesdk/quick-start/android
- Inventory vs Events API: https://developers.xsolla.com/sdk/mobilesdk/addendum/android/inventory-vs-events-api
- Device ID login: https://developers.xsolla.com/sdk/publisher-account/login

# Android — Xsolla Mobile SDK (SDK 3)

**Contents:** At a glance · Detect first · Migrating and upgrading (`android-migrate.md`) ·
Install · Configure & initialize · Load catalog · Purchase · Validate, award, finish · Restore /
pending purchases · Errors · Pitfalls · Done when · Minimal integration (Java)
(`android-sample.md`) · Sources

## At a glance

- **Drop-in replacement for Google Play Billing.** Same shapes: `BillingClient`,
  `BillingClientStateListener`, `QueryProductDetailsParams`, `ProductDetails`, `BillingFlowParams`,
  `Purchase`, `PurchasesUpdatedListener`, `ConsumeParams`, `BillingResult`. Payments open Xsolla
  Pay Station instead of the Play sheet.
- **Every class lives in `com.xsolla.android.mobile`.** Migrating = swap the
  `com.android.billingclient.api.*` imports, add a `Config` to the builder, rework what
  `android-migrate.md` → *Migrating from Google Play Billing* lists, and remove the
  `com.android.billingclient:billing` dependency unless Google Play Billing stays beside Xsolla
  (*Detect first* → Hybrid builds).
- Maven coordinate `com.xsolla.android:mobile`. **Version: always the latest release**, looked up at
  install time (this file pins none); see Install.
- Requirements: **minSdk 24**, a **JDK 11+** toolchain (the SDK targets SDK 34). Leave the app's
  `compileOptions` / `jvmTarget` alone unless the build fails reading SDK classes; then raise
  them to 11. No manifest edits and no ProGuard / R8 rules: the library merges in its own redirect
  activity and consumer rules.
- Package-private, so not callable: `acknowledgePurchase`, `enablePendingPurchases`,
  `queryPurchaseHistoryAsync`, `getBillingConfigAsync`, subscription offer details.
- **The steps by name** (SKILL.md → The one mental model): configure `Config` → initialize
  `BillingClient.startConnection` → load catalog `queryProductDetailsAsync` → purchase
  `launchBillingFlow` → `PurchasesUpdatedListener` → validate `validateAsync` → award → finish
  `consumeAsync`.

## Detect first

Read the project before writing code. Each item below either routes elsewhere or adds a question
to the one message SKILL.md → *Collecting the IDs* sends; write no code until it is answered.

- **Xsolla already in the build.** An older `com.xsolla.android:mobile`: `android-migrate.md` →
  *Upgrading an existing Xsolla integration*. The legacy libraries `com.xsolla.android:store`,
  `login`, `payments`, `inventory` (`XStore`, `XLogin`, `XPayments`, `XInventory`):
  `android-migrate.md` → *Migrating from the legacy Xsolla Android SDK*; its questions join the one
  message.
- **Engine exports.** An `unityLibrary/` module or `com.unity3d.player` classes: a Unity export.
  Integrate in the Unity project (SKILL.md → *Pick the platform reference*), not in the export.
  Godot, Cocos or Defold Android projects: not covered by this skill; say so and ask. libGDX:
  declare a store interface in `:core` and implement it in `:android` with this file.
- **Other billing layers.** RevenueCat, Adapty, Qonversion or similar: ask, because replacing them
  changes the developer's backend and analytics too. Offer: keep the layer for Google Play and add
  Xsolla in a separate flavor (recommended when the game also ships on Google Play), replace it
  (recommended when every build ships outside Google Play), or run both where store rules allow. Their
  package / offering IDs are not Xsolla SKUs: map each to a catalog SKU. The grant moves from the
  layer's success callback into the validated purchase listener (`android-migrate.md` applies).
- **Subscriptions.** `ProductType.SUBS`, `getSubscriptionOfferDetails` or `isAutoRenewing` in the
  code: the SDK doesn't sell subscriptions (a `SUBS` query comes back empty or `ITEM_UNAVAILABLE`).
  Ask whether to keep Google Play Billing for them beside Xsolla, or drop them.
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
  interrupted sandbox purchase came back through it; until then, Inventory. The sample
  (`android-sample.md`) is Inventory; its Events changes are listed under it. If anything else fills
  the project's Xsolla inventory (a web shop, the legacy SDK, other platforms), read
  `android-migrate.md` → *Migrating from the legacy Xsolla Android SDK* → Where the player's items
  live first.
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

## Migrating and upgrading

Moving from Google Play Billing (or a layer over it), upgrading an older `com.xsolla.android:mobile`,
or replacing the legacy Xsolla Android SDK: load [`android-migrate.md`](android-migrate.md). It covers
*Migrating from Google Play Billing*, *Upgrading an existing Xsolla integration* and *Migrating from
the legacy Xsolla Android SDK*.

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

Build and connect (full code in `android-sample.md`):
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
  once, so the main thread is fine; with `Config.Integration.Auto` it can wait up to 30 s: call
  it off the main thread there, or use `buildAsync(listener)`, whose listener is **not** called
  on the main thread. `build()` throws `IllegalArgumentException` when the client can't be created (missing listener or config, timeout): catch it.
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
- Android caches a missing SKU for up to 1 hour: an item just created can look missing, so
  re-check after relaunching the game (`testing.md` → Common errors).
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

## Validate, award, finish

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
   `isSuccessful()` grant, then consume (code in `android-sample.md`). Failure → do NOT grant.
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
     restore only the one-time unlocks (never consumed, and unlocking one again does nothing), so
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
legacy catalog `non_consumable`; items created since July 2025 can't be one, older ones may be): never consume them. Under the
Inventory API the restore query returns a held unlock on **every** query, so grant it **once per
SKU**: the game keeps a set of unlocked SKUs, and adding one that is already there does nothing.
Under the Events API it also comes back on every query until consumed (the item type is ignored);
consuming it only marks its event processed, after which it never returns.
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
  (Validate, award, finish → Server-side). It returns everything the player holds in the Xsolla project,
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
  `validation-and-restore.md` → Migrating a live project from Inventory API to Events API.

## Errors

`BillingResult.getResponseCode()` (`BillingClient.BillingResponseCode`) + `getDebugMessage()`;
`isSuccessful()` is true only for `OK`.

What the Xsolla client returns (SDK 3.1.11 source):

| Code | Value | When / action |
|---|---|---|
| `OK` | 0 | Success. |
| `USER_CANCELED` | 1 | Player closed Pay Station (also `BillingFlowCanceller`), and by default a **failed payment** too (e.g. declined card). Also when the SDK gave up querying the order's status: that order may still be paid, and then the restore query delivers it. No grant, no error UI. `Config.Payments.getDefault().withQueryCancellationReasonEnabled(true)` reports failed payments, and the order status query given up, as `ERROR` instead. |
| `ERROR` | 6 | Most failures: network and server errors, sign-in failures (e.g. Device ID login off, wrong Login ID), a call made before the client connected. Read `getDebugMessage()`; retry only while `isRecoverable()`. |
| `ITEM_UNAVAILABLE` | 4 | Catalog query where no SKU resolved; purchase of a bare virtual currency SKU. |
| `DEVELOPER_ERROR` | 5 | API misuse: `startConnection` while already connecting, consuming more units than the purchase carries. Fix the code. (A missing or mixed product type throws `IllegalArgumentException` at the params' `build()` instead.) |
| `ITEM_NOT_OWNED` | 8 | Only from `validateAsync`: the order isn't paid (yet). Don't grant; leave unconsumed. |
| `SERVICE_DISCONNECTED` | -1 | `launchBillingFlow` or `startConnection` on a closed client (after `endConnection()` or a failed setup). Its other async calls get **no callback**. Build a new client. |
| `FEATURE_NOT_SUPPORTED` | -2 | Google Play Billing features the Xsolla client lacks (`isFeatureSupported(SUBSCRIPTIONS)`, several products in one `launchBillingFlow`, …). |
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
   granted exactly once, and the purchase is consumed (`consumeAsync` OK); a one-time unlock is
   unlocked once and never consumed.
4. Cancelling yields `USER_CANCELED` with no grant; relaunching the app does not re-grant.
5. Killing the app right after paying, before the grant, and relaunching it grants the item once
   through the restore query. The purchase buttons stay disabled until that restore answered.
6. After a handled purchase, a fresh restore query returns no consumables (held one-time unlocks
   come back and unlock nothing new), and a bundle awards every item in it.
7. `./gradlew assembleRelease` builds, with R8 on if the project uses it. Sandbox is still on, so
   this build isn't ready to ship (SKILL.md → Phase 6).

## Minimal integration (Java)

Writing the store class: load [`android-sample.md`](android-sample.md) (one app-wide `Shop`, Inventory
API, with its Events API variant and the Kotlin differences).

## Sources

Checked against the SDK source: Android SDK 3.1.11 · December 2026.

- Repo, README, CHANGELOG: https://github.com/xsolla/xsolla-sdk-android
- Docs (installation, configuration, purchase, validation, testing): https://developers.xsolla.com/sdk/mobilesdk/quick-start/android
- Inventory vs Events API: https://developers.xsolla.com/sdk/mobilesdk/addendum/android/inventory-vs-events-api
- Device ID login: https://developers.xsolla.com/sdk/publisher-account/login

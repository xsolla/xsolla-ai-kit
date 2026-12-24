# iOS (Swift) — Xsolla Mobile SDK (SDK 3)

**Contents:** At a glance · Tools: Xcode MCP or command line · Detect first · Upgrading an existing
Xsolla integration · Install · Configure & start · URL scheme · Regional rules / storefront · Load
catalog · Purchase · Validate, award, finish (award exactly once, one-time unlocks, server granting)
· Restore · Errors · Pitfalls · Complete example · Run it and make the first test payment · Done
when · Sources

## At a glance

- **Drop-in replacement for StoreKit 1.** Same shapes: `SKPaymentQueue`, `SKPaymentTransactionObserver`,
  `SKProductsRequest`, `SKProductsRequestDelegate`, `SKProduct`, `SKPayment`, `SKMutablePayment`,
  `SKPaymentTransaction`. Purchases open Xsolla Pay Station (in-app Safari view or external browser),
  not the App Store sheet. One extra type: `SKPaymentSettings` (configuration).
- **Module `XsollaMobileSDK`.** `import XsollaMobileSDK` and **never `import StoreKit` in the same
  file**: the type names collide and the code silently talks to Apple. Migrating from StoreKit 1 =
  swap the import, add settings + `start`, add validation.
- **StoreKit 2 (`Product`, `Transaction`, `async` purchase) is not a drop-in.** Rewrite the store
  code onto the StoreKit 1-style types above (delegate + observer, not `async`), and keep the
  game's own store API (methods, published properties) so the UI doesn't change. **Tell the
  developer why** in your first reply, before you rewrite: the SDK mirrors StoreKit 1, so a
  StoreKit 2 store can't just swap its import, and the rewrite is larger than a migration from
  StoreKit 1 would be.
- **Version: always the latest release tag**, looked up at install time (this file pins none):
  `git ls-remote --tags --refs --sort=-v:refname https://github.com/xsolla/xsolla-sdk-ios.git | head -1`.
  Use it wherever `<VERSION>` appears below.
- Min **iOS 12.0**. Storefront detection needs iOS 15+ (`nil` below); alternative distribution 17.4+.
- **Swift Package Manager only** (binary `XsollaMobileSDK.xcframework`); no podspec, no CocoaPods.
- **Only virtual items** (`virtual_good`) are sold: the catalog request reads virtual items only, so
  bundles, virtual currency packages and bare currency SKUs never load. If the game sells one, stop
  and tell the developer. Whether an item is consumable comes from the catalog, not from code.
- Login is transparent: the SDK does a **device ID login** at `start` unless you pass your own
  Xsolla Login token. Device ID login must be ON in the Login project (see SKILL.md Prerequisites).
  The device ID is `identifierForVendor`, so deleting the app (with no other app of the same
  developer installed) or moving to a new device makes a **new player**.

## Tools: Xcode MCP or command line

Check whether Xcode's MCP tools are connected (tool names such as `BuildProject`, `XcodeWrite`,
`AddInfoPlist`; Xcode 26.3+, served by `xcrun mcpbridge`). If they are, use them for the project
work below; otherwise use the command line. Don't ask the developer to install it.

| Job | Xcode MCP | Without it |
|---|---|---|
| Add a source file | `XcodeWrite` (adds it to the project and target) | Write it into a synchronized (blue) folder, or append the code to an existing file: a file written to disk in a classic group isn't compiled. Never edit the project file |
| Edit a file | `XcodeUpdate` | your own file tools |
| URL scheme | `AddInfoPlist` (below) | Info.plist edit or the Info tab (URL scheme) |
| Find targets, schemes, settings | `XcodeListTargets`, `XcodeListSchemes`, `GetTargetBuildSettings` | `xcodebuild -list`, `-showBuildSettings` |
| Build, read errors | `BuildProject`, then `GetBuildLog` (`severity: error`) | `xcodebuild … build` |
| Run, read the log | `RunProject`, `GetConsoleOutput` (`pattern: "Xsolla"`), `StopProject` | `simctl` (*Run it and make the first test payment*) |
| Tap and type in the simulator | `DeviceInteractionStartWorkspaceSession` → `DeviceInteractionInstallAndRun` → `DeviceInteractionSynthesize` (`t x y`, `sender keyboard kbd <text>`) → `DeviceInteractionEndSession` | a simulator UI tool, or the developer |
| Apple API questions | `DocumentationSearch` | Apple's docs on the web |
| Add the SDK package | none: the developer adds it in Xcode (Install) | same |

A first build resolves the package and can outlast a tool call's time limit: if `BuildProject`
times out, check `GetBuildLog`, or build once with `xcodebuild`.

## Detect first

Read the project before writing code. Each item below either routes elsewhere or adds a question
to the one message SKILL.md → *Collecting the IDs* sends; write no code until it is answered.

- **An engine's Xcode export.** `UnityFramework`, `Classes/UnityAppController.mm`, `Libraries/` +
  `Data/` (Unity), or a Flutter (`Runner/`, `Flutter/`) or React Native (`ios/Podfile` with
  `React-Core`) host app: integrate in the engine project, not in the generated Xcode project,
  which is regenerated on every build. Unity → SKILL.md → *Pick the platform reference*. Flutter /
  React Native: not covered by this skill; say so and ask.
- **Xsolla already in the project.** `XsollaMobileSDK` in the package list: *Upgrading an existing
  Xsolla integration* below. Older Xsolla libraries (`XsollaSDKLoginKit`, `XsollaSDKStoreKit`,
  `XsollaSDKPaymentsKit`, CocoaPods `Xsolla…` pods): ask which features use them before touching
  anything; the purchase code moves to this SDK.
- **Which StoreKit.** StoreKit 1 (`SKPaymentQueue`, `SKProductsRequest`): swap the import. StoreKit 2
  (`Product.products(for:)`, `Transaction.updates`, `product.purchase()`): a rewrite (At a glance).
- **Other billing layers.** RevenueCat, Adapty, Qonversion or similar: ask, because replacing them
  changes the developer's backend and analytics too. Their package / offering IDs are not Xsolla
  SKUs: map each to a catalog SKU, and move the grant into the validated observer.
- **Subscriptions.** Auto-renewable products (`subscriptionPeriod`, `Product.SubscriptionInfo`,
  `.autoRenewable`): the SDK doesn't sell them. Ask whether to keep App Store purchases for them
  beside Xsolla (in their own files, since StoreKit can't share a file with the SDK) or drop them.
- **Where the game sells through Xsolla.** Ask which storefronts (countries) it ships to and
  whether App Store purchases stay for the others (Regional rules / storefront). Don't add a
  storefront gate the developer didn't ask for. No legal advice: link
  https://developers.xsolla.com/sdk/compliance/ios.
- **Player accounts.** Only if the game signs players in (its own backend, Xsolla Login, social):
  ask which identity purchases belong to. Xsolla Login token → `customLoginToken`; social token →
  `setSocialProviderToken(provider:accessToken:)`. No sign-in: device ID, no question. With a
  backend that grants on webhooks, also set `customUserId` to the game's player ID: it comes back in
  the order's `custom_parameters.custom_user_id`, which the backend can map.
- **Restore source.** Decide it now, with the recommendation SKILL.md → *Collecting the IDs* gives
  (`validation-and-restore.md` → Decision rule). Inventory unless the developer asks for the Events
  API. Events code only once Xsolla has enabled it for the merchant (CSM), the developer confirms
  **Use API** is saved, and one interrupted sandbox purchase comes back. Turning it on disables the
  project's webhooks.
- **Storage.** Awards must survive a restart. A game that keeps its balance only in memory: ask to
  persist it first (one save for the award and the bookkeeping below).
- **App life cycle.** SwiftUI `App`, UIKit with a `SceneDelegate`, or an `AppDelegate`-only
  window (needs a scene delegate on the Xcode 27 SDK: URL scheme). It decides where `start()` and
  URL handling go.

## Upgrading an existing Xsolla integration

The project already uses `XsollaMobileSDK`. Raise it to the latest release (Install), read
`CHANGELOG.md` in https://github.com/xsolla/xsolla-sdk-ios from the installed version up, and check
the code against each step it crosses. Tell the developer what changed before upgrading across one.

| Upgrading past | Check |
|---|---|
| 2.x | Pre-release series; "Up to Next Major Version" won't cross to 3.x. Change the package rule to the latest 3.x, then go through the rows below. |
| 3.0.2 | Setting a Web Shop URL no longer routes every purchase there: Web Shop purchases need `purchase(withSKU:)` (`buy-button.md`). |
| 3.0.5 | Validation of restored purchases no longer fails: code that skipped restores because validation failed now gets them. |
| 3.8.0 / 3.9.0 | `cancelTransaction()` and `restoreUnfinishedPurchases(completion:)` exist: a "Restore" button that called the no-op `restoreCompletedTransactions()` moves to the latter. |
| 3.11.0 | A restored purchase reports the units the player holds in `payment.quantity` (was always 1), and restores set `t.original`. Award code that granted one unit per restore under-granted: grant `quantity`. |
| 3.12.0 | A restored purchase consumes every unit it covers (was one), and failures carry `.clientInvalid` / `.paymentInvalid` instead of `.unknown`. Branch on `.paymentCancelled` only; log the rest (Errors). Finishing a `.purchasing` / `.deferred` transaction is now refused, so code that did it leaves the transaction open and blocks restores: finish only `.purchased` and `.failed`. |
| 3.15.0 | `SKPayment.externalTransactionToken` (Regional rules). Nothing to change otherwise. |

Then re-check the purchase path against *Done when* (SKILL.md → *Fixing an existing integration*).

## Install

**Xcode project (`.xcodeproj` / `.xcworkspace`) — the developer does this in the Xcode UI:**

1. **File → Add Package Dependencies…** → URL `https://github.com/xsolla/xsolla-sdk-ios`.
2. Dependency rule **Up to Next Major Version**, from `<VERSION>` → **Add Package**.
3. Add product **XsollaMobileSDK** to the app target.

Tell the developer these steps, then **stop and wait for them to confirm** the package was added
before writing any code. Don't hand-edit the project file to add packages: `project.pbxproj`, or
`project.xcproj` in Xcode 27's new project format. Once they confirm,
check it yourself: `xcodebuild -resolvePackageDependencies` lists `xsolla-sdk-ios` at the version.

**Package.swift project only** (the `swift package` CLI does not touch `.xcodeproj` files):
```swift
dependencies: [.package(url: "https://github.com/xsolla/xsolla-sdk-ios", from: "<VERSION>")],
targets: [.target(name: "YourTarget",
                  dependencies: [.product(name: "XsollaMobileSDK", package: "xsolla-sdk-ios")])]
```

or `swift package add-dependency https://github.com/xsolla/xsolla-sdk-ios --from <VERSION>`, then
`swift package resolve`. Ignore version numbers in older snippets (docs, widget, web): they are stale.

## Configure & start

```swift
import XsollaMobileSDK

let settings = SKPaymentSettings(
    projectId: <PROJECT_ID>,          // Int, no quotes
    loginProjectId: "<LOGIN_ID>",     // UUID string
    platform: .standalone,            // .standalone | .appStore | .other
    paystationUIThemeId: .auto,       // optional: .auto (default) | .default | .light | .dark | .other
    paystationUISize: .medium         // optional: .small | .medium (default) | .large
)
settings.enablePayments = true        // REQUIRED. Default false → start() logs an error and does nothing
settings.useSandbox = true            // default true; set false only at go-live
// settings.openExternalBrowser       // default false (in-app); see Regional rules
#if DEBUG
settings.logLevel = .debug            // while integrating
#else
settings.logLevel = .error
#endif

SKPaymentQueue.default().start(settings)
SKPaymentQueue.default().add(observer) // REQUIRED: login + restoration only run once an observer exists
```

Shorter init: `SKPaymentSettings(projectId: <PROJECT_ID>, loginProjectId: "<LOGIN_ID>")` (= `.standalone`).
**Where:** once, at launch — `application(_:didFinishLaunchingWithOptions:)` or a SwiftUI `App.init()`,
via a long-lived store object that is also the observer. Set every property **before** `start`.
Other verified `SKPaymentSettings` options (set before `start`):

| Property | Default | Use |
|---|---|---|
| `customLoginToken: String?` | `nil` | Game already logs in with Xsolla Login → pass its token; skips device login |
| `setSocialProviderToken(provider:accessToken:)` | — | Authenticate via a social provider token |
| `useLocalPurchaseRestoration` | `true` | Restore + consume in `finishTransaction` (Inventory, or Events API when that is on). Set `false` only when the backend consumes |
| `useEventsApiForPurchaseRestoration`, `eventsPollingInterval` | `false`, `nil` | Restore via Xsolla Events API (needs local restoration `true`; disables project webhooks); optional polling. The switch is Publisher Account → **Project settings** → **Integration settings** → **Use API**, see `validation-and-restore.md` |
| `useBuyButtonSolution` | `false` | Tags orders as Buy Button solution → `buy-button.md` |
| `setupBuyButtonWebShop(url:userId:returnUrl:openExternally:)` | — | Web Shop link-out mode, then `purchase(withSKU:)` → `buy-button.md` |
| `paymentMethod: Int?` | `nil` | Default Pay Station method ID (e.g. `3175` Apple Pay); also per `SKPayment` |
| `customUserId` | `nil` | The game's player ID, returned in webhooks as `custom_parameters.custom_user_id` (server granting) |
| `attributionUserId`, `installSource`, `trackingId` | `nil` | Your IDs, passed through to orders/webhooks |
| `languageCode`, `countryCode` | `nil` | Override Pay Station locale/country |
| `swizzleUrlHandling`, `paystationOrientation` | `true`, `.portrait` | See URL scheme; Pay Station orientation lock |
| `retryPolicies`, `setupCustomPaystationDomain(productionDomain:sandboxDomain:)` | `nil` | Network retries; custom Pay Station domain |

## URL scheme

Pay Station and login return to the app through a custom URL scheme equal to the bundle ID. Defaults
are already derived from it (`<bundle-id>://xsollaconfirm/payment`, `<bundle-id>://auth/callback`),
so don't set `paymentsRedirectUrl` / `redirectUrl` unless told to. The SDK cannot edit Info.plist and
logs "Application doesn't support … scheme" if it is missing.

With the Xcode MCP: `AddInfoPlist` with `targetName` = the app target, `infoPlistKey`
`CFBundleURLTypes`, `infoPlistValueType` `dictionaryArray`, `infoPlistDictionaryItems`
`[{"CFBundleURLSchemes":["$(PRODUCT_BUNDLE_IDENTIFIER)"]}]`. It creates the `Info.plist` when the
project generates one, and wires it into the build settings for every configuration. Check the built
app afterwards (*Done when*).

Without it: add to the app's `Info.plist` inside the top-level `<dict>` (merge into an existing
`CFBundleURLTypes` array if there is one):
```xml
<key>CFBundleURLTypes</key>
<array>
    <dict>
        <key>CFBundleURLSchemes</key>
        <array>
            <string>$(PRODUCT_BUNDLE_IDENTIFIER)</string>
        </array>
    </dict>
</array>
```

No Info.plist file (generated from build settings)? Tell the developer: target → **Info** tab →
**URL Types** → **+** → URL Schemes = `$(PRODUCT_BUNDLE_IDENTIFIER)`. If you create an `Info.plist`
yourself, don't put it in a synchronized folder (Xcode 16+ blue folders, `PBXFileSystemSynchronizedRootGroup`
or a `"kind": "folder"` entry): the folder copies it as a resource and the build fails with
"Multiple commands produce … Info.plist". Put it next to the `.xcodeproj` and point `INFOPLIST_FILE`
at it (the developer sets that in Build Settings).

**Incoming URLs:** by default the SDK swizzles `UIApplicationDelegate` / `UISceneDelegate` (iOS 13+)
and handles its URLs itself — no code needed in UIKit apps. Disable with
`settings.swizzleUrlHandling = false` (required for **SwiftUI `App` lifecycle**, where swizzling is
unreliable, or when another framework owns URL routing) and forward manually:
```swift
// UIKit AppDelegate
func application(_ app: UIApplication, open url: URL,
                 options: [UIApplication.OpenURLOptionsKey: Any] = [:]) -> Bool {
    if SKPaymentQueue.default().open(url: url) { return true }   // label `url:` is required
    return false  // your own routing
}
// SceneDelegate: in scene(_:openURLContexts:) call SKPaymentQueue.default().open(url: context.url);
//   on cold start the URL is in scene(_:willConnectTo:options:) → connectionOptions.urlContexts
// SwiftUI: RootView().onOpenURL { _ = SKPaymentQueue.default().open(url: $0) }
```

Apps built with the Xcode 27 SDK must use the scene life cycle (SwiftUI `App` already does). A UIKit
app with only an `AppDelegate` window doesn't launch: add a scene delegate (Obj-C: `ios-objc.md`).

Swizzling off + landscape app with portrait Pay Station: forward `application(_:supportedInterfaceOrientationsFor:)`
to `SKPaymentQueue.default().supportedInterfaceOrientationsFor(window:)` (use it if non-empty). Universal Links: docs `ios-universal-links`.

## Regional rules / storefront

Facts, not legal advice — the developer confirms Apple's current rules per market.
- `openExternalBrowser = true` → checkout on an external web page. Docs list this for the **US**
  (*Epic v. Apple*), **Japan** (MSCA) and **Brazil** (CADE settlement).
- **EU** (DMA): either works — `false` keeps checkout in-app, `true` links out. Apple's commission
  differs per choice, and from October 1, 2026 the choice is kept for 12 months; it is a business
  decision.
- JP, BR and EU need an Apple entitlement and **reporting external purchases to Apple** from the
  developer's server: https://developers.xsolla.com/sdk/compliance/ios. The US currently needs neither.
- Apple's external purchase token (SDK 3.15.0+): set `payment.externalTransactionToken = token` on
  the `SKPayment` before `add(_:)`, and the SDK sends it with the order. Getting the token from
  Apple's External Purchase API and reporting to Apple stay with the developer. That API is in
  `StoreKit`, which must not be imported next to `XsollaMobileSDK`: put that code in its own file.
  Only when the developer reports external purchases; leave it out otherwise.

Gate the SDK by App Store storefront (three-letter code, e.g. `"USA"`; `nil` below iOS 15, may be
empty under alternative distribution). It replaces the plain `start` + `add(observer)`, and the
catalog request goes inside it, after `start`:
```swift
SKPaymentQueue.loadCurrentStorefrontCountryCode { countryCode in   // class func, main thread
    let external: Set = ["USA", "JPN", "BRA"]                      // add EU codes only if shipping there
    settings.enablePayments = countryCode.map(external.contains) ?? false
    SKPaymentQueue.default().start(settings)
    SKPaymentQueue.default().add(observer)
    // load the catalog here
}
```
This gate turns Xsolla **off** everywhere else. That fits only when App Store IAP stays in the game
for the other storefronts. When the game is **moving off** App Store IAP (or never had it), the gate
leaves players outside those countries with no way to pay. Don't add a gate the developer didn't
ask for; ask first: "Players outside US/JP/BR(/EU): keep App Store purchases for them, or use
Xsolla for everyone?" — and implement what they choose (e.g. `openExternalBrowser` by country with
`enablePayments = true` for all, if they decide Xsolla everywhere is allowed for their game). Make
the first sandbox test with the plain setup, so a storefront mismatch doesn't hide the catalog.

Alternative distribution (EU marketplaces / web, iOS 17.4+): `SKPaymentQueue.checkIfRunningInAlternativeDistribution { isAlternative in … }`.
Storefront changes reach observers via `paymentQueueDidChangeStorefront(_:)`.

## Load catalog

```swift
let request = SKProductsRequest(productIdentifiers: ["<SKU>"])   // Set<String>
request.delegate = self                 // weak — keep `request` in a property until it finishes
request.start()
func productsRequest(_ request: SKProductsRequest, didReceive response: SKProductsResponse) {
    products = response.products        // SKProduct: productIdentifier, localizedTitle, displayPrice, price, priceLocale, imageUrl
    // response.invalidProductIdentifiers = unknown / unavailable / priceless SKUs (no error raised)
}
func request(_ request: SKRequest, didFailWithError error: Error) { /* network, or SDK not enabled/started */ }
```
Call after `start`. Only the requested SKUs are fetched; results are cached per SKU. Log both
lists (the Complete example prints `Xsolla products:` / `Xsolla invalid SKUs:`): an empty catalog
raises no error, and the log line is how you check Phase 2 without a person.

## Purchase

```swift
let payment = SKPayment(product: product)   // product from the catalog response
// optional: payment.paymentMethod = 3175; payment.customPayload = "..."; payment.externalIdentifier = "..."
SKPaymentQueue.default().add(payment)       // main thread; opens Pay Station
```
The result arrives asynchronously in `paymentQueue(_:updatedTransactions:)`: `.purchasing` first,
then `.purchased` or `.failed`. Never award at `add` time. One purchase runs at a time: disable the
purchase buttons from the tap until its transaction is finished. `_ = SKPaymentQueue.default().cancelTransaction()`
aborts the active purchase (it then fails with `.aborted`).

## Validate, award, finish

The order is fixed: **validate → award (saved) → finish**. Full code: *Complete example*.

```swift
case .purchased: queue.validateTransaction(t) { isValid, error in   // completion may be off-main
    guard isValid, error == nil else { return }                     // award nothing, don't finish
    DispatchQueue.main.async { award(t); queue.finishTransaction(t) } }   // award + save, THEN finish
case .failed: queue.finishTransaction(t)                            // ALWAYS finish failures too
default: break                                                      // .purchasing / .deferred: never finish
```

- `validateTransaction` checks the order with Xsolla: status paid/done, same order ID, one item,
  same SKU. It fails for non-`.purchased` transactions. Every `false` carries an `error`, a network
  failure or a definitive one (order not paid or not matching). A definitive answer is the SDK's
  `ValidationError` (`(error as NSError).domain` ends in `ValidationError`): don't retry it. The SDK
  already retries the network call, so after a network error one more try later is enough. Still
  `false`: award nothing and **don't finish**.
  Finishing removes the only record of a purchase that may be paid (under the Inventory API it also
  consumes that many units of the SKU, which may be units still owed). A paid consumable then comes
  back through the next launch's restore, a limit-1 unlock included; a paid legacy `non_consumable` doesn't (below).
- `finishTransaction` removes the transaction and, for **consumables** with local restoration on,
  consumes it on the server **in the background**, with retries: from the player's Inventory
  (`payment.quantity` units), or under the Events API through the Events path. The app is never told
  whether that consume succeeded. **Required in both modes**: an unfinished purchase comes back on
  next launch, Events API included.
- **What to award:** `t.payment.quantity` units of `t.payment.productIdentifier`. A live purchase
  is usually 1. A restore from the Inventory is **every unit the player holds** of that SKU, as one
  transaction.
- `t.transactionIdentifier` = Xsolla order ID (nil for Inventory restores); `t.transactionReceipt`
  = SDK JSON, not an App Store receipt.

**Award exactly once.** A purchase can be delivered twice: live, then restored on a later launch
because its consume never reached the server. How you recognise the repeat depends on the restore
source (asked up front, SKILL.md):

- **Events API:** live and restored purchases carry the same order ID in `t.transactionIdentifier`.
  Keep a saved ledger keyed on **(order ID, SKU)**, written in the same save as the award. Check it
  **before validating**: a purchase already in it is finished straight away, not validated or
  awarded again (a failed validation would leave it unfinished and block restores). Exact, except
  for bundles: the SDK delivers only the event's first item, one of the bundle's contents rather
  than the bundle, and finishing it marks the whole order processed. Grant bundles from a backend
  on `order_paid`.
- **Inventory API (default):** restored purchases carry no ID, so there's nothing to key a ledger
  on. Award the delivered quantity, save, then finish, back to back on the main thread. A restore
  then means units the game was handed and never finished, or a purchase whose live result didn't
  arrive (a crash, or a paid order reported as failed). **Not covered** by client-only awarding:
  - a finish whose background consume failed after its retries, or the app killed after the award
    and before that consume reached the server: the next launch's restore awards those units again;
  - a restore that reads the Inventory while a finished purchase's consume is still on its way
    (a "Restore" button tapped right after buying, the external-browser recovery restore, or a slow
    launch restore answering after a quick purchase): that unit is awarded twice;
  - the same player on two devices at once.

  Server granting removes all of these; the Events API removes the first two. Under the Inventory
  API don't add a "Restore" button: the launch restore already delivers what is owed. Tell the
  developer which cases apply to their setup.
- **Skip SKUs the game doesn't sell.** A restore returns every consumable the player holds in the
  project, including items another client or the Web Shop sells. Never award or finish those:
  finishing would consume (Inventory) or mark processed (Events) the other client's purchase. The
  cost of leaving them unfinished: while any delivered transaction is unfinished, the SDK refuses
  every restore for the rest of that launch, so a "Restore" button reports `.pendingTransactions`,
  the recovery restore after an external-browser payment doesn't run, and every Events poll is refused (an
  unknown SKU's event is never processed, so this repeats every launch). New purchases still work.
  Tell the developer when the project sells items the game doesn't, since this is the trade-off.
- **Per player.** The ledger and the unlocked set below belong to the player: keep them in the
  player's save, or prefix every key with the player ID when the game switches accounts
  (`customLoginToken`).

**One-time unlocks** ("No Ads": a consumable item with a purchase limit of 1 per player, or a
legacy catalog `non_consumable`; new items can't be non-consumable): grant once per SKU into a saved
set of unlocked SKUs, finish the transaction, and disable the purchase button while unlocked (the SDK
doesn't refuse a second purchase). What finishing does depends on the catalog type:
- **Limit-1 consumable** (every new item): finishing consumes it on the server like any consumable
  (under the Events API it marks its event processed instead), so afterwards the game's own save
  is the only record on the device. Until it is finished it comes back like any consumable: one
  whose live result was lost (app killed, failed validation, reported as failed) returns through the next launch's restore, and the unlocked set absorbs a repeat.
- **Legacy `non_consumable`**: finishing doesn't consume it, and **the Inventory restore never
  delivers it**: under the Inventory API one whose live result was lost never comes back. Under the
  Events API it comes back once, on the next launch, as a restored purchase: the unlocked set
  absorbs it, and finishing it marks it processed.

With device ID login a reinstall is a new player anyway, so nothing comes back
either way. A game that must give unlocks back after a reinstall or on another device needs
accounts (`customLoginToken`) and server-side granting. Nothing on `SKProduct` says whether an item
is consumable or limited: the game names its unlock SKUs itself (from the catalog check).

**Backend grants on `order_paid`** (recommended for anything of value; client validation can be
bypassed, → `webhooks-impl`): validate for UI only and never award, live or restored, but still
`finishTransaction` every delivered purchase. Set `customUserId` so the backend knows the player.
With `useLocalPurchaseRestoration = false` the client no longer restores or consumes from the
Inventory, so the backend must consume: only after confirming that mode with Xsolla.

## Restore

Automatic: after `start` + `add(observer)` and sign-in, the SDK reads the player's Inventory (or
Events API) **at launch** and delivers what is still owed into the observer, as `.purchased`
(not `.restored`) with `t.original != nil`. It reads again after a `customLoginToken` set
after a device ID sign-in, under Events polling, and with `openExternalBrowser` when a payment
completes in the browser with no purchase open. A failed Inventory read (after its retries) runs
again only at the next sign-in or `add(observer)`, not on its own. From the Inventory:
**consumables only**, one transaction per SKU with the units held in `payment.quantity`, no order
ID, and `validateTransaction` returns `true` without a server check. From the Events API: one
transaction per unfinished payment (for a bundle, one of its items only: *Validate, award,
finish*), with its order ID, validated normally.

`restoreCompletedTransactions()` is a **no-op**. A "Restore" button only under the Events API or
server granting; under the Inventory API it can award twice (*Award exactly once*), so leave it
out. For the button use (3.9.0+)
`SKPaymentQueue.default().restoreUnfinishedPurchases { error in … }`
— `error: SKXRestorationError?`, `errorCode` ∈ `.notConfigured` `.purchaseInProgress`
`.alreadyInProgress` `.pendingTransactions` `.requestFailed`. Results still arrive in the observer.
It refuses (`.pendingTransactions`) while any delivered transaction is unfinished: finish
everything the game handles. Inventory vs Events vs webhooks → `validation-and-restore.md`.

## Errors

`transaction.error` on `.failed` is an `SKXError` (domain `com.xsolla.error`); `errorCode` is `SKError`:

| `SKError` | Meaning | Do |
|---|---|---|
| `.paymentCancelled` | Player closed Pay Station | Finish, no error UI |
| `.clientInvalid` | Login token rejected | Finish; check Device ID login / `customLoginToken` |
| `.paymentInvalid` | Xsolla rejected the order | Finish, log `userInfo` details |
| `.aborted` | `cancelTransaction()` called | Finish |
| `.unknown` | Other / network | Finish, show generic error |

```swift
if (t.error as? SKXError)?.errorCode == .paymentCancelled { … }
let status = (t.error as NSError?)?.userInfo[SKXErrorUserInfoKeys.httpStatusCode] as? NSNumber  // also backendErrorCode, backendErrorMessage
```
API keys are present only for API failures; cause under `NSUnderlyingErrorKey`. Product request failures are `SKXError` too.
A failure doesn't prove the player wasn't charged: a paid consumable still arrives through the next
restore. Never tell the player the payment failed for certain.

## Pitfalls

- **`enablePayments` not set** → `start` returns, catalog fails "SDK is not enabled", `add(payment)` no-ops.
- **`import StoreKit`** in a file that uses the SDK → ambiguous/wrong `SKPaymentQueue`, `SKError`.
  If Apple's `Storefront` API is needed, isolate it in a separate file.
- **No transaction observer** → device login and restoration never run (both wait for an observer),
  so purchases fail "User is not logged in". Add one right after `start` and keep it alive.
- **`SKProductsRequest` deallocated** (local var, weak delegate) → no callback. Keep a reference.
- **Finishing in `.purchasing`/`.deferred`** is refused; finishing before awarding loses the item.
- **Finishing an unvalidated purchase** removes the only record of a possibly-paid order. Leave it unfinished.
- **Unfinished `.purchased` transactions** block "Restore" (`.pendingTransactions`) and return next launch.
- **Awarding one unit per restore** → under-grants: a restore carries every unit held (3.11.0+).
- **Wrong `projectId`** → empty catalog, no error. **SKU not available** → in `invalidProductIdentifiers`.
- **`open(url)` without label** (an older article) doesn't compile: it's `open(url:)`.
- **`useSandbox` defaults to `true`**: production must set `false`. No public consumable flag on `SKProduct`.

## Complete example

Client validation, sandbox. One switch picks the restore source: `eventsApi` stays `false`
(Inventory) until Xsolla has enabled the Events API, the developer confirms **Use API** is saved,
and one interrupted sandbox purchase comes back. Set `serverGrants` to `true`
when the backend grants on `order_paid`: the client then awards nothing and only finishes. `UserDefaults` stands in for
the game's own per-player save. Call `start()` once at launch; drive each purchase button from
`canBuy`, and refresh the store UI from `onChange`.

```swift
import Foundation
import XsollaMobileSDK

final class XsollaStore: NSObject, SKPaymentTransactionObserver, SKProductsRequestDelegate {
    static let shared = XsollaStore()

    static let skus: Set<String> = ["<SKU>", "<NON_CONSUMABLE_SKU>"]
    /// One-time unlocks: a consumable item with a purchase limit of 1, or a legacy `non_consumable`.
    static let nonConsumables: Set<String> = ["<NON_CONSUMABLE_SKU>"]
    static let eventsApi = false     // true only once Xsolla enabled it and Use API is saved (validation-and-restore.md)
    static let serverGrants = false  // true when the backend grants on order_paid: the client never awards

    /// Called on the main thread after a catalog load, an award, an unlock or a change to `canBuy`.
    var onChange: (() -> Void)?

    private(set) var products: [String: SKProduct] = [:]
    private var request: SKProductsRequest?
    private var purchaseOpen = false
    private let save = UserDefaults.standard

    func start() {                   // once, from didFinishLaunching / App.init
        let settings = SKPaymentSettings(projectId: <PROJECT_ID>, loginProjectId: "<LOGIN_ID>")
        settings.enablePayments = true
        settings.useSandbox = true   // false only in the live build
        settings.useEventsApiForPurchaseRestoration = Self.eventsApi
        #if DEBUG
        settings.logLevel = .debug
        #else
        settings.logLevel = .error
        #endif
        SKPaymentQueue.default().start(settings)
        SKPaymentQueue.default().add(self)   // sign-in and the restore wait for an observer

        let request = SKProductsRequest(productIdentifiers: Self.skus)
        request.delegate = self
        self.request = request
        request.start()
    }

    func canBuy(_ sku: String) -> Bool {
        products[sku] != nil && !purchaseOpen && !(Self.nonConsumables.contains(sku) && isUnlocked(sku))
    }

    func buy(_ sku: String) {        // main thread
        guard canBuy(sku), let product = products[sku] else { return }
        purchaseOpen = true
        onChange?()
        SKPaymentQueue.default().add(SKPayment(product: product))
    }

    func isUnlocked(_ sku: String) -> Bool { save.bool(forKey: "unlocked:\(sku)") }

    // MARK: Catalog

    func productsRequest(_ request: SKProductsRequest, didReceive response: SKProductsResponse) {
        DispatchQueue.main.async {
            response.products.forEach { self.products[$0.productIdentifier] = $0 }
            print("Xsolla products:", response.products.map { "\($0.productIdentifier) \($0.price)" })
            if !response.invalidProductIdentifiers.isEmpty {
                print("Xsolla invalid SKUs:", response.invalidProductIdentifiers)
            }
            self.onChange?()
        }
    }

    func request(_ request: SKRequest, didFailWithError error: Error) {
        print("Xsolla catalog failed:", error)
    }

    // MARK: Transactions

    func paymentQueue(_ queue: SKPaymentQueue, updatedTransactions transactions: [SKPaymentTransaction]) {
        DispatchQueue.main.async {
            for t in transactions { self.handle(t) }
        }
    }

    private func handle(_ t: SKPaymentTransaction) {
        switch t.transactionState {
        case .purchased:
            // Not sold by this game: never award or finish it (finishing would consume it).
            guard Self.skus.contains(t.payment.productIdentifier) else { return }
            if Self.serverGrants || alreadyAwarded(t) {
                // Backend grants, or awarded before: finish without validating or awarding.
                SKPaymentQueue.default().finishTransaction(t)
                if t.original == nil { purchaseDone() } else { onChange?() }   // refresh from your backend / save
                return
            }
            validate(t, attempt: 1)
        case .failed:
            if (t.error as? SKXError)?.errorCode != .paymentCancelled {
                print("Xsolla purchase failed:", t.error as Any)   // if it was paid, the next restore delivers it
            }
            SKPaymentQueue.default().finishTransaction(t)
            purchaseDone()
        default:
            break                    // .purchasing, .deferred: never finish
        }
    }

    private func validate(_ t: SKPaymentTransaction, attempt: Int) {
        SKPaymentQueue.default().validateTransaction(t) { isValid, error in
            DispatchQueue.main.async {
                if isValid, error == nil {
                    self.awardAndFinish(t)
                } else if attempt == 1, let error,
                          !(error as NSError).domain.hasSuffix("ValidationError") {   // network: one more try
                    DispatchQueue.main.asyncAfter(deadline: .now() + .seconds(2)) {
                        self.validate(t, attempt: attempt + 1)
                    }
                } else {
                    // Not awarded and left unfinished: finishing would consume units the player owns.
                    print("Xsolla validation failed:", error as Any)
                    if t.original == nil { self.purchaseDone() }
                }
            }
        }
    }

    private func alreadyAwarded(_ t: SKPaymentTransaction) -> Bool {
        let sku = t.payment.productIdentifier
        if Self.nonConsumables.contains(sku) { return t.original != nil && isUnlocked(sku) }
        guard Self.eventsApi, let orderId = t.transactionIdentifier else { return false }
        return (save.stringArray(forKey: "xsollaAwarded") ?? []).contains("\(orderId)/\(sku)")
    }

    private func awardAndFinish(_ t: SKPaymentTransaction) {
        let sku = t.payment.productIdentifier
        let units = max(t.payment.quantity, 1)   // a restore from the Inventory carries every unit held
        if Self.nonConsumables.contains(sku) {
            if !isUnlocked(sku) { save.set(true, forKey: "unlocked:\(sku)") }   // once per SKU
        } else if Self.eventsApi, let orderId = t.transactionIdentifier {
            var ledger = Set(save.stringArray(forKey: "xsollaAwarded") ?? [])
            if ledger.insert("\(orderId)/\(sku)").inserted {
                award(sku, units)
                save.set(Array(ledger), forKey: "xsollaAwarded")   // same save as the award
            }
        } else {
            award(sku, units)
        }
        // Flush the game's save here, before finishing.
        SKPaymentQueue.default().finishTransaction(t)   // consumes consumables on the server, in the background
        print("Xsolla purchase validated:", sku, "x\(units)", t.original != nil ? "(restored)" : "")
        if t.original == nil { purchaseDone() } else { onChange?() }
    }

    private func purchaseDone() {
        purchaseOpen = false
        onChange?()
    }

    private func award(_ sku: String, _ units: Int) {
        // Grant `units` of `sku` in the game's saved state (UserDefaults stands in here).
        save.set(save.integer(forKey: "balance:\(sku)") + units, forKey: "balance:\(sku)")
    }
}
```

## Run it and make the first test payment

Once it builds, run the app and complete one sandbox purchase end to end. Use an iOS Simulator
unless the developer asks for a device.

**With the Xcode MCP:** `DeviceInteractionStartWorkspaceSession` (early: it boots the simulator) →
`DeviceInteractionInstallAndRun` → read `GetConsoleOutput` with `pattern: "Xsolla"` for step 2 →
`DeviceInteractionSynthesize` for steps 3–5 (tap the app's buttons at the hierarchy's `hitPoint`)
→ `DeviceInteractionEndSession`. For step 6, `StopProject` stops the app and `DeviceInteractionInstallAndRun`
starts it again. Then follow the checks in the steps below.

**Command line:** start long-running commands (log streams, the app console) in the background with
output to a file, and read the file; don't wait on them in the foreground.

1. **Build and launch on a simulator:**
   - Pick an iPhone simulator: `xcrun simctl list devices available`; note its UDID.
   - Boot and show it: `xcrun simctl bootstatus <udid> -b` (boots it if needed, waits), `open -a Simulator`.
   - Build: `xcodebuild -scheme <scheme> -configuration Debug -destination 'platform=iOS Simulator,id=<udid>' -derivedDataPath <build dir> build`
     (add `-workspace` or `-project`). Bundle ID: `PRODUCT_BUNDLE_IDENTIFIER` from `-showBuildSettings`.
   - Install: `xcrun simctl install <udid> <build dir>/Build/Products/Debug-iphonesimulator/<App>.app`.
   - SDK log: `xcrun simctl spawn <udid> log stream --level debug --predicate 'subsystem == "com.xsolla.mobilesdk"' > xsolla-sdk.log 2>&1 &`
   - Launch: `xcrun simctl launch --console-pty --terminate-running-process <udid> <bundle id> > app.log 2>&1 &`
   - Device instead: it needs the developer's signing team, so ask first. Build with
     `-destination 'platform=iOS,id=<device id>'` (`Debug-iphoneos`), install with
     `xcrun devicectl device install app --device <device id> <path to .app>`, launch with
     `xcrun devicectl device process launch --console --device <device id> <bundle id> > app.log 2>&1 &`.
2. **Catalog:** `app.log` shows `Xsolla products:` with every SKU and a price. `Xsolla catalog failed`
   or invalid SKUs instead: read `xsolla-sdk.log` (values can show as `<private>`; the app's own
   lines in `app.log` still carry the error) and match `testing.md` → Common errors (Device ID
   login, IDs, SKUs not available) before changing code.
3. **Buy** the test SKU. No button for it yet: add a temporary debug button and say so.
4. **Pay** in Pay Station with the successful card from the test cards page (`testing.md` → Test
   cards): read the page for the number; don't write one from memory. Pay Station may also ask for
   a ZIP code and an email: any valid-looking values work in sandbox.
5. **Return:** in-app Pay Station closes by itself after paying; in the external browser, tap the
   button that returns to the game and confirm opening the app.
   `app.log` shows `Xsolla purchase validated: <SKU>`, and the balance went up once.
6. **Kill and relaunch** (`testing.md` → Test matrix step 4): pay, then
   `xcrun simctl terminate <udid> <bundle id>` before returning to the game; relaunch. The log shows
   one `Xsolla purchase validated: <SKU> … (restored)` and the balance went up once. If the live
   line appeared before you could terminate, the purchase settled live: the relaunch must then show
   no restore of it and no second award. Either result is a pass; say which one you saw.
7. **Clean up:** stop the background `log stream` and app console processes you started (by their
   PIDs) when you're done.

Can you tap and type in the Simulator (Xcode's MCP, XcodeBuildMCP, a simulator UI tool)? Do steps
3–6 yourself; it's a sandbox in a simulator. Pay Station is a web page: its fields aren't in the
accessibility tree, so tap by screenshot coordinates and fill one field per action, with a
screenshot after each (focus moves to the next field by itself and the page scrolls). A card saved
in an earlier payment shows under **Saved**: pay with it. Otherwise tell the developer exactly what to tap and
enter, wait, then read the logs. Test cards work only while `useSandbox = true`.

## Done when

Copy this list into your task list and check each item on evidence you observed:

- [ ] Builds for Debug **and** Release (`xcodebuild -configuration Release`, a simulator destination is enough; with the MCP, `BuildProject` covers the scheme's configuration only).
- [ ] The built app's `Info.plist` has the scheme: `plutil -p <App>.app/Info.plist` shows `CFBundleURLTypes` with the bundle ID.
- [ ] `import XsollaMobileSDK` in every file using the SDK, `import StoreKit` in none of them; every new file is in the app target (it builds into the app).
- [ ] `enablePayments = true`, `useSandbox = true`, debug logging only in Debug, `start` + observer once at launch.
- [ ] URL handling for the app's life cycle (swizzling, or `open(url:)` forwarded).
- [ ] Catalog log lists every SKU with a price; no invalid SKUs.
- [ ] Sandbox purchase with a test card: back in the app, `.purchased`, validated, awarded once, finished.
- [ ] Cancel → `.failed` / `.paymentCancelled`, nothing awarded, no error UI.
- [ ] Killed right after paying, relaunched → awarded once in total (restored, or settled live before the kill).
- [ ] One-time unlocks: granted once per SKU, finished, purchase button disabled while unlocked.
- [ ] SKUs the game doesn't sell are skipped on restore; failed validation leaves the transaction unfinished.
- [ ] No `Application doesn't support … scheme` and no SDK errors in `xsolla-sdk.log`.

## Sources

SDK + changelog: https://github.com/xsolla/xsolla-sdk-ios · Docs (`https://developers.xsolla.com/sdk/` +):
`mobilesdk/quick-start/ios` · `mobilesdk/sdk/installation/ios` · `mobilesdk/sdk/configuration/ios` ·
`mobilesdk/sdk/initialization/ios` · `mobilesdk/sdk/purchase/ios` · `mobilesdk/sdk/validation/ios` ·
`mobilesdk/sdk/testing/ios` · `mobilesdk/sdk/troubleshooting/ios` · `mobilesdk/sdk/advanced/ios-storefront` ·
`mobilesdk/sdk/advanced/ios-universal-links` · `mobilesdk/buy-button/ios` · `compliance/ios` · `publisher-account/login` ·
Events API: `mobilesdk/sdk/configuration/ios#using-xsolla-events-api-for-restoration`,
`publisher-account/webhooks#enabling-xsolla-events-api`

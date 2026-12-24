# Android — migrating and upgrading

Load when *Detect first* in [`android.md`](android.md) finds Google Play Billing (or a layer over
it), an older `com.xsolla.android:mobile` or the legacy Xsolla Android SDK; it belongs to
`android.md`, which holds the sections it names (Install, Restore, *Granting exactly once*, …).

## Migrating from Google Play Billing

Swapping the imports is not enough. Rework these (also when replacing a layer such as RevenueCat):

| GPB code | Xsolla SDK |
|---|---|
| `enablePendingPurchases(…)`, `PendingPurchasesParams` | Delete: pending purchases are always on. |
| `acknowledgePurchase`, `AcknowledgePurchaseParams` | `consumeAsync` for consumables; nothing for one-time unlocks (Validate, award, finish → One-time unlocks). |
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

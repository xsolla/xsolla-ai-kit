# Validation, granting and restore

**Contents:** Two ways to decide that a purchase is real · Webhook model · Where restored
purchases come from (Inventory vs Events, decision rule) · Award exactly once · Migrating a live
project from Inventory API to Events API

Applies to every platform. The calls are named in each platform reference. This file covers
**which model to choose** and how the pieces interact.

## Two ways to decide that a purchase is real

| | Server-side (webhooks) | Client-side (SDK call) |
|---|---|---|
| Who decides | Developer's backend, from data Xsolla pushes to it | The game client, by asking Xsolla services |
| Call / event | `order_paid` webhook (newer projects) | Android `validateAsync` · iOS `validateTransaction` · Unity `ValidatePurchase` / IAP store-extension validator |
| Can be bypassed by a modified client | No | Yes |
| Needs a backend | Yes → `webhooks-impl` | No |
| Use for | Anything with real value, production | Prototypes, low-value items, games with no backend |

**Recommend server-side for production.** In that flow the client callbacks still fire, but they
drive **UI only**: spinner, confirmation, store refresh. The entitlement comes from the backend. Do
not grant twice: if the backend grants on `order_paid`, the client must not grant too.

Client-side validation is still worth doing when there is no backend. Always gate the award on
it: validate, **then** award, **then** consume / finish. A failed validation grants nothing and is
not consumed.

iOS: restored purchases arrive as `.purchased` (not `.restored`) with `transaction.original` set,
so they go through the same observer code. Under Inventory API, `validateTransaction` accepts
them **without a server check**, because there is no order to check against: one transaction per
consumable SKU, carrying every unit the player holds; a legacy `non_consumable` is never restored. Under the
Events API they carry the original order and are validated normally. To restore on demand (a "Restore"
button, only under the Events API or server granting: under the Inventory API it can award twice), use `SKPaymentQueue.default().restoreUnfinishedPurchases { error in … }` (3.9.0+).
`restoreCompletedTransactions()` does nothing. Details: `ios-swift.md` → Restore.

Android: `validateAsync` checks only that the order is paid. Inventory-restored purchases
(`Purchase.Origin.INVENTORY_RESTORE`) have no order and pass without a server check, as on iOS.

## Webhook model (server-side)

Which webhooks the project receives depends on when it was registered:

| Project registered | Receives | Note |
|---|---|---|
| After 22 Jan 2025 | `order_paid`, `order_canceled` | Do **not** process `payment` / `refund` |
| Before 22 Jan 2025 | `payment`, `refund` + `order_paid` / `order_canceled` with item data | Legacy model |

Check: Publisher Account → **Project settings** → **Webhooks**. If the test section shows only
`order_paid` examples, the project is on the new model. Signature check, responses, retries and
`user_validation` are covered in `webhooks-impl`.

## Where restored purchases come from

A purchase is "restored" when the SDK delivers it again on a later launch, for example because
the app was killed after payment and before consume / finish. The SDK can read outstanding
purchases from one of two Xsolla backends:

| | Inventory API (default) | Events API |
|---|---|---|
| Turned on by | nothing (default) | Publisher Account toggle **and** SDK config, both required |
| Order / invoice IDs | Not stored; the SDK synthesizes them locally | Stored, returned in full |
| Purchase time | None (Android `getPurchaseTime()` is `0`) | Real timestamp |
| One record is | A SKU and how many the player owns | One payment |
| Bundles, virtual currency packages | Only what the bundle granted | Android: one purchase per content item. iOS, Unity Windows/macOS/WebGL: one purchase, the order's first line only; consuming it marks the whole order processed, so the other lines never arrive |
| Webhooks | Still work | **Disabled for the project**: turning on the Events API disables the project's webhooks |

Enable the Events API:
1. Xsolla enables the Events API for the merchant first. New projects start on **Use webhooks**,
   and for most merchants **Use API**, often the whole **Integration settings** tab, doesn't show
   until then: the developer asks their Customer Success Manager (csm@xsolla.com). Then Publisher
   Account → **Project settings** → **Integration settings** → **Use API** → **Save** (Business
   Account: **Settings** → **Integrations**). Saving it also turns off the project's webhooks.
2. In the client config: Android
   `.withEvents(Config.Integration.Xsolla.Events.newBuilder().build())` on the Xsolla integration
   (not `Config.Integration.Events`, which the published doc shows and which doesn't compile), iOS
   `settings.useEventsApiForPurchaseRestoration = true`, Unity
   `SetWebhooksMode(XsollaClientSettings.WebhooksMode.EventsApi)` on the settings builder (`unity.md` →
   Restore). Turning on only one side doesn't work. If the SDK uses the Events API but the
   project toggle is off, restoration always comes back empty.

Decision rule. The Inventory API is the default in every case; the Events API is opt-in.
- **Has a backend that grants on webhooks** → keep Inventory API (default) and grant on the
  server only. The client validates for UI and **never awards**, live or restored. Who consumes:
  - **Client consumes (default):** every delivered purchase, live or restored, goes to consume /
    finish without an award. Android: keep the restore query on connect, minus the award
    (`android.md` → Validate, award, finish). iOS and Unity: nothing to change.
  - **Backend consumes:** turn local restoration off so the client neither restores nor consumes
    on the server: iOS `useLocalPurchaseRestoration = false`, Unity
    `SetLocalPurchasesRestore(false)` (on Android builds it stops only the restore, so also drop
    the `ConsumeProduct` call). Android has no such switch: drop the client consume and the
    restore query. The backend must then consume each order; confirm this mode with Xsolla first,
    or the player's Xsolla inventory keeps growing.
- **No backend** → the **Inventory API** (default), new project or not. Award exactly once by
  the platform reference's Inventory rules (Award exactly once, below).
- **Live project already on Inventory API** → keep it. Don't switch casually. See below.
- **Events API: opt-in only**, when the developer asks for it for one of two reasons: bundles or
  virtual currency packages sold with no backend (on Android and iOS the Inventory API can't
  restore a bundle, table above), or exactly-once delivery from a ledger of real order IDs.
  **Bundles: Android only.** On iOS and Unity Windows/macOS/WebGL the Events API delivers an
  order's first line only and loses the rest (table above). There, grant bundles from a backend on
  `order_paid` (Inventory API), or ask the developer whether to sell them on Android only. Never
  recommend it as the default: it needs Xsolla to enable it for the merchant, and it works only
  with both sides on (step 1 and step 2 above). With only the SDK side, every restore comes back
  empty and a paid purchase is never delivered. The Publisher Account switch is the developer's.
  **Check before any code relies on it.** The developer confirms **Use API** is selected and
  saved. Then, with the SDK in Events mode, make one sandbox purchase and kill the app after
  paying, before the purchase is granted or consumed. On the next launch it must come back from
  the restore. If it doesn't, check the switch first, and stay on the Inventory API until it passes.

Ask in plain words, one line per option, the recommended one first:
- "Standard (recommended): an unfinished purchase comes back on the next launch. Nothing to turn
  on." → Inventory API.
- "My server grants the items" (only when a backend receives webhooks) → server granting.
- "Exactly-once delivery, or bundles sold with no server (Android only): your Xsolla manager enables it for
  your account, you switch it on in Publisher Account (that disables the project's webhooks), and
  we test one interrupted sandbox purchase first." → Events API, behind the check above.
- "Not sure, decide later" → the Inventory API. Switching before launch is easy; after launch it
  replays every earlier payment (below).

## Award exactly once

- Route the live purchase callback **and** the restore path into the same award function: award
  the purchase's quantity of its SKU, then consume / finish. A bundle can arrive as several
  purchases (one per content item) that share one order ID (Events API: Android only).
- Android: run the restore query (`queryPurchasesAsync`) after every successful connect. The SDK
  doesn't replay older purchases on its own.
- Under the Events API, de-duplicate on a ledger keyed by **order ID + SKU** (order ID alone drops
  every bundle item after the first). Android: the order ID is `getOriginalOrderId()`;
  `getOrderId()` is the invoice ID and is null for free items. A purchase already in the ledger is not awarded again but
  is still consumed / finished.
- Under Inventory API no restored ID is a ledger key: Android derives it from the SKU and its
  position (a later unit reuses an earlier one's ID); other platforms make a new one per restore
  or give none. Award and consume together, and make the consume survive a crash (the platform
  reference → Validate, award, finish has the details and exact steps).
- Android 3.0.56+: a purchase from the current session reports `Purchase.Origin.LIVE` and
  `isRestored() == false`. Replays from the event backlog report `EVENTS_RESTORE`. Use this to
  skip "first purchase" UI on replays, never to skip the award itself.

## Migrating a live project from Inventory API to Events API

Per the Xsolla docs, on the first launch after switching the Events API returns the **whole**
recorded history, while
the inventory may still owe unconsumed goods. The two can't be matched, because inventory
records carry no order ID or timestamp. Options:

- **A — client migration build:** start in Inventory mode, consume and award everything
  outstanding, write a persistent "drained" marker, re-initialize in Events mode, and discard
  (consume without awarding) events dated before the drain. Reaches only players who install the
  build. The marker is lost on reinstall.
- **B — settled on Xsolla's side:** arranged per project through the integration manager.

Either way, expect a few double or missed awards. Tell the developer to have a support and
compensation path ready **before** switching. Don't start this migration without the developer's
explicit go-ahead.

Checked against the SDK source: Unity SDK 3.1.28, Android SDK 3.1.11 and iOS SDK 3.16.0 · December 2026.

Source: Events API per platform: Android
https://developers.xsolla.com/sdk/mobilesdk/addendum/android/inventory-vs-events-api (and
https://developers.xsolla.com/sdk/mobilesdk/sdk/configuration/android#xsolla-events-api), iOS
https://developers.xsolla.com/sdk/mobilesdk/sdk/configuration/ios#using-xsolla-events-api-for-restoration,
Unity https://developers.xsolla.com/sdk/unity/sdk/configuration#using-xsolla-events-api-for-restoration;
Publisher Account toggle
https://developers.xsolla.com/sdk/publisher-account/webhooks#enabling-xsolla-events-api ·
https://developers.xsolla.com/sdk/publisher-account/webhooks ·
https://developers.xsolla.com/sdk/mobilesdk/sdk/validation/android ·
https://developers.xsolla.com/sdk/mobilesdk/sdk/validation/ios ·
https://developers.xsolla.com/sdk/unity/sdk/validation

# Testing in sandbox

**Contents:** Sandbox and logging switches · Test cards · Sandbox access policy · Test matrix ·
Driving a test without a person · Optional: in-game test checklist · Common errors

A purchase integration is verified only by a **completed sandbox purchase that the game
validated, awarded and consumed / finished**. "The payment page opened" doesn't count. Report what
you actually observed: the log lines, the awarded item, the purchase no longer pending.

## Sandbox and logging switches

| Platform | Sandbox on | Verbose logs |
|---|---|---|
| Android | Java `Config.Common.getDefault().withSandboxEnabled(true)`, Kotlin `ConfigWithoutIntegration.Common.getDefault()…` | `.withLogLevel(LogLevel.DEBUG)`, optionally `.withDebugEnabled(true)` |
| iOS | `settings.useSandbox = true` (**default is `true`**) | `settings.logLevel = .debug` |
| Unity | `XsollaStoreClientConfiguration.Builder…SetSandbox(true)` (default off) | `.SetLogLevel(XsollaLogLevel.Debug)` in debug builds only; `.SetSecretsObfuscated(true)` always |

Before going live, flip all of them: sandbox **off**, logs at error / none (Android has no `NONE`:
use `LogLevel.ERROR`, from `com.xsolla.android.mobile`). iOS defaults to
sandbox, so a release build that never sets `useSandbox = false` stays in sandbox.

## Test cards

Use the Pay Station test cards: https://developers.xsolla.com/doc/pay-station/testing/test-cards

- Give the developer this link, never card numbers, expiry dates or CVCs written from memory: the
  page is the current list.
- They work **only in sandbox**.
- To check 3-D Secure and declines, use the matching cards from the same page, not only the
  "success" card.

## Sandbox access policy

Before the first real payment, anyone can pay in sandbox. **After the first real payment**, a
strict sandbox policy takes effect: sandbox payments work only for users listed in Publisher
Account → **Company settings** → **Users** (on a Business Account, **Settings** → **Members**). If
sandbox payments suddenly fail on a live project, check this first.

## Test matrix (run in order)

1. **Happy path:** buy a consumable with the success card → the handler receives it → validation
   passes → item awarded → consumed / finished. Buy the same SKU again: it must not fail with
   "already owned". Android: that check proves nothing, because the SDK never reports "already
   owned". Instead, relaunch (or reconnect) and confirm the restore query (`queryPurchasesAsync`)
   returns nothing and nothing is awarded again.
   Android: if the game sells bundles or currency packages, buy one too: every item in it is
   awarded, at its quantity. Android, iOS and Unity: a one-time unlock is unlocked once, never consumed (iOS: finished, which consumes a limit-1 one under the Inventory API; see the platform reference); after a relaunch it
   is still unlocked and its purchase button stays disabled. It can be bought once per player, so a
   repeat test needs a new player (on Android `RANDOM_UUID`, otherwise another device).
2. **Cancel:** close Pay Station without paying → the cancel / user-cancelled path, nothing
   awarded, no error dialog for the player.
3. **Decline:** a declining test card → the failure path, nothing awarded. iOS: the transaction is
   still finished. Android: by default this reports `USER_CANCELED`, like a cancel; it reports
   `ERROR` only with `withQueryCancellationReasonEnabled(true)` (`android.md` → Errors).
4. **Interrupted:** pay, then kill the app before the purchase is consumed. Relaunch → the purchase
   is delivered as restored and awarded **once**. Kill the process for real (force stop, or
   `adb shell am force-stop <package>` on Android); rotating the screen or leaving the Activity
   doesn't test this. Also leave Pay Station for a bank 3-D Secure app and come back. Unity: test
   this on a device build (`unity.md` → Platform notes); stopping Play mode isn't a kill. On
   Android with Device ID login, test on the same device and signing key: another device is
   another player. The first restore of a fresh install should return nothing;
   if it returns purchases, another app signed with the same key (every local debug build shares
   one) already uses this player on this project (`android.md` → Device ID identity).
5. **Return to app (iOS / external browser):** after paying in the browser the player lands back in
   the game (URL scheme works).
6. **Server grant (if a backend exists):** `order_paid` arrives for the sandbox order and the
   backend grants. The client does not grant a second time.

## Driving a test without a person

The agent can build and launch the app, and on a **simulator or emulator** it can make the sandbox
payment itself when it has a tool that taps and types there (Xcode's MCP, XcodeBuildMCP, a
simulator or emulator UI tool). Pay Station in sandbox takes only test cards, so nothing real is
charged. Read the card from the test cards page (above) when you need it. iOS: `ios-swift.md` →
*Run it and make the first test payment* has the commands (build, install, SDK log stream, launch)
and the log lines to check.

On a **real device**, or without such a tool, don't fill card details through automation unless the
developer set that up. Tell the developer exactly what to tap and enter, wait for them, then check
the logs and the game state yourself.

**Unity on Windows / macOS standalone and in the Editor**, Pay Station opens in the system browser,
and the developer pays there. The SDK tracks the order for 10 minutes; a completion after that
arrives in `OnRestore` only with the Events API on, and with the Inventory API (default) at the next `Initialize` or `RestorePurchases` (`unity.md` → Platform notes). For a payment you make end to end, use the
WebGL build in a browser you can drive, or an Android emulator / iOS simulator (above).

## Optional: in-game test checklist

Offer it once the sandbox purchase works; skipped unless the developer wants it. Run it in a debug
build (the Editor for what it can show; restores and kills on a device build). Each item goes into
the closing report with its evidence (a log line, an order ID from **Transaction search**) or
"not tested":

- Initialize succeeds, and the SDK log lists every SKU the game sells in the loaded catalog.
- Prices on screen come from the catalog (`formattedPrice` or the platform's equivalent).
- Test matrix 1–3: happy path, cancel, decline, each with its outcome.
- Test matrix 4 on a device build: the interrupted purchase is awarded once after the relaunch.
- A one-time unlock, if sold: unlocked once, still unlocked after a relaunch.
- The Buy Button, if added: the checkout opens, the player returns, the item arrives.
- The release build: errors-only logs and token masking (Phase 2), the sandbox flag in one place for Phase 6.

## Common errors

| Symptom | Likely cause | Fix |
|---|---|---|
| Initialization / login fails (auth error; "Authentication via device disabled for this Login project", code `003-054`; Unity reports `Unknown`) | **Login with device ID** is off in the Login project, or the Login ID is wrong | Turn it on (SKILL.md → Prerequisites); copy the Login ID from Players → Login → Dashboard |
| A SKU is missing from the loaded catalog | The SKU isn't a virtual item in the catalog, or isn't **Available**, or there's a currency mismatch across items. Created moments ago: on Android the SDK keeps a missing SKU cached in memory for up to 1 hour, so re-check after relaunching the game (Unity can shorten it with `ProductFetchSettings.SetCacheTtlMillis`, Android only); Windows, macOS and WebGL don't cache products, so a re-check sees changes at once | Fix it in Publisher Account → Items catalog → All items, or with `catalog-design` |
| Test card declined | Sandbox is off, or the strict sandbox policy is active (see above) | Turn sandbox on; add the tester under Company settings → Users (Business Account: Settings → Members) |
| iOS: nothing happens on purchase | `enablePayments` not set, or `import StoreKit` used instead of `XsollaMobileSDK` | See `ios-swift.md` → Pitfalls |
| iOS: purchases fail with "not logged in" | No transaction observer added: sign-in starts only after `add(observer)` | Add the observer right after `start(settings)` |
| Unity: works in Play mode, fails on an Android build | EDM4U didn't resolve `com.xsolla.android:mobile`, or Minimum API Level < 24 | `unity.md` → Install → Android dependencies |
| Unity IAP: `XsollaPurchasingModule` not found (CS0234 / CS0246 on `Xsolla.SDK.UnityPurchasing`) | Unity IAP outside 4.13 – <5.0, so the module is compiled out | 4.x: `unity-iap.md` → Prerequisite: Unity IAP version. 5.x: `unity-iap5.md` |
| iOS: the player is stuck in the browser after paying | URL scheme not registered | `ios-swift.md` → URL scheme |
| iOS: empty catalog, no error | Wrong Project ID, or the SKUs aren't available virtual items (bundles and currency packages never load on iOS) | Check the `Xsolla invalid SKUs:` log line; SKILL.md → Phase 2 → *Check the SKUs* |
| iOS: an item is awarded again after a relaunch | The transaction wasn't finished, or its background consume didn't reach the server (Inventory API) | Finish after every award; `ios-swift.md` → Award exactly once |
| iOS: a "Remove Ads"-type unlock is gone after reinstalling | The Inventory restore doesn't deliver a legacy `non_consumable`, and a reinstall is a new device-ID player | Keep unlocks in the game's save; accounts + server granting to carry them over |
| Android: `ITEM_UNAVAILABLE` on purchase or catalog query | A bare virtual-currency SKU bought (sell a virtual currency **package** instead), or every requested SKU missing / unavailable | `android.md` → Errors |
| Android: `DEVELOPER_ERROR` | API misuse, e.g. `startConnection` while already connecting, or consuming more units than owned | `android.md` → Errors |
| Android: `ERROR` right after a successful connect | Sign-in runs on the first call, not at setup: Device ID login off, or wrong Login ID. Also any call made before the client connected | `android.md` → Configure & initialize |
| Android: a callback never fires | The client was closed (`endConnection()`) while the call was in flight; closed clients drop callbacks | One app-wide client; `android.md` → Configure & initialize |
| Purchase delivered again on every launch | Never consumed / finished | Consume / finish after awarding, in one place |
| Restore always empty under the Events API, paid items never arrive | The project toggle is off, or the Events API returns no events for paid orders (seen in sandbox) | Turn the toggle on; if it is on, go back to the Inventory API (`validation-and-restore.md` → Decision rule) |

Platform troubleshooting: https://developers.xsolla.com/sdk/mobilesdk/sdk/troubleshooting/ios

Checked against the SDK source: Unity SDK 3.1.28, Android SDK 3.1.11 and iOS SDK 3.16.0 · December 2026.

Source: https://developers.xsolla.com/sdk/mobilesdk/sdk/testing/android ·
https://developers.xsolla.com/sdk/mobilesdk/sdk/testing/ios ·
https://developers.xsolla.com/sdk/unity/sdk/testing ·
https://developers.xsolla.com/sdk/publisher-account/gotolive

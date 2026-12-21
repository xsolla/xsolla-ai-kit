# Buy Button

**Contents:** No Web Shop yet · Where link-outs are allowed · Buy Button Solution — turn it on ·
Web Shop link-out — code · Done when

"Buy Button" covers two different features. Find out which one the developer means:

| | **Buy Button Solution** | **Web Shop link-out** |
|---|---|---|
| What happens | The SDK's normal Pay Station flow, with orders marked as Buy Button orders (the docs call it a native payment UI; the Android and Unity source, and on iOS the native source, show the flag only tags the order) | The SDK opens the developer's Xsolla **Web Shop** in the browser for one SKU |
| SDK purchase callbacks | Fire as usual: validate, award, consume | Native Android and iOS: none for the payment; the call only reports whether the shop opened (`launchBillingFlow`'s callback, `purchase(withSKU:)`'s return value). Unity: *Unity: the link-out's callback* below |
| Fulfillment | Same as any SDK purchase | Server-side (webhooks → `webhooks-impl`) or the Web Shop's own processes. Unity: also a later restore, below |
| Needs a Web Shop | No | Yes (none yet: *No Web Shop yet* below) |
| Code change | One config flag | Config + a purchase call per item |

**No backend?** Ask before writing a link-out. On native Android and iOS its purchases reach the
game only through webhooks (or Web Shop accounts the game reads), so a game with no server and no
player accounts can sell through the link-out but never deliver the item. Tell the developer that,
and offer the Buy Button Solution instead: the SDK purchase flow with checkout in the external
browser where link-outs are allowed (iOS `openExternalBrowser = true`), plus the Buy Button flag
below. The SDK's callbacks then deliver the item on the device. Build the link-out only if they
add a backend (→ `webhooks-impl`) or confirm the shop already fulfills on its own. Unity on
Android, Windows, macOS and WebGL differs (below).

**Unity: the link-out's callback.** Checked in the 3.1.28 source (Android native 3.1.11, iOS
native 3.16.0):
- Windows, macOS, WebGL: with the Events API on, the SDK tracks the order and the
  `PurchaseProduct` callback reports success once it is paid; award it as any purchase. Without
  it (the Inventory API, the default), nothing tracks the order: the callback gets no result for
  the payment (at most `Aborted` when the session ends), and only a later restore delivers it.
- Android: the callback answers only a link-out that failed to open; a paid one arrives with a
  later restore.
- iOS: the callback answers at once: `Cancelled` ("Opened Web Shop") when the shop opened, an
  internal error when it didn't. Don't treat that `Cancelled` as the player cancelling. The
  payment never comes back through the callback.

On every platform but iOS (there Web Shop mode skips sign-in and restore: `RestorePurchases` fails,
so a link-out purchase needs a backend, as on native iOS), a restore delivers a Web Shop purchase only when it lands on the player the game signed in: the
Web Shop uses the game's Login project, and the player signs in there with the same account. Then
no backend is needed. So, on the Inventory default: don't keep the purchase button blocked
waiting for the callback; treat the link-out as finished once the shop opened, and run
`RestorePurchases` when the player comes back to the game (`OnApplicationFocus(true)`, or the
return URL), through the same award path (`unity.md` → Validate, award, finish). Test it with
one sandbox purchase in the shop before relying on it.

## No Web Shop yet

The link-out needs one first. Check with the developer (or the request, or an earlier kit skill
in this session) whether the project has a Web Shop. If not, offer `nocode-shop-setup` (hosted by
Xsolla) up front, or `shop-setup` (coded). The SDK and the Web Shop sell from the same catalog, so
a catalog change reaches both at once.

Handing off to `nocode-shop-setup`:
- Pass the game's Login project ID (the one in the SDK config) and ask for the site to sign
  players in with it. Afterwards, check that the new site uses that Login project: the kit's
  tooling once gave a new site another Login project of the merchant, and link-out purchases
  then can't reach the game's player. If it differs, the developer switches the site's Login
  project before the link-out is built.
- Warn the developer when it returns: `nocode-shop-setup` set the Xsolla CLI to live and to its
  project (`xsolla config set sandbox false`, plus the merchant and project), and the CLI config
  keeps that. Every later `xsolla` command, in this session and others, reaches the live
  project, payments and refunds included. Repeat its undo: `xsolla config set sandbox true`, and
  `xsolla config set merchant-id <id>` / `xsolla config set project-id <id>` with the previous
  IDs. This skill still never changes the CLI config itself; its hard stop doesn't cover what
  `nocode-shop-setup` does under its own rules.

## Where link-outs are allowed

Check the storefront country before showing a link-out or external payment:

- **iOS:** the US, Japan, Brazil and the EU let apps direct players to external web payments.
  In Japan, Brazil and the EU these transactions carry an Apple commission and must be reported
  to Apple. Storefront detection: `ios-swift.md` → Regional rules.
- **Android:** US Google Play apps may link out and offer alternative billing (effective
  29 Oct 2025). Some programs carry a Google commission and must be reported. Detect the Google
  Play storefront country first:
  https://developers.xsolla.com/sdk/mobilesdk/sdk/advanced/detect-gpb-storefront-android
- **Unity:** same rules. Storefront helpers:
  https://developers.xsolla.com/sdk/unity/sdk/advanced/detect-gpb-storefront-android ·
  https://developers.xsolla.com/sdk/unity/sdk/advanced/ios-storefront

State the facts above. Don't give legal advice. For anything outside these markets, point the
developer to https://developers.xsolla.com/sdk/compliance/ios and
https://developers.xsolla.com/sdk/compliance/android and their own counsel.

## Buy Button Solution — turn it on

| Platform | Setting |
|---|---|
| Android | `ConfigWithoutIntegration.Payments.getDefault().withBuyButtonSolutionEnabled(true)` |
| iOS | `settings.useBuyButtonSolution = true` (Obj-C `settings.useBuyButtonSolution = YES;`) |
| Unity | `XsollaClientSettings.Builder` (or `XsollaStoreClientSettings.Builder`) `.SetUseBuyButtonSolution(true)`, and keep `XsollaClientConfiguration.SimpleMode.Off` |

After that, every default purchase flow uses it. Nothing else changes in the purchase code.

Set it whenever the SDK flow is used **as** the Buy Button, i.e. an external-checkout button in a
link-out market (iOS: `openExternalBrowser = true` in a US, JP or BR storefront; in the EU, in-app
or external is the developer's choice, `ios-swift.md` → Regional rules). Without the flag the
flow still works, but the orders aren't marked as Buy Button orders. When the new button replaces
an existing placeholder or store button, remove or rewire the old one.

## Web Shop link-out — code

Placeholders: `<WEBSHOP_URL>` (e.g. `https://yourgame.xsolla.site`), `<USER_ID>` (the player's ID in
the developer's system, used for attribution and webhook matching), `<RETURN_URL>` (a deep link
back into the game, e.g. `yourgame://`).

**Android** (`com.xsolla.android.mobile.WebShop`):

```java
WebShop.launchBillingFlow(context, "<WEBSHOP_URL>", "<SKU>", "<USER_ID>", "<RETURN_URL>",
    result -> result.voidFold(
        err -> Log.e(TAG, "Link-out failed: " + err.message),
        ok  -> Log.d(TAG, "Web Shop opened")));
```

The return URL only brings the player back if an Activity of the game handles it. Add an
intent filter for its scheme (e.g. `yourgame`) to the game's launcher Activity in
`AndroidManifest.xml`:

```xml
<intent-filter>
    <action android:name="android.intent.action.VIEW" />
    <category android:name="android.intent.category.DEFAULT" />
    <category android:name="android.intent.category.BROWSABLE" />
    <data android:scheme="yourgame" />
</intent-filter>
```

There is also an overload that takes `WebShopParams` (builder: `setWebshopUrl`, `setSku`,
`setUserId`, `setRedirectUrl`). Don't run a Web Shop link-out at the same time as a custom-token
payment: the shop's redirect can end that payment's browser session early.

**iOS:**

```swift
settings.setupBuyButtonWebShop(url: URL(string: "<WEBSHOP_URL>")!,
                               userId: "<USER_ID>",
                               returnUrl: "<RETURN_URL>",   // optional
                               openExternally: true)        // default true
// ... start the queue as usual, then per item:
let handledExternally = SKPaymentQueue.default().purchase(withSKU: "<SKU>")
```

Objective-C: `[settings setupBuyButtonWebShopWithUrl:… userId:… returnUrl:… openExternally:YES];`
and `[[SKPaymentQueue defaultQueue] purchaseWithSKU:@"<SKU>"]`. The return URL needs the URL scheme
registered (see `ios-swift.md` → URL scheme).

**Unity:**

```csharp
var settings = XsollaClientSettings.Builder.Create()
    .SetWebShopUrl("<WEBSHOP_URL>")
    .SetRedirectUrl("<RETURN_URL>")
    // ...project / login IDs as usual
    .Build();
var configuration = XsollaClientConfiguration.Builder.Create()
    .SetSettings(settings)
    .SetSimpleMode(XsollaClientConfiguration.SimpleMode.WebShop)
    .SetUserId("<USER_ID>")
    .Build();
```

On Android the bridge refuses to open the shop unless `SetRedirectUrl` and `SetUserId` are both
non-empty.

(The published Unity doc shows `XsollaClientConfiguration.Builder.Builder.Create()`, which is a
typo. Use `Builder.Create()`.)

## Done when

- **Buy Button Solution:** a sandbox purchase completes and still goes through validate → award →
  consume, and the order shows as a Buy Button order in Publisher Account.
- **Link-out:** tapping the button opens the right item's checkout, the player returns to the
  game through `<RETURN_URL>`, and the backend receives `order_paid` for a sandbox purchase
  (Unity with no backend, not iOS: the restore on return awards it once, and the site uses the game's
  Login project).

Checked against the SDK source: Unity SDK 3.1.28, Android SDK 3.1.11 and iOS SDK 3.16.0 · December 2026.

Source: https://developers.xsolla.com/sdk/mobilesdk/buy-button ·
https://developers.xsolla.com/sdk/mobilesdk/buy-button/android ·
https://developers.xsolla.com/sdk/mobilesdk/buy-button/ios ·
https://developers.xsolla.com/sdk/unity/mobile/buy-button ·
https://developers.xsolla.com/solutions/web-shop/other/instant-purchase

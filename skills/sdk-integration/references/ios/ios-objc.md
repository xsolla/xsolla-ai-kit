# iOS (Objective-C) — Xsolla Mobile SDK (SDK 3)

**Contents:** Install & import · Configure & start (storefront gate, URL handling, scenes) · Load
catalog · Purchase · Observer with validation · Obj-C pitfalls · Sources

Shared concepts live in [`ios-swift.md`](ios-swift.md): install steps and version lookup (SPM
only), the `SKPaymentSettings` option table, URL scheme / Info.plist, regional rules and storefront,
validation and restore semantics, error codes, Done-when. This file adds only what differs in Obj-C.

## Install & import

Install as in `ios-swift.md` → Install (Xcode UI, product **XsollaMobileSDK**; wait for the
developer to confirm). No bridging header is needed to consume the Swift framework from Obj-C.

```objectivec
#import <XsollaMobileSDK/StoreKitWrapper.h>
```

- The framework exports its classes to Obj-C with an `SKX` prefix (`SKXPaymentQueue`, `SKXProduct`,
  `SKXPayment`, `SKXMutablePayment`, `SKXPaymentTransaction`, `SKXProductsRequest`,
  `SKXProductsResponse`, protocols `SKXPaymentTransactionObserver`, `SKXProductsRequestDelegate`).
  `StoreKitWrapper.h` typedefs / `#define`s them back to the StoreKit names (`SKPaymentQueue`, …), so
  StoreKit-style code compiles unchanged. Use this import.
- `@import XsollaMobileSDK;` also works but gives **only** the `SKX…` names (the umbrella header does
  not include `StoreKitWrapper.h`). Pick one style per project.
- Names without a wrapper typedef keep their own names: `SKPaymentSettings`, `SKXError`,
  `SKXRestorationError`, `SKXErrorUserInfoKeys`, enums `SKPaymentPlatform`, `SKPaystationTheme`,
  `SKPaystationSize`, `SKLogLevel`, `SKPaymentTransactionState`, `SKError`, `SKRestorationError`;
  SDK-only classes use `XM…` (`XMTokenPayment`, `XMRetryPolicies`).
- **Never `#import <StoreKit/StoreKit.h>` (or `@import StoreKit;`) in the same translation unit**:
  the typedefs and the `SKError` / `SKPaymentTransactionState` enums collide with Apple's.

## Configure & start

```objectivec
static BOOL const kEventsApi = NO;     // YES only once Xsolla enabled it and Use API is saved (validation-and-restore.md)
static BOOL const kServerGrants = NO;  // YES when the backend grants on order_paid: the client never awards

// Designated initializer — Obj-C gets NO default arguments, so all six are required:
SKPaymentSettings *settings = [[SKPaymentSettings alloc] initWithProjectId:<PROJECT_ID>
                                                          loginProjectId:@"<LOGIN_ID>"
                                                                platform:SKPaymentPlatformStandalone
                                                     paystationUIThemeId:SKPaystationThemeAuto
                                                        paystationUISize:SKPaystationSizeMedium
                                                          oAuth2ClientId:0];
// or the short form: [[SKPaymentSettings alloc] initWithProjectId:<PROJECT_ID> loginProjectId:@"<LOGIN_ID>"];

settings.enablePayments = YES;        // REQUIRED (default NO)
settings.useSandbox = YES;            // default YES; NO only at go-live
settings.useEventsApiForPurchaseRestoration = kEventsApi;
// settings.openExternalBrowser      // default NO (in-app); see ios-swift.md → Regional rules
#if DEBUG
settings.logLevel = SKLogLevelDebug;
#else
settings.logLevel = SKLogLevelError;
#endif

[[SKPaymentQueue defaultQueue] startWithSettings:settings];
[[SKPaymentQueue defaultQueue] addTransactionObserver:self];   // REQUIRED, keep self alive
```

Place it in `application:didFinishLaunchingWithOptions:`. Obj-C spellings of options that differ from
Swift: `paymentMethodId` (`NSNumber *`, e.g. `@3175`) instead of `paymentMethod`,
`collectPartnerEventEmailConsentValue` (`NSNumber *`), `visiblePaymentLogoValue` (`NSNumber *`),
`[settings setupBuyButtonWebShopWithUrl:userId:returnUrl:openExternally:]`,
`[settings setupCustomPaystationDomainWithProductionDomain:sandboxDomain:]`. Others keep their names
(`customLoginToken`, `useLocalPurchaseRestoration`, `useEventsApiForPurchaseRestoration`,
`useBuyButtonSolution`, `swizzleUrlHandling`, …).

Storefront gate (only when App Store IAP stays for other countries — ask first, see `ios-swift.md`
→ Regional rules) and manual URL handling (swizzling off):

```objectivec
[SKPaymentQueue loadCurrentStorefrontCountryCodeWithCompletion:^(NSString * _Nullable countryCode) {
    NSSet<NSString *> *external = [NSSet setWithObjects:@"USA", @"JPN", @"BRA", nil];
    settings.enablePayments = countryCode != nil && [external containsObject:countryCode];
    [[SKPaymentQueue defaultQueue] startWithSettings:settings];
    [[SKPaymentQueue defaultQueue] addTransactionObserver:self];
}];
// Alternative distribution: [SKPaymentQueue checkIfRunningInAlternativeDistributionWithCompletion:^(BOOL alt) { … }];

// App without scenes only — iOS doesn't call this once the app has a scene delegate:
- (BOOL)application:(UIApplication *)app openURL:(NSURL *)url
            options:(NSDictionary<UIApplicationOpenURLOptionsKey, id> *)options {
    if ([[SKPaymentQueue defaultQueue] openWithUrl:url]) return YES;   // selector is openWithUrl:
    return NO;
}

// SceneDelegate — app running, and cold start (URL arrives in connectionOptions):
- (void)scene:(UIScene *)scene openURLContexts:(NSSet<UIOpenURLContext *> *)URLContexts {
    for (UIOpenURLContext *context in URLContexts) {
        if (![[SKPaymentQueue defaultQueue] openWithUrl:context.URL]) { /* your own routing */ }
    }
}
- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session
      options:(UISceneConnectionOptions *)connectionOptions {
    // … create the window as usual, then:
    [self scene:scene openURLContexts:connectionOptions.URLContexts];
}
// Orientation: [[SKPaymentQueue defaultQueue] supportedInterfaceOrientationsForWindow:window]
```

**Scenes are required on the current SDK.** An app built with the Xcode 27 SDK that has only an
`AppDelegate` with a `window` (no `UIApplicationSceneManifest`, no scene delegate) doesn't launch
("UIScene life cycle is required"). If the project has no scene delegate, add one (Info.plist
`UIApplicationSceneManifest` + a `UIWindowSceneDelegate` class that creates the window), move URL
routing that the app already does into it, and tell the developer. With swizzling on, the SDK
handles its own URLs in either life cycle; the code above is for swizzling off or for the app's
own links.

## Load catalog

```objectivec
@interface Store () <SKProductsRequestDelegate, SKPaymentTransactionObserver>
@property (nonatomic, strong) SKProductsRequest *request;            // strong: delegate is weak
@property (nonatomic, copy) NSArray<SKProduct *> *products;
@end

- (void)loadProducts {
    self.request = [[SKProductsRequest alloc] initWithProductIdentifiers:self.skus];   // every SKU the game sells
    self.request.delegate = self;
    [self.request start];
}
- (void)productsRequest:(SKProductsRequest *)request didReceiveResponse:(SKProductsResponse *)response {
    self.products = response.products;
    NSLog(@"Xsolla products: %@ invalid SKUs: %@", [response.products valueForKey:@"productIdentifier"],
          response.invalidProductIdentifiers);
}
- (void)request:(SKRequest *)request didFailWithError:(NSError *)error { NSLog(@"Xsolla catalog failed: %@", error); }
```

## Purchase

```objectivec
SKMutablePayment *payment = [SKMutablePayment paymentWithProduct:product];  // or [SKPayment paymentWithProduct:]
// payment.paymentMethodId = @3175;                                         // optional: forces one method
[[SKPaymentQueue defaultQueue] addPayment:payment];                          // main thread
```

`payment.externalTransactionToken = token;` (SDK 3.15.0+) sends Apple's external purchase token
with the order: only when the developer reports external purchases (`ios-swift.md` → Regional rules).

## Observer with validation

Same logic as `ios-swift.md` → *Validate, award, finish* and *Complete example*: validate, award
and save, then finish; skip SKUs the game doesn't sell (and the trade-off it carries); leave a failed validation unfinished;
one-time unlocks once per SKU, then finished; under the Events API a ledger keyed on order ID + SKU, checked before
validating, and no bundles (only one of their items arrives); with `kServerGrants` finish without awarding. **Brace every
`case` that contains a block**: an unbraced block literal in a `case` doesn't compile under ARC
("cannot jump from switch statement to this case label").

```objectivec
- (void)paymentQueue:(SKPaymentQueue *)queue updatedTransactions:(NSArray<SKPaymentTransaction *> *)transactions {
    dispatch_async(dispatch_get_main_queue(), ^{
        for (SKPaymentTransaction *t in transactions) {
            switch (t.transactionState) {
                case SKPaymentTransactionStatePurchased: {
                    // Not sold by this game: never award or finish it (finishing would consume it).
                    if (![self.skus containsObject:t.payment.productIdentifier]) { break; }
                    if (kServerGrants || [self alreadyAwarded:t]) {   // finish without validating or awarding
                        [queue finishTransaction:t];
                        [self purchaseDone:t];
                        break;
                    }
                    [self validate:t attempt:1];
                    break;
                }
                case SKPaymentTransactionStateFailed: {
                    if (t.error.code != SKErrorPaymentCancelled) {
                        NSLog(@"Xsolla purchase failed: %@ (HTTP %@)", t.error,
                              t.error.userInfo[SKXErrorUserInfoKeys.httpStatusCode]);
                    }
                    [queue finishTransaction:t];   // always finish failures
                    [self purchaseDone:t];
                    break;
                }
                default: break;                    // Purchasing / Deferred: never finish
            }
        }
    });
}

- (void)validate:(SKPaymentTransaction *)t attempt:(NSInteger)attempt {
    [[SKPaymentQueue defaultQueue] validateTransaction:t completion:^(BOOL isValid, NSError * _Nullable error) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (isValid && !error) {
                [self awardAndFinish:t];
            } else if (attempt == 1 && error && ![error.domain hasSuffix:@"ValidationError"]) {   // network: one more try
                dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(2 * NSEC_PER_SEC)),
                               dispatch_get_main_queue(), ^{ [self validate:t attempt:attempt + 1]; });
            } else {
                NSLog(@"Xsolla validation failed: %@", error);   // not awarded, left unfinished
                if (!t.originalTransaction) [self purchaseDone:t];
            }
        });
    }];
}

- (BOOL)alreadyAwarded:(SKPaymentTransaction *)t {
    NSUserDefaults *save = NSUserDefaults.standardUserDefaults;
    NSString *sku = t.payment.productIdentifier;
    if ([self.nonConsumables containsObject:sku]) {
        return t.originalTransaction && [save boolForKey:[@"unlocked:" stringByAppendingString:sku]];
    }
    if (!kEventsApi || !t.transactionIdentifier) return NO;
    NSString *key = [NSString stringWithFormat:@"%@/%@", t.transactionIdentifier, sku];
    return [[save stringArrayForKey:@"xsollaAwarded"] containsObject:key];
}

- (void)awardAndFinish:(SKPaymentTransaction *)t {
    NSUserDefaults *save = NSUserDefaults.standardUserDefaults;   // stands in for the game's save
    NSString *sku = t.payment.productIdentifier;
    NSInteger units = MAX(t.payment.quantity, 1);                 // an Inventory restore carries every unit held
    if ([self.nonConsumables containsObject:sku]) {
        [save setBool:YES forKey:[@"unlocked:" stringByAppendingString:sku]];   // once per SKU
    } else if (kEventsApi && t.transactionIdentifier) {
        NSMutableSet *ledger = [NSMutableSet setWithArray:[save stringArrayForKey:@"xsollaAwarded"] ?: @[]];
        NSString *key = [NSString stringWithFormat:@"%@/%@", t.transactionIdentifier, sku];
        if (![ledger containsObject:key]) {
            [ledger addObject:key];
            [self award:sku units:units];
            [save setObject:ledger.allObjects forKey:@"xsollaAwarded"];   // same save as the award
        }
    } else {
        [self award:sku units:units];
    }
    // Flush the game's save here, before finishing.
    [[SKPaymentQueue defaultQueue] finishTransaction:t];   // consumes consumables on the server, in the background
    NSLog(@"Xsolla purchase validated: %@ x%ld%@", sku, (long)units, t.originalTransaction ? @" (restored)" : @"");
    [self purchaseDone:t];
}

- (void)purchaseDone:(SKPaymentTransaction *)t {
    if (!t.originalTransaction) self.purchaseOpen = NO;   // a live purchase ended: re-enable the purchase buttons
    [self refreshStoreUI];
}
```

`self.skus` and `self.nonConsumables` (the one-time unlock SKUs, `ios-swift.md` → *One-time unlocks*) are `NSSet<NSString *> *` properties, `purchaseOpen` is a
`BOOL` set on the buy tap (buttons disabled while it is `YES`), `award:units:` grants and saves, and
`refreshStoreUI` redraws the buttons and balances.

Restore button, only under the Events API or server granting (under the Inventory API it can award
twice, `ios-swift.md` → *Award exactly once*): `[[SKPaymentQueue defaultQueue] restoreUnfinishedPurchasesWithCompletion:^(SKXRestorationError * _Nullable error) { … }];`
(`error.code` is an `SKRestorationError`, e.g. `SKRestorationErrorPendingTransactions`); `restoreCompletedTransactions` is a no-op.

## Obj-C pitfalls

- **Five-argument `initWithProjectId:loginProjectId:platform:paystationUIThemeId:paystationUISize:`
  does not exist** (older snippets show it) and fails to compile. Add `oAuth2ClientId:0` or use the
  two-argument initializer. Swift `Int?`/`Bool?` options exist only as `NSNumber *` bridges.
- A block literal inside an unbraced `case` → "cannot jump from switch statement to this case
  label". Brace the case (`case …: { … break; }`).
- Mixing `StoreKitWrapper.h` and StoreKit in one file → "typedef redefinition" / ambiguous enums.
- Shared files that also build for macOS or tvOS on StoreKit: put the import in one header that picks
  per platform (`#if TARGET_OS_IOS` → `StoreKitWrapper.h`, `#else` → `@import StoreKit;`) and use it
  everywhere instead of `@import StoreKit`. Add the package to the iOS target only.
- Avoid categories on the SDK types. A category on `SKProduct` (a typedef here) doesn't compile, and
  one on `SKXProduct` links only if every slice of the installed SDK exports that class: check
  before relying on it. For the price use `product.displayPrice`; put other helpers in plain
  functions.
- `t.original` is `t.originalTransaction`; `open(url:)` is `openWithUrl:`, not `openURL:`; `start(_:)` is `startWithSettings:`;
  `default()` is `defaultQueue`; `add(observer)` is `addTransactionObserver:`.
- `SKErrorPaymentCancelled` applies only when `error.domain` is `com.xsolla.error`. Keep the
  `SKProductsRequest` and the observer in strong properties.

## Sources

https://github.com/xsolla/xsolla-sdk-ios (framework headers `XsollaMobileSDK-Swift.h`, `StoreKitWrapper.h`) ·
https://developers.xsolla.com/sdk/mobilesdk/sdk/configuration/ios (Obj-C tabs) · rest in `ios-swift.md` → Sources.

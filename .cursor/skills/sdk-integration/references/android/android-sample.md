# Android — complete sample (Java)

Load when writing the store class (SKILL.md → Phase 2); it belongs to [`android.md`](android.md),
which holds the sections it names (*Granting exactly once*, *Detect first*, …).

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

        /** Unlocks a one-time unlock SKU; unlocking it again does nothing. */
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
     * One-time unlock SKUs the player holds on Xsolla's side, or {@code null} until the first restore returns.
     * <p>The SDK lets a held unlock be bought again, so {@link #buy} checks this first.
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
     * the product loaded, no purchase in flight or validating, and for a one-time unlock, known not to be held.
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
     * when one stays pending, the restore delivers only the one-time unlocks until a later {@link #connect()}.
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
     * one-time unlocks, which are never consumed and unlock once, and skips the currency query: consumables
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

        /** Unlocks a one-time unlock SKU; unlocking it again does nothing. */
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

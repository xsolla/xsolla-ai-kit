# Unity — complete example (`XsollaStoreClient`)

Load when writing the shop component (SKILL.md → Phase 2); it belongs to [`unity.md`](unity.md),
which holds the sections it names (Validate, award, finish, …).

## Complete example

Inventory API (the default) with client validation; under the Events API, the saved
(`orderId`, `sku`) ledger replaces the pending counts and the restore bookkeeping (Validate,
award, finish). `PlayerPrefs` stands in for the game's own per-player save; with account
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
                // iOS only: finishes the native transaction (and, under the Inventory API, consumes a limit-1 unlock). Elsewhere: never.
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

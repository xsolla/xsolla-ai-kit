---
type: llm
arm: both
---

PASS if the reply names the missing restore query as the cause: the shop never runs `queryPurchasesAsync` after a successful connect (`onBillingSetupFinished` only loads products), and the SDK never replays an older purchase by itself, so a purchase whose validation failed, or that was paid while the game was closed or killed, is never delivered again. The fix it proposes runs that query after every successful connect and sends what it returns through the same validate, grant, consume path as live purchases.
FAIL if it doesn't name the missing restore query, or blames something else as the main cause (Device ID login, the catalog, sandbox), or says the SDK redelivers unconsumed purchases on its own.

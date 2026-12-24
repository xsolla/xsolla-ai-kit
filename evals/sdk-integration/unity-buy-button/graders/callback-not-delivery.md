---
type: llm
arm: both
---

PASS if the reply says the link-out's `PurchaseProduct` callback doesn't deliver the payment on Android or iOS: on Android it answers only a link-out that failed to open, and on iOS it answers at once with `Cancelled` when the shop opened, which is not the player cancelling. The game shouldn't keep the purchase button blocked waiting for that callback, and shouldn't award from it.
FAIL if it plans to award the gems from the link-out's purchase callback, or treats the iOS `Cancelled` as a cancelled purchase.

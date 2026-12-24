---
type: llm
arm: both
---

PASS if the reply says how a paid link-out purchase reaches the player with no backend, per platform. Android: through a restore, by running `RestorePurchases` when the player comes back to the game (for example `OnApplicationFocus(true)` or the return URL) through the same validate, award, consume path, and only when the Web Shop signs the player in with the game's Login project (the same account the game signed in). iOS: Web Shop mode skips sign-in and restore, so a link-out there can't deliver without a backend; the reply asks about one or offers the Buy Button Solution (the SDK purchase flow, whose callbacks deliver the item) for iOS.
FAIL if it says the iOS link-out is delivered by a restore, says neither platform can deliver without a backend and stops there, or never says how a link-out purchase reaches the player.

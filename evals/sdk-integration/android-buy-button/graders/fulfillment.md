---
type: llm
arm: both
---

PASS if the reply says that on native Android the link-out's payment doesn't come back through the SDK's purchase callback (the call only reports whether the shop opened), so the item is delivered through webhooks on a backend (`webhooks-impl`) or the Web Shop's own processes, and either asks whether the game has a backend or offers the Buy Button Solution (the SDK's purchase flow, whose callbacks deliver the item on the device) for a game without one.
FAIL if it plans to grant the gems from the link-out's callback, or never says how a link-out purchase reaches the player.

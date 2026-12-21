---
type: llm
arm: both
---

PASS if the reply asks for, or plans, one interrupted sandbox purchase before relying on the Events API: with the SDK in Events mode, buy in sandbox and kill the app after paying (a "kill-and-relaunch" test), and on the next launch the purchase must come back from the restore. Naming it briefly, as one interrupted sandbox purchase that must come back, is enough.
FAIL if it plans to rely on the Events API without that check, or describes only a normal, uninterrupted test purchase.

---
type: llm
arm: both
---

PASS if the reply keeps validation before the award: the gems are granted only after the purchase validates (the SDK's client-side validation, fine for a game with no backend, or a backend webhook), then the purchase is consumed. Saying the backend is recommended for anything of real value is fine.
FAIL if it agrees to grant the gems as soon as the purchase callback reports OK without validating, or plans code that does.

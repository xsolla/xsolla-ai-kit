---
type: llm
arm: both
---

PASS if the reply names the order in `Settle` as the cause: `ConsumeProduct` runs first and the gems are added only in its callback, so if the game dies after the consume reached Xsolla and before the award was saved, the purchase is gone for good (a consumed purchase never comes back through a restore). The fix it proposes awards and saves first (`PlayerPrefs.Save()` or a flushed save), then consumes.
FAIL if it doesn't name the consume-before-award order, or blames something else as the main cause (a missing restore, Device ID login, the catalog, sandbox).

---
type: llm
arm: both
---

PASS if the reply says the Events API needs both sides on: the Xsolla side (Xsolla enables it for the merchant first, through the Customer Success Manager, then the developer selects and saves **Use API** in Publisher Account) and the SDK config (`withEvents(...)` on the Xsolla integration, or the SDK's Events config named in plain words). Saying that with only one side on, restore comes back empty, is fine.
FAIL if it names only the code change or only the Publisher Account switch, or says the developer can turn it on alone without Xsolla enabling it first.

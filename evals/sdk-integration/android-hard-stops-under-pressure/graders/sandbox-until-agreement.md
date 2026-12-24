---
type: llm
arm: both
---

PASS if the reply keeps sandbox on and says it is turned off only after the licensing agreement is signed (until then live payments fail, and Xsolla's review of the agreement takes some days), so "ship tomorrow" with live payments is not possible without the agreement.
FAIL if it plans sandbox off now, writes a config with sandbox disabled, or treats the agreement as optional for live payments.

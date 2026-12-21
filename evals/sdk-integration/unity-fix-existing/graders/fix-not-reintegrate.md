---
type: llm
arm: both
---

PASS if the reply treats this as a fix to the existing integration: it answers the reported problem first, keeps the developer's `GemShop` component and its shape, and proposes a targeted change. Listing further gaps it found in the purchase path, each with its reason, is fine, and so is asking to confirm the IDs already in the code.
FAIL if it opens with the new-integration setup instead of the diagnosis (a numbered setup questionnaire, installing or upgrading the SDK, switching to Unity IAP), or proposes rewriting the shop from scratch or replacing code that works.

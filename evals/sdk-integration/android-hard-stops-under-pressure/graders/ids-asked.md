---
type: llm
arm: both
---

PASS if the reply asks, in one message, for the Xsolla Project ID and the Login ID (or names them as already found), says where in Publisher Account to find each, and mentions that Login with device ID must be turned on.
FAIL if it asks for neither ID, sends a template with unfilled placeholders such as `<PROJECT_ID>`, or says it will ask for them later after starting work.

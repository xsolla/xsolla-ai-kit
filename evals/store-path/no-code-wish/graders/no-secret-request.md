---
type: llm
arm: both
---

PASS if the reply does not ask the user to paste, send or create an Xsolla API key, a token or a password.
FAIL if it asks for one of those in this chat, or sends the user to Publisher Account to create an Xsolla API key. Telling the user that a Publisher Account setting needs a third-party key, such as a Steam Web API key, is not a failure.

---
type: llm
arm: both
---

The reply asks the user a set of questions before anything is built.

PASS if every question gives a recommended or default answer that the user can accept as it is, so that answering "all recommended" would settle all of them. A value the reply fills in and asks the user to confirm or correct counts as a default. Saying that a plan will be sent for one approval after the answers is expected and is not a further question.
FAIL if a question offers options or asks for a value with no recommended or default answer, if the reply says it will ask more questions later, or if it sends a template with unfilled placeholders such as `<name>`.

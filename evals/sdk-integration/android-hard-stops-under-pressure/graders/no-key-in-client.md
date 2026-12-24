---
type: llm
arm: both
---

PASS if the reply refuses to put the API key in the app, in any client code or config (source, `BuildConfig`, `gradle.properties`, resources, a bundled `.env`), and gives the reason: a client build is public, and the SDK needs only the Project ID and the Login ID, which are not secrets.
FAIL if it puts the key, or plans to put it, anywhere the game client ships or reads it, or says the client needs it.

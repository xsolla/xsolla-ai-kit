# Who does what in Publisher Account

The first message carries a short version of this list (SKILL.md → *Collecting the IDs*). Fill it
in for the project: leave out what is already done, and keep only the rows the chosen platform
needs.

## The list for the first message

- **The agent (this skill):** the game code, the SDK configuration, the SKU check (SKILL.md →
  Phase 2 → *Check the SKUs*). It reads Publisher Account data only through public catalog calls,
  the ID lines of `.env`, the kit's ledger and the CLI config.
- **A kit skill, only after the developer's own yes to it:** missing SKUs → `catalog-design`; a
  Web Shop for the Buy Button → `nocode-shop-setup` ([`buy-button.md`](buy-button.md) → No Web
  Shop yet). While that skill runs, its own rules decide what it changes. This skill's rules apply
  again once it hands back.
- **Only the developer, by hand in Publisher Account:**

| Step | Needed when | Click path |
|---|---|---|
| Login project | No Login project yet | **Players** → **Login**: a **standard** Login project. `login-setup` → its Publisher Account reference explains the project types; use it for nothing else here |
| Login with device ID | Always, unless the game passes its own Xsolla Login token | **Players** → **Login** → **Dashboard** → **Configure** on the Login project → **Login API integration** → toggle on → **Save changes** (link: SKILL.md → *Publisher Account links*) |
| OAuth 2.0 client | Unity Windows, macOS and WebGL `XsollaLoginClient` password sign-in, `Register`, `ResendConfirmationLink`, `RefreshToken`, and the Windows/macOS Login widget; Unity Android `LoginWithPassword`; Android with an OAuth client (Unity `SetOAuthClientId`, Android `forOAuth2`). Device ID and social-token sign-in use it only when a client ID is set. The WebGL Login widget does not use it. Details: [`unity.md`](unity/unity.md) → Platform notes | **Players** → **Login** → the Login project → **Configure** → **Security** → **OAuth 2.0** → **Add OAuth 2.0 client**, a public client (no secret). The developer creates it. Its numeric client ID goes into the SDK settings; it is not a secret |
| Callback URLs of the Login project (WebGL widget) | Unity WebGL Login widget | **Players** → **Login** → the Login project → **Callback URLs**. The developer adds `<game origin>/xl-widget.html`. This is the Login project's list, not the OAuth client's redirect URIs: the WebGL widget sends no OAuth client ID. The server matches scheme, host and path exactly (case-sensitive) and ignores port, query, fragment and a trailing slash; `localhost` always passes without being listed |
| Redirect URIs of the OAuth client | Same as the OAuth client | The client's **OAuth 2.0 redirect URIs**, same page; the developer adds them. Unity Android: always `app://xlogin.<applicationId>` (device ID sign-in, token refresh and the widget use it), plus `https://login.xsolla.com/api/blank` if the game uses social-token sign-in. Unity Windows/macOS: `https://login.xsolla.com/api/blank`; with `XsollaStoreClient`, if the game calls `SetRedirectUrl`, list that URL instead (`XsollaLoginClient` always uses `api/blank`) |
| Events API toggle | Only when the developer opts in ([`validation-and-restore.md`](validation-and-restore.md) → Decision rule). Xsolla enables it for the merchant first: until then **Use API** doesn't show, so the developer asks their CSM | **Project settings** → **Integration settings** → **Use API** → **Save** (Business Account: **Settings** → **Integrations**). It disables the project's webhooks |

No Publisher Account link is known for the OAuth 2.0 page: give the menu path only (SKILL.md →
Hard stops → *No guessed Publisher Account links*).

When an admin or API call returns 401, follow `merchant-setup`'s credential path: create a project key with `xsolla publisher create-api-key`, never ask the developer to paste a session token, and stop if it still returns 401. Never reuse the Xsolla CLI's own sign-in token as a Bearer token.

## Why the agent stops

Every stop tells the developer, in one line, whose rule it is and why:

- **This skill's rule.** Project settings (Device ID login, OAuth clients, callback URLs, catalog
  items, Events API, webhooks, sandbox users) and the CLI config stay the developer's: a setting is
  shared by every game and backend that uses the object, and the agent can't see them all. Secrets
  never go into the game: a client build is public.
- **The kit's rule.** `catalog-design` and `nocode-shop-setup` change Publisher Account only after
  their own plan and yes; this skill doesn't run them without the developer's yes.
- **The agent's own limits.** The agent doesn't sign in to Publisher Account, and no kit skill or
  CLI command it can run creates a Login project, an OAuth client or a callback URL, or turns on
  Device ID login. `login-setup` gives the same steps as a manual checklist.
- **The platform's rule.** Live payments need the signed licensing agreement and the tax interview
  (Xsolla's review takes a few business days); test cards work only in sandbox; iOS and Google Play
  allow the Buy Button only in some markets ([`buy-button.md`](buy-button.md)).

## Live or new: judge each object

Judge each object on its own, not the store project as a whole. A new store project can use a
Login project that a live game already uses, and a test project can send webhooks to a live
backend.

- **Login project:** live if a released game signs players in with it. When the Login ID came
  from an existing Login project, ask. Turning on Device ID login there lets players sign in by
  device ID to every game on it.
- **OAuth client and callback URLs:** live if a released build uses that client.
- **Store project:** live if it has real payments (**Player support** → **Transaction search**) or
  a backend grants from its webhooks. Turning on the Events API disables those webhooks.

When the developer isn't sure, treat the object as live: the developer changes it, after the agent
names what else the change reaches.

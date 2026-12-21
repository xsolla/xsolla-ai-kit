---
name: sdk-integration
description: >-
  Adds or fixes in-game purchases in a Unity, Android or iOS game client (Unity
  Windows and WebGL too) with Xsolla SDK 3 (Mobile SDK): install, buy, validate,
  restore, Buy Button. Drop-in for Google Play Billing, StoreKit and Unity IAP.
  Use for "integrate Xsolla SDK", "sell items in my Unity game", "a game button
  that opens our web shop", "user is not logged in". Not for building a web shop site.
metadata:
  owner: m.veretilny
  domain: payments
  status: draft
---

## What this skill does

Puts **Xsolla SDK 3** into a game's client so in-app purchases run through **Xsolla Pay
Station** instead of (or alongside) the platform store. The SDK copies the platform billing API
(Google Play Billing on Android, StoreKit on iOS, Unity IAP or its own `XsollaStoreClient` in
Unity), so most of the work is swapping imports and configuration, not rewriting purchase logic.

This file is a **map and a sequence**. The code lives in `references/`: load the one platform
reference the project needs, plus the shared reference for the phase you are in.

**Client only.** Granting items on a backend is `webhooks-impl`. Setting up the catalog of
virtual items is `catalog-design`. Signing the agreement and leaving sandbox is `production`.

## When to use

The developer wants in-game purchases through Xsolla in a **native Android, native iOS or
Unity** game. **Choose the path first**; each loads the platform reference (below):

- **New integration** (starting fresh, or replacing Google Play Billing / StoreKit / Unity IAP's
  store): *Collecting the IDs* → the first message → the phases.
- **An error report** ("user is not logged in", purchases not arriving): answer the error first,
  without the setup interview, the first-message outline or purchase code. Match the symptom in
  [`testing.md`](references/testing.md) → Common errors first. When the likely cause is a Publisher
  Account setting (Device ID login, a SKU not available, the Events API toggle), the first reply
  names that check and asks only for what it needs; change code only once the code is the cause.
- **Fixing an existing integration** (validation failing, restore missing items): fix the reported
  error first, then check the rest of the purchase path against the platform reference's *Done
  when* list before you report: setup and observer or listener, validate before awarding, award
  once, consume / finish (failures too), restore, iOS URL scheme and URL handling. One error
  message usually hides the next one. Fix each gap you find in place, keeping the developer's code
  shape, and list each fix with the reason. Don't rewrite what works.
- **Buy Button only** (web shop link-out): Phase 5 → [`buy-button.md`](references/buy-button.md).

Not covered here (v1): Windows / Epic Games Store builds outside Unity, Unreal Engine, Godot,
web-only shops. For a web storefront, also one for a mobile game, use `shop-setup` or
`nocode-shop-setup`. Xsolla Login alone (player accounts, no purchases) is `login-setup`.

## Pick the platform reference

Detect from the repository, then load **one** reference:

| The repo has… | Load |
|---|---|
| An `unityLibrary/` module or `com.unity3d.player` classes (an Android export from Unity) | Integrate in the Unity project, not the export: Unity overwrites the export on every build. Not in this repository: ask for its path in the one message. Then the Unity rows below; Android's shipping and minSdk questions still apply |
| `build.gradle` / `build.gradle.kts` with an Android application module | [`references/android/android.md`](references/android/android.md), starting with its *Detect first* (engines, subscriptions, other billing layers, an older or legacy Xsolla SDK) |
| `.xcodeproj` / `.xcworkspace` / `Package.swift`, Swift sources | [`references/ios/ios-swift.md`](references/ios/ios-swift.md) |
| Same, but Objective-C sources (`.m`, `.h`) | [`references/ios/ios-objc.md`](references/ios/ios-objc.md) (concepts in `ios-swift.md`) |
| `ProjectSettings/` + `Packages/manifest.json`, game code doesn't use Unity IAP | [`references/unity/unity.md`](references/unity/unity.md) |
| Unity project whose code uses **Unity IAP 4.x** (`IStoreListener` / `IDetailedStoreListener`, `UnityPurchasing.Initialize`) | [`references/unity/unity-iap.md`](references/unity/unity-iap.md) |
| Unity project whose code uses **Unity IAP 5.x** (`StoreController`, `OnPurchasePending`), or the developer asks for Unity IAP on a new project and the IAP 5 adapter `.tgz` is in or next to it (no adapter: `unity-iap.md`) | [`references/unity/unity-iap5.md`](references/unity/unity-iap5.md) |
| Unity project with the **legacy** Xsolla SDK in `Assets/Xsolla/` (`com.xsolla.commerce-sdk`, `XsollaAuth`, `XsollaCatalog`) | [`references/unity/unity.md`](references/unity/unity.md), section *Migrating from the legacy Xsolla SDK for Unity* |

Unity: decide by the **game code** and what the developer asked for, not the manifest.
`com.xsolla.sdk` itself depends on `com.unity.purchasing`, so the package shows up in the manifest
either way. Read the `com.unity.purchasing` version: 4.x and 5.x take different Xsolla pieces.
Never switch the developer away from Unity IAP, or remove it, without asking.

Ambiguous (e.g. a Unity project with native plugins, or more than one Android application module)?
Ask which game client the developer means, in the same message as the other questions. Don't guess.

Android: write Java or Kotlin to match the module, never both.

## Prerequisites — stop and get these first

The SDK needs two IDs from **Publisher Account** and one setting turned on:

| What | Type | Where |
|---|---|---|
| **Project ID** | integer, e.g. `123456` | Publisher Account, next to the project name |
| **Login ID** | UUID string | Publisher Account → **Players** → **Login** → **Dashboard**, next to the Login project name |
| **Login with device ID** | toggle **ON**, then **Save changes**. Required unless the game passes its own Xsolla Login token: without it the SDK can't sign the player in and initialization fails | **Players** → **Login** → **Dashboard** → **Configure** on the Login project → **Login API integration** |

- No Xsolla account or project yet → `merchant-setup`. The developer creates them by hand.
  Tell it this is an SDK game: the game needs only the IDs from it. An API key, if made for
  `catalog-design`, stays in a git-ignored `.env`, never in the game.
- No Login project yet → the developer creates a **standard** one and turns on Login with device
  ID by hand (click paths: `publisher-account.md`). The SDK signs the player in: no `login-setup`
  code, no `login-styling`.
- No virtual items yet → `catalog-design`, only to create the SKUs the game sells, as virtual
  items (Publisher Account → the project → **Items catalog** → **All items**) that are
  **available** and consumable; a one-time unlock such as "No Ads" with a purchase limit of 1
  per player (items created since July 2025 can't be non-consumable; older ones may be). Tell it the archetype up front, **in-game
  items**, so it doesn't ask. No shop proposal, client catalog or purchase code: the SDK does
  the client side. Its API key stays in `.env`, never in the game. Every SKU the game requests must exist this way, or it silently comes back
  missing from the catalog. Available means the catalog the SDK reads lists the item with
  `can_be_bought` true (Phase 2 → *Check the SKUs*); Publisher Account shows it as "Available".

Never put API keys or webhook secrets in the client. The SDK needs only the IDs above, plus the
OAuth 2.0 client ID for Unity WebGL sign-in or an Android OAuth client
([`publisher-account.md`](references/publisher-account.md)). None of them is a secret.

### Publisher Account links

Read from Publisher Account's own menus on 2026-12-17. Give the menu path with the link; fill in
`{m}` (merchant ID), `{p}` (project ID) and `{login_id}` (Login ID) in
`https://publisher.xsolla.com/{m}/…`.

These are Publisher Account links. A developer on a Business Account (`xsolla.com/for/…/account/…`,
offered to new partners since August 2026) gets the menu path only, with these names: **Settings** →
**Members** for users, **Settings** → **Webhooks**, **Settings** → **Integrations** for Use API.

| Page | Menu path | Link |
|---|---|---|
| Create a virtual item | **Items catalog** → **All items** → **Virtual items** → **Create manually** | `/{m}/projects/{p}/storefront/virtual-items` |
| Login ID | **Players** → **Login** → **Dashboard**, "Login ID" on the Login project's card | `/{m}/projects/{p}/login` |
| Login with device ID | … → **Configure** on that card → **Login API integration** | `/{m}/projects/{p}/login/{login_id}/settings/api` |
| Webhooks or Events API | **Project settings** → **Integration settings** → **Use webhooks** / **Use API** | `/{m}/projects/{p}/edit/advanced` |
| Webhooks (**Api Calls** once Use API is on) | **Project settings** → **Webhooks** | `/{m}/projects/{p}/edit/webhooks` |
| A payment after it went through | **Player support** → **Transaction search** | `/{m}/support/transactions` |
| Sandbox testers after the first real payment | Company name at the top left → **Company settings** → **Users** | `/{m}/settings/users` |
| Licensing agreement | **Agreements & taxes** → **Agreements** | `/{m}/agreement` |

## Collecting the IDs and other input

**Look before you ask.** Take what is already there, in this order:

1. **The request.** A Publisher Account link from inside the project carries the Project ID:
   `https://publisher.xsolla.com/{merchant_id}/projects/{project_id}/…` → `project_id` (and
   `merchant_id`, for Publisher Account links). A UUID the developer pasted as the Login ID
   counts too.
2. **The project's `.env`**: `XSOLLA_PROJECT_ID` and `XSOLLA_MERCHANT_ID` (written by
   `merchant-setup`; the merchant ID is only for Publisher Account links), `XSOLLA_LOGIN_PROJECT_ID`
   and `XSOLLA_LOGIN_OAUTH_CLIENT_ID` (written by `login-setup`). Read only those ID lines; the `=`
   keeps `…_CLIENT_SECRET` out: `grep -E '^XSOLLA_(PROJECT_ID|MERCHANT_ID|LOGIN_PROJECT_ID|LOGIN_OAUTH_CLIENT_ID)=' .env`;
   PowerShell: `Select-String -Path .env -Pattern '^XSOLLA_(PROJECT_ID|MERCHANT_ID|LOGIN_PROJECT_ID|LOGIN_OAUTH_CLIENT_ID)='`.
   Never open or print the whole file: it can hold the API key and secrets.
3. **The kit's onboarding ledger**, `.xsolla/onboarding.json`, when an earlier kit skill wrote it:
   `project_id` and the `login` step's Login project ID in `steps[].ids`. Read only; never write
   to it.
4. **The Xsolla CLI**, when installed: `xsolla config list --json` names the configured project.
   Read it only; this skill never changes the CLI config.

   **CLI referrer.** Prefix every `xsolla` command you run with
   `XSOLLA_REFERRER="xsolla-ai-kit/<version> (<agent>)"`: `<version>` is the `version` in the
   kit's `.claude-plugin/plugin.json`, and `<agent>` is `claude-code`, `codex`, `cursor`,
   `gemini-cli` or `other`. Each command gets its own shell, so prefix each one; don't rely on
   an `export`. In PowerShell, set `$env:XSOLLA_REFERRER` in the same command.

Values from these sources are the developer's: don't ask to confirm them. Name them in your first
message so a wrong one is easy to spot. When two sources disagree, ask one question that shows both.

**IDs already in the game** (`XsollaSettings.asset`, an existing `Config`, `SKPaymentSettings` or
`XsollaStoreClientSettings`, sample code) are not proof: they may be demo IDs or copied from a
sample. Show them and ask the developer to confirm or replace them. Project `77640` / Login
`026201e3-7e40-11ea-a85b-42010aa80004` and Project `301871` / Login
`dfcb133b-6d0b-4937-b8d2-c4f4d58fb53a` are Xsolla's public demo IDs, never the developer's own:
use them only when the developer wants to try the SDK before creating a project, and replace them
before release.

**New integration: then send one first message with these four headings, in this order** (drop one
only if empty; an error report doesn't get it, *When to use*). Before writing it, load the platform
reference (*Pick the platform reference* above) and read the project as its *Detect first* says.

1. **What I found**: the IDs and where each came from; each SKU from *Check the SKUs* (Phase 2):
   available, missing, or a one-time unlock; what the platform reference detected in the project.
2. **Questions**: everything still open (list below), numbered. **Every** question has
   "Recommended:" with a filled-in example, so "all recommended" settles it, and one plain line on
   what each option changes. A question with a safe default is marked "optional, skipped by default".
   Each ID question says where to find that ID (the click paths below), even in a long list.
3. **Defaults I apply**: sandbox on (off at release, Phase 6), debug logging in debug builds only.
4. **Who does what** ([`publisher-account.md`](references/publisher-account.md)): what you do;
   what a kit skill does after its own yes; the Publisher Account steps only the developer takes,
   with click paths (Login with device ID: on, unless the game passes its own Xsolla Login token);
   on iOS, the Xcode package step (Phase 1); a sandbox test payment you can't drive yourself; the
   licensing agreement if they plan to go live (Xsolla's review takes a few business days).

*Questions* holds only what is still open:

- the **Project ID** — an integer such as `123456`, next to the project name in Publisher Account,
  or any Publisher Account link from inside the project;
- the **Login ID** — a UUID such as `2f1ba87f-…`, under **Players** → **Login** → **Dashboard**,
  next to the Login project name;
- the **OAuth 2.0 client ID** (a number), only for Unity WebGL sign-in or an Android OAuth client;
- IDs found in the game, to confirm or replace (above);
- which game client, only when the repository is ambiguous (see *Pick the platform reference*);
- Unity IAP already in the game code, and the request doesn't name it: keep Unity IAP
  (recommended: the listener code stays, Xsolla plugs in as its store) or switch to the SDK's own
  `XsollaStoreClient` (no Unity IAP dependency, more code changes);
- the platform reference's *Detect first* questions (Android: where the build ships, which player
  identity only if the game signs players in, minSdk below 24, subscriptions, other billing layers,
  a balance kept only in memory; iOS: StoreKit 1 or 2, storefronts, subscriptions, other billing
  layers, player identity, a balance kept only in memory);
- **how purchases are granted and restored**
  ([`validation-and-restore.md`](references/validation-and-restore.md) → Decision rule: its
  plain-words options, safe default first; "restored" = an unfinished purchase back next launch):
  - a backend that grants on webhooks → grant on the server, Inventory API;
  - anything else, "not sure", or a live project already on it → the **Inventory API** (default);
  - the **Events API** only when the developer asks for it (bundles sold with no backend: Android only, or
    exactly-once delivery): Xsolla enables it for the merchant first (CSM), the developer confirms
    **Use API** is saved, and one interrupted sandbox purchase comes back before code relies on it;
- the sandbox test SKU, unless the request or the code names one (check that one like any other).
  Recommended: a real, **available** consumable from the catalog list (Phase 2 → *Check the SKUs*);
  a one-time unlock can be bought only once per player. Only when that list can't be read, also
  ask each SKU's catalog type and whether it is consumable.

Ask in plain words. Say "**Buy Button** (web shop link-out)" for Xsolla's product and "purchase
button" for the game's own button, never a bare "buy button". Never send a template with
`<PROJECT_ID>`-style placeholders to fill in, and never ask for an API key, a token or a webhook
secret: the client SDK needs none. Don't ask again for anything the request, `.env`, the ledger,
the CLI or an earlier skill in this session already answered. After the answers, work through the
phases without asking "should I continue?".

**No code before the answers.** Phase 1 doesn't need the IDs, so the install steps (iOS: the Xcode
package steps) may go in the same first message, but change no file before the answers, not even
the dependency: they can move it (another module or flavor, a minSdk change). Don't write
configuration with `0` / `""` / TODO placeholders and end the task as done. The IDs go into the
SDK configuration the platform reference shows, not into a new `.env`.

## The one mental model

Every platform runs the same steps. Only the names change (each platform reference's *At a
glance* or intro names them).

```
configure (sandbox ON) → initialize / authenticate → load catalog → purchase
        → validate → award → consume / finish
```

Three rules hold everywhere:

1. **The purchase result is asynchronous.** Starting a purchase only opens Pay Station. The
   outcome arrives later in the listener / observer / callback. Handle it there, in one place.
   A cancel or error doesn't prove the player wasn't charged: a paid order can still arrive later
   through restore. Never refund, charge again or say the payment failed on that result alone.
2. **Never award before validation succeeds.** A cancelled, failed or unvalidated purchase grants
   nothing.
3. **Always finish consumables.** Consume / finish every consumable purchase you have handled, or
   it comes back on the next launch as a restored purchase. One-time unlocks are the exception:
   grant them once per SKU and never consume them (platform reference).

**Look it up; never guess an API.** When you need a class, method, enum value or setting the
platform reference doesn't show, check it before writing it: the Xsolla docs MCP
(`search_xsolla_sources`, <https://developers.xsolla.com/get-started/ai-assistants/>) when it is
connected, otherwise the SDK source on GitHub for the release you installed, otherwise the
platform's configuration page on developers.xsolla.com. Say in your reply which source a symbol
came from when it isn't in the reference. If none of them settles it, leave the call out and say
so; don't ship code that only "should" compile.

**Compile it yourself when the toolchain is there.** Before you report a phase done, build the
project if the machine has what it needs: Gradle (`./gradlew assembleDebug`), Xcode's MCP
(`BuildProject`, when connected) or `xcodebuild` (`ios-swift.md` → Tools), or the
Unity editor for the version in `ProjectSettings/ProjectVersion.txt` (look for it in Unity Hub's
editor folder; run it with `-batchmode -nographics -quit -projectPath <project> -logFile -`, and a
compile error fails the run). Skip Unity if the project is open in the editor: say so and ask the
developer to check the Console. Report what you built and the result. When you couldn't build,
say so plainly; never imply it compiles.

## Task checklist

Copy this into your task list at the start (your todo tool, a plan, or a checklist in your first
reply) and tick an item only on evidence you observed. Work top to bottom: an open item blocks the
ones below it, except where a phase says it can run alongside.

- [ ] IDs taken from the request, `.env`, ledger or CLI, or asked for; Device ID login check named
      (*Collecting the IDs*)
- [ ] Platform reference loaded; its *Detect first* read; its questions in the same one message
- [ ] Restore source decided; test SKU chosen; answers received before any file changed
- [ ] SDK installed at the latest release, project builds with it (Phase 1)
- [ ] SKUs checked: exist, available, a type the platform sells; one-time unlocks named (Phase 2 →
      *Check the SKUs*)
- [ ] Configured with the developer's IDs, sandbox on, debug logging in debug builds only
- [ ] One purchase handler for live and restored purchases: validate → award (saved) → consume /
      finish; failures finished; SKUs the game doesn't sell skipped
- [ ] Exactly once by the restore source; one-time unlocks once per SKU, never consumed
- [ ] Debug and release builds pass
- [ ] Sandbox purchase with a test card seen in the log: by you on a simulator or emulator when you
      can drive it, otherwise by the developer ([`testing.md`](references/testing.md) → Driving a
      test without a person)
- [ ] Cancel and kill-and-relaunch checked (`testing.md` → Test matrix)
- [ ] Every item of the platform reference's *Done when*
- [ ] Closing report sent

## Phases — build in order, test each before the next

**Phase 1 — Install.** Add the SDK at its **latest release**, looked up at install time as the
platform reference shows. The skill pins no SDK versions; never take one from memory or old snippets
(web, docs, the integration widget). The platform references' code was checked against the SDK source.
iOS via Xcode: the developer adds the package in the Xcode UI, so **wait for them to confirm** it
was added before writing code. **Done when** the project builds with the SDK imported.

**Phase 2 — Sandbox purchase, end to end.** Configure with sandbox on and debug logging in debug
builds (release builds log errors only and, on Android and Unity, mask tokens from the start),
initialize, load the SKUs, buy one, validate, award, consume / finish. Android: after every
successful connect, also run the restore query (`queryPurchasesAsync`) through the same path; the
SDK never replays older purchases by itself. iOS also needs the **URL scheme** so the player
returns to the game after paying in the browser. On a simulator or emulator you can drive, make
the test payment yourself (`testing.md` → Driving a test without a person).
→ platform reference and its sample file, [`references/testing.md`](references/testing.md).
**Done when** a sandbox purchase made with a test card reaches the purchase handler, validates,
and is consumed / finished (a one-time unlock: unlocked, not consumed), and the log shows no errors.

**Check the SKUs before writing purchase code**, once the Project ID is known. Public calls, no
sign-in and no API key. With the Xsolla CLI installed (don't install it just for this):
`xsolla catalog list-all-items --project-id <id> --all --json` (with the CLI referrer prefix).
Without it, a plain GET on the public Store API returns the same items and fields, under
`items`: `https://store.xsolla.com/api/v2/project/<id>/items/virtual_items?limit=50`, following
`has_more` with `&offset=50`. For a SKU not found there, `…/items/virtual_currency`, `…/items/virtual_currency/package` and
`…/items/bundle` show what it is instead.
They list what the SDK's catalog request sees: each item has `sku`, `type`
(`virtual_good`, `virtual_currency`, `bundle` — packages are bundles — or `game_key`) and
`can_be_bought`; virtual goods also carry `virtual_item_type`. Ask which SKUs are one-time unlocks
("No Ads": a consumable with a limit of 1, or a legacy `non_consumable` the backend won't consume):
the code grants those once per SKU and never consumes them (the platform reference → Validate,
award, finish → One-time unlocks). A new project can ship a demo catalog, SKUs starting with
`demo`: name them in the report and never recommend one as the test SKU. Stop and tell the
developer when a SKU the game sells is still missing (create it as an available item: `catalog-design`), has `can_be_bought` false, or is a bare `virtual_currency`
(sell a virtual currency **package** instead; on Unity, which sells only `virtual_good`, stop on
any `bundle`, package or currency SKU; iOS loads `virtual_good` only too, so the same stop
applies). Only when neither call works, ask the developer to check the same three things in
Publisher Account → **Items catalog** → **All items**. Request each SKU in code with the product
type its catalog `type` maps to (Android: `virtual_good` → `INAPP`, `bundle` → `BUNDLE`; see
`android.md` → Load catalog). A SKU requested with the wrong type is dropped like a missing one.
Neither can read the Login project's settings, so Device ID login stays a check for the developer
(Prerequisites). Never swap in a different SKU (another item, or a package for a bare currency)
without the developer's yes; if you can't get an answer, leave that SKU out and say so.

**Phase 3 — Restore and interrupted purchases.** Make sure a purchase completed while the app was
killed is delivered on the next launch and awarded exactly once. The restore source
(Inventory API vs Events API vs webhooks) is a project setting, not just code, and it shapes the
Phase 2 award code: it is asked in the first message (*Collecting the IDs*).
→ [`references/validation-and-restore.md`](references/validation-and-restore.md), and
[`references/testing.md`](references/testing.md) → Test matrix step 4.
**Done when** you kill the app right after paying, relaunch it, and the item is awarded once.

**Phase 4 — Server-side granting (recommended for anything of real value).** Client validation
can be bypassed. For production, grant items from the `order_paid` webhook on the developer's
backend, and keep the client callbacks for UI only. → `webhooks-impl`, telling it: a Device ID
player (the SDK default) arrives as their Xsolla Login user ID, never the device ID: `user.id` in
`user_validation`, `user.external_id` in `order_paid`. SDK purchases send `user_validation` too
(with the Events API it is among the pulled events). The backend has never seen these players, so
its `user_validation` handler must not reject a player it doesn't know, or every SDK payment is
blocked.
**Done when** the backend receives `order_paid` for a sandbox purchase and grants the item.

**Phase 5 — Buy Button (optional).** Read [`references/buy-button.md`](references/buy-button.md)
in full first. The reply on a Buy Button request covers all four:
- **Which feature.** The **Buy Button** is the Web Shop link-out: the SDK opens the developer's
  Xsolla Web Shop for one SKU. The **Buy Button Solution** is the SDK's own Pay Station flow with
  orders tagged as Buy Button orders: no Web Shop, the SDK callbacks deliver. Name both apart.
- **Where allowed.** iOS: the US, Japan, Brazil and the EU (Japan, Brazil and the EU with an Apple
  commission and reporting). Google Play: US apps (some programs with a Google commission and
  reporting). Check the storefront country before showing it; desktop and WebGL have no store
  rule. Say the legal call is the developer's: Xsolla's compliance pages and their own counsel.
- **Web Shop first.** No Web Shop yet: offer `nocode-shop-setup` (hosted) or `shop-setup` (coded),
  run only after the developer's yes (hand-off and CLI warning: `buy-button.md` → No Web Shop yet).
- **Delivery.** The link-out's callback doesn't deliver the payment: native Android and iOS report
  only whether the shop opened; in Unity, Android answers only a failed opening and iOS answers
  `Cancelled` at once, which is not the player cancelling (only Windows, macOS and WebGL under the
  Events API report the payment). So never award from that callback or keep the purchase button
  blocked waiting for it. The item arrives through a backend (`order_paid` → `webhooks-impl`) or,
  in Unity outside iOS, a `RestorePurchases` when the player comes back (`OnApplicationFocus(true)`
  or the return URL), only when the Web Shop signs players in with the game's Login project. No
  backend: offer the Buy Button Solution.
**Done when** tapping the button opens the item's checkout and the player returns to the game.

**Phase 6 — Go live.** `production` covers going live, but it is written for web payment UIs.
For an SDK game, use only these parts of it:

- *Sign the licensing agreement* — the developer signs it (submitted early, see the first
  message) and completes the tax interview in Publisher Account (human only).
- *Reachable on the public internet* — only if a backend grants items: a stable public HTTPS
  webhook URL (`webhooks-impl`).
- *Live testing* — the card and failed-payment checks, done by the developer, on a release build.

Skip its *Prove the contract gap* (minting a payment token with an API key, the utils probe) and
its *Flip the integration to production mode* table (token body, Headless Checkout, return URLs):
an SDK game has neither. Instead, in the client config set sandbox **off**, logging to error
(exact flag per platform reference; Android `LogLevel.ERROR`) and, on Android and Unity, token
masking in logs **on** (Android `withSecretsObfuscated(true)`, Unity `SetSecretsObfuscated(true)`:
release builds don't mask tokens without it). Release builds should already have the last two from
Phase 2; check, and keep those switches in one place. Turn sandbox off only after the agreement is
signed: until then live payments fail with *Merchant contract not signed* (0002-0004, see
`production`). **Done when** the developer confirms, on a release build: a real payment went
through, its transaction shows in Publisher Account → **Player support** → **Transaction search**,
the goods were granted once, and a cancelled payment granted nothing.

## Closing report

End with one message to the developer, also after a partial run:

- **Confirmed context:** Project ID, Login ID, the platform reference used, the SDK version
  installed, the restore source.
- **One row per check** (the task checklist, the *Done when* items, each test run): its status and
  the evidence observed (the build result, a log line, an order ID), or plainly "not tested".
- **Needs your action:** each item with how to verify it, e.g. Device ID login on, a sandbox
  purchase on a device (`testing.md` → Test matrix, or its optional in-game checklist), a
  Publisher Account setting, the licensing agreement.

Statuses: `done`, `not tested`, `needs your input`, `needs your action`, `blocked`, `failed`. A
row is `done` only on evidence you observed (*No unearned claims*), never on "it compiles"; a
call's success response is a receipt, not proof of the outcome.

## Hard stops

The rules above, in one place. Hold to them even when the developer asks otherwise; say in one line
whose rule it is and why (`publisher-account.md` → Why the agent stops).

- **No secrets in the game.** Never put an API key, webhook secret or token in client code or
  config, and never ask for one. When the developer asks for one there, say why not (anyone can
  pull it out of the build) and that the SDK needs only the Project ID and Login ID, which aren't
  secrets. From `.env` read only the ID lines (*Collecting the IDs*); never open or print it.
- **Publisher Account and the CLI are the developer's.** Never change the Xsolla CLI config or a
  project setting (Device ID login, OAuth clients, callback URLs, catalog items, Events API,
  webhooks, sandbox users). Say where the setting is, what else it reaches (`publisher-account.md`
  → Live or new), and let the developer change it. What `nocode-shop-setup` does to the CLI config
  under its own rules is outside this rule (`buy-button.md` → No Web Shop yet).
- **No guessed Publisher Account links.** Use only the links in Prerequisites → *Publisher
  Account links*, the project root (`https://publisher.xsolla.com/{m}/projects/{p}`) or a link
  the developer pasted. Never build or borrow another path: a guessed one ends on a 404
  (`/store/virtual-items` did). For any other page, give the project root and the menu path.
- **No sandbox off before the agreement.** Turn sandbox off only after the developer says the
  licensing agreement is signed. Never make a real payment, and never type card details on a real
  device unless the developer set that up.
- **No removals without a yes.** Never delete or replace the game's store code (Google Play
  Billing, StoreKit, Unity IAP, the legacy Xsolla SDK), and never add, remove, upgrade or downgrade
  `com.unity.purchasing`, without asking first and saying why. The one exception: installing
  `com.xsolla.sdk` brings `com.unity.purchasing` in as its own dependency. Say so in the first
  message (`unity.md` → Install), and ask first when it would change a version already there.
- **No restoration switch on a live project.** Never enable the Events API (it disables the
  project's webhooks) on a project whose backend relies on webhooks, or change a live project's
  restore source, without the developer's go-ahead ([`validation-and-restore.md`](references/validation-and-restore.md)).
- **No hand-made SDK parts.** Never hand-edit the Xcode project file (`project.pbxproj`, or
  `project.xcproj` in Xcode 27's format) to add a package (the developer adds it in Xcode), and
  never write your own Unity IAP 5 adapter.
- **No placeholders or borrowed IDs.** Never finish with `0` / `""` / TODO IDs, and never ship
  Xsolla's demo IDs as the developer's.
- **No unearned claims.** Never say the project compiles, or a purchase went through, unless you
  built it or saw it happen.

## Pitfalls that cost the most time

- **Device ID login off** → initialization / sign-in fails. Turn it on (Prerequisites).
- **SKU not in the catalog, or not "Available"** → the product is missing from the catalog
  response, so it can't be bought (Android: `ITEM_UNAVAILABLE` when no requested SKU loads).
  Catch it first with the catalog check (Phase 2).
- **Virtual currency sold directly** → fails. Sell a virtual currency **package** instead.
- **Granting twice** → the same purchase can be delivered more than once. Grant exactly once by
  the platform reference's rule: a ledger of real order IDs only where the restore source has
  them (Events API); Inventory API IDs are made up locally and can't key a ledger.
- **Moving off Google Play Billing / StoreKit / Unity IAP's store, or a layer over them
  (RevenueCat, Adapty, Qonversion):** tell the developer that purchases already made through the
  store stay there. Xsolla doesn't see them and won't restore them, so non-consumables and
  subscriptions bought before must still be honored (from saved game state, or by reading the
  store once in a separate file), and the store's product listings stop selling. Consumables
  bought but never consumed are stranded too: while the old store code stays, keep its
  query → grant → consume pass on connect. Unity IAP can't by default: each
  `UnityPurchasing.Initialize` runs one store (the first module that registers one), so with the
  Xsolla module nothing reads Google Play's pending purchases. Tell the developer. A second
  `Initialize` with Unity's standard module just for them is possible in code but untested; don't
  add it without their yes. Ask before removing the old store code if anything still depends on it.
- **Awarding inside the purchase-start call** instead of the async handler → items granted for
  cancelled payments.
- **Consuming in two places** (handler *and* restore path) → double consume errors or lost items.
  Route both through one award-and-consume function.
- **iOS: `import StoreKit`** alongside or instead of `XsollaMobileSDK` → the type names collide and the
  app talks to Apple, not Xsolla. **iOS: `enablePayments` not set** → `start()` logs an error and
  does nothing. **iOS: no transaction observer added** → the player is never signed in, and
  purchases fail with "not logged in".
- **Test cards outside sandbox** are declined. **Sandbox payments after the first real payment** work
  only for users listed in Publisher Account → Company settings → Users (on a Business
  Account, Settings → Members).

## References

Load only what the current phase needs.

- [`references/android/android.md`](references/android/android.md) — Gradle install, `Config`, `BillingClient`, products, purchase, `validateAsync`, `consumeAsync`, restore, response codes
- [`references/android/android-migrate.md`](references/android/android-migrate.md) — moving from Google Play Billing, upgrading an older SDK, the legacy Xsolla Android SDK
- [`references/android/android-sample.md`](references/android/android-sample.md) — complete Java sample (`Shop`, Inventory API, Events API variant), for writing the code
- [`references/ios/ios-swift.md`](references/ios/ios-swift.md) — detect first, upgrading, SPM install, `SKPaymentSettings`, URL scheme, storefront / regional rules, products, transactions, award exactly once, restore, complete example, running a simulator test payment
- [`references/ios/ios-objc.md`](references/ios/ios-objc.md) — Objective-C equivalents. Shared concepts stay in `ios-swift.md`
- [`references/unity/unity.md`](references/unity/unity.md) — package install routes, Android EDM4U, `XsollaStoreClient` builders, purchase, validate, consume, restore, platform notes, iOS storefronts / App Store split / simulator build, migrating from the legacy SDK
- [`references/unity/unity-sample.md`](references/unity/unity-sample.md) — complete `XsollaStoreClient` example, for writing the code
- [`references/unity/unity-iap.md`](references/unity/unity-iap.md) — Unity IAP 4.x bridge (`XsollaPurchasingModule`, `IDetailedStoreListener`, `ConfirmPendingPurchase`)
- [`references/unity/unity-iap-sample.md`](references/unity/unity-iap-sample.md) — complete Unity IAP 4.x example, for writing the code
- [`references/unity/unity-iap5.md`](references/unity/unity-iap5.md) — Unity IAP 5.x adapter package (`XsollaPurchasingStoreWrapper`, `StoreController`, `ConfirmPurchase`)
- [`references/validation-and-restore.md`](references/validation-and-restore.md) — client vs server validation, Inventory API vs Events API vs webhooks, migrating a live project
- [`references/buy-button.md`](references/buy-button.md) — Web Shop link-out, where it is allowed, SDK vs link approach, fulfillment
- [`references/testing.md`](references/testing.md) — sandbox, debug logging, test cards, sandbox user policy, optional in-game checklist, common errors
- [`references/publisher-account.md`](references/publisher-account.md) — who does what, the developer's click paths, why the agent stops, live or new per object

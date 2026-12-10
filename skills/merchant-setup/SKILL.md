---
name: merchant-setup
description: >-
  Guide for a merchant or developer setting up an Xsolla Account
  and obtaining API credentials. Use when the user needs that account, API keys,
  merchant-level versus project-level keys, sandbox mode, to accept payments,
  to start an Xsolla integration, or to test payments. The agent cannot create
  the account. This skill gives the exact steps the user completes manually.
metadata:
  owner: y-klochikhin
  domain: orchestrator
---

# Merchant Setup

AI Agent **cannot** create an Xsolla account automatically. The user must complete the registration steps manually.

**CLI referrer.** Prefix every `xsolla` command you run with
`XSOLLA_REFERRER="xsolla-ai-kit/<version> (<agent>)"`: `<version>` is the `version` in the
kit's `.claude-plugin/plugin.json`, and `<agent>` is `claude-code`, `codex`, `cursor`,
`gemini-cli` or `other`. Each command gets its own shell, so prefix each one; don't rely on
an `export`. In PowerShell, set `$env:XSOLLA_REFERRER` in the same command. The kit's
scripts set it themselves.

## Step 0: Check for Existing Credentials

**Before anything else**, check whether the project root has a `.env` file. If
there is none, continue with the steps below.

If there is one, do not open it with a file tool and do not print it: it may hold
the project API key, and whatever you read lands in the conversation.

The merchant and project IDs are not secrets. Print only their lines. A line that
starts with `#` is a comment, not a value:

```bash
grep -E 'XSOLLA_(MERCHANT_ID|PROJECT_ID)=' .env
```

In PowerShell: `Select-String -Path .env -Pattern 'XSOLLA_(MERCHANT_ID|PROJECT_ID)='`.

Do not check the key yourself. Ask the user whether `.env` has a value for
`XSOLLA_PROJECT_API_KEY`. If both IDs are there and the user says the key is too,
continue with the integration.

If anything is absent, continue with the steps below.
Do not ask the user to paste the project API key into chat: the user adds
`XSOLLA_PROJECT_API_KEY` to `.env` themselves
([Step 5](#step-5-write-credentials-to-env)).

If the user pastes a key or token into the chat anyway, do not use it and do not
repeat it. Tell them to treat it as exposed and to replace it in Publisher Account.
The new one goes into `.env` or the signed-in CLI, not into the chat.

**Where the key lives:**

- A shop the user codes (`shop-setup`) has a project directory. Its `.env` holds the merchant id, project id, and project API key ([Step 5](#step-5-write-credentials-to-env)): you write the two ids, the user adds the key. That file is for the application. A command of yours that needs the key loads `.env` in the same command, as `source .env` does in bash, and uses the variable. The value never goes into the command text, the output, or the chat.
- A shop created on Xsolla's side (`nocode-shop-setup`) has no project directory. Do
  not create `.env`; use the project key held by the signed-in Xsolla CLI instead.
- The durable replacement is an Xsolla MCP that acts as the signed-in user: your own calls then need no key. It is not available for these calls yet. Until it is, the signed-in CLI is the bridge.
- When `xsolla auth login` reports that it created a Store API key for the project and saved it to the keychain, CLI commands use that key. Don't ask the user for a key and don't copy it into `.env` or the chat. Check it with one read-only catalog command for this project. If that read returns 401, `auth login` made no key for this project (seen after switching projects). Create one project key with `xsolla publisher create-api-key` (confirm it with `xsolla publisher --help`): the CLI saves it to the keychain and uses it. The command also prints the key on standard output, so run it with `> /dev/null` (`> $null` in PowerShell): the key must not reach the conversation. Then continue. Don't put it in `.env` for the CLI: the CLI doesn't read an API key from a `.env` in the working folder. A key the user made by hand goes into the shell that runs the CLI, as `XSOLLA_API_KEY`. Create one key per project, not one per run. Never ask the user to paste a session token.

**The credential blocker.** If the read still returns 401 after a key was created,
stop and tell the user what to do next:

1. Run `xsolla auth login` again in their own terminal.
2. Check in Publisher Account that the signed-in account has access to this project.
3. Or create the project key in Publisher Account
   ([Step 3](#step-3-generate-a-project-level-api-key)). It goes into the shell that
   runs the CLI, as `XSOLLA_API_KEY`; the user sets it themselves, not through the chat.

Do not ask for a key in chat as a fallback.

---

## Step 1: Create a Publisher Account

Direct the user to: **https://publisher.xsolla.com/signup**

### Individual vs. Company account

| | Individual | Company |
|---|---|---|
| **When to use** | Just testing, evaluating Xsolla, quick sandbox setup | Committed to going live, need a contract |
| **Registration** | Simple — email, Google, or social login | Requires company details for the licensing agreement |
| **Contract** | Still needed for live payments, but can skip for sandbox | Submit from the Agreements tab once ready |

For pure exploration and sandbox testing, an individual account is the fastest path. The user can always add company details later when submitting the licensing agreement.

> Publisher Account uses two-factor authentication. Confirmation code is sent to the registered email.

---

## Step 2: Extract IDs from a Publisher Account URL

The user doesn't need to hunt for IDs — they're embedded in every Publisher Account URL. Parse them directly if the user shares a link.

URL pattern:
```
https://publisher.xsolla.com/{merchant_id}/projects/{project_id}/...
```

Examples:
- `https://publisher.xsolla.com/{merchant_id}/settings/api_key` → merchant ID is in the URL
- `https://publisher.xsolla.com/{merchant_id}/projects/{project_id}/edit/api_key` → both IDs are in the URL

If the user doesn't share a URL, tell them:
- **Merchant ID**: visible in the URL on any Publisher Account page, or under `Company settings → Company`
- **Project ID**: visible in the sidebar next to the project name, or in the URL when inside a project

---

## Step 3: Generate a Project-Level API Key

> ⚠️ **Critical**: The API key is shown **only once** at creation time. It is never sent by email. The user must copy and save it immediately — it cannot be recovered.

For standard integration, the **project-level key** is sufficient.

- Location: `Project settings → API key`
- Direct URL: `https://publisher.xsolla.com/{merchant_id}/projects/{project_id}/edit/api_key`
- Scope: this project only
- General project-level API auth format: `Authorization: Basic Base64({project_id}:{api_key})`.
  Use this only for endpoints whose contract specifies project-level Basic auth.

To generate:
1. Open the URL above (with the real IDs)
2. Click **Create**
3. Copy and store the value immediately. For a coded shop it goes straight into `.env` ([Step 5](#step-5-write-credentials-to-env)), not into the chat

### Merchant-level API key (optional)

Only needed for Xsolla CLI or API calls where the endpoint URL has **no `project_id`** path parameter.

- Location: `Company settings → API keys` → `https://publisher.xsolla.com/{merchant_id}/settings/api_key`
- Auth format: `Authorization: Basic Base64({merchant_id}:{api_key})`

**Rule of thumb**: follow the authentication contract for the specific API.
Some APIs use project-level credentials and others require a merchant-level
key. Quest Platform publisher routes are an API-specific exception: they take
the merchant ID as the HTTP Basic username, as described in the
[access reference of `quest-setup`](../quest-setup/references/auth-credentials.md).
Do not apply that Quest Platform format to Catalog, Store, or unrelated APIs.

---

## Step 4: Sandbox Mode — No Contract Needed

> ℹ️ Development can start **immediately** after account creation — no signed contract required.

A project-level API key is all that's needed to run a full sandbox integration: create tokens, test the payment UI, configure the catalog.

When going live, the only change needed is switching the mode from `sandbox` to production in the integration. Everything else stays the same.

What requires a **signed licensing agreement** (submit from the **Agreements** tab in Publisher Account):
- Accepting real payments from end users
- Completing the Tax Interview (W-8 for non-US / W-9 for US)

Contract review typically takes a few business days — submit it well before the planned launch date.
Full go-live checklist (utils probe, flip sandbox flags, deploy, live payment tests): **`production`**.

---

## Quick Reference

| Resource | URL |
|----------|-----|
| Sign up | https://publisher.xsolla.com/signup |
| Publisher Account | https://publisher.xsolla.com |
| API Reference | https://developers.xsolla.com/api |
| Getting started guide | https://developers.xsolla.com/get-started/work-in-pa/create-first-project/ |
| FAQ — API keys | https://developers.xsolla.com/dev-resources/faq/general/#faq_project_settings |

---

## Step 5: Write Credentials to .env

For a coded shop, the project-local `.env` holds `XSOLLA_MERCHANT_ID`,
`XSOLLA_PROJECT_ID`, and `XSOLLA_PROJECT_API_KEY`. For a
Shop Builder shop without a code repository, do not create `.env`; the signed-in
Xsolla CLI holds the project key.

**Keep `.env` out of Git first.** Run both checks before any value is saved. Exit
code 128 means the folder is not a Git repository: skip this part.

```bash
git ls-files --error-unmatch .env
git check-ignore -q .env
```

- `git ls-files`: exit code 1 means `.env` is not tracked; carry on. Exit code 0
  means it is tracked. `.gitignore` does not help then, and the key would be
  committed: stop this step and tell the user. On their yes, untrack the file with
  `git rm --cached .env`, then carry on. A key the file already held is in the Git
  history: tell the user to replace it in Publisher Account.
- `git check-ignore`: exit code 0 means `.env` is ignored. Exit code 1 means it is
  not: add `.env` to `.gitignore`.

**The two IDs.** When there is no `.env`, create it with your file tool, with the
confirmed IDs in place of the placeholders and the key line empty:

```
XSOLLA_MERCHANT_ID={merchant_id}
XSOLLA_PROJECT_ID={project_id}
XSOLLA_PROJECT_API_KEY=
```

When `.env` already exists, do not open it. Step 0 printed its ID lines: if one is
missing or differs from the confirmed ID, give the user the exact line, and they
put it in when they add the key.

**The key.** The user opens Publisher Account, creates the key
([Step 3](#step-3-generate-a-project-level-api-key)), and pastes it after
`XSOLLA_PROJECT_API_KEY=` in `.env` in their own editor. You never see it.

On macOS and Linux, run `chmod 600 .env`. Windows has no such mode: skip it there.

Never print or echo the key, even masked or encoded, and do not check its value.
The backend you generate for this shop must stop at start with
`XSOLLA_PROJECT_API_KEY is empty` when the variable is not set: that is the check
for the key.

## Checklist

- [ ] `.env` checked for existing credentials (Step 0)
- [ ] Publisher Account created (individual or company)
- [ ] Merchant ID known
- [ ] Project ID known
- [ ] Project-level API key securely available in `.env` for a coded shop or the signed-in CLI for Shop Builder
- [ ] For a coded shop, `.env` is ignored by Git and not tracked, with mode 600 on macOS and Linux
- [ ] *(Optional)* Merchant-level API key saved — only needed for CLI or cross-project API calls

Once credentials are available from `.env` or the signed-in CLI, proceed with the integration.

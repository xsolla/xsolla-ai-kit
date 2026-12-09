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

**Before anything else**, check for a `.env` file in the project root. Parse it
as text and inspect only whether the expected names have non-empty values.
Never run `source`, `eval`, or shell interpolation on `.env`. Do not print the
file, values, or encoded headers.

```bash
python3 - <<'PY'
from pathlib import Path

expected = (
    "XSOLLA_MERCHANT_ID",
    "XSOLLA_PROJECT_ID",
    "XSOLLA_PROJECT_API_KEY",
)
values = {}
path = Path(".env")
text = path.read_text(encoding="utf-8-sig", errors="replace") if path.is_file() else ""
for line in text.splitlines():
    line = line.rstrip("\r\n").strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    name, _, value = line.partition("=")
    name = name.strip()
    if name.startswith("export "):
        name = name[7:].strip()
    if name not in expected:
        continue
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    elif value.startswith("#"):
        value = ""
    values[name] = value
for name in expected:
    print(f"{name}: {'set' if values.get(name) else 'missing'}")
PY
```

Report only `XSOLLA_MERCHANT_ID: set/missing`,
`XSOLLA_PROJECT_ID: set/missing`, and `XSOLLA_PROJECT_API_KEY: set/missing`.
If all three are set, continue with the integration without showing any values.

If the file is missing or any variable is absent, continue with the steps below.
For a coded shop, tell the user which required key is missing from the
project-local `.env`. Do not ask them to paste the project API key into chat:
the user adds `XSOLLA_PROJECT_API_KEY` to `.env` themselves
([Step 5](#step-5-write-credentials-to-env)), then you run this check again.

If the user pastes a key or token into the chat anyway, do not use it and do not
repeat it. Tell them to treat it as exposed and to replace it in Publisher Account.
The new one goes into `.env` or the signed-in CLI, not into the chat.

**Where the key lives:**

- A shop the user codes (`shop-setup`) has a project directory. Its `.env` holds the merchant id, project id, and project API key ([Step 5](#step-5-write-credentials-to-env)): you write the two ids, the user adds the key. That file is for the application.
- A shop created on Xsolla's side (`nocode-shop-setup`) has no project directory. Do
  not create `.env`; use the project key held by the signed-in Xsolla CLI instead.
- When `xsolla auth login` reports that it created a Store API key for the project and saved it to the keychain, CLI commands use that key. Don't ask the user for a key and don't copy it into `.env` or the chat. Check it with one read-only catalog command for this project. If that read returns 401, `auth login` made no key for this project (seen after switching projects). Create one project key with `xsolla publisher create-api-key` (confirm it with `xsolla publisher --help`): the CLI saves it to the keychain and uses it. Then continue. Don't put it in `.env` for the CLI: the CLI doesn't read an API key from a `.env` in the working folder. A key the user made by hand goes into the shell that runs the CLI, as `XSOLLA_API_KEY`. Create one key per project, not one per run. If the read still returns 401 after that, stop and report the credential blocker; do not ask for a key in chat as a fallback. Never ask the user to paste a session token.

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

Before saving any values, verify `.env` is ignored by Git. Add it to `.gitignore`
before creating a new file.

Write the two IDs with the script below, with the confirmed IDs in place of the
placeholders. It creates `.env` when there is none and sets the file's mode to `600`.
In an existing file it updates the assignments in place, lines that start with
`export NAME=` included, adds no duplicate, and leaves every other line as it was.
It never takes or writes the key: when the file has no `XSOLLA_PROJECT_API_KEY`
line, it adds an empty one.

```bash
python3 - "{merchant_id}" "{project_id}" <<'PY'
import sys
from pathlib import Path

names = ("XSOLLA_MERCHANT_ID", "XSOLLA_PROJECT_ID")
if len(sys.argv) != 3 or not all(value.isdigit() for value in sys.argv[1:]):
    sys.exit("usage: <merchant_id> <project_id>, both numbers")
ids = dict(zip(names, sys.argv[1:]))
path = Path(".env")
text = path.read_bytes().decode("utf-8-sig") if path.is_file() else ""
eol = "\r\n" if "\r\n" in text else "\n"
lines = text.splitlines()
seen = set()
for index, line in enumerate(lines):
    stripped = line.strip()
    if not stripped or stripped.startswith("#") or "=" not in stripped:
        continue
    name = stripped.partition("=")[0].strip()
    export = "export " if name.startswith("export ") else ""
    name = name[len(export):].strip()
    seen.add(name)
    if name in ids:
        lines[index] = f"{export}{name}={ids[name]}"
lines += [f"{name}={ids.get(name, '')}"
          for name in (*names, "XSOLLA_PROJECT_API_KEY") if name not in seen]
path.touch(mode=0o600)
path.chmod(0o600)
path.write_bytes((eol.join(lines) + eol).encode("utf-8"))
PY
```

The user adds the key themselves: they open `.env` in their editor and paste it
after `XSOLLA_PROJECT_API_KEY=`. Then run the Step 0 check again.

Never source, execute, or interpolate `.env`. After writing, confirm only the
set/missing state of each key. Never print or echo saved values, even masked or
encoded.

## Checklist

- [ ] `.env` checked for existing credentials (Step 0)
- [ ] Publisher Account created (individual or company)
- [ ] Merchant ID known
- [ ] Project ID known
- [ ] Project-level API key securely available in `.env` for a coded shop or the signed-in CLI for Shop Builder
- [ ] For a coded shop, `.env` has mode 600 and is ignored by Git
- [ ] *(Optional)* Merchant-level API key saved — only needed for CLI or cross-project API calls

Once credentials are available from `.env` or the signed-in CLI, proceed with the integration.

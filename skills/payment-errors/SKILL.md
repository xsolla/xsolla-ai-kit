---
name: payment-errors
description: >-
  Error 3007: most likely cause and fix when subscription checkout fails before
  the card form. Most likely the subscriptions webhooks aren't activated, or the
  plans were created only through the API. Use when a subscription checkout
  fails with this code. Proposes only changes the user makes themselves, and
  names each change's effect on the live site before asking.
metadata:
  owner: j.manashti
  domain: payments
  status: draft
---

# Payment errors

Error 3007 can stop partners before their first sandbox subscription payment,
and its message doesn't say the fix. This skill gives the most likely causes, the
fixes, and what to send support when the fixes don't work.

## Rules

- **Say "most likely cause".** You can't see the project's settings. Never say
  you checked them or found the cause.
- **The retry is the check.** After each fix, the user retries the same
  checkout. Each step says where the same error sends you; the last stop is
  [Contact support](#contact-support).
- **The user makes every change.** Each fix is a change in Publisher Account.
  Propose it; don't make it. Project changes apply to the live site too, so
  before you ask, say what each change does there.
- In anything public, write IDs as `<merchant_id>` and `<project_id>`. Tokens and
  keys go to Xsolla support only.

## Error 3007: subscription checkout fails before the card form

Checkout for a subscription plan fails with 3007 before the card form shows.

| Code | Most likely cause | Fix |
|------|-------------------|-----|
| 3007 | Subscriptions webhooks not activated | Click **Test** on the subscriptions webhooks page, then retry |
| 3007 | Plans created only through the API (temporary) | Create one plan in Publisher Account, then retry |
| 3007 | Wrong integration type, or a project misconfiguration | Not fixable by the partner: contact support |

0. **Sandbox or live.** This path has no token request to read, so use what
   you and the user can see:
   - The address of the checkout that showed 3007:
     `sandbox-secure.xsolla.com` is sandbox, `secure.xsolla.com` is live.
   - If you can read the user's code or config: the sandbox/live table in
     `production` (Step 3), every row except Token body.

   Then ask whether the project already takes real payments. The user can
   check for real payments in the transaction registry under **Finance** in
   Publisher Account. If it does, or the user can't tell, say in steps 1 and 2
   that the live-site effect starts as soon as they make the change.
1. **Subscriptions webhooks.** The fix is to click **Test** at the bottom of the
   subscriptions webhooks page, which activates the subscriptions part of the
   webhooks. Before you give the link, say what that means for the live site:
   once subscriptions are active, the project's plans can also be bought on its
   live site. That's expected. Then ask the user to open this page and click
   **Test**:

   ```text
   https://publisher.xsolla.com/<merchant_id>/projects/<project_id>/edit/webhooks/subscriptions
   ```

   Retry the same checkout. The card form showing means it's fixed. The same
   error: go to step 2.
2. **Plans created only through the API (temporary workaround).**
   <!-- TEMPORARY: remove this step and the table row marked (temporary) once Xsolla activates subscriptions on projects automatically. The Subscriptions team updates the docs and skills then. -->
   Ask whether every plan was created through the API (the Xsolla CLI counts).
   If not, go to step 3. If so, the fix is one plan created in Publisher
   Account under **Items catalog > Subscriptions**. Before you ask, say what it
   does on the live site: it's one of the project's plans, so once
   subscriptions are active it can be bought there too. So the user should
   create a plan they'd be happy to sell. Then ask them to create it, and retry
   the same checkout. The same error: go to step 3.
3. **Anything else.** A wrong integration type or a project misconfiguration
   can't be fixed by the partner: Xsolla has to fix both. A wrong integration
   type is usually handled by the account manager. Go to
   [Contact support](#contact-support).

## Contact support

When a step above sends you here, contact Xsolla support through the chat in
Publisher Account. Send:

| Error | Include |
|-------|---------|
| 3007 | Project ID, merchant ID, subscriptions webhooks status, the purchase token that failed |

## Related skills

- `production`: error 0002-0004 when leaving sandbox.
- `webhooks-impl`: subscription webhook events on the user's backend.

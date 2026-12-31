# CLI maintainer notes

For people maintaining the scripts, not for agent replies. Agent-facing rules are in
`skills/shop-builder-assembly/references/cli-operations.md`.

## Session retry

`apply_plan.py` and `backup_shop.py` do not log in before commands; the CLI refreshes
an expired token on its own. When a command fails with an authentication error, the
script runs `xsolla auth login` once per run,
re-reads `xsolla config list --json`, stops if the merchant, project, or sandbox
setting changed, and retries the command. A second authentication failure ends the
run. The scripts never read a browser cookie, never accept a manually copied PA token,
and do not retry ambiguous API operation failures. A Publisher-session bootstrap
failure, HTTP 429 included, happens before the request is sent: it uses bounded
backoff and never starts a login. If it keeps failing, the run stops with the CLI
error, and the user runs `xsolla auth login` in their own terminal before a rerun.
The scripts check for a bootstrap failure before an authentication failure. So a
bootstrap error that comes with exit code 10 also gets the backoff and then the stop,
not a login. This order is intended.

## Localization reads

Since CLI 1.11.0, `get-localization` takes `--page-ids`: page `_id` values and `common`,
at most 20 scopes a call. Shop Builder answers HTTP 400 without it, and no call reads
every scope at once. `cli_environment.read_localization` reads `common` and every page
of a `get-structure` result in calls of at most 20 scopes and merges the answers into
the `{common, pages.<pageId>.texts}` shape one call has; backup, apply, style and
verification all read through it. Preflight checks that `get-localization --help` lists
`--page-ids` under `Flags:` and stops before the plan on an older CLI.

## Known gaps to track

The official Blocks page is the authoritative product inventory, but the CLI does not
expose a machine-readable mapping from those names to current template modules or
their value contracts. The mapping in `block-catalog.md` therefore combines the
official inventory, the live Add block palette, and sanitized UI-created exports.
Subscriptions is absent from the observed palette, and five palette entries are absent
from the official page. Current exports show that `lead` versus `leadGameSales` is
landing-template-dependent and that `federated` is a runtime wrapper whose effective
module is `values.blockId`. Preserve that wrapper and patch only exported leaf paths.
Track remaining discrepancies as linked gaps rather than guessing aliases.

- Inventory/UI reconciliation: still open
- CLI module and contract discovery: still open

The first dedicated-project run also found defects in Publisher-session reuse,
`verify-website`, and CLI preview authorization. See
[`test-findings.md`](../../skills/shop-builder-assembly/references/test-findings.md) for reproducible evidence.

No script deletes a page: `delete-page` needs `--force` without a terminal, like
`delete-block`, and no script passes it. If an existing target contains paths outside
the confirmed plan, stop before writes and report the extra paths instead of leaving
a silently mixed preset or deleting the whole website.


## Block deletion (ask for the CLI owners)

No script deletes a block, so `block_operations` has no `delete` op. A delete request is
answered `needs_human`: the publisher deletes the block in the Site Builder editor, and
`hide` is offered as the scripted alternative. The gap, as seen in `xsolla` 1.9.4:

- `delete-block` prompts `About to DELETE ... Continue? [y/N]`. Without a terminal it
  fails with `confirmation required: re-run with --force to skip the interactive prompt`,
  and `--force` (documented as "Skip confirmation prompt for destructive operations") is
  the only way past it. The skills never pass `--force` (`run_json` refuses it before the
  CLI starts), so the scripts cannot call `delete-block` at all.
- There is no non-interactive confirmation other than `--force`, for example a flag that
  takes the id being deleted, or a confirmation token.
- On a test site, a `delete-block --force` removed the block (`get-block` then answered
  `block_not_found`) but left its id in the landing's top-level `blocks[]`. A page-scoped
  `update-block` patch that removes the block from `pages[].blocks` leaves the block
  record and its id in `blocks[]` too, and a later `delete-block` answers
  `http_404 block_is_not_presented_on_page`.

Ask: a non-interactive confirmation for `delete-block` that is not `--force`, and a
`delete-block` that also removes the id from the landing's `blocks[]`. Until then a
removal patch leaving the id in `blocks[]` is expected; see "ID dependencies" in
[cli-operations.md](../../skills/shop-builder-assembly/references/cli-operations.md#id-dependencies).

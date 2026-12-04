# xla-pages

Adds pages to the XLA Pages site in Shop Builder, each modelled on a reference page that is
already on the site: by `duplicate-page`, or from scratch with `add-page`, `create-block
--block-version` and `bind-block-field`. Blocks, versions and data bindings are read from the
site; a batch row holds only what differs.

## Status

Draft. The flow ran end to end with Xsolla CLI 1.10.0 on an unpublished copy of the live site on
2026-11-30: a dynamic copy that shares its reference's paths connection, a dynamic copy with its
own games filter and field overrides, a static copy, and a page from scratch. Each passed the
read-back check. It has not written to the live site.

The earlier version built pages from a hand-written manifest. That manifest no longer matched
the site (the game route, where a block keeps its package name, navigation and footer as page
blocks, the hero's fields, no games filter), so no plan could be rendered. The manifest and the
/pub preflight report are gone.

## Happy path

```bash
python3 -I scripts/backup.py --out-dir .xsolla/xla-run/backup
python3 -I scripts/render_plan.py --batch batch.json --backup-dir .xsolla/xla-run/backup --output .xsolla/xla-run/plan.json
python3 -I scripts/cli_gate.py --plan .xsolla/xla-run/plan.json
python3 -I scripts/apply_pages.py --plan .xsolla/xla-run/plan.json --confirmation-id <id> --backup-dir .xsolla/xla-run/backup
python3 -I scripts/verify_pages.py --plan .xsolla/xla-run/plan.json --backup-dir .xsolla/xla-run/backup
```

All scripts read the local `.xsolla/xla-pages.json` for the merchant, project and slug
(`--config` to use another file, for example one that points at a copy of the site).
[The batch reference](references/batch.md) describes the rows.

## Tests

```bash
cd skills/xla-pages && python3 -m unittest discover -s tests -v
```

They run against `tests/stand_in_cli.py`, a stateful stand-in for the CLI with invented values.
Covered: a plan takes blocks and versions from the reference; fifteen kinds of refused row; an
override of a package the reference has twice; ids the CLI reports as strings; the
page limit; each way to create a page; nine stops before the first write (an edited plan, a wrong
confirmation id, a changed site, a published site, the wrong CLI target, sandbox mode, a missing
command, a missing flag, another site); a published site the config names; a stop partway; the
exact difference the check reports; commands outside the list never reach the CLI.

## What the real site showed

- A federated block has `devName` (`@xla-pages/hero`), `values.blockId` (`_xla-pages_hero`, the
  `--module` of `create-block`), `values.version`, and its fields in `values.internalBlockValues`.
- `get-structure` returns an empty `valuesSystem.dataProviderConnections`; `list-data-connections`
  has them. A site is published when its `metadata.publishedAt` is set.
- `duplicate-page` gives the copy its own data connection and keeps the reference's paths
  connection. Its SEO bindings follow the copy.
- A page gets its own games filter in two writes: `add-data-connection` with the paths provider,
  then an `update-block` page patch of `path.connectionId`. The server then gives the page a new
  data connection; its blocks stay bound to the one the copy was made with, which reads the same
  data. `update-page` has no flag for the provider.
- `patch-block --values` with part of `internalBlockValues` replaces the whole object. The
  scripts use `update-block` with exact paths, which the CLI's help calls deprecated.
- `add-page --type blank` with a provider creates no blocks and reuses a paths connection that
  already has the same provider and input.
- A hero 1.0.7 created today has `partnerName`, `partnerLogoSrc` and `providerSlug` in its schema.
  Hero blocks made earlier keep the same values in `coBrand` and `provider`.
- Two reads of the same site give the same fingerprint, so "the site changed" is a real change.

## Not verified yet

- **Rendering.** The check compares data. Nobody has looked at a page this skill made.
- **Which hero fields the block reads**, `coBrand.partnerName` and `provider` or `partnerName` and
  `providerSlug`. A `scratch` row can set both.
- **A write to the published site.** Every run so far was on an unpublished copy.
- **SEO bindings of a `scratch` page** are written and not read back: they live in the page's
  texts, which the check doesn't read.
- **Paths providers other than the games catalog.** `provider_input` passes any input through;
  only `ugc-d-paths-games-provider-v2` has run.
- **Publication.** No page made here has been published, so nothing shows how many URLs a new
  page adds to a publication or how long it takes.

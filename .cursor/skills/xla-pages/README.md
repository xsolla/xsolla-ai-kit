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

The SEO read-back, the block-version warning and the render smoke went in on 2026-12-08.
`get-page-seo`, `get-rendered-block-html` and the block registry were read against the live site
that day and behave as described below; no write has gone through them, so the first live run is
still the step that takes this out of draft.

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

`apply_pages.py` and `verify_pages.py` take `--render` to also render each static page once; what
that can and cannot show is in [SKILL.md](SKILL.md) under "Known limits".

All scripts read the local `.xsolla/xla-pages.json` for the merchant, project and slug
(`--config` to use another file, for example one that points at a copy of the site).
[The batch reference](references/batch.md) describes the rows.

## Tests

```bash
cd skills/xla-pages && python3 -m unittest discover -s tests -v
```

They run against `tests/stand_in_cli.py`, a stateful stand-in for the CLI with invented values.
Covered: a plan takes blocks and versions from the reference; seventeen kinds of refused row
(among them a field the reference lacks, named with the fields it has, and a project the catalog
has no games for); `--describe`; a paths provider the skill can't check, listed as `unchecked`;
a reference block behind the registry, and a registry that does not answer; a row that names the
paths provider; a `scratch` page that gets its own catalog connection, and one whose catalog input
reads the reference's data and is refused; the gate's
`deprecated`; the page limit; each way to create a page; a `scratch` field the new block lacks;
eleven stops before the first write (an old plan version, an edited plan, a wrong confirmation id,
a changed site, a published site, the wrong CLI target, sandbox mode, a missing command, a missing
flag, another site); a published site the config names; a stop partway; the exact difference the
check reports, in the blocks and in the SEO of both methods; a SEO field nothing reads back, named
rather than passed over; a static page that renders nothing, and a dynamic page that is not
rendered at all; commands outside the list never reach the CLI.

Each refusal has a passing twin: a plan that renders beside each refused row, an up-to-date
registry beside the one that is behind, a page that passes beside the one whose SEO was changed.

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
- The hero source (1.0.8, `co-brand-partner.ts`) reads both: `partnerName`, then `providerSlug`,
  then the `provider` select, then `coBrand.partnerName`. `provider` is a select of `none` and the
  ids in `@xla-pages/common` `PAYMENT_PROVIDERS` (`paypal`, `paysafecard`, `toss`, `naver-pay`,
  `klarna`); the badge rules are in [the batch reference](references/batch.md).
- The public catalog answers 200 with empty `data` both for a mode no game records and for a
  `publisher_project_id` it doesn't know (checked with `1`). Without `mode` it still answers, so
  the preflight asks again without it to tell the two apart. Without `publisher_project_id` it
  answers 422.
- The live site runs on three providers: `ugc-d-paths-games-provider-v2` (7 connections, one per
  dynamic page, with `mode` filters such as `payment:24`, `provider_name:toss`, `role:provider`),
  `ugc-d-data-game-provider-v2` (13, all with the same input, attached by the server) and
  `ugc-d-catalog-games-provider-v2` (1, read by a block). Site Builder's server registry has
  exactly those three in the family, so a row's `provider_id` is checked against them and only the
  paths one may be named. `PLUGINS-DATA-CONTRACT.md` in sb-custom-blocks still describes
  `ugc-s-paths-games-provider` and `ugc-s-data-game-provider`, which this site does not use. The
  catalog preflight runs for the paths provider only; any other is listed in the plan's `unchecked`.
- **A connection's input can itself hold a `#VC:` reference.** The live catalog connection's input
  is `{"mode": "", "providerName": "#VC:<route-params>:slug", "publisherProjectId": "…"}`, which is
  how a provider page passes the slug in its URL to the list its block reads. A `scratch` page
  copies such an input as it is; the route-params connection is site-wide, so the copy reads the
  same thing. A row is refused when the input points at the reference page's own data connection,
  because the copy would then read the reference's record.
- `list-block-modules` (CLI 1.10.0, 2026-12-08) lists the standard modules only, each as `module`
  and `uiName`: 27 of them, no federated block, no version. The host builds that list from two
  fixed enums, not from the blocks service, which does hold each federated block's `version`.
  `get-block-schema --module _xla-pages_hero` answers 400 "Unknown block module" for the same
  reason. No CLI command gives the latest version of an `@xla-pages` block.
- The blocks service answers it instead, over its own tRPC endpoint (`BLOCKS_REGISTRY_URL`),
  anonymously and read-only: `GET /getBlocks?input={"isDev":false}` returns every published custom
  block as `{id, name, version, publishedAt, showAsNative, url}`. `id` is the `--module` of
  `create-block` (`_xla-pages_hero`) and `name` is the package (`@xla-pages/hero`). `isDev: true`
  adds unstable prereleases, which a reference page must never carry, so the plan reads the stable
  list only. Checked on 2026-12-08: 518 published blocks, 9 of them `@xla-pages`. This is a second
  endpoint outside the CLI, as the games catalog already is; both are read-only and anonymous.
- `get-page-seo` (read on the live site on 2026-12-08) returns `{domain, pageId, seo}`. In `seo`,
  `title`, `description` and `ogImage` are `{enable, localizationId, translations: {locale: text}}`
  and `indexable`, `canonicalUrl`, `customHeadHTML` and `manifest` are plain values.
  **A bound SEO field has the `#VC:<connection>:<output>` reference as its text for that locale.**
  On the live site a dynamic page carries 27 locales, and its `title` is bound **in `en-US` only**;
  the other 26 hold translated text, and `description` is plain text in all of them. `ogImage` has
  one locale. So a check compares each locale on its own and names the ones that differ.
  `openGraphTitle` and `openGraphDescription` can be bound and are not in the answer, so a row that
  binds them is reported under `seo_unverified` instead of passing quietly.
- A dynamic page's `canonicalUrl` keeps the `:param` as it is (`https://.../:slug`).
- `get-rendered-block-html` does not return HTML, despite the name. It fetches the preview
  server-side and answers with the rendered CSS class names: on the live site's one static page,
  74 of them, every one a hashed build name like `_14pj61w0`, so they do not even say which block
  is which. It also takes the page's path as it is, with no value for a `:param`: asked for a
  dynamic page it answers `http_404` with `Preview fetch failed (404) for
  .../internal-preview/<site>/games/:slug/en-US`. So the render check can say that a static page
  rendered something, and nothing else. It mints an ordinary single-use preview key; it does not
  enable a public preview, which stays forbidden.
- The live site is 8 pages, 7 of them dynamic, so `--render` has one page it can even try. That is
  why it is a flag and not part of every run.
- Read against the registry on 2026-12-08, the live site's blocks are behind almost everywhere:
  four versions of the hero across its pages (`1.0.7`, `1.0.8-…`, `1.1.0`), five of
  `top-up-packages`, four of `about-game-carousel`, and several of them **unstable prereleases**
  (`1.0.2-crsh-41.0`, `0.1.0-xlapagesn-380.1`). A copy takes what its reference carries, so without
  `behind` a row would quietly put a prerelease on a new live page. This is the reason the warning
  exists; it is not hypothetical.
- CLI 1.10.0's help calls `update-block` deprecated and points at `patch-block`, which replaces the
  whole `internalBlockValues`. Nothing replaces exact-path edits yet, so the gate reports
  `deprecated` and the scripts keep `update-block`. If the CLI drops it, the gate blocks.
- Two reads of the same site give the same fingerprint, so "the site changed" is a real change.

## Not verified yet

- **Rendering, beyond "something came out".** `--render` can only say that a static page rendered
  at least one element, because the command returns class names and skips dynamic pages (above).
  Nobody has looked at what a page this skill made actually shows.
- **What a block's `values.schema` holds on the real site**: every field or only the bindable ones.
  The `scratch` field check takes the schema and the values the block was created with together.
- **A write to the published site.** Every run so far was on an unpublished copy.
- **The SEO of a page this skill made, on the real site.** `get-page-seo` was read on the live
  site's own pages on 2026-12-08, and the stand-in CLI models what came back; no page created by a
  row has been read back through it yet.
- **Paths providers other than the games catalog.** `provider_input` passes any input through;
  only `ugc-d-paths-games-provider-v2` has run.
- **Publication.** No page made here has been published, so nothing shows how many URLs a new
  page adds to a publication or how long it takes.

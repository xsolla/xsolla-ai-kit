# xla-pages

Adds content to XLA Pages in two places:

- **Game records in the XLA Pages API**, called directly over HTTPS with the token the Xsolla CLI
  holds: a game's status, attributes, `extra_data`, payment methods, role, genres and images. A
  batch row says only what it manages; the plan is the difference from what the API stores.
- **Pages in Shop Builder**, through the Xsolla CLI, each modelled on a reference page that is
  already on the site: by `duplicate-page`, or from scratch with `add-page`, `create-block
  --block-version` and `bind-block-field`. Blocks, versions and data bindings are read from the
  site; a batch row holds only what differs.

## Status

Draft.

The pages flow ran end to end with Xsolla CLI 1.10.0 on an unpublished copy of the live site on
2026-11-30: a dynamic copy that shares its reference's paths connection, a dynamic copy with its
own games filter and field overrides, a static copy, and a page from scratch. Each passed the
read-back check. It has not written to the live site.

CLI 1.11.0 (2026-12-30) made `get-localization` read only the scopes `--page-ids` names, at
most 20 a call, so the backup now reads `common` and every page in calls of 20. That change is
covered by the tests against the stand-in CLI; it hasn't run on a real site yet.

The games flow has **made no write to the real API**. On 2026-12-01 its reading half ran
against the real API: a plan for rows equal to what is stored came out empty, the check passed
for a game and for a coin with every listing and both controls, and the apply preconditions
passed with zero writes. Everything that writes is covered by the tests only, against a
stand-in built from the API's OpenAPI document. Nothing was created on the real API to test
with, because a game can't be removed.

The SEO read-back, the block-version warning and the render smoke went in on 2026-12-08.
`get-page-seo` and `get-rendered-block-html` were read against the live site that day and behave
as described below; no write has gone through them, so the first live run is still the step that
takes this out of draft.

The earliest version built pages from a hand-written manifest. That manifest no longer matched
the site, so no plan could be rendered. The manifest and the /pub preflight report are gone.

## Happy path

Game records:

```bash
python3 -I scripts/games_plan.py --batch games.json --output .xsolla/xla-run/games-plan.json
python3 -I scripts/games_apply.py --plan .xsolla/xla-run/games-plan.json --confirmation-id <id> --limit 1
python3 -I scripts/games_apply.py --plan .xsolla/xla-run/games-plan.json --confirmation-id <id>
python3 -I scripts/games_verify.py --plan .xsolla/xla-run/games-plan.json
```

Pages:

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
[The games reference](references/games.md) and [the pages reference](references/batch.md)
describe the rows.

## Tests

```bash
cd skills/xla-pages && python3 -m unittest discover -s tests -v
```

`test_xla_pages.py` runs against `tests/stand_in_cli.py`, a stateful stand-in for the CLI with
invented values. Covered: a plan takes blocks and versions from the reference; seventeen kinds of
refused row (among them a field the reference lacks, named with the fields it has, and a project
the catalog has no games for); an override of a package the reference has twice; ids the CLI
reports as strings; `--describe`; a paths provider the skill can't check, listed as `unchecked`;
a reference block behind the registry, one on a prerelease ahead of it, and a registry that is
not configured; a row that names the paths provider; a `scratch` page that gets its own catalog
connection, and one whose catalog input reads the reference's data and is refused; the gate's
`deprecated` and its `--render`; the page limit; each way to create a page; a `scratch` field the
new block lacks; eleven stops before the first write (an old plan version, an edited plan, a wrong
confirmation id, a changed site, a published site, the wrong CLI target, sandbox mode, a missing
command, a missing flag, another site); a published site the config names; a stop partway; the
exact difference the check reports, in the blocks and in the SEO of both methods; a SEO field
nothing reads back, named rather than passed over; a static page that renders nothing, and a
dynamic page that is not rendered at all; commands outside the list never reach the CLI.

Each refusal has a passing twin: a plan that renders beside each refused row, an up-to-date
registry beside the one that is behind, a page that passes beside the one whose SEO was changed.

`test_games.py` runs against `tests/stand_in_api.py`, a stateful stand-in for the API with
invented values. Covered: a new slug planned as a draft; a row plans only what differs; a row
that matches plans nothing; eighteen kinds of refused row; a filled image slot left alone; the
notes about public status and the provider flag; a creation with everything that hangs off it;
a public game created hidden and opened last; an update that keeps every key it doesn't name;
payment methods with listing checks and their controls; a filter that matches everything
reported; the provider flag moving a game between listings; a game that goes hidden changing
status first; six stops before the first write (an edited plan, a wrong confirmation id,
another project, an expired token, a refused token, a changed game); `--limit` and applying the
same plan again; a failure partway and the plan that picks up the rest; requests outside the
list never reach the network; a rate limit waited out; the token absent from public reads and
from errors.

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
  paths one may be named. An older `ugc-s-*` pair is still described in places; this site does not
  use it. The catalog preflight runs for the paths provider only; any other is listed in the plan's
  `unchecked`.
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
- Shop Builder's custom-block registry does hold it, and the plan reads the latest **release** of
  each block from there. Its address is a Xsolla-internal service and is not in this repository:
  put it in `blocks_registry_url` in the local config, or in `XLA_BLOCKS_REGISTRY_URL`. Without it
  the plan says so under `unchecked` and simply has no `behind` list; nothing else changes. The
  read is a GET and the scripts never write to it.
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
  is which. It also takes the page's path as it is, with no value for a `:param`, so a dynamic
  page returns 404. The render check can therefore say that a static page rendered something, and
  nothing else. It mints an ordinary single-use preview key; it does not enable a public preview,
  which stays forbidden.
- The live site is 8 pages, 7 of them dynamic, so `--render` has one page it can even try. That is
  why it is a flag and not part of every run.
- Read against the registry on 2026-12-08, the live site's blocks are behind almost everywhere:
  four versions of the hero across its pages (`1.0.7`, `1.0.8-…`, `1.1.0`), five of
  `top-up-packages`, four of `about-game-carousel`, and several of them **unstable prereleases**
  (`1.0.2-crsh-41.0`, `0.1.0-xlapagesn-380.1`). A copy takes what its reference carries, so without
  `behind` a row would quietly put a prerelease on a new live page. This is the reason the warning
  exists; it is not hypothetical. A prerelease that is **ahead** of the latest release is not
  behind anything, so it gets a line in `unchecked` of its own rather than passing in silence.
- CLI 1.10.0's help calls `update-block` deprecated and points at `patch-block`, which replaces the
  whole `internalBlockValues`. Nothing replaces exact-path edits yet, so the gate reports
  `deprecated` and the scripts keep `update-block`. If the CLI drops it, the gate blocks.
- Two reads of the same site give the same fingerprint, so "the site changed" is a real change.

## What the real API showed

Read on 2026-12-01, with no write.

- The token `xsolla auth get-token` prints opens `/integration/*`. It lasts about a day, and
  `get-token` prints a stored token without refreshing it: an expired one is a 401.
- `GET /integration/games` has no filter by slug or project and returns every project's games
  to one token, so the scripts read the whole list and keep the configured project's rows.
- A `draft` game answers 404 on `/pub/games/{slug}/core-attributes` and is in no listing. A
  `retired` one answers 200 and is listed.
- The unfiltered public listing and the `provider:true` listing don't overlap, and together
  they hold every public game of the project.
- Public fields come from: attributes (`title`, `description`, `short_description`,
  `developer`, `publisher`, `game_key_sku`, `game_key_price`, `game_key_price_ico`);
  `extra_data` (`platforms`, `faq`, `payment_methods`, `project_id`, `storefront`); image rows
  (`icon`, `cover`, `media`); tags of type `genre`.
- A storefront entry is `{"mode": "buy", "key_price": {"amount": "…", "currency": "…"}}` or
  `{"mode": "top_up", "currency_name": "…"}`.
- Genres are stored in display form (`Indie`, `Action`, `RPG`) in all but a few rows, and those
  few are case variants of a display form. The plan follows the catalog's spelling.
- Responses carry `x-ratelimit-limit`, `x-ratelimit-remaining` and `x-ratelimit-reset`.

## Not verified yet

- **Any write to the real API.** Creating a game, an attribute, a tag or an image, replacing
  payment methods, a role, `extra_data` or a status have run against the stand-in only. The
  first real run is the test: apply reads every game back and stops at the first difference.
- **Which token the write routes accept.** The OpenAPI document gives them the same requirement
  as the read route that answered 200; no write was sent to confirm it.
- **`from-url` with the configured merchant.** The API checks that the token has access to the
  merchant; that check has not run.
- **Rendering, beyond "something came out".** `--render` can only say that a static page rendered
  at least one element, because the command returns class names and skips dynamic pages (above).
  Nobody has looked at what a page this skill made actually shows.
- **What a block's `values.schema` holds on the real site**: every field or only the bindable ones.
  The `scratch` field check takes the schema and the values the block was created with together.
- **A write to the published site.** Every pages run so far was on an unpublished copy.
- **The SEO of a page this skill made, on the real site.** `get-page-seo` was read on the live
  site's own pages on 2026-12-08, and the stand-in CLI models what came back; no page created by a
  row has been read back through it yet.
- **Paths providers other than the games catalog.** `provider_input` passes any input through;
  only `ugc-d-paths-games-provider-v2` has run.
- **Publication.** No page or game made here has been published, so nothing shows how many URLs
  a new page or game adds to a publication or how long it takes.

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

The games flow has **made no write to the real API**. On 2026-12-01 its reading half ran
against the real API: a plan for rows equal to what is stored came out empty, the check passed
for a game and for a coin with every listing and both controls, and the apply preconditions
passed with zero writes. Everything that writes is covered by the tests only, against a
stand-in built from the API's OpenAPI document. Nothing was created on the real API to test
with, because a game can't be removed.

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

All scripts read the local `.xsolla/xla-pages.json` for the merchant, project and slug
(`--config` to use another file, for example one that points at a copy of the site).
[The games reference](references/games.md) and [the pages reference](references/batch.md)
describe the rows.

## Tests

```bash
cd skills/xla-pages && python3 -m unittest discover -s tests -v
```

`test_xla_pages.py` runs against `tests/stand_in_cli.py`, a stateful stand-in for the CLI with
invented values. Covered: a plan takes blocks and versions from the reference; fifteen kinds of
refused row; an override of a package the reference has twice; ids the CLI reports as strings;
the page limit; each way to create a page; nine stops before the first write (an edited plan, a
wrong confirmation id, a changed site, a published site, the wrong CLI target, sandbox mode, a
missing command, a missing flag, another site); a published site the config names; a stop
partway; the exact difference the check reports; commands outside the list never reach the CLI.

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
- **Rendering.** The checks compare data. Nobody has looked at a page this skill made.
- **Which hero fields the block reads**, `coBrand.partnerName` and `provider` or `partnerName` and
  `providerSlug`. A `scratch` row can set both.
- **A write to the published site.** Every pages run so far was on an unpublished copy.
- **SEO bindings of a `scratch` page** are written and not read back: they live in the page's
  texts, which the check doesn't read.
- **Paths providers other than the games catalog.** `provider_input` passes any input through;
  only `ugc-d-paths-games-provider-v2` has run.
- **Publication.** No page or game made here has been published, so nothing shows how many URLs
  a new page or game adds to a publication or how long it takes.

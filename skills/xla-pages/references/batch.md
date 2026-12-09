# The batch file

`{"pages": [ ... ]}`, one row per new page. Nothing about a block is typed here except the
static values a row overrides.

## Row keys

| Key | Required | What it is |
| --- | --- | --- |
| `reference` | yes | Path of a page that is already on the site, e.g. `/payment/paysafecard/:slug`. The new page is modelled on it. |
| `path` | yes | The new page's path. One `:param` segment when the reference is dynamic, none when it is static. Lowercase letters, digits and hyphens, at most 80 characters. |
| `name` | yes | The page name in the Editor, at most 80 characters. |
| `canonical` | yes | The page's canonical URL, `https://…`. A copy would otherwise keep its reference's. |
| `method` | no | `duplicate` (default) or `scratch`. |
| `mode` | no | Games filter of a dynamic page, sent to the XLA Pages catalog as given: `buy`, `top_up`, `payment:<pid>`, `provider_name:<id>`, `provider:true`, `role:<value>`. The page gets its own paths connection. |
| `provider_input` | no | The whole input of the paths provider, for a provider other than the games catalog. `mode`, when also given, is added to it. |
| `provider_id` | no | The paths provider of the new page, when it is not the reference's. Only a paths provider can be named — today `ugc-d-paths-games-provider-v2`. Naming it gives the page its own paths connection even without `mode`. |
| `fields` | no | Static values to change: `{"<block package>": {"<field>": <value>}}`. A dotted field reaches inside an object: `coBrand.partnerName`. The field must be on the reference block (`--describe` lists them); a field bound to data is refused. |
| `seo` | no | `scratch` only: SEO fields bound to provider outputs, e.g. `{"title": "title", "description": "shortDescription", "ogImage": "cover"}`. A duplicate keeps its reference's. `openGraphTitle` and `openGraphDescription` can be bound, but `get-page-seo` does not return them, so the check lists them under `seo_unverified` instead of passing them. |

A row with an unknown key is refused.

## The three data providers

A page reads through connections, each one a provider plus its input. The XLA Pages family:

| Provider | Kind | Input | Who attaches it |
| --- | --- | --- | --- |
| `ugc-d-paths-games-provider-v2` | paths | `{publisherProjectId, mode?}` | a row, through `mode` / `provider_input` / `provider_id` |
| `ugc-d-data-game-provider-v2` | data | `{publisherProjectId, slug}` | the server, with every dynamic page |
| `ugc-d-catalog-games-provider-v2` | catalog | `{publisherProjectId, mode, providerName}` | copied from the reference |

Only the paths provider is a row's to choose. The data connection comes with the page, and a
catalog connection is reproduced from the reference when a block of it reads one: a `scratch` row
then lists it under the page's `connections` in the plan, and the new page gets its own copy with
the same input. A connection's input may itself hold a `#VC:` reference to another connection's
output — that is how a provider page passes the slug in its URL to the catalog. If that reference
points at the reference page's **own** data connection, the row is refused: a page from scratch
cannot reproduce it, so duplicate the reference instead.

## Read the reference first

The fields a row can change are the ones the reference's blocks have today, and they differ
between blocks of one package made at different times. Print them before writing `fields`:

```bash
python3 -I scripts/render_plan.py --describe /payment/paysafecard/:slug --backup-dir <run>/backup
```

It lists each block with its version, its static fields (dotted, with values) and its bound
fields. A row that names a field the reference lacks is refused with that list.

## The hero's partner badge

Read from `@xla-pages/hero` 1.0.8 (`co-brand-partner.ts`). The badge takes the first of:

1. `partnerName`, the top-level field, on hero blocks made after the move;
2. `providerSlug` (leave it empty: no provider output names a payment provider yet);
3. `provider`, a select of `none`, `paypal`, `paysafecard`, `toss`, `naver-pay`, `klarna`;
4. `coBrand.partnerName`, where hero blocks made before the move keep the name.

So `provider` outranks `coBrand.partnerName`. A copy of the Paysafecard page with only
`coBrand.partnerName` changed still shows Paysafecard.

- **A provider in the select:** set `provider` to its id. That also locks Pay Station to its
  method. Leave the name fields as they are.
- **A provider not in the select:** set `provider` to `none` and the name in `partnerName`, or in
  `coBrand.partnerName` on an older block. `--describe` shows which one the block has. Pay Station
  then shows every method. A lock needs the provider added to the hero, a block release, not a row.

## Examples

A coin page: the same games as the other coin pages, so no `mode`.

```json
{"reference": "/mall/btc/:slug", "path": "/mall/sol/:slug", "name": "Cobrand SOL",
 "canonical": "https://x.la/mall/sol/:slug"}
```

A provider in the hero's select: its static page and its page per game.

```json
{"reference": "/payment/paysafecard", "path": "/payment/klarna", "name": "Klarna",
 "canonical": "https://x.la/payment/klarna",
 "fields": {"@xla-pages/hero": {"title": "Pay with Klarna", "description": "…", "image": "https://…",
                                "coBrand.partnerName": "Klarna"},
            "@xla-pages/top-up": {"providerId": "klarna", "title": "Top up with Klarna"},
            "@xla-pages/games": {"providerId": "klarna"}}}
```

```json
{"reference": "/payment/paysafecard/:slug", "path": "/payment/klarna/:slug", "name": "Cobrand Klarna",
 "canonical": "https://x.la/payment/klarna/:slug", "mode": "provider_name:klarna",
 "fields": {"@xla-pages/hero": {"provider": "klarna"},
            "@xla-pages/top-up-packages": {"provider": "klarna"}}}
```

A provider not in the select, copied from a page whose hero is older than the move:

```json
{"reference": "/payment/paysafecard/:slug", "path": "/payment/acme/:slug", "name": "Cobrand Acme",
 "canonical": "https://x.la/payment/acme/:slug", "mode": "provider_name:acme",
 "fields": {"@xla-pages/hero": {"provider": "none", "coBrand.partnerName": "Acme"},
            "@xla-pages/top-up-packages": {"provider": "none"}}}
```

The Klarna page built from scratch instead of copied. A hero created today has the top-level
`partnerName`; a field the new block lacks stops the run.

```json
{"reference": "/payment/paysafecard/:slug", "path": "/payment/klarna/:slug", "name": "Cobrand Klarna",
 "method": "scratch", "canonical": "https://x.la/payment/klarna/:slug", "mode": "provider_name:klarna",
 "fields": {"@xla-pages/hero": {"provider": "klarna"},
            "@xla-pages/top-up-packages": {"provider": "klarna"}},
 "seo": {"title": "title", "description": "shortDescription", "ogImage": "cover"}}
```

## Which fields differ between pages of one kind

Read on the live site on 2026-11-30, when its hero blocks still kept the name in `coBrand`.
Check with `--describe` before relying on it: the blocks change.

- **Coin pages** (`/mall/<coin>/:slug`): nothing but the path, name and canonical URL.
- **Provider page per game** (`/payment/<provider>/:slug`): hero `provider` (and the name field
  for a provider outside the select), top-up-packages `provider`, and the `mode`.
- **Static provider page** (`/payment/<provider>`): hero `title`, `description`, `image` and the
  name field; top-up `providerId` and `title`; games `providerId`.

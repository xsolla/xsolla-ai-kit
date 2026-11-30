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
| `fields` | no | Static values to change: `{"<block package>": {"<field>": <value>}}`. A dotted field reaches inside an object: `coBrand.partnerName`. A field bound to data is refused. |
| `seo` | no | `scratch` only: SEO fields bound to provider outputs, e.g. `{"title": "title", "description": "shortDescription", "ogImage": "cover"}`. A duplicate keeps its reference's. |

A row with an unknown key is refused.

## Examples

A coin page: the same games as the other coin pages, so no `mode`.

```json
{"reference": "/mall/btc/:slug", "path": "/mall/sol/:slug", "name": "Cobrand SOL",
 "canonical": "https://x.la/mall/sol/:slug"}
```

A payment provider: its static page and its page per game.

```json
{"reference": "/payment/paysafecard", "path": "/payment/acme", "name": "Acme",
 "canonical": "https://x.la/payment/acme",
 "fields": {"@xla-pages/hero": {"title": "Pay with Acme", "description": "…", "image": "https://…",
                                "coBrand.partnerName": "Acme"},
            "@xla-pages/top-up": {"providerId": "acme", "title": "Top up with Acme"},
            "@xla-pages/games": {"providerId": "acme"}}}
```

```json
{"reference": "/payment/paysafecard/:slug", "path": "/payment/acme/:slug", "name": "Cobrand Acme",
 "canonical": "https://x.la/payment/acme/:slug", "mode": "provider_name:acme",
 "fields": {"@xla-pages/hero": {"coBrand.partnerName": "Acme", "provider": "acme"},
            "@xla-pages/top-up-packages": {"provider": "acme"}}}
```

The same page built from scratch instead of copied:

```json
{"reference": "/payment/paysafecard/:slug", "path": "/payment/acme/:slug", "name": "Cobrand Acme",
 "method": "scratch", "canonical": "https://x.la/payment/acme/:slug", "mode": "provider_name:acme",
 "fields": {"@xla-pages/hero": {"coBrand.partnerName": "Acme", "provider": "acme"},
            "@xla-pages/top-up-packages": {"provider": "acme"}},
 "seo": {"title": "title", "description": "shortDescription", "ogImage": "cover"}}
```

## Which fields differ between pages of one kind

Read on the live site on 2026-11-30. Check the reference page before relying on it: the blocks
change.

- **Coin pages** (`/mall/<coin>/:slug`): nothing but the path, name and canonical URL.
- **Provider page per game** (`/payment/<provider>/:slug`): hero `coBrand.partnerName` and
  `provider`, top-up-packages `provider`, and the `mode`.
- **Static provider page** (`/payment/<provider>`): hero `title`, `description`, `image` and
  `coBrand.partnerName`; top-up `providerId` and `title`; games `providerId`.

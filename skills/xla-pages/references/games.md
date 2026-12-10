# The games batch and the XLA Pages API

`{"games": [ ... ]}`, one row per game. A row names a game by `slug` and says only what it
manages; everything it doesn't name is left as it is. A slug the configured project doesn't have
is created.

## Row keys

| Key | What it is |
| --- | --- |
| `slug` | Required. Lowercase letters, digits and single hyphens, at most 200 characters. Unique across every project and taken for good. It becomes the game's URL segment, so a slug that equals a static page's path is dropped from the dynamic pages. |
| `status` | `draft`, `unclaimed`, `announced`, `early_access`, `released`, `end_of_life`, `legal_hold`, `banned`, `delisted` or `retired`. A new game is a `draft` when the row gives none. `draft`, `legal_hold` and `banned` are hidden from the public API; every other status is public, `retired` and `delisted` included. |
| `attributes` | `{key: value}`: `title`, `short_description`, `description`, `publisher`, `developer`, `release_date`, and for a game sold as a key `game_key_sku`, `game_key_price`, `game_key_price_ico`. Keys are lowercase snake_case; any other key is stored and served in the public `attributes` object. A listed key is added or replaced; the others stay. |
| `extra_data` | Keys of the game's free-form object: `platforms`, `faq`, `storefront`, `project_id`, `provider`. A listed key is set; the others stay. At most 64 KiB in all. |
| `payment_methods` | The game's whole list, replacing what is stored: `[{"id": "<provider id>", "payment_method_id": <PID>, "countries": ["US"]}]`. An empty or missing `countries` means every country. `[]` clears the list. |
| `role` | `game`, `provider`, `crypto` or `influencer`. Read by the `role:<value>` filter only. |
| `genres` | Genres to add. Stored and shown exactly as written; use the spelling the catalog already has. |
| `media` | Images to copy to the Xsolla CDN: `{"type": "cover" | "icon", "source_url": "https://…"}` or `{"type": "media", "order": 1, "source_url": "https://…"}`. A game has one icon, one cover and one image per `order`. A slot that is filled is left as it is. |

A row with an unknown key is refused.

## Examples

A new game. It is created as a draft; nothing serves it until a later row sets a public status.

```json
{"slug": "acme-quest",
 "attributes": {"title": "Acme Quest", "short_description": "…", "description": "…",
                "publisher": "Acme", "developer": "Acme", "release_date": "2027-01-15"},
 "extra_data": {"platforms": ["Windows", "Steam"],
                "storefront": [{"mode": "buy", "key_price": {"amount": "9.99", "currency": "USD"}}],
                "project_id": "<the game's Store project>",
                "faq": [{"question": "…", "answer": "…"}]},
 "genres": ["Action"],
 "media": [{"type": "cover", "source_url": "https://…/cover.png"},
           {"type": "icon", "source_url": "https://…/icon.png"},
           {"type": "media", "order": 1, "source_url": "https://…/1.png"}]}
```

The same game opened to the public, in a later batch:

```json
{"slug": "acme-quest", "status": "released"}
```

A payment provider recorded on games. One row per game; the list replaces what the game had,
so write every provider the game keeps.

```json
{"slug": "acme-quest",
 "payment_methods": [{"id": "acmepay", "payment_method_id": 1234, "countries": ["US", "DE"]}]}
```

A coin, after its pages with the `provider:true` filter exist:

```json
{"slug": "acme-coin", "attributes": {"title": "Acme Coin", "short_description": "…"},
 "extra_data": {"provider": true}, "role": "crypto",
 "media": [{"type": "cover", "source_url": "https://…/coin.png"}]}
```

## What a run writes, in order

For a new game: one `POST /integration/games` with its attributes and `extra_data`; then, where
the row has them, `PUT …/payment-methods`, `PUT …/role`, one `POST /integration/tags` per genre,
one `POST /integration/files/from-url` per image; last, for a public status, one `PUT` that
changes the status only.

For a game that exists: a status that hides the game first; one `POST` or `PUT` per attribute
that differs; one `PUT` with the whole `extra_data` when a listed key differs; then the same
tail as above, with a status that opens the game last.

## What the API does, and where it surprises

- **The host** is `https://xla-pages.xsolla.com`. Routes have no `/v1` prefix; the docs page is
  at `/v1/docs` and the OpenAPI document at `/openapi.json`. `/pub/*` needs no token.
- **A slug is forever.** `DELETE /integration/games/{id}` answers 204 and only sets `retired`.
  The row stays, its slug stays taken, and `retired` is served publicly. No request removes a game.
- **POST is not idempotent.** Only the unique slug stops a second game. A run that stops after
  the POST must be planned again, never sent again.
- **Two project ids.** The row's own `project_id` is the publisher project that owns it, the one
  in the local config. `extra_data.project_id` is the game's Store project, where its SKU and its
  payment methods live. They are different numbers.
- **No project scoping on the server.** One token reads and writes every project's games, and
  the Integration lists have no project filter. The scripts pick games by the list row's
  `project_id`, then check the project on the game's own record before every write, and stop
  if it is another project's. A PUT also carries `project_id`, so a PUT sent to another
  project's game would move it. Server-side scoping has been requested from the API owners.
- **PUT replaces.** `slug`, `status` and `project_id` are required on every PUT. `attributes`
  and `extra_data` are left alone when they are left out and replaced whole when they are sent.
  `payment_methods` and `role` have routes that change that one key; `provider`, `storefront`,
  `platforms` and `faq` don't, so they change through a read, a merge and a PUT.
- **Payment method ids.** `payment_method_id` is the Pay Station method id enabled in the game's
  own Store project, not in the publisher project: with an id from another project Pay Station
  answers error 3010. `id` must match, byte for byte, the provider id the page blocks know.
  An entry without a valid `payment_method_id` is stored and matches no filter.
- **`extra_data.provider` splits the catalog.** A game with the literal `true` is in the
  `provider:true` listing and in no other, the unfiltered one included, so its game page stops
  existing at the next publication. `"true"`, `1` or a name are read as an ordinary game.
- **Genres** are tags of type `genre`, stored exactly as sent: `RPG` and `rpg` are two tags. The
  plan refuses a genre that differs only in case from one in use. Tags of other types are not
  served anywhere.
- **Images** are rows that only the files routes create. `from-url` downloads a public https
  image (PNG, JPEG, WebP or GIF) and stores the CDN copy; a filled slot is a 409.
- **The filters** of `GET /pub/catalog/games?publisher_project_id=…&mode=…`: `buy`, `top_up`,
  `payment:<PID>`, `provider_name:<id>`, `provider:true`, `role:<value>`, `slug:<slug>`. Only
  `slug:` and `role:` see both halves of the catalog. `provider_name:` takes lowercase only and
  compares without case; a dot and a space are legal in it. `payment:<PID>` addresses one
  configuration in one Store project, `provider_name:<id>` the provider as a whole.
- **An empty listing proves nothing by itself.** A broken filter and a filter with no data look
  the same, so every listing check is paired with a filter that can't match and must be empty.
- **Pages are static.** A page's data is frozen when the site is published; nothing republishes
  it when a game changes.

## A payment provider the blocks don't know yet

Recording a provider on games is data and needs no release. A provider that has never had a
page needs more, and most of it is outside this skill:

1. From the Payments team: the provider's method id in every Store project where it must work,
   and its countries. When the provider has one id per region, a table of country to id.
2. A release of the XLA Pages blocks with the provider in their providers table: its id (the
   same string the games will carry), its display name, its method id or per-country ids, and a
   page slug when the id is not fit for a URL (a dot or a space).
3. The new block version on the site, set by a person in the Editor. Switching a block's version
   resets its settings, so the section title and the game link template are best left empty:
   the blocks derive them from the provider.
4. The provider's pages, as pages rows modelled on an existing provider's pages.
5. `payment_methods` on every game the provider must list.
6. Acceptance by a person: the provider page, then a game page under it, then Pay Station, where
   the method must be preselected rather than all methods shown.

Steps 2 and 3 were read from the blocks' code, not from a tested runbook; the order of clicks in
the Editor may differ.

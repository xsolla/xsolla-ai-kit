# Store sections in JSON UI

Since Xsolla CLI 1.11.0, a webshop's store sections are UI as data: JSON UI blocks that
the `xsolla shopbuilder *-json-ui-*` commands create, check and deploy. This file is the
rule for building them. Sources: the CLI 1.11.0 help of these commands and Shop Builder's
own authoring guide for JSON UI (`HOW-TO-WRITE-JSON-UI.md` in the Shop Builder source).
The live `get-json-ui-env` and `list-json-ui-components` answers of the target site win
over any example here.

## What JSON UI builds and what it doesn't

- JSON UI builds the content of a block: a Document, a tree of nodes that the server
  renders. The agent writes JSON, not React or CSS.
- It does not create a site or a page. The site, its pages, the common layout and the
  navigation come from the standard commands, as in [build flow](build-flow.md).
- Deploying a Document saves the layout. It does not publish the site.
- A JSON UI block keeps its text in the block (`t:` local IDs), not in the `L:` store
  that `get-localization` reads. `shopbuilder-translate` does not see that text.

## The rule

1. Build every store section of a new webshop as a JSON UI block.
2. Use the standard `newStore` block only as the fallback, and say so in the plan:
   when a JSON UI read is refused (`403`, `404`), when `get-json-ui-env` lacks a store
   source the plan needs, or when a Document fails validation and the cause can't be
   fixed. Shop Builder's own notes still call the JSON UI routes admin-only, so a refusal
   is possible on a partner's site.
3. Never put both a `newStore` block and a JSON UI store section for the same group on
   one page.

## Check before the plan

Run these reads for the target slug. Each is read-only. A new site has no slug before
run 1, so read another site of the same project from `xsolla shopbuilder list-websites
--json` instead. When the project has no site yet, plan JSON UI and run the reads right
after run 1 makes the site, before any store write.

```sh
xsolla shopbuilder get-json-ui-env --slug <slug> --json
xsolla shopbuilder list-json-ui-components --slug <slug> --json
xsolla shopbuilder list-json-ui-templates --slug <slug> --json
```

- `get-json-ui-env` lists the `sources` a Document can bind. A store section needs the
  source for its item kind: `store.virtualItems`, `store.bundles`,
  `store.virtualCurrencyPacks`, `store.virtualCurrency` or `store.units`. It also lists
  the `services` and their events, such as the cart.
- `list-json-ui-components` lists each control's `meta.props`, `meta.events` and
  `meta.children`. Set only the props a control declares. The built-in `ProductCard`
  and `StoreButton` components render a store card and its button.
- `list-json-ui-templates` lists the built-in templates, such as `system:Store items`,
  `system:Store bundles`, `system:Store virtual currency` and `system:Store free items`.
  Read one with `get-json-ui-template --id '<id>'` to see the sources, settings and
  components a store section uses. Its `document` is the stored flat form (`root` and
  `nodes`); a block takes the nested form (`tree`) that `get-json-ui-block-layout`
  returns, so don't send a template's document to a block as it is.

If any read fails before the plan, plan the fallback in [the rule](#the-rule). If one
fails after run 1, stop before the store step and report it: the fallback is a new plan
and needs a new yes.

## Plan

- Drop `newStore` from the store pages with `content.page_overrides` in the
  [shop brief](shop-brief.md), and list each JSON UI section in the plan you show for
  confirmation: page, position, item kind, catalog group and title.
- On a redesign site a page whose plan has `newStore` is made with `add-page --type
  topup`, which comes with its own store. A page without `newStore` is made with the
  default type and comes without `newStore`, so the JSON UI sections go there.
- Keep the groups in `catalog.groups`: each JSON UI section shows one. Take each
  group's `external_id` from `xsolla catalog list-item-groups`. JSON UI has no catalog
  route. Shop Builder's block check reports a test group as invalid.
- Without `newStore` in the plan, `apply_plan.py` links no store and the plan's
  `catalog_sections` stay unused: the JSON UI step is what puts the groups on the page.

## Author a store section

- Start the tree with the `BlockWrapper` control for the section's padding and width.
- Declare one `storeGroup` setting and put the group's `external_id` in its `default`.
  Bind it to the source's `group` param: `settings.<name>`. The partner can change the
  group in the Editor later. For a `catalog.groups` entry of `__all__`, leave out the
  setting and the `group` param: the source then returns every item of its kind.
- Declare the store source under `sources`, and read its result at `<name>.items`.
  Gate the loading, error and empty states on `<name>.loading`, `<name>.error` and the
  item count. Don't copy catalog rows into the Document.
- Render the items with a `Repeat` over `<name>.items`, keyed by `item.sku`. Bind each
  card to the item: name, image and `Price.price` to `item.priceModel`. A buy or cart
  action takes the same SKU the card shows.
- Write each visible title as a `Text` control with a `localized-value-descriptor` in
  `textId`: `localizedString` holds the primary locale (`en-US` is required) and any
  other locale of the site.
- Values are literals, expressions (`{"__type": "expression", "expression": "..."}`) or
  templates. Every structural object carries `__type`.

## When the JSON UI step runs

Last: after the last `apply_plan.py` run and after `apply_style.py`. The scripts don't
know the `json-ui` module yet. A later render lists a JSON UI block as a removal, and
`apply_plan.py` stops on it as a removal the plan didn't confirm, so make every scripted
change first. To change a page after its JSON UI sections exist, use the JSON UI
commands, or render a new plan and ask for a new yes.

## Check, preview, deploy

1. `xsolla shopbuilder validate-json-ui-document --slug <slug> --document '<json>'`:
   go on only when `ok` is true. Fix every error path and read the warnings.
2. `xsolla shopbuilder preview-json-ui-document --slug <slug> --document '<json>'`:
   the answer is HTML, not JSON. Store data loads in the browser, so the raw HTML shows
   the loading state; open it in a browser to see the items. The command's help warns
   that a CLI which expects JSON here reports a parsing error even on success. Then the
   preview showed nothing: rely on the validation and check the block in the Editor
   after the deploy.
3. Only after the yes on the plan: `xsolla shopbuilder create-json-ui-block --slug <slug>
   --page <page id or path> --after <block id>` (or `--index <n>`), then
   `xsolla shopbuilder replace-json-ui-block-layout --slug <slug> --block-id <id>
   --document '<json>'`. Send the whole Document: there is no partial edit. Before a
   later replace, read the block with `get-json-ui-block-layout` and keep the styles the
   partner set in the Editor.

Validate and preview store nothing. Create and replace are writes.

## Verify

- `xsolla shopbuilder list-json-ui-blocks --slug <slug> --page <path> --json`: each
  planned section is on its page, in order.
- `xsolla shopbuilder get-json-ui-block-layout --slug <slug> --block-id <id> --json`:
  the stored Document has the planned source and group.
- Run `scripts/verify_structure.py` before the JSON UI step: its plan lists the standard
  blocks only, so a JSON UI block added later reads as an order difference.
- Purchases, sign-in and the cart don't run in the Editor. Check a purchase on the
  published or preview storefront.

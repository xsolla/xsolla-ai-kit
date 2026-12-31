---
name: xla-pages
description: >-
  Adds content to XLA Pages on x.la: game, payment provider and coin records in the XLA Pages
  API (texts, media, genres, payment methods, status) and Shop Builder pages modelled on an
  existing page. Use for "create pages for x.la", "generate XLA game pages", "add a Klarna
  payment page on x.la" or an XLA Pages batch file. Never publishes. For any other Shop Builder
  site, use nocode-shop-setup.
metadata:
  owner: a.pyanzin
  domain: store
  status: draft
---

# XLA Pages

What x.la shows comes from two places, and this skill writes to both:

- **Game records in the XLA Pages API.** A game, a coin and a payment provider's entry on a game
  are all rows of that API: attributes, `extra_data`, genres, media, payment methods and a
  status. The scripts call the API directly.
- **Pages in Shop Builder.** Pages are templates over those rows: a dynamic page lists the games
  its filter returns and gets one URL per game. They are written with the Xsolla CLI, and every
  new page is modelled on a **reference page that is already on the site**.

The scripts do the checking; follow their output and never work around a refusal. The general
Shop Builder rules (standard blocks first, Custom Blocks where needed, theme and copy from a
brief) don't apply to these pages.

**CLI referrer.** Prefix every `xsolla` command you run with
`XSOLLA_REFERRER="xsolla-ai-kit/<version> (<agent>)"`: `<version>` is the `version` in the
kit's `.claude-plugin/plugin.json`, and `<agent>` is `claude-code`, `codex`, `cursor`,
`gemini-cli` or `other`. Each command gets its own shell, so prefix each one; don't rely on
an `export`. In PowerShell, set `$env:XSOLLA_REFERRER` in the same command. The kit's
scripts set it themselves.

## Which part a request needs

| The user wants | What to do |
| --- | --- |
| A page for a new game | A game row. No page is added: the dynamic pages whose filter matches the game get a URL for it at the site's next publication. |
| Other texts, images, genres or status for a game | A game row that names only those keys. |
| A game on a payment provider's or a coin's pages | `payment_methods` on that game's row. The filters fail closed: a game with nothing recorded is on no provider page. |
| Many games at once, a migration included | One games batch. Apply it with `--limit 1` first, then again without. |
| A new payment provider or coin section | Pages modelled on an existing provider's pages, then `payment_methods` on the games. A provider the blocks don't know yet needs a block release first; see [the games reference](references/games.md). |
| A game that is itself a provider (a coin) | The pages with the `provider:true` filter first, then `extra_data.provider: true` on the row. In the other order the game has no page anywhere for a while. |
| A static page, or a page with another layout | A pages row modelled on the reference that has that layout. |

When a request needs both, write the game rows first when the new pages' filter would otherwise
return nothing, and the pages first when a row would otherwise lose its page (the provider flag).

## Before anything

- **The site and the project.** One Shop Builder site, written in its draft only, and one
  publisher project in the API. Their merchant, project and slug live in the user's
  `.xsolla/xla-pages.json`, never in this repository (it's public):

  ```json
  {"merchant_id": 0, "project_id": 0, "site_slug": "<slug>", "write_to_published_site": false,
   "blocks_registry_url": "<optional>"}
  ```

  `blocks_registry_url` is the custom-block registry, which is the only thing that knows a block's
  latest release. It is a Xsolla-internal address and is not in this repository; without it (or
  `XLA_BLOCKS_REGISTRY_URL`) a plan has no `behind` list and says so under `unchecked`.

  Add `.xsolla/` to the project's `.gitignore` before the first file goes there. Ask the user
  for these values if the file is missing. Start with `write_to_published_site: false`: the
  site is live, and with `false` every write to it is refused. Set it to `true` only after the
  flow has run on an unpublished copy and the user says to write to the live site. It is the
  one exception to "never write to a published site", and only for that configured site.
- **The CLI and the token.** Xsolla CLI 1.11.0 or later (the backup reads the text with
  `get-localization --page-ids`, which older CLIs don't have), signed in (`xsolla auth login`, in the
  user's own terminal) and pointing at that merchant and project with sandbox mode off
  (`xsolla config list --json`). If it points elsewhere, switch it and say so, with the undo.
  The API scripts take their token from `xsolla auth get-token` themselves. It lasts about a
  day; when a script says it has expired, ask the user to sign in again. Never print the token,
  pass it on a command line or write it to a file.
- **A copy first, for pages.** For a kind of pages row that has not run on this site before,
  point a second config at an unpublished copy of the site (`--config`) and run the whole flow
  there. A person makes the copy; this skill never duplicates or deletes a site.
- **No copy, for game records.** The API has one set of data: an unpublished copy of the site
  reads the same games as the live site. A created game can't be removed, and its slug is taken
  for good. Never create a game to try something out.
- **The batches.** `{"games": [...]}`, one row per game, in [the games reference](references/games.md);
  `{"pages": [...]}`, one row per new page, in [the pages reference](references/batch.md). Ask
  the user which page to model each pages row on, when it isn't obvious from the paths already
  on the site. Write a pages row's `fields` from what `render_plan.py --describe <reference path>
  --backup-dir <run>/backup` prints, not from the examples: blocks of one package made at
  different times have different fields.

All scripts are in `scripts/` and run with `python3 -I`. Keep each run's files in a new
`.xsolla/xla-<UTC time>/` folder.

## Game records: steps

A row names a game by its `slug` and says only what it manages. Whatever it doesn't name stays
as it is. A slug the project doesn't have yet is created, in `draft` unless the row says
otherwise.

1. **Plan.** `games_plan.py --batch <games.json> --output <run>/games-plan.json`. It only reads.
   It refuses a malformed row, a slug that belongs to another project, an attribute that exists
   only in a localized form, a genre that differs only in case from one the catalog already
   uses, and data past the API's limits. Next to the plan it writes `games-before.json`, the
   rows as they were: the API keeps no versions, so that file is the only record of the earlier
   values.
2. **One approval.** Show, in one message:
   - every game: its slug, whether it is created or changed, each line of its `changes`, its
     status before and after, and whether it will be public;
   - the plan's `notes`, word for word: they say which games become public or stop being
     public, and what that does to their pages;
   - that a created game can't be removed, and that pages change only at the site's next
     publication, which the Pages team runs.

   Ask for one explicit yes. A request to "add the games" is not that yes.
3. **Apply.** `games_apply.py --plan <run>/games-plan.json --confirmation-id <its
   confirmation_id>`, with `--limit 1` for the first run of a large batch. Before the first
   write it stops, with zero writes, on: an edited plan, a wrong confirmation id, another
   project, a token the API refuses, or a game that changed since the plan. A game that will be
   public is created as a draft, completed, and opened last. Each game is read back before the
   next starts, and the run stops at the first one that differs from its plan.
4. **Check and hand off.** Report every game's result, `created` and `writes`. The check reads
   the stored row, what the public API serves for the slug, and the public listings the game
   must be in; each listing check comes with a control filter that must return nothing.
   `games_verify.py --plan` runs it again at any time. Say that nothing was published.

## Pages: steps

Every new page is modelled on a reference page: its blocks, their versions and their data
bindings are read from the site, never typed. A row says only what differs: the path, the name,
the canonical URL, the games filter and a few static values.

1. **Backup.** `backup.py --out-dir <run>/backup` saves the structure, the data connections and
   the localization. It is the backup and the plan's source. Shop Builder's version history is
   not a backup: restoring a version drops the data connections.
2. **Plan.** `render_plan.py --batch <batch.json> --backup-dir <run>/backup --output
   <run>/plan.json`. It refuses a reference that isn't on the site, a taken or malformed path, an
   override of a field that is bound to data, a field the reference block doesn't have, a games
   filter the catalog returns nothing for (or a project id it has no games for), and a batch that
   would pass the site's 100 pages. Then `cli_gate.py --plan <run>/plan.json` says whether the CLI
   can apply it, and which of the commands it needs the CLI calls deprecated. Add `--render` to
   the gate when the run will use it, so a CLI without that command stops the run before a write
   instead of looking like a page that does not render.
3. **One approval.** Show, in one message:
   - every page: its path, name, method, the reference it is modelled on, its blocks with
     versions in order, its paths provider and input (the games filter) or that it shares the
     reference's, every connection under its `connections` with the provider and input, every
     override word for word, and its canonical URL;
   - the plan's `notes`, and each entry of its `unchecked` on a line of its own: a paths provider
     the skill can't check returns any path, or the latest block versions it could not read;
   - each entry of the plan's `behind`: a reference block older than the latest published version.
     The new pages take the reference's version, so say that and offer to stop;
   - the gate's result, `deprecated` included;
   - that the Pages team publishes this site themselves, and their next publication ships these
     draft changes to x.la.

   Ask for one explicit yes. A request to "create the pages" is not that yes. When the gate
   reports missing commands, show the plan and the reason and don't ask for the yes.
4. **Apply.** `apply_pages.py --plan <run>/plan.json --confirmation-id <its confirmation_id>
   --backup-dir <run>/backup`. Before the first write it stops, with zero writes, on: an edited
   plan, a wrong confirmation id, another backup, another site, a published site the config
   doesn't allow, the wrong CLI target, a site that changed since the backup, or a missing
   command or flag. It reads every page back as soon as it is created and stops at the first one
   that differs from its plan. A `scratch` row's field that the block created today doesn't have
   also stops it, before that field is written.
5. **Check and hand off.** Report every page's result and `created_pages`, and the report's
   `seo_unverified` and `render_skipped` as the parts a pass does not cover. Report every line of
   `seo_review` too, and say plainly that a copy's SEO is whatever the reference had: nothing
   writes it, so a page copied from another provider's page carries that provider's title and
   description until a person changes it in the Editor. The check compares data; what it shows of
   the rendering is thin (below), so a person opens the new pages in the Editor before anyone
   publishes. `verify_pages.py --plan --backup-dir [--render]` runs the same check again at any
   time. Say that nothing was published.

### Two ways to create a page

- **`duplicate`** (the default). `duplicate-page` copies the reference with its blocks, versions,
  bindings, texts and SEO; the row then changes the name, path, canonical URL and the listed
  fields. Without `mode` a dynamic copy shares the reference's paths connection, which is right
  when the pages list the same games (the coin pages). With `mode`, `provider_input` or
  `provider_id` it gets its own.
- **`scratch`**. `add-page` creates an empty dynamic page with its paths provider, then each block
  is created at the reference's version and its fields are bound to a connection of the page: its
  own data connection, or its own copy of a connection a reference block reads instead, such as
  the games catalog. The plan lists those under the page's `connections`. Use it when there is no
  page to copy on that site, or for another paths provider (`provider_id`, `provider_input`). It
  takes about six times the writes, and a block created today takes the current schema of its
  version, which can differ from an older block's.

The three providers and which of them a row may name are in
[the batch reference](references/batch.md).

## When something changes

- **A game changed after the plan** (other people and tools write to the API too): plan again,
  show the new plan, and ask again.
- **A games run that stopped partway** leaves one game neither as it was nor as planned. Plan
  the same batch again: the new plan holds exactly what is left. The same plan can be applied
  again only when every game is either untouched or finished, which is what `--limit` leaves.
- **The site changed after the backup** (the Pages team edits it too): back up again, render
  again, show the new plan, and ask again.
- **A pages run that stopped partway** lists `created_pages`, read back from the site. Show them.
  A person deletes an unfinished page in the Editor; the skill deletes nothing. Then back up and
  plan the remaining rows. Never retry blindly: the path of a half-made page is taken.
- **The catalog returns no games for a filter:** no game records that payment method or flag
  yet. Record it on the games first; see the table above. When it has no games for the project
  at all, the row's `publisherProjectId` is wrong, not the filter.
- **The plan lists a block under `behind`:** the reference page carries an older release than the
  one published. A copy takes what is on the reference, so offer to stop, let a person update the
  reference in the Editor, then back up and render again. Never pass a newer version in a row.

## Hard stops

- Never publish, enable a preview, run `verify-website`, or apply or restore a site version.
- Never call `patch-block`: with part of a block's values it replaces all of them. Field changes
  go through `update-block` with exact paths, as the scripts do.
- Never type game data (titles, prices, SKUs, images, FAQ) into a block; never override a bound
  field. Game data goes into the game's record.
- Never pass `--force`; never call a CLI command outside `scripts/xla_common.py`'s list or an API
  request outside `scripts/xla_api.py`'s list.
- Never send a DELETE to the API. Deleting a game only sets it to `retired`, which is a public
  status, and the slug stays taken.
- Never write to a game of another project. One token sees every project's games; the scripts
  refuse a slug the configured project doesn't own.
- Never replace a whole game to change one key, and never write `extra_data` by hand: a PUT
  replaces the object whole. The scripts read it, change the row's keys and send it back.
- Never delete or move a page or a block, and never change a page that was on the site before
  the run.
- Never write to the catalog or LiveOps.
- Never write to a site other than the configured one.
- Never commit `.xsolla/`, a plan, a backup or `games-before.json`: they hold real IDs.

## Known limits

Game records: an attribute, a genre or an image can be added but not removed or replaced;
localized and client-owned attributes are left alone; images are copied from a public https URL,
not uploaded from disk. Pages: changing an existing page is not supported; a path takes one
`:param`; a paths provider must already be registered in Site Builder.

**Rendering is barely checked.** `--render` asks `get-rendered-block-html` for each **static**
page, and that command answers with the rendered CSS class names, never the HTML, so a page that
renders nothing is caught and a page that renders the wrong text is not. A dynamic page is skipped
altogether: the preview takes the page's path as it is, so it would be asked for at
`/payment/acme/:slug`, which is not a game. Every XLA Pages row but the static ones is dynamic, so
a person still opens the new pages in the Editor.

[README.md](README.md) lists what a real site and the real API have confirmed and what they
have not.

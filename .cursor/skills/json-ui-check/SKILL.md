---
name: json-ui-check
description: >-
  Checks a Shop Builder json-ui block in a real browser before it is placed: cut or
  overlapping text, long names, a second language, dead buttons, sold-out and free items,
  guest view, difference from the Figma frame; then all blocks together on one page. Use
  after writing or changing a json-ui document, until nothing is BROKEN. Not for standard
  blocks (shop-builder-assembly).
metadata:
  owner: m.li
  domain: store
---

# Check a json-ui block before it is placed

`xsolla shopbuilder validate-json-ui-document` says that a document is well-formed. It can't
say that a price is cut at 390 px, that a button does nothing or that a German title pushes
the timer out of its card. This check renders the document, measures it and names each
defect with a way to fix it.

The check runs on Xsolla's side. Nothing is installed, and no browser starts on the
developer's computer. It writes nothing: the document isn't saved, the site isn't changed,
the store is answered by stand-ins and no payment is made.

**CLI referrer.** Prefix every `xsolla` command you run with
`XSOLLA_REFERRER="xsolla-ai-kit/<version> (<agent>)"`, as
[shop-builder-assembly](../shop-builder-assembly/SKILL.md) describes.

## Before you start

- Run `xsolla machina --help`. If the installed CLI has no `machina` product, or
  `check-jsonui` isn't in its list, say that the block was **not checked** and why, and look
  at it at 390, 768 and 1440 px instead. Never report a check that didn't run.
- An active Publisher login that can open the site in the Shop Builder editor.
- The document passes `xsolla shopbuilder validate-json-ui-document --slug <slug>
  --document "$(cat block.json)" --json`. Fix those errors first: they are faster to find
  there.

## One block

```bash
xsolla machina check-jsonui --landing <slug> \
  --document "$(cat block.json)" \
  --store "$(cat store.json)" \
  --locales '["en-US","de-DE"]' \
  --references "$(cat references.json)" --json
```

- `--store`: what the block will meet: `{ "items": [...], "balances": { "coin": 500 },
  "loyalty": [{ "sku": "points", "amount": 100 }], "cart": { "<sku>": 1 } }`, items as the
  Store API returns them. `balances` is for virtual currencies only; loyalty points go to
  `loyalty`. Take the items from the project's catalog. Without it the
  check makes items up, and real names, prices and pictures stay unchecked.
- `--locales`: every language of the site. A text that lacks one of them is a finding, and
  the first one that isn't English is rendered too.
- `--references`: when the block has a design,
  `[{ "url": "https://…png", "width": 1440, "height": 720 }]`: one picture per drawn width,
  with the size of the frame. The address must be public https, such as the one Figma
  returns for an exported frame. For a frame drawn for one state, add
  `"auth": "guest"` or `"signed-in"`; without it the closer one of the two counts. `width` is the width of the block in the picture, also
  when the page around it is wider.
- `--widths`: leave it out unless the design has unusual ones.

The answer is a `jobId`. Follow it with `xsolla machina get-jobs --id <jobId> --json` every
15 seconds or so; a check takes one to four minutes once it starts. `queuePosition` counts the
jobs before yours: while it is large, ask once every few minutes and build the next block.
Several blocks can be checked at once: start them all, then follow them. Don't send the same
document twice.

`status: succeeded` means that the check **ran**. `result.findings` holds the findings
(`class`, `rule`, `node`, `widths`, `message`, `hint`), `result.verdict` the answer:

| `verdict` | What to do |
|---|---|
| `broken` | Fix each finding with `class: BROKEN` and check again |
| `ok` | Read the `INFO` findings once, then go on |

Read `result.notes` every time, also with `ok`: it lists what was **not** checked. With
`design not compared` there, a reference picture didn't load: fix its address and check
again.

`status: failed` is never a finding about the block. Read `errorCode` and `error`, fix the
cause (sign-in, slug) and leave the document alone.

## The loop

1. Check. Every BROKEN finding names the node, the widths, what was measured and a `hint`.
   Fix them all, not only the first.
2. Check again, until `verdict` is `ok`.
3. If the same finding survives two attempts, look at its screenshot before a third:
   `xsolla machina artifacts-jobs --id <jobId>` lists the files, and
   `--path <file> --output-file <local file>` saves one. The finding may point at a parent or a neighbour of the node that is wrong.
4. After three attempts on one finding, stop. Leave it, and tell the developer what remains.
5. After the first `ok`, open three screenshots: `shots/stress-…-360.jpg` (long names and
   prices), one dialog (named after the button that opens it), and the widest one. `ok` means that no rule fired, not that the
   block looks right.

After any later change to a block, check that block and the page again.

Never make a finding disappear without fixing it. Don't delete a text, a control or a
setting, don't shorten the developer's words, and don't leave a language or a picture out of
the next run.

## What INFO means

INFO is a place to look, not a task. Three are worth the time:

- `design`: the render differs from the frame. Look at the picture; a large difference is
  usually a real one. The page's own picture isn't drawn behind the block, so a transparent
  header can differ by half and more: there compare the controls by eye.
- `word-broken` on a made-up long word: check that the names in the real catalog fit.
- `label-one-language`: the store keeps one text for all languages in an item's custom
  attributes. Tell the developer if the site has several languages.

## The whole page, once

When every block is `ok`, check them together:

```bash
xsolla machina check-page-jsonui --landing <slug> \
  --blocks "$(cat blocks.json)" --store "$(cat store.json)" --json
```

`blocks.json` lists the blocks from top to bottom:

```json
[
  { "externalId": "header", "document": {} },
  {
    "externalId": "offers",
    "document": {},
    "drawn": { "390": { "gap": 24, "height": 610 }, "1440": { "gap": 40, "height": 486 } }
  }
]
```

`--store` holds the items of all blocks. `drawn` comes from the page frame of the design,
keyed by the width of the page: the distance from the section to whatever is above it, and the
height of the section. Leave out the widths that aren't drawn, and `--widths`: the drawn ones
are checked too. With several languages, run it once more with `--locale` of the longest one. Without it a lost distance can't be told from an
intended one.

Three things go wrong only here, so prepare them while you build:

- **Distances between sections** belong to the page frame, not to a section. Give each one
  to the block below it, as top padding. The comparison with the frame leaves it out.
- **Menu anchors** can be set only when the ids of all blocks are known. Set them last:
  `json-ui/<externalId>`, with the `externalId` from `blocks.json`.
- **A cart** that something adds to must be possible to open, for a guest too. Draw every
  cart control, the one in the header included, only if `cart.enabled`.

And one that goes wrong in single blocks: a dialog opened as a `modal` already has a close
button at the top right. Don't draw a second one there. A drawer has none: draw it.

If the job fails with `page-render-unavailable`, this Shop Builder can't render several
blocks at once yet. Place the blocks as a draft, look at the preview at 390 and 1440 px, go
through the three points above by hand, and say that the page check didn't run.

## What it can't see

Say so in the handoff instead of calling the shop fully tested:

- words painted into a picture;
- the real catalog, beyond the items you passed in `--store`;
- a real payment and a real sign-in;
- anything listed in the report as not checked.

## Handoff

Report the blocks checked, the findings left with the reason for each, what was not checked,
and that nothing was published.

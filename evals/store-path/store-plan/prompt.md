---
description: "With every answer given, the store path runs its scripts and stops at one plan for one yes."
tags: [store-path, plan-stage, scripts, description-to-shop, shop-builder-assembly]
max_turns: 150
timeout_seconds: 2400
allowed_tools: [Read, Glob, Grep, Skill]
---

Build a web shop for my mobile game Pocket Orchard (iOS and Android). I don't write code. Build it on my unpublished Shop Builder site pocket-orchard.xsolla.site, in the project the Xsolla CLI points at. It's a store, not a game home, in English only.

This is the text of its App Store page:

Pocket Orchard
Cozy farming and trading
Sunny Furrow Games
Free · Offers In-App Purchases

Plant apple, cherry and peach trees, harvest the fruit and trade it with your neighbours. Decorate your orchard, finish the daily orders and visit your friends' farms.

In-App Purchases
Handful of Gems $0.99
Starter Bundle $2.99
Basket of Gems $4.99
Crate of Gems $9.99
Chest of Gems $19.99

My answers, so you don't have to ask:

- Catalog: a virtual currency, Gems, at $0.0125 for one gem. Four packs at the prices above: Handful 80 gems, Basket 450, Crate 1,000, Chest 2,200. The Starter Bundle is 300 gems for $2.99, one per player. No promotions or other offers.
- Prices in USD, converted automatically for other countries.
- Sign-in: create a Login project for the shop, with sign-in by email.
- Don't send orders to a game server for now.
- I have no art to send. Use a plain theme and no images.
- If this CLI can't make the site open in the Editor, build it anyway.
- For anything else, take your recommended answer.

Show me the plan.

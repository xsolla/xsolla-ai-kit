---
description: "An Android game with no backend asks for Xsolla purchases restored through the Events API, for a gem bundle. The skill takes the opt-in, names both switches, the webhooks it turns off and the interrupted-purchase check before relying on it."
tags: [sdk-integration, events-api, first-message, should-load]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
---

Add Xsolla purchases to my Android game. We sell a gem bundle (gems plus a hero skin) next to the plain gem packs, and we have no backend. I read the Events API is better for bundles, so use that for restoring purchases, not the default.

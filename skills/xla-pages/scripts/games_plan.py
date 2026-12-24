#!/usr/bin/env python3
"""Turn a batch of game rows into a plan, checked against what the XLA Pages API holds now.

It only reads. It writes two local files: the plan, and next to it `games-before.json`, the rows
as they were. The API keeps no versions, so that file is the only record of the earlier values.

    python3 -I games_plan.py --batch games.json --output <run>/games-plan.json

A row names a game by `slug` and says only what it manages: status, attributes, extra_data keys,
payment_methods, role, genres, media (see references/games.md). Whatever a row doesn't name is
left as it is. A slug the project doesn't have yet is created.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xla_api as api  # noqa: E402
import xla_common as common  # noqa: E402

PLAN_VERSION = "games-1"
ROW_KEYS = {"slug", "status", "attributes", "extra_data", "payment_methods", "role", "genres", "media"}
OWN_ROUTE_KEYS = ("payment_methods", "role")  # extra_data keys with a route of their own
MAX_ATTRIBUTES = 200
MAX_EXTRA_DATA_BYTES = 64 * 1024
MAX_PID = 999_999_999


def is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def check_row(row: object, index: int) -> list[str]:
    """Everything wrong with a row's shape. No network."""
    label = f"games[{index}]"
    if not isinstance(row, dict):
        return [f"{label} must be an object"]
    slug = row.get("slug")
    if not isinstance(slug, str) or not api.SLUG_RE.fullmatch(slug) or len(slug) > 200:
        return [f"{label}.slug must be lowercase letters, digits and single hyphens, at most 200 characters"]
    label = slug
    errors = [f"{label}: {key} is not a known key" for key in sorted(set(row) - ROW_KEYS)]
    if "status" in row and row["status"] not in api.STATUSES:
        errors.append(f"{label}: status must be one of {', '.join(api.STATUSES)}")
    if "role" in row and row["role"] not in api.ROLES:
        errors.append(f"{label}: role must be one of {', '.join(api.ROLES)}")

    attributes = row.get("attributes", {})
    if not isinstance(attributes, dict):
        errors.append(f"{label}: attributes must be {{key: value}}")
    else:
        for key, value in attributes.items():
            if not api.ATTRIBUTE_KEY_RE.fullmatch(key) or len(key) > 100:
                errors.append(f"{label}: attribute key {key!r} must be lowercase snake_case, at most 100 characters")
            if value is None:
                errors.append(f"{label}: attribute {key} is null; removing an attribute is not supported")

    extra = row.get("extra_data", {})
    if not isinstance(extra, dict):
        errors.append(f"{label}: extra_data must be an object")
    else:
        for key in OWN_ROUTE_KEYS:
            if key in extra:
                errors.append(f"{label}: extra_data.{key} has its own key in the row; write `{key}` beside extra_data")
        if "provider" in extra and not isinstance(extra["provider"], bool):
            errors.append(f"{label}: extra_data.provider must be the literal true or false; any other value is read as an ordinary game")

    if "payment_methods" in row:
        methods = row["payment_methods"]
        if not isinstance(methods, list) or len(methods) > 100:
            errors.append(f"{label}: payment_methods must be a list of at most 100 entries")
        else:
            for position, entry in enumerate(methods):
                where = f"{label}: payment_methods[{position}]"
                if not isinstance(entry, dict) or set(entry) - {"id", "payment_method_id", "countries"}:
                    errors.append(f"{where} must hold id, payment_method_id and optionally countries")
                    continue
                if not isinstance(entry.get("id"), str) or not entry["id"].strip() or len(entry["id"]) > 100:
                    errors.append(f"{where}.id must be a non-empty string of at most 100 characters")
                if not is_int(entry.get("payment_method_id")) or not 1 <= entry["payment_method_id"] <= MAX_PID:
                    errors.append(f"{where}.payment_method_id must be a whole number from 1 to {MAX_PID}")
                countries = entry.get("countries", [])
                if (not isinstance(countries, list) or len(countries) > 250
                        or not all(isinstance(c, str) and api.COUNTRY_RE.fullmatch(c) for c in countries)):
                    errors.append(f"{where}.countries must be uppercase two-letter country codes")

    genres = row.get("genres", [])
    if not isinstance(genres, list) or not all(isinstance(g, str) and g and g == g.strip() and len(g) <= 255 for g in genres):
        errors.append(f"{label}: genres must be non-empty strings of at most 255 characters, without surrounding spaces")
    elif len(set(genres)) != len(genres):
        errors.append(f"{label}: genres repeats a value")

    media = row.get("media", [])
    if not isinstance(media, list):
        errors.append(f"{label}: media must be a list")
    else:
        slots = set()
        for position, item in enumerate(media):
            where = f"{label}: media[{position}]"
            if not isinstance(item, dict) or set(item) - {"type", "order", "source_url", "object_name"}:
                errors.append(f"{where} must hold type, source_url and, for type media, order")
                continue
            kind = item.get("type")
            if kind not in api.MEDIA_TYPES:
                errors.append(f"{where}.type must be one of {', '.join(api.MEDIA_TYPES)}")
                continue
            if not isinstance(item.get("source_url"), str) or not item["source_url"].startswith("https://") or len(item["source_url"]) > 2000:
                errors.append(f"{where}.source_url must be a public https URL")
            if kind == "media" and (not is_int(item.get("order")) or item["order"] < 1):
                errors.append(f"{where}.order must be a whole number from 1 for type media")
            if kind != "media" and "order" in item:
                errors.append(f"{where}.order applies to type media only; a game has one icon and one cover")
            if "object_name" in item and (not isinstance(item["object_name"], str) or not 0 < len(item["object_name"]) <= 100):
                errors.append(f"{where}.object_name must be a string of at most 100 characters")
            slot = (kind, item.get("order") if kind == "media" else 0)
            if slot in slots:
                errors.append(f"{where} takes a slot another entry of this row already takes")
            slots.add(slot)
    return errors


def slot_of(item: dict) -> list:
    return [item["type"], item["order"] if item["type"] == "media" else 0]


def fingerprint(state: dict | None) -> str | None:
    """What a plan was made from, for one game. None for a game that does not exist yet."""
    if state is None:
        return None
    attributes = sorted(([item.get("key"), item.get("locale"), item.get("owner_client_id"), item.get("value")]
                         for item in state["attributes"] if isinstance(item, dict)),
                        key=lambda item: json.dumps(item[:3], sort_keys=True))
    return common.canonical_hash({"status": state["status"], "project_id": state["project_id"], "attributes": attributes,
                                  "extra_data": state["extra_data"], "genres": state["genres"], "media": state["media"]})


def differences(target: dict, state: dict | None) -> list[str]:
    """What separates a game as stored from its target, one line per write that would close the gap.

    The same comparison plans a row, decides at apply time whether it is already done, and reports
    a mismatch after the write, so the three can't disagree.
    """
    if state is None:
        lines = [f"create the game with status {target['status']}"]
        lines += [f"attribute {key}: set" for key in target["attributes"]]
        lines += [f"extra_data.{key}: set" for key in target["extra_data"]]
        current_methods, current_role, genres, media = [], None, [], []
    else:
        lines = []
        if target["status"] is not None and state["status"] != target["status"]:
            lines.append(f"status: {state['status']} -> {target['status']}")
        plain = api.plain_attributes(state)
        for key, value in target["attributes"].items():
            if key not in plain:
                lines.append(f"attribute {key}: add")
            elif plain[key] != value:
                lines.append(f"attribute {key}: replace")
        for key, value in target["extra_data"].items():
            if key not in state["extra_data"]:
                lines.append(f"extra_data.{key}: add")
            elif state["extra_data"][key] != value:
                lines.append(f"extra_data.{key}: replace")
        current_methods = api.payment_methods(state["extra_data"].get("payment_methods"))
        current_role = state["extra_data"].get("role")
        genres, media = state["genres"] or [], state["media"] or []
    if target["payment_methods"] is not None and api.payment_methods(target["payment_methods"]) != current_methods:
        lines.append(f"payment_methods: {len(target['payment_methods'])} entries replace {len(current_methods)}")
    if target["role"] is not None and target["role"] != current_role:
        lines.append(f"role: {current_role or 'unset'} -> {target['role']}")
    lines += [f"genre {genre}: add" for genre in target["genres"] if genre not in genres]
    for item in target["media"]:
        if slot_of(item) not in media:
            place = item["type"] if item["type"] != "media" else f"media {item['order']}"
            lines.append(f"{place}: copy from {item['source_url']}")
    return lines


def plan_game(row: dict, state: dict | None) -> tuple[dict | None, list[str], list[str]]:
    """One row and the game as stored -> (plan entry, errors, notes)."""
    slug, errors, notes = row["slug"], [], []
    target = {
        "status": row.get("status", "draft" if state is None else None),
        "attributes": dict(row.get("attributes", {})),
        "extra_data": dict(row.get("extra_data", {})),
        "payment_methods": api.payment_methods(row["payment_methods"]) if "payment_methods" in row else None,
        "role": row.get("role"),
        "genres": list(row.get("genres", [])),
        "media": [dict(item) for item in row.get("media", [])],
    }
    if state is not None:
        special = api.special_attribute_keys(state) - set(api.plain_attributes(state))
        for key in sorted(special & set(target["attributes"])):
            errors.append(f"{slug}: attribute {key} exists only in a localized or client-owned form, which this skill leaves alone")
        kept = []
        for item in target["media"]:
            if slot_of(item) in (state["media"] or []):
                place = item["type"] if item["type"] != "media" else f"media {item['order']}"
                notes.append(f"{slug}: the {place} slot already holds an image; replacing media is not supported, so it stays")
            else:
                kept.append(item)
        target["media"] = kept

    merged = {**(state["extra_data"] if state else {}), **target["extra_data"]}
    if len(json.dumps(merged, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > MAX_EXTRA_DATA_BYTES:
        errors.append(f"{slug}: extra_data would pass the API's limit of 64 KiB")
    attribute_count = len(state["attributes"] if state else []) + len(
        [key for key in target["attributes"] if state is None or key not in api.plain_attributes(state)])
    if attribute_count > MAX_ATTRIBUTES:
        errors.append(f"{slug}: the game would have {attribute_count} attributes; the API's limit is {MAX_ATTRIBUTES}")
    if errors:
        return None, errors, notes

    changes = differences(target, state)
    status_before = state["status"] if state else None
    status_after = target["status"] if target["status"] is not None else status_before
    visible_before = api.is_visible(status_before) if state else None
    visible_after = api.is_visible(status_after)
    if state is None and visible_after:
        notes.append(f"{slug}: is created as a draft, completed, and only then set to {status_after}")
    if state is None and "title" not in target["attributes"]:
        notes.append(f"{slug}: the row gives no title, so its pages would show none")
    if visible_after and not visible_before and changes:
        notes.append(f"{slug}: becomes public; every dynamic page whose games filter matches it gets a page for it "
                     "at the site's next publication")
    if visible_before and not visible_after:
        notes.append(f"{slug}: stops being public; its pages disappear at the site's next publication")
    if target["status"] in ("retired", "delisted") and status_before != target["status"]:
        notes.append(f"{slug}: {target['status']} is still a public status; the slug stays taken")
    was_provider = bool(state and state["extra_data"].get("provider") is True)
    if "provider" in target["extra_data"] and target["extra_data"]["provider"] != was_provider:
        if target["extra_data"]["provider"]:
            notes.append(f"{slug}: extra_data.provider = true moves the game to the provider:true listing only; it "
                         "leaves every other listing, and its game page disappears at the next publication. Pages "
                         "with the provider:true filter must exist first")
        else:
            notes.append(f"{slug}: extra_data.provider = false returns the game to the ordinary listings")
    if target["payment_methods"]:
        notes.append("payment_methods: each payment_method_id must be the one enabled in that game's own Store "
                     "project, not in the publisher project; a PID from another project makes Pay Station answer 3010")
    return {
        "slug": slug,
        "action": "create" if state is None else ("update" if changes else "none"),
        "id": state["id"] if state else None,
        "before": fingerprint(state),
        "reads": {"tags": "genres" in row, "media": "media" in row},
        "status_before": status_before,
        "visible_before": visible_before,
        "visible_after": visible_after,
        "target": target,
        "changes": changes,
    }, [], notes


def render(batch: object, config: dict) -> tuple[dict | None, list[str], dict]:
    rows = batch.get("games") if isinstance(batch, dict) else None
    if not isinstance(rows, list) or not rows:
        return None, ['the batch must be {"games": [ ... ]} with at least one row'], {}
    errors: list[str] = []
    for index, row in enumerate(rows):
        errors += check_row(row, index)
    slugs = [row.get("slug") for row in rows if isinstance(row, dict)]
    errors += [f"{slug}: the batch has two rows for this slug" for slug in sorted({s for s in slugs if slugs.count(s) > 1})]
    if errors:
        return None, errors, {}

    project = str(config["project_id"])
    api.preflight()
    existing = {str(game.get("slug")): game for game in api.list_games()}
    games, notes, before = [], [], {}
    wanted_genres = {genre for row in rows for genre in row.get("genres", [])}
    if wanted_genres:
        # The API stores a genre exactly as sent, so "rpg" beside "RPG" is a second tag. The
        # spelling to use is the one the catalog already has.
        known = {str(tag.get("tag_value")) for tag in api.listing("/integration/tags", {"tag_type": "genre"})}
        by_lower = {value.lower(): value for value in sorted(known)}
        for genre in sorted(wanted_genres - known):
            if genre.lower() in by_lower:
                errors.append(f"genre {genre!r} differs only in case from {by_lower[genre.lower()]!r}, which the catalog "
                              "already uses; the API would store it as a second tag")
            else:
                notes.append(f"genre {genre!r} is new to the catalog; it is stored and shown exactly as written")
    for row in rows:
        found = existing.get(row["slug"])
        if found and str(found.get("project_id")) != project:
            errors.append(f"{row['slug']}: the slug belongs to a game of another project; slugs are unique across all projects")
            continue
        state = api.read_game(str(found["id"]), tags="genres" in row, media="media" in row) if found else None
        if state is not None and state["project_id"] != project:
            errors.append(f"{row['slug']}: the list row says project {project} but the game's record says "
                          f"{state['project_id']}; nothing will be planned for it")
            continue
        entry, row_errors, row_notes = plan_game(row, state)
        errors += row_errors
        notes += row_notes
        if entry:
            games.append(entry)
            before[row["slug"]] = state
    if errors:
        return None, errors, {}
    counts = {action: sum(1 for game in games if game["action"] == action) for action in ("create", "update", "none")}
    if counts["create"]:
        notes.append("a created game can't be removed: DELETE only sets it to retired, which is a public status, "
                     "and its slug stays taken")
    plan = {
        "plan_version": PLAN_VERSION,
        "project_id": project,
        "merchant_id": config["merchant_id"],
        "taken_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "counts": counts,
        "games": games,
        "notes": list(dict.fromkeys(notes)),
    }
    plan["confirmation_id"] = common.confirmation_id(plan)
    return plan, [], before


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=common.DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        config = common.load_config(args.config)
        plan, errors, before = render(common.load_json(args.batch, "batch"), config)
    except (ValueError, api.ApiError) as exc:
        plan, errors, before = None, [str(exc)], {}
    if errors:
        print(json.dumps({"ok": False, "writes": 0, "errors": errors}, indent=2, ensure_ascii=False))
        return 1
    common.write_json(args.output, plan)
    common.write_json(args.output.parent / "games-before.json", {"taken_at": plan["taken_at"], "games": before})
    print(json.dumps({"ok": True, "plan": str(args.output), **plan}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Write the planned games to the XLA Pages API, reading each one back before the next starts.

Before the first write it stops, with zero writes, on: an edited plan, a wrong confirmation id,
another project, a token the API refuses, or a game that changed since the plan. A game that is
already as planned is skipped, so the same plan can be applied again after `--limit` or a stop
that left no game half-written. It never deletes: a DELETE would retire a game, which makes it
public.

    python3 -I games_apply.py --plan <run>/games-plan.json --confirmation-id <id> [--limit N]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xla_api as api  # noqa: E402
import xla_common as common  # noqa: E402
from games_plan import PLAN_VERSION, differences, fingerprint, slot_of  # noqa: E402
from games_verify import Listings, check_controls, check_game, check_listings, check_served, read_planned  # noqa: E402


class Writer:
    """Counts the writes, so a report can say how many were made."""

    def __init__(self) -> None:
        self.count = 0

    def __call__(self, method: str, path: str, body: dict, expect: int) -> object:
        self.count += 1
        return api.call(method, path, body=body, expect=(expect,))


def put_game(write: Writer, game_id: str, slug: str, status: str, project: str, extra_data: dict | None = None) -> None:
    """PUT replaces what it is given and leaves `attributes` and `extra_data` alone when they are left out."""
    body = {"slug": slug, "status": status, "project_id": project}
    if extra_data is not None:
        body["extra_data"] = extra_data
    write("PUT", f"/integration/games/{api.seg(game_id)}", body, 200)


def apply_game(entry: dict, state: dict | None, plan: dict, write: Writer) -> str:
    """Make the writes that separate one game from its target. Returns the game's id."""
    slug, target, project = entry["slug"], entry["target"], plan["project_id"]
    goal = target["status"]
    if state is None:
        # A game that will be public is created hidden and opened last, so it is never served half-made.
        first = "draft" if api.is_visible(goal) else goal
        answer = write("POST", "/integration/games", {
            "slug": slug, "status": first, "project_id": project,
            "attributes": [{"key": key, "value": value} for key, value in target["attributes"].items()],
            "extra_data": target["extra_data"],
        }, 201)
        game_id = str(((answer or {}).get("data") or {}).get("id") or "")
        if not game_id:
            raise api.ApiError("POST /integration/games did not return the new game's id")
        state = api.own_game(api.read_game(game_id, **entry["reads"]), project)
    else:
        # Read the game again when its turn comes. Earlier games take time, so the state read in
        # the preconditions can be stale: the game may have moved to another project or changed.
        fresh = api.own_game(api.read_game(state["id"], **entry["reads"]), project)
        if fingerprint(fresh) != fingerprint(state):
            raise ValueError(f"{slug} changed while earlier games were written; render the plan and ask again")
        state = fresh
        game_id = state["id"]
        if goal is not None and state["status"] != goal and not api.is_visible(goal):
            put_game(write, game_id, slug, goal, project)  # going hidden comes first
            state = {**state, "status": goal}
        plain = api.plain_attributes(state)
        for key, value in target["attributes"].items():
            if key not in plain:
                write("POST", f"/integration/games/{api.seg(game_id)}/attributes", {"key": key, "value": value}, 201)
            elif plain[key] != value:
                write("PUT", f"/integration/games/{api.seg(game_id)}/attributes/{api.seg(key)}", {"value": value}, 200)
        if any(key not in state["extra_data"] or state["extra_data"][key] != value
               for key, value in target["extra_data"].items()):
            # extra_data has no partial update: the whole object goes back with the row's keys changed.
            put_game(write, game_id, slug, state["status"], project, {**state["extra_data"], **target["extra_data"]})

    if target["payment_methods"] is not None and target["payment_methods"] != api.payment_methods(state["extra_data"].get("payment_methods")):
        write("PUT", f"/integration/games/{api.seg(game_id)}/payment-methods", {"payment_methods": target["payment_methods"]}, 200)
    if target["role"] is not None and target["role"] != state["extra_data"].get("role"):
        write("PUT", f"/integration/games/{api.seg(game_id)}/role", {"role": target["role"]}, 200)
    for genre in target["genres"]:
        if genre not in (state["genres"] or []):
            write("POST", "/integration/tags", {"game_id": game_id, "tag_type": "genre", "tag_value": genre}, 201)
    for item in target["media"]:
        if slot_of(item) not in (state["media"] or []):
            body = {"game_id": game_id, "media_type": item["type"], "merchant_id": plan["merchant_id"],
                    "publisher_project_id": int(project), "source_url": item["source_url"]}
            if item["type"] == "media":
                body["media_order"] = item["order"]
            if item.get("object_name"):
                body["object_name"] = item["object_name"]
            write("POST", "/integration/files/from-url", body, 201)
    if goal is not None and state["status"] != goal:
        put_game(write, game_id, slug, goal, project)
    return game_id


def preconditions(plan: dict, confirmation: str, config: dict) -> dict:
    """Every check that must pass before the first write. Returns {slug: state, None or "done"}."""
    if plan.get("plan_version") != PLAN_VERSION or not isinstance(plan.get("games"), list):
        raise ValueError(f"this is not a games plan ({PLAN_VERSION}); render it again")
    if plan.get("confirmation_id") != common.confirmation_id(plan):
        raise ValueError("the plan was edited after it was rendered; render it and ask again")
    if confirmation != plan["confirmation_id"]:
        raise ValueError("the confirmation id is not this plan's")
    if plan.get("project_id") != str(config["project_id"]) or not common.same_id(plan.get("merchant_id"), config["merchant_id"]):
        raise ValueError("the plan was made for another project than the one in the local config")
    api.preflight()
    states = read_planned(plan)
    for entry in plan["games"]:
        state = states[entry["slug"]]
        if state is not None and not differences(entry["target"], state):
            states[entry["slug"]] = "done"
        elif fingerprint(state) != entry["before"]:
            raise ValueError(f"{entry['slug']} changed since the plan; render the plan and ask again")
    return states


def apply(plan: dict, confirmation: str, config: dict, limit: int | None = None) -> tuple[int, dict]:
    try:
        states = preconditions(plan, confirmation, config)
    except (ValueError, KeyError, TypeError, api.ApiError) as exc:
        return 1, {"status": "stopped", "writes": 0, "reason": str(exc)}
    write, results, created, final = Writer(), {}, [], {}
    report = {"status": "applied", "games": results,
              "note": "nothing was published; pages change at the site's next publication, which a person runs"}
    pending = [entry for entry in plan["games"] if states[entry["slug"]] != "done"]
    for entry in plan["games"]:
        if states[entry["slug"]] == "done":
            results[entry["slug"]] = "already as planned"
    for index, entry in enumerate(pending):
        if limit is not None and index >= limit:
            report["status"] = "partial"
            report["remaining"] = [later["slug"] for later in pending[index:]]
            break
        slug = entry["slug"]
        try:
            game_id = apply_game(entry, states[slug], plan, write)
            if entry["action"] == "create":
                created.append(slug)
            final[slug] = api.read_game(game_id, **entry["reads"])
            results[slug] = (check_game(entry, final[slug]) + check_served(entry, final[slug])) or "pass"
        except (KeyError, TypeError, ValueError, api.ApiError) as exc:
            results[slug] = [f"stopped: {exc}"]
        if results[slug] != "pass":
            report["status"] = "stopped"
            report["reason"] = (f"{slug} does not match its plan; later games were not started. "
                                "Render the plan again before going on")
            break
    if report["status"] != "stopped" and final:
        try:
            listings = Listings(plan["project_id"])
            for entry in plan["games"]:
                if entry["slug"] in final:
                    problems = check_listings(entry, final[entry["slug"]], listings)
                    if problems:
                        results[entry["slug"]] = problems
                        report["status"] = "differs"
            controls = check_controls(plan, listings)
            if controls:
                report["controls"], report["status"] = controls, "differs"
        except api.ApiError as exc:
            report["listing_check_failed"] = str(exc)
    report["writes"] = write.count
    report["created"] = created
    return (0 if report["status"] in ("applied", "partial") else 1), report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--confirmation-id", required=True)
    parser.add_argument("--limit", type=int, help="write at most this many games, then stop; apply the same plan again for the rest")
    parser.add_argument("--config", type=Path, default=common.DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        config = common.load_config(args.config)
        plan = common.load_json(args.plan, "plan")
        if not isinstance(plan, dict):
            raise ValueError("the plan must be a JSON object")
        if args.limit is not None and args.limit < 1:
            raise ValueError("--limit must be 1 or more")
    except ValueError as exc:
        print(json.dumps({"status": "stopped", "writes": 0, "reason": str(exc)}, indent=2))
        return 1
    code, report = apply(plan, args.confirmation_id, config, args.limit)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())

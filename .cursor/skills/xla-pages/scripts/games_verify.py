#!/usr/bin/env python3
"""Compare the planned games with what the XLA Pages API holds and serves. It only reads.

For every game of the plan: the stored row against its target, what the public surface answers
for its slug, and the public listings its payment methods, role and provider flag put it in.
Each listing check comes with a control that must return nothing: an empty answer from a filter
proves nothing until a filter that can't match is seen to be empty too.

    python3 -I games_verify.py --plan <run>/games-plan.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xla_api as api  # noqa: E402
import xla_common as common  # noqa: E402
from games_plan import PLAN_VERSION, differences  # noqa: E402

CONTROL_PID = 999_999_999
CONTROL_PROVIDER = "zz-no-such-provider"


class Listings:
    """Public listings of one project, each read once."""

    def __init__(self, project_id: str):
        self.project_id = project_id
        self.cache: dict = {}

    def slugs(self, mode: str | None) -> set:
        if mode not in self.cache:
            self.cache[mode] = api.pub_slugs(self.project_id, mode)
        return self.cache[mode]


def check_game(entry: dict, state: dict | None) -> list[str]:
    """The stored row against the plan's target."""
    if state is None:
        return ["the game is not in the API"]
    return [f"still to do: {line}" for line in differences(entry["target"], state)]


def check_served(entry: dict, state: dict) -> list[str]:
    """What the public surface answers for the slug: nothing for a hidden status, the game otherwise."""
    served = api.pub_game(entry["slug"])
    if not api.is_visible(state["status"]):
        return [] if served is None else [f"status {state['status']} is hidden, but the public surface serves the game"]
    if served is None:
        return [f"status {state['status']} is public, but the public surface answers 404"]
    title = entry["target"]["attributes"].get("title")
    if isinstance(title, str) and served.get("title") != title:
        return [f"the public title is {served.get('title')!r}, not {title!r}"]
    return []


def check_listings(entry: dict, state: dict, listings: Listings) -> list[str]:
    """The listings a public game must be in, and must not be in."""
    if not api.is_visible(state["status"]):
        return []
    slug, target, problems = entry["slug"], entry["target"], []
    flagged = state["extra_data"].get("provider") is True
    if "provider" in target["extra_data"]:
        if flagged != (slug in listings.slugs("provider:true")):
            problems.append("the provider:true listing " + ("lacks" if flagged else "still has") + " the game")
        if flagged == (slug in listings.slugs(None)):
            problems.append("the ordinary listing " + ("still has" if flagged else "lacks") + " the game")
    if target["role"] and slug not in listings.slugs(f"role:{target['role']}"):
        problems.append(f"the role:{target['role']} listing lacks the game")
    if target["payment_methods"] and not flagged:  # a provider game is in no listing but provider:true
        for method in target["payment_methods"]:
            if slug not in listings.slugs(f"payment:{method['payment_method_id']}"):
                problems.append(f"the payment:{method['payment_method_id']} listing lacks the game")
            name = str(method["id"]).strip().lower()
            if api.PROVIDER_MODE_RE.fullmatch(name) and slug not in listings.slugs(f"provider_name:{name}"):
                problems.append(f"the provider_name:{name} listing lacks the game")
    return problems


def check_controls(plan: dict, listings: Listings) -> list[str]:
    """Filters that can't match anything must return nothing, or the checks above prove nothing."""
    if not any(entry["target"]["payment_methods"] for entry in plan["games"]):
        return []
    problems = []
    for mode in (f"payment:{CONTROL_PID}", f"provider_name:{CONTROL_PROVIDER}"):
        if listings.slugs(mode):
            problems.append(f"the control listing {mode} returned games, so the payment filters prove nothing")
    return problems


def read_planned(plan: dict) -> dict:
    """{slug: state or None} for the plan's games, read now."""
    rows = {str(game.get("slug")): game for game in api.list_games()}
    states = {}
    for entry in plan["games"]:
        found = rows.get(entry["slug"])
        mine = found and str(found.get("project_id")) == plan["project_id"]
        states[entry["slug"]] = api.own_game(api.read_game(str(found["id"]), **entry["reads"]), plan["project_id"]) if mine else None
    return states


def verify(plan: dict, config: dict) -> tuple[int, dict]:
    if plan.get("plan_version") != PLAN_VERSION or not isinstance(plan.get("games"), list):
        return 1, {"status": "stopped", "reason": f"this is not a games plan ({PLAN_VERSION}); render it again"}
    if plan.get("project_id") != str(config["project_id"]):
        return 1, {"status": "stopped", "reason": "the plan was made for another project than the one in the local config"}
    try:
        api.preflight()
        states = read_planned(plan)
        listings = Listings(plan["project_id"])
        results = {}
        for entry in plan["games"]:
            state = states[entry["slug"]]
            problems = check_game(entry, state)
            if state is not None:
                problems += check_served(entry, state) + check_listings(entry, state, listings)
            results[entry["slug"]] = problems or "pass"
        controls = check_controls(plan, listings)
    except api.ApiError as exc:
        return 1, {"status": "stopped", "reason": str(exc)}
    passed = not controls and all(value == "pass" for value in results.values())
    report = {"status": "pass" if passed else "differs", "games": results}
    if controls:
        report["controls"] = controls
    return (0 if passed else 1), report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=common.DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        config = common.load_config(args.config)
        plan = common.load_json(args.plan, "plan")
        if not isinstance(plan, dict):
            raise ValueError("the plan must be a JSON object")
    except ValueError as exc:
        print(json.dumps({"status": "stopped", "reason": str(exc)}, indent=2))
        return 1
    code, report = verify(plan, config)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())

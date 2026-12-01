#!/usr/bin/env python3
"""Say whether the installed CLI can apply a plan: every command and flag it needs is in --help.

The CLI version number is not checked. Reads `--help` only.

    python3 -I cli_gate.py --plan <run>/plan.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xla_common as common  # noqa: E402


def needed_commands(plan: dict) -> list[str]:
    needed = {"update-page-seo"}
    for page in plan.get("pages", []):
        if page["method"] == "scratch":
            needed |= {"add-page", "create-block", "bind-block-field", "update-block"}
            if page.get("seo"):
                needed.add("bind-page-seo")
        else:
            needed |= {"duplicate-page", "update-page"}
            if page.get("provider"):
                needed |= {"add-data-connection", "update-block"}
            if page.get("fields"):
                needed.add("update-block")
    return sorted(needed)


def missing(plan: dict) -> list[str]:
    """What the CLI lacks for this plan, e.g. "duplicate-page" or "create-block --block-version"."""
    lacking = []
    for command in needed_commands(plan):
        text = common.execute_help(("shopbuilder", command))
        if not common.has_command(text, ("shopbuilder", command)):
            lacking.append(command)
            continue
        flags = common.help_flags(text)
        lacking += [f"{command} {flag}" for flag in common.WRITE_FLAGS[command] if flag not in flags]
    return lacking


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    args = parser.parse_args()
    try:
        plan = common.load_json(args.plan, "plan")
        lacking = missing(plan)
    except (ValueError, KeyError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    print(json.dumps({"ok": not lacking, "needs": needed_commands(plan), "missing": lacking}, indent=2))
    return 0 if not lacking else 1


if __name__ == "__main__":
    sys.exit(main())

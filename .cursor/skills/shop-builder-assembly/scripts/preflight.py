#!/usr/bin/env python3
"""Verify CLI auth, safe project context, target site, and catalog references."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

sys.dont_write_bytecode = True  # keep the installed skill folder clean

# `python3 -I` (isolated mode) does not put the script's own folder on sys.path, so
# the sibling imports below would fail. Add it explicitly.
SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import cli_environment
from render_plan import COMMON_LAYOUT, LAYOUT_WARNING, common_layout_id
from validate_shop_brief import load_brief, validate

# One text for preflight, verification and the plan's warning.
LAYOUT_SKIPPED = LAYOUT_WARNING


def run_json(*args: str) -> object:
    if any(arg == "--force" or arg.startswith("--force=") for arg in args):
        raise RuntimeError("--force is prohibited in Shop Builder assembly")
    # The CLI writes UTF-8; without an explicit encoding Windows decodes with the
    # ANSI code page and loses the output.
    result = subprocess.run(
        cli_environment.command(*args, "--json"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode:
        detail = (
            (result.stderr or "").strip()
            or (result.stdout or "").strip()
            or f"exit code {result.returncode}"
        )
        raise RuntimeError(f"{' '.join(args)} failed: {detail}")
    stdout = result.stdout or ""
    stderr = (result.stderr or "").strip() or "no stderr output"
    if not stdout.strip():
        raise RuntimeError(f"{' '.join(args)} returned no output: {stderr}")
    try:
        return json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{' '.join(args)} returned invalid JSON: {stderr}") from exc


def data(value: object) -> object:
    if isinstance(value, dict) and value.get("ok") is True and "data" in value:
        return value["data"]
    return value


def cli_can_create_layout(run: Callable[..., object] | None = None) -> bool:
    """Return whether the CLI's create-block can add the common layout.

    `list-block-modules` names the modules create-block refuses under
    ``cannotCreate``, each as "<module> — <reason>". A CLI without that command, no
    CLI at all, a failed call, or an answer in another shape, entries included,
    counts as no: the layout step is then skipped, never guessed. ``run`` is the
    caller's own `run_json`.
    """

    try:
        catalog = data((run or run_json)("shopbuilder", "list-block-modules"))
    except (RuntimeError, OSError):
        return False
    refused = catalog.get("cannotCreate") if isinstance(catalog, dict) else None
    if not isinstance(refused, list) or not all(
        isinstance(entry, str) for entry in refused
    ):
        return False
    # The module's name, whatever separator follows it; `common-layout-v2` is another.
    named = re.compile(re.escape(COMMON_LAYOUT) + r"(?![\w-])")
    return not any(named.match(entry.strip()) for entry in refused)


def cli_reads_page_scopes() -> bool:
    """Return whether the CLI's `get-localization` takes `--page-ids` (CLI 1.11.0+).

    Every text read of backup, apply and verification passes it, so preflight stops
    before the plan on an older CLI instead of failing after the first write. A failed
    or missing help counts as no.
    """

    try:
        result = subprocess.run(
            cli_environment.command("shopbuilder", "get-localization", "--help"),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except OSError:
        return False
    return not result.returncode and cli_environment.reads_page_scopes(result.stdout or "")


def site_block_module(slug: str, block_id: str) -> object:
    block = data(
        run_json("shopbuilder", "get-block", "--slug", slug, "--block-id", block_id)
    )
    return block.get("module") if isinstance(block, dict) else None


def objects(value: object):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from objects(child)


def first_landing(value: object, slug: str) -> dict | None:
    for item in objects(data(value)):
        if item.get("domain") == slug or item.get("slug") == slug:
            return item
    return None


def active_publisher_account(value: object) -> bool:
    payload = data(value)
    if not isinstance(payload, dict):
        return False
    accounts = payload.get("accounts")
    return isinstance(accounts, list) and any(
        isinstance(account, dict)
        and account.get("context") == "publisher"
        and account.get("active") is True
        and account.get("expired") is False
        for account in accounts
    )


def group_external_ids(value: object) -> set[str]:
    """Return group IDs from the storefront response.

    ``catalog list-item-groups`` does not return an item ``type`` for a group.
    The requested type remains part of the Shop Builder section mapping, while
    preflight can only verify that its referenced group ID exists.
    """

    return {
        item["external_id"]
        for item in objects(data(value))
        if isinstance(item.get("external_id"), str)
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("brief", type=Path)
    args = parser.parse_args()

    if shutil.which("xsolla") is None:
        print("xsolla CLI is not installed", file=sys.stderr)
        return 1
    try:
        brief = load_brief(args.brief)
        errors = validate(brief)
        if errors:
            raise RuntimeError("invalid shop brief: " + "; ".join(errors))

        expected = brief["project"]
        # Shop Builder has no sandbox, so a Shop Builder request implies sandbox
        # mode off. Preflight never switches it: when the CLI still has sandbox on,
        # it stops here, and nocode-shop-setup switches it at its first check.
        cli = cli_environment.select(expected, run_json)

        accounts = run_json("auth", "list-account")
        if not active_publisher_account(accounts):
            raise RuntimeError("no active, unexpired Publisher login is available")
        if not cli_reads_page_scopes():
            raise RuntimeError(cli_environment.CLI_TOO_OLD)

        slug = brief["site"]["slug"]
        websites = run_json("shopbuilder", "list-websites")
        landing = first_landing(websites, slug)

        # Assembly adds the common layout after its page writes. When the CLI's
        # create-block refuses the module, assembly skips that step.
        layout_id = None
        if landing is not None:
            site = data(run_json("shopbuilder", "get-structure", "--slug", slug))
            if not isinstance(site, dict):
                raise RuntimeError("get-structure returned an unexpected shape")
            if site.get("published") not in (None, False):
                raise RuntimeError(
                    "the target site is published: assembly writes only to an unpublished "
                    "site. Build on another slug, or unpublish it in Publisher Account first"
                )
            layout_id = common_layout_id(
                site, lambda block_id: site_block_module(slug, block_id)
            )
        if "block_operations" in brief:
            # Block operations edit one block on an existing site; the common
            # layout is not theirs to add, so the CLI warning does not apply.
            layout_step = "not_applicable"
        elif layout_id is not None:
            layout_step = "present"
        elif cli_can_create_layout():
            layout_step = "create"
        else:
            layout_step = "skip"
            print(LAYOUT_SKIPPED, file=sys.stderr)

        groups = run_json(
            "catalog",
            "list-item-groups",
            "--project-id",
            str(expected["project_id"]),
        )
        available_group_ids = group_external_ids(groups)
        requested_groups = {
            (group["external_id"], group["type"])
            for group in brief.get("catalog", {}).get("groups", [])
            if group["external_id"] != "__all__"
        }
        missing_groups = sorted(
            (external_id, group_type)
            for external_id, group_type in requested_groups
            if external_id not in available_group_ids
        )

        result = {
            "ok": not missing_groups,
            # Plan lines the agent shows as they are.
            "plan_notes": cli_environment.plan_notes(cli),
            "context": {
                "merchant_id": expected["merchant_id"],
                "project_id": expected["project_id"],
                "sandbox": False,
                "cli_environment": cli["environment"],
            },
            "auth": {"publisher_account_active": True},
            "target": {
                "slug": slug,
                "exists": landing is not None,
                "landing_id": landing.get("_id") if landing else None,
                "type": landing.get("type") if landing else None,
                "common_layout_id": layout_id,
                "layout_step": layout_step,
            },
            "catalog": {
                "verified_groups": [
                    {"external_id": external_id, "type": group_type}
                    for external_id, group_type in sorted(requested_groups)
                    if (external_id, group_type) not in missing_groups
                ],
                "missing_groups": [
                    {"external_id": external_id, "type": group_type}
                    for external_id, group_type in missing_groups
                ],
            },
        }
        # Print the read-back even when groups are missing: with a catalog proposal
        # still waiting for the developer's yes, the plan shows this context. The exit
        # code stays 1, so apply_plan.py refuses to write until every group exists.
        print(json.dumps(result, indent=2))
        if missing_groups:
            print(
                "Preflight failed: catalog groups do not exist in the configured project: "
                + ", ".join(
                    f"{group_type}:{external_id}"
                    for external_id, group_type in missing_groups
                ),
                file=sys.stderr,
            )
            return 1
        return 0
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Preflight failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Read the planned pages back from the site and compare each with its reference page. Reads only.

A page passes when it has the reference's blocks at the same versions, the same field-to-output
bindings to a connection with the reference's provider and input, the same static values except
the plan's overrides, its own data connection, the planned paths connection and canonical URL, and
is not published.

    python3 -I verify_pages.py --plan <run>/plan.json --backup-dir <run>/backup
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xla_common as common  # noqa: E402
from backup import load_backup  # noqa: E402


def with_overrides(value: object, field: str, overrides: dict) -> object:
    """The reference's value of a top-level field, with the plan's dotted overrides applied."""
    value = copy.deepcopy(value)
    for dotted, new in overrides.items():
        parts = dotted.split(".")
        if parts[0] != field:
            continue
        if len(parts) == 1:
            value = new
            continue
        node = value if isinstance(value, dict) else {}
        value = node
        for part in parts[1:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = new
    return value


def source(connection: object) -> tuple | None:
    """What a connection reads: its provider and input. None for a connection that is not there."""
    if not isinstance(connection, dict):
        return None
    return connection.get("dataProviderId"), json.dumps(connection.get("input"), sort_keys=True)


def verify_page(plan_page: dict, structure: dict, connections: dict, backup_structure: dict, backup_connections: dict) -> list[str]:
    """The exact differences between a page on the site and what the plan promised. Empty = pass."""
    page = common.find_page(structure, plan_page["path"])
    if not page:
        return ["the page is not on the site"]
    reference = common.find_page(backup_structure, plan_page["reference"])
    problems = []
    usage = f"page:{page.get('_id')}"
    if page.get("name") != plan_page["name"]:
        problems.append(f"the name is {page.get('name')!r}")
    if ("dynamic" if common.is_dynamic(page) else "static") != plan_page["kind"]:
        problems.append(f"the page is not {plan_page['kind']}")
    if (page.get("metadata") or {}).get("publishedAt"):
        problems.append("the page is published")
    if (page.get("seo") or {}).get("canonicalUrl") != plan_page["canonical"]:
        problems.append(f"the canonical URL is {(page.get('seo') or {}).get('canonicalUrl')!r}")

    wanted = [(b["package"], b["version"]) for b in plan_page["blocks"]]
    blocks = page.get("blocks") or []
    if [common.block_identity(b) for b in blocks] != wanted:
        problems.append("blocks are " + ", ".join(common.block_label(b) for b in blocks)
                        + "; planned " + ", ".join(f"{p}@{v}" for p, v in wanted))
        return problems
    own = str(page.get("dataConnectionId"))
    scratch = plan_page["method"] == "scratch"
    for index, (block, ref_block) in enumerate(zip(blocks, reference.get("blocks") or [])):
        package = wanted[index][0]
        where = f"block {index + 1} {package}"
        overrides = plan_page["fields"].get(package, {})
        fields, ref_fields = common.block_fields(block), common.block_fields(ref_block)
        for field, ref_value in ref_fields.items():
            ref_bound = common.binding(ref_value)
            if ref_bound:
                # A repointed duplicate keeps its blocks on the connection it was cloned with, so the
                # test is what the connection reads, not which id it has.
                bound = common.binding(fields.get(field))
                if not bound or bound[1] != ref_bound[1]:
                    problems.append(f"{where} {field} is {fields.get(field)!r}, not bound to {ref_bound[1]}")
                elif source(connections.get(bound[0])) != source(backup_connections.get(ref_bound[0])):
                    problems.append(f"{where} {field} is bound to connection {bound[0]}, which does not read "
                                    "what the reference's connection reads")
            elif fields.get(field) != with_overrides(ref_value, field, overrides):
                problems.append(f"{where} {field} is {fields.get(field)!r}")
        for dotted, value in overrides.items():
            if common.field_at(fields, dotted) != (True, value):
                problems.append(f"{where} {dotted} is not {value!r}")
        if not scratch and set(fields) - set(ref_fields):
            problems.append(f"{where} has fields the reference lacks: {sorted(set(fields) - set(ref_fields))}")

    if plan_page["kind"] == "dynamic":
        path_id = str((page.get("path") or {}).get("connectionId"))
        ref_path_id = str((reference.get("path") or {}).get("connectionId"))
        path_connection = connections.get(path_id)
        provider = plan_page.get("provider")
        if not path_connection or usage not in (path_connection.get("usedBy") or []):
            problems.append("the page has no paths connection that lists it")
        elif provider and (path_connection.get("dataProviderId") != provider["id"] or path_connection.get("input") != provider["input"]):
            problems.append(f"the paths connection is {path_connection.get('dataProviderId')} {json.dumps(path_connection.get('input'))}")
        elif not provider and path_id != ref_path_id:
            problems.append("the page does not share the reference's paths connection")
        data_connection = connections.get(own)
        if not data_connection or usage not in (data_connection.get("usedBy") or []):
            problems.append("the page has no data connection that lists it")
        elif own == str(reference.get("dataConnectionId")):
            problems.append("the page shares the reference's data connection")
    return problems


def verify_plan(plan: dict, structure: dict, connections: dict, backup_structure: dict, backup_connections: dict) -> dict:
    return {page["path"]: verify_page(page, structure, connections, backup_structure, backup_connections) or "pass"
            for page in plan["pages"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--backup-dir", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=common.DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        config = common.load_config(args.config)
        plan = common.load_json(args.plan, "plan")
        backup_structure, backup_connections, _ = load_backup(args.backup_dir)
        structure, connections = common.read_site(config["site_slug"])
        common.check_target(structure, config, for_write=False)
        result = verify_plan(plan, structure, connections, backup_structure, backup_connections)
    except (ValueError, KeyError, common.CliError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    passed = all(value == "pass" for value in result.values())
    print(json.dumps({"ok": passed, "pages": result}, indent=2, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())

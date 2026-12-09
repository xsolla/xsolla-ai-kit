#!/usr/bin/env python3
"""Create the planned pages in the site's draft, then read each one back and compare it.

Before the first write it stops, with zero writes, on: an edited plan, a wrong confirmation id,
another backup, another site, a published site the config doesn't allow, the wrong CLI target, a
site that changed since the backup, or a command or flag the CLI lacks. It never publishes.

    python3 -I apply_pages.py --plan <run>/plan.json --confirmation-id <id> --backup-dir <run>/backup
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cli_gate  # noqa: E402
import xla_common as common  # noqa: E402
from backup import load_backup  # noqa: E402
from render_plan import PLAN_VERSION  # noqa: E402
from verify_pages import not_checked, verify_page, with_overrides  # noqa: E402

VALUES = ["values", "internalBlockValues"]


def sb(command: str, *args: str) -> object:
    return common.run_json("shopbuilder", command, *args)


def patch(landing_id: str, kind: str, entity_id: str, patches: list[dict]) -> None:
    """Exact-path patches through the batch API. They leave every other field of the entity alone."""
    body = {"r1": {"type": kind, "id": entity_id, "patches": patches}}
    sb("update-block", "--landing-id", landing_id, "--data", json.dumps(body, ensure_ascii=False))


def add_connection(slug: str, page_id: str, provider_id: str, provider_input: dict, known: set, what: str) -> str:
    """Attach a connection to a page and return its id, found by reading the connections back."""
    sb("add-data-connection", "--slug", slug, "--page-id", page_id, "--provider-id", provider_id,
       "--input", json.dumps(provider_input))
    created = [c for cid, c in common.get_connections(slug).items()
               if cid not in known and c.get("dataProviderId") == provider_id
               and c.get("input") == provider_input and f"page:{page_id}" in (c.get("usedBy") or [])]
    if len(created) != 1:
        raise common.CliError(f"expected one new {provider_id} connection for {what}, found {len(created)}")
    return str(created[0]["id"])


def create_duplicate(page: dict, slug: str, landing_id: str, known_connections: set) -> None:
    answer = sb("duplicate-page", "--slug", slug, "--page-id", page["reference_page_id"])
    page_id = ((answer or {}).get("page") or {}).get("_id") if isinstance(answer, dict) else None
    if not page_id:
        raise common.CliError("duplicate-page did not return the new page")
    sb("update-page", "--slug", slug, "--page-id", page_id, "--name", page["name"], "--path", page["path"])
    if page["provider"]:
        new_id = add_connection(slug, page_id, page["provider"]["id"], page["provider"]["input"],
                                known_connections, page["path"])
        patch(landing_id, "page", page_id, [{"op": "replace", "path": ["path", "connectionId"], "value": new_id}])
    if page["fields"]:
        # One block per package here: render_plan refuses an override of a package the
        # reference has more or fewer than once.
        blocks = {common.block_identity(b)[0]: b for b in common.find_page(common.get_structure(slug), page["path"])["blocks"]}
        for package, overrides in page["fields"].items():
            patch(landing_id, "block", blocks[package]["_id"],
                  [{"op": "replace", "path": [*VALUES, *field.split(".")], "value": value} for field, value in overrides.items()])
    sb("update-page-seo", "--slug", slug, "--page-id", page_id, "--canonical-url", page["canonical"])


def create_scratch(page: dict, slug: str, landing_id: str, backup_structure: dict) -> None:
    sb("add-page", "--slug", slug, "--name", page["name"], "--path", page["path"], "--type", "blank",
       "--provider-id", page["provider"]["id"], "--provider-input", json.dumps(page["provider"]["input"]))
    new = common.find_page(common.get_structure(slug), page["path"])
    if not new or new.get("blocks"):
        raise common.CliError(f"add-page did not create an empty page at {page['path']}")
    page_id, connection = new["_id"], new.get("dataConnectionId")
    if not connection:
        raise common.CliError(f"add-page gave {page['path']} no data connection")
    # A block of the reference may read a connection the page's own does not, such as the games
    # catalog. The page gets its own copy of each, and those fields bind to that instead.
    known_connections = set(common.get_connections(slug))
    elsewhere = {}
    for extra in page.get("connections", []):
        elsewhere[extra["from"]] = add_connection(slug, page_id, extra["provider_id"], extra["input"],
                                                  known_connections, page["path"])
        known_connections.add(elsewhere[extra["from"]])
    reference = common.find_page(backup_structure, page["reference"])
    for index, (want, ref_block) in enumerate(zip(page["blocks"], reference["blocks"])):
        sb("create-block", "--slug", slug, "--page-id", page_id, "--module", want["module"], "--block-version", want["version"])
        blocks = common.find_page(common.get_structure(slug), page["path"])["blocks"]
        if len(blocks) != index + 1 or common.block_identity(blocks[index]) != (want["package"], want["version"]):
            raise common.CliError(f"block {index + 1} of {page['path']} is not {want['package']}@{want['version']}")
        block = blocks[index]
        schema = ((block.get("values") or {}).get("schema") or {}).get("properties") or {}
        current, overrides, patches = common.block_fields(block), page["fields"].get(want["package"], {}), []
        ref_fields = common.block_fields(ref_block)
        # A row's field the new block doesn't have would be written and never read. The block's
        # fields are its schema and the values it was created with.
        block_fields = set(schema) | set(current)
        dead = sorted(d for d in overrides if block_fields and d.split(".")[0] not in block_fields)
        if dead:
            raise common.CliError(f"{want['package']}@{want['version']} created today has no field "
                                  f"{', '.join(dead)}; its fields are {', '.join(sorted(block_fields))}")
        for field, ref_value in ref_fields.items():
            bound = common.binding(ref_value)
            if bound and field not in schema:
                raise common.CliError(f"{want['package']}@{want['version']} has no bindable field {field}")
            if bound:
                sb("bind-block-field", "--slug", slug, "--block-id", block["_id"],
                   "--connection-id", elsewhere.get(bound[0], connection), "--field", field, "--key", bound[1])
            elif current.get(field) != with_overrides(ref_value, field, overrides):
                patches.append({"op": "add", "path": [*VALUES, field], "value": with_overrides(ref_value, field, overrides)})
        patches += [{"op": "add", "path": [*VALUES, *dotted.split(".")], "value": value}
                    for dotted, value in overrides.items() if dotted.split(".")[0] not in ref_fields]
        if patches:
            patch(landing_id, "block", block["_id"], patches)
    for field, key in page["seo"].items():
        sb("bind-page-seo", "--slug", slug, "--page-id", page_id, "--connection-id", connection, "--field", field, "--key", key)
    sb("update-page-seo", "--slug", slug, "--page-id", page_id, "--canonical-url", page["canonical"])


def preconditions(plan: dict, confirmation: str, backup_dir: Path, config: dict,
                  render: bool = False) -> tuple[dict, dict, dict, dict]:
    """Every check that must pass before the first write. Raises with the reason; writes nothing."""
    if plan.get("plan_version") != PLAN_VERSION or not isinstance(plan.get("pages"), list):
        raise ValueError(f"this is not an xla-pages plan (plan_version {PLAN_VERSION}); render it again")
    if plan.get("confirmation_id") != common.confirmation_id(plan):
        raise ValueError("the plan was edited after it was rendered; render it and ask again")
    if confirmation != plan["confirmation_id"]:
        raise ValueError("the confirmation id is not this plan's")
    if plan.get("site") != {key: config[key] for key in ("merchant_id", "project_id", "site_slug")}:
        raise ValueError("the plan was made for another site than the one in the local config")
    backup_structure, backup_connections, meta = load_backup(backup_dir)
    if meta.get("fingerprint") != (plan.get("backup") or {}).get("fingerprint"):
        raise ValueError("the plan was made from another backup")
    common.check_cli_context(config)
    structure, connections = common.read_site(config["site_slug"])
    common.check_target(structure, config, for_write=True)
    if common.site_fingerprint(structure, connections) != meta["fingerprint"]:
        raise ValueError("the site changed since the backup; back up, render and ask again")
    lacking = cli_gate.missing(plan, render)
    if lacking:
        raise ValueError("blocked_capability: the CLI lacks " + ", ".join(lacking))
    return structure, connections, backup_structure, backup_connections


def apply(plan: dict, confirmation: str, backup_dir: Path, config: dict, render: bool = False) -> tuple[int, dict]:
    try:
        structure, connections, backup_structure, backup_connections = preconditions(
            plan, confirmation, backup_dir, config, render)
    except (ValueError, KeyError, common.CliError) as exc:
        return 1, {"status": "stopped", "writes": 0, "reason": str(exc)}
    slug, landing_id = config["site_slug"], str(structure["_id"])
    before = {common.page_route(page) for page in structure["pages"]}
    known_connections = set(connections)
    results: dict = {}
    review: list = []
    report = {"status": "applied", "pages": results, "published": False,
              "note": "nothing was published; a person publishes the site",
              "seo_review": review, **not_checked(plan, render, render)}
    for page in plan["pages"]:
        try:
            if page["method"] == "scratch":
                create_scratch(page, slug, landing_id, backup_structure)
            else:
                create_duplicate(page, slug, landing_id, known_connections)
            structure, connections = common.read_site(slug)
            known_connections = set(connections)
            results[page["path"]] = verify_page(page, structure, connections, backup_structure,
                                                backup_connections, render, review) or "pass"
        except (ValueError, KeyError, TypeError, common.CliError) as exc:
            results[page["path"]] = [f"stopped: {exc}"]
        if results[page["path"]] != "pass":
            report["status"] = "stopped"
            report["reason"] = f"{page['path']} does not match its plan; later rows were not started"
            break
    try:
        now = {common.page_route(p) for p in common.get_structure(slug)["pages"]}
        report["created_pages"] = sorted(now - before)
    except common.CliError:
        report["created_read_back_failed"] = True
    return (0 if report["status"] == "applied" else 1), report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--confirmation-id", required=True)
    parser.add_argument("--backup-dir", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=common.DEFAULT_CONFIG)
    parser.add_argument("--render", action="store_true",
                        help="also render each static page once as it is read back")
    args = parser.parse_args()
    try:
        config = common.load_config(args.config)
        plan = common.load_json(args.plan, "plan")
        if not isinstance(plan, dict):
            raise ValueError("the plan must be a JSON object")
    except ValueError as exc:
        print(json.dumps({"status": "stopped", "writes": 0, "reason": str(exc)}, indent=2))
        return 1
    code, report = apply(plan, args.confirmation_id, args.backup_dir, config, args.render)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())

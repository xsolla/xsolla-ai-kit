#!/usr/bin/env python3
"""Turn a batch of rows into a plan, checked against the backup. Writes one local file, nothing else.

Each row names a reference page that is already on the site. The new page takes its blocks, their
versions and their data bindings from that page, so nothing about a block is typed by hand.

    python3 -I render_plan.py --batch batch.json --backup-dir <run>/backup --output <run>/plan.json

Row keys (see references/batch.md): reference, path, name, canonical, and optionally method
("duplicate" or "scratch"), mode, provider_input, fields, seo.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xla_common as common  # noqa: E402
from backup import load_backup  # noqa: E402

ROW_REQUIRED = ("reference", "path", "name", "canonical")
ROW_KEYS = set(ROW_REQUIRED) | {"method", "mode", "provider_input", "fields", "seo"}
METHODS = ("duplicate", "scratch")


def reference_blocks(page: dict) -> tuple[list[dict], list[str]]:
    """[{package, version, module}] of a page's blocks, and the blocks that are not federated."""
    blocks, other = [], []
    for index, block in enumerate(page.get("blocks") or []):
        package, version = common.block_identity(block)
        module = (block.get("values") or {}).get("blockId") if isinstance(block, dict) else None
        if not (package and version and module):
            other.append(f"block {index + 1} ({common.block_label(block) if isinstance(block, dict) else block})")
        blocks.append({"package": package, "version": version, "module": module})
    return blocks, other


def plan_page(row: object, index: int, structure: dict, connections: dict, taken: set) -> tuple[dict | None, list[str], list[str]]:
    """One row -> (page plan, errors, notes). Nothing is written."""
    label = f"pages[{index}]"
    if not isinstance(row, dict):
        return None, [f"{label} must be an object"], []
    errors = [f"{label}.{key} is required" for key in ROW_REQUIRED if not isinstance(row.get(key), str) or not row[key].strip()]
    errors += [f"{label}.{key} is not a known key" for key in sorted(set(row) - ROW_KEYS)]
    if errors:
        return None, errors, []
    label = row["path"]
    notes: list[str] = []
    method = row.get("method", "duplicate")
    if method not in METHODS:
        errors.append(f"{label}: method must be one of {', '.join(METHODS)}")
    try:
        reference = common.find_page(structure, row["reference"])
    except ValueError as exc:
        return None, [f"{label}: {exc}"], []
    if not reference:
        return None, [f"{label}: the reference page {row['reference']} is not on the site"], []

    dynamic = common.is_dynamic(reference)
    pattern = common.DYNAMIC_PATH if dynamic else common.STATIC_PATH
    if not pattern.fullmatch(row["path"]) or len(row["path"]) > 80:
        kind = "one :param segment, as its dynamic reference has" if dynamic else "no :param, as its static reference has none"
        errors.append(f"{label}: the path must be lowercase letters, digits and hyphens, at most 80 characters, with {kind}")
    if row["path"] in taken:
        errors.append(f"{label}: the path is already taken")
    if len(row["name"]) > 80:
        errors.append(f"{label}: the name is over 80 characters")
    if not row["canonical"].startswith("https://"):
        errors.append(f"{label}: canonical must be an https URL")

    blocks, other = reference_blocks(reference)
    by_package: dict[str, list[dict]] = {}
    for block in reference.get("blocks") or []:
        by_package.setdefault(common.block_identity(block)[0], []).append(block)

    fields = row.get("fields", {})
    if not isinstance(fields, dict) or not all(isinstance(v, dict) for v in fields.values()):
        errors.append(f"{label}: fields must be {{block package: {{field: value}}}}")
        fields = {}
    for package, overrides in fields.items():
        matches = by_package.get(package) or []
        if len(matches) != 1:
            errors.append(f"{label}: the reference has {len(matches)} {package} blocks; an override needs exactly one")
            continue
        current = common.block_fields(matches[0])
        for field, value in overrides.items():
            found, old = common.field_at(current, field)
            if not found and method == "duplicate":
                errors.append(f"{label}: {package} on the reference has no field {field}")
            elif common.binding(old) or common.binding(value):
                errors.append(f"{label}: {package} {field} is bound to data; game data is bound, never typed")

    provider = None
    path_connection = connections.get(str((reference.get("path") or {}).get("connectionId"))) if dynamic else None
    wants_own = "mode" in row or "provider_input" in row
    if not dynamic and (wants_own or method == "scratch" or "seo" in row):
        errors.append(f"{label}: mode, provider_input, seo and method scratch apply to a dynamic reference only")
    elif dynamic and not path_connection:
        errors.append(f"{label}: the reference's paths connection is not in the backup")
    elif dynamic and (wants_own or method == "scratch"):
        provider_input = row.get("provider_input", dict(path_connection.get("input") or {}))
        if not isinstance(provider_input, dict):
            errors.append(f"{label}: provider_input must be an object")
            provider_input = {}
        if "mode" in row:
            if not isinstance(row["mode"], str) or not row["mode"].strip():
                errors.append(f"{label}: mode must be a non-empty string")
            provider_input = {**provider_input, "mode": row["mode"]}
        provider = {"id": path_connection.get("dataProviderId"), "input": provider_input}
        project, mode = provider_input.get("publisherProjectId"), provider_input.get("mode")
        if str(provider["id"]).startswith("ugc-d-") and project and mode:
            if not errors and not common.catalog_has_games(str(project), str(mode)):
                errors.append(f"{label}: the catalog returns no games for mode {mode}; the page would have no paths")
        else:
            notes.append(f"{label}: the skill can't check that {provider['id']} returns at least one path for this input")

    seo = row.get("seo", {})
    if not isinstance(seo, dict) or set(seo) - set(common.SEO_FIELDS) or not all(isinstance(v, str) for v in seo.values()):
        errors.append(f"{label}: seo must map {', '.join(common.SEO_FIELDS)} to provider outputs")
    if method == "scratch":
        if other:
            errors.append(f"{label}: scratch needs a reference made of federated blocks only; {', '.join(other)} is not one")
        notes.append(f"{label}: a block created from scratch takes the current schema of its version, which can "
                     "have fields the reference block lacks; check the page in the Editor")
    elif "seo" in row:
        errors.append(f"{label}: seo applies to method scratch; a duplicate keeps the reference's SEO bindings")
    if errors:
        return None, errors, notes
    return {
        "path": row["path"],
        "name": row["name"],
        "method": method,
        "kind": "dynamic" if dynamic else "static",
        "reference": row["reference"],
        "reference_page_id": str(reference.get("_id")),
        "blocks": blocks,
        "provider": provider,
        "fields": fields,
        "seo": seo,
        "canonical": row["canonical"],
    }, [], notes


def render(batch: object, structure: dict, connections: dict, meta: dict, config: dict) -> tuple[dict | None, list[str]]:
    rows = batch.get("pages") if isinstance(batch, dict) else None
    if not isinstance(rows, list) or not rows:
        return None, ['the batch must be {"pages": [ ... ]} with at least one row']
    common.check_target(structure, config, for_write=False)
    errors, notes, pages = [], [], []
    taken = {common.page_route(page) for page in structure["pages"]}
    if len(structure["pages"]) + len(rows) > common.PAGE_LIMIT:
        errors.append(f"the site has {len(structure['pages'])} pages; {len(rows)} more would pass the limit of {common.PAGE_LIMIT}")
    for index, row in enumerate(rows):
        page, row_errors, row_notes = plan_page(row, index, structure, connections, taken)
        errors += row_errors
        notes += row_notes
        if page:
            pages.append(page)
            taken.add(page["path"])
    if errors:
        return None, errors
    if common.is_published(structure):
        notes.append("the site is published: its next publication ships these draft changes")
    plan = {
        "plan_version": 2,
        "site": {key: config[key] for key in ("merchant_id", "project_id", "site_slug")},
        "backup": {"fingerprint": meta["fingerprint"], "taken_at": meta.get("taken_at")},
        "pages": pages,
        "notes": notes,
    }
    plan["confirmation_id"] = common.confirmation_id(plan)
    return plan, []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True, type=Path)
    parser.add_argument("--backup-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=common.DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        config = common.load_config(args.config)
        structure, connections, meta = load_backup(args.backup_dir)
        plan, errors = render(common.load_json(args.batch, "batch"), structure, connections, meta, config)
    except (ValueError, common.CliError) as exc:
        plan, errors = None, [str(exc)]
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, indent=2, ensure_ascii=False))
        return 1
    common.write_json(args.output, plan)
    print(json.dumps({"ok": True, "plan": str(args.output), **plan}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

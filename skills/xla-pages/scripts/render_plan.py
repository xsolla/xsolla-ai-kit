#!/usr/bin/env python3
"""Turn a batch of rows into a plan, checked against the backup. Writes one local file, nothing else.

Each row names a reference page that is already on the site. The new page takes its blocks, their
versions and their data bindings from that page, so nothing about a block is typed by hand.

    python3 -I render_plan.py --batch batch.json --backup-dir <run>/backup --output <run>/plan.json
    python3 -I render_plan.py --describe /payment/paysafecard/:slug --backup-dir <run>/backup

`--describe` prints what a row can change on a reference page: each block, its version, its static
fields with their values, and its fields bound to data. Write the row's `fields` from it.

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
ROW_KEYS = set(ROW_REQUIRED) | {"method", "mode", "provider_id", "provider_input", "fields", "seo"}
METHODS = ("duplicate", "scratch")
# A plan approved before a field existed must be rendered and shown again, never applied as it is:
# 4 added `behind`, 5 added a page's `connections`, without which a scratch page binds every field
# to its own data connection.
PLAN_VERSION = 5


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


def describe(structure: dict, connections: dict, route: str) -> dict:
    """What a row can change on a reference page, read from the backup. Writes nothing."""
    page = common.find_page(structure, route)
    if not page:
        raise ValueError(f"the reference page {route} is not on the site")
    described = {"reference": route, "kind": "dynamic" if common.is_dynamic(page) else "static", "blocks": []}
    if common.is_dynamic(page):
        paths = connections.get(str((page.get("path") or {}).get("connectionId"))) or {}
        described["paths_provider"] = {"id": paths.get("dataProviderId"), "input": paths.get("input")}
    for block in page.get("blocks") or []:
        package, version = common.block_identity(block)
        if not package:
            described["blocks"].append({"block": common.block_label(block), "federated": False})
            continue
        fields = common.block_fields(block)
        described["blocks"].append({
            "package": package,
            "version": version,
            "static": common.static_fields(fields),
            "bound": {field: bound[1] for field, value in fields.items() if (bound := common.binding(value))},
        })
    return described


def extra_connections(reference: dict, connections: dict) -> tuple[list[dict], list[str]]:
    """The connections a scratch page must have besides its own, and what cannot be reproduced.

    A block of the reference may read a connection that is not the page's own data connection — the
    games catalog is one. The page's own connection does not read that, so the new page needs its
    own copy of it, created with the same provider and input.
    """
    own = str(reference.get("dataConnectionId"))
    own_source = common.connection_source(connections.get(own))
    found, errors = {}, []
    for block in reference.get("blocks") or []:
        for field, value in common.block_fields(block).items():
            bound = common.binding(value)
            if not bound or bound[0] == own:
                continue
            connection = connections.get(bound[0])
            if not connection:
                errors.append(f"{field} is bound to connection {bound[0]}, which is not in the backup")
            elif common.connection_source(connection) == own_source:
                continue  # the page's own data connection reads the same thing
            elif common.reads_connection(connection, own):
                errors.append(f"{field} reads a connection whose own input points at the reference's "
                              f"data connection ({json.dumps(connection.get('input'))}); a page from "
                              "scratch cannot reproduce that, duplicate the reference instead")
            else:
                found[bound[0]] = {"from": bound[0], "provider_id": connection.get("dataProviderId"),
                                   "input": connection.get("input")}
    return list(found.values()), errors


def plan_page(row: object, index: int, structure: dict, connections: dict, taken: set) -> tuple[dict | None, list[str], list[str], list[str]]:
    """One row -> (page plan, errors, notes, unchecked). Nothing is written."""
    label = f"pages[{index}]"
    if not isinstance(row, dict):
        return None, [f"{label} must be an object"], [], []
    errors = [f"{label}.{key} is required" for key in ROW_REQUIRED if not isinstance(row.get(key), str) or not row[key].strip()]
    errors += [f"{label}.{key} is not a known key" for key in sorted(set(row) - ROW_KEYS)]
    if errors:
        return None, errors, [], []
    label = row["path"]
    notes: list[str] = []
    unchecked: list[str] = []
    method = row.get("method", "duplicate")
    if method not in METHODS:
        errors.append(f"{label}: method must be one of {', '.join(METHODS)}")
    try:
        reference = common.find_page(structure, row["reference"])
    except ValueError as exc:
        return None, [f"{label}: {exc}"], [], []
    if not reference:
        return None, [f"{label}: the reference page {row['reference']} is not on the site"], [], []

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
                errors.append(f"{label}: {package} on the reference has no field {field}; its static fields are "
                              + ", ".join(sorted(common.static_fields(current))))
            elif common.binding(old) or common.binding(value):
                errors.append(f"{label}: {package} {field} is bound to data; game data is bound, never typed")

    provider = None
    path_connection = connections.get(str((reference.get("path") or {}).get("connectionId"))) if dynamic else None
    wants_own = "mode" in row or "provider_input" in row or "provider_id" in row
    named = row.get("provider_id")
    # Only a value that passed every check is used below, so a malformed one cannot reach the
    # provider lookups as, say, a list.
    named_ok = isinstance(named, str) and named in common.ROW_PATHS_PROVIDERS
    if "provider_id" in row and not named_ok:
        kind = common.UGC_D_PROVIDERS.get(named) if isinstance(named, str) else None
        errors.append(f"{label}: provider_id must be one of {', '.join(sorted(common.ROW_PATHS_PROVIDERS))}; "
                      f"{kind or 'that provider'} is not a paths provider, and a page's data and "
                      "catalog connections come from the server or the reference")
    if not dynamic and (wants_own or method == "scratch" or "seo" in row):
        errors.append(f"{label}: mode, provider_id, provider_input, seo and method scratch apply to a dynamic reference only")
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
        provider = {"id": named if named_ok else path_connection.get("dataProviderId"), "input": provider_input}
        project, mode = provider_input.get("publisherProjectId"), provider_input.get("mode")
        known_provider = provider["id"] in common.CATALOG_PATHS_PROVIDERS
        if known_provider and project:
            # Without a mode the project half of the probe still runs, so a wrong project id is
            # caught either way; only "this filter returns nothing" needs the mode.
            found = "ok" if errors else common.catalog_probe(str(project), str(mode) if mode else None)
            if found == "empty_mode":
                errors.append(f"{label}: the catalog returns no games for mode {mode}; the page would have no paths")
            elif found == "empty_project":
                errors.append(f"{label}: the catalog has no games at all for publisherProjectId {project}; "
                              "check the project id in provider_input, not the mode")
            elif not mode:
                unchecked.append(f"{label}: the input has no mode, so the catalog was asked only whether "
                                 f"publisherProjectId {project} has games at all, not whether this page "
                                 "would have paths")
        elif known_provider:
            unchecked.append(f"{label}: the input {json.dumps(provider_input)} has no publisherProjectId, "
                             "so not even the project could be checked against the catalog")
        else:
            unchecked.append(f"{label}: paths provider {provider['id']} with input {json.dumps(provider_input)} is not "
                             "checked; nothing shows it returns at least one path")

    seo = row.get("seo", {})
    if not isinstance(seo, dict) or set(seo) - set(common.SEO_FIELDS) or not all(isinstance(v, str) for v in seo.values()):
        errors.append(f"{label}: seo must map {', '.join(common.SEO_FIELDS)} to provider outputs")
    extras: list[dict] = []
    if method == "scratch":
        if other:
            errors.append(f"{label}: scratch needs a reference made of federated blocks only; {', '.join(other)} is not one")
        extras, extra_errors = extra_connections(reference, connections)
        errors += [f"{label}: {problem}" for problem in extra_errors]
        for extra in extras:
            notes.append(f"{label}: the page gets its own {extra['provider_id']} connection with input "
                         f"{json.dumps(extra['input'])}, because a block of the reference reads one")
        notes.append(f"{label}: a block created from scratch takes the current schema of its version, which can "
                     "have fields the reference block lacks; check the page in the Editor")
    elif "seo" in row:
        errors.append(f"{label}: seo applies to method scratch; a duplicate keeps the reference's SEO bindings")
    if errors:
        return None, errors, notes, unchecked
    return {
        "path": row["path"],
        "name": row["name"],
        "method": method,
        "kind": "dynamic" if dynamic else "static",
        "reference": row["reference"],
        "reference_page_id": str(reference.get("_id")),
        "blocks": blocks,
        "provider": provider,
        "connections": extras,
        "fields": fields,
        "seo": seo,
        "canonical": row["canonical"],
    }, [], notes, unchecked


def behind_releases(pages: list[dict], config: dict) -> tuple[list[str], list[str]]:
    """(blocks whose version is older than the registry's latest, what could not be checked).

    A warning, never a stop: the reference page is the Pages team's to update, and a copy must take
    the version that is on it. Nothing is written either way.
    """
    try:
        latest = common.latest_versions(config)
    except common.CliError as exc:
        return [], [f"no plan can say whether a reference block is behind: {exc}"]
    behind, unknown = [], set()
    for page in pages:
        for block in page["blocks"]:
            newest = latest.get(block["module"])
            if newest is None:
                unknown.add(f"{block['package']} ({block['module']}) is not in the custom-block "
                            "registry, so nothing shows whether it is behind")
            elif common.is_behind(block["version"], newest):
                behind.append(f"{page['path']}: {block['package']} {block['version']} -> {newest}")
            elif common.is_prerelease(block["version"]):
                # Ahead of the latest release, so not behind, but it is still a version nobody
                # published. Every page copied from this reference takes it.
                unknown.add(f"{block['package']} on the reference is the prerelease "
                            f"{block['version']}, which the registry does not publish as a release")
    return behind, sorted(unknown)


def render(batch: object, structure: dict, connections: dict, meta: dict, config: dict) -> tuple[dict | None, list[str]]:
    rows = batch.get("pages") if isinstance(batch, dict) else None
    if not isinstance(rows, list) or not rows:
        return None, ['the batch must be {"pages": [ ... ]} with at least one row']
    common.check_target(structure, config, for_write=False)
    errors, notes, unchecked, pages = [], [], [], []
    taken = {common.page_route(page) for page in structure["pages"]}
    if len(structure["pages"]) + len(rows) > common.PAGE_LIMIT:
        errors.append(f"the site has {len(structure['pages'])} pages; {len(rows)} more would pass the limit of {common.PAGE_LIMIT}")
    for index, row in enumerate(rows):
        page, row_errors, row_notes, row_unchecked = plan_page(row, index, structure, connections, taken)
        errors += row_errors
        notes += row_notes
        unchecked += row_unchecked
        if page:
            pages.append(page)
            taken.add(page["path"])
    if errors:
        return None, errors
    if common.is_published(structure):
        notes.append("the site is published: its next publication ships these draft changes")
    behind, not_in_registry = behind_releases(pages, config)
    unchecked += not_in_registry
    if behind:
        notes.append("a reference page carries a block that is not the latest published version; a "
                     "copy takes the version that is on the reference, so update the reference in "
                     "the Editor first if the new pages should carry the newer block")
    plan = {
        "plan_version": PLAN_VERSION,
        "site": {key: config[key] for key in ("merchant_id", "project_id", "site_slug")},
        "backup": {"fingerprint": meta["fingerprint"], "taken_at": meta.get("taken_at")},
        "pages": pages,
        "notes": notes,
        "unchecked": unchecked,
        "behind": behind,
    }
    plan["confirmation_id"] = common.confirmation_id(plan)
    return plan, []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=Path)
    parser.add_argument("--backup-dir", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--describe", metavar="REFERENCE_PATH")
    parser.add_argument("--config", type=Path, default=common.DEFAULT_CONFIG)
    args = parser.parse_args()
    if args.describe:
        try:
            structure, connections, _ = load_backup(args.backup_dir)
            print(json.dumps({"ok": True, **describe(structure, connections, args.describe)}, indent=2, ensure_ascii=False))
            return 0
        except ValueError as exc:
            print(json.dumps({"ok": False, "errors": [str(exc)]}, indent=2, ensure_ascii=False))
            return 1
    if not (args.batch and args.output):
        parser.error("--batch and --output are required unless --describe is given")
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

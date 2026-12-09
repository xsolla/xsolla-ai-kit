#!/usr/bin/env python3
"""Read the planned pages back from the site and compare each with its reference page. Reads only.

A page passes when it has the reference's blocks at the same versions, the same field-to-output
bindings to a connection with the reference's provider and input, the same static values except
the plan's overrides, its own data connection, the planned paths connection and canonical URL, the
SEO its method calls for, and is not published.

    python3 -I verify_pages.py --plan <run>/plan.json --backup-dir <run>/backup [--render]

SEO comes from `get-page-seo`, which resolves title, description and ogImage out of the page and
the site localization. `--render` adds one render of each static page; what it can show is in
`render_smoke`. Both limits are named in the output, under `seo_unverified` and `render_skipped`.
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


source = common.connection_source


def seo_text(field: object) -> dict:
    """{locale: ("bound", output) or ("text", value)} of a resolved SEO field.

    A binding keeps its output key and drops its connection id, because a copy's SEO is bound to
    the copy's own connection while the reference's is bound to the reference's.
    """
    translations = field.get("translations") if isinstance(field, dict) else None
    if not isinstance(translations, dict):
        return {}
    return {locale: (("bound", bound[1]) if (bound := common.binding(text)) else ("text", text))
            for locale, text in translations.items()}


def differing_locales(mine: dict, theirs: dict, show: int = 3) -> str:
    """Which locales of one SEO field differ, named. A real page carries dozens, so only a few are
    spelled out and the rest are counted."""
    locales = sorted(set(mine) | set(theirs))
    differ = [locale for locale in locales if mine.get(locale) != theirs.get(locale)]
    named = "; ".join(f"{locale} is {mine.get(locale)}, not {theirs.get(locale)}" for locale in differ[:show])
    rest = f", and {len(differ) - show} more" if len(differ) > show else ""
    return f"differs from the reference in {len(differ)} of {len(locales)} locales: {named}{rest}"


def seo_unverified(plan_page: dict) -> list[str]:
    """The SEO bindings of a row that nothing reads back: get-page-seo resolves three fields only."""
    return [f"{plan_page['path']}: the seo binding of {field} is written and not read back; "
            "get-page-seo returns title, description and ogImage only"
            for field in plan_page.get("seo", {}) if field not in common.SEO_READABLE_FIELDS]


def seo_problems(plan_page: dict, slug: str, page: dict, reference: dict, own: str,
                 review: list | None = None) -> list[str]:
    """The page's SEO against its plan: the canonical URL, and the bindings a scratch row asked for.

    A duplicate's own SEO is never written by a row, so comparing it with the reference's cannot
    fail the page: equal means "nobody has touched it yet", which for a page copied from another
    provider's page is SEO that still names that provider. That goes to `review` for a person to
    read, and a later correction in the Editor must not turn into a failing check.
    """
    try:
        seo = common.get_page_seo(slug, str(page["_id"]))
    except common.CliError as exc:
        return [f"the page's SEO was not read: {exc}"]
    problems = []
    if seo.get("canonicalUrl") != plan_page["canonical"]:
        problems.append(f"the canonical URL is {seo.get('canonicalUrl')!r}")
    if plan_page["method"] == "scratch":
        for field, key in plan_page.get("seo", {}).items():
            if field not in common.SEO_READABLE_FIELDS:
                continue
            written = (seo.get(field) or {}).get("translations", {}).get(common.DEFAULT_LOCALE)
            wanted = f"{common.VC_PREFIX}{own}:{key}"
            if written != wanted:
                problems.append(f"seo {field} for {common.DEFAULT_LOCALE} is {written!r}, not {wanted!r}")
        return problems
    if review is None:
        return problems
    try:
        reference_seo = common.get_page_seo(slug, str(reference["_id"]))
    except common.CliError as exc:
        review.append(f"{plan_page['path']}: the reference's SEO was not read, so nothing compared "
                      f"the copy's with it: {exc}")
        return problems
    changed = [f"{field} {differing_locales(mine, theirs)}" for field in common.SEO_READABLE_FIELDS
               if (mine := seo_text(seo.get(field))) != (theirs := seo_text(reference_seo.get(field)))]
    if changed:
        review.append(f"{plan_page['path']}: the SEO already differs from the reference's — "
                      + "; ".join(changed))
    else:
        review.append(f"{plan_page['path']}: the SEO is unchanged from {plan_page['reference']}. "
                      "Nothing wrote it, so read it: a page copied from another provider's page "
                      "keeps that provider's title and description.")
    return problems


def render_smoke(plan_page: dict, slug: str, page: dict) -> list[str]:
    """Render the page once and say whether anything came out. A dynamic page is skipped.

    The preview URL takes the page's path as it is, so a dynamic page would be asked for at
    "/payment/acme/:slug", which is not a game. See `render_skipped`.
    """
    if plan_page["kind"] == "dynamic":
        return []
    try:
        answer = common.render_page(slug, str(page["_id"]))
    except common.CliError as exc:
        return [f"the page did not render: {exc}"]
    if not answer.get("classCount"):
        return [f"the page rendered no element at all at {answer.get('previewUrl')}"]
    return []


def render_skipped(plan_page: dict) -> list[str]:
    return [f"{plan_page['path']}: a dynamic page is not rendered; the preview takes the path as it "
            "is, so ':slug' is not a game"] if plan_page["kind"] == "dynamic" else []


def render_available() -> bool:
    """Whether the CLI has the render command at all. A CLI that lacks it is not a page problem."""
    command = ("shopbuilder", "get-rendered-block-html")
    return common.has_command(common.execute_help(command), command)


def verify_page(plan_page: dict, structure: dict, connections: dict, backup_structure: dict,
                backup_connections: dict, render: bool = False, review: list | None = None) -> list[str]:
    """The exact differences between a page on the site and what the plan promised. Empty = pass."""
    page = common.find_page(structure, plan_page["path"])
    if not page:
        return ["the page is not on the site"]
    reference = common.find_page(backup_structure, plan_page["reference"])
    slug = str(structure.get("domain"))
    problems = []
    usage = f"page:{page.get('_id')}"
    if page.get("name") != plan_page["name"]:
        problems.append(f"the name is {page.get('name')!r}")
    if ("dynamic" if common.is_dynamic(page) else "static") != plan_page["kind"]:
        problems.append(f"the page is not {plan_page['kind']}")
    if (page.get("metadata") or {}).get("publishedAt"):
        problems.append("the page is published")
    problems += seo_problems(plan_page, slug, page, reference, str(page.get("dataConnectionId")), review)
    if render:
        problems += render_smoke(plan_page, slug, page)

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


def verify_plan(plan: dict, structure: dict, connections: dict, backup_structure: dict,
                backup_connections: dict, render: bool = False, review: list | None = None) -> dict:
    return {page["path"]: verify_page(page, structure, connections, backup_structure,
                                      backup_connections, render, review) or "pass"
            for page in plan["pages"]}


def not_checked(plan: dict, render: bool, can_render: bool = True) -> dict:
    """What a pass does not cover, named rather than left out."""
    report = {"seo_unverified": [item for page in plan["pages"] for item in seo_unverified(page)]}
    if not render:
        report["render_skipped"] = ["--render was not given; no page was rendered"]
    elif not can_render:
        report["render_skipped"] = ["the CLI has no get-rendered-block-html, so no page was "
                                    "rendered; that is the CLI, not the pages"]
    else:
        report["render_skipped"] = [item for page in plan["pages"] for item in render_skipped(page)]
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--backup-dir", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=common.DEFAULT_CONFIG)
    parser.add_argument("--render", action="store_true",
                        help="also render each static page once and check that it renders at all")
    args = parser.parse_args()
    try:
        config = common.load_config(args.config)
        plan = common.load_json(args.plan, "plan")
        backup_structure, backup_connections, _ = load_backup(args.backup_dir)
        structure, connections = common.read_site(config["site_slug"])
        common.check_target(structure, config, for_write=False)
        can_render = args.render and render_available()
        review: list = []
        result = verify_plan(plan, structure, connections, backup_structure, backup_connections,
                             can_render, review)
    except (ValueError, KeyError, common.CliError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    passed = all(value == "pass" for value in result.values())
    print(json.dumps({"ok": passed, "pages": result, "seo_review": review,
                      **not_checked(plan, args.render, can_render)}, indent=2, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Apply a confirmed Shop Builder plan without publishing the landing."""

from __future__ import annotations

import argparse
import copy
import hashlib
import html
import json
import re
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

sys.dont_write_bytecode = True  # keep the installed skill folder clean

# `python3 -I` (isolated mode) does not put the script's own folder on sys.path, so
# the sibling imports below would fail. Add it explicitly.
SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import cli_environment
from preflight import LAYOUT_SKIPPED, cli_can_create_layout
from render_plan import (
    COMMON_LAYOUT,
    CUSTOM_CODE_WARNING,
    STOPPED_PARTWAY,
    approval_changes,
    build_plan,
    common_layout_id,
    created_block_ids,
    effective_module,
    load_approved_plan,
    load_run_report,
    logical_module,
    new_page_type,
    page_path,
    preferred_blocks,
    require_header_source,
    structure_data,
    structure_hash,
)
from redesigned_blocks import (
    has_twin,
    is_redesigned,
    store_problem,
    store_section_patches,
    store_sections,
)
from validate_shop_brief import VERIFIED_BLOCK_MODULES, load_brief, validate
from block_ops import (
    BLOCK_VALUES_ROOT,
    QUESTS_DEV_NAME,
    QUESTS_MODULE,
    QUESTS_VERSION,
    QUESTS_VERSION_RE,
    card_text_ref,
    find_block,
    has_leaf,
    has_object,
    quests_host,
)
from verify_structure import verify_block_operations

BACKUP_FILE_NAMES = {
    "config.json",
    "websites.json",
    "landing.json",
    "structure.json",
    "localization.json",
    "assets.json",
    "versions.json",
}
SESSION_BOOTSTRAP_RETRY_DELAYS = (5, 10, 20)
LOGIN_SETTLE_SECONDS = 2
LOGIN_TIMEOUT_SECONDS = 45
LOGIN_RETRY_DELAY_SECONDS = 5
# `xsolla` exits with 10 when the API answers HTTP 401 or 403.
CLI_EXIT_AUTH = 10
AUTH_FAILURE_MARKERS = ("authentication required",)
# The CLI starts a Publisher session before it sends the request, so a command that
# fails there made no change. It is retried with backoff and never starts a login.
BOOTSTRAP_FAILURE_MARKERS = (
    "publisher session bootstrap",
    "auto-bootstrapping publisher session",
)
BOOTSTRAP_STOPPED = (
    ". The Publisher session did not start after "
    f"{len(SESSION_BOOTSTRAP_RETRY_DELAYS)} retries, and no login was started. The "
    "failed command made no change, so it is safe to rerun. The user runs "
    "`xsolla auth login` in their own terminal first—never copy a browser PA token"
)
# A run logs in at most once, and only after the CLI reports an auth failure.
# `context` is the merchant, project and sandbox setting that main() verified;
# `xsolla auth login` can write token claims into the CLI config, so it is
# re-checked after the login.
RUN_AUTH: dict = {"logged_in": False, "context": None}
# The first two words of every command run_json started, in order.
RUN_COMMANDS: list[tuple[str, ...]] = []
# The run's progress once its writes began: pages and blocks it created, recorded as
# each is created, so a run that stops partway reports them and a rerun under the same
# yes knows they are this assembly's.
RUN_PROGRESS: dict = {}


def note_created(path: str | None = None, block_ids: object = ()) -> None:
    if not RUN_PROGRESS:
        return
    RUN_PROGRESS["created_block_ids"].update(
        block_id for block_id in block_ids if isinstance(block_id, str)
    )
    if path is not None and path not in RUN_PROGRESS["created_pages"]:
        RUN_PROGRESS["created_pages"].append(path)


# `xsolla auth login` opens a browser and waits for it; run from an agent's shell it
# often doesn't complete. The user then signs in from their own terminal.
OWN_TERMINAL_LOGIN = (
    "; ask the user to run `xsolla auth login` in their own terminal and finish the "
    "sign-in in the browser it opens, then rerun"
)


def refresh_supported_login() -> None:
    for attempt in range(2):
        try:
            # Login messages go to stderr so stdout stays the JSON report.
            result = subprocess.run(
                cli_environment.command("auth", "login"),
                check=False,
                stdout=sys.stderr,
                timeout=LOGIN_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            if attempt == 0:
                time.sleep(LOGIN_RETRY_DELAY_SECONDS)
                continue
            raise RuntimeError(
                "supported Publisher login refresh timed out" + OWN_TERMINAL_LOGIN
            ) from None
        if result.returncode == 0:
            time.sleep(LOGIN_SETTLE_SECONDS)
            return
        if attempt == 0:
            time.sleep(LOGIN_RETRY_DELAY_SECONDS)
    raise RuntimeError("supported Publisher login refresh failed" + OWN_TERMINAL_LOGIN)


def auth_failure(returncode: int, detail: str) -> bool:
    """Return whether a CLI failure is one that a fresh supported login can fix."""
    if "HTTP 429" in detail:
        return False
    return returncode == CLI_EXIT_AUTH or any(
        marker in detail for marker in AUTH_FAILURE_MARKERS
    )


def cli_context(config: object) -> dict:
    value = data(config)
    if not isinstance(value, dict):
        raise RuntimeError("xsolla config list returned an unexpected shape")
    return {
        "merchant_id": value.get("merchant_id"),
        "project_id": value.get("project_id"),
        "sandbox": value.get("sandbox") is True,
    }


def login_once(detail: str) -> None:
    if RUN_AUTH["logged_in"]:
        raise RuntimeError(
            "authentication still fails after this run's one `xsolla auth login`. "
            "The failed command made no change, so it is safe to rerun. The user "
            "runs `xsolla auth login` in their own terminal first. CLI error: "
            + detail
        )
    approved = RUN_AUTH["context"]
    if approved is None:
        raise RuntimeError(
            "authentication failed before the CLI context was verified: " + detail
        )
    RUN_AUTH["logged_in"] = True
    try:
        refresh_supported_login()
    except RuntimeError as exc:
        raise RuntimeError(f"{exc}. CLI error: {detail}") from None
    current = cli_context(run_json("config", "list"))
    changed = [
        f"{key} {approved[key]!r} -> {current[key]!r}"
        for key in approved
        if current[key] != approved[key]
    ]
    if changed:
        raise RuntimeError(
            "CLI context changed after `xsolla auth login` ("
            + ", ".join(changed)
            + "). The command was not retried and made no change, so it is safe to "
            "rerun: check .xsolla.json in the working directory, then run preflight "
            "again"
        )


def read_only(command: tuple[str, ...]) -> bool:
    """Return whether an `xsolla` command only reads: `config list`, `get-*`, `list-*`."""
    return command == ("config", "list") or command[-1].startswith(("get-", "list-"))


def run_json(*args: str) -> object:
    if any(arg == "--force" or arg.startswith("--force=") for arg in args):
        raise RuntimeError("--force is prohibited in Shop Builder assembly")
    command = cli_environment.command(*args, "--json")
    RUN_COMMANDS.append(args[:2])
    bootstrap_attempt = 0
    while True:
        # The CLI writes UTF-8; without an explicit encoding Windows decodes with
        # the ANSI code page and loses the output.
        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", check=False
        )
        if not result.returncode:
            break
        detail = (
            (result.stderr or "").strip()
            or (result.stdout or "").strip()
            or f"exit code {result.returncode}"
        )
        if any(marker in detail for marker in BOOTSTRAP_FAILURE_MARKERS):
            if bootstrap_attempt < len(SESSION_BOOTSTRAP_RETRY_DELAYS):
                time.sleep(SESSION_BOOTSTRAP_RETRY_DELAYS[bootstrap_attempt])
                bootstrap_attempt += 1
                continue
            raise RuntimeError(f"{' '.join(args)} failed: {detail}" + BOOTSTRAP_STOPPED)
        if auth_failure(result.returncode, detail):
            login_once(detail)
            continue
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


def website_exists(value: object, slug: str) -> bool:
    payload = data(value)
    if isinstance(payload, dict):
        payload = payload.get("items", payload.get("landings", payload))
    if isinstance(payload, list):
        return any(
            isinstance(item, dict)
            and (item.get("domain") == slug or item.get("slug") == slug)
            for item in payload
        )
    text = json.dumps(payload, sort_keys=True)
    return f'"{slug}"' in text


def structure(slug: str) -> dict:
    value = data(run_json("shopbuilder", "get-structure", "--slug", slug))
    if not isinstance(value, dict) or not isinstance(value.get("pages"), list):
        raise RuntimeError("get-structure returned an unexpected shape")
    return value


def site_localization(slug: str, site: dict) -> object:
    """`get-localization` of `common` and every page of ``site`` (its `get-structure`)."""
    return cli_environment.read_localization(run_json, slug, site)


PUBLISHED_SITE = (
    "the target site is published. Nothing was written. Assembly writes only to an "
    "unpublished site: build on another slug, or unpublish this one in Publisher Account "
    "first"
)


def is_published(site: object) -> bool:
    """The site's own published state, as get-structure reports it."""
    return isinstance(site, dict) and site.get("published") not in (None, False)


def refuse_published(site: object) -> None:
    """Stop before any write to a site that is live."""
    if is_published(site):
        raise RuntimeError(PUBLISHED_SITE)


def site_block_module(slug: str, block_id: str) -> object:
    block = data(
        run_json("shopbuilder", "get-block", "--slug", slug, "--block-id", block_id)
    )
    return block.get("module") if isinstance(block, dict) else None


def ensure_common_layout(slug: str) -> str | None:
    """Attach the site layout after pages so template headers/footers survive.

    Returns None when the site has no layout and the CLI's create-block refuses the
    module (`list-block-modules` lists it under ``cannotCreate``): the step is
    skipped and the site is built without it.
    """

    def module_of(block_id: str) -> object:
        return site_block_module(slug, block_id)

    current = structure(slug)
    layout_id = common_layout_id(current, module_of)
    if layout_id is not None:
        return layout_id
    if not cli_can_create_layout(run_json):
        print(LAYOUT_SKIPPED, file=sys.stderr)
        return None
    # create-block places a block through a page, so the layout needs one to exist.
    page_id = next(
        (
            page.get("_id")
            for page in current["pages"]
            if isinstance(page, dict) and isinstance(page.get("_id"), str)
        ),
        None,
    )
    if page_id is None:
        raise RuntimeError("the common layout needs a page, and the site has none")
    run_json(
        "shopbuilder",
        "create-block",
        "--slug",
        slug,
        "--page-id",
        page_id,
        "--module",
        COMMON_LAYOUT,
    )
    # Read it back by module: the command's answer has no documented shape.
    layout_id = common_layout_id(structure(slug), module_of)
    if layout_id is None:
        raise RuntimeError("created common layout is missing from the saved structure")
    return layout_id


def page_for_path(value: dict, path: str) -> dict | None:
    for page in value["pages"]:
        if page_path(page) == path:
            return page
    return None


def page_block_ids(value: dict, paths: list[str]) -> dict[str, list[str]]:
    """Return the block IDs on each page path, for the run report."""
    result = {}
    for path in paths:
        page = page_for_path(value, path) or {}
        result[path] = [
            block["_id"]
            for block in page.get("blocks", [])
            if isinstance(block, dict) and isinstance(block.get("_id"), str)
        ]
    return result


def validate_run_report_context(report: dict | None, expected: dict) -> None:
    """Reject a report whose recorded project context conflicts with this brief."""
    if report is None or "context" not in report:
        return
    context = report["context"]
    if not isinstance(context, dict):
        raise RuntimeError("the run report has an invalid CLI context")
    for key in ("merchant_id", "project_id"):
        if key in context and context[key] != expected[key]:
            raise RuntimeError(
                f"the run report {key} does not match the shop brief. "
                "Nothing was written; show the developer the current plan and ask again"
            )
    if "sandbox" in context and context["sandbox"] is not False:
        raise RuntimeError(
            "the run report was created with CLI sandbox enabled. "
            "Nothing was written; rerun preflight and review the current plan"
        )
    if "cli_environment" in context:
        environment = context["cli_environment"]
        if environment is not None and (
            not isinstance(environment, str) or not environment
        ):
            raise RuntimeError("the run report has an invalid selected CLI environment")


def check_cli_context(expected: dict, report: dict | None = None) -> dict:
    """Select the brief's sandbox-off CLI context and bind it to any run report."""
    selected = cli_environment.select(expected, run_json)
    config = selected["config"]
    RUN_AUTH["context"] = cli_context(config)
    if report is not None:
        report_context = report.get("context")
        if isinstance(report_context, dict) and "cli_environment" in report_context:
            if report_context["cli_environment"] != selected["environment"]:
                raise RuntimeError(
                    "the selected CLI environment differs from the earlier run report. "
                    "Nothing was written; rerun preflight and show the current plan"
                )
    return {
        "merchant_id": expected["merchant_id"],
        "project_id": expected["project_id"],
        "sandbox": False,
        "cli_environment": selected["environment"],
    }


def editor_url(merchant_id: object, project_id: object, slug: object) -> str:
    """Build an editor link only from verified positive IDs and a safe site slug."""
    slug_pattern = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    if (
        isinstance(merchant_id, bool)
        or not isinstance(merchant_id, int)
        or merchant_id <= 0
        or isinstance(project_id, bool)
        or not isinstance(project_id, int)
        or project_id <= 0
        or not isinstance(slug, str)
        or not slug_pattern.fullmatch(slug)
    ):
        raise ValueError("editor link requires positive verified IDs and a safe site slug")
    return (
        f"https://publisher.xsolla.com/{merchant_id}/projects/{project_id}/"
        f"site-builder/{slug}/editor"
    )


def check_approval(
    args: argparse.Namespace, plan: dict, approved: dict, report: dict | None
) -> None:
    """Stop unless the developer's yes to the approved plan covers this run's plan.

    The confirmation ID must be the approved plan's, and a run report must come from a
    run under that same approval. A different current plan, such as a new site's second
    run, is covered only when ``approval_changes`` finds nothing.
    """
    if args.confirmation_id != approved["confirmation_id"]:
        raise RuntimeError("confirmation ID does not match the approved plan")
    if report is not None and report.get("approved_confirmation_id") != approved[
        "confirmation_id"
    ]:
        raise RuntimeError(
            "the run report belongs to another approval than the approved plan. "
            "Nothing was written. Show the developer the current plan and ask again"
        )
    if plan["confirmation_id"] == approved["confirmation_id"]:
        return
    if report is None:
        raise RuntimeError(
            "the current plan isn't the approved one; pass the earlier run's report "
            "with --run-report, or show the developer the new plan and ask again"
        )
    changes = approval_changes(approved, plan, report)
    if changes:
        raise RuntimeError(
            "the developer's yes doesn't cover the current plan: "
            + "; ".join(changes)
            + ". Nothing was written. Show these changes and ask again"
        )


def check_approval_identity(
    args: argparse.Namespace, approved: dict, report: dict | None
) -> None:
    """Check the developer's approval token before running preflight or any CLI read."""
    if args.confirmation_id != approved["confirmation_id"]:
        raise RuntimeError("confirmation ID does not match the approved plan")
    if report is not None and report.get("approved_confirmation_id") != approved[
        "confirmation_id"
    ]:
        raise RuntimeError(
            "the run report belongs to another approval than the approved plan. "
            "Nothing was written. Show the developer the current plan and ask again"
        )


def verified_backup(path: Path, expected: dict, slug: str) -> bool:
    manifest_path = path / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (
            manifest.get("slug") != slug
            or manifest.get("merchant_id") != expected["merchant_id"]
            or manifest.get("project_id") != expected["project_id"]
            or manifest.get("read_only") is not True
        ):
            return False
        files = manifest.get("files")
        digests = manifest.get("sha256")
        if (
            not isinstance(files, list)
            or not files
            or any(
                not isinstance(name, str) or Path(name).name != name for name in files
            )
            or len(files) != len(set(files))
            or set(files) != BACKUP_FILE_NAMES
            or not isinstance(digests, dict)
            or set(files) != set(digests)
        ):
            return False
        for name in files:
            digest = digests[name]
            if not isinstance(digest, str):
                return False
            file_path = path / name
            if hashlib.sha256(file_path.read_bytes()).hexdigest() != digest:
                return False
        return True
    except (OSError, TypeError, json.JSONDecodeError):
        return False


def backup_structure(path: Path) -> object:
    try:
        value = json.loads((path / "structure.json").read_text(encoding="utf-8"))
        return structure_data(value)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"cannot read backup structure: {exc}") from exc


OPS_APPLY_SUPPORTED = {
    "block_add",
    "block_values",
    "block_reset",
    "block_move",
    "block_duplicate",
    "block_visibility",
    "block_seed_texts",
    "block_localization",
    "block_card_text",
}
CDN_TIMEOUT_SECONDS = 20


class ApplyContext:
    """What one run of block operations needs: the target and the ids it created.

    ``refs`` maps "op:N" to the id of the block an add op created and "dup:N" to the
    id of a duplicate's copy.
    """

    def __init__(self, slug: str, landing_id: str, refs: dict | None = None) -> None:
        self.slug = slug
        self.landing_id = landing_id
        self.refs = refs if refs is not None else {}


def block_patch_payload(
    block_id: str, patches: list[dict], request_id: str = "r1"
) -> str:
    """Batch body for `update-block --data`: a map of requestId -> change (see --help)."""
    clean = [
        {key: value for key, value in patch.items() if key in ("op", "path", "value")}
        for patch in patches
    ]
    payload = {request_id: {"type": "block", "id": block_id, "patches": clean}}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def patch_block(
    landing_id: str, block_id: str, patches: list[dict], request_id: str = "r1"
) -> None:
    response = data(
        run_json(
            "shopbuilder",
            "update-block",
            "--landing-id",
            landing_id,
            "--data",
            block_patch_payload(block_id, patches, request_id),
        )
    )
    # The batch API answers 200 with `{"patches": []}` when it ignored every patch
    # (for example a leaf under a missing parent object). Never treat that as applied.
    if (
        patches
        and isinstance(response, dict)
        and isinstance(response.get("patches"), list)
        and not response["patches"]
    ):
        raise RuntimeError(
            f"update-block on {block_id} was accepted but applied no patch: "
            + ", ".join("/".join(str(part) for part in patch["path"]) for patch in patches)
        )


def set_block_hidden(
    block_id: str, hidden: bool, *, landing_id: str, request_id: str = "r1"
) -> None:
    """Hide or show a block. Shared by block operations and Custom code hiding."""
    patch_block(
        landing_id,
        block_id,
        [{"op": "replace", "path": ["hidden"], "value": hidden}],
        request_id,
    )


def fetch_quests_defaults(version: str) -> dict:
    """Read the public default-data.json the CDN serves for a Quests block version."""
    url = quests_host(version) + "default-data.json"
    try:
        with urllib.request.urlopen(url, timeout=CDN_TIMEOUT_SECONDS) as response:
            value = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"cannot read the Quests block defaults at {url}: {exc}") from exc
    resources = value.get("resources") if isinstance(value, dict) else None
    if (
        not isinstance(value, dict)
        or not isinstance(value.get("defaultData"), dict)
        or not isinstance(resources, dict)
        or not isinstance(resources.get("localizedValues"), dict)
    ):
        raise RuntimeError(f"unexpected default-data.json shape at {url}")
    return value


def current_block(ctx: ApplyContext, block_id: str) -> tuple[dict, int, dict]:
    found = find_block(structure(ctx.slug), block_id)
    if found is None:
        raise RuntimeError(f"block {block_id} is no longer on the site")
    return found


def item_block_id(item: dict, ctx: ApplyContext) -> str:
    if item.get("block_id"):
        return item["block_id"]
    ref = item.get("block_ref")
    if ref not in ctx.refs:
        raise RuntimeError(f"no block was created for {ref}")
    return ctx.refs[ref]


def move_to(ctx: ApplyContext, page_id: str, block_id: str, index: int) -> None:
    position = current_block(ctx, block_id)[1]
    if position != index:
        run_json(
            "shopbuilder",
            "move-block",
            "--landing-id",
            ctx.landing_id,
            "--page-id",
            page_id,
            "--source",
            str(position),
            "--destination",
            str(index),
        )


def new_block_on_page(ctx: ApplyContext, page_id: str, before: set) -> dict:
    page = page_for_id(structure(ctx.slug), page_id)
    created = [block for block in page.get("blocks", []) if block.get("_id") not in before]
    if len(created) != 1:
        raise RuntimeError(
            f"expected one new block on page {page_id}, found {len(created)}"
        )
    return created[0]


def block_ids_on_page(ctx: ApplyContext, page_id: str) -> set:
    return {
        block.get("_id") for block in page_for_id(structure(ctx.slug), page_id)["blocks"]
    }


def quests_block_values(default_data: dict) -> dict:
    """The CDN defaults for a new block, without the Xsolla Pages game list.

    `visibleGameSlugs` ships with an Xsolla demo game; an empty list shows the block on
    every page, which is what a publisher's new block needs.
    """
    values = dict(default_data)
    if "visibleGameSlugs" in values:
        values["visibleGameSlugs"] = []
    return values


def add_quests_block(item: dict, ctx: ApplyContext) -> dict:
    """federated_patch: bare `federated` wrapper, then one update-block retarget."""
    page_id = item["page_id"]
    version = item.get("version") or QUESTS_VERSION
    # Read the CDN first so a network failure cannot leave an empty wrapper behind.
    defaults = fetch_quests_defaults(version)
    before = block_ids_on_page(ctx, page_id)
    command = [
        "shopbuilder",
        "add-block",
        "--landing-id",
        ctx.landing_id,
        "--page-id",
        page_id,
        "--block",
        "federated",
    ]
    # The CLI drops `--index 0`, and the API then places the block first.
    if item["index"] > 0:
        command += ["--index", str(item["index"])]
    try:
        run_json(*command)
        block_id = new_block_on_page(ctx, page_id, before)["_id"]
        ctx.refs[item["block_ref"]] = block_id
        patch_block(
            ctx.landing_id,
            block_id,
            [
                {"op": "replace", "path": ["values", "host"], "value": quests_host(version)},
                {"op": "replace", "path": ["values", "blockId"], "value": QUESTS_MODULE},
                {"op": "replace", "path": ["values", "version"], "value": version},
                {"op": "replace", "path": ["values", "useAsNativeBlock"], "value": False},
                {
                    "op": "replace",
                    "path": ["values", "internalBlockValues"],
                    "value": quests_block_values(defaults["defaultData"]),
                },
                {
                    "op": "replace",
                    "path": ["values", "resources", "localizedValues"],
                    "value": defaults["resources"]["localizedValues"],
                },
            ],
        )
        # A separate change keeps a rejected label from undoing the retarget.
        patch_block(
            ctx.landing_id,
            block_id,
            [{"op": "add", "path": ["devName"], "value": QUESTS_DEV_NAME}],
            request_id="r2",
        )
        move_to(ctx, page_id, block_id, item["index"])
        values = current_block(ctx, block_id)[2].get("values") or {}
        if values.get("blockId") != QUESTS_MODULE or values.get("version") != version:
            raise RuntimeError("the new block was not retargeted to the Quests module")
    except Exception as exc:
        # Report every block this add left on the page, not only the one we resolved:
        # an auth-retried add-block that already applied can leave two wrappers. No
        # script deletes a block, so a bare wrapper is removed in the editor.
        try:
            leftover = sorted(block_ids_on_page(ctx, page_id) - before)
        except Exception:  # noqa: BLE001 - the original error matters more
            leftover = []
        if leftover:
            ctx.refs.setdefault(item["block_ref"], leftover[0])
        raise RuntimeError(
            f"{exc}. New block(s) left on page {page_id}: "
            f"{', '.join(leftover) or 'unknown, re-read the page'}. Remove any bare "
            "federated wrapper (empty blockId) in the Site Builder editor before "
            "retrying"
        ) from exc
    seed_default_texts(ctx, block_id, page_id, defaults)
    return {"block_id": block_id}


def default_texts(block: dict, defaults: dict) -> dict[str, dict[str, str]]:
    """Default text per locale for every `translations.<key>` of a new block.

    Shop Builder turns each CDN inline descriptor into an `L:` id but saves no text for
    it, so the block's headings, statuses and buttons render empty until these are
    written. Returns ``{text_id: {locale: text}}``.
    """
    translations = (
        ((block.get("values") or {}).get("internalBlockValues") or {}).get("translations") or {}
    )
    descriptors = (defaults.get("resources") or {}).get("localizedValues") or {}
    texts: dict[str, dict[str, str]] = {}
    for key, short in translations.items():
        descriptor = (descriptors.get(short) or {}).get("texts") or {}
        strings = descriptor.get("localizedString") or {}
        by_locale = {
            locale: text for locale, text in strings.items() if isinstance(text, str) and text
        }
        if by_locale:
            texts[text_localization_id(block, key)] = by_locale
    return texts


def seed_default_texts(ctx: ApplyContext, block_id: str, page_id: str, defaults: dict) -> None:
    """Write the new block's default texts into the site localization, then read them back."""
    current = structure(ctx.slug)
    found = find_block(current, block_id)
    if found is None:
        raise RuntimeError(f"block {block_id} is no longer on the site")
    texts = default_texts(found[2], defaults)
    languages = current.get("languages") or []
    locales = sorted({locale for by_locale in texts.values() for locale in by_locale} & set(languages))
    if texts and not locales:
        raise RuntimeError(
            f"new block {block_id}: its default texts are in "
            f"{sorted({l for b in texts.values() for l in b})}, none enabled on {ctx.slug}"
        )
    localization = site_localization(ctx.slug, current)
    for locale in locales:
        per_scope: dict[str, dict] = {}
        for text_id, by_locale in texts.items():
            # Never overwrite a text that is already saved (a publisher's own edit).
            if locale in by_locale and not localized_text(data(localization), text_id, locale):
                scope = localization_scope(localization, text_id, page_id)
                per_scope.setdefault(scope, {})[text_id] = {"translation": by_locale[locale]}
        if not per_scope:
            continue
        payload = {"locale": locale, "perScopeValues": per_scope}
        run_json(
            "shopbuilder",
            "update-many-localization",
            "--slug",
            ctx.slug,
            "--data",
            json.dumps(payload, sort_keys=True, separators=(",", ":")),
        )
    saved = data(site_localization(ctx.slug, current))
    missing = sorted(
        text_id
        for text_id, by_locale in texts.items()
        for locale in locales
        if locale in by_locale and not localized_text(saved, text_id, locale)
    )
    if missing:
        raise RuntimeError(
            f"block {block_id}: {len(missing)} default texts did not save "
            f"(first: {missing[0]}); its buttons and statuses would render empty. "
            f"The block was added but its settings were not: finish it with one plan holding "
            f'{{"op": "seed_texts", "block_id": "{block_id}"}} and an update of block '
            f"{block_id} with the add's values and translations; never add the block again"
        )


def localized_text(localization: object, text_id: str, locale: str) -> str:
    """Saved text for ``text_id`` in ``locale``, or '' when there is none."""
    value = localization if isinstance(localization, dict) else {}
    namespaces = [value.get("common") or {}, *(value.get("pages") or {}).values()]
    for namespace in namespaces:
        entry = (namespace.get("texts") or {}).get(text_id)
        if isinstance(entry, dict):
            text = (entry.get("translations") or {}).get(locale)
            return text if isinstance(text, str) else ""
    return ""


def apply_values(item: dict, ctx: ApplyContext) -> dict:
    block_id = item_block_id(item, ctx)
    block = current_block(ctx, block_id)[2]
    internal = (block.get("values") or {}).get("internalBlockValues")
    # An `add` of {} over an existing object would wipe it, so create only absent parents.
    missing = [
        parent
        for parent in item["create_parents"]
        if not has_object(internal, tuple(parent["path"][len(BLOCK_VALUES_ROOT) :]))
    ]
    if missing:
        patch_block(ctx.landing_id, block_id, missing)
    patch_block(ctx.landing_id, block_id, item["patches"])
    return {"block_id": block_id}


def apply_reset(item: dict, ctx: ApplyContext) -> dict:
    block_id = item["block_id"]
    internal = (current_block(ctx, block_id)[2].get("values") or {}).get("internalBlockValues")
    patches = [
        patch
        for patch in item["patches"]
        if has_leaf(internal, tuple(patch["path"][len(BLOCK_VALUES_ROOT) :]))
    ]
    if patches:
        patch_block(ctx.landing_id, block_id, patches)
    return {"block_id": block_id}


def apply_move(item: dict, ctx: ApplyContext) -> dict:
    # The plan's source_index comes from the backup; the live index decides.
    move_to(ctx, item["page_id"], item["block_id"], item["index"])
    return {"block_id": item["block_id"]}


def apply_duplicate(item: dict, ctx: ApplyContext) -> dict:
    page_id = item["page_id"]
    block_id = item["block_id"]
    current_block(ctx, block_id)
    before = block_ids_on_page(ctx, page_id)
    command = [
        "shopbuilder",
        "duplicate-block",
        "--landing-id",
        ctx.landing_id,
        "--page-id",
        page_id,
        "--blockid",
        block_id,
    ]
    if item["index"] > 0:
        command += ["--index", str(item["index"])]
    run_json(*command)
    copy_id = new_block_on_page(ctx, page_id, before)["_id"]
    ctx.refs[f"dup:{item['op_index']}"] = copy_id
    move_to(ctx, page_id, copy_id, item["index"])
    return {"block_id": block_id, "copy_id": copy_id}


def text_localization_id(block: dict, key: str) -> str:
    """The `L:` id behind ``internalBlockValues.translations.<key>``.

    ``translations.<key>`` holds a block-local `L:` key; the block's
    ``resources.localizedValues`` entry for it names the localization id that
    `get-localization` and `update-many-localization` use.
    """
    values = block.get("values") or {}
    short = ((values.get("internalBlockValues") or {}).get("translations") or {}).get(key)
    texts = (((values.get("resources") or {}).get("localizedValues") or {}).get(short) or {}).get(
        "texts"
    )
    text_id = texts.get("id") if isinstance(texts, dict) else None
    if not isinstance(text_id, str) or not text_id.startswith("L:"):
        raise RuntimeError(f"block {block.get('_id')} has no localization id for {key}")
    return text_id


def localization_scope(localization: object, text_id: str, default_scope: str) -> str:
    """Namespace (page id or `common`) that holds ``text_id``."""
    value = data(localization)
    if isinstance(value, dict):
        for page_id, namespace in (value.get("pages") or {}).items():
            if text_id in (namespace.get("texts") or {}):
                return page_id
        if text_id in ((value.get("common") or {}).get("texts") or {}):
            return "common"
    return default_scope


def apply_localization(item: dict, ctx: ApplyContext) -> dict:
    block_id = item_block_id(item, ctx)
    current = structure(ctx.slug)
    found = find_block(current, block_id)
    if found is None:
        raise RuntimeError(f"block {block_id} is no longer on the site")
    page, _, block = found
    languages = current.get("languages") or []
    localization = site_localization(ctx.slug, current)
    for locale, texts in item["translations"].items():
        # Backstop: planning already rejects a locale the backup did not have.
        if locale not in languages:
            raise RuntimeError(f"locale {locale} is not enabled on {ctx.slug}")
        values = {}
        scope = None
        for key, text in texts.items():
            text_id = text_localization_id(block, key)
            text_scope = localization_scope(localization, text_id, page["_id"])
            if scope not in (None, text_scope):
                raise RuntimeError(f"{block_id} texts span more than one localization scope")
            scope = text_scope
            values[text_id] = {"translation": text}
        payload = {"locale": locale, "perScopeValues": {scope: values}}
        run_json(
            "shopbuilder",
            "update-many-localization",
            "--slug",
            ctx.slug,
            "--data",
            json.dumps(payload, sort_keys=True, separators=(",", ":")),
        )
    return {"block_id": block_id}


def apply_card_text(item: dict, ctx: ApplyContext) -> dict:
    """Write a card's new title/description into the editor text ref behind it.

    The ref (``overrides.<questId>.titleRef`` / ``descriptionRef``) wins over the plain
    field, so the same text goes to every site locale through the same
    `update-many-localization` shape the heading uses.
    """
    block_id = item["block_id"]
    current = structure(ctx.slug)
    found = find_block(current, block_id)
    if found is None:
        raise RuntimeError(f"block {block_id} is no longer on the site")
    page, _, block = found
    languages = current.get("languages") or []
    localization = site_localization(ctx.slug, current)
    per_scope: dict[str, dict] = {}
    for entry in item["texts"]:
        _, text_id = card_text_ref(block, entry["quest_id"], entry["field"])
        if text_id is None:
            raise RuntimeError(f"{block_id} {entry['ref_key']} has no localization id")
        scope = localization_scope(localization, text_id, page["_id"])
        per_scope.setdefault(scope, {})[text_id] = {"translation": entry["text"]}
    for locale in item["locales"]:
        if locale not in languages:
            raise RuntimeError(f"locale {locale} is not enabled on {ctx.slug}")
        payload = {"locale": locale, "perScopeValues": per_scope}
        run_json(
            "shopbuilder",
            "update-many-localization",
            "--slug",
            ctx.slug,
            "--data",
            json.dumps(payload, sort_keys=True, separators=(",", ":")),
        )
    return {"block_id": block_id}


def apply_block_operation(item: dict, ctx: ApplyContext) -> dict:
    """Run one confirmed plan item against the CLI and report what it touched."""
    kind = item["type"]
    if kind == "block_add":
        done = add_quests_block(item, ctx)
    elif kind == "block_values":
        done = apply_values(item, ctx)
    elif kind == "block_reset":
        done = apply_reset(item, ctx)
    elif kind == "block_move":
        done = apply_move(item, ctx)
    elif kind == "block_duplicate":
        done = apply_duplicate(item, ctx)
    elif kind == "block_seed_texts":
        page, _, block = current_block(ctx, item["block_id"])
        version = (block.get("values") or {}).get("version")
        if not isinstance(version, str) or not QUESTS_VERSION_RE.fullmatch(version):
            raise RuntimeError(
                f"block {item['block_id']} reports version {version!r}, which is not a "
                "Quests block version; its default texts were not fetched"
            )
        seed_default_texts(ctx, item["block_id"], page["_id"], fetch_quests_defaults(version))
        done = {"block_id": item["block_id"]}
    elif kind == "block_visibility":
        current_block(ctx, item["block_id"])
        set_block_hidden(item["block_id"], item["hidden"], landing_id=ctx.landing_id)
        done = {"block_id": item["block_id"]}
    elif kind == "block_localization":
        done = apply_localization(item, ctx)
    elif kind == "block_card_text":
        done = apply_card_text(item, ctx)
    else:
        raise RuntimeError(f"unknown block operation {kind}")
    return {"type": kind, "op_index": item["op_index"], **done}


_VERIFIED_CHECKS = {
    "block_add": [
        "Quests module and version",
        "devName",
        "default texts saved in at least one locale",
        "page order",
    ],
    "block_values": ["each leaf reads back equal"],
    "block_reset": ["each leaf removed"],
    "block_move": ["page order"],
    "block_duplicate": ["page order"],
    "block_visibility": ["hidden flag"],
    "block_localization": ["heading text per locale"],
    "block_card_text": ["card text per locale"],
    "block_seed_texts": ["default texts saved in at least one locale"],
}


def verification_summary(plan: dict, applied: list[dict]) -> list[dict]:
    """What the readback checked for each confirmed item, for comparison with the plan.

    Every other block on a touched page is also checked unchanged against its backup digest.
    """
    by_index = {item.get("op_index"): item for item in applied}
    summary = []
    for item in plan.get("block_operations") or []:
        entry = {
            "op_index": item["op_index"],
            "type": item["type"],
            "block_id": (by_index.get(item["op_index"]) or {}).get("block_id")
            or item.get("block_id"),
            "checked": list(_VERIFIED_CHECKS.get(item["type"], [])),
        }
        if item["type"] in ("block_values", "block_reset"):
            entry["keys"] = [patch["key"] for patch in item.get("patches") or []]
        summary.append(entry)
    return summary


def run_block_operations(
    slug: str, landing_id: str, plan: dict, refs: dict | None = None
) -> tuple[list[dict], dict]:
    """Apply, then verify. A failure becomes a partial-apply RuntimeError, unless the
    run is known to have stopped before its first write."""
    refs = refs if refs is not None else {}
    first_command = len(RUN_COMMANDS)
    try:
        applied = apply_block_operations(slug, landing_id, plan, refs)
        after = structure(slug)
        problems = verify_block_operations(
            plan,
            after,
            data(site_localization(slug, after)),
            refs,
        )
        if problems:
            raise RuntimeError("verification failed: " + "; ".join(problems))
    except Exception as exc:  # noqa: BLE001 - every failure may follow a write
        # Say that nothing was written only on proof: commands ran, and all were reads.
        started = RUN_COMMANDS[first_command:]
        if started and all(read_only(command) for command in started):
            raise RuntimeError(
                "block operations wrote nothing: the run stopped before its first "
                f"write, so the site is unchanged. Cause: {exc}"
            ) from exc
        # login_once says a rerun is safe because the failed command wrote nothing; in a
        # multi-step run earlier steps may have, so do not repeat that advice here.
        cause = str(exc).replace(
            "made no change, so it is safe to rerun",
            "made no change itself, but earlier steps of this run may have written",
        )
        raise RuntimeError(
            "block operations may be partly applied, so do not rerun this plan: "
            "back up again, inspect the site and re-render. Created blocks: "
            f"{refs or 'none'}. Cause: {cause}"
        ) from exc
    return applied, after


def apply_block_operations(
    slug: str, landing_id: str, plan: dict, refs: dict | None = None
) -> list[dict]:
    """Run only the confirmed block operation items; touch nothing else.

    ``refs`` receives the ids of blocks the run created, for verification.
    """
    items = plan["block_operations"]
    unsupported = sorted(
        {item["type"] for item in items if item["type"] not in OPS_APPLY_SUPPORTED}
    )
    if unsupported:
        raise RuntimeError(
            "plan contains block operations apply cannot run: " + ", ".join(unsupported)
        )
    expected = plan.get("current_state", {}).get("structure_sha256")
    if not isinstance(expected, str):
        raise RuntimeError(
            "plan has no current_state.structure_sha256; re-render it from a backup"
        )
    if structure_hash(structure(slug)) != expected:
        raise RuntimeError(
            "target structure changed after backup; back up, re-render, and reconfirm"
        )
    ctx = ApplyContext(slug, landing_id, refs)
    return [apply_block_operation(item, ctx) for item in items]


def page_for_id(value: dict, page_id: str) -> dict:
    for page in value["pages"]:
        if page.get("_id") == page_id:
            return page
    raise RuntimeError(f"page {page_id} is no longer on the site")


def run_preflight(brief_path: Path) -> None:
    # `-X utf8` makes the child write UTF-8 to the pipe; on Windows it would
    # otherwise write the ANSI code page.
    command = [
        sys.executable,
        "-X",
        "utf8",
        str(Path(__file__).with_name("preflight.py")),
        str(brief_path),
    ]
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode:
        raise RuntimeError(
            (result.stderr or "").strip()
            or (result.stdout or "").strip()
            or "preflight failed"
        )


def reconcile_page(slug: str, landing_id: str, page_plan: dict) -> dict:
    current = structure(slug)
    page = page_for_path(current, page_plan["path"])
    if page is None:
        raise RuntimeError(
            f"page {page_plan['path']} must be created in the page phase before reconciliation"
        )
    if not isinstance(page.get("_id"), str):
        raise RuntimeError(f"could not resolve page {page_plan['path']}")

    page_id = page["_id"]
    desired = page_plan["blocks"]
    # Only a module this run adds must have a verified contract. A block already on the
    # page, such as a template's own hero, is kept or moved as it is.
    on_page = {logical_module(block) for block in page.get("blocks", [])}
    unverified = sorted(set(desired) - VERIFIED_BLOCK_MODULES - on_page)
    if unverified:
        raise RuntimeError(
            "plan would add unverified block modules: " + ", ".join(unverified)
        )
    kept: set[str] = set()
    removals: list[dict] = []
    blocks = page.get("blocks", [])
    if not isinstance(blocks, list) or any(
        not isinstance(block, dict) for block in blocks
    ):
        raise RuntimeError("pages[].blocks must contain full block objects")
    preferred = preferred_blocks(blocks)
    for block in blocks:
        module = logical_module(block)
        if (
            module in desired
            and module not in kept
            and preferred.get(module, block.get("_id")) == block.get("_id")
        ):
            kept.add(module)
        else:
            removals.append(block)
    approved_removals = {
        removal["block_id"]: removal["module"]
        for removal in page_plan.get("removals", [])
    }
    unapproved = [
        block
        for block in removals
        if approved_removals.get(block.get("_id")) != effective_module(block)
    ]
    if unapproved:
        details = ", ".join(
            f"{effective_module(block)}:{block.get('_id')}" for block in unapproved
        )
        raise RuntimeError(
            "current page requires unconfirmed block removals; back up, re-render, "
            f"and reconfirm the plan ({details})"
        )
    current_modules = [logical_module(block) for block in blocks]
    if not removals and current_modules == desired:
        return {
            "path": page_plan["path"],
            "page_id": page_id,
            "blocks": current_modules,
            "removed_blocks": 0,
            "added_block_ids": [],
            "hidden_custom_code": [],
        }
    if removals:
        removal_ids = {block["_id"] for block in removals}
        removal_indexes = sorted(
            (
                index
                for index, block in enumerate(blocks)
                if block.get("_id") in removal_ids
            ),
            reverse=True,
        )
        removal_payload = {
            "removeBlocks": {
                "type": "page",
                "id": page_id,
                "patches": [
                    {"op": "remove", "path": ["blocks", index]}
                    for index in removal_indexes
                ],
            }
        }
        run_json(
            "shopbuilder",
            "update-block",
            "--landing-id",
            landing_id,
            "--data",
            json.dumps(removal_payload, sort_keys=True, separators=(",", ":")),
        )

    page = page_for_path(structure(slug), page_plan["path"])
    if page is None:
        raise RuntimeError(
            f"page disappeared during reconciliation: {page_plan['path']}"
        )
    existing = [logical_module(block) for block in page.get("blocks", [])]
    known_block_ids = {block.get("_id") for block in page.get("blocks", [])}
    redesigned_page = any(
        is_redesigned(effective_module(block)) for block in page.get("blocks", [])
    )
    for module in desired:
        if module not in existing:
            if redesigned_page and has_twin(module):
                # The plan leaves such a block out; a native one must not slip in.
                raise RuntimeError(
                    f"page {page_plan['path']} is made of Shop Builder's redesigned "
                    f"blocks and has no {module} block; render the plan again"
                )
            run_json(
                "shopbuilder",
                "add-block",
                "--landing-id",
                landing_id,
                "--page-id",
                page_id,
                "--block",
                module,
            )
            existing.append(module)
            added_page = page_for_path(structure(slug), page_plan["path"]) or {}
            note_created(
                block_ids=[
                    block.get("_id")
                    for block in added_page.get("blocks", [])
                    if isinstance(block, dict) and block.get("_id") not in known_block_ids
                ]
            )
    hidden_custom_code = (
        hide_added_custom_code(slug, landing_id, page_plan["path"], known_block_ids)
        if "html" in desired
        else []
    )

    for destination, module in enumerate(desired):
        page = page_for_path(structure(slug), page_plan["path"])
        if page is None:
            raise RuntimeError(f"page disappeared during ordering: {page_plan['path']}")
        modules = [logical_module(block) for block in page.get("blocks", [])]
        source = modules.index(module)
        if source != destination:
            run_json(
                "shopbuilder",
                "move-block",
                "--landing-id",
                landing_id,
                "--page-id",
                page_id,
                "--source",
                str(source),
                "--destination",
                str(destination),
            )

    final_page = page_for_path(structure(slug), page_plan["path"])
    if final_page is None:
        raise RuntimeError(f"could not read final page {page_plan['path']}")
    final_modules = [logical_module(block) for block in final_page.get("blocks", [])]
    if final_modules != desired:
        raise RuntimeError(
            f"block reconciliation failed for {page_plan['path']}: {final_modules}"
        )
    still_visible = [
        block.get("_id")
        for block in final_page.get("blocks", [])
        if block.get("_id") in hidden_custom_code and block.get("hidden") is not True
    ]
    if still_visible:
        raise RuntimeError(
            f"could not hide the new Custom code block on {page_plan['path']}: "
            + ", ".join(still_visible)
        )
    return {
        "path": page_plan["path"],
        "page_id": page_id,
        "blocks": final_modules,
        "removed_blocks": len(removals),
        "added_block_ids": [
            block.get("_id")
            for block in final_page.get("blocks", [])
            if block.get("_id") not in known_block_ids
        ],
        "hidden_custom_code": hidden_custom_code,
    }


def hide_added_custom_code(
    slug: str, landing_id: str, path: str, known_block_ids: set
) -> list[str]:
    """Hide each Custom code block this run added; `add-block` creates it visible.

    Blocks that were on the page before this run are left as the user set them.
    """
    page = page_for_path(structure(slug), path)
    if page is None:
        raise RuntimeError(f"page disappeared during reconciliation: {path}")
    hidden: list[str] = []
    for block in page.get("blocks", []):
        block_id = block.get("_id")
        if effective_module(block) != "html" or block_id in known_block_ids:
            continue
        if not isinstance(block_id, str):
            raise RuntimeError(f"new Custom code block on {path} has no _id")
        if block.get("hidden") is not True:
            run_json(
                "shopbuilder",
                "update-block",
                "--landing-id",
                landing_id,
                "--data",
                json.dumps(
                    {
                        "hideCustomCode": {
                            "type": "block",
                            "id": block_id,
                            "patches": [
                                {"op": "replace", "path": ["hidden"], "value": True}
                            ],
                        }
                    },
                    separators=(",", ":"),
                ),
            )
        hidden.append(block_id)
    return hidden


def add_missing_pages(slug: str, page_plans: list[dict]) -> list[str]:
    created: list[str] = []
    current = structure(slug)
    for page_plan in page_plans:
        if page_for_path(current, page_plan["path"]) is not None:
            continue
        command = [
            "shopbuilder",
            "add-page",
            "--slug",
            slug,
            "--name",
            page_plan["name"],
            "--path",
            page_plan["path"],
        ]
        features = current.get("features")
        page_type = new_page_type(
            isinstance(features, dict) and features.get("redesign") is True, page_plan
        )
        if page_type:
            command += ["--type", page_type]
        run_json(*command)
        created.append(page_plan["path"])
        current = structure(slug)
        page = page_for_path(current, page_plan["path"])
        if page is None:
            raise RuntimeError(f"could not resolve created page {page_plan['path']}")
        note_created(
            page_plan["path"],
            [block.get("_id") for block in page.get("blocks", []) if isinstance(block, dict)],
        )
    return created


def ensure_locales(slug: str, desired: list[str]) -> dict:
    current = structure(slug)
    languages = current.get("languages")
    if not isinstance(languages, list) or any(
        not isinstance(language, str) for language in languages
    ):
        raise RuntimeError("get-structure returned an invalid languages list")
    added: list[str] = []
    for locale in desired:
        if locale in languages:
            continue
        run_json("shopbuilder", "add-language", "--slug", slug, "--language", locale)
        added.append(locale)
        languages.append(locale)
    if not added:
        return {
            "requested": desired,
            "added": [],
            "preserved_extra": sorted(set(languages) - set(desired)),
        }
    refreshed = structure(slug)
    final_languages = refreshed.get("languages")
    if (
        not isinstance(final_languages, list)
        or any(not isinstance(language, str) for language in final_languages)
        or any(locale not in final_languages for locale in desired)
    ):
        raise RuntimeError("locale reconciliation did not produce every requested locale")
    return {
        "requested": desired,
        "added": added,
        "preserved_extra": sorted(set(final_languages) - set(desired)),
    }


REDESIGNED_HEADER = (
    "the header is one of Shop Builder's redesigned blocks, which assembly doesn't link "
    "yet; set its links in the Editor"
)
REDESIGNED_STORE_SKIPPED = (
    "The store on {path} wasn't linked to the catalog: {reason}. Set its sections in "
    "the Editor."
)


def stable_component_id(landing_id: str, page_id: str, target_path: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{landing_id}:{page_id}:{target_path}"))


def stable_localization_id(component_id: str) -> str:
    return "L:" + str(uuid.uuid5(uuid.NAMESPACE_URL, component_id + ":label"))


def header_navigation_patches(
    header: dict, landing_id: str, page_id: str, navigation: list[dict]
) -> tuple[list[dict], dict[str, str]]:
    values = header.get("values")
    if not isinstance(values, dict):
        raise RuntimeError("header values must be an object")
    components = values.get("components")
    if not isinstance(components, dict):
        raise RuntimeError("header values.components must be an object")

    existing_buttons = sorted(
        key
        for key, component in components.items()
        if isinstance(key, str)
        and isinstance(component, dict)
        and component.get("type") == "button"
    )
    button_ids: list[str] = []
    labels: dict[str, str] = {}
    patches: list[dict] = []
    for index, target in enumerate(navigation):
        target_page_id = target.get("page_id")
        if not isinstance(target_page_id, str):
            raise RuntimeError("navigation target page IDs require a target-bound plan")
        component_id = (
            existing_buttons[index]
            if index < len(existing_buttons)
            else stable_component_id(landing_id, page_id, target["path"])
        )
        button_ids.append(component_id)
        existing = components.get(component_id)
        action = (
            existing.get("button", {}).get("action", {})
            if isinstance(existing, dict)
            else {}
        )
        text = action.get("text") if isinstance(action, dict) else None
        localization_id = text.get("id") if isinstance(text, dict) else None
        if not isinstance(localization_id, str) or not localization_id.startswith("L:"):
            localization_id = stable_localization_id(component_id)
        labels[localization_id] = target["name"]
        new_action = {
            "__type": "action",
            "action": "page",
            "landingId": landing_id,
            "openNewTab": False,
            "pageId": target_page_id,
            "text": {"enable": True, "id": localization_id},
        }
        if existing is None:
            patches.append(
                {
                    "op": "add",
                    "path": ["values", "components", component_id],
                    "value": {
                        "id": component_id,
                        "type": "button",
                        "button": {
                            "action": new_action,
                            "variant": {"type": "extra", "value": "header-button"},
                        },
                    },
                }
            )
        else:
            patches.append(
                {
                    "op": "replace",
                    "path": ["values", "components", component_id, "button", "action"],
                    "value": new_action,
                }
            )

    for component_id in existing_buttons[len(navigation) :]:
        patches.append(
            {"op": "remove", "path": ["values", "components", component_id]}
        )

    for area in ("fixedComponents", "leftComponents", "rightComponents"):
        current = values.get(area)
        if not isinstance(current, list):
            raise RuntimeError(f"header values.{area} must be a list")
        retained = [item for item in current if item not in existing_buttons]
        if area == "rightComponents":
            retained.extend(button_ids)
        patches.append(
            {"op": "replace", "path": ["values", area], "value": retained}
        )
    return patches, labels


def update_localized_label_scopes(
    slug: str, labels_by_page: dict[str, dict[str, str]], locales: list[str]
) -> None:
    for locale in locales:
        per_scope = {
            page_id: {
                localization_id: {
                    "translation": f"<span>{html.escape(label)}</span>"
                }
                for localization_id, label in labels.items()
            }
            for page_id, labels in labels_by_page.items()
        }
        run_json(
            "shopbuilder",
            "update-many-localization",
            "--slug",
            slug,
            "--data",
            json.dumps(
                {"locale": locale, "perScopeValues": per_scope},
                separators=(",", ":"),
            ),
        )


def apply_navigation(slug: str, landing_id: str, plan: dict) -> list[dict]:
    current = structure(slug)
    results: list[dict] = []
    operations: list[dict] = []
    labels_by_page: dict[str, dict[str, str]] = {}
    expected_page_ids = [target["page_id"] for target in plan["navigation"]]
    paths = [page["path"] for page in plan["pages"]]
    for page_plan in plan["pages"]:
        if page_plan.get("site_header") == "layout":
            # A template site's header is shared, in the site layout, which the CLI
            # can't edit: its links are an Editor step.
            skipped = "the header is shared in the site layout; set its links in the Editor"
            if len(paths) > 1:
                skipped = (
                    "the header is shared in the site layout; in the Editor, link it to "
                    + ", ".join(paths)
                )
            results.append(
                {"path": page_plan["path"], "header": "site layout", "skipped": skipped}
            )
            continue
        page = page_for_path(current, page_plan["path"])
        if page is None or not isinstance(page.get("_id"), str):
            raise RuntimeError(f"missing page during navigation: {page_plan['path']}")
        header = next(
            (
                block
                for block in page.get("blocks", [])
                if logical_module(block) == "header"
            ),
            None,
        )
        if not isinstance(header, dict) or not isinstance(header.get("_id"), str):
            raise RuntimeError(f"page {page_plan['path']} has no header block")
        if is_redesigned(effective_module(header)):
            results.append(
                {
                    "path": page_plan["path"],
                    "header_id": header["_id"],
                    "skipped": REDESIGNED_HEADER,
                    "needs_human": (
                        f"The header on {page_plan['path']} keeps the links Shop Builder "
                        "gave it; set them in the Editor."
                    ),
                }
            )
            continue
        components = header.get("values", {}).get("components", {})
        right = header.get("values", {}).get("rightComponents", [])
        actual_page_ids = [
            components[component_id].get("button", {}).get("action", {}).get("pageId")
            for component_id in right
            if isinstance(components.get(component_id), dict)
            and components[component_id].get("type") == "button"
            and components[component_id]
            .get("button", {})
            .get("action", {})
            .get("action")
            == "page"
        ]
        results.append(
            {
                "path": page_plan["path"],
                "header_id": header["_id"],
                "target_page_ids": expected_page_ids,
            }
        )
        if actual_page_ids == expected_page_ids:
            continue
        patches, labels = header_navigation_patches(
            header, landing_id, page["_id"], plan["navigation"]
        )
        labels_by_page[page["_id"]] = labels
        operations.append(
            {"path": page_plan["path"], "header_id": header["_id"], "patches": patches}
        )

    if labels_by_page:
        update_localized_label_scopes(slug, labels_by_page, plan["locales"])
    for operation in operations:
        run_json(
            "shopbuilder",
            "update-block",
            "--landing-id",
            landing_id,
            "--data",
            json.dumps(
                {
                    "navigation": {
                        "type": "block",
                        "id": operation["header_id"],
                        "patches": operation["patches"],
                    }
                },
                separators=(",", ":"),
            ),
        )

    refreshed = structure(slug)
    for result in results:
        if "skipped" in result:
            continue
        page = page_for_path(refreshed, result["path"])
        header = next(
            (
                block
                for block in page.get("blocks", [])
                if block.get("_id") == result["header_id"]
            ),
            None,
        ) if page else None
        if not isinstance(header, dict):
            raise RuntimeError("header disappeared during navigation verification")
        components = header.get("values", {}).get("components", {})
        right = header.get("values", {}).get("rightComponents", [])
        actual_page_ids = [
            components[component_id].get("button", {}).get("action", {}).get("pageId")
            for component_id in right
            if isinstance(components.get(component_id), dict)
            and components[component_id].get("type") == "button"
            and components[component_id]
            .get("button", {})
            .get("action", {})
            .get("action")
            == "page"
        ]
        if actual_page_ids != expected_page_ids:
            raise RuntimeError(
                f"navigation reconciliation failed on {result['path']}: {actual_page_ids}"
            )
    return results


def store_section_identity(component: object) -> tuple[object, object, object, object]:
    if not isinstance(component, dict):
        return (None, None, None, None)
    section = component.get("section")
    card = component.get("card")
    item = section.get("item") if isinstance(section, dict) else None
    return (
        item.get("group") if isinstance(item, dict) else None,
        item.get("type") if isinstance(item, dict) else None,
        card.get("selectedLayoutType") if isinstance(card, dict) else None,
        component.get("enable"),
    )


def catalog_patches(components: object, sections: list[dict]) -> list[dict]:
    """Create targeted Immer patches without replacing the components array."""
    if not isinstance(components, list) or not components:
        raise RuntimeError("newStore has no component template")
    if any(not isinstance(component, dict) for component in components):
        raise RuntimeError("newStore components must be objects")

    patches: list[dict] = []
    shared = min(len(components), len(sections))
    for index in range(shared):
        section = sections[index]
        patches.extend(
            [
                {
                    "op": "replace",
                    "path": ["components", index, "enable"],
                    "value": True,
                },
                {
                    "op": "replace",
                    "path": ["components", index, "section", "item", "autoSelected"],
                    "value": False,
                },
                {
                    "op": "replace",
                    "path": ["components", index, "section", "item", "group"],
                    "value": section["external_id"],
                },
                {
                    "op": "replace",
                    "path": ["components", index, "section", "item", "type"],
                    "value": section["type"],
                },
                {
                    "op": "replace",
                    "path": ["components", index, "card", "selectedLayoutType"],
                    "value": section["layout"],
                },
                {
                    "op": "replace",
                    "path": ["components", index, "section", "title", "enable"],
                    "value": section["title_enabled"],
                },
            ]
        )

    template = components[0]
    for index in range(shared, len(sections)):
        section = sections[index]
        component = copy.deepcopy(template)
        component.pop("_id", None)
        component["enable"] = True
        component.setdefault("section", {}).setdefault("item", {}).update(
            {
                "autoSelected": False,
                "group": section["external_id"],
                "type": section["type"],
            }
        )
        component.setdefault("section", {}).setdefault("title", {})[
            "enable"
        ] = section["title_enabled"]
        component.setdefault("card", {})["selectedLayoutType"] = section["layout"]
        patches.append(
            {"op": "add", "path": ["components", index], "value": component}
        )

    for index in range(len(components) - 1, len(sections) - 1, -1):
        patches.append({"op": "remove", "path": ["components", index]})
    return patches


def wire_catalog_sections(slug: str, landing_id: str, plan: dict) -> list[dict]:
    if not plan["catalog_sections"]:
        return []
    desired = [
        (
            section["external_id"],
            section["type"],
            section["layout"],
            True,
        )
        for section in plan["catalog_sections"]
    ]
    current = structure(slug)
    results: list[dict] = []
    for page_plan in plan["pages"]:
        page = page_for_path(current, page_plan["path"])
        if page is None:
            raise RuntimeError(f"missing page during catalog wiring: {page_plan['path']}")
        linked = False
        for block in page.get("blocks", []):
            if logical_module(block) != "newStore":
                continue
            linked = True
            block_id = block.get("_id")
            if not isinstance(block_id, str):
                raise RuntimeError("newStore block has no _id")
            if is_redesigned(effective_module(block)):
                # Never a partial store: a store that can't take the plan's sections
                # is left as it is, and the report says so.
                reason = store_problem(block, plan["catalog_sections"])
                if reason is not None:
                    results.append(
                        {
                            "path": page_plan["path"],
                            "block_id": block_id,
                            "skipped": reason,
                            "needs_human": REDESIGNED_STORE_SKIPPED.format(
                                path=page_plan["path"], reason=reason
                            ),
                        }
                    )
                    continue
                patches = store_section_patches(block, plan["catalog_sections"])
            else:
                patches = catalog_patches(
                    block.get("components"), plan["catalog_sections"]
                )
                actual = [
                    store_section_identity(component)
                    for component in block.get("components", [])
                ]
                if actual == desired:
                    patches = []
            if patches:
                run_json(
                    "shopbuilder",
                    "update-block",
                    "--landing-id",
                    landing_id,
                    "--data",
                    json.dumps(
                        {
                            "catalog": {
                                "type": "block",
                                "id": block_id,
                                "patches": patches,
                            }
                        },
                        separators=(",", ":"),
                    ),
                )
            results.append(
                {"path": page_plan["path"], "block_id": block_id, "sections": desired}
            )
        if "newStore" in page_plan.get("blocks", []) and not linked:
            # Without this the catalog step would report success with nothing linked.
            raise RuntimeError(
                f"page {page_plan['path']} has no store block to link the catalog to"
            )

    refreshed = structure(slug)
    for result in results:
        if "skipped" in result:
            continue
        page = page_for_path(refreshed, result["path"])
        block = next(
            (
                candidate
                for candidate in page.get("blocks", [])
                if candidate.get("_id") == result["block_id"]
            ),
            None,
        ) if page else None
        if block is None:
            raise RuntimeError("newStore block disappeared during catalog verification")
        if is_redesigned(effective_module(block)):
            actual = [(*section, True) for section in store_sections(block)]
        else:
            actual = [
                store_section_identity(component)
                for component in block.get("components", [])
            ]
        if actual != desired:
            raise RuntimeError(
                f"catalog reconciliation failed on {result['path']}: {actual}"
            )
    return results

def website_slugs(value: object) -> set[str]:
    """Return the slugs list-websites reports, or an empty set for an unknown shape."""
    payload = data(value)
    if isinstance(payload, dict):
        payload = payload.get("items", payload.get("landings", payload))
    slugs: set[str] = set()
    for item in payload if isinstance(payload, list) else []:
        if isinstance(item, dict):
            for key in ("domain", "slug"):
                if isinstance(item.get(key), str):
                    slugs.add(item[key])
    return slugs


def require_created_slug(slug: str, before: set[str]) -> None:
    """Stop when create-website made the site under another slug.

    Shop Builder gives a new site a generated slug when the requested one is taken
    elsewhere. Every later command would then target the wrong address.
    """
    after = run_json("shopbuilder", "list-websites")
    if website_exists(after, slug):
        return
    new = sorted(website_slugs(after) - before)
    where = f"as {', '.join(new)}" if new else "under another slug"
    raise RuntimeError(
        f"Shop Builder created the site {where}, not {slug}: that slug is taken. "
        "Nothing else was written. Put the new slug in the brief's site.slug, export "
        "the site, render the plan, and show it to the developer again: a new address "
        "needs a new yes"
    )


def carried_forward(progress: dict) -> dict:
    """What every earlier run under this yes and this run created, so the latest report
    alone tells the next render and apply_style.py which pages and blocks are this
    assembly's."""
    return {
        "created_block_ids": sorted(progress["created_block_ids"]),
        "all_created_pages": list(progress.get("created_pages", [])),
    }


def stopped_partway_report(progress: dict, error: str) -> dict:
    """The report of a run that stopped after the yes, possibly partway through its writes.

    It binds the run to the developer's yes, the site and the blocks earlier runs under
    that yes created, so a rerun can show the remaining plan is still covered.
    """
    return {
        "operation_succeeded": False,
        "status": STOPPED_PARTWAY,
        "approved_confirmation_id": progress["approved_confirmation_id"],
        "slug": progress["slug"],
        "landing_id": progress["landing_id"],
        "created_block_ids": sorted(progress["created_block_ids"]),
        "created_pages": list(progress.get("created_pages", [])),
        "error": error,
        "next_action": (
            "Save this report as partial-report.json, export the site again, and render "
            "with --structure, --approved-plan and --run-report partial-report.json. "
            "Apply under the same yes only if the render says it is covered; otherwise "
            "show the changes and ask again."
        ),
        "published": bool(progress.get("published")),
    }


def main() -> int:
    try:
        return _main()
    finally:
        # The selected --environment is per run; never leave it set for a later caller.
        cli_environment.ENVIRONMENT_ARGS.clear()


def _main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("brief", type=Path)
    parser.add_argument("--confirmation-id", required=True)
    parser.add_argument("--approved-plan", type=Path, required=True)
    parser.add_argument("--run-report", type=Path)
    parser.add_argument("--backup-dir", type=Path)
    args = parser.parse_args()
    # Set once the run's first write is done; a later failure then prints a report.
    progress: dict | None = None
    try:
        brief = load_brief(args.brief)
        approved = load_approved_plan(args.approved_plan)
        report = load_run_report(args.run_report) if args.run_report else None
        check_approval_identity(args, approved, report)
        errors = validate(brief)
        if errors:
            raise RuntimeError("invalid shop brief: " + "; ".join(errors))
        expected = brief["project"]
        validate_run_report_context(report, expected)
        created = created_block_ids(report) if report else frozenset()
        run_preflight(args.brief)

        run_context = check_cli_context(expected, report)
        if "block_operations" in brief and report is not None:
            raise RuntimeError("Quests block operations do not accept an earlier run report")

        slug = brief["site"]["slug"]
        websites = run_json("shopbuilder", "list-websites")
        existed = website_exists(websites, slug)
        # Block operations never touch the layout, so they skip the catalog read.
        can_create_layout = "block_operations" in brief or cli_can_create_layout(
            run_json
        )
        if existed:
            if args.backup_dir is None:
                raise RuntimeError("--backup-dir is required for an existing target")
            if not verified_backup(args.backup_dir, expected, slug):
                raise RuntimeError(
                    "a complete verified backup created before confirmation is required"
                )
            saved_structure = backup_structure(args.backup_dir)
            plan = build_plan(
                brief,
                saved_structure,
                created,
                args.brief.resolve().parent,
                can_create_layout,
                lambda block_id: site_block_module(slug, block_id),
            )
        else:
            plan = build_plan(
                brief,
                base_dir=args.brief.resolve().parent,
                can_create_layout=can_create_layout,
            )

        check_approval(args, plan, approved, report)
        approved_id = approved["confirmation_id"]

        if plan.get("mode") == "block_operations":
            if not existed:
                raise RuntimeError("Quests block operations require an existing site")
            if report is not None:
                raise RuntimeError("Quests block operations do not accept an earlier run report")
            refuse_published(structure(slug))
            landing_id = (plan.get("current_state") or {}).get("landing_id")
            if not isinstance(landing_id, str):
                raise RuntimeError("the confirmed Quests settings plan has no landing ID")
            applied, _ = run_block_operations(slug, landing_id, plan)
            print(
                json.dumps(
                    {
                        "operation_succeeded": True,
                        "status": "block-operations-applied",
                        "confirmation_id": plan["confirmation_id"],
                        "approved_confirmation_id": approved_id,
                        "context": run_context,
                        "slug": slug,
                        "landing_id": landing_id,
                        "editor_url": editor_url(
                            expected["merchant_id"], expected["project_id"], slug
                        ),
                        "applied": applied,
                        "verified": verification_summary(plan, applied),
                    },
                    indent=2,
                )
            )
            return 0

        if existed:
            current = structure(slug)
            refuse_published(current)
            if structure_hash(current) != structure_hash(saved_structure):
                raise RuntimeError(
                    "target structure changed after backup. Nothing was written. Export "
                    "the site again and render with --structure, adding --approved-plan "
                    "and --run-report with the earlier run's report (run1-report.json, or "
                    "partial-report.json after a run that stopped partway); apply under "
                    "the same yes only if the render says it is covered, otherwise show "
                    "the changes and ask again"
                )
            extra_pages = plan["current_state"]["extra_pages"]
            if extra_pages:
                paths = ", ".join(page["path"] for page in extra_pages)
                raise RuntimeError(
                    "target contains pages outside the confirmed plan and the CLI cannot "
                    f"delete pages safely: {paths}"
                )
            require_header_source(plan["pages"], current)
        else:
            slugs_before = website_slugs(websites)
            run_json(
                "shopbuilder",
                "create-website",
                "--name",
                brief["site"]["name"],
                "--slug",
                slug,
                "--type",
                "topup",
            )
            require_created_slug(slug, slugs_before)

        progress = {
            "approved_confirmation_id": approved_id,
            "slug": slug,
            "landing_id": None,
            "created_block_ids": set(created),
            "created_pages": list(
                dict.fromkeys(
                    path
                    for key in ("all_created_pages", "created_pages")
                    for path in (report or {}).get(key) or []
                    if isinstance(path, str)
                )
            ),
        }
        RUN_PROGRESS.clear()
        RUN_PROGRESS.update(progress)
        progress = RUN_PROGRESS
        current = structure(slug)
        if current.get("type") is None:
            run_json(
                "shopbuilder", "set-landing-type", "--slug", slug, "--type", "store"
            )
            current = structure(slug)
        if current.get("type") != "store":
            raise RuntimeError(
                f"target landing type is {current.get('type')!r}, expected 'store'"
            )
        refuse_published(current)
        progress["published"] = is_published(current)
        landing_id = current.get("_id")
        if not isinstance(landing_id, str):
            raise RuntimeError("landing has no _id")
        progress["landing_id"] = landing_id

        created_pages = add_missing_pages(slug, plan["pages"])
        locales = ensure_locales(slug, plan["locales"])
        layout_id = ensure_common_layout(slug)
        if not existed:
            print(
                json.dumps(
                    {
                        "operation_succeeded": True,
                        "assembly_complete": False,
                        "status": "bootstrap-complete",
                        "confirmation_id": plan["confirmation_id"],
                        "approved_confirmation_id": approved_id,
                        "context": run_context,
                        "slug": slug,
                        "landing_id": landing_id,
                        "created_pages": created_pages,
                        "created_blocks": page_block_ids(structure(slug), created_pages),
                        **carried_forward(progress),
                        "layout_id": layout_id,
                        "locales": locales,
                        "next_action": (
                            "Save this report, back up the generated site, and render a "
                            "target-bound plan with --approved-plan and --run-report. "
                            "Apply it under the same yes only if the render says it is "
                            "covered; otherwise show the changes and ask again."
                        ),
                        "published": progress["published"],
                    },
                    indent=2,
                )
            )
            return 0

        if created_pages:
            print(
                json.dumps(
                    {
                        "operation_succeeded": True,
                        "assembly_complete": False,
                        "status": "page-phase-complete",
                        "confirmation_id": plan["confirmation_id"],
                        "approved_confirmation_id": approved_id,
                        "context": run_context,
                        "slug": slug,
                        "landing_id": landing_id,
                        "created_pages": created_pages,
                        "created_blocks": page_block_ids(structure(slug), created_pages),
                        **carried_forward(progress),
                        "layout_id": layout_id,
                        "locales": locales,
                        "next_action": (
                            "Save this report, back up the changed site, and render a "
                            "target-bound plan with --approved-plan and --run-report. "
                            "Apply it under the same yes only if the render says it is "
                            "covered; otherwise show the changes and ask again."
                        ),
                        "published": progress["published"],
                    },
                    indent=2,
                )
            )
            return 0

        pages = [reconcile_page(slug, landing_id, page) for page in plan["pages"]]
        navigation = apply_navigation(slug, landing_id, plan)
        catalog_links = wire_catalog_sections(slug, landing_id, plan)
        # A phase that left a redesigned block for the Editor isn't a completed one.
        handed_over = {
            phase: [item["needs_human"] for item in items if "needs_human" in item]
            for phase, items in (("navigation", navigation), ("catalog_links", catalog_links))
        }
        needs_human = [step for steps in handed_over.values() for step in steps]
        print(
            json.dumps(
                {
                    "operation_succeeded": True,
                    "assembly_complete": not (
                        plan["style_phases"] or plan["unsupported_phases"]
                    ),
                    "status": "implemented-phases-applied",
                    "confirmation_id": plan["confirmation_id"],
                    "approved_confirmation_id": approved_id,
                    "context": run_context,
                    "slug": slug,
                    "landing_id": landing_id,
                    "layout_id": layout_id,
                    "site_existed": existed,
                    **carried_forward(progress),
                    "pages": pages,
                    "navigation": navigation,
                    "catalog_links": catalog_links,
                    "locales": locales,
                    "completed_phases": [
                        phase
                        for phase in plan["implemented_phases"]
                        if not handed_over.get(phase)
                    ],
                    **({"needs_human": needs_human} if needs_human else {}),
                    "pending_phases": plan["style_phases"] + plan["unsupported_phases"],
                    "next_action": (
                        "Back up the site, then run apply_style.py under the same yes for "
                        "the theme, images, copy and SEO, with --run-report for every "
                        "earlier run's report."
                    ),
                    "warnings": (
                        [CUSTOM_CODE_WARNING]
                        if any(page.get("hidden_custom_code") for page in pages)
                        else []
                    ),
                    "published": progress["published"],
                },
                indent=2,
            )
        )
        return 0
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Apply failed: {exc}", file=sys.stderr)
        if progress is not None:
            print(json.dumps(stopped_partway_report(progress, str(exc)), indent=2))
            print(
                "The run stopped after the yes, and may have written part of the plan; "
                "the report above lets a rerun continue under the same yes.",
                file=sys.stderr,
            )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

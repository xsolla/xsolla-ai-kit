#!/usr/bin/env python3
"""Shared helpers for the xla-pages scripts: the local config, CLI calls and readers.

Standard library only. Every script runs under `python3 -I`.

The shapes here were read from a real XLA Pages site with Xsolla CLI 1.10.0 on 2026-11-30:
a federated block has `devName: "@xla-pages/hero"`, `values.blockId: "_xla-pages_hero"`,
`values.version` and its fields in `values.internalBlockValues`; a bound field is the string
"#VC:<connection id>:<output>"; connections come from `list-data-connections` (`get-structure`
returns an empty `valuesSystem.dataProviderConnections`); a site is published when its
`metadata.publishedAt` is set.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

# Every `xsolla` call names the kit: the CLI (1.10.0+) sends XSOLLA_REFERRER as the Referer
# header, and older CLIs ignore it. A value the caller set, even an empty one, wins.
KIT_AGENTS = (
    ("claude-code", ("CLAUDECODE",)),
    ("codex", ("CODEX_SANDBOX", "CODEX_SANDBOX_NETWORK_DISABLED", "CODEX_THREAD_ID")),
    ("cursor", ("CURSOR_AGENT", "CURSOR_TRACE_ID")),
    ("gemini-cli", ("GEMINI_CLI",)),
)


def kit_referrer(environ=None) -> str:
    """`xsolla-ai-kit/<version> (<agent>)`, the version from the kit's plugin manifest."""
    environ = os.environ if environ is None else environ
    value = "xsolla-ai-kit"
    for folder in Path(__file__).resolve().parents:
        manifest = folder / ".claude-plugin" / "plugin.json"
        if manifest.is_file():
            try:
                version = json.loads(manifest.read_text(encoding="utf-8")).get("version")
            except (OSError, ValueError, AttributeError):
                version = None
            if isinstance(version, str) and version:
                value += f"/{version}"
            break
    agent = next((name for name, keys in KIT_AGENTS if any(environ.get(k) for k in keys)), "")
    if agent:
        value += f" ({agent})"
    # The CLI refuses anything but printable ASCII up to 256 characters.
    return "".join(c for c in value if " " <= c <= "~")[:256]


os.environ.setdefault("XSOLLA_REFERRER", kit_referrer())

DEFAULT_CONFIG = Path(".xsolla") / "xla-pages.json"
SITE_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
# A flag's own line in --help: "      --slug string   Site domain" or "  -h, --help   ...".
FLAG_LINE = re.compile(r"\s+(?:-\w, )?(--[\w-]+)")
STATIC_PATH = re.compile(r"^(?:/[a-z0-9-]+)+$")
DYNAMIC_PATH = re.compile(r"^(?:/[a-z0-9-]+)*/:[a-z][A-Za-z0-9]*(?:/[a-z0-9-]+)*$")
VC_PREFIX = "#VC:"
PAGE_LIMIT = 100  # Site Builder's limit of pages per site
CATALOG_URL = "https://xla-pages.xsolla.com/pub/catalog/games"
SEO_FIELDS = ("title", "description", "ogImage", "openGraphTitle", "openGraphDescription")

# The commands any script may run. Everything else (publish, preview, verify-website, versions,
# delete-*, patch-block, catalog, liveops) is refused before the CLI runs. patch-block is left
# out on purpose: with a partial `internalBlockValues` it replaces the whole object.
READ_COMMANDS = frozenset(
    {
        ("config", "list"),
        ("shopbuilder", "get-structure"),
        ("shopbuilder", "get-localization"),
        ("shopbuilder", "list-data-connections"),
    }
)
WRITE_COMMANDS = frozenset(
    {
        ("shopbuilder", "duplicate-page"),
        ("shopbuilder", "update-page"),
        ("shopbuilder", "add-data-connection"),
        ("shopbuilder", "update-block"),
        ("shopbuilder", "update-page-seo"),
        ("shopbuilder", "add-page"),
        ("shopbuilder", "create-block"),
        ("shopbuilder", "bind-block-field"),
        ("shopbuilder", "bind-page-seo"),
    }
)
# The flags each write needs, checked against --help before the first write (cli_gate.py).
WRITE_FLAGS = {
    "duplicate-page": ("--slug", "--page-id"),
    "update-page": ("--slug", "--page-id", "--name", "--path"),
    "add-data-connection": ("--slug", "--page-id", "--provider-id", "--input"),
    "update-block": ("--landing-id", "--data"),
    "update-page-seo": ("--slug", "--page-id", "--canonical-url"),
    "add-page": ("--slug", "--name", "--path", "--type", "--provider-id", "--provider-input"),
    "create-block": ("--slug", "--page-id", "--module", "--block-version"),
    "bind-block-field": ("--slug", "--block-id", "--connection-id", "--field", "--key"),
    "bind-page-seo": ("--slug", "--page-id", "--connection-id", "--field", "--key"),
}


class CliError(RuntimeError):
    """The CLI failed, or a command outside the allowlist was asked for."""


# --------------------------------------------------------------------------- files


def load_json(path: Path, label: str) -> object:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read {label} {path}: {exc}") from None


def write_json(path: Path, value: object) -> None:
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_config(path: Path) -> dict:
    """The user's local .xsolla/xla-pages.json: the one site this skill writes to.

    It holds the real merchant, project and slug, so it is never committed.
    """
    config = load_json(path, "local config")
    if not isinstance(config, dict):
        raise ValueError(f"{path} must hold a JSON object")
    errors = []
    for key in ("merchant_id", "project_id"):
        value = config.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            errors.append(f"{key} must be a positive integer")
    slug = config.get("site_slug")
    if not isinstance(slug, str) or not SITE_SLUG_RE.fullmatch(slug):
        errors.append("site_slug must be the site's lowercase slug")
    published = config.get("write_to_published_site", False)
    if not isinstance(published, bool):
        errors.append("write_to_published_site must be true or false")
    unknown = sorted(set(config) - {"merchant_id", "project_id", "site_slug", "write_to_published_site"})
    if unknown:
        errors.append("unknown keys: " + ", ".join(unknown))
    if errors:
        raise ValueError(f"{path}: " + "; ".join(errors))
    return {**config, "write_to_published_site": published}


def canonical_hash(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def confirmation_id(plan: dict) -> str:
    body = {key: value for key, value in plan.items() if key != "confirmation_id"}
    return "sha256:" + canonical_hash(body)[:12]


def site_fingerprint(structure: dict, connections: dict) -> str:
    """What a plan was made from: the pages with their blocks, and the data connections."""
    return canonical_hash({"pages": structure.get("pages"), "connections": connections})


# --------------------------------------------------------------------------- CLI


def data(value: object) -> object:
    if isinstance(value, dict) and value.get("ok") is True and "data" in value:
        return value["data"]
    return value


def execute(args: list[str]) -> object:
    """Run `xsolla <args> --json` and parse its output. Tests replace this function."""
    result = subprocess.run(
        ["xsolla", *args, "--json"], capture_output=True, text=True, encoding="utf-8", check=False
    )
    if result.returncode:
        detail = (result.stderr or "").strip() or (result.stdout or "").strip()
        raise CliError(f"xsolla {' '.join(args[:2])} failed: {detail[:600] or result.returncode}")
    if not (result.stdout or "").strip():
        if is_write(args):
            return None  # a write may answer with no body; the read-back is the proof
        raise CliError(f"xsolla {' '.join(args[:2])} returned nothing")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        raise CliError(f"xsolla {' '.join(args[:2])} returned no JSON") from None


def execute_help(command: tuple[str, ...]) -> str:
    """Run `xsolla <command> --help` and return its text. Tests replace this function."""
    try:
        result = subprocess.run(
            ["xsolla", *command, "--help"], capture_output=True, text=True, encoding="utf-8", check=False
        )
    except OSError:
        return ""
    return (result.stdout or "") + (result.stderr or "")


def catalog_has_games(project_id: str, mode: str) -> bool:
    """One anonymous GET to the public XLA Pages catalog. Tests replace this function."""
    query = urllib.parse.urlencode({"publisher_project_id": project_id, "mode": mode, "page": 1, "size": 1})
    try:
        with urllib.request.urlopen(f"{CATALOG_URL}?{query}", timeout=30) as response:
            return bool(json.load(response).get("data"))
    except (OSError, ValueError) as exc:
        raise CliError(f"the XLA Pages catalog did not answer for mode {mode}: {exc}") from None


def run_json(*args: str) -> object:
    """Run an allowlisted CLI command. Anything else stops before the CLI runs."""
    if any(arg == "--force" or arg.startswith("--force=") for arg in args):
        raise CliError("--force is never passed")
    if tuple(args[:2]) not in READ_COMMANDS | WRITE_COMMANDS:
        raise CliError(f"xsolla {' '.join(args[:2])} is not a command this skill runs")
    return data(execute(list(args)))


def is_write(args: tuple[str, ...] | list[str]) -> bool:
    return tuple(args[:2]) in WRITE_COMMANDS


def has_command(help_text: str, command: tuple[str, ...]) -> bool:
    """For an unknown subcommand the CLI prints its parent's help; only the usage line tells."""
    usage = " ".join(("xsolla", *command))
    return any(
        line.strip() == usage or line.strip().startswith(usage + " ") for line in help_text.splitlines()
    )


def help_flags(help_text: str) -> set[str]:
    """The flags a --help lists under "Flags:" and "Global Flags:", not ones named in prose."""
    flags, listing = set(), False
    for line in help_text.splitlines():
        if line.strip() in ("Flags:", "Global Flags:"):
            listing = True
        elif not line[:1].isspace():
            listing = False
        elif listing and (match := FLAG_LINE.match(line)):
            flags.add(match.group(1))
    return flags


def check_cli_context(config: dict) -> None:
    """The CLI must point at the configured merchant and project, with sandbox mode off."""
    cli = run_json("config", "list")
    if not isinstance(cli, dict):
        raise CliError("xsolla config list returned an unexpected shape")
    if not same_id(cli.get("merchant_id"), config["merchant_id"]) or not same_id(cli.get("project_id"), config["project_id"]):
        raise CliError("the CLI's merchant and project are not the ones in the local config")
    if cli.get("sandbox") is True:
        raise CliError("the CLI's sandbox mode is on; Shop Builder has no sandbox")


def get_structure(slug: str) -> dict:
    value = run_json("shopbuilder", "get-structure", "--slug", slug)
    if not isinstance(value, dict) or not isinstance(value.get("pages"), list):
        raise CliError("get-structure returned an unexpected shape")
    return value


def get_connections(slug: str) -> dict:
    value = run_json("shopbuilder", "list-data-connections", "--slug", slug)
    if not isinstance(value, list) or not all(isinstance(c, dict) and "id" in c for c in value):
        raise CliError("list-data-connections returned an unexpected shape")
    return {str(c["id"]): c for c in value}


def read_site(slug: str) -> tuple[dict, dict]:
    return get_structure(slug), get_connections(slug)


# --------------------------------------------------------------------------- target


def same_id(actual: object, expected: object) -> bool:
    return isinstance(actual, (str, int)) and not isinstance(actual, bool) and str(actual) == str(expected)


def is_published(structure: dict) -> bool:
    return bool((structure.get("metadata") or {}).get("publishedAt"))


def check_target(structure: dict, config: dict, for_write: bool = True) -> None:
    """Stop unless the structure is the configured site, and refuse any other published site.

    A published site is allowed only when it is the configured site and the config says
    `write_to_published_site: true`.
    """
    problems = []
    if structure.get("domain") != config["site_slug"]:
        problems.append("the site slug")
    if not same_id(structure.get("merchantId"), config["merchant_id"]):
        problems.append("the merchant")
    if not same_id(structure.get("projectId"), config["project_id"]):
        problems.append("the project")
    if problems:
        raise CliError("the site is not the one in the local config: " + ", ".join(problems) + " differ")
    if for_write and is_published(structure) and not config.get("write_to_published_site"):
        raise CliError(
            "the site is published, and this skill never writes to a published site unless the "
            "local config names it with write_to_published_site: true"
        )


# --------------------------------------------------------------------------- readers


def page_route(page: dict) -> str | None:
    path = page.get("path") if isinstance(page, dict) else None
    if isinstance(path, str):
        return path
    return path.get("pathSegment") if isinstance(path, dict) else None


def is_dynamic(page: dict) -> bool:
    path = page.get("path")
    return isinstance(path, dict) and path.get("type") == "dynamic"


def find_page(structure: dict, route: str) -> dict | None:
    matches = [page for page in structure.get("pages", []) if page_route(page) == route]
    if len(matches) > 1:
        raise ValueError(f"the site has {len(matches)} pages at {route}")
    return matches[0] if matches else None


def block_identity(block: dict) -> tuple[str | None, str | None]:
    """(package, version) of a federated block, or (None, None) for any other block."""
    if not isinstance(block, dict) or block.get("module") != "federated":
        return None, None
    values = block.get("values") or {}
    version = values.get("version")
    if not version and isinstance(values.get("host"), str):
        version = values["host"].rstrip("/").rsplit("/", 1)[-1]
    package = block.get("devName")
    return (package if isinstance(package, str) and package else None), (str(version) if version else None)


def block_label(block: dict) -> str:
    package, version = block_identity(block)
    return f"{package}@{version}" if package else str(block.get("module"))


def block_fields(block: dict) -> dict:
    """A federated block's own values. `translations` holds per-block text ids, never content."""
    fields = (block.get("values") or {}).get("internalBlockValues") or {}
    return {key: value for key, value in fields.items() if key != "translations"}


def binding(value: object) -> tuple[str, str] | None:
    """("<connection id>", "<output>") for a bound value, else None."""
    if isinstance(value, str) and value.startswith(VC_PREFIX) and value.count(":") >= 2:
        _, connection, output = value.split(":", 2)
        return connection, output
    return None


def field_at(fields: dict, dotted: str) -> tuple[bool, object]:
    """(found, value) of "coBrand.partnerName" inside a block's fields."""
    node: object = fields
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return False, None
        node = node[part]
    return True, node

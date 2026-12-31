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
# The paths providers whose input this skill can check against the public catalog before a write.
# Any other provider passes through with an `unchecked` entry in the plan, shown at the approval.
CATALOG_PATHS_PROVIDERS = frozenset({"ugc-d-paths-games-provider-v2"})
# The XLA Pages data providers and what each one is for, read from Site Builder's server registry
# (`packages/data-providers/src/server-registry.ts`) and from the live site on 2026-12-08:
#   paths   — the slugs a dynamic page has, one page per slug. Input {publisherProjectId, mode?}.
#   data    — one record for the current slug. Input {publisherProjectId, slug}. The server attaches
#             it to a page by itself; no row names it.
#   catalog — a list for a block to read. Input {publisherProjectId, mode, providerName}, where a
#             value may itself be a "#VC:" reference to another connection's output.
UGC_D_PROVIDERS = {
    "ugc-d-paths-games-provider-v2": "paths",
    "ugc-d-data-game-provider-v2": "data",
    "ugc-d-catalog-games-provider-v2": "catalog",
}
# What a row's `provider_id` may name. The others are attached by the server or copied from the
# reference, so naming one in a row would not do what it says.
ROW_PATHS_PROVIDERS = frozenset(p for p, kind in UGC_D_PROVIDERS.items() if kind == "paths")
SEO_FIELDS = ("title", "description", "ogImage", "openGraphTitle", "openGraphDescription")
# Of those, the ones `get-page-seo` returns: it resolves title, description and ogImage only, so a
# binding of the other two is written and cannot be read back. verify_pages reports them unverified.
SEO_READABLE_FIELDS = ("title", "description", "ogImage")
DEFAULT_LOCALE = "en-US"
# Shop Builder's custom-block registry, which is the only thing that knows a federated block's
# latest version: `list-block-modules` builds its list from fixed enums, so no federated block is
# in it. The address is a Xsolla-internal service and is not in this public repository: it comes
# from `blocks_registry_url` in the local config, or from XLA_BLOCKS_REGISTRY_URL. Without it the
# plan simply cannot say that a reference block is behind, and says so under `unchecked`.
BLOCKS_REGISTRY_ENV = "XLA_BLOCKS_REGISTRY_URL"
RELEASE = re.compile(r"(\d+)\.(\d+)\.(\d+)(?:[-+](.+))?$")

# The commands any script may run. Everything else (publish, preview, verify-website, versions,
# delete-*, patch-block, catalog, liveops) is refused before the CLI runs. patch-block is left
# out on purpose: with a partial `internalBlockValues` it replaces the whole object.
READ_COMMANDS = frozenset(
    {
        ("config", "list"),
        ("shopbuilder", "get-structure"),
        ("shopbuilder", "get-localization"),
        ("shopbuilder", "list-data-connections"),
        ("shopbuilder", "get-page-seo"),
        ("shopbuilder", "get-rendered-block-html"),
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
# The reads a run cannot finish without. They are gated too, so a CLI that lacks one stops the run
# before the first write rather than after a page is already on the site.
READ_FLAGS = {
    "get-page-seo": ("--slug", "--page-id"),
    "get-rendered-block-html": ("--slug", "--page-id", "--locale"),
}
COMMAND_FLAGS = {**WRITE_FLAGS, **READ_FLAGS}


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
    registry = config.get("blocks_registry_url", "")
    if not isinstance(registry, str) or (registry and not registry.startswith("https://")):
        errors.append("blocks_registry_url must be an https URL of the custom-block registry")
    unknown = sorted(set(config) - {"merchant_id", "project_id", "site_slug",
                                    "write_to_published_site", "blocks_registry_url"})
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


def catalog_has_data(params: dict) -> bool:
    """One anonymous GET to the public XLA Pages catalog. Tests replace this function."""
    query = urllib.parse.urlencode({**params, "page": 1, "size": 1})
    try:
        with urllib.request.urlopen(f"{CATALOG_URL}?{query}", timeout=30) as response:
            return bool(json.load(response).get("data"))
    except (OSError, ValueError) as exc:
        raise CliError(f"the XLA Pages catalog did not answer for {params}: {exc}") from None


def catalog_probe(project_id: str, mode: str | None = None) -> str:
    """"ok", "empty_mode" (the project has games, none for this mode) or "empty_project" (none at all).

    The catalog answers 200 with empty data both for a mode no game records and for a project id
    it doesn't know, so an empty answer is asked again without the mode to tell the two apart.
    An input with no mode still gets the project half of that: a wrong project is worth catching
    on its own.
    """
    if mode is None:
        return "ok" if catalog_has_data({"publisher_project_id": project_id}) else "empty_project"
    if catalog_has_data({"publisher_project_id": project_id, "mode": mode}):
        return "ok"
    return "empty_mode" if catalog_has_data({"publisher_project_id": project_id}) else "empty_project"


def registry_url(config: dict | None = None) -> str:
    """Where the custom-block registry is, from the local config or the environment. "" when unset."""
    configured = (config or {}).get("blocks_registry_url") or os.environ.get(BLOCKS_REGISTRY_ENV, "")
    return configured.strip() if isinstance(configured, str) else ""


def registry_blocks(url: str) -> list:
    """One GET to the custom-block registry, for the stable releases. Tests replace this function."""
    query = urllib.parse.urlencode({"input": json.dumps({"isDev": False})})
    try:
        with urllib.request.urlopen(f"{url}?{query}", timeout=30) as response:
            answer = json.load(response)
    except (OSError, ValueError) as exc:
        raise CliError(f"the custom-block registry did not answer: {exc}") from None
    blocks = (answer.get("result") or {}).get("data") if isinstance(answer, dict) else None
    if not isinstance(blocks, list):
        raise CliError("the custom-block registry answered an unexpected shape")
    return blocks


def latest_versions(config: dict | None = None) -> dict:
    """{module id: its latest published stable version}, e.g. {"_xla-pages_hero": "1.1.0"}."""
    url = registry_url(config)
    if not url:
        raise CliError(f"no custom-block registry is configured: set blocks_registry_url in the "
                       f"local config or {BLOCKS_REGISTRY_ENV}")
    return {str(block["id"]): str(block["version"]) for block in blocks_with_version(registry_blocks(url))}


def blocks_with_version(blocks: list) -> list:
    return [b for b in blocks if isinstance(b, dict) and b.get("id") and b.get("version")]


def version_key(version: object) -> tuple | None:
    """A sortable key, or None for a version this cannot read. A prerelease sorts below its release."""
    match = RELEASE.fullmatch(str(version).strip())
    if not match:
        return None
    return tuple(int(part) for part in match.groups()[:3]), 0 if match.group(4) else 1


def is_behind(version: object, latest: object) -> bool:
    """True when both versions read and the first one is older. An unreadable version is never behind."""
    mine, theirs = version_key(version), version_key(latest)
    return bool(mine and theirs and mine < theirs)


def is_prerelease(version: object) -> bool:
    """True for a version the registry does not publish as a release, such as "1.2.0-beta.1"."""
    key = version_key(version)
    return bool(key and key[1] == 0)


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


# `get-localization` reads the scopes `--page-ids` names (CLI 1.11.0): page `_id` values and
# `common`, at most 20 a call. Shop Builder has no read of every scope at once, so a site with
# more pages is read in several calls.
LOCALIZATION_SCOPES_PER_CALL = 20
CLI_TOO_OLD = ("this Xsolla CLI's get-localization has no --page-ids, which Shop Builder now "
               "requires: update the CLI to 1.11.0 or later (`brew upgrade xsolla`), then run this again")


def get_localization(slug: str, structure: dict) -> dict:
    """`common` and every page of ``structure``, merged into the `{common, pages}` shape of one call."""
    page_ids = list(dict.fromkeys(
        page["_id"] for page in structure.get("pages", [])
        if isinstance(page, dict) and isinstance(page.get("_id"), str) and page["_id"]
    ))
    scopes = ["common", *page_ids]
    merged: dict = {}
    pages: dict = {}
    for start in range(0, len(scopes), LOCALIZATION_SCOPES_PER_CALL):
        chunk = ",".join(scopes[start:start + LOCALIZATION_SCOPES_PER_CALL])
        try:
            value = run_json("shopbuilder", "get-localization", "--slug", slug, "--page-ids", chunk)
        except CliError as exc:
            if "unknown flag: --page-ids" in str(exc):
                raise CliError(CLI_TOO_OLD) from None
            raise
        if not isinstance(value, dict) or not isinstance(value.get("pages", {}), dict):
            raise CliError("get-localization returned an unexpected shape")
        pages.update(value.get("pages") or {})
        for key, entry in value.items():
            if key != "pages":
                merged.setdefault(key, entry)
    merged["pages"] = pages
    return merged


def get_page_seo(slug: str, page_id: str) -> dict:
    """A page's SEO as the server resolves it: the page structure plus the site localization.

    `seo.title`, `seo.description` and `seo.ogImage` come back as
    {enable, localizationId, translations: {locale: text}}; a bound field's text for a locale is the
    "#VC:<connection>:<output>" reference itself. Other SEO fields are plain values.
    """
    value = run_json("shopbuilder", "get-page-seo", "--slug", slug, "--page-id", page_id)
    seo = value.get("seo") if isinstance(value, dict) else None
    if not isinstance(seo, dict):
        raise CliError("get-page-seo returned an unexpected shape")
    return seo


def render_page(slug: str, page_id: str, locale: str = DEFAULT_LOCALE) -> dict:
    """Render a page once and report what came back.

    The command does not return the HTML: it fetches the preview and answers with the rendered CSS
    class names only (`classes`, `classCount`, `previewUrl`). So this can show that a page renders
    at all, never what text it shows.
    """
    value = run_json("shopbuilder", "get-rendered-block-html", "--slug", slug,
                     "--page-id", page_id, "--locale", locale)
    if not isinstance(value, dict) or not isinstance(value.get("classCount"), int):
        raise CliError("get-rendered-block-html returned an unexpected shape")
    return value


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


def static_fields(fields: dict, prefix: str = "") -> dict:
    """{dotted field: value} of every value that is not bound to data, objects walked into."""
    found = {}
    for key, value in fields.items():
        dotted = prefix + key
        if isinstance(value, dict) and value:
            found.update(static_fields(value, dotted + "."))
        elif not binding(value):
            found[dotted] = value
    return found


def connection_source(connection: object) -> tuple | None:
    """What a connection reads: its provider and input. None for a connection that is not there.

    Two connections with the same source are interchangeable, which is what lets a copy keep its
    blocks on the connection it was cloned with.
    """
    if not isinstance(connection, dict):
        return None
    return connection.get("dataProviderId"), json.dumps(connection.get("input"), sort_keys=True)


def reads_connection(connection: object, connection_id: str) -> bool:
    """True when a connection's own input holds a reference to that other connection's output."""
    if not isinstance(connection, dict):
        return False
    return f"{VC_PREFIX}{connection_id}:" in json.dumps(connection.get("input"))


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

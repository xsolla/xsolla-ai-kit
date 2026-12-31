#!/usr/bin/env python3
"""Run every `xsolla` call of a Shop Builder run with CLI sandbox mode off.

Shop Builder has no sandbox. A Shop Builder run requires CLI sandbox mode off. This
gate never switches it:

1. The active environment already has sandbox off: nothing to do.
2. Another environment in the config file in use has sandbox off and the brief's
   merchant and project: every call gets `--environment <name>`. No config file is
   written.
3. Otherwise preflight stops (SANDBOX_STILL_ON). `nocode-shop-setup` switches sandbox
   off at its first check, as part of the one yes the publisher gives in the batch,
   and the first message says the change persists and gives the undo. Then preflight
   runs again.

The xsolla CLI reads `./.xsolla.json` when the working directory has one, else
`~/.xsolla.json`. Since CLI 1.11.0, a `./.xsolla.json` that `config set` creates holds
only that key and reads the others from `~/.xsolla.json` (`"extends": "user"`).
`config list` shows the resolved values, so the gate reads those, not the file.

This module also holds the localization read every script shares: since CLI 1.11.0,
`get-localization` reads only the scopes `--page-ids` names, at most 20 a call.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Callable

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

CONFIG_NAME = ".xsolla.json"
SWITCH_COMMAND = "xsolla config set sandbox false"
ENVIRONMENT_NOTE = "Using the CLI {name} environment (sandbox off)"
SANDBOX_STILL_ON = (
    "CLI sandbox mode is on and Shop Builder needs it off. nocode-shop-setup switches it "
    f"off at its first check (`{SWITCH_COMMAND}`) after the publisher's yes; then run "
    "preflight again"
)

# Global flags added to every `xsolla` call of this run, for example
# ["--environment", "test"]. Set by select(); empty means the active environment.
ENVIRONMENT_ARGS: list[str] = []


def command(*args: str) -> list[str]:
    """Return the `xsolla` argv for one call, with the selected environment."""
    return ["xsolla", *ENVIRONMENT_ARGS, *args]


# `get-localization` reads the scopes `--page-ids` names: page `_id` values and `common`
# for the site-level strings, at most 20 a call (CLI 1.11.0). Shop Builder has no read of
# every scope at once, so a call without `--page-ids` gets HTTP 400.
COMMON_SCOPE = "common"
LOCALIZATION_SCOPES_PER_CALL = 20
PAGE_IDS_FLAG = "--page-ids"
CLI_TOO_OLD = (
    "this Xsolla CLI can't read Shop Builder text: `get-localization` has no "
    "`--page-ids`, which Shop Builder now requires. Update the CLI to 1.11.0 or later "
    "(`brew upgrade xsolla`, or the install steps in nocode-shop-setup), then run this "
    "again. Nothing was written by this read"
)


def page_ids(site: object) -> list[str]:
    """The `_id` of each page in a `get-structure` result, in page order, once each."""
    pages = site.get("pages") if isinstance(site, dict) else None
    if not isinstance(pages, list):
        raise RuntimeError("get-structure returned an unexpected shape")
    found: list[str] = []
    for page in pages:
        page_id = page.get("_id") if isinstance(page, dict) else None
        if not isinstance(page_id, str) or not page_id:
            raise RuntimeError("get-structure returned a page without an _id")
        if page_id not in found:
            found.append(page_id)
    return found


def localization_scopes(site: object) -> list[list[str]]:
    """`common` and every page of ``site``, split into the calls `--page-ids` allows."""
    scopes = [COMMON_SCOPE, *page_ids(site)]
    size = LOCALIZATION_SCOPES_PER_CALL
    return [scopes[start : start + size] for start in range(0, len(scopes), size)]


def read_localization(run_json: Callable[..., object], slug: str, site: object) -> dict:
    """Read the localization of `common` and every page of ``site``.

    ``site`` is the site's `get-structure` result, for its page IDs. ``run_json`` is the
    caller's own runner. Returns ``{"ok": true, "data": {...}}``, the shape one
    `get-localization --json` call has, with the scopes of every call merged:
    ``common`` and ``pages.<pageId>.texts``.
    """
    merged: dict = {}
    pages: dict = {}
    for scopes in localization_scopes(site):
        try:
            value = run_json(
                "shopbuilder", "get-localization", "--slug", slug,
                PAGE_IDS_FLAG, ",".join(scopes),
            )
        except RuntimeError as exc:
            if f"unknown flag: {PAGE_IDS_FLAG}" in str(exc):
                raise RuntimeError(CLI_TOO_OLD) from exc
            raise
        if isinstance(value, dict) and value.get("ok") is True and "data" in value:
            value = value["data"]
        if not isinstance(value, dict):
            raise RuntimeError("get-localization returned an unexpected shape")
        part_pages = value.get("pages")
        if part_pages is not None and not isinstance(part_pages, dict):
            raise RuntimeError("get-localization returned an unexpected shape")
        pages.update(part_pages or {})
        for key, entry in value.items():
            if key != "pages":
                merged.setdefault(key, entry)
    merged["pages"] = pages
    return {"ok": True, "data": merged}


def reads_page_scopes(help_text: str) -> bool:
    """Whether `xsolla shopbuilder get-localization --help` lists `--page-ids` under
    `Flags:`. An example line that names it is not the flag."""
    in_flags = False
    for line in help_text.splitlines():
        if line and not line[0].isspace():
            in_flags = line.strip() == "Flags:"
        elif in_flags and line.split()[:1] == [PAGE_IDS_FLAG]:
            return True
    return False


def config_in_use(cwd: Path | None = None, home: Path | None = None) -> Path | None:
    """Return the config file the CLI reads from `cwd`, or None when there is none."""
    local = (cwd or Path.cwd()) / CONFIG_NAME
    if local.is_file():
        return local
    home_file = (home or Path.home()) / CONFIG_NAME
    return home_file if home_file.is_file() else None


def config_data(value: object) -> dict:
    if isinstance(value, dict) and value.get("ok") is True and "data" in value:
        value = value["data"]
    if not isinstance(value, dict):
        raise RuntimeError("xsolla config list returned an unexpected shape")
    return value


def check_ids(config: dict, expected: dict) -> None:
    if config.get("merchant_id") != expected.get("merchant_id"):
        raise RuntimeError("CLI merchant_id does not match the shop brief")
    if config.get("project_id") != expected.get("project_id"):
        raise RuntimeError("CLI project_id does not match the shop brief")


def candidate_environments(path: Path, expected: dict) -> list[str]:
    """Return environments in `path` with sandbox off and the brief's IDs.

    The active one is skipped (it has sandbox on). Names are sorted for a stable order.
    """
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(value, dict) or not isinstance(value.get("environments"), dict):
        return []
    active = value.get("default_environment")
    names = [
        name
        for name, environment in value["environments"].items()
        if isinstance(name, str)
        and name != active
        and isinstance(environment, dict)
        and environment.get("sandbox") is not True
        and environment.get("merchant_id") == expected.get("merchant_id")
        and environment.get("project_id") == expected.get("project_id")
    ]
    return sorted(names)


def plan_notes(report: dict) -> list[str]:
    """Return the plan line that says which CLI environment this run uses, if any."""
    if report.get("environment"):
        return [ENVIRONMENT_NOTE.format(name=report["environment"])]
    return []


def select(
    expected: dict,
    run_json: Callable[..., object],
    *,
    cwd: Path | None = None,
    home: Path | None = None,
) -> dict:
    """Pick how this run reaches the brief's project with sandbox mode off.

    `run_json(*args)` runs one `xsolla ... --json` call through command(). Returns the
    config list data the run uses and the named environment in use, if any. Raises
    RuntimeError(SANDBOX_STILL_ON) when sandbox is on and no environment in the config
    file has sandbox off for the brief's project.
    """
    ENVIRONMENT_ARGS.clear()
    config = config_data(run_json("config", "list"))
    check_ids(config, expected)
    if config.get("sandbox") is not True:
        return {"config": config, "environment": None}

    path = config_in_use(cwd or Path.cwd(), home)
    for name in candidate_environments(path, expected) if path is not None else []:
        try:
            candidate = config_data(run_json("--environment", name, "config", "list"))
        except RuntimeError:
            continue
        if (
            candidate.get("sandbox") is not True
            and candidate.get("merchant_id") == expected.get("merchant_id")
            and candidate.get("project_id") == expected.get("project_id")
        ):
            ENVIRONMENT_ARGS[:] = ["--environment", name]
            return {"config": candidate, "environment": name}

    raise RuntimeError(SANDBOX_STILL_ON)

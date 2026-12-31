#!/usr/bin/env python3
"""Export read-only Shop Builder state before an assembly write."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True  # keep the installed skill folder clean

# `python3 -I` (isolated mode) does not put the script's own folder on sys.path, so
# the sibling imports below would fail. Add it explicitly.
SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import cli_environment
from validate_shop_brief import load_brief, validate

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


# `xsolla auth login` opens a browser and waits for it; run from an agent's shell it
# often doesn't complete. The user then signs in from their own terminal.
OWN_TERMINAL_LOGIN = (
    "; ask the user to run `xsolla auth login` in their own terminal and finish the "
    "sign-in in the browser it opens, then rerun"
)


def refresh_supported_login() -> None:
    """Refresh the supported CLI login without handling or copying PA tokens."""
    for attempt in range(2):
        try:
            # Login messages go to stderr so stdout stays the script's result.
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


def run_json(*args: str) -> object:
    if any(arg == "--force" or arg.startswith("--force=") for arg in args):
        raise RuntimeError("--force is prohibited in Shop Builder assembly")
    command = cli_environment.command(*args, "--json")
    bootstrap_attempt = 0
    while True:
        # The CLI writes UTF-8; without an explicit encoding Windows decodes with
        # the ANSI code page and loses the output.
        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", check=False
        )
        if result.returncode == 0:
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


def landing_id(structure: object) -> str:
    value = data(structure)
    if not isinstance(value, dict) or not isinstance(value.get("_id"), str):
        raise RuntimeError("get-structure did not return a landing _id")
    return value["_id"]


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--brief", required=True, type=Path)
    parser.add_argument("--slug", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()

    if shutil.which("xsolla") is None:
        print("xsolla CLI is not installed", file=sys.stderr)
        return 1
    if args.output_dir.exists():
        if not args.output_dir.is_dir() or any(args.output_dir.iterdir()):
            print("output directory must be absent or empty", file=sys.stderr)
            return 1

    try:
        brief = load_brief(args.brief)
        errors = validate(brief)
        if errors:
            raise RuntimeError("invalid shop brief: " + "; ".join(errors))
        expected = brief["project"]
        # Reuses the sandbox-off environment preflight settled; never changes config.
        config_data = cli_environment.select(expected, run_json)["config"]
        config = {"ok": True, "data": config_data}
        RUN_AUTH["context"] = cli_context(config_data)

        websites = run_json("shopbuilder", "list-websites")
        landing = run_json("shopbuilder", "get-landing", "--slug", args.slug)
        structure = run_json("shopbuilder", "get-structure", "--slug", args.slug)
        # Every scope the site has: `common` and each page, at most 20 a call.
        localization = cli_environment.read_localization(
            run_json, args.slug, data(structure)
        )
        assets = run_json(
            "shopbuilder", "list-assets", "--landing-id", landing_id(structure)
        )
        versions = run_json("shopbuilder", "list-versions", "--slug", args.slug)

        args.output_dir.mkdir(parents=True, exist_ok=True)
        write_json(args.output_dir / "config.json", config)
        write_json(args.output_dir / "websites.json", websites)
        write_json(args.output_dir / "landing.json", landing)
        write_json(args.output_dir / "structure.json", structure)
        write_json(args.output_dir / "localization.json", localization)
        write_json(args.output_dir / "assets.json", assets)
        write_json(args.output_dir / "versions.json", versions)
        files = [
            "config.json",
            "websites.json",
            "landing.json",
            "structure.json",
            "localization.json",
            "assets.json",
            "versions.json",
        ]
        write_json(
            args.output_dir / "manifest.json",
            {
                "slug": args.slug,
                "merchant_id": expected["merchant_id"],
                "project_id": expected["project_id"],
                "created_at": datetime.now(timezone.utc).isoformat(),
                "read_only": True,
                "files": files,
                "sha256": {name: checksum(args.output_dir / name) for name in files},
            },
        )
    except (OSError, RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(args.output_dir.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Test helpers: run the scripts' own entry points against the stand-in CLI."""

from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "scripts"))
sys.path.insert(0, str(TESTS))

import apply_pages  # noqa: E402
import backup  # noqa: E402
import cli_gate  # noqa: E402
import render_plan  # noqa: E402
import stand_in_cli  # noqa: E402
import verify_pages  # noqa: E402
import xla_common as common  # noqa: E402

EMPTY_MODE = "provider_name:nobody"  # the stand-in catalog has no games for this filter
EMPTY_PROJECT = "9999"  # nor any game at all for this publisher project


def catalog_has_data(params: dict) -> bool:
    return params["publisher_project_id"] != EMPTY_PROJECT and params.get("mode") != EMPTY_MODE


REGISTRY_URL = "https://registry.invalid/getBlocks"  # never reached: registry_blocks is replaced


def registry_blocks(url: str) -> list:
    """The stand-in custom-block registry: each module at its highest published version."""
    return [{"id": module, "name": versions[next(iter(versions))][0],
             "version": max(versions, key=common.version_key)}
            for module, versions in stand_in_cli.CATALOG.items()]


def unreachable_registry(url: str) -> list:
    raise common.CliError("the custom-block registry did not answer: timed out")


def patched(cli: stand_in_cli.StandInCli, registry=registry_blocks):
    stack = contextlib.ExitStack()
    stack.enter_context(mock.patch.object(common, "execute", cli))
    stack.enter_context(mock.patch.object(common, "execute_help", cli.help))
    stack.enter_context(mock.patch.object(common, "catalog_has_data", catalog_has_data))
    stack.enter_context(mock.patch.object(common, "registry_blocks", registry))
    return stack


def run(module, *argv: str) -> tuple[int, dict]:
    """Call a script's main() with these arguments; return (exit code, its JSON output)."""
    out = io.StringIO()
    with mock.patch.object(sys, "argv", [module.__name__, *argv]), contextlib.redirect_stdout(out):
        code = module.main()
    return code, json.loads(out.getvalue())


def write_config(directory: Path, **changes) -> Path:
    config = {"merchant_id": stand_in_cli.MERCHANT, "project_id": stand_in_cli.PROJECT,
              "site_slug": stand_in_cli.SLUG, "write_to_published_site": False,
              "blocks_registry_url": REGISTRY_URL, **changes}
    path = Path(directory) / "config.json"
    # A change to None leaves the key out, which is how a test writes a config without one.
    path.write_text(json.dumps({k: v for k, v in config.items() if v is not None}), encoding="utf-8")
    return path


def prepare(directory: Path, rows: list, **config_changes) -> tuple[int, dict, dict]:
    """Back up and render. Returns (render exit code, render output, paths)."""
    directory = Path(directory)
    paths = {"config": write_config(directory, **config_changes), "backup": directory / "backup",
             "plan": directory / "plan.json", "batch": directory / "batch.json"}
    paths["batch"].write_text(json.dumps({"pages": rows}), encoding="utf-8")
    code, output = run(backup, "--out-dir", str(paths["backup"]), "--config", str(paths["config"]))
    assert code == 0, output
    code, output = run(render_plan, "--batch", str(paths["batch"]), "--backup-dir", str(paths["backup"]),
                       "--output", str(paths["plan"]), "--config", str(paths["config"]))
    return code, output, paths


def apply(paths: dict, confirmation: str) -> tuple[int, dict]:
    return run(apply_pages, "--plan", str(paths["plan"]), "--confirmation-id", confirmation,
               "--backup-dir", str(paths["backup"]), "--config", str(paths["config"]))

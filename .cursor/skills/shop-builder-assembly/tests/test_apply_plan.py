from __future__ import annotations

import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from block_test_support import capture_main  # noqa: E402


def load_apply_plan():
    path = ROOT / "scripts" / "apply_plan.py"
    spec = importlib.util.spec_from_file_location("apply_plan_for_tests", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


apply_plan = load_apply_plan()


def load_verify_structure():
    path = ROOT / "scripts" / "verify_structure.py"
    spec = importlib.util.spec_from_file_location("verify_structure_for_tests", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


verify_structure = load_verify_structure()


def load_preflight():
    path = ROOT / "scripts" / "preflight.py"
    spec = importlib.util.spec_from_file_location("preflight_for_tests", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


preflight = load_preflight()


def load_render_plan():
    path = ROOT / "scripts" / "render_plan.py"
    spec = importlib.util.spec_from_file_location("render_plan_for_tests", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


render_plan = load_render_plan()

APPROVED_CONTEXT = {"merchant_id": 100, "project_id": 200, "sandbox": False}
# The CLI error of issue #105, as the live run printed it.
MISSING_COOKIE_ERROR = (
    "auto-bootstrapping publisher session from stored token: publisher session "
    "bootstrap did not yield a pa-v4-token or ps2[user_session] cookie "
    "(final URL: https://publisher.xsolla.com/)"
)
UNAUTHENTICATED_ERROR = "authentication required for this command."


def fresh_run_auth(logged_in: bool = False) -> dict:
    return {"logged_in": logged_in, "context": dict(APPROVED_CONTEXT)}


def config_result(**overrides: object) -> mock.Mock:
    config = {"merchant_id": 100, "project_id": 200, **overrides}
    return mock.Mock(
        returncode=0, stderr="", stdout=json.dumps({"ok": True, "data": config})
    )


class ApplyPlanTests(unittest.TestCase):
    def test_backup_structure_unwraps_cli_envelope(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            expected = {"_id": "landing", "pages": []}
            (root / "structure.json").write_text(
                json.dumps({"ok": True, "data": expected}), encoding="utf-8"
            )
            self.assertEqual(expected, apply_plan.backup_structure(root))

    def test_structure_hash_ignores_volatile_component_ids(self) -> None:
        first = {
            "pages": [
                {
                    "_id": "page-id",
                    "blocks": [
                        {
                            "_id": "block-id",
                            "values": {
                                "components": [
                                    {"_id": "generated-one", "external_id": "group-1"}
                                ]
                            },
                        }
                    ],
                }
            ]
        }
        second = copy.deepcopy(first)
        second["pages"][0]["blocks"][0]["values"]["components"][0]["_id"] = (
            "generated-two"
        )
        self.assertEqual(
            apply_plan.structure_hash(first), apply_plan.structure_hash(second)
        )

    def test_structure_hash_keeps_page_block_and_component_values(self) -> None:
        original = {
            "pages": [
                {
                    "_id": "page-id",
                    "blocks": [
                        {
                            "_id": "block-id",
                            "values": {
                                "components": [
                                    {"_id": "generated", "external_id": "group-1"}
                                ]
                            },
                        }
                    ],
                }
            ]
        }
        for path, replacement in (
            (("pages", 0, "_id"), "other-page"),
            (("pages", 0, "blocks", 0, "_id"), "other-block"),
            (
                (
                    "pages",
                    0,
                    "blocks",
                    0,
                    "values",
                    "components",
                    0,
                    "external_id",
                ),
                "group-2",
            ),
        ):
            changed = copy.deepcopy(original)
            target = changed
            for segment in path[:-1]:
                target = target[segment]
            target[path[-1]] = replacement
            self.assertNotEqual(
                apply_plan.structure_hash(original), apply_plan.structure_hash(changed)
            )

    def test_website_exists_handles_wrapped_lists(self) -> None:
        response = {
            "ok": True,
            "data": {"items": [{"domain": "one-shop"}, {"slug": "two-shop"}]},
        }
        self.assertTrue(apply_plan.website_exists(response, "two-shop"))
        self.assertFalse(apply_plan.website_exists(response, "missing-shop"))

    def test_page_for_path_finds_only_exact_path(self) -> None:
        structure = {"pages": [{"path": "/", "_id": "home"}]}
        self.assertEqual("home", apply_plan.page_for_path(structure, "/")["_id"])
        self.assertIsNone(apply_plan.page_for_path(structure, "/store"))

    def test_common_layout_is_created_only_after_missing_layout_check(self) -> None:
        pages = [{"_id": "home", "path": "/", "blocks": []}]
        before = {"pages": pages, "layouts": [], "blocks": []}
        after = {
            "pages": pages,
            "layouts": ["layout-id"],
            "blocks": ["layout-id"],
        }
        calls = []

        def cli(*args: str) -> dict:
            calls.append(args)
            if args[1] == "get-block":
                return {"ok": True, "data": {"module": "common-layout"}}
            return {"ok": True}

        with (
            mock.patch.object(apply_plan, "structure", side_effect=[before, after]),
            mock.patch.object(apply_plan, "cli_can_create_layout", return_value=True),
            mock.patch.object(apply_plan, "run_json", side_effect=cli),
        ):
            self.assertEqual("layout-id", apply_plan.ensure_common_layout("shop"))
        # The command of CLI 1.10.0: the module by --module, through a page.
        self.assertEqual(
            (
                "shopbuilder", "create-block", "--slug", "shop",
                "--page-id", "home", "--module", "common-layout",
            ),
            calls[0],
        )
        self.assertEqual(["create-block", "get-block"], [call[1] for call in calls])

    def test_common_layout_step_is_skipped_without_create_block(self) -> None:
        stderr = io.StringIO()
        with (
            mock.patch.object(
                apply_plan,
                "structure",
                return_value={"pages": [], "layouts": [], "blocks": []},
            ),
            mock.patch.object(apply_plan, "cli_can_create_layout", return_value=False),
            mock.patch.object(apply_plan, "run_json") as run_json,
            contextlib.redirect_stderr(stderr),
        ):
            self.assertIsNone(apply_plan.ensure_common_layout("shop"))
        run_json.assert_not_called()
        self.assertIn(
            "The Xsolla CLI can't add the common layout to a site, so the site is built "
            "without it. A site without the common layout won't open in the Editor, Publish "
            "or private preview.",
            stderr.getvalue(),
        )

    def test_common_layout_reuses_existing_layout(self) -> None:
        current = {
            "pages": [],
            "layouts": ["layout-id"],
            "blocks": ["layout-id"],
        }
        with (
            mock.patch.object(apply_plan, "structure", return_value=current),
            mock.patch.object(
                apply_plan,
                "run_json",
                return_value={"ok": True, "data": {"module": "common-layout"}},
            ) as run_json,
        ):
            self.assertEqual("layout-id", apply_plan.ensure_common_layout("shop"))
        run_json.assert_called_once_with(
            "shopbuilder", "get-block", "--slug", "shop", "--block-id", "layout-id"
        )

    def test_common_layout_is_found_after_a_side_by_side_layout(self) -> None:
        current = {
            "pages": [],
            "layouts": ["side-id", "common-id"],
            "blocks": ["side-id", "common-id", "page-block"],
        }
        modules = {"side-id": "side-by-side-layout", "common-id": "common-layout"}

        def cli(*args: str) -> dict:
            if args[1] != "get-block":
                raise AssertionError(f"unexpected CLI call: {args}")
            return {"ok": True, "data": {"module": modules[args[-1]]}}

        with (
            mock.patch.object(apply_plan, "structure", return_value=current),
            mock.patch.object(apply_plan, "run_json", side_effect=cli),
        ):
            self.assertEqual("common-id", apply_plan.ensure_common_layout("shop"))

    def test_side_by_side_layout_alone_gets_a_common_layout(self) -> None:
        pages = [{"_id": "home", "path": "/", "blocks": []}]
        before = {"pages": pages, "layouts": ["side-id"], "blocks": ["side-id"]}
        after = {
            "pages": pages,
            "layouts": ["side-id", "common-id"],
            "blocks": ["side-id", "common-id"],
        }
        modules = {"side-id": "side-by-side-layout", "common-id": "common-layout"}
        calls = []

        def cli(*args: str) -> dict:
            calls.append(args[1])
            if args[1] == "get-block":
                return {"ok": True, "data": {"module": modules[args[-1]]}}
            return {"ok": True}

        with (
            mock.patch.object(apply_plan, "structure", side_effect=[before, after]),
            mock.patch.object(apply_plan, "cli_can_create_layout", return_value=True),
            mock.patch.object(apply_plan, "run_json", side_effect=cli),
        ):
            self.assertEqual("common-id", apply_plan.ensure_common_layout("shop"))
        self.assertEqual(["get-block", "create-block", "get-block", "get-block"], calls)

    def test_common_layout_rejects_unpersisted_layout(self) -> None:
        with (
            mock.patch.object(
                apply_plan,
                "structure",
                side_effect=[
                    {"pages": [{"_id": "home"}], "layouts": [], "blocks": []},
                    {"pages": [{"_id": "home"}], "layouts": [], "blocks": []},
                ],
            ),
            mock.patch.object(apply_plan, "cli_can_create_layout", return_value=True),
            mock.patch.object(apply_plan, "run_json", return_value={"ok": True}),
        ):
            with self.assertRaisesRegex(RuntimeError, "missing from the saved"):
                apply_plan.ensure_common_layout("shop")

    def test_verified_backup_requires_identity_and_matching_checksums(self) -> None:
        expected = {"merchant_id": 100, "project_id": 200}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in apply_plan.BACKUP_FILE_NAMES:
                (root / name).write_bytes(b"{}\n")
            structure = root / "structure.json"
            manifest = {
                "slug": "test-shop",
                **expected,
                "read_only": True,
                "files": sorted(apply_plan.BACKUP_FILE_NAMES),
                "sha256": {
                    name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                    for name in apply_plan.BACKUP_FILE_NAMES
                },
            }
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            self.assertTrue(apply_plan.verified_backup(root, expected, "test-shop"))
            structure.write_bytes(b"changed\n")
            self.assertFalse(apply_plan.verified_backup(root, expected, "test-shop"))

    def test_verified_backup_rejects_partial_digest_manifest(self) -> None:
        expected = {"merchant_id": 100, "project_id": 200}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("structure.json", "landing.json"):
                (root / name).write_bytes(b"{}\n")
            manifest = {
                "slug": "test-shop",
                **expected,
                "read_only": True,
                "files": sorted(apply_plan.BACKUP_FILE_NAMES),
                "sha256": {
                    "structure.json": hashlib.sha256(
                        (root / "structure.json").read_bytes()
                    ).hexdigest()
                },
            }
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            self.assertFalse(apply_plan.verified_backup(root, expected, "test-shop"))

    def test_real_cli_shape_keeps_full_blocks_on_pages(self) -> None:
        structure = {
            "_id": "landing",
            "blocks": ["site-block-id"],
            "pages": [
                {
                    "_id": "home",
                    "path": "/",
                    "blocks": [{"_id": "block-1", "module": "header"}],
                }
            ],
        }
        page = apply_plan.page_for_path(structure, "/")
        self.assertEqual("header", page["blocks"][0]["module"])

    def test_reconciliation_refuses_unconfirmed_removal_before_write(self) -> None:
        current = {
            "_id": "landing",
            "pages": [
                {
                    "_id": "home",
                    "path": "/",
                    "blocks": [
                        {"_id": "header-id", "module": "header"},
                        {"_id": "custom-id", "module": "gallery"},
                    ],
                }
            ],
        }
        plan = {
            "name": "Home",
            "path": "/",
            "blocks": ["header"],
            "removals": [],
        }
        with (
            mock.patch.object(apply_plan, "structure", return_value=current),
            mock.patch.object(apply_plan, "run_json") as run_json,
        ):
            with self.assertRaisesRegex(RuntimeError, "unconfirmed block removals"):
                apply_plan.reconcile_page("shop", "landing", plan)
            run_json.assert_not_called()

    def test_reconciliation_returns_immediately_for_exact_page(self) -> None:
        current = {
            "pages": [
                {
                    "_id": "home",
                    "path": "/",
                    "blocks": [
                        {"_id": "header", "module": "header"},
                        {"_id": "footer", "module": "footer"},
                    ],
                }
            ]
        }
        plan = {
            "name": "Home",
            "path": "/",
            "blocks": ["header", "footer"],
            "removals": [],
        }
        with (
            mock.patch.object(apply_plan, "structure", return_value=current) as structure,
            mock.patch.object(apply_plan, "run_json") as run_json,
        ):
            result = apply_plan.reconcile_page("shop", "landing", plan)
        structure.assert_called_once_with("shop")
        run_json.assert_not_called()
        self.assertEqual(["header", "footer"], result["blocks"])
        self.assertEqual([], result["hidden_custom_code"])

    def test_reconciliation_keeps_an_unverified_block_already_on_the_page(self) -> None:
        current = {
            "pages": [
                {
                    "_id": "home",
                    "path": "/",
                    "blocks": [
                        {"_id": "hero", "module": "lead"},
                        {"_id": "daily", "module": "federated", "values": {"blockId": "sb-daily-reward"}},
                    ],
                }
            ]
        }
        plan = {"name": "Home", "path": "/", "blocks": ["lead", "sb-daily-reward"], "removals": []}
        with (
            mock.patch.object(apply_plan, "structure", return_value=current),
            mock.patch.object(apply_plan, "run_json") as run_json,
        ):
            result = apply_plan.reconcile_page("shop", "landing", plan)
        run_json.assert_not_called()
        self.assertEqual(["lead", "sb-daily-reward"], result["blocks"])

    def test_reconciliation_refuses_to_add_an_unverified_block(self) -> None:
        current = {"pages": [{"_id": "home", "path": "/", "blocks": [{"_id": "hero", "module": "lead"}]}]}
        plan = {"name": "Home", "path": "/", "blocks": ["lead", "sb-daily-reward"], "removals": []}
        with (
            mock.patch.object(apply_plan, "structure", return_value=current),
            mock.patch.object(apply_plan, "run_json") as run_json,
            self.assertRaisesRegex(RuntimeError, "would add unverified block modules: sb-daily-reward"),
        ):
            apply_plan.reconcile_page("shop", "landing", plan)
        run_json.assert_not_called()

    def test_reconciliation_batches_confirmed_removals_in_descending_order(self) -> None:
        current = {
            "_id": "landing",
            "pages": [
                {
                    "_id": "home",
                    "path": "/",
                    "blocks": [
                        {"_id": "header", "module": "header"},
                        {"_id": "remove-one", "module": "packs"},
                        {"_id": "remove-two", "module": "gallery"},
                        {"_id": "footer", "module": "footer"},
                    ],
                }
            ],
        }
        final = {
            "_id": "landing",
            "pages": [
                {
                    "_id": "home",
                    "path": "/",
                    "blocks": [
                        {"_id": "header", "module": "header"},
                        {"_id": "footer", "module": "footer"},
                    ],
                }
            ],
        }
        plan = {
            "name": "Home",
            "path": "/",
            "blocks": ["header", "footer"],
            "removals": [
                {"block_id": "remove-one", "module": "packs"},
                {"block_id": "remove-two", "module": "gallery"},
            ],
        }
        with (
            mock.patch.object(
                apply_plan,
                "structure",
                side_effect=[current, final, final, final, final],
            ),
            mock.patch.object(apply_plan, "run_json") as run_json,
        ):
            result = apply_plan.reconcile_page("shop", "landing", plan)
        run_json.assert_called_once()
        args = run_json.call_args.args
        self.assertEqual("update-block", args[1])
        payload = json.loads(args[-1])
        self.assertEqual(
            [
                {"op": "remove", "path": ["blocks", 2]},
                {"op": "remove", "path": ["blocks", 1]},
            ],
            payload["removeBlocks"]["patches"],
        )
        self.assertEqual(2, result["removed_blocks"])

    def test_reconciliation_preserves_federated_effective_module(self) -> None:
        current = {
            "_id": "landing",
            "pages": [
                {
                    "_id": "home",
                    "path": "/",
                    "blocks": [
                        {
                            "_id": "offer-chain",
                            "module": "federated",
                            "values": {"blockId": "sb-offer-chain"},
                        }
                    ],
                }
            ],
        }
        plan = {
            "name": "Home",
            "path": "/",
            "blocks": ["sb-offer-chain"],
            "removals": [],
        }
        with (
            mock.patch.object(apply_plan, "structure", return_value=current),
            mock.patch.object(apply_plan, "run_json") as run_json,
        ):
            result = apply_plan.reconcile_page("shop", "landing", plan)
        run_json.assert_not_called()
        self.assertEqual(["sb-offer-chain"], result["blocks"])

    def test_run_preflight_propagates_failure(self) -> None:
        failed = mock.Mock(
            returncode=1, stderr="Preflight failed: wrong project", stdout=""
        )
        with mock.patch.object(apply_plan.subprocess, "run", return_value=failed):
            with self.assertRaisesRegex(RuntimeError, "wrong project"):
                apply_plan.run_preflight(Path("brief.json"))

    def test_run_json_refuses_force_before_login_or_write(self) -> None:
        with mock.patch.object(apply_plan.subprocess, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "--force is prohibited"):
                apply_plan.run_json("shopbuilder", "delete-block", "--force")
            run.assert_not_called()

    def test_run_json_retries_pre_request_session_bootstrap_rate_limit(self) -> None:
        limited = mock.Mock(
            returncode=1,
            stderr="publisher session bootstrap failed (HTTP 429)",
            stdout="",
        )
        succeeded = mock.Mock(returncode=0, stderr="", stdout='{"ok":true}')
        with (
            mock.patch.object(
                apply_plan.subprocess, "run", side_effect=[limited, limited, succeeded]
            ) as run,
            mock.patch.object(apply_plan.time, "sleep") as sleep,
        ):
            self.assertEqual({"ok": True}, apply_plan.run_json("config", "list"))
        self.assertEqual(3, run.call_count)
        self.assertEqual([mock.call(5), mock.call(10)], sleep.call_args_list)

    def test_run_json_retries_a_missing_bootstrap_cookie_without_a_login(self) -> None:
        missing_cookie = mock.Mock(returncode=1, stderr=MISSING_COOKIE_ERROR, stdout="")
        succeeded = mock.Mock(returncode=0, stderr="", stdout='{"ok":true}')
        with (
            mock.patch.dict(apply_plan.RUN_AUTH, fresh_run_auth()),
            mock.patch.object(
                apply_plan.subprocess,
                "run",
                side_effect=[missing_cookie, missing_cookie, succeeded],
            ) as run,
            mock.patch.object(apply_plan.time, "sleep") as sleep,
        ):
            self.assertEqual(
                {"ok": True}, apply_plan.run_json("shopbuilder", "update-block")
            )
            self.assertFalse(apply_plan.RUN_AUTH["logged_in"])
        self.assertEqual(
            [["xsolla", "shopbuilder", "update-block", "--json"]] * 3,
            [call.args[0] for call in run.call_args_list],
        )
        self.assertEqual([mock.call(5), mock.call(10)], sleep.call_args_list)

    def test_run_json_stops_without_a_login_when_the_bootstrap_keeps_failing(self) -> None:
        # Exit code 10 alone would start a login; a bootstrap failure never does.
        for returncode in (1, apply_plan.CLI_EXIT_AUTH):
            failed = mock.Mock(returncode=returncode, stderr=MISSING_COOKIE_ERROR, stdout="")
            with self.subTest(returncode=returncode):
                with (
                    mock.patch.dict(apply_plan.RUN_AUTH, fresh_run_auth()),
                    mock.patch.object(
                        apply_plan.subprocess, "run", side_effect=[failed] * 4
                    ) as run,
                    mock.patch.object(apply_plan.time, "sleep") as sleep,
                ):
                    with self.assertRaises(RuntimeError) as caught:
                        apply_plan.run_json("shopbuilder", "get-structure")
                    self.assertFalse(apply_plan.RUN_AUTH["logged_in"])
                message = str(caught.exception)
                self.assertIn(MISSING_COOKIE_ERROR, message)
                self.assertIn("made no change, so it is safe to rerun", message)
                self.assertIn("runs `xsolla auth login` in their own terminal first", message)
                self.assertEqual(
                    [["xsolla", "shopbuilder", "get-structure", "--json"]] * 4,
                    [call.args[0] for call in run.call_args_list],
                )
                self.assertEqual(
                    [mock.call(5), mock.call(10), mock.call(20)], sleep.call_args_list
                )

    def test_run_json_does_not_retry_ambiguous_operation_failure(self) -> None:
        failed = mock.Mock(returncode=1, stderr="request failed (HTTP 429)", stdout="")
        with (
            mock.patch.dict(apply_plan.RUN_AUTH, fresh_run_auth()),
            mock.patch.object(apply_plan.subprocess, "run", side_effect=[failed]) as run,
            mock.patch.object(apply_plan.time, "sleep") as sleep,
        ):
            with self.assertRaisesRegex(RuntimeError, "HTTP 429"):
                apply_plan.run_json("shopbuilder", "update-block")
        run.assert_called_once()
        sleep.assert_not_called()

    def test_run_json_does_not_log_in_when_commands_succeed(self) -> None:
        succeeded = mock.Mock(returncode=0, stderr="", stdout='{"ok":true}')
        with (
            mock.patch.dict(apply_plan.RUN_AUTH, fresh_run_auth()),
            mock.patch.object(
                apply_plan.subprocess, "run", side_effect=[succeeded, succeeded]
            ) as run,
            mock.patch.object(apply_plan.time, "sleep") as sleep,
        ):
            apply_plan.run_json("shopbuilder", "list-websites")
            apply_plan.run_json("shopbuilder", "get-structure", "--slug", "shop")
            self.assertFalse(apply_plan.RUN_AUTH["logged_in"])
        self.assertEqual(
            [
                ["xsolla", "shopbuilder", "list-websites", "--json"],
                ["xsolla", "shopbuilder", "get-structure", "--slug", "shop", "--json"],
            ],
            [call.args[0] for call in run.call_args_list],
        )
        sleep.assert_not_called()

    def test_run_json_logs_in_once_and_retries_after_auth_failure(self) -> None:
        failures = {
            "no usable token": (1, UNAUTHENTICATED_ERROR),
            "API 401": (10, '{"ok": false, "error": {"code": "http_401"}}'),
        }
        login_succeeded = mock.Mock(returncode=0, stderr="", stdout="Login successful")
        succeeded = mock.Mock(returncode=0, stderr="", stdout='{"ok":true}')
        for name, (returncode, stderr) in failures.items():
            failed = mock.Mock(returncode=returncode, stderr=stderr, stdout="")
            with self.subTest(name):
                with (
                    mock.patch.dict(apply_plan.RUN_AUTH, fresh_run_auth()),
                    mock.patch.object(
                        apply_plan.subprocess,
                        "run",
                        side_effect=[failed, login_succeeded, config_result(), succeeded],
                    ) as run,
                    mock.patch.object(apply_plan.time, "sleep") as sleep,
                ):
                    self.assertEqual(
                        {"ok": True}, apply_plan.run_json("shopbuilder", "get-structure")
                    )
                    self.assertTrue(apply_plan.RUN_AUTH["logged_in"])
                self.assertEqual(
                    [
                        ["xsolla", "shopbuilder", "get-structure", "--json"],
                        ["xsolla", "auth", "login"],
                        ["xsolla", "config", "list", "--json"],
                        ["xsolla", "shopbuilder", "get-structure", "--json"],
                    ],
                    [call.args[0] for call in run.call_args_list],
                )
                sleep.assert_called_once_with(apply_plan.LOGIN_SETTLE_SECONDS)

    def test_a_failed_login_sends_the_user_to_their_own_terminal(self) -> None:
        for outcome in (
            mock.Mock(returncode=1, stderr="", stdout=""),
            subprocess.TimeoutExpired(["xsolla", "auth", "login"], 45),
        ):
            with self.subTest(outcome=type(outcome).__name__):
                with (
                    mock.patch.object(apply_plan.subprocess, "run", side_effect=[outcome] * 2),
                    mock.patch.object(apply_plan.time, "sleep"),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError, "run `xsolla auth login` in their own terminal"
                    ):
                        apply_plan.refresh_supported_login()

    def test_a_failed_login_keeps_the_cli_error_that_led_to_it(self) -> None:
        unauthenticated = mock.Mock(returncode=1, stderr=UNAUTHENTICATED_ERROR, stdout="")
        for outcome in (
            mock.Mock(returncode=1, stderr="", stdout=""),
            subprocess.TimeoutExpired(["xsolla", "auth", "login"], 45),
        ):
            with self.subTest(outcome=type(outcome).__name__):
                with (
                    mock.patch.dict(apply_plan.RUN_AUTH, fresh_run_auth()),
                    mock.patch.object(
                        apply_plan.subprocess,
                        "run",
                        side_effect=[unauthenticated, outcome, outcome],
                    ),
                    mock.patch.object(apply_plan.time, "sleep"),
                ):
                    with self.assertRaises(RuntimeError) as caught:
                        apply_plan.run_json("shopbuilder", "get-structure")
                message = str(caught.exception)
                self.assertIn("run `xsolla auth login` in their own terminal", message)
                self.assertIn(UNAUTHENTICATED_ERROR, message)

    def test_run_json_never_logs_in_twice_in_one_run(self) -> None:
        unauthenticated = mock.Mock(returncode=1, stderr=UNAUTHENTICATED_ERROR, stdout="")
        login_succeeded = mock.Mock(returncode=0, stderr="", stdout="Login successful")
        with (
            mock.patch.dict(apply_plan.RUN_AUTH, fresh_run_auth()),
            mock.patch.object(
                apply_plan.subprocess,
                "run",
                side_effect=[unauthenticated, login_succeeded, config_result(), unauthenticated],
            ) as run,
            mock.patch.object(apply_plan.time, "sleep"),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "still fails after this run's one `xsolla auth login`"
            ):
                apply_plan.run_json("shopbuilder", "get-structure")
        self.assertEqual(
            1,
            [call.args[0] for call in run.call_args_list].count(["xsolla", "auth", "login"]),
        )

        with (
            mock.patch.dict(apply_plan.RUN_AUTH, fresh_run_auth(logged_in=True)),
            mock.patch.object(
                apply_plan.subprocess, "run", side_effect=[unauthenticated]
            ) as run,
        ):
            with self.assertRaisesRegex(RuntimeError, "still fails"):
                apply_plan.run_json("shopbuilder", "list-websites")
        run.assert_called_once()

    def test_run_json_aborts_when_login_changes_cli_context(self) -> None:
        unauthenticated = mock.Mock(returncode=1, stderr=UNAUTHENTICATED_ERROR, stdout="")
        login_succeeded = mock.Mock(returncode=0, stderr="", stdout="Login successful")
        for drift, message in (
            ({"project_id": 300}, r"\(project_id 200 -> 300\)"),
            ({"merchant_id": 101}, r"\(merchant_id 100 -> 101\)"),
            ({"sandbox": True}, r"\(sandbox False -> True\)"),
        ):
            with self.subTest(drift=drift):
                with (
                    mock.patch.dict(apply_plan.RUN_AUTH, fresh_run_auth()),
                    mock.patch.object(
                        apply_plan.subprocess,
                        "run",
                        side_effect=[unauthenticated, login_succeeded, config_result(**drift)],
                    ) as run,
                    mock.patch.object(apply_plan.time, "sleep"),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError, "CLI context changed after `xsolla auth login` " + message
                    ):
                        apply_plan.run_json("shopbuilder", "update-block")
                self.assertEqual(3, run.call_count)

    def test_run_json_says_a_rerun_is_safe_when_a_run_ends_after_its_login(self) -> None:
        unauthenticated = mock.Mock(returncode=1, stderr=UNAUTHENTICATED_ERROR, stdout="")
        login_succeeded = mock.Mock(returncode=0, stderr="", stdout="")
        endings = {
            "second auth failure": [
                unauthenticated,
                login_succeeded,
                config_result(),
                unauthenticated,
            ],
            "context drift": [unauthenticated, login_succeeded, config_result(project_id=300)],
        }
        for ending, results in endings.items():
            with self.subTest(ending):
                with (
                    mock.patch.dict(apply_plan.RUN_AUTH, fresh_run_auth()),
                    mock.patch.object(apply_plan.subprocess, "run", side_effect=results),
                    mock.patch.object(apply_plan.time, "sleep"),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError, "made no change, so it is safe to rerun"
                    ):
                        apply_plan.run_json("shopbuilder", "update-block")

    def test_run_json_does_not_log_in_for_exhausted_bootstrap_rate_limit(self) -> None:
        limited = mock.Mock(
            returncode=1,
            stderr="auto-bootstrapping publisher session from stored token: "
            "publisher session bootstrap failed (HTTP 429)",
            stdout="",
        )
        with (
            mock.patch.dict(apply_plan.RUN_AUTH, fresh_run_auth()),
            mock.patch.object(
                apply_plan.subprocess, "run", side_effect=[limited] * 4
            ) as run,
            mock.patch.object(apply_plan.time, "sleep"),
        ):
            with self.assertRaisesRegex(RuntimeError, "HTTP 429"):
                apply_plan.run_json("shopbuilder", "list-websites")
        self.assertEqual(4, run.call_count)
        self.assertNotIn(
            ["xsolla", "auth", "login"], [call.args[0] for call in run.call_args_list]
        )

    def test_supported_login_times_out_after_one_retry(self) -> None:
        timeout = subprocess.TimeoutExpired(["xsolla", "auth", "login"], 45)
        with (
            mock.patch.object(
                apply_plan.subprocess, "run", side_effect=[timeout, timeout]
            ) as run,
            mock.patch.object(apply_plan.time, "sleep") as sleep,
        ):
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                apply_plan.refresh_supported_login()
        self.assertEqual(2, run.call_count)
        sleep.assert_called_once_with(apply_plan.LOGIN_RETRY_DELAY_SECONDS)

    def test_ensure_locales_adds_only_missing_languages(self) -> None:
        before = {"languages": ["en-US"]}
        after = {"languages": ["en-US", "de-DE"]}
        with (
            mock.patch.object(apply_plan, "structure", side_effect=[before, after]),
            mock.patch.object(apply_plan, "run_json") as run_json,
        ):
            result = apply_plan.ensure_locales("shop", ["en-US", "de-DE"])
        run_json.assert_called_once_with(
            "shopbuilder", "add-language", "--slug", "shop", "--language", "de-DE"
        )
        self.assertEqual(["de-DE"], result["added"])

    def test_ensure_locales_is_idempotent_when_languages_exist(self) -> None:
        structure = {"languages": ["en-US", "de-DE"]}
        with (
            mock.patch.object(
                apply_plan, "structure", side_effect=[structure, structure]
            ),
            mock.patch.object(apply_plan, "run_json") as run_json,
        ):
            result = apply_plan.ensure_locales("shop", ["en-US", "de-DE"])
        run_json.assert_not_called()
        self.assertEqual([], result["added"])

    def test_ensure_locales_rejects_malformed_refreshed_languages(self) -> None:
        with (
            mock.patch.object(
                apply_plan,
                "structure",
                side_effect=[{"languages": ["en-US"]}, {"languages": ["en-US", {}]}],
            ),
            mock.patch.object(apply_plan, "run_json"),
        ):
            with self.assertRaisesRegex(RuntimeError, "locale reconciliation"):
                apply_plan.ensure_locales("shop", ["en-US", "de-DE"])

    def test_header_navigation_reuses_buttons_and_targets_pages(self) -> None:
        header = {
            "values": {
                "components": {
                    "button-a": {
                        "id": "button-a",
                        "type": "button",
                        "button": {
                            "action": {
                                "action": "scroll",
                                "targetId": "old",
                                "text": {"enable": True, "id": "L:existing"},
                            },
                            "variant": {"type": "extra", "value": "header-button"},
                        },
                    },
                    "locale": {"id": "locale", "type": "locale-select"},
                },
                "fixedComponents": [],
                "leftComponents": ["button-a"],
                "rightComponents": ["locale"],
            }
        }
        patches, labels = apply_plan.header_navigation_patches(
            header,
            "landing",
            "home",
            [
                {"name": "Home", "path": "/", "page_id": "home"},
                {"name": "Store", "path": "/store", "page_id": "store"},
            ],
        )
        action_patch = next(
            patch
            for patch in patches
            if patch["path"]
            == ["values", "components", "button-a", "button", "action"]
        )
        self.assertEqual("page", action_patch["value"]["action"])
        self.assertEqual("home", action_patch["value"]["pageId"])
        self.assertEqual("Home", labels["L:existing"])
        addition = next(
            patch
            for patch in patches
            if patch["op"] == "add" and patch["path"][:2] == ["values", "components"]
        )
        self.assertEqual("store", addition["value"]["button"]["action"]["pageId"])
        right_patch = next(
            patch for patch in patches if patch["path"] == ["values", "rightComponents"]
        )
        self.assertEqual("locale", right_patch["value"][0])
        self.assertEqual(3, len(right_patch["value"]))

    def test_navigation_component_ids_are_stable(self) -> None:
        first = apply_plan.stable_component_id("landing", "home", "/store")
        second = apply_plan.stable_component_id("landing", "home", "/store")
        self.assertEqual(first, second)

    def test_catalog_patches_are_targeted_and_remove_stale_sections(self) -> None:
        components = [
            {
                "_id": "first",
                "enable": True,
                "section": {
                    "item": {"autoSelected": True, "group": "old", "type": "bundle"},
                    "title": {"enable": True, "id": "L:old"},
                },
                "card": {"selectedLayoutType": "featured"},
            },
            {
                "_id": "stale",
                "enable": True,
                "section": {
                    "item": {"autoSelected": False, "group": "stale", "type": "bundle"},
                    "title": {"enable": True, "id": "L:stale"},
                },
                "card": {"selectedLayoutType": "featured"},
            },
        ]
        patches = apply_plan.catalog_patches(
            components,
            [
                {
                    "external_id": "__all__",
                    "type": "virtual_currency",
                    "layout": "vertical",
                    "title_enabled": False,
                }
            ],
        )
        self.assertFalse(any(patch["path"] == ["components"] for patch in patches))
        self.assertIn(
            {"op": "remove", "path": ["components", 1]},
            patches,
        )
        self.assertIn(
            {
                "op": "replace",
                "path": ["components", 0, "section", "item", "group"],
                "value": "__all__",
            },
            patches,
        )

    def test_catalog_patches_add_from_sanitized_template(self) -> None:
        components = [
            {
                "_id": "template-id",
                "enable": True,
                "section": {
                    "item": {"autoSelected": True, "group": "old", "type": "bundle"},
                    "title": {"enable": True, "id": "L:old"},
                },
                "card": {"selectedLayoutType": "featured"},
            }
        ]
        sections = [
            {"external_id": "one", "type": "bundle", "layout": "featured", "title_enabled": False},
            {"external_id": "two", "type": "virtual_good", "layout": "vertical", "title_enabled": False},
        ]
        patches = apply_plan.catalog_patches(components, sections)
        addition = next(patch for patch in patches if patch["op"] == "add")
        self.assertNotIn("_id", addition["value"])
        self.assertEqual("two", addition["value"]["section"]["item"]["group"])

    def test_wire_catalog_sections_verifies_result(self) -> None:
        before = {
            "pages": [
                {
                    "path": "/",
                    "blocks": [
                        {
                            "_id": "store",
                            "module": "newStore",
                            "components": [
                                {
                                    "enable": True,
                                    "section": {
                                        "item": {"autoSelected": True, "group": "old", "type": "bundle"},
                                        "title": {"enable": True},
                                    },
                                    "card": {"selectedLayoutType": "featured"},
                                }
                            ],
                        }
                    ],
                }
            ]
        }
        after = copy.deepcopy(before)
        component = after["pages"][0]["blocks"][0]["components"][0]
        component["section"]["item"] = {
            "autoSelected": False,
            "group": "__all__",
            "type": "virtual_currency",
        }
        component["section"]["title"]["enable"] = False
        component["card"]["selectedLayoutType"] = "vertical"
        plan = {
            "pages": [{"path": "/"}],
            "catalog_sections": [
                {
                    "external_id": "__all__",
                    "type": "virtual_currency",
                    "layout": "vertical",
                    "title_enabled": False,
                }
            ],
        }
        with (
            mock.patch.object(apply_plan, "structure", side_effect=[before, after]),
            mock.patch.object(apply_plan, "run_json") as run_json,
        ):
            result = apply_plan.wire_catalog_sections("shop", "landing", plan)
        run_json.assert_called_once()
        self.assertEqual("store", result[0]["block_id"])

    def test_empty_catalog_preserves_existing_store_configuration(self) -> None:
        with (
            mock.patch.object(apply_plan, "structure") as structure,
            mock.patch.object(apply_plan, "run_json") as run_json,
        ):
            result = apply_plan.wire_catalog_sections(
                "shop", "landing", {"catalog_sections": [], "pages": []}
            )
        self.assertEqual([], result)
        structure.assert_not_called()
        run_json.assert_not_called()

    def test_structure_verifier_accepts_matching_unpublished_site(self) -> None:
        plan = {
            "confirmation_id": "sha256:test",
            "target": {"merchant_id": 100, "project_id": 200, "slug": "shop"},
            "locales": ["en-US"],
            "catalog_sections": [],
            "pages": [
                {
                    "path": "/",
                    "blocks": ["header", "footer"],
                    "preserved_blocks": [],
                    "removals": [],
                }
            ],
        }
        structure = {
            "ok": True,
            "data": {
                "merchantId": "100",
                "projectId": "200",
                "domain": "shop",
                "type": "store",
                "published": None,
                "languages": ["en-US"],
                "pages": [
                    {
                        "path": "/",
                        "blocks": [
                            {"_id": "header", "module": "header"},
                            {"_id": "footer", "module": "footer"},
                        ],
                    }
                ],
            },
        }
        result = verify_structure.verify(plan, structure)
        self.assertTrue(result["ok"])
        self.assertFalse(result["published"])

    def test_structure_verifier_checks_catalog_sections(self) -> None:
        plan = {
            "target": {"merchant_id": 100, "project_id": 200, "slug": "shop"},
            "locales": ["en-US"],
            "catalog_sections": [
                {
                    "external_id": "__all__",
                    "type": "virtual_currency",
                    "layout": "vertical",
                }
            ],
            "pages": [{"path": "/", "blocks": ["newStore"]}],
        }
        structure = {
            "merchantId": 100,
            "projectId": 200,
            "domain": "shop",
            "type": "store",
            "published": None,
            "languages": ["en-US"],
            "pages": [
                {
                    "path": "/",
                    "blocks": [
                        {
                            "_id": "store",
                            "module": "newStore",
                            "components": [
                                {
                                    "enable": True,
                                    "section": {"item": {"group": "wrong", "type": "bundle"}},
                                    "card": {"selectedLayoutType": "featured"},
                                }
                            ],
                        }
                    ],
                }
            ],
        }
        result = verify_structure.verify(plan, structure)
        self.assertFalse(result["ok"])
        self.assertTrue(any("catalog sections differ" in error for error in result["errors"]))

    def test_structure_verifier_checks_internal_navigation(self) -> None:
        plan = {
            "target": {"merchant_id": 100, "project_id": 200, "slug": "shop"},
            "locales": ["en-US"],
            "catalog_sections": [],
            "navigation": [{"name": "Home", "path": "/", "page_id": "home"}],
            "pages": [{"path": "/", "blocks": ["header"]}],
        }
        structure = {
            "merchantId": 100,
            "projectId": 200,
            "domain": "shop",
            "type": "store",
            "published": None,
            "languages": ["en-US"],
            "pages": [
                {
                    "_id": "home",
                    "path": "/",
                    "blocks": [
                        {
                            "_id": "header",
                            "module": "header",
                            "values": {
                                "rightComponents": ["home-link"],
                                "components": {
                                    "home-link": {
                                        "type": "button",
                                        "button": {
                                            "action": {"action": "page", "pageId": "wrong"}
                                        },
                                    }
                                },
                            },
                        }
                    ],
                }
            ],
        }
        result = verify_structure.verify(plan, structure)
        self.assertFalse(result["ok"])
        self.assertTrue(any("navigation differs" in error for error in result["errors"]))

    def test_structure_verifier_reports_order_and_publication(self) -> None:
        plan = {
            "target": {"merchant_id": 100, "project_id": 200, "slug": "shop"},
            "locales": ["en-US"],
            "pages": [{"path": "/", "blocks": ["header", "footer"]}],
        }
        structure = {
            "merchantId": 100,
            "projectId": 200,
            "domain": "shop",
            "type": "store",
            "published": 1,
            "languages": ["en-US"],
            "pages": [
                {
                    "path": "/",
                    "blocks": [
                        {"_id": "footer", "module": "footer"},
                        {"_id": "header", "module": "header"},
                    ],
                }
            ],
        }
        result = verify_structure.verify(plan, structure)
        self.assertFalse(result["ok"])
        self.assertTrue(result["published"])
        self.assertTrue(
            any("block order differs" in error for error in result["errors"])
        )

    def test_structure_verifier_resolves_federated_effective_module(self) -> None:
        plan = {
            "target": {"merchant_id": 100, "project_id": 200, "slug": "shop"},
            "locales": ["en-US"],
            "pages": [{"path": "/", "blocks": ["sb-offer-chain"]}],
        }
        structure = {
            "merchantId": 100,
            "projectId": 200,
            "domain": "shop",
            "type": "store",
            "published": None,
            "languages": ["en-US"],
            "pages": [
                {
                    "path": "/",
                    "blocks": [
                        {
                            "_id": "offer-chain",
                            "module": "federated",
                            "values": {"blockId": "sb-offer-chain"},
                        }
                    ],
                }
            ],
        }
        result = verify_structure.verify(plan, structure)
        self.assertTrue(result["ok"])
        self.assertEqual(["sb-offer-chain"], result["pages"][0]["blocks"])

    def test_structure_verifier_requires_planned_common_layout(self) -> None:
        plan = {
            "target": {"merchant_id": 100, "project_id": 200, "slug": "shop"},
            "site_layout": {"module": "common-layout"},
            "locales": ["en-US"],
            "pages": [],
        }
        structure = {
            "merchantId": 100,
            "projectId": 200,
            "domain": "shop",
            "type": "store",
            "published": None,
            "languages": ["en-US"],
            "pages": [],
            "layouts": [],
            "blocks": [],
        }
        modules = {"side-id": "side-by-side-layout", "layout-id": "common-layout"}
        self.assertFalse(verify_structure.verify(plan, structure, modules.get)["ok"])
        skipped = verify_structure.verify(
            plan, structure, modules.get, layout_required=False
        )
        self.assertTrue(skipped["ok"], skipped["errors"])
        self.assertEqual(
            [
                "The Xsolla CLI can't add the common layout to a site, so the site is built "
                "without it. A site without the common layout won't open in the Editor, "
                "Publish or private preview."
            ],
            skipped["warnings"],
        )
        structure["layouts"] = ["side-id"]
        structure["blocks"] = ["side-id"]
        self.assertEqual(
            ["site-level common layout is missing"],
            verify_structure.verify(plan, structure, modules.get)["errors"],
        )
        structure["layouts"] = ["side-id", "layout-id"]
        structure["blocks"] = ["side-id", "layout-id"]
        result = verify_structure.verify(plan, structure, modules.get)
        self.assertTrue(result["ok"], result["errors"])
        structure["blocks"] = ["side-id"]
        self.assertIn(
            "site-level common layout is inconsistent: existing common layout is "
            "missing from site blocks",
            verify_structure.verify(plan, structure, modules.get)["errors"],
        )


EXAMPLE_BRIEF = ROOT / "examples" / "mobile-single-page.json"


def approved_plan_file(directory: str | Path, plan: dict) -> str:
    """Save ``plan`` as the plan the developer approved; apply_plan.py requires one."""
    path = Path(directory) / "approved-plan.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    return str(path)


def object_path(path: str) -> dict:
    return {"pathSegment": path, "type": "static"}


class FakeShopBuilderCli:
    """In-memory `xsolla` stand-in whose get-structure returns object page paths.

    Like the real API, get-structure lists site-level blocks and layouts by ID only;
    get-block returns a site block's module.
    """

    def __init__(self, brief: dict) -> None:
        self.project = brief["project"]
        self.landing: dict | None = None
        self.site_modules: dict[str, str] = {}
        self.calls: list[tuple[str, ...]] = []

    def module_of(self, block_id: str) -> str | None:
        return self.site_modules.get(block_id)

    def __call__(self, *args: str) -> object:
        self.calls.append(args)
        if args == ("config", "list"):
            return {
                "ok": True,
                "data": {
                    "merchant_id": self.project["merchant_id"],
                    "project_id": self.project["project_id"],
                    "sandbox": False,
                },
            }
        command = args[1]
        options = dict(zip(args[2::2], args[3::2]))
        if command == "list-websites":
            return {"ok": True, "data": [self.landing] if self.landing else []}
        if command == "create-website":
            self.landing = {
                "_id": "landing-1",
                "domain": options["--slug"],
                "merchantId": self.project["merchant_id"],
                "projectId": self.project["project_id"],
                "type": None,
                "published": None,
                "languages": ["en-US"],
                "pages": [],
                "layouts": [],
                "blocks": [],
            }
            return {"ok": True, "data": copy.deepcopy(self.landing)}
        if command == "get-structure":
            return {"ok": True, "data": copy.deepcopy(self.landing)}
        if command == "create-block":
            if not options.get("--page-id"):
                raise AssertionError("create-block must receive --page-id")
            block_id = f"site-block-{len(self.landing['blocks']) + 1}"
            self.site_modules[block_id] = options["--module"]
            self.landing["blocks"].append(block_id)
            self.landing["layouts"].append(block_id)
            return {"ok": True, "data": {"block": {"_id": block_id}}}
        if command == "get-block":
            return {"ok": True, "data": {"module": self.module_of(options["--block-id"])}}
        if command == "set-landing-type":
            self.landing["type"] = options["--type"]
            return {"ok": True}
        if command == "add-page":
            if not isinstance(options["--path"], str):
                raise AssertionError("add-page must receive a string path")
            self.landing["pages"].append(
                {
                    "_id": f"page-{len(self.landing['pages']) + 1}",
                    "name": options["--name"],
                    "path": object_path(options["--path"]),
                    "blocks": [
                        {"_id": "scaffold-header", "module": "header"},
                        {"_id": "scaffold-footer", "module": "footer"},
                    ],
                }
            )
            return {"ok": True}
        if command == "add-language":
            self.landing["languages"].append(options["--language"])
            return {"ok": True}
        raise AssertionError(f"unexpected CLI call: {args}")


# What `xsolla shopbuilder get-localization --help` lists on CLI 1.11.0, cut to the flags.
LOCALIZATION_HELP = (
    "Flags:\n"
    "      --page-ids string   Scopes to read, comma separated: page ids and common.\n"
    "      --slug string       The site domain.\n"
)


class NamedEnvironmentApplyBoundary:
    """Keep apply_plan.main real while replacing only its subprocess boundary."""

    def __init__(self, cli: FakeShopBuilderCli) -> None:
        self.cli = cli
        self.calls: list[dict] = []

    def __call__(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        if command and command[0] == sys.executable:
            script = next(
                (index for index, item in enumerate(command) if Path(item).name == "preflight.py"),
                None,
            )
            if script is None:
                raise AssertionError(f"unexpected Python subprocess: {command}")
            stdout, stderr = io.StringIO(), io.StringIO()
            child_argv = [command[script], *command[script + 1 :]]
            with (
                mock.patch.object(sys, "argv", child_argv),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                code = preflight.main()
            return subprocess.CompletedProcess(command, code, stdout.getvalue(), stderr.getvalue())
        if not command or command[0] != "xsolla":
            raise AssertionError(f"unexpected subprocess: {command}")
        argv = list(command[1:])
        selected = None
        if "--environment" in argv:
            index = argv.index("--environment")
            selected = argv[index + 1]
            del argv[index : index + 2]
        argv = [arg for arg in argv if arg != "--json"]
        if argv[:2] == ["shopbuilder", "get-localization"] and "--help" in argv:
            # preflight's check that this CLI takes --page-ids (CLI 1.11.0+); not a site read.
            return subprocess.CompletedProcess(command, 0, LOCALIZATION_HELP, "")
        environment = selected or "dev"
        self.calls.append({"environment": environment, "explicit": selected is not None, "args": tuple(argv)})
        if argv == ["config", "list"]:
            config = {
                "merchant_id": self.cli.project["merchant_id"],
                "project_id": self.cli.project["project_id"],
                "sandbox": environment == "dev",
            }
            result = {"ok": True, "data": config}
        elif argv == ["shopbuilder", "list-block-modules"]:
            result = {"ok": True, "data": {"blocks": [], "cannotCreate": []}}
        elif argv == ["auth", "list-account"]:
            result = {"ok": True, "data": {"accounts": [{
                "context": "publisher", "active": True, "expired": False
            }]}}
        elif argv[:2] == ["catalog", "list-item-groups"]:
            result = {"ok": True, "data": {"groups": []}}
        else:
            result = self.cli(*argv)
        return subprocess.CompletedProcess(command, 0, json.dumps(result), "")


class NamedEnvironmentRunReportTests(unittest.TestCase):
    """Check actual approved-plan/run-report flow with a sandbox-off named env."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.project_dir = self.root / "project"
        self.project_dir.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        executable = self.bin / "xsolla"
        executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        executable.chmod(0o755)
        self.config_path = self.home / ".xsolla.json"
        self.config_path.write_text(
            json.dumps({
                "version": "1",
                "default_environment": "dev",
                "environments": {
                    "dev": {"merchant_id": 12345, "project_id": 67890, "sandbox": True},
                    "test": {"merchant_id": 12345, "project_id": 67890, "sandbox": False},
                },
            }, indent=2),
            encoding="utf-8",
        )
        self.config_before = self.config_path.read_bytes()
        self.brief = json.loads(EXAMPLE_BRIEF.read_text(encoding="utf-8"))
        self.brief["site"]["slug"] = "named-environment-report-test"
        self.brief["pages"] = [
            {"name": "Home", "path": "/", "blocks": ["header", "footer"]}
        ]
        self.brief["catalog"] = {"groups": [], "featured_skus": []}
        self.brief_path = self.root / "brief.json"
        self.brief_path.write_text(json.dumps(self.brief, indent=2), encoding="utf-8")
        self.approved = apply_plan.build_plan(self.brief)
        self.approved_path = self.root / "approved-plan.json"
        self.approved_path.write_text(json.dumps(self.approved, indent=2), encoding="utf-8")
        self.cli = FakeShopBuilderCli(self.brief)
        self.boundary = NamedEnvironmentApplyBoundary(self.cli)

    def invoke(self, extra: list[str]) -> tuple[int, str, str]:
        argv = [
            "apply_plan.py",
            str(self.brief_path),
            "--approved-plan",
            str(self.approved_path),
            "--confirmation-id",
            self.approved["confirmation_id"],
            *extra,
        ]
        with (
            contextlib.chdir(self.project_dir),
            mock.patch.dict(
                os.environ,
                {"HOME": str(self.home), "PATH": f"{self.bin}:{os.environ.get('PATH', '')}"},
            ),
            mock.patch("subprocess.run", side_effect=self.boundary),
            mock.patch.dict(apply_plan.RUN_AUTH, {"logged_in": False, "context": None}),
        ):
            return capture_main(apply_plan.main, argv)

    def test_bootstrap_run_report_preserves_and_checks_selected_environment(self) -> None:
        code, output, error = self.invoke([])
        self.assertEqual(0, code, error)
        report = json.loads(output)
        self.assertEqual("bootstrap-complete", report["status"])
        self.assertEqual("test", report["context"]["cli_environment"])
        report_path = self.root / "run-report.json"
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        before = len(self.cli.calls)

        code, _, error = self.invoke(["--run-report", str(report_path)])
        self.assertEqual(1, code)
        self.assertIn("--backup-dir is required", error)
        self.assertEqual(("list-websites",), self.cli.calls[-1][1:2])
        writes = {
            "create-website", "create-block", "set-landing-type", "add-page",
            "add-language", "add-block", "update-block", "move-block",
        }
        self.assertFalse(any(call[1] in writes for call in self.cli.calls[before:]))
        targeted = [call for call in self.boundary.calls if call["args"] != ("config", "list")]
        self.assertTrue(targeted)
        self.assertTrue(all(call["environment"] == "test" for call in targeted), targeted)
        self.assertTrue(all(
            call["explicit"] or (
                call["environment"] == "dev" and call["args"] == ("config", "list")
            )
            for call in self.boundary.calls
        ))
        self.assertEqual(self.config_before, self.config_path.read_bytes())

    def test_tampered_run_report_context_stops_before_target_reads(self) -> None:
        code, output, error = self.invoke([])
        self.assertEqual(0, code, error)
        report = json.loads(output)
        report["context"]["cli_environment"] = "staging"
        report_path = self.root / "tampered-run-report.json"
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        cli_calls_before = len(self.cli.calls)
        self.boundary.calls.clear()

        code, _, error = self.invoke(["--run-report", str(report_path)])
        self.assertEqual(1, code)
        self.assertIn("differs from the earlier run report", error)
        writes = {
            "create-website", "create-block", "set-landing-type", "add-page",
            "add-language", "add-block", "update-block", "move-block",
        }
        self.assertFalse(any(call[1] in writes for call in self.cli.calls[cli_calls_before:]))
        self.assertTrue(self.boundary.calls)
        self.assertFalse(any(call["args"][:2] == ("config", "set") for call in self.boundary.calls))
        self.assertEqual(self.config_before, self.config_path.read_bytes())


def reconciled_landing(landing: dict, plan: dict) -> dict:
    """Return the landing as block reconciliation leaves it, keeping object paths."""
    final = copy.deepcopy(landing)
    page_ids = [target["page_id"] for target in plan["navigation"]]
    for page_plan in plan["pages"]:
        page = apply_plan.page_for_path(final, page_plan["path"])
        blocks = []
        for module in page_plan["blocks"]:
            block = {"_id": f"{page['_id']}-{module}", "module": module}
            if module == "header":
                buttons = {f"nav-{index}": page_id for index, page_id in enumerate(page_ids)}
                block["values"] = {
                    "rightComponents": list(buttons),
                    "components": {
                        button: {
                            "type": "button",
                            "button": {"action": {"action": "page", "pageId": page_id}},
                        }
                        for button, page_id in buttons.items()
                    },
                }
            if module == "newStore":
                block["components"] = [
                    {
                        "enable": True,
                        "section": {
                            "item": {"group": section["external_id"], "type": section["type"]}
                        },
                        "card": {"selectedLayoutType": section["layout"]},
                    }
                    for section in plan["catalog_sections"]
                ]
            blocks.append(block)
        page["blocks"] = blocks
    return final


class ObjectPagePathTests(unittest.TestCase):
    def setUp(self) -> None:
        self.brief = json.loads(EXAMPLE_BRIEF.read_text(encoding="utf-8"))

    def run_apply(
        self, cli: FakeShopBuilderCli, plan: dict, can_create_layout: bool = True
    ) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            argv = [
                "apply_plan.py",
                str(EXAMPLE_BRIEF),
                "--approved-plan",
                approved_plan_file(directory, plan),
                "--confirmation-id",
                plan["confirmation_id"],
            ]
            with (
                mock.patch.dict(apply_plan.RUN_AUTH, {"logged_in": False, "context": None}),
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(apply_plan, "run_preflight"),
                mock.patch.object(
                    apply_plan, "cli_can_create_layout", return_value=can_create_layout
                ),
                mock.patch.object(apply_plan, "run_json", side_effect=cli),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                code = apply_plan.main()
                self.recorded_context = apply_plan.RUN_AUTH["context"]
        return code, stdout.getvalue(), stderr.getvalue()

    def test_page_path_accepts_string_and_object_shapes(self) -> None:
        self.assertEqual("/", apply_plan.page_path({"path": "/"}))
        self.assertEqual("/news", apply_plan.page_path({"path": object_path("/news")}))
        for page in (
            {"path": {"type": "static"}},
            {"path": {"pathSegment": 1}},
            {"path": None},
            {},
            "/",
            None,
        ):
            with self.subTest(page=page):
                self.assertIsNone(apply_plan.page_path(page))

    def test_page_for_path_resolves_mixed_path_shapes(self) -> None:
        structure = {
            "pages": [
                {"_id": "home", "path": "/"},
                {"_id": "store", "path": object_path("/store")},
                {"_id": "unreadable", "path": {"type": "static"}},
            ]
        }
        self.assertEqual("home", apply_plan.page_for_path(structure, "/")["_id"])
        self.assertEqual("store", apply_plan.page_for_path(structure, "/store")["_id"])
        self.assertIsNone(apply_plan.page_for_path(structure, "/about"))

    def test_plan_binds_object_paths_and_reports_string_extra_pages(self) -> None:
        structure = {
            "_id": "landing",
            "pages": [
                {"_id": "home", "path": object_path("/"), "blocks": []},
                {"_id": "legacy", "name": "Legacy", "path": "/legacy", "blocks": []},
            ],
        }
        plan = apply_plan.build_plan(self.brief, structure)
        self.assertEqual("home", plan["pages"][0]["page_id"])
        self.assertEqual(
            [{"page_id": "legacy", "name": "Legacy", "path": "/legacy"}],
            plan["current_state"]["extra_pages"],
        )

    def test_plan_rejects_the_same_path_in_both_shapes(self) -> None:
        structure = {
            "pages": [
                {"_id": "one", "path": "/", "blocks": []},
                {"_id": "two", "path": object_path("/"), "blocks": []},
            ]
        }
        with self.assertRaisesRegex(ValueError, "duplicate path /"):
            apply_plan.build_plan(self.brief, structure)

    def test_plan_rejects_a_page_without_a_readable_path(self) -> None:
        structure = {"pages": [{"_id": "one", "path": {"type": "static"}, "blocks": []}]}
        with self.assertRaisesRegex(ValueError, "object with a path"):
            apply_plan.build_plan(self.brief, structure)

    def test_new_landing_resolves_object_path_after_add_page(self) -> None:
        cli = FakeShopBuilderCli(self.brief)
        code, stdout, stderr = self.run_apply(cli, apply_plan.build_plan(self.brief))
        self.assertEqual(0, code, stderr)
        report = json.loads(stdout)
        self.assertEqual("bootstrap-complete", report["status"])
        self.assertEqual(["/"], report["created_pages"])
        self.assertEqual(object_path("/"), cli.landing["pages"][0]["path"])
        add_page = next(call for call in cli.calls if call[1] == "add-page")
        self.assertEqual("/", add_page[add_page.index("--path") + 1])
        project = self.brief["project"]
        self.assertEqual(
            {
                "merchant_id": project["merchant_id"],
                "project_id": project["project_id"],
                "sandbox": False,
            },
            self.recorded_context,
        )

    def test_new_landing_on_cli_without_create_block_applies_the_warned_plan(self) -> None:
        plan = apply_plan.build_plan(self.brief, can_create_layout=False)
        self.assertIn(render_plan.LAYOUT_WARNING, plan["warnings"])
        cli = FakeShopBuilderCli(self.brief)
        code, stdout, stderr = self.run_apply(
            cli, plan, can_create_layout=False
        )
        self.assertEqual(0, code, stderr)
        report = json.loads(stdout)
        self.assertEqual("bootstrap-complete", report["status"])
        self.assertIsNone(report["layout_id"])
        self.assertNotIn("create-block", [call[1] for call in cli.calls])

    def test_rerun_on_object_path_landing_passes_plan_and_verify(self) -> None:
        cli = FakeShopBuilderCli(self.brief)
        code, _, stderr = self.run_apply(cli, apply_plan.build_plan(self.brief))
        self.assertEqual(0, code, stderr)

        plan = apply_plan.build_plan(self.brief, {"ok": True, "data": cli.landing})
        self.assertEqual("page-1", plan["pages"][0]["page_id"])
        self.assertEqual([], plan["current_state"]["extra_pages"])

        final = reconciled_landing(cli.landing, plan)
        self.assertEqual(object_path("/"), final["pages"][0]["path"])
        result = verify_structure.verify(plan, {"ok": True, "data": final}, cli.module_of)
        self.assertTrue(result["ok"], result["errors"])

    def test_structure_verifier_reports_missing_object_path_page(self) -> None:
        plan = {
            "target": {"merchant_id": 100, "project_id": 200, "slug": "shop"},
            "locales": ["en-US"],
            "pages": [
                {"path": "/", "blocks": ["header"]},
                {"path": "/store", "blocks": ["header"]},
            ],
        }
        structure = {
            "merchantId": 100,
            "projectId": 200,
            "domain": "shop",
            "type": "store",
            "published": None,
            "languages": ["en-US"],
            "pages": [
                {"path": object_path("/"), "blocks": [{"_id": "h", "module": "header"}]},
                {"path": object_path("/about"), "blocks": [{"_id": "a", "module": "header"}]},
            ],
        }
        result = verify_structure.verify(plan, structure)
        self.assertIn(
            "page paths differ: expected ['/', '/store'], got ['/', '/about']",
            result["errors"],
        )


class CustomCodeReportTests(unittest.TestCase):
    def apply_to_existing_site(
        self, blocks: list[str], hidden_by_run: list[str] | None = None
    ) -> dict:
        brief = json.loads(EXAMPLE_BRIEF.read_text(encoding="utf-8"))
        brief["content"]["page_overrides"] = [
            {"name": "Home", "path": "/", "blocks": blocks}
        ]
        slug = brief["site"]["slug"]
        cli = FakeShopBuilderCli(brief)
        cli("shopbuilder", "create-website", "--name", "Shop", "--slug", slug, "--type", "topup")
        cli("shopbuilder", "set-landing-type", "--slug", slug, "--type", "store")
        cli("shopbuilder", "add-page", "--slug", slug, "--name", "Home", "--path", "/")
        saved = copy.deepcopy(cli.landing)
        plan = apply_plan.build_plan(brief, saved)

        def reconciled(slug: str, landing_id: str, page: dict) -> dict:
            return {
                "path": page["path"],
                "page_id": page["page_id"],
                "blocks": page["blocks"],
                "removed_blocks": 0,
                "hidden_custom_code": hidden_by_run or [],
            }

        stdout, stderr = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            brief_path = Path(directory) / "brief.json"
            brief_path.write_text(json.dumps(brief), encoding="utf-8")
            argv = [
                "apply_plan.py",
                str(brief_path),
                "--approved-plan",
                approved_plan_file(directory, plan),
                "--confirmation-id",
                plan["confirmation_id"],
                "--backup-dir",
                directory,
            ]
            with (
                mock.patch.dict(apply_plan.RUN_AUTH, {"logged_in": False, "context": None}),
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(apply_plan, "run_preflight"),
                mock.patch.object(apply_plan, "cli_can_create_layout", return_value=True),
                mock.patch.object(apply_plan, "run_json", side_effect=cli),
                mock.patch.object(apply_plan, "verified_backup", return_value=True),
                mock.patch.object(apply_plan, "backup_structure", return_value=saved),
                mock.patch.object(apply_plan, "reconcile_page", side_effect=reconciled),
                mock.patch.object(apply_plan, "apply_navigation", return_value=[]),
                mock.patch.object(apply_plan, "wire_catalog_sections", return_value=[]),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                code = apply_plan.main()
        self.assertEqual(0, code, stderr.getvalue())
        return json.loads(stdout.getvalue())

    def test_final_report_tells_the_user_to_fill_custom_code(self) -> None:
        report = self.apply_to_existing_site(
            ["header", "html", "footer"], hidden_by_run=["new-html"]
        )
        self.assertEqual("implemented-phases-applied", report["status"])
        self.assertEqual(
            [
                "The Custom code block is added empty and hidden; paste your code and "
                "make the block visible in the Site Builder editor."
            ],
            report["warnings"],
        )

    def test_final_report_has_no_custom_code_line_for_a_block_already_there(self) -> None:
        report = self.apply_to_existing_site(["header", "html", "footer"], hidden_by_run=[])
        self.assertEqual([], report["warnings"])

    def test_final_report_has_no_custom_code_line_without_the_block(self) -> None:
        report = self.apply_to_existing_site(["header", "footer"])
        self.assertEqual([], report["warnings"])


class FakePage:
    """One landing page whose blocks change with add-block, move-block and update-block."""

    def __init__(self, blocks: list[dict], apply_hidden: bool = True) -> None:
        self.blocks = blocks
        self.apply_hidden = apply_hidden
        self.updates: list[dict] = []

    def structure(self, slug: str) -> dict:
        return {
            "pages": [
                {"_id": "home", "path": object_path("/"), "blocks": copy.deepcopy(self.blocks)}
            ]
        }

    def run_json(self, *args: str) -> object:
        options = dict(zip(args[2::2], args[3::2]))
        if args[1] == "add-block":
            module = options["--block"]
            self.blocks.append({"_id": f"new-{module}", "module": module, "hidden": False})
        elif args[1] == "move-block":
            block = self.blocks.pop(int(options["--source"]))
            self.blocks.insert(int(options["--destination"]), block)
        elif args[1] == "update-block":
            payload = json.loads(options["--data"])
            self.updates.append(payload)
            for change in payload.values():
                for block in self.blocks:
                    if block["_id"] == change["id"] and self.apply_hidden:
                        for patch in change["patches"]:
                            block[patch["path"][0]] = patch["value"]
        else:
            raise AssertionError(f"unexpected CLI call: {args}")
        return {"ok": True}

    def reconcile(self, desired: list[str]) -> dict:
        plan = {"name": "Home", "path": "/", "blocks": desired, "removals": []}
        with (
            mock.patch.object(apply_plan, "structure", side_effect=self.structure),
            mock.patch.object(apply_plan, "run_json", side_effect=self.run_json),
        ):
            return apply_plan.reconcile_page("shop", "landing", plan)


class CustomCodeHidingTests(unittest.TestCase):
    def test_reconciliation_hides_the_custom_code_block_it_adds(self) -> None:
        page = FakePage(
            [
                {"_id": "header", "module": "header", "hidden": False},
                {"_id": "footer", "module": "footer", "hidden": False},
            ]
        )
        result = page.reconcile(["header", "html", "footer"])
        self.assertEqual(["new-html"], result["hidden_custom_code"])
        self.assertEqual(["header", "html", "footer"], result["blocks"])
        self.assertEqual(
            [
                {
                    "hideCustomCode": {
                        "type": "block",
                        "id": "new-html",
                        "patches": [{"op": "replace", "path": ["hidden"], "value": True}],
                    }
                }
            ],
            page.updates,
        )
        self.assertTrue(next(b for b in page.blocks if b["_id"] == "new-html")["hidden"])

    def test_reconciliation_leaves_an_existing_custom_code_block_as_set(self) -> None:
        page = FakePage(
            [
                {"_id": "header", "module": "header", "hidden": False},
                {"_id": "user-code", "module": "html", "hidden": False},
                {"_id": "footer", "module": "footer", "hidden": False},
            ]
        )
        result = page.reconcile(["header", "html", "faq", "footer"])
        self.assertEqual([], result["hidden_custom_code"])
        self.assertEqual([], page.updates)
        self.assertFalse(next(b for b in page.blocks if b["_id"] == "user-code")["hidden"])

    def test_reconciliation_stops_when_the_new_custom_code_block_stays_visible(self) -> None:
        page = FakePage(
            [
                {"_id": "header", "module": "header", "hidden": False},
                {"_id": "footer", "module": "footer", "hidden": False},
            ],
            apply_hidden=False,
        )
        with self.assertRaisesRegex(RuntimeError, "could not hide the new Custom code block"):
            page.reconcile(["header", "html", "footer"])


class FakePreflightCli:
    """Read-only `xsolla` stand-in for preflight; any other call fails the test."""

    def __init__(self, site: dict | None = None, modules: dict | None = None) -> None:
        self.site = site
        self.modules = modules or {}
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *args: str) -> object:
        self.calls.append(args)
        if args == ("config", "list"):
            return {"merchant_id": 12345, "project_id": 67890}
        if args == ("auth", "list-account"):
            return {
                "accounts": [{"context": "publisher", "active": True, "expired": False}]
            }
        if args[:2] == ("shopbuilder", "list-websites"):
            sites = [{"_id": "landing-1", "domain": "space-legends-shop"}]
            return {"ok": True, "data": sites if self.site else []}
        if args[:2] == ("shopbuilder", "get-structure"):
            return {"ok": True, "data": copy.deepcopy(self.site)}
        if args[:2] == ("shopbuilder", "get-block"):
            return {"ok": True, "data": {"module": self.modules[args[-1]]}}
        if args[:2] == ("catalog", "list-item-groups"):
            return {"ok": True, "data": []}
        raise AssertionError(f"unexpected CLI call: {args}")


class CommonLayoutPreflightTests(unittest.TestCase):
    def run_preflight(
        self, cli: FakePreflightCli, can_create_layout: bool
    ) -> tuple[int, str, str, mock.Mock]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(sys, "argv", ["preflight.py", str(EXAMPLE_BRIEF)]),
            mock.patch.object(preflight.shutil, "which", return_value="xsolla"),
            mock.patch.object(preflight, "run_json", side_effect=cli),
            mock.patch.object(
                preflight, "cli_can_create_layout", return_value=can_create_layout
            ) as has_command,
            mock.patch.object(preflight, "cli_reads_page_scopes", return_value=True),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            code = preflight.main()
        return code, stdout.getvalue(), stderr.getvalue(), has_command

    def test_new_site_on_cli_without_create_block_skips_the_layout_step(self) -> None:
        cli = FakePreflightCli()
        code, stdout, stderr, has_command = self.run_preflight(cli, can_create_layout=False)
        self.assertEqual(0, code, stderr)
        self.assertIn(
            "The Xsolla CLI can't add the common layout to a site, so the site is built "
            "without it. A site without the common layout won't open in the Editor, Publish "
            "or private preview.",
            stderr,
        )
        self.assertEqual("skip", json.loads(stdout)["target"]["layout_step"])
        has_command.assert_called_once_with()

    def test_missing_groups_fail_but_still_print_the_read_back(self) -> None:
        brief = json.loads(EXAMPLE_BRIEF.read_text(encoding="utf-8"))
        brief["catalog"]["groups"] = [
            {"external_id": "gem-packs", "type": "virtual_currency", "placement": "primary"}
        ]
        stdout, stderr = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "brief.json"
            path.write_text(json.dumps(brief), encoding="utf-8")
            with (
                mock.patch.object(sys, "argv", ["preflight.py", str(path)]),
                mock.patch.object(preflight.shutil, "which", return_value="xsolla"),
                mock.patch.object(preflight, "run_json", side_effect=FakePreflightCli()),
                mock.patch.object(preflight, "cli_can_create_layout", return_value=True),
                mock.patch.object(preflight, "cli_reads_page_scopes", return_value=True),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                code = preflight.main()
        self.assertEqual(1, code)
        result = json.loads(stdout.getvalue())
        self.assertFalse(result["ok"])
        self.assertEqual(
            [{"external_id": "gem-packs", "type": "virtual_currency"}],
            result["catalog"]["missing_groups"],
        )
        self.assertEqual([], result["catalog"]["verified_groups"])
        self.assertEqual("create", result["target"]["layout_step"])
        self.assertIn("virtual_currency:gem-packs", stderr.getvalue())

    def test_new_site_on_cli_with_create_block_passes(self) -> None:
        code, stdout, stderr, _ = self.run_preflight(
            FakePreflightCli(), can_create_layout=True
        )
        self.assertEqual(0, code, stderr)
        target = json.loads(stdout)["target"]
        self.assertIsNone(target["common_layout_id"])
        self.assertEqual("create", target["layout_step"])

    def test_a_published_site_stops_before_the_catalog_read(self) -> None:
        site = {"pages": [], "layouts": [], "blocks": [], "published": True}
        cli = FakePreflightCli(site)
        code, stdout, stderr, _ = self.run_preflight(cli, can_create_layout=True)
        self.assertEqual(1, code)
        self.assertEqual("", stdout)
        self.assertIn("the target site is published", stderr)
        self.assertNotIn(("catalog", "list-item-groups", "--project-id", "67890"), cli.calls)

    def test_a_non_test_environment_in_the_brief_is_a_plan_warning(self) -> None:
        brief = json.loads(EXAMPLE_BRIEF.read_text(encoding="utf-8"))
        self.assertFalse(
            any("marks this project" in w for w in render_plan.build_plan(brief)["warnings"])
        )
        for environment in ("test", "production"):
            brief["project"]["environment"] = environment
            warnings = render_plan.build_plan(brief)["warnings"]
            self.assertEqual(
                environment == "production",
                any("marks this project as 'production'" in w for w in warnings),
                environment,
            )

    def test_published_state_is_read_from_the_site(self) -> None:
        for value, published in ((None, False), (False, False), (True, True), (1, True)):
            with self.subTest(value=value):
                self.assertEqual(published, apply_plan.is_published({"published": value}))
        apply_plan.refuse_published({"published": None})
        with self.assertRaisesRegex(RuntimeError, "Nothing was written"):
            apply_plan.refuse_published({"published": True})

    def test_existing_site_without_common_layout_skips_without_create_block(self) -> None:
        site = {"pages": [], "layouts": ["side-id"], "blocks": ["side-id"]}
        cli = FakePreflightCli(site, {"side-id": "side-by-side-layout"})
        code, stdout, stderr, _ = self.run_preflight(cli, can_create_layout=False)
        self.assertEqual(0, code, stderr)
        self.assertEqual("skip", json.loads(stdout)["target"]["layout_step"])

    def test_partner_site_with_common_layout_passes_without_create_block(self) -> None:
        site = {
            "pages": [],
            "layouts": ["side-id", "common-id"],
            "blocks": ["side-id", "common-id"],
        }
        cli = FakePreflightCli(
            site, {"side-id": "side-by-side-layout", "common-id": "common-layout"}
        )
        code, stdout, stderr, has_command = self.run_preflight(
            cli, can_create_layout=False
        )
        self.assertEqual(0, code, stderr)
        target = json.loads(stdout)["target"]
        self.assertEqual("common-id", target["common_layout_id"])
        self.assertEqual("present", target["layout_step"])
        has_command.assert_not_called()
        self.assertNotIn("create-block", [call[1] for call in cli.calls])

    def test_apply_stops_before_any_write_when_preflight_fails(self) -> None:
        stderr = io.StringIO()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        plan = apply_plan.build_plan(json.loads(EXAMPLE_BRIEF.read_text(encoding="utf-8")))
        argv = [
            "apply_plan.py",
            str(EXAMPLE_BRIEF),
            "--approved-plan",
            approved_plan_file(directory.name, plan),
            "--confirmation-id",
            plan["confirmation_id"],
        ]
        with (
            mock.patch.object(sys, "argv", argv),
            mock.patch.object(
                apply_plan,
                "run_preflight",
                side_effect=RuntimeError("CLI sandbox must be disabled for Shop Builder"),
            ),
            mock.patch.object(apply_plan, "run_json") as run_json,
            contextlib.redirect_stderr(stderr),
        ):
            self.assertEqual(1, apply_plan.main())
        self.assertIn("CLI sandbox must be disabled", stderr.getvalue())
        run_json.assert_not_called()

    def test_the_block_catalog_says_whether_the_layout_can_be_created(self) -> None:
        # What CLI 1.10.0 answers today: create-block refuses the layout modules.
        refused = {
            "ok": True,
            "data": {
                "blocks": [{"module": "faq", "uiName": "FAQs"}],
                "cannotCreate": [
                    "header — auto-created with every site; modify via update_block",
                    "common-layout — auto-created with every site",
                    "side-by-side-layout — auto-created with every site",
                ],
            },
        }
        allowed = {"ok": True, "data": {"blocks": [], "cannotCreate": ["store — deprecated"]}}
        cases = (
            (refused, False),
            (allowed, True),
            # A layout that only starts with the same word is another module.
            ({"ok": True, "data": {"cannotCreate": ["common-layout-v2 — x"]}}, True),
            # An answer in another shape is not a yes.
            ({"ok": True, "data": {"blocks": []}}, False),
            ({"ok": True, "data": []}, False),
            # Nor are entries in another shape, whatever module they name.
            ({"ok": True, "data": {"cannotCreate": [{"module": "common-layout"}]}}, False),
            ({"ok": True, "data": {"cannotCreate": [{"module": "faq"}]}}, False),
            # The module's name counts with any separator after it, or none.
            ({"ok": True, "data": {"cannotCreate": ["common-layout: auto-created"]}}, False),
            ({"ok": True, "data": {"cannotCreate": ["common-layout"]}}, False),
        )
        for answer, expected in cases:
            with self.subTest(answer=answer):
                run = mock.Mock(return_value=answer)
                self.assertIs(expected, preflight.cli_can_create_layout(run))
                run.assert_called_once_with("shopbuilder", "list-block-modules")

    def test_a_cli_without_the_block_catalog_cannot_create_the_layout(self) -> None:
        # An older CLI has no list-block-modules: the call fails, the step is skipped.
        run = mock.Mock(side_effect=RuntimeError("unknown command"))
        self.assertIs(False, preflight.cli_can_create_layout(run))
        with mock.patch.object(
            preflight, "run_json", side_effect=RuntimeError("returned invalid JSON")
        ) as run_json:
            self.assertIs(False, preflight.cli_can_create_layout())
        run_json.assert_called_once_with("shopbuilder", "list-block-modules")

    def test_a_missing_cli_cannot_create_the_layout(self) -> None:
        # With no `xsolla` on PATH the call raises OSError, not RuntimeError.
        run = mock.Mock(side_effect=FileNotFoundError("xsolla"))
        self.assertIs(False, preflight.cli_can_create_layout(run))

    def test_render_without_the_cli_still_prints_the_warned_plan(self) -> None:
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(sys, "argv", ["render_plan.py", str(EXAMPLE_BRIEF)]),
            # render_plan.main() imports its CLI helpers from preflight when it runs.
            mock.patch("preflight.run_json", side_effect=FileNotFoundError("xsolla")),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            code = render_plan.main()
        self.assertEqual(0, code, stderr.getvalue())
        self.assertIn(render_plan.LAYOUT_WARNING, json.loads(stdout.getvalue())["warnings"])

    def test_render_of_an_existing_site_without_the_cli_stops_cleanly(self) -> None:
        # get-structure lists a site layout by ID only, so its module is read with
        # get-block. With no CLI that read raises OSError too: a message, no traceback.
        brief = json.loads(EXAMPLE_BRIEF.read_text(encoding="utf-8"))
        site, _ = publisher_template_site(brief)
        stdout, stderr = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            structure_path = Path(directory) / "structure.json"
            structure_path.write_text(json.dumps({"ok": True, "data": site}), encoding="utf-8")
            argv = ["render_plan.py", str(EXAMPLE_BRIEF), "--structure", str(structure_path)]
            with (
                mock.patch.object(sys, "argv", argv),
                mock.patch("preflight.run_json", side_effect=FileNotFoundError("xsolla")),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                code = render_plan.main()
        self.assertEqual(1, code)
        self.assertEqual("", stdout.getvalue())
        self.assertIn("xsolla", stderr.getvalue())


NO_OWN_HEADER = (
    "Page / has no header block of its own. Sites created from a Publisher Account "
    "template keep the header in the common layout, and assembly can't build on them "
    "yet. Nothing was written."
)
READ_COMMANDS = {
    ("config", "list"),
    ("shopbuilder", "list-websites"),
    ("shopbuilder", "get-structure"),
    ("shopbuilder", "get-block"),
}


def publisher_template_site(brief: dict, own_header: bool = False) -> tuple[dict, dict]:
    """Masked get-structure of a site created from a Publisher Account template.

    The shape comes from a real export; IDs, copy and account data are replaced.
    Page "/" has no header of its own: the header and footer sit in the common
    layout. Returns the structure and the modules get-block reports for site blocks.
    """
    page_blocks = [
        ("lead", None),
        ("newStore", None),
        ("federated", "sb-daily-reward"),
        ("federated", "sb-offer-chain"),
        ("newStore", None),
        ("rewards", None),
        ("newStore", None),
        ("promocodes", None),
        ("federated", "offerwall-block"),
        ("faq", None),
        ("lead", None),
    ]
    if own_header:
        page_blocks.insert(0, ("header", None))
    blocks = []
    for index, (module, federated_id) in enumerate(page_blocks, start=1):
        block = {"_id": f"page-block-{index}", "module": module, "hidden": False}
        if federated_id is not None:
            block["values"] = {"blockId": federated_id}
        blocks.append(block)
    site_modules = {
        "layout-header": "header",
        "layout-footer": "footer",
        "layout-1": "common-layout",
    }
    site = {
        "_id": "landing-1",
        "domain": brief["site"]["slug"],
        "merchantId": brief["project"]["merchant_id"],
        "projectId": brief["project"]["project_id"],
        "type": "store",
        "published": None,
        "languages": ["en-US"],
        "pages": [
            {
                "_id": "page-1",
                "name": "Main page",
                "path": object_path("/"),
                "blocks": blocks,
            }
        ],
        "layouts": ["layout-1"],
        "blocks": [block["_id"] for block in blocks] + list(site_modules),
    }
    return site, site_modules


class PublisherTemplateSiteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.brief = json.loads(EXAMPLE_BRIEF.read_text(encoding="utf-8"))

    def fake_cli(self, own_header: bool) -> FakeShopBuilderCli:
        cli = FakeShopBuilderCli(self.brief)
        cli.landing, cli.site_modules = publisher_template_site(self.brief, own_header)
        return cli

    def run_render(
        self,
        site: dict,
        can_create_layout: bool = True,
        cli: FakeShopBuilderCli | None = None,
    ) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            structure_path = Path(directory) / "structure.json"
            structure_path.write_text(
                json.dumps({"ok": True, "data": site}), encoding="utf-8"
            )
            argv = ["render_plan.py", str(EXAMPLE_BRIEF), "--structure", str(structure_path)]
            # render_plan.main() imports its CLI helpers from preflight when it runs.
            with (
                mock.patch.object(sys, "argv", argv),
                mock.patch("preflight.cli_can_create_layout", return_value=can_create_layout),
                mock.patch(
                    "preflight.run_json",
                    side_effect=cli or AssertionError("unexpected CLI call"),
                ),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                code = render_plan.main()
        return code, stdout.getvalue(), stderr.getvalue()

    def run_apply(self, cli: FakeShopBuilderCli) -> tuple[int, str, str, mock.Mock]:
        saved = copy.deepcopy(cli.landing)
        plan = apply_plan.build_plan(self.brief, saved)

        def reconciled(slug: str, landing_id: str, page: dict) -> dict:
            return {
                "path": page["path"],
                "page_id": page["page_id"],
                "blocks": page["blocks"],
                "removed_blocks": len(page["removals"]),
                "hidden_custom_code": [],
            }

        stdout, stderr = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            argv = [
                "apply_plan.py",
                str(EXAMPLE_BRIEF),
                "--approved-plan",
                approved_plan_file(directory, plan),
                "--confirmation-id",
                plan["confirmation_id"],
                "--backup-dir",
                directory,
            ]
            with (
                mock.patch.dict(apply_plan.RUN_AUTH, {"logged_in": False, "context": None}),
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(apply_plan, "run_preflight"),
                mock.patch.object(apply_plan, "cli_can_create_layout", return_value=True),
                mock.patch.object(apply_plan, "run_json", side_effect=cli),
                mock.patch.object(apply_plan, "verified_backup", return_value=True),
                mock.patch.object(apply_plan, "backup_structure", return_value=saved),
                mock.patch.object(
                    apply_plan, "reconcile_page", side_effect=reconciled
                ) as reconcile,
                mock.patch.object(apply_plan, "apply_navigation", return_value=[]),
                mock.patch.object(apply_plan, "wire_catalog_sections", return_value=[]),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                code = apply_plan.main()
        return code, stdout.getvalue(), stderr.getvalue(), reconcile

    def writes(self, cli: FakeShopBuilderCli) -> list[tuple[str, ...]]:
        return [call for call in cli.calls if call[:2] not in READ_COMMANDS]

    def test_render_builds_on_a_template_page(self) -> None:
        site, _ = publisher_template_site(self.brief)
        code, stdout, stderr = self.run_render(site)
        self.assertEqual(0, code, stderr)
        page = json.loads(stdout)["pages"][0]
        self.assertEqual("layout", page["site_header"])
        blocks = page["blocks"]
        # The header and footer stay in the site layout.
        self.assertNotIn("header", blocks)
        self.assertNotIn("footer", blocks)
        # The template's hero stands in for leadGameSales, and is kept.
        self.assertEqual("lead", blocks[0])
        self.assertNotIn("leadGameSales", blocks)
        # The daily rewards block is kept: the kit can't add one back.
        self.assertEqual("sb-daily-reward", blocks[1])
        self.assertEqual(1, blocks.count("newStore"))
        removed = {(r["block_id"], r["module"], r["reason"]) for r in page["removals"]}
        self.assertIn(("page-block-9", "offerwall-block", "not in confirmed page plan"), removed)
        self.assertIn(("page-block-11", "lead", "duplicate module"), removed)
        self.assertIn(("page-block-5", "newStore", "duplicate module"), removed)
        self.assertIn(("page-block-7", "newStore", "duplicate module"), removed)
        self.assertNotIn("page-block-1", {r["block_id"] for r in page["removals"]})

    def test_apply_builds_on_a_template_site_in_one_run(self) -> None:
        cli = self.fake_cli(own_header=False)
        code, stdout, stderr, reconcile = self.run_apply(cli)
        self.assertEqual(0, code, stderr)
        self.assertEqual("implemented-phases-applied", json.loads(stdout)["status"])
        self.assertEqual(["/"], [call.args[2]["path"] for call in reconcile.call_args_list])
        # The template already has its common layout: none is created.
        self.assertNotIn("create-block", [call[1] for call in cli.calls if len(call) > 1])

    def test_site_whose_page_has_its_own_header_renders_and_applies(self) -> None:
        site, _ = publisher_template_site(self.brief, own_header=True)
        code, stdout, stderr = self.run_render(site)
        self.assertEqual(0, code, stderr)
        page = json.loads(stdout)["pages"][0]
        self.assertEqual("page-1", page["page_id"])
        self.assertNotIn("site_header", page)

        cli = self.fake_cli(own_header=True)
        code, stdout, stderr, reconcile = self.run_apply(cli)
        self.assertEqual(0, code, stderr)
        self.assertEqual("implemented-phases-applied", json.loads(stdout)["status"])
        self.assertEqual(["/"], [call.args[2]["path"] for call in reconcile.call_args_list])

    def test_render_on_cli_without_create_block_finds_the_layout_by_get_block(self) -> None:
        cli = self.fake_cli(own_header=True)
        code, stdout, stderr = self.run_render(cli.landing, can_create_layout=False, cli=cli)
        self.assertEqual(0, code, stderr)
        self.assertNotIn(render_plan.LAYOUT_WARNING, json.loads(stdout)["warnings"])
        slug = self.brief["site"]["slug"]
        self.assertEqual(
            [("shopbuilder", "get-block", "--slug", slug, "--block-id", "layout-1")],
            cli.calls,
        )

    def test_a_redesigned_header_counts_as_the_pages_own_header(self) -> None:
        # What add-page seeds on a new site: federated blocks of the redesigned set.
        site = {
            "pages": [
                {
                    "_id": "page-1",
                    "path": object_path("/"),
                    "blocks": [
                        {
                            "_id": f"block-{name}",
                            "module": "federated",
                            "values": {"blockId": f"_site-builder-classic_{name}"},
                        }
                        for name in ("header", "lead-gs", "game-packs", "footer-v3")
                    ],
                }
            ],
            "layouts": [],
            "blocks": [],
        }
        render_plan.require_header_source([{"path": "/"}], site)
        # Without it the page has no header at all, as on any site with no layout.
        site["pages"][0]["blocks"].pop(0)
        with self.assertRaisesRegex(ValueError, "^Page / has no header block of its own"):
            render_plan.require_header_source([{"path": "/"}], site)

    def test_header_source_rules(self) -> None:
        site, _ = publisher_template_site(self.brief)
        one_page = [{"path": "/"}]
        render_plan.require_header_source(one_page, site)
        render_plan.require_header_source(one_page + [{"path": "/store"}], site)
        site["layouts"] = []
        with self.assertRaisesRegex(ValueError, "^Page / has no header block of its own"):
            render_plan.require_header_source(one_page, site)
        own, _ = publisher_template_site(self.brief, own_header=True)
        render_plan.require_header_source(one_page + [{"path": "/store"}], own)

    def multi_page_brief(self, faq: bool = True) -> dict:
        brief = copy.deepcopy(self.brief)
        brief["site"]["preset"] = "pc-multi-page"
        brief["game"]["platforms"] = ["pc"]
        if faq:
            brief["content"]["faq"] = [{"question": "<h4>Q</h4>", "answer": "<p>A</p>"}]
        return brief

    def test_a_page_the_plan_would_add_empty_is_left_out(self) -> None:
        site, _ = publisher_template_site(self.brief)
        plan = render_plan.build_plan(self.multi_page_brief(faq=False), site)
        self.assertEqual(["/", "/store"], [page["path"] for page in plan["pages"]])
        warnings = plan["warnings"]
        self.assertTrue(any(w.startswith("Page /about would have no sections") for w in warnings))

    def test_a_multi_page_plan_builds_on_a_template_site(self) -> None:
        site, _ = publisher_template_site(self.brief)
        plan = render_plan.build_plan(self.multi_page_brief(), site)
        pages = {page["path"]: page for page in plan["pages"]}
        self.assertEqual(["/", "/store", "/about"], list(pages))
        for path, page in pages.items():
            with self.subTest(path):
                self.assertEqual("layout", page["site_header"])
                self.assertNotIn("header", page["blocks"])
                self.assertNotIn("footer", page["blocks"])
        # The pages the plan adds lose the header and footer `add-page` gives them.
        for path in ("/store", "/about"):
            self.assertIn("header", pages[path]["template_removals"])
            self.assertIn("footer", pages[path]["template_removals"])
        self.assertEqual("lead", pages["/"]["blocks"][0])

    def test_the_rerun_drops_the_header_add_page_gave_a_new_page(self) -> None:
        brief = self.multi_page_brief()
        site, _ = publisher_template_site(self.brief)
        approved = render_plan.build_plan(brief, copy.deepcopy(site))
        created = []
        for path in ("/store", "/about"):
            blocks = [
                {"_id": f"{path[1:]}-{module}", "module": module, "values": {}}
                for module in render_plan.NEW_PAGE_TEMPLATE
            ]
            created.extend(block["_id"] for block in blocks)
            site["pages"].append({"_id": f"page{path}", "path": path, "blocks": blocks})
        plan = render_plan.build_plan(brief, site, frozenset(created))
        store = next(page for page in plan["pages"] if page["path"] == "/store")
        self.assertEqual("layout", store["site_header"])
        removed = {(r["module"], r["reason"]) for r in store["removals"]}
        self.assertIn(("header", "template block on a page this assembly created"), removed)
        self.assertIn(("footer", "template block on a page this assembly created"), removed)
        report = {
            "approved_confirmation_id": approved["confirmation_id"],
            "slug": plan["target"]["slug"],
            "landing_id": plan["current_state"]["landing_id"],
            "created_blocks": {"/store": created},
        }
        self.assertEqual([], render_plan.approval_changes(approved, plan, report))

    def test_navigation_names_the_pages_to_link_in_the_editor(self) -> None:
        site, _ = publisher_template_site(self.brief)
        plan = render_plan.build_plan(self.multi_page_brief(), site)
        with mock.patch.object(
            apply_plan, "run_json", return_value={"ok": True, "data": copy.deepcopy(site)}
        ):
            results = apply_plan.apply_navigation(self.brief["site"]["slug"], "landing-1", plan)
        self.assertEqual(3, len(results))
        self.assertIn("link it to /, /store, /about", results[0]["skipped"])

    def test_a_site_the_kit_built_is_not_a_template_site(self) -> None:
        # Only a layout at site level, and a page that lost its header: not a template.
        site, _ = publisher_template_site(self.brief)
        site["blocks"] = [b for b in site["blocks"] if b not in ("layout-header", "layout-footer")]
        self.assertFalse(render_plan.is_template_site(site, [{"path": "/"}]))
        site, _ = publisher_template_site(self.brief)
        self.assertTrue(render_plan.is_template_site(site, [{"path": "/"}]))

    def test_template_liveops_blocks_stay_on_a_multi_page_home(self) -> None:
        site, _ = publisher_template_site(self.brief)
        plan = render_plan.build_plan(self.multi_page_brief(), site)
        home = plan["pages"][0]
        self.assertEqual(
            ["lead", "sb-daily-reward", "sb-offer-chain", "rewards", "promocodes"],
            home["blocks"][:5],
        )
        removed = {removal["module"] for removal in home["removals"]}
        self.assertFalse(removed & {"sb-offer-chain", "rewards", "promocodes"})

    def test_a_malformed_structure_is_a_clean_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "structure.pages must be a list"):
            render_plan.build_plan(self.brief, {"_id": "x", "pages": None})

    def test_a_stopped_page_phase_reports_the_pages_and_blocks_it_made(self) -> None:
        site, _ = publisher_template_site(self.brief)
        calls = {"add-page": 0}

        def cli(*args: str) -> object:
            if args[:2] == ("shopbuilder", "get-structure"):
                return {"ok": True, "data": copy.deepcopy(site)}
            if args[:2] == ("shopbuilder", "add-page"):
                calls["add-page"] += 1
                if calls["add-page"] == 2:
                    raise RuntimeError("add-page failed")
                path = args[args.index("--path") + 1]
                site["pages"].append({"_id": "page-store", "path": path, "blocks": [
                    {"_id": f"store-{m}", "module": m} for m in ("header", "footer")]})
                return {"ok": True, "data": {}}
            raise AssertionError(args)

        pages = [{"name": "Store", "path": "/store"}, {"name": "About", "path": "/about"}]
        progress = {"created_block_ids": set(), "created_pages": []}
        with (
            mock.patch.object(apply_plan, "run_json", side_effect=cli),
            mock.patch.dict(apply_plan.RUN_PROGRESS, progress, clear=True),
        ):
            with self.assertRaisesRegex(RuntimeError, "add-page failed"):
                apply_plan.add_missing_pages("template-shop", pages)
            self.assertEqual(["/store"], apply_plan.RUN_PROGRESS["created_pages"])
            self.assertEqual(
                {"store-header", "store-footer"}, apply_plan.RUN_PROGRESS["created_block_ids"]
            )
            report = apply_plan.stopped_partway_report(
                {**apply_plan.RUN_PROGRESS, "approved_confirmation_id": "x",
                 "slug": "s", "landing_id": "l"}, "add-page failed")
        self.assertEqual(["/store"], report["created_pages"])
        self.assertEqual(["store-footer", "store-header"], report["created_block_ids"])

    def test_navigation_skips_the_shared_template_header(self) -> None:
        site, _ = publisher_template_site(self.brief)
        plan = render_plan.build_plan(self.brief, site)
        calls = []

        def cli(*args: str) -> object:
            calls.append(args)
            if args[:2] == ("shopbuilder", "get-structure"):
                return {"ok": True, "data": copy.deepcopy(site)}
            raise AssertionError(f"unexpected CLI call: {args}")

        with mock.patch.object(apply_plan, "run_json", side_effect=cli):
            results = apply_plan.apply_navigation(self.brief["site"]["slug"], "landing-1", plan)
        self.assertEqual("site layout", results[0]["header"])
        self.assertIn("Editor", results[0]["skipped"])
        self.assertEqual([], [call for call in calls if call[1] != "get-structure"])

WRITE_COMMANDS = {
    "create-website",
    "set-landing-type",
    "add-page",
    "add-language",
    "create-block",
    "add-block",
    "move-block",
    "update-block",
}


class NativePlanIdentityTests(unittest.TestCase):
    """A plan for a site made of native blocks keeps its confirmation ID.

    The IDs were taken before assembly learned Shop Builder's redesigned blocks, and that
    work must not move them: a yes given for a native site stays valid. When a native
    plan is meant to change, update the ID in the same commit and say why.
    """

    def setUp(self) -> None:
        self.brief = json.loads(EXAMPLE_BRIEF.read_text(encoding="utf-8"))

    def test_a_template_site_plan_keeps_its_id(self) -> None:
        site, _ = publisher_template_site(self.brief)
        plan = render_plan.build_plan(self.brief, site)
        self.assertEqual("sha256:1a2a50e6af85", plan["confirmation_id"])

    def test_a_new_native_page_plan_keeps_its_id(self) -> None:
        blocks = [
            {"_id": f"block-{index}", "module": module}
            for index, module in enumerate(render_plan.NEW_PAGE_TEMPLATE, start=1)
        ]
        site = {
            "_id": "landing-1",
            "layouts": [],
            "blocks": [block["_id"] for block in blocks],
            "pages": [{"_id": "page-1", "name": "Home", "path": "/", "blocks": blocks}],
        }
        plan = render_plan.build_plan(self.brief, site)
        self.assertEqual("sha256:a5dee758db83", plan["confirmation_id"])


class OneApprovalTests(unittest.TestCase):
    """A new site's second run reuses the developer's yes only when the plan is covered."""

    def setUp(self) -> None:
        self.brief = json.loads(EXAMPLE_BRIEF.read_text(encoding="utf-8"))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.approved = apply_plan.build_plan(self.brief)
        self.approved_path = self.root / "approved-plan.json"
        self.approved_path.write_text(json.dumps(self.approved, indent=2), encoding="utf-8")
        self.cli = FakeShopBuilderCli(self.brief)

    def apply(
        self,
        *extra: str,
        brief: dict | None = None,
        confirmation_id: str | None = None,
        navigation_error: str | None = None,
    ) -> tuple[int, dict | None, str, mock.Mock]:
        brief_path = self.root / "brief.json"
        brief_path.write_text(json.dumps(brief or self.brief), encoding="utf-8")
        argv = [
            "apply_plan.py",
            str(brief_path),
            "--approved-plan",
            str(self.approved_path),
            "--confirmation-id",
            confirmation_id or self.approved["confirmation_id"],
            *extra,
        ]
        backup = copy.deepcopy(self.cli.landing)

        def reconciled(slug: str, landing_id: str, page: dict) -> dict:
            return {
                "path": page["path"],
                "page_id": page["page_id"],
                "blocks": page["blocks"],
                "removed_blocks": len(page["removals"]),
                "added_block_ids": [],
                "hidden_custom_code": [],
            }

        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            mock.patch.dict(apply_plan.RUN_AUTH, {"logged_in": False, "context": None}),
            mock.patch.object(sys, "argv", argv),
            mock.patch.object(apply_plan, "run_preflight"),
            mock.patch.object(apply_plan, "cli_can_create_layout", return_value=True),
            mock.patch.object(apply_plan, "run_json", side_effect=self.cli),
            mock.patch.object(apply_plan, "verified_backup", return_value=True),
            mock.patch.object(apply_plan, "backup_structure", return_value=backup),
            mock.patch.object(
                apply_plan, "reconcile_page", side_effect=reconciled
            ) as reconcile,
            mock.patch.object(
                apply_plan,
                "apply_navigation",
                return_value=[],
                side_effect=RuntimeError(navigation_error) if navigation_error else None,
            ),
            mock.patch.object(apply_plan, "wire_catalog_sections", return_value=[]),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            code = apply_plan.main()
        # A run prints a report when it finishes, and when it stops after writing.
        report = json.loads(stdout.getvalue()) if stdout.getvalue().strip() else None
        return code, report, stderr.getvalue(), reconcile

    def bootstrap(self) -> Path:
        code, report, stderr, _ = self.apply()
        self.assertEqual(0, code, stderr)
        path = self.root / "run1-report.json"
        path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return path

    def writes(self) -> list[tuple[str, ...]]:
        return [call for call in self.cli.calls if call[1:2] and call[1] in WRITE_COMMANDS]

    def test_bootstrap_plan_shows_template_removals_and_the_public_preview(self) -> None:
        # A new site is a redesign site, where a store page is made with its own type.
        # That page comes with five stores and two heroes: one of each stays.
        home = self.approved["pages"][0]
        self.assertEqual(["header", "leadGameSales", "newStore", "footer"], home["blocks"])
        self.assertEqual(
            "sb-daily-reward sb-offer-chain newStore newStore rewards newStore newStore "
            "promocodes social-quests offerwall-block faq leadGameSales".split(),
            home["template_removals"],
        )
        self.assertIn("faq", home["template_removals"])
        self.assertEqual("anyone with the link", self.approved["preview"]["access"])

    def test_bootstrap_report_lists_the_blocks_it_created(self) -> None:
        report = json.loads(self.bootstrap().read_text(encoding="utf-8"))
        self.assertEqual("bootstrap-complete", report["status"])
        self.assertEqual(self.approved["confirmation_id"], report["approved_confirmation_id"])
        self.assertEqual(
            {"/": ["scaffold-header", "scaffold-footer"]}, report["created_blocks"]
        )

    def test_second_run_under_the_same_yes_applies_a_covered_plan(self) -> None:
        run_report = self.bootstrap()
        code, report, stderr, reconcile = self.apply(
            "--run-report", str(run_report), "--backup-dir", str(self.root)
        )
        self.assertEqual(0, code, stderr)
        self.assertEqual("implemented-phases-applied", report["status"])
        self.assertEqual(self.approved["confirmation_id"], report["approved_confirmation_id"])
        self.assertNotEqual(self.approved["confirmation_id"], report["confirmation_id"])
        self.assertEqual(1, reconcile.call_count)

    def test_second_run_refuses_to_remove_a_block_the_plan_never_showed(self) -> None:
        run_report = self.bootstrap()
        self.cli.landing["pages"][0]["blocks"].insert(
            1, {"_id": "user-html", "module": "html"}
        )
        writes_before = len(self.writes())
        code, _, stderr, reconcile = self.apply(
            "--run-report", str(run_report), "--backup-dir", str(self.root)
        )
        self.assertEqual(1, code)
        self.assertIn("removes the html block user-html on /", stderr)
        self.assertIn("Nothing was written", stderr)
        reconcile.assert_not_called()
        self.assertEqual(writes_before, len(self.writes()))

    def test_apply_requires_the_approved_plan(self) -> None:
        argv = [
            "apply_plan.py",
            str(EXAMPLE_BRIEF),
            "--confirmation-id",
            self.approved["confirmation_id"],
        ]
        with (
            mock.patch.object(sys, "argv", argv),
            mock.patch.object(apply_plan, "run_json", side_effect=self.cli),
            contextlib.redirect_stderr(io.StringIO()) as stderr,
            self.assertRaises(SystemExit),
        ):
            apply_plan.main()
        self.assertIn("--approved-plan", stderr.getvalue())
        self.assertEqual([], self.cli.calls)

    def test_a_re_rendered_plan_saved_as_the_approved_one_is_refused(self) -> None:
        run_report = self.bootstrap()
        self.cli.landing["pages"][0]["blocks"].insert(
            1, {"_id": "user-html", "module": "html"}
        )
        report = json.loads(run_report.read_text(encoding="utf-8"))
        rerendered = render_plan.build_plan(
            self.brief, self.cli.landing, render_plan.created_block_ids(report)
        )
        self.assertIn("user-html", [r["block_id"] for r in rerendered["pages"][0]["removals"]])
        self.approved_path.write_text(json.dumps(rerendered), encoding="utf-8")
        writes_before = len(self.writes())
        code, _, stderr, reconcile = self.apply(
            "--run-report",
            str(run_report),
            "--backup-dir",
            str(self.root),
            confirmation_id=rerendered["confirmation_id"],
        )
        self.assertEqual(1, code)
        self.assertIn("the run report belongs to another approval", stderr)
        reconcile.assert_not_called()
        self.assertEqual(writes_before, len(self.writes()))

    def test_second_run_without_the_first_runs_report_needs_a_new_yes(self) -> None:
        self.bootstrap()
        code, _, stderr, reconcile = self.apply("--backup-dir", str(self.root))
        self.assertEqual(1, code)
        self.assertIn("pass the earlier run's report", stderr)
        reconcile.assert_not_called()

    def test_second_run_with_a_changed_brief_needs_a_new_yes(self) -> None:
        run_report = self.bootstrap()
        changed = copy.deepcopy(self.brief)
        changed["catalog"]["groups"][0]["placement"] = "secondary"
        code, _, stderr, reconcile = self.apply(
            "--run-report", str(run_report), "--backup-dir", str(self.root), brief=changed
        )
        self.assertEqual(1, code)
        self.assertIn("the catalog sections changed", stderr)
        self.assertIn("the shop brief changed", stderr)
        reconcile.assert_not_called()

    def test_an_edited_approved_plan_is_refused_before_any_call(self) -> None:
        edited = copy.deepcopy(self.approved)
        edited["pages"][0]["blocks"].remove("newStore")
        self.approved_path.write_text(json.dumps(edited), encoding="utf-8")
        code, _, stderr, _ = self.apply()
        self.assertEqual(1, code)
        self.assertIn("changed after it was rendered", stderr)
        self.assertEqual([], self.cli.calls)

    def test_confirmation_id_must_be_the_approved_plans(self) -> None:
        code, _, stderr, _ = self.apply(confirmation_id="sha256:000000000000")
        self.assertEqual(1, code)
        self.assertIn("does not match the approved plan", stderr)
        self.assertEqual([], self.writes())

    def test_template_blocks_the_first_run_created_are_removed_not_preserved(self) -> None:
        site = {
            "_id": "landing-1",
            "pages": [
                {
                    "_id": "page-1",
                    "path": "/",
                    "blocks": [
                        {"_id": "t-header", "module": "header"},
                        {"_id": "t-faq", "module": "faq"},
                        {"_id": "t-footer", "module": "footer"},
                    ],
                }
            ],
        }
        preserved = render_plan.build_plan(self.brief, site)["pages"][0]
        self.assertEqual(["t-faq"], [b["block_id"] for b in preserved["preserved_blocks"]])

        created = frozenset({"t-header", "t-faq", "t-footer"})
        page = render_plan.build_plan(self.brief, site, created)["pages"][0]
        self.assertEqual([], page["preserved_blocks"])
        self.assertNotIn("faq", page["blocks"])
        self.assertEqual(
            [
                {
                    "block_id": "t-faq",
                    "module": "faq",
                    "reason": "template block on a page this assembly created",
                }
            ],
            page["removals"],
        )

    def test_render_says_whether_the_approval_covers_the_plan(self) -> None:
        run_report = self.bootstrap()
        structure_path = self.root / "structure.json"

        def render() -> str:
            structure_path.write_text(json.dumps(self.cli.landing), encoding="utf-8")
            argv = [
                "render_plan.py",
                str(EXAMPLE_BRIEF),
                "--structure",
                str(structure_path),
                "--approved-plan",
                str(self.approved_path),
                "--run-report",
                str(run_report),
            ]
            stderr = io.StringIO()
            with (
                mock.patch.object(sys, "argv", argv),
                # render_plan.main() imports its CLI helpers from preflight when it runs.
                mock.patch("preflight.cli_can_create_layout", return_value=True),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(stderr),
            ):
                self.assertEqual(0, render_plan.main())
            return stderr.getvalue()

        self.assertEqual("Covered by the approved plan.\n", render())
        self.cli.landing["pages"][0]["blocks"].insert(
            1, {"_id": "user-html", "module": "html"}
        )
        self.assertIn("Needs a new yes: it removes the html block user-html on /", render())

        report = json.loads(run_report.read_text(encoding="utf-8"))
        rerendered = render_plan.build_plan(
            self.brief, self.cli.landing, render_plan.created_block_ids(report)
        )
        self.approved_path.write_text(json.dumps(rerendered), encoding="utf-8")
        self.assertEqual(
            "Needs a new yes: the run report belongs to another approval\n", render()
        )


    def save(self, name: str, report: dict) -> Path:
        path = self.root / name
        path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return path

    def stop_second_run_partway(self) -> tuple[Path, dict]:
        run_report = self.bootstrap()
        code, report, stderr, _ = self.apply(
            "--run-report",
            str(run_report),
            "--backup-dir",
            str(self.root),
            navigation_error="authentication still fails",
        )
        self.assertEqual(1, code)
        self.assertIn("authentication still fails", stderr)
        return run_report, report

    def test_a_run_that_stops_partway_prints_a_report_bound_to_the_yes(self) -> None:
        run_report, report = self.stop_second_run_partway()
        first = json.loads(run_report.read_text(encoding="utf-8"))
        self.assertEqual(render_plan.STOPPED_PARTWAY, report["status"])
        self.assertFalse(report["operation_succeeded"])
        self.assertEqual(self.approved["confirmation_id"], report["approved_confirmation_id"])
        self.assertEqual(self.brief["site"]["slug"], report["slug"])
        self.assertEqual("landing-1", report["landing_id"])
        self.assertEqual(
            sorted(render_plan.created_block_ids(first)), report["created_block_ids"]
        )
        self.assertFalse(report["published"])

    def test_rerun_after_a_partial_run_is_covered_by_the_same_yes(self) -> None:
        _, report = self.stop_second_run_partway()
        partial = self.save("partial-report.json", report)
        self.assertEqual(
            report, render_plan.load_run_report(partial)
        )
        code, final, stderr, _ = self.apply(
            "--run-report", str(partial), "--backup-dir", str(self.root)
        )
        self.assertEqual(0, code, stderr)
        self.assertEqual("implemented-phases-applied", final["status"])
        self.assertEqual(self.approved["confirmation_id"], final["approved_confirmation_id"])

    def test_a_partial_report_from_another_approval_needs_a_new_yes(self) -> None:
        _, report = self.stop_second_run_partway()
        report["approved_confirmation_id"] = "sha256:000000000000"
        partial = self.save("partial-report.json", report)
        code, _, stderr, _ = self.apply(
            "--run-report", str(partial), "--backup-dir", str(self.root)
        )
        self.assertEqual(1, code)
        self.assertIn("belongs to another approval", stderr)

    def test_a_failed_run_without_the_partial_status_is_not_a_run_report(self) -> None:
        path = self.save("failed.json", {"operation_succeeded": False, "status": "error"})
        with self.assertRaises(ValueError):
            render_plan.load_run_report(path)

    def test_a_taken_slug_stops_before_any_page_is_written(self) -> None:
        cli = self.cli
        create = cli.__call__

        def taken_slug(*args: str) -> object:
            if args[1:2] == ("create-website",):
                result = create(*args)
                cli.landing["domain"] = f"{self.brief['site']['slug']}-0f4f"
                return result
            return create(*args)

        self.cli = mock.Mock(side_effect=taken_slug)
        code, report, stderr, _ = self.apply()
        self.assertEqual(1, code)
        self.assertIsNone(report)
        self.assertIn(f"as {self.brief['site']['slug']}-0f4f", stderr)
        self.assertIn("that slug is taken", stderr)
        self.assertNotIn(
            "add-page", [call[1] for call in cli.calls if len(call) > 1]
        )

def load_patch_backgrounds():
    path = ROOT / "scripts" / "patch_backgrounds.py"
    spec = importlib.util.spec_from_file_location("patch_backgrounds_for_tests", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


patch_backgrounds = load_patch_backgrounds()


class OpaqueColorTests(unittest.TestCase):
    """An opaque background color hides the block's image (render rules)."""

    def test_only_clearly_opaque_colors_count(self) -> None:
        for color in ("#000", "#0e6fd6", "#0E6FD6FF", "#000f", "rgb(1, 2, 3)", "rgba(0,0,0,1)"):
            with self.subTest(color=color):
                self.assertTrue(patch_backgrounds.is_opaque(color))
        for color in ("rgba(0, 0, 0, 0)", "rgba(0,0,0,0.4)", "#00000080", "transparent", "black"):
            with self.subTest(color=color):
                self.assertFalse(patch_backgrounds.is_opaque(color))

    def blocks(self, image: str) -> dict:
        return {"hero": {"values": {"background": {"img": image, "color": "rgba(0,0,0,0)"}}}}

    def refused(self, fixes: list[dict], image: str) -> list[str]:
        return patch_backgrounds.refused_fixes(
            fixes, self.blocks(image), frozenset({"hero"}), {"https://cdn.example/a.webp"}
        )

    def test_an_opaque_color_over_an_image_is_refused(self) -> None:
        errors = self.refused(
            [{"block_id": "hero", "leaf": "color", "value": "#101820"}],
            "https://cdn.example/a.webp",
        )
        self.assertEqual(1, len(errors))
        self.assertIn("would hide the block's image", errors[0])

    def test_a_tint_with_alpha_over_an_image_is_allowed(self) -> None:
        self.assertEqual(
            [],
            self.refused(
                [{"block_id": "hero", "leaf": "color", "value": "rgba(16, 24, 32, 0.5)"}],
                "https://cdn.example/a.webp",
            ),
        )

    def test_an_opaque_color_is_allowed_when_the_image_is_cleared(self) -> None:
        fixes = [
            {"block_id": "hero", "leaf": "img", "value": ""},
            {"block_id": "hero", "leaf": "color", "value": "#101820"},
        ]
        self.assertEqual([], self.refused(fixes, "https://cdn.example/a.webp"))
        self.assertEqual(
            [],
            self.refused([{"block_id": "hero", "leaf": "color", "value": "#101820"}], ""),
        )

class BackgroundFixTests(unittest.TestCase):
    """Background fixes after the visual review touch only blocks the assembly created."""

    def setUp(self) -> None:
        self.brief = json.loads(EXAMPLE_BRIEF.read_text(encoding="utf-8"))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        approved = apply_plan.build_plan(self.brief)
        (self.root / "approved-plan.json").write_text(json.dumps(approved), encoding="utf-8")
        (self.root / "brief.json").write_text(json.dumps(self.brief), encoding="utf-8")
        report = {
            "operation_succeeded": True,
            "approved_confirmation_id": approved["confirmation_id"],
            "slug": self.brief["site"]["slug"],
            "landing_id": "landing-1",
            "created_blocks": {"/": ["new-hero"]},
        }
        (self.root / "run1-report.json").write_text(json.dumps(report), encoding="utf-8")
        self.uploaded = "https://cdn.example/landing-1/hero.webp"
        (self.root / "assets.json").write_text(
            json.dumps({"ok": True, "data": [{"url": self.uploaded, "type": "image"}]}),
            encoding="utf-8",
        )
        background = {"enable": True, "type": "color", "color": "rgba(0, 0, 0, 0)"}
        self.site = {
            "_id": "landing-1",
            "pages": [
                {
                    "_id": "page-1",
                    "path": "/",
                    "blocks": [
                        {
                            "_id": "new-hero",
                            "module": "leadGameSales",
                            "values": {"background": dict(background)},
                        },
                        {
                            "_id": "old-faq",
                            "module": "faq",
                            "values": {
                                "background": {
                                    **background,
                                    "gradient": {"angle": 180, "from": "#000", "to": "#222"},
                                }
                            },
                        },
                    ],
                }
            ],
        }
        self.calls: list[tuple[str, ...]] = []

    def cli(self, *args: str) -> dict:
        self.calls.append(args)
        change = json.loads(args[args.index("--data") + 1])["background"]
        block = next(
            block
            for page in self.site["pages"]
            for block in page["blocks"]
            if block["_id"] == change["id"]
        )
        for patch in change["patches"]:
            block["values"]["background"][patch["path"][-1]] = patch["value"]
        return {"ok": True, "data": {}}

    def run_fixes(self, fixes: list[dict], backup: dict | None = None) -> tuple[int, str]:
        (self.root / "fixes.json").write_text(json.dumps(fixes), encoding="utf-8")
        argv = [
            "patch_backgrounds.py",
            str(self.root / "brief.json"),
            "--approved-plan",
            str(self.root / "approved-plan.json"),
            "--run-report",
            str(self.root / "run1-report.json"),
            "--backup-dir",
            str(self.root),
            "--fixes",
            str(self.root / "fixes.json"),
        ]
        saved = copy.deepcopy(self.site if backup is None else backup)
        stderr = io.StringIO()
        with (
            mock.patch.object(sys, "argv", argv),
            mock.patch.object(patch_backgrounds, "run_preflight"),
            mock.patch.object(patch_backgrounds, "check_cli_context"),
            mock.patch.object(patch_backgrounds, "verified_backup", return_value=True),
            mock.patch.object(patch_backgrounds, "backup_structure", return_value=saved),
            mock.patch.object(
                patch_backgrounds, "structure", side_effect=lambda slug: copy.deepcopy(self.site)
            ),
            mock.patch.object(patch_backgrounds, "run_json", side_effect=self.cli),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(stderr),
        ):
            code = patch_backgrounds.main()
        return code, stderr.getvalue()

    def test_patches_a_background_leaf_on_a_block_the_assembly_created(self) -> None:
        tint = "rgba(10, 12, 40, 0.6)"
        code, stderr = self.run_fixes(
            [{"block_id": "new-hero", "leaf": "color", "value": tint}]
        )
        self.assertEqual(0, code, stderr)
        self.assertEqual(1, len(self.calls))
        change = json.loads(self.calls[0][self.calls[0].index("--data") + 1])["background"]
        self.assertEqual(
            [{"op": "replace", "path": ["values", "background", "color"], "value": tint}],
            change["patches"],
        )
        self.assertEqual(tint, self.site["pages"][0]["blocks"][0]["values"]["background"]["color"])

    def test_refuses_a_block_that_existed_before_the_assembly(self) -> None:
        code, stderr = self.run_fixes(
            [{"block_id": "old-faq", "leaf": "color", "value": "#000000"}]
        )
        self.assertEqual(1, code)
        self.assertIn("old-faq existed before this assembly", stderr)
        self.assertEqual([], self.calls)

    def test_refuses_anything_but_a_background_leaf(self) -> None:
        code, stderr = self.run_fixes([{"block_id": "new-hero", "leaf": "title", "value": "x"}])
        self.assertEqual(1, code)
        self.assertIn("this script handles only background leaves", stderr)
        self.assertEqual([], self.calls)

    def test_an_image_must_be_uploaded_to_the_site(self) -> None:
        code, stderr = self.run_fixes(
            [{"block_id": "new-hero", "leaf": "img", "value": "https://elsewhere.example/a.png"}]
        )
        self.assertEqual(1, code)
        self.assertIn("img is not an asset of this site", stderr)
        self.assertEqual([], self.calls)

        code, stderr = self.run_fixes(
            [{"block_id": "new-hero", "leaf": "img", "value": self.uploaded}]
        )
        self.assertEqual(0, code, stderr)
        self.assertEqual(
            self.uploaded, self.site["pages"][0]["blocks"][0]["values"]["background"]["img"]
        )

    def test_a_gradient_must_have_the_shape_of_one_on_the_site(self) -> None:
        code, stderr = self.run_fixes(
            [{"block_id": "new-hero", "leaf": "gradient", "value": {"css": "linear-gradient()"}}]
        )
        self.assertEqual(1, code)
        self.assertIn("gradient doesn't match the shape", stderr)
        self.assertEqual([], self.calls)

        fade = {"angle": 180, "from": "#101030", "to": "rgba(16, 16, 48, 0)"}
        code, stderr = self.run_fixes([{"block_id": "new-hero", "leaf": "gradient", "value": fade}])
        self.assertEqual(0, code, stderr)
        change = json.loads(self.calls[0][self.calls[0].index("--data") + 1])["background"]
        self.assertEqual(
            [{"op": "add", "path": ["values", "background", "gradient"], "value": fade}],
            change["patches"],
        )

    def test_refuses_when_the_site_changed_after_the_backup(self) -> None:
        older = copy.deepcopy(self.site)
        older["pages"][0]["blocks"].pop()
        code, stderr = self.run_fixes(
            [{"block_id": "new-hero", "leaf": "color", "value": "#000000"}], backup=older
        )
        self.assertEqual(1, code)
        self.assertIn("changed after the backup", stderr)
        self.assertEqual([], self.calls)


if __name__ == "__main__":
    unittest.main()

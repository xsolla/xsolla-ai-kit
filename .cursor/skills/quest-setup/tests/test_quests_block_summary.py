"""Tests for scripts/quests_block_summary.py. Never runs the CLI or reaches the network."""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import quests_block_summary as qbs  # noqa: E402

PAGE_ID = "page-1"


def structure(hidden: bool = False) -> dict:
    quests_block = {
        "_id": "block-q",
        "hidden": hidden,
        "module": "federated",
        "values": {
            "host": "https://cdn.example.com/site-builder-modules/_quest-platform_quests-block/0.1.0/",
            "internalBlockValues": {
                "maxQuests": 3,
                "layout": {"showHeading": True},
                "questIds": ["q-b", "q-a", "q-x"],
                "overrides": {"q-a": {"titleRef": "L:title-a"}},
                "translations": {"heading": "L:head"},
            },
            "resources": {"localizedValues": {
                "L:head": {"texts": {"enable": True, "id": "L:t-head"}},
                "L:title-a": {"texts": {"enable": True, "id": "L:t-title-a"}},
            }},
        },
    }
    return {
        "merchantId": "1",
        "projectId": "2",
        "pages": [{"_id": PAGE_ID, "name": "Main", "blocks": [{"values": {"host": "other"}}, quests_block]}],
    }


LOCALIZATION = {
    "common": {"L:t-head": {"translations": {"en-US": "Daily quests"}}},
    "pages": {PAGE_ID: {"texts": {"L:t-title-a": {"translations": {"en-US": "<p>Win &amp; earn</p>"}}}}},
}
QUESTS = {
    "q-a": {"id": "q-a", "name": "Win 3 matches", "is_public": True},
    "q-b": {"id": "q-b", "name": "Collect 10 crystals", "is_public": False},
}


class SummarizeTest(unittest.TestCase):
    def test_block_fields_and_order(self) -> None:
        [block] = qbs.summarize(structure(), LOCALIZATION, QUESTS)
        self.assertEqual(block["page"], "Main")
        self.assertEqual((block["position"], block["blocks_on_page"]), (2, 2))
        self.assertFalse(block["hidden"])
        self.assertEqual(block["max_quests"], 3)
        self.assertEqual(block["heading"], "Daily quests")
        self.assertEqual(block["page_modules"][1], {
            "position": 2,
            "module_id": qbs.BLOCK_ID,
            "is_quests": True,
        })
        self.assertNotIn("cdn.xsolla.net", json.dumps(block["page_modules"]))
        names = [q["quest_name"] for q in block["quests"]]
        self.assertEqual(names, ["Collect 10 crystals", "Win 3 matches", None])
        self.assertEqual(block["quests"][1]["card_title"], "Win & earn")
        self.assertEqual(block["quests"][1]["overridden"], ["title"])
        self.assertFalse(block["quests"][0]["public"])
        self.assertFalse(block["quests"][2]["found"])

    def test_ids_for_the_brief(self) -> None:
        [block] = qbs.summarize(structure(), LOCALIZATION, QUESTS)
        self.assertEqual(block["block_id"], "block-q")
        self.assertEqual([q["quest_id"] for q in block["quests"]], ["q-b", "q-a", "q-x"])

    def test_hidden_and_no_quest_access(self) -> None:
        [block] = qbs.summarize(structure(hidden=True), {}, None)
        self.assertTrue(block["hidden"])
        self.assertIsNone(block["heading"])
        self.assertNotIn("public", block["quests"][0])

    def test_saved_appearance_is_allowlisted_and_normalized(self) -> None:
        saved = structure()
        values = saved["pages"][0]["blocks"][1]["values"]
        values["version"] = "0.2.5-qp-3256.0"
        internal = values["internalBlockValues"]
        internal["themeId"] = "custom"
        internal["backpackAction"] = "overlay"
        internal["themeAppearance"] = {
            "site-builder": {"buttonStyle": "theme-default", "futurePreset": "secret"},
            "xsolla-pages": {"cardAlign": "center"},
            "custom": {
                "version": 1,
                "baseThemeId": "xsolla-pages",
                "palette": {"accent": "#123456", "futureColor": "secret"},
                "typography": {
                    "headingFont": {"loadedFont": "Hosted Heading"},
                    "bodyLineHeight": 1.239,
                },
                "geometry": {"railInset": 0, "columns": 3},
                "futureField": "secret",
            },
            "futureTheme": {"private": "secret"},
        }
        [block] = qbs.summarize(saved, LOCALIZATION, QUESTS)
        appearance = block["appearance"]
        self.assertEqual(appearance["module_id"], qbs.BLOCK_ID)
        self.assertEqual(appearance["version"], "0.2.5-qp-3256.0")
        self.assertEqual(appearance["theme_id"], "custom")
        self.assertEqual(appearance["theme_id_status"], "known")
        self.assertNotIn("backpack_action", appearance)
        self.assertNotIn("backpackAction", json.dumps(appearance))
        self.assertNotIn('"overlay"', json.dumps(appearance))
        self.assertEqual(appearance["presets"]["site-builder"]["buttonStyle"], "theme-default")
        self.assertEqual(appearance["custom"]["palette"], {"accent": "#123456"})
        self.assertEqual(
            appearance["custom"]["typography"]["headingFont"],
            {"loadedFont": "Hosted Heading"},
        )
        self.assertEqual(appearance["custom"]["typography"]["bodyLineHeight"], 1.24)
        self.assertTrue(appearance["unrecognized_saved_fields_present"])
        self.assertNotIn("futureField", appearance["custom"])
        self.assertNotIn("secret", json.dumps(appearance))

    def test_unknown_saved_theme_and_invalid_values_are_not_exposed(self) -> None:
        saved = structure()
        internal = saved["pages"][0]["blocks"][1]["values"]["internalBlockValues"]
        internal["themeId"] = {"unexpected": "secret"}
        internal["backpackAction"] = "unknown"
        internal["themeAppearance"] = {
            "custom": {
                "palette": {"accent": "url(secret)"},
                "typography": {"bodyLineHeight": 10**400},
            }
        }
        [block] = qbs.summarize(saved, LOCALIZATION, QUESTS)
        appearance = block["appearance"]
        self.assertEqual(appearance["theme_id_status"], "unsupported")
        self.assertIsNone(appearance["theme_id"])
        self.assertNotIn("backpack_action_status", appearance)
        self.assertNotIn("backpackAction", json.dumps(appearance))
        self.assertNotIn("unknown", json.dumps(appearance))
        self.assertIn("themeAppearance.custom.palette.accent", appearance["invalid_saved_fields"])
        self.assertIn("themeAppearance.custom.typography.bodyLineHeight", appearance["invalid_saved_fields"])
        self.assertNotIn("bodyLineHeight", appearance["custom"].get("typography", {}))
        self.assertNotIn("secret", json.dumps(appearance))

    def test_no_quests_block(self) -> None:
        site = {"pages": [{"_id": PAGE_ID, "name": "Main", "blocks": [{"values": {"host": "x"}}]}]}
        self.assertEqual(qbs.summarize(site, LOCALIZATION, QUESTS), [])


class LookupCompletenessTests(unittest.TestCase):
    def setUp(self) -> None:
        # No real credential resolution, URL construction or network calls.
        self.creds = mock.Mock(merchant_id="1", project_id="2")
        for name, replacement in (
            ("resolve_credentials", mock.Mock(return_value=self.creds)),
            ("get_quests_page", mock.Mock()),
        ):
            patcher = mock.patch.object(qbs, name, replacement)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)

    def summarize_lookup(self, lookup) -> dict:
        return qbs.site_summary(
            lambda args: {"ok": True, "data": LOCALIZATION},
            lambda merchant, project: lookup,
            "my-test-site", [], {"ok": True, "data": structure()},
        )

    def test_budget_exhaustion_is_partial_and_missing_cards_are_unknown(self) -> None:
        pages = []
        for page in range(5):
            records = [
                {"id": f"other-{page}-{index}", "name": "Other quest", "is_public": True}
                for index in range(50)
            ]
            if page == 0:
                records[0] = QUESTS["q-a"]
                records[1] = QUESTS["q-b"]
            pages.append({"data": records, "total": 300})
        self.get_quests_page.side_effect = pages
        lookup = qbs.fetch_quests("1", "2")
        self.assertEqual(self.get_quests_page.call_count, 5)
        result = self.summarize_lookup(lookup)
        self.assertEqual(result["quest_names"], "partial")
        self.assertFalse(lookup.complete)
        self.assertEqual(len(lookup.quests), 250)
        cards = result["blocks"][0]["quests"]
        self.assertNotIn("found", cards[2])
        self.assertNotIn("public", cards[2])
        self.assertTrue(cards[1]["found"])
        self.assertTrue(cards[1]["public"])
        self.assertEqual(cards[1]["quest_name"], "Win 3 matches")
        self.assertTrue(cards[0]["found"])
        self.assertFalse(cards[0]["public"])
        self.assertEqual(
            [call.args[1] for call in self.get_quests_page.call_args_list],
            list(range(1, 6)),
        )

    def test_complete_empty_lookup_confirms_missing_cards(self) -> None:
        self.get_quests_page.return_value = {"data": [], "total": 0}
        lookup = qbs.fetch_quests("1", "2")
        self.assertEqual(self.get_quests_page.call_count, 1)
        self.assertTrue(lookup.complete)
        self.assertEqual(lookup.quests, {})
        result = self.summarize_lookup(lookup)
        self.assertEqual(result["quest_names"], "resolved")
        missing = result["blocks"][0]["quests"][2]
        self.assertFalse(missing["found"])
        self.assertFalse(missing["public"])

    def test_exact_budget_total_is_complete(self) -> None:
        self.get_quests_page.return_value = {"data": [], "total": 250}
        lookup = qbs.fetch_quests("1", "2")
        self.assertEqual(self.get_quests_page.call_count, 5)
        self.assertTrue(lookup.complete)

    def test_missing_or_mismatched_access_makes_no_requests(self) -> None:
        for missing in (True, False):
            with self.subTest(missing=missing):
                self.resolve_credentials.return_value = None if missing else self.creds
                self.creds.project_id = "other-project"
                self.assertIsNone(qbs.fetch_quests("1", "2"))
                self.get_quests_page.assert_not_called()
        result = self.summarize_lookup(None)
        self.assertEqual(result["quest_names"], "unavailable")
        for card in result["blocks"][0]["quests"]:
            self.assertNotIn("found", card)
            self.assertNotIn("public", card)

    def test_non_numeric_total_is_unavailable(self) -> None:
        for total in ("many", [1], {"n": 1}):
            with self.subTest(total=total):
                self.get_quests_page.reset_mock()
                self.get_quests_page.return_value = {"data": [], "total": total}
                self.assertIsNone(qbs.fetch_quests("1", "2"))
                self.assertEqual(self.get_quests_page.call_count, 1)

    def test_cli_output_is_decoded_as_utf8(self) -> None:
        completed = qbs.subprocess.CompletedProcess([], 0, stdout='{"ok": true}', stderr="")
        with mock.patch.object(qbs.subprocess, "run", return_value=completed) as run:
            self.assertEqual({"ok": True}, qbs.run_cli(["list-websites", "--json"]))
        self.assertEqual("utf-8", run.call_args.kwargs["encoding"])

    def test_failed_page_is_unavailable_without_retry(self) -> None:
        self.get_quests_page.side_effect = [
            {"data": [QUESTS["q-a"]], "total": 300},
            None,
        ]
        self.assertIsNone(qbs.fetch_quests("1", "2"))
        self.assertEqual(self.get_quests_page.call_count, 2)


class MainTest(unittest.TestCase):
    def run_main(self, runner, fetcher=lambda m, p: qbs.QuestLookup(QUESTS, True)) -> tuple:
        out = io.StringIO()
        with redirect_stdout(out):
            code = qbs.main(["--slug", "my-test-site", "--environment", "test"], runner=runner, fetcher=fetcher)
        return code, json.loads(out.getvalue())

    def test_reads_only_and_passes_environment(self) -> None:
        calls = []

        def runner(args):
            calls.append(args)
            if args[0] == "get-structure":
                return {"ok": True, "data": structure()}
            return {"ok": True, "data": LOCALIZATION}

        seen = []
        code, result = self.run_main(runner, lambda m, p: seen.append((m, p)) or qbs.QuestLookup(QUESTS, True))
        self.assertEqual(code, 0)
        self.assertEqual([c[0] for c in calls], ["get-structure", "get-localization"])
        self.assertTrue(all(c[-2:] == ["--environment", "test"] for c in calls))
        # CLI 1.11.0: the read names its scopes, `common` and the site's pages.
        self.assertEqual(
            calls[1][:5], ["get-localization", "--slug", "my-test-site", "--page-ids", f"common,{PAGE_ID}"]
        )
        self.assertEqual(seen, [("1", "2")])
        self.assertEqual(result["quest_names"], "resolved")
        self.assertEqual((result["merchant_id"], result["project_id"]), ("1", "2"))
        self.assertIs(False, result["published"])
        self.assertEqual(result["blocks"][0]["heading"], "Daily quests")

    def test_structure_failure(self) -> None:
        code, result = self.run_main(lambda args: {"ok": False})
        self.assertEqual(code, 1)
        self.assertEqual(result, {"ok": False, "error": "structure_read_failed"})

    def test_a_large_site_is_read_in_calls_of_twenty_scopes(self) -> None:
        site = structure()
        site["pages"] += [{"_id": f"page-{index:02d}", "name": f"P{index}", "blocks": []} for index in range(24)]
        calls = []

        def runner(args):
            calls.append(args)
            if args[0] == "get-structure":
                return {"ok": True, "data": site}
            scopes = args[args.index("--page-ids") + 1].split(",")
            self.assertLessEqual(len(scopes), 20)
            data = {"pages": {k: v for k, v in LOCALIZATION["pages"].items() if k in scopes}}
            if "common" in scopes:
                data["common"] = LOCALIZATION.get("common") or {}
            return {"ok": True, "data": data}

        code, result = self.run_main(runner, lambda m, p: qbs.QuestLookup(QUESTS, True))
        self.assertEqual(code, 0)
        reads = [c[c.index("--page-ids") + 1].split(",") for c in calls if c[0] == "get-localization"]
        self.assertEqual([20, 6], [len(scopes) for scopes in reads])
        self.assertEqual(["common", PAGE_ID], reads[0][:2])
        self.assertEqual(result["blocks"][0]["heading"], "Daily quests")

    def test_localization_failure_still_summarizes(self) -> None:
        def runner(args):
            return {"ok": True, "data": structure()} if args[0] == "get-structure" else {"ok": False}

        code, result = self.run_main(runner, lambda m, p: None)
        self.assertEqual(code, 0)
        self.assertEqual(result["quest_names"], "unavailable")
        self.assertIsNone(result["blocks"][0]["heading"])


class FindSiteTest(unittest.TestCase):
    """No --slug: pick the one site with a visible Quests block."""

    def run_find(
        self,
        structures: dict,
        listing_ok: bool = True,
        wrapped: bool = False,
        total: float | None = None,
    ) -> tuple:
        calls = []

        def runner(args):
            calls.append(args)
            if args[0] == "list-websites":
                if not listing_ok:
                    return {"ok": False}
                sites = [{"domain": slug} for slug in structures]
                if wrapped:
                    # CLI 1.10.0 answers with a page of the list, not the bare list.
                    count = len(sites) if total is None else total
                    return {"ok": True, "data": {"landings": sites, "total": count}}
                return {"ok": True, "data": sites}
            if args[0] == "get-structure":
                found = structures[args[2]]
                return {"ok": True, "data": found} if found is not None else {"ok": False}
            return {"ok": True, "data": LOCALIZATION}

        out = io.StringIO()
        with redirect_stdout(out):
            code = qbs.main([], runner=runner, fetcher=lambda m, p: qbs.QuestLookup(QUESTS, True))
        return code, json.loads(out.getvalue()), calls

    def test_one_site_with_a_visible_block_is_picked(self) -> None:
        no_block = {"pages": [{"_id": "p", "name": "Main", "blocks": [{"values": {"host": "other"}}]}]}
        code, result, calls = self.run_find({
            "other-site": no_block,
            "my-test-site": structure(),
            "spare-site": structure(hidden=True),
        })
        self.assertEqual(code, 0)
        self.assertEqual(result["site"], "my-test-site")
        self.assertEqual(result["blocks"][0]["heading"], "Daily quests")
        self.assertEqual(
            [s["visible_quests_blocks"] for s in result["sites"]], [0, 1, 0]
        )
        # Read-only: one localization read, for the picked site only.
        self.assertEqual(
            {c[0] for c in calls}, {"list-websites", "get-structure", "get-localization"}
        )
        self.assertEqual([c[2] for c in calls if c[0] == "get-localization"], ["my-test-site"])

    def test_the_paged_listing_of_cli_1_10_is_read(self) -> None:
        code, result, _ = self.run_find({"my-test-site": structure()}, wrapped=True)
        self.assertEqual(code, 0)
        self.assertEqual(result["site"], "my-test-site")

    def test_a_listing_cut_short_is_an_error_not_a_pick(self) -> None:
        # The page holds one site of three: the Quests block may be on one not listed.
        code, result, calls = self.run_find(
            {"my-test-site": structure()}, wrapped=True, total=3
        )
        self.assertEqual(code, 1)
        self.assertEqual(result, {"ok": False, "error": "site_list_truncated"})
        self.assertEqual([c[0] for c in calls], ["list-websites"])
        # A total that arrives as a float counts the same.
        code, result, _ = self.run_find({"my-test-site": structure()}, wrapped=True, total=3.0)
        self.assertEqual((code, result["error"]), (1, "site_list_truncated"))

    def test_two_sites_with_a_block_pick_none(self) -> None:
        code, result, _ = self.run_find({"site-a": structure(), "site-b": structure()})
        self.assertEqual(code, 0)
        self.assertIsNone(result["site"])
        self.assertNotIn("blocks", result)

    def test_unreadable_site_is_not_counted(self) -> None:
        code, result, _ = self.run_find({"site-a": None, "my-test-site": structure()})
        self.assertEqual(result["site"], "my-test-site")
        self.assertIsNone(result["sites"][0]["visible_quests_blocks"])

    def test_list_failure(self) -> None:
        code, result, _ = self.run_find({}, listing_ok=False)
        self.assertEqual(code, 1)
        self.assertEqual(result, {"ok": False, "error": "site_list_failed"})



class CredentialLoadingTests(unittest.TestCase):
    COMPLETE = {"XSOLLA_MERCHANT_ID": "7", "XSOLLA_PROJECT_ID": "42", "XSOLLA_PROJECT_API_KEY": "k"}

    def test_environment_wins_and_sets_are_never_mixed(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, ".env").write_text(
                "XSOLLA_MERCHANT_ID=1\nexport XSOLLA_PROJECT_ID='2'\nXSOLLA_PROJECT_API_KEY=\"file\"\n",
                encoding="utf-8",
            )
            from_env = qbs.resolve_credentials(self.COMPLETE, Path(folder))
            self.assertEqual((from_env.merchant_id, from_env.project_id), ("7", "42"))
            partial = {"XSOLLA_MERCHANT_ID": "7"}
            from_file = qbs.resolve_credentials(partial, Path(folder))
            self.assertEqual((from_file.merchant_id, from_file.project_id), ("1", "2"))

    def test_incomplete_or_non_numeric_ids_are_not_access(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(qbs.resolve_credentials({}, Path(folder)))
            bad = dict(self.COMPLETE, XSOLLA_PROJECT_ID="42/../1")
            self.assertIsNone(qbs.resolve_credentials(bad, Path(folder)))

    def test_the_key_never_shows_in_repr(self) -> None:
        creds = qbs.resolve_credentials(dict(self.COMPLETE, XSOLLA_PROJECT_API_KEY="SENTINEL"), Path("."))
        self.assertNotIn("SENTINEL", repr(creds))

    def test_a_redirect_is_not_followed(self) -> None:
        self.assertIsNone(qbs._NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://example.invalid/"))


if __name__ == "__main__":
    unittest.main()

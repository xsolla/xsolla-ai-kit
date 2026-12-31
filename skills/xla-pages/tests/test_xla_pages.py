"""The xla-pages scripts against the stand-in CLI: plans, refusals, each way to create a page, checks."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import harness
from harness import common, stand_in_cli

DYNAMIC = "/payment/paysafecard/:slug"
STATIC = "/payment/paysafecard"


def row(**changes) -> dict:
    base = {"reference": DYNAMIC, "path": "/payment/acme/:slug", "name": "Cobrand Acme",
            "canonical": "https://x.la/payment/acme/:slug"}
    return {key: value for key, value in {**base, **changes}.items() if value is not None}


OWN = row(mode="provider_name:acme",
          fields={"@xla-pages/hero": {"coBrand.partnerName": "Acme", "provider": "acme"},
                  "@xla-pages/top-up-packages": {"provider": "acme"}})
SCRATCH = row(method="scratch", path="/payment/fresh/:slug", canonical="https://x.la/payment/fresh/:slug",
              mode="provider_name:acme", seo={"title": "title"},
              fields={"@xla-pages/hero": {"coBrand.partnerName": "Acme", "provider": "acme", "providerSlug": "acme"}})
STATIC_ROW = row(reference=STATIC, path="/payment/acme", canonical="https://x.la/payment/acme",
                 fields={"@xla-pages/hero": {"title": "Pay with Acme", "coBrand.partnerName": "Acme"},
                         "@xla-pages/top-up": {"providerId": "acme"}})


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.cli = stand_in_cli.StandInCli()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        patches = harness.patched(self.cli)
        patches.__enter__()
        self.addCleanup(patches.close)
        self.addCleanup(self.tmp.cleanup)

    def applied(self, rows: list, **config) -> tuple[dict, dict]:
        code, plan, paths = harness.prepare(self.dir, rows, **config)
        self.assertEqual(0, code, plan)
        code, report = harness.apply(paths, plan["confirmation_id"])
        self.assertEqual(0, code, report)
        return report, paths

    def conn(self, cid: str) -> dict:
        return self.cli.connections[cid]

    def verified(self, paths: dict, *extra: str) -> tuple[int, dict]:
        return harness.run(harness.verify_pages, "--plan", str(paths["plan"]), "--backup-dir", str(paths["backup"]),
                           "--config", str(paths["config"]), *extra)


class LocalizationReadTests(Base):
    """The backup's text read: `get-localization --page-ids` (CLI 1.11.0), at most 20 scopes a call."""

    def backup(self) -> tuple[int, dict]:
        config = harness.write_config(self.dir)
        return harness.run(harness.backup, "--out-dir", str(self.dir / "backup"), "--config", str(config))

    def reads(self) -> list[list[str]]:
        return [call[call.index("--page-ids") + 1].split(",") for call in self.cli.calls
                if call[:2] == ["shopbuilder", "get-localization"]]

    def test_the_backup_reads_common_and_every_page(self) -> None:
        code, out = self.backup()
        self.assertEqual(0, code, out)
        page_ids = [page["_id"] for page in self.cli.site["pages"]]
        self.assertEqual([["common", *page_ids]], self.reads())
        saved = json.loads((self.dir / "backup" / "localization.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(page_ids), sorted(saved["pages"]))
        self.assertIn("common", saved)

    def test_a_site_with_many_pages_is_read_in_calls_of_twenty_scopes(self) -> None:
        for index in range(30):
            self.cli._page(f"/extra/{index}", f"Extra {index}", [])
        code, out = self.backup()
        self.assertEqual(0, code, out)
        reads = self.reads()
        self.assertTrue(all(len(scopes) <= 20 for scopes in reads), reads)
        self.assertEqual(["common"], [scope for scopes in reads for scope in scopes if scope == "common"])
        saved = json.loads((self.dir / "backup" / "localization.json").read_text(encoding="utf-8"))
        self.assertEqual(len(self.cli.site["pages"]), len(saved["pages"]))

    def test_an_older_cli_is_told_to_update(self) -> None:
        cli = self.cli

        def old_cli(args: list[str]) -> object:
            if "--page-ids" in args:
                raise common.CliError("xsolla shopbuilder get-localization failed: unknown flag: --page-ids")
            return cli(args)

        with harness.mock.patch.object(common, "execute", old_cli):
            code, out = self.backup()
        self.assertEqual(1, code)
        self.assertEqual(common.CLI_TOO_OLD, out["error"])
        self.assertFalse((self.dir / "backup").exists())


class PlanTests(Base):
    def test_a_plan_takes_blocks_and_versions_from_the_reference_page(self) -> None:
        code, plan, _ = harness.prepare(self.dir, [row(), OWN | {"path": "/payment/own/:slug"}, STATIC_ROW, SCRATCH])
        self.assertEqual(0, code, plan)
        first = plan["pages"][0]
        self.assertEqual(["@xla-pages/hero@1.0.7", "@xla-pages/top-up-packages@0.1.0", "@xla-pages/faq@0.0.2"],
                         [f"{b['package']}@{b['version']}" for b in first["blocks"]])
        self.assertEqual("_xla-pages_hero", first["blocks"][0]["module"])
        self.assertIsNone(first["provider"])  # no mode: the copy shares the reference's paths connection
        self.assertEqual({"publisherProjectId": "2002", "mode": "provider_name:acme"}, plan["pages"][1]["provider"]["input"])
        self.assertEqual("static", plan["pages"][2]["kind"])
        self.assertEqual([], self.cli.writes())  # backing up and rendering write nothing

    def test_rows_that_are_refused(self) -> None:
        cases = [
            (row(reference="/nowhere/:slug"), "is not on the site"),
            (row(path=DYNAMIC), "already taken"),
            (row(path="/payment/acme"), "one :param segment"),
            (row(reference=STATIC, path="/payment/acme/:slug"), "no :param"),
            (row(path="/Payment/Acme/:slug"), "lowercase"),
            (row(canonical=None), "canonical is required"),
            (row(surprise=1), "not a known key"),
            (row(fields={"@xla-pages/hero": {"title": "A typed game title"}}), "bound to data"),
            (row(fields={"@xla-pages/hero": {"noSuchField": 1}}), "no field noSuchField; its static fields are "),
            (row(fields={"@xla-pages/hero": {"partnerName": "Acme"}}), "coBrand.partnerName"),
            (row(fields={"@xla-pages/games": {"providerId": "acme"}}), "has 0 @xla-pages/games blocks"),
            (row(mode=harness.EMPTY_MODE), "returns no games for mode"),
            (row(mode="buy", provider_input={"publisherProjectId": harness.EMPTY_PROJECT}), "check the project id"),
            (row(reference=STATIC, path="/payment/acme", mode="buy"), "dynamic reference only"),
            (row(reference=STATIC, path="/payment/acme", method="scratch"), "dynamic reference only"),
            (row(seo={"title": "title"}), "applies to method scratch"),
            (row(method="clone"), "method must be one of"),
            (row(provider_id=["ugc-d-paths-games-provider-v2"]), "provider_id must be one of"),
            (row(provider_id="ugc-d-data-game-provider-v2"), "data is not a paths provider"),
            (row(provider_input={"publisherProjectId": harness.EMPTY_PROJECT}),
             "the catalog has no games at all"),  # no mode: the project half of the probe still runs
        ]
        for bad, expected in cases:
            with self.subTest(expected=expected):
                code, output, _ = harness.prepare(self.dir, [bad])
                self.assertEqual(1, code)
                self.assertIn(expected, " | ".join(output["errors"]))
        self.assertEqual([], self.cli.writes())

    def test_describe_lists_what_a_row_can_change(self) -> None:
        harness.prepare(self.dir, [row()])
        code, out = harness.run(harness.render_plan, "--describe", DYNAMIC, "--backup-dir", str(self.dir / "backup"))
        self.assertEqual(0, code, out)
        hero = out["blocks"][0]
        self.assertEqual(("@xla-pages/hero", "1.0.7"), (hero["package"], hero["version"]))
        self.assertEqual("Paysafecard", hero["static"]["coBrand.partnerName"])
        self.assertEqual("paysafecard", hero["static"]["provider"])
        self.assertEqual("title", hero["bound"]["title"])
        self.assertNotIn("title", hero["static"])
        self.assertEqual("ugc-d-paths-games-provider-v2", out["paths_provider"]["id"])
        code, out = harness.run(harness.render_plan, "--describe", "/nowhere", "--backup-dir", str(self.dir / "backup"))
        self.assertEqual(1, code)
        self.assertIn("is not on the site", out["errors"][0])

    def test_a_paths_provider_the_skill_cannot_check_is_listed_as_unchecked(self) -> None:
        code, plan, _ = harness.prepare(self.dir, [OWN])
        self.assertEqual((0, []), (code, plan["unchecked"]))  # the games catalog is checked
        self.cli = stand_in_cli.StandInCli()
        ref = self.cli.page(DYNAMIC)
        self.cli.connections[ref["path"]["connectionId"]]["dataProviderId"] = "ugc-s-paths-games-provider"
        with harness.patched(self.cli):
            code, plan, _ = harness.prepare(self.dir, [OWN])
        self.assertEqual(0, code, plan)
        self.assertEqual(1, len(plan["unchecked"]))
        self.assertIn("ugc-s-paths-games-provider", plan["unchecked"][0])

    def test_the_gate_names_deprecated_commands_without_blocking(self) -> None:
        _, _, paths = harness.prepare(self.dir, [row()])
        code, gate = harness.run(harness.cli_gate, "--plan", str(paths["plan"]))
        self.assertEqual((0, []), (code, gate["deprecated"]))  # a plain copy needs no update-block
        _, _, paths = harness.prepare(self.dir, [OWN])
        code, gate = harness.run(harness.cli_gate, "--plan", str(paths["plan"]))
        self.assertEqual((0, ["update-block"]), (code, gate["deprecated"]))

    def test_a_reference_block_behind_the_registry_is_a_warning_not_a_stop(self) -> None:
        code, plan, _ = harness.prepare(self.dir, [row()])  # hero 1.1.0 is published, the reference has 1.0.7
        self.assertEqual(0, code, plan)
        self.assertEqual(["/payment/acme/:slug: @xla-pages/hero 1.0.7 -> 1.1.0"], plan["behind"])
        self.assertIn("update the reference in the Editor first", " | ".join(plan["notes"]))

        def up_to_date(url: str) -> list:  # the positive control: every reference block is the latest
            return [{**block, "version": "1.0.7" if block["id"] == "_xla-pages_hero" else block["version"]}
                    for block in harness.registry_blocks(url)]

        self.cli = stand_in_cli.StandInCli()
        with harness.patched(self.cli, up_to_date):
            code, plan, _ = harness.prepare(self.dir, [row()])
        self.assertEqual((0, [], []), (code, plan["behind"], plan["unchecked"]))

    def test_a_registry_that_does_not_answer_is_said_so_rather_than_passed_over(self) -> None:
        self.cli = stand_in_cli.StandInCli()
        with harness.patched(self.cli, harness.unreachable_registry):
            code, plan, _ = harness.prepare(self.dir, [row()])
        self.assertEqual((0, []), (code, plan["behind"]))
        self.assertIn("no plan can say whether a reference block is behind: the custom-block "
                      "registry did not answer", " | ".join(plan["unchecked"]))

    def test_without_a_configured_registry_the_behind_warning_is_skipped_and_said_so(self) -> None:
        code, plan, _ = harness.prepare(self.dir, [row()], blocks_registry_url=None)
        self.assertEqual((0, []), (code, plan["behind"]))
        self.assertIn("no custom-block registry is configured", " | ".join(plan["unchecked"]))

    def test_a_reference_block_on_a_prerelease_is_named_even_when_it_is_ahead(self) -> None:
        reference = self.cli.page(DYNAMIC)
        reference["blocks"][0]["values"]["version"] = "1.2.0-beta.1"  # ahead of the latest release
        code, plan, _ = harness.prepare(self.dir, [row()])
        self.assertEqual((0, []), (code, plan["behind"]))  # not behind, so no stop and no arrow
        self.assertIn("@xla-pages/hero on the reference is the prerelease 1.2.0-beta.1",
                      " | ".join(plan["unchecked"]))
    def test_an_override_is_refused_when_the_reference_has_two_blocks_of_that_package(self) -> None:
        reference = self.cli.page(DYNAMIC)
        self.cli._attach(reference, self.cli._block("_xla-pages_hero", "1.0.7", {"title": "A second hero"}))
        code, output, _ = harness.prepare(self.dir, [OWN])
        self.assertEqual(1, code)
        self.assertIn("has 2 @xla-pages/hero blocks; an override needs exactly one", " | ".join(output["errors"]))
        code, plan, _ = harness.prepare(self.dir, [row()])  # without an override the page can still be copied
        self.assertEqual(0, code, plan)
        self.assertEqual([], self.cli.writes())

    def test_two_rows_cannot_take_one_path_and_the_site_has_a_page_limit(self) -> None:
        code, output, _ = harness.prepare(self.dir, [row(), row()])
        self.assertIn("already taken", " | ".join(output["errors"]))
        many = [row(path=f"/payment/p{n}/:slug") for n in range(common.PAGE_LIMIT)]
        code, output, _ = harness.prepare(self.dir, many)
        self.assertIn("would pass the limit", " | ".join(output["errors"]))


class ApplyTests(Base):
    def test_a_duplicate_shares_the_paths_connection_and_owns_its_data_connection(self) -> None:
        report, _ = self.applied([row()])
        self.assertEqual({"/payment/acme/:slug": "pass"}, report["pages"])
        self.assertEqual(["/payment/acme/:slug"], report["created_pages"])
        new, ref = self.cli.page("/payment/acme/:slug"), self.cli.page(DYNAMIC)
        self.assertEqual(ref["path"]["connectionId"], new["path"]["connectionId"])
        self.assertNotEqual(ref["dataConnectionId"], new["dataConnectionId"])
        self.assertEqual("https://x.la/payment/acme/:slug", new["seo"]["canonicalUrl"])
        self.assertEqual(f"#VC:{new['dataConnectionId']}:faqJson", new["blocks"][2]["values"]["internalBlockValues"]["faqJson"])
        self.assertLessEqual({tuple(call[:2]) for call in self.cli.writes()}, set(common.WRITE_COMMANDS))

    def test_a_mode_gives_the_duplicate_its_own_paths_connection_and_overrides_touch_only_their_fields(self) -> None:
        self.applied([OWN])
        new, ref = self.cli.page("/payment/acme/:slug"), self.cli.page(DYNAMIC)
        own = self.conn(new["path"]["connectionId"])
        self.assertNotEqual(ref["path"]["connectionId"], new["path"]["connectionId"])
        self.assertEqual("provider_name:acme", own["input"]["mode"])
        self.assertEqual([f"page:{new['_id']}"], own["usedBy"])
        self.assertNotIn(f"page:{new['_id']}", self.conn(ref["path"]["connectionId"])["usedBy"])
        hero, ref_hero = (p["blocks"][0]["values"]["internalBlockValues"] for p in (new, ref))
        self.assertEqual({"visible": True, "partnerName": "Acme"}, hero["coBrand"])
        self.assertEqual("acme", hero["provider"])
        self.assertEqual({k: v for k, v in ref_hero.items() if k not in ("coBrand", "provider", "translations")},
                         {k: v for k, v in hero.items() if k not in ("coBrand", "provider", "translations")})
        self.assertEqual("Paysafecard", ref_hero["coBrand"]["partnerName"])  # the reference is untouched

    def test_a_static_page_is_duplicated_with_its_text_overrides(self) -> None:
        self.applied([STATIC_ROW])
        new = self.cli.page("/payment/acme")
        self.assertEqual("static", new["path"]["type"])
        self.assertEqual("Pay with Acme", new["blocks"][0]["values"]["internalBlockValues"]["title"])
        self.assertEqual("acme", new["blocks"][1]["values"]["internalBlockValues"]["providerId"])

    def test_a_page_from_scratch_gets_pinned_blocks_bound_to_its_own_connection(self) -> None:
        report, _ = self.applied([SCRATCH])
        self.assertEqual({"/payment/fresh/:slug": "pass"}, report["pages"])
        new = self.cli.page("/payment/fresh/:slug")
        self.assertNotIn("duplicatedFrom", new["metadata"])
        self.assertEqual(["@xla-pages/hero", "@xla-pages/top-up-packages", "@xla-pages/faq"], [b["devName"] for b in new["blocks"]])
        hero = new["blocks"][0]["values"]["internalBlockValues"]
        self.assertEqual(f"#VC:{new['dataConnectionId']}:title", hero["title"])
        self.assertEqual("acme", hero["providerSlug"])  # a field only the fresh block has
        self.assertEqual({"en-US": f"#VC:{new['dataConnectionId']}:title"}, new["seo"]["texts"]["title"])
        names = {call[1] for call in self.cli.writes()}
        self.assertNotIn("duplicate-page", names)
        self.assertLessEqual({"add-page", "create-block", "bind-block-field"}, names)

    def catalog_id(self) -> str:
        return next(cid for cid, c in self.cli.connections.items() if "catalog" in c["dataProviderId"])

    def test_a_scratch_page_gets_its_own_catalog_connection(self) -> None:
        code, plan, _ = harness.prepare(self.dir, [SCRATCH])
        self.assertEqual(0, code, plan)
        self.assertEqual([{"from": self.catalog_id(), "provider_id": "ugc-d-catalog-games-provider-v2",
                           "input": self.conn(self.catalog_id())["input"]}], plan["pages"][0]["connections"])
        self.assertIn("gets its own ugc-d-catalog-games-provider-v2 connection", " | ".join(plan["notes"]))

        report, _ = self.applied([SCRATCH])
        self.assertEqual({"/payment/fresh/:slug": "pass"}, report["pages"])
        new = self.cli.page("/payment/fresh/:slug")
        bound = new["blocks"][1]["values"]["internalBlockValues"]["gamesJson"].split(":")[1]
        self.assertNotEqual(self.catalog_id(), bound)  # its own copy, not the reference's
        self.assertNotEqual(new["dataConnectionId"], bound)  # and not the page's data connection
        self.assertEqual(self.conn(self.catalog_id())["input"], self.conn(bound)["input"])
        self.assertIn(f"page:{new['_id']}", self.conn(bound)["usedBy"])

    def test_a_catalog_connection_that_reads_the_reference_data_cannot_be_reproduced(self) -> None:
        reference = self.cli.page(DYNAMIC)
        self.conn(self.catalog_id())["input"]["providerName"] = f"#VC:{reference['dataConnectionId']}:slug"
        code, output, _ = harness.prepare(self.dir, [SCRATCH])
        self.assertEqual(1, code)
        self.assertIn("a page from scratch cannot reproduce that, duplicate the reference instead",
                      " | ".join(output["errors"]))
        self.assertEqual([], self.cli.writes())

    def test_an_input_without_a_mode_says_which_half_of_the_catalog_probe_ran(self) -> None:
        # The positive control for the refused row above: a project that does have games plans.
        code, plan, _ = harness.prepare(self.dir, [row(provider_input={"publisherProjectId": "2002"})])
        self.assertEqual(0, code, plan)
        self.assertIn("the input has no mode, so the catalog was asked only whether "
                      "publisherProjectId 2002 has games at all", " | ".join(plan["unchecked"]))
        code, plan, _ = harness.prepare(self.dir, [row(provider_input={"mode": "buy"})])
        self.assertEqual(0, code, plan)
        self.assertIn("has no publisherProjectId, so not even the project could be checked",
                      " | ".join(plan["unchecked"]))

    def test_the_gate_checks_the_render_command_only_when_it_is_asked_to(self) -> None:
        _, _, paths = harness.prepare(self.dir, [row()])
        self.cli.flags.pop("get-rendered-block-html")
        code, gate = harness.run(harness.cli_gate, "--plan", str(paths["plan"]))
        self.assertEqual((0, []), (code, gate["missing"]))  # a run without --render does not need it
        code, gate = harness.run(harness.cli_gate, "--plan", str(paths["plan"]), "--render")
        self.assertEqual((1, ["get-rendered-block-html"]), (code, gate["missing"]))

    def test_a_cli_without_the_render_command_is_not_reported_as_a_page_problem(self) -> None:
        _, paths = self.applied([STATIC_ROW])
        self.cli.flags.pop("get-rendered-block-html")
        code, output = self.verified(paths, "--render")
        self.assertEqual((0, "pass"), (code, output["pages"]["/payment/acme"]))
        self.assertIn("the CLI has no get-rendered-block-html", " | ".join(output["render_skipped"]))

    def test_a_row_can_name_the_paths_provider(self) -> None:
        named = row(path="/payment/named/:slug", provider_id="ugc-d-paths-games-provider-v2")
        code, plan, _ = harness.prepare(self.dir, [named])
        self.assertEqual(0, code, plan)
        # Naming it gives the page its own paths connection, which no `mode` had to ask for.
        self.assertEqual("ugc-d-paths-games-provider-v2", plan["pages"][0]["provider"]["id"])
        self.applied([named])
        new, ref = self.cli.page("/payment/named/:slug"), self.cli.page(DYNAMIC)
        self.assertNotEqual(ref["path"]["connectionId"], new["path"]["connectionId"])

    def test_a_scratch_field_the_new_block_lacks_stops_the_run(self) -> None:
        bad = SCRATCH | {"fields": {"@xla-pages/hero": {"noSuchField": "x"}}}
        code, plan, paths = harness.prepare(self.dir, [bad])
        self.assertEqual(0, code, plan)
        code, report = harness.apply(paths, plan["confirmation_id"])
        self.assertEqual((1, "stopped"), (code, report["status"]))
        self.assertIn("has no field noSuchField", report["pages"]["/payment/fresh/:slug"][0])
        patched = [json.loads(call[call.index("--data") + 1]) for call in self.cli.writes() if call[1] == "update-block"]
        self.assertNotIn("noSuchField", json.dumps(patched))

    def test_stops_before_the_first_write(self) -> None:
        def edit_plan(paths):
            plan = json.loads(paths["plan"].read_text())
            plan["pages"][0]["name"] = "Edited"
            paths["plan"].write_text(json.dumps(plan))

        def other_site(paths):
            harness.write_config(self.dir, site_slug="another-site")

        def old_plan(paths):
            plan = json.loads(paths["plan"].read_text())
            plan["plan_version"] = 4
            paths["plan"].write_text(json.dumps(plan))

        cases = [
            ("edited after it was rendered", edit_plan, None),
            ("plan_version 5", old_plan, None),
            ("confirmation id is not this plan's", None, "sha256:000000000000"),
            ("changed since the backup", lambda paths: self.cli.site["pages"][0].update(name="Edited in the Editor"), None),
            ("the site is published", lambda paths: self.cli.site["metadata"].update(publishedAt="2026-11-20T00:00:00Z"), None),
            ("merchant and project are not the ones", lambda paths: self.cli.context.update(project_id=9), None),
            ("sandbox mode is on", lambda paths: self.cli.context.update(sandbox=True), None),
            ("the CLI lacks duplicate-page", lambda paths: self.cli.flags.pop("duplicate-page"), None),
            ("the CLI lacks get-page-seo", lambda paths: self.cli.flags.pop("get-page-seo"), None),
            ("the CLI lacks update-page --path", lambda paths: self.cli.flags["update-page"].remove("--path"), None),
            ("made for another site", other_site, None),
        ]
        for expected, change, confirmation in cases:
            with self.subTest(expected=expected):
                self.cli = stand_in_cli.StandInCli()
                with harness.patched(self.cli):
                    code, plan, paths = harness.prepare(self.dir, [OWN])
                    self.assertEqual(0, code, plan)
                    if change:
                        change(paths)
                    code, report = harness.apply(paths, confirmation or plan["confirmation_id"])
                self.assertEqual((1, "stopped", 0), (code, report["status"], report["writes"]))
                self.assertIn(expected, report["reason"])
                self.assertEqual([], self.cli.writes())

    def test_ids_the_cli_reports_as_strings_match_the_numbers_in_the_config(self) -> None:
        self.cli.context = {"merchant_id": str(stand_in_cli.MERCHANT), "project_id": str(stand_in_cli.PROJECT)}
        report, _ = self.applied([row()])
        self.assertEqual({"/payment/acme/:slug": "pass"}, report["pages"])

    def test_a_published_site_is_written_only_when_the_config_names_it(self) -> None:
        self.cli.site["metadata"]["publishedAt"] = "2026-11-20T00:00:00Z"
        code, plan, paths = harness.prepare(self.dir, [row()], write_to_published_site=True)
        self.assertIn("next publication ships these draft changes", " | ".join(plan["notes"]))
        code, report = harness.apply(paths, plan["confirmation_id"])
        self.assertEqual((0, "applied"), (code, report["status"]))

    def test_a_stop_partway_reports_what_is_on_the_site_and_starts_no_later_row(self) -> None:
        code, plan, paths = harness.prepare(self.dir, [OWN, row(path="/payment/later/:slug")])
        self.cli.fail_on = "update-page-seo"
        code, report = harness.apply(paths, plan["confirmation_id"])
        self.assertEqual((1, "stopped"), (code, report["status"]))
        self.assertEqual(["/payment/acme/:slug"], report["created_pages"])
        self.assertIn("stopped:", report["pages"]["/payment/acme/:slug"][0])
        self.assertNotIn("/payment/later/:slug", report["pages"])
        self.assertIsNone(self.cli.page("/payment/later/:slug"))

    def test_the_check_reports_the_exact_difference(self) -> None:
        _, paths = self.applied([OWN])
        page = self.cli.page("/payment/acme/:slug")
        page["blocks"][0]["values"]["internalBlockValues"]["title"] = "A typed title"
        page["seo"]["canonicalUrl"] = "https://x.la/payment/klarna/:slug"
        code, output = harness.run(harness.verify_pages, "--plan", str(paths["plan"]), "--backup-dir", str(paths["backup"]),
                                   "--config", str(paths["config"]))
        problems = " | ".join(output["pages"]["/payment/acme/:slug"])
        self.assertEqual(1, code)
        self.assertIn("title is 'A typed title', not bound to title", problems)
        self.assertIn("the canonical URL is 'https://x.la/payment/klarna/:slug'", problems)

    def test_a_duplicate_seo_is_reported_for_review_and_never_fails_the_page(self) -> None:
        report, paths = self.applied([OWN])
        new, ref = self.cli.page("/payment/acme/:slug"), self.cli.page(DYNAMIC)
        # The copy's SEO binding follows the copy: a different connection, the same output. Like the
        # copy's blocks, it stays on the connection it was cloned with, which reads the same data.
        self.assertNotEqual(ref["seo"]["texts"]["title"]["en-US"], new["seo"]["texts"]["title"]["en-US"])
        self.assertTrue(new["seo"]["texts"]["title"]["en-US"].endswith(":title"))
        self.assertIn("the SEO is unchanged from /payment/paysafecard/:slug",
                      " | ".join(report["seo_review"]))

        # A person corrects it in the Editor: the page is now right, so the check must still pass.
        new["seo"]["texts"]["description"]["en-US"] = "Pay with Acme"
        code, output = self.verified(paths)
        self.assertEqual((0, "pass"), (code, output["pages"]["/payment/acme/:slug"]))
        self.assertIn("the SEO already differs from the reference's — description differs from the "
                      "reference in 1 of 2 locales", " | ".join(output["seo_review"]))

    def test_a_scratch_seo_binding_is_read_back_and_an_unreadable_field_is_named(self) -> None:
        both = SCRATCH | {"seo": {"title": "title", "openGraphTitle": "title"}}
        report, paths = self.applied([both])
        self.assertEqual({"/payment/fresh/:slug": "pass"}, report["pages"])
        self.assertIn("the seo binding of openGraphTitle is written and not read back",
                      " | ".join(report["seo_unverified"]))
        page = self.cli.page("/payment/fresh/:slug")
        page["seo"]["texts"]["title"]["en-US"] = "A typed title"
        code, output = self.verified(paths)
        self.assertEqual(1, code)
        self.assertIn("seo title for en-US is 'A typed title'", " | ".join(output["pages"]["/payment/fresh/:slug"]))

    def test_render_checks_a_static_page_and_says_which_pages_it_skipped(self) -> None:
        _, paths = self.applied([STATIC_ROW])
        code, output = self.verified(paths, "--render")
        self.assertEqual((0, "pass"), (code, output["pages"]["/payment/acme"]))
        self.assertEqual([], output["render_skipped"])
        self.cli.render_nothing = True
        code, output = self.verified(paths, "--render")
        self.assertEqual(1, code)
        self.assertIn("rendered no element at all", " | ".join(output["pages"]["/payment/acme"]))

    def test_a_dynamic_page_is_not_rendered_and_the_report_says_why(self) -> None:
        _, paths = self.applied([OWN])
        code, output = self.verified(paths, "--render")
        self.assertEqual(0, code, output)
        self.assertIn("a dynamic page is not rendered", " | ".join(output["render_skipped"]))
        self.assertNotIn("get-rendered-block-html", {call[1] for call in self.cli.calls})

    def test_commands_outside_the_list_never_reach_the_cli(self) -> None:
        for args in (("shopbuilder", "publish-website"), ("shopbuilder", "patch-block"), ("shopbuilder", "delete-page"),
                     ("shopbuilder", "enable-preview"), ("shopbuilder", "update-block", "--force")):
            with self.subTest(args=args), self.assertRaises(common.CliError):
                common.run_json(*args)
        self.assertEqual([], self.cli.calls)


if __name__ == "__main__":
    unittest.main()

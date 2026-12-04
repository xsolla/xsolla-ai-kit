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
            (row(fields={"@xla-pages/hero": {"noSuchField": 1}}), "no field noSuchField"),
            (row(fields={"@xla-pages/games": {"providerId": "acme"}}), "has 0 @xla-pages/games blocks"),
            (row(mode=harness.EMPTY_MODE), "returns no games"),
            (row(reference=STATIC, path="/payment/acme", mode="buy"), "dynamic reference only"),
            (row(reference=STATIC, path="/payment/acme", method="scratch"), "dynamic reference only"),
            (row(seo={"title": "title"}), "applies to method scratch"),
            (row(method="clone"), "method must be one of"),
        ]
        for bad, expected in cases:
            with self.subTest(expected=expected):
                code, output, _ = harness.prepare(self.dir, [bad])
                self.assertEqual(1, code)
                self.assertIn(expected, " | ".join(output["errors"]))
        self.assertEqual([], self.cli.writes())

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
        self.assertEqual({"title": "title"}, new["seoBindings"])
        names = {call[1] for call in self.cli.writes()}
        self.assertNotIn("duplicate-page", names)
        self.assertLessEqual({"add-page", "create-block", "bind-block-field"}, names)

    def test_stops_before_the_first_write(self) -> None:
        def edit_plan(paths):
            plan = json.loads(paths["plan"].read_text())
            plan["pages"][0]["name"] = "Edited"
            paths["plan"].write_text(json.dumps(plan))

        def other_site(paths):
            harness.write_config(self.dir, site_slug="another-site")

        cases = [
            ("edited after it was rendered", edit_plan, None),
            ("confirmation id is not this plan's", None, "sha256:000000000000"),
            ("changed since the backup", lambda paths: self.cli.site["pages"][0].update(name="Edited in the Editor"), None),
            ("the site is published", lambda paths: self.cli.site["metadata"].update(publishedAt="2026-11-20T00:00:00Z"), None),
            ("merchant and project are not the ones", lambda paths: self.cli.context.update(project_id=9), None),
            ("sandbox mode is on", lambda paths: self.cli.context.update(sandbox=True), None),
            ("the CLI lacks duplicate-page", lambda paths: self.cli.flags.pop("duplicate-page"), None),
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

    def test_commands_outside_the_list_never_reach_the_cli(self) -> None:
        for args in (("shopbuilder", "publish-website"), ("shopbuilder", "patch-block"), ("shopbuilder", "delete-page"),
                     ("shopbuilder", "enable-preview"), ("shopbuilder", "update-block", "--force")):
            with self.subTest(args=args), self.assertRaises(common.CliError):
                common.run_json(*args)
        self.assertEqual([], self.cli.calls)


if __name__ == "__main__":
    unittest.main()

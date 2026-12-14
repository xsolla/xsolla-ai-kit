"""The games scripts against the stand-in API: what a plan holds, what an apply writes, every stop."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "scripts"))
sys.path.insert(0, str(TESTS))

import games_apply  # noqa: E402
import games_plan  # noqa: E402
import games_verify  # noqa: E402
import stand_in_api  # noqa: E402
import xla_api as api  # noqa: E402

NEW = {
    "slug": "nova-run",
    "attributes": {"title": "Nova Run", "short_description": "Run."},
    "extra_data": {"platforms": ["Windows"], "faq": [{"question": "Q", "answer": "A"}]},
    "payment_methods": [{"id": "AcmePay", "payment_method_id": 7002, "countries": ["US"]}],
    "role": "game",
    "genres": ["Racing"],
    "media": [{"type": "cover", "source_url": "https://img.example.test/cover.png"},
              {"type": "media", "order": 1, "source_url": "https://img.example.test/1.png"}],
}


def run(module, *argv: str) -> tuple[int, dict]:
    out = io.StringIO()
    with mock.patch.object(sys, "argv", [module.__name__, *argv]), contextlib.redirect_stdout(out):
        code = module.main()
    return code, json.loads(out.getvalue())


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.server = stand_in_api.StandInApi()
        self.token = stand_in_api.TOKEN
        self.pauses: list[float] = []
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.object(api, "send", self.server))
        stack.enter_context(mock.patch.object(api, "execute_token", lambda: self.token))
        stack.enter_context(mock.patch.object(api, "pause", self.pauses.append))
        api.forget_token()
        self.dir = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.config = self.write_config()
        self.plan_path = self.dir / "games-plan.json"

    def write_config(self, **changes) -> Path:
        config = {"merchant_id": stand_in_api.MERCHANT, "project_id": int(stand_in_api.PROJECT),
                  "site_slug": "acme-pages", "write_to_published_site": False, **changes}
        path = self.dir / "config.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        return path

    def plan(self, rows: list) -> tuple[int, dict]:
        batch = self.dir / "games.json"
        batch.write_text(json.dumps({"games": rows}), encoding="utf-8")
        return run(games_plan, "--batch", str(batch), "--output", str(self.plan_path), "--config", str(self.config))

    def apply(self, confirmation: str, *extra: str) -> tuple[int, dict]:
        return run(games_apply, "--plan", str(self.plan_path), "--confirmation-id", confirmation,
                   "--config", str(self.config), *extra)

    def applied(self, rows: list) -> dict:
        code, plan = self.plan(rows)
        self.assertEqual(0, code, plan)
        code, report = self.apply(plan["confirmation_id"])
        self.assertEqual(0, code, report)
        return report


class PlanTests(Base):
    def test_a_new_slug_is_planned_as_a_draft_and_nothing_is_written(self) -> None:
        code, plan = self.plan([NEW])
        self.assertEqual(0, code, plan)
        entry = plan["games"][0]
        self.assertEqual(("create", None, "draft", False), (entry["action"], entry["id"], entry["target"]["status"], entry["visible_after"]))
        self.assertIn("create the game with status draft", entry["changes"])
        self.assertIn("cover: copy from https://img.example.test/cover.png", entry["changes"])
        self.assertEqual({"create": 1, "update": 0, "none": 0}, plan["counts"])
        self.assertTrue(any("can't be removed" in note for note in plan["notes"]))
        self.assertEqual([], self.server.writes())
        before = json.loads((self.dir / "games-before.json").read_text(encoding="utf-8"))
        self.assertEqual({"nova-run": None}, before["games"])

    def test_a_row_plans_only_what_differs_from_the_stored_game(self) -> None:
        code, plan = self.plan([{"slug": "acme-quest",
                                 "attributes": {"title": "Acme Quest", "short_description": "A longer quest.", "developer": "Acme"},
                                 "extra_data": {"platforms": ["Windows"], "faq": []},
                                 "genres": ["Puzzle", "Arcade"]}])
        self.assertEqual(0, code, plan)
        entry = plan["games"][0]
        self.assertEqual("update", entry["action"])
        self.assertEqual(["attribute short_description: replace", "attribute developer: add", "extra_data.faq: add",
                          "genre Arcade: add"], entry["changes"])
        self.assertIn("genre 'Arcade' is new to the catalog; it is stored and shown exactly as written", plan["notes"])
        before = json.loads((self.dir / "games-before.json").read_text(encoding="utf-8"))["games"]["acme-quest"]
        self.assertEqual("555001", before["extra_data"]["project_id"])

    def test_a_row_that_matches_the_stored_game_plans_nothing(self) -> None:
        code, plan = self.plan([{"slug": "acme-quest", "status": "released", "attributes": {"title": "Acme Quest"},
                                 "payment_methods": [{"id": "acmepay", "payment_method_id": 7001}]}])
        self.assertEqual(0, code, plan)
        self.assertEqual(("none", []), (plan["games"][0]["action"], plan["games"][0]["changes"]))

    def test_rows_that_are_refused(self) -> None:
        cases = [
            ({"slug": "Nova_Run"}, "slug must be lowercase"),
            ({"slug": "nova-run", "colour": "red"}, "colour is not a known key"),
            ({"slug": "nova-run", "status": "live"}, "status must be one of"),
            ({"slug": "nova-run", "role": "gamer"}, "role must be one of"),
            ({"slug": "nova-run", "attributes": {"Title": "x"}}, "must be lowercase snake_case"),
            ({"slug": "nova-run", "attributes": {"title": None}}, "removing an attribute is not supported"),
            ({"slug": "nova-run", "extra_data": {"payment_methods": []}}, "has its own key in the row"),
            ({"slug": "nova-run", "extra_data": {"provider": "true"}}, "must be the literal true or false"),
            ({"slug": "nova-run", "payment_methods": [{"id": "acmepay", "payment_method_id": 0}]}, "whole number from 1"),
            ({"slug": "nova-run", "payment_methods": [{"id": "acmepay", "payment_method_id": 5, "countries": ["us"]}]}, "uppercase two-letter"),
            ({"slug": "nova-run", "genres": [" Puzzle"]}, "without surrounding spaces"),
            ({"slug": "nova-run", "genres": ["puzzle"]}, "differs only in case from 'Puzzle'"),
            ({"slug": "nova-run", "media": [{"type": "cover", "source_url": "http://img.example.test/c.png"}]}, "public https URL"),
            ({"slug": "nova-run", "media": [{"type": "media", "source_url": "https://img.example.test/c.png"}]}, "order must be a whole number"),
            ({"slug": "nova-run", "media": [{"type": "icon", "source_url": "https://a.example.test/1.png"},
                                            {"type": "icon", "source_url": "https://a.example.test/2.png"}]}, "takes a slot another entry"),
            ({"slug": "foreign-game", "attributes": {"title": "Mine now"}}, "belongs to a game of another project"),
            ({"slug": "acme-quest", "attributes": {"tagline": "Run."}}, "only in a localized or client-owned form"),
            ({"slug": "nova-run", "extra_data": {"blob": "x" * 70000}}, "limit of 64 KiB"),
        ]
        for row, expected in cases:
            with self.subTest(expected=expected):
                code, output = self.plan([row])
                self.assertEqual(1, code)
                self.assertIn(expected, " | ".join(output["errors"]))
        code, output = self.plan([{"slug": "nova-run"}, {"slug": "nova-run"}])
        self.assertIn("two rows for this slug", " | ".join(output["errors"]))
        self.assertEqual([], self.server.writes())
        self.assertFalse(self.plan_path.exists())

    def test_a_filled_media_slot_is_left_alone_with_a_note(self) -> None:
        code, plan = self.plan([{"slug": "acme-quest", "media": [
            {"type": "cover", "source_url": "https://img.example.test/new-cover.png"},
            {"type": "media", "order": 2, "source_url": "https://img.example.test/2.png"}]}])
        self.assertEqual(0, code, plan)
        self.assertEqual(["media 2: copy from https://img.example.test/2.png"], plan["games"][0]["changes"])
        self.assertTrue(any("cover slot already holds an image" in note for note in plan["notes"]))

    def test_the_plan_says_what_a_status_or_a_provider_flag_does_to_the_pages(self) -> None:
        code, plan = self.plan([{**NEW, "status": "released"},
                                {"slug": "old-draft", "status": "released"},
                                {"slug": "acme-quest", "status": "legal_hold", "extra_data": {"provider": True}}])
        self.assertEqual(0, code, plan)
        notes = " | ".join(plan["notes"])
        for expected in ("nova-run: is created as a draft, completed, and only then set to released",
                         "old-draft: becomes public", "acme-quest: stops being public",
                         "acme-quest: extra_data.provider = true moves the game to the provider:true listing only",
                         "that game's own Store project"):
            self.assertIn(expected, notes)

    def test_a_token_the_cli_no_longer_holds_stops_the_plan(self) -> None:
        self.token = stand_in_api.make_token(expires_in=-10)
        code, output = self.plan([NEW])
        self.assertEqual(1, code)
        self.assertIn("token has expired", output["errors"][0])
        self.assertNotIn(self.token, json.dumps(output))
        self.token = "not-a-token"
        api.forget_token()
        code, output = self.plan([NEW])
        self.assertIn("did not print a token", output["errors"][0])
        self.assertEqual([], [call for call in self.server.calls if call[1].startswith("/integration/")])


class ApplyTests(Base):
    def setUp(self) -> None:
        super().setUp()
        self.listings: list = []  # every public listing mode the scripts asked for
        real = api.pub_slugs

        def spy(project_id: str, mode: str | None = None) -> set:
            self.listings.append(mode)
            return real(project_id, mode)

        patcher = mock.patch.object(api, "pub_slugs", spy)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_game_is_created_with_everything_that_hangs_off_it(self) -> None:
        report = self.applied([NEW])
        self.assertEqual(("applied", {"nova-run": "pass"}, ["nova-run"], 6), (report["status"], report["games"], report["created"], report["writes"]))
        self.assertEqual([("POST", "/integration/games"), "payment-methods", "role", ("POST", "/integration/tags"),
                          ("POST", "/integration/files/from-url"), ("POST", "/integration/files/from-url")],
                         [call if not call[1].endswith(("payment-methods", "role")) else call[1].rsplit("/", 1)[1]
                          for call in self.server.writes()])
        game = self.server.game("nova-run")
        self.assertEqual(("draft", stand_in_api.PROJECT), (game["status"], game["project_id"]))
        self.assertEqual({"title": "Nova Run", "short_description": "Run."}, self.server.plain("nova-run"))
        self.assertEqual(NEW["extra_data"]["faq"], game["extra_data"]["faq"])
        self.assertEqual("game", game["extra_data"]["role"])
        self.assertEqual(404, self.server.core_attributes("nova-run")[0])  # a draft is not served
        media = next(body for method, path, body in self.server.bodies if path.endswith("from-url"))
        self.assertEqual((stand_in_api.MERCHANT, int(stand_in_api.PROJECT)), (media["merchant_id"], media["publisher_project_id"]))

    def test_a_public_game_is_created_hidden_and_opened_last(self) -> None:
        report = self.applied([{**NEW, "status": "released"}])
        self.assertEqual({"nova-run": "pass"}, report["games"])
        created = next(body for method, path, body in self.server.bodies if (method, path) == ("POST", "/integration/games"))
        self.assertEqual("draft", created["status"])
        last_method, last_path, last_body = [item for item in self.server.bodies if item[0] != "GET"][-1]
        self.assertEqual(("PUT", "released"), (last_method, last_body["status"]))
        self.assertNotIn("extra_data", last_body)  # a status change must not replace extra_data
        self.assertEqual("released", self.server.game("nova-run")["status"])

    def test_an_update_touches_only_the_keys_the_row_names(self) -> None:
        report = self.applied([{"slug": "acme-quest",
                                "attributes": {"short_description": "A longer quest.", "developer": "Acme"},
                                "extra_data": {"faq": [{"question": "Q", "answer": "A"}]}}])
        self.assertEqual({"acme-quest": "pass"}, report["games"])
        game = self.server.game("acme-quest")
        self.assertEqual({"title": "Acme Quest", "short_description": "A longer quest.", "developer": "Acme"},
                         self.server.plain("acme-quest"))
        self.assertTrue(any(a["key"] == "tagline" and a["locale"] == "en-US" for a in game["attributes"]))
        self.assertEqual({"platforms", "storefront", "project_id", "payment_methods", "faq"}, set(game["extra_data"]))
        self.assertEqual(7001, game["extra_data"]["payment_methods"][0]["payment_method_id"])
        self.assertEqual(["PUT", "POST", "PUT"], [method for method, _ in self.server.writes()])

    def test_payment_methods_replace_one_key_and_the_listings_are_checked_with_a_control(self) -> None:
        methods = [{"id": "AcmePay", "payment_method_id": 7005, "countries": ["US", "DE"]}]
        report = self.applied([{"slug": "acme-quest", "payment_methods": methods}])
        self.assertEqual(("applied", {"acme-quest": "pass"}, 1), (report["status"], report["games"], report["writes"]))
        extra = self.server.game("acme-quest")["extra_data"]
        self.assertEqual((methods, "555001"), (extra["payment_methods"], extra["project_id"]))
        for mode in ("payment:7005", "provider_name:acmepay", "payment:999999999", "provider_name:zz-no-such-provider"):
            self.assertIn(mode, self.listings)

    def test_a_filter_that_matches_everything_is_reported(self) -> None:
        self.server.broken_filters = True
        code, plan = self.plan([{"slug": "acme-quest", "payment_methods": [{"id": "acmepay", "payment_method_id": 7005}]}])
        code, report = self.apply(plan["confirmation_id"])
        self.assertEqual((1, "differs"), (code, report["status"]))
        self.assertIn("payment:999999999 returned games", report["controls"][0])

    def test_a_provider_flag_moves_the_game_between_the_listings(self) -> None:
        report = self.applied([{"slug": "acme-quest", "extra_data": {"provider": True}, "role": "crypto"}])
        self.assertEqual({"acme-quest": "pass"}, report["games"])
        self.assertIn("provider:true", self.listings)
        self.assertIn(None, self.listings)
        self.assertIn("role:crypto", self.listings)
        self.assertNotIn("payment:7001", self.listings)

    def test_a_game_that_goes_hidden_changes_status_before_anything_else(self) -> None:
        self.applied([{"slug": "acme-quest", "status": "draft", "attributes": {"developer": "Acme"}}])
        first_method, _, first_body = [item for item in self.server.bodies if item[0] != "GET"][0]
        self.assertEqual(("PUT", "draft"), (first_method, first_body["status"]))
        self.assertEqual(404, self.server.core_attributes("acme-quest")[0])

    def test_every_stop_before_the_first_write(self) -> None:
        code, plan = self.plan([NEW, {"slug": "acme-quest", "attributes": {"developer": "Acme"}}])
        self.assertEqual(0, code, plan)
        confirmation = plan["confirmation_id"]

        def edited() -> None:
            stored = json.loads(self.plan_path.read_text(encoding="utf-8"))
            stored["games"][0]["target"]["status"] = "released"
            self.plan_path.write_text(json.dumps(stored), encoding="utf-8")

        def changed_game() -> None:
            self.server.game("acme-quest")["extra_data"]["platforms"] = ["Linux"]

        cases = [
            ("the plan was edited", edited, confirmation),
            ("the confirmation id is not this plan's", lambda: None, "sha256:000000000000"),
            ("another project", lambda: self.write_config(project_id=7), confirmation),
            ("token has expired", lambda: (setattr(self, "token", stand_in_api.make_token(-10)), api.forget_token()), confirmation),
            ("answered 401", lambda: (setattr(self, "token", stand_in_api.make_token(600)), api.forget_token()), confirmation),
            ("acme-quest changed since the plan", changed_game, confirmation),
        ]
        original = self.plan_path.read_text(encoding="utf-8")
        for expected, arrange, given in cases:
            with self.subTest(expected=expected):
                self.plan_path.write_text(original, encoding="utf-8")
                self.write_config()
                self.token = stand_in_api.TOKEN
                api.forget_token()
                self.server.game("acme-quest")["extra_data"]["platforms"] = ["Windows"]
                arrange()
                code, report = self.apply(given)
                self.assertEqual((1, "stopped", 0), (code, report["status"], report["writes"]))
                self.assertIn(expected, report["reason"])
                self.assertEqual([], self.server.writes())

    def test_a_limit_writes_some_games_and_the_same_plan_finishes_the_rest(self) -> None:
        rows = [{"slug": "acme-quest", "attributes": {"developer": "Acme"}},
                {"slug": "old-draft", "attributes": {"developer": "Acme"}},
                {"slug": "acme-coin", "attributes": {"title": "Acme Coin"}}]
        code, plan = self.plan(rows)
        code, report = self.apply(plan["confirmation_id"], "--limit", "1")
        self.assertEqual((0, "partial", ["old-draft"], 1), (code, report["status"], report["remaining"], report["writes"]))
        self.assertEqual({"acme-quest": "pass", "acme-coin": "already as planned"}, report["games"])
        code, report = self.apply(plan["confirmation_id"])
        self.assertEqual((0, "applied", 1), (code, report["status"], report["writes"]))
        self.assertEqual({"acme-quest": "already as planned", "old-draft": "pass", "acme-coin": "already as planned"}, report["games"])

    def test_a_failure_partway_stops_and_later_games_are_not_started(self) -> None:
        code, plan = self.plan([NEW, {"slug": "old-draft", "attributes": {"developer": "Acme"}}])
        self.server.fail = ("POST", "/integration/tags")
        code, report = self.apply(plan["confirmation_id"])
        self.assertEqual((1, "stopped"), (code, report["status"]))
        self.assertIn("answered 500", report["games"]["nova-run"][0])
        self.assertNotIn("old-draft", report["games"])
        self.assertNotIn("developer", self.server.plain("old-draft"))
        # The half-made game is neither as it was nor as planned, so the same plan refuses to go on.
        code, again = self.apply(plan["confirmation_id"])
        self.assertEqual(("stopped", 0), (again["status"], again["writes"]))
        self.assertIn("nova-run changed since the plan", again["reason"])
        # A new plan picks up exactly what is left.
        code, plan = self.plan([NEW])
        self.assertEqual(("update", ["genre Racing: add", "cover: copy from https://img.example.test/cover.png",
                                     "media 1: copy from https://img.example.test/1.png"]),
                         (plan["games"][0]["action"], plan["games"][0]["changes"]))


class ProjectGuardTests(Base):
    """The API doesn't scope by project, so a list row that names the wrong game must not lead to a write."""

    def mislabel(self, slug: str, game_slug: str) -> None:
        """Make the list say `slug` is this project's game while its row points at `game_slug`'s record."""
        real = api.list_games

        def rows() -> list[dict]:
            listed = [dict(row) for row in real()]
            target = next(row for row in listed if row["slug"] == game_slug)
            listed = [row for row in listed if row["slug"] != slug]
            listed.append({**target, "slug": slug, "project_id": stand_in_api.PROJECT})
            return listed

        patcher = mock.patch.object(api, "list_games", rows)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_plan_refuses_a_game_whose_record_is_another_projects(self) -> None:
        self.mislabel("foreign-game", "foreign-game")
        code, output = self.plan([{"slug": "foreign-game", "attributes": {"title": "Mine now"}}])
        self.assertEqual(1, code, output)
        self.assertIn(f"the game's record says {stand_in_api.OTHER_PROJECT}", " | ".join(output["errors"]))
        self.assertEqual([], self.server.writes())

    def test_apply_and_verify_stop_before_writing_to_another_projects_game(self) -> None:
        code, plan = self.plan([{"slug": "acme-quest", "attributes": {"developer": "Acme"}}])
        self.assertEqual(0, code, plan)
        self.mislabel("acme-quest", "foreign-game")
        code, report = self.apply(plan["confirmation_id"])
        self.assertEqual((1, "stopped", 0), (code, report["status"], report["writes"]))
        self.assertIn(f"belongs to project {stand_in_api.OTHER_PROJECT}", report["reason"])
        code, report = run(games_verify, "--plan", str(self.plan_path), "--config", str(self.config))
        self.assertEqual((1, "stopped"), (code, report["status"]))
        self.assertEqual([], self.server.writes())
        self.assertEqual("Foreign", self.server.plain("foreign-game").get("title"))

    def test_an_update_refuses_a_state_from_another_project(self) -> None:
        state = api.read_game(self.server.game("foreign-game")["id"])
        entry = {"slug": "foreign-game", "target": {"status": None, "attributes": {"title": "Mine now"}, "extra_data": {},
                 "payment_methods": None, "role": None, "genres": [], "media": []}, "reads": {}}
        writer = games_apply.Writer()
        with self.assertRaisesRegex(api.ApiError, "nothing was written"):
            games_apply.apply_game(entry, state, {"project_id": stand_in_api.PROJECT, "merchant_id": stand_in_api.MERCHANT}, writer)
        self.assertEqual(0, writer.count)
        self.assertEqual([], self.server.writes())


    def test_a_game_is_read_again_when_its_turn_comes(self) -> None:
        entry = {"slug": "acme-quest", "target": {"status": None, "attributes": {"developer": "Acme"}, "extra_data": {},
                 "payment_methods": None, "role": None, "genres": [], "media": []}, "reads": {}}
        plan = {"project_id": stand_in_api.PROJECT, "merchant_id": stand_in_api.MERCHANT}
        game = self.server.game("acme-quest")
        cases = [
            (f"belongs to project {stand_in_api.OTHER_PROJECT}", "project_id", stand_in_api.OTHER_PROJECT),
            ("changed while earlier games were written", "status", "draft"),
        ]
        for expected, key, value in cases:
            with self.subTest(expected=expected):
                state = api.read_game(game["id"])  # what the preconditions saw
                original = game[key]
                game[key] = value  # what happened while earlier games were written
                writer = games_apply.Writer()
                with self.assertRaisesRegex((api.ApiError, ValueError), expected):
                    games_apply.apply_game(entry, state, plan, writer)
                game[key] = original
                self.assertEqual(0, writer.count)
                self.assertEqual([], self.server.writes())


class VerifyAndClientTests(Base):
    def test_verify_passes_after_an_apply_and_names_a_later_change(self) -> None:
        code, plan = self.plan([{**NEW, "status": "released"}])
        self.apply(plan["confirmation_id"])
        code, report = run(games_verify, "--plan", str(self.plan_path), "--config", str(self.config))
        self.assertEqual((0, "pass", {"nova-run": "pass"}), (code, report["status"], report["games"]))
        self.server.game("nova-run")["extra_data"]["payment_methods"] = []
        code, report = run(games_verify, "--plan", str(self.plan_path), "--config", str(self.config))
        self.assertEqual((1, "differs"), (code, report["status"]))
        self.assertIn("still to do: payment_methods: 1 entries replace 0", report["games"]["nova-run"])

    def test_a_request_outside_the_list_never_reaches_the_network(self) -> None:
        for method, path in (("DELETE", "/integration/games/abc"), ("DELETE", "/integration/tags/abc"),
                             ("POST", "/integration/files"), ("PUT", "/integration/media/abc"),
                             ("POST", "/webhooks/xsolla/payments"), ("GET", "/integration/games/abc/extra")):
            with self.subTest(path=path), self.assertRaisesRegex(api.ApiError, "not a request this skill makes"):
                api.call(method, path)
        self.assertEqual([], self.server.calls)

    def test_a_rate_limit_is_waited_out_and_public_reads_carry_no_token(self) -> None:
        self.server.throttle = 2
        self.assertEqual({"acme-quest"}, api.pub_slugs(stand_in_api.PROJECT))  # the draft and the coin are not listed
        self.assertEqual([1.0, 1.0], self.pauses)
        with mock.patch.object(api, "send", side_effect=lambda method, url, headers, body: (200, {"data": []}, {})) as sent:
            api.pub_slugs(stand_in_api.PROJECT)
            api.list_games()
        public_headers, private_headers = sent.call_args_list[0].args[2], sent.call_args_list[1].args[2]
        self.assertNotIn("Authorization", public_headers)
        self.assertEqual("Bearer " + stand_in_api.TOKEN, private_headers["Authorization"])

    def test_an_error_never_carries_the_token(self) -> None:
        self.server.fail = ("GET", "/integration/games")
        with self.assertRaises(api.ApiError) as caught:
            api.list_games()
        self.assertEqual(500, caught.exception.status)
        self.assertNotIn(stand_in_api.TOKEN, str(caught.exception))


if __name__ == "__main__":
    unittest.main()

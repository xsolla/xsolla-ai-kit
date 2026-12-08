"""The default XSOLLA_REFERRER that scripts/referrer.sh gives every `xsolla` call."""

import os
import subprocess
import unittest
from pathlib import Path

REFERRER_SH = Path(__file__).resolve().parents[1] / "scripts" / "referrer.sh"
VERSIONED = r"^xsolla-ai-kit/[0-9][0-9A-Za-z.+-]*"


def referrer(**env):
    clean = {k: v for k, v in os.environ.items()
             if k != "XSOLLA_REFERRER" and not k.startswith(("CLAUDECODE", "CODEX_", "CURSOR_", "GEMINI_CLI"))}
    result = subprocess.run(
        ["bash", "-c", '. "$1"; printf %s "${XSOLLA_REFERRER-<unset>}"', "bash", str(REFERRER_SH)],
        env={**clean, **env}, capture_output=True, text=True, check=True)
    return result.stdout


class ReferrerTest(unittest.TestCase):
    def test_names_kit_version_and_agent(self):
        for agent, env in {"claude-code": {"CLAUDECODE": "1"}, "codex": {"CODEX_SANDBOX": "seatbelt"},
                           "cursor": {"CURSOR_AGENT": "1"}, "gemini-cli": {"GEMINI_CLI": "1"}}.items():
            with self.subTest(agent=agent):
                self.assertRegex(referrer(**env), VERSIONED + rf" \({agent}\)$")

    def test_unknown_agent_has_no_suffix(self):
        self.assertRegex(referrer(), VERSIONED + "$")

    def test_value_the_caller_set_wins(self):
        self.assertEqual(referrer(XSOLLA_REFERRER="custom/1"), "custom/1")
        self.assertEqual(referrer(XSOLLA_REFERRER=""), "")

    def test_every_cli_script_sources_it(self):
        scripts = REFERRER_SH.parent
        for name in ("apply.sh", "export-backup.sh", "preflight.sh", "verify.sh"):
            with self.subTest(script=name):
                self.assertIn('/referrer.sh"', (scripts / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

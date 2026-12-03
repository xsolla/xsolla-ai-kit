"""The default XSOLLA_REFERRER that scripts/quests_block_summary.py gives every `xsolla` call."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import quests_block_summary  # noqa: E402

VERSIONED = r"^xsolla-ai-kit/[0-9][0-9A-Za-z.+-]*"
AGENT_ENVS = {
    "claude-code": {"CLAUDECODE": "1"},
    "codex": {"CODEX_SANDBOX": "seatbelt"},
    "cursor": {"CURSOR_AGENT": "1"},
    "gemini-cli": {"GEMINI_CLI": "1"},
}


def referrer_at_import(**env: str) -> str:
    """Import the script in a fresh interpreter and return the XSOLLA_REFERRER it leaves."""
    clean = {k: v for k, v in os.environ.items()
             if k != "XSOLLA_REFERRER" and not k.startswith(("CLAUDECODE", "CODEX_", "CURSOR_", "GEMINI_CLI"))}
    code = (f"import os, sys; sys.path.insert(0, {str(SCRIPTS)!r}); import quests_block_summary; "
            "print(os.environ.get('XSOLLA_REFERRER', '<unset>'))")
    result = subprocess.run([sys.executable, "-I", "-c", code], env={**clean, **env},
                            capture_output=True, text=True, check=True)
    return result.stdout.strip()


class KitReferrerTest(unittest.TestCase):
    def test_names_kit_version_and_agent(self):
        for agent, env in AGENT_ENVS.items():
            with self.subTest(agent=agent):
                self.assertRegex(quests_block_summary.kit_referrer(env), VERSIONED + rf" \({agent}\)$")

    def test_unknown_agent_has_no_suffix(self):
        self.assertRegex(quests_block_summary.kit_referrer({}), VERSIONED + "$")

    def test_default_is_set_at_import(self):
        self.assertRegex(referrer_at_import(CLAUDECODE="1"), VERSIONED + r" \(claude-code\)$")

    def test_value_the_caller_set_wins(self):
        self.assertEqual(referrer_at_import(XSOLLA_REFERRER="custom/1"), "custom/1")
        self.assertEqual(referrer_at_import(XSOLLA_REFERRER=""), "")


if __name__ == "__main__":
    unittest.main()

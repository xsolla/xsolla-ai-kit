"""The two Python snippets in SKILL.md: the Step 0 `.env` check and the Step 5 ID writer."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "SKILL.md"
CHECK, WRITE = re.findall(r"^python3 - [^\n]*<<'PY'\n(.*?)^PY$",
                          SKILL.read_text(encoding="utf-8"), re.S | re.M)
NAMES = ("XSOLLA_MERCHANT_ID", "XSOLLA_PROJECT_ID", "XSOLLA_PROJECT_API_KEY")


class SnippetTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.env = Path(folder.name) / ".env"

    def run_snippet(self, code: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-", *args], input=code, cwd=self.env.parent,
                              capture_output=True, text=True)

    def check(self) -> dict:
        result = self.run_snippet(CHECK)
        self.assertEqual(result.returncode, 0, result.stderr)
        return dict(line.split(": ") for line in result.stdout.splitlines())


class CheckTest(SnippetTest):
    def test_no_file_reports_every_name_missing(self):
        self.assertEqual(self.check(), dict.fromkeys(NAMES, "missing"))

    def test_reports_names_and_never_values(self):
        self.env.write_text("XSOLLA_MERCHANT_ID=11\nexport XSOLLA_PROJECT_ID='22'\n"
                            'XSOLLA_PROJECT_API_KEY="not-a-real-key"\n')
        result = self.run_snippet(CHECK)
        self.assertEqual(result.stdout.splitlines(), [f"{name}: set" for name in NAMES])
        self.assertNotIn("not-a-real-key", result.stdout + result.stderr)

    def test_empty_values_are_missing(self):
        self.env.write_text('XSOLLA_MERCHANT_ID=\nXSOLLA_PROJECT_ID=""\n')
        self.assertEqual(self.check(), dict.fromkeys(NAMES, "missing"))

    def test_inline_comment_alone_is_missing(self):
        self.env.write_text("XSOLLA_MERCHANT_ID=11 # ours\nXSOLLA_PROJECT_API_KEY= # todo\n")
        self.assertEqual(self.check(), {"XSOLLA_MERCHANT_ID": "set",
                                        "XSOLLA_PROJECT_ID": "missing",
                                        "XSOLLA_PROJECT_API_KEY": "missing"})

    def test_byte_order_mark_does_not_hide_the_first_name(self):
        self.env.write_bytes(b"\xef\xbb\xbfXSOLLA_MERCHANT_ID=11\n")
        self.assertEqual(self.check()["XSOLLA_MERCHANT_ID"], "set")


class WriteTest(SnippetTest):
    def write(self, *args: str) -> subprocess.CompletedProcess:
        result = self.run_snippet(WRITE, *args)
        self.assertEqual(result.stdout, "")
        return result

    def test_creates_the_file_with_an_empty_key_line(self):
        self.assertEqual(self.write("11", "22").returncode, 0)
        self.assertEqual(self.env.read_bytes(),
                         b"XSOLLA_MERCHANT_ID=11\nXSOLLA_PROJECT_ID=22\nXSOLLA_PROJECT_API_KEY=\n")
        self.assertEqual(self.check(), {"XSOLLA_MERCHANT_ID": "set", "XSOLLA_PROJECT_ID": "set",
                                        "XSOLLA_PROJECT_API_KEY": "missing"})

    @unittest.skipUnless(os.name == "posix", "file modes are POSIX only")
    def test_file_is_readable_by_its_owner_only(self):
        self.write("11", "22")
        self.assertEqual(self.env.stat().st_mode & 0o777, 0o600)
        self.env.chmod(0o644)
        self.write("11", "22")
        self.assertEqual(self.env.stat().st_mode & 0o777, 0o600)

    def test_updates_in_place_and_keeps_every_other_line(self):
        self.env.write_bytes(b"# shop settings\r\nexport XSOLLA_MERCHANT_ID=1\r\nOTHER=keep\r\n"
                             b"XSOLLA_PROJECT_API_KEY=not-a-real-key\r\n\r\n"
                             b"XSOLLA_PROJECT_ID=5\r\n#XSOLLA_PROJECT_ID=6\r\nXSOLLA_PROJECT_ID=7")
        self.assertEqual(self.write("11", "22").returncode, 0)
        self.assertEqual(self.env.read_bytes(),
                         b"# shop settings\r\nexport XSOLLA_MERCHANT_ID=11\r\nOTHER=keep\r\n"
                         b"XSOLLA_PROJECT_API_KEY=not-a-real-key\r\n\r\n"
                         b"XSOLLA_PROJECT_ID=22\r\n#XSOLLA_PROJECT_ID=6\r\nXSOLLA_PROJECT_ID=22\r\n")

    def test_running_twice_changes_nothing(self):
        self.write("11", "22")
        first = self.env.read_bytes()
        self.write("11", "22")
        self.assertEqual(self.env.read_bytes(), first)

    def test_refuses_anything_but_two_numbers(self):
        for args in (("{merchant_id}", "22"), ("11",), ("11", "22", "not-a-real-key")):
            with self.subTest(args=args):
                result = self.write(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("not-a-real-key", result.stderr)
                self.assertFalse(self.env.exists())


if __name__ == "__main__":
    unittest.main()

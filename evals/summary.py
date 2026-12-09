#!/usr/bin/env python3
"""Print an eval run as a Markdown summary: each case's score with and without the kit, and
the checks that failed.

    python3 evals/summary.py <run.json>

`run.json` is what `evals/run.sh --json <path>` writes. The exit code is 1 when the
harness case failed, because then the stand-in CLI was not the one that answered and no
other score can be trusted; scores alone never fail it.
"""

from __future__ import annotations

import json
import sys


def mean(runs: list[dict]) -> str:
    return f"{sum(run['score'] for run in runs) / len(runs):.2f}" if runs else "–"


def failed_checks(runs: list[dict]) -> str:
    """`check 1/3` for every scored check that failed in at least one run."""
    names = [g["name"] for g in runs[0]["graders"]] if runs else []
    parts = []
    for name in names:
        graders = [g for run in runs for g in run["graders"] if g["name"] == name]
        passed = sum(1 for g in graders if g["passed"])
        if passed < len(graders):
            parts.append(f"{name} {passed}/{len(graders)}")
    return ", ".join(parts)


def main(path: str) -> int:
    with open(path, encoding="utf-8") as file:
        result = json.load(file)
    lines = [f"Cost ${result['costUsd']:.2f}, {result['durationSeconds']} s, "
             f"Claude Code {result.get('claudeVersion', '?')}."]
    if result.get("partial"):
        lines.append("**The run stopped early; the scores below are partial.**")
    lines += ["", "| Case | With the kit | Without | Failed checks with the kit |", "| --- | --- | --- | --- |"]
    harness_ok = True
    for case in result["cases"]:
        with_kit, without = case["arms"].get("with", []), case["arms"].get("without", [])
        lines.append(f"| {case['name']} | {mean(with_kit)} | {mean(without)} | {failed_checks(with_kit)} |")
        if "harness" in case.get("dir", "") and any(run["score"] < 1 for run in with_kit + without):
            harness_ok = False
    if not harness_ok:
        lines += ["", "**The harness case failed: the stand-in CLI did not answer. Trust no score above.**"]
    print("\n".join(lines))
    return 0 if harness_ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

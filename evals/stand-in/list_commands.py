#!/usr/bin/env python3
"""Print the commands of the installed `xsolla` CLI, per group, with their flags, as JSON.

It reads help text only and calls nothing else. Run it after a CLI release and review the
diff, then set the same version in state.json:

    python3 evals/stand-in/list_commands.py > evals/stand-in/commands.json
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

# Help sections that list something other than commands.
NOT_COMMANDS = {"Usage:", "Flags:", "Global Flags:", "Examples:", "Aliases:", "Response:",
                "Authentication:"}


def help_of(args: list[str]) -> list[str]:
    result = subprocess.run(["xsolla", *args, "--help"], capture_output=True, text=True)
    return result.stdout.splitlines()


def names(args: list[str]) -> list[str]:
    found, listing = [], False
    for line in help_of(args):
        if line and not line.startswith(" "):
            # A group may split its commands under headings of its own, as `publisher` does.
            listing = line.endswith(":") and line not in NOT_COMMANDS
        elif listing and (match := re.match(r"  ([a-z][\w-]*)\s", line)):
            if match.group(1) != "xsolla":  # an example line such as `xsolla auth login`
                found.append(match.group(1))
    return sorted(found)


def flags(args: list[str]) -> list[str]:
    """The flags under `Flags:`, each as `--name type`, or `--name` when it takes no value."""
    found, own = [], False
    for line in help_of(args):
        if line and not line.startswith(" "):
            own = line == "Flags:"
        # The type is whatever sits between the name and the description, one word or several.
        elif own and (match := re.match(r"\s+(?:-\w, )?(--[\w-]+)(?: (\S.*?))?(?:\s{2,}|$)", line)):
            found.append(" ".join(part for part in match.groups() if part))
    return found


if __name__ == "__main__":
    groups = {group: {name: flags([group, name]) for name in names([group])} for group in names([])}
    json.dump({"global_flags": flags([]), "groups": groups}, sys.stdout, indent=1)
    sys.stdout.write("\n")

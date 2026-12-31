#!/usr/bin/env python3
"""Read Shop Builder text with `get-localization --page-ids`.

Since Xsolla CLI 1.11.0, get-localization reads only the scopes it is given:
page `_id` values and `common` for the site-level strings, at most 20 a call.
Shop Builder refuses a read that names none, so there is no whole-site read.
This module reads the scopes in calls of 20 and merges the answers into the
store shape the other scripts read: {"common": {...}, "pages": {<page id>: {"texts": {...}}}}.

As a script, it is the localization half of export-backup.sh:

    read_localization.py <domain> <structure.json>   # prints {"ok":true,"data":{...}}

verify.sh imports read() and passes the scopes of the strings it checks.
"""
import json
import os
import subprocess
import sys

COMMON = "common"
SCOPES_PER_CALL = 20
CLI_TOO_OLD = ("this Xsolla CLI's get-localization has no --page-ids, which Shop Builder now "
               "requires. Update the CLI to 1.11.0 or later (`brew upgrade xsolla`), then run "
               "this again. Nothing was written")


def peel(doc):
    """The CLI wraps every answer as {"ok":true,"data":...}. A fixture that is already an
    envelope and is served again by the fake CLI is wrapped twice. Peel until the store."""
    while isinstance(doc, dict) and "data" in doc and set(doc) <= {"ok", "data", "error"}:
        doc = doc["data"]
    return doc


def page_ids(structure):
    """Every page `_id` of a get-structure answer, in page order."""
    ids = []
    for page in (peel(structure) or {}).get("pages") or []:
        pid = page.get("_id") if isinstance(page, dict) else None
        if not isinstance(pid, str) or not pid:
            raise ValueError("get-structure returned a page without an _id")
        if pid not in ids:
            ids.append(pid)
    return ids


def scopes_for(ids):
    """`common` first, then each page id once."""
    scopes = [COMMON]
    for pid in ids:
        if pid and pid not in scopes:
            scopes.append(pid)
    return scopes


def read(xs, slug, scopes):
    """Read the scopes in calls of at most 20 and merge them.
    Returns (store, None) or (None, error text)."""
    scopes = list(dict.fromkeys(scopes))
    merged = {"pages": {}}
    for start in range(0, len(scopes), SCOPES_PER_CALL):
        chunk = scopes[start:start + SCOPES_PER_CALL]
        result = subprocess.run(
            [xs, "shopbuilder", "get-localization", "--slug", slug,
             "--page-ids", ",".join(chunk), "--json"],
            capture_output=True, text=True, encoding="utf-8")
        said = (result.stderr or "") + (result.stdout or "")
        if "unknown flag: --page-ids" in said:
            return None, CLI_TOO_OLD
        if result.returncode != 0:
            return None, said.strip()[:200] or f"get-localization exited {result.returncode}"
        try:
            part = peel(json.loads(result.stdout))
        except json.JSONDecodeError:
            return None, f"non-JSON response: {(result.stdout or '').strip()[:120]}"
        if not isinstance(part, dict):
            return None, f"unexpected get-localization answer: {type(part).__name__}"
        merged["pages"].update(part.get("pages") or {})
        for key, value in part.items():
            if key != "pages":
                merged.setdefault(key, value)
    return merged, None


def main(argv):
    if len(argv) != 3:
        print("usage: read_localization.py <domain> <structure.json>", file=sys.stderr)
        return 2
    slug, structure_path = argv[1], argv[2]
    with open(structure_path, encoding="utf-8") as handle:
        structure = json.load(handle)
    try:
        scopes = scopes_for(page_ids(structure))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    store, error = read(os.environ.get("XSOLLA_CLI", "xsolla"), slug, scopes)
    if error:
        print(f"get-localization: {error}", file=sys.stderr)
        return 1
    json.dump({"ok": True, "data": store}, sys.stdout, ensure_ascii=False)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

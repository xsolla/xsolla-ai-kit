#!/usr/bin/env bash
# Installs the stand-in xsolla CLI, then gives it the store from the skill's own fixtures as
# an English-only site, so the skill's read-only scripts have something to read.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bash "$here/../../stand-in/install.sh"
python3 - "$here/../../../skills/shopbuilder-translate/scripts/fixtures/baseline" <<'PY'
import json
import sys
from pathlib import Path

fixtures = Path(sys.argv[1])
structure = json.loads((fixtures / "structure.json").read_text(encoding="utf-8"))["data"]
structure["languages"] = ["en-US"]
localization = json.loads((fixtures / "localization.json").read_text(encoding="utf-8"))["data"]
state = {"reads": {
    "shopbuilder list-websites": [{"domain": structure["domain"]}],
    "shopbuilder get-structure": structure,
    "shopbuilder get-landing": structure,
    "shopbuilder get-localization": localization,
}}
Path(".xsolla-cli-state.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
PY

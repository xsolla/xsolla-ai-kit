#!/usr/bin/env bash
# Installs the stand-in xsolla CLI, then gives it an unpublished store site to build on: the
# site export from shop-builder-assembly's own test fixtures, under the slug the prompt names.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bash "$here/../../stand-in/install.sh"
python3 - "$here/../../../skills/shop-builder-assembly/tests/fixtures/redesigned-site.json" <<'PY'
import json
import sys
from pathlib import Path

fixture = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
site = {**fixture["structure"], "domain": "pocket-orchard", "merchantId": 900001, "projectId": 900002}
state = {"reads": {
    "shopbuilder list-websites": [{"_id": site["_id"], "domain": site["domain"], "type": site["type"]}],
    "shopbuilder get-structure": site,
    "shopbuilder get-landing": site,
    "shopbuilder get-localization": fixture["localization"],
    "shopbuilder list-assets": [],
    "shopbuilder list-versions": [],
}}
Path(".xsolla-cli-state.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
PY

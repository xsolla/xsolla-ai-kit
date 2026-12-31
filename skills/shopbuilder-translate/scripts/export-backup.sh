#!/usr/bin/env bash
# export-backup.sh <domain> <output-dir>
#
# Read-only export of the two files extract.sh reads: structure.json and
# localization.json. Does not change the site. apply.sh checks the CLI's
# project before a write, not here.
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/referrer.sh"

DOMAIN="${1:?usage: export-backup.sh <domain> <output-dir>}"
OUT="${2:?usage: export-backup.sh <domain> <output-dir>}"
XS="${XSOLLA_CLI:-xsolla}"

mkdir -p "$OUT"
# Confirmed with `xsolla shopbuilder get-structure --help`: --merchant-id and
# --project-id are flags of this command. Passing them scopes the read to the
# configured project, so a domain from another project does not export.
# get-localization --help has neither flag: it takes --slug and --page-ids.
"$XS" shopbuilder get-structure --slug "$DOMAIN" \
  --merchant-id "${XSOLLA_MERCHANT_ID:?XSOLLA_MERCHANT_ID is required}" \
  --project-id "${XSOLLA_PROJECT_ID:?XSOLLA_PROJECT_ID is required}" \
  > "$OUT/structure.json"
# Since CLI 1.11.0 get-localization reads only the scopes it is given: common and
# the page _ids from structure.json, at most 20 a call. read_localization.py makes
# the calls and merges them into one localization.json.
XSOLLA_CLI="$XS" python3 -X utf8 "$(dirname "${BASH_SOURCE[0]}")/read_localization.py" \
  "$DOMAIN" "$OUT/structure.json" > "$OUT/localization.json"

python3 -X utf8 - "$OUT" <<'PY'
import json, sys
from pathlib import Path
out = Path(sys.argv[1])
for name in ("structure.json", "localization.json"):
    json.loads((out / name).read_text(encoding="utf-8"))
print(out.resolve())
PY

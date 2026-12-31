#!/usr/bin/env bash
# preflight.sh — verify the environment before any Shop Builder translation. Fails loudly.
# Catalog and LiveOps text are out of scope. This check is the storefront only.
# apply.sh checks the CLI's project before the first write.
# There is no production-project denylist.
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/referrer.sh"

RED=$'\033[31m'; GRN=$'\033[32m'; YEL=$'\033[33m'; RST=$'\033[0m'
fail=0
ok()   { printf '%s  ok  %s %s\n' "$GRN" "$RST" "$1"; }
bad()  { printf '%s FAIL %s %s\n' "$RED" "$RST" "$1"; fail=1; }
warn() { printf '%s warn %s %s\n' "$YEL" "$RST" "$1"; }

echo "== xsolla CLI =="
XS="${XSOLLA_CLI:-$(command -v xsolla 2>/dev/null || true)}"
if [ -z "$XS" ]; then
  bad "xsolla CLI not on PATH. Set XSOLLA_CLI=/abs/path/to/xsolla to override."
else
  ok "using $XS ($("$XS" --version 2>/dev/null | head -1))"
fi

if [ -n "$XS" ]; then
  echo "== required subcommands =="
  # Read each command's own usage line. The shopbuilder listing hides deprecated
  # commands, and an unknown command prints the parent help instead.
  for c in get-structure get-localization update-many-localization add-language get-block; do
    usage="$("$XS" shopbuilder "$c" --help 2>&1 || true)"
    grep -qE "^\s*xsolla shopbuilder $c( |$)" <<<"$usage" && ok "shopbuilder $c" || bad "shopbuilder $c MISSING"
  done
  # Since CLI 1.11.0 Shop Builder reads text by scope: get-localization needs
  # --page-ids, and an older CLI has no such flag. Look for it in the flag list.
  usage="$("$XS" shopbuilder get-localization --help 2>&1 || true)"
  if grep -qE '^\s+--page-ids ' <<<"$usage"; then
    ok "shopbuilder get-localization --page-ids"
  else
    bad "this CLI's get-localization has no --page-ids, which Shop Builder now requires. Update the CLI to 1.11.0 or later (brew upgrade xsolla)."
  fi
fi

echo "== credentials =="
acct=""; [ -n "$XS" ] && acct="$("$XS" auth list-account 2>&1 || true)"
if [ -n "$acct" ] && ! grep -qi 'no accounts stored' <<<"$acct"; then
  ok "xsolla auth session present (Shop Builder session auto-bootstraps)"
else
  bad "no auth. Run 'xsolla auth login' (add --audience https://api.xsolla.com if it asks). Do not pass a session token by hand."
fi
[ -n "${XSOLLA_PROJECT_ID:-}" ]  && ok "XSOLLA_PROJECT_ID set"  || bad "XSOLLA_PROJECT_ID unset"
[ -n "${XSOLLA_MERCHANT_ID:-}" ] && ok "XSOLLA_MERCHANT_ID set" || bad "XSOLLA_MERCHANT_ID unset"

echo "== CLI sandbox =="
# Shop Builder has no sandbox. Same rule as game-web-portal: refuse only when
# config sandbox is true. A missing key counts as off.
if [ -z "$XS" ]; then
  bad "cannot check CLI sandbox mode without the xsolla CLI"
elif ! command -v python3 >/dev/null 2>&1; then
  bad "python3 is required to read the CLI sandbox flag"
else
  cfg="$("$XS" config list --json 2>/dev/null || true)"
  sandbox="$(printf '%s' "$cfg" | python3 -X utf8 -c '
import json, sys
raw = sys.stdin.read().strip()
def finish(value):
    print(value)
    raise SystemExit(0)
if not raw:
    finish("unreadable")
try:
    doc = json.loads(raw)
except json.JSONDecodeError:
    finish("unreadable")
if isinstance(doc, dict) and doc.get("ok") is False:
    finish("unreadable")
if isinstance(doc, dict) and doc.get("ok") is True and "data" in doc:
    doc = doc["data"]
if not isinstance(doc, dict):
    finish("unreadable")
finish("true" if doc.get("sandbox") is True else "false")
')"
  if [ "$sandbox" = "true" ]; then
    bad "the CLI's sandbox mode is on: Shop Builder has no sandbox, turn it off"
  elif [ "$sandbox" = "false" ]; then
    ok "CLI sandbox is off"
  else
    bad "could not read CLI config to check sandbox mode"
  fi
fi

echo "== tooling =="
command -v python3 >/dev/null 2>&1 && ok "python3" || bad "python3 not installed"

echo
if [ "$fail" = 0 ]; then echo "${GRN}preflight passed${RST}"
else echo "${RED}preflight failed — fix the above before backup/extract/apply${RST}"; exit 1; fi

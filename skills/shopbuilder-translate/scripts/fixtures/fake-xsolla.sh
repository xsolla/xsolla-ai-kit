#!/usr/bin/env bash
# A stand-in for the xsolla CLI, so verify.sh can be exercised with no network and no store.
# Serves canned responses from $FAKE_STORE, in the SAME envelope the real CLI uses
# ({"ok":true,"data":…}) — the envelope is itself a trap worth testing against.
set -euo pipefail
STORE="${FAKE_STORE:?FAKE_STORE must point at a fixture store dir}"
GROUP="${1:-}"; CMD="${2:-}"; shift 2 || true

arg() { # arg <flag> — value of a --flag from the remaining args
  local want="$1"; shift || true
  while [ $# -gt 0 ]; do [ "$1" = "$want" ] && { echo "${2:-}"; return 0; }; shift; done
  return 0
}
emit() { [ -f "$1" ] || { echo "not found: $(basename "$1")" >&2; exit 1; }; printf '{"ok":true,"data":%s}' "$(cat "$1")"; }

# FAKE_CALL_LOG: one line a call, so a test can count and read the calls.
[ -z "${FAKE_CALL_LOG:-}" ] || printf '%s %s %s\n' "$GROUP" "$CMD" "$*" >> "$FAKE_CALL_LOG"

if [ -n "${FAKE_FAIL_CMD:-}" ] && [ "${FAKE_FAIL_CMD}" = "$GROUP $CMD" ]; then
  echo "forced failure" >&2
  exit 1
fi

case "$GROUP $CMD" in
  "config list")
      m="${FAKE_CONFIG_MERCHANT:-1}"
      p="${FAKE_CONFIG_PROJECT:-2}"
      printf '{"ok":true,"data":{"merchant_id":%s,"project_id":%s}}' "$m" "$p" ;;
  "shopbuilder list-websites")
      # Real command takes --merchant-id and --project-id. Do not pass --all:
      # that would list sites outside the configured project.
      for a in "$@"; do
        case "$a" in --all) echo "list-websites must not be called with --all" >&2; exit 1 ;; esac
      done
      mid="$(arg --merchant-id "$@")"
      pid="$(arg --project-id "$@")"
      if [ -z "$mid" ] || [ -z "$pid" ]; then
        echo "merchant-id and project-id are required" >&2
        exit 1
      fi
      if [ -n "${FAKE_SITES:-}" ]; then
        printf '%s\n' "$FAKE_SITES"
      else
        domain="$(jq -r 'if .data.domain then .data.domain elif .domain then .domain else empty end' "$STORE/structure.json")"
        printf '{"ok":true,"data":[{"domain":"%s"}]}' "$domain"
      fi ;;
  "shopbuilder get-localization")
      # The real command takes --slug ONLY; --merchant-id is a hard 'unknown flag' that
      # prints plain text. Reproduce that, so the caller is tested against it.
      for a in "$@"; do case "$a" in --merchant-id|--project-id)
        echo "unknown flag: $a" >&2; exit 1 ;; esac; done
      # Since CLI 1.11.0 --page-ids is required: page ids and common, at most 20 a call,
      # and the answer holds only the scopes asked for. FAKE_NO_PAGE_IDS plays a CLI
      # older than 1.11.0, which has no such flag.
      for a in "$@"; do case "$a" in --page-ids) [ -z "${FAKE_NO_PAGE_IDS:-}" ] || {
        echo "unknown flag: --page-ids" >&2; exit 1; } ;; esac; done
      ids="$(arg --page-ids "$@")"
      [ -n "$ids" ] || { echo 'Error: required flag(s) "page-ids" not set' >&2; exit 1; }
      [ "$(tr ',' '\n' <<<"$ids" | grep -c .)" -le 20 ] || { echo "at most 20 scopes" >&2; exit 1; }
      [ -f "$STORE/localization.json" ] || { echo "not found: localization.json" >&2; exit 1; }
      body="$(jq -c --arg ids "$ids" '
        def store: if type == "object" and has("data") and ((keys - ["ok", "data", "error"]) | length == 0)
                   then .data | store else . end;
        ($ids | split(",")) as $s | store as $st
        | {pages: (($st.pages // {}) | with_entries(select(.key as $k | $s | index($k))))}
          + (if $s | index("common") then {common: ($st.common // {})} else {} end)' \
        "$STORE/localization.json")"
      printf '{"ok":true,"data":%s}' "$body" ;;
  "shopbuilder get-structure")
      # Real CLI accepts --merchant-id and --project-id. A domain on another project
      # fails the read. FAKE_OWNED_PROJECT sets the only project this fixture serves.
      owned="$(arg --project-id "$@")"
      if [ -n "${FAKE_OWNED_PROJECT:-}" ] && [ "$owned" != "$FAKE_OWNED_PROJECT" ]; then
        echo "domain is not on this project" >&2
        exit 1
      fi
      if [ -n "${FAKE_LANG_FILE:-}" ] && [ -f "$FAKE_LANG_FILE" ]; then
        # baseline/ is already an envelope: set the list on the structure inside it.
        body="$(jq -c --slurpfile langs "$FAKE_LANG_FILE" \
          'if has("data") then .data.languages = $langs[0] else .languages = $langs[0] end' "$STORE/structure.json")"
        printf '{"ok":true,"data":%s}' "$body"
      else
        emit "$STORE/structure.json"
      fi ;;
  "shopbuilder update-many-localization")
      echo '{"ok":true,"data":{}}' ;;
  "shopbuilder add-language"|"shopbuilder delete-language")
      # FAKE_LANG_TAKEN: the language was enabled after the caller last read the list.
      if [ "$CMD" = "add-language" ] && [ -n "${FAKE_LANG_TAKEN:-}" ]; then
        echo "language is taken" >&2
        exit 1
      fi
      # No language file: the caller is not exercising order. Succeed so a store that
      # already opens in the target does not need a mutable list.
      [ -n "${FAKE_LANG_FILE:-}" ] || { echo '{"ok":true,"data":{}}'; exit 0; }
      lang="$(arg --language "$@")"
      if [ "$CMD" = "add-language" ] && [ "$lang" = "${FAKE_LANG_REJECT:-}" ]; then
        echo "language $lang is not enabled on the project" >&2
        exit 1
      fi
      if [ "$CMD" = "add-language" ]; then
        if jq -e --arg l "$lang" 'index($l) != null' "$FAKE_LANG_FILE" >/dev/null; then
          echo "language is taken" >&2
          exit 1
        fi
        jq -c --arg l "$lang" '. + [$l]' "$FAKE_LANG_FILE" > "$FAKE_LANG_FILE.tmp"
      else
        jq -c --arg l "$lang" 'map(select(. != $l))' "$FAKE_LANG_FILE" > "$FAKE_LANG_FILE.tmp"
      fi
      mv "$FAKE_LANG_FILE.tmp" "$FAKE_LANG_FILE"
      echo '{"ok":true,"data":{}}' ;;
  *) echo "fake-xsolla: unhandled '$GROUP $CMD'" >&2; exit 1 ;;
esac

#!/usr/bin/env bash
# referrer.sh — sourced by every script here that runs the xsolla CLI.
#
# Every `xsolla` call names the kit: the CLI (1.10.0+) sends XSOLLA_REFERRER as the Referer
# header, and older CLIs ignore it. A value the caller set, even an empty one, wins.
# Default: `xsolla-ai-kit/<version> (<agent>)`, the version from the kit's plugin manifest.
if [ -z "${XSOLLA_REFERRER+set}" ]; then
  _kit_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  _kit_ref="xsolla-ai-kit"
  while [ -n "$_kit_dir" ] && [ "$_kit_dir" != "/" ]; do
    if [ -f "$_kit_dir/.claude-plugin/plugin.json" ]; then
      _kit_version="$(python3 -X utf8 -I -c 'import json, sys; v = json.load(open(sys.argv[1], encoding="utf-8")).get("version"); print(v if isinstance(v, str) else "")' \
        "$_kit_dir/.claude-plugin/plugin.json" 2>/dev/null || true)"
      [ -n "$_kit_version" ] && _kit_ref="$_kit_ref/$_kit_version"
      break
    fi
    _kit_dir="$(dirname "$_kit_dir")"
  done
  if [ -n "${CLAUDECODE:-}" ]; then _kit_ref="$_kit_ref (claude-code)"
  elif [ -n "${CODEX_SANDBOX:-}${CODEX_SANDBOX_NETWORK_DISABLED:-}${CODEX_THREAD_ID:-}" ]; then _kit_ref="$_kit_ref (codex)"
  elif [ -n "${CURSOR_AGENT:-}${CURSOR_TRACE_ID:-}" ]; then _kit_ref="$_kit_ref (cursor)"
  elif [ -n "${GEMINI_CLI:-}" ]; then _kit_ref="$_kit_ref (gemini-cli)"
  fi
  # The CLI refuses anything but printable ASCII up to 256 characters.
  _kit_ref="$(printf '%s' "$_kit_ref" | LC_ALL=C tr -cd '\040-\176' | cut -c1-256)"
  export XSOLLA_REFERRER="$_kit_ref"
  unset _kit_dir _kit_ref _kit_version
fi

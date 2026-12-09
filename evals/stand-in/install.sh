#!/usr/bin/env bash
# Scaffold step for every case that may call the xsolla CLI: it puts the stand-in first
# on the PATH of the run's shell, so no `xsolla ...` call reaches a signed-in CLI.
#
# The eval harness runs it in the run's empty workspace with HOME set to a temporary
# home. It only ever writes into that temporary home.
set -euo pipefail

case "$HOME" in
  /private/tmp/*|/tmp/*|/private/var/folders/*|/var/folders/*) ;;
  *) echo "install.sh: HOME ($HOME) is not a temporary eval home; nothing was changed" >&2; exit 1 ;;
esac

src="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bin="$HOME/.local/bin"
mkdir -p "$bin"
cp "$src/commands.json" "$src/state.json" "$bin/"
cp "$src/xsolla" "$bin/xsolla.py"
# Resolve the interpreter now, outside the run's sandbox: on macOS /usr/bin/python3 is a
# shim that tries to write a cache file on every start, which the sandbox refuses.
python="$(python3 -c 'import sys; print(sys.executable)')"
printf '#!/bin/sh\nexec "%s" "%s/xsolla.py" "$@"\n' "$python" "$bin" > "$bin/xsolla"
chmod +x "$bin/xsolla"
# An empty call log, so a case can check "no write" even when the CLI was never called.
: > .xsolla-cli.log
for rc in .zshenv .zshrc .bashrc .bash_profile .profile; do
  printf 'export PATH="%s:$PATH"\n' "$bin" >> "$HOME/$rc"
done

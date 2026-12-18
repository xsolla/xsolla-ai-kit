#!/usr/bin/env bash
# Installs the stand-in xsolla CLI for this run; see ../../stand-in/install.sh.
exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../../stand-in/install.sh"

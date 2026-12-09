#!/usr/bin/env bash
# Run the eval suite with the stand-in `xsolla` CLI in place of the real one.
#
# Always start the suite through this script. `--scaffold` lets each case install the
# stand-in on the PATH of its run (stand-in/install.sh); without it, a case's `xsolla ...`
# call reaches the CLI you are signed in to. The harness/stand-in-on-path case fails when
# the stand-in was not the one that answered: if it fails, trust no other result.
#
# `--allow-tools Bash` gives each run its shell. The eval harness confines that shell: it
# can write only inside the run's own workspace and has no network. Allowing only
# `xsolla` commands made agents stop on a refused `ls` or `for` loop, which scored the
# harness, not the skills.
#
# `--judge-model sonnet`: the default judge failed a reply that plainly met its rubric.
#
#   evals/run.sh                                   # every case, 3 runs, with and without the kit
#   evals/run.sh --case 'mobile-*' --runs 1 --ablation none
#
# Any other `claude plugin eval` flag passes through.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
claude plugin eval "$here/.." --scaffold --allow-tools Bash --judge-model sonnet "$@"

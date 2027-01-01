#!/usr/bin/env bash
# migration-kind: heal
# 039-finish-the-move — ask for the one run that brings what an older update text could not.
#
# The text that runs an update comes from the release before, and it checks out the paths that
# release's manifest names. A folder that is new in this release is not among them. While landing
# the installed release would still change a file here, this prints the command that finishes it,
# for the agent running the update, and exits non-zero, so the next update asks again. It writes
# one thing: a committed skill of the owner's that the older text removed.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

bash "$REPO_ROOT/scripts/lib/interpreter.sh" "$SCRIPT_DIR/_039_finish_the_move.py" --repo-root "$REPO_ROOT"

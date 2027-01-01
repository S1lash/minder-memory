#!/usr/bin/env bash
# Is the base free for this tick's skills? What a dead run left is removed; a lock of a
# run that may be alive stops the tick. Which locks there are, and when one is dead, is
# known to `scripts/lib/locks.py` alone.
#
# Usage:
#   bash scripts/scheduler/lock-check.sh
#
# Exit codes:
#   0 — free (safe to proceed)
#   1 — held, or it could not be told; who holds it and the way out are on stderr

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if ! python3 "$SCRIPT_DIR/../lib/locks.py" sweep; then
  echo "lock-check: this tick stops here" >&2
  exit 1
fi

echo "lock-check: clear"

#!/usr/bin/env bash
# migration-kind: heal
# 038-people-lifecycle-backfill — ask for the people backfill until it is done.
#
# The backfill rewrites owner data, so this never runs it. While
# people_backfill.py status --require-done fails — work left, or the status
# could not be read — it prints the command for the agent running the update
# and exits non-zero, so the next update asks again.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

if bash "$REPO_ROOT/scripts/lib/interpreter.sh" "$REPO_ROOT/zettelkasten/_system/scripts/people_backfill.py" status --require-done --root "$REPO_ROOT/zettelkasten" >/dev/null; then
  echo "[migration 038] the people backfill is done"
  exit 0
fi

echo "[migration 038] run /minder:mem:lint --people-backfill to finish the people backfill"
exit 1

#!/usr/bin/env bash
# migration-kind: heal
# 040-base-line-in-the-block — the managed block names the base, and nothing is rendered.
#
# The text that runs an update comes from the release before and does not refresh this machine by
# itself, so this runs the installer. Before the update is committed it links only what the last
# commit holds, and the entries an older installer rendered stay until then; the run that 039
# asks for does the rest.
#
# `heal`: every step of the installer leaves a machine that works, so a failure is recorded
# `partial` and the next update tries again.
#
# `--if-present`: a machine that was never wired, or was unwired, is left alone. Exit 3 says that,
# or that another clone owns the machine, or that this clone is never wired: complete.
#
# Idempotent: the installer does what is missing.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
INSTALLER="integrations/claude-code/install.sh"
# Not through INSTALLER: in an update that lands `scripts/` alone it is still the older release's,
# which knows no flags and takes the machine of another clone.
RUN="scripts/install/run.sh"

if [ ! -f "$REPO_ROOT/$INSTALLER" ]; then
  echo "[migration 040] no $INSTALLER in this clone — no machine to refresh"
  exit 0
fi

rc=0
( cd "$REPO_ROOT" && bash "$RUN" apply --if-present ) || rc=$?
if [ "$rc" -eq 3 ]; then
  echo "[migration 040] nothing to do here: this machine is not this clone's to refresh (see above)"
  exit 0
fi
if [ "$rc" -ne 0 ]; then
  echo "[migration 040] the installer exited $rc — what worked before still works." >&2
  echo "[migration 040] Run it by hand, or let the next update retry:" >&2
  echo "    bash $RUN apply --if-present" >&2
  exit "$rc"
fi
echo "[migration 040] the wiring is up to date"

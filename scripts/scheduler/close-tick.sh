#!/usr/bin/env bash
# Close a scheduler tick: measure it, deliver it, and record the outcome.
#
# One command instead of two, because every step a model has to remember at
# the end of a long run is a step it can forget — and the step that was being
# forgotten was the delivery itself. The outcome lands in the tick's record
# (`tick_state.py`), which is what the closing guard (`.claude/hooks/tick_guard.py`)
# reads before it lets the run end.
#
# On a final close the last word is the line `final status: …`: `success` only
# when every mandatory step of the tick left its proof (`run_steps.py`). The
# prompts print that line as it stands. An incomplete run is delivered and closed
# like any other; only what it says about itself differs.
#
# Usage:
#   bash scripts/scheduler/close-tick.sh <tag> [--checkpoint] [--resolve-by-main]
#
#   <tag>              scheduler/process, scheduler/lint, scheduler/agent-lens,
#                      scheduler/roles or scheduler/content
#   --checkpoint       deliver what is done so far and keep the tick open
#                      (process delivers once before maintain, once after)
#   --resolve-by-main  last resort for a conflict the tick could not resolve —
#                      passed by the guard, never by a prompt
#
# Exit codes (finalize-tick.sh's, passed through):
#   0 — delivered (or nothing to deliver); a final close marks the tick closed. Also
#       when another run holds the base: nothing is touched, and the last line is
#       `final status: skipped (…)`
#   2 — delivery failed; when gh cannot reach the repository the output carries
#       "gh CLI not found in PATH" and Step 5b of the prompt takes over
#   3 — a conflict needs resolving (Step 5c), then this runs again

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [ $# -lt 1 ]; then
  echo "usage: $0 <tag> [--checkpoint] [--resolve-by-main]" >&2
  exit 2
fi

TAG="$1"
shift
CHECKPOINT=0
FINALIZE_OPTS=""
for arg in "$@"; do
  case "$arg" in
    --checkpoint) CHECKPOINT=1; FINALIZE_OPTS="$FINALIZE_OPTS --checkpoint" ;;
    --resolve-by-main) FINALIZE_OPTS="$FINALIZE_OPTS --resolve-by-main" ;;
  esac
done

PIPELINE="${TAG#scheduler/}"

# A tick that takes this one's place while it closes opens a record of its own, which is
# not this run's to touch. What tells them apart is when the record was opened.
MINDER_TICK_OPENED="$(python3 "$SCRIPT_DIR/tick_state.py" opened)" || true
export MINDER_TICK_OPENED

# Another run holds the base: every dirty file here is its own, and this run has
# nothing to end. Any other answer, "could not look" included, goes on: a delivery is
# never lost to a lock.
RC=0
python3 "$SCRIPT_DIR/../lib/locks.py" closing "$TAG" || RC=$?
[ "$RC" -ne 4 ] || exit 0

# A conflict that stopped a checkpoint is still a checkpoint when it is
# resolved, whichever command the model re-runs: closing the tick there would
# skip maintain and the tick's one telemetry line.
CHECKPOINT_CONFLICT=".scheduler-state/conflict-checkpoint"
if [ -f "$CHECKPOINT_CONFLICT" ] && [ -f .scheduler-state/conflict ] && [ "$CHECKPOINT" -eq 0 ]; then
  echo "close-tick: the open conflict came from the checkpoint; this call completes the checkpoint"
  CHECKPOINT=1
  FINALIZE_OPTS="$FINALIZE_OPTS --checkpoint"
fi

# The odometer, which also seals the run's verdict, runs before the commit that
# carries its line, and only on the final close: a checkpoint is half a tick, and
# one tick is one line. It never fails the tick (`record_tick_telemetry.py` always
# exits 0).
if [ "$CHECKPOINT" -eq 0 ] && [ ! -f .scheduler-state/conflict ]; then
  python3 "$SCRIPT_DIR/record_tick_telemetry.py" "$PIPELINE" || true
fi

OUT_FILE=".scheduler-state/close-output"
mkdir -p .scheduler-state
# shellcheck disable=SC2086
bash "$SCRIPT_DIR/finalize-tick.sh" $FINALIZE_OPTS "$TAG" > "$OUT_FILE" 2>&1
RC=$?
cat "$OUT_FILE"
# The base was taken in between: the delivery stepped back and said so.
if [ "$RC" -eq 0 ] && grep -q '^final status: skipped' "$OUT_FILE"; then
  exit 0
fi

case "$RC" in
  0)
    rm -f "$CHECKPOINT_CONFLICT"
    if [ "$CHECKPOINT" -eq 1 ]; then
      python3 "$SCRIPT_DIR/tick_state.py" checkpoint --for "$TAG"
      echo "close-tick: checkpoint delivered; the tick stays open"
    else
      # The work has left, so a lock a skill of this session forgot has nothing to guard.
      python3 "$SCRIPT_DIR/../lib/locks.py" release-run "$TAG" || true
      python3 "$SCRIPT_DIR/tick_state.py" set --for "$TAG" closed delivered
      echo "close-tick: tick closed"
    fi
    ;;
  3)
    # finalize-tick.sh already recorded the conflict; remember where it came from
    if [ "$CHECKPOINT" -eq 1 ]; then
      : > "$CHECKPOINT_CONFLICT"
    fi
    ;;
  *)
    if [ "$CHECKPOINT" -eq 1 ]; then
      # The prompt carries on to maintain and the final close delivers all of
      # it, so the tick is still simply open — not failed.
      python3 "$SCRIPT_DIR/tick_state.py" set --for "$TAG" open "checkpoint not delivered (exit $RC)"
    elif grep -q "gh CLI not found in PATH" "$OUT_FILE"; then
      python3 "$SCRIPT_DIR/tick_state.py" set --for "$TAG" needs-mcp
    else
      python3 "$SCRIPT_DIR/tick_state.py" set --for "$TAG" failed "finalize-tick exited $RC"
    fi
    ;;
esac
exit "$RC"

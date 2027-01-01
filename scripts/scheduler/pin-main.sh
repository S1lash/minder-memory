#!/usr/bin/env bash
# Pin the working tree to a fresh `origin/main` before a scheduler tick.
#
# Captures the starting branch (the sandbox branch a Routine clones onto,
# e.g. `claude/admiring-shannon-ETCE3`) into `.scheduler-state/start-branch`
# so finalize-tick.sh can target it for the PR-merge delivery path.
#
# Before anything else it asks whether another run holds the base
# (`scripts/lib/locks.py`). Then nothing here may move: the half-written files, the
# open merge and the record in this clone are that run's.
#
# Steps:
#   1. Persist current HEAD branch name (or "DETACHED" if HEAD is detached).
#   2. `git fetch origin main` to refresh remote-tracking ref.
#   3. Branch-specific reconciliation:
#      - Already on main → fast-forward. With local-only commits, origin/main is
#        merged into them, so each keeps its SHA; a merge that conflicts is left to
#        finalize-tick.sh.
#      - On a sandbox / other branch → `git checkout -B main origin/main`.
#
# Sandbox-branch cleanup is delegated to GitHub's "Automatically delete
# head branches" repo setting, which removes each branch immediately
# after its PR is squash-merged. No in-script sweep is needed.
#
# Usage:
#   bash scripts/scheduler/pin-main.sh [<tag>]
#
# With a tag (`scheduler/process`, `scheduler/lint`, …) it also opens this
# tick's record (`tick_state.py`), which the closing guard reads: from here on
# the session that ran this cannot end its turn until the tick is closed.
#
# Exit codes:
#   0 — on main, HEAD = origin/main (or local commits, joined with it)
#   1 — fetch / checkout failed, or what a dead run left cannot be removed
#       (cause printed to stderr)
#   4 — another run holds the base: nothing was changed, and the line
#       `final status: skipped (…)` says who. The run ends here; it is no failure

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
. "$SCRIPT_DIR/../lib/git.sh"

RC=0
if [ -n "${1:-}" ]; then
  python3 "$SCRIPT_DIR/../lib/locks.py" start-tick "$1" || RC=$?
else
  python3 "$SCRIPT_DIR/../lib/locks.py" sweep || RC=$?
fi
case "$RC" in
  0) ;;
  1) exit 4 ;;
  *) echo "pin-main: this tick cannot start; the line above says why" >&2; exit 1 ;;
esac

STATE_DIR=".scheduler-state"
mkdir -p "$STATE_DIR"
# A conflict left by a previous run is that run's business, never this one's.
rm -f "$STATE_DIR/conflict" "$STATE_DIR/conflict-snapshot.json" "$STATE_DIR/conflict-checkpoint"

# `git_current_branch_or` — never `rev-parse --abbrev-ref`, which exits 0 and
# prints the literal string `HEAD` on a detached checkout, so an `|| echo
# DETACHED` fallback never fires. That literal then reaches finalize-tick.sh,
# which reads it as a sandbox branch name and tries to deliver via
# `git push origin HEAD:HEAD` and a PR against a branch called `HEAD`.
START_BRANCH="$(git_current_branch_or DETACHED)"
printf '%s\n' "$START_BRANCH" > "$STATE_DIR/start-branch"
echo "pin-main: start branch = $START_BRANCH"

git fetch origin main || { echo "pin-main: fetch failed" >&2; exit 1; }

# A rebase left behind by a crashed run wedges every git operation after it, and
# the only thing that could have started one in this clone is the scheduler
# itself — no human works here. Clearing it is recovery, not a guess.
if [ -d .git/rebase-merge ] || [ -d .git/rebase-apply ]; then
  echo "pin-main: an interrupted rebase is in progress; aborting it (scheduler-owned clone)" >&2
  git rebase --abort >/dev/null 2>&1 || git rebase --quit >/dev/null 2>&1 || true
fi
# The same for a merge: finalize-tick.sh integrates by merging, and a run that
# died mid-resolution leaves one open.
if git rev-parse -q --verify MERGE_HEAD >/dev/null 2>&1; then
  echo "pin-main: an interrupted merge is in progress; aborting it (scheduler-owned clone)" >&2
  git merge --abort >/dev/null 2>&1 || true
fi

# What is unmerged now is no run's: a sync by hand stopped in the middle, and only the
# person who holds both versions can say which lines stay.
UNMERGED="$(git -c core.quotepath=false diff --name-only --diff-filter=U)"
if [ -n "$UNMERGED" ]; then
  echo "pin-main: a sync by hand left a conflict in: ${UNMERGED//$'\n'/, }" >&2
  echo "pin-main: settle it as /minder:mem:sync-data Step 5 says; until then no tick can work here" >&2
  exit 1
fi

if [ "$START_BRANCH" = "main" ]; then
  # Deliberately NOT `git pull --rebase`. Replaying the tick's own unpushed commits
  # rewrites their SHAs, and finalize-tick.sh authorises commits by exact SHA from
  # `.scheduler-state/authored-shas` — so a rebase here turned a tick's own commit
  # into one "this tick did not author", which it then refused to fold, every
  # night, forever. A merge leaves them as they are. Collapsing those commits belongs
  # to finalize-tick.sh, the only step that knows which SHAs the tick wrote.
  #
  # But the ordinary case still has to move: with no local commits, a tree left at
  # yesterday's tip makes the whole pipeline read stale inbox, state, registries
  # and role memory — and no amount of careful delivery afterwards can undo
  # decisions taken against stale input, or the duplicate processing it causes. So
  # fast-forward when there is nothing of our own to preserve, and merge when there is.
  LOCAL_AHEAD="$(git rev-list --count origin/main..HEAD 2>/dev/null || echo 0)"
  if [ "$LOCAL_AHEAD" -eq 0 ]; then
    if git merge --ff-only origin/main >/dev/null 2>&1; then
      echo "pin-main: fast-forwarded main to origin/main"
    else
      echo "pin-main: could not fast-forward to origin/main; the tree may be dirty or diverged" >&2
      exit 1
    fi
  else
    # Commits an earlier tick could not deliver. Where no list says who made them, the
    # subject does, as it does for finalize-tick.sh; listed, they stay deliverable
    # beside what a roles tick lists of its own.
    AUTHORED="$STATE_DIR/authored-shas"
    if [ ! -s "$AUTHORED" ]; then
      git log --format='%H %s' origin/main..HEAD | while IFS= read -r line; do
        case "$line" in *"[scheduled]"*) printf '%s\n' "${line%% *}" >> "$AUTHORED" ;; esac
      done
    fi
    echo "pin-main: $LOCAL_AHEAD local commit(s) present — left intact for finalize-tick to fold"
    if ! git merge-base --is-ancestor origin/main HEAD; then
      OPEN=""
      git -c merge.conflictStyle=diff3 merge --no-ff --no-commit origin/main >/dev/null 2>&1 \
        || OPEN="$(python3 "$SCRIPT_DIR/_resolve_conflicts.py" auto)" || OPEN="unread"
      if [ -z "$OPEN" ] && git rev-parse -q --verify MERGE_HEAD >/dev/null 2>&1 \
          && git commit -q -m "scheduler/pin: join origin/main [scheduled]"; then
        git rev-parse HEAD >> "$AUTHORED"
        echo "pin-main: joined them with origin/main"
      else
        git merge --abort >/dev/null 2>&1 || true
        echo "pin-main: they do not join with origin/main by themselves — finalize-tick settles it at delivery" >&2
      fi
    fi
  fi
else
  git checkout -B main origin/main || { echo "pin-main: checkout failed" >&2; exit 1; }
fi

echo "pin-main: HEAD now $(git rev-parse --short HEAD) on main (origin/main)"

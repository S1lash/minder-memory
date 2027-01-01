#!/usr/bin/env bash
# Stage owner-data changes for the current scheduler tick — DOES NOT commit
# or push. The single point that produces a commit is finalize-tick.sh, run
# once at the tail of the scheduler prompt.
#
# Engine paths are NEVER staged. The engine boundary is derived from
# `.engine-manifest.yml` (single source of truth) via the companion helper
# `_classify_paths.py`. Owner space outside the base (a user's contribution
# notes) is left alone: neither staged nor noted. If dirty engine paths are
# detected, an explanatory note is appended to CLARIFICATIONS.md (which is
# itself owner data and gets staged) — once while it stays unresolved there —
# and engine paths are left dirty in the working tree.
#
# A tick may additionally HOLD BACK owner-data paths it has deliberately
# left dirty, by writing them one per line (UTF-8, LF, repo-relative) to
# `.scheduler-state/hold-back` before calling this script. A held-back path
# is skipped and noted the same way engine drift is. Two cases it exists for,
# both from `/minder:mem:roles`, both the same shape — a path the guard deliberately
# left dirty, against a script whose default is to stage every dirty owner
# path:
#   1. a file a role wrote a credential into that the guard could not restore
#      — committing it would put a live secret in history;
#   2. anything a role wrote outside its zone when the check ABORTED
#      (`git_surface` / `unsettled` / `head_moved`), because an abort mutates
#      nothing by design — so without the list, the tick's refusal to touch
#      those paths would end with this script committing and pushing them.
# A file with an unsettled conflict in it (`_resolve_conflicts.py unsettled`: what a sync
# by hand can leave) is held back the same way, and noted once while it stays so.
#
# A hold-back list is consumed once, then removed, so it can never silently
# suppress a later tick's staging.
#
# A file that carries a credential is staged like any other, and the owner is told
# of it (`scripts/lib/secret_rules.py`, `report_credentials.py`): the question is
# written before the staging, so it travels in the same commit. A scan that did not
# run is said on stdout and left in `.scheduler-state/credential-scan` for the
# commit message; it never costs the delivery.
#
# Idempotent: re-running with no new changes is a no-op. Safe to call
# multiple times within a tick — finalize-tick.sh collapses everything
# into one commit regardless.
#
# Usage:
#   bash scripts/scheduler/stage.sh
#
# Exit codes:
#   0 — staged (or nothing to stage)
#   2 — git operation failed (see stderr)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
. "$SCRIPT_DIR/../lib/git.sh"
# The base name is the owner's choice, not a constant — `roles_config`
# discovers it precisely because of that. Deriving it here too is what keeps
# this script from reporting "clear" while a lock sits in a renamed base.
BASE_NAME=""
for d in */; do
    [ -f "$d/_system/scripts/roles_run.py" ] || continue
    [ -n "$BASE_NAME" ] && BASE_NAME="" && break
    BASE_NAME="${d%/}"
done
[ -z "$BASE_NAME" ] && BASE_NAME="zettelkasten"
CLAR="$BASE_NAME/_system/state/CLARIFICATIONS.md"
HOLD_BACK_FILE=".scheduler-state/hold-back"
UNSCANNED_FILE=".scheduler-state/credential-scan"
rm -f "$UNSCANNED_FILE"
TS="$(date -u +%Y-%m-%dT%H:%MZ)"

# `git_status_paths` (scripts/lib/git.sh) owns the two settings this script
# cannot work without — `core.quotepath=false` so a Cyrillic filename is not
# octal-escaped into a string `git add` rejects, and `-uall` so a wholly-new
# directory is listed as its files rather than collapsed into one entry ending
# in `/`. Under the collapsed form both filters below break silently: an engine
# path inside a new directory would be classified by the directory's label, and
# a held-back path inside one could not be excluded at all.
#
# `set -e` aborts on a failing pipeline before a following `$?` test can run, so
# the check has to be part of the assignment itself or the diagnostic is lost and
# the caller sees a bare non-zero exit the header does not document.
if ! CLASSIFIED="$(git_status_paths | python3 "$SCRIPT_DIR/_classify_paths.py")"; then
  echo "stage: path classifier failed" >&2
  exit 2
fi

# Hold-back list: paths a tick deliberately left dirty. Read before
# classification so a held-back path never reaches the index, and consumed
# (removed) here so it cannot suppress a later tick's staging.
HOLD_BACK=""
if [ -f "$HOLD_BACK_FILE" ]; then
  HOLD_BACK="$(cat "$HOLD_BACK_FILE")"
  rm -f "$HOLD_BACK_FILE"
fi

if ! UNSETTLED="$(git_status_paths | python3 "$SCRIPT_DIR/_resolve_conflicts.py" unsettled)"; then
  echo "stage: could not look for unsettled conflicts" >&2
  exit 2
fi

is_unsettled() {
  [ -n "$UNSETTLED" ] && printf '%s\n' "$UNSETTLED" | grep -qxF -- "$1"
}

is_held_back() {
  [ -n "$HOLD_BACK" ] || return 1
  while IFS= read -r held; do
    [ -z "$held" ] && continue
    [ "$held" = "$1" ] && return 0
  done <<< "$HOLD_BACK"
  return 1
}

declare -a ENGINE_DIRTY=()
declare -a OWNER_DIRTY=()
declare -a HELD_BACK_SEEN=()
declare -a UNSETTLED_SEEN=()
while IFS=$'\t' read -r label path; do
  [ -z "${path:-}" ] && continue
  if is_held_back "$path"; then
    HELD_BACK_SEEN+=("$path")
  elif [ "$label" = "OWNER" ] && is_unsettled "$path"; then
    UNSETTLED_SEEN+=("$path")
  elif [ "$label" = "ENGINE" ]; then
    ENGINE_DIRTY+=("$path")
  elif [ "$label" = "OUTSIDE_OWNER" ]; then
    # The owner's, outside the base (a contribution note): never staged by a
    # tick and never engine drift — left exactly as it is.
    continue
  else
    OWNER_DIRTY+=("$path")
  fi
done <<< "$CLASSIFIED"

if [ ${#HELD_BACK_SEEN[@]} -gt 0 ]; then
  mkdir -p "$(dirname "$CLAR")"
  touch "$CLAR"
  grep -q '^### Scheduler failures$' "$CLAR" || printf '\n### Scheduler failures\n' >> "$CLAR"
  printf -- '- %s scheduler-stage: held back from auto-commit at the tick'"'"'s request: %s\n' \
    "$TS" "${HELD_BACK_SEEN[*]}" >> "$CLAR"
  case " ${OWNER_DIRTY[*]:-} " in
    *" $CLAR "*) ;;
    *) is_unsettled "$CLAR" || OWNER_DIRTY+=("$CLAR") ;;
  esac
fi

# Engine drift is noted once. Every path outside the base, except declared owner
# space, is engine to a tick, so the same leftover (an interrupted update's file
# at the repository root) is skipped by every tick until someone deals with it; a line identical to one
# still in CLARIFICATIONS.md — compared after its `- <timestamp> ` — says
# nothing new. A line the owner resolved has left the file, so drift that
# persists is noted again; another set of paths is a new line.
noted_already() {
  [ -f "$CLAR" ] || return 1
  NOTE="$1" awk '
    BEGIN { note = ENVIRON["NOTE"]; found = 0 }
    substr($0, 1, 2) == "- " {
      rest = substr($0, 3); cut = index(rest, " ")
      if (cut > 0 && substr(rest, cut + 1) == note) { found = 1; exit }
    }
    END { exit found ? 0 : 1 }
  ' "$CLAR"
}

if [ ${#ENGINE_DIRTY[@]} -gt 0 ]; then
  DRIFT_NOTE="scheduler-stage: engine drift skipped from auto-commit: ${ENGINE_DIRTY[*]}"
  if ! noted_already "$DRIFT_NOTE"; then
    mkdir -p "$(dirname "$CLAR")"
    touch "$CLAR"
    grep -q '^### Scheduler failures$' "$CLAR" || printf '\n### Scheduler failures\n' >> "$CLAR"
    printf -- '- %s %s\n' "$TS" "$DRIFT_NOTE" >> "$CLAR"
    case " ${OWNER_DIRTY[*]:-} " in
      *" $CLAR "*) ;;
      *) is_unsettled "$CLAR" || OWNER_DIRTY+=("$CLAR") ;;
    esac
  fi
fi

if [ ${#UNSETTLED_SEEN[@]} -gt 0 ]; then
  # Somebody may have staged it, and the commit takes the whole index.
  git reset -q HEAD -- "${UNSETTLED_SEEN[@]}" >/dev/null 2>&1 || true
  echo "stage: left out, a conflict in them is not settled: ${UNSETTLED_SEEN[*]}" >&2
  UNSETTLED_NOTE="scheduler-stage: not committed, the file holds conflict markers; keep the right lines, delete the markers: ${UNSETTLED_SEEN[*]}"
  # A note into a queue that is itself unsettled would travel nowhere.
  if ! is_unsettled "$CLAR" && ! noted_already "$UNSETTLED_NOTE"; then
    mkdir -p "$(dirname "$CLAR")"
    touch "$CLAR"
    grep -q '^### Scheduler failures$' "$CLAR" || printf '\n### Scheduler failures\n' >> "$CLAR"
    printf -- '- %s %s\n' "$TS" "$UNSETTLED_NOTE" >> "$CLAR"
    case " ${OWNER_DIRTY[*]:-} " in
      *" $CLAR "*) ;;
      *) OWNER_DIRTY+=("$CLAR") ;;
    esac
  fi
fi

if [ ${#OWNER_DIRTY[@]} -eq 0 ]; then
  echo "stage: nothing to stage"
  exit 0
fi

# A path listed by `git status` can be gone by the time `git add` runs — a
# concurrent skill removing a temp file, a guard reverting an untracked write.
# `git add` then fails on that pathspec and takes the WHOLE staging with it,
# so the tick loses its commit over one vanished file. Drop an untracked path
# that no longer exists; keep a tracked one, because there `git add` is how a
# deletion gets staged.
declare -a STAGEABLE=()
for path in "${OWNER_DIRTY[@]}"; do
  if [ -e "$path" ] || git ls-files --error-unmatch -- "$path" >/dev/null 2>&1; then
    STAGEABLE+=("$path")
  else
    echo "stage: skipping vanished untracked path: $path" >&2
  fi
done

if [ ${#STAGEABLE[@]} -eq 0 ]; then
  echo "stage: nothing to stage"
  exit 0
fi

not_scanned() {
  mkdir -p .scheduler-state
  echo "credential scan did not run ($1)" | tee "$UNSCANNED_FILE"
}

RC=0
HITS="$(printf '%s\n' "${STAGEABLE[@]}" | python3 "$SCRIPT_DIR/../lib/secret_rules.py" scan --paths-from -)" || RC=$?
[ "$RC" -eq 0 ] || not_scanned "scripts/lib/secret_rules.py ended with $RC"
if [ -n "$HITS" ]; then
  if ! printf '%s\n' "$HITS" | python3 "$SCRIPT_DIR/report_credentials.py"; then
    not_scanned "what it found could not be written down"
  elif [ -e "$CLAR" ]; then
    case " ${STAGEABLE[*]} " in
      *" $CLAR "*) ;;
      *) is_unsettled "$CLAR" || STAGEABLE+=("$CLAR") ;;
    esac
  fi
fi

git add -- "${STAGEABLE[@]}" || exit 2

# Record what this tick staged. finalize-tick.sh compares the delivered commit
# against `origin/main` and refuses any path outside this surface — the rail that
# notices a delivery touching content no step of the tick ever handled. Appended,
# never truncated: a tick stages more than once, and the union across its own steps
# is the whole surface, which is also what lets a retried tick prove its work after
# the fold has collapsed it.
#
# Deliberately NOT filtered by "was it already in the index": after the fold a
# tick's own committed work sits in the index exactly as a folded change does, so
# excluding pre-staged paths refuses the tick its own delivery. Content is what
# separates a stale tree from honest work, and the rebase in finalize-tick.sh is
# what enforces that — this record answers the narrower question of which paths
# the tick handled at all.
mkdir -p .scheduler-state
for path in "${STAGEABLE[@]}"; do
  printf '%s\n' "$path" >> .scheduler-state/staged-paths
done

# Defence-in-depth: re-classify what actually landed in the index. The
# manifest is authoritative; this catches index races where a stat-only
# refresh might let an engine path slip through.
INDEX_CLASSIFIED="$(git_staged_paths | python3 "$SCRIPT_DIR/_classify_paths.py")"
STAGED_ENGINE=()
while IFS=$'\t' read -r label path; do
  [ -z "${path:-}" ] && continue
  [ "$label" = "ENGINE" ] && STAGED_ENGINE+=("$path")
done <<< "$INDEX_CLASSIFIED"
if [ ${#STAGED_ENGINE[@]} -gt 0 ]; then
  echo "stage: aborting — engine path landed in stage despite filter:" >&2
  printf '  %s\n' "${STAGED_ENGINE[@]}" >&2
  git reset HEAD -- "${STAGED_ENGINE[@]}" >/dev/null 2>&1 || true
  exit 2
fi

echo "stage: staged ${#STAGEABLE[@]} owner-data path(s)"

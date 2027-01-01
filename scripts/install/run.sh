#!/usr/bin/env bash
# The way into the installer: finds a Python, takes the lock of each home, becomes the installer.
#
# `exec` makes the process that holds the locks the one that writes, so a lock whose owner is
# dead never hides a living writer. Everything that ends without a write — a refusal, a skip,
# wrong usage — is asked first (`--prepare`), before a home or a lock is created for it.
# Verbs, flags and exit codes: cli.py --help.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CLI="$ROOT/scripts/install/cli.py"
# shellcheck source=../lib/interpreter.sh
. "$ROOT/scripts/lib/interpreter.sh"

for word in "$@"; do
  case "$word" in
    # shellcheck disable=SC2086
    check | print | -h | --help) exec $MINDER_PY "$CLI" "$@" ;;
  esac
done

# shellcheck disable=SC2086
HOMES="$($MINDER_PY "$CLI" --prepare "$@")" || exit $?
[ -n "$HOMES" ] || exit 0

# shellcheck source=../lib/install_lock.sh
. "$ROOT/scripts/lib/install_lock.sh"
TOKENS=""
TAKEN=()
while IFS= read -r home_dir; do
  lock="$home_dir/.minder-memory-install.lock"
  mkdir -p "$home_dir"
  if ! minder_lock_acquire "$lock"; then
    for taken in ${TAKEN[@]+"${TAKEN[@]}"}; do minder_lock_drop "$taken"; done
    echo "[install] error: another install or uninstall is running (lock $lock) — try again when it finishes" >&2
    echo "[install]   If none is running, remove the lock and any .takeover folder beside it, then run this again." >&2
    exit 1
  fi
  TAKEN+=("$lock")
  TOKENS="$TOKENS $MINDER_LOCK_TOKEN"
done <<< "$HOMES"
MINDER_LOCK_TOKEN="${TOKENS# }"

# Staging folders of an older installer that died; one whose process lives is not ours.
for stale in "$ROOT"/integrations/claude-code/built.new.* "$ROOT"/integrations/claude-code/built.old.*; do
  [ -d "$stale" ] || continue
  token="${stale##*/built.???.}"
  minder_lock_alive "${token%%-*}" || rm -rf "$stale"
done

export MINDER_LOCK_TOKEN
# shellcheck disable=SC2086
exec $MINDER_PY "$CLI" "$@"

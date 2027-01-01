# shellcheck shell=bash
# One installer or uninstaller at a time per home, Claude Code's or Codex's.
#
# mkdir reserves a directory; the lock belongs to whoever then creates its owner
# file. mkdir alone does not name one winner: the uutils `mkdir` (Ubuntu 26.04)
# looks first and reports success to several processes racing for one name. The
# owner file is created by bash itself in noclobber mode, which the system grants
# to exactly one process. During dead-owner recovery,
# the takeover directory serializes comparison and removal of the primary
# lock. The reclaimer alone removes its takeover directory.
#
# A dead primary owner is recovered automatically. An unpublished lock,
# abandoned takeover, or reused PID needs manual recovery after confirming
# no installer or uninstaller is running.

minder_lock_owner() {
  # A missing owner file can mean a writer is still publishing it.
  sed -n '1p' "$1/owner" 2>/dev/null || :
}

minder_lock_alive() {
  # minder_lock_alive <pid> — true when that process exists
  [ -n "$1" ] && kill -0 "$1" 2>/dev/null
}

minder_lock_claim() {
  # minder_lock_claim <dir> — true when this process now owns that directory
  mkdir "$1" 2>/dev/null || return 1
  if ! ( set -C; : > "$1/owner" ) 2>/dev/null; then
    # Lost to another process, or nothing can be written here at all.
    [ -e "$1/owner" ] || rmdir "$1" 2>/dev/null || :
    return 1
  fi
  printf '%s %s\n' "$$" "$MINDER_LOCK_TOKEN" > "$1/owner" && return 0
  minder_lock_drop "$1"
  return 1
}

minder_lock_drop() {
  # The directory may already be another process's by the time it is removed:
  # rmdir refuses then, and that is the right outcome.
  rm -f "$1/owner" || return 1
  rmdir "$1" 2>/dev/null || :
}

minder_lock_acquire() {
  MINDER_LOCK_DIR="$1"
  MINDER_LOCK_TOKEN="$$-$(date +%s)-${RANDOM:-0}"
  local attempt holder reclaimer takeover="$1.takeover"
  for attempt in 1 2 3 4 5 6; do
    if minder_lock_claim "$MINDER_LOCK_DIR"; then
      return 0
    fi

    holder="$(minder_lock_owner "$MINDER_LOCK_DIR")"
    if [ -z "$holder" ] || minder_lock_alive "${holder%% *}"; then
      return 1
    fi

    if minder_lock_claim "$takeover"; then
      # Compare the full generation after acquiring the takeover directory.
      # Another reclaimer may have completed while this run was waiting.
      if [ "$(minder_lock_owner "$MINDER_LOCK_DIR")" = "$holder" ]; then
        if ! minder_lock_drop "$MINDER_LOCK_DIR"; then
          minder_lock_drop "$takeover"
          return 1
        fi
      fi
      minder_lock_drop "$takeover" || return 1
    else
      # A missing owner can belong to a live reclaimer. Removing its
      # directory here could let two reclaimers delete the same lock.
      reclaimer="$(minder_lock_owner "$takeover")"
      minder_lock_alive "${reclaimer%% *}" || return 1
      sleep 1
    fi
  done
  return 1
}

minder_lock_release() {
  [ -n "${MINDER_LOCK_DIR:-}" ] || return 0
  if [ "$(minder_lock_owner "$MINDER_LOCK_DIR")" = "$$ ${MINDER_LOCK_TOKEN:-}" ]; then
    minder_lock_drop "$MINDER_LOCK_DIR"
  fi
}

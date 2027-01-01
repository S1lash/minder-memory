#!/usr/bin/env bash
# minder-memory — Obsidian vault seeder. Safe to run again at any time.
#
# Usage: seed.sh [--force] [--reset-graph] [--refresh-help] [--vault PATH]
#
#   --vault PATH    the vault; without it, the one of the clone this script is in
#   --force         wipe and re-seed everything (with a backup)
#   --refresh-help  bring <vault>/5_meta/help/ to the engine docs' text, nothing else
#   --reset-graph   restore graph.json defaults only (color groups, forces, default
#                   filter): useful after Obsidian erased your color groups when you
#                   tweaked filters
#
# What it does:
#   - If <vault>/.obsidian/ does not exist, copies vault-config/ there: whole, or
#     not at all.
#   - If <vault>/minder-memory.md does not exist, copies the dashboard
#     template there. A dashboard under one of its earlier names —
#     <vault>/minder-ztn.md or <vault>/HOME.md — is renamed to  # rebrand:keep
#     minder-memory.md preserving any owner edits, and the vault-config
#     entries that name the dashboard file (bookmarks, ignore filter,
#     workspace) are pointed at the new name.
#     Those two are the owner's once they exist: the seeder leaves them
#     alone, and only --force overwrites them.
#   - The four help pages under <vault>/5_meta/help/ are DERIVED: copies of
#     engine docs, committed with the update that changed them. A run without
#     options creates a missing one and rewrites none; `--refresh-help`, which
#     every engine update runs, brings all four to the current text, a hand
#     edit in them included.
# The installer runs it for the clone it wires. A file whose text is already
# right is not written again, and a copy that fails is an error.
#
# Engine improvements to vault-config reach integrations/obsidian/ with an
# update; the live .obsidian/ in the user's vault stays the user's own.
#
# Exit codes: 0 done · 1 a copy failed · 2 wrong use, or no vault there

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
# Not MINDER_MEMORY_BASE: a session's environment may name another clone's vault.
VAULT="$REPO_ROOT/zettelkasten"

FORCE=0
RESET_GRAPH=0
REFRESH_HELP_ONLY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --force) FORCE=1 ;;
    --reset-graph) RESET_GRAPH=1 ;;
    --refresh-help) REFRESH_HELP_ONLY=1 ;;
    --vault)
      [ $# -ge 2 ] || { echo "error: --vault needs a path" >&2; exit 2; }
      VAULT="$2"; shift ;;
    -h|--help)
      awk 'NR > 1 { if (!/^#/) exit; sub(/^# ?/, ""); print }' "${BASH_SOURCE[0]}"
      exit 0
      ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
  shift
done

# wrote [--from OLD] [--was FILE] PATH — inside an update, name what was written, so that the
# update's commit takes it. The copies of engine pages need no word: their text says whose it is.
wrote() {
  [ -n "${MINDER_UPDATE_STEP:-}" ] || return 0
  (cd "$REPO_ROOT" && bash scripts/lib/interpreter.sh scripts/lib/landing.py wrote "$@") ||
    log "warning: not named to the update; commit it yourself: ${*: -1}"
}

log() { printf '[obsidian] %s\n' "$*"; }

fail() { printf 'error: %s\n' "$*" >&2; exit 1; }

# put <source> <destination> — the destination holds the source's text, or stays as it
# was. Written beside it and renamed, so a crash leaves no half file; the name carries the
# pid because an install, an update and a manual run can overlap.
put() {
  local tmp="$2.tmp.$$"
  if [ -f "$2" ] && cmp -s "$1" "$2"; then return 0; fi
  if cp "$1" "$tmp" && mv -f "$tmp" "$2"; then return 0; fi
  rm -f "$tmp"
  echo "error: could not write $2" >&2
  return 1
}

# --- Help pages into the vault (DERIVED) ---
# Obsidian resolves links relative to the vault root, and engine docs live outside it, so
# the dashboard and the bookmarks link to copies.
#
# help_pages create|refresh — `create` writes only what is missing: the copies are
# committed, and a run that is no update must leave the clone clean.
help_pages() {
  local mode="$1" help_dst="$VAULT/5_meta/help" src dst failed=0
  # Before anything is created: a mistyped --vault must not grow a tree there.
  if [ ! -d "$VAULT/_system" ]; then
    echo "error: $VAULT is not a Minder Memory base (no _system/); no help pages there" >&2
    return 1
  fi
  mkdir -p "$help_dst" || return 1
  for src in "$SCRIPT_DIR/guide.md" "$SCRIPT_DIR/views.md" \
             "$REPO_ROOT/docs/privacy.md" "$REPO_ROOT/docs/CHANGELOG.md"; do
    dst="$help_dst/$(basename "$src")"
    [ -f "$src" ] || continue
    if [ -f "$dst" ] && { [ "$mode" = create ] || cmp -s "$src" "$dst"; }; then continue; fi
    if put "$src" "$dst"; then log "help: wrote $(basename "$dst")"; else failed=1; fi
  done
  return $failed
}

if [ "$REFRESH_HELP_ONLY" -eq 1 ]; then
  help_pages refresh || exit 1
  exit 0
fi


if [ ! -d "$VAULT" ]; then
  echo "error: vault directory not found: $VAULT" >&2
  exit 2
fi

# --- Targeted reset: graph.json only ---
# Useful when Obsidian wiped color groups / forces during filter tweaks.
# Backs up the existing graph.json before overwrite.
if [ "$RESET_GRAPH" -eq 1 ]; then
  GRAPH_DST="$VAULT/.obsidian/graph.json"
  GRAPH_SRC="$SCRIPT_DIR/vault-config/graph.json"
  GRAPH_DEFAULTS="$VAULT/.obsidian/graph-defaults.json"
  if [ ! -f "$GRAPH_SRC" ]; then
    echo "error: source graph.json missing at $GRAPH_SRC" >&2
    exit 2
  fi
  if [ -f "$GRAPH_DST" ]; then
    cp "$GRAPH_DST" "$GRAPH_DST.bak-$(date +%Y%m%d-%H%M%S)"
    log "backed up current graph.json"
  fi
  put "$GRAPH_SRC" "$GRAPH_DST" || exit 1
  put "$GRAPH_SRC" "$GRAPH_DEFAULTS" || exit 1
  log "reset graph.json — color groups, forces, default filter restored"
  log "  reload Obsidian (Cmd+P → Reload app without saving) to pick up"
  log "  (in-vault Reset Graph button reads from .obsidian/graph-defaults.json)"
  exit 0
fi

OBS_DST="$VAULT/.obsidian"
OBS_SRC="$SCRIPT_DIR/vault-config"
DASHBOARD_DST="$VAULT/minder-memory.md"
DASHBOARD_SRC="$SCRIPT_DIR/minder-memory.template.md"

# The dashboard's earlier names, newest first. A vault that still carries one
# of them and not the current name gets the file renamed — the owner's edits
# travel with it — and the vault-config entries that name the dashboard by
# file name are pointed at the new one. Idempotent: once the current name
# exists nothing here runs again.
LEGACY_DASHBOARDS="minder-ztn.md HOME.md"  # rebrand:keep — former names, on purpose
if [ ! -f "$DASHBOARD_DST" ]; then
  for legacy_file in $LEGACY_DASHBOARDS; do
    legacy="$VAULT/$legacy_file"
    [ -f "$legacy" ] || continue
    mv "$legacy" "$DASHBOARD_DST"
    wrote --from "$legacy" "$DASHBOARD_DST"
    log "renamed $legacy_file -> minder-memory.md (preserved your edits)"
    # What to rewrite in the vault config depends on the former name: the
    # product slug is unambiguous anywhere it appears; `HOME` is not, so only
    # the file reference moves.
    case "$legacy_file" in
      # A blind product-slug substitution over the vault config rewrote
      # `"vaultName": "minder-ztn-иванов"` — the owner's own vault, renamed to
      # something that does not exist, in the file Obsidian reads at startup.
      # The rename map knows which names are the engine's; the sed does not, so
      # the map does this edit when it is present. The fallback is deliberately
      # narrower than the old sed rather than equal to it: the exact dashboard
      # file name, with a boundary after, and nothing else.
      minder-ztn.md) sed_expr='s/minder-ztn\.md/minder-memory.md/g'; use_map=1 ;;  # rebrand:keep
      HOME.md) sed_expr='s/HOME\.md/minder-memory.md/g'; use_map=0 ;;
      *) sed_expr=''; use_map=0 ;;
    esac
    [ -n "$sed_expr" ] || break
    for cfg in bookmarks.json app.json workspace.json; do
      cfg_path="$VAULT/.obsidian/$cfg"
      [ -f "$cfg_path" ] || continue
      if grep -q "${legacy_file%.md}" "$cfg_path"; then
        if [ "$use_map" = 1 ] && \
           [ -f "$REPO_ROOT/scripts/migrations/_032_minder_memory_rebrand.py" ]; then
          bash "$REPO_ROOT/scripts/lib/interpreter.sh" "$REPO_ROOT/scripts/lib/rebrand_file.py" \
            --base "$VAULT" "$cfg_path" \
            || log "warning: could not rewrite .obsidian/$cfg — left as it was"
        else
          # `sed -i.bak` is the one form that works on both GNU and BSD sed.
          sed -i.bak "$sed_expr" "$cfg_path" && wrote --was "$cfg_path.bak" "$cfg_path" &&
            rm -f "$cfg_path.bak"
        fi
        log "pointed .obsidian/$cfg at minder-memory.md"
      fi
    done
    break
  done
fi

# --- .obsidian/ seed ---
SEEDED=0
if [ ! -d "$OBS_DST" ] || [ "$FORCE" -eq 1 ]; then
  # Built beside its place and renamed into it: half a config looks like a whole one,
  # and the next run would leave it alone as the owner's.
  for stale in "$OBS_DST".seeding.*; do      # of a run that was killed
    [ -d "$stale" ] || continue
    kill -0 "${stale##*.}" 2>/dev/null || rm -rf "$stale"
  done
  STAGED="$OBS_DST.seeding.$$"
  trap 'rm -rf "$STAGED"' EXIT
  mkdir -p "$STAGED" || fail "could not create $STAGED"
  for entry in "$OBS_SRC"/*; do
    [ -e "$entry" ] || continue
    cp -R "$entry" "$STAGED/" || fail "could not copy $entry; .obsidian/ was not seeded"
  done
  if [ -f "$OBS_SRC/graph.json" ]; then
    cp "$OBS_SRC/graph.json" "$STAGED/graph-defaults.json" || fail "could not copy graph.json; .obsidian/ was not seeded"
  fi
  if [ -d "$OBS_DST" ]; then
    BACKUP="$VAULT/.obsidian.backup-$(date +%Y%m%d-%H%M%S)"
    mv "$OBS_DST" "$BACKUP" || fail "could not back up $OBS_DST"
    log "force: backed up existing .obsidian/ to $BACKUP"
  fi
  mv "$STAGED" "$OBS_DST" || fail "could not move the new config to $OBS_DST"
  trap - EXIT
  log "seeded .obsidian/ at $OBS_DST"
  SEEDED=1
fi

# --- Always-refresh: graph defaults snapshot ---
# minder-memory.md ships a "Reset graph" button that reads this file and
# copies it to .obsidian/graph.json. Refresh on every seed run (not
# only on full reseed) so engine improvements to graph defaults reach
# the in-vault button without requiring --force.
if [ -f "$OBS_SRC/graph.json" ]; then
  put "$OBS_SRC/graph.json" "$OBS_DST/graph-defaults.json" || exit 1
fi

# --- minder-memory.md seed ---
if [ ! -f "$DASHBOARD_DST" ] || [ "$FORCE" -eq 1 ]; then
  put "$DASHBOARD_SRC" "$DASHBOARD_DST" || exit 1
  log "seeded minder-memory.md at $DASHBOARD_DST"
  SEEDED=1
fi

help_pages create || exit 1

# The advice below is for a vault that has just been made; the installer and the update
# come here on every run.
if [ "$SEEDED" -eq 0 ]; then
  log "the vault is in place at $VAULT; nothing to seed (--force resets it to the defaults)"
  exit 0
fi

# --- Community plugins — detect missing and warn ---
# Plugin IDs in community-plugins.json auto-enable when their main.js lands
# under .obsidian/plugins/<id>/. Until then, the dashboard's [live] blocks
# in minder-memory.md render as code.
RECOMMENDED_PLUGINS=("dataview" "obsidian-tasks-plugin" "obsidian-front-matter-title-plugin")
MISSING_PLUGINS=()
for pid in "${RECOMMENDED_PLUGINS[@]}"; do
  if [ ! -f "$OBS_DST/plugins/$pid/main.js" ]; then
    MISSING_PLUGINS+=("$pid")
  fi
done

cat <<EOF

[obsidian] done.

Open the vault in Obsidian:
  Obsidian → Open folder as vault → $VAULT

Start at minder-memory.md (Cmd+O → "minder-memory").
EOF

if [ ${#MISSING_PLUGINS[@]} -gt 0 ]; then
  cat <<EOF

[obsidian] Recommended community plugins not yet installed:
EOF
  for pid in "${MISSING_PLUGINS[@]}"; do
    case "$pid" in
      dataview) desc='Browse → search "Dataview" by Michael Brenan (NB: Settings → Dataview → enable JavaScript Queries)' ;;
      obsidian-tasks-plugin) desc='Browse → search "Tasks" by Clare Macrae' ;;
      obsidian-front-matter-title-plugin) desc='Browse → search "Front Matter Title" by snezhig (NB: enable Features after install)' ;;
      *) desc="" ;;
    esac
    printf '  - %-25s %s\n' "$pid" "$desc"
  done
  cat <<EOF

Install them in one pass:
  Obsidian → Settings → Community plugins → Turn on community plugins
  → Browse → search by author/name above → Install + Enable

(Once installed, they auto-enable on next launch — your
community-plugins.json already lists their IDs.)

File explorer cleanup is handled by the shipped CSS snippet
"minder-memory-hide-engine-paths" — already enabled by the seeder via
appearance.json. No plugin needed.

Full guide: docs/obsidian.md
EOF
fi

cat <<EOF

Settings preserved on next sync; re-run with --force only if you want
to reset .obsidian/ and minder-memory.md to engine defaults.
EOF

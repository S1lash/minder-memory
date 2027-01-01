#!/usr/bin/env bash
# Ensure project-level Minder Memory skills resolve at `.claude/skills/<name>/SKILL.md`.
#
# Skill discovery for Cloud Routines and project-CWD sessions depends on
# `.claude/skills/<name>/SKILL.md` being a READABLE file in the clone. The
# owner's repo keeps these as symlinks into `integrations/skills/`
# (native on macOS / Linux, convenient for the dev loop); the public skeleton
# ships them as real files, because git symlinks do NOT survive a Windows
# clone — with `core.symlinks=false` git materialises the symlink blob as a
# text file containing the target path, so `.claude/skills/minder-mem-process` becomes
# a FILE (not a directory) and `.claude/skills/minder-mem-process/SKILL.md` no longer
# exists. The runtime then cannot load the skill and every `/minder:mem:*` slash
# invocation in a scheduler tick fails at the first step.
#
# The canonical set of skills is the directory listing under `integrations/skills/`.
# A clone whose update has not finished may hold some or all of them under the
# published older name of that folder, so a skill's source is the new place where it
# stands and the old one otherwise. This helper reconciles `.claude/skills/` against
# that set.
#
# Modes:
#   (default) check-only — verify every skill resolves. Exit 0 if all do,
#     3 if any are missing/broken (broken names printed to stderr). Never
#     mutates the working tree.
#   --repair — additionally restore what a broken entry lacks: from the index,
#     else the last commit, else the fetched release — in the shape git records
#     there, so the clone stays clean and a link appears only where git holds
#     one — and, where git has no readable answer, as a copy of the skill's
#     source. A file that is there is never overwritten or removed. A link or a
#     text file at the name of a skill's folder makes way only when it is ours:
#     git holds it at that path, or it names the skill's source folder. Anything
#     else is the owner's: it stays and is named.
#     Nothing is written through a link. Where `.claude` or `.claude/skills` is
#     one, or leads out of the clone, the repair is refused as a whole; a linked
#     folder inside a skill is left without its files.
#
# Usage:
#   bash scripts/scheduler/ensure-skills.sh            # check only
#   bash scripts/scheduler/ensure-skills.sh --repair   # heal broken entries
#
# Exit codes:
#   0 — all skills resolve (after optional repair)
#   2 — --repair could not fix an entry (source missing, write failed, something
#       of the owner's in its place), or refused the folder and wrote nothing
#   3 — check-only found broken skills (no --repair requested)

set -euo pipefail

REPAIR=0
if [ "${1:-}" = "--repair" ]; then
  REPAIR=1
fi

SRC_DIR="integrations/skills"
OLD_SRC_DIR="integrations/claude-code/skills"
DST_DIR=".claude/skills"
RELEASE="refs/remotes/${ENGINE_SYNC_REMOTE:-upstream}/${ENGINE_SYNC_BRANCH:-main}"

if [ ! -d "$SRC_DIR" ] && [ ! -d "$OLD_SRC_DIR" ]; then
  echo "ensure-skills: source skill dir '$SRC_DIR' not found — wrong CWD or broken clone" >&2
  exit 2
fi

# leads_elsewhere — name the folder of the discovery path that is a link or leads out of
# the clone; false when there is none
leads_elsewhere() {
  local root place at
  root="$(pwd -P)"
  for place in "${DST_DIR%/*}" "$DST_DIR"; do
    if [ -L "$place" ]; then printf '%s\n' "$place"; return 0; fi
    [ -d "$place" ] || continue
    at="$(cd "$place" 2>/dev/null && pwd -P)" || at=""
    case "$at/" in
      "${root%/}"/*) ;;
      *) printf '%s\n' "$place"; return 0 ;;
    esac
  done
  return 1
}

# recorded <entry> — the objects git holds at exactly this path: index, last commit, release
recorded() {
  local commit
  {
    git ls-files -s -- "$1" 2>/dev/null || true
    for commit in HEAD "$RELEASE"; do git ls-tree "$commit" -- "$1" 2>/dev/null || true; done
  } | awk -F'\t' -v path="$1" '$2 == path { split($1, f, " "); print (f[2] == "blob" ? f[3] : f[2]) }'
}

# is_ours <entry> — was this link or file put here by a release, a checkout or an installer?
is_ours() {
  local name="${1##*/}" text object
  if [ -L "$1" ]; then
    text="$(readlink "$1")"
    object="$(printf '%s' "$text" | git hash-object --stdin 2>/dev/null)" || object=""
  elif [ -f "$1" ] && [ "$(wc -c < "$1")" -le 4096 ]; then
    text="$(tr -d '\r\0' < "$1")"
    object="$(git hash-object -- "$1" 2>/dev/null)" || object=""
  else
    return 1
  fi
  if [ -n "$object" ] && recorded "$1" | grep -qxF "$object"; then return 0; fi
  case "$text" in
    *"
"*) return 1 ;;
    */"$SRC_DIR/$name" | */"$OLD_SRC_DIR/$name") return 0 ;;
  esac
  return 1
}

# clear_blocker <entry> — a dead link or a text file of ours at a folder's name makes way;
# fails when something of the owner's stands there
clear_blocker() {
  if [ ! -L "$1" ] && { [ ! -e "$1" ] || [ -d "$1" ]; }; then return 0; fi
  is_ours "$1" || return 1
  rm -f -- "$1"
}

# behind_link <entry> <path below it> — is a folder between the two a link?
behind_link() {
  local at="$1" rest="$2"
  while [ "$rest" != "${rest#*/}" ]; do
    at="$at/${rest%%/*}"
    rest="${rest#*/}"
    if [ -L "$at" ]; then return 0; fi
  done
  return 1
}

# from_commit <entry> <commit> — write the files of the entry that are missing on disk;
# the index stays as it is
from_commit() {
  local path
  git rev-parse --verify --quiet "$2^{commit}" >/dev/null 2>&1 || return 0
  while IFS= read -r -d '' path; do
    if [ -e "$path" ] || [ -L "$path" ] || behind_link "$1" "${path#"$1"/}"; then continue; fi
    git restore --source="$2" --worktree -- "$path" 2>/dev/null || true
  done < <(git ls-tree -r -z --name-only "$2" -- "$1" 2>/dev/null)
}

# from_source <entry> <source folder> — copy the files that are missing on disk
from_source() {
  local path rel
  while IFS= read -r -d '' path; do
    rel="${path#"$2"/}"
    if [ -e "$1/$rel" ] || [ -L "$1/$rel" ] || behind_link "$1" "$rel"; then continue; fi
    mkdir -p "$(dirname "$1/$rel")" 2>/dev/null && cp "$path" "$1/$rel" 2>/dev/null || true
  done < <(find "$2" -type f -print0)
}

# repair <skill> <source folder>
repair() {
  local entry="$DST_DIR/$1" step
  for step in index HEAD "$RELEASE" source; do
    if ! clear_blocker "$entry"; then
      echo "ensure-skills: $entry is not the engine's and stays — move it away and run this again" >&2
      return 1
    fi
    case "$step" in
      index)
        # Without `-f` an existing file is left alone.
        git ls-files -z --deleted -- "$entry" 2>/dev/null |
          git checkout-index -z --stdin 2>/dev/null || true ;;
      source) from_source "$entry" "$2" ;;
      *) from_commit "$entry" "$step" ;;
    esac
    if [ -r "$entry/SKILL.md" ]; then return 0; fi
  done
  return 1
}

broken=()
repair_failed=()

for src in "$SRC_DIR"/*/ "$OLD_SRC_DIR"/*/; do
  [ -d "$src" ] || continue
  src="${src%/}"
  name="$(basename "$src")"
  if [ "$src" = "$OLD_SRC_DIR/$name" ] && [ -d "$SRC_DIR/$name" ]; then continue; fi

  # `-r` follows symlinks: a valid symlink to a real file passes; a broken
  # symlink, a missing entry, or a text-file-masquerading-as-symlink (dir
  # path resolves to nothing) all fail.
  if [ -r "$DST_DIR/$name/SKILL.md" ]; then
    continue
  fi

  broken+=("$name")
  if [ "$REPAIR" -eq 1 ]; then
    if [ "${#broken[@]}" -eq 1 ] && elsewhere="$(leads_elsewhere)"; then
      echo "ensure-skills: $elsewhere is a link or leads out of this clone — nothing was repaired; make it a plain folder and run this again" >&2
      exit 2
    fi
    repair "$name" "$src" || repair_failed+=("$name")
  fi
done

if [ "$REPAIR" -eq 1 ]; then
  if [ "${#repair_failed[@]}" -gt 0 ]; then
    echo "ensure-skills: FAILED to repair ${#repair_failed[@]} skill(s): ${repair_failed[*]}" >&2
    exit 2
  fi
  if [ "${#broken[@]}" -gt 0 ]; then
    echo "ensure-skills: repaired ${#broken[@]} skill(s): ${broken[*]}"
  fi
  exit 0
fi

if [ "${#broken[@]}" -gt 0 ]; then
  echo "ensure-skills: ${#broken[@]} skill(s) not resolvable at $DST_DIR/<name>/SKILL.md: ${broken[*]}" >&2
  echo "ensure-skills: run 'bash scripts/scheduler/ensure-skills.sh --repair', or 'bash scripts/sync_engine.sh' to pull the real-file layout from upstream" >&2
  exit 3
fi

exit 0

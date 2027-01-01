#!/usr/bin/env bash
# Bring the engine's files of this clone to the upstream release, without touching the
# owner's data (records, knowledge, registries, constitution principles, SOUL, …).
#
# The entry point for CI and power users. The default way is the `/minder:mem:update` skill:
# the same steps with a preview, the owner's word on the files they changed, and a digest.
#
# What happens to each file is decided by `scripts/lib/landing.py`, for the script and the
# skill alike. In this order:
#   1. fetch, pin the commit, compare every engine file; nothing is written yet
#   2. stop at a file of yours where the release brings one, and at uncommitted
#      changes to engine files
#   3. land `scripts/`, and go on with the release's own copy of this script
#   4. land the rest; a file you changed and committed stays, and is named with the
#      command that takes the release's version
#   5. remove what the manifest lists as `retired:`
#   6. refresh the vault's help pages, run the pending migrations, bring the engine's
#      sections inside your registries up to date
#   7. refresh the wiring in your home, where this clone is the one that is installed
#   8. name the files that changed, the command that commits exactly those and the one to
#      run after it while a link in your home waits; ask about Codex until it is answered
# A run that holds the base (`scripts/lib/locks.py`) stops it: asked before step 3 and
# again before step 4, for one can start while this one compares and lands.
#
# Every step does nothing when there is nothing to do, so a run that was interrupted is
# finished by running it again, and a second run right after the first changes nothing.
#
# Preconditions:
#   - git remote `upstream` configured and reachable
#   - Python 3.9 or newer, as `python3`, `python` or `py -3`
#
# Usage:
#   scripts/sync_engine.sh                # fetch + apply
#   scripts/sync_engine.sh --dry-run      # show what would change; writes nothing,
#                                         # not even a ref
#   scripts/sync_engine.sh --remote name  # use a remote other than upstream
#   scripts/sync_engine.sh --branch name  # use a branch other than main
#   scripts/sync_engine.sh --self-heal    # take the remote's scripts/ first, then
#                                         # run: for a clone whose own copy is too
#                                         # old or too broken to sync itself; it
#                                         # writes, so not with --dry-run
#
# Exit codes: 0 done, or nothing to do · 2 stopped; the message says at what, and
# whether anything was written.

set -euo pipefail

die() {
  printf 'error: %s\n' "$1" >&2
  shift
  if [ $# -gt 0 ]; then printf '  %s\n' "$@" >&2; fi
  exit 2
}

base_is_free() {
  # base_is_free WHAT — stops when a run of a skill holds the base. A clone without the
  # program, or with one that cannot answer, goes on: the update is what mends it.
  local rc=0 said
  [ -f scripts/lib/locks.py ] && [ -f scripts/lib/interpreter.sh ] || return 0
  said="$(bash scripts/lib/interpreter.sh scripts/lib/locks.py check --for update 2>&1)" || rc=$?
  [ $rc -ne 1 ] || die "a run holds the base. $1" "$said" \
    "Run this again when it has ended: it goes on from here."
}

heals_over() {
  # heals_over REF PATH — may the checkout of REF's scripts/ go over what stands at PATH?
  # Yes where REF brings nothing there, and where the index and the file each hold a text
  # that is safe elsewhere: the committed one, or REF's own (an earlier heal).
  local ref="$1" path="$2" above theirs ours index disk=""
  # Git Bash would read `ref:path` as a list of paths.
  local -x MSYS_NO_PATHCONV=1
  above="$path"
  while above="${above%/*}" && [ "$above" != scripts ]; do
    # A file of the release's where a folder of the owner's stands.
    [ "$(git cat-file -t "$ref:$above" 2>/dev/null)" != blob ] || return 1
  done
  case "$(git cat-file -t "$ref:$path" 2>/dev/null)" in
    blob) ;;
    tree) return 1 ;;
    *) return 0 ;;
  esac
  theirs="$(git rev-parse "$ref:$path")"
  ours="$(git rev-parse --verify --quiet "HEAD:$path" || true)"
  index="$(git ls-files -s -- ":(literal)$path" | awk '{ print $2; n++ } END { if (n > 1) print "conflict" }')"
  if [ -L "$path" ]; then
    disk=link
  elif [ -f "$path" ]; then
    disk="$(git hash-object -- "$path")"
  elif [ -e "$path" ]; then
    disk=folder
  fi
  [ -z "$index" ] || [ "$index" = "$theirs" ] || [ "$index" = "$ours" ] || return 1
  [ -z "$disk" ] || [ "$disk" = "$theirs" ] || [ "$disk" = "$ours" ]
}

self_heal() {
  # No helper of `scripts/lib/` here: a clone old enough to need this has none, or has
  # broken ones.
  local ref="refs/remotes/$REMOTE/$BRANCH" path open=""
  echo "[sync] self-heal: taking scripts/ from $REMOTE/$BRANCH ..."
  git fetch --no-tags "$REMOTE" "+refs/heads/$BRANCH:$ref"
  while IFS= read -r -d '' path; do
    case "$open
" in *"
    $path
"*) continue ;; esac
    heals_over "$ref" "$path" || open="$open
    $path"
  done < <(
    git diff --cached --name-only --no-renames -z HEAD -- scripts/
    git diff-files --name-only -z -- scripts/
    git ls-files --others -z -- scripts/ ':(exclude,glob)**/__pycache__/**'
  )
  [ -z "$open" ] || die "scripts/ has uncommitted changes, which this would overwrite:$open" \
    "Commit them (git add scripts && git commit; your notes must not go into that commit)" \
    "or put them back, then run it again. Nothing was written."
  base_is_free "Nothing was written."
  git checkout "$ref" -- scripts/
  exec bash "$REPO_ROOT/scripts/sync_engine.sh" --remote "$REMOTE" --branch "$BRANCH"
}

undo_self_heal() {
  # A refusal leaves the clone as it was found: a self-heal has just put the newer
  # release's scripts/ here, and the floor release's own sync would refuse that tree as
  # dirty. Only a file that holds exactly the remote's text is put back; an edit stays.
  local path left=0
  git rev-parse --verify --quiet "refs/remotes/$REMOTE/$BRANCH" >/dev/null || return 0
  while IFS= read -r -d '' path; do
    git diff --quiet "refs/remotes/$REMOTE/$BRANCH" -- "$path" 2>/dev/null || continue
    if git ls-tree -r --name-only HEAD -- "$path" | grep -q .; then
      # This very file is among them; Windows may refuse to replace it while it runs.
      git checkout HEAD -- "$path" 2>/dev/null || left=1
    else
      git rm -q --cached -- "$path"
      rm -f -- "$path"
    fi
  done < <(git diff --name-only -z HEAD -- scripts/)
  if [ $left -ne 0 ]; then
    echo "note: a file under scripts/ could not be put back while it is running." >&2
    echo "      Run:  git checkout HEAD -- scripts/sync_engine.sh" >&2
  fi
}

landing() {
  # shellcheck disable=SC2086
  $MINDER_PY "$REPO_ROOT/scripts/lib/landing.py" "$@"
}

step() {
  # step CMD … — runs one step of the update; what it writes joins the commit.
  local rc=0
  landing step -- "$@" || rc=$?
  [ $rc -ne 70 ] || die "what this step wrote could not be noted; the reason is above." \
    "The engine's files are here and not committed. Remove the cause and run this again."
  return $rc
}

pick() {
  # pick [--under DIR] — which files land, into $WORK/paths; stops the update when it must
  local rc=0
  landing pick --plan "$WORK/plan" --to "$WORK/paths" "$@" || rc=$?
  [ $rc -eq 0 ] || die "the update stopped before it wrote anything${PINNED:+ but scripts/}."
}

main() {
  REMOTE="upstream"
  BRANCH="main"
  PINNED=""
  local dry_run=0 self_heal=0
  while [ $# -gt 0 ]; do
    case "$1" in
      --dry-run) dry_run=1 ;;
      --self-heal) self_heal=1 ;;
      --remote | --branch | --pinned)
        [ $# -ge 2 ] || die "$1 needs a value"
        case "$1" in
          --remote) REMOTE="$2" ;;
          --branch) BRANCH="$2" ;;
          --pinned) PINNED="$2" ;;   # step 3 to itself: the commit it has fetched
        esac
        shift ;;
      --remote=*) REMOTE="${1#--remote=}" ;;
      --branch=*) BRANCH="${1#--branch=}" ;;
      -h | --help)
        awk 'NR > 1 { if (!/^#/) exit; sub(/^# ?/, ""); print }' "$0"
        exit 0 ;;
      *) die "unknown argument: $1 (--help lists them)" ;;
    esac
    shift
  done

  REPO_ROOT="$(git rev-parse --show-toplevel)"
  cd "$REPO_ROOT"
  # Running the engine's scripts leaves no bytecode in the tree.
  export PYTHONDONTWRITEBYTECODE=1

  git remote get-url "$REMOTE" >/dev/null 2>&1 || die "remote '$REMOTE' not configured." \
    "add it: git remote add $REMOTE <url-to-minder-memory-skeleton>"
  [ -f .engine-manifest.yml ] || die ".engine-manifest.yml not found at the repository root"
  if [ $self_heal -eq 1 ]; then
    [ $dry_run -eq 0 ] || die "--self-heal writes scripts/ and updates, so there is no preview of it." \
      "Nothing was written. Preview with --dry-run alone, or update with --self-heal alone."
    self_heal
  fi

  local helper
  for helper in interpreter.sh landing.py version_floor.py portable.py manifest.py; do
    [ -f "scripts/lib/$helper" ] || die "scripts/lib/$helper is missing: this clone's own updater is incomplete." \
      "Nothing was written. This repairs it and updates, which is no preview:" \
      "    bash scripts/sync_engine.sh --self-heal --remote $REMOTE --branch $BRANCH"
  done
  # shellcheck source=scripts/lib/interpreter.sh
  . "$REPO_ROOT/scripts/lib/interpreter.sh"

  local version="" floor_branch
  [ ! -f integrations/VERSION ] || version="$(tr -d '\r\n' < integrations/VERSION)"
  # shellcheck disable=SC2086
  floor_branch="$($MINDER_PY scripts/lib/version_floor.py --floor-branch)"
  # shellcheck disable=SC2086
  if [ "$BRANCH" != "$floor_branch" ] && ! $MINDER_PY scripts/lib/version_floor.py "$version"; then
    undo_self_heal
    exit 2
  fi

  WORK="$(mktemp -d "${TMPDIR:-/tmp}/minder-sync.XXXXXX")"
  trap 'rm -rf "$WORK"' EXIT

  # 1. Fetch and compare.
  local -a which=(--branch "$BRANCH")
  [ -z "$PINNED" ] || which=(--commit "$PINNED")
  [ $dry_run -eq 0 ] || which+=(--dry-run)
  [ -n "$PINNED" ] || echo "[sync] fetching $REMOTE/$BRANCH and comparing ..."
  landing plan --remote "$REMOTE" "${which[@]}" > "$WORK/plan" || {
    [ "$BRANCH" != "$floor_branch" ] || echo "  The floor release is published on that branch by the engine maintainer. Ask them." >&2
    die "the clone could not be compared with $REMOTE/$BRANCH. Nothing was written${PINNED:+ but scripts/}."
  }
  local commit here there
  commit="$(awk -F '\t' '$1 == "commit" { print $2 }' "$WORK/plan")"
  here="$(awk -F '\t' '$1 == "version" { print $2 }' "$WORK/plan")"
  there="$(awk -F '\t' '$1 == "version" { print $3 }' "$WORK/plan")"

  # 2. The gate, over every file, before the first write.
  if [ $dry_run -eq 1 ]; then
    echo "[sync] dry run: what $REMOTE/$BRANCH ($here → $there) would change:"
    pick
    [ -s "$WORK/paths" ] || echo "  nothing"
    echo "[sync] dry run done; nothing was written."
    exit 0
  fi

  # 3. The machinery first: what follows is the release's own.
  if [ -z "$PINNED" ]; then
    pick > /dev/null
    base_is_free "Nothing was written."
    landing begin --commit "$commit"
    landing pick --plan "$WORK/plan" --to "$WORK/paths" --under scripts/ > /dev/null
    if [ -s "$WORK/paths" ]; then
      landing land --commit "$commit" --paths-file "$WORK/paths" > "$WORK/landed" ||
        die "landing scripts/ stopped half way; run the same command again."
      rm -rf "$WORK"
      exec bash "$REPO_ROOT/scripts/sync_engine.sh" --remote "$REMOTE" --branch "$BRANCH" --pinned "$commit"
    fi
  fi

  # 4. The rest.
  echo "[sync] landing $REMOTE/$BRANCH ($commit):"
  pick
  base_is_free "Only scripts/ was written."
  landing land --commit "$commit" --paths-file "$WORK/paths" > "$WORK/landed" ||
    die "landing stopped half way; run the same command again and it goes on."
  version="$(tr -d '\r\n' < integrations/VERSION)"
  [ "$version" = "$there" ] || die "integrations/VERSION says '$version' after landing '$there'." \
    "Inspect with: git status"

  # 5. Retirement. What follows reads the remote this run was given, not a guess.
  export ENGINE_SYNC_REMOTE="$REMOTE" ENGINE_SYNC_BRANCH="$BRANCH"
  local rc=0
  # shellcheck disable=SC2086
  step $MINDER_PY scripts/retire_paths.py || rc=$?
  # 3 is the version floor, whose message is complete; 2 is the manifest's fault.
  [ $rc -ne 3 ] || exit 2
  [ $rc -ne 2 ] || die "retirement refused; see the paths above. Nothing was retired." \
    "Fix the manifest's retired: section and run this again."
  [ $rc -eq 0 ] || die "retirement failed; see above. Run this again when it is fixed."

  # 6. Copies, migrations, engine text inside the owner's registries.
  local unfinished=""
  if [ -f integrations/obsidian/seed.sh ]; then
    step bash integrations/obsidian/seed.sh --refresh-help ||
      unfinished="$unfinished
  - the vault's help pages: bash integrations/obsidian/seed.sh --refresh-help"
  fi
  # A `structural` migration that fails stops the update; a `heal` is recorded and skipped.
  # shellcheck disable=SC2086
  step $MINDER_PY scripts/run_migrations.py ||
    die "a structural migration failed; see above. Run this again when it is fixed."
  rc=0
  # shellcheck disable=SC2086
  step $MINDER_PY scripts/lib/spec_sections.py --apply --template-ref "$commit" || rc=$?
  [ $rc -eq 0 ] || unfinished="$unfinished
  - the engine's sections in your registries: the files named above keep your text"

  # 7. The home, where this clone is the one that is installed. The installer runs in every
  # update of it: what it writes into the clone belongs to the update's commit.
  local wired=0 waits=0 asks=0 installer=integrations/claude-code/install.sh
  if [ -f "$installer" ] && [ -f scripts/install/run.sh ]; then
    rc=0
    bash "$installer" check --if-present > "$WORK/check" 2>&1 || rc=$?
    if [ $rc -ne 3 ]; then      # one home may be refused and the other still has to follow
      cp "$WORK/check" "$WORK/check-before"
      step bash "$installer" --if-present || true
      rc=0
      bash "$installer" check --if-present > "$WORK/check" 2>&1 || rc=$?
      # What only the owner can put right is said by both, and no run refreshes it.
      cmp -s "$WORK/check-before" "$WORK/check" || wired=1
    fi
    ! grep -q '^\[install\] waiting:' "$WORK/check" || waits=1
    ! grep -q '^\[install\] unanswered:' "$WORK/check" || asks=1
    # 3: the home is another clone's, or nobody's; nothing of this update.
    if [ $rc -ne 0 ] && [ $rc -ne 3 ]; then
      cat "$WORK/check" >&2
      unfinished="$unfinished
  - the wiring in your home: what the lines above name; to see it again: bash $installer check"
    fi
  fi

  # 8. What the update wrote, a run that stopped before this one included.
  landing changed > "$WORK/changed"
  echo
  if [ -s "$WORK/changed" ]; then
    echo "[sync] engine $here → $there. Files changed, and not committed yet:"
    sed 's/^/  /' "$WORK/changed"
    cat <<EOT

Check it:    $MINDER_PY scripts/check_update.py
Commit it:   $MINDER_PY scripts/lib/landing.py commit --message "engine $there"
             a \`git commit\` of exactly the files above; your open notes stay as they are.
EOT
  elif [ $wired -eq 1 ]; then
    echo "[sync] engine $there: the files were up to date; the wiring in your home was refreshed."
  else
    echo "[sync] already current: engine $there; no file changed."
  fi
  if [ $waits -eq 1 ]; then
    cat <<EOT
After it:    bash $installer --if-present
             the links of this machine then lead to the committed files.
EOT
  fi
  if [ $asks -eq 1 ]; then
    cat <<EOT

Codex is not connected: it waits for your answer, and the update is complete without it.
Connected, it sends your rules and core principles to OpenAI in every session (docs/privacy.md).
An agent asks the person and waits for their answer; it does not choose for them.
Yes:         bash $installer --with codex
No:          bash $installer --without codex
EOT
  fi
  [ -z "$unfinished" ] || printf '\nLeft for you:%s\n' "$unfinished" >&2
}

# One call, on the last line: bash has read the whole script before step 3 replaces it.
main "$@"; exit

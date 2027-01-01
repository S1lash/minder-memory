#!/usr/bin/env python3
"""Remove the engine paths the manifest lists as retired.

A sync copies what upstream HAS. It cannot express what upstream no longer
has: `sync_engine.sh` walks the `engine:` list, and a path that is gone
upstream simply is not walked — so it stays on the clone forever. Dead
modules sit beside live ones, dead tests are still collected by pytest, and a
log written by a subsystem that no longer exists still reads as a log that
stopped updating. Every removal the engine has ever made is still present on
every clone that predates it.

`retired:` is the missing half of the contract. The author lists a path once,
and every sync converges every clone. This runs on each update rather than as
a one-off migration on purpose: a migration reaches only the clones that have
not run it yet, while this reaches any clone at any version, including one
that has been dark for months.

Five properties keep it safe to run unattended:

- **It never leaves engine space.** A retired path that falls under an
  `exclude:` entry — the manifest's own enumeration of owner space — is
  refused, and the refusal is an error rather than a skip, because a path
  listed in the wrong section is an authoring mistake that must be seen. A
  file the OWNER produced is retired by a migration that explains itself, if
  at all; never by a sweep they did not ask for.
- **It never leaves the clone.** Where a folder above the path is a link, what stands
  there is somewhere else, and no retired path is ours to remove there: it stays, and
  is named.
- **It never deletes the owner's text.** A file goes when what stands there, and
  what is staged, are texts the engine shipped at that path; `landing.not_shipped`
  answers that, for this script and for the landing alike. A file the owner edited
  stays, committed or not, and is named.
- **A document goes only when its new home is here.** The record in `dev/map.md` says where
  a retired engine document's content lives, and an update run by an older text may not
  bring that place. Unless every recorded home stands in the clone with the release's text,
  the document stays and is named; a later run removes it. The copy of the entry that a
  machine keeps for itself at a retired path (`install/ancestors.py`) is nothing of the clone's.
- **It only ever deletes what the manifest names.** No globs, no directory
  recursion into anything unlisted, no inference from what upstream lacks.
  «Absent upstream» is not evidence of retirement — it is equally the shape
  of a botched checkout, which is exactly how a bad path list once read as
  «upstream deleted the entire engine».

Exit codes:
- 0 — nothing to do, or the listed paths were removed
- 2 — a retired path falls under `exclude:` (authoring error; nothing deleted)
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from install import ancestors  # noqa: E402
from lib import landing, ownership, retired_docs  # noqa: E402
from lib.manifest import covers, is_build_artifact, load_manifest, repo_root  # noqa: E402
from lib.version_floor import refuse_if_below_floor  # noqa: E402

# Two refusals leave this script, and they ask the caller for opposite things:
# one says the ENGINE's manifest is wrong and wants it reported, the other says
# THIS CLONE is too old and wants the two-step path. A single exit code made
# the sync print «fix the manifest's retired: section» at a user whose
# manifest was fine, and the update skill call it an engine bug. The numbers
# are defined here, once, and `sync_engine.sh` branches on them by name.
EXIT_OK = 0
EXIT_GUARD_REFUSED = 2      # a retired path falls inside owner space
EXIT_FLOOR_REFUSED = 3      # this clone is below the version floor
from lib.portable import configure_stdout  # noqa: E402


def _covered_by(entry: str, relpath: str) -> bool:
    """True when `relpath` falls under one manifest entry.

    The manifest's own matcher, so the guard and every other reader of
    `exclude:` cover exactly the same paths. Directory entries end in `/` and
    cover everything beneath them; a file entry matches itself only; `*` is one
    segment, so `_system/roles/*/` covers the owner's role directories and not
    `_system/roles/_run-frame.md` beside them. Reading the star as a plain
    prefix looks like the cautious choice and is not: it swallows those engine
    files into owner space, and the guard then refuses the whole sweep over
    paths it was built to remove. A guard that over-covers does not fail safe,
    it fails shut.
    """
    return covers(entry, relpath)


def guard(retired: list, excluded: list) -> list:
    """Retired paths that would reach into owner space. Empty is the good case."""
    return [
        path for path in retired
        if any(_covered_by(entry, path) for entry in excluded)
    ]


class History(NamedTuple):
    """The engine history retirement consults: the ref, its remote, and whether the clone
    holds that history only in part (a shallow clone)."""

    ref: str
    remote: str
    shallow: bool


class Kept(NamedTuple):
    """A retired path left in place, and why.

    `strays` are the files whose text the engine's full history never shipped — the owner's. `reason` is
    set when the question could not be answered (no history reachable, or a shallow history
    that does not show the text), and then nothing is called the owner's."""

    path: str
    strays: list
    reason: Optional[str]
    ref: Optional[str]
    is_file: bool


def _engine_history(root: Path) -> Optional[History]:
    """The history that says what the ENGINE has ever shipped, or None when none is reachable.

    Which remote that is comes from `lib.ownership` — the same answer the harness migration
    uses to decide which remote to repoint. Two answers to «whose remote is this» would let one
    step protect what another deletes. `sync_engine.sh` has already fetched it by the time
    retirement runs.
    """
    remote, branch = ownership.sync_remote_and_branch(root)
    if remote is None:
        return None
    shallow = subprocess.run(["git", "-C", str(root), "rev-parse", "--is-shallow-repository"],
                             capture_output=True, text=True).stdout.strip() == "true"
    for ref in (f"{remote}/{branch}", "FETCH_HEAD"):
        probe = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "-q", ref],
                               capture_output=True, text=True)
        if probe.returncode == 0 and probe.stdout.strip():
            return History(ref, remote, shallow)
    return None


def _no_history_reason(root: Path) -> str:
    remote, branch = ownership.sync_remote_and_branch(root)
    where = f"`{remote}/{branch}`" if remote else "no sync remote"
    return (f"no engine history is reachable here ({where}, FETCH_HEAD), so whether the engine "
            "shipped it cannot be answered")


def _shallow_reason(history: History) -> str:
    return ("cannot tell whether the engine shipped what stands there: the upstream history "
            f"(`{history.ref}`) is shallow and does not show it. Run `git fetch --unshallow {history.remote}`, then "
            "re-run the update")


@lru_cache(maxsize=1)
def _releases(root: Path, commit: str, shallow: bool) -> landing.Releases:
    """Read once for the whole sweep; `shallow` keeps a deepened history from the old answer."""
    return landing.Releases(landing.Git(root), commit)


def _releases_of(root: Path, history: History) -> landing.Releases:
    commit = landing.Git(root).out("rev-parse", history.ref + "^{commit}").strip()
    return _releases(root, commit, history.shallow)


def _owners(root: Path, history: History, paths: list) -> list:
    """Those of the files that hold a text the engine never shipped there."""
    git = landing.Git(root)
    return landing.not_shipped(_releases_of(root, history), landing.Worktree(git),
                               landing._index(git), paths)


def _uncommitted(root: Path, relpath: str) -> bool:
    """Does the file hold work no commit has? Outside a repository there is none to compare."""
    said = subprocess.run(["git", "-C", str(root), "--literal-pathspecs", "status", "--porcelain",
                           "--ignored", "--", relpath], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return said.returncode == 0 and bool(said.stdout.strip())


def _files_inside(root: Path, relpath: str) -> list:
    """The files a removal would take with it, ignored ones included: ignored is not worthless.
    Bytecode, caches and folder-view files (`manifest.is_build_artifact`) are nobody's work."""
    listed = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard",
         "-z", "--", relpath],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    inside = [q for q in listed.stdout.split("\0") if q.strip()] if listed.returncode == 0 else []
    for path in (root / relpath).rglob("*"):
        if path.is_file():
            rel = path.relative_to(root).as_posix()
            if rel not in inside:
                inside.append(rel)
    return sorted(rel for rel in inside if not is_build_artifact(rel))


def _keep_directory(root: Path, relpath: str) -> Optional[Kept]:
    """Why a retired directory stays, or None when every file in it is the engine's.

    A retired path names a directory the ENGINE shipped, and the question is which files inside
    it are the engine's. Git-tracked-ness cannot answer it: the update tells the owner to
    `git add -A && git commit`, so a file of theirs is untracked on the first sync and tracked on
    the second — and the directory got deleted with their file inside it on the second.

    What settles it is the engine's own history. A text the engine ever shipped at a path is in
    the sync remote's log; the owner's file, or their edit of an engine file, is not, whoever has
    committed it since — but only a full history can say «never». No reachable history, or a
    shallow one that does not show a text, means no answer, and no answer means keep: the cost of
    keeping a dead directory is a stale folder, the cost of guessing wrong is the owner's file.
    """
    inside = _files_inside(root, relpath)
    if not inside:
        return None
    history = _engine_history(root)
    if history is None:
        return Kept(relpath, [], _no_history_reason(root), None, False)
    theirs = _owners(root, history, inside)
    if not theirs:
        return None
    if history.shallow:
        return Kept(relpath, [], _shallow_reason(history), history.ref, False)
    return Kept(relpath, theirs, None, history.ref, False)


def owner_files_inside(root: Path, relpath: str) -> tuple:
    """(the owner's files in this retired directory, why it could not be told) — the directory
    question of `_keep_directory`, for a caller that only asks whether it stays."""
    item = _keep_directory(root, relpath)
    return ([], None) if item is None else (item.strays, item.reason)


def _keep_file(root: Path, relpath: str) -> Optional[Kept]:
    """Why a retired file stays, or None to remove it.

    A retired FILE gets the same question, with a different answer when no history is reachable:
    unlinking one named path is no recursive sweep, and the manifest naming it IS the engine's
    statement that the path is its own, so refusing would make retirement a no-op on any clone
    that has not fetched. There only a file with uncommitted work stays. A history that does not
    show the text keeps the file: a full one says it is the owner's (their file at that name, or
    their edit), a shallow one cannot say, and the file waits for the history to be deepened.
    """
    history = _engine_history(root)
    if history is None:
        if _uncommitted(root, relpath):
            return Kept(relpath, [], _no_history_reason(root), None, True)
        return None
    if not _owners(root, history, [relpath]):
        return None
    if history.shallow:
        return Kept(relpath, [], _shallow_reason(history), history.ref, True)
    return Kept(relpath, [relpath], None, history.ref, True)


def _without_home(root: Path, relpath: str) -> Optional[Kept]:
    """Why a retired document waits for its new home, or None when nothing holds it here."""
    if not retired_docs.is_engine_document(relpath):
        return None

    def kept(reason: str) -> Kept:
        return Kept(relpath, [], reason, None, True)

    try:
        row = retired_docs.row_of(root, relpath)
    except retired_docs.TableUnreadable as exc:
        return kept(f"where its content went cannot be read here ({exc})")
    if row is None:
        return kept(f"{retired_docs.TABLE_FILE_REL} does not say where its content went")
    if not row.homes:
        if row.cell.startswith(retired_docs.NO_HOME_PREFIX):
            return None
        return kept(f"{retired_docs.TABLE_FILE_REL} names no home for it")
    history = _engine_history(root)
    if history is None:
        return kept(_no_history_reason(root))
    git = landing.Git(root)
    # The release that stands here, not the newest one fetched: its homes are what landed.
    release = landing.installed(git, _releases_of(root, history))
    if release is None:
        return kept(f"which release stands here cannot be read from `{history.ref}`, so its new "
                    "home cannot be compared")
    homes = sorted({retired_docs.split_home(home)[0] for home in row.homes})
    here = landing.Worktree(git).read(homes)
    for home in homes:
        if here[home] is None:
            return kept(f"its content is in {home}, which this clone does not have yet")
        shipped = git.run("rev-parse", "--verify", "--quiet", f"{release}:{home}", check=False)
        if shipped.stdout.decode("ascii", "replace").strip() != here[home]:
            return kept(f"its content is in {home}, and this clone's text of that file is not "
                        f"the release's (`{release}`)")
    return None


def _behind_a_link(root: Path, relpath: str) -> Optional[Kept]:
    """Why a path below a linked folder stays. The two real places are compared, because a
    junction of Windows leads away as a link does and is none to `is_symlink`."""
    real = os.path.realpath(root)
    parts = Path(relpath).parts
    for n in range(1, len(parts)):
        above = os.path.join(*parts[:n])
        there = os.path.realpath(root / above)
        if os.path.normcase(there) != os.path.normcase(os.path.join(real, above)):
            return Kept(relpath, [], f"{Path(above).as_posix()} is a link to {there}, and what stands "
                        "there is not this clone's to remove", None, False)
    return None


def _untrack(root: Path, relpath: str) -> None:
    """Take the removed path out of the index, so that the update's commit records it whole."""
    listed = subprocess.run(["git", "-C", str(root), "--literal-pathspecs", "ls-files", "-z", "--",
                             relpath], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if listed.returncode == 0 and listed.stdout:
        subprocess.run(["git", "-C", str(root), "update-index", "--force-remove", "-z", "--stdin"],
                       input=listed.stdout, check=True)
        landing.wrote(root, listed.stdout.decode("utf-8", "surrogateescape").strip("\0").split("\0"))


def retire(root: Path, retired: list, dry_run: bool = False) -> tuple:
    """Delete each listed path that exists, from the disk and from the index.

    Returns `(removed, kept)` — `kept` holding a `Kept` for every retired path left in place:
    one holding the owner's files, or one whose history could not answer.
    """
    removed = []
    kept = []
    for relpath in retired:
        target = root / relpath
        if not target.exists() and not target.is_symlink() or relpath == ancestors.COPY_REL \
                and ancestors.is_local(root, os.environ):
            continue
        is_dir = target.is_dir() and not target.is_symlink()
        reason = _behind_a_link(root, relpath) or (
            _keep_directory(root, relpath) if is_dir
            else _keep_file(root, relpath) or _without_home(root, relpath))
        if reason is not None:
            kept.append(reason)
            continue
        removed.append(relpath)
        if dry_run:
            continue
        if is_dir:
            shutil.rmtree(target)
        else:
            target.unlink()
        _untrack(root, relpath)
    return removed, kept


def kept_message(item: Kept) -> list:
    """The lines that tell the owner why a retired path stayed, shaped by what it is."""
    if item.reason:
        return [f"retire: kept {item.path} — {item.reason}. Nothing was deleted."]
    if item.path == ancestors.COPY_REL:
        return [f"retire: kept {item.path} — it holds text the engine never shipped, so it is yours, "
                f"and Claude Code reads it instead of {ancestors.ENTRY}. Nothing was deleted.",
                f"    {ancestors.YOURS}"]
    if item.is_file:
        return [f"retire: kept {item.path} — the engine's history (`{item.ref}`) never shipped "
                "this text at this path, so it is yours: move it if it belongs elsewhere, or leave "
                "it. "
                "Nothing was deleted."]
    lines = [f"retire: kept {item.path} — it holds {len(item.strays)} file(s) whose text the engine's "
             f"history (`{item.ref}`) never shipped, and a recursive delete would take them with it:"]
    lines += [f"    {stray}" for stray in item.strays[:8]]
    lines.append("    Move what you want to keep, then re-run the update.")
    return lines


def _restore_engine_paths(root: Path, engine: list) -> int:
    """Put the engine paths back to HEAD, additions included. Returns how many.

    Reverting what the copy CHANGED is only half of it: the new release also
    brings files the old one never had, and `git checkout HEAD -- <dir>` cannot
    remove what HEAD does not know about. Leaving those behind keeps every
    engine directory dirty, and the two-step path's first step then refuses the
    tree — the same dead end, one step further along.
    """
    restored = 0
    for path in engine:
        rel = path.rstrip("/")
        # `--cached`: the copy STAGES what it writes, and a staged addition whose
        # worktree copy is gone is invisible to a worktree-vs-HEAD diff — it
        # differs from neither side. The index is where «this path is new» is
        # recorded, and it is the form the sync's own floor refusal already uses.
        added = subprocess.run(
            ["git", "-C", str(root), "-c", "core.quotepath=false", "diff", "--cached",
             "--name-only", "--diff-filter=A", "HEAD", "--", rel],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        for extra in added.stdout.splitlines():
            extra = extra.strip()
            if not extra:
                continue
            subprocess.run(["git", "-C", str(root), "rm", "-q", "--cached",
                            "--ignore-unmatch", "--", extra], capture_output=True)
            try:
                (root / extra).unlink()
            except OSError:
                pass
        undo = subprocess.run(["git", "-C", str(root), "checkout", "HEAD", "--", rel],
                              capture_output=True, text=True)
        restored += 1 if undo.returncode == 0 else 0
    return restored


def main() -> int:
    configure_stdout()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None, help="repo root (default: resolved)")
    parser.add_argument("--dry-run", action="store_true",
                        help="report what would be removed, delete nothing")
    args = parser.parse_args()

    root = Path(args.root).resolve() if args.root else repo_root()
    manifest = load_manifest(root)
    retired = [str(p) for p in (manifest.get("retired") or [])]
    excluded = [str(p) for p in (manifest.get("exclude") or [])]

    # The floor, enforced from the tree that just landed. A clone below it runs
    # its OWN sync script, which never sees the new script's refusal — it copies
    # the new engine over itself and keeps going, and the jump the floor exists
    # to prevent happens anyway, reporting success. This is the first thing that
    # sync runs out of the new tree, so it is where the refusal has to live.
    refusal = refuse_if_below_floor(root)
    if refusal is not None:
        print(refusal, file=sys.stderr)
        # Leave the tree as it was found. By the time anything in the new tree
        # runs, the sync has already copied every engine path over — so an abort
        # that only stops here leaves the clone holding a half-applied engine:
        # files from the new release, migrations never run, and the two-step
        # path's first step then refusing the tree as dirty. The clone has not
        # committed, so HEAD is exactly the state before this sync.
        restored = _restore_engine_paths(root, [str(p) for p in (manifest.get("engine") or [])])
        print(f"retire: nothing was removed, and the {restored} engine path(s) this sync "
              "had already copied were put back. Your clone is as it was.", file=sys.stderr)
        return EXIT_FLOOR_REFUSED

    if not retired:
        print("retire: nothing listed")
        return 0

    trespassing = guard(retired, excluded)
    if trespassing:
        print("retire: refusing to run — these retired paths fall under exclude: "
              "(owner space), which a sweep must never delete:", file=sys.stderr)
        for path in trespassing:
            print(f"  {path}", file=sys.stderr)
        print("  Retire an owner-produced artifact with a migration that says so.",
              file=sys.stderr)
        return EXIT_GUARD_REFUSED

    removed, kept = retire(root, retired, dry_run=args.dry_run)
    for item in kept:
        for line in kept_message(item):
            print(line)
    if not removed:
        print(f"retire: clean ({len(retired)} listed, "
              f"{len(kept)} kept, none else present)")
        return 0
    verb = "would remove" if args.dry_run else "removed"
    print(f"retire: {verb} {len(removed)} retired path(s)")
    for path in removed:
        print(f"  - {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""A throwaway copy of the repository, for planting a defect (PRE-FLIGHT AC2).

Every invariant `verify` runs is proven by turning it red on a planted defect
and green again after the defect is removed. That proof must never touch the
real work tree and must never create a git worktree: a crashed run would leave
an entry under `.git/worktrees/` in the real repository, and a revert inside
the real tree is exactly the quiet loss `dev/verification.md → Mutation and
git safety` forbids.

So the proof runs in a COPY:

- the copied set is what git lists for the source (`git ls-files --cached
  --others --exclude-standard`), read without changing it — every tracked file,
  staged new files included, and every untracked file the source's ignore
  rules do not exclude; an ignored file is never copied;
- the copied bytes are the WORKING-TREE bytes, so uncommitted edits are what
  gets checked; an index entry deleted on disk is not copied (the copy mirrors
  the work tree, not the last commit);
- a tracked symlink is copied as a symlink with the same target;
- `git=True` initialises the copy as its own repository with exactly one
  commit holding exactly the copied set, for the checks that read git;
  `git=False` leaves no `.git` at all;
- the copy's commits hold what a clone of the source would: `amend` and
  `commit` stage with `git add -A` under the copied `.gitignore`, so bytecode
  and caches a script writes inside the copy are never committed. A path a test
  plants is committed whatever the ignore rules say — planting is the explicit
  act;
- a `git=True` copy reads the source's object store through
  `.git/objects/info/alternates`, so a commit of the source's history resolves
  inside it (`git show <commit>:<path>`) while no ref of the copy names it —
  its history stays one commit, and every object it writes lands in its own
  store; git never writes into an alternate. Automatic gc and maintenance are
  off in the copy's own config, so no git started inside it repacks or prunes
  against objects it does not own;
- the copy lives under the system temp directory and is removed when the
  context exits, also when the body raises.

`ThrowawayTree.plant` writes a defect and `remove` deletes a path (a symlink
included), each remembering what was there; `restore` puts every touched path
back exactly — bytes, or the symlink and its target — and removes the ones that
did not exist, with the directories a plant had to create. `amend` folds the working tree into the copy's ONE commit (for
checks that read the index, `HEAD` or history) so that planting and restoring
never leaves a deletion in history for a later check to find; `commit` adds a
new commit when a test needs real history. `run` executes a python script of
the copy with the copy as its working directory and an environment that cannot
point the script back at the real base.

A copy may be shared by several tests of one module (copying the tree costs
seconds, initialising git tens of seconds): each test plants, restores and
amends in `finally`, so the next one starts from the clean snapshot.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

REPO_ROOT = Path(__file__).resolve().parents[4]

# Variables that would make a script in the copy read or write something other
# than the copy: the base override, and git's own location overrides (set when
# a test runs inside a git hook).
# `CI` too: in CI a test that needs a commit of this repository's history fails
# when the commit is absent (the workflows check out full history), but a copy
# holds only its own snapshot commit and reads history through the source's
# object store — inside it, a commit the source lacks (a shallow source) is a
# skip, not a failure.
_SCRUBBED_ENV = ("MINDER_MEMORY_BASE", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                 "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "CI")

# No automatic gc or maintenance, and nothing detached: a git command that
# writes objects (a commit of a large tree) otherwise starts a background
# `git maintenance run --auto` that packs loose objects and deletes their
# directories while a fixture is copying or removing the repository.
NO_BACKGROUND_GIT = (("gc.auto", "0"), ("gc.autoDetach", "false"),
                     ("maintenance.auto", "false"), ("maintenance.autoDetach", "false"))

_GIT_QUIET = ("-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
              *(flag for key, value in NO_BACKGROUND_GIT for flag in ("-c", f"{key}={value}")),
              "-c", "user.email=throwaway@test", "-c", "user.name=throwaway")


def without_background_git(env) -> None:
    """Append `NO_BACKGROUND_GIT` to `env`'s `GIT_CONFIG_COUNT` entries, in
    place, so every git process started with `env` — and every process those
    start — runs with it. Entries already present are kept."""
    count = int(env.get("GIT_CONFIG_COUNT") or 0)
    for key, value in NO_BACKGROUND_GIT:
        env[f"GIT_CONFIG_KEY_{count}"] = key
        env[f"GIT_CONFIG_VALUE_{count}"] = value
        count += 1
    env["GIT_CONFIG_COUNT"] = str(count)


def scrubbed_env(extra: dict | None = None) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in _SCRUBBED_ENV}
    env.setdefault("PYTHONIOENCODING", "utf-8")
    if extra:
        env.update(extra)
    return env


def _listed(source: Path) -> list[str]:
    """What git lists for `source`: tracked, or untracked and not ignored."""
    out = subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(source), "ls-files", "-z",
         "--cached", "--others", "--exclude-standard"],
        capture_output=True, check=True,
    ).stdout
    return sorted({p for p in out.decode("utf-8").split("\0") if p})


# One `git add -f` argument list stays well under the shortest command-line
# limit a supported platform has (Windows, 32 767 characters).
_ARGUMENT_BUDGET = 16000


def _add_forced(root: Path, paths: list[str]) -> None:
    """Stage exactly `paths`, ignore rules notwithstanding, in bounded batches."""
    batch: list[str] = []
    size = 0
    for rel in paths:
        if batch and size + len(rel) + 1 > _ARGUMENT_BUDGET:
            _git(root, "add", "-f", "--", *batch)
            batch, size = [], 0
        batch.append(rel)
        size += len(rel) + 1
    if batch:
        _git(root, "add", "-f", "--", *batch)


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *_GIT_QUIET, "-C", str(root), *args],
        capture_output=True, encoding="utf-8", check=True, env=scrubbed_env(),
    ).stdout


def object_store(source: Path) -> Path:
    """The source's object directory, absolute — the common one when the source is
    a linked worktree. `--git-common-dir` (git 2.5) prints a path relative to the
    directory git ran in, or an absolute one; either resolves against `source`."""
    out = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "--git-common-dir"],
        capture_output=True, encoding="utf-8", check=True, env=scrubbed_env(),
    ).stdout.strip()
    return (Path(source) / out).resolve() / "objects"


def _init_copy_repository(source: Path, root: Path, copied: list[str]) -> None:
    """`git init` the copy, borrow the source's objects read-only, disable gc, and
    commit exactly the copied set as the copy's one commit — a file the source
    tracks past one of its ignore rules included."""
    _git(root, "init", "--quiet")
    for key, value in NO_BACKGROUND_GIT:
        _git(root, "config", "--local", key, value)
    info = root / ".git" / "objects" / "info"
    info.mkdir(parents=True, exist_ok=True)
    (info / "alternates").write_text(f"{object_store(source).as_posix()}\n", encoding="utf-8")
    _add_forced(root, copied)
    _git(root, "commit", "--quiet", "--allow-empty", "-m", "throwaway snapshot")


def copy_listed(source: Path, dest: Path) -> list[str]:
    """Copy what git lists for `source`, working-tree bytes, into `dest`. Returns
    the copied paths."""
    copied: list[str] = []
    for rel in _listed(source):
        src = source / rel
        dst = dest / rel
        if src.is_symlink():
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(os.readlink(src), dst)
            copied.append(rel)
        elif src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied.append(rel)
        # absent on disk (deleted, not yet staged) or a gitlink directory: skipped
    return copied


def _force_rmtree(path: Path) -> None:
    def _retry(func, target, _exc):
        try:
            os.chmod(target, stat.S_IRWXU)
            func(target)
        except FileNotFoundError:
            pass  # already gone

    if not path.exists():
        return
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_retry)
    else:
        shutil.rmtree(path, onerror=_retry)


class ThrowawayTree:
    def __init__(self, root: Path, *, git: bool) -> None:
        self.root = root
        self.git = git
        self._originals: dict[str, tuple[str, object] | None] = {}
        self._created_dirs: list[Path] = []
        self._planted: set[str] = set()

    def _remember(self, rel: str) -> Path:
        path = self.root / rel
        if rel not in self._originals:
            if path.is_symlink():
                self._originals[rel] = ("link", os.readlink(path))
            elif path.is_file():
                self._originals[rel] = ("file", path.read_bytes())
            else:
                self._originals[rel] = None
        return path

    def read(self, rel: str) -> str:
        return (self.root / rel).read_text(encoding="utf-8")

    def plant(self, rel: str, content: str | bytes) -> None:
        path = self._remember(rel)
        if path.is_symlink():
            path.unlink()
        missing = []
        parent = path.parent
        while not parent.exists():
            missing.append(parent)
            parent = parent.parent
        self._created_dirs.extend(missing)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = content.encode("utf-8") if isinstance(content, str) else content
        path.write_bytes(data)
        self._planted.add(rel)

    def remove(self, rel: str) -> None:
        path = self._remember(rel)
        if path.is_symlink() or path.is_file():
            path.unlink()

    def restore(self) -> None:
        for rel, original in self._originals.items():
            path = self.root / rel
            if path.is_symlink() or path.is_file():
                path.unlink()
            if original is None:
                continue
            kind, value = original
            path.parent.mkdir(parents=True, exist_ok=True)
            if kind == "link":
                os.symlink(value, path)
            else:
                path.write_bytes(value)
        self._originals.clear()
        self._planted.clear()
        # deepest first; a directory the copy already had is never in this list
        for directory in sorted(set(self._created_dirs), key=lambda p: len(p.parts), reverse=True):
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
        self._created_dirs.clear()

    def _stage(self) -> None:
        """Stage the work tree as a clone would hold it, plus every planted path."""
        _git(self.root, "add", "-A")
        _add_forced(self.root, sorted(rel for rel in self._planted
                                      if os.path.lexists(self.root / rel)))

    def amend(self) -> str:
        """Fold the working tree into the copy's single commit; history stays one commit."""
        if not self.git:
            raise RuntimeError("amend() needs a throwaway tree created with git=True")
        self._stage()
        _git(self.root, "commit", "--quiet", "--amend", "--allow-empty", "--no-edit")
        return _git(self.root, "rev-parse", "HEAD").strip()

    def commit(self, message: str = "throwaway") -> str:
        if not self.git:
            raise RuntimeError("commit() needs a throwaway tree created with git=True")
        self._stage()
        _git(self.root, "commit", "--quiet", "--allow-empty", "-m", message)
        return _git(self.root, "rev-parse", "HEAD").strip()

    def run(self, script: str, *args: str, timeout: int = 900,
            env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(self.root / script), *args],
            cwd=str(self.root), capture_output=True, encoding="utf-8",
            errors="replace", timeout=timeout, env=scrubbed_env(env),
        )

    def verify(self, *args: str, timeout: int = 900) -> subprocess.CompletedProcess:
        """`python3 scripts/verify.py <args>` of the COPY, run inside the copy."""
        return self.run("scripts/verify.py", *args, timeout=timeout)


@contextmanager
def throwaway_tree(source: Path = REPO_ROOT, *, git: bool = False) -> Iterator[ThrowawayTree]:
    root = Path(tempfile.mkdtemp(prefix="minder-throwaway-")).resolve()
    try:
        copied = copy_listed(source, root)
        if git:
            _init_copy_repository(source, root, copied)
        yield ThrowawayTree(root, git=git)
    finally:
        _force_rmtree(root)

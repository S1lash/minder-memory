#!/usr/bin/env python3
"""The one home of «which files make up this tree».

A gate runs over two kinds of tree, and the answer differs between them:

  * a git work tree (the authoring repository, a user's clone) — the tree is
    what git tracks. Untracked and ignored files on disk (build output, caches,
    a local override) are machine state, not the tree, and a gate that counted
    them would go red or green on one machine and not on another;
  * a tree without git (release's assembled skeleton, built into a temporary
    directory before it is copied anywhere) — there is no index to ask, and the
    assembled tree holds only what release put there, so every file under the
    root except `.git/` is the tree.

Refusing the second kind would leave release unable to run the gates on the
very tree it is about to publish, which is why this module answers for both
rather than requiring git. Stdlib only.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import List, NamedTuple, Optional

__all__ = ["GitError", "TreeError", "Listing", "git_output", "is_work_tree_top", "tree_files",
           "listed_files"]

GIT_DIR_NAME = ".git"


class TreeError(RuntimeError):
    """The tree's files cannot be listed; the message says why. A gate reports
    it as could-not-run — a directory it could not read is never a clean one."""


class GitError(TreeError):
    """git could not be run, or a git command failed; the message says which."""


def git_output(root: Path, *args: str, stdin: Optional[bytes] = None) -> bytes:
    """stdout of `git -C root <args>`, fed `stdin` when given (a `--batch`
    command); GitError when git is missing or fails."""
    try:
        proc = subprocess.run(["git", "-C", str(root), *args],
                              input=stdin, capture_output=True, check=False)
    except OSError as exc:
        raise GitError(f"git cannot be run: {exc}") from exc
    if proc.returncode != 0:
        message = proc.stderr.decode("utf-8", "replace").strip()
        raise GitError(f"`git {' '.join(args)}` failed: {message}")
    return proc.stdout


def is_work_tree_top(root: Path) -> bool:
    """True when `root` is the top directory of a git work tree — not merely a
    directory somewhere inside one."""
    try:
        top = git_output(root, "rev-parse", "--show-toplevel").decode("utf-8", "replace").strip()
    except GitError:
        return False
    return bool(top) and Path(top).resolve() == Path(root).resolve()


def _unreadable(exc: OSError) -> None:
    # `os.walk` skips a directory it cannot read unless told otherwise, which
    # would turn «could not look» into «nothing there».
    raise TreeError(f"cannot read {exc.filename}: {exc.strerror or exc}") from exc


def _walk_files(root: Path) -> List[str]:
    """Every file under `root` except `.git/`, root-relative, POSIX separators.
    TreeError when `root` or a directory under it cannot be read."""
    out: List[str] = []
    for current, subdirs, filenames in os.walk(root, onerror=_unreadable):
        subdirs[:] = [d for d in subdirs if d != GIT_DIR_NAME]
        rel_dir = Path(current).relative_to(root).as_posix()
        prefix = "" if rel_dir == "." else rel_dir + "/"
        out.extend(prefix + name for name in filenames)
    return sorted(out)


def tree_files(root: Path) -> List[str]:
    """The tree's files, root-relative with POSIX separators: what git tracks
    when `root` is the top of a work tree; otherwise every file under `root`
    except `.git/`. TreeError when the tree cannot be read — its subclass
    GitError when `root` is a work tree and git's listing fails."""
    if not is_work_tree_top(root):
        return _walk_files(root)
    raw = git_output(root, "ls-files", "-z")
    return [part.decode("utf-8", "surrogateescape") for part in raw.split(b"\0") if part]


class Listing(NamedTuple):
    """The files a tree holds on disk, and how they were listed (`source`)."""

    paths: List[str]
    source: str


LISTED_BY_GIT = "git ls-files --cached --others --exclude-standard"


def _walk_entries(root: Path) -> List[str]:
    """Every file under `root` except `.git/`, plus each symlink to a directory as
    one entry, not descended — the shape git lists a symlink in."""
    out: List[str] = []
    for current, subdirs, filenames in os.walk(root, onerror=_unreadable):
        subdirs[:] = [d for d in subdirs if d != GIT_DIR_NAME]
        rel_dir = Path(current).relative_to(root).as_posix()
        prefix = "" if rel_dir == "." else rel_dir + "/"
        out.extend(prefix + name for name in filenames)
        out.extend(prefix + name for name in subdirs if (Path(current) / name).is_symlink())
    return sorted(out)


def listed_files(root: Path) -> Listing:
    """The tree's files as a working copy holds them, root-relative with POSIX
    separators: in a git work tree, what git lists — tracked, or untracked and not
    ignored — that is on disk; in a tree without git, or one git cannot list,
    every file under `root` except `.git/`. A symlink is one entry either way.
    `source` says which listing answered, and why a walk replaced git, so a
    caller can print it rather than let a fallback pass unseen. TreeError when a
    walk cannot read the tree."""
    if is_work_tree_top(root):
        try:
            raw = git_output(root, "ls-files", "-z", "--cached", "--others",
                             "--exclude-standard")
        except GitError as exc:
            return Listing(_walk_entries(root), f"a full walk — git could not list it: {exc}")
        paths = sorted({part.decode("utf-8", "surrogateescape") for part in raw.split(b"\0")
                        if part})
        return Listing([rel for rel in paths if os.path.lexists(root / rel)], LISTED_BY_GIT)
    return Listing(_walk_entries(root), "a full walk — no git work tree at its top")

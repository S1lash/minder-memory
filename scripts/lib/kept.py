#!/usr/bin/env python3
"""The owner's files an older update text would lose, copied aside in the git folder.

The update text of a published release empties `.claude/skills` and checks the release's
skills out there. git gives back committed texts; a skill the owner never committed, one with
an open edit, or a file an ignore rule hides would be gone. `set_aside` copies those files to
`<git folder>/minder/kept/<time>-<commit>/<path in the clone>` before that happens; `copies`
says where the newest copy of each path is. The commit in the name is the one the clone stood
at. The copies are the owner's: nothing here puts them back or removes them.
"""

from __future__ import annotations

import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.landing import DISCOVERY, Git, LandingError, Worktree, _files_under, _tree  # noqa: E402
from lib.manifest import DISCOVERY_REL, holds_maintainer_layer, is_build_artifact  # noqa: E402

__all__ = ["DISCOVERY_REL", "LandingError", "copies", "missing", "set_aside", "text_of"]


def _place(git: Git) -> Path:
    """This clone's own git folder; a linked worktree has one of its own."""
    folder = Path(git.out("rev-parse", "--git-dir").strip())
    return (folder if folder.is_absolute() else git.root / folder) / "minder" / "kept"


def text_of(git: Git, copy: Path, rel: str) -> str:
    """What git would record for the copy at the path it was made of."""
    if copy.is_symlink():
        return Worktree(git).link_blob(copy)
    return git.out("hash-object", "--path", rel, "--stdin", stdin=copy.read_bytes()).strip()


def set_aside(root: Path) -> Optional[Path]:
    """Copy every file whose text differs from what would be given back for it: the newest copy
    made at this commit, else the committed text. The folder of the copies, None when there is
    none to make. The maintainer's repository is not updated by such a text and keeps none."""
    git = Git(root)
    if holds_maintainer_layer(root):
        return None
    commit = git.run("rev-parse", "--verify", "--quiet", "HEAD", check=False).stdout.decode().strip()
    head = _tree(git, "HEAD") if commit else {}
    known = {rel: head[rel][1] for rel in head if rel.startswith(DISCOVERY)}
    known.update({rel: text_of(git, place / rel, rel) for rel, place in copies(root, commit).items()})
    # A link in place of the folder is one entry; what it leads to is not emptied.
    paths = [DISCOVERY_REL] if (root / DISCOVERY_REL).is_symlink() else \
        [p for p in _files_under(root, DISCOVERY_REL) if not is_build_artifact(p)
         and ((root / p).is_symlink() or (root / p).is_file())]
    disk = Worktree(git).read(paths)
    paths = [p for p in paths if disk[p] != known.get(p)]
    if not paths:
        return None
    place = _fresh_folder(_place(git), commit)
    for rel in paths:
        copy = place / rel
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / rel, copy, follow_symlinks=False)
    return place


def _fresh_folder(above: Path, commit: str) -> Path:
    """A folder no other run has, named by the time so that the names sort by age."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    above.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        place = above / "-".join([stamp, commit[:12] or "none", *([str(n)] if n > 1 else [])])
        try:
            place.mkdir()
            return place
        except FileExistsError:
            n += 1


def copies(root: Path, commit: Optional[str] = None) -> Dict[str, Path]:
    """Path in the clone → the newest folder that holds a copy of it, made at `commit` if given."""
    above = _place(Git(root))
    found: Dict[str, Path] = {}
    for place in sorted(above.iterdir(), key=_age, reverse=True) if above.is_dir() else []:
        if commit is None or commit and commit[:12] in place.name.split("-")[1:2]:
            for rel in sorted(_files_under(place, "")):
                found.setdefault(rel, place)
    return found


def missing(root: Path) -> Dict[Path, List[str]]:
    """Folder of copies → the paths in it that have nothing in their place in the clone."""
    found: Dict[Path, List[str]] = {}
    for rel, place in copies(root).items():
        if not os.path.lexists(root / rel):
            found.setdefault(place, []).append(rel)
    return found


def _age(place: Path) -> tuple:
    stamp, *rest = place.name.split("-")
    return stamp, int(rest[1]) if len(rest) > 1 and rest[1].isdigit() else 1

#!/usr/bin/env python3
"""Migration 039's question: would landing the installed release change anything here?

`lib.landing` answers it, file by file, and `retire_paths.py` for the documents whose text has a
new home. The installed release is the commit a running update pinned, else the last one of the
remote's branch with this clone's version. Where it cannot be read, the same run is asked for: it
fetches first. A release from before the move has nothing to finish and leaves the question open.

An owner's committed skill that the older update text removed is written back, which is all this
writes, also when that update is committed already; a skill of theirs that the release replaced is
named.

Exit codes: 0 complete · 1 something is left, or the answer has to wait; stdout says which.
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import retire_paths  # noqa: E402
from lib import kept, landing, manifest, ownership, retired_docs  # noqa: E402
from lib.portable import configure_std_streams  # noqa: E402

DEFAULT_REMOTE = "upstream"      # sync_engine.sh's own default


def leaving(root: Path) -> List[str]:
    """The retired engine documents that `retire_paths.py` would remove now."""
    listed = [p for p in retired_docs.retired_documents(root / landing.MANIFEST)
              if retired_docs.is_engine_document(p) and (root / p).is_file()]
    return retire_paths.retire(root, listed, dry_run=True)[0]


def _skill(path: str) -> str:
    return "/".join(path.split("/")[:3])


def _shipped(plan: landing.Plan, path: str, blob: str) -> bool:
    return landing.was_shipped(plan.releases, plan.worktree, path, blob)


def _updates_commit(plan: landing.Plan) -> Optional[str]:
    """The commit that brought this release here, when the update was committed before this ran:
    the clone's own newest one that changed the version, and that holds this migration."""
    git = plan.git
    commit = git.out("log", "-1", "--format=%H", "HEAD", "--", landing.VERSION_FILE).strip()
    here = f"scripts/migrations/{Path(__file__).name}"

    def holds(*question: str) -> bool:
        return git.run(*question, check=False).returncode == 0

    own = commit and holds("cat-file", "-e", f"{commit}^1^{{commit}}") \
        and not holds("merge-base", "--is-ancestor", commit, plan.commit)
    return commit if own and holds("cat-file", "-e", f"{commit}:{here}") else None


def committed_skills(plan: landing.Plan) -> List[str]:
    """Write back the owner's committed skills that the update took off the disk, in the text
    that stood there; name the ones whose name is the engine's now."""
    git = plan.git
    # The index has to hold it as well: `rm -rf` leaves it there, and a path that is out of the
    # index was removed by the owner (`git rm`), who does not want it back.
    lost = {p: entry[1] for p, entry in plan.head.items() if plan.index.get(p) == entry}
    replaced = [p for word, p in plan.notes if word == landing.REPLACED]
    said = _give_back(plan, git.out("rev-parse", "HEAD").strip(), lost, replaced)
    update = _updates_commit(plan)
    if update:
        before, after = landing._tree(git, f"{update}^1"), landing._tree(git, update)
        # What a later commit did to a path is the owner's word on it.
        since = {c.path for c in landing._changes(git, f"{update}..HEAD", "--", landing.DISCOVERY)}
        lost = {p: entry[1] for p, entry in before.items()
                if p not in after and p not in since and p not in plan.index}
        replaced = [] if plan.releases.cut else [
            p for p, entry in before.items() if p.startswith(landing.DISCOVERY) and p in plan.tree
            and entry != after.get(p) == plan.tree[p] and not _shipped(plan, p, entry[1])]
        said += _give_back(plan, git.out("rev-parse", f"{update}^1").strip(), lost, replaced)
    return said


def _give_back(plan: landing.Plan, commit: str, lost: Dict[str, str], replaced: List[str]
               ) -> List[str]:
    """`lost`: paths of `commit` with their text there, of which the owner's under the discovery
    folder that have nothing on the disk are written back."""
    lost = {p: blob for p, blob in lost.items() if p.startswith(landing.DISCOVERY)
            and p not in plan.tree and not landing.retires(plan.sections["retired"], p)}
    disk = plan.worktree.read(lost)
    gone = [p for p, blob in lost.items() if disk[p] is None and not _shipped(plan, p, blob)]
    replaced = [p for p in replaced if p.startswith(landing.DISCOVERY)]
    taken = {_skill(p) for p in replaced}
    back = [p for p in gone if _skill(p) not in taken]
    aside = kept.copies(plan.git.root, commit)
    landing.Work(plan.git.root).puts({p: lost[p] for p in back})
    for path in [p for p in back if p in aside]:
        (plan.git.root / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(aside[path] / path, plan.git.root / path, follow_symlinks=False)
    for batch in landing._batches([p for p in back if p not in aside]):
        plan.git.run("--literal-pathspecs", "restore", f"--source={commit}", "--worktree", "--",
                     *batch)
    return [f"Written back as it stood before the update, which had removed it: {name}. If git status "
            f"lists it: git add -- {shlex.quote(name)} && git commit -m 'my skill' -- {shlex.quote(name)}"
            for name in sorted({_skill(p) for p in back})] + [
        f"The engine owns the name {_skill(p)}; your committed text of it: "
        f"git show {shlex.quote(f'{commit}:{p}')}" for p in sorted({*replaced, *gone} - set(back))]


def set_aside(root: Path, plan: Optional[landing.Plan]) -> List[str]:
    """Where the copies are of the owner's files that no commit held."""
    said = [f"Set aside before the update, and not in their place; put each back where nothing of "
            f"the engine's is there: {place.as_posix()}: {', '.join(paths)}"
            for place, paths in kept.missing(root).items()]
    for path, place in kept.copies(root).items() if plan else ():
        # A folder of the release's stands where a link of the owner's did.
        folder = any(p.startswith(path + "/") for p in plan.tree)
        if (folder or path in plan.tree) and os.path.lexists(root / path):
            text = kept.text_of(plan.git, place / path, path)
            if text not in {plan.disk.get(path), *plan.releases.texts(path)}:
                said.append(f"The engine owns the name {_skill(path)}; your text of it is kept "
                            f"in {(place / path).as_posix()}")
    return said


def main() -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo-root", type=Path, required=True)
    root = parser.parse_args().repo_root.resolve()
    if manifest.holds_maintainer_layer(root):
        print("[migration 039] the authoring repository: no release is installed here")
        return 0
    remote, branch = ownership.sync_remote_and_branch(root)
    remote = remote or DEFAULT_REMOTE
    git, plan = landing.Git(root), None
    try:
        commit = landing.installed_here(git)
        if commit and git.run("cat-file", "-e", f"{commit}:{manifest.SKILLS_SOURCE_REL}",
                              check=False).returncode != 0:
            print("[migration 039] the installed release is from before the move; the update that "
                  "brings the move answers this")
            return 1
        plan = landing.Plan(root, commit, remote) if commit else None
    except (landing.LandingError, OSError):
        pass
    owners = [*(committed_skills(plan) if plan else ()), *set_aside(root, plan)]
    left = [*plan.pending(), *leaving(root)] if plan else []
    if plan and not left:
        print("\n".join(["[migration 039] this clone stands where its release does", *owners]))
        return 0
    said = f"{len(left)} file(s) here are not yet as this release has them, {left[0]} among them" \
        if left else "it cannot be told whether every engine file of this release is here"
    print("\n".join([
        f"[migration 039] {said}. The engine works as it is; one more run finishes the move.",
        "Change no routine before that run is committed: the new address of the prompts comes with it.",
        "Run this after the commit of this update, in this session:",
        f"  bash scripts/sync_engine.sh --remote {shlex.quote(remote)} --branch {shlex.quote(branch)}",
        "Then commit the engine files it names, with the command it prints, and let the links of "
        "this machine follow the committed files:",
        "  bash integrations/claude-code/install.sh --if-present", *owners,
        "Then run /minder:mem:save."]))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

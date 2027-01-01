"""A release that moves the engine's skills and prompts, and clones that stand before it.

The upstream ships 1.7.0 and 1.8.0 with everything at the old names, then 1.9.0, which brings
`integrations/skills/`, `integrations/scheduler/` and `dev/`, keeps every old name as a real file
with the same text, and retires the entry's mirror and one document whose content went to `dev/`. The clones stand at
1.8.0: `CLONED` shares the upstream's history, `TEMPLATE` shares none, `SHALLOW` has one commit.

`first_update` takes the steps of the update text that release 1.7.0 shipped. It walks the
manifest the clone had before the update, so a folder that manifest does not name never arrives.
"""

from __future__ import annotations

import atexit
import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from ._install_fixture import REPO, compact, git, write
from ._landing_fixture import (CLONED, MIRROR, MIRROR_ROW, SHALLOW, TEMPLATE, LandingCase, _commit,
                               _entry, manifest)

OLD_SKILLS, NEW_SKILLS = "integrations/claude-code/skills", "integrations/skills"
OLD_PROMPTS, NEW_PROMPTS = "integrations/claude-code/scheduler-prompts", "integrations/scheduler"
DISCOVERY = ".claude/skills"
SAVE, LINT = "minder-mem-save", "minder-mem-lint"
PROMPT = "lint-nightly.md"

RETIRED = "zettelkasten/_system/docs/CONVENTIONS.md"
RECORD, HOME = "dev/map.md", "dev/writing.md"
TOOL = "scripts/tool.sh"        # retired too, and no document: it needs no record

OLD_LISTED = ("integrations/claude-code/skills/", "integrations/claude-code/scheduler-prompts/",
              "zettelkasten/_system/docs/")
NEW_LISTED = (*OLD_LISTED, "integrations/skills/", "integrations/scheduler/", "dev/")

RUNNER = "scripts/run_migrations.py"
RETIRE = "scripts/retire_paths.py"


def record(*rows: str) -> str:
    """The record of retired documents, as `dev/map.md` holds it."""
    return "\n".join(["# Map", "", "## Retired engine documents", "",
                      "| retired path | home(s) |", "|---|---|", *rows, ""])


RECORDED = f"| {RETIRED} | `{HOME} → Rules` |"


def _content(up: Path, version: str, skills: Sequence[str], prompts: Sequence[str]) -> None:
    write(up, "integrations/VERSION", version + "\n")
    for name in (SAVE, LINT):
        for folder in (*skills, DISCOVERY):
            write(up, f"{folder}/{name}/SKILL.md", f"# {name}\n\n{version}\n")
    for folder in prompts:
        write(up, f"{folder}/{PROMPT}", f"# lint\n\n{version}\n")
    write(up, "docs/a.md", f"a, {version}\n")
    _entry(up, f"# Agents\n\n## Rules\n\n- rule of {version}\n\n## Paths\n\n- a path\n")


def _build(root: Path) -> None:
    up = root / "upstream"
    up.mkdir()
    git(up, "init", "-q", "-b", "main")
    shutil.copytree(REPO / "scripts", up / "scripts",
                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    write(up, ".engine-manifest.yml", manifest(MIRROR, *OLD_LISTED))
    write(up, ".gitignore", "__pycache__/\n*.local\n")
    write(up, RETIRED, "conventions\n")
    write(up, TOOL, "echo tool\n")
    write(up, "docs/b.md", "b\n")
    write(up, "zettelkasten/_system/docs/SYSTEM_CONFIG.md", "contract\n")
    # Every migration but the one that finishes the move is on record as applied.
    write(up, ".engine-migrations-applied", "".join(
        f"{p.name}\n" for p in sorted((REPO / "scripts/migrations").glob("*.sh"))
        if not p.name.startswith("039-")))
    for version in ("1.7.0", "1.8.0"):
        _content(up, version, [OLD_SKILLS], [OLD_PROMPTS])
        _commit(up, version)
    git(root, "clone", "-q", "-o", "upstream", str(up), str(root / CLONED))
    git(root, "clone", "-q", "-o", "upstream", "--depth", "1", up.as_uri(), str(root / SHALLOW))
    template = root / TEMPLATE
    shutil.copytree(up, template, ignore=shutil.ignore_patterns(".git"))
    git(template, "init", "-q", "-b", "main")
    _commit(template, "Initial commit")
    git(template, "remote", "add", "upstream", str(up))
    for name in (CLONED, SHALLOW, TEMPLATE):
        write(root / name, "zettelkasten/note.md", "my note\n")
        _commit(root / name, "my note")

    _content(up, "1.9.0", [OLD_SKILLS, NEW_SKILLS], [OLD_PROMPTS, NEW_PROMPTS])
    write(up, ".engine-manifest.yml", manifest(*NEW_LISTED, retired=(RETIRED, TOOL, MIRROR)))
    write(up, RECORD, record(RECORDED, MIRROR_ROW))
    write(up, HOME, "# Writing\n\n## Rules\n\nconventions, in their new place\n")
    (up / RETIRED).unlink()
    (up / TOOL).unlink()
    (up / MIRROR).unlink()
    _commit(up, "1.9.0")
    for name in ("upstream", CLONED, SHALLOW, TEMPLATE):
        compact(root / name)


_WORLD: List[Path] = []


def move_world() -> Path:
    if not _WORLD:
        root = Path(tempfile.mkdtemp(prefix="move-world-")).resolve()
        atexit.register(shutil.rmtree, str(root), ignore_errors=True)
        _build(root)
        _WORLD.append(root)
    return _WORLD[0]


class MoveCase(LandingCase):

    def setUp(self):
        holder = tempfile.TemporaryDirectory(prefix="move-")
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name).resolve()
        self.user = self.tmp / "user"
        self.user.mkdir()
        self.up = self.tmp / "upstream"
        shutil.copytree(move_world() / "upstream", self.up, symlinks=True)
        self.clone = self.make(self.kind)

    def make(self, kind: str) -> Path:
        clone = self.tmp / kind
        shutil.copytree(move_world() / kind, clone, symlinks=True)
        git(clone, "remote", "set-url", "upstream",
            self.up.as_uri() if kind == SHALLOW else str(self.up))
        return clone

    # -- running ----------------------------------------------------------- #

    def python(self, rel: str, *args: str, env: Optional[Dict[str, str]] = None
               ) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(self.clone / rel), *args], cwd=str(self.clone),
                              capture_output=True, text=True, encoding="utf-8",
                              env=self.env(**(env or {})))

    def retire(self) -> str:
        res = self.python(RETIRE)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res.stdout

    def migrate(self) -> subprocess.CompletedProcess:
        return self.python(RUNNER)

    def inventory(self, *args: str) -> dict:
        res = self.python(RUNNER, *args)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        try:
            return json.loads(res.stdout)
        except ValueError:
            self.fail(f"`{' '.join(args)}` printed something beside its JSON:\n{res.stdout}")

    def first_update(self, *, kept: Sequence[str] = (), migrate: bool = True) -> str:
        """The old update text, up to its commit. `kept` are the entries it leaves whole because
        the owner committed a change to one file in them. Returns what the last steps printed."""
        listed = re.search(r"^engine:\n((?:  - .+\n)+)", self.read(".engine-manifest.yml"),
                           re.MULTILINE).group(1)
        entries = [line[4:] for line in listed.splitlines()]
        git(self.clone, "fetch", "-q", "upstream", "main")
        git(self.clone, "checkout", "upstream/main", "--", "scripts/")
        self.inventory("--dry-run", "--json")
        for entry in entries:
            # An entry the release no longer has: that text says to leave the local copy.
            if entry in kept or not git(self.clone, "ls-tree", "upstream/main", "--",
                                        entry.rstrip("/")).stdout:
                continue
            if entry == DISCOVERY + "/":
                shutil.rmtree(self.clone / DISCOVERY)
            git(self.clone, "checkout", "upstream/main", "--", entry.rstrip("/"))
        said = self.retire()
        if migrate:
            res = self.migrate()
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            said += res.stdout + res.stderr
        return said

    def asked(self, said: str) -> List[str]:
        """The command a message asks to run, as a person or an agent would copy it."""
        found = re.search(r"bash scripts/sync_engine\.sh[^\n`»\"]*", said)
        self.assertIsNotNone(found, f"no `bash scripts/sync_engine.sh …` is asked for in:\n{said}")
        return shlex.split(re.split(r"[,;.](?:\s|$)|\s{2,}|\s(?:and|then)\s", found.group(0))[0])

    # -- the state on disk ------------------------------------------------- #

    def exists(self, rel: str) -> bool:
        return (self.clone / rel).exists()

    def tracked(self, rel: str) -> bool:
        return bool(git(self.clone, "ls-files", "--", rel).stdout.strip())

    def git_dir(self) -> Path:
        path = Path(git(self.clone, "rev-parse", "--git-dir").stdout.strip())
        return path if path.is_absolute() else self.clone / path

    def kept_copies(self) -> List[Path]:
        """Every file and link the engine set aside in the clone's git folder."""
        place = self.git_dir() / "minder/kept"
        return sorted(p for p in place.rglob("*") if p.is_symlink() or p.is_file()) \
            if place.is_dir() else []

    def ledger(self, name: str) -> Optional[str]:
        """The last outcome the ledger holds for a migration."""
        path = self.clone / ".engine-migrations.jsonl"
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] \
            if path.is_file() else []
        return next((r["outcome"] for r in reversed(rows) if r["name"] == name), None)


__all__ = ["CLONED", "DISCOVERY", "HOME", "LINT", "MIRROR", "MoveCase", "NEW_PROMPTS", "NEW_SKILLS",
           "OLD_LISTED", "OLD_PROMPTS", "OLD_SKILLS", "PROMPT", "RECORD", "RECORDED", "RETIRED",
           "SAVE", "SHALLOW", "TEMPLATE", "TOOL", "record"]

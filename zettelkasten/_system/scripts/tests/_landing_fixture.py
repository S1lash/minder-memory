"""Two releases of a tiny engine and the clones that update from one to the other.

The upstream ships an early release, `1.8.0` and `1.9.0`; the clones stand at 1.8.0.
`CLONED` shares its history, `TEMPLATE` was made from a template and shares none,
`SHALLOW` was cloned with a depth of one. The repositories are built once per process
and copied per test. Every process runs under a disposable home.
"""

from __future__ import annotations

import atexit
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Optional

from ._install_fixture import REPO, clean_env, compact, git, write

LANDING = "scripts/lib/landing.py"
SYNC = "scripts/sync_engine.sh"
NAMED = "docs/Обзор и план.md"
CLONED, TEMPLATE, SHALLOW = "cloned", "template", "shallow"
WORDS = ("new", "same", "update", "owner-changed", "collision", "resume", "unknown")

MIRROR = ".claude/CLAUDE.md"        # the entry's copy: every release up to 1.8.0 ships it
MIRROR_HEAD = "<!-- generated from AGENTS.md -->\n"
MIRROR_ROW = f"| {MIRROR} | `AGENTS.md` |"


def manifest(*extra: str, retired: tuple = ()) -> str:
    """A release names the mirror where it ships it, or among what it retires."""
    engine = [".engine-manifest.yml", "integrations/VERSION", "scripts/", "docs/", "AGENTS.md",
              ".claude/skills/", *extra]
    lines = ["version: 1", "engine:"] + [f"  - {e}" for e in engine]
    lines += ["template: []", "exclude: []"]
    lines += ["retired:"] + [f"  - {r}" for r in retired] if retired else ["retired: []"]
    return "\n".join(lines) + "\n"


def _entry(root: Path, text: str) -> None:
    """The entry as the releases up to 1.8.0 ship it."""
    write(root, "AGENTS.md", text)
    write(root, MIRROR, MIRROR_HEAD + text)


def _commit(root: Path, message: str) -> str:
    git(root, "add", "-A")
    git(root, "commit", "-qm", message)
    return git(root, "rev-parse", "HEAD").stdout.strip()


def _release_early(up: Path) -> None:
    shutil.copytree(REPO / "scripts", up / "scripts",
                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    write(up, ".engine-manifest.yml", manifest(MIRROR))
    write(up, "integrations/VERSION", "1.7.0\n")
    write(up, "docs/a.md", "a, early\n")
    write(up, "docs/b.md", "b\n")
    write(up, "docs/old.md", "old\n")
    write(up, NAMED, "early\n")
    write(up, ".claude/skills/minder-mem-alpha/SKILL.md", "alpha, early\n")
    write(up, ".claude/skills/minder-mem-gone/SKILL.md", "gone\n")
    _entry(up, "# Agents\n\nearly\n")
    # What the clones do not have to run again: every migration is on record as applied.
    write(up, ".engine-migrations-applied", "".join(
        f"{p.name}\n" for p in sorted((REPO / "scripts/migrations").glob("*.sh"))))


def _release_1_8_0(up: Path) -> None:
    write(up, "integrations/VERSION", "1.8.0\n")
    write(up, "docs/a.md", "a, 1.8.0\n")
    write(up, NAMED, "1.8.0\n")
    write(up, "scripts/helper.sh", "echo 1.8.0\n")
    write(up, ".claude/skills/minder-mem-alpha/SKILL.md", "alpha, 1.8.0\n")
    _entry(up, "# Agents\n\n1.8.0\n")


def _release_1_9_0(up: Path) -> None:
    write(up, "integrations/VERSION", "1.9.0\n")
    write(up, ".engine-manifest.yml", manifest("extra/", "dev/", retired=(
        MIRROR, "docs/old.md", ".claude/skills/minder-mem-gone")))
    write(up, "docs/a.md", "a, 1.9.0\n")
    write(up, "docs/new.md", "new\n")
    # A retired document goes only where the record names a home that is in the clone.
    write(up, "dev/map.md", "# Map\n\n## Retired engine documents\n\n"
                            "| retired path | home(s) |\n|---|---|\n"
                            "| docs/old.md | `docs/new.md` |\n" + MIRROR_ROW + "\n")
    write(up, "extra/listed-only-now.md", "extra\n")
    write(up, NAMED, "1.9.0\n")
    write(up, "scripts/helper.sh", "echo 1.9.0\n")
    write(up, ".claude/skills/minder-mem-alpha/SKILL.md", "alpha, 1.9.0\n")
    write(up, ".claude/skills/minder-mem-new/SKILL.md", "new skill\n")
    write(up, "AGENTS.md", "# Agents\n\n1.9.0\n")
    for rel in (MIRROR, "docs/old.md", ".claude/skills/minder-mem-gone/SKILL.md"):
        (up / rel).unlink()


_WORLD: List[Path] = []


def _world() -> Path:
    if _WORLD:
        return _WORLD[0]
    root = Path(tempfile.mkdtemp(prefix="landing-world-")).resolve()
    atexit.register(shutil.rmtree, str(root), ignore_errors=True)
    up = root / "upstream"
    up.mkdir()
    git(up, "init", "-q", "-b", "main")
    _release_early(up)
    _commit(up, "1.7.0")
    _release_1_8_0(up)
    _commit(up, "1.8.0")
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
    _release_1_9_0(up)
    _commit(up, "1.9.0")
    for name in ("upstream", CLONED, SHALLOW, TEMPLATE):
        compact(root / name)
    _WORLD.append(root)
    return root


def statuses(output: str) -> Dict[str, str]:
    """The answer per file, whether it is printed as JSON or as lines."""
    found: Dict[str, str] = {}

    def walk(value) -> None:
        if isinstance(value, dict):
            named = [value.get(k) for k in ("path", "file", "name")]
            word = [v for k, v in value.items() if isinstance(v, str) and v in WORDS]
            if word and any(isinstance(n, str) for n in named):
                found[next(n for n in named if isinstance(n, str))] = word[0]
                return
            for key, inner in value.items():
                if isinstance(inner, str) and inner in WORDS:
                    found[key] = inner
                elif key in WORDS and isinstance(inner, list):
                    found.update({p: key for p in inner if isinstance(p, str)})
                else:
                    walk(inner)
        elif isinstance(value, list):
            for inner in value:
                walk(inner)

    try:
        walk(json.loads(output))
        return found
    except ValueError:
        pass
    words = "|".join(sorted(WORDS, key=len, reverse=True))
    for line in output.splitlines():
        match = re.match(rf"^\W*({words})\b[\s:]+(.+?)\s*$", line) or None
        if match:
            found[match.group(2)] = match.group(1)
    return found


class LandingCase(unittest.TestCase):
    maxDiff = None
    kind = CLONED

    def setUp(self):
        holder = tempfile.TemporaryDirectory(prefix="landing-")
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name).resolve()
        self.user = self.tmp / "user"
        self.user.mkdir()
        self.up = self.tmp / "upstream"
        shutil.copytree(_world() / "upstream", self.up, symlinks=True)
        self.clone = self.make(self.kind)

    def make(self, kind: str) -> Path:
        clone = self.tmp / kind
        shutil.copytree(_world() / kind, clone, symlinks=True)
        git(clone, "remote", "set-url", "upstream",
            self.up.as_uri() if kind == SHALLOW else str(self.up))
        return clone

    # -- running ----------------------------------------------------------- #

    def env(self, **extra: str) -> Dict[str, str]:
        return clean_env(self.user, **extra)

    def landing(self, *args: str) -> subprocess.CompletedProcess:
        """The engine's own `landing.py`: the update puts `scripts/` in place first."""
        return subprocess.run([sys.executable, str(self.tool()), *args], cwd=str(self.clone),
                              capture_output=True, text=True, encoding="utf-8", env=self.env())

    def tool(self) -> Path:
        return self.clone / LANDING

    def plan(self, remote: str = "upstream", branch: str = "main") -> Dict[str, str]:
        res = self.landing("plan", "--remote", remote, "--branch", branch)
        self.planned = res.stdout
        found = statuses(res.stdout)
        self.assertTrue(found, f"no per-file answer (exit {res.returncode}): "
                               f"{(res.stdout + res.stderr)[-500:]}")
        return found

    def land(self, commit: str, *paths: str) -> subprocess.CompletedProcess:
        listed = write(self.tmp, "paths.txt", "".join(f"{p}\n" for p in paths))
        res = self.landing("land", "--commit", commit, "--paths-file", str(listed))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def sync(self, *args: str, env: Optional[Dict[str, str]] = None
             ) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", SYNC, *args], cwd=str(self.clone), capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              env=self.env(**(env or {})))

    def synced(self, *args: str, **kw) -> subprocess.CompletedProcess:
        res = self.sync(*args, **kw)
        self.assertEqual(res.returncode, 0, (res.stdout + res.stderr)[-3000:])
        return res

    # -- the state on disk ------------------------------------------------- #

    @property
    def release(self) -> str:
        return git(self.up, "rev-parse", "main").stdout.strip()

    def read(self, rel: str) -> str:
        return (self.clone / rel).read_text(encoding="utf-8")

    def commit(self, message: str = "mine") -> str:
        return _commit(self.clone, message)

    def publish(self, message: str = "next release") -> str:
        return _commit(self.up, message)

    def state(self) -> dict:
        """Everything a command that promises to write nothing must leave alone."""
        files = {}
        for base, dirs, names in os.walk(self.clone):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
            for name in names:
                path = Path(base) / name
                files[path.relative_to(self.clone).as_posix()] = \
                    os.readlink(path) if path.is_symlink() else path.read_bytes()
        return {"files": files, "index": git(self.clone, "ls-files", "-s").stdout,
                "head": git(self.clone, "rev-parse", "HEAD").stdout}

    def refs(self) -> dict:
        head = self.clone / ".git/FETCH_HEAD"
        return {"refs": git(self.clone, "for-each-ref").stdout,
                "fetched": head.read_bytes() if head.exists() else None}


__all__ = ["CLONED", "LANDING", "LandingCase", "MIRROR", "MIRROR_HEAD", "MIRROR_ROW", "NAMED",
           "SHALLOW", "SYNC", "TEMPLATE", "manifest", "statuses"]

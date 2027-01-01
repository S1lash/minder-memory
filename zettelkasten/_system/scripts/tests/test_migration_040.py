"""Migration `040-base-line-in-the-block.sh`, and the first update by an older text around it.

The text that runs an update is the one of the release before. It ends with the migrations, so
this one is the only way that update refreshes the machine. What it leaves is judged at every
moment an owner may stop: before the commit, after it, on a device that only pulls it, and when
the update is thrown away.
"""

from __future__ import annotations

import atexit
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List

from ._install_fixture import (BUILT, COMMANDS, HOT, INSTALL, LATE, REPO, SKILLS, _this_release,
                               clean_env, compact, git, make_clone, tree, wire_like_1_8_0, write)
from ._landing_fixture import MIRROR, MIRROR_ROW, manifest
from ._move_fixture import (DISCOVERY, NEW_PROMPTS, NEW_SKILLS, OLD_PROMPTS, OLD_SKILLS, PROMPT,
                            RETIRED, HOME as WRITING, RECORD as MAP, RECORDED, MoveCase, record)
from .test_installer_base_line import told

MIGRATION = "scripts/migrations/040-base-line-in-the-block.sh"
RUN = "scripts/install/run.sh"
MEM = "commands/minder/mem"

STUB = """#!/usr/bin/env bash
printf '%s\\n' "$PWD" "$@" > "$HOME/ran"
echo "[install] stub" >&2
exit {code}
"""


class Migration040Tests(unittest.TestCase):

    NAME = "040-base-line-in-the-block.sh"      # a literal: the coverage gate reads it here

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        tmp = Path(holder.name).resolve()
        self.user, self.root = tmp / "user", tmp / "repo"
        self.user.mkdir()
        self.script = write(self.root, f"scripts/migrations/{self.NAME}",
                            (REPO / "scripts/migrations" / self.NAME).read_bytes())

    def _run(self, code: int = None) -> subprocess.CompletedProcess:
        if code is not None:
            write(self.root, INSTALL, "exit 9      # an older release's, which must not run\n")
            write(self.root, RUN, STUB.format(code=code))
        return subprocess.run(["bash", str(self.script)], cwd=str(self.user), capture_output=True,
                              text=True, encoding="utf-8", env=clean_env(self.user))

    def test_it_is_a_heal(self):
        self.assertEqual(self.script.read_text(encoding="utf-8").splitlines()[1],
                         "# migration-kind: heal")

    def test_it_refreshes_a_home_that_is_wired_and_no_other(self):
        res = self._run(0)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual((self.user / "ran").read_text(encoding="utf-8").splitlines(),
                         [str(self.root), "apply", "--if-present"])

    def test_a_machine_that_is_not_this_clones_is_complete(self):
        self.assertEqual(self._run(3).returncode, 0)

    def test_any_other_failure_is_partial_with_the_command(self):
        for code in (1, 2, 64):
            with self.subTest(code):
                res = self._run(code)
                self.assertEqual(res.returncode, code)
                self.assertIn(f"bash {RUN} apply --if-present", res.stderr)

    def test_a_clone_without_the_installer_has_nothing_to_wire(self):
        self.assertEqual(self._run().returncode, 0)

    def test_the_real_installer_twice(self):
        root = make_clone(self.root.parent / "clone")
        self.script = root / MIGRATION
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(tree(self.user, everything=True), {}, "it wired a home nobody wired")
        home = self.user / ".claude"
        machine = type("Machine", (), {"home": home})
        wire_like_1_8_0(machine, root)
        for _ in range(2):
            res = self._run()
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertEqual(told(home, self.user), [f"{root}/zettelkasten"])
            self.assertFalse((home / MEM).exists())


ENTRIES = ("integrations/claude-code/", "integrations/VERSION", "integrations/obsidian/",
           "zettelkasten/_system/docs/", ".claude/agents/minder-mem-role.md")


def _build(root: Path) -> None:
    """An upstream of three releases, and clones that stand at the first two."""
    up = make_clone(root / "upstream")
    git(up, "reset", "-q", "HEAD~1")
    texts = {rel: git(up, "show", f"HEAD:{rel}").stdout for rel in (
        "integrations/claude-code/rules/minder-memory.md", "integrations/VERSION",
        f"{COMMANDS}/recap.md", f"{COMMANDS}/search.md")}
    shutil.rmtree(up / ".git")
    for name in LATE:
        shutil.rmtree(up / DISCOVERY / name)
    for rel, text in texts.items():
        write(up, rel, text)
    shutil.rmtree(up / "scripts")
    shutil.copytree(REPO / "scripts", up / "scripts",
                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    write(up, ".engine-manifest.yml", manifest(MIRROR, *ENTRIES))
    write(up, f"{OLD_PROMPTS}/{PROMPT}", "# lint\n")
    write(up, MIRROR, (up / "AGENTS.md").read_bytes())
    write(up, RETIRED, "conventions\n")
    write(up, ".engine-migrations-applied", "".join(
        f"{p.name}\n" for p in sorted((REPO / "scripts/migrations").glob("*.sh"))
        if not p.name.startswith(("039-", "040-"))))
    git(up, "init", "-q", "-b", "main")
    for version in ("1.7.0", "1.8.0"):
        write(up, "integrations/VERSION", version + "\n")
        git(up, "add", "-A")
        git(up, "commit", "-qm", version)
        clone = root / version
        git(root, "clone", "-q", "-o", "upstream", str(up), str(clone))
        write(clone, "zettelkasten/note.md", "my note\n")
        git(clone, "add", "-A")
        git(clone, "commit", "-qm", "my note")
    _this_release(up)
    for name in SKILLS:
        write(up, f"{NEW_SKILLS}/{name}/SKILL.md", (up / OLD_SKILLS / name / "SKILL.md").read_bytes())
    for name in LATE:
        write(up, f"{NEW_SKILLS}/{name}/SKILL.md", (up / DISCOVERY / name / "SKILL.md").read_bytes())
    write(up, f"{NEW_PROMPTS}/{PROMPT}", "# lint\n")
    write(up, MAP, record(RECORDED, MIRROR_ROW))
    write(up, WRITING, "# Writing\n\n## Rules\n\nconventions\n")
    (up / RETIRED).unlink()
    (up / MIRROR).unlink()
    write(up, ".engine-manifest.yml", manifest(
        *ENTRIES, "integrations/skills/", "integrations/scheduler/", "dev/",
        retired=(RETIRED, MIRROR, *(f"{COMMANDS}/{name}.md" for name in ("recap", "search")))))
    git(up, "add", "-A")
    git(up, "commit", "-qm", "1.9.0")
    for name in ("upstream", "1.7.0", "1.8.0"):
        compact(root / name)


_WORLD: List[Path] = []


def _world() -> Path:
    if not _WORLD:
        root = Path(tempfile.mkdtemp(prefix="crossing-world-")).resolve()
        atexit.register(shutil.rmtree, str(root), ignore_errors=True)
        _build(root)
        _WORLD.append(root)
    return _WORLD[0]


@unittest.skipIf(os.name == "nt", "the older wiring is built from links")
class FirstUpdateTests(MoveCase):
    """An owner who updates by an older text and stops wherever they like."""

    def setUp(self):
        holder = tempfile.TemporaryDirectory(prefix="crossing-")
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name).resolve()
        self.up = self.tmp / "upstream"
        shutil.copytree(_world() / "upstream", self.up, symlinks=True)

    def device(self, name: str, version: str) -> Dict[str, Path]:
        """A machine: a clone, and a home that release's installer wired to it."""
        clone, user = self.tmp / name / "clone", self.tmp / name / "user"
        shutil.copytree(_world() / version, clone, symlinks=True)
        git(clone, "remote", "set-url", "upstream", str(self.up))
        user.mkdir()
        self.home = user / ".claude"
        wire_like_1_8_0(self, clone)
        return {"clone": clone, "user": user, "home": self.home}

    def at(self, device: Dict[str, Path]) -> None:
        self.clone, self.user, self.home = device["clone"], device["user"], device["home"]

    def installs(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(self.clone / INSTALL), *args], cwd=str(self.tmp),
                              capture_output=True, text=True, encoding="utf-8",
                              env=clean_env(self.user))

    def assertWorks(self, *, waited: bool = True) -> None:
        """Everything the owner had before the update is there to be used."""
        for name in HOT:
            self.assertTrue((self.home / "minder-memory" / name).is_file(), name)
        for name in SKILLS:
            self.assertTrue((self.home / "skills" / name / "SKILL.md").is_file(), name)
        for command, skill in (("recap", LATE[0]), ("search", LATE[1])):
            there = (self.home / MEM / f"{command}.md").is_file()
            self.assertTrue(there if waited else (self.home / "skills" / skill / "SKILL.md").is_file(),
                            command)
        self.assertTrue((self.clone / OLD_PROMPTS / PROMPT).is_file(), "a saved schedule names it")
        self.assertTrue((self.home / "agents/minder-mem-role.md").is_file())
        self.assertEqual([p for p in self.home.rglob("*") if p.is_symlink() and not p.exists()], [])
        self.assertEqual(set(told(self.home, self.user)), {f"{self.clone}/zettelkasten"})
        self.assertNotIn("{{", (self.home / "minder-memory/minder-memory.md").read_text(
            encoding="utf-8"))

    def test_it_works_before_the_commit_after_it_and_on_a_device_that_pulls_it(self):
        for version in ("1.7.0", "1.8.0"):
            with self.subTest(version):
                other = self.device(f"other-{version}", version)
                mine = self.device(f"mine-{version}", version)
                # one owner's history on both devices
                git(other["clone"], "pull", "-q", "--no-rebase", str(mine["clone"]), "main")
                self.at(mine)
                self.assertWorks()
                self.first_update()
                self.assertEqual(self.ledger("040-base-line-in-the-block.sh"), "applied")
                self.assertFalse(self.exists(NEW_SKILLS), "the older text brought it after all")
                self.assertWorks()
                self.assertEqual(len(told(self.home, self.user)), 2, "the block has no base line")
                git(self.clone, "add", "-A")
                git(self.clone, "commit", "-qm", "the update")
                self.assertWorks()
                self.at(other)
                git(self.clone, "pull", "-q", "--no-rebase", str(mine["clone"]), "main")
                self.assertWorks()
                self.assertEqual(self.installs("check", "--if-present").returncode, 1,
                                 "nothing offers this device the refresh")
                for device in (other, mine):
                    self.at(device)
                    res = self.installs("--if-present")
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                    self.assertWorks(waited=False)
                    self.assertFalse((self.home / MEM).exists())
                    self.assertFalse((self.clone / BUILT).exists())
                    found = json.loads(self.installs("check", "--json").stdout)
                    self.assertEqual([row for row in found["runtimes"]["claude-code"]["rows"]
                                      if row["status"] not in ("ok", "waiting")], [])
                    # Its record in `dev/` has not arrived: the mirror waits, and it is said.
                    self.assertEqual(found["entry"]["state"], "tracked")

    def entry(self) -> str:
        """What Claude Code reads as this clone's entry; "" when a file above hides it."""
        if (self.clone / MIRROR).is_file():
            return self.read(MIRROR)
        return "" if (self.clone.parent / "CLAUDE.md").is_file() else self.read("AGENTS.md")

    def test_a_muted_machine_keeps_an_entry_all_the_way(self):
        """The one gap is a second machine that only pulls: until its next refresh."""
        other, mine = self.device("other", "1.8.0"), self.device("mine", "1.8.0")
        git(other["clone"], "pull", "-q", "--no-rebase", str(mine["clone"]), "main")
        rules = "Read this first."
        for device in (other, mine):
            write(device["clone"].parent, "CLAUDE.md", "above the clone\n")
        self.at(mine)
        self.assertIn(rules, self.entry())
        said = self.first_update()
        self.assertIn(rules, self.entry())
        self.delivered(mine, other, "the update")
        with self.subTest("the first update leaves the older entry to both"):
            for device in (mine, other):
                self.at(device)
                self.assertIn(rules, self.entry())
                self.assertWorks()
        self.at(mine)
        subprocess.run(self.asked(said), cwd=str(self.clone), env=clean_env(self.user), check=True,
                       capture_output=True)
        self.assertEqual(self.installs("--if-present").returncode, 0)
        with self.subTest("the second run, before its commit"):
            self.assertIn(rules, self.entry())
            self.assertFalse(self.tracked(MIRROR))
        self.delivered(mine, other, "the second run")
        with self.subTest("after it"):
            self.at(mine)
            self.assertIn(rules, self.entry())
            self.assertEqual(git(self.clone, "ls-tree", "HEAD", "--", MIRROR).stdout, "")
        self.at(other)
        with self.subTest("a machine that only pulls"):
            self.assertEqual(self.entry(), "")
            self.assertWorks()
            self.assertEqual(self.installs("check", "--if-present").returncode, 1)
        with self.subTest("after its next refresh"):
            self.assertEqual(self.installs("--if-present").returncode, 0)
            self.assertIn(rules, self.entry())
            self.assertEqual(git(self.clone, "status", "--porcelain").stdout, "")
            self.assertEqual(self.installs("check").returncode, 0)

    def delivered(self, mine: Dict[str, Path], other: Dict[str, Path], message: str) -> None:
        git(mine["clone"], "add", "-A")
        git(mine["clone"], "commit", "-qm", message)
        git(other["clone"], "pull", "-q", "--no-rebase", str(mine["clone"]), "main")

    def test_a_muted_machine_that_throws_the_update_away(self):
        self.at(self.device("mine", "1.8.0"))
        write(self.clone.parent, "CLAUDE.md", "above the clone\n")
        said = self.first_update()
        subprocess.run(self.asked(said), cwd=str(self.clone), env=clean_env(self.user), check=True,
                       capture_output=True)
        self.assertEqual(self.installs("--if-present").returncode, 0)
        self.assertFalse(self.tracked(MIRROR))
        self.assertIn("Read this first.", self.entry())
        git(self.clone, "add", "-A")
        git(self.clone, "stash", "-q")
        self.assertTrue(self.tracked(MIRROR))
        self.assertEqual(self.read(MIRROR), git(self.clone, "show", f"HEAD:{MIRROR}").stdout)
        self.assertWorks()

    def test_the_run_it_asks_for_moves_the_two_skills_to_their_place(self):
        self.at(self.device("mine", "1.8.0"))
        said = self.first_update(migrate=False)
        said += (lambda res: res.stdout + res.stderr)(self.migrate())
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "the update")
        subprocess.run(self.asked(said), cwd=str(self.clone), env=clean_env(self.user), check=True,
                       capture_output=True)
        self.assertEqual(self.installs("--if-present").returncode, 0)
        self.assertWorks(waited=False)
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "the second run")
        self.assertEqual(self.installs("--if-present").returncode, 0)
        self.assertWorks(waited=False)
        for name in LATE:
            self.assertEqual(os.path.realpath(self.home / "skills" / name),
                             os.path.realpath(self.clone / NEW_SKILLS / name))

    def test_thrown_away_it_leaves_no_dead_link(self):
        self.at(self.device("mine", "1.8.0"))
        self.first_update()
        git(self.clone, "add", "-A")
        git(self.clone, "stash", "-q")
        self.assertEqual(self.read("integrations/VERSION"), "1.8.0\n")
        self.assertWorks()
        self.assertTrue((self.clone / COMMANDS).is_dir())


if __name__ == "__main__":
    unittest.main()

"""The base line in the managed block, and the crossing from an installer that rendered files.

A session learns where the base is from one line. An older installer rendered it into a copy of
the rule, and rendered two commands beside it; nothing is rendered now. Every home crosses
without a moment in which a session is told no base or two different ones, and without losing
the commands before the skills of the same names are there.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from typing import List

from ._install_fixture import (BEGIN, BUILT, HOT, LATE, REPO, WIRED, InstallCase,
                               backups, clean_env, git, make_clone, on_machines, state_of, tree,
                               uncommitted, wire_like_1_8_0, write)

COPY = {"MINDER_MEMORY_INSTALL_MODE": "copy"}
BASE_LINE = re.compile(r"\*\*Minder Memory base:\*\* `([^`]*)`")
MEM = "commands/minder/mem"


def told(home: Path, user: Path) -> List[str]:
    """Each base a session that starts now is told: the block, and the files it imports."""
    text = (home / "CLAUDE.md").read_text(encoding="utf-8")
    texts = [text]
    for name in re.findall(r"^- @(\S.*)$", text, re.MULTILINE):
        path = Path(name.replace("~", str(user), 1) if name.startswith("~") else name)
        texts.append(path.read_text(encoding="utf-8") if path.is_file() else "")
    return [found.rstrip("/") for text in texts for found in BASE_LINE.findall(text)]


class BaseCase(InstallCase):

    def base(self, clone: Path = None) -> str:
        return f"{clone or self.clone}/zettelkasten"

    def assertCrossed(self, clone: Path = None) -> None:
        self.assertEqual(told(self.home, self.user), [self.base(clone)])
        self.assertFalse(os.path.lexists(self.home / MEM), "the commands are still there")
        self.assertFalse(((clone or self.clone) / BUILT).exists(), "built/ is still there")
        for name in LATE:
            self.assertTrue((self.home / "skills" / name / "SKILL.md").is_file(), name)


class BlockTests(BaseCase):

    def test_the_block_says_the_base_and_the_rule_is_a_plain_link(self):
        self.installed()
        data = state_of(WIRED, self.clone)
        listing = tree(self.home)
        self.assertEqual(listing.pop("CLAUDE.md"), ("file", data["claude_md"]))
        self.assertEqual(listing, data["entries"])
        self.assertFalse((self.clone / BUILT).exists())

    def test_print_shows_the_block(self):
        res = self.install("print")
        self.assertEqual(res.stdout, state_of(WIRED, self.clone)["claude_md"])

    def test_a_worktree_wired_on_request_names_its_own_base(self):
        tree_ = self.tmp / "worktree"
        git(self.clone, "worktree", "add", "-q", str(tree_), "-b", "trial")
        self.installed("--force-clone", clone=tree_)
        self.assertEqual(told(self.home, self.user), [self.base(tree_)])

    def test_check_says_the_base_the_home_is_wired_to(self):
        def said() -> object:
            return self.check()[1]["runtimes"]["claude-code"]["base"]
        self.assertIsNone(said())
        wire_like_1_8_0(self, self.clone)
        self.assertEqual(said(), self.base(), "read from the older rendered rule")
        self.installed()
        self.assertEqual(said(), self.base())
        other = make_clone(self.tmp / "other")
        code, payload = self.check(clone=other)
        self.assertEqual((code, payload["runtimes"]["claude-code"]["base"]), (3, self.base()))

    def test_copies_without_a_record_belong_to_the_base_they_name(self):
        """The block names it, and in a home of an older installer the rendered rule does."""
        other = make_clone(self.tmp / "other")
        for older in (True, False):
            with self.subTest(older=older):
                shutil.rmtree(self.home, ignore_errors=True)
                if older:
                    wire_like_1_8_0(self, other, copies=True)
                else:
                    self.installed(clone=other, env=COPY)
                    (self.home / "minder-memory/.wiring.json").unlink()
                before = tree(self.user, everything=True)
                self.assertSkipped(self.install(), before, str(other))
                self.installed("--if-present", clone=other, env=COPY)


class CommandsTests(BaseCase):
    """The commands go only when a commit holds both skills that take their place."""

    def older(self, *, copies: bool = False) -> dict:
        """A home an older installer wired, and this release not committed; what stands there."""
        wire_like_1_8_0(self, self.clone, copies=copies)
        uncommitted(self.clone)
        write(self.home, "commands/minder/other.md", "another tool's\n")
        (self.home / "commands/minder/linked").symlink_to(self.tmp)
        return self.commands()

    def commands(self) -> dict:
        return {**{k: v for k, v in tree(self.home).items() if k.startswith("commands")},
                **{f"built/{k}": v for k, v in tree(self.clone / BUILT).items()}}

    def modes(self):
        for copies in (False, True):
            with self.subTest(copies=copies):
                machine = InstallCase()
                machine.slot = f"mode-{copies}"
                machine.setUp()
                self.home, self.user, self.clone, self.tmp = (
                    machine.home, machine.user, machine.clone, machine.tmp)
                try:
                    yield copies, (COPY if copies else {})
                finally:
                    machine.doCleanups()

    def assertStayed(self, before: dict, env: dict) -> None:
        for _ in range(2):
            res = self.installed(env=env)
            self.assertEqual(self.commands(), before)
            self.assertIn(MEM, res.stdout, "nothing says that they wait")
            self.assertEqual(set(told(self.home, self.user)), {self.base()})
            code, payload = self.check()
            self.assertEqual((code, self.rows(payload)[MEM]), (0, "waiting"), payload)

    def test_they_stay_until_the_commit_and_go_after_it(self):
        for copies, env in self.modes():
            before = self.older(copies=copies)
            self.assertStayed(before, env)
            git(self.clone, "add", "-A")
            git(self.clone, "commit", "-qm", "the update")
            code, payload = self.check()
            self.assertEqual((code, self.rows(payload)[MEM]), (1, "stale"), payload)
            self.installed("--if-present", env=env)
            self.assertCrossed()
            self.assertEqual((self.home / "commands/minder/other.md").read_text(encoding="utf-8"),
                             "another tool's\n")
            self.assertTrue((self.home / "commands/minder/linked").is_symlink())
            self.assertEqual([p.name for p in backups(self.home)], ["CLAUDE.md.before-refresh"])
            self.assertEqual(self.check()[0], 0)

    def test_they_stay_while_the_commit_holds_one_of_the_two(self):
        for copies, env in self.modes():
            before = self.older(copies=copies)
            git(self.clone, "add", f".claude/skills/{LATE[0]}")
            git(self.clone, "commit", "-qm", "one of the two")
            self.assertStayed(before, env)

    def test_an_edited_copy_of_a_command_is_the_users(self):
        self.older(copies=True)
        mine = self.home / MEM / "recap.md"
        mine.write_text("my own recap\n", encoding="utf-8")
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "the update")
        self.installed(env=COPY)
        self.assertEqual(mine.read_text(encoding="utf-8"), "my own recap\n")

    def test_a_folder_of_the_users_at_that_name_is_left_alone(self):
        mine = write(self.home, f"{MEM}/recap.md", "mine\n")
        self.installed()
        self.assertEqual(mine.read_text(encoding="utf-8"), "mine\n")
        self.assertEqual(self.check()[0], 0)
        self.uninstalled()
        self.assertTrue(mine.is_file())

    def test_an_update_thrown_away_leaves_the_old_wiring_working(self):
        for copies, env in self.modes():
            before = self.older(copies=copies)
            self.installed(env=env)
            git(self.clone, "add", "-A")
            git(self.clone, "stash", "-q")
            self.assertEqual([p for p in self.home.rglob("*") if p.is_symlink() and not p.exists()], [])
            self.assertEqual(self.commands(), before)
            self.assertEqual(set(told(self.home, self.user)), {self.base()})
            self.assertNotIn("{{", (self.home / "minder-memory/minder-memory.md").read_text(
                encoding="utf-8"))

    def test_uninstall_takes_out_what_an_older_installer_rendered(self):
        for refreshed in (False, True):
            for copies, env in self.modes():
                self.older(copies=copies)
                if refreshed:
                    self.installed(env=env)
                self.uninstalled()
                self.assertFalse(os.path.lexists(self.home / MEM))
                self.assertFalse((self.clone / BUILT).exists())
                self.assertEqual({rel for rel, (kind, _) in tree(self.home).items()
                                  if kind != "dir"} - {"CLAUDE.md"},
                                 {"commands/minder/other.md", "commands/minder/linked"})

    def test_built_stays_while_another_known_home_reads_it(self):
        second = self.tmp / "second"
        env = {"CLAUDE_CONFIG_DIR": str(second)}
        for home in (self.home, second):
            wire_like_1_8_0(self, self.clone, home=home)
        self.installed(env=env)
        self.assertTrue((self.home / "minder-memory/minder-memory.md").is_file())
        self.assertTrue((self.home / MEM / "recap.md").is_file())
        self.installed()
        self.assertCrossed()


class KilledTests(BaseCase):
    """Whatever moment a run stops at, a session that starts then is told one base."""

    def steps(self, *args: str) -> int:
        self.installed(*args, env=self.fault("trace", name="count"))
        return len(self.mutations("count"))

    def test_the_crossing(self):
        wire_like_1_8_0(self, self.clone)
        count = self.steps()
        self.assertCrossed()

        def killed(machine: InstallCase, n: int) -> None:
            wire_like_1_8_0(machine, machine.clone)
            base = f"{machine.clone}/zettelkasten"
            machine.assertEqual(set(told(machine.home, machine.user)), {base})
            res = machine.install(env=machine.fault("kill", at=n))
            machine.assertNotEqual(res.returncode, 0)
            machine.assertEqual(set(told(machine.home, machine.user)), {base})
            for command, skill in (("recap", LATE[0]), ("search", LATE[1])):
                machine.assertTrue((machine.home / MEM / f"{command}.md").is_file()
                                   or (machine.home / "skills" / skill / "SKILL.md").is_file(),
                                   f"neither the command nor the skill {command} is there")
            machine.assertEqual([p for p in machine.home.rglob("*")
                                 if p.is_symlink() and not p.exists()], [])
            machine.installed()
            machine.assertEqual(told(machine.home, machine.user), [base])
            machine.assertFalse((machine.clone / BUILT).exists())
            machine.assertFalse(os.path.lexists(machine.home / MEM))

        on_machines(count, killed)

    def test_a_take_over(self):
        """Both ways round: from a clone that rendered its base, and from one that did not."""
        for older in (True, False):
            with self.subTest(older=older):
                def prepare(machine: InstallCase) -> Path:
                    first = make_clone(machine.tmp / "first")
                    if older:
                        wire_like_1_8_0(machine, first)
                    else:
                        machine.installed(clone=first)
                    return first

                shutil.rmtree(self.home, ignore_errors=True)
                shutil.rmtree(self.tmp / "first", ignore_errors=True)
                prepare(self)
                (self.tmp / "count.log").unlink(missing_ok=True)
                count = self.steps("--take-over")
                self.assertEqual(told(self.home, self.user), [self.base()])
                self.assertEqual([p for p in self.home.rglob("CLAUDE.md.before-refresh")
                                  if BASE_LINE.search(p.read_text(encoding="utf-8")) and older], [],
                                 "the backup is not the file that stood there")

                def killed(machine: InstallCase, n: int) -> None:
                    first = prepare(machine)
                    machine.install("--take-over", env=machine.fault("kill", at=n))
                    bases = set(told(machine.home, machine.user))
                    machine.assertEqual(len(bases), 1, bases)
                    machine.assertLessEqual(bases, {f"{c}/zettelkasten"
                                                    for c in (first, machine.clone)})
                    machine.installed("--take-over")
                    machine.assertEqual(told(machine.home, machine.user),
                                        [f"{machine.clone}/zettelkasten"])

                on_machines(count, killed, every=2)


PRINCIPLE = """\
---
id: {id}
title: The title of {id}
type: axiom
domain: identity
statement: >
  The statement of {id}.
priority_tier: 1
framing: positive
scope: {scope}
applies_to: [{consumers}]
binding: hard
core: true
confidence: proven
status: active
created: 2026-04-01
last_reviewed: 2026-04-15
---

Body.
"""


class PrintCoreTests(BaseCase):
    """`print --core`: the core as text, for a reader without a wired home."""

    def setUp(self):
        super().setUp()
        engine = "zettelkasten/_system/scripts"
        for path in sorted((REPO / engine).glob("*.py")):
            write(self.clone, f"{engine}/{path.name}", path.read_bytes())
        for number, scope, consumers in ((1, "shared", "claude-code"), (2, "sensitive", "claude-code"),
                                         (3, "sensitive", "life-advice")):
            name = f"axiom-identity-00{number}"
            write(self.clone, f"zettelkasten/0_constitution/axiom/identity/00{number}.md",
                  PRINCIPLE.format(id=name, scope=scope, consumers=consumers))
        write(self.clone, "zettelkasten/_system/docs/advisory-baseline.md",
              "<!-- for whoever edits\nthis -->\n# advisory-baseline.md\n")
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "a base with principles")

    def core(self, *args: str, **kw) -> subprocess.CompletedProcess:
        return self.install("print", "--core", *args, **kw)

    def test_the_base_line_then_the_five_files_in_order(self):
        res = self.core()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue(res.stdout.startswith(f"**Minder Memory base:** `{self.base()}/`\n"),
                        res.stdout[:200])
        places = [res.stdout.find(text) for text in (
            "# Rule", *(f"# {name}" for name in HOT[1:4]), "axiom-identity-001")]
        self.assertNotIn(-1, places)
        self.assertEqual(places, sorted(places))

    def test_without_a_runtime_it_is_the_text_codex_gets(self):
        text = self.core().stdout
        self.assertEqual(self.core("--runtime", "codex").stdout, text)
        self.assertIn("axiom-identity-002", text)
        self.assertNotIn("axiom-identity-003", text)
        self.assertNotIn("<!--", text)
        self.assertNotIn("for whoever edits", text)
        whole = self.core("--runtime", "claude-code").stdout
        self.assertIn("axiom-identity-002", whole)
        self.assertNotIn("axiom-identity-003", whole)

    def test_it_writes_nothing_and_needs_no_home(self):
        before = tree(self.clone)
        gone = self.tmp / "nowhere"
        res = subprocess.run(["bash", str(self.clone / "integrations/claude-code/install.sh"),
                              "print", "--core"], cwd=str(self.tmp), capture_output=True, text=True,
                             encoding="utf-8", env=clean_env(gone))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse(gone.exists())
        self.assertEqual(tree(self.clone), before)
        write(self.home, "CLAUDE.md", f"{BEGIN}\n{BEGIN}\n")
        self.assertEqual(self.core().returncode, 0, "a home that `apply` refuses stopped it")

    def test_an_environment_that_names_another_base_does_not_change_it(self):
        res = self.core(env={"MINDER_MEMORY_BASE": str(self.tmp / "other")})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("axiom-identity-001", res.stdout)

    def test_from_a_linked_worktree_it_names_the_main_checkout(self):
        worktree = self.tmp / "worktree"
        git(self.clone, "worktree", "add", "-q", str(worktree), "-b", "trial")
        write(self.clone, "zettelkasten/0_constitution/axiom/identity/004.md", PRINCIPLE.format(
            id="axiom-identity-004", scope="shared", consumers="claude-code"))
        res = self.core(clone=worktree)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(BASE_LINE.findall(res.stdout), [f"{self.base()}/"])
        self.assertIn("axiom-identity-004", res.stdout, "the principles are not those of the base")

    def test_the_clone_releases_are_published_from_may_print_it(self):
        write(self.clone, ".git/info/minder-release-clone", "")
        self.assertEqual(self.install("check").returncode, 3)
        self.assertEqual(self.core().returncode, 0)

    def test_an_unreadable_constitution_costs_its_part_only(self):
        write(self.clone, "zettelkasten/0_constitution/axiom/identity/001.md", "---\nid: x\n---\n")
        res = self.core()
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("constitution", res.stderr)
        self.assertIn("# advisory-baseline.md", res.stdout)
        self.assertNotIn("axiom-identity", res.stdout)

    def test_the_flags_go_together(self):
        for args in (["check", "--core"], ["print", "--runtime", "codex"],
                     ["print", "--core", "--runtime", "other"], ["print", "--core", "--json"]):
            with self.subTest(args):
                self.assertEqual(self.install(*args).returncode, 64)


class PlaceholderTests(unittest.TestCase):
    """Nothing renders a shipped file, so none may wait for it."""

    WORD = "{{MINDER_MEMORY_BASE}}"
    # The history and the reasons say the word; the installer looks for it in what an older one
    # left; the tests build that state.
    MAY = ("docs/CHANGELOG.md", "dev/decisions.md", "scripts/install/", "scripts/migrations/",
           "zettelkasten/_system/scripts/tests/")

    def found(self, root: Path, paths) -> List[str]:
        return [rel for rel in paths if not rel.startswith(self.MAY) and (root / rel).is_file()
                and self.WORD.encode() in (root / rel).read_bytes()]

    def test_no_shipped_file_holds_it(self):
        sys.path.insert(0, str(REPO / "scripts"))
        from lib import manifest  # noqa: PLC0415
        paths = manifest.shipped_files(REPO, manifest.load_manifest(REPO)).paths
        self.assertGreater(len(paths), 100)
        self.assertEqual(self.found(REPO, paths), [])

    def test_the_search_sees_it_and_the_exceptions(self):
        root = InstallCase()
        root.setUp()
        self.addCleanup(root.doCleanups)
        write(root.tmp, "a.md", f"`{self.WORD}/x`\n")
        write(root.tmp, "docs/CHANGELOG.md", self.WORD)
        self.assertEqual(self.found(root.tmp, ["a.md", "docs/CHANGELOG.md"]), ["a.md"])


if __name__ == "__main__":
    unittest.main()

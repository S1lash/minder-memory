"""Migrations 031, 036 and 037 ask the installer whose machine it is.

3 from the installer means «nothing to do here»: said in the output, the migration
succeeds and the home stays as it was. 2 and 1 stay failures.
"""
# minder-memory-rebrand: keep-legacy-tokens — the blocks these homes hold are the OLD spelling on purpose.

from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

from ._install_fixture import (BEGIN, END, INSTALL, SKILLS, InstallCase, clean_env, git,
                               make_clone, tree, wire_like_1_8_0, write)

M031 = "scripts/migrations/031-minder-memory-harness-wiring.sh"
M036 = "scripts/migrations/036-hot-context-wiring.sh"
M037 = "scripts/migrations/037-converge-clones-and-backups.sh"
M040 = "scripts/migrations/040-base-line-in-the-block.sh"
ALL = (M031, M036, M037, M040)
LEGACY_BEGIN = "<!-- MINDER-ZTN BEGIN — managed by install.sh, do not edit by hand -->"
LEGACY_END = "<!-- MINDER-ZTN END -->"


class MigrationCase(InstallCase):

    def setUp(self):
        super().setUp()
        remotes = self.tmp / "remotes"
        for name in ("minder-ztn.git", "minder-memory.git"):
            git(self.tmp, "clone", "-q", "--bare", str(self.clone), str(remotes / name))
        git(self.clone, "remote", "add", "upstream", (remotes / "minder-ztn.git").as_uri())

    def migrate(self, rel: str, clone: Path = None, **env: str) -> subprocess.CompletedProcess:
        root = clone or self.clone
        return subprocess.run(["bash", str(root / rel)], cwd=str(root), capture_output=True,
                              text=True, encoding="utf-8", env=clean_env(self.user, **env))

    def legacy(self, clone: Path) -> None:
        """What the former name left in the home, pointing into `clone`."""
        text = self.text() if self.claude_md.is_file() else "# Mine\n"
        write(self.home, "CLAUDE.md",
              f"{text}{LEGACY_BEGIN}\n- @~/.claude/rules/ztn.md\n{LEGACY_END}\n")
        for rel, target in (("rules/ztn.md", "integrations/claude-code/built/rules/ztn.md"),
                            ("skills/ztn-process", "integrations/claude-code/skills/ztn-process")):
            (self.home / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.home / rel).symlink_to(clone / target)

    def assertLeftAlone(self, res: subprocess.CompletedProcess, before: dict, *said: str) -> None:
        output = res.stdout + res.stderr
        self.assertEqual(res.returncode, 0, output)
        self.assertEqual(tree(self.user, everything=True), before, "the home was touched")
        for word in said:
            self.assertIn(word, output)


class ForeignMachineTests(MigrationCase):

    def setUp(self):
        super().setUp()
        self.other = make_clone(self.tmp / "other")
        self.installed(clone=self.other)

    def test_each_leaves_the_machine_of_another_live_clone_alone(self):
        before = tree(self.user, everything=True)
        for rel in ALL:
            with self.subTest(rel):
                self.assertLeftAlone(self.migrate(rel), before, str(self.other))

    def test_031_leaves_the_former_names_there_too_and_does_its_repository_part(self):
        self.legacy(self.other)
        before = tree(self.user, everything=True)
        self.assertLeftAlone(self.migrate(M031), before, str(self.other))
        url = git(self.clone, "remote", "get-url", "upstream").stdout.strip()
        self.assertTrue(url.endswith("minder-memory.git"), url)


class FormerNameOwnerTests(MigrationCase):
    """A home wired only under the former name belongs to the clone those links name."""

    LINKS = ("rules/ztn.md", "skills/ztn-process")

    def setUp(self):
        super().setUp()
        self.other = make_clone(self.tmp / "other")
        write(self.other, "integrations/claude-code/skills/ztn-process/SKILL.md", "x\n")
        write(self.other, "integrations/claude-code/built/rules/ztn.md", "x\n")
        write(self.home, "CLAUDE.md", "# Mine\n")

    def test_another_live_clone_keeps_the_machine(self):
        for kept in (self.LINKS, self.LINKS[:1], self.LINKS[1:]):
            with self.subTest(kept):
                self.legacy(self.other)
                for rel in set(self.LINKS) - set(kept):
                    (self.home / rel).unlink()
                before = tree(self.user, everything=True)
                self.assertSkipped(self.install(), before, str(self.other))
                for rel in ALL:
                    self.assertLeftAlone(self.migrate(rel), before, str(self.other))
                for rel in kept:
                    (self.home / rel).unlink()
                write(self.home, "CLAUDE.md", "# Mine\n")

    def test_it_moves_on_request(self):
        self.legacy(self.other)
        self.installed("--take-over")
        self.assertWiredTo(self.clone)

    def test_a_users_own_link_under_such_a_name_names_no_owner(self):
        mine = write(self.tmp, "dotfiles/ztn.md", "my own rule\n")
        (self.home / "rules").mkdir()
        (self.home / "rules/ztn.md").symlink_to(mine)
        self.installed()
        self.assertWiredTo(self.clone)
        self.assertEqual((self.home / "rules/ztn.md").read_text(encoding="utf-8"), "my own rule\n")


class WorktreeTests(MigrationCase):

    def test_each_leaves_the_home_alone_in_a_linked_worktree(self):
        worktree = self.tmp / "worktree"
        git(self.clone, "worktree", "add", "-q", str(worktree), "-b", "trial")
        write(self.home, "CLAUDE.md", "# Mine\n")
        self.legacy(self.clone)
        before = tree(self.user, everything=True)
        for rel in ALL:
            with self.subTest(rel):
                self.assertLeftAlone(self.migrate(rel, worktree), before)


class OwnMachineTests(MigrationCase):

    def test_each_leaves_a_machine_that_is_nobodys(self):
        """No home, one that no installer has seen, and one the owner took us out of."""
        def seen():
            (self.user / ".codex").mkdir()
            write(self.home, "CLAUDE.md", f"# Mine\n\n```\n{BEGIN}\n{END}\n```\n")
            write(self.home, "skills/ztn-process/SKILL.md", "a copy an old uninstall left\n")

        def taken_out():
            self.installed()
            self.uninstalled()

        for name, prepare in (("no home", lambda: None), ("never wired", seen),
                              ("taken out", taken_out)):
            prepare()
            before = tree(self.user, everything=True)
            for rel in ALL:
                with self.subTest(name, migration=rel):
                    self.assertLeftAlone(self.migrate(rel), before)

    @unittest.skipIf(os.name == "nt", "the older wiring is built from links")
    def test_each_heals_a_machine_an_older_installer_wired(self):
        for copies in (False, True):
            for rel in ALL:
                with self.subTest(rel, copies=copies):
                    wire_like_1_8_0(self, self.clone, copies=copies)
                    res = self.migrate(rel)
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                    self.assertWiredTo(self.clone)
                    self.assertEqual(self.check()[0], 0)
                    shutil.rmtree(self.home)

    def older_copies(self, base: Path) -> None:
        """The oldest wiring where links were refused: copies in `rules/`, imported by the block."""
        write(self.home, "rules/minder-memory.md", f"# Rule\n\n**Minder Memory base:** `{base}/`\n")
        write(self.home, "CLAUDE.md", f"# Mine\n{BEGIN}\n- @~/.claude/rules/minder-memory.md\n{END}\n")

    def test_copies_in_rules_are_a_wired_machine_too_and_name_its_clone(self):
        other = make_clone(self.tmp / "other")
        self.older_copies(other / "zettelkasten")
        before = tree(self.user, everything=True)
        for rel in ALL:
            with self.subTest(rel):
                self.assertLeftAlone(self.migrate(rel), before, str(other))
        for rel in ALL:
            with self.subTest(rel, own=True):
                self.older_copies(self.clone / "zettelkasten")
                res = self.migrate(rel)
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertWiredTo(self.clone)
                shutil.rmtree(self.home)

    def test_031_knows_the_former_block_beside_copies(self):
        write(self.home, "CLAUDE.md", f"# Mine\n{LEGACY_BEGIN}\n- @~/.claude/rules/ztn.md\n{LEGACY_END}\n")
        write(self.home, "rules/ztn.md", "a copy\n")
        res = self.migrate(M031)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertWiredTo(self.clone)
        self.assertFalse((self.home / "rules/ztn.md").exists())

    def test_031_goes_on_where_only_codex_is_refused(self):
        self.legacy(self.clone)
        codex = self.user / ".codex"
        codex.mkdir()
        # Our block is in it, so this machine said yes to Codex; the link is what gets it refused.
        mine = f"# Mine\n{BEGIN}\nx\n{END}\n"
        (codex / "AGENTS.md").symlink_to(write(self.tmp, "dotfiles/AGENTS.md", mine))
        write(self.clone, ".agents/skills/minder-mem-recap/SKILL.md", "x\n")
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "skills for Codex")
        res = self.migrate(M031)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn(str(codex / "AGENTS.md"), res.stderr)
        self.assertWiredTo(self.clone)

    def test_031_replaces_the_former_names_of_its_own_clone(self):
        write(self.home, "CLAUDE.md", "# Mine\n")
        self.legacy(self.clone)
        res = self.migrate(M031)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertWiredTo(self.clone)
        self.assertNotIn("MINDER-ZTN", self.text())
        self.assertEqual(self.text().count(BEGIN), 1)
        self.assertFalse((self.home / "skills/ztn-process").is_symlink())

    def test_031_takes_the_machine_of_a_clone_that_is_gone(self):
        gone = self.tmp / "gone"
        write(self.home, "CLAUDE.md", "# Mine\n")
        self.legacy(gone)
        res = self.migrate(M031)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertWiredTo(self.clone)

    def test_the_home_of_claude_config_dir_is_the_one_wired(self):
        config = self.tmp / "config"
        for rel in ALL:
            with self.subTest(rel):
                shutil.rmtree(config, ignore_errors=True)
                wire_like_1_8_0(self, self.clone, home=config)
                res = self.migrate(rel, CLAUDE_CONFIG_DIR=str(config))
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertTrue((config / "skills" / SKILLS[0]).is_dir())
                self.assertFalse(self.home.exists(), "the default home was wired")

    def test_a_refusal_is_a_failure(self):
        write(self.home, "CLAUDE.md", f"text\n{BEGIN}\n")
        before = tree(self.user, everything=True)
        for rel in ALL:
            with self.subTest(rel):
                res = self.migrate(rel)
                self.assertNotEqual(res.returncode, 0, res.stdout)
                self.assertIn("scripts/install/run.sh" if rel != M031 else "install.sh", res.stderr)
                self.assertEqual(tree(self.user, everything=True), before)

    def test_a_failed_install_is_a_failure(self):
        for rel in ALL:
            with self.subTest(rel):
                wire_like_1_8_0(self, self.clone)
                res = self.migrate(rel, **self.fault("fail", on="CLAUDE.md"))
                self.assertNotEqual(res.returncode, 0, res.stdout)
                shutil.rmtree(self.home)


class OlderWrapperTests(MigrationCase):
    """An update that lands `scripts/` alone: `install.sh` is the older release's, deaf to flags."""

    def setUp(self):
        super().setUp()
        write(self.clone, INSTALL, "#!/usr/bin/env bash\ntouch \"$HOME/the-older-one-ran\"\n")

    def test_no_migration_starts_it(self):
        self.other = make_clone(self.tmp / "other")
        for owner in (self.other, None, self.clone):
            shutil.rmtree(self.user)
            self.user.mkdir()
            if owner:
                wire_like_1_8_0(self, owner)
            before = tree(self.user, everything=True)
            for rel in ALL:
                with self.subTest(rel, owner=owner):
                    if owner != self.clone:
                        self.assertLeftAlone(self.migrate(rel), before)
                        continue
                    self.assertEqual(self.migrate(rel).returncode, 0)
                    self.assertWiredTo(self.clone)
                    self.assertFalse((self.user / "the-older-one-ran").exists())


if __name__ == "__main__":
    unittest.main()

"""`install.sh` (apply): the wiring, its record, what it refuses and what it skips.

Every test runs the wrapper a person runs, against a clone and a home of
`_install_fixture.py`, and reads the result from the exit code, the output and the
disk: 0 done, 1 failed, 2 refused, 3 skipped, 64 usage.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import unicodedata
import unittest
from pathlib import Path

from ._install_fixture import (BEGIN, BUILT, CLI, HOT, INSTALL, LOCK, RECORD, RULE, SKILLS,
                               WIRED, InstallCase, backups, clean_env, git, make_clone, on_machines,
                               state_of, strings, tree, wire_like_1_8_0, write)


class GoldenWiringTests(InstallCase):
    """In the default home the wiring is, byte for byte, the one written down for it."""

    def assertGolden(self, *, extra: tuple = ()):
        data = state_of(WIRED, self.clone)
        listing = tree(self.home)
        self.assertEqual(listing.pop("CLAUDE.md"), ("file", data["claude_md"]))
        self.assertEqual({k: v for k, v in listing.items() if k not in extra}, data["entries"])
        self.assertFalse((self.clone / BUILT).exists(), "something was rendered")

    def test_a_fresh_home(self):
        self.wired()
        self.assertGolden()

    def test_the_record_is_the_one_new_file_and_a_second_run_changes_nothing(self):
        self.wired()
        before = tree(self.home, everything=True)
        self.assertEqual(set(before) - set(state_of(WIRED, self.clone)["entries"]) - {"CLAUDE.md"},
                         {RECORD})
        self.installed()
        self.assertEqual(tree(self.home, everything=True), before)
        self.assertEqual(git(self.clone, "status", "--porcelain").stdout, "")

    def test_a_home_wired_by_1_8_0_is_adopted(self):
        """The one thing kept aside is the older `CLAUDE.md`; the folders of commands stay."""
        wire_like_1_8_0(self, self.clone)
        self.installed()
        self.assertGolden(extra=("commands", "commands/minder"))
        self.assertEqual([p.name for p in backups(self.home)], ["CLAUDE.md.before-refresh"])
        self.assertEqual(self.record()["state"], "ok")


class RecordTests(InstallCase):

    def test_it_names_the_clone_the_mode_and_every_entry(self):
        self.wired()
        record = self.record()
        said = strings(record)
        self.assertEqual(record["state"], "ok")
        self.assertIn(str(self.clone), said)
        self.assertIn("link", said)
        for entry in [f"minder-memory/{n}" for n in HOT] + [f"skills/{n}" for n in SKILLS] + [
                "agents/minder-mem-role.md"]:
            self.assertTrue(any(s.replace(os.sep, "/").endswith(entry) for s in said),
                            f"{entry} is not in the record")

    def test_a_copied_entry_is_recorded_with_the_digest_of_what_was_written(self):
        self.wired(env={"MINDER_MEMORY_INSTALL_MODE": "copy"})
        written = (self.home / "minder-memory/minder-memory.md").read_bytes()
        digest = hashlib.sha256(written).hexdigest()
        self.assertTrue(any(digest in s for s in strings(self.record())),
                        "the record carries no sha256 of the copied rule")

    def test_a_displaced_file_is_recorded_with_its_backup_and_destination(self):
        write(self.home, "minder-memory/advisory-baseline.md", "mine\n")
        self.installed()
        moved = backups(self.home)
        self.assertEqual([p.read_text(encoding="utf-8") for p in moved], ["mine\n"])
        said = [s.replace(os.sep, "/") for s in strings(self.record())]
        backup = moved[0].relative_to(self.home).as_posix()
        self.assertTrue(any(s.endswith(backup) for s in said), f"no {backup} in {said}")
        self.assertTrue(any(s.endswith("minder-memory/advisory-baseline.md")
                            and ".minder-memory-backup" not in s for s in said))

    def test_an_interrupted_run_leaves_the_state_applying(self):
        res = self.install(env=self.fault("kill", on="CLAUDE.md"))
        self.assertNotEqual(res.returncode, 0, "the fault did not reach the installer")
        record = self.record()
        self.assertEqual(record["state"], "applying")
        self.assertIn(str(self.clone), strings(record))

    def test_the_record_is_the_first_thing_written_and_the_last(self):
        env = self.fault("trace")
        self.installed(env=env)
        named = [line for line in self.mutations()
                 if line.startswith("os.rename\t") and str(self.home) in line
                 and LOCK not in line]
        self.assertTrue(named, "no write into the home was seen")
        self.assertTrue(named[0].endswith(".wiring.json"), named[0])
        self.assertTrue(named[-1].endswith(".wiring.json"), named[-1])

    def test_an_unreadable_record_is_rebuilt_from_the_links(self):
        shapes = {"cut short": b'{"state": "ok", "clone": "/els', "not json": b"\xff\xfe\x00",
                  "empty": b"", "another shape": b"[]"}
        self.wired()
        for name, data in shapes.items():
            with self.subTest(name):
                own = write(self.home, "skills/own-skill/SKILL.md", "own\n")
                (self.home / RECORD).write_bytes(data)
                self.installed()
                self.assertWiredTo(self.clone)
                self.assertEqual(own.read_text(encoding="utf-8"), "own\n")
                self.assertEqual(self.record()["state"], "ok")

    def test_an_unreadable_record_over_a_live_foreign_wiring_is_still_foreign(self):
        """The links say whose the machine is when the record cannot."""
        other = make_clone(self.tmp / "other")
        self.wired(clone=other)
        (self.home / RECORD).write_text("{", encoding="utf-8")
        before = tree(self.user, everything=True)
        self.assertSkipped(self.install(), before, str(other), "--take-over")

    def test_nothing_is_deleted_on_the_word_of_an_unreadable_record(self):
        """A copy whose digest nobody can confirm may be the user's edit."""
        self.wired(env={"MINDER_MEMORY_INSTALL_MODE": "copy"})
        self.assertEqual(self.record()["state"], "ok")
        write(self.home, "minder-memory/advisory-baseline.md", "edited by hand\n")
        (self.home / RECORD).write_text("{", encoding="utf-8")
        self.installed(env={"MINDER_MEMORY_INSTALL_MODE": "copy"})
        kept = [p.read_text(encoding="utf-8") for p in backups(self.home)]
        self.assertIn("edited by hand\n", kept)


class WhichHomeTests(InstallCase):

    def assertImportsFrom(self, home: Path, prefix: str) -> None:
        text = (home / "CLAUDE.md").read_text(encoding="utf-8")
        for name in HOT:
            self.assertIn(f"- @{prefix}/minder-memory/{name}\n", text)

    def test_claude_config_dir_is_a_home(self):
        config = self.tmp / "config dir"
        self.installed(env={"CLAUDE_CONFIG_DIR": str(config)})
        self.assertWiredTo(self.clone, config)
        self.assertImportsFrom(config, str(config))
        self.assertFalse(self.home.exists(), "the default home was written too")

    def test_claude_home_wins_over_claude_config_dir(self):
        first, second = self.tmp / "first", self.tmp / "second"
        self.installed(env={"CLAUDE_HOME": str(first), "CLAUDE_CONFIG_DIR": str(second)})
        self.assertWiredTo(self.clone, first)
        self.assertImportsFrom(first, str(first))
        self.assertFalse(second.exists())

    def test_an_empty_variable_is_no_home(self):
        self.installed(env={"CLAUDE_HOME": "", "CLAUDE_CONFIG_DIR": ""})
        self.assertImportsFrom(self.home, "~/.claude")

    def test_the_default_home_named_in_full_keeps_the_short_imports(self):
        self.installed(env={"CLAUDE_CONFIG_DIR": str(self.home)})
        self.assertImportsFrom(self.home, "~/.claude")

    def test_two_homes_of_one_clone_are_each_wired(self):
        second = self.tmp / "second"
        self.installed()
        self.installed(env={"CLAUDE_CONFIG_DIR": str(second)})
        self.installed()
        self.assertWiredTo(self.clone)
        self.assertWiredTo(self.clone, second)


@unittest.skipIf(os.name == "nt", "these names cannot exist on Windows")
class ClonePathTests(unittest.TestCase):

    def test_the_base_line_is_the_real_path_whatever_it_holds(self):
        for folder in ("R&D a|b", "a\\1", "две базы", "it's $HOME"):
            with self.subTest(folder):
                machine = InstallCase()
                machine.clone_name = folder
                machine.setUp()
                try:
                    machine.installed()
                    self.assertIn(f"\n**Minder Memory base:** `{machine.clone}/zettelkasten/`\n",
                                  machine.text())
                    self.assertEqual(machine.check()[0], 0)
                finally:
                    machine.doCleanups()


class UsageAndLockTests(InstallCase):

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(self.clone / CLI), *args], cwd=str(self.tmp),
                              capture_output=True, text=True, encoding="utf-8",
                              env=clean_env(self.user))

    def test_the_core_does_not_write_without_the_lock(self):
        for verb in ("apply", "uninstall"):
            with self.subTest(verb):
                res = self.cli(verb)
                self.assertEqual(res.returncode, 64, res.stdout + res.stderr)
                self.assertEqual(tree(self.user, everything=True), {})

    def test_the_core_checks_without_the_lock(self):
        self.wired()
        res = self.cli("check", "--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(json.loads(res.stdout)["status"], "ok")

    def test_an_unknown_word_or_flag_is_usage(self):
        for args in (["repair"], ["apply", "--fast"]):
            with self.subTest(args):
                res = self.install(*args)
                self.assertEqual(res.returncode, 64, res.stdout + res.stderr)
                self.assertEqual(tree(self.user, everything=True), {})

    def test_apply_is_the_default_verb(self):
        self.installed("apply")
        spelled = tree(self.home)
        self.installed()
        self.assertEqual(tree(self.home), spelled)

    def test_print_writes_nothing(self):
        res = self.install("print")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn(BEGIN, res.stdout)
        self.assertEqual(tree(self.user, everything=True), {})

    def test_the_lock_is_gone_after_every_ending(self):
        write(self.home, "CLAUDE.md", f"text\n{BEGIN}\n")
        self.assertEqual(self.install().returncode, 2)
        self.assertFalse((self.home / LOCK).exists(), "after a refusal")
        self.claude_md.unlink()
        self.assertEqual(self.install(env=self.fault("fail", on="CLAUDE.md")).returncode, 1)
        self.assertFalse((self.home / LOCK).exists(), "after a failure")
        self.installed()
        self.assertFalse((self.home / LOCK).exists(), "after success")

    def test_the_process_that_holds_the_lock_is_the_one_that_writes(self):
        """Killing the named owner stops the writes, so an installer that waited —
        an older one included — never works beside a survivor."""
        env = self.fault("pause", on="CLAUDE.md", name="pause")
        first = subprocess.Popen(["bash", str(self.clone / INSTALL)], cwd=str(self.tmp),
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 env=clean_env(self.user, **env))
        pid_file = self.tmp / "pause.log.pid"
        try:
            deadline = time.time() + 15
            while not pid_file.exists() and first.poll() is None and time.time() < deadline:
                time.sleep(0.02)
            self.assertTrue(pid_file.exists(), "the writer never reached CLAUDE.md")
            time.sleep(0.05)
            writer = int(pid_file.read_text(encoding="utf-8"))
            owner = (self.home / LOCK / "owner").read_text(encoding="utf-8").split()[0]
            self.assertEqual(int(owner), writer, "the lock names another process than the writer")
            older = subprocess.run(
                ["bash", "-c", '. "$1"; minder_lock_acquire "$2"', "older",
                 str(self.clone / "scripts/lib/install_lock.sh"), str(self.home / LOCK)],
                env=clean_env(self.user), capture_output=True)
            self.assertNotEqual(older.returncode, 0, "an older installer got in beside the writer")
            os.kill(writer, signal.SIGKILL)
            first.wait(timeout=10)
        finally:
            (self.tmp / "pause.log.go").touch()
            if first.poll() is None:
                first.kill()
                first.wait()
        self.installed()
        self.assertWiredTo(self.clone)


class IfPresentTests(InstallCase):
    """`--if-present` refreshes a home that is wired to this clone, and wires no other."""

    def assertLeftAlone(self, **kw) -> None:
        before = tree(self.user, everything=True)
        for verb in ((), ("check",)):
            self.assertSkipped(self.install(*verb, "--if-present", **kw), before)

    def test_a_home_nobody_wired_is_left_alone(self):
        tool = write(self.tmp, "bin/claude", "#!/bin/sh\nexit 0\n")
        tool.chmod(0o755)
        path = f"{tool.parent}{os.pathsep}{clean_env(self.user)['PATH']}"
        with self.subTest("no Claude Code on the machine"):
            self.assertLeftAlone()
        with self.subTest("the command and no home yet"):
            self.assertLeftAlone(env={"PATH": path})
        write(self.home, "CLAUDE.md", "# Mine\n")
        with self.subTest("a home in use"):
            self.assertLeftAlone(env={"PATH": path})
        self.installed()
        self.assertWiredTo(self.clone)

    def test_a_home_the_user_unwired_is_left_alone(self):
        write(self.home, "CLAUDE.md", "# Mine\n")
        self.installed()
        self.uninstalled()
        self.assertLeftAlone()

    def test_a_home_wired_to_this_clone_is_refreshed(self):
        self.wired()
        (self.home / "skills/minder-mem-alpha").unlink()
        self.installed("--if-present")
        self.assertWiredTo(self.clone)

    def test_a_home_wired_by_1_8_0_is_refreshed(self):
        wire_like_1_8_0(self, self.clone)
        self.installed("--if-present")
        self.assertEqual(self.check()[0], 0)


class SpellingTests(InstallCase):
    """One folder reached under two spellings is one clone."""

    clone_name = "\u041c\u043e\u0439 clone"

    def test_the_case_and_the_unicode_form_of_the_path(self):
        others = {"case": self.clone.with_name(self.clone.name.upper()),
                  "form": self.clone.with_name(unicodedata.normalize("NFD", self.clone.name))}
        for what, other in others.items():
            with self.subTest(what):
                if not other.exists() or not os.path.samefile(other, self.clone):
                    self.skipTest("this file system tells the two spellings apart")
                self.assertNotEqual(str(other), str(self.clone))
                self.installed()
                for verb in (("check",), ()):
                    res = self.install(*verb, clone=other)
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.uninstalled(clone=other)
                self.assertFalse((self.home / "skills/minder-mem-alpha").exists())

    def test_two_folders_of_the_same_content_are_two_clones(self):
        self.installed()
        other = make_clone(self.tmp / "another")
        self.assertEqual(self.install(clone=other).returncode, 3)


class RefusalTests(InstallCase):
    """The plan is computed first; what it refuses leaves the whole home as it was."""

    def test_a_missing_source_is_refused(self):
        self.home.mkdir()
        (self.clone / "zettelkasten/_system/docs/communication-baseline.md").unlink()
        before = tree(self.user, everything=True)
        self.assertRefused(self.install(), before, "communication-baseline.md")

    def test_a_source_that_is_empty_or_a_link_is_a_source(self):
        view = self.clone / "zettelkasten/_system/views/constitution-core.md"
        view.write_text("", encoding="utf-8")
        real = write(self.tmp, "elsewhere/advisory.md", "kept elsewhere\n")
        doc = self.clone / "zettelkasten/_system/docs/advisory-baseline.md"
        doc.unlink()
        doc.symlink_to(real)
        self.installed()
        self.assertEqual((self.home / "minder-memory/advisory-baseline.md").read_text(
            encoding="utf-8"), "kept elsewhere\n")

    @unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0, "root writes anywhere")
    def test_a_home_that_cannot_be_written_is_refused(self):
        write(self.home, "CLAUDE.md", "mine\n")
        before = tree(self.user, everything=True)
        self.home.chmod(0o555)
        try:
            res = self.install()
        finally:
            self.home.chmod(0o755)
        self.assertRefused(res, before, str(self.home))

    @unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0, "root writes anywhere")
    def test_a_read_only_folder_that_is_not_ours_is_no_obstacle(self):
        write(self.home, "projects/a.txt", "x\n")
        (self.home / "projects").chmod(0o555)
        try:
            self.installed()
        finally:
            (self.home / "projects").chmod(0o755)
        self.assertWiredTo(self.clone)


class WhoseMachineTests(InstallCase):

    def setUp(self):
        super().setUp()
        self.other = make_clone(self.tmp / "other")

    def test_another_live_clone_keeps_the_machine(self):
        self.wired(clone=self.other)
        before = tree(self.user, everything=True)
        self.assertSkipped(self.install(), before, str(self.other), "--take-over")

    def test_ownership_without_a_record_is_read_from_the_links(self):
        wire_like_1_8_0(self, self.other)
        before = tree(self.user, everything=True)
        self.assertSkipped(self.install(), before, str(self.other), "--take-over")

    def test_take_over_moves_the_machine(self):
        self.wired(clone=self.other)
        self.installed("--take-over")
        self.assertWiredTo(self.clone)
        self.assertIn(str(self.clone), strings(self.record()))
        self.assertEqual(self.text().count(BEGIN), 1)
        self.assertEqual([path.name for path in backups(self.home)], ["CLAUDE.md.before-refresh"],
                         "the engine's own links are not the user's files")

    def test_a_clone_whose_folder_is_gone_is_replaced_and_named(self):
        for recorded in (True, False):
            with self.subTest(recorded=recorded):
                gone = make_clone(self.tmp / f"gone-{recorded}")
                self.installed("--take-over", clone=gone) if recorded else (
                    shutil.rmtree(self.home), wire_like_1_8_0(self, gone))
                shutil.rmtree(gone)
                res = self.installed()
                self.assertIn(str(gone), res.stdout + res.stderr)
                self.assertWiredTo(self.clone)

    def test_the_same_clone_by_another_spelling_is_the_same_clone(self):
        alias = self.tmp / "alias"
        alias.symlink_to(self.clone, target_is_directory=True)
        self.installed(clone=alias)
        self.installed()
        self.installed(clone=alias)
        self.assertWiredTo(self.clone)
        self.assertEqual(backups(self.home), [])


class WorktreeTests(InstallCase):

    def setUp(self):
        super().setUp()
        self.worktree = self.tmp / "worktree"
        git(self.clone, "worktree", "add", "-q", str(self.worktree), "-b", "trial")

    def test_a_linked_worktree_is_skipped(self):
        self.assertSkipped(self.install(clone=self.worktree), {}, "--force-clone")

    def test_a_linked_worktree_is_wired_on_request(self):
        self.installed("--force-clone", clone=self.worktree)
        self.assertWiredTo(self.worktree)

    def test_the_main_checkout_of_a_repository_with_worktrees_is_wired(self):
        self.wired()
        self.assertWiredTo(self.clone)

    def test_a_clone_whose_git_folder_lives_elsewhere_is_not_a_worktree(self):
        """`.git` is a file there too: a submodule, or `--separate-git-dir`."""
        apart = self.tmp / "apart"
        git(self.tmp, "clone", "-q", "--separate-git-dir", str(self.tmp / "apart.git"),
            str(self.clone), str(apart))
        self.installed(clone=apart)
        self.assertWiredTo(apart)

    def test_a_folder_without_git_is_wired(self):
        unpacked = make_clone(self.tmp / "unpacked")
        shutil.rmtree(unpacked / ".git")
        self.installed(clone=unpacked)
        self.assertWiredTo(unpacked)


class OwnersFilesTests(InstallCase):

    def test_a_file_or_folder_at_one_of_our_names_goes_to_the_backup(self):
        write(self.home, "minder-memory/advisory-baseline.md", "my file\n")
        write(self.home, "skills/minder-mem-alpha/SKILL.md", "my skill\n")
        write(self.home, "skills/minder-mem-alpha/notes/n.md", "my note\n")
        res = self.installed()
        self.assertWiredTo(self.clone)
        self.assertEqual(sorted(p.read_text(encoding="utf-8") for p in backups(self.home)),
                         ["my file\n", "my note\n", "my skill\n"])
        self.assertIn("advisory-baseline.md", res.stdout + res.stderr)

    def test_what_stands_beside_ours_is_not_touched(self):
        own = {"skills/own/SKILL.md": "s\n", "commands/minder/other/x.md": "c\n",
               "agents/own.md": "a\n", "rules/own.md": "r\n", "minder-memory/own.md": "m\n"}
        for rel, text in own.items():
            write(self.home, rel, text)
        self.installed()
        for rel, text in own.items():
            self.assertEqual((self.home / rel).read_text(encoding="utf-8"), text)
        self.assertEqual(backups(self.home), [])

    def test_a_shared_folder_that_is_a_link_is_written_through(self):
        for name in ("skills", "agents", "commands"):
            target = self.tmp / "dotfiles" / name
            write(target, "own/keep.md", "keep\n")
            self.home.mkdir(exist_ok=True)
            (self.home / name).symlink_to(target, target_is_directory=True)
        self.installed()
        for name in ("skills", "agents", "commands"):
            self.assertTrue((self.home / name).is_symlink(), f"{name} was replaced")
            self.assertTrue((self.home / name / "own/keep.md").is_file())
        self.assertWiredTo(self.clone)


class CopyModeTests(InstallCase):

    FORCED = {"MINDER_MEMORY_INSTALL_MODE": "copy"}

    def assertCopied(self):
        links = [rel for rel, (kind, _) in tree(self.home).items() if kind == "link"]
        self.assertEqual(links, [])
        for name in HOT:
            self.assertTrue((self.home / "minder-memory" / name).is_file(), name)
        for name in SKILLS:
            self.assertTrue((self.home / "skills" / name / "SKILL.md").is_file(), name)

    def test_a_system_that_refuses_links_gets_copies(self):
        for kind in ("no-links", "no-folder-links"):
            with self.subTest(kind):
                shutil.rmtree(self.home, ignore_errors=True)
                self.installed(env=self.fault(kind))
                self.assertCopied()
                self.assertIn("copy", strings(self.record()))

    def test_another_error_is_an_error_not_copy_mode(self):
        res = self.install(env=self.fault("no-space-for-links"))
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertFalse((self.home / "skills/minder-mem-alpha/SKILL.md").exists())
        self.installed()
        self.assertWiredTo(self.clone)

    def test_copies_can_be_asked_for_and_are_stable(self):
        self.wired(env=self.FORCED)
        self.assertCopied()
        before = tree(self.home, everything=True)
        self.installed(env=self.FORCED)
        self.assertEqual(tree(self.home, everything=True), before)

    def test_a_copy_we_wrote_is_refreshed_without_a_backup(self):
        self.wired(env=self.FORCED)
        write(self.clone, "integrations/claude-code/skills/minder-mem-alpha/SKILL.md", "new\n")
        self.installed(env=self.FORCED)
        self.assertCopied()
        self.assertEqual((self.home / "skills/minder-mem-alpha/SKILL.md").read_text(
            encoding="utf-8"), "new\n")
        self.assertEqual(backups(self.home), [])

    def test_a_file_the_source_dropped_leaves_the_copied_folder(self):
        extra = "integrations/claude-code/skills/minder-mem-alpha/extra.md"
        write(self.clone, extra, "x\n")
        self.installed(env=self.FORCED)
        self.assertTrue((self.home / "skills/minder-mem-alpha/extra.md").is_file())
        (self.clone / extra).unlink()
        self.installed(env=self.FORCED)
        self.assertCopied()
        self.assertFalse((self.home / "skills/minder-mem-alpha/extra.md").exists())

    def test_an_edited_copy_goes_to_the_backup_before_the_refresh(self):
        self.wired(env=self.FORCED)
        self.assertCopied()
        write(self.home, "skills/minder-mem-beta/SKILL.md", "edited by hand\n")
        write(self.home, "minder-memory/advisory-baseline.md", "edited too\n")
        self.installed(env=self.FORCED)
        self.assertCopied()
        self.assertEqual((self.home / "minder-memory/advisory-baseline.md").read_text(
            encoding="utf-8"), "# advisory-baseline.md\n")
        kept = [p.read_text(encoding="utf-8") for p in backups(self.home)]
        self.assertIn("edited by hand\n", kept)
        self.assertIn("edited too\n", kept)

    def test_an_older_released_text_the_owner_put_back_is_theirs(self):
        rel, skill = "zettelkasten/_system/docs/advisory-baseline.md", "minder-mem-beta"
        source = f"integrations/claude-code/skills/{skill}/SKILL.md"
        older = {name: (self.clone / name).read_text(encoding="utf-8") for name in (rel, source)}
        for name, text in older.items():
            write(self.clone, name, text + "newer\n")
        git(self.clone, "commit", "-qam", "the next release")
        places = {rel: "minder-memory/advisory-baseline.md", source: f"skills/{skill}/SKILL.md"}
        self.installed(env=self.FORCED)
        for name, place in places.items():
            write(self.home, place, older[name])
        self.installed(env=self.FORCED)
        kept = [p.read_text(encoding="utf-8") for p in backups(self.home)]
        for name, place in places.items():
            self.assertIn(older[name], kept)
            self.assertEqual((self.home / place).read_text(encoding="utf-8"), older[name] + "newer\n")
        self.uninstalled()
        for name, place in places.items():
            self.assertEqual((self.home / place).read_text(encoding="utf-8"), older[name])

    def test_links_become_copies_and_copies_become_links(self):
        self.wired()
        linked = tree(self.home)
        self.installed(env=self.FORCED)
        self.assertCopied()
        self.installed(env={"MINDER_MEMORY_INSTALL_MODE": "link"})
        self.assertEqual(tree(self.home), linked)
        self.assertEqual(backups(self.home), [])


class OlderCopiesTests(InstallCase):
    """Copies an installer without a record left hold a text some release shipped: they are ours."""

    COPY = {"MINDER_MEMORY_INSTALL_MODE": "copy"}
    DOC, SKILL = "zettelkasten/_system/docs/advisory-baseline.md", "minder-mem-alpha"

    def setUp(self):
        super().setUp()
        wire_like_1_8_0(self, self.clone, copies=True)
        for rel in (self.DOC, f"integrations/claude-code/skills/{self.SKILL}/SKILL.md",
                    RULE, ".claude/agents/minder-mem-role.md"):
            write(self.clone, rel, (self.clone / rel).read_text(encoding="utf-8") + "newer\n")
        git(self.clone, "commit", "-qam", "the next release")

    def test_they_are_refreshed_without_a_backup_and_go_at_uninstall(self):
        self.installed(env=self.COPY)
        self.assertEqual(self.check()[0], 0)
        self.assertEqual([p for p in backups(self.home) if not p.name.startswith("CLAUDE.md")], [])
        self.uninstalled()
        self.assertEqual({rel for rel, (kind, _) in tree(self.home).items() if kind != "dir"}
                         - {"CLAUDE.md"}, set())

    def test_a_refresh_stopped_half_way_still_knows_them(self):
        """The record is there by then, and it says that they are ours."""
        self.installed(env={**self.fault("trace", name="count"), **self.COPY})
        count = len(self.mutations("count"))

        def killed(machine: InstallCase, n: int) -> None:
            wire_like_1_8_0(machine, machine.clone, copies=True)
            write(machine.clone, self.DOC, "newer\n")
            machine.install(env={**machine.fault("kill", at=n), **self.COPY})
            machine.installed(env=self.COPY)
            machine.assertEqual([str(p) for p in backups(machine.home)
                                 if not p.name.startswith("CLAUDE.md")], [])

        on_machines(count, killed, every=3)

    def test_the_folder_named_for_us_goes_with_our_commands(self):
        """`commands` may have been there before us, and no older installer noted it: it stays."""
        for copies, take in ((True, self.installed), (False, self.installed), (True, self.uninstalled)):
            with self.subTest(copies=copies, take=take.__name__):
                shutil.rmtree(self.home)
                wire_like_1_8_0(self, self.clone, copies=copies)
                self.assertTrue(os.path.lexists(self.home / "commands/minder/mem"))
                take()
                self.assertEqual([rel for rel in tree(self.home) if rel.startswith("commands")],
                                 ["commands"])

    def test_commands_whose_sources_are_gone_are_known_by_their_history(self):
        self.assertFalse((self.clone / "integrations/claude-code/commands").exists())
        mine = write(self.home, "commands/minder/other.md", "mine\n")
        self.installed(env=self.COPY)
        self.assertFalse((self.home / "commands/minder/mem").exists())
        self.assertEqual(mine.read_text(encoding="utf-8"), "mine\n")

    def test_a_command_the_user_edited_stays_where_it_is(self):
        mine = write(self.home, "commands/minder/mem/recap.md", "my command\n")
        self.installed(env=self.COPY)
        self.assertEqual(mine.read_text(encoding="utf-8"), "my command\n")

    def test_one_the_user_edited_is_kept_and_comes_back(self):
        mine = self.home / "minder-memory/advisory-baseline.md"
        skill = self.home / "skills" / self.SKILL / "SKILL.md"
        for path in (mine, skill):
            path.write_text(path.read_text(encoding="utf-8") + "my line\n", encoding="utf-8")
        texts = [path.read_text(encoding="utf-8") for path in (mine, skill)]
        self.installed(env=self.COPY)
        kept = [p.read_text(encoding="utf-8") for p in backups(self.home)]
        for text in texts:
            self.assertIn(text, kept)
        self.uninstalled()
        self.assertEqual([path.read_text(encoding="utf-8") for path in (mine, skill)], texts)


class ConvergenceTests(InstallCase):
    """No rollback: whatever stopped a run, the same command finishes it.

    The kill is tried after every step; the other two walk the same steps by threes.
    """

    OWN = "# My rules\n\n- keep me\n"

    def prepare(self, machine: InstallCase) -> None:
        write(machine.home, "CLAUDE.md", self.OWN)
        write(machine.home, "minder-memory/advisory-baseline.md", "my file\n")
        write(machine.home, "skills/minder-mem-alpha/SKILL.md", "my skill\n")

    def steps(self, *args: str) -> int:
        """How many filesystem mutations this machine's install performs."""
        self.installed(*args, env=self.fault("trace", name="count"))
        count = len(self.mutations("count"))
        self.assertGreater(count, 10, "the installer's writes were not seen by the hook")
        return count

    def assertComplete(self, machine: InstallCase) -> None:
        machine.assertWiredTo(machine.clone)
        self.assertEqual(machine.record()["state"], "ok")
        self.assertEqual(machine.text().count(BEGIN), 1)
        self.assertTrue(machine.text().startswith(self.OWN), machine.text()[:80])
        found = [p.read_text(encoding="utf-8") for p in machine.home.rglob("*") if p.is_file()]
        for own in ("my file\n", "my skill\n"):
            self.assertIn(own, found, "a displaced file is lost")
        leftovers = [rel for rel in tree(machine.home) if ".tmp" in rel or rel.endswith(".block")]
        self.assertEqual(leftovers, [])

    def test_a_run_killed_after_any_step_is_finished_by_the_same_command(self):
        self.prepare(self)
        count = self.steps()

        def killed(machine: InstallCase, n: int) -> None:
            self.prepare(machine)
            res = machine.install(env=machine.fault("kill", at=n))
            self.assertNotEqual(res.returncode, 0)
            self.assertTrue(machine.text().startswith(self.OWN),
                            "the owner's text was not in CLAUDE.md at this moment")
            machine.installed()
            self.assertComplete(machine)

        on_machines(count, killed)

    def test_a_step_that_fails_ends_with_1_and_the_same_command_finishes(self):
        self.prepare(self)
        count = self.steps()

        def failed(machine: InstallCase, n: int) -> None:
            self.prepare(machine)
            res = machine.install(env=machine.fault("fail", at=n))
            said = res.stdout + res.stderr
            self.assertIn(res.returncode, (0, 1), said)
            self.assertNotIn("Traceback", said)
            if res.returncode == 0:
                self.assertComplete(machine)   # only a clean-up of our own may fail unnoticed
            self.assertTrue(machine.text().startswith(self.OWN))
            machine.installed()
            self.assertComplete(machine)

        on_machines(count, failed, every=3)

    def test_a_failure_names_what_was_done_and_what_was_not(self):
        self.prepare(self)
        res = self.install(env=self.fault("fail", on="CLAUDE.md"))
        said = res.stdout + res.stderr
        self.assertEqual(res.returncode, 1, said)
        self.assertIn("CLAUDE.md", said)
        self.assertIn("injected input/output error", said)
        self.assertEqual(self.text(), self.OWN)

    def test_an_interrupted_take_over_belongs_to_the_clone_that_began_it(self):
        other = make_clone(self.tmp / "other")
        self.installed(clone=other)
        count = self.steps("--take-over")

        def interrupted(machine: InstallCase, n: int) -> None:
            first = make_clone(machine.tmp / "first")
            machine.installed(clone=first)
            res = machine.install("--take-over", env=machine.fault("kill", at=n))
            self.assertNotEqual(res.returncode, 0)
            for name in HOT:
                self.assertTrue((machine.home / "minder-memory" / name).is_file(),
                                f"{name} was removed before its replacement was ready")
            record = machine.record()
            if record["state"] != "applying":
                return   # stopped before the first write or after the last one
            self.assertEqual(machine.install(clone=first).returncode, 3,
                             "the previous clone walked into an unfinished take-over")
            machine.installed()
            machine.assertWiredTo(machine.clone)
            self.assertEqual(machine.record()["state"], "ok")

        on_machines(count, interrupted, every=3)

    def test_the_previous_clone_can_take_an_unfinished_machine_back(self):
        other = make_clone(self.tmp / "other")
        self.installed(clone=other)
        res = self.install("--take-over", env=self.fault("kill", on="constitution-core.md"))
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(self.record()["state"], "applying")
        self.installed("--take-over", clone=other)
        self.assertWiredTo(other)


if __name__ == "__main__":
    unittest.main()

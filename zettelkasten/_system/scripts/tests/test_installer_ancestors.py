"""Files that keep Claude Code from reading the clone's `AGENTS.md`, and the per-device copy.

A `CLAUDE.md`, `.claude/CLAUDE.md` or `CLAUDE.local.md` in the clone's root or in any
folder above it mutes `AGENTS.md`; an `AGENTS.md` above only adds text. When something
mutes it, `apply` keeps a copy of the entry in `.claude/CLAUDE.md` (its other reasons, and
what git and the update make of it: `test_entry_copy.py`).
"""

from __future__ import annotations

import os
import shutil
import unittest

from ._install_fixture import ENTRY, RECORD, InstallCase, make_clone, tree, write

COPY_REL = ".claude/CLAUDE.md"


class AncestorCase(InstallCase):
    """The clone two folders below the machine's top: `<tmp>/host/team/clone`."""

    def setUp(self):
        super().setUp()
        self.host = self.tmp / "host"
        self.team = self.host / "team"
        self.team.mkdir(parents=True)
        shutil.move(str(self.clone), str(self.team / "clone"))
        self.clone = self.team / "clone"
        self.copy = self.clone / COPY_REL

    def entry(self):
        rc, payload = self.check()
        return rc, payload["entry"]["state"], {
            os.path.realpath(a["path"]): a["effect"] for a in payload["entry"]["ancestors"]}

    def assertCopy(self, entry: str = ENTRY) -> None:
        text = self.copy.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("<!--"), text[:60])
        self.assertTrue(text.endswith(entry), "the copy does not end with the entry's text")


class ScanTests(AncestorCase):

    def test_nothing_above_means_nothing_needed(self):
        self.installed()
        self.assertEqual(self.entry(), (0, "not needed", {}))
        self.assertFalse(self.copy.exists())

    def test_each_name_mutes_wherever_it_stands(self):
        places = [self.host / "CLAUDE.md", self.host / "CLAUDE.local.md",
                  self.team / ".claude/CLAUDE.md", self.clone / "CLAUDE.md",
                  self.clone / "CLAUDE.local.md"]
        for path in places:
            with self.subTest(path.relative_to(self.tmp).as_posix()):
                write(path.parent, path.name, "host rules\n")
                try:
                    res = self.installed()
                    self.assertIn(str(path), res.stdout + res.stderr)
                    rc, state, found = self.entry()
                    self.assertEqual((rc, state), (0, "present"))
                    self.assertEqual(found, {str(path): "mutes"})
                    self.assertCopy()
                    self.assertEqual(path.read_text(encoding="utf-8"), "host rules\n")
                finally:
                    path.unlink()

    def test_the_advice_fits_the_place(self):
        above = write(self.host, "CLAUDE.md", "host\n")
        said = self.installed()
        self.assertIn("AGENTS.md", said.stdout + said.stderr)
        self.assertNotIn("AGENTS.local.md", said.stdout + said.stderr)
        above.unlink()
        write(self.clone, "CLAUDE.local.md", "mine\n")
        said = self.installed()
        self.assertIn("AGENTS.local.md", said.stdout + said.stderr)

    def test_an_agents_file_above_only_adds(self):
        for rel in ("AGENTS.md", ".claude/AGENTS.md"):
            with self.subTest(rel):
                path = write(self.host, rel, "host\n")
                self.installed()
                self.assertEqual(self.entry(), (0, "not needed", {str(path): "adds"}))
                self.assertFalse(self.copy.exists())
                path.unlink()

    def test_the_user_file_of_the_home_does_not_count(self):
        """A clone under `~` has `~/.claude/CLAUDE.md` above it; that file is the user's own layer."""
        clone = make_clone(self.user / "work/clone")
        write(self.home, "CLAUDE.md", "# Mine\n")
        self.installed(clone=clone)
        rc, payload = self.check(clone=clone)
        self.assertEqual((rc, payload["entry"]["state"], payload["entry"]["ancestors"]),
                         (0, "not needed", []))
        self.assertFalse((clone / COPY_REL).exists())

    def test_it_counts_when_the_home_is_another_folder(self):
        clone = make_clone(self.user / "work/clone")
        path = write(self.home, "CLAUDE.md", "# Mine\n")
        env = {"CLAUDE_CONFIG_DIR": str(self.tmp / "config")}
        self.installed(clone=clone, env=env)
        _, payload = self.check(clone=clone, env=env)
        self.assertEqual([(os.path.realpath(a["path"]), a["effect"])
                          for a in payload["entry"]["ancestors"]], [(str(path), "mutes")])

    def test_a_folder_of_that_name_is_not_a_file(self):
        (self.host / "CLAUDE.md").mkdir()
        self.installed()
        self.assertEqual(self.entry(), (0, "not needed", {}))


class DeviceCopyTests(AncestorCase):

    def setUp(self):
        super().setUp()
        self.blocker = write(self.host, "CLAUDE.md", "host\n")

    def test_it_follows_the_entry(self):
        self.installed()
        self.installed()
        self.assertEqual(self.entry()[2], {str(self.blocker): "mutes"}, "it counted itself")
        self.assertCopy()
        write(self.clone, "AGENTS.md", ENTRY + "- Two.\n")
        self.assertEqual(self.check()[0], 1, "an outdated copy is a finding")
        self.installed()
        self.assertCopy(ENTRY + "- Two.\n")
        self.assertEqual(self.check()[0], 0)

    def interrupted(self, entry: str) -> None:
        """An install that is killed at the moment the copy would be replaced."""
        self.assertEqual(self.check()[0], 0)
        old = self.copy.read_bytes()
        write(self.clone, "AGENTS.md", entry)
        res = self.install(env=self.fault("kill", on="CLAUDE.md", name=f"kill-{len(entry)}"))
        self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.copy.read_bytes(), old)

    def test_an_interrupted_replacement_is_finished_by_the_next_run(self):
        self.installed()
        self.interrupted(ENTRY + "- Two.\n")
        self.assertEqual(self.check()[0], 1)
        with self.subTest("the same entry"):
            self.installed()
            self.assertCopy(ENTRY + "- Two.\n")
            self.assertEqual(self.entry()[:2], (0, "present"))
        with self.subTest("the entry moved on in between"):
            self.interrupted(ENTRY + "- Two, and three.\n")
            write(self.clone, "AGENTS.md", ENTRY + "- Four.\n")
            self.installed()
            self.assertCopy(ENTRY + "- Four.\n")

    def test_an_edit_made_after_an_interruption_is_the_owners(self):
        self.installed()
        self.interrupted(ENTRY + "- Two.\n")
        write(self.clone, COPY_REL, "my own instructions\n")
        self.installed()
        self.assertEqual(self.copy.read_text(encoding="utf-8"), "my own instructions\n")
        self.assertEqual(self.entry()[1], "owner file")

    def test_it_goes_when_the_blocker_goes(self):
        for recorded in (True, False):
            with self.subTest(recorded=recorded):
                write(self.host, "CLAUDE.md", "host\n")
                self.installed()
                self.assertCopy()
                self.blocker.unlink()
                if not recorded:
                    (self.home / RECORD).unlink()   # equality with a render is proof enough
                self.installed()
                self.assertFalse(self.copy.exists())
                self.assertEqual(self.entry()[1], "not needed")

    def test_a_missing_copy_is_a_finding(self):
        self.installed()
        self.copy.unlink()
        rc, state, _ = self.entry()
        self.assertEqual((rc, state), (1, "missing"))

    def test_an_edited_copy_is_reported_and_left(self):
        self.installed()
        edited = self.copy.read_text(encoding="utf-8") + "\n- mine\n"
        self.copy.write_text(edited, encoding="utf-8")
        write(self.clone, "AGENTS.md", ENTRY + "- Two.\n")
        for blocked in (True, False):
            with self.subTest(blocked=blocked):
                if not blocked:
                    self.blocker.unlink()
                res = self.installed()
                self.assertIn(COPY_REL, (res.stdout + res.stderr).replace(os.sep, "/"))
                self.assertEqual(self.copy.read_text(encoding="utf-8"), edited)
                self.assertEqual(self.entry()[1], "owner file")

    def test_the_users_own_file_there_is_left(self):
        write(self.clone, COPY_REL, "my own instructions\n")
        self.installed()
        self.assertEqual(self.copy.read_text(encoding="utf-8"), "my own instructions\n")
        self.assertEqual(self.entry()[1], "owner file")

    def test_a_clone_without_git_gets_the_copy(self):
        shutil.rmtree(self.clone / ".git")
        self.installed()
        self.assertCopy()

    def test_uninstall_takes_ours_and_leaves_an_edited_one(self):
        self.installed()
        self.assertCopy()
        edited = self.copy.read_text(encoding="utf-8") + "\n- mine\n"
        self.uninstalled()
        self.assertFalse(self.copy.exists())
        self.installed()
        self.copy.write_text(edited, encoding="utf-8")
        self.uninstalled()
        self.assertEqual(self.copy.read_text(encoding="utf-8"), edited)

    def test_check_does_not_write_it(self):
        self.installed()
        self.copy.unlink()
        before = tree(self.clone)
        self.check()
        self.assertEqual(tree(self.clone), before)


if __name__ == "__main__":
    unittest.main()

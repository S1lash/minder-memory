"""Links in the owner's home follow a moved skill once the clone's last commit holds it.

An update can be thrown away before its commit. A link made to a folder only the working tree has
would then point at nothing, so until the commit it leads to the old name, which every release has.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest

from ._former_names import FORMER_SKILL
from ._install_fixture import InstallCase, clean_env, git, write
from ._move_fixture import DISCOVERY, NEW_SKILLS, OLD_SKILLS, SAVE

ENTRY = f"skills/{SAVE}"
LATER = "minder-mem-later"
AGENT = ".claude/agents/minder-mem-role.md"


@unittest.skipIf(os.name == "nt", "a Windows home holds copies where links are refused")
class WiringTests(InstallCase):

    def setUp(self):
        super().setUp()
        for folder in (OLD_SKILLS, DISCOVERY):
            write(self.clone, f"{folder}/{SAVE}/SKILL.md", "save\n")
        self.commit("the release before the move")

    def commit(self, message: str) -> None:
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", message)

    def arrives(self) -> None:
        """The new folder as an update brings it: on disk, not committed."""
        for name in (SAVE, "minder-mem-alpha", "minder-mem-beta"):
            write(self.clone, f"{NEW_SKILLS}/{name}/SKILL.md", "save\n")

    def assertLinked(self, folder: str) -> None:
        link = self.home / ENTRY
        self.assertTrue((link / "SKILL.md").is_file(), "the skill does not load")
        self.assertEqual(os.path.realpath(link), os.path.realpath(self.clone / folder / SAVE))

    def test_the_old_place_before_the_move(self):
        self.installed()
        self.assertLinked(OLD_SKILLS)

    def test_the_new_place_once_a_commit_holds_it(self):
        self.arrives()
        self.commit("the move")
        self.installed()
        self.assertLinked(NEW_SKILLS)
        self.assertEqual(self.check()[0], 0)

    def test_the_old_place_while_the_new_one_is_not_committed(self):
        for staged in (False, True):
            with self.subTest(staged=staged):
                self.arrives()
                if staged:
                    git(self.clone, "add", "-A")
                self.installed()
                self.assertLinked(OLD_SKILLS)
                self.assertEqual(self.check()[0], 0, "nothing is wrong with that home")

    def test_an_update_thrown_away_leaves_no_dead_link(self):
        self.arrives()
        self.installed()
        shutil.rmtree(self.clone / NEW_SKILLS)
        self.assertEqual(git(self.clone, "status", "--porcelain").stdout, "")
        dead = [p for p in (self.home / "skills").iterdir() if not p.exists()]
        self.assertEqual(dead, [])
        self.assertLinked(OLD_SKILLS)

    def test_after_the_commit_check_names_the_link_and_the_next_run_moves_it(self):
        """The link to the older name works, so nothing is wrong; a run refreshes it."""
        self.installed()
        self.arrives()
        self.commit("the move")
        res = self.install("check")
        said = res.stdout + res.stderr
        self.assertEqual(res.returncode, 0, said)
        named = [line for line in said.splitlines() if ENTRY in line]
        self.assertTrue(named, said)
        self.assertIn("install.sh", " ".join(named))
        self.assertLinked(OLD_SKILLS)
        self.installed("--if-present")
        self.assertLinked(NEW_SKILLS)
        self.assertEqual(self.check()[0], 0)

    def test_a_skill_that_only_has_a_new_place(self):
        self.arrives()
        write(self.clone, f"{NEW_SKILLS}/minder-mem-later/SKILL.md", "later\n")
        self.commit("the move, and a skill born after it")
        self.installed()
        link = self.home / "skills/minder-mem-later"
        self.assertEqual((link / "SKILL.md").read_text(encoding="utf-8"), "later\n")

    # -- a skill the last commit holds nowhere --------------------------------- #

    def born(self) -> None:
        self.arrives()
        write(self.clone, f"{NEW_SKILLS}/{LATER}/SKILL.md", "later\n")

    def test_a_skill_no_commit_holds_waits_and_is_named(self):
        self.born()
        res = self.installed()
        self.assertFalse(os.path.lexists(self.home / "skills" / LATER), "it is linked already")
        said = [line for line in (res.stdout + res.stderr).splitlines() if LATER in line]
        self.assertTrue(said, "nothing says which skill waits")
        self.assertRegex(" ".join(said), "(?i)commit")
        self.assertLinked(OLD_SKILLS)

    def test_check_counts_it_as_waiting(self):
        self.born()
        self.installed()
        self.assertFalse(os.path.lexists(self.home / "skills" / LATER), "it is linked already")
        code, payload = self.check()
        self.assertEqual(code, 0, payload)
        self.assertNotIn(self.rows(payload).get(f"skills/{LATER}"), ("missing", "stale"))

    def test_thrown_away_it_leaves_no_dead_link(self):
        self.born()
        self.installed()
        shutil.rmtree(self.clone / NEW_SKILLS)
        self.assertEqual([p.name for p in (self.home / "skills").iterdir() if not p.exists()], [])

    def test_once_committed_it_is_missing_until_the_next_run_links_it(self):
        self.born()
        self.installed()
        self.commit("the move, and a skill born with it")
        code, payload = self.check()
        self.assertNotEqual(code, 0)
        self.assertEqual(self.rows(payload)[f"skills/{LATER}"], "missing")
        self.installed("--if-present")
        self.assertTrue((self.home / "skills" / LATER / "SKILL.md").is_file())
        self.assertEqual(self.check()[0], 0)

    def test_without_any_commit_to_go_back_to_everything_is_linked(self):
        self.born()
        shutil.rmtree(self.clone / ".git")
        self.installed()
        self.assertTrue((self.home / "skills" / LATER / "SKILL.md").is_file())

    def test_a_commit_that_knows_only_the_former_names_is_nothing_to_go_back_to(self):
        """There a link to the former name is dead already, whatever becomes of this update."""
        git(self.clone, "rm", "-rq", OLD_SKILLS, DISCOVERY)
        for folder in (OLD_SKILLS, DISCOVERY):
            write(self.clone, f"{folder}/{FORMER_SKILL}/SKILL.md", "save\n")
        self.commit("the release before the rename")
        for folder in (OLD_SKILLS, DISCOVERY):
            shutil.rmtree(self.clone / folder)      # the update retires them
        self.born()
        self.installed()
        for name in (SAVE, "minder-mem-alpha", LATER):
            self.assertTrue((self.home / "skills" / name / "SKILL.md").is_file(), name)
        self.assertEqual(self.check()[0], 0)

    # -- the agent, which an older update text does not bring -------------------- #

    def test_an_agent_that_has_not_landed_waits_and_the_next_run_links_it(self):
        text = (self.clone / AGENT).read_bytes()
        git(self.clone, "rm", "-q", AGENT)
        self.commit("the release before the agent")
        res = self.installed()
        entry = "agents/minder-mem-role.md"
        self.assertFalse(os.path.lexists(self.home / entry))
        self.assertIn(entry, res.stdout + res.stderr, "nothing says that it waits")
        self.assertLinked(OLD_SKILLS)
        code, payload = self.check()
        self.assertEqual(code, 0, payload)
        self.assertNotIn(self.rows(payload).get(entry), ("missing", "stale"))
        self.assertNotEqual(self.probes()["harness-paths"]["status"], "fail")
        write(self.clone, AGENT, text)
        self.commit("the agent")
        self.assertNotEqual(self.check()[0], 0)
        self.installed("--if-present")
        self.assertTrue((self.home / entry).is_file())
        self.assertEqual(self.check()[0], 0)

    # -- the post-update check between two commands ------------------------------ #

    def probes(self) -> dict:
        res = subprocess.run([sys.executable, str(self.clone / "scripts/check_update.py"),
                              "--repo-root", str(self.clone), "--json"], capture_output=True,
                             text=True, encoding="utf-8", env=clean_env(self.user))
        self.assertIn(res.returncode, (0, 1), res.stdout + res.stderr)
        return {p["probe"]: p for p in json.loads(res.stdout)["probes"]}

    def test_a_waiting_skill_fails_no_probe(self):
        self.born()
        self.installed()
        self.assertFalse(os.path.lexists(self.home / "skills" / LATER), "it is linked already")
        found = self.probes()["skill-count"]
        self.assertNotEqual(found["status"], "fail", found)

    def test_a_link_to_the_older_name_of_the_same_skill_counts(self):
        self.installed()
        self.arrives()
        self.commit("the move")
        found = self.probes()
        self.assertEqual(found["skill-count"]["status"], "ok", found["skill-count"])
        self.assertNotEqual(found["moved-paths"]["status"], "fail")
        self.assertIn("install", found["moved-paths"]["evidence"], "it does not say what to run")
        self.installed("--if-present")
        found = self.probes()
        self.assertEqual((found["skill-count"]["status"], found["moved-paths"]["status"]),
                         ("ok", "ok"))
        self.assertNotIn("install", found["moved-paths"]["evidence"])

    def test_an_older_name_without_its_skill_text_does_not_work(self):
        write(self.clone, f"{OLD_SKILLS}/{SAVE}/notes.md", "notes\n")
        self.commit("one more file beside it")
        self.installed()
        self.arrives()
        (self.clone / OLD_SKILLS / SAVE / "SKILL.md").unlink()
        self.commit("the move, and the older text gone")
        self.assertTrue((self.home / ENTRY).is_dir(), "the link still leads to a folder")
        self.assertNotEqual(self.check()[0], 0)
        found = self.probes()
        self.assertEqual(found["skill-count"]["status"], "fail", found["skill-count"])
        for link in (self.home / "skills").iterdir():
            if link.name != SAVE:
                link.unlink()       # the others do work, and may be said to
        self.assertNotIn("and work", self.probes()["moved-paths"]["evidence"])

    def test_a_link_to_another_skill_or_to_nothing_still_fails(self):
        self.arrives()
        self.commit("the move")
        self.installed()
        link = self.home / ENTRY
        for name, target in (("another skill", self.clone / OLD_SKILLS / "minder-mem-alpha"),
                             ("nothing", self.clone / OLD_SKILLS / "minder-mem-none")):
            with self.subTest(name):
                link.unlink()
                link.symlink_to(target)
                self.assertEqual(self.probes()["skill-count"]["status"], "fail")
        link.unlink()
        self.assertEqual(self.probes()["skill-count"]["status"], "fail", "no link at all")

    def test_an_edited_old_copy_does_not_win(self):
        self.arrives()
        write(self.clone, f"{OLD_SKILLS}/{SAVE}/SKILL.md", "my save\n")
        self.commit("the move, with an edit of mine at the old name")
        self.installed()
        self.assertLinked(NEW_SKILLS)

    def test_a_link_to_the_new_place_is_known_as_the_engines(self):
        self.arrives()
        self.commit("the move")
        self.installed()
        mine = write(self.tmp, "mine/SKILL.md", "mine\n").parent
        (self.home / "skills/mine").symlink_to(mine)
        self.uninstalled()
        self.assertFalse(os.path.lexists(self.home / ENTRY))
        self.assertTrue((self.home / "skills/mine/SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()

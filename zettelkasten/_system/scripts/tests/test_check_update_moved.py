"""The post-update check names an old copy whose text is not the one the engine runs.

After the move an edit at an old name changes nothing that runs, and nothing says so. The probe
says it at every update, with the reader that still opens the old name.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest

from ._install_fixture import InstallCase, clean_env, git, write
from ._move_fixture import DISCOVERY, NEW_PROMPTS, NEW_SKILLS, OLD_PROMPTS, OLD_SKILLS, PROMPT, SAVE

PROBE = "moved-paths"
OLD = f"{OLD_SKILLS}/{SAVE}/SKILL.md"


class MovedPathsProbeTests(InstallCase):

    def setUp(self):
        super().setUp()
        for folder in (OLD_SKILLS, NEW_SKILLS, DISCOVERY):
            write(self.clone, f"{folder}/{SAVE}/SKILL.md", "save\n")
        for folder in (OLD_PROMPTS, NEW_PROMPTS):
            write(self.clone, f"{folder}/{PROMPT}", "# lint\n")
        self.commit("the release after the move")

    def commit(self, message: str) -> None:
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", message)

    def probe(self) -> dict:
        res = subprocess.run([sys.executable, str(self.clone / "scripts/check_update.py"),
                              "--repo-root", str(self.clone), "--json"], capture_output=True,
                             text=True, encoding="utf-8",
                             env=clean_env(self.user, CLAUDE_HOME=str(self.home)))
        self.assertIn(res.returncode, (0, 1), res.stdout + res.stderr)
        found = [p for p in json.loads(res.stdout)["probes"] if p["probe"] == PROBE]
        self.assertEqual(len(found), 1, f"no probe `{PROBE}`")
        return found[0]

    def test_equal_copies_are_fine(self):
        self.assertEqual(self.probe()["status"], "ok")

    def test_an_edited_old_copy_is_named_each_time_and_never_fails_the_check(self):
        write(self.clone, OLD, "my save\n")
        for state in ("open", "committed"):
            with self.subTest(state):
                found = self.probe()
                self.assertEqual(found["status"], "warn")
                self.assertIn(f"{OLD_SKILLS}/{SAVE}", found["evidence"])
                self.assertIn(f"{NEW_SKILLS}/{SAVE}", found["evidence"])
                self.assertNotIn(PROMPT, found["evidence"], "that one is equal")
            if state == "open":
                self.commit("my own save")

    def test_an_edited_prompt_and_a_file_added_to_an_old_skill_count(self):
        write(self.clone, f"{OLD_PROMPTS}/{PROMPT}", "# my lint\n")
        write(self.clone, f"{OLD_SKILLS}/{SAVE}/extra.md", "mine\n")
        said = self.probe()
        self.assertEqual(said["status"], "warn")
        self.assertIn(f"{OLD_PROMPTS}/{PROMPT}", said["evidence"])
        self.assertIn(f"{OLD_SKILLS}/{SAVE}", said["evidence"])

    @unittest.skipIf(os.name == "nt", "needs links")
    def test_a_link_that_still_leads_to_the_old_copy_is_named_beside_it(self):
        write(self.clone, OLD, "my save\n")
        self.commit("my own save")
        self.assertNotIn(str(self.home / "skills"), self.probe()["evidence"])
        (self.home / "skills").mkdir(parents=True)
        link = self.home / "skills" / SAVE
        link.symlink_to(self.clone / OLD_SKILLS / SAVE)
        self.assertIn(str(link), self.probe()["evidence"])

    def test_a_clone_from_before_the_move_has_nothing_to_compare(self):
        shutil.rmtree(self.clone / NEW_SKILLS)
        shutil.rmtree(self.clone / NEW_PROMPTS)
        write(self.clone, OLD, "my save\n")
        self.commit("before the move")
        self.assertIn(self.probe()["status"], ("ok", "skip"))

    def test_line_endings_are_no_difference(self):
        write(self.clone, OLD, "save\r\n")
        self.assertEqual(self.probe()["status"], "ok")


if __name__ == "__main__":
    unittest.main()

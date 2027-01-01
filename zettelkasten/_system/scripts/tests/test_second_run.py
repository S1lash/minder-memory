"""The run after a first update: it brings what the older text could not, and only that.

A folder the owner had changed one file in stayed whole at the release before, so its other files
are old texts nobody chose. The run refreshes those, keeps the owner's, and stops at a file of
the owner's that stands where the release brings one.
"""

from __future__ import annotations

import json
import unittest

from ._install_fixture import git, write
from ._move_fixture import (HOME, LINT, NEW_PROMPTS, NEW_SKILLS, OLD_SKILLS, PROMPT, RETIRED,
                            SAVE, SHALLOW, TEMPLATE, MoveCase)

EDITED, BESIDE = f"{OLD_SKILLS}/{SAVE}/SKILL.md", f"{OLD_SKILLS}/{LINT}/SKILL.md"
ARRIVES = f"{NEW_SKILLS}/{SAVE}/SKILL.md"


class SecondRunTests(MoveCase):

    def updated(self, **kw) -> None:
        self.first_update(**kw)
        self.commit("engine 1.9.0")

    def differing(self) -> list:
        """The engine files that are not as the release has them."""
        git(self.clone, "fetch", "-q", "upstream", "main")
        listed = git(self.clone, "diff", "--name-only", "upstream/main", "--", ".",
                     ":(exclude)zettelkasten/note.md", ":(exclude).engine-migrations*")
        return listed.stdout.splitlines()

    def test_it_ends_where_a_fresh_copy_of_the_release_stands(self):
        for kind in (self.kind, TEMPLATE, SHALLOW):
            with self.subTest(clone=kind):
                if kind != self.kind:
                    self.clone = self.make(kind)
                self.updated()
                self.assertIn(ARRIVES, self.differing())
                self.synced()
                self.assertEqual(self.differing(), [])
                before = self.state()
                self.synced()
                self.assertEqual(self.state(), before, "a third run has nothing to do")

    def test_untouched_files_of_a_folder_that_stayed_whole_are_refreshed(self):
        for kind in (self.kind, TEMPLATE):
            with self.subTest(clone=kind):
                if kind != self.kind:
                    self.clone = self.make(kind)
                write(self.clone, EDITED, "my save\n")
                self.commit("my own save")
                self.updated(kept=(OLD_SKILLS + "/",))
                self.assertIn("1.8.0", self.read(BESIDE))
                res = self.synced()
                self.assertIn("1.9.0", self.read(BESIDE))
                self.assertEqual(self.read(EDITED), "my save\n")
                self.assertIn(EDITED, res.stdout)
                self.assertIn("1.9.0", self.read(ARRIVES))
                self.assertEqual([p for p in self.differing() if "integrations" in p], [EDITED])

    def test_an_older_text_the_owner_went_back_to_stays(self):
        for kind in (self.kind, TEMPLATE):
            with self.subTest(clone=kind):
                if kind != self.kind:
                    self.clone = self.make(kind)
                older = f"# {LINT}\n\n1.7.0\n"
                write(self.clone, BESIDE, older)
                self.commit("back to the lint I liked")
                self.updated(kept=(OLD_SKILLS + "/",))
                res = self.synced()
                self.assertEqual(self.read(BESIDE), older)
                self.assertIn(BESIDE, res.stdout)

    def test_an_old_text_that_is_not_committed_as_it_stands_is_not_untouched(self):
        """HEAD, index and working tree must agree before a file is the engine's to refresh."""
        write(self.clone, EDITED, "my save\n")
        self.commit("my own save")
        self.updated(kept=(OLD_SKILLS + "/",))
        for staged in (False, True):
            with self.subTest(staged=staged):
                write(self.clone, BESIDE, "being edited\n")
                if staged:
                    git(self.clone, "add", BESIDE)
                before = self.state()
                res = self.sync()
                self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
                self.assertIn(BESIDE, res.stderr)
                self.assertEqual(self.state()["files"][BESIDE], b"being edited\n")
                self.assertEqual(self.state()["head"], before["head"])
                self.assertFalse(self.exists(ARRIVES))

    def test_it_stops_at_an_open_file_of_the_owners_at_a_new_path(self):
        self.updated()
        write(self.clone, ARRIVES, "mine\n")
        res = self.sync()
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn(ARRIVES, res.stderr)
        self.assertEqual(self.read(ARRIVES), "mine\n")
        self.assertFalse(self.exists(HOME))
        (self.clone / ARRIVES).unlink()
        self.synced()
        self.assertIn("1.9.0", self.read(ARRIVES))

    def test_a_committed_file_of_the_owners_at_a_new_path_is_never_overwritten(self):
        self.updated()
        write(self.clone, ARRIVES, "mine\n")
        self.commit("my own file there")
        res = self.sync()
        self.assertEqual(self.read(ARRIVES), "mine\n")
        self.assertIn(ARRIVES, res.stdout + res.stderr, "it is named")

    def test_the_document_goes_once_its_home_has_arrived(self):
        self.updated()
        self.assertTrue(self.exists(RETIRED), "the first update must not remove it")
        self.synced()
        self.assertEqual((self.exists(HOME), self.exists(RETIRED)), (True, False))
        self.assertTrue(self.exists(f"{NEW_PROMPTS}/{PROMPT}"))


class KeptEntryLinesTests(MoveCase):
    """An owner who kept their entry file is shown which lines differ, and under what heading.

    One line of the plan per hunk: `hunk`, the file, the nearest heading above it, and the hunk
    itself as a JSON string, so that its line breaks do not break the plan.
    """

    MINE = "- never deploy on Friday"

    def hunks(self) -> list:
        before = self.state()
        self.plan()
        self.assertEqual(self.state(), before, "a plan writes nothing")
        rows = [line.split("\t", 3) for line in self.planned.splitlines()
                if line.startswith("hunk\t")]
        return [(path, heading.lstrip("# ").strip(), json.loads(text))
                for _, path, heading, text in rows]

    def edit(self, rel: str, old: str, new: str) -> None:
        text = self.read(rel)
        self.assertIn(old, text)
        write(self.clone, rel, text.replace(old, new))

    def test_the_owners_lines_are_listed_under_their_heading(self):
        self.edit("AGENTS.md", "- a path\n", f"- a path\n{self.MINE}\n")
        self.commit("my rule")
        mine = [h for h in self.hunks() if self.MINE in h[2]]
        self.assertEqual([(path, heading) for path, heading, _ in mine], [("AGENTS.md", "Paths")])

    def test_two_places_are_two_hunks(self):
        """Far enough apart that no context joins them."""
        gap = "".join(f"filler {n}\n" for n in range(12))
        self.edit("AGENTS.md", "## Paths\n", f"{self.MINE} one\n\n{gap}\n## Paths\n")
        self.edit("AGENTS.md", "- a path\n", f"- a path\n\n{gap}{self.MINE} two\n")
        self.commit("my rules")
        found = {heading for path, heading, text in self.hunks() if self.MINE in text}
        self.assertEqual(found, {"Rules", "Paths"})

    def test_a_comment_in_a_code_block_is_no_heading(self):
        self.edit("AGENTS.md", "- a path\n",
                  f"- a path\n\n```bash\n# not a heading\n```\n\n{self.MINE}\n")
        self.commit("my rule")
        self.assertEqual({heading for _, heading, text in self.hunks() if self.MINE in text},
                         {"Paths"})

    def test_an_entry_the_owner_did_not_change_lists_nothing(self):
        write(self.clone, "docs/a.md", "mine\n")
        self.commit("another file of mine")
        self.assertEqual(self.hunks(), [])

    def test_a_run_without_a_person_keeps_it_and_writes_no_local_file(self):
        self.edit("AGENTS.md", "- a path\n", f"- a path\n{self.MINE}\n")
        self.commit("my rule")
        kept = self.read("AGENTS.md")
        res = self.synced()
        self.assertEqual(self.read("AGENTS.md"), kept)
        self.assertFalse(self.exists("AGENTS.local.md"))
        self.assertIn(self.MINE, res.stdout, "what differs is reported")


if __name__ == "__main__":
    unittest.main()

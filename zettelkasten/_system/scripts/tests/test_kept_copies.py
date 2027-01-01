"""What an update text of an older release would lose under `.claude/skills` is set aside first.

That text empties the folder and brings the release's; git gives back what it knows. The last new
program it starts before that is the inventory of migrations, so the inventory copies every file
whose text on the disk is not the committed one into the clone's git folder.
"""

from __future__ import annotations

import os
import unittest

from ._install_fixture import git, write
from ._move_fixture import DISCOVERY, SAVE, MoveCase

OWN = f"{DISCOVERY}/my-skill/SKILL.md"
NOTE = f"{DISCOVERY}/{SAVE}/заметка.local"        # ignored: `*.local`


class KeptCopyTests(MoveCase):

    def ask(self) -> dict:
        return self.inventory("--dry-run", "--json")

    def texts(self) -> dict:
        """The copies, by the place they came from."""
        found = {}
        for path in self.kept_copies():
            parts = path.relative_to(self.git_dir() / "minder/kept").parts
            found.setdefault("/".join(parts[1:]), []).append(path.read_text(encoding="utf-8"))
        return found

    def test_untracked_and_ignored_files_are_copied_and_stay_where_they_are(self):
        write(self.clone, OWN, "mine\n")
        write(self.clone, NOTE, "a note\n")
        before = self.state()
        said = self.ask()
        self.assertEqual(self.texts(), {OWN: ["mine\n"], NOTE: ["a note\n"]})
        self.assertEqual(self.state(), before)
        self.assertEqual(said["pending"], len(said["ran"]))

    def test_a_text_on_the_disk_that_no_commit_holds_is_copied(self):
        """git gives back the committed text, or none: not the one the owner was working on."""
        engines = f"{DISCOVERY}/{SAVE}/SKILL.md"
        staged = f"{DISCOVERY}/my-draft/SKILL.md"
        write(self.clone, OWN, "mine\n")
        self.commit("my skill")
        write(self.clone, OWN, "mine, edited\n")
        write(self.clone, engines, "my save\n")
        git(self.clone, "add", engines)
        write(self.clone, staged, "a draft\n")
        git(self.clone, "add", staged)
        before = self.state()
        self.ask()
        self.assertEqual(self.texts(), {OWN: ["mine, edited\n"], engines: ["my save\n"],
                                        staged: ["a draft\n"]})
        self.assertEqual(self.state(), before)

    def test_a_committed_text_is_not_copied_nor_what_stands_elsewhere(self):
        write(self.clone, OWN, "mine\n")
        self.commit("my skill")
        write(self.clone, "zettelkasten/open.md", "a note\n")
        write(self.clone, "settings.local", "mine\n")
        self.ask()
        self.assertEqual(self.texts(), {})

    def test_with_nothing_to_keep_no_folder_appears(self):
        self.ask()
        self.assertFalse((self.git_dir() / "minder/kept").exists())

    def test_a_second_run_does_not_lose_the_first_copy(self):
        for text in ("first\n", "second\n"):
            write(self.clone, OWN, text)
            self.ask()
        self.assertEqual(sorted(self.texts()[OWN]), ["first\n", "second\n"])

    @unittest.skipIf(os.name == "nt", "needs links")
    def test_a_link_of_the_owners_is_kept_as_a_link(self):
        write(self.tmp, "elsewhere/SKILL.md", "mine\n")
        (self.clone / DISCOVERY / "linked").symlink_to(self.tmp / "elsewhere")
        self.ask()
        kept = [p for p in self.kept_copies() if p.name == "linked"]
        self.assertEqual([os.readlink(p) for p in kept], [str(self.tmp / "elsewhere")])

    def test_the_inventory_alone_copies_nothing_and_says_the_same(self):
        write(self.clone, OWN, "mine\n")
        said = self.inventory("--inventory")
        self.assertFalse((self.git_dir() / "minder/kept").exists())
        asked = self.ask()
        self.assertTrue(said["ran"], "the migration that finishes the move is pending here")
        for key in ("pending", "ran"):
            self.assertEqual(said[key], asked[key])

    def test_the_maintainers_repository_is_left_alone(self):
        write(self.clone, "maintainer/README.md", "the apparatus\n")
        self.commit("the maintainer's layer")
        write(self.clone, OWN, "mine\n")
        self.ask()
        self.assertEqual(self.texts(), {})

    def test_a_linked_worktree_keeps_them_in_its_own_git_folder(self):
        other = self.tmp / "other"
        git(self.clone, "worktree", "add", "-q", str(other))
        self.clone = other
        write(self.clone, OWN, "mine\n")
        self.ask()
        self.assertEqual(self.texts(), {OWN: ["mine\n"]})

    def test_a_first_update_loses_nothing_and_puts_nothing_back(self):
        write(self.clone, OWN, "mine\n")
        write(self.clone, NOTE, "a note\n")
        self.first_update(migrate=False)
        self.assertFalse(self.exists(OWN))
        self.assertEqual(self.texts(), {OWN: ["mine\n"], NOTE: ["a note\n"]})


if __name__ == "__main__":
    unittest.main()

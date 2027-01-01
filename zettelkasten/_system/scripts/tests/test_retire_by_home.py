"""A retired document goes only when the text that replaces it is in the clone.

An update whose text is older than `dev/` never brings that folder. Removing the old document
there would leave the clone with neither the document nor its new home.
"""

from __future__ import annotations

import sys
import unittest

from ._install_fixture import git, write
from ._move_fixture import (HOME, MIRROR, RECORD, RECORDED, RETIRED, SHALLOW, TEMPLATE, TOOL, MoveCase,
                            record)


class FirstUpdateTests(MoveCase):

    def test_a_clone_without_the_new_home_keeps_the_document(self):
        for kind in (self.kind, TEMPLATE, SHALLOW):
            with self.subTest(clone=kind):
                if kind != self.kind:
                    self.clone = self.make(kind)
                said = self.first_update(migrate=False)
                self.assertFalse(self.exists("dev"), "the old text does not know this folder")
                self.assertTrue(self.exists(RETIRED), f"the document was removed:\n{said}")
                self.assertTrue(self.tracked(RETIRED))
                self.assertIn(RETIRED, said, "what stays is named")

    def test_what_is_no_document_goes_without_a_record(self):
        self.first_update(migrate=False)
        self.assertFalse(self.exists(TOOL))


class HomeTests(MoveCase):
    """The same step in a clone that has the release's files."""

    def setUp(self):
        super().setUp()
        git(self.clone, "fetch", "-q", "upstream", "main")
        git(self.clone, "checkout", "upstream/main", "--", ".engine-manifest.yml", "AGENTS.md", "dev",
            "scripts", "integrations")

    def assertKept(self) -> None:
        text = self.read(RETIRED)
        said = self.retire()
        self.assertTrue(self.exists(RETIRED), f"the document was removed:\n{said}")
        self.assertEqual(self.read(RETIRED), text)
        self.assertTrue(self.tracked(RETIRED))
        self.assertIn(RETIRED, said)

    def assertGone(self) -> None:
        said = self.retire()
        self.assertFalse(self.exists(RETIRED), said)
        self.assertFalse(self.tracked(RETIRED), "it left the disk and stayed in the index")

    def test_with_its_home_in_place_the_document_goes_from_disk_and_index(self):
        self.assertGone()

    def test_the_index_loses_what_was_removed_and_nothing_else(self):
        write(self.clone, "zettelkasten/open.md", "open\n")
        (self.clone / "zettelkasten/note.md").unlink()
        write(self.clone, "zettelkasten/staged.md", "staged\n")
        git(self.clone, "add", "zettelkasten/staged.md")
        before = set(git(self.clone, "ls-files", "-s").stdout.splitlines())
        self.retire()
        after = set(git(self.clone, "ls-files", "-s").stdout.splitlines())
        self.assertEqual(after - before, set())
        self.assertEqual({line.split("\t")[1] for line in before - after}, {RETIRED, TOOL, MIRROR})

    def test_a_second_run_has_nothing_to_do(self):
        self.retire()
        before = self.state()
        self.assertNotIn(RETIRED, self.retire())
        self.assertEqual(self.state(), before)

    def test_a_missing_home_keeps_it(self):
        (self.clone / HOME).unlink()
        self.assertKept()

    def test_a_home_with_another_text_than_the_releases_keeps_it(self):
        write(self.clone, HOME, "# Writing\n\nmine\n")
        self.assertKept()

    def newer(self, version: str) -> None:
        """Another commit of the engine changes the home, and this clone has fetched it."""
        write(self.up, HOME, "# Writing\n\n## Rules\n\nnewer\n")
        write(self.up, "integrations/VERSION", version)
        self.publish("the home changes")
        git(self.clone, "fetch", "-q", "upstream", "main")

    def test_the_home_is_compared_with_the_installed_release_not_the_newest(self):
        self.newer("1.10.0\n")
        self.assertGone()

    def test_an_edited_home_keeps_it_whatever_was_fetched(self):
        self.newer("1.10.0\n")
        write(self.clone, HOME, "# Writing\n\nmine\n")
        self.assertKept()

    def test_a_running_update_compares_with_the_commit_it_pinned(self):
        """The branch moved on under the same version; the update still lands what it pinned."""
        res = self.landing("begin", "--commit", self.release)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.newer("1.9.0\n")
        res = self.landing("step", "--", sys.executable, "scripts/retire_paths.py")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse(self.exists(RETIRED), res.stdout)

    def test_one_missing_home_of_two_keeps_it(self):
        both = f"| {RETIRED} | `{HOME}`; `docs/a.md` |"
        for tree in (self.up, self.clone):
            write(tree, RECORD, record(both))
        self.publish("two homes")
        git(self.clone, "fetch", "-q", "upstream", "main")
        git(self.clone, "checkout", "upstream/main", "--", "docs/a.md")
        (self.clone / "docs/a.md").unlink()
        self.assertKept()
        git(self.clone, "checkout", "upstream/main", "--", "docs/a.md")
        self.assertGone()

    def test_a_record_that_is_missing_or_cannot_be_read_keeps_it(self):
        for name, text in (("no file", None), ("no section", "# Map\n"),
                           ("no table", "# Map\n\n## Retired engine documents\n\nprose\n"),
                           ("no row", record("| docs/other.md | `docs/a.md` |")),
                           ("no UTF-8", b"\xff\xfe## Retired")):
            git(self.clone, "checkout", "HEAD", "--", RETIRED)
            with self.subTest(name):
                if text is None:
                    (self.clone / RECORD).unlink()
                else:
                    write(self.clone, RECORD, text)
                self.assertKept()
        write(self.clone, RECORD, record(RECORDED))
        self.assertGone()

    def test_a_document_the_owner_edited_stays(self):
        write(self.clone, RETIRED, "conventions, and mine\n")
        self.assertKept()
        self.commit("my conventions")
        self.assertKept()

    def test_a_dry_run_leaves_disk_and_index(self):
        before = self.state()
        res = self.python("scripts/retire_paths.py", "--dry-run")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.state(), before)


if __name__ == "__main__":
    unittest.main()

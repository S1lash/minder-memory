"""A home wired by an installer that linked only into `rules/` belongs to that clone too."""

from __future__ import annotations

import os
import shutil
import unittest

from ._install_fixture import UNINSTALL, InstallCase, make_clone, tree

RULES = {
    "minder-memory.md": "integrations/claude-code/built/rules/minder-memory.md",
    "advisory-baseline.md": "zettelkasten/_system/docs/advisory-baseline.md",
}


class OwnerByRulesTests(InstallCase):

    def setUp(self):
        super().setUp()
        self.other = make_clone(self.tmp / "other")
        (self.home / "rules").mkdir(parents=True)
        for name, rel in RULES.items():
            (self.other / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.other / rel).touch()
            os.symlink(self.other / rel, self.home / "rules" / name)

    def test_a_live_clone_keeps_the_machine_until_take_over(self):
        before = tree(self.user, everything=True)
        res = self.install()
        self.assertEqual(res.returncode, 3, res.stdout + res.stderr)
        self.assertIn(str(self.other), res.stderr)
        self.assertEqual(tree(self.user, everything=True), before)
        self.installed("--take-over")
        self.assertEqual(list((self.home / "rules").iterdir()), [])
        self.assertEqual(self.check()[0], 0)

    def test_an_uninstall_from_elsewhere_names_the_uninstall_of_the_owner(self):
        before = tree(self.user, everything=True)
        res = self.uninstall()
        self.assertEqual(res.returncode, 3, res.stdout + res.stderr)
        self.assertIn(f"bash {self.other}/{UNINSTALL}", res.stderr)
        self.assertNotIn("--take-over", res.stderr)
        self.assertEqual(tree(self.user, everything=True), before)

    def test_a_clone_that_is_gone_does_not_hold_it(self):
        shutil.rmtree(self.other)
        self.installed()
        self.assertEqual(list((self.home / "rules").iterdir()), [])

    def test_a_link_of_the_users_own_names_no_owner(self):
        for name in RULES:
            (self.home / "rules" / name).unlink()
        mine = self.home / "rules" / "mine.md"
        os.symlink(self.other / RULES["advisory-baseline.md"], mine)
        self.installed()
        self.assertTrue(mine.is_symlink())


if __name__ == "__main__":
    unittest.main()

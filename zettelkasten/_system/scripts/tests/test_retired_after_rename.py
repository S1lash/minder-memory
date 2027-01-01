"""A retired file the engine's own rename map rewrote is the engine's, not the owner's edit."""
# minder-memory-rebrand: keep-legacy-tokens

from __future__ import annotations

import subprocess
import sys
import unittest

from ._install_fixture import REPO, write
from ._landing_fixture import LandingCase, manifest

SCRIPT, PAGE = "scripts/helper.sh", "docs/old.md"
SHIPPED = {SCRIPT: "# the ZTN base, read with /ztn:search\nztn = 1\n",
           PAGE: "The ZTN base answers `/ztn:search`.\n"}


class RetiredAfterRenameTests(LandingCase):

    def setUp(self):
        super().setUp()
        for rel, text in SHIPPED.items():
            write(self.up, rel, text)
        self.publish("texts with the former name")
        write(self.up, ".engine-manifest.yml", manifest("extra/", "dev/", retired=(
            PAGE, ".claude/skills/minder-mem-gone", SCRIPT)))
        for rel in SHIPPED:
            (self.up / rel).unlink()
        self.publish("both retired")

    def renamed(self, more: str = "") -> None:
        """The clone holds what the map made of the shipped texts, committed."""
        for rel, text in SHIPPED.items():
            write(self.clone, rel, text)
        write(self.clone, "zettelkasten/_system/x.md", "x\n")
        done = subprocess.run([sys.executable,
                               str(REPO / "scripts/migrations/_032_minder_memory_rebrand.py"),
                               "--root", str(self.clone)], capture_output=True, text=True,
                              encoding="utf-8", env=self.env())
        self.assertEqual(done.returncode, 0, done.stderr)
        for rel, text in SHIPPED.items():
            self.assertNotEqual(self.read(rel), text, "the map did not touch it")
            write(self.clone, rel, self.read(rel) + more)
        self.commit("an update that renamed")

    def test_a_renamed_one_leaves_and_is_not_called_the_owners(self):
        self.renamed()
        res = self.synced()
        for rel in SHIPPED:
            self.assertFalse((self.clone / rel).exists(), rel)
        self.assertNotIn("It stays", res.stdout)
        self.assertNotIn("retire: kept", res.stdout)

    def test_one_more_edited_line_keeps_it(self):
        self.renamed("mine\n")
        res = self.synced()
        for rel in SHIPPED:
            self.assertTrue(self.read(rel).endswith("mine\n"), rel)
            self.assertIn(f"retire: kept {rel}", res.stdout)


if __name__ == "__main__":
    unittest.main()

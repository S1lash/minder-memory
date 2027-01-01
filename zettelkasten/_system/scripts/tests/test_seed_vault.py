"""`integrations/obsidian/seed.sh`, and what the installer asks of it for the vault."""

from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

from ._install_fixture import HELP, InstallCase, clean_env, git, make_clone, tree, write

SEED = "integrations/obsidian/seed.sh"
NOT_ROOT = not hasattr(os, "geteuid") or os.geteuid() == 0


class SeedCase(InstallCase):

    def setUp(self):
        super().setUp()
        self.vault = self.clone / "zettelkasten"

    def seed(self, *args: str, clone: Path = None, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str((clone or self.clone) / SEED), *args],
                              cwd=str(self.tmp), capture_output=True, text=True, encoding="utf-8",
                              env=clean_env(self.user, **env))

    def seeded(self, *args: str, **kw) -> subprocess.CompletedProcess:
        res = self.seed(*args, **kw)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def bare(self, vault: Path = None) -> Path:
        """The vault before anything was seeded into it."""
        vault = vault or self.vault
        shutil.rmtree(vault / ".obsidian")
        shutil.rmtree(vault / "5_meta")
        (vault / "minder-memory.md").unlink()
        return vault

    def assertSeeded(self, vault: Path) -> None:
        for rel in ("app.json", "graph.json", "graph-defaults.json", "snippets/a.css"):
            self.assertTrue((vault / ".obsidian" / rel).is_file(), rel)
        self.assertTrue((vault / "minder-memory.md").is_file())
        self.assertEqual(sorted(p.name for p in (vault / "5_meta/help").iterdir()), sorted(HELP))


class WhichVaultTests(SeedCase):

    def setUp(self):
        super().setUp()
        self.other = make_clone(self.tmp / "other") / "zettelkasten"
        self.bare(self.other)
        self.bare()

    def test_an_inherited_base_of_another_clone_is_not_used(self):
        before = tree(self.other)
        for name, run in (("seed", self.seeded), ("install", self.installed)):
            with self.subTest(name):
                env = {"MINDER_MEMORY_BASE": str(self.other)}
                run(env=env) if name == "install" else run(**env)
                self.assertEqual(tree(self.other), before)
                self.assertSeeded(self.vault)
                self.bare()

    def test_a_vault_given_by_name_is_used(self):
        self.seeded("--vault", str(self.other))
        self.assertSeeded(self.other)
        self.assertFalse((self.vault / ".obsidian").exists())

    @unittest.skipIf(os.name == "nt", "the name cannot exist on Windows")
    def test_a_path_with_a_bar(self):
        clone = make_clone(self.tmp / "a|b c")
        vault = self.bare(clone / "zettelkasten")
        self.seeded(clone=clone)
        self.assertSeeded(vault)


class WholeOrNothingTests(SeedCase):

    @unittest.skipIf(NOT_ROOT, "root reads and writes anything")
    def test_a_copy_that_fails_leaves_no_half_config_and_fails(self):
        self.bare()
        blocked = self.clone / "integrations/obsidian/vault-config/graph.json"
        blocked.chmod(0)
        try:
            res = self.seed()
        finally:
            blocked.chmod(0o644)
        self.assertNotEqual(res.returncode, 0, res.stdout)
        self.assertFalse((self.vault / ".obsidian").exists(), "half a config looks like a whole one")
        self.seeded()
        self.assertSeeded(self.vault)

    @unittest.skipIf(NOT_ROOT, "root reads and writes anything")
    def test_a_help_copy_that_fails_fails_the_refresh(self):
        folder = self.vault / "5_meta/help"
        write(self.clone, "integrations/obsidian/guide.md", "# Guide, newer\n")
        folder.chmod(0o555)
        try:
            res = self.seed("--refresh-help")
        finally:
            folder.chmod(0o755)
        self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual((folder / "guide.md").read_text(encoding="utf-8"), "# Guide\n")

    def test_identical_files_are_not_rewritten(self):
        self.seeded()
        watched = [self.vault / ".obsidian/graph-defaults.json",
                   *(self.vault / "5_meta/help" / n for n in HELP)]
        for path in watched:
            os.utime(path, (1_000_000_000, 1_000_000_000))
        self.seeded()
        for path in watched:
            self.assertEqual(int(path.stat().st_mtime), 1_000_000_000, path.name)

    def test_the_users_own_config_is_left_and_force_backs_it_up(self):
        write(self.vault, ".obsidian/app.json", '{"mine": 1}\n')
        self.seeded()
        self.assertEqual((self.vault / ".obsidian/app.json").read_text(encoding="utf-8"),
                         '{"mine": 1}\n')
        self.seeded("--force")
        self.assertSeeded(self.vault)
        kept = [p.read_text(encoding="utf-8") for p in self.vault.glob(".obsidian.backup-*/app.json")]
        self.assertEqual(kept, ['{"mine": 1}\n'])


class HelpCopiesTests(SeedCase):

    def test_apply_creates_a_missing_copy_and_rewrites_none(self):
        folder = self.vault / "5_meta/help"
        (folder / "views.md").unlink()
        write(self.clone, "integrations/obsidian/guide.md", "# Guide, newer\n")
        self.installed()
        self.assertEqual((folder / "views.md").read_text(encoding="utf-8"), "# Views\n")
        self.assertEqual((folder / "guide.md").read_text(encoding="utf-8"), "# Guide\n")

    def test_apply_leaves_a_clone_that_tracks_them_clean(self):
        write(self.clone, "docs/CHANGELOG.md", "# Changelog, newer\n")
        git(self.clone, "commit", "-qam", "newer")
        self.installed()
        self.assertEqual(git(self.clone, "status", "--porcelain").stdout, "")

    def test_the_refresh_rewrites_them(self):
        write(self.clone, "integrations/obsidian/guide.md", "# Guide, newer\n")
        self.seeded("--refresh-help")
        self.assertEqual((self.vault / "5_meta/help/guide.md").read_text(encoding="utf-8"),
                         "# Guide, newer\n")

    def test_the_help_text_is_the_whole_header(self):
        res = self.seeded("--help")
        said = [line.lstrip("#").strip() for line in res.stdout.splitlines()]
        for line in (self.clone / SEED).read_text(encoding="utf-8").splitlines()[1:]:
            if not line.startswith("#"):
                break
            self.assertIn(line.lstrip("#").strip(), said)
        self.assertNotIn("set -euo pipefail", res.stdout)


if __name__ == "__main__":
    unittest.main()

"""A release turns the declared old names into files, and refuses every other link.

In the source an old name is a link to the new place. A link does not survive a Windows checkout,
so the release carries the text itself. A link nobody declared, or one that leads out of what
ships, stops the release before it writes anything.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ._install_fixture import REPO, clean_env, git, write
from ._landing_fixture import manifest
from ._move_fixture import (DISCOVERY, NEW_LISTED, NEW_PROMPTS, NEW_SKILLS, OLD_PROMPTS,
                            OLD_SKILLS, PROMPT, SAVE)

RELEASE = "scripts/release_engine.py"


@unittest.skipIf(os.name == "nt", "the source tree holds links")
class ReleaseTests(unittest.TestCase):

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name).resolve()
        self.src, self.out = self.tmp / "src", self.tmp / "out"
        shutil.copytree(REPO / "scripts", self.src / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        write(self.src, ".engine-manifest.yml", manifest(*NEW_LISTED).replace(
            "exclude: []", "exclude:\n  - maintainer/"))
        write(self.src, "integrations/VERSION", "1.9.0\n")
        write(self.src, "AGENTS.md", "# Agents\n")
        write(self.src, "docs/a.md", "a\n")
        write(self.src, "dev/map.md", "# Map\n")
        write(self.src, "zettelkasten/_system/docs/SYSTEM_CONFIG.md", "contract\n")
        write(self.src, f"{NEW_SKILLS}/{SAVE}/SKILL.md", "save\n")
        write(self.src, f"{NEW_SKILLS}/{SAVE}/scripts/run.py", "print()\n")
        write(self.src, f"{NEW_PROMPTS}/{PROMPT}", "# lint\n")
        self.link(f"{OLD_SKILLS}/{SAVE}", f"../../skills/{SAVE}")
        self.link(f"{OLD_PROMPTS}/{PROMPT}", f"../../scheduler/{PROMPT}")
        self.link(f"{DISCOVERY}/{SAVE}", f"../../{NEW_SKILLS}/{SAVE}")
        git(self.src, "init", "-q")
        self.commit()

    def link(self, rel: str, target: str) -> None:
        path = self.src / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)

    def commit(self) -> None:
        git(self.src, "add", "-A")
        git(self.src, "commit", "-qm", "source")

    def release(self, *args: str, target: str = "out") -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(self.src / RELEASE), "--target",
                               str(self.tmp / target), "--skip-gates", *args], cwd=str(self.src),
                              capture_output=True, text=True, encoding="utf-8",
                              env=clean_env(self.tmp))

    def released(self) -> None:
        res = self.release()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def assertRefused(self, rel: str) -> None:
        self.commit()
        shutil.rmtree(self.out, ignore_errors=True)
        res = self.release()
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn(rel, res.stderr)
        self.assertFalse(self.out.exists() and any(self.out.iterdir()), "it wrote something")

    def test_every_old_name_is_an_equal_file_and_no_link_ships(self):
        self.released()
        for old, new in ((OLD_SKILLS, NEW_SKILLS), (DISCOVERY, NEW_SKILLS)):
            for tail in ("SKILL.md", "scripts/run.py"):
                self.assertEqual((self.out / old / SAVE / tail).read_bytes(),
                                 (self.out / new / SAVE / tail).read_bytes())
        self.assertEqual((self.out / OLD_PROMPTS / PROMPT).read_text(encoding="utf-8"), "# lint\n")
        self.assertEqual([p for p in self.out.rglob("*") if p.is_symlink()], [])

    def test_a_file_that_does_not_ship_is_not_carried_by_a_link(self):
        write(self.src, ".gitignore", "*.local\n")
        write(self.src, f"{NEW_SKILLS}/{SAVE}/notes.local", "mine\n")
        self.commit()
        self.released()
        self.assertEqual(list(self.out.rglob("notes.local")), [])

    def test_a_link_nobody_declared_is_refused(self):
        for rel, target in (("docs/b.md", "a.md"),
                            (f"{OLD_SKILLS}/minder-mem-later", f"../../skills/{SAVE}")):
            with self.subTest(rel):
                self.link(rel, target)
                try:
                    self.assertRefused(rel)
                finally:
                    (self.src / rel).unlink()

    def test_a_declared_name_that_leads_elsewhere_is_refused(self):
        rel = f"{OLD_PROMPTS}/{PROMPT}"
        write(self.src, "maintainer/lint.md", "# not shipped\n")
        write(self.src, f"{NEW_PROMPTS}/roles-nightly.md", "# another prompt\n")
        write(self.tmp, "outside.md", "# outside\n")
        for name, target in (("into what does not ship", "../../../maintainer/lint.md"),
                             ("to another prompt", "../../scheduler/roles-nightly.md"),
                             ("out of the tree", "../../../../outside.md"),
                             ("to nothing", "../../scheduler/gone.md")):
            with self.subTest(name):
                (self.src / rel).unlink()
                self.link(rel, target)
                self.assertRefused(rel)

    def test_a_checkout_without_links_is_refused_with_the_reason(self):
        """There git writes the link's target as text, and that text would ship as the skill."""
        for rel, target in ((f"{OLD_SKILLS}/{SAVE}", f"../../skills/{SAVE}"),
                            (f"{OLD_PROMPTS}/{PROMPT}", f"../../scheduler/{PROMPT}")):
            (self.src / rel).unlink()
            write(self.src, rel, target)
        git(self.src, "config", "core.symlinks", "false")
        res = self.release()
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("core.symlinks", res.stderr)
        self.assertFalse(self.out.exists() and any(self.out.iterdir()))

    def test_an_old_name_that_is_not_its_source_is_refused_without_the_gates(self):
        """No link, so nothing to resolve: what stands at a declared name is a file or a folder."""
        prompt, skill = f"{OLD_PROMPTS}/{PROMPT}", f"{OLD_SKILLS}/{SAVE}"
        clean = self.tmp / "clean"
        shutil.copytree(self.src, clean, symlinks=True)
        for name, rel, files in (
                ("the target as text", prompt, {prompt: f"../../scheduler/{PROMPT}"}),
                ("a skill's target as text", skill, {skill: f"../../skills/{SAVE}"}),
                ("an older copy", skill, {f"{skill}/SKILL.md": "save, before\n",
                                          f"{skill}/scripts/run.py": "print()\n"}),
                ("half a copy", skill, {f"{skill}/SKILL.md": "save\n"}),
                ("no such name", prompt, {})):
            with self.subTest(name):
                shutil.rmtree(self.src)
                shutil.copytree(clean, self.src, symlinks=True)
                shutil.rmtree(self.out, ignore_errors=True)
                (self.src / rel).unlink()
                for path, text in files.items():
                    write(self.src, path, text)
                self.commit()
                res = self.release()
                self.assertNotEqual(res.returncode, 0, "it was released")
                self.assertIn(rel, res.stderr)

    def test_an_equal_copy_at_an_old_name_ships(self):
        rel = f"{OLD_PROMPTS}/{PROMPT}"
        (self.src / rel).unlink()
        write(self.src, rel, "# lint\n")
        self.commit()
        self.released()
        self.assertEqual((self.out / rel).read_text(encoding="utf-8"), "# lint\n")

    # -- the staged skeleton against the assembly ---------------------------- #

    def staged(self) -> Path:
        """The public repository with the assembly staged in it."""
        self.released()
        place = self.tmp / "skeleton"
        shutil.copytree(self.out, place)
        git(place, "init", "-q")
        git(place, "add", "-A")
        return place

    def compared(self, place: Path) -> subprocess.CompletedProcess:
        return self.release("--compare", str(place), target="again")

    def test_a_staged_skeleton_equal_to_the_assembly_passes(self):
        res = self.compared(self.staged())
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_a_difference_in_paths_or_contents_is_red_and_named(self):
        place = self.staged()
        for name, change in (
                ("docs/a.md", lambda: write(place, "docs/a.md", "another\n")),
                ("docs/left.md", lambda: write(place, "docs/left.md", "left behind\n")),
                (f"{OLD_PROMPTS}/{PROMPT}", lambda: (place / OLD_PROMPTS / PROMPT).unlink())):
            with self.subTest(name):
                shutil.rmtree(self.tmp / "again", ignore_errors=True)
                change()
                git(place, "add", "-A")
                res = self.compared(place)
                self.assertNotEqual(res.returncode, 0, res.stdout)
                self.assertIn(name, res.stdout + res.stderr)

    def test_a_difference_in_mode_or_kind_is_red_and_named(self):
        """The bytes agree in both: an executable bit, and a link whose target is the text."""
        rel = f"{OLD_PROMPTS}/{PROMPT}"
        place = self.staged()
        for name, mode in (("docs/a.md", "100755"), (rel, "120000")):
            with self.subTest(name):
                shutil.rmtree(self.tmp / "again", ignore_errors=True)
                blob = git(place, "rev-parse", f":{name}").stdout.strip()
                git(place, "update-index", "--cacheinfo", f"{mode},{blob},{name}")
                res = self.compared(place)
                git(place, "update-index", "--cacheinfo", f"100644,{blob},{name}")
                self.assertNotEqual(res.returncode, 0, "it was called equal")
                self.assertIn(name, res.stdout + res.stderr)

    def test_an_executable_file_is_no_difference_when_both_have_it(self):
        (self.src / NEW_SKILLS / SAVE / "scripts/run.py").chmod(0o755)
        self.commit()
        place = self.staged()
        self.assertIn("100755", git(place, "ls-files", "-s", NEW_SKILLS).stdout)
        res = self.compared(place)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_it_judges_what_is_staged(self):
        """The commit takes the index; a file only the disk has is not in it."""
        place = self.staged()
        write(place, "docs/a.md", "not staged\n")
        res = self.compared(place)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()

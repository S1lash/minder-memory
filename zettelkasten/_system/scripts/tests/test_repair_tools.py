"""`ensure-skills.sh --repair` and `retire_paths.py`: repair from git, remove only the engine's."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest

from ._install_fixture import SKILLS, InstallCase, clean_env, git, tree, write
from ._landing_fixture import LandingCase, manifest

ALPHA = f".claude/skills/{SKILLS[0]}"


class EnsureSkillsTests(InstallCase):

    def ensure(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", "scripts/scheduler/ensure-skills.sh", *args],
                              cwd=str(self.clone), capture_output=True, text=True,
                              encoding="utf-8", env=clean_env(self.user))

    def repair(self) -> subprocess.CompletedProcess:
        res = self.ensure("--repair")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def skill(self) -> str:
        return (self.clone / ALPHA / "SKILL.md").read_text(encoding="utf-8")

    def status(self) -> str:
        return git(self.clone, "status", "--porcelain").stdout

    def test_a_users_clone_gets_its_folder_back_and_stays_clean(self):
        shutil.rmtree(self.clone / ALPHA)
        self.repair()
        self.assertFalse((self.clone / ALPHA).is_symlink(), "git records a folder here")
        self.assertEqual(self.status(), "")

    def test_a_text_file_at_the_folders_name_is_replaced(self):
        shutil.rmtree(self.clone / ALPHA)
        write(self.clone, ALPHA, "../../integrations/claude-code/skills/" + SKILLS[0])
        self.repair()
        self.assertEqual(self.status(), "")

    def test_the_index_comes_before_the_last_commit(self):
        write(self.clone, f"{ALPHA}/SKILL.md", "staged\n")
        git(self.clone, "add", ALPHA)
        shutil.rmtree(self.clone / ALPHA)
        self.repair()
        self.assertEqual(self.skill(), "staged\n")

    def test_the_last_commit_when_the_index_has_none(self):
        write(self.clone, f"{ALPHA}/SKILL.md", "committed\n")
        git(self.clone, "commit", "-qam", "edited")
        git(self.clone, "rm", "-rq", ALPHA)
        self.repair()
        self.assertEqual(self.skill(), "committed\n")

    def test_the_fetched_release_when_the_clone_never_had_it(self):
        upstream = self.tmp / "upstream"
        shutil.copytree(self.clone, upstream, symlinks=True)
        write(upstream, f"{ALPHA}/SKILL.md", "from the release\n")
        git(upstream, "commit", "-qam", "release")
        git(self.clone, "remote", "add", "upstream", str(upstream))
        git(self.clone, "fetch", "-q", "upstream", "main")
        git(self.clone, "checkout", "-q", "--orphan", "fresh")
        git(self.clone, "rm", "-rq", "--cached", ALPHA)
        shutil.rmtree(self.clone / ALPHA)
        git(self.clone, "commit", "-qm", "a clone without it")
        self.repair()
        self.assertEqual(self.skill(), "from the release\n")
        self.assertFalse((self.clone / ALPHA).is_symlink())

    def test_a_link_where_git_records_a_link(self):
        shutil.rmtree(self.clone / ALPHA)
        target = f"../../integrations/claude-code/skills/{SKILLS[0]}"
        (self.clone / ALPHA).symlink_to(target)
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "a link, as in the authoring tree")
        (self.clone / ALPHA).unlink()
        self.repair()
        self.assertEqual(os.readlink(self.clone / ALPHA), target)
        self.assertEqual(self.status(), "")

    def test_a_skill_git_does_not_know_and_a_folder_without_git(self):
        write(self.clone, "integrations/claude-code/skills/minder-mem-late/SKILL.md", "late\n")
        late = self.clone / ".claude/skills/minder-mem-late"
        for with_git in (True, False):
            with self.subTest(with_git=with_git):
                if not with_git:
                    shutil.rmtree(late)
                    shutil.rmtree(self.clone / ".git")
                self.repair()
                self.assertEqual((late / "SKILL.md").read_text(encoding="utf-8"), "late\n")
                self.assertFalse(late.is_symlink())

    def test_the_users_files_are_not_touched(self):
        write(self.clone, ".claude/skills/my-skill/notes.md", "mine\n")
        write(self.clone, f"{ALPHA}/notes.md", "my notes\n")
        (self.clone / ALPHA / "SKILL.md").unlink()
        self.repair()
        self.assertTrue((self.clone / ALPHA / "SKILL.md").is_file())
        self.assertEqual((self.clone / ALPHA / "notes.md").read_text(encoding="utf-8"),
                         "my notes\n")
        self.assertEqual((self.clone / ".claude/skills/my-skill/notes.md").read_text(
            encoding="utf-8"), "mine\n")

    # -- a folder that leads elsewhere --------------------------------------- #

    def assertRefuses(self, *names: str) -> None:
        before = tree(self.tmp, everything=True)
        res = self.ensure("--repair")
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertEqual(tree(self.tmp, everything=True), before, "a refusal wrote something")
        for name in names:
            self.assertIn(name, res.stderr)

    def test_a_folder_of_skills_that_is_a_link_is_not_written_through(self):
        outside = self.tmp / "outside"
        for rel in (".claude/skills", ".claude"):
            with self.subTest(rel):
                shutil.move(str(self.clone / rel), str(outside))
                (self.clone / rel).symlink_to(outside, target_is_directory=True)
                shutil.rmtree(next(outside.rglob(SKILLS[0])))
                self.assertRefuses(rel)
                (self.clone / rel).unlink()
                shutil.move(str(outside), str(self.clone / rel))
                self.repair()

    def test_a_dead_link_at_the_folder_of_skills_is_refused_too(self):
        shutil.rmtree(self.clone / ".claude/skills")
        (self.clone / ".claude/skills").symlink_to(self.tmp / "gone")
        self.assertRefuses(".claude/skills")

    def test_a_linked_folder_where_every_skill_resolves_needs_no_repair(self):
        outside = self.tmp / "outside"
        shutil.move(str(self.clone / ".claude/skills"), str(outside))
        (self.clone / ".claude/skills").symlink_to(outside, target_is_directory=True)
        before = tree(self.tmp, everything=True)
        self.repair()
        self.assertEqual(tree(self.tmp, everything=True), before)

    def test_a_clone_reached_through_a_link_is_repaired(self):
        real = self.clone
        self.clone = self.tmp / "alias"
        self.clone.symlink_to(real, target_is_directory=True)
        shutil.rmtree(self.clone / ALPHA)
        self.repair()
        self.assertTrue((real / ALPHA / "SKILL.md").is_file())

    def test_a_linked_folder_inside_a_skill_is_not_written_through(self):
        for root in ("integrations/claude-code/skills/" + SKILLS[0], ALPHA):
            write(self.clone, f"{root}/references/page.md", "page\n")
        for known in (True, False):
            with self.subTest(known_to_git=known):
                if known:
                    git(self.clone, "add", "-A")
                    git(self.clone, "commit", "-qm", "a skill with a folder")
                else:
                    (self.clone / ALPHA / "references").unlink()
                    git(self.clone, "rm", "-rq", "--cached", ALPHA)
                    git(self.clone, "commit", "-qm", "without it")
                outside = self.tmp / f"notes-{known}"
                outside.mkdir()
                shutil.rmtree(self.clone / ALPHA / "references", ignore_errors=True)
                (self.clone / ALPHA / "references").symlink_to(outside, target_is_directory=True)
                (self.clone / ALPHA / "SKILL.md").unlink()
                self.repair()
                self.assertEqual(list(outside.iterdir()), [])
                self.assertTrue((self.clone / ALPHA / "references").is_symlink())

    # -- whose thing stands at a skill's name -------------------------------- #

    def test_what_is_not_ours_at_a_skills_name_stays_and_is_named(self):
        entry, elsewhere = self.clone / ALPHA, self.tmp / "my-folder"
        elsewhere.mkdir()
        (elsewhere / "notes.md").write_text("mine\n", encoding="utf-8")
        shutil.rmtree(entry)
        for what, make in {
                "a dead link": lambda: entry.symlink_to(self.tmp / "gone"),
                "a link to a folder": lambda: entry.symlink_to(elsewhere, target_is_directory=True),
                "a link to another skill of ours": lambda: entry.symlink_to(
                    f"../../integrations/claude-code/skills/{SKILLS[1]}-gone"),
                "a text": lambda: write(self.clone, ALPHA, "my notes\n"),
                "a text that mentions the folder": lambda: write(
                    self.clone, ALPHA, f"see\n../../integrations/skills/{SKILLS[0]}\n"),
        }.items():
            with self.subTest(what):
                make()
                self.assertRefuses(ALPHA)
                entry.unlink()
        self.repair()

    def test_the_other_skills_are_repaired_beside_one_that_stays(self):
        beta = self.clone / f".claude/skills/{SKILLS[1]}"
        for path in (self.clone / ALPHA, beta):
            shutil.rmtree(path)
        write(self.clone, ALPHA, "my notes\n")
        res = self.ensure("--repair")
        self.assertEqual(res.returncode, 2)
        self.assertEqual((self.clone / ALPHA).read_text(encoding="utf-8"), "my notes\n")
        self.assertTrue((beta / "SKILL.md").is_file())

    def test_what_is_ours_makes_way(self):
        entry = self.clone / ALPHA
        shutil.rmtree(entry)
        for folder in ("integrations/skills", "integrations/claude-code/skills"):
            for what, make in {
                    "a dead link": lambda t: entry.symlink_to(f"../../../gone/{t}"),
                    "a link of another clone": lambda t: entry.symlink_to(f"/no/such/clone/{t}"),
                    "a text from a checkout without links": lambda t: write(
                        self.clone, ALPHA, f"../../{t}"),
                    "the same with a line end": lambda t: write(self.clone, ALPHA, f"../../{t}\r\n"),
            }.items():
                with self.subTest(what, folder=folder):
                    make(f"{folder}/{SKILLS[0]}")
                    self.repair()
                    self.assertEqual(self.status(), "")
                    shutil.rmtree(entry)

    def test_a_text_that_git_holds_at_the_name_makes_way(self):
        """A release may have recorded the entry with another target than today's names."""
        entry = self.clone / ALPHA
        shutil.rmtree(entry)
        entry.symlink_to("../elsewhere/alpha")
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "an older shape")
        self.repair()
        self.assertTrue((entry / "SKILL.md").is_file())

    # -- the folder of the other runtime ------------------------------------- #

    def test_a_ticks_first_step_does_not_look_at_the_other_runtimes_folder(self):
        agents = self.clone / ".agents"
        for what, make in {
                "absent": lambda: None,
                "a dead link": lambda: (agents.mkdir(), (agents / "skills").symlink_to("../gone")),
                "a text": lambda: ((agents / "skills").unlink(),
                                   write(self.clone, ".agents/skills", "../.claude/skills")),
        }.items():
            with self.subTest(what):
                make()
                for args in ((), ("--repair",)):
                    res = self.ensure(*args)
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        shutil.rmtree(self.clone / ALPHA)
        self.assertEqual(self.ensure().returncode, 3, "a skill the tick needs is still missed")


class RetiredFolderTests(LandingCase):
    """What is generated does not keep a retired folder; anything else ignored does."""

    FOLDER = "docs/gone"

    def setUp(self):
        super().setUp()
        write(self.up, f"{self.FOLDER}/page.md", "page\n")
        self.publish("ships the folder")
        git(self.clone, "fetch", "-q", "upstream", "main")
        write(self.clone, f"{self.FOLDER}/page.md", "page\n")
        write(self.clone, ".engine-manifest.yml", manifest(retired=(f"{self.FOLDER}/",)))
        write(self.clone, ".gitignore", ".DS_Store\n__pycache__/\n*.local\n")

    def retire(self) -> str:
        res = subprocess.run([sys.executable, str(self.clone / "scripts/retire_paths.py"),
                              "--root", str(self.clone)], cwd=str(self.clone),
                             capture_output=True, text=True, encoding="utf-8", env=self.env())
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res.stdout

    def test_a_folder_with_generated_noise_goes(self):
        for rel in (".DS_Store", "__pycache__/page.cpython-311.pyc", "inner/.DS_Store"):
            write(self.clone, f"{self.FOLDER}/{rel}", b"\0noise")
        self.retire()
        self.assertFalse((self.clone / self.FOLDER).exists())

    def test_a_folder_that_holds_only_noise_goes(self):
        (self.clone / self.FOLDER / "page.md").unlink()
        write(self.clone, f"{self.FOLDER}/.DS_Store", b"\0noise")
        self.retire()
        self.assertFalse((self.clone / self.FOLDER).exists())

    def test_any_other_ignored_file_keeps_it_and_is_named(self):
        write(self.clone, f"{self.FOLDER}/.DS_Store", b"\0noise")
        write(self.clone, f"{self.FOLDER}/settings.local", "mine\n")
        said = self.retire()
        self.assertEqual(self.read(f"{self.FOLDER}/settings.local"), "mine\n")
        self.assertIn("settings.local", said)
        self.assertNotIn(".DS_Store", said, "noise is not the user's file")


if __name__ == "__main__":
    unittest.main()
